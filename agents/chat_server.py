#!/usr/bin/env python3
"""OpenBeast beast-chat — the sessions API and the mobile console.

The problem this solves: agents and long jobs on the rig outlive the terminal
that started them. `check_agent` polling from a laptop is a poor substitute for
watching one work, and there was no way at all to say something to a running
agent. beast-chat turns every long-running thing on the box into an addressable
SESSION with a live transcript you can attach to from a phone, steer, and stop.

Three pieces, and only the first two live here:

  LEDGER    agents/sessions.py owns the on-disk record of every session
            (state, pid/pgid, transcript path, inbox path). This module never
            writes those files directly — it goes through that API so the CLI,
            the MCP surface and this server cannot drift.
  STREAM    GET /api/chat/sessions/{id}/events is an SSE reattach stream
            modelled on llama.cpp's GET /v1/stream?conv_id&from=N
            (llama.cpp/tools/server/server-stream.cpp): the client passes a
            BYTE OFFSET, gets everything from there, then stays attached for
            live bytes. Every frame carries its own end offset in the SSE `id:`
            field, so a phone that drops mid-stream reconnects with
            `from=<last id>` and loses nothing and duplicates nothing. That is
            the whole contract; there is no server-side per-client cursor to
            get out of sync.
  CONSOLE   agents/chat_ui/console.html, served at / under a strict
            same-origin CSP. Self-contained: no framework, no CDN, no fonts.

Transcripts are the source of truth for the stream, not an in-memory buffer.
A session's transcript is an append-only file — `kind="agent"` writes the
runner's JSONL event stream (agents/runner.py log_event), `kind="job"` writes
plain text. Following a file means the server can restart, the producer can
restart, and a reader from an hour ago can still resume exactly.

Auth. IDENTITY IS REQUIRED — there is no anonymous read. A transcript is
file contents, command output and everything the model has been shown, so a
request carrying no credential at all must never stream one: combined with an
unchecked Host header that is a browser-rebinding read of the whole rig from
any page the operator happens to visit, published or not.

  READ    one of: the rig-local token (below); a Tailscale-User-Login the
          operator list allows (the list is an ALLOWLIST when set, and when
          unset any *identified* login passes — single-user default, which is
          still not "anonymous"); or an enrolled device key with the `chat`
          scope. Nothing at all => 404. Unlisted => 404, never 403: an
          unauthorized reader learns nothing about what exists.
  WRITE   additionally an enrolled device key (.run/clients.json, schema in
          scripts/clients.sh) carrying the `chat` scope. Missing, unknown,
          revoked or unscoped all answer 404 — identically, because a 401/404
          split is a membership oracle for the operator list. Rate limited
          per device.
  LOCAL   a caller that can read .run/chat-local.token is ON this box and
          bypasses both — the same proof-of-locality trick as agents/edge.py,
          because `tailscale serve` makes every remote caller look like
          127.0.0.1 and the peer address therefore proves nothing.
  HOST    TrustedHostMiddleware pins the Host header to loopback, this
          machine's names and the tailnet (`*.ts.net`). The second half of
          the rebinding defence: a hostile name that resolves to 127.0.0.1
          never reaches a route.
  SCHEMA  openapi_url=None. /docs and /redoc were already off; the schema
          endpoint was still publishing the entire write contract to a caller
          404'd everywhere else.
  HEALTH  the one ungated route, and to an unidentified caller it answers
          {"status": "ok"} and nothing more (start.sh probes it with no
          credential). Counts and paths need a read credential.

Lifecycle. A job spawned HERE runs under scripts/job.sh's supervisor, which
writes its own terminal state; an agent writes its own. This module still
keeps the Popen handle and reaps it, and finalizes the ledger from the exit
status (0 -> done, >0 -> failed, <0 -> stopped) only when the record is still
`running`/`lost` — a child that died before it could write anything. Without
the reap the child becomes a zombie, a zombie still answers the liveness
check, and the session reads `running` forever while /send queues into a
corpse.

Env:
  OPENBEAST_CHAT_PORT          listen port            (default 3003)
  OPENBEAST_CHAT_BIND          bind address           (default 127.0.0.1;
                               off loopback, the login header is ignored
                               from non-loopback peers — device keys only)
  OPENBEAST_CHAT_OPERATORS     comma-separated logins (unset = any
                               identified login reads; anonymous never)
  OPENBEAST_CHAT_RATE_PER_MIN  write rate per device  (default 60)
  OPENBEAST_CHAT_STOP_TERM_S   SIGTERM escalation     (default 30)
  OPENBEAST_CHAT_STOP_KILL_S   SIGKILL escalation     (default 60)
  OPENBEAST_CHAT_POLL_MS       transcript poll period (default 250)
  OPENBEAST_CHAT_HEARTBEAT_S   SSE comment heartbeat  (default 15)
  OPENBEAST_CHAT_RUN_DIR       override .run          (tests)
  OPENBEAST_CHAT_ALLOWED_HOSTS extra trusted Host values, comma separated
  OPENBEAST_CHAT_AUTH_RECHECK_S  re-authorize an open stream every N seconds
                               (default: the heartbeat period, capped at 5)
  OPENBEAST_CHAT_SOCKET        also listen on this Unix socket (0600)
  OPENBEAST_CHAT_LOGIN_FROM    loopback (default) | unix — where a
                               Tailscale-User-Login header counts
  OPENBEAST_CHAT_AUDIT_MAX_MB  rotate chat-audit.jsonl past this (default 50)
  OPENBEAST_CHAT_AUDIT_DENIALS_PER_MIN  unverified denial rows per peer (60)
  OPENBEAST_CHAT_NOTIFY_URL    ntfy-compatible topic URL; empty = no alerts
  OPENBEAST_CHAT_NOTIFY_ON     states that alert (default failed,lost,done)
  OPENBEAST_CHAT_NOTIFY_TOKEN_FILE  bearer token for the notify URL (a file,
                               never argv or env)
  OPENBEAST_CHAT_NOTIFY_PERIOD_S  ledger diff period (default 5)
  OPENBEAST_CHAT_PUBLIC_URL    console URL for deep links (default: detected
                               from `tailscale serve status`, :8445)
  OPENBEAST_CHAT_SLOT_URL      beast-slot URL for the model picker
                               (default http://127.0.0.1:$DASHBOARD_PORT/api/slot)
  OPENBEAST_CHAT_GPU_LEASE     GPU lease file (default .run/gpu.lease)
  OPENBEAST_CHAT_SCOPE         off = never wrap spawns in systemd-run (tests)
  OPENBEAST_CHAT_LOG_DIR       transcript dir for spawned sessions (tests)
  OPENBEAST_BEAST_DEN          true mounts beast-den's /api/den/* routes
                               (agents/den_api.py, docs/BEAST_DEN.md); unset
                               or false (the default) mounts nothing
  OPENBEAST_DEN_NOTIFY_TOPIC   the den's own ntfy topic on CHAT_NOTIFY_URL's
                               server; empty = no den push
  <run_dir>/chat-presets.json  operator-authored job presets (0600)
"""
import asyncio
import base64
import contextlib
import copy
import functools
import hashlib
import hmac
import ipaddress
import json
import os
import re as _re
import shlex
import signal
import stat as _stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import (HTMLResponse, JSONResponse, PlainTextResponse,
                               Response, StreamingResponse)
from starlette.middleware.trustedhost import TrustedHostMiddleware

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import brand  # noqa: E402  the shared tokens, icon and fonts — agents/brand/
import chat_continue  # noqa: E402  Continue's chain digest (POST …/continue)
import loginsock  # noqa: E402
import noredirect  # noqa: E402  pushes never follow a redirect with the ntfy token
import obconf  # noqa: E402  numeric env knobs that cannot crash the start
import sessions  # noqa: E402  frozen contract — agents/sessions.py

REPO_DIR = os.path.dirname(_HERE)
RUN_DIR = os.path.join(REPO_DIR, ".run")
CONSOLE_PATH = os.path.join(_HERE, "chat_ui", "console.html")
RUNNER_PATH = os.path.join(_HERE, "runner.py")
# API jobs run under the same supervisor `job.sh run` uses (see create_session).
JOB_SH_PATH = os.path.join(REPO_DIR, "scripts", "job.sh")
# Where transcripts are archived. Matches agents/runner.py
# DEFAULT_LOG_DIR and mcp_server._LOG_DIR — one archive, not three.
LOG_DIR = os.path.join(_HERE, "logs")


def _log_dir() -> str:
    """LOG_DIR, unless OPENBEAST_CHAT_LOG_DIR moves it (a test server run as
    a separate process must never write into the repo's agents/logs/)."""
    return (os.environ.get("OPENBEAST_CHAT_LOG_DIR") or "").strip() or LOG_DIR



def _pack_context_args(task: str, workdir: str, context: str) -> tuple[list[str], dict]:
    """(runner context argv, info) — agents/lang/pack_context.context_args,
    fail-soft: a pack problem is "no pack", never a failed start."""
    try:
        from lang import pack_context as _pc     # noqa: PLC0415
        return _pc.context_args(task, workdir, context)
    except Exception:                             # noqa: BLE001
        return (["--context", context] if context else []), {}


DEFAULT_PORT = 3003
TERMINAL_STATES = frozenset(s for s in sessions.STATES if s != "running")

# agents/runner.py truncates every tool result to this many characters before
# logging it. The console must be able to say "there was more" rather than
# silently presenting a clipped result as complete.
TOOL_RESULT_LIMIT = 2000

# The closed set of SSE event names a client can bind. Anything the runner
# grows in future arrives as `unknown` with its real type inside the payload,
# so an older console degrades to "show it as raw" instead of dropping it.
AGENT_EVENT_TYPES = frozenset({
    "start", "spawn", "iteration", "assistant", "tool_call", "compaction",
    "steer", "paused", "error", "context_overflow_unrecoverable", "done",
    "max_iterations",
})
CONTROL_EVENT_TYPES = frozenset({"hello", "end", "lost", "log", "unknown"})

MAX_MESSAGE_BYTES = 32 * 1024
# The longest operator message an agent actually RECEIVES: sessions.py clips
# every op to OP_MAX_TEXT and the runner clips again to the same figure (its
# _SAY_MAX_CHARS — runner.py is era-locked, so this side conforms). /send used
# to accept 32 KiB, answer "queued — lands at the next turn", and deliver the
# first 4000 characters: a 10 KB instruction ending "FINAL INSTRUCTION: do not
# delete anything" arrived without its last line and without any marker the
# model could see. A message the agent cannot receive whole is now refused.
MAX_MESSAGE_CHARS = sessions.OP_MAX_TEXT
# How long POST /api/chat/sessions waits for the child to register itself
# before answering with a provisional record.
REGISTER_WAIT_S = 5.0
# Longest caller-controlled string (a claimed login, a device id) an audit row
# will carry. The login header alone can be ~16 KB (the h11 header limit).
AUDIT_FIELD_MAX = 256
# Ledger meta keys the SERVER owns. A caller may attach free-form meta to a
# session it starts; it may not attach these, because they are load-bearing
# for liveness (`pid_start`, `boot_id`) and for steering (`cursor`). The list
# lives in sessions.py beside the code that writes them: this copy omitted
# boot_id after [54] added it, and a caller's boot_id — merged over the
# runner's own by annotate_when_registered — bore a live agent as `lost`.
RESERVED_META = sessions.SERVER_OWNED_META
#: Continue's chain linkage: written only from server_meta in spawn_planned,
#: never from a caller's meta (sessions.py is a frozen contract, so not
#: added to SERVER_OWNED_META there).
CHAIN_META = ("continued_from", "chain_root", "chain_turn")
# How much transcript one read may pull. The SSE reader used to do an
# uncapped f.read() from the requested offset, and every replay-from-zero —
# a fresh page load, the Replay button, or the mid-stream `lost` reset —
# pulled a whole job transcript into one bytes object (plus a tuple per
# line) while the event loop was blocked, starving every other attached
# stream and /api/chat/health with it. Matches sessions.INBOX_MAX_READ.
STREAM_MAX_READ = 256 * 1024
# A producer that never emits a newline must not wedge the reader. Past
# this, the chunk is emitted as one line and the offset advances over it —
# the same escape agents/mcp_server.py uses for tail_transcript.
STREAM_MAX_LINE = 1024 * 1024

# The console is entirely self-contained; say so in a header so a stray
# <script src> or third-party webfont can never start working by accident.
# font-src 'self' is for the two brand faces this server hands out itself
# (/fonts/, from agents/brand/).
#
# script-src never carries 'unsafe-inline'. The console's own inline
# scripts are admitted by their sha256 (console_csp, computed from the bytes
# actually served), so markup that reached the page some other way — an
# escaping slip — cannot run, and cannot read the device key the page holds
# (with the den on, a key that types into live terminals).
_CSP_TEMPLATE = ("default-src 'none'; "
                 "img-src 'self' data:; "
                 "font-src 'self'; "
                 "style-src {styles}; "
                 "script-src {scripts}; "
                 "connect-src 'self'; "
                 "manifest-src 'self'; "
                 "worker-src 'self'; "
                 "base-uri 'none'; "
                 "form-action 'none'; "
                 "frame-ancestors 'none'")
#: The policy of every response that is not the console page (the event
#: stream): the same rules, and no script at all.
CSP = _CSP_TEMPLATE.format(styles="'unsafe-inline'", scripts="'none'")
_INLINE_SCRIPT_RE = _re.compile(
    r"<script\b([^>]*)>(.*?)</script\s*>", _re.S | _re.I)


@functools.lru_cache(maxsize=8)
def console_csp(html: str, den: bool = False) -> str:
    """The console page's CSP: script-src is the sha256 of each inline
    <script> in `html` (the browser hashes the element's text after the
    parser's newline normalisation, so CR LF is hashed as LF). With the den
    on (BEAST_DEN=true), 'self' is added for the vendored xterm.js and its
    stylesheet from /vendor/xterm/ (pinned by sha256 in
    agents/chat_ui/vendor/xterm/VENDOR.lock). Still nothing from anywhere
    else, and never 'unsafe-inline' for script."""
    hashes = []
    for attrs, body in _INLINE_SCRIPT_RE.findall(html):
        if _re.search(r"\bsrc\s*=", attrs, _re.I):
            continue
        body = body.replace("\r\n", "\n").replace("\r", "\n")
        digest = base64.b64encode(
            hashlib.sha256(body.encode("utf-8")).digest()).decode("ascii")
        token = f"'sha256-{digest}'"
        if token not in hashes:
            hashes.append(token)
    scripts = (["'self'"] if den else []) + hashes
    return _CSP_TEMPLATE.format(
        styles="'self' 'unsafe-inline'" if den else "'unsafe-inline'",
        scripts=" ".join(scripts) or "'none'")


def den_enabled() -> bool:
    """BEAST_DEN=true (env: OPENBEAST_BEAST_DEN from lib/conf.sh, or BEAST_DEN).
    Off by default; when off, nothing of the den is imported or mounted."""
    for key in ("OPENBEAST_BEAST_DEN", "BEAST_DEN"):
        tok = (os.environ.get(key) or "").strip().split()
        if tok:
            word = tok[0].split("#", 1)[0].strip("\"'").lower()
            if word:
                return word in ("1", "true", "yes", "on")
    return False


def _den_notifier(run_dir: str, port: int):
    """The den's push channel: DEN_NOTIFY_TOPIC on the same ntfy server and
    with the same token file as CHAT_NOTIFY_URL. None unless both are set."""
    topic = (os.environ.get("OPENBEAST_DEN_NOTIFY_TOPIC") or "").strip()
    chat_url = (os.environ.get("OPENBEAST_CHAT_NOTIFY_URL") or "").strip()
    if not topic or not chat_url.startswith(("http://", "https://")):
        return None
    if not all(c.isalnum() or c in "-_" for c in topic) or len(topic) > 64:
        print("[beast-den] DEN_NOTIFY_TOPIC must be [A-Za-z0-9_-]{1,64} — den "
              "push is OFF", file=sys.stderr)
        return None
    scheme, rest = chat_url.split("://", 1)
    base = f"{scheme}://{rest.split('/', 1)[0]}"
    return Notifier(f"{base}/{topic}", on=("done",),
                    token_file=(os.environ.get("OPENBEAST_CHAT_NOTIFY_TOKEN_FILE")
                                or "").strip(),
                    state_path=os.path.join(run_dir, "den-notify-state.json"),
                    port=port)


def _login_socket() -> str:
    """OPENBEAST_CHAT_SOCKET as configured ('' when there is none)."""
    return (os.environ.get("OPENBEAST_CHAT_SOCKET") or "").strip()


def _peer_is_loopback(request) -> bool:
    """May this connection's peer assert an identity by HEADER?

    Tailscale-User-Login is a credential only because `tailscale serve` is
    the one thing that can set it — it strips client copies and dials us
    from 127.0.0.1. OPENBEAST_CHAT_BIND is an operator knob, and set to
    0.0.0.0 or a LAN/tailnet address it let any host that could reach the
    port send `Host: localhost` + any login and read every transcript. The
    header therefore counts only from a loopback peer, or from a request
    that arrived on OUR Unix socket (on this box by construction). A device
    key and the locality token are secrets, not claims, and work from
    anywhere.

    A missing peer address is NOT a Unix socket: uvicorn reports none for a
    TCP connection reset before connection_made, and that request is still
    served (loginsock module docstring). The socket is identified from the
    listener (scope["server"]), never from what is absent.

    Loopback is necessary, never sufficient: `tailscale serve` makes every
    remote caller loopback, which is why LOCAL is the token (see module
    docstring) and not this. Anything that is not an IP literal fails closed.
    """
    client = getattr(request, "client", None)
    if client is None:
        return loginsock.arrived_on(request, _login_socket())
    try:
        addr = ipaddress.ip_address((client.host or "").split("%", 1)[0])
    except ValueError:
        return False
    mapped = getattr(addr, "ipv4_mapped", None)
    return bool(addr.is_loopback or (mapped is not None and mapped.is_loopback))


def login_source() -> str:
    """OPENBEAST_CHAT_LOGIN_FROM: 'loopback' (default) or 'unix'."""
    v = (os.environ.get("OPENBEAST_CHAT_LOGIN_FROM") or "loopback").strip().lower()
    return "unix" if v == "unix" else "loopback"


def _unix_listener(path: str):
    """Bind the login-bearing Unix socket (loginsock.unix_listener): 0600,
    in a directory only we own and only we can write."""
    return loginsock.unix_listener(path, "chat_server")


def _bind_is_loopback(host: str) -> bool:
    """Is a bind address loopback-only? A NAME counts only if it is
    `localhost`; anything that has to be resolved is treated as off-box."""
    h = (host or "").strip().strip("[]")
    if h.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Proof of locality (same construction as agents/edge.py)
# ---------------------------------------------------------------------------

def _mint_local_token(path: str) -> str:
    """Shared secret proving the caller has filesystem access to this box.

    NOT derived from the peer address: `tailscale serve` reverse-proxies into
    127.0.0.1, so every remote tailnet caller arrives looking like loopback.
    Reading a 0600 file in .run/ is the real local/remote boundary. Minted
    fresh per process so a stale copy is worthless.
    """
    token = uuid.uuid4().hex
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # O_TRUNC on an existing path keeps the OLD mode — fchmod explicitly,
        # or a token left 0644 by some earlier run stays world-readable.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(token)
    except OSError as e:
        # Loud, not swallowed: without the file no local tool can present the
        # token and loopback introspection silently stops working.
        print(f"[beast-chat] WARNING: could not write {path} ({e}) — "
              f"rig-local callers will need an enrolled device key",
              file=sys.stderr)
    return token


# ---------------------------------------------------------------------------
# Device registry (.run/clients.json — schema owned by scripts/clients.sh)
# ---------------------------------------------------------------------------

class DeviceRegistry:
    """Stat-gated reader for the enrolled-device registry.

    Deliberately a local reimplementation rather than an import of
    agents/edge.py: that module is the beast-gate's, carries gate-specific
    global state, and this server must not acquire a reason to be restarted
    whenever the gate changes. The file format is the contract, not the code.
    """

    def __init__(self, path: str):
        self.path = path
        self._stamp = None
        self._by_hash: dict[str, dict] = {}
        self._present = False
        self.reload()

    def reload(self) -> None:
        try:
            st = os.stat(self.path)
        except OSError:
            self._by_hash, self._present, self._stamp = {}, False, None
            return
        # (mtime, size, inode) — mtime alone misses two writes inside one
        # filesystem timestamp tick, and a stale map is a MISSED REVOCATION.
        stamp = (st.st_mtime, st.st_size, st.st_ino)
        if stamp == self._stamp:
            return
        try:
            with open(self.path) as f:
                data = json.load(f)
            # JSON of the wrong SHAPE (a top-level list, null, a non-string
            # key hash) is as unusable as a parse error: it used to raise
            # AttributeError out of the constructor (beast-chat would not
            # start) and out of every later device lookup (500s).
            devices = (data.get("devices", []) if isinstance(data, dict)
                       else None)
            if not isinstance(devices, list):
                raise ValueError("devices is not a list")
            by_hash = {}
            for dev in devices:
                if not isinstance(dev, dict):
                    continue
                digest = str(dev.get("key_sha256") or "").strip().lower()
                if digest:
                    by_hash[digest] = dev
        except (OSError, ValueError, AttributeError, TypeError):
            return  # half-written / wrong-shaped: keep the last good map
        self._by_hash, self._present, self._stamp = by_hash, True, stamp

    @property
    def configured(self) -> bool:
        self.reload()
        return self._present and bool(self._by_hash)

    def lookup(self, presented_key: str) -> dict | None:
        """Device for a bearer key, or None. Revoked devices return None."""
        self.reload()
        if not presented_key:
            return None
        digest = hashlib.sha256(presented_key.encode()).hexdigest()
        for key_hash, dev in self._by_hash.items():
            if hmac.compare_digest(key_hash, digest):
                return None if dev.get("revoked_at") else dev
        return None


def _has_scope(device: dict, scope: str) -> bool:
    """Scopes are opt-in and fail closed.

    Devices enrolled before scopes existed have no `scopes` field at all. Those
    devices must NOT inherit chat access: enrolling a laptop for inference is
    not consent to steer agents on the rig. No field => no scope.
    """
    scopes = device.get("scopes")
    if not isinstance(scopes, (list, tuple)):
        return False
    if scope not in {str(s).strip().lower() for s in scopes}:
        return False
    return not _scope_expired(device, scope)


