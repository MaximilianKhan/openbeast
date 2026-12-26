#!/usr/bin/env python3
"""beast-diffusion — submit an image and a prompt, get a video clip (docs/BEAST_DIFFUSION.md).

A small web service for the RTX 5090 rig. It serves one page and a JSON API,
keeps a queue of jobs, runs them ONE AT A TIME on a ComfyUI engine that listens
on loopback, and stores every finished clip with its settings:

    browser ── tailnet HTTPS ──▶ beast-diffusion :3010 ──▶ ComfyUI 127.0.0.1:8188 ──▶ GPU
                                     │
                                     └── $BEAST_VIDEO_DIR/jobs/<id>/{job.json, first.png, clip.mp4}

ComfyUI itself is never published: its API runs any workflow and its
extensions run code, so this service is the only thing `tailscale serve`
points at. This service builds one fixed graph (agents/video/workflow.py) from
validated numbers and strings, and the only files it hands the engine are the
uploaded pictures.

Who may use it: whoever can reach the port. It binds loopback and is meant to
be published tailnet-only, for one owner. It has no accounts and no keys; do
not publish it on a tailnet you share. Reachability is not the whole story
for a browser, so two guards sit in front of every route (`_guard`): the Host
header is pinned (agents/hostpolicy.py, the list beast-chat and beast-artifact
use), and a write (anything but GET/HEAD/OPTIONS) that a browser marks as
coming from another site is refused. Uploads are capped by Content-Length
before the body is read.

Environment (all optional). The main ones:
  BEAST_VIDEO_DIR         where jobs and clips are kept   (default ~/beast-video/data)
  BEAST_VIDEO_COMFY       the engine's URL                (default http://127.0.0.1:8188)
  BEAST_VIDEO_PORT        this service's port             (default 3010)
  OPENBEAST_BIND          bind address                    (default 127.0.0.1)
  BEAST_VIDEO_ALLOWED_HOSTS  extra Host names to answer to, comma separated
  BEAST_VIDEO_MODEL       default denoiser file           (default s3_w4a8.safetensors)
Every variable, the image and enhance files included, is in the table of
docs/BEAST_DIFFUSION.md ("Run it"); Settings below reads them all.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import random
import re
import secrets
import shutil
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import httpx
from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import brand
from hostpolicy import PinnedHostMiddleware, host_of, trusted_hosts
from video import chain as ch
from video import enhance as en
from video import image as im
from video import params as vp
from video import workflow as wf  # noqa: E402

HERE = Path(__file__).resolve().parent
PAGE = HERE / "video" / "page.html"

MAX_IMAGE_BYTES = 40 * 1024 * 1024
MAX_QUEUED = 20
JOB_ID_SHAPE = r"[0-9]{8}-[0-9]{6}-[0-9a-f]{6}"
JOB_ID_RE = re.compile(r"\A" + JOB_ID_SHAPE + r"\Z")      # \Z: "$" would let a trailing newline through
#: leading bytes of the picture formats ComfyUI's LoadImage reads
_IMAGE_MAGIC = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpg"),
                (b"RIFF", "webp"), (b"GIF8", "gif"))


def _env(name: str, default: str) -> str:
    return os.environ.get(name, "").strip() or default


class Settings:
    def __init__(self) -> None:
        self.data = Path(_env("BEAST_VIDEO_DIR", str(Path.home() / "beast-video" / "data")))
        self.comfy = _env("BEAST_VIDEO_COMFY", "http://127.0.0.1:8188").rstrip("/")
        self.model = _env("BEAST_VIDEO_MODEL", "s3_w4a8.safetensors")
        self.text_encoder = _env("BEAST_VIDEO_TEXT_ENCODER",
                                 "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors")
        self.video_vae = _env("BEAST_VIDEO_VAE", "minimax_h3_video_vae_fp16.safetensors")
        self.audio_vae = _env("BEAST_VIDEO_AUDIO_VAE", "minimax_h3_audio_vae_fp32.safetensors")
        self.jobs = self.data / "jobs"
        # beast-diffusion: the second mode of the same service and the same engine.
        self.image_model = _env("BEAST_IMAGE_MODEL",
                                "qwen-image-2.1-step90000-BF16/diffusion_pytorch_model.safetensors")
        self.image_text_encoder = _env("BEAST_IMAGE_TEXT_ENCODER", "qwen3vl_8b_bf16.safetensors")
        self.image_vae = _env("BEAST_IMAGE_VAE", "qwen_image_2.1_vae_bf16.safetensors")
        self.image_turbo = _env("BEAST_IMAGE_TURBO_LORA", "chatrlabs-omni-turbo-8step-fp32.safetensors")
        # Enhancement: LTX-2.5 with CQdesign's enhancer LoRAs, run over a finished result.
        # The base is ChrisColeTech's uncensored v1.1 build, which has a distilled
        # LoRA merged in: no second one is stacked on it (BEAST_ENHANCE_DISTILL_LORA
        # names one for a base that needs it, such as Lightricks' own dev model
        # with ltx-2.5-22b-distilled-lora-450-bf16.safetensors).
        self.enhance_model = _env("BEAST_ENHANCE_MODEL", "ltx25_uncensored_v1.1-fp8_scaled.safetensors")
        self.enhance_text_encoder = _env("BEAST_ENHANCE_TEXT_ENCODER",
                                         "gemma4_12b_ltx25_uncensored-int8.safetensors")
        # The enhancer's author: this VAE, or pictures come out over-sharpened.
        self.enhance_vae = _env("BEAST_ENHANCE_VAE", "ltx-2.5-video-vae-conv-bf16.safetensors")
        self.enhance_distill = _env("BEAST_ENHANCE_DISTILL_LORA", "")
        # The decoder the enhancer's author did not choose: sharper, to some eyes too sharp.
        self.enhance_vae_crisp = _env("BEAST_ENHANCE_VAE_CRISP", "ltx25_uncensored_video_vae.safetensors")
        # The two bases the page's settings choose between (enhance_base). "uncensored"
        # is the one above. "official" is Lightricks' own dev model, the base the
        # enhancer was made on: it stays closer to the original (seen 2026-11-28: it
        # keeps a blurred background blurred, where the merged build sharpens it).
        self.enhance_bases = {
            "uncensored": {"model": self.enhance_model, "text_encoder": self.enhance_text_encoder,
                           "distill_lora": self.enhance_distill},
            "official": {"model": _env("BEAST_ENHANCE_OFFICIAL_MODEL",
                                       "ltx-2.5-22b-dev-transformer-comfy-int8-convrot.safetensors"),
                         "text_encoder": _env("BEAST_ENHANCE_OFFICIAL_TEXT_ENCODER",
                                              "gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors"),
                         "distill_lora": _env("BEAST_ENHANCE_OFFICIAL_DISTILL_LORA",
                                              "ltx-2.5-22b-distilled-lora-450-bf16.safetensors")},
        }
        self.enhance_lora_video = _env("BEAST_ENHANCE_LORA_VIDEO",
                                       "ltx2.5-CQ-enhancer-lora-V2.safetensors")
        self.enhance_lora_image = _env("BEAST_ENHANCE_LORA_IMAGE",
                                       "ltx2.5-CQ-enhancer-lora-for-images-rank128.safetensors")
        # The engine's own input and output folders, when it runs on this host
        # (scripts/video.sh sets both). The engine keeps a copy of every picture
        # it is handed and every clip it writes, and has no call to delete one.
        self.engine_input = _env("BEAST_VIDEO_ENGINE_INPUT", "")
        self.engine_output = _env("BEAST_VIDEO_ENGINE_OUTPUT", "")
        # A sequence's parts are joined with ffmpeg (agents/video/chain.py).
        self.ffmpeg = _env("BEAST_VIDEO_FFMPEG", "ffmpeg")
        self.ffprobe = _env("BEAST_VIDEO_FFPROBE", "ffprobe")
        # The Host names the service answers to: loopback, this machine's name,
        # *.ts.net (agents/hostpolicy.py), the bind address, and these.
        self.bind = _env("OPENBEAST_BIND", "127.0.0.1")
        self.allowed_hosts = _env("BEAST_VIDEO_ALLOWED_HOSTS", "")


def sniff_image(head: bytes) -> str | None:
    """The file extension for a picture's first bytes, or None if it is not one."""
    for magic, ext in _IMAGE_MAGIC:
        if head.startswith(magic):
            if ext == "webp" and head[8:12] != b"WEBP":
                continue
            return ext
    return None


def usable_model(name: str) -> bool:
    """A denoiser the page should offer. ComfyUI lists every .safetensors under
    its diffusion_models folders, and a model repo also ships LoRAs,
    correctors and experiments there: only top-level, whole models count.
    The reference-to-video variant (ref2va) is a different graph, not built here."""
    low = name.lower()
    return ("/" not in name and "\\" not in name and low.endswith(".safetensors")
            and not any(w in low for w in ("lora", "corrector", "ref2va"))
            and not low.startswith("ltx")              # the enhancer's base model (video/enhance.py)
            and not _is_image_model(low))


def _is_image_model(low: str) -> bool:
    return "qwen-image" in low or "qwen_image" in low


def usable_image_model(name: str) -> bool:
    """An image denoiser the page should offer: the Qwen-Image files ComfyUI's
    own loader reads. A model repo also ships builds for other runtimes
    (torchao, bitsandbytes) as .safetensors; those do not load here."""
    low = name.lower()
    return (_is_image_model(low) and low.endswith(".safetensors")
            and not any(w in low for w in ("torchao", "-bnb", "lora", "controlnet")))


def new_job_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)


# --------------------------------------------------------------------------
# The engine: ComfyUI over loopback HTTP, plus its websocket for step counts.
# --------------------------------------------------------------------------

class EngineError(RuntimeError):
    pass


class Engine:
    """Everything this service asks of ComfyUI. Tests replace it with a fake."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.http = httpx.Client(timeout=httpx.Timeout(30.0, read=120.0))

    def alive(self) -> dict | None:
        try:
            r = self.http.get(self.base + "/system_stats", timeout=4.0)
            return r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return None

    def choices(self, node: str, field: str) -> list[str]:
        """The file names one of ComfyUI's loader nodes offers."""
        try:
            r = self.http.get(f"{self.base}/object_info/{node}", timeout=20.0)
            spec = r.json()[node]["input"]["required"][field]
            names = spec[0]
            if isinstance(names, str):          # newer shape: ["COMBO", {"options": [...]}]
                names = spec[1]["options"]
            return [n for n in names if isinstance(n, str)]
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            return []

    def models(self) -> list[str]:
        """Video denoiser files ComfyUI can see (its diffusion_models folders)."""
        return [n for n in self.choices("UNETLoader", "unet_name") if usable_model(n)]

    def image_models(self) -> list[str]:
        return [n for n in self.choices("UNETLoader", "unet_name") if usable_image_model(n)]

    def image_parts(self) -> dict:
        """Which of the image mode's other files the engine can see."""
        return {"text_encoders": self.choices("CLIPLoader", "clip_name"),
                "vaes": self.choices("VAELoader", "vae_name"),
                "loras": self.choices("LoraLoaderModelOnly", "lora_name")}

    def enhance_parts(self) -> dict:
        """The files the engine can see that an enhancement needs."""
        return {"models": self.choices("UNETLoader", "unet_name"),
                "text_encoders": self.choices("CLIPLoader", "clip_name"),
                "vaes": self.choices("VAELoader", "vae_name"),
                "loras": self.choices("LoraLoaderModelOnly", "lora_name")}

    def upload_image(self, path: Path, name: str) -> str:
        with open(path, "rb") as fh:
            r = self.http.post(self.base + "/upload/image",
                               files={"image": (name, fh, "application/octet-stream")},
                               data={"overwrite": "true", "type": "input"})
        if r.status_code != 200:
            raise EngineError(f"the engine refused the picture (HTTP {r.status_code})")
        got = r.json()
        sub = got.get("subfolder") or ""
        return f"{sub}/{got['name']}" if sub else got["name"]

    def submit(self, graph: dict, client_id: str) -> str:
        r = self.http.post(self.base + "/prompt", json={"prompt": graph, "client_id": client_id})
        if r.status_code != 200:
            try:
                body = r.json()
                msg = (body.get("error") or {}).get("message") or ""
                for node, errs in (body.get("node_errors") or {}).items():
                    for e in errs.get("errors") or []:
                        msg += f" [{node}: {e.get('message')} {e.get('details') or ''}]"
            except ValueError:
                msg = r.text[:300]
            raise EngineError(f"the engine rejected the job: {msg.strip() or r.status_code}")
        return r.json()["prompt_id"]

    def history(self, prompt_id: str) -> dict | None:
        r = self.http.get(f"{self.base}/history/{prompt_id}")
        if r.status_code != 200:
            return None
        return r.json().get(prompt_id)

    def interrupt(self) -> None:
        try:
            self.http.post(self.base + "/interrupt", json={})
        except httpx.HTTPError:
            pass

    def release(self) -> None:
        """Have the engine drop every model it holds, from the card and from RAM.

        ComfyUI keeps a model it has used in RAM so the next job with it starts
        fast. With one family that is a saving. With four (Sulphur-3, Qwen-Image
        and two LTX-2.5 bases, each with a text encoder of 12 to 16 GB) it is
        over a hundred GB, and the rig froze for want of memory the first time
        all four had run (2026-11-28). The next family loads from the drive."""
        try:
            self.http.post(self.base + "/free", json={"unload_models": True, "free_memory": True})
        except httpx.HTTPError:
            return
        # The engine only notes the request; its own worker acts on it when it
        # next wakes. A job sent in the same instant could be taken first.
        time.sleep(2.0)

    def fetch(self, ref: dict, dest: Path) -> None:
        q = urllib.parse.urlencode({"filename": ref["filename"],
                                    "subfolder": ref.get("subfolder") or "",
                                    "type": ref.get("type") or "output"})
        tmp = dest.with_suffix(dest.suffix + ".part")
        try:
            with self.http.stream("GET", f"{self.base}/view?{q}", timeout=600.0) as r:
                if r.status_code != 200:
                    raise EngineError(f"could not read the finished clip (HTTP {r.status_code})")
                with open(tmp, "wb") as fh:
                    for chunk in r.iter_bytes(1 << 20):
                        fh.write(chunk)
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)            # a download that broke leaves nothing behind

    def knows(self, prompt_id: str) -> bool | None:
        """Whether the engine still has this prompt running or waiting. None
        when it cannot say. An engine that restarted mid-render knows nothing."""
        try:
            r = self.http.get(self.base + "/queue")
            if r.status_code != 200:
                return None
            q = r.json()
            return any(len(item) > 1 and item[1] == prompt_id
                       for part in ("queue_running", "queue_pending") for item in q.get(part) or [])
        except (httpx.HTTPError, ValueError, TypeError):
            return None

    def progress_stream(self, client_id: str):
        """A ProgressSocket, or None when the websocket cannot be opened."""
        try:
            u = urllib.parse.urlparse(self.base)
            return ProgressSocket(u.hostname or "127.0.0.1", u.port or 80, client_id)
        except OSError:
            return None


class ProgressSocket:
    """Read-only websocket client for ComfyUI's /ws (stdlib only).

    ComfyUI reports sampling steps only there. This reads server text frames
    (never masked, RFC 6455 §5.1), answers pings, and ignores everything else.
    Loopback, plain ws://, one connection per job: a library would be more
    dependency than the 60 lines it replaces.
    """

    def __init__(self, host: str, port: int, client_id: str) -> None:
        self.sock = socket.create_connection((host, port), timeout=10)
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        self.sock.sendall((
            f"GET /ws?clientId={client_id} HTTP/1.1\r\nHost: {host}:{port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise OSError("websocket handshake closed")
            head += chunk
            if len(head) > 65536:
                raise OSError("websocket handshake too long")
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise OSError("websocket upgrade refused")
        want = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        if want not in head:
            raise OSError("websocket accept key mismatch")
        self.buf = head.split(b"\r\n\r\n", 1)[1]
        self.sock.settimeout(1.0)

    def _fill(self) -> bool:
        """Read what has arrived. False when nothing came within the timeout."""
        try:
            chunk = self.sock.recv(65536)
        except socket.timeout:
            return False
        if not chunk:
            raise OSError("websocket closed")
        self.buf += chunk
        return True

    def _frame(self) -> tuple[int, bytes] | None:
        """One whole frame off the front of the buffer, or None if it is not all here."""
        if len(self.buf) < 2:
            return None
        opcode, ln, at = self.buf[0] & 0x0F, self.buf[1] & 0x7F, 2
        if ln == 126:
            if len(self.buf) < 4:
                return None
            ln, at = struct.unpack(">H", self.buf[2:4])[0], 4
        elif ln == 127:
            if len(self.buf) < 10:
                return None
            ln, at = struct.unpack(">Q", self.buf[2:10])[0], 10
        if len(self.buf) < at + ln:
            return None
        payload, self.buf = self.buf[at:at + ln], self.buf[at + ln:]
        return opcode, payload

    def _send(self, opcode: int, payload: bytes = b"") -> None:
        mask = secrets.token_bytes(4)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload[:125]))
        self.sock.sendall(bytes([0x80 | opcode, 0x80 | len(body)]) + mask + body)

    def read(self) -> dict | None:
        """The next JSON message, or None if none is complete within a second."""
        frame = self._frame()
        if frame is None:
            if not self._fill():
                return None
            frame = self._frame()
            if frame is None:
                return None
        opcode, payload = frame
        if opcode == 0x9:
            self._send(0xA, payload)
            return None
        if opcode == 0x8:
            raise OSError("websocket closed by the engine")
        if opcode != 0x1:                   # binary previews and the like
            return None
        try:
            return json.loads(payload.decode("utf-8", "replace"))
        except ValueError:
            return None

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


