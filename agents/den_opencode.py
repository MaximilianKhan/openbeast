#!/usr/bin/env python3
"""beast-den M5: OpenCode 2's own service, published behind the den gate.

OpenCode 2 has a server of its own (`opencode serve`): one process that
holds sessions and serves the TUI, the web UI and the HTTP API, and that
outlives every client. M5 runs that server for the den:

  * **loopback only.** `opencode serve --hostname 127.0.0.1 --port N`, never
    another address. Nothing new listens on the tailnet: remote devices reach
    it through beast-chat's den routes (`/api/den/opencode/...`), which add
    the den's tiers, 404 discipline, audit and rate limits;
  * **its password in a 0600 file**, `<den dir>/opencode.password`, generated
    on first use and handed to OpenCode as OPENCODE_PASSWORD by the wrapper
    `scripts/den/opencode-serve`, never on argv. The proxy adds it on the way
    in; no client ever sees it;
  * **never `opencode pair --remote`, never `serve --service`.** The wrapper
    accepts exactly two argv shapes (serve on loopback, or a TUI attached to
    it) and refuses everything else. Checked on OpenCode 2.3.2: `serve`
    without `--service` never dials the OpenTunnel relay, even with
    `remote` set in OpenCode's own service.json; `serve --service` does;
  * **status from its event stream.** A watcher inside beast-chat reads
    `GET /api/event` (server-sent events) and turns permission requests and
    forms into `blocked`, a running turn into `working`, a finished one into
    `done`, a failed one into `error`, as den_status records. No message
    text, tool input or permission detail is ever kept.

Two ways to run it (DEN_OPENCODE_MODE):

  terminal  (default) a den terminal, recipe `opencode-service`: tmux holds
            it like any other den terminal, its log is the terminal's screen,
            and `./scripts/den.sh opencode start|stop` start and end it.
  service   a user unit of its own (systemd --user on Linux, launchd on
            macOS), written by `./scripts/den.sh opencode unit --install`.
            It survives every stack restart; nothing here enables it for you.

A second recipe, `opencode-attach`, opens OpenCode's TUI in a den terminal,
attached to that server (`opencode --server http://127.0.0.1:N DIR`).

OFF unless BEAST_DEN=true AND DEN_OPENCODE=true. With it off nothing here is
imported by beast-chat, no route exists, and den.sh refuses the subcommand.
Offline: OpenCode serves from local state; the wrapper sets
OPENCODE_DISABLE_AUTOUPDATE=1 and OPENCODE_DISABLE_MODELS_FETCH=1, so the
service itself never reaches for the internet (its model provider is
whatever the operator configured, normally the loopback gate).

Stdlib only (plus FastAPI/Starlette when mounted inside beast-chat).
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import http.client
import json
import os
import platform
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.parse

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import den  # noqa: E402
import den_status  # noqa: E402

LOOPBACK = "127.0.0.1"
DEFAULT_PORT = 49380          # not OpenCode's own 49374 (its background service)
MODES = ("terminal", "service")
RECIPES = ("opencode-service", "opencode-attach")
PASSWORD_FILE = "opencode.password"
UNIT_NAME = "beast-den-opencode"
LAUNCHD_LABEL = "local.openbeast.den-opencode"
WRAPPER = os.path.join(den.REPO_DIR, "scripts", "den", "opencode-serve")
#: The OpenCode user name for Basic auth (fixed by OpenCode).
BASIC_USER = "opencode"
#: Largest request body the proxy forwards.
BODY_MAX = 1 << 20
#: Largest non-streamed response the proxy relays.
RESPONSE_MAX = 16 << 20
#: Event streams through the proxy: per device, and in all.
STREAMS_PER_DEVICE = 2
STREAMS_TOTAL = 8
#: Watcher reconnect backoff (seconds).
BACKOFF = (1.0, 30.0)
PUSH_STATES = ("blocked", "done", "error")
PUSH_MIN_INTERVAL_S = 30.0

_SEG_RE = re.compile(r"[A-Za-z0-9_.+\-]{1,32}\Z")
_ID = r"[A-Za-z0-9_\-][A-Za-z0-9_.\-]{0,127}"


class OpenCodeError(den.DenError):
    """A refusal or failure fit to show the operator."""


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def enabled() -> bool:
    """BEAST_DEN=true AND DEN_OPENCODE=true. Off by default. Both are read
    with _ob_bool's rule (agents/obconf.py; a non-boolean is false, with a
    warning), as den.opencode_enabled() reads the second (X11-4)."""
    return den.enabled() and den.opencode_enabled()


def port() -> int:
    raw = (den.conf_value("DEN_OPENCODE_PORT") or "").split("#", 1)[0].strip()
    try:
        p = int(raw) if raw else DEFAULT_PORT
    except ValueError:
        return DEFAULT_PORT
    return p if 1024 <= p <= 65535 else DEFAULT_PORT


def mode() -> str:
    m = (den.conf_value("DEN_OPENCODE_MODE") or "terminal").split("#", 1)[0].strip().lower()
    return m if m in MODES else "terminal"


def base_url(p: int | None = None) -> str:
    return f"http://{LOOPBACK}:{p or port()}"


def find_opencode() -> str:
    """An absolute `opencode`, or OpenCodeError. OPENBEAST_DEN_OPENCODE_BIN wins."""
    forced = (os.environ.get("OPENBEAST_DEN_OPENCODE_BIN") or "").strip()
    cands = [forced] if forced else [
        shutil.which("opencode") or "", "/opt/homebrew/bin/opencode",
        "/usr/local/bin/opencode", os.path.expanduser("~/.opencode/bin/opencode"),
        os.path.expanduser("~/.local/bin/opencode")]
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return os.path.abspath(c)
    raise OpenCodeError("opencode is not installed on this host (or set "
                        "OPENBEAST_DEN_OPENCODE_BIN to its path)")


def opencode_config_dir() -> str:
    xdg = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
    return os.path.join(xdg or os.path.expanduser("~/.config"), "opencode")


def own_service_remote() -> bool:
    """Has OpenCode's OWN background service (`opencode service`, not the
    den's) remote access configured? That service, started with
    `serve --service`, dials the public OpenTunnel relay. The den never uses
    it; doctor warns so the operator can turn it off."""
    path = os.path.join(opencode_config_dir(), "service.json")
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return False
    return isinstance(doc, dict) and bool(doc.get("remote"))


# ---------------------------------------------------------------------------
# The password file
# ---------------------------------------------------------------------------


def password_path() -> str:
    return os.path.join(den.den_dir(), PASSWORD_FILE)


def _check_secret_file(path: str) -> os.stat_result:
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise OpenCodeError(f"{path} is not a regular file")
    if st.st_uid != os.geteuid():
        raise OpenCodeError(f"{path} is owned by uid {st.st_uid}, not this account")
    if stat.S_IMODE(st.st_mode) & 0o077:
        raise OpenCodeError(f"{path} is mode {stat.S_IMODE(st.st_mode):o}; it must be 600")
    return st


def ensure_password(path: str | None = None) -> str:
    """The password file's path, generated (0600, 256 bits) on first use.

    Created with O_EXCL|O_NOFOLLOW inside the den's 0700 directory, so a
    planted file or symlink is never written through; an existing file is
    checked (ours, a regular file, no group/other bits) and kept."""
    path = path or password_path()
    den.secure_dir(os.path.dirname(path))
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                     | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except FileExistsError:
        read_password(path)
        return path
    try:
        os.write(fd, (secrets.token_urlsafe(32) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    return path


def read_password(path: str | None = None) -> str:
    path = path or password_path()
    try:
        _check_secret_file(path)
        with open(path, encoding="utf-8") as fh:
            pw = fh.read().strip()
    except FileNotFoundError as exc:
        raise OpenCodeError("no OpenCode password yet: start the service once "
                            "(./scripts/den.sh opencode start)") from exc
    except OSError as exc:
        raise OpenCodeError(f"cannot read {path}: {exc.strerror or exc}") from exc
    if len(pw) < 16 or any(c.isspace() or ord(c) < 0x21 for c in pw):
        raise OpenCodeError(f"{path} does not hold a usable password")
    return pw


def basic_auth(pw: str) -> str:
    return "Basic " + base64.b64encode(f"{BASIC_USER}:{pw}".encode()).decode()


# ---------------------------------------------------------------------------
# Plans (den.plan_terminal calls these for the two recipes)
# ---------------------------------------------------------------------------


def port_open(p: int | None = None, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((LOOPBACK, p or port()), timeout=timeout):
            return True
    except OSError:
        return False


def _proc_net_listener_uids(p: int, path: str = "/proc/net/tcp") -> set | None:
    """Linux: the uids of TCP listeners on 127.0.0.1:p or 0.0.0.0:p (both
    take a loopback connection), from /proc/net/tcp. None if unreadable."""
    want = {f"0100007F:{p:04X}", f"00000000:{p:04X}"}
    try:
        with open(path, "r", encoding="ascii", errors="replace") as fh:
            lines = fh.read().splitlines()[1:]
    except OSError:
        return None
    uids = set()
    for line in lines:
        f = line.split()
        if len(f) > 7 and f[3] == "0A" and f[1].upper() in want and f[7].isdigit():
            uids.add(int(f[7]))
    return uids


def _lsof_listener_uids(p: int, run=subprocess.run) -> set | None:
    """macOS (and a Linux without /proc/net): the uids of the processes
    listening on TCP port p, from lsof. None if lsof cannot be run."""
    exe = shutil.which("lsof") or ("/usr/sbin/lsof" if os.path.exists("/usr/sbin/lsof") else None)
    if not exe:
        return None
    try:
        cp = run([exe, "-nP", f"-iTCP:{int(p)}", "-sTCP:LISTEN", "-Fu"],
                 capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return {int(ln[1:]) for ln in (cp.stdout or "").splitlines()
            if ln.startswith("u") and ln[1:].isdigit()}


_OWNER_OK: dict = {}
OWNER_CACHE_S = 5.0


def forget_owner(p: int | None = None) -> None:
    """Drop the cached owner check for port p. Called on every connection
    failure and whenever an event stream ends: the service may have died,
    and another account could bind the port before the cache runs out
    (review C02-6), so the next request checks the listener again."""
    _OWNER_OK.pop(p or port(), None)


def check_listener_is_ours(p: int | None = None) -> None:
    """Raise OpenCodeError unless every listener on the service port is a
    process of this account. The den's password goes only to its own
    OpenCode: with the service down, another local user could otherwise bind
    127.0.0.1:<port> and collect it from the first watcher poll."""
    p = p or port()
    now = time.monotonic()
    if now - _OWNER_OK.get(p, float("-inf")) < OWNER_CACHE_S:
        return
    me = os.geteuid()
    uids = _proc_net_listener_uids(p) if sys.platform.startswith("linux") else None
    if not uids:
        # lsof run as this account lists its own sockets (it cannot read
        # another user's process without root): seeing ours is the proof.
        uids = _lsof_listener_uids(p)
    if uids is None:
        raise OpenCodeError(f"cannot tell who listens on {LOOPBACK}:{p} (no /proc/net/tcp, "
                            f"no lsof); the den's password is not sent")
    if not uids or uids != {me}:
        raise OpenCodeError(f"{LOOPBACK}:{p} is not this account's OpenCode "
                            f"(listener uid {sorted(uids) or 'unknown'}); the den's "
                            f"password is not sent")
    _OWNER_OK[p] = now


def _live_service_terms() -> list:
    try:
        return [t for t in den.Registry().all()
                if t.get("recipe") == "opencode-service" and t.get("state") == "live"]
    except (OSError, den.DenError):
        return []


def serve_argv(oc: str, pwfile: str, p: int) -> list:
    return [WRAPPER, "serve", pwfile, oc, "serve", "--hostname", LOOPBACK,
            "--port", str(p)]


def attach_argv(oc: str, pwfile: str, p: int, cwd: str) -> list:
    return [WRAPPER, "attach", pwfile, oc, "--server", base_url(p), cwd]


def plan_argv(recipe: str, cwd: str) -> list:
    """The argv for an `opencode-*` recipe whose cwd den.py already checked.

    Raises OpenCodeError (a DenError) when M5 is off or the plan cannot
    work: a second service, a busy port, no service to attach to."""
    if recipe not in RECIPES:
        raise OpenCodeError(f"not an OpenCode recipe: {recipe!r}")
    if not enabled():
        raise OpenCodeError("the den's OpenCode service is off (DEN_OPENCODE=false)")
    oc = find_opencode()
    p = port()
    if recipe == "opencode-service":
        if mode() != "terminal":
            raise OpenCodeError("DEN_OPENCODE_MODE=service: the service runs as its "
                                "own user unit (./scripts/den.sh opencode start)")
        live = _live_service_terms()
        if live:
            raise OpenCodeError(f"the OpenCode service already runs in den terminal "
                                f"{live[0]['tid']}")
        if port_open(p):
            raise OpenCodeError(f"port {p} on {LOOPBACK} is already in use "
                                f"(DEN_OPENCODE_PORT)")
        return serve_argv(oc, ensure_password(), p)
    if not port_open(p):
        raise OpenCodeError("the OpenCode service is not running: start it first "
                            "(./scripts/den.sh opencode start)")
    return attach_argv(oc, ensure_password(), p, cwd)


# ---------------------------------------------------------------------------
# Talking to the service (loopback, Basic auth)
# ---------------------------------------------------------------------------


def request(method: str, path: str, *, body: bytes | None = None,
            headers: dict | None = None, timeout: float = 10.0,
            p: int | None = None, pw: str | None = None, auth: bool = True):
    """One request to the service. Returns (status, headers, body bytes)."""
    if auth:
        check_listener_is_ours(p or port())
    conn = http.client.HTTPConnection(LOOPBACK, p or port(), timeout=timeout)
    h = {"Host": f"{LOOPBACK}:{p or port()}", "Accept": "application/json"}
    h.update(headers or {})
    if auth:
        h["Authorization"] = basic_auth(pw if pw is not None else read_password())
    try:
        conn.request(method, path, body=body, headers=h)
        r = conn.getresponse()
        data = r.read(RESPONSE_MAX + 1)
        return r.status, {k.lower(): v for k, v in r.getheaders()}, data
    except (OSError, http.client.HTTPException):
        forget_owner(p)
        raise
    finally:
        conn.close()


def probe(p: int | None = None) -> dict:
    """What the service at the den's port looks like right now."""
    p = p or port()
    out = {"port": p, "listening": port_open(p), "password_enforced": None,
           "auth_ok": None}
    if not out["listening"]:
        return out
    with contextlib.suppress(OSError, http.client.HTTPException):
        st, _, _ = request("GET", "/api/session", p=p, auth=False, timeout=3)
        out["password_enforced"] = st == 401
    with contextlib.suppress(OSError, http.client.HTTPException, den.DenError):
        st, _, _ = request("GET", "/api/session", p=p, timeout=3)
        # 200 yes, 401 no; anything else (a 503 while OpenCode warms up) is
        # not an answer about the password.
        out["auth_ok"] = True if st == 200 else (False if st == 401 else None)
    return out