def _scope_expired(device: dict, scope: str, now: datetime | None = None) -> bool:
    """`scope_expires` (scripts/clients.sh --expires) maps a scope to a UTC
    ISO time after which the grant is gone. Absent = no expiry, as before.
    A value that does not parse is treated as EXPIRED: an expiry is a
    limit the operator asked for, and a typo must not lift it."""
    table = device.get("scope_expires")
    if not isinstance(table, dict) or scope not in table:
        return False
    raw = table.get(scope)
    if raw in (None, ""):
        return False
    try:
        when = datetime.strptime(str(raw), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return True
    current = now or datetime.now(timezone.utc).replace(tzinfo=None)
    return current >= when


class OperatorList:
    """The read allowlist, re-read on every check.

    Revoking a reader must not need a stack restart — the device registry has
    always reloaded itself that way and the operator list was the one
    credential that did not. Two sources, unioned:

      OPENBEAST_CHAT_OPERATORS   read from THIS PROCESS's environment at
                                 check time — which conf.sh fixed at start,
                                 so an openbeast.conf edit needs a restart
      <run_dir>/chat-operators   one login per line, `#` comments, stat-gated
                                 (the hot-revocable half)
                                 exactly like clients.json (mtime+size+inode,
                                 because mtime alone misses two writes inside
                                 one filesystem timestamp tick)

    Empty env AND no file is the single-user default: any *identified*
    login passes. It is not an anonymous bypass — read_gate still demands a
    credential of some kind.

    The file's EXISTENCE is what turns enforcement on, not its contents: a
    file that is empty, all comments, or mid-rewrite by an editor is an
    allowlist of nobody, and denies every login. Removing the last reader is
    a revocation; it must never be the switch that opens reads to the whole
    tailnet. Likewise, once this process has seen the file, a later stat
    failure (deleted, unreadable directory) fails CLOSED until restart —
    going back to open mode is a deliberate act (delete the file, restart),
    never a side effect of a lockdown.
    """

    def __init__(self, path: str, env_var: str = "OPENBEAST_CHAT_OPERATORS"):
        self.path = path
        self.env_var = env_var
        self._stamp = None
        self._file: set[str] = set()
        self._file_seen = False   # sticky: the file existed at some check

    def _reload_file(self) -> None:
        try:
            st = os.stat(self.path)
        except OSError:
            self._file, self._stamp = set(), None
            return
        self._file_seen = True
        stamp = (st.st_mtime, st.st_size, st.st_ino)
        if stamp == self._stamp:
            return
        try:
            with open(self.path) as f:
                raw = f.read()
        except OSError:
            return  # half-written: keep serving the last good list
        out = set()
        for line in raw.splitlines():
            login = line.split("#", 1)[0].strip().lower()
            if login:
                out.add(login)
        self._file, self._stamp = out, stamp

    def current(self) -> set[str]:
        self._reload_file()
        env = {x.strip().lower()
               for x in os.environ.get(self.env_var, "").split(",")
               if x.strip()}
        return env | self._file

    @property
    def configured(self) -> bool:
        return bool(self.current()) or self._file_seen

    def allows(self, login: str) -> bool:
        listed = self.current()
        if not listed and not self._file_seen:
            return True
        return (login or "").strip().lower() in listed


# The rebinding allowlist now lives in agents/hostpolicy.py so beast-artifact
# shares this exact list instead of carrying a second copy that can drift.
# Re-exported here because this is where callers have always found it.
from hostpolicy import trusted_hosts  # noqa: E402,F401


# ---------------------------------------------------------------------------
# Transcript reading — the stream's whole source of truth
# ---------------------------------------------------------------------------

def _file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _open_transcript(path: str):
    """open(path, "rb"), for a REGULAR file only — else OSError.

    `record["transcript"]` is whatever the registering process said, and a
    runner's --log-file is taken as given. A FIFO there blocked open()
    forever (one pinned threadpool worker per session-list poll until every
    sync route stalled), and /dev/zero has getsize() == 0, so the size-bounded
    reads below fell through to an unbounded read() and OOM'd the server.
    O_NONBLOCK makes a FIFO open return at once; fstat on the OPEN fd (no
    stat-then-open race) then refuses anything that is not a plain file.
    Symlinks are still followed — to a regular file only.
    """
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(path, flags)
    try:
        if not _stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(f"not a regular file: {path}")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def read_lines_from(path: str, offset: int) -> tuple[list[tuple[str, int]], int]:
    """Complete lines at/after `offset`, plus the new offset.

    Returns [(text, end_offset), ...] where end_offset is the byte position
    immediately AFTER that line's terminating newline — i.e. exactly the value
    a client passes back as `from=` to receive the next line and nothing else.

    A partial trailing line (the producer is mid-write) is never emitted and
    never advances the offset, so a reader can never observe half an event.

    BOUNDED at STREAM_MAX_READ bytes per call. The caller's loop already
    re-reads without sleeping while lines keep coming, so a big backlog is
    paged rather than slurped; the returned offset is the exact resume point,
    which is all a capped read needs to be correct.
    """
    try:
        with _open_transcript(path) as f:
            f.seek(offset)
            buf = f.read(STREAM_MAX_READ)
            if buf and b"\n" not in buf and len(buf) >= STREAM_MAX_READ:
                # No line ending in the whole window. Grow ONCE, then give up
                # and treat the chunk as a line — otherwise a producer writing
                # a single enormous line (or only \r) makes this reader return
                # nothing, forever, at the same offset.
                buf += f.read(STREAM_MAX_LINE - STREAM_MAX_READ)
    except OSError:
        return [], offset
    if not buf:
        return [], offset
    out: list[tuple[str, int]] = []
    start = 0
    while True:
        nl = buf.find(b"\n", start)
        if nl < 0:
            break
        text = buf[start:nl].decode("utf-8", "replace").rstrip("\r")
        out.append((text, offset + nl + 1))
        start = nl + 1
    if not out and len(buf) >= STREAM_MAX_LINE:
        # The long-line escape. Emit it and advance past it: a stream that
        # cannot move is worse than one line that arrives unterminated.
        return ([(buf.decode("utf-8", "replace").rstrip("\r"),
                  offset + len(buf))], offset + len(buf))
    return out, offset + start


def tail_start(path: str, tail: int) -> int:
    """Byte offset of the first WHOLE line within the last `tail` bytes.

    0 when the transcript is no bigger than that. The byte before the
    window decides: if it is a newline the window starts on a line; if not,
    skip forward past the next one. A window with no newline at all (one
    enormous line) starts at 0 — the reader's long-line escape handles it.
    """
    size = _file_size(path)
    if tail <= 0 or size <= tail:
        return 0
    pos = size - tail
    try:
        with _open_transcript(path) as f:
            f.seek(pos - 1)
            chunk = f.read(min(STREAM_MAX_LINE, size - pos + 1))
    except OSError:
        return 0
    nl = chunk.find(b"\n")
    if nl < 0:
        return 0
    return pos + nl                     # (pos - 1) + nl + 1


def parse_agent_event(text: str, offset: int, seq: int) -> tuple[str, dict]:
    """One JSONL transcript line -> (sse event name, payload)."""
    try:
        ev = json.loads(text)
        if not isinstance(ev, dict):
            raise ValueError("not an object")
    except Exception:
        return "unknown", {"type": "unparsed", "raw": text[:TOOL_RESULT_LIMIT],
                           "offset": offset, "seq": seq}
    ev = dict(ev)
    etype = str(ev.get("type") or "unknown")
    if etype == "tool_call":
        result = ev.get("result")
        # The runner clips to exactly TOOL_RESULT_LIMIT chars, so a result at
        # the limit is (all but certainly) clipped. Surfacing the flag is the
        # difference between "the command printed this" and "the command
        # printed at least this".
        ev["result_truncated"] = (isinstance(result, str)
                                  and len(result) >= TOOL_RESULT_LIMIT)
    ev["offset"] = offset
    ev["seq"] = seq
    ev["type"] = etype
    return (etype if etype in AGENT_EVENT_TYPES else "unknown"), ev


def sse_frame(event: str, data: dict, offset: int | None = None) -> str:
    """One SSE frame. `id:` carries the end offset — the resume token.

    Using the native `id:` field is not decoration: a browser EventSource
    replays it as Last-Event-ID on its own automatic reconnect, so the reattach
    works even when the reconnect is the browser's idea rather than ours. The
    same value is repeated inside `data` for curl and non-EventSource clients.
    """
    parts = []
    if offset is not None:
        parts.append(f"id: {offset}")
    parts.append(f"event: {event}")
    # json.dumps escapes newlines, so `data:` is always exactly one line.
    parts.append("data: " + json.dumps(data, default=str))
    return "\n".join(parts) + "\n\n"


def _status_acc() -> dict:
    return {"events": 0, "iterations": 0, "compactions": 0, "tool_calls": 0,
            "errors": 0, "tokens": {"prompt": 0, "completion": 0, "total": 0},
            "last_event": None, "last_line": ""}


def _status_fold(acc: dict, line: str, kind: str) -> None:
    """Fold ONE transcript line into the running status."""
    if not line.strip():
        return
    acc["events"] += 1
    acc["last_line"] = line[:500]
    if kind != "agent":
        return
    try:
        ev = json.loads(line)
    except Exception:
        return
    if not isinstance(ev, dict):
        return
    etype = ev.get("type")
    if etype == "iteration":
        acc["iterations"] = max(acc["iterations"], int(ev.get("number") or 0))
    elif etype == "compaction":
        acc["compactions"] += 1
    elif etype == "tool_call":
        acc["tool_calls"] += 1
    elif etype in ("error", "context_overflow_unrecoverable"):
        acc["errors"] += 1
    # done / max_iterations carry the run's token totals; any
    # event that carries them is allowed to update (monotonic).
    for src, dst in (("tokens_prompt", "prompt"),
                     ("tokens_completion", "completion"),
                     ("tokens_total", "total")):
        if isinstance(ev.get(src), int):
            acc["tokens"][dst] = max(acc["tokens"][dst], ev[src])
    if etype in ("done", "max_iterations"):
        acc["iterations"] = max(acc["iterations"],
                                int(ev.get("iterations") or 0))
        acc["compactions"] = max(acc["compactions"],
                                 int(ev.get("compactions") or 0))
    acc["last_event"] = {k: v for k, v in ev.items() if k != "result"}
    if etype == "tool_call":
        res = ev.get("result")
        acc["last_event"]["result_truncated"] = (
            isinstance(res, str) and len(res) >= TOOL_RESULT_LIMIT)


# (path, kind) -> {"file": (dev, ino), "offset": int, "mark": bytes, "acc"}.
# `offset` is the end of the last COMPLETE line folded into `acc`; `mark` is
# the bytes just before it, so a copytruncate rotation that regrew the file
# past the old offset is noticed and rescanned instead of resumed mid-line.
_STATUS_CACHE: "OrderedDict[tuple, dict]" = OrderedDict()
_STATUS_CACHE_MAX = 256
_STATUS_MARK = 64
_STATUS_LOCK = threading.Lock()


def derive_status(record: dict) -> dict:
    """Roll the transcript up into the numbers the console header shows.

    INCREMENTAL: the console fetches this on every session open, and a
    full pass json-parsed every line of a transcript that can be gigabytes
    (0.5 s per 200 MB, holding a threadpool worker) — while the stream it
    precedes reads only the tail. The rollup is cached per transcript and
    resumed from the last complete line, so each call costs only the bytes
    appended since the previous one.
    """
    path = record.get("transcript") or ""
    kind = record.get("kind") or "agent"
    status = {
        "kind": kind,
        **_status_acc(),
        "transcript_bytes": _file_size(path),
        "terminal": record.get("state") in TERMINAL_STATES,
    }
    if not path or not os.path.isfile(path):
        return status
    key = (path, kind)
    try:
        with _open_transcript(path) as f:
            st = os.fstat(f.fileno())
            ident = (st.st_dev, st.st_ino)
            with _STATUS_LOCK:
                ent = _STATUS_CACHE.get(key)
            acc, offset = _status_acc(), 0
            if (ent and ent["file"] == ident and ent["offset"] <= st.st_size):
                mark = ent["mark"]
                if mark:
                    f.seek(ent["offset"] - len(mark))
                    ok = f.read(len(mark)) == mark
                else:
                    ok = True
                if ok:
                    acc, offset = copy.deepcopy(ent["acc"]), ent["offset"]
            f.seek(offset)
            pending = b""
            consumed = offset
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    break
                buf = pending + chunk
                lines = buf.split(b"\n")
                pending = lines.pop()
                for raw in lines:
                    consumed += len(raw) + 1
                    _status_fold(acc, raw.decode("utf-8", "replace")
                                 .rstrip("\r"), kind)
            mark = b""
            if consumed:
                f.seek(max(0, consumed - _STATUS_MARK))
                mark = f.read(min(_STATUS_MARK, consumed))
            with _STATUS_LOCK:
                _STATUS_CACHE[key] = {"file": ident, "offset": consumed,
                                      "mark": mark,
                                      "acc": copy.deepcopy(acc)}
                _STATUS_CACHE.move_to_end(key)
                while len(_STATUS_CACHE) > _STATUS_CACHE_MAX:
                    _STATUS_CACHE.popitem(last=False)
            if pending:
                # A line still being written counts NOW (as it always did)
                # but is never cached: it is re-read once it is complete.
                _status_fold(acc, pending.decode("utf-8", "replace")
                             .rstrip("\r"), kind)
    except OSError:
        return status
    status.update(acc)
    return status


# ---------------------------------------------------------------------------
# Process signalling (module level so tests can monkeypatch it)
# ---------------------------------------------------------------------------

def _int_or_zero(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def signal_identity_ok(record: dict) -> bool:
    """True only when the recorded pid is STILL the process we recorded.

    A pid is a reusable integer. On a box that spawns thousands of eval
    subprocesses, a stale ledger row pointing at a recycled pid is routine —
    and every path here ends in `killpg`, which would take down an unrelated
    process GROUP (a reviewer did exactly that through the bare-pid
    fallback). `meta["pid_start"]` is the process's start time captured at
    register(); it never repeats for the same pid. No pid_start at all means
    no proof of identity, and a path that SIGNALS must then refuse.
    """
    pid = _int_or_zero(record.get("pid"))
    if pid <= 1:
        return False
    # [54] pid_start is ticks since BOOT, so across a reboot the equality
    # below compares two different clocks and can match by coincidence —
    # precisely the killpg-a-stranger case this function exists to prevent.
    # Checking it in sessions.is_alive alone would fix the status column and
    # leave the signal path open, because this function reads meta itself.
    if sessions.from_another_boot(record):
        return False
    meta = record.get("meta")
    want = meta.get("pid_start") if isinstance(meta, dict) else None
    if want is None:
        return False
    try:
        current = sessions.pid_start_time(pid)
    except Exception:
        return False
    if current is None:
        return False
    return _int_or_zero(current) == _int_or_zero(want)


def _proc_table() -> dict[int, tuple[int, int, int]]:
    """{pid: (ppid, pgid, start)} for every process /proc will show us."""
    table: dict[int, tuple[int, int, int]] = {}
    try:
        names = os.listdir("/proc")
    except OSError:
        return table
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat", "rb") as fh:
                raw = fh.read().decode("utf-8", "replace")
        except OSError:
            continue
        fields = raw.rpartition(")")[2].split()
        # After comm: state=0, ppid=1, pgrp=2, ..., starttime=19.
        if len(fields) < 20:
            continue
        try:
            table[int(name)] = (int(fields[1]), int(fields[2]),
                                int(fields[19]))
        except ValueError:
            continue
    return table


def _descendant_groups(pid: int, session_pgid: int) -> list[tuple[int, int]]:
    """Process groups LED by a descendant of `pid`, outside its own group.

    Why this exists: agents/tools.py runs every bash-tool command with
    start_new_session=True, so the command sits in a group of its own, and
    the only thing enforcing its timeout is the runner's proc.wait(). Killing
    the runner's group — what Stop escalates to when the cooperative stop
    cannot land mid-tool-call — left that command running as an orphan with
    no timeout at all, holding its ports, RAM or GPU. The tree has to be
    read BEFORE the runner dies: after, the orphan's parent is the subreaper
    and nothing links it to this session any more.

    Only groups a descendant LEADS (pgid == its own pid) are returned, so a
    descendant that joined somebody else's group can never make us signal
    that group. Each entry carries the leader's start time so the caller can
    refuse a pid recycled between this snapshot and the signal.
    """
    table = _proc_table()
    children: dict[int, list[int]] = defaultdict(list)
    for p, (ppid, _pg, _st) in table.items():
        children[ppid].append(p)
    out: list[tuple[int, int]] = []
    seen = {pid}
    stack = list(children.get(pid, ()))
    while stack:
        p = stack.pop()
        if p in seen:
            continue
        seen.add(p)
        stack.extend(children.get(p, ()))
        _ppid, pg, start = table[p]
        if pg == p and pg != session_pgid and pg > 1:
            out.append((pg, start))
    return out


def _signal_descendant_groups(groups: list[tuple[int, int]], sig: int) -> None:
    own = os.getpgrp()
    for pg, start in groups:
        if pg == own:
            continue
        try:
            if sessions.pid_start_time(pg) != start:
                continue                 # gone, or a recycled pid: not ours
            os.killpg(pg, sig)
        except (ProcessLookupError, PermissionError, OSError):
            continue


def signal_session(record: dict, sig: int) -> bool:
    """Signal a session's process GROUP, falling back to the bare pid.

    The group is what matters: a runner that shelled out leaves children, and
    SIGTERM to the leader alone orphans them. Refuses to signal pgid <= 1 or
    our own group — a ledger record with a garbage pgid must not be able to
    take down this server or init — refuses entirely unless the recorded pid
    is still the process we registered (see signal_identity_ok), and signals
    the GROUP only when the session actually LEADS it (pgid == pid). A session
    that merely belongs to a group gets a bare-pid signal: killing a group
    this session did not create means killing processes that are not ours.
    """
    if not isinstance(record, dict) or not signal_identity_ok(record):
        return False
    pid = _int_or_zero(record.get("pid"))
    pgid = _int_or_zero(record.get("pgid") or record.get("pid"))
    # The session's tree reaches past its own group (tool commands run in
    # sessions of their own — see _descendant_groups). Snapshot it while the
    # parent links still exist; signal it after the session itself.
    try:
        subtree = _descendant_groups(pid, pgid)
    except Exception:
        subtree = []
    try:
        return _signal_session_group(pid, pgid, sig)
    finally:
        _signal_descendant_groups(subtree, sig)


def _signal_session_group(pid: int, pgid: int, sig: int) -> bool:
    # LEADERSHIP, not just membership. `pgid == pid` is what makes this pid the
    # group's leader, and it is the only case where killing the group is
    # killing *this session's* tree. Every intended producer satisfies it by
    # construction: scripts/job.sh turns on `set -m` specifically so its
    # supervisor is a group leader, and the console's own spawns use
    # start_new_session and record pgid=pid.
    #
    # What this rejects is a session that registered itself into SOMEONE
    # ELSE'S group: agents/runner.py calls sessions.register() with no pgid,
    # so sessions.py fills in os.getpgid(pid) — the group the process BELONGS
    # to. Start such an agent from a non-interactive script (no job control,
    # so the child inherits the script's group) and a Stop from the phone
    # killpg'd the script and every sibling it had — on this rig, a campaign
    # and all its stages. The old guard compared the live pgid to the recorded
    # one, which catches a RECYCLED pgid but passes a non-led one trivially,
    # because the process really is in that group. Found in the v1.4.0 review.
    leads_group = pgid == pid
    if pgid > 1 and pgid != os.getpgrp() and leads_group:
        # The leader is verifiably ours; only signal the group if that is
        # still the group it leads, so a recycled pgid cannot borrow the
        # identity proof we just made about the pid.
        try:
            live_pgid = os.getpgid(pid)
        except OSError:
            live_pgid = None
        if live_pgid is None or live_pgid == pgid:
            try:
                os.killpg(pgid, sig)
                return True
            except (ProcessLookupError, PermissionError, OSError):
                pass
    if pid > 1:
        try:
            os.kill(pid, sig)
            return True
        except (ProcessLookupError, PermissionError, OSError):
            pass
    return False


# ---------------------------------------------------------------------------
# E3 — children spawned HERE are ours to reap and ours to finalize
# ---------------------------------------------------------------------------

#: Live children by session id. Dropping a Popen on the floor is what made
#: every phone-started session immortal: nobody wait()s, the child becomes a
#: zombie, /proc still lists it, the liveness check says `running`, the SSE
#: stream never ends and /send keeps queueing into a corpse.
_CHILDREN: dict[str, subprocess.Popen] = {}
_CHILDREN_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# Spawned sessions must not live inside the STACK's systemd unit
# ---------------------------------------------------------------------------
# `./start.sh -d` (what docs/BEAST_CHAT.md tells operators to run) puts the
# supervisor, this server and therefore every session spawned below into ONE
# transient unit. start_new_session=True leaves the process group; it does not
# leave the cgroup. Measured: `systemctl --user stop <unit>` killed a setsid
# child and spared one started through `systemd-run --scope`. Two consequences,
# both contrary to what this feature promises:
#   * a job started from the phone dies on ANY ./stop.sh — including the
#     `./stop.sh && ./start.sh` that update.sh asks for — and a job that
#     itself restarts the stack kills itself halfway through;
#   * the job shares llama-server's MemoryMax, so an OOM kill inside the unit
#     can take the MODEL down: an optional console costing the core stack.
# `systemd-run --user --scope` execs the command in place (the pid Popen
# returns IS the command, so the ledger, the reaper and signal_session are
# unchanged) inside a scope of its own. Probed once, and skipped entirely
# when we are not in a service cgroup or systemd-run cannot reach the user
# manager — a session that starts un-scoped beats one that does not start.

_SCOPE_PREFIX: list[str] | None = None
_SCOPE_LOCK = threading.Lock()
# The parent every console-started scope lands in. Per-scope MemoryMax bounds
# ONE runaway session; two of them at 50% each (or one plus the stack) still
# filled the box, because the scopes shared no parent — the "never the box"
# promise held only for a session running alone. The slice carries the SAME
# cap as an aggregate, so the whole set of phone-started work is bounded.
JOB_SLICE = "openbeast-chat-jobs.slice"


def _in_service_cgroup() -> bool:
    try:
        with open("/proc/self/cgroup", "r", encoding="utf-8") as fh:
            leaf = fh.read().strip().splitlines()[-1].rsplit("/", 1)[-1]
    except (OSError, IndexError):
        return False
    return leaf.endswith(".service")


def _job_mem_max_bytes() -> int:
    """The memory bound each spawned session carries in its own scope.

    Leaving the stack's unit also leaves the stack's MemoryMax, and an
    UNBOUNDED phone-started job is the 2026-07-07 OOM incident again — the one
    start.sh's cap exists to prevent ("a runaway process can only take down
    the stack, never the box"). So every scope gets a cap of its own:
    OPENBEAST_CHAT_JOB_MEM_PCT percent of RAM (default 50; 0 disables).
    The same figure bounds all of them TOGETHER, via JOB_SLICE.
    """
    try:
        pct = int(os.environ.get("OPENBEAST_CHAT_JOB_MEM_PCT") or 50)
    except ValueError:
        pct = 50
    if pct <= 0:
        return 0
    total_kb = 0
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    total_kb = int(line.split()[1])
                    break
    except (OSError, ValueError, IndexError):
        total_kb = 0
    return total_kb * 1024 // 100 * min(pct, 100) if total_kb > 0 else 0


def _probe_scope() -> list[str]:
    import shutil
    exe = shutil.which("systemd-run")
    if (os.environ.get("OPENBEAST_CHAT_SCOPE") or "").strip().lower() in (
            "off", "0", "false", "no"):
        return []            # tests, and hosts where transient scopes misbehave
    if not exe or not _in_service_cgroup():
        return []
    prefix = [exe, "--user", "--scope", "--quiet", "--collect"]
    cap = _job_mem_max_bytes()
    if cap:
        # The aggregate bound first: a runtime drop-in on the shared slice
        # (a slice needs no unit file to be loaded, and --runtime keeps it off
        # disk). Only if it took do the scopes go into that slice — a slice
        # without its cap would be a promise with nothing behind it.
        if _cap_job_slice(cap):
            prefix.append(f"--slice={JOB_SLICE}")
        # No swap escape hatch either: a job thrashing swap takes the box's
        # responsiveness with it just as surely as one that fills RAM.
        prefix += ["-p", f"MemoryMax={cap}", "-p", "MemorySwapMax=0"]
    # A user scope's default OOMPolicy is `stop`: when the kernel OOM-kills
    # the biggest process, systemd SIGTERMs the rest of the scope — job.sh's
    # supervisor took that as an operator Stop (the verdict read "stopped by
    # operator"), and one bash tool call over the cap tore down a whole agent.
    # `continue` confines the kill to the process that blew the cap, so the
    # supervisor sees exit 137 and records it.
    oom = ["-p", "OOMPolicy=continue"]

    # The probe carries the SAME properties the real spawn will, so a systemd
    # too old for one of them falls back — first without OOMPolicy (older
    # scopes do not know it), then to a plain spawn — instead of failing
    # every job.
    def _probe(argv):
        try:
            return subprocess.run(argv + ["true"], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL,
                                  timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    ok = False
    for candidate in (prefix + oom + ["--"], prefix + ["--"]):
        if _probe(candidate):
            prefix, ok = candidate, True
            break
    if not ok:
        # Once, and out loud: a user bus that is slow at boot silently
        # disabled this for the life of the process.
        print("[beast-chat] systemd-run --scope is unavailable — sessions "
              "started from the console will live inside this unit (they die "
              "with ./stop.sh and share its memory cap)", file=sys.stderr)
    return prefix if ok else []


def _cap_job_slice(cap: int) -> bool:
    """Set MemoryMax/MemorySwapMax on JOB_SLICE; True when it took."""
    import shutil
    exe = shutil.which("systemctl")
    if not exe:
        return False
    try:
        ok = subprocess.run(
            [exe, "--user", "set-property", "--runtime", JOB_SLICE,
             f"MemoryMax={cap}", "MemorySwapMax=0"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    if not ok:
        print(f"[beast-chat] could not cap {JOB_SLICE} — each console "
              f"session keeps its own memory cap, but they are not bounded "
              f"together", file=sys.stderr)
    return ok


def scope_prefix() -> list[str]:
    """argv prefix that detaches a spawned session from our unit, or []."""
    global _SCOPE_PREFIX
    with _SCOPE_LOCK:
        if _SCOPE_PREFIX is None:
            _SCOPE_PREFIX = _probe_scope()
        return list(_SCOPE_PREFIX)


# ---------------------------------------------------------------------------
# What a spawned session may inherit (review chat-security-9)
# ---------------------------------------------------------------------------
# start.sh exports the stack's configuration — conf.sh's OPENBEAST_*KEY /
# SECRET / PASSWORD / TOKEN, the identity-JWT signing secret among them — and
# a console-started job inherited all of it, so any job that printed its
# environment (set -x, a crash handler, `env` while debugging) published those
# secrets to every READER of its transcript, a lower tier than the writer who
# started it. The bash tool strips exactly these names for model-authored
# commands; spawned sessions get the same list.

#: Mirrors agents/tools.py _scrubbed_env (era-locked, so read, not edited).
#: Used only if that import fails; tests pin the two to the same answers.
_SECRET_EXACT = frozenset({"OPENAI_API_KEY", "ANTHROPIC_API_KEY", "HF_TOKEN",
                           "GITHUB_TOKEN", "GH_TOKEN"})
_SECRET_PREFIXES = ("OPENBEAST_", "WEBUI_", "LLAMA_", "SEARXNG_")
_SECRET_MARKS = ("KEY", "SECRET", "PASSWORD", "TOKEN")


def is_secret_env_name(name: str) -> bool:
    up = str(name).upper()
    return up in _SECRET_EXACT or (up.startswith(_SECRET_PREFIXES)
                                   and any(t in up for t in _SECRET_MARKS))


def is_notify_env_name(name: str) -> bool:
    """OPENBEAST_CHAT_NOTIFY_* / CHAT_NOTIFY_* and any *NOTIFY_URL* /
    *NOTIFY_TOKEN* / *NOTIFY_TOPIC* (the den's ntfy topic, DEN_NOTIFY_TOPIC,
    is a credential the same way the chat topic URL is; scrubbed only with
    BEAST_DEN=true, so a child's env with the den off is as before)."""
    up = str(name).upper()
    return (up.startswith(("OPENBEAST_CHAT_NOTIFY_", "CHAT_NOTIFY_"))
            or "NOTIFY_URL" in up or "NOTIFY_TOKEN" in up
            or ("NOTIFY_TOPIC" in up and den_enabled()))


#: What an AGENT session's env re-admits past the scrub: the runner's
#: inference key, and the per-turn token cap (scripts/lib/conf.sh exports
#: OPENBEAST_AGENT_MAX_TOKENS for AGENT_PROFILE; a count, not a credential —
#: the scrub matches it only on the "TOKEN" in its name).
AGENT_CHILD_KEEP = ("OPENBEAST_API_KEY", "OPENAI_API_KEY", "OPENBEAST_AGENT_MAX_TOKENS")


def child_env(extra: dict | None = None, keep: tuple = ()) -> dict:
    """This process's environment minus the stack's secrets.

    `keep` re-admits named variables the child genuinely needs (the runner's
    inference key — it scrubs its own tools' env again before running
    anything the model wrote). `extra` is added last.
    """
    try:
        from tools import _scrubbed_env     # the bash tool's own list
        env = _scrubbed_env()
    except Exception:
        env = {k: v for k, v in os.environ.items()
               if not is_secret_env_name(k)}
    # The notify settings are this server's alone. The topic URL IS the
    # credential under ntfy's default read-write access, and its name matches
    # none of the KEY/SECRET/PASSWORD/TOKEN markers, so the shared scrub above
    # keeps it: a spawned agent's model-authored `env` (or a job) could read
    # it and post to, or subscribe to, the operator's phone. Drop the whole
    # family, whatever `keep` says.
    for name in list(env):
        if is_notify_env_name(name):
            env.pop(name)
    for name in keep:
        if name in os.environ and not is_notify_env_name(name):
            env[name] = os.environ[name]
    env.update({k: v for k, v in (extra or {}).items()
                if not is_notify_env_name(k)})
    return env


def terminal_state_for(returncode: int) -> str:
    """Exit status -> ledger state. 0 done, >0 failed, <0 (signalled) stopped."""
    rc = _int_or_zero(returncode)
    if rc == 0:
        return "done"
    if rc > 0:
        return "failed"
    return "stopped"


def exit_summary(returncode: int) -> str:
    rc = _int_or_zero(returncode)
    if rc >= 0:
        return f"exited with status {rc}"
    try:
        name = signal.Signals(-rc).name
    except (ValueError, AttributeError):
        name = f"signal {-rc}"
    return f"killed by {name}"


def annotate_when_registered(session_id: str, meta: dict, *,
                             timeout: float = 15.0, poll: float = 0.05,
                             proc: subprocess.Popen | None = None,
                             fields: dict | None = None) -> bool:
    """Merge our provenance into a record the CHILD owns (E4).

    We must not register() an id the runner registers for itself: register is
    a full overwrite, so whichever write lands last wins and started_by /
    device / command vanish non-deterministically — and it resets the
    runner's consumed-message cursor, which replays the operator's last
    instruction to a resumed agent. So wait for the owner's record to appear
    and touch() ours in, which merges.

    `fields` are top-level keys merged the same way — the caller's `title`:
    the runner registers itself titled with its task, so a title given to
    POST /api/chat/sessions was echoed in the 201 and then never reached the
    ledger (review chat-browser-9).
    """
    deadline = time.monotonic() + max(0.0, timeout)
    grace = None
    while True:
        exists = False
        try:
            exists = sessions.get(session_id) is not None
        except Exception:
            exists = False
        if exists:
            with contextlib.suppress(Exception):
                # Belt to create_session's strip: this merge lands OVER the
                # runner's own record, so a server-owned key here would
                # replace the runner's real pid_start/boot_id/cursor.
                extra = {k: v for k, v in (fields or {}).items()
                         if k in ("title",) and v}
                sessions.touch(session_id, meta={
                    k: v for k, v in (meta or {}).items()
                    if k not in RESERVED_META}, **extra)
            return True
        now = time.monotonic()
        if now >= deadline:
            return False
        if proc is not None and proc.poll() is not None:
            # The child died before it ever registered; one last look (it may
            # have written the record microseconds before exiting) and stop.
            if grace is None:
                grace = now + 0.5
            elif now >= grace:
                return False
        time.sleep(poll)


def reap_session(session_id: str, proc: subprocess.Popen, *,
                 annotate: dict | None = None, annotate_timeout: float = 15.0,
                 poll: float = 0.05, fields: dict | None = None,
                 fallback: dict | None = None) -> str | None:
    """Wait on our child, then record the truth. Blocking; see start_reaper.

    Finalizes ONLY from `running`/`lost`: an agent runner writes its own
    terminal state (an operator stop lands `stopped` on a process that then
    exits 0), and the exit status must not overwrite a verdict its owner
    already made. `lost` is the reconciler's guess and is exactly what we are
    here to replace with the exit status.

    `fallback` is the record to file when the child exits WITHOUT ever
    registering (a runner that died on bad input, an import error): the API
    had already answered 201 with a `running` record, and the session then
    simply never existed — no list row, no transcript, no error anywhere
    (review chat-security-6). It lands as `failed` with the exit status.
    """
    registered = True
    if annotate is not None:
        registered = annotate_when_registered(
            session_id, annotate, timeout=annotate_timeout, poll=poll,
            proc=proc, fields=fields)
    try:
        returncode = proc.wait()
    except Exception:
        returncode = None
    finally:
        with _CHILDREN_LOCK:
            _CHILDREN.pop(session_id, None)
    if returncode is None:
        return None
    state = terminal_state_for(returncode)
    rec = read_record_raw(session_id)
    if rec is None and not registered and fallback:
        with contextlib.suppress(Exception):
            fb = dict(fallback)
            sessions.register(
                session_id, kind=fb.get("kind") or "agent",
                title=fb.get("title") or "", pid=proc.pid, pgid=proc.pid,
                workdir=fb.get("workdir"), model=fb.get("model"),
                transcript=fb.get("transcript"), meta=fb.get("meta") or {})
            sessions.finalize(
                session_id, "failed" if state == "done" else state,
                summary=(f"exited before registering in the ledger "
                         f"({exit_summary(returncode)}) — the command never "
                         f"started as a session"))
        return "failed" if state == "done" else state
    if rec is not None and rec.get("state") not in ("running", "lost"):
        return rec.get("state")          # its owner already decided
    record_terminal_state(session_id, state, exit_summary(returncode))
    return state


def start_reaper(session_id: str, proc: subprocess.Popen,
                 annotate: dict | None = None,
                 annotate_timeout: float = 15.0, *,
                 fields: dict | None = None,
                 fallback: dict | None = None) -> threading.Thread:
    """One daemon thread per spawned child: reaps it and finalizes the ledger."""
    with _CHILDREN_LOCK:
        _CHILDREN[session_id] = proc
    t = threading.Thread(
        target=reap_session, args=(session_id, proc),
        kwargs={"annotate": annotate, "annotate_timeout": annotate_timeout,
                "fields": fields, "fallback": fallback},
        name=f"chat-reap-{session_id}", daemon=True)
    t.start()
    return t


def read_record_raw(session_id: str) -> dict | None:
    """Read a ledger record WITHOUT the reconcile-on-read side effect.

    sessions.get() PERSISTS the `lost` transition it infers. For a path that
    is about to record the real terminal state that write is a race we lose:
    finalize() is a compare-and-set and `lost` is terminal, so whoever writes
    first wins — and an operator stop would be permanently filed as a crash.
    sessions.reconcile() is pure; only the read wrapper writes. So read the
    file (record_path is public API) and reconcile it ourselves.
    """
    try:
        with open(sessions.record_path(session_id)) as f:
            rec = json.load(f)
    except (OSError, ValueError, TypeError):
        return None
    return rec if isinstance(rec, dict) and rec.get("id") else None


def record_terminal_state(session_id: str, state: str,
                          summary: str | None = None) -> bool:
    """Write a terminal state, correcting a `lost` GUESS if one got in first.

    finalize() refuses to re-decide a record that is already terminal, which
    is right: the first VERDICT wins, and a late atexit must not overwrite
    it. But `lost` is not a verdict — it is the reconciler's inference about
    a record nobody finalized, and it can be persisted by any concurrent
    reader (an attached SSE stream polls four times a second). We are the
    writer that actually knows: we hold the child, or we signalled it and
    watched it go. So a `lost` is corrected, and a done/failed/stopped that a
    session wrote for ITSELF is left exactly as it is.
    """
    try:
        if sessions.finalize(session_id, state, summary=summary,
                             override_lost=True):
            return True
    except Exception:
        return False
    rec = read_record_raw(session_id)
    # False from finalize is also "it already says exactly this".
    return bool(rec) and rec.get("state") == state


def _still_running(session_id: str) -> bool:
    try:
        rec = read_record_raw(session_id)
        if not rec:
            return False
        rec = sessions.reconcile(rec)    # pure: infers `lost`, writes nothing
        return rec.get("state") == "running"
    except Exception:
        return False


def start_escalation(session_id: str, term_after: float, kill_after: float,
                     poll: float = 0.5, *,
                     already_signalled: bool = False,
                     on_event=None) -> threading.Thread:
    """Watch a stopping session and escalate if it does not go quietly.

    `on_event(dict)` hears every signal this thread actually sends and the
    terminal state it records — the audit trail's view of an escalation,
    which used to exist only as a ledger summary (review chat-security-8).

    An agent's cooperative stop lands at the next turn, which can be a minute
    if it is mid-tool-call. So: ask nicely (the inbox op, written by the
    caller), SIGTERM the group at `term_after`, SIGKILL at `kill_after`. The
    thread exits the moment the session leaves `running`, so the common case
    costs one wakeup per half second for a few seconds and nothing after.

    WHATEVER WE SIGNALLED, THE RECORD LANDS ON `stopped`. Only the SIGKILL
    branch used to finalize, so a process that went quietly on the polite
    signal was reconciled to `lost` — which reads as "it crashed" and
    contradicts the plan's own checklist ("stop during a tool call: process
    gone, ledger `stopped`"). A session nobody here signalled keeps whatever
    terminal state its owner wrote.
    """
    started = time.monotonic()
    done = threading.Event()

    def run():
        # The /stop handler SIGTERMs a JOB itself before starting this thread.
        # Seeded False, a job that died on that signal looked like "gone, and
        # not by us": nothing finalized it and the reconciler filed an
        # operator stop as `lost`. (It only showed once a job could outlive
        # the server that held its reaper — which is now the normal case.)
        sent_term = bool(already_signalled)
        term_at = term_after              # local: the retry below moves it
        sent_kill = False
        kill_deadline = None

        def report(**ev):
            if on_event is not None:
                with contextlib.suppress(Exception):
                    on_event(ev)

        def finalize_stopped():
            summary = ("SIGKILL after stop request" if sent_kill
                       else "SIGTERM after stop request")
            record_terminal_state(session_id, "stopped", summary)
            report(outcome="finalized", state="stopped", summary=summary)

        while not done.wait(poll):
            if not _still_running(session_id):
                # It is gone. If we are why, say so; a cooperative exit keeps
                # the terminal state the session wrote for itself.
                if sent_term or sent_kill:
                    finalize_stopped()
                return
            now = time.monotonic()
            elapsed = now - started
            rec = read_record_raw(session_id) or {}
            if sent_kill:
                # SIGKILL cannot be caught, but the record only flips once
                # something reaps the child. Give it a few polls, then record
                # the truth we already know rather than looping forever.
                if kill_deadline is not None and now >= kill_deadline:
                    finalize_stopped()
                    return
                continue
            if elapsed >= kill_after:
                delivered = bool(signal_session(rec, signal.SIGKILL))
                if not delivered:
                    # signal_session refused (no identity proof, EPERM) or the
                    # process went in this very window. Only the second is a
                    # stop that landed. Filing the first as `stopped` made a
                    # LIVE process terminal for good: /stop then answered
                    # "already finished" and beast-chat could never stop it.
                    if not _still_running(session_id):
                        if sent_term:
                            finalize_stopped()
                        return
                    report(outcome="undelivered", signal="SIGKILL",
                           delivered=False, pgid=rec.get("pgid"),
                           state="running")
                    return
                report(outcome="signal", signal="SIGKILL", delivered=True,
                       pgid=rec.get("pgid"))
                sent_kill = True
                kill_deadline = now + max(poll * 4, 0.5)
                continue
            if elapsed >= term_at and not sent_term:
                # The RETURN VALUE, not True: a session that died on its own
                # in this window was not stopped by us and must not say so.
                sent_term = bool(signal_session(rec, signal.SIGTERM))
                if sent_term:          # failures retry each second: not rows
                    report(outcome="signal", signal="SIGTERM", delivered=True,
                           pgid=rec.get("pgid"))
                if not sent_term:
                    term_at = elapsed + max(poll, 1.0)      # try again shortly

    t = threading.Thread(target=run, name=f"chat-stop-{session_id}",
                         daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------------------
# PWA shell: manifest, PNG icons, service worker (feature F-C3)
# ---------------------------------------------------------------------------
# The manifest used to be a data: URL — which several platforms ignore for
# install — and the only icon was an SVG, which iOS does not honour for
# apple-touch-icon, so "Add to Home Screen" on an iPhone produced a
# screenshot tile (review chat-browser-13). The PNGs are rasterised here from
# the same geometry as /icon.svg with nothing but zlib + struct: no Pillow, no
# checked-in binaries, and nothing to fetch on an offline rig.
#
# /icon.svg is the brand glyph (agents/brand/favicon.svg, the openbeast.ai
# favicon): a near-black tile, an outlined box, a `>_` prompt. It is rectangles
# and straight strokes, so the rasteriser below stays a point test.

_ICON_BG = (0x05, 0x08, 0x06)
_ICON_FG = (0x72, 0xff, 0x8d)          # the box: phosphor
_ICON_BRIGHT = (0xb7, 0xff, 0xc4)      # the prompt: phosphor-bright
_ICON_SIZES = (180, 192, 512)
_ICON_CACHE: dict[int, bytes] = {}
_ICON_LOCK = threading.Lock()
# A home-screen icon is masked to a circle or a squircle, and only the middle
# 80% is safe. The glyph's box reaches past that, so the PNGs draw it at 86%
# on a tile that fills the square. (The SVG keeps the favicon's own framing.)
_ICON_PNG_SCALE = 0.86


def _stroke(ax: float, ay: float, bx: float, by: float) -> tuple:
    """A straight stroke from a to b as (ax, ay, unit x, unit y, length)."""
    length = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
    return ax, ay, (bx - ax) / length, (by - ay) / length, length


# The prompt, stroke 4 with square caps (each stroke runs 2 past both ends):
# a chevron (22,24)-(30,32)-(22,40), whose caps meet as the mitre of its right
# angle, and a cursor (34,40)-(43,40).
_ICON_PROMPT = (_stroke(22, 24, 30, 32), _stroke(30, 32, 22, 40), _stroke(34, 40, 43, 40))


def _icon_colour(x: float, y: float) -> tuple:
    """The /icon.svg drawing, evaluated at one point of its 64x64 viewBox."""
    if 19 < x < 46 and 21 < y < 43:                 # the prompt's bounding box
        for ax, ay, ux, uy, length in _ICON_PROMPT:
            along = (x - ax) * ux + (y - ay) * uy
            if -2.0 <= along <= length + 2.0 and abs((x - ax) * uy - (y - ay) * ux) <= 2.0:
                return _ICON_BRIGHT
    # the box: the outline of (14,13)-(50,51), stroke 3
    if (12.5 <= x <= 51.5 and 11.5 <= y <= 52.5
            and not (15.5 < x < 48.5 and 14.5 < y < 49.5)):
        return _ICON_FG
    return _ICON_BG


def render_icon_png(size: int) -> bytes:
    """A size x size RGB PNG of the console icon (2x2 supersampled)."""
    import struct
    import zlib
    rows = bytearray()
    scale = 64.0 / size
    offs = ((0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75))
    for py in range(size):
        rows.append(0)                           # filter: None
        for px in range(size):
            r = g = b = 0
            for ox, oy in offs:
                c = _icon_colour(32 + ((px + ox) * scale - 32) / _ICON_PNG_SCALE,
                                 32 + ((py + oy) * scale - 32) / _ICON_PNG_SCALE)
                r += c[0]
                g += c[1]
                b += c[2]
            rows += bytes((r // 4, g // 4, b // 4))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9))
            + chunk(b"IEND", b""))


def icon_png(size: int) -> bytes:
    with _ICON_LOCK:
        if size not in _ICON_CACHE:
            _ICON_CACHE[size] = render_icon_png(size)
        return _ICON_CACHE[size]


MANIFEST = {
    "name": "OpenBeast beast-chat",
    "short_name": "beast-chat",
    "start_url": "/#/",
    "scope": "/",
    "display": "standalone",
    "background_color": brand.THEME_COLOR,
    "theme_color": brand.THEME_COLOR,
    "icons": [
        {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png",
         "purpose": "any"},
        {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png",
         "purpose": "any maskable"},
        {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml",
         "purpose": "any"},
    ],
}

#: What the service worker may keep: markup and icons, identical for every
#: viewer. NEVER /api/*: a session list or a transcript at rest in a phone's
#: cache outlives the read grant that fetched it.
SHELL_PATHS = ("/", "/manifest.webmanifest", "/icon.svg", "/icon-180.png",
               "/icon-192.png", "/icon-512.png",
               "/fonts/geist.woff2", "/fonts/geist-mono.woff2")

SERVICE_WORKER_JS = """'use strict';
// beast-chat service worker. Caches the SHELL only (markup + icons) so the
// console opens on a flaky link; everything under /api/ — the session list,
// transcripts, the event stream — is network-only and never stored.
const CACHE = 'beast-chat-shell-v1';
const SHELL = %s;
self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL))
    .then(() => self.skipWaiting()));
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(
    keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/')) return;          // network only
  const accept = req.headers.get('accept') || '';
  if (accept.indexOf('text/event-stream') >= 0) return;  // never a stream
  const key = req.mode === 'navigate' ? '/' : url.pathname;
  if (SHELL.indexOf(key) < 0) return;
  // Network first, so a new console lands the moment the rig answers; the
  // cached copy only when the network does not.
  e.respondWith(fetch(req).then((res) => {
    if (res.ok) {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(key, copy));
    }
    return res;
  }).catch(() => caches.match(key)));
});
""" % json.dumps(list(SHELL_PATHS))


# ---------------------------------------------------------------------------
# Rig status strip (feature F-C7)
# ---------------------------------------------------------------------------

def gpu_lease_status(path: str) -> dict:
    """What `scripts/gpu-lease.sh status` says, without running it.

    The lease file is `key=value` lines (pid, start, label, since); it is
    HELD only while that pid is still the process with that start time —
    the same pid+start identity rule as the ledger.
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            raw = fh.read(4096)
    except OSError:
        return {"state": "free"}
    info = {}
    for line in raw.splitlines():
        k, sep, v = line.partition("=")
        if sep and k.strip() in ("pid", "start", "label", "since"):
            info[k.strip()] = v.strip()
    pid = _int_or_zero(info.get("pid"))
    want = info.get("start") or ""
    live = False
    if pid > 1 and want:
        try:
            with open(f"/proc/{pid}/stat", "rb") as fh:
                fields = fh.read().decode("utf-8", "replace").rpartition(")")[2].split()
            live = len(fields) > 19 and fields[19] == want
        except OSError:
            live = False
    out = {"state": "held" if live else "stale",
           "label": (info.get("label") or "")[:120],
           "since": (info.get("since") or "")[:40]}
    if live:
        out["pid"] = pid
    return out


def inference_base_url() -> str:
    """The llama-server this rig serves (conf.sh's INFERENCE_URL), no /v1."""
    for name in ("OPENBEAST_INFERENCE_URL", "INFERENCE_URL"):
        v = (os.environ.get(name) or "").strip().rstrip("/")
        if v.startswith(("http://", "https://")):
            return v[:-3] if v.endswith("/v1") else v
    return "http://127.0.0.1:8080"


def probe_http(url: str, timeout: float = 1.5) -> bool:
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(
                urllib.request.Request(url, method="GET"), timeout=timeout) as r:
            return 200 <= r.status < 300
    except (urllib.error.URLError, OSError, ValueError):
        return False


# ---------------------------------------------------------------------------
# Push notifications (feature F-C4)
# ---------------------------------------------------------------------------

NOTIFY_STATES_DEFAULT = ("failed", "lost", "done")
_NOTIFY_TAGS = {"done": "white_check_mark", "failed": "x", "lost": "warning",
                "stopped": "stop_button"}


def _iso_epoch(value) -> float | None:
    try:
        when = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    try:
        return when.timestamp()
    except (OverflowError, OSError, ValueError):
        return None


# How long an undelivered end-of-session alert keeps being retried.
NOTIFY_RETRY_MAX_AGE = 24 * 3600.0
# How long a reconciled `lost` must stay lost before it alerts — longer than
# an operator stop's SIGKILL-to-`stopped` window (about 1.5 s for job.sh).
NOTIFY_LOST_SETTLE_S = 10.0


class Notifier:
    """Tells the operator's phone when a session ENDS — opt-in, off by default.

    Every `period` seconds it diffs the ledger against a persisted snapshot
    (.run/notify-state.json, 0600) and fires on running -> one of `on`. The
    snapshot is what makes a job that ended while this server was down still
    notify on the next start: its last known state was `running`. A session
    that started AND ended entirely while we were down notifies too, if it
    started after the snapshot was last written.

    PAYLOAD RULE: title + state + a deep link. Never transcript text — a
    notification crosses a relay and sits on a lock screen. The session title
    is clipped; the token (CHAT_NOTIFY_TOKEN_FILE) is read at send time and
    never logged or put on argv.
    """

    def __init__(self, url: str, *, on=NOTIFY_STATES_DEFAULT,
                 token_file: str = "", state_path: str,
                 public_url: str = "", min_interval: float = 60.0,
                 burst: int = 10, poster=None, port: int | None = None):
        self.url = url
        on = list(on)
        self.on = tuple(s for s in on if s in TERMINAL_STATES)
        # A typo (CHAT_NOTIFY_ON=error) used to vanish silently, and with
        # every word gone no alert ever fired while health said notify:true.
        dropped = [s for s in on if s not in TERMINAL_STATES]
        if dropped or not self.on:
            print("[beast-chat] CHAT_NOTIFY_ON: "
                  + (f"ignoring {', '.join(map(repr, dropped))} " if dropped else "")
                  + f"(valid: {', '.join(sorted(TERMINAL_STATES))})"
                  + ("" if self.on else " — NO session state will notify"),
                  file=sys.stderr)
        self.token_file = token_file
        self.state_path = state_path
        self._public_url = public_url.rstrip("/")
        self.port = port
        self.min_interval = min_interval
        self.burst = max(1, burst)
        self.poster = poster or self._post
        # The Continue action button on a finished agent's push. Off unless
        # create_app turns it on with BEAST_DEN=true (Continue's route is
        # mounted only then), so a push with the den off is as before.
        self.continue_action = False
        self._last_sent: dict[str, float] = {}
        # -inf, not 0: time.monotonic() counts from boot on Linux, so a 0
        # here kept the first failure silent for the machine's first 300 s.
        self._last_err = float("-inf")
        # The snapshot this process last wrote, kept ONLY while the file
        # could not be written. Diffing against the stale (or missing) file
        # instead re-sent every finished session each min_interval forever,
        # or never fired at all (first_run on every tick).
        self._mem_doc: dict | None = None
        self._last_save_err = float("-inf")
        self.lock = threading.Lock()

    @classmethod
    def from_env(cls, run_dir: str, port: int):
        url = (os.environ.get("OPENBEAST_CHAT_NOTIFY_URL") or "").strip()
        if not url:
            return None
        if not url.startswith(("http://", "https://")):
            print("[beast-chat] CHAT_NOTIFY_URL is not an http(s) URL — "
                  "notifications are OFF", file=sys.stderr)
            return None
        raw_on = os.environ.get("OPENBEAST_CHAT_NOTIFY_ON")
        on = ([s.strip().lower() for s in raw_on.split(",") if s.strip()]
              if raw_on else list(NOTIFY_STATES_DEFAULT))
        return cls(url, on=on,
                   token_file=(os.environ.get("OPENBEAST_CHAT_NOTIFY_TOKEN_FILE")
                               or "").strip(),
                   state_path=os.path.join(run_dir, "notify-state.json"),
                   port=port)

    @property
    def public_url(self) -> str:
        """The deep-link base, resolved per use (chat_public_url caches it).

        Frozen at app creation it stayed http://localhost:<port> on the
        documented path, where `setup-tailscale.sh --publish-chat` runs after
        `./start.sh -d`, and every alert's link was dead on the phone until
        the next restart. An explicit `public_url` (tests) is used as given.
        """
        if self._public_url or self.port is None:
            return self._public_url
        return chat_public_url(self.port).rstrip("/")

    # -- state -------------------------------------------------------------
    def _load(self) -> dict | None:
        try:
            with open(self.state_path) as f:
                doc = json.load(f)
        except (OSError, ValueError):
            return None
        return doc if isinstance(doc, dict) else None

    def _save(self, doc: dict) -> bool:
        """Persist the snapshot; False (and one stderr line per 5 min) when
        it cannot be written — a full disk, a root-owned file."""
        tmp = self.state_path + ".tmp"
        try:
            os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(doc, f)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.state_path)
            return True
        except OSError as e:
            now = time.monotonic()
            if now - self._last_save_err > 300:
                self._last_save_err = now
                print(f"[beast-chat] cannot write {self.state_path} "
                      f"({type(e).__name__}: {e.strerror or e}) — notification "
                      f"state is kept in memory until it can", file=sys.stderr)
            return False

    # -- sending -----------------------------------------------------------
    def _token(self) -> str:
        if not self.token_file:
            return ""
        try:
            with open(os.path.expanduser(self.token_file)) as f:
                return f.read().strip()
        except OSError:
            return ""

    def _post(self, body: str, headers: dict) -> bool:
        import urllib.request
        req = urllib.request.Request(self.url, data=body.encode("utf-8"),
                                     method="POST", headers=headers)
        try:
            # Never follows a redirect (review C02-7): urllib re-sends a
            # 301/302/303 as a GET with the Authorization header (the ntfy
            # token) to wherever Location points, plain http included. A 3xx
            # is an HTTPError here, so the push fails: NTFY_URL must be the
            # final URL.
            with noredirect.urlopen(req, 8) as r:
                return 200 <= r.status < 300
        except Exception as e:
            now = time.monotonic()
            if now - self._last_err > 300:       # loud once, not every tick
                self._last_err = now
                host = self.url.split("//", 1)[-1].split("/", 1)[0]
                print(f"[beast-chat] notification to {host} failed "
                      f"({type(e).__name__})", file=sys.stderr)
            return False

    def send(self, *, title: str, body: str, click: str = "",
             tags: str = "", priority: str = "default",
             actions: str = "") -> bool:
        headers = {"Title": _ascii(title)[:120],
                   "Content-Type": "text/plain; charset=utf-8"}
        if click:
            headers["Click"] = _ascii(click)
        if actions:
            # ntfy action buttons ("view, <label>, <url>"): a URL and a
            # label, nothing from a transcript.
            headers["Actions"] = _ascii(actions)
        if tags:
            headers["Tags"] = _ascii(tags)
        if priority != "default":
            headers["Priority"] = priority
        token = self._token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return bool(self.poster(body, headers))

    def link(self, session_id: str = "") -> str:
        """The deep link to one session, or (no id) to the console."""
        base = self.public_url
        if not base:
            return ""
        return f"{base}/#/s/{session_id}" if session_id else f"{base}/#/"

    def notify_session(self, rec: dict) -> bool:
        sid = str(rec.get("id") or "")
        state = str(rec.get("state") or "")
        kind = str(rec.get("kind") or "agent")
        title = " ".join(str(rec.get("title") or "").split())
        # The notify URL is often public ntfy.sh (anyone with the topic reads
        # it) and the text lands on a lock screen. A job's default title IS
        # its shell command (console/API: cmd[:80]; job.sh: the first word)
        # and an agent's is its task prompt, so an inline HF_TOKEN=… or
        # Authorization header went out verbatim. A job whose title is just
        # a piece of its command sends no title at all — kind, state and
        # a short id say which one — and every title is scrubbed regardless.
        meta = rec.get("meta") if isinstance(rec.get("meta"), dict) else {}
        raw_cmd = meta.get("command") or ""
        if isinstance(raw_cmd, list):      # job.sh records the argv
            raw_cmd = " ".join(str(c) for c in raw_cmd)
        command = " ".join(str(raw_cmd).split())
        if kind != "agent" and title and command and title in command:
            title = ""
        title = scrub_secrets(title) or f"{kind} {sid[-8:]}"
        if len(title) > 80:
            title = title[:79] + "…"
        link = self.link(sid)
        # A finished AGENT can be continued (POST …/continue): the button
        # opens the console on that session with the Continue sheet up.
        actions = (f"view, Continue, {link}/continue"
                   if (self.continue_action and link and kind == "agent"
                       and state == "done") else "")
        return self.send(
            title=f"beast-chat: {kind} {state}",
            body=f"{title} — {state}",
            click=link,
            tags=_NOTIFY_TAGS.get(state, ""),
            priority="high" if state in ("failed", "lost") else "default",
            actions=actions)

    # -- the diff ----------------------------------------------------------
    def tick(self, now: float | None = None) -> list[str]:
        """One pass. Returns the session ids it notified about."""
        with self.lock:
            now = time.time() if now is None else now
            doc = self._mem_doc if self._mem_doc is not None else self._load()
            first_run = doc is None
            known = (doc or {}).get("sessions") or {}
            if not isinstance(known, dict):
                known = {}
            last_tick = _iso_epoch((doc or {}).get("last_tick")) or 0.0
            try:
                rows = sessions.list_sessions(limit=5000)
            except Exception:
                return []
            due = []
            current = {}
            for rec in rows:
                sid = str(rec.get("id") or "")
                if not sid:
                    continue
                cur = rec.get("state")
                current[sid] = cur
                prev = known.get(sid)
                if cur not in self.on:
                    continue
                if prev == "running":
                    due.append(rec)
                elif (prev is None and not first_run
                      and (_iso_epoch(rec.get("started_at")) or 0) >= last_tick):
                    due.append(rec)      # started and ended while we were away
            fired = []
            attempts = 0
            overflow = 0
            mono = time.monotonic()
            for rec in due:
                sid = rec["id"]
                # `lost` is the reconciler's INFERENCE, and an operator stop
                # that had to SIGKILL passes through it for a second or so
                # before the stopper writes `stopped` (job.sh stop sleeps 1 s
                # then forks python to finalize). A tick in that window sent
                # a high-priority "lost" push for a deliberate stop, and the
                # correction never alerted. Let a fresh `lost` settle first:
                # keep it pending; if it is still lost after the settle time
                # it is a real loss and alerts then.
                if (rec.get("state") == "lost"
                        and now - (_iso_epoch(rec.get("updated_at")) or 0)
                        < NOTIFY_LOST_SETTLE_S):
                    current[sid] = "running"
                    continue
                # A reconciled `lost` has no ended_at (only finalize writes
                # one); its updated_at is when the loss was recorded. Falling
                # straight back to `now` made the max-age below never expire.
                ended = (_iso_epoch(rec.get("ended_at"))
                         or _iso_epoch(rec.get("updated_at")) or now)
                # A send that fails (ntfy restarting, relay down) or is held
                # back by min_interval must be tried again next tick — so the
                # snapshot keeps it `running` until it is delivered. Give up
                # after NOTIFY_RETRY_MAX_AGE so a dead endpoint cannot keep
                # a stale alert pending forever.
                retry = now - ended < NOTIFY_RETRY_MAX_AGE
                if mono - self._last_sent.get(sid, -1e9) < self.min_interval:
                    if retry:
                        current[sid] = "running"
                    continue
                # ATTEMPTS, not successes: counting only delivered sends let a
                # failing endpoint take one POST per due session per tick.
                if attempts >= self.burst:
                    overflow += 1
                    continue
                attempts += 1
                self._last_sent[sid] = mono
                if self.notify_session(rec):
                    fired.append(sid)
                elif retry:
                    current[sid] = "running"
            if overflow:
                self.send(title="beast-chat: more sessions ended",
                          body=f"{overflow} more session(s) ended — open the "
                               f"console for the list",
                          click=self.link())
            snap = {"version": 1,
                    "last_tick": datetime.fromtimestamp(now).isoformat(),
                    "sessions": current}
            self._mem_doc = None if self._save(snap) else snap
            return fired

    def run_forever(self, period: float, stop: threading.Event) -> None:
        while not stop.wait(period):
            with contextlib.suppress(Exception):
                self.tick()


def _ascii(value: str) -> str:
    """HTTP header values must be latin-1; keep them plain ASCII."""
    return str(value).encode("ascii", "replace").decode("ascii")


_PUBLIC_URL_CACHE = {"at": 0.0, "value": ""}


def chat_public_url(port: int) -> str:
    """Where a phone opens the console — for notification deep links.

    OPENBEAST_CHAT_PUBLIC_URL wins. Otherwise ask `tailscale serve` what it
    publishes on :8445 (--publish-chat); failing that, loopback — honest, if
    only useful on the rig itself.
    """
    v = (os.environ.get("OPENBEAST_CHAT_PUBLIC_URL") or "").strip().rstrip("/")
    if v.startswith(("http://", "https://")):
        return v
    now = time.monotonic()
    cached = _PUBLIC_URL_CACHE["value"]
    # The loopback fallback is the "not published yet" answer: asked again
    # after 30 s, not 300, so a --publish-chat that follows the start shows
    # up in the next alert's link.
    ttl = 30 if cached.startswith("http://localhost:") else 300
    if cached and now - _PUBLIC_URL_CACHE["at"] < ttl:
        return cached
    import re
    import shutil
    value = f"http://localhost:{port}"
    exe = shutil.which("tailscale")
    if exe:
        try:
            out = subprocess.run([exe, "serve", "status"], capture_output=True,
                                 text=True, timeout=3).stdout
            m = re.search(r"^https://([A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?)"
                          r":8445(?=\s|$)", out or "", re.M)
            if m:
                value = f"https://{m.group(1).lower()}:8445"
        except (OSError, subprocess.SubprocessError):
            pass
    _PUBLIC_URL_CACHE.update(at=now, value=value)
    return value


# ---------------------------------------------------------------------------
# Transcript export as a beast-artifact (feature F-C6)
# ---------------------------------------------------------------------------

#: Most transcript bytes an export reads — from the END, so a huge campaign
#: log exports its conclusion rather than its preamble.
EXPORT_MAX_BYTES = 8 * 1024 * 1024
_EXPORT_TEXT_MAX = 20000

# Every pattern below is LINEAR in its input (review B-chat-1). The old ones
# opened with an unbounded `[A-Z0-9_-]*` at every word boundary, so one long
# base64url blob or run of dashes cost O(n^2) — tens of seconds holding the
# GIL, the event loop and every SSE stream with it, long enough for the
# healthcheck to restart the server mid-export. A NAME may now only START
# where a name-run starts (the lookbehind), so each run is scanned once, and
# whether it is secret-shaped is decided on the matched name afterwards.
_NAME_SEP_RE = _re.compile(
    r"([\"']?)(?<![A-Za-z0-9_-])([A-Za-z0-9_-]+)\1(\s*[=:]\s*)")
_FLAG_SEP_RE = _re.compile(r"(?<![A-Za-z0-9-])(--[A-Za-z0-9-]+)(=|\s+)")
_SECRET_NAME_RE = _re.compile(
    r"(?i)API[_-]?KEY|SECRET|PASSWORD|PASSWD|TOKEN|DEVICE[_-]KEY"
    r"|OPENBEAST[_-]LOCAL")
_SECRET_FLAG_RE = _re.compile(r"(?i)api-?key|token|password|passwd|secret")
# A token COUNT is not a credential: max_tokens: 4096, "tokens_total": 123
# and --max-tokens 512 kept losing their numbers in exports and titles, the
# very figures a bench job's transcript is exported for. Only an all-digit
# value under a count-shaped name is exempt: a numeric password or PIN
# (password=123456, PIN_TOKEN=9911) is still redacted.
_COUNT_NAME_RE = _re.compile(
    r"(?i)tokens|max[_-]?token|num[_-]?token|token[_-]?(?:count|limit|budget)")
_ASSIGN_VALUE_RE = _re.compile(r"\"[^\"]*\"|'[^']*'|[^\s\"',;}]+")
_FLAG_VALUE_RE = _re.compile(r"\"[^\"]*\"|'[^']*'|[^\s\"']+")
# user:password@ in any URL (remotes, postgres://, redis://, proxies).
_URL_CRED_RE = _re.compile(
    r"(?<![A-Za-z0-9+.-])([A-Za-z][A-Za-z0-9+.-]{0,20}://[^\s/@:]{1,256}:)"
    r"[^\s/@]{1,256}@")
# curl -u user:password / --user user:password
_CURL_USER_RE = _re.compile(
    r"(?<!\S)(-u|--user)(\s+|=)([^\s:]{1,256}):[^\s]{1,256}")
_PEM_RE = _re.compile(
    r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY-----"
    r"(?:(?!-----END)[\s\S]){0,20000}"
    r"(?:-----END [A-Z0-9 ]{0,40}PRIVATE KEY-----)?")
# Well-known credential prefixes, wherever they stand on their own.
_PREFIXED_TOKEN_RE = _re.compile(
    r"(?<![A-Za-z0-9_-])(?:gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|hf_[A-Za-z0-9]{16,}|sk-[A-Za-z0-9_-]{16,}|xox[abprs]-[A-Za-z0-9-]{10,}"
    r"|glpat-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16})(?![A-Za-z0-9_-])")

#: Files in .run/ whose CONTENT is a rig credential (the locality tokens,
#: the raw-origin key) — their values are redacted wherever they appear.
_RUN_SECRET_SUFFIXES = (".token", ".key")
_LITERALS_CACHE = {"at": -1e9, "value": ()}


def _redact_named(text: str, sep_re, name_ok, value_re, name_group: int) -> str:
    """Replace the VALUE after every `name<sep>` whose name is secret-shaped.
    One left-to-right pass: a value that was redacted is never rescanned."""
    out, cursor = [], 0
    for m in sep_re.finditer(text):
        if m.start() < cursor:
            continue
        if not name_ok.search(m.group(name_group)):
            continue
        v = value_re.match(text, m.end())
        if not v:
            continue
        if (v.group(0).strip("\"'").isdigit()
                and _COUNT_NAME_RE.search(m.group(name_group))):
            continue
        out.append(text[cursor:m.end()])
        out.append("[redacted]")
        cursor = v.end()
    if not out:
        return text
    out.append(text[cursor:])
    return "".join(out)


def _rig_literals() -> tuple:
    """(label, value) for rig secrets that have no secret-shaped NAME in the
    text: the notify topic URL/token (CHAT_NOTIFY_* is not KEY/TOKEN-named)
    and the .run/ locality tokens and raw-origin key. Cached for 30 s."""
    now = time.monotonic()
    if now - _LITERALS_CACHE["at"] < 30:
        return _LITERALS_CACHE["value"]
    found = []
    for name, value in os.environ.items():
        if not (is_notify_env_name(name) and value and value.strip()):
            continue
        value = value.strip()
        up = name.upper()
        # Only the URL and the token are secrets. CHAT_NOTIFY_ON / _PERIOD_S
        # hold ordinary words and numbers ("failed", "5") — redacting them
        # by value would blank every such word in exports and alerts.
        if not (up.endswith("NOTIFY_URL") or "NOTIFY_TOKEN" in up):
            continue
        if up.endswith("NOTIFY_TOKEN_FILE"):
            try:
                with open(os.path.expanduser(value)) as f:
                    found.append(("notify-token", f.read(4096).strip()))
            except OSError:
                pass
            continue
        found.append((name, value))
        if up.endswith("NOTIFY_URL") and "//" in value:
            path = value.split("//", 1)[1].split("?", 1)[0].rstrip("/")
            if "/" in path:
                found.append(("notify-topic", path.rsplit("/", 1)[-1]))
    runs = []
    for var in ("OPENBEAST_CHAT_RUN_DIR", "OPENBEAST_RUN_DIR"):
        run = (os.environ.get(var) or "").strip() or RUN_DIR
        if run not in runs:
            runs.append(run)
    entries = []
    for run in runs:
        try:
            entries += [os.path.join(run, e) for e in sorted(os.listdir(run))]
        except OSError:
            pass
    for path in entries:
        entry = os.path.basename(path)
        if not entry.endswith(_RUN_SECRET_SUFFIXES):
            continue
        try:
            if not os.path.isfile(path) or os.path.getsize(path) > 4096:
                continue
            with open(path, encoding="utf-8", errors="replace") as f:
                found.append((entry, f.read().strip()))
        except OSError:
            pass
    # Longest first, so a URL is redacted whole before its topic is.
    value = tuple(sorted(((label, v) for label, v in found if len(v) >= 6),
                         key=lambda lv: -len(lv[1])))
    _LITERALS_CACHE.update(at=now, value=value)
    return value


def scrub_secrets(text: str) -> str:
    """Redact what the bash tool would never have shown the model.

    Passes: (1) the VALUE of every secret-named variable in this server's
    environment, wherever it appears — the names come from the bash tool's
    own list (is_secret_env_name mirrors tools._scrubbed_env) — plus the
    rig's own unnamed secrets (notify topic, .run/ tokens and key); (2) any
    NAME=value / NAME: value whose name is secret-shaped, whatever process
    printed it (quoted JSON keys and hyphenated headers too); (3)
    --api-key/--token/--password flags and Authorization credentials;
    (4) URL user:password@, curl -u, PEM private keys and well-known token
    prefixes (ghp_, github_pat_, hf_, sk-, xox?-, glpat-, AKIA).
    Every pattern is linear in the input — see _NAME_SEP_RE.
    """
    if not text:
        return text
    for name, value in os.environ.items():
        if is_secret_env_name(name) and value and len(value) >= 6:
            text = text.replace(value, f"[redacted:{name}]")
    for label, value in _rig_literals():
        if value in text:
            text = text.replace(value, f"[redacted:{label}]")
    text = _PEM_RE.sub("[redacted private key]", text)
    # The NAME may be quoted (a JSON config a tool printed) and may use
    # hyphens (an HTTP header) — including this stack's own two
    # credentials, X-OpenBeast-Device-Key and X-OpenBeast-Local.
    text = _redact_named(text, _NAME_SEP_RE, _SECRET_NAME_RE,
                         _ASSIGN_VALUE_RE, 2)
    # --api-key VALUE / --token=VALUE / --password VALUE on a command line.
    text = _redact_named(text, _FLAG_SEP_RE, _SECRET_FLAG_RE,
                         _FLAG_VALUE_RE, 1)
    text = _URL_CRED_RE.sub(r"\1[redacted]@", text)
    text = _CURL_USER_RE.sub(r"\1\2\3:[redacted]", text)
    text = _PREFIXED_TOKEN_RE.sub("[redacted]", text)
    # Authorization: <any scheme> <credential> — token, Basic, Bearer…
    text = _re.sub(r"(?i)\b(authorization\s*:\s*[A-Za-z][A-Za-z0-9_-]*)\s+"
                   r"[^\s\"',;]{4,}", r"\1 [redacted]", text)
    text = _re.sub(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}", r"\1 [redacted]",
                   text)
    return text


def reader_view(rec: dict) -> dict:
    """A session record as a READ-tier caller may see it.

    A job's title defaults to its shell command and meta.command is that
    command verbatim, so an inline `HF_TOKEN=… ./quantize.sh` reached every
    reader (any identified login in open mode). The command still runs as
    written and the 0600 audit log keeps it whole; reads get it scrubbed.
    """
    if not isinstance(rec, dict):
        return rec
    out = dict(rec)
    if isinstance(out.get("title"), str):
        out["title"] = scrub_secrets(out["title"])
    meta = out.get("meta")
    if isinstance(meta, dict) and "command" in meta:
        meta = dict(meta)
        cmd = meta["command"]
        if isinstance(cmd, str):
            meta["command"] = scrub_secrets(cmd)
        elif isinstance(cmd, list):
            meta["command"] = [scrub_secrets(str(c)) for c in cmd]
        out["meta"] = meta
    return out


def _read_tail(path: str, limit: int) -> tuple[str, bool]:
    try:
        with _open_transcript(path) as f:
            size = os.fstat(f.fileno()).st_size
            if size > limit:
                f.seek(size - limit)
                data = f.read(limit)
                nl = data.find(b"\n")
                data = data[nl + 1:] if nl >= 0 else data
                return data.decode("utf-8", "replace"), True
            # Capped even here: the file may have grown since the fstat.
            return f.read(limit).decode("utf-8", "replace"), False
    except OSError:
        return "", False


def render_transcript_html(record: dict, *, exported_at: str = "") -> str:
    """A static, fully escaped page of one session. No script, no external
    anything: every byte of transcript text goes through scrub_secrets and
    then html.escape, and the page is published PRIVATE."""
    import html as _html

    def e(value, limit=_EXPORT_TEXT_MAX) -> str:
        text = scrub_secrets(str(value if value is not None else ""))
        if len(text) > limit:
            text = text[:limit] + f"\n… [{len(text) - limit} more characters]"
        return _html.escape(text, quote=True)

    sid = str(record.get("id") or "")
    kind = record.get("kind") or "agent"
    state = record.get("state") or "?"
    title = str(record.get("title") or sid)
    meta = record.get("meta") if isinstance(record.get("meta"), dict) else {}
    raw, clipped = _read_tail(record.get("transcript") or "", EXPORT_MAX_BYTES)
    parts = []
    if clipped:
        parts.append('<p class="note">Only the last '
                     f'{EXPORT_MAX_BYTES // (1024 * 1024)} MB of the transcript '
                     'is included.</p>')
    if kind != "agent":
        parts.append(f"<pre class=\"log\">{e(raw, EXPORT_MAX_BYTES)}</pre>")
    else:
        for line in raw.splitlines():
            if not line.strip():
                continue
            try:
                ev = json.loads(line)
                if not isinstance(ev, dict):
                    raise ValueError
            except ValueError:
                parts.append(f'<pre class="raw">{e(line, 2000)}</pre>')
                continue
            t = str(ev.get("type") or "")
            if t in ("start", "spawn"):
                parts.append(f'<div class="ev task"><h3>Task</h3>'
                             f'<div class="body">{e(ev.get("task"))}</div></div>')
            elif t == "iteration":
                parts.append(f'<div class="div">iteration {e(ev.get("number"), 20)}</div>')
            elif t == "assistant":
                parts.append(f'<div class="ev asst"><h3>Assistant</h3>'
                             f'<div class="body">{e(ev.get("content"))}</div></div>')
            elif t == "tool_call":
                try:
                    args = json.dumps(ev.get("args"), ensure_ascii=False, indent=1)
                except (TypeError, ValueError):
                    args = str(ev.get("args"))
                res = ev.get("result")
                more = (' <span class="trunc">result truncated</span>'
                        if isinstance(res, str) and len(res) >= TOOL_RESULT_LIMIT
                        else "")
                parts.append(
                    f'<details class="ev tool"><summary><b>{e(ev.get("name"), 200)}'
                    f'</b>{more}</summary><pre class="args">{e(args, 2000)}</pre>'
                    f'<pre class="res">{e(res, TOOL_RESULT_LIMIT)}</pre></details>')
            elif t == "steer":
                who = ev.get("from") or "operator"
                if ev.get("op") == "say":
                    parts.append(f'<div class="ev steer"><h3>{e(who, 200)} → agent'
                                 f'</h3><div class="body">{e(ev.get("text"))}</div></div>')
                else:
                    parts.append(f'<div class="div">{e(ev.get("op"), 40)} requested '
                                 f'by {e(who, 200)}</div>')
            elif t in ("done", "max_iterations"):
                parts.append(f'<div class="ev done"><h3>'
                             f'{"Complete" if t == "done" else "Max iterations"}'
                             f'</h3><div class="body">{e(ev.get("summary"))}</div></div>')
            elif t in ("error", "context_overflow_unrecoverable"):
                msg = ev.get("error") or ev.get("reason") or ev.get("message")
                parts.append(f'<div class="ev err"><h3>{e(t, 60)}</h3>'
                             f'<div class="body">{e(msg)}</div></div>')
            elif t == "compaction":
                parts.append('<div class="div">context compacted</div>')
            else:
                try:
                    blob = json.dumps(ev, ensure_ascii=False)
                except (TypeError, ValueError):
                    blob = str(ev)
                parts.append(f'<pre class="raw">{e(blob, 2000)}</pre>')
    head = (
        '<header class="top"><span class="brand"><span class="brand-mark" '
        'aria-hidden="true">OB</span><span class="brand-name">OPENBEAST</span>'
        '<span class="brand-sub">beast-chat</span></span></header>'
        '<div class="section-head"><p class="eyebrow">Transcript</p>'
        f"<h1>{e(title, 300)}</h1></div>"
        f'<p class="meta">{e(kind, 20)} · {e(state, 20)} · session '
        f'<code>{e(sid, 100)}</code> · started {e(record.get("started_at"), 40)}'
        + (f" · model {e(record.get('model'), 120)}" if record.get("model") else "")
        + "</p>"
        + (f'<p class="meta">command: <code>{e(meta.get("command"), 500)}</code></p>'
           if meta.get("command") else "")
        + (f'<p class="meta">summary: {e(record.get("summary"), 2000)}</p>'
           if record.get("summary") else "")
        + f'<p class="meta">exported {e(exported_at, 40)} from beast-chat; '
          f'secret-shaped values are redacted.</p>')
    # The brand kit (agents/brand/, docs/BRAND.md) and then this page's few
    # rules on its tokens. No script and no file of its own: the page follows
    # the reader's system theme, and without the Geist files (the export is
    # served from beast-artifact's origin) the kit's fallback stacks apply.
    css = brand.style() + (
        "body{margin:0 auto;max-width:860px;padding:16px;background:var(--void);"
        "color:var(--text);font:15px/1.5 var(--sans)}"
        "header.top{padding:4px 0 18px}"
        ".section-head{margin-bottom:10px}"
        ".section-head h1{font-size:22px;overflow-wrap:anywhere}"
        "h3{font:600 11px/1.4 var(--mono);text-transform:uppercase;"
        "letter-spacing:.08em;color:var(--phosphor-dim);margin:0 0 4px}"
        ".meta{color:var(--muted);font-size:13px;margin:2px 0;overflow-wrap:anywhere}"
        ".ev{background:var(--panel);border:1px solid var(--line-soft);"
        "border-radius:var(--radius-sm);padding:10px 12px;margin:10px 0}"
        ".steer{border-color:var(--phosphor)}.err{border-color:var(--red)}"
        ".body{white-space:pre-wrap;overflow-wrap:anywhere}"
        "summary{cursor:pointer;font-family:var(--mono);font-size:13px;color:var(--aqua)}"
        "pre{background:var(--panel-2);border-radius:8px;padding:8px;overflow-x:auto;"
        "white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.5 var(--mono)}"
        ".div{color:var(--muted);font:600 11px/1.4 var(--mono);letter-spacing:.08em;"
        "text-transform:uppercase;text-align:center;margin:12px 0}"
        ".trunc{color:var(--amber);font-size:11px}"
        ".note{color:var(--amber)}code{font:12px var(--mono);color:var(--phosphor-dim)}")
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<meta name=\"openbeast-source-session\" content=\"{e(sid, 100)}\">"
            f"<title>Transcript — {e(title, 120)}</title><style>{css}</style>"
            f"</head><body>{head}{''.join(parts)}</body></html>")


def export_artifact_id(session_id: str, owner: str = "") -> str:
    """Stable per session: re-exporting adds a version at the same URL.

    `owner` names the per-principal fallback id publish_export uses when the
    session's shared id already belongs to a different principal (the rig vs
    a phone login) — beast-artifact refuses a republish into another
    owner's page, so that export gets a page of its own instead of a
    permanent 404."""
    key = f"openbeast:chat-export:{session_id}"
    if owner:
        key += f":owner:{owner}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


def artifact_endpoint() -> tuple[str, str]:
    """(base URL, locality-token path) for beast-artifact's loopback write
    path — the same dial and token rules as scripts/artifact.sh."""
    run = (os.environ.get("OPENBEAST_RUN_DIR") or "").strip() or RUN_DIR
    port = _int_or_zero(os.environ.get("OPENBEAST_ARTIFACT_PORT") or 3004) or 3004
    bind = (os.environ.get("OPENBEAST_BIND") or "").strip()
    if bind in ("", "0.0.0.0", "::", "[::]", "localhost"):
        dial = "127.0.0.1"
    elif ":" in bind and not bind.startswith("["):
        dial = f"[{bind}]"
    else:
        dial = bind
    return f"http://{dial}:{port}", os.path.join(run, "artifact-local.token")


class ExportError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.http = None       # the artifact server's own status, if it answered


def export_owner_login(principal: dict, allowed) -> str:
    """The login an export should be OWNED by, or "" for the rig default.

    beast-artifact files a locality-token publish under the login header it
    carries (no allowlist, or a listed login) and otherwise under the rig
    principal 'rig'. can_view on a private page is owner-or-admin, so
    publishing without the exporter's login handed the phone that pressed
    Export a link it then got 404 on. Only a VERIFIED tailnet login is
    forwarded: never 'local', never a 'device:<id>' placeholder, never a
    login this server's own operator list refuses, never anything that is
    not a plain header-safe token.
    """
    login = str(principal.get("login") or "").strip()
    if (not principal.get("verified") or principal.get("local")
            or not login or login == "local" or login.startswith("device:")):
        return ""
    if len(login) > 254 or any(ord(c) <= 32 or ord(c) >= 127 for c in login):
        return ""
    try:
        if not allowed(login):
            return ""
    except Exception:
        return ""
    return login


def publish_export(record: dict, owner_login: str = "") -> dict:
    """Render and publish one session PRIVATE; return the store's answer.

    `owner_login` (see export_owner_login) rides along as the login header
    so the page belongs to — and opens for — the operator who exported it.
    """
    import urllib.error
    import urllib.request
    if (os.environ.get("BEAST_ARTIFACT") or os.environ.get("OPENBEAST_BEAST_ARTIFACT")
            or "").strip().lower() != "true":
        raise ExportError(409, "beast-artifact is off — set BEAST_ARTIFACT=true "
                               "in openbeast.conf and restart the stack to "
                               "export transcripts")
    base, token_path = artifact_endpoint()
    try:
        with open(token_path) as f:
            token = f.read().strip()
    except OSError:
        token = ""
    if not token:
        raise ExportError(409, "beast-artifact is not running (no locality "
                               "token in .run/) — start it with ./start.sh")
    sid = str(record.get("id") or "")
    page = render_transcript_html(record, exported_at=_now_iso())
    body = {
        "html": page,
        # The <h1> is scrubbed by the renderer; the store's title (shown in
        # the gallery and the tab) must be too — a job's title is its command.
        "title": scrub_secrets(
            f"Transcript — {str(record.get('title') or sid)[:150]}"),
        "description": scrub_secrets(
            f"beast-chat {record.get('kind') or 'agent'} session "
            f"{sid} ({record.get('state')})"),
        "artifact_id": export_artifact_id(sid),
        "label": f"session {sid}"[:60],
        "visibility": "private",
        # Provenance for the artifact side; an older artifact_server ignores
        # unknown fields, and the page carries it in a <meta> tag regardless.
        "source_session": sid,
    }
    headers = {"Content-Type": "application/json", "X-OpenBeast-Local": token}
    if owner_login:
        headers["Tailscale-User-Login"] = owner_login

    def post(doc: dict) -> dict:
        req = urllib.request.Request(
            base + "/api/artifacts", data=json.dumps(doc).encode("utf-8"),
            method="POST", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read() or b"{}").get("detail")
            except Exception:
                detail = None
            err = ExportError(502, f"beast-artifact refused the export "
                                   f"(HTTP {e.code}"
                                   f"{': ' + str(detail) if detail else ''})")
            err.http = e.code
            raise err
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise ExportError(409, f"beast-artifact is not answering on {base} "
                                   f"({type(e).__name__}) — is it running?")

    try:
        out = post(body)
    except ExportError as e:
        # The shared id belongs to whoever exported first: the rig (local
        # token, device key only) or a tailnet login. beast-artifact answers
        # another owner's page with its flat 404, which left the second
        # principal a permanent "HTTP 404". Publish to a page of its own.
        if e.http != 404:
            raise
        body["artifact_id"] = export_artifact_id(sid, owner_login or "rig")
        try:
            out = post(body)
        except ExportError as e2:
            if e2.http == 404:
                raise ExportError(502, "beast-artifact refused the export: "
                                       "this transcript was first exported by "
                                       "a different owner (the rig or another "
                                       "tailnet login), and a separate page "
                                       "for you was refused too") from None
            raise
    if not isinstance(out, dict) or not out.get("url"):
        raise ExportError(502, "beast-artifact answered without a URL")
    out["bytes_html"] = len(page.encode("utf-8"))
    return out


# ---------------------------------------------------------------------------
# Operator-authored job presets (feature F-C1)
# ---------------------------------------------------------------------------

PRESET_MAX_BYTES = 256 * 1024
_PRESET_NAME_OK = frozenset("abcdefghijklmnopqrstuvwxyz"
                            "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")


def load_presets(path: str) -> tuple[list[dict], str]:
    """(presets, problem). The file is RCE-by-design configuration — every
    entry is a command the phone can start with one tap — so it is honoured
    only when it is a regular file (not a symlink), owned by this user, and
    not writable or readable by anyone else (0600). Anything else is ignored
    with a reason, never partially trusted.

    Format (docs/BEAST_CHAT.md):
      {"presets": [{"name": "doctor", "title": "openbeast doctor",
                    "cmd": "./scripts/doctor.sh", "workdir": "~/openbeast",
                    "description": "health check"}]}
    """
    import stat as _st
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return [], ""
    except OSError as e:
        return [], f"cannot read {path}: {e.strerror}"
    if not _st.S_ISREG(st.st_mode):
        return [], f"{path} is not a regular file (symlinks are refused)"
    if st.st_uid != os.getuid():
        return [], f"{path} is not owned by this user"
    if st.st_mode & 0o077:
        return [], f"{path} must be mode 0600 (chmod 600 {path})"
    if st.st_size > PRESET_MAX_BYTES:
        return [], f"{path} is larger than {PRESET_MAX_BYTES} bytes"
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        return [], f"{path} is not valid JSON ({type(e).__name__})"
    rows = doc.get("presets") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        return [], f"{path} needs a top-level \"presets\" list"
    out, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("name")
        cmd = row.get("cmd")
        if (not isinstance(name, str) or not name or len(name) > 64
                or not set(name) <= _PRESET_NAME_OK or name in seen):
            continue
        if not isinstance(cmd, str) or not cmd.strip() or len(cmd) > 8192:
            continue
        item = {"name": name, "cmd": cmd.strip()}
        for key, cap in (("title", 200), ("workdir", 1024),
                         ("description", 500)):
            v = row.get(key)
            if isinstance(v, str) and v.strip():
                item[key] = v.strip()[:cap]
        seen.add(name)
        out.append(item)
    return out, ""


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    """App factory — every knob is read HERE, at call time, so a test can vary
    the environment without a module reload and without leaking config between
    apps (see tests/test_chat_server.py)."""
    run_dir = (os.environ.get("OPENBEAST_CHAT_RUN_DIR") or "").strip() or RUN_DIR
    # Re-read per check, not captured here: a revoked reader must lose access
    # without a stack restart (E11).
    operators = OperatorList(os.path.join(run_dir, "chat-operators"))
    # Numeric knobs go through obconf.env_int/env_float: a typo
    # (`OPENBEAST_CHAT_RATE_PER_MIN=60/min`) was a ValueError out of
    # create_app, and beast-chat restart-looped with only a traceback in the
    # log (review U004-9). Now: one warning naming the key, and the default.
    # The clamps are the ones these knobs always had.
    rate_per_min = max(1, obconf.env_int("OPENBEAST_CHAT_RATE_PER_MIN", 60))
    term_after = obconf.env_float("OPENBEAST_CHAT_STOP_TERM_S", 30.0)
    kill_after = obconf.env_float("OPENBEAST_CHAT_STOP_KILL_S", 60.0)
    poll = max(0.01, obconf.env_float("OPENBEAST_CHAT_POLL_MS", 250.0) / 1000.0)
    heartbeat = obconf.env_float("OPENBEAST_CHAT_HEARTBEAT_S", 15.0)
    # An open stream re-authorizes on this period. Capped at the heartbeat so
    # a long-lived attachment is re-checked at least as often as it is poked.
    auth_recheck = obconf.env_float("OPENBEAST_CHAT_AUTH_RECHECK_S",
                                    min(heartbeat, 5.0))
    # Open SSE streams, per reader and in total. Each one is a poll loop (a
    # thread hop, two stats and a ledger read every POLL_MS) for as long as it
    # stays attached, and by default any identified tailnet login may read:
    # without a ceiling one reader opening a few thousand starved the loop
    # until /api/chat/health stalled and the watchdog called the server down.
    # Generous on purpose — a phone, a laptop and a dozen tabs is normal use.
    sse_max_each = max(1, obconf.env_int("OPENBEAST_CHAT_SSE_MAX_PER_READER", 32))
    sse_max = max(1, obconf.env_int("OPENBEAST_CHAT_SSE_MAX", 128))
    port = obconf.env_int("OPENBEAST_CHAT_PORT", DEFAULT_PORT, lo=1, hi=65535)
    allowed_hosts = trusted_hosts(
        os.environ.get("OPENBEAST_CHAT_ALLOWED_HOSTS", ""))

    registry = DeviceRegistry(os.path.join(run_dir, "clients.json"))
    login_from = login_source()
    login_socket = _login_socket()
    presets_path = os.path.join(run_dir, "chat-presets.json")
    lease_path = (os.environ.get("OPENBEAST_CHAT_GPU_LEASE") or "").strip() or \
        os.path.join((os.environ.get("OPENBEAST_RUN_DIR") or "").strip()
                     or RUN_DIR, "gpu.lease")
    notifier = Notifier.from_env(run_dir, port)
    # beast-den (agents/den_api.py) is mounted at the end of this factory,
    # and only when BEAST_DEN=true. Decided once, here, because the console's
    # CSP depends on it. Continue (POST …/continue, its push action and its
    # console button) rides on the same switch.
    den_on = den_enabled()
    if notifier is not None:
        notifier.continue_action = den_on
    audit_path = os.path.join(run_dir, "chat-audit.jsonl")
    local_token = _mint_local_token(os.path.join(run_dir, "chat-local.token"))

    metrics_lock = threading.Lock()
    counters: dict[tuple, int] = defaultdict(int)
    gauges: dict[str, int] = defaultdict(int)
    rate_hits: dict[str, deque] = defaultdict(deque)
    rate_lock = threading.Lock()
    sse_held: dict[str, int] = defaultdict(int)     # reader -> open streams
    # Re-entrant: SseSlot.__del__ can run from a GC pass that starts while
    # this thread already holds the lock.
    sse_lock = threading.RLock()

    class SseSlot:
        """One open stream's place under the caps; release() is idempotent.

        The stream's `finally` gives it back. __del__ is the backstop for a
        response whose body was never started (the client left between the
        headers and the first frame): a generator that never ran has no
        `finally` to run, and a slot leaked there is a 429 that never clears.

        The open-streams GAUGE rides on the slot for the same reason: bumped
        in events() and dropped only in the generator's `finally`, it drifted
        up by one for every stream whose body never started, for the life of
        the process. It is updated under sse_lock (re-entrant, safe from
        __del__), never metrics_lock (a plain Lock a GC pass could deadlock).
        """

        def __init__(self, key: str):
            self.key, self._held = key, True
            with sse_lock:
                gauges["sse_open"] += 1

        def release(self) -> None:
            with sse_lock:
                if not self._held:
                    return
                self._held = False
                gauges["sse_open"] -= 1
                sse_held[self.key] -= 1
                if sse_held[self.key] <= 0:
                    del sse_held[self.key]

        __del__ = release

    def sse_acquire(principal: dict) -> SseSlot:
        """A slot for this reader, or 429 when they (or the server) are full."""
        key = str(principal.get("login") or principal.get("device") or "?")
        with sse_lock:
            mine = sse_held.get(key, 0)
            if mine >= sse_max_each:
                why = (f"too many open event streams for {key} ({mine}, the "
                       f"limit is {sse_max_each}): close a console tab, or "
                       "raise OPENBEAST_CHAT_SSE_MAX_PER_READER")
            elif sum(sse_held.values()) >= sse_max:
                why = (f"too many open event streams on this rig (the limit "
                       f"is {sse_max}): raise OPENBEAST_CHAT_SSE_MAX")
            else:
                sse_held[key] += 1
                return SseSlot(key)
        raise HTTPException(status_code=429, detail=why,
                            headers={"Retry-After": "5"})

    app = FastAPI(
        title="OpenBeast beast-chat",
        version="1.0",
        description="Sessions API + mobile console (see agents/chat_server.py).",
        # /docs and /redoc were already off; the SCHEMA was not, and it
        # published the whole write contract — routes, bodies, parameters —
        # to a caller 404'd on every one of them.
        docs_url=None, redoc_url=None, openapi_url=None,
    )
    # Half of the rebinding defence (the other half is that identity is now
    # required): a hostile DNS name pointed at 127.0.0.1 is refused here,
    # before any route runs.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
    app.state.local_token = local_token
    app.state.registry = registry
    app.state.run_dir = run_dir
    app.state.port = port
    app.state.operators = operators
    app.state.allowed_hosts = allowed_hosts
    app.state.notifier = notifier

    # -- audit -------------------------------------------------------------

    # [review chat-security-2] Every unauthenticated 404 used to append a
    # row, with the CLAIMED login copied verbatim: one loopback client grew
    # the file ~1.3 GB/hour (x100 with a padded header) on the disk that holds
    # the ledger and the inboxes. Now: identity strings are clipped, denial
    # rows are sampled per peer (the rest become one counted summary row), and
    # the file rotates once it passes a size cap — logrotate is opt-in.
    audit_max = int(obconf.env_float("OPENBEAST_CHAT_AUDIT_MAX_MB", 50.0) * 1024 * 1024)
    denial_budget = max(1, obconf.env_int("OPENBEAST_CHAT_AUDIT_DENIALS_PER_MIN", 60))
    denials: dict[str, list] = {}      # peer -> [window_start, rows, dropped]
    denials_lock = threading.Lock()

    def _clip(value, n: int = AUDIT_FIELD_MAX):
        if isinstance(value, str) and len(value) > n:
            return value[:n] + "…"
        return value

    def _admit_denial(peer: str) -> tuple[bool, int]:
        """(write this denial row?, rows dropped in the window that ended)."""
        now = time.monotonic()
        with denials_lock:
            slot = denials.get(peer)
            if slot is None or now - slot[0] >= 60.0:
                dropped = slot[2] if slot else 0
                if len(denials) >= 1024 and peer not in denials:
                    denials.pop(next(iter(denials)))   # bounded: oldest peer out
                denials[peer] = [now, 1, 0]
                return True, dropped
            if slot[1] < denial_budget:
                slot[1] += 1
                return True, 0
            slot[2] += 1
            return False, 0

    def _append_audit(row: dict) -> None:
        os.makedirs(os.path.dirname(audit_path), exist_ok=True)
        try:
            if os.path.getsize(audit_path) >= audit_max:
                # One generation kept, 0600 like the live file. logrotate
                # (scripts/logrotate-openbeast.conf) still does better when
                # installed; this is the floor when it is not.
                os.replace(audit_path, audit_path + ".1")
        except OSError:
            pass
        fd = os.open(audit_path,
                     os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass
        with os.fdopen(fd, "a") as f:
            f.write(json.dumps(row) + "\n")

    def audit(principal, route: str, session: str | None, outcome: str,
              ms: int, extra: dict | None = None) -> None:
        """Append-only operator trail. Message TEXT never appears here — a
        /send row carries the sha256 and the length, which is enough to prove
        what was sent without the audit log becoming a transcript of it.

        Every row says WHERE it came from (`peer`, the socket address) and
        whether the identity was checked (`verified`): a denial carrying a
        forged login is otherwise indistinguishable from the operator's own
        phone (review chat-security-8)."""
        try:
            p = principal or {}
            verified = bool(p.get("verified"))
            peer = p.get("peer")
            row = {
                "ts": _now_iso(),
                "login": _clip(p.get("login")),
                "device": _clip(p.get("device")),
                "verified": verified,
                "peer": peer,
                "route": route,
                "session": _clip(session),
                "outcome": outcome,
                "ms": ms,
            }
            if extra:
                row.update(extra)
            if not verified and outcome.startswith("http_4"):
                ok, dropped = _admit_denial(str(peer))
                if dropped:
                    _append_audit({"ts": _now_iso(), "peer": peer,
                                   "verified": False,
                                   "route": "*", "outcome": "denials_suppressed",
                                   "count": dropped})
                if not ok:
                    return
            _append_audit(row)
        except Exception:
            pass  # the audit trail must never break the request

    def _peer_of(request: Request):
        if loginsock.arrived_on(request, login_socket):
            return "unix"
        client = getattr(request, "client", None)
        if client is None:
            # A TCP peer that reset before we could read its address — NOT
            # the login socket, and the audit row must not say so.
            return "unknown"
        return _clip(client.host or "", 64)

    def claimed(request: Request) -> dict:
        """Who the caller SAYS they are, before anything is verified.

        Seeded into the audit context BEFORE the gate runs: a denial whose
        row says `login: null` records that somebody probed but not who, and
        the probe is the whole reason this log exists. CLIPPED: the header is
        caller-controlled and up to ~16 KB.
        """
        login = (request.headers.get("tailscale-user-login") or "").strip()
        return {"login": _clip(login) or "anonymous", "device": None,
                "verified": False, "peer": _peer_of(request)}

    @contextlib.contextmanager
    def audited(route: str, session: str | None = None,
                request: Request | None = None):
        """Wrap a handler so denials are audited too — a probe from an
        unlisted login is exactly the event this log exists for."""
        t0 = time.monotonic()
        principal = claimed(request) if request is not None else None
        ctx = {"principal": principal, "outcome": "ok", "extra": {},
               "session": session}
        try:
            yield ctx
        except HTTPException as e:
            ctx["outcome"] = f"http_{e.status_code}"
            raise
        except Exception:
            ctx["outcome"] = "error"
            raise
        finally:
            ms = int((time.monotonic() - t0) * 1000)
            audit(ctx["principal"], route, ctx["session"], ctx["outcome"], ms,
                  ctx["extra"])
            with metrics_lock:
                counters[(route, ctx["outcome"])] += 1

    def steer_op(op: str, op_id: str, principal: dict, **fields) -> dict:
        """One inbox op, attributed. `from` is the field agents/runner.py
        reads into the transcript's steer event (era-locked, so this side
        conforms); `by` and `device` stay for the audit-minded reader. Only
        `by` used to be written, so every steer in every transcript said
        from:"" and the console could not tell one operator from another
        (review chat-browser-5 / chat-security-7)."""
        login = principal.get("login")
        dev = principal.get("device")
        sender = login if not dev or dev == "local" else f"{login} ({dev})"
        return {"op": op, "id": op_id, "ts": _now_iso(), **fields,
                "from": sender, "by": login, "device": dev}

    def note_stopper(session_id: str, principal: dict) -> None:
        """Who asked for the stop, on the RECORD — the ledger used to say
        `stopped` and nothing about by whom; only the audit log knew."""
        with contextlib.suppress(Exception):
            sessions.touch(session_id, meta={
                "stop_requested_by": principal.get("login"),
                "stop_requested_device": principal.get("device"),
                "stop_requested_at": _now_iso()})

    def escalation_audit(principal: dict, session_id: str):
        """on_event for start_escalation: every signal it actually delivers,
        and the state it records, become audit rows under the stopper's
        identity — not just a ledger summary nobody can attribute."""
        def emit(ev: dict) -> None:
            audit(principal, "stop escalation", session_id,
                  str(ev.get("outcome") or "event"), 0, dict(ev))
        return emit

    # -- auth --------------------------------------------------------------

    def is_local(request: Request) -> bool:
        presented = request.headers.get("x-openbeast-local", "")
        if not presented:
            return False
        # Compare BYTES: compare_digest on str raises TypeError for any
        # non-ASCII char and Starlette decodes headers as latin-1, so a single
        # hostile 0x80-0xFF byte would otherwise become an unhandled 500.
        return hmac.compare_digest(
            presented.encode("utf-8", "surrogateescape"), local_token.encode())

    def device_for(request: Request, scope="chat") -> dict | None:
        """The enrolled device behind this request holding `scope` (one
        name, or a tuple of names any one of which will do), or None.

        Unknown, revoked, unscoped and expired are all None: the caller
        learns nothing about which keys exist or what they are missing. The
        default is `chat`, so every beast-chat caller is unchanged; the den
        (agents/den_api.py) asks for `den` / `den-read`, and `chat` never
        implies either.
        """
        auth = request.headers.get("authorization", "")
        key = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not key:
            key = (request.headers.get("x-openbeast-device-key") or "").strip()
        if not key:
            return None
        dev = registry.lookup(key)
        if dev is None:
            return None
        wanted = (scope,) if isinstance(scope, str) else tuple(scope)
        if not any(_has_scope(dev, s) for s in wanted):
            return None
        return dev

    def login_header_trusted(request: Request) -> bool:
        """May this connection assert an identity by Tailscale-User-Login?

        `loopback` (the default): any loopback peer — which includes every
        process on the box and every host-network container (Open WebUI and
        SearXNG run network_mode: host), none of which can read the 0600
        token files but all of which could claim any login and read every
        transcript (review chat-security-5). `unix`: ONLY a connection that
        arrived on OPENBEAST_CHAT_SOCKET, the 0600 socket `tailscale serve`
        (root) proxies to; TCP loopback then needs the locality token or a
        device key like everyone else.
        """
        if login_from == "unix":
            # Positively the socket we bound — never "no peer address",
            # which a reset TCP connection also has (loginsock).
            return loginsock.arrived_on(request, login_socket)
        return _peer_is_loopback(request)

    def principal_or_none(request: Request):
        """The caller's identity, or None — never raises.

        read_gate() refuses; this one only reports. Used by routes that are
        safe to serve to anyone a trusted Host let through, so the audit trail
        still names who asked.
        """
        try:
            return read_gate(request)
        except HTTPException:
            return None


    def read_gate(request: Request) -> dict:
        """Identity or nothing. A request with NO credential is 404.

        There is no anonymous read: a transcript is file contents, command
        output and every byte the model has been shown. `tailscale serve`
        injects Tailscale-User-Login on the published deployment; an enrolled
        chat-scoped device key is accepted as identity too (the client CLI
        and curl have no header to be injected into); a caller that can read
        the 0600 token in .run/ is on the box.
        """
        peer = _peer_of(request)
        if is_local(request):
            return {"login": "local", "device": "local", "local": True,
                    "verified": True, "peer": peer}
        # Off-box peers cannot claim a login (see _peer_is_loopback); they
        # still get in with a device key, which is a secret, not a claim.
        login = ((request.headers.get("tailscale-user-login") or "").strip()
                 if login_header_trusted(request) else "")
        if login and operators.allows(login):
            # Unset operator list = single-user default: any identified login
            # reads. Set = allowlist, and anything else falls through to 404.
            return {"login": login, "device": None, "local": False,
                    "verified": True, "peer": peer}
        dev = device_for(request)
        if dev is not None:
            dev_id = dev.get("id") or "device"
            return {"login": login or f"device:{dev_id}", "device": dev_id,
                    "local": False, "verified": True, "peer": peer}
        # 404, never 403. A stranger must not learn that beast-chat is here.
        raise HTTPException(status_code=404, detail="Not Found")

    def rate_check(key: str) -> None:
        now = time.monotonic()
        with rate_lock:
            q = rate_hits[key]
            while q and now - q[0] > 60.0:
                q.popleft()
            if len(q) >= rate_per_min:
                raise HTTPException(status_code=429,
                                    detail="write rate limit exceeded")
            q.append(now)

    def write_gate(request: Request, principal: dict) -> dict:
        """Reads already passed. Writes additionally need an enrolled device
        key with the `chat` scope — steering an agent is a different act from
        watching one.

        Missing, unknown, revoked and unscoped all answer 404, identically.
        The old 401-for-missing-key was a membership oracle: a 401 told an
        unlisted prober that the login they had just guessed IS in
        CHAT_OPERATORS, while everyone else got 404.
        """
        if principal.get("local"):
            rate_check("local")
            return principal
        dev = device_for(request)
        if dev is None:
            raise HTTPException(status_code=404, detail="Not Found")
        out = dict(principal)
        out["device"] = dev.get("id") or "device"
        rate_check(out["device"])
        return out

    def load_session(session_id: str) -> dict:
        rec = sessions.get(session_id)       # already reconciled
        if not rec:
            raise HTTPException(status_code=404, detail="Not Found")
        return rec

    # -- routes ------------------------------------------------------------
    # Each group is a module-level function below that registers its
    # routes on this app, called in the order the routes were inline:
    # registration order is match order. Direct registration, not
    # include_router: FastAPI 0.167 nests an included router as one
    # entry in app.routes with its own matching rules.
    shared = _ChatShared(
        audit=audit,
        audited=audited,
        auth_recheck=auth_recheck,
        claimed=claimed,
        counters=counters,
        den_on=den_on,
        escalation_audit=escalation_audit,
        gauges=gauges,
        heartbeat=heartbeat,
        kill_after=kill_after,
        lease_path=lease_path,
        load_session=load_session,
        metrics_lock=metrics_lock,
        note_stopper=note_stopper,
        notifier=notifier,
        operators=operators,
        poll=poll,
        port=port,
        presets_path=presets_path,
        principal_or_none=principal_or_none,
        read_gate=read_gate,
        registry=registry,
        run_dir=run_dir,
        sse_acquire=sse_acquire,
        steer_op=steer_op,
        term_after=term_after,
        write_gate=write_gate,
    )
    for group in (_console_routes, _ledger_routes, _spawn_routes,
                  _flow_routes, _sheet_routes, _ops_routes):
        group(app, shared)

    # -- beast-den (opt-in, BEAST_DEN=true) ---------------------------------
    # Live terminals (agents/den_api.py): /api/den/* and /vendor/xterm/*,
    # behind this server's own auth. Off, none of it exists: those paths are
    # the router's plain 404, the console CSP is unchanged, and den code is
    # never imported.
    app.state.den = None
    if den_on:
        import types

        import den_api  # noqa: PLC0415
        den_api.mount(app, types.SimpleNamespace(
            read_gate=read_gate, device_for=device_for, claimed=claimed,
            peer_of=_peer_of),
            run_dir=run_dir, poll=poll, heartbeat=heartbeat,
            auth_recheck=auth_recheck,
            notifier=_den_notifier(run_dir, port))

    return app


# ---------------------------------------------------------------------------
# Route groups (create_app calls them, in this order)
# ---------------------------------------------------------------------------
# Handler bodies are as they were inline in create_app. Each group binds,
# as locals, the create_app names its handlers use and nothing else, so a
# group's whole dependence on shared state (auth, audit, metrics, config) is
# the list at its top. Auth itself (read_gate, write_gate, device_for) stays
# in create_app, defined once.

class _ChatShared:
    """The create_app state the route groups share: config read once at
    create time, the auth and audit helpers, the metric counters. One per
    app; nothing in it is global."""

    def __init__(self, **values):
        self.__dict__.update(values)


def _console_routes(app: FastAPI, s: _ChatShared) -> None:
    """The console document (GET /), its icons, fonts, manifest and service
    worker. The document itself is not identity-gated; every API it calls is."""
    audited = s.audited
    den_on = s.den_on
    principal_or_none = s.principal_or_none

    # -- console -----------------------------------------------------------

    @app.get("/", response_class=HTMLResponse)
    def console(request: Request):
        # The console DOCUMENT is not gated on identity; every API route it
        # calls still is. A browser cannot put a header on a document request,
        # so gating this returned 404 to an operator opening the console on
        # the rig itself — and bought nothing, because the page ships no
        # session data. It is markup and script, identical for every viewer.
        #
        # The rebinding attack this service defends against is stopped one
        # layer up, by TrustedHostMiddleware: a page that rebinds its own
        # hostname to 127.0.0.1 still sends `Host: attacker.example`, which is
        # refused with a 400 before any handler runs. Requiring a credential
        # here as well was belt-and-braces; requiring it on /api/chat/* is the
        # actual control, and that is unchanged.
        #
        # The audit row still records who asked, so an unauthenticated console
        # load is visible in .run/chat-audit.jsonl.
        with audited("GET /", request=request) as ctx:
            ctx["principal"] = principal_or_none(request)
            try:
                with open(CONSOLE_PATH, encoding="utf-8") as f:
                    html = f.read()
            except OSError:
                raise HTTPException(status_code=500,
                                    detail="console asset missing")
            return HTMLResponse(html, headers={
                "Content-Security-Policy": console_csp(html, den_on),
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            })

    # The PWA manifest is inlined in the console as a data: URI (no extra
    # asset to ship), but an icon cannot be nested inside it without double
    # encoding. Serving one route is simpler and it is what makes
    # "Add to Home Screen" produce a real app rather than a screenshot.
    @app.get("/icon.svg")
    def icon():
        # The brand glyph, the same file every OpenBeast page shows.
        try:
            svg = brand.favicon_svg()
        except OSError:
            raise HTTPException(status_code=404, detail="icon asset missing")
        return Response(svg, media_type="image/svg+xml",
                        headers={"Cache-Control": "max-age=86400",
                                 "X-Content-Type-Options": "nosniff"})

    # The two brand faces the console names in its @font-face rules. Ungated
    # like the icon: the same public bytes for every viewer, and the CSP's
    # font-src 'self' lets nothing else in.
    @app.get("/fonts/{name}")
    def font(name: str):
        path = brand.FONTS.get(name)
        try:
            with open(path or "", "rb") as f:
                data = f.read()
        except OSError:
            raise HTTPException(status_code=404, detail="Not Found")
        return Response(data, media_type="font/woff2",
                        headers={"Cache-Control": "public, max-age=604800",
                                 "X-Content-Type-Options": "nosniff"})

    # A real manifest ROUTE and PNG icons (F-C3 / review chat-browser-13).
    # Ungated like / and /icon.svg: identical markup for every viewer, no
    # session data.
    @app.get("/manifest.webmanifest")
    def manifest():
        return Response(json.dumps(MANIFEST), media_type="application/manifest+json",
                        headers={"Cache-Control": "no-cache",
                                 "X-Content-Type-Options": "nosniff"})

    def _png(size: int):
        return Response(icon_png(size), media_type="image/png",
                        headers={"Cache-Control": "max-age=86400",
                                 "X-Content-Type-Options": "nosniff"})

    @app.get("/icon-180.png")
    def icon_180():
        return _png(180)

    @app.get("/icon-192.png")
    def icon_192():
        return _png(192)

    @app.get("/icon-512.png")
    def icon_512():
        return _png(512)

    @app.get("/sw.js")
    def service_worker():
        return Response(SERVICE_WORKER_JS, media_type="application/javascript",
                        headers={"Cache-Control": "no-cache",
                                 "Service-Worker-Allowed": "/",
                                 "X-Content-Type-Options": "nosniff",
                                 "Content-Security-Policy":
                                     "default-src 'none'; connect-src 'self'"})


def _ledger_routes(app: FastAPI, s: _ChatShared) -> None:
    """Reading and steering a session: the ledger list and record, the SSE
    event stream, /send and /stop."""
    audit = s.audit
    audited = s.audited
    auth_recheck = s.auth_recheck
    claimed = s.claimed
    counters = s.counters
    escalation_audit = s.escalation_audit
    gauges = s.gauges
    heartbeat = s.heartbeat
    kill_after = s.kill_after
    load_session = s.load_session
    metrics_lock = s.metrics_lock
    note_stopper = s.note_stopper
    poll = s.poll
    read_gate = s.read_gate
    sse_acquire = s.sse_acquire
    steer_op = s.steer_op
    term_after = s.term_after
    write_gate = s.write_gate

    # -- ledger ------------------------------------------------------------

    @app.get("/api/chat/sessions")
    def list_sessions(request: Request, state: str = "", kind: str = "",
                      limit: str = "200"):
        # `limit` is typed as a STRING on purpose. As `int` FastAPI validated
        # it in the routing layer, so `?limit=abc` returned 422 — before the
        # auth gate ran, and only for a URL that exists. That 422 told an
        # anonymous prober the route was real while every honest request got
        # 404. Coerce after the gate instead.
        with audited("GET /api/chat/sessions", request=request) as ctx:
            ctx["principal"] = read_gate(request)
            state = (state or "").strip() or None
            kind = (kind or "").strip() or None
            if state and state not in sessions.STATES:
                raise HTTPException(status_code=400, detail="unknown state")
            try:
                count = int(str(limit).strip() or "200")
            except (TypeError, ValueError):
                raise HTTPException(status_code=400,
                                    detail="'limit' must be an integer")
            rows = sessions.list_sessions(state=state, kind=kind,
                                          limit=max(1, min(count, 1000)))
            out = []
            # list_sessions() reconciles every row and filters AFTER that,
            # so a `running` row whose pid is gone is already `lost` (and
            # out of a state=running filter). A second reconcile here was a
            # second liveness probe per running row: /proc on Linux, a `ps`
            # fork elsewhere (review 2026-11-16).
            for rec in rows:
                path = rec.get("transcript") or ""
                out.append({
                    **reader_view(rec),
                    "transcript_bytes": _file_size(path),
                    "last_line": _preview_line(_tail_line(path),
                                               rec.get("kind")),
                })
            return {"sessions": out, "count": len(out),
                    "states": list(sessions.STATES)}

    @app.get("/api/chat/sessions/{session_id}")
    def get_session(request: Request, session_id: str):
        with audited("GET /api/chat/sessions/{id}", session_id,
                     request=request) as ctx:
            ctx["principal"] = read_gate(request)
            rec = load_session(session_id)
            status = derive_status(rec)
            return {
                "session": reader_view(rec),
                "status": status,
                "artifacts": {
                    "events": f"/api/chat/sessions/{session_id}/events",
                    "transcript": rec.get("transcript"),
                    "inbox": rec.get("inbox") or _inbox_path(session_id),
                    "workdir": rec.get("workdir"),
                },
            }

    # -- the stream --------------------------------------------------------

    @app.get("/api/chat/sessions/{session_id}/events")
    def events(request: Request, session_id: str):
        # NOT wrapped in `audited`: the context manager would close (and
        # therefore time) the request before a single byte is streamed. The
        # open is audited explicitly below, and SSE connections are kept OUT
        # of the in-flight gauge on purpose — a phone parked on a stream for
        # an hour is not a request in flight, and counting it there makes
        # every capacity number a lie.
        t0 = time.monotonic()
        try:
            principal = read_gate(request)
        except HTTPException as e:
            audit(claimed(request), "GET /events", session_id,
                  f"http_{e.status_code}",
                  int((time.monotonic() - t0) * 1000))
            with metrics_lock:
                counters[("GET /events", f"http_{e.status_code}")] += 1
            raise
        rec = load_session(session_id)

        # Last-Event-ID WINS over the query param, and that ordering is the
        # whole reason browser auto-reconnect works. A reconnecting
        # EventSource re-requests its ORIGINAL url — `from=` still pinned to
        # wherever the client started an hour ago — and replays the last
        # frame's `id:` in this header. Preferring `from` there would replay
        # the whole session on every radio blip. The header is only ever
        # non-empty on a reconnect (a freshly constructed EventSource has no
        # last event id), so it is always the more current of the two.
        raw_from = request.headers.get("last-event-id")
        resumed = raw_from not in (None, "")
        if raw_from in (None, ""):
            raw_from = request.query_params.get("from")
        try:
            start = int(raw_from) if raw_from not in (None, "") else 0
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="'from' must be an integer")
        if start < 0:
            raise HTTPException(status_code=400, detail="'from' must be >= 0")
        # `tail=N`: start near the END — the last ~N bytes, realigned to a
        # line boundary so the first frame is a whole event. A fresh open used
        # to replay the whole transcript from byte 0, one frame per line, into
        # a view that keeps only the last ~2,400 nodes: a 1 MB campaign log
        # froze a phone for 80 s to show what it then threw away (review
        # chat-lifecycle-console-scroll-thrash / chat-browser-11). A reconnect
        # (Last-Event-ID) and an explicit from= both beat it.
        raw_tail = request.query_params.get("tail")
        tail_skipped = 0
        if raw_tail not in (None, "") and not resumed and \
                request.query_params.get("from") in (None, ""):
            try:
                tail = int(raw_tail)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400,
                                    detail="'tail' must be an integer")
            if tail < 0:
                raise HTTPException(status_code=400,
                                    detail="'tail' must be >= 0")
            start = tail_start(rec.get("transcript") or "", tail)
            tail_skipped = start

        # Last, so a request that was going to be refused anyway (404, 400)
        # never holds a slot.
        try:
            slot = sse_acquire(principal)
        except HTTPException as e:
            audit(principal, "GET /events", session_id, f"http_{e.status_code}",
                  int((time.monotonic() - t0) * 1000))
            with metrics_lock:
                counters[("GET /events", f"http_{e.status_code}")] += 1
            raise

        audit(principal, "GET /events", session_id, "stream_open",
              int((time.monotonic() - t0) * 1000), {"from": start})
        with metrics_lock:
            counters[("GET /events", "stream_open")] += 1

        return StreamingResponse(
            _stream(request, rec, start, principal, tail_skipped, slot),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                # nginx and tailscale serve both buffer by default, which
                # turns a live stream into a batch delivery at EOF.
                "X-Accel-Buffering": "no",
                "Content-Security-Policy": CSP,
            },
        )

    def _file_ident(path: str):
        """(device, inode) — the identity of the file we are following.

        A transcript that is rotated or replaced keeps its path and can come
        back SHORTER or LONGER; size alone cannot see that, and following the
        old offset into a new file hands the reader half an event.
        """
        try:
            st = os.stat(path)
        except OSError:
            return None
        return (st.st_dev, st.st_ino)

    async def _stream(request: Request, record: dict, start: int,
                      principal: dict, tail_skipped: int = 0, slot=None):
        session_id = record["id"]
        kind = record.get("kind") or "agent"
        path = record.get("transcript") or ""
        offset = start
        seq = 0
        closing_at = None
        # Jobs: where job.sh's header block ends (_job_header_end), found on
        # the first read and again after a replaced transcript.
        header_end = None
        ident = _file_ident(path)
        last_auth = time.monotonic()
        opened = last_auth

        def lost_frame(reason: str, requested: int, size: int) -> str:
            # The llama.cpp OFFSET_LOST case. Rather than 400 a phone that did
            # nothing wrong, say so and restart from zero — the console clears
            # its buffer on this frame.
            return sse_frame("lost", {
                "type": "lost", "requested": requested, "size": size,
                "reason": reason,
                "message": ("transcript is shorter than the requested offset "
                            "— replaying from the start"
                            if reason == "offset_beyond_eof" else
                            "transcript was replaced — replaying from the "
                            "start"),
            })

        try:
            size = _file_size(path)
            if offset > size:
                yield lost_frame("offset_beyond_eof", offset, size)
                offset = 0
            # Reconnect hint for EventSource, sent once before the first
            # frame. Bare `retry:` is a legal SSE field, not a frame.
            yield "retry: 2000\n\n"
            yield sse_frame("hello", {
                "type": "hello", "session": session_id, "kind": kind,
                # Scrubbed as reader_view scrubs it: a job's title defaults
                # to its shell command, inline HF_TOKEN=… and all.
                "state": record.get("state"),
                "title": (scrub_secrets(record["title"])
                          if isinstance(record.get("title"), str)
                          else record.get("title")),
                "model": record.get("model"), "from": offset, "size": size,
                "transcript": path, "poll_ms": int(poll * 1000),
                # >0 when tail= started us past the beginning: the console
                # says "showing the end — replay for everything".
                "skipped": tail_skipped if offset == tail_skipped else 0,
                "server_time": _now_iso(),
            }, offset)
            last_out = time.monotonic()

            while True:
                if await request.is_disconnected():
                    return

                # E11: a reader revoked while attached must LOSE the stream.
                # An allowlist that only applies at open means removing a
                # login needs a full restart, and the open attachment
                # survives even that.
                now = time.monotonic()
                if now - last_auth >= auth_recheck:
                    last_auth = now
                    try:
                        read_gate(request)
                    except HTTPException as e:
                        audit(principal, "GET /events", session_id,
                              f"revoked_{e.status_code}", 0, {"offset": offset})
                        with metrics_lock:
                            counters[("GET /events", "revoked")] += 1
                        yield sse_frame("end", {
                            "type": "end", "session": session_id,
                            "state": record.get("state"), "offset": offset,
                            "reason": "unauthorized",
                            "summary": "read access was revoked",
                        }, offset)
                        return

                # E6: the shrink/replace guard runs on EVERY pass, not once at
                # open. A transcript truncated mid-stream used to leave the
                # reader's offset past EOF forever — it silently skipped
                # everything written after the truncation and, once the file
                # grew back past the stale offset, handed out half an event.
                size = _file_size(path)
                now_ident = _file_ident(path)
                if ident is None:
                    ident = now_ident     # it did not exist yet at open
                replaced = (now_ident is not None and ident is not None
                            and now_ident != ident)
                if replaced or offset > size:
                    reason = "transcript_replaced" if replaced else "offset_beyond_eof"
                    yield lost_frame(reason, offset, size)
                    ident = now_ident
                    offset = 0
                    closing_at = None
                    header_end = None
                    continue

                # Off the event loop: the read is bounded now, but it is
                # still a blocking syscall inside an async generator, and
                # every OTHER attached stream (plus /api/chat/health, which
                # start.sh and healthcheck.sh probe) waits behind it.
                #
                # ...and only when there IS something to read. `size` was
                # stat'ed just above, and shrink/replace are handled there,
                # so size == offset means nothing new: an idle attachment used
                # to pay a threadpool hop plus open/fstat/seek/0-byte read on
                # every poll (review 2026-11-16: ~2x the idle CPU per stream).
                if size > offset:
                    lines, offset = await asyncio.to_thread(
                        read_lines_from, path, offset)
                else:
                    lines = []
                if lines and kind != "agent" and header_end is None:
                    header_end = await asyncio.to_thread(_job_header_end, path)
                if lines:
                    # One write per read chunk, not one per line: each yield
                    # is its own ASGI body message and socket write, and a
                    # large replay was bound by that overhead (2-5x slower).
                    # Every frame still carries its own `id:`, so resume
                    # semantics are unchanged.
                    batch = []
                    for text, end in lines:
                        seq += 1
                        if kind == "agent":
                            name, payload = parse_agent_event(text, end, seq)
                        else:
                            name, payload = "log", {
                                "type": "log",
                                "line": job_reader_line(text, end,
                                                        header_end or 0),
                                "offset": end, "seq": seq}
                        batch.append(sse_frame(name, payload, end))
                    yield "".join(batch)
                    last_out = time.monotonic()
                    # More may already be waiting; drain before sleeping.
                    closing_at = None
                    continue

                # sessions.get() already reconciles (liveness probe: /proc
                # on Linux, a `ps` fork elsewhere); a second reconcile here
                # repeated that probe on the event loop every idle poll.
                #
                # Off the event loop as well: one JSON read + reconcile per
                # idle poll per attached stream, inline, was what
                # /api/chat/health (the watchdog's probe) queued behind.
                fresh = await asyncio.to_thread(sessions.get, session_id) \
                    or record
                state = fresh.get("state")
                if state in TERMINAL_STATES:
                    # Grace pass: the producer writes its last line and THEN
                    # the ledger flips terminal, so ending the instant we see
                    # the flip would drop the `done` event. Wait one more poll
                    # with an empty drain before closing.
                    now = time.monotonic()
                    if closing_at is None:
                        closing_at = now + max(poll * 2, 0.5)
                    elif now >= closing_at:
                        yield sse_frame("end", {
                            "type": "end", "session": session_id,
                            "state": state, "offset": offset,
                            "summary": fresh.get("summary"),
                            "reason": "terminal",
                        }, offset)
                        return

                now = time.monotonic()
                if now - last_out >= heartbeat:
                    # A comment frame: ignored by every SSE parser, but it is
                    # bytes on the wire, which is what keeps tailscale serve /
                    # nginx / a phone radio from idling the connection out.
                    yield f": hb {int(time.time())}\n\n"
                    last_out = now
                await asyncio.sleep(poll)
        finally:
            if slot is not None:
                slot.release()
            # What a reader actually pulled, and for how long — the open row
            # alone cannot say whether a revoked or hostile reader drained a
            # whole transcript (review chat-security-8).
            audit(principal, "GET /events", session_id, "stream_close",
                  int((time.monotonic() - opened) * 1000),
                  {"from": start, "offset": offset,
                   "bytes": max(0, offset - start)})

    # -- writes ------------------------------------------------------------

    @app.post("/api/chat/sessions/{session_id}/send")
    async def send(request: Request, session_id: str):
        with audited("POST /send", session_id, request=request) as ctx:
            with _inflight(metrics_lock, gauges):
                principal = read_gate(request)
                ctx["principal"] = principal
                principal = write_gate(request, principal)
                ctx["principal"] = principal
                body = await _json_body(request)
                text = body.get("text") or body.get("message") or ""
                if not isinstance(text, str) or not text.strip():
                    raise HTTPException(status_code=400, detail="empty message")
                # Strip HERE and store what was checked. sessions.read_new_ops
                # clips the RAW text at OP_MAX_TEXT before the runner strips
                # it, so checking the stripped length but storing the padded
                # text acknowledged a message whose tail was then dropped.
                text = text.strip()
                blob = text.encode("utf-8")
                if (len(blob) > MAX_MESSAGE_BYTES
                        or len(text) > MAX_MESSAGE_CHARS):
                    raise HTTPException(
                        status_code=413,
                        detail=(f"message too long — an agent receives at "
                                f"most {MAX_MESSAGE_CHARS} characters per "
                                f"message (this one is {len(text)}); "
                                f"split it into several"))
                rec = await asyncio.to_thread(load_session, session_id)
                if rec.get("state") in TERMINAL_STATES:
                    raise HTTPException(
                        status_code=409,
                        detail=f"session is {rec.get('state')} — nothing is "
                               f"listening on its inbox")
                # A JOB has no turn boundary and no inbox reader. Only
                # agents/runner.py reads an inbox — job.sh's supervisor never
                # opens one — so a message sent to a job was appended to a
                # file nothing would ever read, and answered
                # {"queued": true, "detail": "queued — lands at the next
                # turn"}. A silently dropped operator instruction with a
                # positive acknowledgement is the worst of both. The console
                # enabled its composer for jobs too, so this was reachable
                # from the documented phone UI, not just curl.
                if (rec.get("kind") or "agent") != "agent":
                    raise HTTPException(
                        status_code=409,
                        detail="job sessions have no inbox — stop is the "
                               "only action")
                op_id = uuid.uuid4().hex[:12]
                # [48] append_op used to return None whether the op landed or
                # was dropped on a full disk, and this route answered
                # {"queued": true, "detail": "queued — lands at the next
                # turn"} either way. A silently dropped operator instruction
                # with a positive acknowledgement is the shape of bug this
                # route already got fixed for once (jobs, below).
                if not sessions.append_op(session_id,
                                          steer_op("say", op_id, principal,
                                                   text=text)):
                    raise HTTPException(
                        status_code=503,
                        detail="could not write to the session inbox — the "
                               "message was NOT queued (check disk space)")
                # Hash + length only. The whole point of the audit trail is to
                # prove WHO steered an agent and WHEN, not to keep a copy of
                # everything anyone ever typed into their phone.
                ctx["extra"] = {
                    "op": "say", "op_id": op_id,
                    "message_sha256": hashlib.sha256(blob).hexdigest(),
                    "message_len": len(text),
                }
                with metrics_lock:
                    counters[("ops", "say")] += 1
                return {
                    "queued": True,
                    "op_id": op_id,
                    "session": session_id,
                    "state": rec.get("state"),
                    "delivery": "next_turn",
                    # The console shows this verbatim. An agent picks its
                    # inbox up between turns, so "sent" would be a lie while
                    # it is 90 seconds into a tool call.
                    "detail": "queued — lands at the next turn",
                }

    @app.post("/api/chat/sessions/{session_id}/stop")
    async def stop(request: Request, session_id: str):
        with audited("POST /stop", session_id, request=request) as ctx:
            with _inflight(metrics_lock, gauges):
                principal = read_gate(request)
                ctx["principal"] = principal
                principal = write_gate(request, principal)
                ctx["principal"] = principal
                rec = await asyncio.to_thread(load_session, session_id)
                if rec.get("state") in TERMINAL_STATES:
                    return {"stopped": True, "session": session_id,
                            "state": rec.get("state"),
                            "detail": "already finished"}
                kind = rec.get("kind") or "agent"
                if kind == "agent":
                    # Cooperative first: the agent finishes the tool call it
                    # is inside, writes its own `done`, and the transcript
                    # stays coherent. Escalation only if it does not.
                    op_id = uuid.uuid4().hex[:12]
                    # Return value deliberately ignored, unlike /send above:
                    # stop does NOT depend on the inbox. start_escalation
                    # signals the process group on a timer whether or not the
                    # cooperative op was ever read, so a failed write costs a
                    # clean shutdown, not the shutdown. Answering 503 here
                    # would refuse a stop we can still deliver.
                    sessions.append_op(session_id,
                                       steer_op("stop", op_id, principal))
                    note_stopper(session_id, principal)
                    start_escalation(session_id, term_after, kill_after,
                                     poll=min(1.0, max(0.05, poll)),
                                     on_event=escalation_audit(principal,
                                                               session_id))
                    ctx["extra"] = {"op": "stop", "op_id": op_id,
                                    "escalation": [term_after, kill_after]}
                    with metrics_lock:
                        counters[("ops", "stop")] += 1
                    return {
                        "stopped": True, "queued": True, "op_id": op_id,
                        "session": session_id, "state": rec.get("state"),
                        "delivery": "next_turn",
                        "detail": (f"stop queued — lands at the next turn; "
                                   f"SIGTERM after {int(term_after)}s, "
                                   f"SIGKILL after {int(kill_after)}s"),
                    }
                # Jobs have no inbox and no turn boundary — a shell command
                # cannot be asked politely. Signal the group now and escalate.
                note_stopper(session_id, principal)
                sent = signal_session(rec, signal.SIGTERM)
                start_escalation(session_id, 0.0,
                                 max(1.0, kill_after - term_after),
                                 poll=min(1.0, max(0.05, poll)),
                                 already_signalled=bool(sent),
                                 on_event=escalation_audit(principal,
                                                           session_id))
                ctx["extra"] = {"op": "signal", "signal": "SIGTERM",
                                "delivered": sent}
                with metrics_lock:
                    counters[("ops", "signal")] += 1
                return {
                    "stopped": True, "queued": False, "signalled": sent,
                    "session": session_id, "state": rec.get("state"),
                    "delivery": "immediate",
                    "detail": (f"SIGTERM sent to the process group; SIGKILL "
                               f"after {int(max(1.0, kill_after - term_after))}s"),
                }


def _spawn_routes(app: FastAPI, s: _ChatShared) -> None:
    """Starting a session: POST /api/chat/sessions and, with the den on,
    POST …/continue (its plan, digest and spawn are shared with create)."""
    audited = s.audited
    counters = s.counters
    den_on = s.den_on
    gauges = s.gauges
    load_session = s.load_session
    metrics_lock = s.metrics_lock
    presets_path = s.presets_path
    read_gate = s.read_gate
    run_dir = s.run_dir
    write_gate = s.write_gate

    def resolve_preset(body: dict) -> dict:
        """`preset: <name>` -> the operator's own cmd/workdir/title for it.

        Resolved HERE, from .run/chat-presets.json, so the phone sends a
        name rather than a shell command; a body naming a preset may not
        also carry its own cmd.
        """
        name = _body_str(body, "preset").strip()
        if not name:
            return {k: v for k, v in body.items() if k != "_preset_title"}
        if _body_str(body, "cmd") or _body_str(body, "command"):
            raise HTTPException(status_code=400,
                                detail="send either 'preset' or 'cmd', not both")
        rows, problem = load_presets(presets_path)
        row = next((r for r in rows if r["name"] == name), None)
        if row is None:
            raise HTTPException(
                status_code=400,
                detail=f"no preset named {name!r}" + (f" ({problem})" if problem else ""))
        out = dict(body)
        out["kind"] = "job"
        out["cmd"] = row["cmd"]
        if row.get("workdir") and not _body_str(body, "workdir"):
            out["workdir"] = row["workdir"]
        out["_preset_title"] = row.get("title") or name
        return out

    def plan_session(body: dict, *, context_via_file: bool = False) -> dict:
        """Validate a create request and work out EXACTLY what would run.

        `context_via_file` (Continue only): a context that would ride on
        argv as `--context TEXT` goes through `--context-file` instead (see
        _write_context_file) — /proc/<pid>/cmdline is world-readable.

        Shared by the real spawn and by `dry_run`, so the argv the console's
        confirm dialog echoes is the argv that executes — except the
        per-start values, a fresh session id and the transcript path named
        after it. A preset is re-resolved from disk at Start, so the dry run
        also returns `plan_sha256` (see plan_digest) and a Start carrying
        `confirm_sha256` is refused if what would run has changed since.
        """
        body = resolve_preset(body)
        kind = _body_str(body, "kind", "agent").strip().lower()
        if kind not in ("agent", "job"):
            raise HTTPException(status_code=400,
                                detail="kind must be 'agent' or 'job'")
        workdir = os.path.abspath(os.path.expanduser(
            _body_str(body, "workdir") or REPO_DIR))
        if not os.path.isdir(workdir):
            raise HTTPException(status_code=400,
                                detail=f"workdir does not exist: {workdir}")
        if kind == "agent" and os.environ.get(
                "OPENBEAST_BASH_WRAPPER", "").strip():
            # The same rule start_agent applies (docs/SANDBOXING.md): with a
            # bash sandbox on, the agent's workdir is what the wrapper grants
            # read-write, so $HOME, `/` and the protected directories are
            # refused here too. Agents only: a job runs `/bin/bash -lc`
            # directly, never through the wrapper. Imported on demand (the
            # tool module is heavy, and only a sandboxed rig needs it).
            try:
                from mcp_server import _sandboxed_workdir_refusal
                refusal = _sandboxed_workdir_refusal(workdir)
            except HTTPException:
                raise
            except Exception as e:
                raise HTTPException(
                    status_code=500,
                    detail=f"could not check the workdir against the bash "
                           f"sandbox rule: {e}")
            if refusal:
                raise HTTPException(
                    status_code=400,
                    detail=refusal.removeprefix("Error: "))
        meta_in = body.get("meta")
        if meta_in is not None and not isinstance(meta_in, dict):
            raise HTTPException(status_code=400,
                                detail="'meta' must be an object")
        session_id = sessions.new_id(kind)
        # Transcripts live in agents/logs/, NOT under SESSIONS_DIR. Two
        # reasons, both load-bearing: sessions.prune() deletes a session's
        # whole directory, so a transcript stored there would be destroyed
        # with the index that points at it; and mcp_server.start_agent
        # already writes agent-<id>.jsonl here, so check_agent/tail_agent and
        # this console read the same files instead of two divergent archives.
        if kind == "agent":
            transcript = os.path.join(_log_dir(), f"agent-{session_id}.jsonl")
        else:
            transcript = os.path.join(_log_dir(), f"job-{session_id}.log")

        given_title = _body_str(body, "title").strip()
        if kind == "agent":
            task = _body_str(body, "task").strip()
            if not task:
                raise HTTPException(status_code=400,
                                    detail="agent sessions need a task")
            # The runner titles its own record task[:200]; say the same
            # thing in the 201 unless the caller named it (then the reaper
            # merges that name into the ledger — review chat-browser-9).
            title = given_title or task[:200]
            model = _body_str(body, "model")
            max_iter = _body_int(body, "max_iter", 200, lo=1, hi=1000)
            cmd = [sys.executable, RUNNER_PATH,
                   "--log-file", transcript,
                   "--workdir", workdir,
                   "--max-iter", str(max_iter),
                   # The steering opt-in is EXPLICIT ARGV and nothing else
                   # (the env opt-in is gone, and it leaked into measured eval
                   # units through inherited environments). --session-id
                   # also pins the id the runner registers ITSELF under,
                   # which is what keeps this server from owning that record.
                   "--session-id", session_id,
                   "--steer"]
            if model:
                cmd += ["--model", model]
            # The caller's, else the rig's configured agent endpoint — the
            # same resolution mcp_server.start_agent uses. Without the env
            # fallback a console agent on a rig with INFERENCE_URL set (a
            # vLLM / Spark backend, a worker box) called the runner's
            # localhost:8080 default while MCP-started agents did not.
            base_url = (_body_str(body, "base_url").strip()
                        or (os.environ.get("OPENBEAST_AGENT_INFERENCE_URL")
                            or "").strip())
            if base_url:
                cmd += ["--base-url", base_url]
            context = _body_str(body, "context")
            # The Tier-3 awareness pack for a zig task — the same file, via
            # the same --context-file channel, that the A/B measured
            # (agents/lang/pack_context.py). A caller context is folded into
            # the one file, because the runner's --context-file REPLACES
            # --context. Content-addressed, so the dry run's argv and digest
            # match the start's.
            ctx_args, pack_info = _pack_context_args(task, workdir, context)
            pack_label = pack_info.get("label") or ""
            if context_via_file and ctx_args == ["--context", context]:
                ctx_args = ["--context-file", _write_context_file(context)]
            cmd += ctx_args
            # `--` ends the runner's options. The task is a nargs='*'
            # positional, so without it a task that starts with '-' was
            # parsed as a FLAG: '--help' printed usage and exited before
            # registering, '--task-file=/etc/x' ran a file as the task —
            # and the API had already answered 201 (review chat-security-6).
            cmd += ["--", task]
        else:
            shell_cmd = (_body_str(body, "cmd")
                         or _body_str(body, "command")).strip()
            if not shell_cmd:
                raise HTTPException(status_code=400,
                                    detail="job sessions need a cmd")
            title = given_title or body.get("_preset_title") or shell_cmd[:80]
            model = ""
            pack_label = ""
            max_iter = None
            # Equivalent in power to the stack's existing `bash` tool, and
            # gated by the same class of credential (an enrolled device key,
            # or proof of being on the box).
            cmd = ["/bin/bash", "-lc", shell_cmd]
        # The WHOLE argv (clipped by the writers below), not the first six
        # words: the flags that decide what an agent may do — --session-id,
        # --steer, --max-iter, --model — all sort after the sixth token.
        display = (" ".join(shlex.quote(c) for c in cmd) if kind == "agent"
                   else cmd[2])
        return {"kind": kind, "session_id": session_id, "workdir": workdir,
                "transcript": transcript, "title": title,
                "given_title": given_title, "model": model or None,
                "max_iter": max_iter, "cmd": cmd, "argv": list(cmd),
                "display": display, "meta_in": meta_in,
                "pack": pack_label or None}

    def plan_digest(plan: dict) -> str:
        """sha256 of what a plan RUNS, minus its per-start values: the argv
        with the session id and transcript path replaced by placeholders,
        plus kind, workdir and title."""
        sid, log = plan["session_id"], plan["transcript"]
        argv = ["<session-id>" if a == sid else "<log-file>" if a == log
                else a for a in plan["argv"]]
        blob = json.dumps({"kind": plan["kind"], "workdir": plan["workdir"],
                           "title": plan["title"], "argv": argv},
                          sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    @app.post("/api/chat/sessions")
    async def create_session(request: Request):
        with audited("POST /api/chat/sessions", request=request) as ctx:
            with _inflight(metrics_lock, gauges):
                principal = read_gate(request)
                ctx["principal"] = principal
                principal = write_gate(request, principal)
                ctx["principal"] = principal
                body = await _json_body(request)
                plan = plan_session(body)
                if body.get("dry_run") is True:
                    # What WOULD run — argv, workdir, title — and nothing
                    # spawned. Same gate as the real thing, so the confirm
                    # dialog cannot be used to learn more than a start could.
                    ctx["extra"] = {"dry_run": True, "kind": plan["kind"]}
                    return {"dry_run": True, "kind": plan["kind"],
                            "argv": plan["argv"], "display": plan["display"],
                            "workdir": plan["workdir"], "title": plan["title"],
                            "plan_sha256": plan_digest(plan),
                            "pack": plan.get("pack"),
                            "wrapper": ("scripts/job.sh __supervise"
                                        if plan["kind"] == "job" else None)}
                confirmed = body.get("confirm_sha256")
                if confirmed is not None and confirmed != plan_digest(plan):
                    # The operator approved one command; the rig would now run
                    # another (a preset edited on disk, a workdir renamed…).
                    raise HTTPException(
                        status_code=409,
                        detail="what would run changed since you reviewed it "
                               "— review again")
                return await spawn_planned(
                    plan, principal, ctx,
                    preset=_body_str(body, "preset") or None)

    async def spawn_planned(plan: dict, principal: dict, ctx: dict, *,
                            preset: str | None = None,
                            server_meta: dict | None = None,
                            display: str | None = None,
                            env_more: dict | None = None):
        """Spawn a validated plan and answer 201: the second half of
        POST /api/chat/sessions, shared with POST …/continue.

        `server_meta` is provenance only this server writes (Continue's chain
        linkage); it lands over the caller's meta. `display` replaces the
        argv text recorded in the ledger's meta.command and the audit row
        (Continue's argv carries the operator's message and the digest,
        neither of which may reach the audit log). `env_more` is added to
        an agent's environment last (Continue's gate target, D9: the remote
        gate's key and endpoint); it never reaches argv, meta or audit."""
        kind = plan["kind"]
        session_id = plan["session_id"]
        workdir = plan["workdir"]
        transcript = plan["transcript"]
        title = plan["title"]
        model = plan["model"]
        cmd = plan["cmd"]
        display = plan["display"] if display is None else display
        meta_in = plan["meta_in"]
        # 0700 when we are the one creating it (an existing
        # directory's mode is the operator's call, not ours).
        os.makedirs(_log_dir(), mode=0o700, exist_ok=True)

        # The session's own id, for anything it runs (an artifact it
        # publishes can link back here — F-C5), and a scrubbed env.
        env_extra = {"OPENBEAST_SESSION_ID": session_id}
        if kind == "job":
            # [review chat-lifecycle-api-job-restart-lost] An API job
            # runs under job.sh's SUPERVISOR, not bare. Bare, this
            # server was its only ledger writer — the Popen and the
            # reaper live in memory — so a job that outlived a
            # chat_server restart (the watchdog, update.sh, a crash)
            # finished with exit 0 and was filed `lost`, and a stop's
            # pending SIGKILL died with the escalation thread. The
            # supervisor registers the job itself, writes
            # done/failed/stopped whether or not we are alive, and
            # does its own TERM-then-KILL on a stop. `display` and
            # the audit row keep the command as asked.
            # Through /bin/bash rather than the exec bit, which a
            # copied or re-cloned tree can lose.
            run = ["/bin/bash", JOB_SH_PATH, "__supervise", session_id,
                   transcript, title, workdir, "--"] + cmd
        else:
            run = cmd
        try:
            # Fresh session => pgid == pid, so stop/escalation can
            # signal this session's group — the supervisor and every
            # child that has not detached into its OWN session —
            # rather than orphaning them. Not literally "the whole
            # tree": a descendant that calls setsid (evals/run_eval.py
            # does, deliberately, so a task timeout can kill one agent
            # group) is outside this group and must reap itself on
            # SIGTERM. Out of the stack's unit (see scope_prefix).
            # to_thread: the FIRST call probes systemd-run (up to
            # 10 s on a box with a broken user bus), and this handler
            # runs ON the event loop — blocking here stalls every SSE
            # stream and /api/chat/health, which the watchdog reads
            # as "down". main() also warms it at start.
            run = await asyncio.to_thread(scope_prefix) + run
            # 0600 FIRST: the runner and the supervisor both append
            # with the umask, and a transcript holds tool output, file
            # contents and fetched pages. An append-open keeps it.
            _create_private(transcript)
            if kind == "agent":
                # The runner needs its inference key; nothing else
                # secret. It scrubs its own tools' env again.
                # OPENBEAST_AGENT_MAX_TOKENS is no secret (a turn
                # cap); the scrub drops it only because its name
                # holds "TOKEN", and AGENT_PROFILE delivers it as env.
                env = child_env(dict(env_extra, **(env_more or {})),
                                keep=AGENT_CHILD_KEEP)
            else:
                env = child_env(env_extra)
            proc = subprocess.Popen(
                run, cwd=workdir, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True, env=env)
        except Exception as e:
            raise HTTPException(status_code=500,
                                detail=f"spawn failed: {e}")

        # RESERVED KEYS ARE STRIPPED, not merged. `meta` is a
        # free-form caller field that lands in the ledger's meta
        # namespace — where `pid_start` is the process-identity PROOF
        # that stops a recycled pid from making a dead session look
        # alive, and `cursor` is the steering inbox position.
        # sessions.register() only *setdefault*s pid_start, so a
        # caller-supplied `{"meta": {"pid_start": 1}}` won, _alive()
        # then compared 1 against the real /proc start time, and the
        # record reconciled to `lost` while the command ran on:
        # /stop answered "already finished" and never signalled,
        # /send 409'd, and the SSE stream closed — for the whole
        # duration of a 19-hour job. Review of v1.4.0.
        # `pack` is provenance only this server may write: which
        # awareness pack (lang@sha8) the agent was started with. So is
        # Continue's chain linkage (CHAIN_META): a caller who could write
        # it could point a later Continue at any session's transcript.
        meta = {k: v for k, v in (meta_in or {}).items()
                if k not in RESERVED_META and k != "pack"
                and k not in CHAIN_META}
        meta.update({"started_by": principal.get("login"),
                     "device": principal.get("device"),
                     "command": display[:500]})
        meta.update({k: v for k, v in (server_meta or {}).items()
                     if k not in RESERVED_META})
        if plan.get("pack"):
            meta["pack"] = plan["pack"]
            print(f"[beast-lang] chat session {session_id}: agent gets "
                  f"the awareness pack {plan['pack']}",
                  file=sys.stderr, flush=True)

        # E4 — ONE WRITER PER RECORD. The child registers this id
        # itself: the runner (we passed --session-id) or the job
        # supervisor. register()ing it here too is a full overwrite
        # racing a full overwrite, which loses started_by/device/
        # command at random AND resets a runner's consumed-message
        # cursor. Wait for its record, then merge ours in.
        fallback = {"kind": kind, "title": title, "workdir": workdir,
                    "model": model, "transcript": transcript,
                    "meta": meta}
        start_reaper(session_id, proc, annotate=meta,
                     fields={"title": plan["given_title"]},
                     fallback=fallback)
        # Answer once the child's own record exists (bounded), so a
        # console that routes straight to #/s/<id> finds it — the
        # same promise `job.sh run` makes before it prints an id.
        deadline = time.monotonic() + REGISTER_WAIT_S
        while (time.monotonic() < deadline
               and read_record_raw(session_id) is None
               and proc.poll() is None):
            await asyncio.sleep(0.05)
        # Our provenance (started_by / device / command, the title)
        # is merged by the reaper thread, which can land AFTER this
        # 201 on a slow box: a client reading the session right away
        # saw it without started_by (reproduced on the CI runner).
        # Merge it here too, before answering. touch() merges, so the
        # reaper's second merge is harmless.
        if read_record_raw(session_id) is not None:
            await asyncio.to_thread(
                annotate_when_registered, session_id, meta,
                timeout=0.0, proc=proc,
                fields={"title": plan["given_title"]})
        rec = sessions.get(session_id) or {
            "id": session_id, "kind": kind, "title": title,
            "pid": proc.pid, "pgid": proc.pid, "state": "running",
            "workdir": workdir, "model": model,
            "transcript": transcript,
            "inbox": _inbox_path(session_id), "meta": meta,
        }
        ctx["session"] = session_id
        # The command is the one action the scope system gates, so it
        # is the one thing this row must carry. Hash + workdir too:
        # the hash survives truncation and proves the exact bytes.
        ctx["extra"] = {
            "kind": kind, "pid": proc.pid, "workdir": workdir,
            "preset": preset,
            "command": display[:500],
            "pack": plan.get("pack"),
            "command_sha256": hashlib.sha256(
                display.encode("utf-8", "replace")).hexdigest(),
        }
        with metrics_lock:
            counters[("sessions", kind)] += 1
        return JSONResponse(status_code=201, content={
            "session": rec or {"id": session_id},
            "events": f"/api/chat/sessions/{session_id}/events",
        })

    # -- continue a finished agent (beast-den M0) ---------------------------

    def continue_display(plan: dict, message: str, digest: str) -> str:
        """The argv as text with the operator's message and the digest
        replaced by placeholders: what the ledger's meta.command and the
        audit row carry. Message text never reaches the audit log (the /send
        rule), and a 64 KiB digest is not a command line anyone can read."""
        argv = plan["argv"]
        msg_tag = (f"<message sha256="
                   f"{hashlib.sha256(message.encode('utf-8')).hexdigest()[:12]}>")
        dig_tag = (f"<digest sha256="
                   f"{hashlib.sha256(digest.encode('utf-8')).hexdigest()[:12]}>")
        out = []
        for i, a in enumerate(argv):
            if i > 0 and argv[i - 1] == "--context" and a == digest:
                out.append(dig_tag)
            elif i == len(argv) - 1 and i > 0 and argv[i - 1] == "--":
                out.append(msg_tag)
            else:
                out.append(shlex.quote(a))
        return " ".join(out)

    # Mounted only with BEAST_DEN=true (below): with the den off the route
    # does not exist and answers 404 like any unknown path.
    async def continue_session(request: Request, session_id: str):
        """A follow-up turn for a FINISHED agent session: a new agent session
        whose task is the operator's message and whose context is a digest
        of the chain so far (agents/chat_continue.py). Same write gate,
        dry run and confirm_sha256 as POST /api/chat/sessions."""
        with audited("POST /continue", session_id, request=request) as ctx:
            with _inflight(metrics_lock, gauges):
                principal = read_gate(request)
                ctx["principal"] = principal
                principal = write_gate(request, principal)
                ctx["principal"] = principal
                # The eval lock. beast-chat inside an eval environment must
                # never give a measured agent a second turn.
                marker = chat_continue.eval_marker()
                if marker:
                    raise HTTPException(
                        status_code=409,
                        detail=f"{marker} is set in beast-chat's environment "
                               f"— Continue is refused inside an eval run")
                # D8: an eval arm on this host holds eval-arm.lock; a second
                # agent turn would share its CPU, memory and endpoint.
                lock = await asyncio.to_thread(chat_continue.eval_lock_reason, run_dir)
                if lock:
                    raise HTTPException(
                        status_code=409,
                        detail=f"an eval arm is running (eval-arm.lock: {lock}) "
                               f"— Continue waits until it ends")
                body = await _json_body(request)
                message = _body_str(body, "message") or _body_str(body, "text")
                message = message.strip()
                if not message:
                    raise HTTPException(status_code=400,
                                        detail="empty message")
                if len(message.encode("utf-8")) > MAX_MESSAGE_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"message too long — a follow-up is at most "
                               f"{MAX_MESSAGE_BYTES // 1024} KiB")
                rec = await asyncio.to_thread(load_session, session_id)
                if (rec.get("kind") or "agent") != "agent":
                    raise HTTPException(
                        status_code=409,
                        detail="only an agent session can be continued — "
                               "start a new job instead")
                if rec.get("state") not in TERMINAL_STATES:
                    raise HTTPException(
                        status_code=409,
                        detail=f"session is {rec.get('state')} — use Send; "
                               f"Continue is for a finished session")
                roots = (sessions.SESSIONS_DIR, _log_dir(), LOG_DIR)
                source_log = rec.get("transcript") or ""
                if source_log and not chat_continue.within_roots(source_log,
                                                                 roots):
                    # Checked BEFORE anything is opened: the record's path is
                    # whatever the registering process said.
                    raise HTTPException(
                        status_code=409,
                        detail="the session's transcript is outside the "
                               "ledger and log directories — not read")
                # D9: where the follow-up runs (DEN_CONTINUE_TARGET, or the
                # request's `target`): this host's endpoint, or a remote gate.
                try:
                    target = chat_continue.continue_target(
                        _body_str(body, "target").strip() or None)
                except chat_continue.Refusal as e:
                    raise HTTPException(status_code=e.status, detail=e.detail)
                chain, left_out = chat_continue.walk_chain(rec, sessions.get)
                digest, dinfo = await asyncio.to_thread(
                    chat_continue.build_digest, chain, roots,
                    scrub=scrub_secrets, earlier_left_out=left_out)
                link = chat_continue.chain_meta(rec)
                plan_body = {"kind": "agent", "task": message,
                             "context": digest,
                             "workdir": (_body_str(body, "workdir").strip()
                                         or rec.get("workdir") or "")}
                for key in ("model", "title"):
                    value = _body_str(body, key).strip()
                    if value:
                        plan_body[key] = value
                if body.get("max_iter") not in (None, ""):
                    plan_body["max_iter"] = body.get("max_iter")
                if target["target"] == "gate":
                    plan_body["base_url"] = target["base_url"]
                    if target.get("model") and "model" not in plan_body:
                        plan_body["model"] = target["model"]
                # The digest (earlier transcripts: file contents, tool
                # output) goes to the runner through a 0600 file, not argv.
                # The message stays the task positional (runner.py is
                # era-locked); docs/BEAST_DEN.md says so.
                plan = plan_session(plan_body, context_via_file=True)
                display = continue_display(plan, message, digest)
                facts = {
                    "continued_from": link["continued_from"],
                    "chain_root": link["chain_root"],
                    "chain_turn": link["chain_turn"],
                    "digest_bytes": dinfo["bytes"],
                    "digest_sha256": dinfo["sha256"],
                    "message_sha256": hashlib.sha256(
                        message.encode("utf-8")).hexdigest(),
                    "message_len": len(message),
                    "target": target["target"],
                }
                if body.get("dry_run") is True:
                    ctx["extra"] = {"dry_run": True, **facts}
                    return {"dry_run": True, "kind": "agent",
                            "argv": plan["argv"], "display": display,
                            "workdir": plan["workdir"], "title": plan["title"],
                            "plan_sha256": plan_digest(plan),
                            "pack": plan.get("pack"),
                            "digest_sessions": dinfo["sessions"],
                            "digest_truncated": dinfo["truncated"],
                            "target": target["target"],
                            "target_url": target.get("base_url"),
                            "target_profile": target.get("profile"),
                            **{k: facts[k] for k in (
                                "continued_from", "chain_root", "chain_turn",
                                "digest_bytes", "digest_sha256")}}
                confirmed = body.get("confirm_sha256")
                if confirmed is not None and confirmed != plan_digest(plan):
                    raise HTTPException(
                        status_code=409,
                        detail="what would run changed since you reviewed it "
                               "— review again")
                resp = await spawn_planned(plan, principal, ctx,
                                           server_meta=link, display=display,
                                           env_more=target.get("env"))
                # The row is about the session the route names; the new one
                # rides beside it.
                ctx["extra"].update(facts, new_session=ctx["session"])
                ctx["session"] = session_id
                return resp

    if den_on:
        app.post("/api/chat/sessions/{session_id}/continue")(continue_session)


def _flow_routes(app: FastAPI, s: _ChatShared) -> None:
    """Pause, resume and export of an existing session."""
    audited = s.audited
    counters = s.counters
    gauges = s.gauges
    load_session = s.load_session
    metrics_lock = s.metrics_lock
    operators = s.operators
    read_gate = s.read_gate
    steer_op = s.steer_op
    write_gate = s.write_gate

    # -- pause / resume (feature F-C2) -------------------------------------

    async def flow_op(request: Request, session_id: str, op: str):
        route = f"POST /{op}"
        with audited(route, session_id, request=request) as ctx:
            with _inflight(metrics_lock, gauges):
                principal = read_gate(request)
                ctx["principal"] = principal
                principal = write_gate(request, principal)
                ctx["principal"] = principal
                rec = await asyncio.to_thread(load_session, session_id)
                if rec.get("state") in TERMINAL_STATES:
                    raise HTTPException(
                        status_code=409,
                        detail=f"session is {rec.get('state')} — there is "
                               f"nothing left to {op}")
                if (rec.get("kind") or "agent") != "agent":
                    # Same reason /send refuses: only agents/runner.py reads
                    # an inbox. A job's shell has no turn boundary to pause at.
                    raise HTTPException(
                        status_code=409,
                        detail=f"jobs cannot {op} — only an agent reads an "
                               f"inbox; Stop is the only action for a job")
                op_id = uuid.uuid4().hex[:12]
                # agents/runner.py _apply_steer_ops understands exactly these
                # op names; while paused it keeps polling the inbox, which is
                # how a resume reaches it.
                if not sessions.append_op(session_id,
                                          steer_op(op, op_id, principal)):
                    raise HTTPException(
                        status_code=503,
                        detail=f"could not write to the session inbox — the "
                               f"{op} was NOT queued (check disk space)")
                ctx["extra"] = {"op": op, "op_id": op_id}
                with metrics_lock:
                    counters[("ops", op)] += 1
                return {"queued": True, "op": op, "op_id": op_id,
                        "session": session_id, "delivery": "next_turn",
                        "detail": (f"{op} queued — takes effect at the "
                                   f"agent's next turn boundary")}

    @app.post("/api/chat/sessions/{session_id}/pause")
    async def pause(request: Request, session_id: str):
        return await flow_op(request, session_id, "pause")

    @app.post("/api/chat/sessions/{session_id}/resume")
    async def resume(request: Request, session_id: str):
        return await flow_op(request, session_id, "resume")

    # -- export as an artifact (feature F-C6) ------------------------------

    @app.post("/api/chat/sessions/{session_id}/export")
    async def export(request: Request, session_id: str):
        with audited("POST /export", session_id, request=request) as ctx:
            with _inflight(metrics_lock, gauges):
                principal = read_gate(request)
                ctx["principal"] = principal
                principal = write_gate(request, principal)
                ctx["principal"] = principal
                rec = await asyncio.to_thread(load_session, session_id)
                try:
                    out = await asyncio.to_thread(
                        publish_export, rec,
                        export_owner_login(principal, operators.allows))
                except ExportError as e:
                    raise HTTPException(status_code=e.status, detail=e.detail)
                ctx["extra"] = {"artifact": out.get("id"),
                                "version": out.get("version"),
                                "bytes": out.get("bytes_html")}
                return {"url": out.get("url"), "id": out.get("id"),
                        "version": out.get("version"), "visibility": "private",
                        "session": session_id}


def _sheet_routes(app: FastAPI, s: _ChatShared) -> None:
    """The new-session sheet and status strip: presets, models, the rig
    strip and the notification test."""
    audited = s.audited
    gauges = s.gauges
    lease_path = s.lease_path
    metrics_lock = s.metrics_lock
    notifier = s.notifier
    presets_path = s.presets_path
    read_gate = s.read_gate
    write_gate = s.write_gate

    # -- new-session sheet helpers (feature F-C1) --------------------------

    @app.get("/api/chat/presets")
    def presets(request: Request):
        with audited("GET /api/chat/presets", request=request) as ctx:
            ctx["principal"] = read_gate(request)
            rows, problem = load_presets(presets_path)
            # A read route: the phone starts a preset by NAME, so the command
            # shown here is for the eye only — never a credential (review).
            rows = [{**r, "cmd": scrub_secrets(r.get("cmd") or "")}
                    if isinstance(r, dict) else r for r in rows]
            return {"presets": rows, "path": presets_path,
                    **({"problem": problem} if problem else {})}

    @app.get("/api/chat/models")
    async def models(request: Request):
        with audited("GET /api/chat/models", request=request) as ctx:
            ctx["principal"] = read_gate(request)
            doc = await asyncio.to_thread(fetch_slot)
            model = (doc.get("model") or {}) if isinstance(doc, dict) else {}
            mid = model.get("id") if isinstance(model, dict) else None
            return {"models": [mid] if mid else [], "default": mid,
                    "source": "beast-slot" if doc else None}

    def fetch_slot() -> dict:
        import urllib.request
        url = (os.environ.get("OPENBEAST_CHAT_SLOT_URL") or "").strip() or \
            f"http://127.0.0.1:{_int_or_zero(os.environ.get('DASHBOARD_PORT')) or 3002}/api/slot"
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                doc = json.loads(r.read(256 * 1024) or b"{}")
                return doc if isinstance(doc, dict) else {}
        except Exception:
            return {}

    # -- rig status strip (feature F-C7) -----------------------------------

    rig_cache = {"at": 0.0, "llama": None}

    @app.get("/api/chat/rig")
    async def rig(request: Request):
        with audited("GET /api/chat/rig", request=request) as ctx:
            ctx["principal"] = read_gate(request)
            now = time.monotonic()
            base = inference_base_url()
            if rig_cache["llama"] is None or now - rig_cache["at"] > 5.0:
                rig_cache["llama"] = await asyncio.to_thread(
                    probe_http, base + "/health")
                rig_cache["at"] = now
            try:
                # Off the loop: list_sessions reads and reconciles every
                # ledger record, every 15 s per open console.
                running = len(await asyncio.to_thread(
                    sessions.list_sessions, state="running", limit=1000))
            except Exception:
                running = -1
            host = base.split("//", 1)[-1].split("/", 1)[0].rsplit("@", 1)[-1]
            return {"gpu": gpu_lease_status(lease_path),
                    "llama": {"up": bool(rig_cache["llama"]), "host": host},
                    "running": running, "notify": notifier is not None}

    # -- notifications (feature F-C4) --------------------------------------

    @app.post("/api/chat/notify/test")
    async def notify_test(request: Request):
        with audited("POST /notify/test", request=request) as ctx:
            with _inflight(metrics_lock, gauges):
                principal = read_gate(request)
                ctx["principal"] = principal
                principal = write_gate(request, principal)
                ctx["principal"] = principal
                if notifier is None:
                    raise HTTPException(
                        status_code=409,
                        detail="notifications are off — set CHAT_NOTIFY_URL "
                               "(an ntfy topic URL) and restart")
                # link() may ask `tailscale serve status`: off the event loop.
                click = await asyncio.to_thread(notifier.link)
                ok = await asyncio.to_thread(
                    notifier.send, title="beast-chat: test notification",
                    body="If you can read this, session alerts will reach you.",
                    click=click, tags="bell")
                ctx["extra"] = {"sent": ok}
                if not ok:
                    raise HTTPException(status_code=502,
                                        detail="the notification service did "
                                               "not accept it — check "
                                               "CHAT_NOTIFY_URL and the token")
                return {"sent": True}


def _ops_routes(app: FastAPI, s: _ChatShared) -> None:
    """Health (the one ungated route) and metrics."""
    counters = s.counters
    den_on = s.den_on
    gauges = s.gauges
    metrics_lock = s.metrics_lock
    notifier = s.notifier
    operators = s.operators
    port = s.port
    read_gate = s.read_gate
    registry = s.registry

    # -- repo conventions --------------------------------------------------

    @app.get("/api/chat/health")
    def health(request: Request):
        # The ONE ungated route, because start.sh / healthcheck.sh probe it
        # from the box with no credential to learn the process is alive. To
        # an unidentified caller that is all it says: liveness. Session
        # counts, the ledger path and the auth posture are a map of the rig
        # and need a read credential like everything else.
        try:
            principal = read_gate(request)
        except HTTPException:
            return {"status": "ok"}
        try:
            # ONE ledger scan (it reads and reconciles every record): the
            # running count is a filter over the same rows, not a second scan.
            # (list_sessions reads the whole ledger whatever `limit` says, so
            # no limit here costs nothing and keeps the old counts exact.)
            rows = sessions.list_sessions()
            live = min(1000, sum(1 for r in rows if r.get("state") == "running"))
            total = min(1000, len(rows))
        except Exception:
            live, total = -1, -1
        return {
            "status": "ok",
            "port": port,
            "sessions_dir": sessions.SESSIONS_DIR,
            "running": live,
            "sessions": total,
            "reads": "operators" if operators.configured else "any-identified",
            # Who may ASSERT a login: "loopback" means any process sharing
            # the host's network namespace, host-network containers included
            # (doctor warns when one is running).
            "login_from": login_source(),
            "devices": registry.configured,
            "streams": max(0, gauges.get("sse_open", 0)),
            "login": principal.get("login"),
            "notify": notifier is not None,
            # Only with the den on, so the answer with it off is unchanged:
            # the console shows its Continue button on this.
            **({"continue": True} if den_on else {}),
        }

    @app.get("/api/chat/metrics", response_class=PlainTextResponse)
    def metrics(request: Request):
        # Route names, outcome counts and live attachment counts are an
        # operational map of this box. Read credential required, and 404 —
        # not 403 — to everyone else.
        read_gate(request)
        lines = [
            "# HELP openbeast_chat_requests_total Requests by route/outcome",
            "# TYPE openbeast_chat_requests_total counter",
        ]
        with metrics_lock:
            for (route, outcome), n in sorted(counters.items()):
                lines.append(f'openbeast_chat_requests_total{{route="{route}",'
                             f'outcome="{outcome}"}} {n}')
            lines += [
                "# HELP openbeast_chat_streams_open Live SSE attachments",
                "# TYPE openbeast_chat_streams_open gauge",
                f"openbeast_chat_streams_open {max(0, gauges.get('sse_open', 0))}",
                "# HELP openbeast_chat_inflight Non-stream requests in flight",
                "# TYPE openbeast_chat_inflight gauge",
                f"openbeast_chat_inflight {max(0, gauges.get('inflight', 0))}",
            ]
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def _inflight(lock, gauges):
    """In-flight accounting for real requests only. SSE never enters here."""
    with lock:
        gauges["inflight"] += 1
    try:
        yield
    finally:
        with lock:
            gauges["inflight"] -= 1


def _write_context_file(text: str) -> str:
    """A runner --context-file for `text`: 0600, in the 0700 log directory,
    content-addressed (continue-<sha24>.txt), so a Continue dry run and its
    start plan the same argv and plan_sha256. Never host-<sha24>.md: the
    runner hash-checks that name as an eval pack (_PACK_NAME_RE)."""
    data = text.encode("utf-8")
    d = _log_dir()
    os.makedirs(d, mode=0o700, exist_ok=True)
    path = os.path.join(
        d, f"continue-{hashlib.sha256(data).hexdigest()[:24]}.txt")
    try:
        with open(path, "rb") as f:
            if f.read(len(data) + 1) == data:
                return path
    except OSError:
        pass
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".continue-")   # 0600
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def _create_private(path: str) -> None:
    """Create `path` empty and 0600 if absent; tighten it to 0600 if not."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.fchmod(fd, 0o600)
    except OSError:
        pass
    finally:
        os.close(fd)


def _body_str(body: dict, key: str, default: str = "") -> str:
    """A string field, or 400. Explicit types: a list where a string belongs
    used to reach shlex/Popen and 500 from deep inside the spawn."""
    value = body.get(key, None)
    if value is None:
        return default
    if not isinstance(value, str):
        raise HTTPException(status_code=400,
                            detail=f"'{key}' must be a string")
    return value


def _body_int(body: dict, key: str, default: int, *, lo: int, hi: int) -> int:
    """An integer field, CLAMPED to [lo, hi].

    `max_iter: "abc"` used to raise ValueError inside the handler and answer
    500; `max_iter: -5` was accepted verbatim and handed to the runner, where
    a negative budget means the loop never runs. Junk is a 400, an
    out-of-range number is clamped (a phone typing 100000 wants "lots", not
    an error).
    """
    value = body.get(key, None)
    if value is None or value == "":
        return default
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise HTTPException(status_code=400,
                            detail=f"'{key}' must be an integer")
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise HTTPException(status_code=400,
                            detail=f"'{key}' must be an integer")
    return max(lo, min(hi, number))


async def _json_body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="body must be JSON")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="body must be a JSON object")
    return body


def _inbox_path(session_id: str) -> str | None:
    try:
        return sessions.inbox_path(session_id)
    except Exception:
        return None


#: The header line scripts/job.sh writes into every job transcript: the
#: command verbatim, so an inline `HF_TOKEN=hf_… ./quantize.sh` sat on line
#: 3 of what every reader streams.
JOB_COMMAND_PREFIX = "--- command: "


#: How far into a job transcript the header block is looked for.
JOB_HEADER_WINDOW = 256 * 1024


def _job_header_end(path: str):
    """Byte offset just past the `---` line that closes job.sh's header
    block (job/workdir/command lines, then `---`), or 0 when the transcript
    has no such header in its first JOB_HEADER_WINDOW bytes, or None when
    the block is still being written (ask again later).

    A command typed into the console's textarea can span lines, and job.sh
    echoes it verbatim: only its FIRST line starts with `--- command: `, so
    a prefix test alone left `export HF_TOKEN=…` on line two unscrubbed."""
    try:
        with _open_transcript(path) as f:
            buf = f.read(JOB_HEADER_WINDOW)
    except OSError:
        return 0
    prefix = JOB_COMMAND_PREFIX.encode()
    at = 0 if buf.startswith(prefix) else buf.find(b"\n" + prefix)
    if at < 0:
        return 0
    end = buf.find(b"\n---\n", at + 1)
    if end < 0:
        return None if len(buf) < JOB_HEADER_WINDOW else 0
    return end + len(b"\n---\n")


def job_reader_line(line: str, end: int = 0, header_end: int = 0) -> str:
    """A job transcript line as a READ-tier caller may see it. Only the
    command header is scrubbed — the `--- command: ` line and, given the
    header block's end (_job_header_end), every line that ends inside it:
    scrub_secrets walks the environment on every call, and running it over
    every line of a 256 KiB replay would cost the event loop for output the
    model never typed. The program's own output passes through as the
    agent's does (the export scrubs everything)."""
    if line.startswith(JOB_COMMAND_PREFIX) or (end and end <= header_end):
        return scrub_secrets(line)
    return line


def _preview_line(line: str, kind) -> str:
    """The list card's one-line preview. An agent's transcript is runner
    JSONL, so its raw last line read `{"type": "assistant", "content": …` on
    the phone; show the event's text (or its type) instead. Jobs are plain
    text and pass through, the command header scrubbed (job_reader_line)."""
    if kind != "agent":
        return job_reader_line(line)
    if not line.startswith("{"):
        return line
    try:
        ev = json.loads(line)
    except ValueError:
        return line          # a clipped tail line — better raw than nothing
    if not isinstance(ev, dict):
        return line
    etype = str(ev.get("type") or "")
    for field in ("content", "summary", "error", "task", "message"):
        value = ev.get(field)
        if isinstance(value, str) and value.strip():
            text = " ".join(value.split())
            if etype in ("error", "done"):
                text = f"{etype}: {text}"
            return text[:500]
    if etype == "tool_call" and ev.get("name"):
        return f"tool: {ev['name']}"
    if etype == "max_iterations":
        return f"stopped at the iteration cap ({ev.get('iterations')})"
    if etype == "iteration" and ev.get("number") is not None:
        return f"step {ev['number']}"
    return f"[{etype}]" if etype else line


def _tail_line(path: str, window: int = 8192) -> str:
    """Last non-empty line, read from the tail — a transcript can be large and
    the session LIST renders one of these per row."""
    try:
        with _open_transcript(path) as f:
            size = os.fstat(f.fileno()).st_size
            f.seek(max(0, size - window))
            chunk = f.read(window)
    except OSError:
        return ""
    for raw in reversed(chunk.split(b"\n")):
        text = raw.decode("utf-8", "replace").strip()
        if text:
            return text[:500]
    return ""


# How long uvicorn waits for open connections on SIGTERM before cancelling
# them. Without a bound the wait is FOREVER, and an SSE stream is a connection
# that never finishes on its own: measured, a server with one phone attached
# ignored stop.sh's SIGTERM indefinitely (it had already closed its listener,
# so the next start bound the port and the old process lingered, still
# streaming to that phone from a stack that was "stopped"). Cancelling the
# stream ends the response; the console's EventSource reconnects by itself and
# resumes from its last offset against whatever is serving then.
GRACEFUL_SHUTDOWN_S = 5


def _prune_ledger_soon(days: int = 30) -> None:
    """sessions.prune() existed and nothing ever called it, so the ledger grew
    by one record per agent or job forever — and every console list request
    reads and reconciles every record. Once per start, off the startup path,
    and never allowed to matter if it fails."""
    def run():
        with contextlib.suppress(Exception):
            # keep_logs: a scripts/job.sh job's <id>.log is its ONLY output.
            # An automatic sweep may forget the index entry; it may not
            # destroy the work.
            sessions.prune(days, keep_logs=True)
    threading.Thread(target=run, name="chat-prune", daemon=True).start()


def _uvicorn_config(app, host: str, port: int):
    """The uvicorn.Config main() serves with — separate so tests load it.

    proxy_headers=False is load-bearing. uvicorn's default trusts
    X-Forwarded-For from 127.0.0.1 and rewrites request.client to it, and
    `tailscale serve` — which dials us from 127.0.0.1 — always sends
    X-Forwarded-For: <tailnet IP>. The app would then see a 100.x peer,
    _peer_is_loopback() would drop Tailscale-User-Login, and every phone on
    the tailnet would get 404 from the console. The auth peer must be the
    real socket peer; nothing here reads the forwarded address.
    """
    import uvicorn
    return uvicorn.Config(app, host=host, port=port, log_level="warning",
                          timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S,
                          proxy_headers=False, forwarded_allow_ips="")


def _harden_process() -> bool:
    """Make beast-chat non-dumpable (tools.harden_process, PR_SET_DUMPABLE=0).

    child_env() keeps CHAT_NOTIFY_URL and the other secrets out of every
    agent and job this server spawns, but that scrub only holds together
    with this. Otherwise a same-uid process (a spawned agent's model-authored
    bash) reads them straight back from /proc/<this pid>/environ. The tool
    server, mcp_server and runner already do this; beast-chat did not.
    """
    from tools import harden_process
    return harden_process()


def main() -> None:
    """Bind the port FIRST, then build the app (which mints the token).

    create_app() rewrites .run/chat-local.token. Built before the bind, a
    second start that was about to fail on a busy port had already replaced
    the LIVE server's token with one nobody honours — the same defect
    agents/artifact_server.py fixed as D18, left open here.
    """
    import socket
    import uvicorn
    _harden_process()
    host = os.environ.get("OPENBEAST_CHAT_BIND", "127.0.0.1")
    port = obconf.env_int("OPENBEAST_CHAT_PORT", DEFAULT_PORT, lo=1, hi=65535)
    if not _bind_is_loopback(host):
        # Not refused: an enrolled device key is a real credential from any
        # peer. But the published path is `tailscale serve` → 127.0.0.1, and
        # off-box callers can no longer read with a login header alone.
        print(f"WARNING: OPENBEAST_CHAT_BIND={host} is not loopback. "
              f"Tailscale-User-Login is honoured only from 127.0.0.1 (the "
              f"`tailscale serve` path); callers on {host} need an enrolled "
              f"chat-scoped device key.", file=sys.stderr)
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    # IPv4 FIRST. For a NAME, [0] is whatever the resolver lists first —
    # `localhost` gives ::1 on most boxes — and every health probe in this
    # repo speaks to 127.0.0.1, so a v6-only listener is a restart loop.
    infos.sort(key=lambda i: i[0] != socket.AF_INET)
    family, stype, proto, _, addr = infos[0]
    sock = socket.socket(family, stype, proto)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(addr)
        sock.listen(128)
    except OSError as e:
        sock.close()
        print(f"ERROR: cannot bind {host}:{port} ({e}) — another beast-chat "
              f"is probably already running. Its locality token has been "
              f"left alone.", file=sys.stderr)
        raise SystemExit(1)
    sockets = [sock]
    unix_path = (os.environ.get("OPENBEAST_CHAT_SOCKET") or "").strip()
    if unix_path:
        try:
            sockets.append(_unix_listener(unix_path))
        except OSError as e:
            sock.close()
            print(f"ERROR: cannot bind the login socket {unix_path} ({e})",
                  file=sys.stderr)
            raise SystemExit(1)
    if login_source() == "unix" and not unix_path:
        print("WARNING: OPENBEAST_CHAT_LOGIN_FROM=unix but OPENBEAST_CHAT_SOCKET "
              "is unset — no connection can present a tailnet login; only "
              "device keys and the locality token will work.", file=sys.stderr)
    app = create_app()
    _prune_ledger_soon()
    if app.state.notifier is not None:
        try:
            period = max(1.0, float(os.environ.get("OPENBEAST_CHAT_NOTIFY_PERIOD_S")
                                    or 5))
        except ValueError:
            period = 5.0
        threading.Thread(target=app.state.notifier.run_forever,
                         args=(period, threading.Event()),
                         name="chat-notify", daemon=True).start()
    # PNG icons are rasterised once, off the request path.
    threading.Thread(target=lambda: [icon_png(n) for n in _ICON_SIZES],
                     name="chat-icons", daemon=True).start()
    # Warm the systemd-scope probe off the request path (see scope_prefix).
    threading.Thread(target=scope_prefix, name="chat-scope-probe",
                     daemon=True).start()
    # beast-den: the one permanent watcher (status, push, probe replies).
    if app.state.den is not None:
        app.state.den.start()
    print(f"OpenBeast beast-chat on {host}:{port} "
          f"(sessions: {sessions.SESSIONS_DIR})")
    uvicorn.Server(_uvicorn_config(app, host, port)).run(sockets=sockets)


if __name__ == "__main__":
    main()