# --------------------------------------------------------------------------
# Jobs on disk, and the one worker that runs them.
# --------------------------------------------------------------------------

class Store:
    """jobs/<id>/job.json plus the job's files. The disk is the truth; the jobs
    are also held in memory, read once at start, so a list, a page of a feed or
    a search never walks the drive. Every write goes through here."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.lock = threading.RLock()
        self.root.mkdir(parents=True, exist_ok=True)
        self.jobs: dict[str, dict] = {}
        self.sizes: dict[str, dict] = {}           # folder sizes of finished jobs
        for d in self.root.iterdir():
            if d.is_dir() and JOB_ID_RE.match(d.name):
                self._read(d.name)

    def _read(self, job_id: str) -> dict | None:
        try:
            job = json.loads((self.root / job_id / "job.json").read_text())
        except (OSError, ValueError):
            return None
        # A file of the wrong shape (edited by hand, or from elsewhere) is left
        # out: one bad job must not break the list, a search or the queue.
        if not (isinstance(job, dict) and job.get("id") == job_id
                and isinstance(job.get("params"), dict) and isinstance(job.get("status"), str)):
            return None
        self.jobs[job_id] = job
        return job

    def dir(self, job_id: str) -> Path:
        if not JOB_ID_RE.match(job_id):
            raise HTTPException(404, "no such job")
        return self.root / job_id

    def new_dir(self) -> tuple[str, Path]:
        """A fresh job id and its folder, made here. Ids start with the clock
        (new_job_id), so two made in the same second may meet: exist_ok=False
        is what says so, and the loop takes another."""
        while True:
            jid = new_job_id()
            if jid in self.jobs:
                continue
            d = self.root / jid
            try:
                d.mkdir(parents=True, exist_ok=False)
            except FileExistsError:
                continue
            return jid, d

    def save(self, job: dict) -> None:
        with self.lock:
            d = self.root / job["id"]
            d.mkdir(parents=True, exist_ok=True)
            tmp = d / "job.json.tmp"
            tmp.write_text(json.dumps(job, indent=2) + "\n")
            os.replace(tmp, d / "job.json")
            self.jobs[job["id"]] = dict(job)

    def load(self, job_id: str) -> dict | None:
        self.dir(job_id)
        with self.lock:
            job = self.jobs.get(job_id) or self._read(job_id)
            return dict(job) if job else None

    def all(self) -> list[dict]:
        """Every job, newest first: by the time it was made, then by id (an id
        starts with the local clock, which runs twice through an hour in autumn)."""
        with self.lock:
            return [dict(j) for j in sorted(self.jobs.values(), reverse=True,
                                            key=lambda j: (_num(j.get("created")) or 0.0, j["id"]))]

    def find(self, kind: str = "", q: str = "", preset: str = "", version: int = 0,
             enhancements: bool = False, archived: bool = False, favorites: bool = False) -> list[dict]:
        """Jobs of one kind ("" for both), made with one preset ("" for any),
        whose prompt or negative prompt holds every word of q, in any order and
        any case. Newest first; the favorites alone, the latest starred first."""
        words = q.lower().split()
        out = []
        for job in self.all():
            if job.get("enhances") and not enhancements:
                continue                           # shown on the original's card, not as a result
            if job.get("part_of"):
                continue                           # a part of a sequence shows on the sequence
            if bool(job.get("archived")) != archived:
                continue                           # the archive is its own list, and nothing else's
            if favorites and not job.get("favorite"):
                continue
            if kind and job_kind(job) != kind:
                continue
            if preset and job.get("preset") != preset:
                continue
            if version and job.get("preset_version") != version:
                continue
            if words:
                p = job.get("params") or {}
                text = (str(p.get("prompt") or "") + "\n" + str(p.get("negative") or "")
                        + "\n" + str(p.get("name") or "")).lower()     # an uploaded picture's file name
                if not all(w in text for w in words):
                    continue
            out.append(job)
        if favorites:
            out.sort(key=lambda j: (_num(j.get("favorite")) or 0.0, j["id"]), reverse=True)
        return out

    def update(self, job_id: str, **changes) -> dict | None:
        with self.lock:
            job = self.load(job_id)
            if job is None:
                return None
            job.update(changes)
            self.save(job)
            return job

    def claim(self, job_id: str, **changes) -> dict | None:
        """Take a waiting job for rendering. None when it was deleted or
        stopped since the queue was read: the caller must then leave it."""
        with self.lock:
            job = self.load(job_id)
            if job is None or job.get("status") != "queued":
                return None
            job.update(changes)
            self.save(job)
            return job

    def delete(self, job_id: str) -> None:
        with self.lock:
            shutil.rmtree(self.dir(job_id), ignore_errors=True)
            self.jobs.pop(job_id, None)
            self.sizes.pop(job_id, None)

    def cancel_queued(self, job_id: str) -> dict | None:
        """Stop a job that is still waiting. None when it is not waiting any
        more: the worker may have taken it since the caller looked."""
        with self.lock:
            job = self.load(job_id)
            if job is None or job.get("status") != "queued":
                return None
            job.update(status="cancelled", finished=time.time())
            self.save(job)
            return job

    def delete_with_enhancements(self, job_id: str) -> str:
        """Delete a job and the enhanced versions that point at it: "deleted",
        "running" (it or one of them is rendering; nothing is touched) or
        "missing". One step, so the worker cannot take one of them in between."""
        with self.lock:
            job = self.load(job_id)
            if job is None:
                return "missing"
            # Everything that hangs off it, however deep: a sequence's parts, the
            # enhanced versions of each, and the enhanced parts an enhanced
            # sequence was joined from.
            doomed: dict[str, dict] = {}
            todo = [job_id]
            while todo:
                one = self.jobs.get(todo.pop())
                if one is None or one["id"] in doomed:
                    continue
                doomed[one["id"]] = one
                todo += [j["id"] for j in self.jobs.values()
                         if j.get("enhances") == one["id"] or j.get("part_of") == one["id"]]
                if one.get("enhances") and is_sequence(one):
                    # Its enhanced parts, and nothing else its record may list: a
                    # job that enhances a part of the sequence it enhances. When
                    # it did not finish, the parts that did are kept: they are
                    # the work a new try will not have to do again.
                    # Only a job made for an enhanced sequence (`for_seq`) is such a
                    # part: a clip's own enhanced version is never one, even when
                    # the clip is also the first clip of a follow-up.
                    whole = self.jobs.get(one["enhances"]) or {}
                    of = set(self.leaves(whole["id"])) if is_sequence(whole) else set()
                    for i in one["sequence"]["parts"]:
                        kid = self.jobs.get(i) or {}
                        if (kid.get("for_seq") and not kid.get("sequence")
                                and (kid.get("enhances") in of or kid.get("enhances") not in self.jobs)
                                and (one.get("status") == "done" or kid.get("status") != "done"
                                     or one["id"] != job_id)):
                            todo.append(i)
            for j in self.jobs.values():            # but not an enhanced part another version still shows
                if j["id"] not in doomed and j.get("enhances") and is_sequence(j):
                    for i in j["sequence"]["parts"]:
                        doomed.pop(i, None)
            if any(j.get("status") == "running" for j in doomed.values()):
                return "running"
            for i in doomed:
                self.delete(i)
            return "deleted"

    def leaves(self, job_id: str, _seen: frozenset = frozenset(), _memo: dict | None = None) -> list[str]:
        """The clips a result is made of, in order, as job ids: itself, or for
        a sequence its parts', however deep (a follow-up's first part is the
        whole video it follows, which may be a sequence or a follow-up too).
        An enhanced version is one clip.

        A finished result is taken apart only while that is still true to its
        own file. A follow-up whose earlier video was deleted or made again
        since, or any result one of whose clips is gone, counts as the one
        clip it is: its own joined file. So does one nested deeper than 64, or
        a record that lists itself."""
        with self.lock:
            memo = {} if _memo is None else _memo
            if job_id in memo:
                return memo[job_id]
            job = self.jobs.get(job_id)
            if (job is None or job.get("enhances") or not is_sequence(job)
                    or job_id in _seen or len(_seen) > 64):
                return [job_id]
            whole = job.get("status") == "done" and (self.root / job_id / "clip.mp4").is_file()
            if whole and job.get("continues"):
                src = self.jobs.get(job["continues"])
                if src is None or src.get("finished") != job.get("continues_at"):
                    memo[job_id] = [job_id]
                    return [job_id]
            out: list[str] = []
            for i in job["sequence"]["parts"]:
                out += self.leaves(i, _seen | {job_id}, memo)
            if whole and not all((self.root / i / "clip.mp4").is_file() for i in out):
                out = [job_id]
            memo[job_id] = out
            return out

    def in_use(self, ids: set[str], but: str = "") -> str | None:
        """The sequence still being made (waiting or running) that is built on
        one of these jobs, if there is one: its own part, the video it
        follows, or a clip of that video. `but` is left out."""
        with self.lock:
            for j in self.jobs.values():
                if (j["id"] != but and is_sequence(j) and not j.get("enhances")
                        and j.get("status") in ("queued", "running")
                        and (ids & set(j["sequence"]["parts"]) or ids & set(self.leaves(j["id"])))):
                    return j["id"]
            return None

    def listed_by(self, job_id: str) -> str | None:
        """The enhanced sequence that was joined from this enhanced part, if one is."""
        with self.lock:
            return next((j["id"] for j in self.jobs.values() if j.get("enhances") and is_sequence(j)
                         and job_id in j["sequence"]["parts"]), None)

    def drop_unlisted(self, seq_id: str) -> int:
        """Delete the finished enhanced parts of a sequence that no enhanced
        version of it lists any more: what an earlier try made with other
        settings, once a later one has made its own. How many went."""
        with self.lock:
            seq = self.jobs.get(seq_id) or {}
            if not is_sequence(seq) or seq.get("enhances"):
                return 0
            parts = set(self.leaves(seq_id))
            # by any enhanced version at all: a follow-up shares the clips of what it follows
            listed = {i for j in self.jobs.values() if j.get("enhances") and is_sequence(j)
                      for i in j["sequence"]["parts"]}
            gone = [j["id"] for j in self.jobs.values()
                    if j.get("for_seq") and j.get("enhances") in parts and j["id"] not in listed
                    and j.get("status") == "done"]
            for i in gone:
                self.delete(i)
            return len(gone)

    def delete_unless_running(self, job_id: str) -> str:
        """"deleted", "running" (left alone) or "missing", decided in one step
        so a job the worker has just taken is never deleted under it."""
        with self.lock:
            job = self.load(job_id)
            if job is None:
                return "missing"
            if job.get("status") == "running":
                return "running"
            self.delete(job_id)
            return "deleted"

    def size(self, job: dict) -> dict:
        """Bytes in a job's folder: what it made ("made") and everything else
        ("rest": the pictures it started from and its record). A finished
        job's folder no longer changes, so it is measured once."""
        jid, final = job["id"], job.get("status") in ("done", "failed", "cancelled")
        if final and jid in self.sizes:
            return self.sizes[jid]
        made = rest = 0
        try:
            for f in (self.root / jid).iterdir():
                if f.is_file():
                    n = f.stat().st_size
                    if f.name in ("clip.mp4", "image.png", "tail.png"):
                        made += n
                    else:
                        rest += n
        except OSError:
            pass
        out = {"made": made, "rest": rest}
        if final:
            with self.lock:
                if jid in self.jobs:
                    self.sizes[jid] = out
        return out


def _same_words(preset_params, params) -> bool:
    """True when a job's prompt and negative prompt are the preset's own."""
    if not isinstance(preset_params, dict):
        return False
    return all(str(preset_params.get(k) or "").strip() == str(params.get(k) or "").strip()
               for k in ("prompt", "negative"))


def _num(v) -> float | None:
    """v as a finite number, or None: a job record edited by hand, or brought
    from elsewhere, may hold anything."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if math.isfinite(v) else None


def _a(kind) -> str:
    return "an image" if kind == "image" else "a video"


PRESET_ID_RE = re.compile(r"\A[0-9a-f]{12}\Z")
MAX_PRESETS = 500
MAX_PRESET_VERSIONS = 200          # past versions kept per preset; the oldest go first


#: which words the enhancer is given for a result made with a preset: what
#: Settings says (the original prompt or none), always the original prompt, or
#: the preset's own enhancement prompt
ENHANCE_WORDS = ("settings", "original", "own")


class Presets:
    """presets/<id>.json: a named prompt with every setting of one mode, ready
    for a picture to be dropped on. Few and small, so they are read as asked.

    A preset is its latest version: `version` counts from 1, and each change
    moves what it replaced into `history` (oldest first), so every earlier
    wording can still be read and brought back."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.lock = threading.RLock()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, preset_id: str) -> Path:
        if not PRESET_ID_RE.match(preset_id):
            raise HTTPException(404, "no such preset")
        return self.root / f"{preset_id}.json"

    def load(self, preset_id: str) -> dict | None:
        try:
            out = json.loads(self.path(preset_id).read_text())
        except (OSError, ValueError):
            return None
        out.setdefault("version", 1) if isinstance(out, dict) else None   # presets from before versions
        # A file of the wrong shape (edited by hand) is left out, like such a job.
        if not (isinstance(out, dict) and out.get("id") == preset_id
                and isinstance(out.get("name"), str) and out.get("kind") in ("video", "image")
                and isinstance(out.get("params"), dict)
                and isinstance(out["version"], int) and not isinstance(out["version"], bool)):
            return None
        if not isinstance(out.get("history"), list):
            out["history"] = []
        e = out.get("enhance")
        if not (isinstance(e, dict) and isinstance(e.get("prompt"), str)
                and e.get("use") in ENHANCE_WORDS):
            out["enhance"] = {"use": "settings", "prompt": ""}   # presets from before the field
        return out

    def all(self) -> list[dict]:
        out = []
        for f in self.root.glob("*.json"):
            if PRESET_ID_RE.match(f.stem):
                one = self.load(f.stem)
                if one:
                    out.append(one)
        return sorted(out, key=lambda x: (str(x.get("name", "")).lower(), x.get("id", "")))

    def save(self, preset: dict) -> None:
        with self.lock:
            f = self.path(preset["id"])
            tmp = f.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(preset, indent=2) + "\n")
            os.replace(tmp, f)

    def delete(self, preset_id: str) -> None:
        with self.lock:
            self.path(preset_id).unlink(missing_ok=True)


def public(job: dict) -> dict:
    """What the page sees of a job."""
    out = {k: job.get(k) for k in ("id", "status", "params", "created", "started", "finished",
                                    "error", "progress", "phase", "seconds_taken", "has_first",
                                    "has_last", "bytes", "preset", "preset_version", "enhances",
                                    "archived", "source", "part_of", "part", "preset_name",
                                    "continues", "favorite", "tail_note")}
    out["kind"] = job_kind(job)
    if is_sequence(job):
        out["sequence"] = len(job["sequence"]["parts"])
    for k in ("created", "started", "finished", "seconds_taken", "progress", "bytes", "favorite"):
        if out[k] is not None:                     # a record edited by hand: no NaN in the answer
            out[k] = _num(out[k])
    if job.get("status") == "done":
        # A redo writes a new clip under the same id, and files are served
        # with max-age: the version in the URL is what makes the browser
        # fetch the new one. files() takes no parameter but `download`.
        v = int((out["finished"] or 0) * 1000)
        if out["kind"] == "image":
            out["image"] = f"files/{job['id']}/image.png?v={v}"
        else:
            out["video"] = f"files/{job['id']}/clip.mp4?v={v}"
    return out


#: how many of the most recent renders of a kind an estimate goes by
ETA_RECENT = 9


def _render_shape(job: dict) -> tuple[tuple, float] | None:
    """What a job asks of the card, for telling how long it will take: the
    family it belongs to (made or enhanced, video or image, which model, turbo
    or not) with its exact size, and that size as one number (pixels x frames
    x steps) for scaling from a render of another size. None for a record
    whose settings cannot be read."""
    p = job.get("params") if isinstance(job.get("params"), dict) else {}
    kind = job_kind(job)
    w, h, steps = _num(p.get("width")), _num(p.get("height")), _num(p.get("steps"))
    frames = _num(p.get("frames")) if kind == "video" else 1.0
    if not (w and h and steps and frames) or min(w, h, steps, frames) <= 0:
        return None
    family = ("enhanced" if job.get("enhances") else "made", kind,
              str(p.get("base") or p.get("model") or ""), bool(p.get("turbo")))
    return (family, int(w * h), int(frames), int(steps)), w * h * frames * steps


