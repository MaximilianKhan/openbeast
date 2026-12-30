#!/usr/bin/env python3
"""beast-gate — the identity-aware inference edge for OpenBeast.

WHY THIS EXISTS. llama-server has zero tenancy primitives (verified against
the vendored source): no users, a flat shared API key, opportunistic slot
selection, an unbounded task queue, and no per-caller accounting. Meanwhile
`tailscale serve --https=8443 -> 127.0.0.1:8080` publishes its ENTIRE route
table to the tailnet — /slots and /props metadata, POST /lora-adapters (global
model mutation), GET/DELETE /v1/stream/<conv_id> (read or cancel someone
else's generation). Every remote client therefore collapsed into one
anonymous caller with the run of the box.

beast-gate is the missing hop: the one place on the INFERENCE path where
identity exists. Point `tailscale serve --https=8443` at this instead of
llama-server and you get, per device:

  * per-device bearer keys, hot-reloaded from .run/clients.json — revoke a
    lost laptop without restarting llama-server (which would destroy the
    operator's KV cache and every live stream)
  * a strict path allowlist — the OpenAI surface only; /lora-adapters,
    /slots, /v1/stream, /infill and friends stop existing for remote callers
  * `id_slot` stripped from client bodies (it is unauthenticated, wraps
    modulo the slot count onto another tenant's slot, and jumps the deferred
    queue) and re-injected ONLY from the server-side device->slot map;
    llama-server-internal template knobs (`chat_parser`, `chat_format`, …)
    stripped likewise
  * X-Conversation-Id namespaced per device, so two devices cannot collide
    on — or hijack — each other's stream sessions
  * a token bucket + max-in-flight cap per device: llama-server's queue is an
    unbounded deque with no admission control, so backpressure must live here
  * one audit line per completion, with token usage, and Prometheus /metrics

WHAT IT DELIBERATELY IS NOT. It is not in front of the local command center:
Open WebUI keeps talking to llama-server (or the agent router) on loopback
exactly as before. Enabling the gate changes what the TAILNET sees, not what
the rig does. Off by default.

Env (resolved from openbeast.conf by scripts/lib/conf.sh):
  OPENBEAST_EDGE_PORT          listen port (default 8090)
  OPENBEAST_BIND               bind host (default 127.0.0.1 — keep it loopback
                               and publish via tailscale serve)
  OPENBEAST_LLAMA_UPSTREAM     real llama-server (default http://127.0.0.1:8080)
  OPENBEAST_API_KEY            upstream key, if llama-server runs --api-key
  OPENBEAST_EDGE_RATE_LIMIT    requests/minute per device (default 120)
  OPENBEAST_EDGE_MAX_INFLIGHT  concurrent generations per device (default:
                               OPENBEAST_INFERENCE_SLOTS when set, else 2);
                               a prompt array or n>1 counts prompts x n.
                               A device's registry `max_inflight` (whole
                               number >= 1, `clients.sh max-inflight`)
                               replaces it for that device (clients.sh
                               writes 1 for a `den-*` device, beast-den M4;
                               see device_max_inflight)
  OPENBEAST_EDGE_MAX_BODY      largest request body accepted, in bytes (default
                               8 MiB — see MAX_BODY_BYTES)
  OPENBEAST_EDGE_ALLOW_MEDIA_URLS  "true" = forward image/audio/video parts
                               that name a URL for llama-server to fetch
                               (default false = inline media only — see
                               agents/mediapolicy.py)
  OPENBEAST_INFERENCE_THINKING "on" / "off" = the serving host's thinking
                               default (INFERENCE_THINKING): a chat request
                               that names no thinking control gets
                               chat_template_kwargs.enable_thinking set to
                               it (see _apply_thinking_default). Unset (the
                               default) = bodies forwarded as before
  OPENBEAST_GATE_DEFAULT_MAX_TOKENS  max_tokens for a chat/completions
                               request that sets neither max_tokens nor
                               max_completion_tokens (GATE_DEFAULT_MAX_TOKENS;
                               AGENT_PROFILE=deepseek-best gives 8192). A
                               device's registry `max_tokens_default`
                               overrides it. Unset / 0 = nothing injected
                               (see _apply_max_tokens_default)
  OPENBEAST_GATE_DSML_HEAL     "on" (the default) / "off": repair DeepSeek
                               DSML tool calls that leaked into reply text
                               into structured tool_calls (GATE_DSML_HEAL;
                               agents/dsml_heal.py). Skipped for requests
                               that send x-openbeast-gate-defaults: off
                               (every eval request)
  OPENBEAST_GATE_SCHEMA_INLINE "on" / "off": force the tool-schema pass
                               (agents/schema_inline.py) on or off. Unset
                               (the default) = the serve decides: on when
                               .run/gate-serve.json says schema_compat true
                               (the model switch writes it), else OFF.
                               Never for eval requests
  OPENBEAST_EDGE_ALLOW_ANON    "true" = while there is NO registry file, serve
                               every caller as the "anon" device (default
                               false = fail closed). Ignored for good once
                               .run/clients.json has existed — even emptied
                               by `clients.sh remove`, unreadable, or later
                               deleted (.run/clients.enrolled remembers):
                               then no/unknown key -> 401
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import os
import re
import socket
import sys
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import httpx
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from hydra_caller import HEADER as _HYDRA_CALLER_HEADER
from hydra_caller import CallerToken
import dsml_heal
import schema_inline
import gate_limits
from hostpolicy import IDENTITY_HEADER_PREFIXES
from mediapolicy import remote_media
import obconf

REPO_DIR = os.environ.get("OPENBEAST_REPO_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))
RUN_DIR = os.path.join(REPO_DIR, ".run")
REGISTRY_PATH = os.path.join(RUN_DIR, "clients.json")
# Written next to the registry the first time one exists (by the gate and by
# `clients.sh` saves). Its presence keeps EDGE_ALLOW_ANON off after the
# registry itself is deleted or moved aside; to truly start over as a fresh
# rig, delete both.
ENROLLED_MARKER = "clients.enrolled"
AUDIT_PATH = os.path.join(RUN_DIR, "inference-audit.jsonl")
# Gate-owned last-seen sidecar. Kept OUT of clients.json so the data path
# never rewrites the authorization source (see Registry.touch).
_LASTSEEN_PATH = os.path.join(RUN_DIR, "clients-lastseen.json")
_TOUCH_INTERVAL_S = 60.0
# Proof-of-locality for the /gate/* introspection routes (see _local_token).
_LOCAL_TOKEN_PATH = os.path.join(RUN_DIR, "edge-local.token")
_LOCAL_TOKEN: str | None = None
# Requests larger than this are refused rather than buffered whole in RAM.
# 8 MiB, not the 32 it was: the cap also bounds what ONE request can make the
# gate parse (~90 ms of CPU per MiB for a body that is all tokens), and no
# honest body is near it — a full 262K-token context is ~1 MiB of text, and
# llama-server itself refuses media over 10 MB. Raise it for bigger inline
# media.
# Every numeric knob goes through obconf.env_int/env_float: a typo
# (`EDGE_READ_TIMEOUT=10m`, `600  # bump`) was a ValueError at import and
# the gate, the only identity edge on the inference path, did not start
# (review X11-3). Now it is one warning naming the key, and the default.
MAX_BODY_BYTES = obconf.env_int("OPENBEAST_EDGE_MAX_BODY", 8 * 1024 * 1024, lo=1)
# Bodies above this are sanitized in a worker thread (see gate()); below it
# the thread hop costs more than the parse (worst case ~1.5 ms inline).
_SANITIZE_INLINE_BYTES = 16 * 1024
# One threaded (big-body) sanitize at a time — see gate(). Created lazily
# per event loop: an asyncio.Semaphore binds to the loop that first waits on
# it, and the gate's loop is not running at import time.
_big_sanitize: tuple[object, asyncio.Semaphore] | None = None


def _big_sanitize_gate() -> asyncio.Semaphore:
    global _big_sanitize
    loop = asyncio.get_running_loop()
    if _big_sanitize is None or _big_sanitize[0] is not loop:
        _big_sanitize = (loop, asyncio.Semaphore(1))
    return _big_sanitize[1]

PORT = obconf.env_int("OPENBEAST_EDGE_PORT", 8090, lo=1, hi=65535)
BIND = os.environ.get("OPENBEAST_BIND", "127.0.0.1").strip() or "127.0.0.1"
UPSTREAM = os.environ.get(
    "OPENBEAST_LLAMA_UPSTREAM", "http://127.0.0.1:8080").rstrip("/")
_UPSTREAM_KEY = os.environ.get("OPENBEAST_API_KEY", "").strip()
RATE_LIMIT = obconf.env_int("OPENBEAST_EDGE_RATE_LIMIT", 120, lo=1)


def default_max_inflight(env=os.environ) -> int:
    """The per-device generation cap. EDGE_MAX_INFLIGHT when set; otherwise
    INFERENCE_SLOTS, the concurrency the model server was launched with, so a
    single device can use every stream the server has; otherwise 2. Review
    2026-11-16: the Spark pair serves 4 streams (INFERENCE_SLOTS=4) while the
    gate admitted 2 per device, and a Mac running 3-4 agents got 429s with
    streams idle. extensions/dashboard publishes the same number in
    /api/slot (admission.per_device_inflight)."""
    cap = obconf.env_int("OPENBEAST_EDGE_MAX_INFLIGHT", None, lo=1, env=env)
    if cap is not None:
        return cap
    slots = env.get("OPENBEAST_INFERENCE_SLOTS", "").strip()
    if slots.isdigit() and int(slots) > 0:
        return int(slots)
    return 2


MAX_INFLIGHT = default_max_inflight()
ALLOW_ANON = os.environ.get(
    "OPENBEAST_EDGE_ALLOW_ANON", "false").strip().lower() == "true"
ALLOW_MEDIA_URLS = os.environ.get(
    "OPENBEAST_EDGE_ALLOW_MEDIA_URLS", "false").strip().lower() == "true"


def thinking_default(env=os.environ) -> str | None:
    """INFERENCE_THINKING: "on" / "off", or None (unset or anything else:
    the gate adds nothing). docs/SPARK_HYDRA.md, "Recommended serving
    configuration": spark-1 sets on, because the v5 arms measured
    GLM-5.3-Flash at 51/71 with thinking on against 36/71 off (arms C and
    B), and its TensorFold server thinks only when a request asks."""
    v = env.get("OPENBEAST_INFERENCE_THINKING", "").split("#", 1)[0].strip().lower()
    return v if v in ("on", "off") else None


THINKING_DEFAULT = thinking_default()
# A client that wants its body forwarded with NO gate-side default sends
# this header with the value "off". agents/runner.py sends it on every eval
# request, so an eval run that names no thinking mode still gets the
# server's own default on every host (an eval row is half of a paired
# comparison; the gate must not change what it measures). Never forwarded.
GATE_DEFAULTS_HEADER = "x-openbeast-gate-defaults"
# A request that names any of these already chose how (or whether) to
# think, so the default stays out of it. Top level: llama.cpp's
# reasoning_budget_tokens and the vLLM / OpenAI / OpenRouter / Anthropic
# spellings. Inside chat_template_kwargs: the Qwen/GLM switch and the
# DeepSeek-style `thinking`.
_THINKING_BODY_KEYS = ("enable_thinking", "thinking", "reasoning",
                       "reasoning_effort", "reasoning_budget_tokens",
                       "thinking_budget")
_THINKING_TEMPLATE_KEYS = ("enable_thinking", "thinking")


def _apply_thinking_default(body: dict, default: str | None) -> bool:
    """Set chat_template_kwargs.enable_thinking to the host default on a
    chat body that names no thinking control. True when it did. Anything
    the client said wins: an explicit enable_thinking (true or false), any
    key in _THINKING_BODY_KEYS, or a chat_template_kwargs that is not an
    object (forwarded as sent; the server judges it)."""
    if default not in ("on", "off"):
        return False
    if any(body.get(k) is not None for k in _THINKING_BODY_KEYS):
        return False
    ctk = body.get("chat_template_kwargs")
    if ctk is None:
        ctk = {}
    elif not isinstance(ctk, dict):
        return False
    elif any(ctk.get(k) is not None for k in _THINKING_TEMPLATE_KEYS):
        return False
    body["chat_template_kwargs"] = {**ctk, "enable_thinking": default == "on"}
    return True

def max_tokens_default(env=os.environ) -> int:
    """GATE_DEFAULT_MAX_TOKENS: the max_tokens a generation request that
    names no cap gets, or 0 (unset, 0, or not a whole number: nothing
    injected). Why it exists (docs/SPARK_HYDRA.md, "beast-gate's default
    max_tokens"; docs/reports/DEEPSEEK_SERVING_OPT-2026-11-25.md): TensorFold
    on the Spark pair reserves a request's whole reply budget in the shared
    524,288-token KV pool, and a request with no max_tokens reserves the
    engine's 32,768 default. With 47-92K-token prompts that held concurrency
    near 4 of the 8 slots and evicted cached prefixes, while replies average
    1.1-1.4K tokens. 8192 is the DeepSeek best config's own turn cap (T2,
    AGENT_MAX_TOKENS=8192)."""
    raw = env.get("OPENBEAST_GATE_DEFAULT_MAX_TOKENS", "").split("#", 1)[0].strip()
    if not raw.isdigit():
        if raw:
            print(f"[beast-gate] GATE_DEFAULT_MAX_TOKENS={raw[:32]!r} is not a "
                  "whole number: no default max_tokens", file=sys.stderr, flush=True)
        return 0
    return int(raw)


MAX_TOKENS_DEFAULT = max_tokens_default()


def dsml_heal_default(env=os.environ) -> bool:
    """GATE_DSML_HEAL: whether the gate repairs DSML tool calls that leaked
    into reply text (agents/dsml_heal.py). On unless set to off / 0 / false /
    no. Why on: deep in a long conversation DeepSeek V4.1 sometimes writes a
    variant of its tool-call markup the engine does not parse (2026-12-20,
    `<｜DSML｜ calls>`), and the client then runs nothing and the turn ends.
    Requests that opt out of gate defaults (GATE_DEFAULTS_HEADER: every eval
    request) are never repaired, so measured rows see the engine as is."""
    v = env.get("OPENBEAST_GATE_DSML_HEAL", "").split("#", 1)[0].strip().lower()
    if v in ("off", "0", "false", "no"):
        return False
    if v and v not in ("on", "1", "true", "yes"):
        print(f"[beast-gate] GATE_DSML_HEAL={v[:32]!r} is not on or off: on",
              file=sys.stderr, flush=True)
    return True


DSML_HEAL = dsml_heal_default()


def schema_inline_default(env=os.environ) -> bool | None:
    """GATE_SCHEMA_INLINE: the operator's explicit choice for the gate's
    tool-schema compatibility pass (agents/schema_inline.py: inline local
    `$ref`s, drop string patterns not anchored at both ends, required
    properties first). True for on / 1 / true / yes, False for off / 0 /
    false / no, None when unset or anything else: then the serve decides.

    The pass is OFF by default (Max, 2026-12-23) and ON for the serves that
    declare they need it, in .run/gate-serve.json (agents/gate_limits.py,
    written by beast-spark's switches and start.sh; live, no restart). An
    engine whose forced-tool grammar does all three itself (Mia's 1214 recipe
    v1.6.1, patch 0123) declares it off. Why each engine needs it:
    TensorFold before 0123 cannot enforce tool_choice "required" on a schema
    with `$ref` and reads an unanchored pattern as a whole-value match;
    llama.cpp's grammar rejects a pattern without ^...$. Skipped for
    requests that opt out of gate defaults (evals)."""
    v = env.get("OPENBEAST_GATE_SCHEMA_INLINE", "").split("#", 1)[0].strip().lower()
    if v in ("on", "1", "true", "yes"):
        return True
    if v in ("off", "0", "false", "no"):
        return False
    if v:
        print(f"[beast-gate] GATE_SCHEMA_INLINE={v[:32]!r} is not on or off: "
              "the serve's declaration decides", file=sys.stderr, flush=True)
    return None


SCHEMA_INLINE = schema_inline_default()
# The two defaults above are what the gate STARTED with. .run/gate-limits.json
# (agents/gate_limits.py, written by scripts/limits.sh) overrides either with
# no restart; the file is stat-ed per request and re-read when it changed. A
# missing or malformed file overrides nothing.
LIVE_LIMITS = gate_limits.Live(gate_limits.path_for(RUN_DIR))
# What the serving engine needs from the gate (.run/gate-serve.json): written
# by the model switch, re-read the same way.
LIVE_SERVE = gate_limits.Live(gate_limits.serve_path_for(RUN_DIR), gate_limits.clean_serve)


def live_schema_inline() -> tuple[bool, str]:
    """(whether the schema pass runs, where that came from): the explicit
    env (OPENBEAST_GATE_SCHEMA_INLINE / openbeast.conf GATE_SCHEMA_INLINE),
    else the serve's declaration, else off."""
    if SCHEMA_INLINE is not None:
        return SCHEMA_INLINE, "env"
    v = LIVE_SERVE.schema_compat()
    if v is not None:
        return v, "serve"
    return False, "default"


def live_max_tokens_default() -> int:
    return LIVE_LIMITS.max_tokens(MAX_TOKENS_DEFAULT)


def live_thinking_default() -> str | None:
    return LIVE_LIMITS.thinking(THINKING_DEFAULT)
# Any of these in the body is the client's own reply cap, honoured as sent
# (never clamped up or down). n_predict is llama.cpp's native spelling.
_MAX_TOKENS_KEYS = ("max_tokens", "max_completion_tokens", "n_predict")
# The generation endpoints. /v1/embeddings generates nothing.
_MAX_TOKENS_PATHS = frozenset({"/v1/chat/completions", "/v1/completions"})


def device_max_tokens(device: dict, default: int) -> int:
    """The default max_tokens for this device: its registry
    `max_tokens_default` when that is a whole number (0 = never inject for
    this device), else the gate's `default`. Set with
    `./scripts/clients.sh max-tokens <id> N|default`."""
    v = device.get("max_tokens_default")
    if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
        return v
    return default


def _apply_max_tokens_default(body: dict, n: int) -> bool:
    """Set max_tokens = n on a body that names no reply cap. True when it
    did. A cap is a number, of any sign (-1 is llama.cpp's "no limit", and a
    set cap is never clamped). A key present with JSON null counts as absent
    (OpenAI reads null as unset, and the engine would reserve its own
    default for it), and so does a bool, a string or any other non-number:
    `"max_tokens": false` must not switch the default off."""
    if n <= 0:
        return False
    if any(isinstance(body.get(k), (int, float)) and not isinstance(body.get(k), bool)
           for k in _MAX_TOKENS_KEYS):
        return False
    body["max_tokens"] = n
    return True


# The ONLY paths a remote client may reach. Everything else 404s — a remote
# caller should not be able to tell which of the many llama-server routes
# exist. Keep this list minimal and additive-only; each entry is a decision.
ALLOWED_PATHS = frozenset({
    "/health",
    "/v1/models",
    "/v1/chat/completions",
    "/v1/completions",
    "/v1/embeddings",
})

# The allowlisted endpoints whose body is a JSON object the gate MUST read to
# enforce tenancy (id_slot strip + server-side slot, include_usage). A body it
# cannot parse here is refused, never forwarded — see _sanitize_body.
JSON_PATHS = frozenset({
    "/v1/chat/completions",
    "/v1/completions",
    "/v1/embeddings",
})
# Top-level body keys stripped on every JSON path, like id_slot: llama-server
# reads them from the request but they are its own plumbing, not part of the
# OpenAI API (review R10-01 — CVE-2026-107183 via `chat_parser`). Each is a
# field llama-server SETS for itself while it renders the chat template
# (tools/server/server-common.cpp at our pin). `continue_final_message` is
# deliberately not here: it is a client option parsed from the chat body,
# next to `add_generation_prompt` (assistant prefill), not plumbing.
_SERVER_INTERNAL_KNOBS = (
    "chat_parser", "chat_format", "generation_prompt", "message_delimiters",
)
# No legitimate request nests anywhere near this (a chat body with a deep tool
# schema is ~15-20). The cap must sit far below the ~50k where Python's json
# gives up AND llama-server's nlohmann deep copy overflows its thread stack.
MAX_JSON_DEPTH = 64

# Hop-by-hop headers must not be relayed (same list as agents/router.py).
# Authorization is deliberately ABSENT from the strip list on the RESPONSE
# path but is replaced on the REQUEST path: the device's key never reaches
# llama-server; we substitute the upstream key (or nothing).
_HOP_BY_HOP = {"host", "content-length", "transfer-encoding", "connection"}

# Identity headers a REMOTE client must never be able to assert for itself.
# The agent router gates its spawn path on X-OpenWebUI-User-Role, so letting
# a device set it would be privilege escalation by header.
# x-hydra-caller: the token that makes beast-hydra trust the two above — a
# device must never be able to present one of its own.
_CLIENT_SPOOFABLE = {
    "x-openwebui-user-role", "x-openwebui-user-id", "x-openwebui-user-name",
    "x-openwebui-user-email", "x-openbeast-device", "x-hydra-caller",
}
# ...and, by PREFIX, the whole identity family, as beast-hydra strips it
# (review finding X03-5): a fixed list missed X-OpenWebUI-User-Jwt (the
# router trusts it in JWT mode), X-OpenWebUI-Chat-Id (the router places
# shards by it) and Tailscale-User-* (what hydra and beast-chat read as the
# tailnet user). `x-openbeast-` is the gate's own namespace: the device id
# the gate re-asserts, the rig-local token (a secret, never relayed), the
# beast-chat device key. The one x-openbeast-* header a client may pass
# through is the request id, which hydra mode replaces with the gate's own
# (and HYDRA off forwards untouched, as it always did). No engine reads any
# of these (llama-server, TensorFold and vLLM take the OpenAI body, the
# Authorization the gate substitutes and X-Conversation-Id, none of which
# match).
_CLIENT_SPOOFABLE_PREFIXES = IDENTITY_HEADER_PREFIXES + ("x-openbeast-",)
_CLIENT_PASSTHROUGH = {"x-openbeast-request-id"}


def _client_spoofable(name: str) -> bool:
    n = name.lower()
    if n in _CLIENT_SPOOFABLE:
        return True
    return n.startswith(_CLIENT_SPOOFABLE_PREFIXES) and n not in _CLIENT_PASSTHROUGH

# beast-hydra (HYDRA=true): the gate vouches for the device it authenticated
# with X-Hydra-Caller, and hands hydra its request id so the two audits join.
# Unconfigured (OPENBEAST_HYDRA_CALLER_TOKEN_FILE unset — every stack without
# hydra) the upstream headers are exactly what they always were.
_HYDRA_CALLER = CallerToken()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Device registry — hot-reloaded so `clients.sh revoke` takes effect without
# a restart (restarting llama-server would evict every live conversation).
# ---------------------------------------------------------------------------

class Registry:
    def __init__(self, path: str = REGISTRY_PATH):
        self.path = path
        self._mtime = None
        self._by_hash: dict[str, dict] = {}
        self._present = False
        # The FILE is there, parsed or not. Distinct from _present (a map was
        # loaded from it) — see `exists`.
        self._exists = False
        self._missing = True
        # Sticky "a registry has existed here": the marker survives the file
        # being deleted or moved aside (see `exists`).
        self._marker = os.path.join(os.path.dirname(path) or ".",
                                    ENROLLED_MARKER)
        self._ever = False
        self._bad_stamp = None
        self._touched: dict[str, float] = {}
        self.reload()

    def _mark_enrolled(self) -> None:
        """Persist that this rig has had a registry (once per process)."""
        if self._ever:
            return
        self._ever = True
        try:
            fd = os.open(self._marker, os.O_WRONLY | os.O_CREAT, 0o600)
            os.close(fd)
        except OSError:
            pass    # the in-process flag still holds until a restart

    def reload(self) -> None:
        try:
            st = os.stat(self.path)
        except OSError as e:
            self._by_hash, self._present, self._mtime = {}, False, 0.0
            # Only a file that is really GONE may read as "never enrolled",
            # and only if no registry was ever seen: a moved-aside, deleted
            # or un-stat-able (EACCES) registry must keep the gate closed,
            # not hand EDGE_ALLOW_ANON every tailnet peer.
            self._missing = isinstance(e, FileNotFoundError)
            self._exists = (not self._missing
                            or self._ever or os.path.exists(self._marker))
            return
        self._exists = True
        self._missing = False
        self._mark_enrolled()
        # mtime alone is not enough: two writes inside the same filesystem
        # timestamp tick (mtime granularity can be 1s) would leave a stale
        # map — and a stale map means a MISSED REVOCATION. Key the cache on
        # (mtime, size, inode) so same-second edits are still noticed.
        stamp = (st.st_mtime, st.st_size, st.st_ino)
        if stamp == self._mtime:
            return
        try:
            with open(self.path) as f:
                data = json.load(f)
            # The wrong SHAPE is as unusable as a parse error (and used to
            # be an AttributeError out of every request).
            devices = data.get("devices", [])
            by_hash = {}
            for dev in devices:
                key_hash = (dev.get("key_sha256") or "").strip().lower()
                if key_hash:
                    by_hash[key_hash] = dev
        except (OSError, ValueError, AttributeError, TypeError) as e:
            # A half-written or corrupt registry must NOT silently open the
            # door: keep serving the last good map. On a FIRST load there is
            # no last good map — `exists` is what keeps that closed. Said
            # once per bad file, not once per request.
            if stamp != self._bad_stamp:
                self._bad_stamp = stamp
                _log(f"ERROR: {self.path} exists but cannot be read as a "
                     f"device registry ({type(e).__name__}) — "
                     + ("serving the last good copy" if self._present else
                        "refusing every caller")
                     + " until it is repaired: ./scripts/clients.sh list "
                     "names the fault; restore the file or move it aside "
                     "and re-enroll")
            return
        self._by_hash = by_hash
        self._present = True
        self._mtime = stamp

    @property
    def configured(self) -> bool:
        """True when a registry exists with at least one device.

        Reloads first — deliberately. Without this, a gate that started before
        the first device was enrolled would never notice the registry
        appearing: `configured` stays False, so `lookup()` (the only other
        reload caller) is unreachable, and every request 401s until a
        restart. That would break both the hot-reload contract and start.sh's
        own printed "enroll a device" instructions. reload() is stat-gated,
        so the steady-state cost is one os.stat.
        """
        self.reload()
        return self._present and bool(self._by_hash)

    @property
    def exists(self) -> bool:
        """True when the registry FILE is there — empty or unreadable too.

        This, not `configured`, decides whether EDGE_ALLOW_ANON may apply.
        Enrollment having happened at all is the operator's statement that
        callers are identified, and two states used to read as "no registry"
        and reopen the gate to every tailnet peer: `clients.sh remove` of the
        last device (which re-admitted the very key it removed), and a file
        truncated before a gate restart (no last good map to keep).

        It is also STICKY: once a registry has existed — seen by this
        process, or recorded by the ENROLLED_MARKER beside it — a deleted or
        moved-aside file (the repair advice for a corrupt one) still counts,
        and so does one that cannot even be stat'ed. Only a rig that has
        never had a registry can be anonymous.
        """
        self.reload()
        return self._exists

    def lookup(self, presented_key: str) -> dict | None:
        """Device for a bearer key, or None. Revoked devices return None."""
        self.reload()
        digest = hashlib.sha256(presented_key.encode()).hexdigest()
        # compare_digest against every candidate: constant-time per entry, and
        # a dict hit on a hex digest is not itself a secret-dependent branch.
        for key_hash, dev in self._by_hash.items():
            if hmac.compare_digest(key_hash, digest):
                return None if dev.get("revoked_at") else dev
        return None

    def touch(self, device_id: str, uid: str | None = None) -> None:
        """Record last-seen in a GATE-OWNED sidecar, throttled.

        Deliberately does NOT write clients.json. Two reasons, both learned
        the hard way:
          1. SAFETY — an unlocked read-modify-write of the registry races
             `clients.sh revoke`: a touch that read the file before the
             revoke and wrote after it silently RESURRECTS a revoked device.
             Never let the data path rewrite the authorization source.
          2. WEAR + LATENCY — the old version rewrote the whole registry on
             every single request, synchronously, on the event loop. That is
             gratuitous disk churn (see the SSD-wear item in docs/TODO.md)
             and it blocked concurrent streams.
        `clients.sh list/show` merges this file for display.

        The sidecar is keyed by the id (that is what `list` shows), but the
        throttle is keyed by the ENROLLMENT (`uid`): a re-enrolled id must
        get its first last-seen at once, not up to a minute later while the
        sidecar still shows its predecessor's (`clients.sh remove` prunes
        the old entry).
        """
        now = time.monotonic()
        throttle_key = uid or device_id
        last = self._touched.get(throttle_key)
        # `last is None` means never touched -> always write. Do NOT use 0.0 as
        # the sentinel: time.monotonic() is time since BOOT, so on a machine
        # that booted less than _TOUCH_INTERVAL_S ago the arithmetic would
        # silently skip a device's very first last-seen record.
        if last is not None and now - last < _TOUCH_INTERVAL_S:
            return
        self._touched[throttle_key] = now
        try:
            seen = {}
            try:
                with open(_LASTSEEN_PATH) as f:
                    seen = json.load(f) or {}
            except (OSError, ValueError):
                seen = {}
            seen[device_id] = _now()
            fd, tmp = tempfile.mkstemp(prefix=".lastseen-", suffix=".json",
                                       dir=os.path.dirname(_LASTSEEN_PATH))
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "w") as f:
                    json.dump(seen, f)
                os.replace(tmp, _LASTSEEN_PATH)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Per-device admission control. llama-server's queue is unbounded with no