# ---------------------------------------------------------------------------
# Status: OpenCode's event stream as den_status records
# ---------------------------------------------------------------------------


def _seg(value) -> str:
    s = str(value or "")
    if _SEG_RE.match(s):
        return s
    return "h" + hashlib.sha256(s.encode()).hexdigest()[:16]


def _sid_rid(sid) -> str:
    return "opencode/" + _seg(sid)


def reports_for(ev: dict) -> list:
    """den_status Reports for one OpenCode event (a decoded `data:` JSON).

    Only ids and states: never message text, tool input, permission
    resources or form titles. An event we do not know yields nothing."""
    if not isinstance(ev, dict):
        return []
    typ = ev.get("type")
    data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
    R = den_status.Report
    if typ == "session.status":
        sid = data.get("sessionID")
        status = data.get("status") if isinstance(data.get("status"), dict) else {}
        kind = status.get("type")
        if not sid:
            return []
        if kind in ("busy", "retry"):
            return [R("working", _sid_rid(sid))]
        if kind == "idle":
            return [("idle", _sid_rid(sid))]
        return []
    if typ == "session.idle" and data.get("sessionID"):
        return [("idle", _sid_rid(data["sessionID"]))]
    if typ == "session.execution.started" and data.get("sessionID"):
        return [R("working", _sid_rid(data["sessionID"]))]
    if typ == "session.execution.succeeded" and data.get("sessionID"):
        return [R("done", _sid_rid(data["sessionID"]))]
    if typ == "session.execution.failed" and data.get("sessionID"):
        return [R("error", _sid_rid(data["sessionID"]))]
    if typ in ("session.execution.interrupted", "session.deleted") and data.get("sessionID"):
        return [R("clear", _sid_rid(data["sessionID"]))]
    if typ == "permission.asked" and data.get("sessionID") and data.get("id"):
        return [R("blocked", f"{_sid_rid(data['sessionID'])}/p{_seg(data['id'])[:31]}",
                  kind="permission")]
    if typ == "permission.replied" and data.get("sessionID") and data.get("requestID"):
        return [R("clear", f"{_sid_rid(data['sessionID'])}/p{_seg(data['requestID'])[:31]}")]
    if typ == "form.created":
        form = data.get("form") if isinstance(data.get("form"), dict) else {}
        if form.get("sessionID") and form.get("id"):
            return [R("blocked", f"{_sid_rid(form['sessionID'])}/f{_seg(form['id'])[:31]}",
                      kind="question")]
        return []
    if typ in ("form.replied", "form.cancelled") and data.get("sessionID") and data.get("id"):
        return [R("clear", f"{_sid_rid(data['sessionID'])}/f{_seg(data['id'])[:31]}")]
    return []