def estimates(every: list[dict], now: float | None = None) -> dict[str, dict]:
    """How long until each waiting or running job is done, going by what the
    rig itself took for renders like it: {id: {"eta_seconds", "eta_wait"}}.

    A job's whole time is the median of the latest finished renders of exactly
    its shape; with none, the latest of its family, scaled by size. A running
    job's time left moves from that figure toward its own pace as its progress
    bar fills. A waiting job waits for everything ahead of it in the queue
    (`eta_wait`), then takes its own time. A sequence is done when its last
    part is. A job nothing like which was ever made here gets no estimate, and
    neither does anything queued behind it: no figure is better than a made-up
    one."""
    now = time.time() if now is None else now
    exact: dict[tuple, list[float]] = {}
    rates: dict[tuple, list[float]] = {}
    for j in every:                                 # newest first
        t = _num(j.get("seconds_taken"))
        if j.get("status") != "done" or is_sequence(j) or t is None or t <= 0:
            continue
        shape = _render_shape(j)
        if shape is None:
            continue
        key, units = shape
        if len(exact.setdefault(key, [])) < ETA_RECENT:
            exact[key].append(t)
        if len(rates.setdefault(key[0], [])) < ETA_RECENT:
            rates[key[0]].append(t / units)

    def whole(j: dict) -> float | None:
        shape = _render_shape(j)
        if shape is None:
            return None
        key, units = shape
        if exact.get(key):
            return statistics.median(exact[key])
        if rates.get(key[0]):
            return statistics.median(rates[key[0]]) * units
        return None

    left: dict[str, float | None] = {}
    wait: dict[str, float | None] = {}
    clock: float | None = 0.0
    for j in every:
        if j.get("status") != "running" or is_sequence(j):
            continue
        total, started = whole(j), _num(j.get("started"))
        spent = max(0.0, now - started) if started else 0.0
        done = min(max(_num(j.get("progress")) or 0.0, 0.0), 0.99)
        hist = total - spent if total is not None else None
        pace = spent * (1 - done) / done if done >= 0.1 and spent > 0 else None
        if hist is not None and hist > 0:
            mine = hist if pace is None else (1 - done) * hist + done * pace
        else:
            mine = pace                             # past what was expected: its own pace, or nothing to say
        left[j["id"]] = mine
        clock = None if mine is None or clock is None else max(clock, mine)
    for j in sorted((j for j in every if j.get("status") == "queued" and not is_sequence(j)),
                    key=lambda j: (_num(j.get("created")) or 0.0, j["id"])):
        total = whole(j)
        wait[j["id"]] = clock
        clock = None if clock is None or total is None else clock + total
        left[j["id"]] = clock
    for j in every:                                 # a sequence: its own parts still to come
        if not is_sequence(j) or j.get("status") not in ("queued", "running"):
            continue
        mine = [i for i in j["sequence"]["parts"] if i in left]
        if mine:
            left[j["id"]] = None if any(left[i] is None for i in mine) else max(left[i] for i in mine)
            waits = [wait[i] for i in mine if i in wait]
            if len(waits) == len(mine):             # none of its parts has started
                wait[j["id"]] = None if any(v is None for v in waits) else min(waits)
    return {i: {"eta_seconds": round(v), "eta_wait": round(wait[i]) if wait.get(i) is not None else None}
            for i, v in left.items() if v is not None}


def clip_words(job: dict) -> dict:
    """What one clip was asked for, for the list of prompts a sequence shows:
    its own prompt and negative prompt, its length and the preset it used."""
    p = job.get("params") if isinstance(job.get("params"), dict) else {}
    frames = _num(p.get("frames"))
    return {"prompt": str(p.get("prompt") or ""), "negative": str(p.get("negative") or ""),
            "seconds": round(frames / wf.FPS, 1) if frames else _num(p.get("seconds")),
            "preset_name": job.get("preset_name") if isinstance(job.get("preset_name"), str) else None}


def is_sequence(job: dict) -> bool:
    """A sequence: the card for several parts joined into one clip. It is
    never rendered itself; its parts are (agents/video/chain.py)."""
    seq = job.get("sequence")
    return (isinstance(seq, dict) and isinstance(seq.get("parts"), list) and bool(seq["parts"])
            and all(isinstance(i, str) and JOB_ID_RE.match(i) for i in seq["parts"]))


def job_kind(job: dict) -> str:
    """"video" or "image". Jobs made before beast-diffusion carry no kind."""
    return "image" if job.get("kind") == "image" else "video"


# What the page lets its owner set, kept in settings.json beside the jobs so
# it holds on every device. Each entry: the default, then how to check a value.
PAGE_SETTINGS = {
    "page_size": (30, ("int", 10, 200)),             # results on a page of a feed
    "image_steps": (50, ("int", 1, 100)),            # the form's starting steps for a picture
    "video_steps": (40, ("int", 1, 80)),             # and for a clip
    "video_seconds": (5, ("one", (3, 5, 8, 10, 15))),
    "image_negative": ("", ("text", 4000)),          # the form's starting negative prompt
    "video_negative": ("", ("text", 4000)),
    "shrink_photos": (True, ("bool",)),              # scale a large camera photo before upload
    "confirm_delete": (True, ("bool",)),             # ask twice before deleting a result
    "loop_clips": (False, ("bool",)),                # a clip plays again when it ends
    "theme": ("system", ("one", ("system", "light", "dark"))),
    # Which LTX-2.5 an enhancement runs on. "official" by default: across the rig's own
    # tests (2026-11-28/29) it stayed closest to the original (colours, fabric, a blurred
    # background left blurred) where the uncensored build redrew more.
    "enhance_base": ("official", ("one", ("uncensored", "official"))),
    # How an enhancement is made. The defaults are the workflow's own values.
    "enhance_strength": (1.0, ("num", 0.2, 1.5)),            # the enhancer LoRA
    "enhance_fidelity": (1.0, ("num", 0.3, 1.0)),            # how firmly each frame is held to the original
    "enhance_steps": (en.STEPS, ("int", en.MIN_STEPS, en.MAX_STEPS)),
    "enhance_sampler": (en.SAMPLER, ("one", en.SAMPLERS)),
    "enhance_decoder": ("soft", ("one", ("soft", "crisp"))),
    "enhance_prompt": (False, ("bool",)),                    # give the model the original's prompt to go by
    # A sequence is enhanced part by part. Anchored, each part's enhancement starts on the
    # enhanced last frame of the part before it, so invented detail carries over the seam.
    "enhance_anchor": (True, ("bool",)),
    "enhance_video_side": (en.VIDEO_SHORT_SIDE, ("one", en.VIDEO_SIDES)),
    "enhance_image_side": (en.IMAGE_LONG_SIDE, ("one", en.IMAGE_SIDES)),
}


def clean_settings(raw: dict, base: dict | None = None) -> dict:
    """The settings with `raw` laid over `base` (or the defaults). An unknown
    name or a value of the wrong kind or out of range raises ValueError."""
    out = {k: v[0] for k, v in PAGE_SETTINGS.items()}
    out.update(base or {})
    for name, value in raw.items():
        if name not in PAGE_SETTINGS:
            raise ValueError(f"no such setting: {str(name)[:40]}")
        rule = PAGE_SETTINGS[name][1]
        if rule[0] == "bool":
            ok = isinstance(value, bool)
        elif rule[0] == "int":
            ok = isinstance(value, int) and not isinstance(value, bool) and rule[1] <= value <= rule[2]
        elif rule[0] == "num":
            ok = (isinstance(value, (int, float)) and not isinstance(value, bool)
                  and rule[1] <= value <= rule[2])    # the range first: it also turns away NaN, and an int too large for a float
            value = round(float(value), 2) if ok else value
        elif rule[0] == "one":
            ok = type(value) is type(rule[1][0]) and value in rule[1]
        else:
            ok = isinstance(value, str) and len(value) <= rule[1]
        if not ok:
            want = ("true or false" if rule[0] == "bool"
                    else f"a whole number from {rule[1]} to {rule[2]}" if rule[0] == "int"
                    else f"a number from {rule[1]} to {rule[2]}" if rule[0] == "num"
                    else "one of " + ", ".join(str(x) for x in rule[1]) if rule[0] == "one"
                    else f"text of at most {rule[1]} characters")
            raise ValueError(f"{name} must be {want}")
        out[name] = value
    return out


class PageSettings:
    """settings.json: the page's settings, one small file. A file that is
    missing, unreadable or partly wrong falls back to the defaults, name by name."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.RLock()

    def load(self) -> dict:
        try:
            raw = json.loads(self.path.read_text())
        except (OSError, ValueError):
            raw = {}
        out = clean_settings({})
        for name, value in (raw.items() if isinstance(raw, dict) else ()):
            try:
                out = clean_settings({name: value}, out)
            except ValueError:
                pass
        return out

    def change(self, raw: dict) -> dict:
        with self.lock:
            out = clean_settings(raw, self.load())
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(out, indent=2) + "\n")
            os.replace(tmp, self.path)
            return out


def _spread(times: list[float]) -> dict:
    """Count, mean, sample variance and standard deviation (None for one
    job: one time has no spread), fastest, median and slowest."""
    n = len(times)
    mean = statistics.fmean(times)
    var = statistics.variance(times) if n > 1 else None
    return {"n": n, "mean": round(mean, 2), "variance": None if var is None else round(var, 2),
            "sd": None if var is None else round(var ** 0.5, 2), "min": round(min(times), 1),
            "median": round(statistics.median(times), 1), "max": round(max(times), 1)}


#: what a video preset lasts when nobody said: the longest clip the model was trained for
PRESET_SECONDS = 15.0

#: what the header's readout asks nvidia-smi for, in this order
SMI_FIELDS = ("name", "temperature.gpu", "utilization.gpu", "memory.used", "memory.total",
              "power.draw", "power.limit", "fan.speed", "clocks.gr", "driver_version")


def parse_smi(line: str) -> dict | None:
    """One line of `nvidia-smi --query-gpu=... --format=csv,noheader,nounits`
    as numbers. A field the card does not report ("[N/A]") is None. Memory
    comes in MiB and leaves in bytes."""
    cells = [c.strip() for c in line.split(",")]
    if len(cells) != len(SMI_FIELDS) or not cells[0]:
        return None

    def num(text):
        try:
            v = float(text)
        except ValueError:
            return None
        return v if math.isfinite(v) else None

    used, total = num(cells[3]), num(cells[4])
    return {"name": cells[0], "temperature": num(cells[1]), "load": num(cells[2]),
            "vram_used": None if used is None else int(used * 1048576),
            "vram_total": None if total is None else int(total * 1048576),
            "power": num(cells[5]), "power_limit": num(cells[6]), "fan": num(cells[7]),
            "clock": num(cells[8]),
            "driver": cells[9] if cells[9] and not cells[9].startswith("[") else None}


def _read_gpu() -> dict | None:
    """The first card, or None. An nvidia-smi that hangs (a card off the bus
    can leave it stuck in the driver, deaf to a kill) is given up on after a
    bounded wait rather than waited for."""
    try:
        proc = subprocess.Popen(["nvidia-smi", "--query-gpu=" + ",".join(SMI_FIELDS),
                                 "--format=csv,noheader,nounits"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        out, _ = proc.communicate(timeout=4)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.communicate(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        return None
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    lines = (out or "").strip().splitlines()
    return parse_smi(lines[0]) if lines else None


def _read_system() -> dict:
    """The machine around the card: memory from /proc/meminfo, the load average."""
    info: dict = {"ram_total": None, "ram_free": None, "load": None, "cpus": os.cpu_count()}
    try:
        rows = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines()
                    if ":" in line)
        info["ram_total"] = int(rows["MemTotal"].split()[0]) * 1024
        info["ram_free"] = int(rows["MemAvailable"].split()[0]) * 1024
    except (OSError, KeyError, ValueError, IndexError):
        pass
    try:
        info["load"] = round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        pass
    return info


class Rig:
    """The card and the machine, read at most once every `fresh` seconds
    however many pages ask: nvidia-smi takes a moment, and one answer serves
    every open tab. One asker reads at a time and the lock is not held while
    it does: the others get the last answer, so a read that hangs costs one
    thread and never the rest."""

    def __init__(self, fresh: float = 2.0, gpu=_read_gpu, system=_read_system):
        self.fresh, self._gpu, self._system = fresh, gpu, system
        self.lock = threading.Lock()
        self.at, self.last, self.busy = 0.0, None, False

    def read(self) -> dict:
        with self.lock:
            if self.busy or (self.last is not None and time.monotonic() - self.at < self.fresh):
                return self.last or {"gpu": None, "system": None, "time": time.time()}
            self.busy = True
        now = None
        try:
            now = {"gpu": self._gpu(), "system": self._system(), "time": time.time()}
        finally:
            with self.lock:
                if now is not None:
                    self.last, self.at = now, time.monotonic()
                self.busy = False
        return now


def job_stats(store: Store, presets: "Presets", now: float | None = None) -> dict:
    """Everything the metrics page shows, worked out from the jobs in memory.

    A job's time is `seconds_taken`: from the moment the worker took it to the
    finished file, so it includes loading the model when the card held another
    one. Those jobs are counted, and also told apart ("switch": the job that
    ran before it, finished or not, was of the other kind or another model),
    so the cost of a switch shows. Values that are not what the service
    itself writes (a record edited by hand) are passed over, never fatal."""
    now = time.time() if now is None else now
    jobs = store.all()
    kinds = ("video", "image")
    storage = {k: {"made": 0, "rest": 0, "jobs": 0} for k in kinds}
    counts = {k: {} for k in kinds}
    spent = {k: 0.0 for k in kinds}
    waits, footage = [], 0.0
    groups = {k: {} for k in kinds}
    models, per_preset = {}, {}
    days = {}
    timed = {}                                      # id -> the settings and time of a finished job
    last = 0.0
    recent = 0
    enhanced = {k: {"n": 0, "bytes": 0, "times": {}} for k in kinds}
    put_away = {"n": 0, "bytes": 0}                 # archived results: still counted, shown apart
    for j in jobs:
        k, p = job_kind(j), j["params"]
        size = store.size(j)
        storage[k]["made"] += size["made"]
        storage[k]["rest"] += size["rest"]
        t = _num(j.get("seconds_taken"))
        if not j.get("enhances"):
            storage[k]["own"] = storage[k].get("own", 0) + size["made"]
        if j.get("enhances"):
            # An enhanced version of a result: its bytes count toward its kind,
            # but it is not a result of its own, and its time is another model's.
            enhanced[k]["bytes"] += size["made"] + size["rest"]
            if j["status"] == "done" and is_sequence(j):
                enhanced[k]["n"] += 1               # one enhanced sequence: its time is its parts'
            elif j["status"] == "done" and t is not None and t > 0:
                enhanced[k]["n"] += not j.get("for_seq")   # a part enhanced for a sequence is timed, not counted
                f = _num(p.get("frames")) if k == "video" else None
                enhanced[k]["times"].setdefault(int(f) if f and f > 0 else None, []).append(t)
            continue
        part, whole = bool(j.get("part_of")), is_sequence(j)
        if part:
            # A part of a sequence is a render like any other (its time counts
            # below), but the result on show is the sequence.
            pass
        else:
            storage[k]["jobs"] += 1
        # A picture brought in from outside is a result on show, but the rig did not make it.
        made_here = j.get("source") != "upload"
        if not part:
            counts[k]["uploaded" if not made_here else j["status"]] = counts[k].get(
                "uploaded" if not made_here else j["status"], 0) + 1
        if j.get("archived"):
            put_away["n"] += 1
            put_away["bytes"] += size["made"] + size["rest"]
        if whole:
            continue                                # its time and footage are its parts'
        if j["status"] != "done" or t is None or t <= 0:
            continue
        steps, frames = _num(p.get("steps")), _num(p.get("frames")) if k == "video" else None
        steps = int(steps) if steps and steps > 0 else None
        frames = int(frames) if frames and frames > 0 else None
        width, height = _num(p.get("width")) or 0, _num(p.get("height")) or 0
        created, started, finished = _num(j.get("created")), _num(j.get("started")), _num(j.get("finished"))
        spent[k] += t
        if started is not None and created is not None and not (part and (j.get("part") or 0) > 1):
            waits.append(max(0.0, started - created))   # a later part waits for the part before it, not in the queue
        if frames:
            footage += frames / wf.FPS
        turbo = bool(p.get("turbo")) if k == "image" else False
        key = (frames, steps) if k == "video" else (steps, turbo)
        g = groups[k].setdefault(key, {"times": [], "pixels": 0.0})
        g["times"].append(t)
        g["pixels"] += width * height
        model = str(p.get("model") or "")
        models.setdefault((k, model), []).append(t)
        timed[j["id"]] = ((k, model, width, height, frames, steps, turbo), t)
        if isinstance(j.get("preset"), str) and not part:
            per_preset[j["preset"]] = per_preset.get(j["preset"], 0) + 1
        when = finished if finished is not None else created
        if when is not None:
            last = max(last, when)
            recent += when >= now - 86400
            try:
                day = time.strftime("%Y-%m-%d", time.localtime(when))
            except (OverflowError, OSError, ValueError):
                day = None
            if day:
                d = days.setdefault(day, {"day": day, "video": 0, "image": 0, "seconds": 0.0})
                d[k] += 1
                d["seconds"] = round(d["seconds"] + t, 1)

    # Which jobs paid for a model load: the job the worker ran before (whatever
    # became of it) was of the other kind, or used another model file. The
    # first job on record has no job before it and is counted on neither side.
    ran = sorted((j for j in jobs if _num(j.get("started")) is not None),
                 key=lambda j: (j["started"], j["id"]))
    warm, cold = {}, {k: [] for k in kinds}
    for before, j in zip(ran, ran[1:]):
        if j["id"] not in timed:
            continue
        same, t = timed[j["id"]]
        switched = (job_kind(before) != same[0]
                    or str(before["params"].get("model") or "") != same[1])
        if switched:
            cold[same[0]].append((same, t))
        else:
            warm.setdefault(same, []).append(t)

    def rows(kind: str) -> list[dict]:
        out = []
        for key, g in groups[kind].items():
            row = _spread(g["times"])
            steps = key[1] if kind == "video" else key[0]
            row["steps"] = steps
            row["per_step"] = round(row["mean"] / steps, 2) if steps else None
            row["megapixels"] = round(g["pixels"] / row["n"] / 1e6, 2)
            if kind == "video":
                row["frames"] = key[0]
                row["seconds"] = round(key[0] / wf.FPS, 1) if key[0] else None
            else:
                row["turbo"] = key[1]
            out.append(row)
        return sorted(out, key=lambda r: ((r.get("frames") or 0), r["steps"] or 0, r.get("turbo", False)))

    def switch_cost(kind: str) -> dict | None:
        """How much longer a job took right after a switch, against the mean
        of the very same settings (model, size, length, steps) run without one."""
        extra = [t - statistics.fmean(warm[same]) for same, t in cold[kind] if same in warm]
        return {"n": len(extra), "seconds": round(statistics.fmean(extra), 1)} if extra else None

    try:
        disk = shutil.disk_usage(store.root)
        disk = {"total": disk.total, "free": disk.free}
    except OSError:
        disk = None
    total = {k: storage[k]["made"] + storage[k]["rest"] for k in kinds}
    finished = sum(sum(c.get(x, 0) for x in ("done", "failed")) for c in counts.values())
    ok = sum(c.get("done", 0) for c in counts.values())
    names = {p["id"]: p["name"] for p in presets.all()}
    top = sorted(per_preset.items(), key=lambda kv: -kv[1])
    return {
        "updated": now,
        "storage": {"bytes": total["video"] + total["image"], "video": total["video"],
                    "image": total["image"],
                    "made": storage["video"]["made"] + storage["image"]["made"],
                    "rest": storage["video"]["rest"] + storage["image"]["rest"],
                    # what the results themselves weigh, their enhanced versions left out
                    "results": {k: storage[k].get("own", 0) for k in kinds},
                    "disk": disk},
        "counts": {k: dict(counts[k], total=storage[k]["jobs"]) for k in kinds},
        "success": round(ok / finished, 4) if finished else None,
        "render_seconds": {"video": round(spent["video"], 1), "image": round(spent["image"], 1)},
        "footage_seconds": round(footage, 1),
        "wait": _spread(waits) if waits else None,
        "last_finished": last or None,
        "last_24h": recent,
        "images": rows("image"),
        "videos": rows("video"),
        "switch": {k: switch_cost(k) for k in kinds},
        "archived": put_away,
        "enhanced": {k: {"n": enhanced[k]["n"], "bytes": enhanced[k]["bytes"],
                         "rows": sorted((dict(_spread(times), frames=f,
                                              seconds=round(f / wf.FPS, 1) if f else None)
                                         for f, times in enhanced[k]["times"].items()),
                                        key=lambda r: r["frames"] or 0)}
                     for k in kinds},
        "models": sorted(({"kind": k, "model": m, **_spread(t)} for (k, m), t in models.items()),
                         key=lambda r: (r["kind"], -r["n"])),
        "presets": [{"id": pid, "name": names[pid], "n": n} for pid, n in top if pid in names][:8],
        "days": sorted(days.values(), key=lambda d: d["day"])[-14:],
    }


class _Stopped(Exception):
    """The worker's own thread was asked to stop while it waited on the engine."""