# per-request timeout, so a single remote agent loop can monopolize the rig.
# ---------------------------------------------------------------------------

class Bucket:
    """Token bucket + in-flight cap, per device."""

    def __init__(self, per_min: int, max_inflight: int):
        self.retune(per_min)
        self.tokens = float(self.capacity)
        self.updated = time.monotonic()
        self.inflight = 0
        self.max_inflight = max(1, max_inflight)

    def retune(self, per_min: int) -> None:
        """Adopt a new per-minute limit without dropping in-flight state."""
        self.capacity = max(1, int(per_min))
        self.rate = self.capacity / 60.0
        # Never let a lowered limit leave a device holding more credit than
        # the new ceiling allows.
        if getattr(self, "tokens", 0.0) > self.capacity:
            self.tokens = float(self.capacity)

    def reserve(self, hold: bool = True) -> str | None:
        """Atomically admit one request, or return a refusal reason.

        Check-and-increment MUST happen with no await in between: the caller
        reads the request body (a real suspension point) before proxying, and
        a check-then-act split there let a device blow straight through
        EDGE_MAX_INFLIGHT with concurrent requests.

        hold=False admits a request that creates no generation (/v1/models):
        it pays a rate token but neither needs nor takes an in-flight unit —
        the cap counts generations, not HTTP requests.
        """
        now = time.monotonic()
        self.tokens = min(self.capacity,
                          self.tokens + (now - self.updated) * self.rate)
        self.updated = now
        if self.tokens < 1.0:
            return "rate_limited"
        if hold and self.inflight >= self.max_inflight:
            return "max_inflight"
        self.tokens -= 1.0
        if hold:
            self.inflight += 1
        return None

    def reserve_more(self, extra: int) -> str | None:
        """Atomically widen an admitted request to `extra` more generations.

        A request that fans out (prompt arrays, n) holds one in-flight unit
        per generation it creates upstream, and pays one rate token each —
        otherwise EDGE_MAX_INFLIGHT would bound HTTP requests, not work.
        Same no-await rule as reserve(). Refuses without taking anything.
        """
        if extra <= 0:
            return None
        now = time.monotonic()
        self.tokens = min(self.capacity,
                          self.tokens + (now - self.updated) * self.rate)
        self.updated = now
        if self.tokens < extra:
            return "rate_limited"
        if self.inflight + extra > self.max_inflight:
            return "max_inflight"
        self.tokens -= extra
        self.inflight += extra
        return None

    def release(self, n: int = 1) -> None:
        # Guard against a double-release wedging the counter negative.
        self.inflight = max(0, self.inflight - n)