def apply_reports(model: den_status.StatusModel, reports: list) -> None:
    """Apply reports_for() output. ("idle", rid) is the one pseudo-report: a
    session that goes idle after working is `done`; idle otherwise changes
    nothing (a fresh session that never ran is not news)."""
    for r in reports:
        if isinstance(r, tuple):
            _, rid = r
            rec = model.records.get(rid)
            if rec is not None and rec.state == "working":
                model.apply(den_status.Report("done", rid))
            continue
        model.apply(r)


def seed_reports(perms, forms) -> list:
    """Reports for what is pending when the watcher (re)connects: the
    replies of GET /api/permission/request and GET /api/form."""
    out = []
    for item in _items(perms):
        out += reports_for({"type": "permission.asked", "data": item})
    for item in _items(forms):
        out += reports_for({"type": "form.created", "data": {"form": item}})
    return out


def _items(doc) -> list:
    if isinstance(doc, dict):
        doc = doc.get("data")
    return [x for x in doc if isinstance(x, dict)] if isinstance(doc, list) else []


def clear_opencode(model: den_status.StatusModel) -> None:
    model.apply(den_status.Report("clear", "opencode"))


class SseDecoder:
    """Incremental text/event-stream decoder: feed lines, get data payloads."""

    def __init__(self) -> None:
        self.data: list = []

    def line(self, raw: bytes) -> str | None:
        s = raw.decode("utf-8", "replace").rstrip("\r\n")
        if s == "":
            if not self.data:
                return None
            out, self.data = "\n".join(self.data), []
            return out
        if s.startswith(":"):
            return None
        field, _, value = s.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "data":
            if sum(len(x) for x in self.data) + len(value) <= (1 << 20):
                self.data.append(value)
        return None


class EventWatcher:
    """Reads the service's /api/event and keeps a StatusModel of it.

    `on_change(state, kind, reports)` is called after every event that moved
    the merged state (and on connect / disconnect). Reconnects with backoff
    while the service is down; never raises out of its thread."""

    def __init__(self, on_change=None, *, p: int | None = None, timeout: float = 45.0):
        self.port = p
        self.timeout = timeout
        self.on_change = on_change
        self.model = den_status.StatusModel()
        self.lock = threading.RLock()
        self.connected = False
        self.problem = ""
        self.events = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._conn: http.client.HTTPConnection | None = None

    # -- state --------------------------------------------------------------
    def state(self) -> tuple:
        with self.lock:
            return self.model.state, self.model.kind

    def handle(self, ev: dict) -> list:
        """One decoded event: update the model, return the reports used."""
        with self.lock:
            before = (self.model.state, self.model.kind)
            reps = reports_for(ev)
            apply_reports(self.model, reps)
            self.events += 1
            after = (self.model.state, self.model.kind)
        if reps and after != before and self.on_change:
            self.on_change(after[0], after[1], reps)
        return reps

    def resync(self, perms, forms) -> None:
        """(Re)connected: drop what we knew, seed what is pending now."""
        with self.lock:
            clear_opencode(self.model)
            reps = seed_reports(perms, forms)
            apply_reports(self.model, reps)
            st = (self.model.state, self.model.kind)
        if self.on_change:
            self.on_change(st[0], st[1], [den_status.Report("clear", "opencode")] + reps)

    def lost(self) -> None:
        with self.lock:
            was = self.connected
            self.connected = False
            clear_opencode(self.model)
            st = (self.model.state, self.model.kind)
        if was and self.on_change:
            self.on_change(st[0], st[1], [den_status.Report("clear", "opencode")])

    # -- the thread ---------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="den-opencode-events",
                                        daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        conn = self._conn
        if conn is not None:
            with contextlib.suppress(Exception):
                if conn.sock is not None:
                    conn.sock.shutdown(socket.SHUT_RDWR)
            with contextlib.suppress(Exception):
                conn.close()
        t = self._thread
        if t is not None:
            t.join(timeout=5)

    def _run(self) -> None:
        delay = BACKOFF[0]
        while not self._stop.is_set():
            try:
                self.read_once()
                delay = BACKOFF[0]
            except Exception as exc:        # noqa: BLE001  never dies
                self.problem = f"{type(exc).__name__}"
            self.lost()
            if self._stop.wait(delay):
                return
            delay = min(BACKOFF[1], delay * 2)

    def read_once(self) -> None:
        """Connect, resync, then read events until the stream ends."""
        p = self.port or port()
        if not port_open(p):
            self.problem = "not listening"
            forget_owner(p)
            return
        try:
            check_listener_is_ours(p)
        except den.DenError as exc:
            self.problem = str(exc)
            return
        pw = read_password()
        _, _, perms = request("GET", "/api/permission/request", p=p, pw=pw, timeout=5)
        _, _, forms = request("GET", "/api/form", p=p, pw=pw, timeout=5)
        conn = http.client.HTTPConnection(LOOPBACK, p, timeout=self.timeout)
        self._conn = conn
        try:
            conn.request("GET", "/api/event", headers={
                "Host": f"{LOOPBACK}:{p}", "Accept": "text/event-stream",
                "Authorization": basic_auth(pw)})
            r = conn.getresponse()
            if r.status != 200:
                self.problem = f"event stream answered {r.status}"
                return
            self.connected = True
            self.problem = ""
            self.resync(_json(perms), _json(forms))
            dec = SseDecoder()
            while not self._stop.is_set():
                raw = r.fp.readline(1 << 20)
                if not raw:
                    return
                payload = dec.line(raw)
                if payload is None:
                    continue
                with contextlib.suppress(ValueError):
                    self.handle(json.loads(payload))
        finally:
            self._conn = None
            # The stream is gone (the service may have died): the next
            # connect checks who listens again, never the cached answer.
            forget_owner(p)
            with contextlib.suppress(Exception):
                conn.close()