class Worker(threading.Thread):
    """Runs queued jobs oldest first, one at a time: the card holds one model."""

    def __init__(self, cfg: Settings, store: Store, engine: Engine) -> None:
        super().__init__(daemon=True, name="beast-video-worker")
        self.cfg, self.store, self.engine = cfg, store, engine
        self.wake = threading.Event()
        self.cancel: set[str] = set()
        self.running: str | None = None
        self.stopping = False
        self._halt = threading.Event()              # set by stop(): cuts the backoff after a failed turn short
        self.family: str | None = None             # the models the engine last loaded for us
        self.seq: tuple[str, int, int] | None = None   # the sequence, part and part count being rendered
        self.join = lambda clips, dest: ch.join(clips, dest, cfg.ffmpeg, cfg.ffprobe)

    def tidy(self, job_id: str | None = None) -> int:
        """Delete the engine's copies of one job's files, or of every job's.

        The clip and the pictures that count are in the job folder. Only files
        this service named are touched: beast-video-<id>-first.* in the
        engine's input folder, <id>_<n>_.* under beast-video/ in its output.
        """
        one = re.escape(job_id) if job_id else JOB_ID_SHAPE
        gone = 0
        for root, shape in ((self.cfg.engine_input, rf"^beast-video-{one}-(first|last|source)\.\w+$"),
                            (self.cfg.engine_output and os.path.join(self.cfg.engine_output, "beast-video"),
                             rf"^{one}(-tail)?_\d+_\.\w+$")):
            if not root or not os.path.isdir(root):
                continue
            for entry in os.scandir(root):
                if re.match(shape, entry.name) and entry.is_file(follow_symlinks=False):
                    try:
                        os.unlink(entry.path)
                        gone += 1
                    except OSError:
                        pass
        return gone

    def recover(self) -> None:
        """A job that was running when the service stopped did not finish."""
        self.tidy()
        every = self.store.all()
        ids = {j["id"] for j in every}
        for job in every:
            if job.get("enhances") and job["enhances"] not in ids:
                self.store.delete(job["id"])        # an enhancement whose original is gone has no card to show on
                continue
            parent = job.get("part_of")
            if parent and parent not in ids:
                # A part whose sequence is gone has no card either. Gone means its
                # folder is: a record that merely cannot be read (edited by hand)
                # must not cost hours of rendered parts.
                if not (isinstance(parent, str) and JOB_ID_RE.match(parent)
                        and (self.store.root / parent).is_dir()):
                    self.store.delete(job["id"])
                    continue
            if job.get("status") == "running" and not is_sequence(job):
                self.store.update(job["id"], status="failed", finished=time.time(),
                                  error="the service restarted while this clip was rendering")
                self.settle(job["id"])

    def run(self) -> None:
        self._halt.clear()                          # a run started again after stop() backs off as before
        while not self.stopping:
            try:
                self._turn()
            except Exception:  # noqa: BLE001 — the queue must outlive anything a turn throws
                self._halt.wait(2.0)

    def stop(self, timeout: float = 10.0) -> bool:
        """End the worker's thread and wait for it; True once it has ended.

        A clip it is waiting on is interrupted in the engine and its record is
        left as it was, running: recover() on the next start marks it failed,
        as after any restart. Turns driven by hand (``_turn()``) on another
        thread are not affected.
        """
        self.stopping = True
        self._halt.set()
        self.wake.set()
        if self.is_alive() and threading.current_thread() is not self:
            threading.Thread.join(self, timeout)   # self.join is the clip joiner, not the thread's
        return not self.is_alive()

    def _turn(self) -> None:
        every = self.store.all()
        by_id = {j["id"]: j for j in every}
        for seq in every:
            if is_sequence(seq) and seq.get("status") in ("queued", "running"):
                parts = [by_id.get(i) for i in seq["sequence"]["parts"]]
                if all(p and p.get("status") == "done" for p in parts):
                    self.finish(seq, parts)         # its parts are all in: join them
                    return                          # a join takes a while: read the queue afresh
                if not any(p and (p.get("status") == "running" or (
                        p.get("status") == "queued" and self._ready(p, by_id))) for p in parts):
                    self.stalled(seq["id"])
        waiting = [j for j in every if j.get("status") == "queued" and self._ready(j, by_id)]
        job = min(waiting, key=lambda j: (j.get("created") or 0, j["id"])) if waiting else None
        if job is None:
            self.wake.wait(2.0)
            self.wake.clear()
            return
        self.running = job["id"]
        try:
            self.render(job)
        except _Stopped:
            pass                                    # left running: recover() settles it on the next start
        except Exception as e:  # noqa: BLE001 — one bad job must not stop the queue
            self._fail(job["id"], str(e)[:600] or e.__class__.__name__)
        finally:
            try:
                self.tidy(job["id"])
            except Exception:  # noqa: BLE001
                pass
            self.cancel.discard(job["id"])
            self.running = None
            self.seq = None
            try:
                self.settle(job["id"])
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def _ready(job: dict, by_id: dict) -> bool:
        """Whether a waiting job may run now. A sequence never runs itself; a
        part runs once the part before it is done."""
        if is_sequence(job):
            return False
        if job.get("after") and (by_id.get(job["after"]) or {}).get("status") != "done":
            return False                            # an enhancement anchored to the part before it
        if not job.get("part_of"):
            return True
        seq, k = by_id.get(job["part_of"]), job.get("part")
        if not seq or not is_sequence(seq) or not isinstance(k, int):
            return False
        ids = seq["sequence"]["parts"]
        if not 1 <= k <= len(ids) or ids[k - 1] != job["id"]:
            return False
        return k == 1 or (by_id.get(ids[k - 2]) or {}).get("status") == "done"

    def stalled(self, sid: str) -> None:
        """End a sequence that nothing can carry on: it is waiting or running,
        yet no part of it is rendering or free to run (a Stop that landed as a
        part was being saved, a stop of the service between a part failing
        and its sequence hearing of it). Its waiting parts are held, and it
        ends failed when a part failed or is gone, stopped otherwise."""
        with self.store.lock:
            seq = self.store.load(sid)
            if not seq or not is_sequence(seq) or seq.get("status") not in ("queued", "running"):
                return
            ids = seq["sequence"]["parts"]
            parts = [self.store.load(i) for i in ids]
            by_id = {p["id"]: p for p in parts if p}
            by_id[sid] = seq
            if all(p and p.get("status") == "done" for p in parts) or any(
                    p and (p.get("status") == "running" or (
                        p.get("status") == "queued" and self._ready(p, by_id))) for p in parts):
                return                              # it moved on since the queue was read
            bad = next((i for i, p in enumerate(parts, 1)
                        if p is None or p.get("status") == "failed"), 0)
            for p in parts:                         # its own: the video a follow-up follows is not
                if p and p.get("status") == "queued" and sid in (p.get("part_of"), p.get("for_seq")):
                    self.store.update(p["id"], status="held")
            why = None
            if bad:
                p = parts[bad - 1]
                why = f"part {bad} of {len(ids)}: " + ((p.get("error") or "failed") if p else "is gone")
            self.store.update(sid, status="failed" if bad else "cancelled", finished=time.time(),
                              phase=None, error=why)

    def settle(self, part_id: str) -> None:
        """After a part ends: tell its sequence. A part that failed or was
        stopped ends the sequence there; the parts after it are held, not run,
        and the ones before it are kept for a redo from that part."""
        job = self.store.load(part_id)
        if not job or not job.get("part_of"):
            return
        with self.store.lock:
            seq = self.store.load(job["part_of"])
            if not seq or not is_sequence(seq):
                return
            ids = seq["sequence"]["parts"]
            k, n = job.get("part"), len(ids)
            if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= n or ids[k - 1] != part_id:
                return                              # a record edited by hand: not this sequence's part
            if job["status"] in ("failed", "cancelled"):
                for later in ids[k:]:
                    one = self.store.load(later)
                    if one and one.get("status") == "queued":
                        self.store.update(later, status="held")
                self.store.update(seq["id"], status=job["status"], finished=time.time(), phase=None,
                                  error=(f"part {k} of {n}: {job.get('error') or 'failed'}"
                                         if job["status"] == "failed" else None))
            elif job["status"] == "done" and seq.get("status") in ("queued", "running"):
                self.store.update(seq["id"], status="running", progress=round(k / n, 3),
                                  phase=(f"part {k + 1} of {n}: waiting" if k < n
                                         else "joining the parts"))

    def finish(self, seq: dict, parts: list[dict]) -> None:
        """Join a sequence's finished parts into its clip."""
        sid = seq["id"]
        if self.store.update(sid, status="running", phase="joining the parts", progress=0.99) is None:
            return
        began = time.time()
        clip = self.store.dir(sid) / "clip.mp4"
        made = self.store.dir(sid) / "clip.joined.mp4"
        stamp = [(p["id"], p.get("finished")) for p in parts]
        try:
            # The clips themselves, not a clip already joined from them: a follow-up
            # of a follow-up is one encode away from its parts, however long the chain.
            self.join([self.store.dir(i) / "clip.mp4" for p in parts
                       for i in self.store.leaves(p["id"])], made)
        except Exception as e:  # noqa: BLE001 — whatever the join threw, the sequence must not stay "running"
            made.unlink(missing_ok=True)
            self._fail(sid, f"joining the parts: {str(e)[:500] or e.__class__.__name__}")
            return
        with self.store.lock:
            # The join took a while. A Stop, a redo or a delete since then wins:
            # what was joined is no longer what the sequence is.
            now = self.store.load(sid)
            same = now and is_sequence(now) and now.get("status") == "running" and stamp == [
                (p["id"], p.get("finished")) if p and p.get("status") == "done" else None
                for p in (self.store.load(i) for i in now["sequence"]["parts"])]
            if not same:
                made.unlink(missing_ok=True)
                return
            os.replace(made, clip)
        done = time.time()
        # An enhanced sequence took what was made for it: a part used again cost it nothing.
        mine = [p for p in parts if sid in (p.get("part_of"), p.get("for_seq"))]
        took = sum(_num(p.get("seconds_taken")) or 0.0 for p in mine) + (done - began)
        first = min((_num(p.get("started")) or done for p in mine), default=began)
        self.store.update(sid, status="done", finished=done, phase=None, progress=1.0, error=None,
                          started=first, seconds_taken=round(took, 1), bytes=clip.stat().st_size)
        if seq.get("enhances"):
            self.store.drop_unlisted(seq["enhances"])

    def _enhance_base(self, job: dict) -> str:
        """The base an enhancement runs on. A record from before 2026-11-28 has
        none: "uncensored" was then the only base, so that is what it meant. A
        base that is not configured (a hand-edited record) is refused, never
        quietly swapped for another model."""
        name = job["params"].get("base") or "uncensored"
        if name not in self.cfg.enhance_bases:
            raise EngineError(f"unknown enhance base {str(name)[:40]!r}: this server has "
                              + ", ".join(sorted(self.cfg.enhance_bases)))
        return name

    def _enhance_graph(self, job: dict, image: bool) -> dict:
        """The graph that enhances the original's file (agents/video/enhance.py)."""
        jid = job["id"]
        src = self.store.dir(job["enhances"]) / ("image.png" if image else "clip.mp4")
        if not src.is_file():
            raise EngineError("the original is gone, so there is nothing to enhance")
        name = self.engine.upload_image(src, f"beast-video-{jid}-source{src.suffix}")
        base = self.cfg.enhance_bases[self._enhance_base(job)]
        crisp = job["params"].get("decoder") == "crisp"
        anchor = None
        before = job["params"].get("anchor")
        if before and not image:
            frame = self._tail_of(before, self.store.dir(jid)) if isinstance(before, str) and JOB_ID_RE.match(before) else None
            if frame is None:
                raise EngineError("the part before this one left no enhanced frame to carry on from")
            anchor = self.engine.upload_image(frame, f"beast-video-{jid}-first{frame.suffix}")
        return en.build("image" if image else "video", name, job["params"],
                        vae=self.cfg.enhance_vae_crisp if crisp else self.cfg.enhance_vae, **base,
                        lora=self.cfg.enhance_lora_image if image else self.cfg.enhance_lora_video,
                        fps=float(wf.FPS), prefix=f"beast-video/{jid}", anchor=anchor,
                        tail_prefix=f"beast-video/{jid}-tail" if job.get("for_seq") and not image else None)

    def _fail(self, jid: str, why: str) -> None:
        """Mark a job failed. When even that cannot be written (a full drive),
        mark it in memory, so the queue moves on and does not take it again."""
        try:
            self.store.update(jid, status="failed", finished=time.time(), error=why, phase=None)
        except Exception:  # noqa: BLE001
            with self.store.lock:
                job = self.store.jobs.get(jid)
                if job is not None:
                    job.update(status="failed", finished=time.time(),
                               error=why + " (and the record could not be written: is the drive full?)")

    def render(self, job: dict) -> None:
        jid, d = job["id"], self.store.dir(job["id"])
        if jid in self.cancel:
            self.store.update(jid, status="cancelled", finished=time.time())
            return
        started = time.time()
        with self.store.lock:
            if job.get("part_of") or job.get("after"):
                # Its turn, by the store as it is now and not as the queue was read: a
                # redo may have put the part before it back in the queue since.
                fresh = {j["id"]: j for j in self.store.all()}
                if not self._ready(fresh.get(jid) or {}, fresh):
                    return
            if self.store.claim(jid, status="running", started=started, phase="loading the model",
                                progress=0.0) is None:
                return                              # deleted or stopped while it waited
        if self.engine.alive() is None:
            raise EngineError("the video engine is not running on the rig (scripts/video.sh up)")
        image = job_kind(job) == "image"
        if job.get("enhances"):
            whole = self.store.load(job["for_seq"]) if isinstance(job.get("for_seq"), str) and JOB_ID_RE.match(
                job["for_seq"]) else None
            if whole and is_sequence(whole) and jid in whole["sequence"]["parts"]:
                # One part of a sequence being enhanced: its progress is the whole's.
                k, n = whole["sequence"]["parts"].index(jid) + 1, len(whole["sequence"]["parts"])
                self.seq = (whole["id"], k, n)
                self.store.update(whole["id"], status="running", error=None,
                                  started=whole.get("started") or started,
                                  phase=f"part {k} of {n}: loading the model",
                                  progress=round((k - 1) / n, 3))
            graph = self._enhance_graph(job, image)
        else:
            params = dict(job["params"])
            first = last = None
            for key, src in self._frames(job, d).items():
                if src is not None:
                    name = self.engine.upload_image(src, f"beast-video-{jid}-{key}{src.suffix}")
                    first, last = (name, last) if key == "first" else (first, name)
            image = job_kind(job) == "image"
            if image:
                graph = im.build(params, text_encoder=self.cfg.image_text_encoder,
                                 vae=self.cfg.image_vae, turbo_lora=self.cfg.image_turbo,
                                 refs=[n for n in (first, last) if n], prefix=f"beast-video/{jid}")
            else:
                graph = wf.build(params, text_encoder=self.cfg.text_encoder,
                                 video_vae=self.cfg.video_vae, audio_vae=self.cfg.audio_vae,
                                 first_frame=first, last_frame=last, prefix=f"beast-video/{jid}",
                                 tail_prefix=f"beast-video/{jid}-tail" if job.get("part_of") else None)
        # One family of models in the engine's memory at a time (see Engine.release),
        # and only now that the job is sure to run: a job that failed above has
        # cost the loaded model nothing.
        family = (f"enhance:{self._enhance_base(job)}" if job.get("enhances")
                  else f"{'image' if image else 'video'}:{job['params'].get('model')}")
        if family != self.family:
            release = getattr(self.engine, "release", None)
            if release:
                release()
            self.family = family
        client_id = secrets.token_hex(8)
        stream = self.engine.progress_stream(client_id)
        try:
            prompt_id = self.engine.submit(graph, client_id)
            self.store.update(jid, prompt_id=prompt_id)
            result = self._wait(jid, prompt_id, stream, image)
        finally:
            if stream is not None:
                stream.close()
        if result is None:
            self.store.update(jid, status="cancelled", finished=time.time(), phase=None)
            return
        ref = None
        for out in (result.get("outputs") or {}).values():
            for group in out.values():
                for item in group if isinstance(group, list) else []:
                    if isinstance(item, dict) and str(item.get("filename", "")).endswith(
                            ".png" if image else ".mp4"):
                        ref = item
        if ref is None:
            raise EngineError("the engine finished without producing a "
                              + ("picture" if image else "clip"))
        self.store.update(jid, phase="saving the picture" if image else "saving the clip")
        clip = d / ("image.png" if image else "clip.mp4")
        self.engine.fetch(ref, clip)
        if job.get("part_of") or (job.get("for_seq") and not image):
            # The frame the next part starts on (or, enhanced, is anchored to):
            # the decoder's own, when the engine handed one over; out of the
            # clip when it did not.
            tail = None
            for item in ((result.get("outputs") or {}).get("tail") or {}).get("images") or []:
                if isinstance(item, dict) and str(item.get("filename", "")).endswith(".png"):
                    tail = item
            if tail is not None:
                self.engine.fetch(tail, d / "tail.png")
                if job.get("tail_note"):                 # an earlier run's fallback
                    self.store.update(jid, tail_note=None)
            else:
                # Not silent: the frame out of the mp4 carries the codec's
                # damage into the seam, which the decoder's own avoids.
                ch.last_frame(clip, d / "tail.png", self.cfg.ffmpeg)
                note = "taken from the finished clip: the engine returned no decoder frame"
                print(f"beast-diffusion: job {jid}: last frame {note}", file=sys.stderr, flush=True)
                self.store.update(jid, tail_note=note)
        done = time.time()
        self.store.update(jid, status="done", finished=done, phase=None, progress=1.0,
                          seconds_taken=round(done - started, 1), bytes=clip.stat().st_size)

    def _frames(self, job: dict, d: Path) -> dict:
        """The pictures a clip starts and ends on, as files: {"first": path or
        None, "last": ...}. A job's own are in its folder. A part of a
        sequence starts on the last frame of the part before it; the
        sequence's own first picture goes to part 1 and its last to the last
        part. Sets self.seq for a part, so progress reaches the sequence."""
        out: dict = {"first": None, "last": None}
        holder, wanted, own = job, {"first", "last"}, d
        if job.get("part_of"):
            seq = self.store.load(job["part_of"])
            if not seq or not is_sequence(seq):
                raise EngineError("the sequence this part belongs to is gone")
            ids = seq["sequence"]["parts"]
            k, n = job.get("part") or 0, len(ids)
            self.seq = (seq["id"], k, n)
            self.store.update(seq["id"], status="running", error=None,
                              started=seq.get("started") or time.time(),
                              phase=f"part {k} of {n}: loading the model",
                              progress=round((k - 1) / n, 3))
            holder, d = seq, self.store.dir(seq["id"])
            wanted = ({"first"} if k == 1 else set()) | ({"last"} if k == n else set())
            if k > 1:
                out["first"] = self._tail_of(ids[k - 2], own)
                if out["first"] is None:
                    raise EngineError(f"part {k - 1} left no last frame to start from; redo from part {k - 1}")
        for key in sorted(wanted):
            if holder.get(f"has_{key}"):
                src = next(d.glob(f"{key}.*"), None)
                if src is None:
                    raise EngineError(f"the {key} frame is missing from the job folder")
                out[key] = src
        return out

    def _tail_of(self, job_id: str, into: Path) -> Path | None:
        """The last frame of a finished result, as a file: the one the engine
        saved for it (a part of a sequence), its last part's (a sequence), or,
        for a clip made on its own, the frame cut out of the clip into `into`.
        None when there is nothing to cut it from."""
        last = self.store.leaves(job_id)[-1]
        tail = self.store.dir(last) / "tail.png"
        if tail.is_file():
            return tail
        clip = self.store.dir(last) / "clip.mp4"
        if not clip.is_file():
            clip = self.store.dir(job_id) / "clip.mp4"  # its own joined file ends on the same frame
        if not clip.is_file():
            return None
        ch.last_frame(clip, into / "start.png", self.cfg.ffmpeg)
        return into / "start.png"

    #: what the user reads while a node runs
    PHASES = {"clip": "reading the prompt", "cond": "reading the prompt and the picture",
              "neg": "reading the prompt", "unet": "loading the model",
              "sample": "rendering", "frames": "decoding the frames",
              "audio": "decoding the sound", "video": "writing the clip",
              "save": "writing the clip", "tailpick": "writing the clip", "tail": "writing the clip",
              # beast-diffusion's graph (agents/video/image.py); "save" is relabelled below
              "lora": "loading the model", "cache": "loading the model",
              # an enhancement's graph (agents/video/enhance.py)
              "distill": "loading the model", "src": "reading the original",
              "pixels": "reading the original", "fit": "reading the original",
              "guide": "reading the original", "crop": "decoding the frames",
              "ref1": "reading the pictures", "ref2": "reading the pictures",
              "decode": "decoding the picture"}

    def _wait(self, jid: str, prompt_id: str, stream, image: bool = False) -> dict | None:
        """Block until the engine finishes this prompt. None means cancelled."""
        last_poll = last_save = 0.0
        phase, progress = "loading the model", 0.0
        unknown = 0                                 # checks in a row where the engine did not know the job
        while True:
            if jid in self.cancel:
                self.engine.interrupt()
                return None
            if self.stopping and threading.current_thread() is self:
                self.engine.interrupt()             # the service is stopping: the card is not to keep rendering
                raise _Stopped()
            msg = None
            if stream is not None:
                try:
                    msg = stream.read()
                except OSError:
                    stream = None
            else:
                time.sleep(1.0)
            if msg:
                data = msg.get("data") or {}
                if data.get("prompt_id") in (None, prompt_id):
                    if msg.get("type") == "executing" and data.get("node"):
                        phase = self.PHASES.get(str(data["node"]), phase)
                        if image and phase == "writing the clip":
                            phase = "writing the picture"
                    elif msg.get("type") == "progress" and data.get("max"):
                        if phase == "rendering":
                            progress = min(0.99, float(data["value"]) / float(data["max"]))
            now = time.time()
            if now - last_save > 1.0:
                if self.store.update(jid, phase=phase, progress=round(progress, 3)) is None:
                    self.engine.interrupt()         # the job was deleted under us
                    return None
                if self.seq:
                    sid, k, n = self.seq
                    self.store.update(sid, phase=f"part {k} of {n}: {phase}",
                                      progress=round((k - 1 + progress) / n, 3))
                last_save = now
            if now - last_poll > 2.0:
                last_poll = now
                hist = self.engine.history(prompt_id)
                if hist:
                    status = hist.get("status") or {}
                    if status.get("status_str") == "error":
                        why = "the engine failed while rendering"
                        for kind, detail in status.get("messages") or []:
                            if kind == "execution_error":
                                why = (f"{detail.get('exception_type', 'error')}: "
                                       f"{str(detail.get('exception_message', '')).strip()[:400]}")
                            elif kind == "execution_interrupted":
                                return None
                        raise EngineError(why)
                    if status.get("completed") or hist.get("outputs"):
                        return hist
                else:
                    # No result yet. An engine that restarted mid-render has no result
                    # and no such job either, and would be waited on for ever.
                    knows = getattr(self.engine, "knows", None)
                    unknown = unknown + 1 if knows and knows(prompt_id) is False else 0
                    if unknown >= 5:                # ten seconds of "never heard of it"
                        if self.engine.history(prompt_id):
                            continue                # it finished in between
                        raise EngineError("the engine lost this job while it was rendering "
                                          "(did it restart?)")