def device_max_inflight(device: dict, default: int) -> int:
    """The in-flight cap for one device: its registry `max_inflight` when that
    is a whole number >= 1 (bools and strings are ignored), else `default`
    (EDGE_MAX_INFLIGHT / INFERENCE_SLOTS).

    A beast-den host's agent key (`den-*`, beast-den M4) is held to 1 by the
    explicit `max_inflight: 1` clients.sh writes when it enrols one, never
    by its name: a device that merely happens to be called `den-...` keeps
    the gate's default whatever BEAST_DEN says."""
    v = device.get("max_inflight")
    if isinstance(v, int) and not isinstance(v, bool) and v >= 1:
        return v
    return max(1, int(default))


_RATE_WARNED: set = set()


def device_rate_limit(device: dict, default: int) -> int:
    """The per-minute rate for one device: its registry `rate_limit_per_min`
    when that is a whole number >= 1 (an int, or a string of digits; never a
    bool), else `default` (EDGE_RATE_LIMIT), with one warning per device.
    Parsed like device_max_inflight: a bare int() here raised on a
    hand-edited `"120/min"` or `"fast"`, outside gate()'s try, and every
    request from that device became an unaudited 500 (review U005-6).
    clients.sh only ever writes an int or null."""
    v = device.get("rate_limit_per_min")
    if v is None or v == "" or v == 0:
        return max(1, int(default))     # unset / 0: the gate default, as before
    if isinstance(v, str) and v.strip().isdigit():
        v = int(v.strip())
    if isinstance(v, int) and not isinstance(v, bool) and v >= 1:
        return v
    uid = device_uid(device)
    if uid not in _RATE_WARNED:
        _RATE_WARNED.add(uid)
        print(f"[beast-gate] device {str(device.get('id', '?'))[:64]!r}: "
              f"rate_limit_per_min={str(v)[:32]!r} is not a whole number >= 1 "
              f"— using {default}/min", file=sys.stderr, flush=True)
    return max(1, int(default))