def _json(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, AttributeError):
        return None


# ---------------------------------------------------------------------------
# The proxy: which OpenCode routes the den publishes, and at which tier
# ---------------------------------------------------------------------------

#: GET routes (content tier: a `den` or `den-read` key). Everything not
#: listed is 404 and never reaches OpenCode: pairing (/api/pair,
#: /auth/connect), credentials, integrations, config, plugins, debug, the
#: generic RPC and every PTY connect token stay unpublished.
READ_ROUTES = [
    ("event", r"api/event"),
    ("info", r"api/info"),
    ("location", r"api/location"),
    ("agent", rf"api/agent(/{_ID})?"),
    ("command", r"api/command"),
    ("model", r"api/model(/default)?"),
    ("project", r"api/project"),
    ("skill", r"api/skill"),
    ("worktree", r"api/worktree"),
    ("vcs", r"api/vcs(/(base|branch|diff|status))?"),
    ("permission", r"api/permission/request"),
    ("form", r"api/form"),
    ("session", r"api/session(/active)?"),
    ("session-read", rf"api/session/{_ID}(/(context|diff|form|inbox|message|permission)(/{_ID})?)?"),
]
#: File reads (review 2026-12-15): GET, but the WRITE tier (a `den` key, same
#: origin). OpenCode's fs routes read any file its account can, so a
#: `den-read` key (the internet-facing headless client) never reaches them;
#: and every path is confined to DEN_WORK_ROOTS after realpath
#: (confine_fs). They count against the read budget and are allowed while an
#: eval runs (a read never perturbs the arm).
FS_ROUTES = [
    ("fs", r"api/fs/(list|find)"),
    ("fs-read", r"api/fs/read/[A-Za-z0-9._~\-/ ]{1,1024}"),
]
#: Writes (write tier: a `den` key and a same-origin request).
WRITE_ROUTES = {
    "POST": [
        ("session-new", r"api/session"),
        ("session-act", rf"api/session/{_ID}/(prompt|command|interrupt|compact|fork|"
                        r"agent|model|background|view|shell)"),
        ("permission-reply", rf"api/session/{_ID}/permission/{_ID}/reply"),
        ("form-reply", rf"api/session/{_ID}/form/{_ID}/reply"),
        ("revert", rf"api/session/{_ID}/revert/(stage|commit)"),
    ],
    "PATCH": [
        ("session-edit", rf"api/session/{_ID}"),
        ("inbox-edit", rf"api/session/{_ID}/inbox/{_ID}"),
    ],
    "DELETE": [
        ("session-delete", rf"api/session/{_ID}"),
        ("form-cancel", rf"api/session/{_ID}/form/{_ID}"),
        ("inbox-cancel", rf"api/session/{_ID}/inbox/{_ID}"),
        ("revert-clear", rf"api/session/{_ID}/revert"),
    ],
}
_READ = [(n, re.compile(p + r"\Z")) for n, p in READ_ROUTES]
_FS = [(n, re.compile(p + r"\Z")) for n, p in FS_ROUTES]
_WRITE = {m: [(n, re.compile(p + r"\Z")) for n, p in rs] for m, rs in WRITE_ROUTES.items()}
_QUERY_RE = re.compile(r"[A-Za-z0-9._~\-%=&+,:/ ]{0,2048}\Z")
#: The query parameters the published routes take (OpenCode 2.3.2's
#: /openapi.json), by decoded name. Everything else is refused, above all
#: `location`, `location[directory]`, `directory`, `project` and `subpath`:
#: OpenCode honours `location[directory]` from the query on every route that
#: takes it (checked on 2.3.2: `GET /api/fs/read/x?location%5Bdirectory%5D=/`
#: reads /x), which would walk out of DEN_WORK_ROOTS.
QUERY_NAMES = frozenset({
    "types", "limit", "path", "query", "type", "message", "archived", "cursor",
    "order", "parentID", "search", "resume", "context", "from", "to", "base",
    "mode", "untracked", "projectID"})
#: JSON body keys refused at the top level of every proxied write: where a
#: session runs is the service's own directory, never the caller's choice.
BODY_DENY = frozenset({"location", "directory", "workspace", "worktree"})
#: Content types a proxied answer may keep; anything else becomes
#: application/octet-stream (a file's own type never reaches beast-chat's
#: origin as HTML or SVG).
SAFE_TYPES = ("application/json", "text/event-stream", "text/plain")
#: Every proxied answer is a sandboxed document with no sources of its own.
RESP_CSP = "default-src 'none'; sandbox"


class ProxyRefusal(Exception):
    """A request the proxy will not forward: (HTTP status, reason)."""

    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


def route_for(method: str, path: str) -> tuple | None:
    """(tier, rule name) for a proxied request, or None (404).

    `path` is OpenCode's own path without the leading slash, e.g.
    `api/session/ses_1/prompt`. Dot segments, empty segments and anything
    outside the allowlist are refused. The fs routes are GETs in the write
    tier (FS_ROUTES)."""
    if not isinstance(path, str) or not path.startswith("api/") or "\x00" in path:
        return None
    segs = path.split("/")
    if any(s in ("", ".", "..") for s in segs):
        return None
    method = method.upper()
    if method in ("GET", "HEAD"):
        for name, rx in _READ:
            if rx.match(path):
                return ("content", name)
        for name, rx in _FS:
            if rx.match(path):
                return ("write", name)
        return None
    for name, rx in _WRITE.get(method, []):
        if rx.match(path):
            return ("write", name)
    return None


def clean_query(query: str) -> tuple:
    """(pairs, the query to forward) for a caller's raw query string.

    Refuses (ProxyRefusal 400) characters outside a plain set, a parameter
    whose decoded name is not in QUERY_NAMES (location, directory, project,
    bracket names...), and more than 32 parameters. What is forwarded is
    re-encoded from the checked pairs, so OpenCode parses exactly what was
    checked."""
    if not query:
        return [], ""
    if not _QUERY_RE.match(query):
        raise ProxyRefusal(400, "query refused")
    try:
        pairs = urllib.parse.parse_qsl(query, keep_blank_values=True,
                                       strict_parsing=True, max_num_fields=32)
    except ValueError as exc:
        raise ProxyRefusal(400, "query refused") from exc
    for k, v in pairs:
        if k not in QUERY_NAMES:
            raise ProxyRefusal(400, f"query parameter {k[:40]!r} is not published")
        if "\x00" in v:
            raise ProxyRefusal(400, "query refused")
    return pairs, urllib.parse.urlencode(pairs, quote_via=urllib.parse.quote)


def check_body(body: bytes) -> None:
    """Refuse (ProxyRefusal 400) a write body that is not a JSON value, or a
    JSON object naming where to run (BODY_DENY at its top level)."""
    if not body:
        return
    try:
        doc = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ProxyRefusal(400, "the body must be JSON") from exc
    if isinstance(doc, dict):
        bad = sorted(BODY_DENY & set(doc))
        if bad:
            raise ProxyRefusal(400, f"the body may not set {', '.join(bad)}: a session runs "
                                    f"in the service's own directory")


