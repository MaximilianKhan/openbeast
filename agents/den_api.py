#!/usr/bin/env python3
"""beast-den M2: the den's HTTP routes and live terminal stream, inside beast-chat.

The den (agents/den.py) holds persistent terminals in tmux. This module puts
them on the phone and the laptop: it adds `/api/den/*` routes to the
beast-chat app (agents/chat_server.py), and only when BEAST_DEN=true. There
is no new listener, no new port and no new process: the routes share
beast-chat's socket, its Host pinning, its device registry and its 404
discipline. With BEAST_DEN unset, chat_server never imports this file.

Tiers (docs/BEAST_DEN.md §8, The console and the routes). Every refusal is 404, as in beast-chat:

  LIST      GET /api/den/terms, GET /api/den/health. Identity as beast-chat
            reads it (a tailnet login, the locality token, a chat key), or a
            key with the `den` or `den-read` scope. Metadata and status only.
  CONTENT   GET /api/den/terms/{tid}/screen, …/stream. A device key with
            `den` or `den-read` is REQUIRED; a tailnet login alone never
            reads a screen. The key alone (no login) is enough: that is the
            LAN break-glass and the headless client, so it is the only
            factor, and revoking it (scripts/clients.sh revoke) cuts reads
            within one request.
  WRITE     POST /api/den/terms (new), …/lease, …/input, …/resize, …/kill.
            A key with the `den` scope. `chat` does not imply `den`. Input
            and resize also need the terminal's writer lease.

The locality token (.run/chat-local.token) passes every tier: a caller that
can read it is already on this box as the operator.

The stream. One pump thread reads the den's single hub control client
(den.TmuxHolder.events) and feeds three things per terminal: a 1 MiB byte
ring (in memory only), the OSC 7501/9/777/99/BEL status parser, and the probe
answerer. A subscriber reads the ring from a cursor `<ring>:<seq>`. A cursor
the ring no longer holds (a reconnect after a long gap, a slow phone, lost
bytes) gets a REPAINT, a snapshot of the screen, and then live bytes. No
per-subscriber queue can grow: a subscriber that falls more than the ring
behind is repainted, never buffered.

The writer lease. One writer per terminal. Observers never resize: only the
lease holder can call resize, and taking the lease says whether it resized
the window. A lease lapses LEASE_TTL_S after its last input, resize or take.

Input has its own token bucket per device (40 posts burst, 20 posts/s
sustained, 64 KiB/s), separate from beast-chat's 60 writes a minute, so two
minutes of steady typing never meets a 429. Input to a read-only terminal
(watch-job, watch-session) or an eval-flagged one is refused for its whole
life.

Audit: .run/den-audit.jsonl (0600, rotated at the same size cap as beast-chat's
audit). Input is recorded as byte and post COUNTS per lease per minute. Never
text, and never a hash of the text.

Stdlib plus what chat_server already imports (FastAPI/Starlette).
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.parse
from collections import deque
from datetime import datetime

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import den  # noqa: E402
import eval_lock  # noqa: E402
import obconf  # noqa: E402
import den_status  # noqa: E402

VENDOR_DIR = os.path.join(_HERE, "chat_ui", "vendor", "xterm")
VENDOR_LOCK = os.path.join(VENDOR_DIR, "VENDOR.lock")

#: Bytes of output each terminal keeps in memory for reconnects.
RING_BYTES = 1 << 20
#: A write joins the ring's last chunk while that chunk is smaller than
#: this, so the chunk count stays bounded (RING_BYTES / RING_COALESCE).
RING_COALESCE = 8 * 1024
#: Largest single `out` frame (base64 grows it by a third).
FRAME_MAX = 64 * 1024
#: A repaint snapshot is clipped to its last this many bytes.
SNAPSHOT_MAX = 512 * 1024
#: Reader mode text is clipped to its last this many bytes.
READER_MAX = 256 * 1024
SUBS_PER_TERM = 4
SUBS_TOTAL = 16
#: Open streams one device (one key, or the local CLI) may hold at once, so
#: a single den-read key cannot take the whole viewer pool.
SUBS_PER_DEVICE = 4
#: Stream opens and screen reads, per device per minute (their own budget,
#: apart from the write rate).
READ_RATE_PER_MIN = 120
#: One input post carries at most this many bytes.
INPUT_MAX = 64 * 1024
LEASE_TTL_S = 120.0
BUCKET_POSTS = (40.0, 20.0)                  # burst, refill per second
BUCKET_BYTES = (64.0 * 1024, 64.0 * 1024)   # burst, refill per second
#: new / lease / kill, per device per minute (not input or resize).
WRITE_RATE_PER_MIN = 60
#: Reconcile the registry with tmux this often (seconds).
RECONCILE_S = 2.0
PUSH_STATES = ("blocked", "done", "error", "exited")
PUSH_MIN_INTERVAL_S = 30.0
#: The memguard floor, read from scripts/backends/data/recipe-engines.json
#: (memguard_floor_gib; 2.5 when unreadable) by the den's one reader, so it
#: never drifts from den_spark's thresholds. DEN_SPAWN_FLOOR_GIB must stay
#: above it.
MEMGUARD_FLOOR_GIB = den.memguard_floor_gib()
SPAWN_FLOOR_DEFAULT_GIB = MEMGUARD_FLOOR_GIB + 2.0
#: Recipes that run an agent. Refused while an eval arm runs.
AGENT_RECIPES = den.AGENT_RECIPES        # one list: agents/den.py
#: Process-env markers of an eval run (one tuple, agents/eval_lock.py: the
#: same pair Continue refuses on).
EVAL_MARKERS = eval_lock.EVAL_MARKERS
AUDIT_MAX_BYTES = den.AUDIT_MAX_BYTES
AUDIT_DENIALS_PER_MIN = 60
AUDIT_FIELD_MAX = 256

READ_SCOPES = ("den", "den-read")
WRITE_SCOPE = "den"


def _truthy(raw: str | None, key: str = "BEAST_DEN") -> bool | None:
    """None when raw holds no word (unset: try the next name); otherwise
    scripts/lib/conf.sh _ob_bool's answer through agents/obconf.py, which
    also warns once about a value that is not a boolean (X11-4)."""
    if not obconf.first_word(raw):
        return None
    return obconf.as_bool(raw, False, key)


def enabled(env=None) -> bool:
    """BEAST_DEN, as scripts/lib/conf.sh exports it (OPENBEAST_BEAST_DEN) or
    as den.py reads it (BEAST_DEN). Off unless one of them says true."""
    env = os.environ if env is None else env
    for key in ("OPENBEAST_BEAST_DEN", "BEAST_DEN"):
        v = _truthy(env.get(key), key)
        if v is not None:
            return v
    return False


def conf(key: str) -> str | None:
    """A den conf key: OPENBEAST_<KEY>, then den.conf_value (KEY in the env,
    then openbeast.conf)."""
    v = (os.environ.get("OPENBEAST_" + key) or "").strip()
    return v or den.conf_value(key)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def make_holder(ddir: str) -> den.Holder:
    """The holder the API drives (DEN_MODE picks O or S, DEN_BACKEND tmux or
    herdr). Tests replace this with a fake."""
    return den.make_holder(ddir)


# ---------------------------------------------------------------------------
# Pure pieces: the ring, the token bucket, vendored files
# ---------------------------------------------------------------------------


class Ring:
    """A bounded byte ring with absolute sequence numbers.

    `ident` names this ring's numbering. It changes on a gap (bytes were
    lost between tmux and us), so every cursor issued before the gap reads
    as stale and its subscriber is repainted."""

    def __init__(self, cap: int = RING_BYTES) -> None:
        self.cap = cap
        self.chunks: deque = deque()
        self.start = 0
        self.end = 0
        self.size = 0
        self.ident = secrets.token_hex(4)

    def append(self, data: bytes) -> None:
        if not data:
            return
        if self.chunks and len(self.chunks[-1][1]) < RING_COALESCE:
            # Small writes (a spinner, echo) join the last chunk, so the
            # chunk count stays near cap / RING_COALESCE, not one per write.
            s, d = self.chunks[-1]
            self.chunks[-1] = (s, d + bytes(data))
        else:
            self.chunks.append((self.end, bytes(data)))
        self.end += len(data)
        self.size += len(data)
        while self.size > self.cap:
            s, d = self.chunks[0]
            excess = self.size - self.cap
            if len(d) <= excess:
                self.chunks.popleft()
                self.size -= len(d)
                self.start = s + len(d)
            else:                           # keep exactly the last `cap` bytes
                self.chunks[0] = (s + excess, d[excess:])
                self.start = s + excess
                self.size -= excess

    def gap(self) -> None:
        self.chunks.clear()
        self.start = self.end
        self.size = 0
        self.ident = secrets.token_hex(4)

    def cursor(self) -> str:
        return f"{self.ident}:{self.end}"

    def parse(self, cursor: str | None) -> int | None:
        """The seq a cursor names, or None when this ring cannot serve it."""
        ident, _, seq = str(cursor or "").partition(":")
        if ident != self.ident or not seq.isdigit():
            return None
        n = int(seq)
        return n if self.start <= n <= self.end else None

    def read(self, seq: int, limit: int = FRAME_MAX) -> bytes | None:
        """Bytes from `seq` (at most `limit`), or None if `seq` is gone."""
        if seq < self.start or seq > self.end:
            return None
        if seq == self.end:
            return b""                       # caught up: the common case
        # Find the chunk holding `seq` from the right: a reader is nearly
        # always close to the end.
        i = len(self.chunks) - 1
        while i > 0 and self.chunks[i][0] > seq:
            i -= 1
        out = bytearray()
        for j in range(i, len(self.chunks)):
            s, d = self.chunks[j]
            out += d[max(0, seq - s):]
            if len(out) >= limit:
                break
        return bytes(out[:limit])


class Bucket:
    """Two token buckets (posts and bytes) for one device."""

    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self.posts = BUCKET_POSTS[0]
        self.bytes = BUCKET_BYTES[0]
        self.at = clock()

    def take(self, nbytes: int) -> float:
        """0 when admitted, else the seconds to wait before retrying."""
        now = self.clock()
        dt = max(0.0, now - self.at)
        self.at = now
        self.posts = min(BUCKET_POSTS[0], self.posts + dt * BUCKET_POSTS[1])
        self.bytes = min(BUCKET_BYTES[0], self.bytes + dt * BUCKET_BYTES[1])
        if self.posts >= 1.0 and self.bytes >= nbytes:
            self.posts -= 1.0
            self.bytes -= nbytes
            return 0.0
        need_p = max(0.0, 1.0 - self.posts) / BUCKET_POSTS[1]
        need_b = max(0.0, nbytes - self.bytes) / BUCKET_BYTES[1]
        return max(need_p, need_b, 0.05)


def load_vendor(lock_path: str = VENDOR_LOCK) -> dict:
    """{published name: (bytes, media type)} for every vendored file whose
    sha256 matches VENDOR.lock. A file that does not match is left out and
    therefore 404s: a tampered or half-copied xterm.js never reaches a
    browser."""
    try:
        with open(lock_path, encoding="utf-8") as fh:
            lock = json.load(fh)
    except (OSError, ValueError):
        return {}
    out = {}
    base = os.path.dirname(lock_path)
    for pkg in lock.get("packages") or []:
        for name, meta in (pkg.get("files") or {}).items():
            if not re.match(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z", name):
                continue
            try:
                with open(os.path.join(base, name), "rb") as fh:
                    data = fh.read()
            except OSError:
                continue
            if hashlib.sha256(data).hexdigest() != meta.get("sha256"):
                print(f"[beast-den] vendor/xterm/{name} does not match "
                      f"VENDOR.lock — not served", file=sys.stderr)
                continue
            mt = {"js": "application/javascript", "css": "text/css"}.get(
                name.rsplit(".", 1)[-1], "text/plain; charset=utf-8")
            out[name] = (data, mt)
    return out


def mem_available_gib() -> float | None:
    """MemAvailable from /proc/meminfo, in GiB. None where there is none
    (macOS): the spawn gate is a Linux (Spark) control."""
    try:
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / (1024.0 * 1024.0)
    except (OSError, ValueError, IndexError):
        return None
    return None


def spawn_floor_gib() -> float:
    raw = conf("DEN_SPAWN_FLOOR_GIB")
    try:
        v = float(str(raw).split("#", 1)[0].strip()) if raw else SPAWN_FLOOR_DEFAULT_GIB
    except ValueError:
        v = SPAWN_FLOOR_DEFAULT_GIB
    # Never below memguard's floor + 2 (conf.sh's lint says so too): a lower
    # gate sits inside the shedder's stop and kill zone (den_spark.thresholds).
    return v if v > SPAWN_FLOOR_DEFAULT_GIB else SPAWN_FLOOR_DEFAULT_GIB


def eval_interlock(run_dir: str) -> str | None:
    """Why agent-type spawns are refused right now, or None."""
    for k in EVAL_MARKERS:
        if (os.environ.get(k) or "").strip():
            return f"{k} is set in beast-chat's environment"
    # eval-arm.lock, written by evals/profile.py and evals/campaign.py
    # (agents/eval_lock.py): a lock whose eval is gone is stale and ignored;
    # one that is not the tooling's JSON (written by hand) counts.
    st = eval_lock.state(run_dir)
    if st["live"]:
        return f"an eval arm is running (eval-arm.lock: {st['reason']})"
    return None


def repaint_bytes(snapshot: bytes, cursor: tuple | None) -> bytes:
    """A capture-pane snapshot as bytes a fresh xterm can be fed: the last
    SNAPSHOT_MAX bytes from a line start, CRLF line ends, and the cursor
    put back where tmux has it."""
    raw = snapshot or b""
    if len(raw) > SNAPSHOT_MAX:
        raw = raw[-SNAPSHOT_MAX:]
        nl = raw.find(b"\n")
        raw = raw[nl + 1:] if nl >= 0 else raw
    if raw.endswith(b"\n"):
        raw = raw[:-1]
    body = raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    if cursor:
        x, y = cursor
        body += b"\x1b[0m\x1b[%d;%dH" % (y + 1, x + 1)
    return body


# ---------------------------------------------------------------------------
# The API
# ---------------------------------------------------------------------------


class DenApi:
    """Everything the den routes share: the den, the pump, rings, status,
    leases, buckets and the audit trail. One per beast-chat app."""

    def __init__(self, gates, *, run_dir: str, poll: float = 0.25,
                 heartbeat: float = 15.0, auth_recheck: float = 5.0,
                 notifier=None, clock=time.monotonic) -> None:
        self.g = gates
        self.run_dir = run_dir
        self.poll = poll
        self.heartbeat = heartbeat
        self.auth_recheck = auth_recheck
        self.notifier = notifier
        self.clock = clock
        self.ddir = den.den_dir()
        self.problem = ""
        try:
            self.den: den.Den | None = den.Den(holder=make_holder(self.ddir),
                                               ddir=self.ddir)
        except den.DenError as exc:
            self.den = None
            self.problem = str(exc)
        self.lock = threading.RLock()
        self.rings: dict[str, Ring] = {}
        self.parsers: dict[str, den_status.StatusParser] = {}
        self.models: dict[str, den_status.StatusModel] = {}
        self.terms: dict[str, dict] = {}            # tid -> registry entry
        self.sizes: dict[str, tuple] = {}
        self.leases: dict[str, dict] = {}           # tid -> lease
        self.buckets: dict[str, Bucket] = {}
        self.rate_hits: dict[str, deque] = {}
        self.read_hits: dict[str, deque] = {}
        self.subs: dict[str, int] = {}
        self.subs_by_dev: dict[str, int] = {}
        self.tallies: dict[str, dict] = {}          # lease id -> input tally
        self.probe_bucket: dict = {}
        self.pushed: dict[str, tuple] = {}
        self.denials: dict[str, list] = {}
        self.audit_path = os.path.join(run_dir, "den-audit.jsonl")
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._watch_fd: int | None = None
        self._last_reconcile = float("-inf")
        self.epoch: str | None = None
        self.vendor = load_vendor()

    # -- audit -------------------------------------------------------------
    @staticmethod
    def _clip(v, n: int = AUDIT_FIELD_MAX):
        return v[:n] + "…" if isinstance(v, str) and len(v) > n else v

    def _admit_denial(self, peer: str) -> bool:
        now = self.clock()
        with self.lock:
            slot = self.denials.get(peer)
            if slot is None or now - slot[0] >= 60.0:
                if len(self.denials) >= 1024 and peer not in self.denials:
                    self.denials.pop(next(iter(self.denials)))
                self.denials[peer] = [now, 1]
                return True
            if slot[1] < AUDIT_DENIALS_PER_MIN:
                slot[1] += 1
                return True
            return False

    def _write_audit(self, row: dict) -> None:
        # The den's one writer (0600, rotated at AUDIT_MAX_BYTES): den_spark's
        # shed and drain rows go through it too. Never raises.
        den.write_audit(row, path=self.audit_path, max_bytes=AUDIT_MAX_BYTES)

    def audit(self, principal: dict | None, route: str, term: str | None,
              outcome: str, ms: int = 0, extra: dict | None = None,
              sample: str | None = None) -> None:
        """One audit row. A 4xx from an unverified caller is sampled per
        peer (AUDIT_DENIALS_PER_MIN); `sample` names a key to sample a
        verified caller's 4xx on too (input denials, per device), so a
        stuck client cannot flood the file."""
        p = principal or {}
        verified = bool(p.get("verified"))
        row = {"ts": _now_iso(), "login": self._clip(p.get("login")),
               "device": self._clip(p.get("device")), "verified": verified,
               "peer": p.get("peer"), "route": route,
               "term": self._clip(term), "outcome": outcome, "ms": ms}
        if extra:
            row.update(extra)
        if outcome.startswith("http_4") and (sample is not None or not verified) \
                and not self._admit_denial(sample or str(p.get("peer"))):
            return
        self._write_audit(row)

    @contextlib.contextmanager
    def audited(self, route: str, request: Request, term: str | None = None):
        t0 = self.clock()
        ctx = {"principal": self.g.claimed(request), "outcome": "ok",
               "extra": {}, "term": term, "skip": False}
        try:
            yield ctx
        except HTTPException as e:
            ctx["outcome"] = f"http_{e.status_code}"
            raise
        except Exception:
            ctx["outcome"] = "error"
            raise
        finally:
            if not ctx["skip"] or ctx["outcome"] != "ok":
                self.audit(ctx["principal"], route, ctx["term"], ctx["outcome"],
                           int((self.clock() - t0) * 1000), ctx["extra"])

    def _tally(self, lease: dict, nbytes: int, *, refused: bool = False) -> None:
        """Input is audited as counts per lease per minute, never text."""
        now = self.clock()
        with self.lock:
            t = self.tallies.get(lease["id"])
            if t is not None and now - t["since"] >= 60.0:
                self._flush_tally(lease["id"])
                t = None
            if t is None:
                t = self.tallies[lease["id"]] = {
                    "since": now, "posts": 0, "bytes": 0, "refused": 0,
                    "term": lease["tid"], "principal": dict(lease["principal"])}
            if refused:
                t["refused"] += 1
            else:
                t["posts"] += 1
                t["bytes"] += nbytes

    def _flush_tally(self, lease_id: str) -> None:
        with self.lock:
            t = self.tallies.pop(lease_id, None)
        if t and (t["posts"] or t["refused"]):
            self.audit(t["principal"], "input", t["term"], "tally", 0,
                       {"lease": lease_id, "posts": t["posts"], "bytes": t["bytes"],
                        "refused": t["refused"],
                        "window_s": round(self.clock() - t["since"], 1)})

    def flush_stale_tallies(self, force: bool = False) -> None:
        now = self.clock()
        with self.lock:
            stale = [k for k, t in self.tallies.items()
                     if force or now - t["since"] >= 60.0]
        for k in stale:
            self._flush_tally(k)

    # -- auth --------------------------------------------------------------
    def _origin_ok(self, request: Request) -> bool:
        origin = request.headers.get("origin")
        if not origin:
            return True                      # curl, the CLI: no browser, no CSRF
        host = (request.headers.get("host") or "").lower()
        try:
            o = urllib.parse.urlsplit(origin)
        except ValueError:
            return False
        return bool(o.netloc) and o.netloc.lower() == host

    def principal(self, request: Request, tier: str) -> dict:
        """The caller for `tier` ('list' | 'content' | 'write'), or 404."""
        g = self.g
        try:
            p = g.read_gate(request)
        except HTTPException:
            p = None
        if p is not None and p.get("local"):
            if tier == "write" and not self._origin_ok(request):
                raise HTTPException(status_code=404, detail="Not Found")
            return p
        need = READ_SCOPES if tier in ("list", "content") else (WRITE_SCOPE,)
        dev = g.device_for(request, need)
        if p is None:
            if dev is None:
                raise HTTPException(status_code=404, detail="Not Found")
            p = {"login": f"device:{dev.get('id') or 'device'}", "local": False,
                 "verified": True, "peer": g.peer_of(request)}
        if tier == "list":
            # The key's device, when one came: a lease is filed under it, so
            # without it the operator's own lease would list as someone
            # else's ("mine": false). The locality token returned above.
            if dev is not None:
                p = dict(p, device=dev.get("id") or "device")
            return p
        if dev is None:
            raise HTTPException(status_code=404, detail="Not Found")
        if tier == "write" and not self._origin_ok(request):
            raise HTTPException(status_code=404, detail="Not Found")
        out = dict(p)
        out["device"] = dev.get("id") or "device"
        return out

    def rate_check(self, device: str, *, read: bool = False) -> None:
        """Per device per minute: writes (new / lease / kill), or with
        read=True stream opens and screen reads, each its own budget."""
        now = self.clock()
        table, limit, what = ((self.read_hits, READ_RATE_PER_MIN, "read")
                              if read else
                              (self.rate_hits, WRITE_RATE_PER_MIN, "write"))
        with self.lock:
            q = table.setdefault(device, deque())
            while q and now - q[0] > 60.0:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(status_code=429, detail=f"den {what} rate limit",
                                    headers={"Retry-After": "5"})
            q.append(now)

    def bucket_take(self, device: str, nbytes: int) -> None:
        with self.lock:
            b = self.buckets.get(device)
            if b is None:
                b = self.buckets[device] = Bucket(self.clock)
            wait = b.take(nbytes)
        if wait:
            raise HTTPException(status_code=429, detail="typing faster than the den takes input",
                                headers={"Retry-After": str(max(1, int(wait + 0.999)))})

    # -- terminals ---------------------------------------------------------
    def _need_den(self) -> den.Den:
        if self.den is None:
            raise HTTPException(status_code=503,
                                detail=f"the den cannot run here: {self.problem}")
        return self.den

    def reconcile(self, force: bool = False) -> None:
        """Refresh the terminal cache from the registry and tmux. Pushes a
        single notice for terminals newly lost (a reboot, a tmux crash)."""
        if self.den is None:
            return
        now = self.clock()
        if not force and now - self._last_reconcile < RECONCILE_S:
            return
        self._last_reconcile = now
        try:
            lost = self.den.reconcile()
            # What reconcile itself saw under the registry lock: no second
            # round of tmux calls and registry read every pass.
            seen = getattr(self.den, "last_seen", None)
            if seen is not None:
                epoch, panes, terms = seen
            else:
                epoch = self.den.holder.epoch()
                panes = self.den.holder.terminals() if epoch else {}
                terms = self.den.registry.all()
        except (den.DenError, OSError) as exc:
            self.problem = str(exc)
            return
        with self.lock:
            self.epoch = epoch
            self.terms = {t["tid"]: t for t in terms}
            # What tmux holds right now, and at what size: a killed window
            # leaves this map, so held() stops answering for it at once.
            self.sizes = {tid: (info.cols, info.rows) for tid, info in panes.items()}
            for t in terms:
                tid = t["tid"]
                m = self.models.setdefault(tid, den_status.StatusModel())
                self.parsers.setdefault(tid, den_status.StatusParser())
                if t.get("state") != "live" and not m.is_exited:
                    m.exited(t.get("exit_status"))
                    self._lease_drop(tid)
            for tid in list(self.rings):
                if tid not in self.terms:
                    self._forget(tid)
            states = {tid: self.models[tid].state for tid in self.terms}
        for tid, st in states.items():
            self._maybe_push(tid, st)
        if lost:
            self._push_lost(len(lost))

    def _forget(self, tid: str) -> None:
        for d in (self.rings, self.parsers, self.models, self.sizes, self.subs,
                  self.pushed):
            d.pop(tid, None)
        self._lease_drop(tid)

    def term(self, tid: str) -> dict:
        """A registry entry, or 404 (an unknown id is never a 409)."""
        if not den.TID_RE.match(tid or ""):
            raise HTTPException(status_code=404, detail="Not Found")
        self.reconcile()
        with self.lock:
            t = self.terms.get(tid)
        if t is None:
            self.reconcile(force=True)
            with self.lock:
                t = self.terms.get(tid)
        if t is None:
            raise HTTPException(status_code=404, detail="Not Found")
        return t

    def held(self, t: dict) -> bool:
        """Does tmux still hold this terminal (live, or exited but kept)?"""
        with self.lock:
            return t.get("state") in ("live", "exited") and self.epoch is not None \
                and str(t.get("epoch")) == str(self.epoch) and t["tid"] in self.sizes

    def view(self, t: dict, principal: dict | None = None) -> dict:
        tid = t["tid"]
        with self.lock:
            m = self.models.get(tid)
            status = m.summary() if m else {"state": "idle"}
            lease = self._lease_live(tid)
            size = self.sizes.get(tid)
        mine = bool(lease and principal and lease["device"] == principal.get("device"))
        return {
            "tid": tid, "recipe": t.get("recipe"), "arg": t.get("arg"),
            "title": t.get("title"), "cwd": t.get("cwd"), "host": t.get("host"),
            "state": t.get("state"), "created": t.get("created"),
            "ended": t.get("ended"), "exit_status": t.get("exit_status"),
            "started_by": t.get("started_by"),
            "read_only": bool(t.get("read_only")), "eval": bool(t.get("eval")),
            "input": not (t.get("read_only") or t.get("eval")) and t.get("state") == "live",
            "status": {k: status.get(k) for k in ("state", "kind", "turns", "attention")},
            "size": list(size) if size else None,
            "lease": ({"held": True, "mine": mine,
                       "device": lease["device"] if mine else None}
                      if lease else {"held": False, "mine": False, "device": None}),
        }

    # -- leases ------------------------------------------------------------
    def _lease_live(self, tid: str) -> dict | None:
        lease = self.leases.get(tid)
        if lease and self.clock() - lease["at"] > LEASE_TTL_S:
            self._lease_drop(tid)
            return None
        return lease

    def _lease_drop(self, tid: str) -> None:
        lease = self.leases.pop(tid, None)
        if lease:
            self._flush_tally(lease["id"])

    def need_lease(self, tid: str, principal: dict, lease_id: str) -> dict:
        with self.lock:
            lease = self._lease_live(tid)
            if lease is None or lease["device"] != principal.get("device") \
                    or not lease_id or not secrets.compare_digest(
                        lease["id"].encode(), str(lease_id).encode()):
                raise HTTPException(status_code=409,
                                    detail="you do not hold this terminal's writer lease — take it first")
            lease["at"] = self.clock()
            return lease

    # -- the pump ----------------------------------------------------------
    def start(self) -> None:
        """Start the pump thread (idempotent). beast-chat's main() calls it
        once at boot; a stream also starts it on demand."""
        if self.den is None:
            return
        with self.lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="den-pump",
                                            daemon=True)
            self._thread.start()
        # beast-den M4: the memory shedder rides beside the pump (off unless
        # DEN_SHED / DEN_SPARK; agents/den_spark.py).
        with contextlib.suppress(Exception):
            import den_spark
            den_spark.attach_shedder(self)

    def stop(self) -> None:
        self._stop.set()
        with contextlib.suppress(Exception):
            import den_spark
            den_spark.detach_shedder(self)
        t = self._thread
        if t is not None:
            t.join(timeout=5)
        if self.den is not None:
            self.den.holder.close()
        self._release_watch()
        self.flush_stale_tallies(force=True)

    def _try_watch(self) -> bool:
        """Hold the host's probe-answering lock (den.Den.watch uses the same
        file), so exactly one watcher answers OSC 7501 probes."""
        if self._watch_fd is not None:
            return True
        try:
            den.secure_dir(self.ddir)
            fd = os.open(os.path.join(self.ddir, ".watch.lock"),
                         os.O_RDWR | os.O_CREAT, 0o600)
        except (OSError, den.DenError):
            return False
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        self._watch_fd = fd
        return True

    def _release_watch(self) -> None:
        fd, self._watch_fd = self._watch_fd, None
        if fd is not None:
            with contextlib.suppress(OSError):
                os.close(fd)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.pump_once(timeout=self.poll)
            except Exception as exc:        # noqa: BLE001  the pump never dies
                self.problem = f"pump: {type(exc).__name__}: {exc}"
                self._stop.wait(1.0)

    def pump_once(self, timeout: float = 0.0) -> None:
        """One pass: reconcile when due, then drain holder events for up to
        `timeout` seconds. Tests call it directly."""
        self.reconcile()
        self._try_watch()
        self.flush_stale_tallies()
        with self.lock:
            live = any(t.get("state") == "live" for t in self.terms.values())
        if not live:
            if timeout:
                self._stop.wait(timeout)
            return
        deadline = self.clock() + timeout
        for tid, _seq, data in self.den.holder.events(timeout=timeout or 0.001):
            self.feed(tid, data)
            if self.clock() >= deadline or self._stop.is_set():
                break

    def feed(self, tid: str, data: bytes | None) -> None:
        """Holder bytes for one terminal: into its ring, its parser, and
        (for a probe) the fixed reply."""
        if not den.TID_RE.match(tid or ""):
            return
        replies = 0
        with self.lock:
            ring = self.rings.get(tid)
            if ring is None:
                ring = self.rings[tid] = Ring()
            parser = self.parsers.setdefault(tid, den_status.StatusParser())
            model = self.models.setdefault(tid, den_status.StatusModel())
            if data is None:
                ring.gap()
                parser.reset()
                return
            ring.append(data)
            # Input to a read-only (watch-*) or eval-flagged terminal is
            # refused for its whole life: the probe reply is input too.
            t = self.terms.get(tid) or {}
            writable = (t.get("state") == "live" and not t.get("read_only")
                        and not t.get("eval"))
            for ev in parser.feed(data):
                if isinstance(ev, den_status.Probe):
                    if writable and self._watch_fd is not None and \
                            not getattr(self.den.holder, "answers_probes", False) and \
                            den.Den._probe_ok(self.probe_bucket, tid):
                        replies += 1
                    continue
                model.apply(ev)
            state = model.state
        for _ in range(replies):
            with contextlib.suppress(den.DenError):
                self.den.holder.send(tid, den_status.PROBE_REPLY)
        self._maybe_push(tid, state)

    # -- push --------------------------------------------------------------
    def _role(self) -> str:
        return den._plain_title(conf("DEN_HOST_ROLE") or "local")[:32] or "local"

    def _send(self, title: str, body: str, click: str) -> None:
        n = self.notifier
        if n is None:
            return
        threading.Thread(target=lambda: n.send(title=title, body=body, click=click,
                                               tags="computer"),
                         name="den-push", daemon=True).start()

    def _link(self, tid: str = "") -> str:
        base = ""
        with contextlib.suppress(Exception):
            base = (self.notifier.public_url or "").rstrip("/")
        if not base:
            return ""
        return f"{base}/#/den/{tid}" if tid else f"{base}/#/den"

    def _maybe_push(self, tid: str, state: str) -> None:
        """Push on entering blocked/done/error/exited. The payload is the
        host role, the id's last 8 characters and the state: never report
        text, never a title."""
        now = self.clock()
        with self.lock:
            prev = self.pushed.get(tid)
            if prev is None:
                # First sight (a boot, a fresh pump): remember, do not push
                # the whole registry's history at the operator.
                self.pushed[tid] = (state, float("-inf"))
                return
            pstate, pat = prev
            if pstate == state:
                return
            self.pushed[tid] = (state, pat)
            if state not in PUSH_STATES or now - pat < PUSH_MIN_INTERVAL_S:
                return
            self.pushed[tid] = (state, now)
        tid8 = tid[-8:]
        self._send(f"den {self._role()} {tid8} {state}",
                   f"den terminal {tid8} is {state}", self._link(tid))

    def _push_lost(self, n: int) -> None:
        self._send(f"den {self._role()}: {n} terminal(s) lost",
                   f"{n} den terminal(s) lost (the host or its tmux server restarted)",
                   self._link())


class _Viewer:
    """One open stream's place under the viewer caps. release() is
    idempotent; __del__ is the backstop for a response whose body never
    started (the client left between the headers and the first frame), whose
    generator therefore never runs its `finally` (beast-chat's SseSlot)."""

    def __init__(self, api: "DenApi", tid: str, dev: str = "local") -> None:
        self.api, self.tid, self.dev, self._held = api, tid, dev, True

    def release(self) -> None:
        api = self.api
        with api.lock:
            if not self._held:
                return
            self._held = False
            n = api.subs.get(self.tid, 1) - 1
            if n > 0:
                api.subs[self.tid] = n
            else:
                api.subs.pop(self.tid, None)
            n = api.subs_by_dev.get(self.dev, 1) - 1
            if n > 0:
                api.subs_by_dev[self.dev] = n
            else:
                api.subs_by_dev.pop(self.dev, None)

    __del__ = release


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


async def _json_body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:                       # noqa: BLE001
        raise HTTPException(status_code=400, detail="body must be JSON")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="body must be a JSON object")
    return body