class Limiter:
    def __init__(self):
        self._buckets: dict[str, Bucket] = {}

    def bucket(self, device: dict) -> Bucket:
        # Keyed on the ENROLLMENT, not the reusable id: a removed-and-
        # re-enrolled device must start with fresh counters rather than
        # inheriting the previous holder's rate/in-flight state.
        did = device_uid(device)
        per_min = device_rate_limit(device, RATE_LIMIT)
        cap = device_max_inflight(device, MAX_INFLIGHT)
        b = self._buckets.get(did)
        if b is None:
            b = Bucket(per_min, cap)
            self._buckets[did] = b
        elif b.capacity != max(1, per_min):
            # `clients.sh` changed this device's limit — adopt it live rather
            # than caching the value seen at first contact for process life.
            b.retune(per_min)
        if b.max_inflight != cap:
            # `clients.sh max-inflight` changed it: live, like the rate. A
            # lowered cap admits nothing new until in-flight drops below it.
            b.max_inflight = cap
        return b


# ---------------------------------------------------------------------------
# Audit + metrics. Mirrors agents/openapi_tools.py's discipline: record WHAT
# happened and how much it cost, never the content and never key material.
# ---------------------------------------------------------------------------

# Per-device series are keyed on (device id, device_uid): the id is the
# Prometheus label, the uid is the ENROLLMENT. A tenant's /gate/metrics view
# filters on its uid, so a removed-and-re-enrolled id never reads the
# previous holder's usage; the rig's view sums them back under the id.
_METRICS = {
    "requests_total": {},     # (device, uid, path, outcome) -> count
    "denied_total": {},       # reason -> count
    "prompt_tokens": {},      # (device, uid) -> count
    "completion_tokens": {},  # (device, uid) -> count
    "latency_ms": {},         # (device, uid) -> cumulative
    # Forwarded requests that got the gate's default max_tokens (a count;
    # nothing of the request is kept).
    "max_tokens_defaulted": {},  # (device, uid) -> count
    # Tool calls repaired from leaked DSML text (GATE_DSML_HEAL).
    "dsml_healed": {},        # (device, uid) -> count
    # Tool schemas rewritten without $ref (GATE_SCHEMA_INLINE).
    "schemas_inlined": {},    # (device, uid) -> count
}


def device_uid(device: dict) -> str:
    """Stable identity for ONE enrollment of a device.

    The human-facing `id` is reusable: `clients.sh remove laptop-air` then
    `enroll laptop-air` yields a different physical device wearing the same
    name, which would silently conflate two devices in the audit trail (and
    inherit the old one's in-flight counters). Binding the enrollment
    timestamp in makes each enrollment distinct.

    enrolled_at has one-second resolution, so a scripted `remove` + `enroll`
    inside one second would mint the SAME uid. `clients.sh enroll` therefore
    also writes a random `enroll_nonce`, bound in when present. Rows written
    before it existed have none and keep the uid they always had, so audit
    history still joins across the upgrade. A key rotation keeps both
    fields: same device, same uid.
    """
    raw = f"{device.get('id','anon')}:{device.get('enrolled_at','')}"
    nonce = device.get("enroll_nonce")
    if nonce:
        raw += f":{nonce}"
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


def _audit(device: str, user: str | None, path: str, status: int,
           usage: dict | None, ms: int, model: str | None,
           outcome: str, request_id: str = "", uid: str = "",
           extra: dict | None = None) -> None:
    _write_audit_row(_audit_row(device, user, path, status, usage, ms, model,
                                outcome, request_id, uid, extra))
    _meter(device, uid, path, outcome, usage, ms)


def _audit_row(device, user, path, status, usage, ms, model, outcome,
               request_id, uid, extra=None) -> dict:
    row = {
        "ts": _now(),
        "request_id": request_id,
        "device": device,
        # Distinguishes re-enrollments of the same device id; join on this,
        # not `device`, when attributing historical usage.
        "device_uid": uid,
        # CLAIMED by the caller, not authenticated — see docs/BEAST_SLOT.md.
        "user_claimed": user,
        "path": path,
        "model": model,
        "status": status,
        "outcome": outcome,
        "duration_ms": ms,
        "prompt_tokens": (usage or {}).get("prompt_tokens"),
        "completion_tokens": (usage or {}).get("completion_tokens"),
    }
    if extra:
        row.update(extra)
    return row