# --------------------------------------------------------------------------
# The web app.
# --------------------------------------------------------------------------

#: the routes that take uploaded pictures, and the most a request to one may carry:
#: two pictures (a first and a last frame) and the form fields beside them
UPLOAD_ROUTES = ("/api/jobs", "/api/sequences", "/api/enhance")
MAX_UPLOAD_BYTES = 2 * MAX_IMAGE_BYTES + 1024 * 1024
#: what a browser says of a request it sends from this service's own page
#: ("none": typed in the address bar, or a bookmark)
_OWN_FETCH = ("same-origin", "none")
_DEFAULT_PORT = {"http": "80", "https": "443"}


def _port_of(netloc: str, scheme: str = "") -> str:
    v = (netloc or "").strip().lower()
    tail = v[v.rfind("]") + 1:] if v.startswith("[") else v
    return tail.rsplit(":", 1)[1] if ":" in tail else _DEFAULT_PORT.get(scheme, "")


def same_origin(origin: str, host: str) -> bool:
    """True when an Origin header names the host (and port) the request was sent to.

    The port is compared only when Host carries one: a proxy in front
    (`tailscale serve`) may forward the name without it."""
    parts = urllib.parse.urlsplit((origin or "").strip())
    if parts.scheme not in _DEFAULT_PORT or not parts.netloc:
        return False                       # "null" (a sandboxed frame, a file:) is no origin
    if host_of(parts.netloc) != host_of(host) or not host_of(host):
        return False
    if ":" in (host or "")[(host or "").rfind("]") + 1:]:
        return _port_of(parts.netloc, parts.scheme) == _port_of(host)
    return True