def _str(body: dict, key: str) -> str | None:
    v = body.get(key)
    if v is None or v == "":
        return None
    if not isinstance(v, str):
        raise HTTPException(status_code=400, detail=f"'{key}' must be a string")
    return v


def _int(body: dict, key: str, lo: int, hi: int) -> int | None:
    v = body.get(key)
    if v is None or v == "":
        return None
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        raise HTTPException(status_code=400, detail=f"'{key}' must be an integer")
    try:
        n = int(str(v).strip())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"'{key}' must be an integer")
    return max(lo, min(hi, n))


def _sse(event: str, data: dict, ident: str | None = None) -> str:
    head = f"id: {ident}\n" if ident else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


def _deny(detail: str, status: int = 409):
    raise HTTPException(status_code=status, detail=detail)


def mount(app, gates, *, run_dir: str, poll: float = 0.25, heartbeat: float = 15.0,
          auth_recheck: float = 5.0, notifier=None) -> DenApi:
    """Add the den routes to beast-chat's app and return the shared state.

    `gates` carries beast-chat's own auth helpers: read_gate(request),
    device_for(request, scopes), claimed(request), peer_of(request)."""
    if notifier is not None:
        import den_push  # noqa: PLC0415  (D7: the iOS relay choice)
        notifier = den_push.wrap(notifier)
    api = DenApi(gates, run_dir=run_dir, poll=poll, heartbeat=heartbeat,
                 auth_recheck=auth_recheck, notifier=notifier)
    app.state.den = api

    def snapshot_parts(tid: str) -> tuple[bytes, tuple | None]:
        holder = api.den.holder
        snap = holder.snapshot(tid)
        cur = None
        if isinstance(holder, den.TmuxHolder):
            cp = holder._run("display-message", "-p", "-t", f"={tid}:",
                             "#{cursor_x} #{cursor_y}", check=False)
            parts = cp.stdout.decode().split()
            if len(parts) == 2 and all(p.isdigit() for p in parts):
                cur = (int(parts[0]), int(parts[1]))
        return snap, cur

    # -- vendored xterm.js (ungated like the icon: the same public bytes) --
    @app.get("/vendor/xterm/{name}")
    def vendor(name: str):
        item = api.vendor.get(name)
        if item is None:
            raise HTTPException(status_code=404, detail="Not Found")
        data, mt = item
        return Response(data, media_type=mt, headers={
            "Cache-Control": "public, max-age=86400",
            "X-Content-Type-Options": "nosniff"})

    # -- list tier ---------------------------------------------------------
    @app.get("/api/den/health")
    def health(request: Request):
        with api.audited("GET /api/den/health", request) as ctx:
            ctx["principal"] = api.principal(request, "list")
            epoch = None
            if api.den is not None:
                with contextlib.suppress(den.DenError):
                    epoch = api.den.holder.epoch()
            with api.lock:
                live = sum(1 for t in api.terms.values() if t.get("state") == "live")
                streams = sum(api.subs.values())
            return {"enabled": True, "holder": api.den.holder.name if api.den else None,
                    "server": bool(epoch), "live": live, "streams": streams,
                    "problem": api.problem or None, "pump": bool(
                        api._thread is not None and api._thread.is_alive()),
                    "role": api._role()}

    @app.get("/api/den/terms")
    def list_terms(request: Request, all: str = ""):   # noqa: A002
        with api.audited("GET /api/den/terms", request) as ctx:
            principal = api.principal(request, "list")
            ctx["principal"] = principal
            if api.den is None:
                return {"terms": [], "problem": api.problem}
            api.reconcile(force=True)
            with api.lock:
                terms = list(api.terms.values())
            if all not in ("1", "true", "yes"):
                terms = [t for t in terms if t.get("state") in ("live", "exited")
                         and api.held(t)]
            terms.sort(key=lambda t: str(t.get("created") or ""))
            return {"terms": [api.view(t, principal) for t in terms],
                    "max": den._int_conf("DEN_MAX_TERMINALS", den.DEFAULT_MAX_TERMINALS, 1, 64),
                    "recipes": list(den.recipes())}

    # -- content tier ------------------------------------------------------
    @app.get("/api/den/terms/{tid}/screen")
    def screen(request: Request, tid: str, reader: str = ""):
        with api.audited("GET /screen", request, tid) as ctx:
            ctx["principal"] = api.principal(request, "content")
            api.rate_check(ctx["principal"].get("device") or "local", read=True)
            t = api.term(tid)
            if not api.held(t):
                _deny(f"den terminal {tid} is {t.get('state')}; its screen is gone")
            try:
                if reader in ("1", "true", "yes"):
                    text = api.den.holder.snapshot(tid, joined=True)[-READER_MAX:]
                    out = text.decode("utf-8", "replace").rstrip()
                    ctx["extra"] = {"reader": True, "bytes": len(out)}
                    return {"tid": tid, "reader": True, "text": out}
                snap, cur = snapshot_parts(tid)
            except den.DenError as exc:
                _deny(str(exc))
            data = repaint_bytes(snap, cur)
            ctx["extra"] = {"bytes": len(data)}
            with api.lock:
                size = api.sizes.get(tid)
            return {"tid": tid, "reader": False, "size": list(size) if size else None,
                    "data": base64.b64encode(data).decode()}

    @app.get("/api/den/terms/{tid}/stream")
    def stream(request: Request, tid: str):
        t0 = api.clock()
        try:
            principal = api.principal(request, "content")
            api.rate_check(principal.get("device") or "local", read=True)
            t = api.term(tid)
            if not api.held(t):
                _deny(f"den terminal {tid} is {t.get('state')}; nothing to stream")
        except HTTPException as e:
            api.audit(api.g.claimed(request), "GET /stream", tid, f"http_{e.status_code}",
                      int((api.clock() - t0) * 1000))
            raise
        dev = principal.get("device") or "local"
        with api.lock:
            mine = api.subs.get(tid, 0)
            total = sum(api.subs.values())
            by_dev = api.subs_by_dev.get(dev, 0)
            if mine >= SUBS_PER_TERM or total >= SUBS_TOTAL or by_dev >= SUBS_PER_DEVICE:
                api.audit(principal, "GET /stream", tid, "http_429")
                raise HTTPException(status_code=429, headers={"Retry-After": "5"},
                                    detail=f"too many viewers (at most {SUBS_PER_TERM} per "
                                           f"terminal, {SUBS_PER_DEVICE} per device, "
                                           f"{SUBS_TOTAL} in all)")
            api.subs[tid] = mine + 1
            api.subs_by_dev[dev] = by_dev + 1
            viewer = _Viewer(api, tid, dev)
        api.start()
        cursor = request.headers.get("last-event-id") or request.query_params.get("from")
        api.audit(principal, "GET /stream", tid, "stream_open",
                  int((api.clock() - t0) * 1000))
        return StreamingResponse(
            _stream(request, tid, principal, cursor, viewer), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache, no-transform", "Connection": "keep-alive",
                     "X-Accel-Buffering": "no"})

    async def _stream(request: Request, tid: str, principal: dict, cursor, viewer):
        opened = api.clock()
        sent = 0
        repaints = 0
        reason = "closed"
        try:
            with api.lock:
                ring = api.rings.get(tid)
                if ring is None:
                    ring = api.rings[tid] = Ring()
                seq = ring.parse(cursor)
                # The ring generation this subscriber's seq belongs to. A gap
                # (tmux dropped output) gives the ring a new ident: every
                # position taken before it is stale and gets a repaint.
                sub_ident = ring.ident
                t = api.terms.get(tid) or {}
                size = api.sizes.get(tid)
                m = api.models.get(tid)
                status = m.state if m else "idle"
            yield "retry: 2000\n\n"
            yield _sse("hello", {"tid": tid, "size": list(size) if size else None,
                                 "state": t.get("state"), "status": status,
                                 "read_only": bool(t.get("read_only")),
                                 "eval": bool(t.get("eval")),
                                 "resumed": seq is not None})
            last_status, last_size, last_state = status, size, t.get("state")
            last_auth = last_out = api.clock()
            while True:
                if await request.is_disconnected():
                    return
                now = api.clock()
                if now - last_auth >= api.auth_recheck:
                    last_auth = now
                    try:
                        api.principal(request, "content")
                    except HTTPException:
                        reason = "unauthorized"
                        yield _sse("end", {"tid": tid, "reason": "unauthorized"})
                        return
                if seq is None:
                    # Repaint: a snapshot, then live bytes from where it was taken.
                    with api.lock:
                        ring = api.rings.setdefault(tid, Ring())
                        seq = ring.end
                        ident = sub_ident = ring.ident
                    try:
                        snap, cur = await asyncio.to_thread(snapshot_parts, tid)
                    except den.DenError:
                        reason = "gone"
                        yield _sse("end", {"tid": tid, "reason": "gone"})
                        return
                    data = repaint_bytes(snap, cur)
                    repaints += 1
                    sent += len(data)
                    yield _sse("repaint", {"data": base64.b64encode(data).decode(),
                                           "size": list(last_size) if last_size else None},
                               f"{ident}:{seq}")
                    last_out = api.clock()
                    continue
                with api.lock:
                    ring = api.rings.get(tid)
                    chunk = ring.read(seq) if ring is not None else None
                    ident = ring.ident if ring is not None else ""
                    if ring is None or ident != sub_ident \
                            or ring.parse(f"{ident}:{seq}") is None:
                        chunk = None
                    t = api.terms.get(tid)
                    m = api.models.get(tid)
                    status = m.state if m else "idle"
                    size = api.sizes.get(tid)
                if chunk is None:
                    seq = None                  # fell behind, or a gap: repaint
                    continue
                if chunk:
                    seq += len(chunk)
                    sent += len(chunk)
                    yield _sse("out", {"data": base64.b64encode(chunk).decode()},
                               f"{ident}:{seq}")
                    last_out = api.clock()
                    continue
                if status != last_status:
                    last_status = status
                    yield _sse("status", {"tid": tid, "status": status})
                if size != last_size and size is not None:
                    last_size = size
                    yield _sse("size", {"tid": tid, "size": list(size)})
                state = (t or {}).get("state")
                if t is None or not api.held(t):
                    reason = "gone"
                    yield _sse("end", {"tid": tid, "reason": "gone", "state": state})
                    return
                if state != last_state:
                    last_state = state
                    yield _sse("state", {"tid": tid, "state": state,
                                         "exit_status": t.get("exit_status")})
                if api.clock() - last_out >= api.heartbeat:
                    yield f": hb {int(time.time())}\n\n"
                    last_out = api.clock()
                await asyncio.sleep(api.poll)
        finally:
            viewer.release()
            api.audit(principal, "GET /stream", tid, "stream_close",
                      int((api.clock() - opened) * 1000),
                      {"bytes": sent, "repaints": repaints, "reason": reason})

    # -- write tier --------------------------------------------------------
    @app.post("/api/den/terms")
    async def new_term(request: Request):
        with api.audited("POST /terms", request) as ctx:
            principal = api.principal(request, "write")
            ctx["principal"] = principal
            api.rate_check(principal["device"] or "local")
            d = api._need_den()
            body = await _json_body(request)
            recipe = _str(body, "recipe") or ""
            arg = _str(body, "arg")
            cwd = _str(body, "cwd")
            title = _str(body, "title")
            cols = _int(body, "cols", 10, 1000) or den.DEFAULT_SIZE[0]
            rows = _int(body, "rows", 5, 500) or den.DEFAULT_SIZE[1]
            if recipe not in den.recipes():
                _deny(f"unknown recipe (one of {', '.join(den.recipes())})", 400)
            try:
                plan = await asyncio.to_thread(den.plan_terminal, recipe, arg,
                                               cwd=cwd, title=title)
            except den.DenError as exc:
                _deny(str(exc))
            warnings = []
            # Off the event loop: on macOS each lock holder costs a `ps`.
            lock = await asyncio.to_thread(eval_interlock, api.run_dir)
            if lock and recipe in AGENT_RECIPES:
                _deny(f"agent terminals wait while an eval runs: {lock}")
            if lock:
                warnings.append(f"an eval is running ({lock}); keep this terminal light")
            avail = mem_available_gib()
            floor = spawn_floor_gib()
            ctx["extra"] = {"recipe": recipe, "plan_sha256": plan["sha256"]}
            if body.get("dry_run") is True:
                ctx["extra"]["dry_run"] = True
                return {"dry_run": True, "recipe": plan["recipe"], "arg": plan["arg"],
                        "argv": plan["argv"], "cwd": plan["cwd"], "title": plan["title"],
                        "read_only": plan["read_only"], "eval": plan["eval"],
                        "plan_sha256": plan["sha256"], "warnings": warnings,
                        "mem_available_gib": None if avail is None else round(avail, 2),
                        "spawn_floor_gib": floor}
            confirm = _str(body, "confirm_sha256")
            if not confirm:
                _deny("review the plan first: send dry_run, then confirm_sha256")
            if confirm != plan["sha256"]:
                _deny("what would run changed since you reviewed it — review again")
            if avail is not None and avail < floor:
                _deny(f"not enough memory for a new terminal: {avail:.1f} GiB available, "
                      f"the den needs {floor:.1f} (DEN_SPAWN_FLOOR_GIB)")
            try:
                entry = await asyncio.to_thread(
                    d.new, recipe, arg, cwd=cwd, title=title,
                    started_by=principal["device"] or "local",
                    confirm_sha256=confirm, size=(cols, rows))
            except den.DenError as exc:
                _deny(str(exc))
            await asyncio.to_thread(api.reconcile, True)
            api.start()
            ctx["term"] = entry["tid"]
            ctx["extra"]["cols"], ctx["extra"]["rows"] = cols, rows
            with api.lock:
                t = api.terms.get(entry["tid"]) or entry
            return JSONResponse({"term": api.view(t, principal), "warnings": warnings},
                                status_code=201)

    @app.post("/api/den/terms/{tid}/lease")
    async def lease(request: Request, tid: str):
        with api.audited("POST /lease", request, tid) as ctx:
            principal = api.principal(request, "write")
            ctx["principal"] = principal
            api.rate_check(principal["device"] or "local")
            body = await _json_body(request)
            action = _str(body, "action") or "take"
            t = await asyncio.to_thread(api.term, tid)
            dev = principal["device"] or "local"
            if action == "release":
                with api.lock:
                    cur = api._lease_live(tid)
                    if cur and cur["device"] == dev:
                        api._lease_drop(tid)
                ctx["extra"] = {"action": "release"}
                return {"tid": tid, "held": False}
            if action != "take":
                _deny("action is take or release", 400)
            if t.get("state") != "live":
                _deny(f"den terminal {tid} is {t.get('state')}")
            if t.get("read_only") or t.get("eval"):
                _deny(f"den terminal {tid} takes no input (read-only or eval)")
            lock = await asyncio.to_thread(eval_interlock, api.run_dir)
            if lock:
                _deny(f"den terminals take no input while an eval runs: {lock}")
            cols = _int(body, "cols", 10, 1000)
            rows = _int(body, "rows", 5, 500)
            force = body.get("force") is True
            with api.lock:
                cur = api._lease_live(tid)
                if cur and cur["device"] != dev and not force:
                    _deny("another device holds this terminal's writer lease; "
                          "take it over with force")
                if cur and cur["device"] == dev:
                    # A renew by the holder: the SAME id, refreshed in place.
                    # A new id would 409 every input already in flight with
                    # the old one, and the writer would lose control.
                    cur["at"] = api.clock()
                    new = cur
                else:
                    if cur:
                        api._lease_drop(tid)
                    new = {"id": secrets.token_hex(12), "tid": tid, "device": dev,
                           "at": api.clock(), "principal": {
                               k: principal.get(k)
                               for k in ("login", "device", "verified", "peer")}}
                    api.leases[tid] = new
                before = api.sizes.get(tid)
            out = {"tid": tid, "held": True, "lease": new["id"], "ttl_s": LEASE_TTL_S,
                   "resized": False, "took_over": bool(cur and cur["device"] != dev)}
            if cols and rows and before and tuple(before) != (cols, rows):
                try:
                    await asyncio.to_thread(api.den.holder.resize, tid, cols, rows)
                except den.DenError as exc:
                    _deny(str(exc))
                with api.lock:
                    api.sizes[tid] = (cols, rows)
                out.update(resized=True, size=[cols, rows], previous=list(before),
                           warning=f"taking the lease resized the window from "
                                   f"{before[0]}x{before[1]} to {cols}x{rows}; "
                                   f"other viewers see the new size")
            ctx["extra"] = {"action": "take", "resized": out["resized"],
                            "took_over": out["took_over"]}
            return out

    @app.post("/api/den/terms/{tid}/input")
    async def input_(request: Request, tid: str):
        t0 = api.clock()
        try:
            principal = api.principal(request, "write")
        except HTTPException as e:
            api.audit(api.g.claimed(request), "input", tid, f"http_{e.status_code}",
                      int((api.clock() - t0) * 1000))
            raise
        try:
            body = await _json_body(request)
            raw = _str(body, "data") or ""
            try:
                data = base64.b64decode(raw.encode("ascii"), validate=True)
            except (ValueError, UnicodeEncodeError):
                raise HTTPException(status_code=400, detail="'data' must be base64")
            if len(data) > INPUT_MAX:
                raise HTTPException(status_code=413, detail=f"at most {INPUT_MAX} bytes per post")
            t = await asyncio.to_thread(api.term, tid)
            lease_ = api.need_lease(tid, principal, request.headers.get("x-den-lease") or "")
        except HTTPException as e:
            # Before a lease is known there is no tally to count it in: a
            # bad body, an unknown terminal, a missing or forged lease. Each
            # is a row, sampled per device (a stuck client cannot flood).
            api.audit(principal, "input", tid, f"http_{e.status_code}",
                      int((api.clock() - t0) * 1000),
                      sample=f"device:{principal.get('device') or 'local'}")
            raise
        if t.get("read_only") or t.get("eval") or t.get("state") != "live":
            api._tally(lease_, 0, refused=True)
            _deny(f"den terminal {tid} takes no input")
        lock = await asyncio.to_thread(eval_interlock, api.run_dir)
        if lock:
            # The eval interlock (D8): nothing typed into a den terminal
            # while an arm is measured. Local `den.sh attach` on the host
            # is a tmux client, not den input, and stays the break-glass.
            api._tally(lease_, 0, refused=True)
            _deny(f"den terminals take no input while an eval runs: {lock}")
        try:
            api.bucket_take(principal["device"] or "local", len(data))
        except HTTPException:
            api._tally(lease_, 0, refused=True)
            raise
        if data:
            try:
                await asyncio.to_thread(api.den.holder.send, tid, data)
            except den.DenError as exc:
                api._tally(lease_, 0, refused=True)
                _deny(str(exc))
        api._tally(lease_, len(data))
        return {"ok": True, "bytes": len(data)}

    @app.post("/api/den/terms/{tid}/resize")
    async def resize(request: Request, tid: str):
        with api.audited("POST /resize", request, tid) as ctx:
            principal = api.principal(request, "write")
            ctx["principal"] = principal
            ctx["skip"] = True
            body = await _json_body(request)
            cols = _int(body, "cols", 10, 1000)
            rows = _int(body, "rows", 5, 500)
            if not cols or not rows:
                _deny("cols and rows are required", 400)
            t = await asyncio.to_thread(api.term, tid)
            api.need_lease(tid, principal, request.headers.get("x-den-lease") or "")
            if t.get("state") != "live":
                _deny(f"den terminal {tid} is {t.get('state')}")
            # D8, as for input and the lease: a lease taken just before an
            # arm started does not keep resizing (SIGWINCH, a redraw) a
            # terminal on the measured host.
            lock = await asyncio.to_thread(eval_interlock, api.run_dir)
            if lock:
                _deny(f"den terminals take no input while an eval runs: {lock}")
            api.bucket_take(principal["device"] or "local", 0)
            try:
                await asyncio.to_thread(api.den.holder.resize, tid, cols, rows)
            except den.DenError as exc:
                _deny(str(exc))
            with api.lock:
                api.sizes[tid] = (cols, rows)
            return {"tid": tid, "size": [cols, rows]}

    @app.post("/api/den/terms/{tid}/kill")
    async def kill(request: Request, tid: str):
        with api.audited("POST /kill", request, tid) as ctx:
            principal = api.principal(request, "write")
            ctx["principal"] = principal
            api.rate_check(principal["device"] or "local")
            await _json_body(request)
            await asyncio.to_thread(api.term, tid)
            try:
                t = await asyncio.to_thread(api._need_den().kill, tid)
            except den.DenError as exc:
                _deny(str(exc))
            with api.lock:
                api._lease_drop(tid)
            await asyncio.to_thread(api.reconcile, True)
            return {"tid": tid, "state": t.get("state")}

    # M5: OpenCode's own service behind these same tiers (DEN_OPENCODE=true).
    app.state.den_opencode = None
    if den.opencode_enabled():
        import den_opencode  # noqa: PLC0415
        den_opencode.mount(app, api)
    return api