def _write_audit_row(row: dict) -> None:
    try:
        os.makedirs(RUN_DIR, exist_ok=True)
        fd = os.open(AUDIT_PATH, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write(json.dumps(row) + "\n")
    except Exception:
        pass


def _meter(device, uid, path, outcome, usage, ms) -> None:
    _bump("requests_total", (device, uid, path, outcome))
    if usage:
        _add("prompt_tokens", (device, uid), usage.get("prompt_tokens") or 0)
        _add("completion_tokens", (device, uid),
             usage.get("completion_tokens") or 0)
    _add("latency_ms", (device, uid), ms)


def _bump(metric: str, key) -> None:
    _METRICS[metric][key] = _METRICS[metric].get(key, 0) + 1


def _add(metric: str, key, n: int) -> None:
    _METRICS[metric][key] = _METRICS[metric].get(key, 0) + n


def _esc(v: str) -> str:
    return str(v).replace("\\", "\\\\").replace('"', '\\"')


# ---------------------------------------------------------------------------
# Request handling
# ---------------------------------------------------------------------------

def _log(msg: str) -> None:
    """Operator-visible line (stdout -> .run/stack.log in daemon mode).

    The gate is a security boundary; an admin must be able to answer "why did
    that device get 401/429" without a debugger. Never log key material.
    """
    print(f"[beast-gate] {_now()} {msg}", flush=True)


# Unauthenticated denials are kept out of the audit FILE so a keyless peer
# cannot grow it — and the same logic applies to stack.log, which every
# denial line lands in. Per reason (a small fixed set, so bounded memory; a
# per-key budget would not be, since the caller picks the key), log the first
# few lines of each window and summarize the rest. /gate/metrics keeps the
# exact count.
_DENY_LOG_BURST = 10
_DENY_LOG_WINDOW_S = 60.0
_deny_log: dict[str, list] = {}      # reason -> [window_start, logged, suppressed]
_clock = time.monotonic              # indirection so tests can drive the window


def _log_denial(reason: str, msg: str) -> None:
    now = _clock()
    w = _deny_log.get(reason)
    if w is None or now - w[0] >= _DENY_LOG_WINDOW_S:
        if w is not None and w[2]:
            _log(f"suppressed {w[2]} more 'denied {reason}' lines in the "
                 f"last {int(now - w[0])}s (exact count in /gate/metrics)")
        w = [now, 0, 0]
        _deny_log[reason] = w
    if w[1] < _DENY_LOG_BURST:
        w[1] += 1
        _log(msg)
    else:
        w[2] += 1


# Refusals of an AUTHENTICATED device (429: rate_limited, max_inflight) are
# audited, since they have an identity to attribute, but the token bucket caps
# admitted requests, not refused ones: a device in a tight retry loop (a buggy
# client, a stolen key) could append a row per refusal as fast as it can send,
# at no GPU cost (review finding U005-4). Per (device_uid, reason) — bounded
# memory, since uids come from the registry and the reasons are a fixed pair —
# the first rows of each window are written as before, the rest are counted,
# and the next refusal after the window closes writes one summary row first:
# `outcome: "<reason>_suppressed"`, `suppressed: <n>`, `window_s`. Metrics
# (/gate/metrics requests_total, denied_total) still count every refusal.
_REFUSAL_AUDIT_BURST = 20
_REFUSAL_AUDIT_WINDOW_S = 60.0
_refusal_audit: dict[tuple, list] = {}   # (uid, reason) -> [start, written, suppressed]


def _audit_refusal(device: str, user: str | None, path: str, ms: int,
                   model: str | None, reason: str, request_id: str,
                   uid: str) -> None:
    now = _clock()
    key = (uid or device, reason)
    w = _refusal_audit.get(key)
    if w is None or now - w[0] >= _REFUSAL_AUDIT_WINDOW_S:
        if w is not None and w[2]:
            _write_audit_row(_audit_row(
                device, None, "*", 429, None, 0, None, f"{reason}_suppressed",
                "", uid, {"suppressed": w[2],
                          "window_s": int(now - w[0])}))
        w = [now, 0, 0]
        _refusal_audit[key] = w
    if w[1] < _REFUSAL_AUDIT_BURST:
        w[1] += 1
        _audit(device, user, path, 429, None, ms, model, reason,
               request_id, uid)
    else:
        w[2] += 1
        _meter(device, uid, path, reason, None, ms)


def _key_fp(key: str) -> str:
    """Short, non-reversible fingerprint of a presented key, for logs only —
    enough to tell 'revoked laptop still retrying' from 'someone guessing'."""
    if not key:
        return "none"
    return hashlib.sha256(key.encode()).hexdigest()[:8]


def _peer(request: Request) -> str:
    try:
        return request.client.host if request.client else "?"
    except Exception:
        return "?"


def _local_token() -> str:
    """Shared secret proving a caller is ON this box, minted per gate start.

    The transport peer address CANNOT be used for this: `tailscale serve`
    reverse-proxies into 127.0.0.1, so every REMOTE tailnet caller arrives
    looking exactly like loopback. An earlier version trusted
    request.client.host and therefore protected nothing in the deployment we
    actually document.

    Filesystem access is the real local/remote boundary here — a tailnet peer
    cannot read this file, and the rig's own tooling can. Written 0600 at
    startup; regenerated every run so a stale copy is worthless.
    """
    global _LOCAL_TOKEN
    if _LOCAL_TOKEN is None:
        _LOCAL_TOKEN = uuid.uuid4().hex
        try:
            os.makedirs(RUN_DIR, exist_ok=True)
            # O_TRUNC on an existing path keeps the OLD mode, so fchmod
            # explicitly — a token left 0644 by some earlier run would be
            # readable by any local user.
            fd = os.open(_LOCAL_TOKEN_PATH,
                         os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(_LOCAL_TOKEN)
        except Exception as e:
            # Do NOT swallow this. If the file cannot be written, no local
            # tool can ever present the token, so doctor/healthcheck lose
            # introspection with no clue why. Say so loudly and keep the
            # in-memory token (a device key still works).
            _log(f"ERROR: could not write {_LOCAL_TOKEN_PATH} ({e}) — "
                 "rig-local introspection (doctor/healthcheck detail) will be "
                 "refused; an enrolled device key still works")
    return _LOCAL_TOKEN


def _is_local(request: Request) -> bool:
    """True only for callers that proved filesystem access to this box."""
    presented = request.headers.get("x-openbeast-local", "")
    if not presented:
        return False
    # Compare BYTES. compare_digest on str raises TypeError for any non-ASCII
    # character, and Starlette decodes header bytes as latin-1 — so a single
    # 0x80-0xFF byte from an unauthenticated caller would turn this check into
    # an unhandled 500 and spray a traceback into .run/stack.log on every
    # request. Encoding first makes a hostile header simply not match.
    return hmac.compare_digest(presented.encode("utf-8", "surrogateescape"),
                               _local_token().encode())


def _bearer(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def _identify(request: Request, registry: Registry) -> tuple[dict | None, str]:
    """(device, reason). device None => refuse with `reason`."""
    key = _bearer(request)
    if registry.configured:
        if not key:
            return None, "no_key"
        dev = registry.lookup(key)
        if dev is None:
            return None, "bad_key"
        return dev, "ok"
    # No device to match. Fail CLOSED unless explicitly opted out — an empty
    # registry must not mean "everyone is welcome" (the RBAC fail-closed
    # lesson from 2026-07-17). The opt-out covers ONLY a rig that has never
    # had a registry file: see Registry.exists.
    if registry.exists:
        return None, ("no_registry" if registry._present or registry._missing
                      else "registry_unreadable")
    if ALLOW_ANON:
        return {"id": "anon", "label": "unregistered"}, "ok"
    return None, "no_registry"


def _auth_mode(registry: Registry) -> str:
    """devices | anon | closed — what _identify does with a caller right now."""
    if registry.configured:
        return "devices"
    return "anon" if ALLOW_ANON and not registry.exists else "closed"


# A JSON string token (escapes included) or one structural bracket. Strings
# are matched whole so a "[" inside a string never counts as nesting. The
# unrolled string form never backtracks, and an UNTERMINATED string runs to
# end-of-input (`\\?\Z`) instead of failing: a failed match made finditer
# retry from the next quote and rescan the tail, so a body of repeated '"\\'
# cost O(n^2) — 128 KB froze the gate's event loop for 24 s.
_JSON_TOKEN = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*(?:"|\\?\Z)|[\[\]{}]',
                         re.DOTALL)


def _json_too_deep(raw: bytes, limit: int = MAX_JSON_DEPTH) -> bool:
    """True when the body nests brackets deeper than `limit`.

    Iterative and run BEFORE json.loads, which recurses: at ~50k levels it
    raises RecursionError, and the old code then forwarded the ORIGINAL bytes
    — client id_slot intact, no include_usage — to a llama-server whose
    parser has no depth limit and whose deep copy of that value overflows
    the stack and kills the model server for every tenant. Stops at the
    first bracket past the cap, so a hostile body costs O(limit) to refuse.
    A malformed body can only miscount here; json.loads still rejects it.
    """
    # Fast path: nesting can never exceed the number of opening brackets in
    # the body (a bracket inside a string only over-counts, the safe way).
    # bytes.count is a C scan with no per-token work, and it spares the
    # common big body — one long prompt or inline base64 media — the regex
    # match over a single multi-MiB string token, a C call that holds the GIL
    # (42 ms for 7 MiB) and so stalls the event loop even from a worker
    # thread (2026-11-16 review).
    if raw.count(b"[") + raw.count(b"{") <= limit:
        return False
    depth = 0
    for m in _JSON_TOKEN.finditer(raw):
        c = m.group()
        if c in (b"[", b"{"):
            depth += 1
            if depth > limit:
                return True
        elif c in (b"]", b"}"):
            depth -= 1
    return False


class BadBody(ValueError):
    """A JSON-endpoint body the gate refuses to forward (-> 400)."""


def _generations(body: dict, path: str) -> int:
    """How many upstream generations this ONE request becomes.

    llama-server turns a /v1/completions `prompt` (or /v1/embeddings `input`)
    ARRAY into one task per element, with no bound, and adds n_cmpl-1 child
    tasks per prompt (`n` is its alias). Counting the HTTP request as one
    let a single admitted request fill every slot and queue thousands of
    tasks ahead of every other tenant. Mirrors tokenize_input_prompts(): an
    array containing any integer is ONE token-list prompt, not many.
    Over-counting is the safe direction, so n_cmpl and n take the max.
    """
    if path == "/v1/completions":
        prompt = body.get("prompt")
    elif path == "/v1/embeddings":
        prompt = body.get("input", body.get("content"))
    else:
        prompt = None                    # chat renders ONE prompt from messages
    inputs = 1
    if isinstance(prompt, list) and not any(
            isinstance(p, int) and not isinstance(p, bool) for p in prompt):
        inputs = max(1, len(prompt))
    n = 1
    if path != "/v1/embeddings":         # embeddings make no child tasks
        for k in ("n_cmpl", "n"):
            v = body.get(k)
            if isinstance(v, bool):
                continue
            if isinstance(v, int) or (isinstance(v, float) and v == v
                                      and abs(v) != float("inf")):
                n = max(n, int(v))
    return inputs * n


# Which media parts name a URL for llama-server to fetch (SSRF for a remote
# device — it would be fetched from the rig's own loopback): the rule lives in
# agents/mediapolicy.py, shared with the agent router so the two proxies
# cannot drift. The gate forwards inline media only — a `data:` URI or the
# bare base64 the OpenAI audio shape uses.
_remote_media = remote_media


def _sanitize_body(raw: bytes, device: dict,
                   path: str = "/v1/chat/completions",
                   thinking: str | None = None,
                   max_tokens: int = 0,
                   info: dict | None = None,
                   ) -> tuple[bytes, str | None, bool, int, bool]:
    """Strip client-controlled tenancy knobs; inject server-side affinity.

    `thinking` ("on" / "off" / None) is the host's thinking default for a
    chat body that names none (_apply_thinking_default); the gate passes
    THINKING_DEFAULT unless the request opted out (GATE_DEFAULTS_HEADER).
    `max_tokens` (0 = none) is the reply cap for a chat/completions body
    that names none (_apply_max_tokens_default); the gate passes the
    device's (device_max_tokens), and 0 under the same opt-out.

    Returns (body, model_name, streaming, generations, max_tokens_defaulted)
    — see _generations for the fourth. Raises BadBody for anything that
    is not a JSON object within MAX_JSON_DEPTH. FAIL CLOSED: every tenancy
    and metering guarantee below depends on the gate having parsed the body,
    so a body it cannot parse must never reach llama-server verbatim — that
    was a parser differential that bypassed all of them.
    """
    # Strict UTF-8 FIRST. json.loads(bytes) would auto-detect UTF-16/32, and
    # the byte-level depth scan below assumes an ASCII-compatible encoding:
    # a UTF-16 "∀" (bytes 00 22) is a stray quote that desyncs it, letting a
    # body nested far past the cap through. llama-server only takes UTF-8.
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise BadBody("request body is not UTF-8")
    if text.startswith("\ufeff"):
        text = text[1:]         # UTF-8 BOM: json.loads(bytes) took it
    if _json_too_deep(raw):
        raise BadBody(f"request body nests deeper than {MAX_JSON_DEPTH} levels")
    try:
        body = json.loads(text)
    except (ValueError, RecursionError) as e:
        # ValueError covers JSONDecodeError and Python's int-digit limit;
        # RecursionError is belt-and-braces behind the cap.
        raise BadBody(f"request body is not valid JSON ({type(e).__name__})")
    if not isinstance(body, dict):
        raise BadBody("request body must be a JSON object")
    if not ALLOW_MEDIA_URLS:
        remote = _remote_media(body)
        if remote:
            raise BadBody(
                f"{remote} parts must carry the media inline (a data: URI or "
                "base64) — this rig does not fetch URLs for remote devices. "
                "The operator can allow it with "
                "OPENBEAST_EDGE_ALLOW_MEDIA_URLS=true")
    # id_slot is unauthenticated in llama-server: it wraps modulo the slot
    # count (landing on another tenant's slot) and a pinned task jumps the
    # deferred queue ahead of unpinned callers. Never honor the client's.
    body.pop("id_slot", None)
    # llama-server-internal chat-template knobs no OpenAI-compatible client
    # sends. `chat_parser` reaches a use-after-free in llama.cpp before b11393
    # (CVE-2026-107183, R10-01) and the pin is older; the rest steer the same
    # template/parser machinery. Defence in depth, independent of the pin.
    for knob in _SERVER_INTERNAL_KNOBS:
        body.pop(knob, None)
    slot = device.get("slot")
    if isinstance(slot, bool):
        slot = None                      # JSON true/false is not a slot index
    if isinstance(slot, int):
        body["id_slot"] = slot
    if path == "/v1/chat/completions":
        if os.environ.get("OPENBEAST_MIA4_TILES") == "1" and b"[tiles]" in raw:
            import mia4_tiles
            try:
                tiled = mia4_tiles.apply(body, MAX_BODY_BYTES)
            except ValueError as exc:
                raise BadBody("Invalid [tiles] image, use one inline PNG or JPEG up to 12 MP") from exc
            except Exception as exc:
                raise BadBody("Cannot process [tiles] image") from exc
            if tiled and len(_encode_body(body)) > MAX_BODY_BYTES:
                raise BadBody("Tiled request too large, crop the image first")
        _apply_thinking_default(body, thinking)
        if info is not None:
            if info.get("schema_inline") and isinstance(body.get("tools"), list):
                info["schemas_inlined"] = schema_inline.inline_tools(body)
            info["tools"] = _offered_tools(body)
    defaulted = (path in _MAX_TOKENS_PATHS
                 and _apply_max_tokens_default(body, max_tokens))
    streaming = bool(body.get("stream"))
    if streaming:
        # Without this the streaming path — which is the DEFAULT for chat —
        # never emits a usage block, so every metered token silently reads
        # null and the audit promise is empty in normal use.
        opts = body.get("stream_options")
        opts = dict(opts) if isinstance(opts, dict) else {}
        opts["include_usage"] = True
        body["stream_options"] = opts
    return (_encode_body(body), _audit_model(body.get("model")), streaming,
            _generations(body, path), defaulted)


def _offered_tools(body: dict) -> dict:
    """The functions a chat body offers the model, as {name: (parameter
    names or None, required names)}; empty when it offers none or forbids
    calls (tool_choice "none"). The DSML repair only ever produces calls to
    these, with arguments that fit."""
    if body.get("tool_choice") == "none" or not isinstance(body.get("tools"), list):
        return {}
    out = {}
    for t in body["tools"]:
        fn = t.get("function") if isinstance(t, dict) else None
        if not (isinstance(fn, dict) and isinstance(fn.get("name"), str)):
            continue
        ps = fn.get("parameters") if isinstance(fn.get("parameters"), dict) else {}
        props = ps.get("properties")
        req = ps.get("required")
        out[fn["name"]] = (frozenset(props) if isinstance(props, dict) else None,
                           frozenset(r for r in req if isinstance(r, str))
                           if isinstance(req, list) else frozenset())
    return out


# What the audit row records as "model". The field is client-supplied and
# written into EVERY row, refused requests included (the fan-out 400 runs
# before anything reaches upstream), so an unbounded value let one enrolled
# device append ~7 MiB of audit per request at no GPU cost — ~880 MiB a
# minute at the default rate limit, faster than the daily logrotate.
# Bounded like the claimed user header; a non-string is not a model name.
# Only the audit copy is cut: upstream still receives the body as sent.
_AUDIT_MODEL_CHARS = 128


def _audit_model(model) -> str | None:
    if not isinstance(model, str):
        return None
    return model[:_AUDIT_MODEL_CHARS] or None


def _encode_body(body: dict) -> bytes:
    """Re-serialize the sanitized body as UTF-8, the way it arrived.

    json.dumps' default ensure_ascii=True turns every non-ASCII character
    into a \\uXXXX escape (a 12-byte surrogate pair for an emoji), so a CJK
    or emoji-heavy prompt reached upstream 2-3x larger than the client sent
    it — past the gate's own MAX_BODY_BYTES for a near-cap body. A body
    holding a lone surrogate ("\\ud800" parses fine) cannot be UTF-8
    encoded; only that body keeps the escaped form, which is still the
    same JSON value.
    """
    try:
        return json.dumps(body, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        return json.dumps(body).encode()


def _upstream_headers(request: Request, device: dict, request_id: str = "") -> dict:
    headers = {k: v for k, v in request.headers.items()
               if k.lower() not in _HOP_BY_HOP
               and not _client_spoofable(k)
               and k.lower() != GATE_DEFAULTS_HEADER}
    # Re-assert identity from the AUTHENTICATED device, so a client can't
    # smuggle its own X-OpenWebUI-User-* headers to something downstream that
    # trusts them (the agent router gates its spawn path on exactly that role
    # header).
    headers["X-OpenBeast-Device"] = str(device.get("id", "anon"))
    # The device key is OURS, not llama-server's. Replace it with the
    # upstream key so a device key is never forwarded anywhere.
    headers.pop("authorization", None)
    if _UPSTREAM_KEY:
        headers["Authorization"] = f"Bearer {_UPSTREAM_KEY}"
    # Stream sessions are keyed ONLY by this caller-chosen header upstream, so
    # namespace it per device: two devices can neither collide nor cancel each
    # other's generations by guessing an id. Per ENROLLMENT (device_uid), like
    # the limiter and the audit: a re-enrolled id is a different device.
    conv = headers.pop("x-conversation-id", None) or headers.pop(
        "X-Conversation-Id", None)
    if conv:
        tag = hashlib.sha256(
            f"{device_uid(device)}:{conv}".encode()).hexdigest()[:32]
        headers["X-Conversation-Id"] = tag
    if _HYDRA_CALLER.configured:
        # The gate's own id, never a client-chosen one (hydra accepts
        # ^[A-Za-z0-9_-]{1,64}$; ours is 16 hex).
        for k in [k for k in headers if k.lower() == "x-openbeast-request-id"]:
            headers.pop(k)
        if request_id:
            headers["X-OpenBeast-Request-Id"] = request_id
        tok = _HYDRA_CALLER.get()
        if tok:
            headers[_HYDRA_CALLER_HEADER] = tok
    return headers


def _usage_from_sse(tail: bytes) -> dict | None:
    """Pull the usage block out of the final SSE chunks, when present."""
    try:
        for line in tail.decode("utf-8", "replace").splitlines()[::-1]:
            line = line.strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload in ("", "[DONE]"):
                continue
            obj = json.loads(payload)
            if isinstance(obj, dict) and obj.get("usage"):
                return obj["usage"]
    except Exception:
        pass
    return None


def _usage_from_json_tail(tail: bytes) -> dict | None:
    """Usage from the END of a non-streaming JSON reply too big to buffer.

    llama-server serializes `usage` as the LAST top-level key (nlohmann
    objects are key-sorted), so it sits inside the bounded tail even when a
    logprobs-heavy reply is megabytes long. Without this every reply over
    the whole-body buffer was audited with null tokens while the client got
    its usage. A quote inside a string value is escaped, so a `"usage"`
    byte run is a real key; take the last one that decodes to an object.
    """
    dec = json.JSONDecoder()
    text = tail.decode("utf-8", "replace")
    end = len(text)
    while True:
        i = text.rfind('"usage"', 0, end)
        if i < 0:
            return None
        end = i
        j = i + len('"usage"')
        while j < len(text) and text[j] in " \t\r\n":
            j += 1
        if j >= len(text) or text[j] != ":":
            continue
        j += 1
        while j < len(text) and text[j] in " \t\r\n":
            j += 1
        try:
            obj, _ = dec.raw_decode(text, j)
        except ValueError:
            continue
        if isinstance(obj, dict):
            return obj


# /health skips admission control (clients poll it), so without this every
# call was its own upstream GET: a device at its rate limit could still
# generate unlimited requests to the model server. One answer — failures
# included — now serves every caller for this long.
_HEALTH_TTL_S = 1.0

# How long uvicorn waits for open requests on SIGTERM before cancelling them
# (main(); the same bound as beast-chat's).
GRACEFUL_SHUTDOWN_S = 5


async def _upstream_health(app, client) -> tuple[int, dict]:
    st = app.state
    lock = getattr(st, "health_lock", None)
    if lock is None:
        lock = st.health_lock = asyncio.Lock()
    # Held ACROSS the probe: concurrent callers wait for the one in flight
    # and take its answer instead of each starting their own.
    async with lock:
        cached = getattr(st, "health_cache", None)
        if cached and _clock() - cached[0] < _HEALTH_TTL_S:
            return cached[1], cached[2]
        # A NORMALIZED liveness body, never the upstream's own JSON: an
        # engine's /health can carry rig-wide counters (request, token and
        # cached-token totals, live streams) for every tenant, and any
        # enrolled device reads this path. The status code is kept — clients
        # tell "still loading" (503) from "down" (502) by it.
        try:
            r = await client.get(f"{UPSTREAM}/health", timeout=5)
            status = r.status_code
        except httpx.HTTPError as e:
            _log(f"upstream /health failed: {e}")
            status = 502
        if 200 <= status < 300:
            payload = {"status": "ok"}
        else:
            if status < 500:
                status = 502
            payload = {"status": "unavailable", "error": {
                "message": f"model server not ready (HTTP {status})",
                "type": "upstream_unavailable"}}
        st.health_cache = (_clock(), status, payload)
        return status, payload


# How often the wait for upstream headers looks at the client socket.
_DISCONNECT_POLL_S = 0.25
# How often an ADMITTED request re-proves its device is still enrolled.
# Revocation is hot-reloaded for new requests, but a generation already open
# on a stolen laptop used to run to its end, holding the slot. The cost per
# check is one os.stat (Registry.reload) and a hash.
_REAUTH_INTERVAL_S = 5.0


async def _abandon(task) -> None:
    """Cancel an upstream send — and close the response if it won the race."""
    task.cancel()
    with contextlib.suppress(BaseException):
        await task
    if task.cancelled() or task.exception() is not None:
        return
    with contextlib.suppress(BaseException):
        await task.result().aclose()


async def _send_watched(request: Request, coro, still_enrolled) -> tuple:
    """Await the upstream's response headers, unless nobody wants them.

    Returns (response, None), or (None, reason) after cancelling the send.
    Until headers arrive nothing else reads the client socket, and for a
    non-streaming completion they arrive only when the WHOLE generation is
    done. So a caller that gave up (an agent with a 60 s timeout) kept its
    in-flight unit and the engine busy until the upstream answered or the
    read timeout fired: two retries wedged the device at 429, a `-np 1` rig
    generated for nobody ahead of the operator's own turn, and the abandoned
    work was audited "200 ok". Cancelling closes the upstream connection,
    which is what makes llama-server (or hydra) stop. Same shape as hydra's
    _until_disconnect. The same wait re-checks enrollment (reason "revoked").
    """
    task = asyncio.ensure_future(coro)
    checked = _clock()
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=_DISCONNECT_POLL_S)
            if done:
                return task.result(), None
            if await request.is_disconnected():
                await _abandon(task)
                return None, "client_disconnect"
            if _clock() - checked >= _REAUTH_INTERVAL_S:
                checked = _clock()
                if not still_enrolled():
                    await _abandon(task)
                    return None, "revoked"
    except BaseException:
        if not task.done():
            await _abandon(task)
        raise


def _browser_keyless(request: Request) -> bool:
    """True for a browser request that carries no device key.

    Origin / Sec-Fetch-Site mark a browser; a missing Authorization header
    marks a request a page could send WITHOUT a CORS preflight (the gate has
    no OPTIONS route, so a preflighted one never gets here). That pair is
    the cross-site attack shape — only reachable as an identity under
    EDGE_ALLOW_ANON, refused in every mode. A request that presents a key is
    a client that holds one, not a page riding a tailnet user's browser.
    """
    if _bearer(request):
        return False
    site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    # Any value but "none" (a navigation the user typed) is a page's fetch.
    # same-origin counts: a DNS-rebinding page served from a hostile name on
    # the gate's own port IS same-origin, and its GET carries no Origin
    # (review finding U005-5). The gate serves no page of its own, so no
    # legitimate same-origin caller exists.
    if site and site != "none":
        return True
    return request.headers.get("origin") is not None


# Never relayed: llama-server reflects the caller's Origin in
# Access-Control-Allow-Origin, which would let a web page READ a reply.
_RESPONSE_STRIP_PREFIX = "access-control-"


async def gate(request: Request):
    started = time.monotonic()
    path = request.url.path.rstrip("/") or "/"
    app = request.app
    registry: Registry = app.state.registry
    client: httpx.AsyncClient = app.state.client

    if path not in ALLOWED_PATHS:
        # 404, not 403: a remote caller learns nothing about what exists.
        _bump("denied_total", "path_not_allowed")
        return JSONResponse(
            {"error": {"message": "not found", "type": "invalid_request_error"}},
            status_code=404)

    if _browser_keyless(request):
        # A web page's "simple" request (text/plain body, no Authorization
        # header) needs no CORS preflight, so under EDGE_ALLOW_ANON any site
        # open on any tailnet device could drive inference through us.
        _bump("denied_total", "cross_site")
        _log_denial("cross_site", f"denied cross_site path={path} "
                    f"peer={_peer(request)}")
        return JSONResponse(
            {"error": {"message": "browser request refused: beast-gate "
                       "serves device clients, not web pages — present a "
                       "device key: Authorization: Bearer <key>",
                       "type": "cross_site_refused"}}, status_code=403)

    device, reason = _identify(request, registry)
    if device is None:
        # Counted in /gate/metrics, with the presented key's short fingerprint
        # in the log so an admin can tell "revoked laptop still retrying" from
        # "someone is guessing". NOT written to the audit FILE: unauthenticated
        # callers must not be able to grow it without bound.
        _bump("denied_total", reason)
        _log_denial(reason, f"denied {reason} path={path} "
                    f"key_fp={_key_fp(_bearer(request))} peer={_peer(request)}")
        hint = ("this rig has no enrolled devices yet — run "
                "./scripts/clients.sh enroll <id> on the rig"
                if reason == "no_registry" else
                "the rig's device registry is unreadable — on the rig, run "
                "./scripts/clients.sh list and repair .run/clients.json"
                if reason == "registry_unreadable" else
                "present a device key: Authorization: Bearer <key>")
        return JSONResponse(
            {"error": {"message": f"unauthorized ({reason}): {hint}",
                       "type": "invalid_request_error"}}, status_code=401)

    device_id = device.get("id", "anon")
    uid = device_uid(device)
    # Correlation handle: returned to the caller as X-OpenBeast-Request-Id and
    # written to every audit row, so a support question ("what happened to my
    # 11:04 request?") is answerable without guessing from timestamps.
    request_id = uuid.uuid4().hex[:16]
    # CLAIMED, not authenticated: this header is client-supplied and a device
    # holder can set it to anything. `device` is the authenticated identity;
    # this is a hint for correlating with WebUI users. Bounded so it can't be
    # used to bloat audit rows.
    user = (request.headers.get("x-openwebui-user-id") or "")[:128] or None

    def _rid(**extra) -> dict:
        # On EVERY reply from here on, refusals included: the error a
        # support question is about must carry the id its audit row has.
        return {"X-OpenBeast-Request-Id": request_id, **extra}

    def _too_large():
        # Authenticated, so audited and counted like every other refusal.
        _release()
        _bump("denied_total", "too_large")
        _audit(device_id, user, path, 413, None,
               int((time.monotonic() - started) * 1000), None,
               "too_large", request_id, uid)
        _log(f"body over cap device={device_id} path={path} "
             f"request_id={request_id}")
        return JSONResponse(
            {"error": {"message": "request body too large",
                       "type": "invalid_request_error"}},
            status_code=413, headers=_rid())

    if path == "/health":
        # Cheap liveness, no admission control — clients poll it.
        status, payload = await _upstream_health(app, client)
        return JSONResponse(payload, status_code=status, headers=_rid())

    # Atomic admit: check-and-increment in one step with no await between,
    # otherwise concurrent requests sail past EDGE_MAX_INFLIGHT.
    bucket = app.state.limiter.bucket(device)
    # The model list generates nothing: rate-limited like everything else,
    # but it must not 429 behind a device's own running generations.
    holds = path != "/v1/models"
    refusal = bucket.reserve(hold=holds)
    if refusal:
        _bump("denied_total", refusal)
        _audit_refusal(device_id, user, path,
                       int((time.monotonic() - started) * 1000), None,
                       refusal, request_id, uid)
        retry = "5" if refusal == "rate_limited" else "2"
        msg = ("rate limit exceeded for this device" if refusal == "rate_limited"
               else f"device already has {bucket.max_inflight} generations in flight")
        return JSONResponse(
            {"error": {"message": msg, "type": "rate_limit_error"}},
            status_code=429, headers=_rid(**{"Retry-After": retry}))

    # From here the slot is HELD: every exit path must release it. Note the
    # bare `except:`/BaseException handling below — asyncio.CancelledError is
    # a BaseException, so a client disconnect would otherwise skip the
    # release and wedge the device at 429 forever.
    # `held` grows past 1 only when the body fans out (see _generations).
    released = {"done": False, "held": 1 if holds else 0}

    def _release():
        if not released["done"]:
            released["done"] = True
            bucket.release(released["held"])

    try:
        if int(request.headers.get("content-length") or 0) > MAX_BODY_BYTES:
            return _too_large()
        # Drain INCREMENTALLY and stop at the cap. `await request.body()`
        # buffers the whole body first, so a chunked request (no
        # Content-Length, so the check above cannot fire) would be fully
        # resident before any size check ran — an unbounded-memory path on a
        # box already holding a 27B model.
        buf = bytearray()
        async for chunk in request.stream():
            buf += chunk
            if len(buf) > MAX_BODY_BYTES:
                return _too_large()
        raw = bytes(buf)
        body, model, streaming, gens, defaulted = raw, None, False, 1, False
        opted_out = (request.headers.get(GATE_DEFAULTS_HEADER, "")
                     .strip().lower() == "off")
        thinking = None if opted_out else live_thinking_default()
        info: dict = {"schema_inline": not opted_out and live_schema_inline()[0]}
        max_tokens = 0 if opted_out else device_max_tokens(
            device, live_max_tokens_default())
        if raw and path in JSON_PATHS:
            try:
                if len(raw) > _SANITIZE_INLINE_BYTES or b"[tiles]" in raw:
                    # In a worker thread. The depth scan's per-token Python
                    # loop releases the GIL at the switch interval, so a
                    # cap-sized "[],[],…" body (which held the loop for
                    # seconds inline) no longer freezes other tenants or
                    # times /gate/health out. It is NOT full isolation:
                    # json.loads, json.dumps and a regex match over one huge
                    # string token are single C calls that hold the GIL, so
                    # the loop still pauses for each (tens of ms at the cap).
                    # Hence one big-body sanitize at a time: concurrent ones
                    # only queue on the GIL and stack their pauses — measured
                    # 220 ms worst case with four senders vs ~70 ms serialized
                    # (2026-11-16 review).
                    async with _big_sanitize_gate():
                        (body, model, streaming, gens,
                         defaulted) = await asyncio.to_thread(
                            _sanitize_body, raw, device, path, thinking,
                            max_tokens, info)
                else:
                    body, model, streaming, gens, defaulted = _sanitize_body(
                        raw, device, path, thinking, max_tokens, info)
            except BadBody as e:
                # Authenticated, so it is audited (an identity to attribute);
                # nothing was forwarded, so there is no usage to meter.
                _release()
                _audit(device_id, user, path, 400, None,
                       int((time.monotonic() - started) * 1000), None,
                       "bad_request", request_id, uid)
                _log(f"bad body device={device_id} path={path}: {e}")
                return JSONResponse(
                    {"error": {"message": str(e),
                               "type": "invalid_request_error"}},
                    status_code=400, headers=_rid())
        if gens > bucket.max_inflight:
            # Could never be admitted, so 400 rather than a 429 to retry.
            _release()
            _bump("denied_total", "fanout")
            _audit(device_id, user, path, 400, None,
                   int((time.monotonic() - started) * 1000), model,
                   "fanout", request_id, uid)
            return JSONResponse(
                {"error": {"message": (
                    f"request fans out into {gens} generations (prompts x n); "
                    f"this device may run at most {bucket.max_inflight} at "
                    "once — split it into smaller requests"),
                    "type": "invalid_request_error"}}, status_code=400,
                headers=_rid())
        refusal = bucket.reserve_more(gens - 1)
        if refusal:
            _release()
            _bump("denied_total", refusal)
            _audit_refusal(device_id, user, path,
                           int((time.monotonic() - started) * 1000), model,
                           refusal, request_id, uid)
            return JSONResponse(
                {"error": {"message": (
                    f"request needs {gens} generation slots and this device "
                    "does not have them free right now"),
                    "type": "rate_limit_error"}},
                status_code=429,
                headers=_rid(**{"Retry-After": "5" if refusal == "rate_limited"
                                else "2"}))
        if holds:
            released["held"] = gens
        if defaulted:
            _bump("max_tokens_defaulted", (device_id, uid))
        if info.get("schemas_inlined"):
            _add("schemas_inlined", (device_id, uid), info["schemas_inlined"])
        headers = _upstream_headers(request, device, request_id)
        registry.touch(device_id, uid)

        def _still_enrolled() -> bool:
            # The SAME enrollment, not merely a key that resolves: a device
            # removed and re-enrolled mid-request is a different device.
            dev, _ = _identify(request, registry)
            return dev is not None and device_uid(dev) == uid

        req = client.build_request(request.method, f"{UPSTREAM}{path}",
                                   content=body, headers=headers)
        try:
            resp, gone = await _send_watched(
                request, client.send(req, stream=True), _still_enrolled)
            if gone == "revoked":
                _release()
                _bump("denied_total", "revoked")
                _audit(device_id, user, path, 401, None,
                       int((time.monotonic() - started) * 1000), model,
                       "revoked", request_id, uid)
                _log(f"device revoked mid-request device={device_id} "
                     f"path={path} request_id={request_id} — upstream "
                     "request cancelled")
                return JSONResponse(
                    {"error": {"message": "unauthorized (revoked): this "
                               "device's key is no longer enrolled",
                               "type": "invalid_request_error"}},
                    status_code=401,
                    headers={"X-OpenBeast-Request-Id": request_id})
            if gone:
                _release()
                _audit(device_id, user, path, 499, None,
                       int((time.monotonic() - started) * 1000), model,
                       gone, request_id, uid)
                _log(f"client gone before upstream headers device={device_id} "
                     f"path={path} request_id={request_id} — upstream "
                     "request cancelled")
                # 499 (nginx's "client closed request"): nobody reads it; it
                # only keeps the status honest in logs. Same as hydra.
                return Response(b"", status_code=499, headers={
                    "X-OpenBeast-Request-Id": request_id})
        except (httpx.ConnectTimeout, httpx.PoolTimeout) as e:
            # A CONNECT/pool timeout means we never reached the server — that
            # is "unreachable", not "slow". TimeoutException is their parent,
            # so these must be caught FIRST or a dead upstream would be
            # reported as a read timeout with a raise-the-read-timeout hint.
            _release()
            _audit(device_id, user, path, 502, None,
                   int((time.monotonic() - started) * 1000), model,
                   "upstream_error", request_id, uid)
            _log(f"upstream connect timeout device={device_id} path={path}: {e}")
            return JSONResponse(
                {"error": {"message": f"model server unreachable: {e}",
                           "type": "upstream_unavailable"}}, status_code=502,
                headers=_rid())
        except httpx.TimeoutException as e:
            # Distinct from unreachable: the model server IS there and simply
            # took longer than OPENBEAST_EDGE_READ_TIMEOUT to produce the
            # first byte (a long non-streaming completion can do this). Saying
            # "unreachable" would send an operator hunting the wrong problem.
            _release()
            _audit(device_id, user, path, 504, None,
                   int((time.monotonic() - started) * 1000), model,
                   "upstream_timeout", request_id, uid)
            _log(f"upstream timeout device={device_id} path={path}: {e}")
            return JSONResponse(
                {"error": {"message": (
                    "model server did not respond within the gate's timeout "
                    f"({os.environ.get('OPENBEAST_EDGE_READ_TIMEOUT', '600')}s). "
                    "A long non-streaming completion can exceed it — stream "
                    "the request, or ask the rig's operator to raise "
                    "EDGE_READ_TIMEOUT in openbeast.conf."),
                    "type": "upstream_timeout"}}, status_code=504,
                headers=_rid())
        except httpx.HTTPError as e:
            _release()
            _audit(device_id, user, path, 502, None,
                   int((time.monotonic() - started) * 1000), model,
                   "upstream_error", request_id, uid)
            _log(f"upstream error device={device_id} path={path}: {e}")
            return JSONResponse(
                {"error": {"message": f"model server unreachable: {e}",
                           "type": "upstream_unavailable"}}, status_code=502,
                headers=_rid())
    except BaseException:
        # Includes CancelledError (client vanished mid-read).
        _release()
        raise

    hdrs = {k: v for k, v in resp.headers.items()
            if k.lower() not in _HOP_BY_HOP
            and not k.lower().startswith(_RESPONSE_STRIP_PREFIX)}
    hdrs["X-OpenBeast-Request-Id"] = request_id
    state = {"tail": b"", "whole": b"", "oversize": False, "audited": False}
    # GATE_DSML_HEAL: a reply to a request that offered tools has leaked DSML
    # tool calls repaired (agents/dsml_heal.py). Streamed: event by event.
    # Non-streamed: the body is held whole (up to dsml_heal.MAX_WHOLE).
    healer, heal = None, {"whole": None}
    if (DSML_HEAL and not opted_out and resp.status_code == 200
            and path == "/v1/chat/completions" and info.get("tools")):
        if streaming:
            healer = dsml_heal.StreamHealer(info["tools"])
        else:
            heal["whole"] = bytearray()
        hdrs = {k: v for k, v in hdrs.items() if k.lower() != "content-length"}

    def _healed(n: int) -> None:
        if n:
            _add("dsml_healed", (device_id, uid), n)
            _log(f"dsml repaired {n} tool call(s) device={device_id} "
                 f"request_id={request_id}")

    def _audit_reply(usage, outcome_override=None):
        if state["audited"]:
            return
        state["audited"] = True
        if outcome_override:
            _outcome, _status = outcome_override
        elif resp.status_code < 400:
            _outcome, _status = "ok", resp.status_code
        else:
            _outcome, _status = "upstream_status", resp.status_code
        _audit(device_id, user, path, _status, usage,
               int((time.monotonic() - started) * 1000), model,
               _outcome, request_id, uid)

    async def body_iter():
        timed_out = False
        upstream_failed = False
        completed = False
        revoked = False
        checked = _clock()
        try:
            async for chunk in resp.aiter_raw():
                # Checked as chunks arrive, BEFORE relaying: a revoked device
                # gets nothing further, and leaving the loop closes the
                # upstream below, which frees the slot. (A stream that has
                # gone silent is not re-checked until its next chunk.)
                if _clock() - checked >= _REAUTH_INTERVAL_S:
                    checked = _clock()
                    if not _still_enrolled():
                        revoked = True
                        _bump("denied_total", "revoked")
                        _log(f"device revoked mid-stream device={device_id} "
                             f"path={path} request_id={request_id} — "
                             "stream closed")
                        break
                # Bounded tail (usage rides the last SSE chunks) plus, for
                # small non-streaming replies, the whole body.
                state["tail"] = (state["tail"] + chunk)[-16384:]
                if len(state["whole"]) < 262144:
                    state["whole"] += chunk
                else:
                    state["oversize"] = True
                if healer is not None:
                    out = healer.feed(chunk)
                    if out:
                        yield out
                elif heal["whole"] is not None:
                    heal["whole"] += chunk
                    if len(heal["whole"]) > dsml_heal.MAX_WHOLE:   # too big to hold: relay
                        held, heal["whole"] = bytes(heal["whole"]), None
                        yield held
                else:
                    yield chunk
            else:
                completed = True
                if healer is not None:
                    out = healer.close()
                    _healed(healer.healed)
                    if out:
                        yield out
                elif heal["whole"] is not None:
                    raw_body = bytes(heal["whole"])
                    fixed = dsml_heal.heal_json(raw_body, info["tools"])
                    if fixed:
                        _healed(fixed[1])
                    yield fixed[0] if fixed else raw_body
        except httpx.TimeoutException:
            # A read timeout AFTER headers lands HERE, not at client.send().
            # Without this the audit ledger would record the request as a
            # clean "ok" with the upstream's 200 — the one outcome that makes
            # a timeout invisible to whoever reads the audit later.
            timed_out = True
            _log(f"upstream read timeout mid-stream device={device_id} "
                 f"path={path} request_id={request_id}")
            raise
        except httpx.HTTPError:
            # Any other transport fault mid-body (ReadError, a
            # RemoteProtocolError when llama-server dies) is the UPSTREAM's
            # failure — auditing it as client_disconnect blamed the client.
            upstream_failed = True
            _log(f"upstream error mid-stream device={device_id} "
                 f"path={path} request_id={request_id}")
            raise
        finally:
            # RELEASE FIRST. aclose() can raise (and on a client disconnect
            # the CancelledError re-raises at that await), which previously
            # skipped the decrement and leaked the slot permanently.
            _release()
            try:
                await resp.aclose()
            except BaseException:
                pass
            usage = None
            if not state["oversize"]:
                try:
                    obj = json.loads(state["whole"] or b"{}")
                    if isinstance(obj, dict):
                        usage = obj.get("usage")
                except Exception:
                    usage = None
            if usage is None:
                usage = _usage_from_sse(state["tail"])
            if usage is None and state["oversize"]:
                usage = _usage_from_json_tail(state["tail"])
            if timed_out:
                _audit_reply(usage, ("upstream_timeout", 504))
            elif upstream_failed:
                _audit_reply(usage, ("upstream_error", 502))
            elif revoked:
                _audit_reply(usage, ("revoked", resp.status_code))
            elif not completed:
                # The client went away mid-body (CancelledError/GeneratorExit
                # lands here). Recorded as "ok" before, an abort — whose
                # generated tokens never got a usage chunk — was
                # indistinguishable from a clean, metered completion.
                _audit_reply(usage, ("client_disconnect", resp.status_code))
            else:
                _audit_reply(usage)

    # BackgroundTask is a SECOND, idempotent release path. If the client
    # vanishes after upstream headers arrive but before Starlette starts
    # iterating body_iter(), that generator's finally never runs and the
    # device's in-flight slot would leak — wedging it at 429 forever.
    # _release() is guarded, so whichever path runs first wins.
    async def _sweep():
        _release()
        try:
            await resp.aclose()
        except BaseException:
            pass
        # Same gap for the ledger: a body_iter() that never started never
        # audited. No-op when it did (the normal path).
        _audit_reply(None, ("client_disconnect", resp.status_code))

    return StreamingResponse(body_iter(), status_code=resp.status_code,
                             headers=hdrs, background=BackgroundTask(_sweep))


def _introspection_scope(request: Request) -> str | None:
    """Who is asking a /gate/* route: "*" (the rig), a device_uid, or None.

    A device is scoped by its ENROLLMENT (device_uid), not its reusable id:
    a re-enrolled `laptop` must not read its predecessor's series.

    These expose the device roster size and per-device usage counters. The
    gate is published at the tailnet ROOT (`tailscale serve :8443 -> :8090`
    mounts `/`), so leaving them open would hand every tailnet peer — including
    one whose key was just revoked — the device list and usage telemetry.

    Two ways in, and they do NOT see the same thing. The local-token header
    (rig tooling, which can read .run/edge-local.token) gets the full view.
    A valid enrolled device key gets its OWN series and nothing else: an
    enrolled device is a tenant, not an operator, and any key used to read
    every other device's name and token counts. Deliberately NOT the peer
    address — tailscale serve proxies from 127.0.0.1, so a peer check would
    treat the entire tailnet as local. See _local_token.
    """
    if _is_local(request):
        return "*"
    reg: Registry = request.app.state.registry
    key = _bearer(request)
    dev = reg.lookup(key) if key else None
    return None if dev is None else device_uid(dev)


async def metrics(request: Request):
    scope = _introspection_scope(request)
    if scope is None:
        _bump("denied_total", "introspection_unauthorized")
        return JSONResponse(
            {"error": {"message": "not found", "type": "invalid_request_error"}},
            status_code=404)

    def series(metric: str) -> list:
        """(label key, value) rows visible to this scope. A tenant sees only
        its own enrollment's rows; the rig sees every row, summed by device
        id so re-enrollments do not emit duplicate label sets."""
        out: dict = {}
        for (dev, uid, *rest), n in _METRICS[metric].items():
            if scope == "*" or uid == scope:
                k = (dev, *rest)
                out[k] = out.get(k, 0) + n
        return sorted(out.items(), key=lambda kv: str(kv[0]))

    lines = [
        "# HELP openbeast_edge_requests_total Requests through beast-gate.",
        "# TYPE openbeast_edge_requests_total counter",
    ]
    for (dev, path, outcome), n in series("requests_total"):
        lines.append(f'openbeast_edge_requests_total{{device="{_esc(dev)}",'
                     f'path="{_esc(path)}",outcome="{_esc(outcome)}"}} {n}')
    if scope == "*":
        # Rig-wide and unattributed (most rows are callers with no identity
        # at all), so it has no per-device slice to hand a tenant.
        lines += [
            "# HELP openbeast_edge_denied_total Refused requests by reason.",
            "# TYPE openbeast_edge_denied_total counter"]
        for reason, n in sorted(_METRICS["denied_total"].items()):
            lines.append(
                f'openbeast_edge_denied_total{{reason="{_esc(reason)}"}} {n}')
    for metric, name, helptext in (
            ("prompt_tokens", "openbeast_edge_prompt_tokens_total",
             "Prompt tokens billed per device."),
            ("completion_tokens", "openbeast_edge_completion_tokens_total",
             "Completion tokens generated per device."),
            ("latency_ms", "openbeast_edge_latency_ms_total",
             "Cumulative upstream latency per device."),
            ("max_tokens_defaulted", "openbeast_edge_max_tokens_defaulted_total",
             "Requests forwarded with the gate's default max_tokens."),
            ("dsml_healed", "openbeast_edge_dsml_healed_total",
             "Tool calls repaired from DSML text that leaked into a reply."),
            ("schemas_inlined", "openbeast_edge_schemas_inlined_total",
             "Tool schemas forwarded with their local $refs inlined.")):
        lines += [f"# HELP {name} {helptext}", f"# TYPE {name} counter"]
        for (dev,), n in series(metric):
            lines.append(f'{name}{{device="{_esc(dev)}"}} {n}')
    return StreamingResponse(iter(["\n".join(lines) + "\n"]),
                             media_type="text/plain; version=0.0.4")


async def health(request: Request):
    reg: Registry = request.app.state.registry
    reg.reload()
    if _introspection_scope(request) != "*":
        # Remote callers get liveness only — no roster size, no upstream URL.
        # That includes an enrolled device: its key proves which tenant it
        # is, not that it may read the rig's roster.
        return JSONResponse({"status": "ok", "service": "beast-gate"})
    return JSONResponse({
        "status": "ok",
        "service": "beast-gate",
        "auth": _auth_mode(reg),
        "devices": len(reg._by_hash),
        "upstream": UPSTREAM,
        "thinking_default": live_thinking_default(),
        "max_tokens_default": live_max_tokens_default(),
        # what the gate started with, and whether .run/gate-limits.json is
        # overriding it right now (scripts/limits.sh)
        "started_with": {"thinking_default": THINKING_DEFAULT,
                         "max_tokens_default": MAX_TOKENS_DEFAULT},
        "live_override": LIVE_LIMITS.get(),
        # the tool-schema pass: on/off, and whether the env, the serve's
        # declaration (.run/gate-serve.json) or the default (off) decided
        "schema_inline": dict(zip(("on", "source"), live_schema_inline())),
        "serve": LIVE_SERVE.get(),
        "policy_reload_degraded": {"limits": LIVE_LIMITS.degraded, "serve": LIVE_SERVE.degraded},
    })


@asynccontextmanager
async def _lifespan(app):
    # No overall timeout (a long generation is legitimate), but connect/read
    # deadlines are essential: with timeout=None a WEDGED (not crashed)
    # llama-server pins the device's in-flight slot forever, and the caller
    # hangs with no error. Read timeout is generous and tunable.
    app.state.client = httpx.AsyncClient(timeout=httpx.Timeout(
        None,
        connect=obconf.env_float("OPENBEAST_EDGE_CONNECT_TIMEOUT", 10.0, lo=0.001),
        read=obconf.env_float("OPENBEAST_EDGE_READ_TIMEOUT", 600.0, lo=0.001),
    ))
    app.state.registry = Registry()
    app.state.limiter = Limiter()
    # Mint the local token EAGERLY. _is_local() short-circuits when the header
    # is absent, so a lazy mint would leave .run/edge-local.token missing
    # until some caller happened to send one — and start.sh/doctor read that
    # file to build their own probe. It must exist the moment we serve.
    _local_token()
    try:
        yield
    finally:
        await app.state.client.aclose()


app = Starlette(
    routes=[
        Route("/gate/health", health, methods=["GET"]),
        Route("/gate/metrics", metrics, methods=["GET"]),
        Route("/{path:path}", gate,
              methods=["GET", "POST", "PUT", "DELETE", "PATCH"]),
    ],
    lifespan=_lifespan,
)


def main() -> None:
    """Bind the port FIRST, then mint the local token (D18, as artifact_server).

    uvicorn.run() runs lifespan startup — which minted the token — BEFORE it
    binds. So a second start (a double start.sh, a healthcheck --restart
    race, an operator retry) rewrote .run/edge-local.token and only then
    died on EADDRINUSE, leaving the LIVE gate holding a secret no file
    matches: doctor and start.sh silently fell back to the anonymous view.
    A start that cannot own the port now never touches the token file.
    """
    import uvicorn
    infos = socket.getaddrinfo(BIND, PORT, type=socket.SOCK_STREAM)
    infos.sort(key=lambda i: i[0] != socket.AF_INET)   # a NAME: prefer IPv4
    family, stype, proto, _, addr = infos[0]
    sock = socket.socket(family, stype, proto)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(addr)
        sock.listen(128)
    except OSError as e:
        sock.close()
        print(f"ERROR: cannot bind {BIND}:{PORT} ({e}) — another beast-gate "
              "is probably already running. Its locality token has been left "
              "alone, so doctor/start.sh introspection keeps working.",
              file=sys.stderr)
        raise SystemExit(1)
    _local_token()          # lifespan's own call is then a no-op
    reg = Registry()
    mode = {"devices": "devices",
            "anon": "ANON (OPENBEAST_EDGE_ALLOW_ANON=true)",
            "closed": "CLOSED — enroll a device: ./scripts/clients.sh enroll <id>",
            }[_auth_mode(reg)]
    print(f"beast-gate on http://{BIND}:{PORT} -> {UPSTREAM}  auth={mode}  "
          f"default max_tokens={MAX_TOKENS_DEFAULT or 'off'}", flush=True)
    # Loopback by default like every other service; publish via tailscale.
    # timeout_graceful_shutdown: without it uvicorn waits FOREVER on SIGTERM
    # for every open request, and a generation through the gate runs for up
    # to OPENBEAST_EDGE_READ_TIMEOUT (600 s) per chunk, so one long stream
    # held a stop open until systemd's SIGKILL (beast-chat's fix, the same
    # hazard). The client sees its stream end; the stack is stopping anyway.
    config = uvicorn.Config(app, host=BIND, port=PORT, log_level="warning",
                            timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S)
    uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main()