#: Credential and device-config locations under the home directory that no
#: fs route may reach, even when DEN_WORK_ROOTS is the whole home (its
#: default in mode O). Review C02-3.
FS_DENIED_HOME = (".ssh", ".gnupg", ".config/openbeast", ".openbeast-client",
                  ".config/gh", ".netrc", ".aws", ".docker")


def fs_denied_dirs() -> list:
    """Paths no fs route may reach even inside DEN_WORK_ROOTS: the den's own
    state (its password file), the run dir, the live checkout (its conf),
    OpenCode's own config, and the credential locations of FS_DENIED_HOME."""
    home = os.path.expanduser("~")
    out = []
    for d in (den.den_dir(), den.run_dir(), den.REPO_DIR, opencode_config_dir(),
              *(os.path.join(home, h) for h in FS_DENIED_HOME)):
        with contextlib.suppress(OSError, ValueError):
            out.append(os.path.realpath(d))
    return out


def confine_fs(name: str, path: str, pairs: list, location_dir: str | None,
               roots: list | None = None, deny: list | None = None,
               home: str | None = None) -> None:
    """Refuse (ProxyRefusal 403) an fs route whose file or directory,
    symlinks resolved, is outside DEN_WORK_ROOTS or inside a denied path
    (fs_denied_dirs), and every fs route while the service runs in the home
    directory itself.

    `location_dir` is the directory OpenCode resolves relative paths in (its
    /api/location answer, the service's own directory: a caller can never
    set it, clean_query refuses `location`)."""
    roots = den.work_roots() if roots is None else roots
    deny = fs_denied_dirs() if deny is None else deny
    home = os.path.realpath(home or os.path.expanduser("~"))
    if not location_dir or not os.path.isabs(location_dir):
        raise ProxyRefusal(503, "cannot tell the OpenCode service's directory")
    if os.path.realpath(location_dir) == home:
        raise ProxyRefusal(403, "the OpenCode service runs in the home directory itself: "
                                "file routes are off; start it in a work directory "
                                "(set DEN_WORK_ROOTS to one, or pass --cwd)")

    def ok(p: str) -> bool:
        real = os.path.realpath(p)
        return any(den._under(real, r) for r in roots) and \
            not any(den._under(real, d) for d in deny)

    if not ok(location_dir):
        raise ProxyRefusal(403, "the OpenCode service runs outside DEN_WORK_ROOTS")
    rels = []
    if name == "fs-read":
        rels.append(path[len("api/fs/read/"):])
    rels += [v for k, v in pairs if k == "path"]
    for rel in rels:
        if os.path.isabs(rel) or any(s == ".." for s in rel.replace("\\", "/").split("/")):
            raise ProxyRefusal(403, "the path leaves DEN_WORK_ROOTS")
        if not ok(os.path.join(location_dir, rel)):
            raise ProxyRefusal(403, "the path leaves DEN_WORK_ROOTS")


def response_headers(route_name: str, upstream: dict) -> dict:
    """The headers a proxied answer carries back. Only a safe content type
    passes; a file read is always an octet-stream attachment; everything is
    nosniff and CSP-sandboxed, so nothing OpenCode returns can run script on
    beast-chat's origin."""
    out = {k: upstream[k] for k in ("cache-control", "etag", "last-modified") if k in upstream}
    ctype = str(upstream.get("content-type") or "")
    base = ctype.split(";", 1)[0].strip().lower()
    if route_name == "fs-read":
        out["content-type"] = "application/octet-stream"
        out["content-disposition"] = "attachment"
    elif base in SAFE_TYPES:
        out["content-type"] = ctype
    else:
        out["content-type"] = "application/octet-stream"
    out["X-Content-Type-Options"] = "nosniff"
    out["Content-Security-Policy"] = RESP_CSP
    return out


_FWD_REQ = ("content-type", "accept", "last-event-id")


def mount(app, api) -> "Bridge":
    """Add the OpenCode routes to beast-chat (den_api.mount calls this when
    DEN_OPENCODE=true) and start the event watcher with the den's pump."""
    from fastapi import HTTPException, Request  # noqa: PLC0415
    from fastapi.responses import Response, StreamingResponse  # noqa: PLC0415
    import asyncio  # noqa: PLC0415

    bridge = Bridge(api)
    app.state.den_opencode = bridge

    orig_start, orig_stop = api.start, api.stop

    def start():
        orig_start()
        bridge.start()

    def stop():
        bridge.stop()
        orig_stop()

    api.start, api.stop = start, stop

    def oc_status(request: Request):
        with api.audited("GET /api/den/opencode", request) as ctx:
            ctx["principal"] = api.principal(request, "list")
            return bridge.status()

    async def proxy(request: Request, path: str):
        t0 = api.clock()
        method = request.method.upper()
        raw_path = request.scope.get("raw_path") or b""
        route = None if b"%" in raw_path else route_for(method, path)
        tier = route[0] if route else ("content" if method in ("GET", "HEAD") else "write")
        try:
            principal = api.principal(request, tier)
        except HTTPException as e:
            api.audit(api.g.claimed(request), f"{method} /opencode", None,
                      f"http_{e.status_code}", int((api.clock() - t0) * 1000))
            raise
        dev = principal.get("device") or "local"
        label = f"{method} /opencode/{route[1] if route else '?'}"
        if route is None:
            api.audit(principal, label, None, "http_404", 0, {"reason": "not published"})
            raise HTTPException(status_code=404, detail="Not Found")
        reading = method in ("GET", "HEAD")
        try:
            pairs, query = clean_query(request.url.query or "")
        except ProxyRefusal as e:
            api.audit(principal, label, None, f"http_{e.status}", 0, {"reason": "query"})
            raise HTTPException(status_code=e.status, detail=e.reason)
        try:
            api.rate_check(dev, read=reading)
        except HTTPException as e:
            api.audit(principal, label, None, f"http_{e.status_code}")
            raise
        if route[1] in ("fs", "fs-read"):
            try:
                loc = await asyncio.to_thread(bridge.location_dir)
                confine_fs(route[1], path, pairs, loc)
            except ProxyRefusal as e:
                api.audit(principal, label, None, f"http_{e.status}", 0, {"reason": "fs"})
                raise HTTPException(status_code=e.status, detail=e.reason)
        if not reading:
            # D8: a prompt, shell or command through the proxy runs an agent
            # turn on the measured host; an eval arm's lock refuses it, the
            # same as terminal input.
            import den_api  # noqa: PLC0415
            lock = await asyncio.to_thread(den_api.eval_interlock, api.run_dir)
            if lock:
                api.audit(principal, label, None, "http_409", 0, {"reason": "eval"})
                raise HTTPException(status_code=409,
                                    detail=f"OpenCode takes no writes while an eval runs: {lock}")
        body = await request.body()
        if len(body) > BODY_MAX:
            api.audit(principal, label, None, "http_413")
            raise HTTPException(status_code=413, detail=f"at most {BODY_MAX} bytes")
        if not reading:
            try:
                check_body(body)
            except ProxyRefusal as e:
                api.audit(principal, label, None, f"http_{e.status}", 0, {"reason": "body"})
                raise HTTPException(status_code=e.status, detail=e.reason)
        elif body:
            api.audit(principal, label, None, "http_400", 0, {"reason": "body"})
            raise HTTPException(status_code=400, detail="a read takes no body")
        headers = {k: request.headers[k] for k in _FWD_REQ if k in request.headers}
        target = "/" + path + (f"?{query}" if query else "")
        if route[1] == "event":
            return await asyncio.to_thread(bridge.stream, request, principal, target,
                                           headers, label, StreamingResponse, asyncio,
                                           HTTPException)
        try:
            st, rh, data = await asyncio.to_thread(
                request_fn, method, target, body=body or None, headers=headers,
                timeout=60.0)
        except (OSError, http.client.HTTPException, den.DenError):
            api.audit(principal, label, None, "http_503", int((api.clock() - t0) * 1000))
            raise HTTPException(status_code=503, detail="the OpenCode service is not running")
        if st == 401:
            api.audit(principal, label, None, "http_502",
                      int((api.clock() - t0) * 1000), {"upstream": 401})
            raise HTTPException(status_code=502,
                                detail="the OpenCode service refused the den's password")
        if len(data) > RESPONSE_MAX:
            raise HTTPException(status_code=502, detail="the OpenCode answer is too large")
        api.audit(principal, label, None, "ok", int((api.clock() - t0) * 1000),
                  {"upstream": st, "bytes": len(data)})
        return Response(content=data, status_code=st, headers=response_headers(route[1], rh))

    # The module-level name, so tests can replace the transport.
    def request_fn(*a, **kw):
        return bridge.request(*a, **kw)

    # This module uses postponed annotations, and FastAPI resolves them in
    # the module's globals, where Request is not imported (the CLI must not
    # need FastAPI): give the handlers their real types.
    oc_status.__annotations__ = {"request": Request}
    proxy.__annotations__ = {"request": Request, "path": str}
    app.add_api_route("/api/den/opencode", oc_status, methods=["GET"])
    app.add_api_route("/api/den/opencode/{path:path}", proxy,
                      methods=["GET", "POST", "PATCH", "DELETE", "PUT", "HEAD"])
    return bridge