def _guard(request: Request) -> Response | None:
    """The refusal for a request no route may see, or None.

    A write a browser sends for a page of another site: the service has no
    accounts, so a page anywhere could otherwise queue renders (a multipart
    form or a bodiless POST needs no CORS preflight) or stop them. Modern
    browsers say where a request comes from in Sec-Fetch-Site; older ones
    send Origin. A caller that sends neither is not a browser on another
    site (curl, a script, the tests) and passes: Host pinning and the
    tailnet policy keep those out. Then the uploads: Starlette spools a whole
    multipart body before a route runs, so its size is checked here, from
    Content-Length, first."""
    method = request.method.upper()
    if method in ("GET", "HEAD", "OPTIONS"):
        return None
    site = request.headers.get("sec-fetch-site", "").strip().lower()
    origin = request.headers.get("origin")
    if site and site not in _OWN_FETCH:
        return JSONResponse({"detail": "refused: this request came from another site's page"},
                            status_code=403)
    if not site and origin is not None and not same_origin(origin, request.headers.get("host", "")):
        return JSONResponse({"detail": "refused: this request came from another site's page"},
                            status_code=403)
    if method == "POST" and request.url.path in UPLOAD_ROUTES:
        length = request.headers.get("content-length")
        if length is None:
            return JSONResponse({"detail": "send the length of the upload (Content-Length)"},
                                status_code=411)
        try:
            n = int(length)
        except ValueError:
            return JSONResponse({"detail": "Content-Length is not a number"}, status_code=400)
        if n > MAX_UPLOAD_BYTES:
            return JSONResponse({"detail": f"the upload is larger than "
                                           f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB"},
                                status_code=413)
    return None


def create_app(cfg: Settings | None = None, engine: Engine | None = None,
               start_worker: bool = True, rig: "Rig | None" = None) -> FastAPI:
    cfg = cfg or Settings()
    rig = rig or Rig()
    store = Store(cfg.jobs)
    engine = engine or Engine(cfg.comfy)
    presets = Presets(cfg.data / "presets")
    page_settings = PageSettings(cfg.data / "settings.json")
    worker = Worker(cfg, store, engine)
    worker.recover()
    if start_worker:
        worker.start()

    app = FastAPI(title="beast-diffusion", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.worker, app.state.store, app.state.cfg = worker, store, cfg
    # Host pinning: a DNS-rebinding page arrives under a name of its own, and a
    # browser cannot forge Host. Off loopback (BEAST_VIDEO_BIND=tailnet) the
    # page is also dialled as a literal address, which rebinding cannot use.
    loopback = cfg.bind in ("127.0.0.1", "localhost", "::1")
    app.state.allowed_hosts = trusted_hosts(",".join((cfg.allowed_hosts, cfg.bind)))
    app.add_middleware(PinnedHostMiddleware, allowed_hosts=app.state.allowed_hosts,
                       allow_env="BEAST_VIDEO_ALLOWED_HOSTS", allow_ip_literals=not loopback)

    @app.middleware("http")
    async def _headers(request: Request, call_next):
        refused = _guard(request)
        resp = refused if refused is not None else await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        if not request.url.path.startswith("/files/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.get("/", response_class=HTMLResponse)
    def page():
        return HTMLResponse(PAGE.read_text(), headers={
            "Content-Security-Policy":
                "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                "script-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; "
                "media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'"})

    # The brand kit (agents/brand/, docs/BRAND.md): the icon and the two faces the page names,
    # from this origin so the page's CSP ('self') lets them load. The same bytes for everyone.
    def _brand_file(path: str, media: str):
        if not os.path.isfile(path):
            raise HTTPException(404, "no such file")
        return FileResponse(path, media_type=media,
                            headers={"Cache-Control": "public, max-age=604800"})

    @app.get("/favicon.svg")
    def favicon():
        return _brand_file(brand.FAVICON, "image/svg+xml")

    @app.api_route("/favicon.ico", methods=["GET", "HEAD"])
    def favicon_ico():
        """The page declares favicon.svg; a browser that asks here anyway gets a quiet 204."""
        return Response(status_code=204)

    @app.get("/fonts/{name}")
    def font(name: str):
        if name not in brand.FONTS:
            raise HTTPException(404, "no such file")
        return _brand_file(brand.FONTS[name], "font/woff2")

    @app.get("/api/config")
    def config():
        models = _offered(engine.models())
        stats = engine.alive()
        imodels, parts = image_state()
        gpu = None
        if stats and stats.get("devices"):
            dev = stats["devices"][0]
            gpu = {"name": dev.get("name"), "vram_total": dev.get("vram_total"),
                   "vram_free": dev.get("vram_free")}
        default = cfg.model if cfg.model in models else (models[0] if models else "")
        return {"engine": stats is not None, "gpu": gpu, "models": models,
                "default_model": default, "defaults": wf.DEFAULTS,
                "sizes": [{"label": s[0], "width": s[1], "height": s[2]} for s in wf.SIZE_PRESETS],
                "samplers": wf.SAMPLERS, "schedulers": wf.SCHEDULERS,
                "limits": {"min_seconds": wf.MIN_SECONDS, "max_seconds": wf.MAX_SECONDS,
                           "fps": wf.FPS, "size_step": wf.SIZE_STEP, "min_side": wf.MIN_SIDE,
                           "max_side": wf.MAX_SIDE, "max_pixels": wf.MAX_PIXELS,
                           "frame_step": wf.FRAME_STEP, "frame_base": wf.FRAME_BASE,
                           "min_parts": ch.MIN_PARTS, "max_parts": ch.MAX_PARTS,
                           "max_seed": vp.MAX_SEED,
                           "max_image_mb": MAX_IMAGE_BYTES // (1024 * 1024)},
                "enhance_options": {"video_sides": list(en.VIDEO_SIDES),
                                    "image_sides": list(en.IMAGE_SIDES),
                                    "samplers": list(en.SAMPLERS),
                                    "min_steps": en.MIN_STEPS, "max_steps": en.MAX_STEPS},
                "image": {
                    "models": imodels,
                    "default_model": cfg.image_model if cfg.image_model in imodels
                    else (imodels[0] if imodels else ""),
                    "missing": parts["missing"], "turbo": parts["turbo"],
                    "defaults": im.DEFAULTS, "standard": im.STANDARD, "turbo_settings": im.TURBO,
                    "sizes": [{"label": s[0], "width": s[1], "height": s[2]}
                              for s in im.SIZE_PRESETS],
                    "samplers": im.SAMPLERS, "schedulers": im.SCHEDULERS,
                    "limits": {"size_step": im.SIZE_STEP, "min_side": im.MIN_SIDE,
                               "max_side": im.MAX_SIDE, "max_pixels": im.MAX_PIXELS,
                               "fit_pixels": im.FIT_PIXELS, "max_refs": im.MAX_REFS}},
                "enhance": enhance_state()}

    def _offered(models: list[str]) -> list[str]:
        """The video models to offer: not an enhancer's base, whatever its name."""
        bases = {b["model"] for b in cfg.enhance_bases.values()}
        return [m for m in models if m not in bases]

    def enhance_state() -> dict:
        """Whether a clip and a picture can be enhanced, and what is missing if not."""
        parts = getattr(engine, "enhance_parts", None)
        have = parts() if parts else None
        if not have:
            return dict({k: {"ready": False, "missing": ["the enhancer's files"]} for k in ("video", "image")},
                        base=page_settings.load()["enhance_base"],
                        bases={b: {"video": False, "image": False} for b in cfg.enhance_bases},
                        decoders={"soft": False, "crisp": False})
        chosen = page_settings.load()["enhance_base"]
        loras = {"video": cfg.enhance_lora_video, "image": cfg.enhance_lora_image}
        vaes = {"soft": cfg.enhance_vae, "crisp": cfg.enhance_vae_crisp}
        out = {"base": chosen,
               # a base is there for a kind when its own files and that kind's LoRA are
               "bases": {b: {k: not _lacking(have, b, k, None) for k in loras} for b in cfg.enhance_bases},
               "decoders": {d: name in have["vaes"] for d, name in vaes.items()}}
        for kind in loras:
            missing = _lacking(have, chosen, kind, "soft")
            out[kind] = {"ready": not missing, "missing": missing}
        return out

    def _lacking(have: dict, base: str, kind: str, decoder: str | None) -> list[str]:
        """The files an enhancement of this kind on this base would not find.
        With a decoder named, that decoder's file too: exactly what one job needs."""
        b = cfg.enhance_bases[base]
        need = [("models", b["model"]), ("text_encoders", b["text_encoder"]), ("loras", b["distill_lora"]),
                ("loras", cfg.enhance_lora_image if kind == "image" else cfg.enhance_lora_video)]
        if decoder:
            need.append(("vaes", cfg.enhance_vae_crisp if decoder == "crisp" else cfg.enhance_vae))
        return [name for where, name in need if name and name not in have[where]]

    def with_enhanced(found: list[dict], every: list[dict]) -> list[dict]:
        """Each job as the page sees it, carrying its enhancements, newest
        first, and a sequence its parts, in order."""
        kids: dict[str, list[dict]] = {}
        by_id = {}
        busy = any(j.get("status") in ("queued", "running") for j in every)
        eta = estimates(every) if busy else {}

        def seen(j: dict) -> dict:
            return dict(public(j), **eta.get(j["id"], {}))

        for j in every:                                        # newest first
            by_id[j["id"]] = j
            if j.get("enhances") and not j.get("for_seq"):     # not a part enhanced for a sequence: that is the sequence's
                kids.setdefault(j["enhances"], []).append(seen(j))
        out = []
        for j in found:
            one = dict(seen(j), enhanced=kids.get(j["id"], []))
            if is_sequence(j):
                one["parts"] = [seen(by_id[i]) if i in by_id else None
                                for i in j["sequence"]["parts"]]
                if j.get("continues"):
                    one["clips"] = len(store.leaves(j["id"]))
                one["words"] = _words(j, by_id)
            out.append(one)
        return out

    def _active(every: list[dict]) -> int:
        """Renders waiting or running, and joins still to come: a sequence
        counts once, and only while none of its parts does (its parts are all
        in and the join has not been written)."""
        live = {j["id"] for j in every if j.get("status") in ("queued", "running")}
        n = 0
        for j in every:
            if j["id"] not in live:
                continue
            if not is_sequence(j) or not any(i in live for i in j["sequence"]["parts"]):
                n += 1
        return n

    def _words(j: dict, by_id: dict) -> list[dict]:
        """A sequence's prompts, one per clip, in order: the ones written down
        when it was made (they outlast a deleted or redone earlier video), or,
        for a record from before that, read from its clips as they are now."""
        kept = j.get("words")
        if isinstance(kept, list) and kept and all(isinstance(w, dict) for w in kept):
            return kept
        return [clip_words(by_id[i]) for i in store.leaves(j["id"]) if i in by_id]

    def _queue_eta(every: list[dict]) -> int | None:
        """Seconds until everything waiting or running is done; None when
        nothing is, or when any of it has no estimate."""
        live = [j for j in every if j.get("status") in ("queued", "running") and not is_sequence(j)]
        if not live:
            return None
        eta = estimates(every)
        if any(j["id"] not in eta for j in live):
            return None
        return max(eta[j["id"]]["eta_seconds"] for j in live)

    def _waiting(every: list[dict]) -> int:
        """Renders waiting their turn. A sequence is its parts, not one more."""
        return sum(1 for j in every if j.get("status") == "queued" and not is_sequence(j))

    def image_state() -> tuple[list[str], dict]:
        """The image denoisers on the rig, and what else the mode needs."""
        imodels = engine.image_models()
        have = engine.image_parts()
        missing = []
        if not imodels:
            missing.append("an image model")
        if cfg.image_text_encoder not in have["text_encoders"]:
            missing.append(f"the text encoder {cfg.image_text_encoder}")
        if cfg.image_vae not in have["vaes"]:
            missing.append(f"the VAE {cfg.image_vae}")
        return imodels, {"missing": missing, "turbo": cfg.image_turbo in have["loras"]}

    def _keep_image(upload: UploadFile | None, d: Path, stem: str) -> bool:
        if upload is None or not (upload.filename or ""):
            return False
        head = upload.file.read(16)
        if not head:
            return False
        ext = sniff_image(head)
        if ext is None:
            raise HTTPException(400, f"the {stem} frame is not a PNG, JPEG, WebP or GIF picture")
        size = len(head)
        with open(d / f"{stem}.{ext}", "wb") as fh:
            fh.write(head)
            while chunk := upload.file.read(1 << 20):
                size += len(chunk)
                if size > MAX_IMAGE_BYTES:
                    fh.close()
                    raise HTTPException(413, f"the {stem} frame is larger than "
                                             f"{MAX_IMAGE_BYTES // (1024 * 1024)} MB")
                fh.write(chunk)
        return True

    @app.post("/api/jobs")
    def submit(params: str = Form("{}"), first: UploadFile | None = File(None),
               last: UploadFile | None = File(None)):
        try:
            raw = json.loads(params)
            if not isinstance(raw, dict):
                raise ValueError
        except (ValueError, RecursionError):
            raise HTTPException(400, "params must be a JSON object") from None
        kind = raw.get("kind", "video")
        if kind not in ("video", "image"):
            raise HTTPException(400, "kind must be video or image")
        try:
            if kind == "image":
                models, parts = image_state()
                if parts["missing"] and engine.alive() is not None:
                    raise HTTPException(503, "image mode is not set up on the rig: missing "
                                             + ", ".join(parts["missing"]))
                default = cfg.image_model if cfg.image_model in models else (
                    models[0] if models else "")
                clean = im.clean_params(raw, models=models or None, default_model=default,
                                        turbo_available=parts["turbo"] or not models)
            else:
                models = _offered(engine.models())
                default = cfg.model if cfg.model in models else (models[0] if models else "")
                clean = wf.clean_params(raw, models=models or None, default_model=default)
        except wf.ParamError as e:
            raise HTTPException(400, str(e)) from None
        if _waiting(store.all()) >= MAX_QUEUED:
            raise HTTPException(429, f"{MAX_QUEUED} jobs are already waiting; let some finish")
        if clean["seed"] < 0:
            clean["seed"] = random.SystemRandom().randrange(0, 2 ** 48)
        jid, d = store.new_dir()
        try:
            has_first = _keep_image(first, d, "first")
            has_last = _keep_image(last, d, "last")
            if kind == "image" and not clean["prompt"]:
                raise HTTPException(400, "give it a prompt: what to draw, or what to change "
                                         "in the reference picture")
            if not has_first and not has_last and not clean["prompt"]:
                raise HTTPException(400, "give it a first frame, a prompt, or both")
        except BaseException:
            shutil.rmtree(d, ignore_errors=True)
            raise
        job = {"id": jid, "kind": kind, "status": "queued", "params": clean,
               "created": time.time(),
               "has_first": has_first, "has_last": has_last, "progress": 0.0}
        # The preset the form was filled from, so the catalog can show what it made.
        # Only while the form still says what the preset says: a prompt typed over
        # a chosen preset is a new prompt, not the preset's work.
        made_with = raw.get("preset")
        if isinstance(made_with, str) and PRESET_ID_RE.match(made_with):
            used = presets.load(made_with)
            if used and used.get("kind") == kind and _same_words(used.get("params"), clean):
                job["preset"], job["preset_version"] = made_with, used["version"]
        store.save(job)
        worker.wake.set()
        return JSONResponse(public(job), status_code=201)

    @app.post("/api/sequences")
    def sequence(params: str = Form("{}"), first: UploadFile | None = File(None),
                 last: UploadFile | None = File(None)):
        """Queue a sequence: clips chained past 15 seconds and joined into one.

        `params` holds the settings every part shares (size, steps, model) and
        `parts`: each part's `prompt`, `negative`, `seconds` and `seed`, and
        optionally the `preset` it was filled from. `first` is the picture
        part 1 starts on, `last` the one the last part ends on. Every part
        after the first starts on the last frame of the part before it."""
        try:
            raw = json.loads(params)
            if not isinstance(raw, dict):
                raise ValueError
        except (ValueError, RecursionError):
            raise HTTPException(400, "params must be a JSON object") from None
        models = _offered(engine.models())
        default = cfg.model if cfg.model in models else (models[0] if models else "")
        try:
            cleaned = ch.clean_sequence(raw, models=models or None, default_model=default)
        except wf.ParamError as e:
            raise HTTPException(400, str(e)) from None
        if _waiting(store.all()) + len(cleaned) > MAX_QUEUED:
            raise HTTPException(429, f"this would leave more than {MAX_QUEUED} jobs waiting; "
                                     "let some finish")
        for clean in cleaned:
            if clean["seed"] < 0:
                clean["seed"] = random.SystemRandom().randrange(0, 2 ** 48)
        sid, d = store.new_dir()
        try:
            has_first = _keep_image(first, d, "first")
            has_last = _keep_image(last, d, "last")
            if not has_first and not cleaned[0]["prompt"]:
                raise HTTPException(400, "give part 1 a prompt, a first frame, or both")
        except BaseException:
            shutil.rmtree(d, ignore_errors=True)
            raise
        now = time.time()
        made, taken = [], {sid}
        for i, clean in enumerate(cleaned, 1):
            pid = new_job_id()
            while pid in taken:                     # ids start with the clock: the same second
                pid = new_job_id()
            taken.add(pid)
            part = {"id": pid, "kind": "video", "status": "queued", "params": clean,
                    "created": now + i / 1000.0, "has_first": False, "has_last": False,
                    "progress": 0.0, "part_of": sid, "part": i}
            src = raw["parts"][i - 1].get("preset")
            if isinstance(src, str) and PRESET_ID_RE.match(src):
                used = presets.load(src)
                if used and used.get("kind") == "video" and _same_words(used.get("params"), clean):
                    part["preset"], part["preset_version"] = src, used["version"]
                    part["preset_name"] = used["name"]
            made.append(part)
        seq = {"id": sid, "kind": "video", "status": "queued", "params": ch.summary(cleaned),
               "created": now, "has_first": has_first, "has_last": has_last, "progress": 0.0,
               "sequence": {"parts": [p["id"] for p in made]},
               "words": [clip_words(p) for p in made]}
        with store.lock:
            store.save(seq)
            for part in made:
                store.save(part)
        worker.wake.set()
        return JSONResponse(with_enhanced([seq], store.all())[0], status_code=201)

    @app.post("/api/jobs/{job_id}/continue")
    def follow_up(job_id: str, body=Body(...)):
        """Make a follow-up to a finished video: a new part that starts on its
        last frame, and a new result that plays the video and the follow-up as
        one. The video itself is not touched, and may be a clip, a sequence
        or a follow-up already.

        JSON: `prompt` (what happens next), and optionally `negative`,
        `seconds`, `seed` and the `preset` the words came from. Size, steps
        and model are the video's own: the new part must fit its last frame.
        The new result is a sequence of two parts, the video and the new
        part, whose `continues` names the video."""
        if not isinstance(body, dict):
            raise HTTPException(400, "the options must be a JSON object")
        src = store.load(job_id)
        if src is None:
            raise HTTPException(404, "no such job")
        if src.get("enhances"):
            raise HTTPException(400, "follow the original, not its enhanced version")
        if src.get("part_of"):
            raise HTTPException(400, "this is a part of a sequence; follow the sequence")
        if job_kind(src) != "video":
            raise HTTPException(400, "only a video can be followed by another")
        if src["status"] != "done":
            raise HTTPException(409, "only a finished video can be followed")
        if src.get("archived"):
            raise HTTPException(409, "this video is in the archive; bring it back first")
        sp = src["params"]
        shared = {k: sp[k] for k in ("width", "height", "steps", "cfg", "shift_video", "shift_audio",
                                     "sampler", "scheduler", "model") if sp.get(k) not in (None, "")}
        own = {k: body[k] for k in ("prompt", "negative", "seconds", "seed") if k in body}
        if own.get("seconds") in (None, ""):
            own["seconds"] = page_settings.load()["video_seconds"]
        models = _offered(engine.models())
        try:
            clean = wf.clean_params(dict(shared, **own), models=models or None,
                                    default_model=cfg.model if cfg.model in models else "")
        except wf.ParamError as e:
            raise HTTPException(400, str(e)) from None
        if not clean["prompt"]:
            raise HTTPException(400, "say what happens next")
        frames = _num(sp.get("frames"))
        if not frames or clean["width"] != sp.get("width") or clean["height"] != sp.get("height"):
            raise HTTPException(400, "this video's record does not say its size and length, "
                                     "so nothing can be made to follow it")
        if clean["seed"] < 0:
            clean["seed"] = random.SystemRandom().randrange(0, 2 ** 48)
        whole = dict({k: clean[k] for k in ("width", "height", "steps", "cfg", "shift_video",
                                            "shift_audio", "sampler", "scheduler", "model")},
                     seed=sp.get("seed"), parts=2,
                     prompt="\n\n".join(x for x in (str(sp.get("prompt") or ""), clean["prompt"]) if x),
                     negative="\n\n".join(dict.fromkeys(
                         x for x in (str(sp.get("negative") or ""), clean["negative"]) if x)),
                     frames=ch.joined_frames([int(frames), clean["frames"]]))
        whole["seconds"] = round(whole["frames"] / wf.FPS, 2)
        with store.lock:
            now_src = store.load(job_id)
            if now_src is None or now_src.get("status") != "done":
                raise HTTPException(409, "only a finished video can be followed")
            if now_src.get("archived"):             # put away since the look above
                raise HTTPException(409, "this video is in the archive; bring it back first")
            every = store.all()
            if _waiting(every) + 1 > MAX_QUEUED:
                raise HTTPException(429, f"{MAX_QUEUED} jobs are already waiting; let some finish")
            taken = {j["id"] for j in every}
            cid = new_job_id()
            while cid in taken:
                cid = new_job_id()
            pid = new_job_id()
            while pid in taken or pid == cid:
                pid = new_job_id()
            now = time.time()
            part = {"id": pid, "kind": "video", "status": "queued", "params": clean,
                    "created": now + 0.002, "has_first": False, "has_last": False,
                    "progress": 0.0, "part_of": cid, "part": 2}
            used = body.get("preset")
            if isinstance(used, str) and PRESET_ID_RE.match(used):
                one = presets.load(used)
                if one and one.get("kind") == "video" and _same_words(one.get("params"), clean):
                    part["preset"], part["preset_version"] = used, one["version"]
                    part["preset_name"] = one["name"]
            seq = {"id": cid, "kind": "video", "status": "queued", "params": whole, "created": now,
                   "has_first": False, "has_last": False, "progress": 0.0,
                   "sequence": {"parts": [job_id, pid]}, "continues": job_id,
                   # when the video it follows was finished: if that changes, this one was made from another
                   "continues_at": now_src.get("finished"),
                   "words": _words(now_src, {j["id"]: j for j in every}) + [clip_words(part)]
                   if is_sequence(now_src) else [clip_words(now_src), clip_words(part)]}
            store.save(seq)
            store.save(part)
        worker.wake.set()
        return JSONResponse(with_enhanced([seq], store.all())[0], status_code=201)

    @app.post("/api/jobs/{job_id}/redo")
    def redo(job_id: str, body=Body(None)):
        """Run a sequence again from one of its parts: that part and every part
        after it are rendered anew, the parts before it are kept, and the
        result is joined again.

        `{"from": 3}` redoes from part 3 with new seeds (`"reseed": false`
        keeps them); `prompt` and `negative` replace that part's words. With
        no body it picks up where the sequence stopped, seeds unchanged: from
        the first part that did not finish, or only the join when all did."""
        if body is not None and not isinstance(body, dict):
            raise HTTPException(400, "the options must be a JSON object")
        body = body or {}
        start = body.get("from")
        if start is not None and (isinstance(start, bool) or not isinstance(start, int)):
            raise HTTPException(400, "from must be a part's number")
        reseed = body.get("reseed", start is not None)
        if not isinstance(reseed, bool):
            raise HTTPException(400, "reseed must be true or false")
        with store.lock:
            seq = store.load(job_id)
            if seq is None:
                raise HTTPException(404, "no such job")
            if not is_sequence(seq):
                raise HTTPException(400, "only a sequence can be redone from a part")
            if seq.get("enhances"):
                raise HTTPException(400, "this is an enhanced version; enhance the sequence again instead")
            if seq.get("status") in ("queued", "running"):
                raise HTTPException(409, "this sequence is still running; stop it first")
            if seq.get("archived"):
                raise HTTPException(409, "this sequence is in the archive; bring it back first")
            if store.in_use({job_id} | set(seq["sequence"]["parts"]), but=job_id):
                raise HTTPException(409, "a follow-up of this is being made; stop that first")
            parts = [store.load(i) for i in seq["sequence"]["parts"]]
            # A follow-up's first part is the video it follows: another result, not redone from here.
            base = 1 if seq.get("continues") else 0
            if base and (parts[0] is None or parts[0]["id"] != seq["continues"]
                         or parts[0].get("status") != "done"):
                raise HTTPException(409, "the video this follows is gone or not finished")
            if any(p is None or p.get("part_of") != job_id or p.get("part") != i
                   for i, p in enumerate(parts[base:], base + 1)):
                raise HTTPException(409, "a part of this sequence is gone; make the sequence again")
            if start is not None and start <= base:
                raise HTTPException(400, "part 1 is the video this follows; redo that one on its own page")
            if base and start is None and parts[0].get("finished") != seq.get("continues_at"):
                # Its part started on the last frame of a video that has been made again since.
                raise HTTPException(409, "the video this follows was made again since; redo from part 2, "
                                         "so the new part starts on its new last frame")
            n = len(parts)
            unfinished = next((i for i, p in enumerate(parts, 1) if p["status"] != "done"), n + 1)
            if start is None:
                start = unfinished
            if not 1 <= start <= n + (start == unfinished):
                raise HTTPException(400, f"this sequence has parts 1 to {n}")
            if start > unfinished:
                raise HTTPException(400, f"part {unfinished} has not finished; redo from there")
            again = parts[start - 1:]
            if _waiting(store.all()) + len(again) > MAX_QUEUED:
                raise HTTPException(429, f"this would leave more than {MAX_QUEUED} jobs waiting; "
                                         "let some finish")
            # What is rendered again is not what was enhanced: the enhanced
            # sequence goes, and so do the enhanced versions of these parts.
            # Those of the parts before them stay, to be used again.
            redone = {p["id"] for p in again}
            stale = [j for j in store.all()
                     if again and (j.get("enhances") == job_id or j.get("enhances") in redone)]
            if any(j.get("status") in ("queued", "running") for j in stale):
                raise HTTPException(409, "an enhanced version of this is on its way; stop it first")
            if again and any(k in body for k in ("prompt", "negative")):
                p = again[0]["params"]
                try:
                    fresh = wf.clean_params(dict(p, **{k: body[k] for k in ("prompt", "negative")
                                                       if k in body}))
                except wf.ParamError as e:
                    raise HTTPException(400, str(e)) from None
                if start == 1 and not fresh["prompt"] and not seq.get("has_first"):
                    raise HTTPException(400, "give part 1 a prompt, a first frame, or both")
                again[0]["params"] = fresh
                again[0].pop("preset", None), again[0].pop("preset_version", None)
                again[0].pop("preset_name", None)
            for j in stale:                             # only now: nothing above can refuse any more
                store.delete(j["id"])
            now = time.time()
            for i, part in enumerate(again):
                for name in ("clip.mp4", "tail.png"):
                    (store.dir(part["id"]) / name).unlink(missing_ok=True)
                if reseed:
                    part["params"]["seed"] = random.SystemRandom().randrange(0, 2 ** 48)
                part.update(status="queued", created=now + (i + 1) / 1000.0, started=None,
                            finished=None, error=None, progress=0.0, phase=None,
                            seconds_taken=None, bytes=None, prompt_id=None, tail_note=None)
                store.sizes.pop(part["id"], None)
                store.save(part)
            (store.dir(job_id) / "clip.mp4").unlink(missing_ok=True)
            store.sizes.pop(job_id, None)
            try:
                whole = dict(ch.summary([p["params"] for p in parts]), seed=parts[0]["params"]["seed"])
            except (KeyError, TypeError):
                whole = seq["params"]                   # a record edited by hand: keep what it said
            seq = store.update(job_id, status="queued", finished=None, error=None, phase=None,
                               progress=round((start - 1) / n, 3), bytes=None, seconds_taken=None,
                               params=whole, **({"continues_at": parts[0].get("finished")} if base else {}),
                               words=(_words(seq, {})[:-1] if base and isinstance(seq.get("words"), list)
                                      else _words(parts[0], {j["id"]: j for j in store.all()}) if base and is_sequence(parts[0])
                                      else [clip_words(parts[0])] if base else [])
                               + [clip_words(p) for p in parts[base:]])
        worker.wake.set()
        return with_enhanced([seq], store.all())[0]

    @app.get("/api/jobs")
    def jobs(kind: str = "", q: str = "", preset: str = "", version: int = 0,
             offset: int = 0, limit: int = 0, archived: int = 0, favorites: int = 0):
        """One feed: kind is "video", "image" or empty for both, preset keeps
        the jobs made with that preset (version narrows it to one version of it), q searches the prompt and the negative
        prompt, limit (0 for all) and offset page it. archived=1 is the archive;
        favorites=1 the starred results on show, the latest starred first."""
        if kind not in ("", "video", "image"):
            raise HTTPException(400, "kind must be video or image")
        every = store.all()
        if preset and not PRESET_ID_RE.match(preset):
            raise HTTPException(400, "no such preset")
        found = store.find(kind, q[:200], preset, version if preset else 0, archived=bool(archived),
                           favorites=bool(favorites) and not archived)
        total = len(found)
        limit = max(0, min(limit, 200))
        offset = max(0, offset)
        if limit:
            if offset >= total:                    # the last page emptied: show the new last one
                offset = max(0, (total - 1) // limit * limit)
            found = found[offset:offset + limit]
        else:
            offset = 0
        counts = {"video": 0, "image": 0}          # of the list asked for: the results, or the archive
        put_away = starred = 0
        for j in every:
            if j.get("enhances") or j.get("part_of"):
                continue
            put_away += bool(j.get("archived"))
            starred += bool(j.get("favorite")) and not j.get("archived")
            if bool(j.get("archived")) == bool(archived) and (j.get("favorite") or not favorites or archived):
                counts[job_kind(j)] += 1
        return {"jobs": with_enhanced(found, every), "total": total, "offset": offset,
                "limit": limit, "counts": counts, "archived": put_away, "favorites": starred,
                "waiting": _waiting(every),
                "active": _active(every), "eta_seconds": _queue_eta(every)}

    @app.get("/api/settings")
    def settings_read():
        return {"settings": page_settings.load(),
                "defaults": {k: v[0] for k, v in PAGE_SETTINGS.items()}}

    @app.put("/api/settings")
    def settings_change(body=Body(...)):
        """Change any of the settings; the ones left out keep their value."""
        if not isinstance(body, dict):
            raise HTTPException(400, "settings must be a JSON object")
        try:
            return {"settings": page_settings.change(body),
                    "defaults": {k: v[0] for k, v in PAGE_SETTINGS.items()}}
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @app.get("/api/rig")
    def rig_now():
        """The card as nvidia-smi sees it (temperature, load, memory, power,
        fan) and the machine's memory and load: the header's readout."""
        return rig.read()

    @app.get("/api/stats")
    def stats():
        """Storage, counts and how long jobs take, grouped: the metrics page."""
        return job_stats(store, presets)

    # -- the prompt catalog ---------------------------------------------------
    def _preset_fields(body, kind: str, seconds: float | None = None) -> dict:
        """A preset's settings, checked like a job's. The model is not checked
        against the rig: a preset outlives the files that are installed today.
        `seconds` is the length a video preset gets when the body names none:
        PRESET_SECONDS for a new one, its own for one being changed."""
        raw = body.get("params") if isinstance(body, dict) else None
        if not isinstance(raw, dict):
            raise HTTPException(400, "params must be a JSON object")
        if seconds is not None and kind == "video" and raw.get("seconds") is None:
            raw = dict(raw, seconds=seconds)
        try:
            clean = (im if kind == "image" else wf).clean_params(raw)
        except wf.ParamError as e:
            raise HTTPException(400, str(e)) from None
        clean.pop("frames", None)
        return clean

    def _preset_name(body) -> str:
        name = body.get("name") if isinstance(body, dict) else None
        name = " ".join(name.split()) if isinstance(name, str) else ""
        if not name:
            raise HTTPException(400, "give the preset a name")
        if len(name) > 80:
            raise HTTPException(400, "the name is too long (80 characters at most)")
        return name

    def _preset_note(body) -> str:
        note = body.get("description")
        if note is not None and not isinstance(note, str):
            raise HTTPException(400, "the description must be text")
        note = (note or "").strip()
        if len(note) > 500:
            raise HTTPException(400, "the description is too long (500 characters at most)")
        return note

    def _preset_enhance(body, was: dict | None = None) -> dict:
        """The words the enhancer gets for this preset's results: {"use":
        "settings" | "original" | "own", "prompt": the preset's own}. The
        enhancer runs at guidance 1, where a negative prompt is never read,
        so there is none to keep."""
        base = dict(was or {"use": "settings", "prompt": ""})
        raw = body.get("enhance")
        if raw is None:
            return base
        if not isinstance(raw, dict):
            raise HTTPException(400, "enhance must be a JSON object")
        if "prompt" in raw:
            if not isinstance(raw["prompt"], str | None):
                raise HTTPException(400, "the enhancement prompt must be text")
            base["prompt"] = (raw["prompt"] or "").strip()
            if len(base["prompt"]) > 4000:
                raise HTTPException(400, "the enhancement prompt is too long (4,000 characters at most)")
        if "use" in raw:
            if raw["use"] not in ENHANCE_WORDS:
                raise HTTPException(400, "enhance.use must be one of: " + ", ".join(ENHANCE_WORDS))
            base["use"] = raw["use"]
        if base["use"] == "own" and not base["prompt"]:
            raise HTTPException(400, "write the enhancement prompt, or choose another option for it")
        return base

    @app.get("/api/presets")
    def preset_list():
        """The catalog, by name. Each preset says how many jobs it has made
        and carries its newest finished one, for a thumbnail."""
        made: dict[str, int] = {}
        newest: dict[str, dict] = {}
        for j in store.all():                                  # newest first
            pid = j.get("preset")
            if (pid and j.get("status") == "done" and not j.get("enhances")
                    and not j.get("part_of") and not j.get("archived")):   # made means a finished result on show
                made[pid] = made.get(pid, 0) + 1
                if pid not in newest:
                    newest[pid] = public(j)
        return {"presets": [dict({k: v for k, v in p.items() if k != "history"},
                                 made=made.get(p["id"], 0), newest=newest.get(p["id"]))
                            for p in presets.all()]}

    @app.get("/api/presets/{preset_id}")
    def preset_one(preset_id: str):
        """One preset with its past versions, and how many jobs each version made."""
        one = presets.load(preset_id)
        if one is None:
            raise HTTPException(404, "no such preset")
        made: dict[str, int] = {}
        for j in store.all():
            if (j.get("preset") == preset_id and j.get("preset_version") and j.get("status") == "done"
                    and not j.get("enhances") and not j.get("part_of") and not j.get("archived")):
                key = str(j["preset_version"])
                made[key] = made.get(key, 0) + 1
        return dict(one, made_by_version=made)

    @app.post("/api/presets")
    def preset_add(body: dict = Body(...)):
        with presets.lock:
            kind = body.get("kind", "video")
            if kind not in ("video", "image"):
                raise HTTPException(400, "kind must be video or image")
            name, clean = _preset_name(body), _preset_fields(body, kind, seconds=PRESET_SECONDS)
            if len(presets.all()) >= MAX_PRESETS:
                raise HTTPException(429, f"{MAX_PRESETS} presets are saved already; delete some")
            now = time.time()
            one = {"id": secrets.token_hex(6), "name": name, "kind": kind,
                   "description": _preset_note(body), "params": clean,
                   "enhance": _preset_enhance(body), "version": 1, "history": [], "created": now, "updated": now}
            presets.save(one)
            return JSONResponse(one, status_code=201)

    @app.put("/api/presets/{preset_id}")
    def preset_change(preset_id: str, body: dict = Body(...)):
        """Rename it, describe it, replace its settings. Its mode does not
        change. A change makes a new version and keeps the one it replaced;
        a save that changes nothing does not."""
        with presets.lock:
            one = presets.load(preset_id)
            if one is None:
                raise HTTPException(404, "no such preset")
            was = {"version": one["version"], "name": one.get("name", ""),
                   "description": one.get("description", ""), "params": one.get("params"),
                   "enhance": dict(one["enhance"]), "saved": one.get("updated")}
            if "name" in body:
                one["name"] = _preset_name(body)
            if "description" in body:
                one["description"] = _preset_note(body)
            if "params" in body:
                kept = (one.get("params") or {}).get("seconds")
                one["params"] = _preset_fields(body, one["kind"], seconds=_num(kept))
            if "enhance" in body:
                one["enhance"] = _preset_enhance(body, one["enhance"])
            if (one["name"], one.get("description", ""), one["params"], one["enhance"]) == (
                    was["name"], was["description"], was["params"], was["enhance"]):
                return one
            one["history"] = (one["history"] + [was])[-MAX_PRESET_VERSIONS:]
            one["version"] += 1
            one["updated"] = time.time()
            presets.save(one)
            return one

    @app.delete("/api/presets/{preset_id}")
    def preset_delete(preset_id: str):
        with presets.lock:
            if presets.load(preset_id) is None:
                raise HTTPException(404, "no such preset")
            presets.delete(preset_id)
        return {"deleted": preset_id}

    @app.get("/api/jobs/{job_id}")
    def job(job_id: str):
        j = store.load(job_id)
        if j is None:
            raise HTTPException(404, "no such job")
        return with_enhanced([j], store.all())[0]

    @app.post("/api/jobs/{job_id}/enhance")
    def enhance(job_id: str, body=Body(None)):
        """Queue an enhanced version of a finished clip or picture. The original
        is not touched: the enhancement is a job of its own that points at it.

        With no body it is made the way the settings say. A JSON body may name
        any of the enhance_* settings to make this one differently, once."""
        if body is not None and not isinstance(body, dict):
            raise HTTPException(400, "the options must be a JSON object")
        asked = dict(body or {})
        if any(not str(k).startswith("enhance_") for k in asked):
            raise HTTPException(400, "only the enhance_* settings can be given here")
        try:
            how = clean_settings(asked, page_settings.load())
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        src = store.load(job_id)
        if src is None:
            raise HTTPException(404, "no such job")
        if src.get("enhances"):
            raise HTTPException(400, "this is already an enhancement; enhance its original")
        if src.get("part_of"):
            raise HTTPException(400, "this is a part of a sequence; enhance the sequence")
        if src["status"] != "done":
            raise HTTPException(409, "only a finished result can be enhanced")
        kind = job_kind(src)
        base = how["enhance_base"]
        parts = getattr(engine, "enhance_parts", None)
        have = parts() if parts else None
        if engine.alive() is not None:
            # Exactly the files this one needs: its base, its kind's LoRA, its decoder.
            missing = _lacking(have, base, kind, how["enhance_decoder"]) if have else ["the enhancer's files"]
            if missing:
                raise HTTPException(503, "enhancement is not set up on the rig for this: missing "
                                         + ", ".join(missing))
        if is_sequence(src):
            return _enhance_sequence(job_id, src, how, asked)
        params = _enhance_params(src, how, asked)
        job = {"id": new_job_id(), "kind": kind, "status": "queued", "enhances": job_id,
               "params": params, "created": time.time(), "has_first": False, "has_last": False,
               "progress": 0.0}
        with store.lock:
            # The engine was asked several things since the original was read: it may be
            # gone by now, or a second request may have got here first.
            if store.load(job_id) is None:
                raise HTTPException(404, "no such job")
            every = store.all()
            mine = [j for j in every if j.get("enhances") == job_id and not j.get("for_seq")]
            if any(j.get("status") in ("queued", "running") for j in mine):
                raise HTTPException(409, "an enhancement of this is already on its way")
            if _waiting(every) >= MAX_QUEUED:
                raise HTTPException(429, f"{MAX_QUEUED} jobs are already waiting; let some finish")
            for j in mine:                              # a new try replaces the ones that came to nothing
                if j.get("status") in ("failed", "cancelled"):
                    store.delete(j["id"])
            store.save(job)
        worker.wake.set()
        return JSONResponse(public(job), status_code=201)

    #: what makes two enhancements of one clip the same enhancement
    SAME_ENHANCEMENT = ("base", "model", "strength", "fidelity", "decoder", "side", "steps", "sampler",
                        "guide_prompt", "width", "height", "frames", "anchor")

    def _enhance_sequence(job_id: str, src: dict, how: dict, asked: dict):
        """Queue an enhanced version of a sequence: each part enhanced on its
        own (the enhancer was run at one clip's length, never at several), and
        the enhanced parts joined like the originals were. A part that already
        has an enhanced version made the same way is not enhanced again: after
        one part fails, or a redo from part 3, only what is missing is made."""
        parts = [store.load(i) for i in store.leaves(src["id"])]         # the clips, however deep
        if any(p is not None and is_sequence(p) for p in parts):
            raise HTTPException(409, "this can no longer be taken apart into its clips (a video it follows was "
                                     "deleted or made again, or the chain is very long), and it is too long "
                                     "to enhance in one pass")
        if any(p is None or p.get("status") != "done" for p in parts):
            raise HTTPException(409, "a part of this sequence is not finished, so it cannot be enhanced")
        wanted = [_enhance_params(p, how, asked) for p in parts]
        sp = src["params"]
        whole = dict(wanted[0], prompt=str(sp.get("prompt") or ""), frames=int(_num(sp.get("frames")) or 0),
                     guide_prompt="", parts=len(parts), anchored=bool(how["enhance_anchor"]),
                     guide_from="parts" if any(w["guide_prompt"] for w in wanted) else "none")
        same = lambda q: tuple(q.get(k) for k in SAME_ENHANCEMENT)   # noqa: E731
        with store.lock:
            if store.load(job_id) is None:
                raise HTTPException(404, "no such job")
            every = store.all()
            mine = [j for j in every if j.get("enhances") == job_id and not j.get("for_seq")]
            if any(j.get("status") in ("queued", "running") for j in mine):
                raise HTTPException(409, "an enhancement of this is already on its way")
            # In order: anchored, a part's enhancement is that of the part before it carried
            # on, so it is the same enhancement only if the one before it is the same job.
            taken = {j["id"] for j in every}
            have, kid_ids, prev = [], [], ""
            for p, w in zip(parts, wanted):
                w["anchor"] = prev if how["enhance_anchor"] else ""
                found = next((j for j in every if j.get("enhances") == p["id"] and j.get("for_seq")
                              and j.get("status") == "done"
                              and same(dict(j["params"], anchor=j["params"].get("anchor") or "")) == same(w)), None)
                have.append(found)
                if found is None:
                    prev = new_job_id()
                    while prev in taken:
                        prev = new_job_id()
                    taken.add(prev)
                else:
                    prev = found["id"]
                kid_ids.append(prev)
            new = sum(1 for h in have if h is None)
            if new > MAX_QUEUED:
                raise HTTPException(400, f"this video is made of {len(parts)} clips, and {new} of them would "
                                         f"have to be enhanced: more than the {MAX_QUEUED} that can wait at once")
            if _waiting(every) + new > MAX_QUEUED:
                raise HTTPException(429, f"this would leave more than {MAX_QUEUED} jobs waiting; "
                                         "let some finish")
            for j in mine:                              # a new try replaces the ones that came to nothing
                if j.get("status") in ("failed", "cancelled"):
                    store.delete(j["id"])
            ids = {p["id"] for p in parts}
            for j in every:                             # and so do their parts that did
                if j.get("enhances") in ids and j.get("status") in ("failed", "cancelled", "held"):
                    store.delete(j["id"])
            now = time.time()
            eid = new_job_id()
            while eid in taken:
                eid = new_job_id()
            kids = []
            for i, (p, w, h, kid) in enumerate(zip(parts, wanted, have, kid_ids), 1):
                if h is None:
                    store.save(dict({"id": kid, "kind": "video", "status": "queued", "enhances": p["id"],
                                     "for_seq": eid, "params": w, "created": now + i / 1000.0,
                                     "has_first": False, "has_last": False, "progress": 0.0},
                                    **({"after": w["anchor"]} if w["anchor"] else {})))
                kids.append(kid)
            job = {"id": eid, "kind": "video", "status": "queued", "enhances": job_id, "params": whole,
                   "created": now, "has_first": False, "has_last": False, "progress": 0.0,
                   "sequence": {"parts": kids}}
            store.save(job)
        worker.wake.set()
        return JSONResponse(public(job), status_code=201)

    def _enhance_params(src: dict, how: dict, asked: dict) -> dict:
        """The parameters of one enhancement of `src`, made the way `how` says."""
        kind = job_kind(src)
        base = how["enhance_base"]
        p = src["params"]
        w, h, frames = _num(p.get("width")), _num(p.get("height")), _num(p.get("frames"))
        if not w or not h or (kind == "video" and not frames):
            raise HTTPException(400, "this result's record does not say its size, so it cannot be enhanced")
        side = how["enhance_image_side"] if kind == "image" else how["enhance_video_side"]
        width, height = en.target_size(kind, int(w), int(h), side)
        # The words the enhancer goes by: what Settings says, unless the preset
        # this result was made with says otherwise (its current version: an
        # enhancement prompt written today serves the results made before it).
        guide = str(p.get("prompt") or "")[:4000] if how["enhance_prompt"] else ""
        guide_from = "original" if guide else "none"
        made_with = src.get("preset")
        if "enhance_prompt" in asked:
            pass                                    # said for this one: it outranks the preset
        elif isinstance(made_with, str) and PRESET_ID_RE.match(made_with):
            words = (presets.load(made_with) or {}).get("enhance") or {}
            if words.get("use") == "own" and words.get("prompt"):
                guide, guide_from = words["prompt"], "preset"
            elif words.get("use") == "original":
                guide = str(p.get("prompt") or "")[:4000]
                guide_from = "original" if guide else "none"
        params = {"enhance": True, "prompt": str(p.get("prompt") or ""), "negative": "",
                  "strength": how["enhance_strength"], "fidelity": how["enhance_fidelity"],
                  "decoder": how["enhance_decoder"], "side": side,
                  "guide_prompt": guide, "guide_from": guide_from,
                  "width": width, "height": height, "source_width": int(w), "source_height": int(h),
                  "steps": how["enhance_steps"], "cfg": 1.0, "sampler": how["enhance_sampler"],
                  "scheduler": "manual",
                  "seed": random.SystemRandom().randrange(0, 2 ** 48), "base": base,
                  "model": cfg.enhance_bases[base]["model"]}
        if kind == "video":
            params["frames"] = int(frames)
        return params

    @app.put("/api/jobs/{job_id}/archive")
    def archive(job_id: str, body=Body(...)):
        """Put a result away, or bring it back: {"archived": true} or false. An
        archived result leaves the feeds, the counts and its preset's results,
        and shows in the archive alone. Nothing of it is deleted."""
        if not isinstance(body, dict) or not isinstance(body.get("archived"), bool):
            raise HTTPException(400, 'say which: {"archived": true} or {"archived": false}')
        with store.lock:
            j = store.load(job_id)
            if j is None:
                raise HTTPException(404, "no such job")
            if j.get("enhances"):
                raise HTTPException(400, "an enhanced version goes where its original goes")
            if j.get("part_of"):
                raise HTTPException(400, "a part goes where its sequence goes")
            if j.get("status") in ("queued", "running") and body["archived"]:
                raise HTTPException(409, "this is not finished yet; stop it or let it finish first")
            out = store.update(job_id, archived=time.time() if body["archived"] else None)
        return with_enhanced([out], store.all())[0]

    @app.put("/api/jobs/{job_id}/favorite")
    def favorite(job_id: str, body=Body(...)):
        """Star a finished result, or take the star off: {"favorite": true} or
        false. A favorite stays where it is and also shows in Favorites, the
        latest starred first. The star is the result's: its enhanced versions
        and a sequence's parts go with it."""
        if not isinstance(body, dict) or not isinstance(body.get("favorite"), bool):
            raise HTTPException(400, 'say which: {"favorite": true} or {"favorite": false}')
        with store.lock:
            j = store.load(job_id)
            if j is None:
                raise HTTPException(404, "no such job")
            if j.get("enhances"):
                raise HTTPException(400, "star the original: its enhanced versions go with it")
            if j.get("part_of"):
                raise HTTPException(400, "star the sequence: its parts go with it")
            if j.get("status") != "done" and body["favorite"]:
                raise HTTPException(409, "this is not finished yet; star it when it is done")
            out = store.update(job_id, favorite=time.time() if body["favorite"] else None)
        return with_enhanced([out], store.all())[0]

    @app.post("/api/enhance")
    def enhance_upload(picture: UploadFile = File(...), options: str = Form("{}")):
        """Enhance a picture of your own: a PNG, and optionally any of the
        enhance_* settings as a JSON object. The picture becomes a result like
        any other (its `source` is "upload"), with the enhancement queued on it."""
        try:
            asked = json.loads(options)
            if not isinstance(asked, dict):
                raise ValueError
        except (ValueError, RecursionError):
            raise HTTPException(400, "options must be a JSON object") from None
        head = picture.file.read(24)
        if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
            raise HTTPException(400, "send the picture as a PNG (the page converts what you drop in)")
        width, height = struct.unpack(">II", head[16:24])
        most = max(en.IMAGE_SIDES)
        if not (64 <= width <= most and 64 <= height <= most):
            raise HTTPException(400, f"the picture must be from 64 to {most} pixels on each side "
                                     "(the page scales what you drop in)")
        jid, d = store.new_dir()
        try:
            size = len(head)
            with open(d / "image.png", "wb") as fh:
                fh.write(head)
                while chunk := picture.file.read(1 << 20):
                    size += len(chunk)
                    if size > MAX_IMAGE_BYTES:
                        raise HTTPException(413, f"the picture is larger than {MAX_IMAGE_BYTES // (1024 * 1024)} MB")
                    fh.write(chunk)
            name = " ".join(str(picture.filename or "").split())[:120]
            now = time.time()
            store.save({"id": jid, "kind": "image", "status": "done", "source": "upload",
                        "params": {"prompt": "", "negative": "", "width": width, "height": height,
                                   "steps": 0, "seed": 0, "cfg": 1.0, "sampler": "", "scheduler": "",
                                   "model": "", "name": name},
                        "created": now, "finished": now, "has_first": False, "has_last": False,
                        "progress": 1.0, "bytes": size})
            enhance(jid, asked)
        except BaseException:
            store.delete(jid)                          # nothing is kept of a picture that was not enhanced
            shutil.rmtree(d, ignore_errors=True)
            raise
        return JSONResponse(with_enhanced([store.load(jid)], store.all())[0], status_code=201)

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel(job_id: str):
        j = store.load(job_id)
        if j is not None and j.get("part_of"):      # stopping a part stops its sequence
            job_id, j = j["part_of"], store.load(j["part_of"])
        if j is not None and is_sequence(j):
            with store.lock:                        # in one step: the worker may be taking a part
                rendering = False
                for pid in j["sequence"]["parts"]:
                    part = store.load(pid)
                    if not part or job_id not in (part.get("part_of"), part.get("for_seq")):
                        continue                    # the video a follow-up follows is not its to stop
                    if part and part.get("status") == "queued":
                        store.update(pid, status="held")
                    elif part and part.get("status") == "running":
                        worker.cancel.add(pid)      # the sequence is marked when this part stops
                        rendering = True
                if not rendering and j.get("status") in ("queued", "running"):
                    store.update(job_id, status="cancelled", finished=time.time(), phase=None)
            return with_enhanced([store.load(job_id)], store.all())[0]
        stopped = store.cancel_queued(job_id)       # in one step: the worker may be taking it
        if stopped is not None:
            return public(stopped)
        j = store.load(job_id)
        if j is None:
            raise HTTPException(404, "no such job")
        if j["status"] == "running":
            worker.cancel.add(job_id)
        return public(j)

    @app.put("/api/jobs/{job_id}/preset")
    def file_under(job_id: str, body=Body(...)):
        """Move a job to another preset's results, or to none ("" or null). It
        lands under the latest version of the preset it moves to."""
        if not isinstance(body, dict) or "preset" not in body:
            raise HTTPException(400, 'say where it goes: {"preset": "<id>"}, or "" for none')
        want = body["preset"]
        if want not in (None, "") and not (isinstance(want, str) and PRESET_ID_RE.match(want)):
            raise HTTPException(400, "no such preset")
        with presets.lock:
            j = store.load(job_id)
            if j is None:
                raise HTTPException(404, "no such job")
            if j.get("enhances"):
                raise HTTPException(400, "an enhanced version goes where its original goes")
            if j.get("part_of"):
                raise HTTPException(400, "a part goes where its sequence goes")
            if is_sequence(j):
                raise HTTPException(400, "a sequence is not one preset's work; its parts say which they used")
            if not want:
                out = store.update(job_id, preset=None, preset_version=None)
                if out is None:
                    raise HTTPException(404, "no such job")
                return public(out)
            to = presets.load(want)
            if to is None:
                raise HTTPException(404, "no such preset")
            if to.get("kind") != job_kind(j):
                raise HTTPException(400, f"that is {_a(to.get('kind'))} preset; this is "
                                         f"{_a(job_kind(j))} job")
            if j.get("preset") == want:
                return public(j)                   # already there: keep the version it was made with
            out = store.update(job_id, preset=want, preset_version=to["version"])
            if out is None:
                raise HTTPException(404, "no such job")
            return public(out)

    @app.delete("/api/jobs/{job_id}")
    def delete(job_id: str):
        if (store.load(job_id) or {}).get("part_of"):
            raise HTTPException(400, "this is a part of a sequence; delete the sequence, "
                                     "or redo it from this part")
        with store.lock:                               # looked at and deleted in one step
            if store.listed_by(job_id):
                raise HTTPException(400, "an enhanced sequence was joined from this; remove that version")
            one = store.load(job_id) or {}
            mine = {job_id} | (set(one["sequence"]["parts"]) if is_sequence(one) else set())
            if store.in_use(mine, but=job_id):
                raise HTTPException(409, "a follow-up of this is being made; stop that first")
            did = store.delete_with_enhancements(job_id)   # an enhancement has no life without its original
        if did == "missing":
            raise HTTPException(404, "no such job")
        if did == "running":
            raise HTTPException(409, "this, or an enhanced version or a part of it, is rendering; "
                                     "stop that first")
        return {"deleted": job_id}

    @app.api_route("/files/{job_id}/{name}", methods=["GET", "HEAD"])
    def files(job_id: str, name: str, download: int = 0):
        d = store.dir(job_id)
        if name == "clip.mp4":
            path, media = d / "clip.mp4", "video/mp4"
        elif name == "image.png":
            path, media = d / "image.png", "image/png"
        elif name in ("first", "last"):
            path = next(d.glob(f"{name}.*"), d / "missing")
            media = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp",
                     "gif": "image/gif"}.get(path.suffix.lstrip("."), "application/octet-stream")
        else:
            raise HTTPException(404, "no such file")
        if not path.is_file():
            raise HTTPException(404, "no such file")
        headers = {"Cache-Control": "private, max-age=3600"}
        if download:
            return FileResponse(path, media_type=media, headers=headers,
                                filename=f"beast-{'image' if name == 'image.png' else 'video'}"
                                         f"-{job_id}{path.suffix}")
        return FileResponse(path, media_type=media, headers=headers)

    @app.get("/healthz")
    def healthz():
        return {"ok": worker.is_alive(), "engine": engine.alive() is not None,
                "running": worker.running, "worker": worker.is_alive()}

    return app


def main() -> None:
    import uvicorn
    host = _env("OPENBEAST_BIND", "127.0.0.1")
    port = int(_env("BEAST_VIDEO_PORT", "3010"))
    uvicorn.run(create_app(), host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