class Bridge:
    """The OpenCode side of one DenApi: watcher, status, push, streams."""

    def __init__(self, api) -> None:
        self.api = api
        self.watcher = EventWatcher(self._changed)
        self.streams: dict = {}
        self.lock = threading.Lock()
        self.pushed: tuple | None = None       # (state, at) for service mode

    # transport (tests replace it)
    def request(self, method, target, **kw):
        return request(method, target, **kw)

    LOCATION_CACHE_S = 10.0

    def location_dir(self) -> str | None:
        """The service's own directory (GET /api/location, no `location`
        parameter), cached for LOCATION_CACHE_S. None when it cannot be
        told: the fs routes are then refused."""
        now = time.monotonic()
        with self.lock:
            hit = getattr(self, "_loc", None)
            if hit and now - hit[1] < self.LOCATION_CACHE_S:
                return hit[0]
        try:
            st, _, data = self.request("GET", "/api/location", timeout=5.0)
        except (OSError, http.client.HTTPException, den.DenError):
            return None
        doc = _json(data) if st == 200 else None
        d = doc.get("directory") if isinstance(doc, dict) else None
        if not isinstance(d, str) or not os.path.isabs(d):
            return None
        with self.lock:
            self._loc = (d, now)
        return d

    def start(self) -> None:
        self.watcher.start()

    def stop(self) -> None:
        self.watcher.stop()

    def terminal(self) -> str | None:
        """The live `opencode-service` den terminal, if any."""
        with self.api.lock:
            for t in self.api.terms.values():
                if t.get("recipe") == "opencode-service" and t.get("state") == "live":
                    return t["tid"]
        return None

    def _changed(self, state, kind, reports) -> None:
        tid = self.terminal()
        if tid:
            with self.api.lock:
                m = self.api.models.setdefault(tid, den_status.StatusModel())
                apply_reports(m, reports)
                st = m.state
            self.api._maybe_push(tid, st)
            return
        self._push_service(state)

    def _push_service(self, state: str) -> None:
        """Service mode: no terminal to hang the status on, so the push
        names the service. Same rules: first sight is silent, entering a
        push state at most once per PUSH_MIN_INTERVAL_S."""
        now = self.api.clock()
        prev = self.pushed
        if prev is None:
            self.pushed = (state, float("-inf"))
            return
        pstate, pat = prev
        if pstate == state:
            return
        self.pushed = (state, pat)
        if state not in PUSH_STATES or now - pat < PUSH_MIN_INTERVAL_S:
            return
        self.pushed = (state, now)
        self.api._send(f"den {self.api._role()} opencode {state}",
                       f"the den's OpenCode service is {state}", self.api._link())

    def status(self) -> dict:
        pr = probe()
        st, kind = self.watcher.state()
        return {"enabled": True, "mode": mode(), "port": pr["port"],
                "listening": pr["listening"],
                "password_enforced": pr["password_enforced"],
                "events": self.watcher.connected, "state": st, "kind": kind,
                "terminal": self.terminal(), "problem": self.watcher.problem or None}

    def stream(self, request, principal, target, headers, label,
               StreamingResponse, asyncio, HTTPException):
        from starlette.background import BackgroundTask  # noqa: PLC0415
        api = self.api
        dev = principal.get("device") or "local"
        with self.lock:
            mine = self.streams.get(dev, 0)
            if mine >= STREAMS_PER_DEVICE or sum(self.streams.values()) >= STREAMS_TOTAL:
                api.audit(principal, label, None, "http_429")
                raise HTTPException(status_code=429, headers={"Retry-After": "5"},
                                    detail="too many OpenCode event streams")
            self.streams[dev] = mine + 1
        try:
            check_listener_is_ours(port())
            pw = read_password()
            conn = http.client.HTTPConnection(LOOPBACK, port(), timeout=api.auth_recheck + 30)
            h = {"Host": f"{LOOPBACK}:{port()}", "Accept": "text/event-stream",
                 "Authorization": basic_auth(pw)}
            h.update({k: v for k, v in headers.items() if k != "accept"})
            conn.request("GET", target, headers=h)
            resp = conn.getresponse()
            if resp.status != 200:
                conn.close()
                raise OSError(f"upstream {resp.status}")
        except (OSError, http.client.HTTPException, den.DenError):
            forget_owner()
            self._release(dev)
            api.audit(principal, label, None, "http_503")
            raise HTTPException(status_code=503, detail="the OpenCode service is not running")
        api.audit(principal, label, None, "stream_open")
        st = {"sent": 0, "reason": "closed", "done": False}

        def cleanup():
            # Idempotent (review U005-3): the generator's finally and the
            # response's BackgroundTask both call it. If the client goes away
            # before Starlette first iterates gen(), its finally never runs
            # and only the background task frees the device's stream slot
            # and the upstream connection (the hazard edge.py guards too).
            with self.lock:
                if st["done"]:
                    return
                st["done"] = True
            with contextlib.suppress(Exception):
                conn.close()
            forget_owner()
            self._release(dev)
            api.audit(principal, label, None, "stream_close", 0,
                      {"bytes": st["sent"], "reason": st["reason"]})

        async def gen():
            last_auth = api.clock()
            try:
                while True:
                    if await request.is_disconnected():
                        return
                    if api.clock() - last_auth >= api.auth_recheck:
                        last_auth = api.clock()
                        try:
                            api.principal(request, "content")
                        except HTTPException:
                            st["reason"] = "unauthorized"
                            yield "event: end\ndata: {\"reason\":\"unauthorized\"}\n\n"
                            return
                    try:
                        line = await asyncio.to_thread(resp.fp.readline, 1 << 20)
                    except (OSError, ValueError):
                        line = b""
                    if not line:
                        st["reason"] = "upstream"
                        return
                    st["sent"] += len(line)
                    yield line
            finally:
                cleanup()

        return StreamingResponse(gen(), media_type="text/event-stream", headers={
            "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no",
            "X-Content-Type-Options": "nosniff", "Content-Security-Policy": RESP_CSP},
            background=BackgroundTask(cleanup))

    def _release(self, dev: str) -> None:
        with self.lock:
            n = self.streams.get(dev, 1) - 1
            if n > 0:
                self.streams[dev] = n
            else:
                self.streams.pop(dev, None)


# ---------------------------------------------------------------------------
# Service mode: a user unit of its own
# ---------------------------------------------------------------------------


def _unit_env() -> dict:
    env = {"HOME": os.path.expanduser("~"), "PATH": den._clean_path(os.environ.get("PATH", ""))}
    for k in ("LANG", "LC_ALL", "TZ", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


def _unit_memory() -> str:
    """The den's M4 memory limits for the service (DEN_MEM_MAX), as for a
    den terminal's scope; a comment when none is set."""
    m4 = den._m4()
    mm = m4.mem_max_gib() if m4 is not None else None
    if mm:
        max_b = int(mm * 1024 ** 3)
        return f"MemoryHigh={int(max_b * 0.9)}\nMemoryMax={max_b}\nMemorySwapMax=0"
    return "# MemoryMax: set DEN_MEM_MAX (den-spark.sh budget) and render again"


def _unit_value(s: str, *, exec_line: bool = False) -> str:
    """`s` as one systemd value: no line break or NUL (refused: it would end
    the setting and start another), `%` doubled (a specifier otherwise), and
    on ExecStart= `$` doubled (a variable otherwise)."""
    s = str(s)
    if any(c in s for c in "\n\r\x00"):
        raise OpenCodeError(f"a unit value may not hold a line break: {s[:40]!r}")
    s = s.replace("%", "%%")
    if exec_line:
        s = s.replace("$", "$$")
    return s


def systemd_unit(argv: list, cwd: str) -> str:
    def q(s: str, exec_line: bool = False) -> str:
        s = _unit_value(s, exec_line=exec_line)
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    envs = "\n".join(f"Environment={q(f'{k}={v}')}" for k, v in sorted(_unit_env().items()))
    cwd = _unit_value(cwd)
    slice_ = "beast-den.slice"
    return f"""# beast-den M5: OpenCode's service on loopback, behind the den gate.
# Written by ./scripts/den.sh opencode unit --install (docs/BEAST_DEN_OPENCODE.md).
# Its own unit, never inside openbeast-stack: a stack restart leaves it alone.
# Under the den's M4 controls like a den terminal: the den's slice, its
# memory limits, first to go under memory pressure, never restarted after a
# memguard or OOM kill, and never started at boot (no [Install]: only
# `den.sh opencode start` starts it, after the eval lock is checked).
[Unit]
Description=beast-den OpenCode service (loopback {LOOPBACK}:{argv[-1]})

[Service]
Type=simple
Slice={slice_}
WorkingDirectory={cwd}
{envs}
ExecStart={" ".join(q(a, True) for a in argv)}
Restart=no
OOMScoreAdjust=1000
{_unit_memory()}
NoNewPrivileges=yes
"""


def launchd_plist(argv: list, cwd: str, log: str) -> str:
    from xml.sax.saxutils import escape  # noqa: PLC0415
    args = "\n".join(f"    <string>{escape(a)}</string>" for a in argv)
    envs = "\n".join(f"    <key>{escape(k)}</key><string>{escape(v)}</string>"
                     for k, v in sorted(_unit_env().items()))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!-- beast-den M5: OpenCode's service on loopback, behind the den gate.
     Written by ./scripts/den.sh opencode unit --install. Never started at
     load and never restarted (no KeepAlive): after a crash, a memguard or
     an OOM kill only `den.sh opencode start` starts it again, after the
     eval lock is checked. -->
<plist version="1.0">
<dict>
  <key>Label</key><string>{LAUNCHD_LABEL}</string>
  <key>ProgramArguments</key>
  <array>
{args}
  </array>
  <key>WorkingDirectory</key><string>{escape(cwd)}</string>
  <key>EnvironmentVariables</key>
  <dict>
{envs}
  </dict>
  <key>RunAtLoad</key><false/>
  <key>KeepAlive</key><false/>
  <key>StandardOutPath</key><string>{escape(log)}</string>
  <key>StandardErrorPath</key><string>{escape(log)}</string>
</dict>
</plist>
"""


def unit_path() -> str:
    if platform.system() == "Darwin":
        return os.path.expanduser(f"~/Library/LaunchAgents/{LAUNCHD_LABEL}.plist")
    xdg = (os.environ.get("XDG_CONFIG_HOME") or "").strip() or os.path.expanduser("~/.config")
    return os.path.join(xdg, "systemd", "user", f"{UNIT_NAME}.service")


def render_unit(cwd: str | None = None) -> tuple:
    """(path, text) of the user unit for service mode."""
    oc = find_opencode()
    cwd = den._work_cwd(cwd)
    argv = serve_argv(oc, password_path(), port())
    if platform.system() == "Darwin":
        log = os.path.join(den.den_dir(), "opencode-service.log")
        return unit_path(), launchd_plist(argv, cwd, log)
    return unit_path(), systemd_unit(argv, cwd)


def service_ctl(action: str) -> list:
    """The command that starts/stops/queries the user unit."""
    if platform.system() == "Darwin":
        dom = f"gui/{os.geteuid()}"
        return {"start": ["launchctl", "bootstrap", dom, unit_path()],
                "stop": ["launchctl", "bootout", f"{dom}/{LAUNCHD_LABEL}"],
                "status": ["launchctl", "print", f"{dom}/{LAUNCHD_LABEL}"]}[action]
    return ["systemctl", "--user", action, f"{UNIT_NAME}.service"]


#: launchctl bootstrap's exit codes when the label is already loaded
#: (5: "Bootstrap failed: 5: Input/output error", 37: "already in progress").
LAUNCHD_LOADED_RC = (5, 37)
START_WAIT_S = 15.0


def service_start(call=None, wait_s: float | None = None, sleep=time.sleep) -> int:
    """Start the service-mode user unit; the exit code for `den.sh opencode
    start`. The caller has checked the eval lock.

    systemd: `systemctl --user start` runs the unit. launchd: `bootstrap`
    only LOADS a job whose plist has RunAtLoad false (review U005-2), so the
    start is bootstrap (an already-loaded label is fine, once `print` shows
    it is there), then `kickstart` without -k (a running instance is left
    alone), then a wait for the port to answer."""
    call = call or subprocess.call
    if platform.system() != "Darwin":
        return call(service_ctl("start"))
    rc = call(service_ctl("start"))
    if rc in LAUNCHD_LOADED_RC and call(service_ctl("status"),
                                       stdout=subprocess.DEVNULL) == 0:
        rc = 0
    if rc != 0:
        print(f"launchctl bootstrap failed (exit {rc})", file=sys.stderr)
        return rc
    rc = call(["launchctl", "kickstart", f"gui/{os.geteuid()}/{LAUNCHD_LABEL}"])
    if rc != 0:
        print(f"launchctl kickstart failed (exit {rc})", file=sys.stderr)
        return rc
    deadline = time.monotonic() + (START_WAIT_S if wait_s is None else wait_s)
    while True:
        if port_open():
            return 0
        if time.monotonic() >= deadline:
            break
        sleep(0.25)
    print(f"the OpenCode service did not start listening on {LOOPBACK}:{port()}; "
          f"see {os.path.join(den.den_dir(), 'opencode-service.log')}", file=sys.stderr)
    return 1


# ---------------------------------------------------------------------------
# Doctor rows (scripts/doctor.sh prints them; nothing here changes anything)
# ---------------------------------------------------------------------------


def doctor_rows() -> list:
    """[(level, text, fix)] with level pass|warn|info."""
    rows = []
    try:
        oc = find_opencode()
        rows.append(("pass", f"opencode at {oc}", ""))
    except OpenCodeError as exc:
        rows.append(("warn", str(exc), "install OpenCode 2 (docs/BEAST_DEN_OPENCODE.md)"))
    pw = password_path()
    try:
        _check_secret_file(pw)
        rows.append(("pass", "OpenCode password file is 0600 and ours", ""))
    except FileNotFoundError:
        rows.append(("info", "no OpenCode password yet — generated on first start", ""))
    except OpenCodeError as exc:
        rows.append(("warn", f"OpenCode password file: {exc}",
                     f"rm {pw} and start the service again (a new password is generated)"))
    # Review 2026-12-15: the wrapper runs `serve --stdio`, so OpenCode drops
    # OPENCODE_PASSWORD from its environment once read and no tool, PTY or
    # shell it starts inherits it. That is not a fence against the account:
    # an agent runs as this user, and this user can read the 0600 file and
    # the server's start environment. Said, every time.
    rows.append(("warn", "OpenCode's agents run as this account: a prompt-injected agent "
                         "can read the den's OpenCode password (the 0600 file, or the "
                         "server's start environment) and call the service on loopback "
                         "directly, past the den's tiers, eval lock and audit",
                 "keep OpenCode's bash and external_directory permissions on `ask`; "
                 "DEN_OPENCODE=false when you do not need it (docs/BEAST_DEN_OPENCODE.md §1)"))
    home = os.path.realpath(os.path.expanduser("~"))
    with contextlib.suppress(OSError, ValueError, den.DenError):
        if home in den.work_roots():
            rows.append(("warn", "DEN_WORK_ROOTS includes the whole home directory: OpenCode's "
                                 "file routes reach everything there but the denied credential "
                                 "paths, and refuse outright while the service runs in ~ itself",
                         "set DEN_WORK_ROOTS to a work directory, e.g. ~/work "
                         "(docs/BEAST_DEN_OPENCODE.md)"))
    pr = probe()
    m = mode()
    if not pr["listening"]:
        rows.append(("info", f"OpenCode service ({m} mode) is not running on "
                             f"{LOOPBACK}:{pr['port']}", "./scripts/den.sh opencode start"))
    elif pr["password_enforced"] is False:
        rows.append(("warn", f"something on {LOOPBACK}:{pr['port']} answers OpenCode's API "
                             "without a password — not the den's service",
                     "stop it, or set DEN_OPENCODE_PORT to a free port"))
    elif pr["auth_ok"] is False:
        rows.append(("warn", f"the service on {LOOPBACK}:{pr['port']} refuses the den's "
                             "password", "./scripts/den.sh opencode stop && "
                                         "./scripts/den.sh opencode start"))
    elif pr["auth_ok"] is None:
        rows.append(("info", f"the service on {LOOPBACK}:{pr['port']} is starting "
                             "(or the password file is unreadable) — ask again shortly", ""))
    else:
        rows.append(("pass", f"OpenCode service up on {LOOPBACK}:{pr['port']} "
                             f"({m} mode), password enforced", ""))
    if own_service_remote():
        rows.append(("warn", "OpenCode's own background service has remote access "
                             "configured — `opencode service` dials the public "
                             "OpenTunnel relay (the den's service never does)",
                     "opencode service set remote false   # or: opencode service unset remote"))
    if m == "service" and not os.path.exists(unit_path()):
        rows.append(("info", "service mode, but no user unit is installed",
                     "./scripts/den.sh opencode unit --install"))
    return rows


# ---------------------------------------------------------------------------
# CLI: ./scripts/den.sh opencode …
# ---------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="den.sh opencode", description=(
        "beast-den M5: OpenCode's own service on loopback, behind the den gate. "
        "Off unless BEAST_DEN=true and DEN_OPENCODE=true."))
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start", help="start the service (a den terminal, or its user unit)")
    s.add_argument("--cwd")
    sub.add_parser("stop", help="stop the service")
    st = sub.add_parser("status", help="is it running, and what is it doing")
    st.add_argument("--json", action="store_true")
    sub.add_parser("doctor", help="report rows (doctor.sh prints them)")
    u = sub.add_parser("unit", help="print (or --install) the user unit for service mode")
    u.add_argument("--install", action="store_true")
    u.add_argument("--cwd")
    sub.add_parser("password-path", help="print where the password file is (never its content)")
    e = sub.add_parser("events", help="print the status changes the event stream reports")
    e.add_argument("--for", dest="duration", type=float, metavar="SECONDS")
    return p


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    if not den.enabled():
        print("beast-den is off (BEAST_DEN=false).", file=sys.stderr)
        return 3
    if not enabled():
        print("the den's OpenCode service is off (DEN_OPENCODE=false). Set "
              "DEN_OPENCODE=true in openbeast.conf to use it.", file=sys.stderr)
        return 3
    if os.geteuid() == 0:
        print("den.sh opencode: refusing to run as root.", file=sys.stderr)
        return 2
    if os.environ.get("OPENBEAST_DEN_TERMINAL"):
        print("den.sh opencode: refusing to run inside a den terminal.", file=sys.stderr)
        return 2
    try:
        if args.cmd == "password-path":
            print(password_path())
            return 0
        if args.cmd == "doctor":
            for level, text, fix in doctor_rows():
                print(f"{level}|{text}|{fix}")
            return 0
        if args.cmd == "status":
            pr = probe()
            live = _live_service_terms()
            out = {"mode": mode(), "port": pr["port"], "listening": pr["listening"],
                   "password_enforced": pr["password_enforced"], "auth_ok": pr["auth_ok"],
                   "terminal": live[0]["tid"] if live else None,
                   "password_file": password_path(),
                   "own_service_remote": own_service_remote()}
            if args.json:
                print(json.dumps(out, indent=1))
            else:
                state = "up" if pr["listening"] else "down"
                print(f"opencode service  {state} on {LOOPBACK}:{pr['port']} ({out['mode']} mode)")
                if out["terminal"]:
                    print(f"den terminal      {out['terminal']}")
                if pr["listening"]:
                    print(f"password          {'enforced' if pr['password_enforced'] else 'NOT enforced'}"
                          f"{'' if pr['auth_ok'] else ', the den password is refused'}")
            return 0
        if args.cmd == "unit":
            path, text = render_unit(args.cwd)
            if not args.install:
                sys.stdout.write(text)
                return 0
            ensure_password()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            den._atomic_write(path, text.encode())
            print(f"wrote {path} (not enabled, not started)")
            if platform.system() == "Darwin":
                print("start it: ./scripts/den.sh opencode start   "
                      "(launchctl bootstrap + kickstart)")
            else:
                print("then: systemctl --user daemon-reload && ./scripts/den.sh opencode start")
            return 0
        if args.cmd == "start":
            if mode() == "service":
                if not os.path.exists(unit_path()):
                    raise OpenCodeError("no user unit: ./scripts/den.sh opencode unit --install")
                lock = den.eval_lock_reason()
                if lock:
                    raise OpenCodeError(f"the OpenCode service waits while an eval runs: {lock}")
                ensure_password()
                return service_start()
            t = den.Den().new("opencode-service", None, cwd=args.cwd, started_by="cli")
            print(t["tid"])
            return 0
        if args.cmd == "stop":
            if mode() == "service":
                return subprocess.call(service_ctl("stop"))
            d = den.Den()
            live = [t for t in d.list() if t.get("recipe") == "opencode-service"
                    and t.get("state") == "live"]
            if not live:
                print("the OpenCode service is not running in a den terminal")
                return 0
            for t in live:
                d.kill(t["tid"])
                print(f"{t['tid']} exited")
            return 0
        if args.cmd == "events":
            def show(state, kind, _reps):
                print(f"opencode {state}{f' ({kind})' if kind else ''}", flush=True)
            w = EventWatcher(show)
            w.start()
            try:
                if args.duration:
                    time.sleep(args.duration)
                else:
                    while True:
                        time.sleep(3600)
            except KeyboardInterrupt:
                pass
            finally:
                w.stop()
            return 0
    except den.DenError as exc:
        print(f"den.sh opencode: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
