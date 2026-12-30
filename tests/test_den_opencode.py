#!/usr/bin/env python3
"""beast-den M5: OpenCode 2's own service behind the den gate.

What is pinned (docs/BEAST_DEN_OPENCODE.md):

  off by default   with DEN_OPENCODE unset (the den on), no /api/den/opencode
                   route, no opencode-* recipe, den.sh refuses the subcommand
  password         generated on first use, 0600, 256 bits, never rewritten;
                   a loose, linked or short file is refused
  wrapper          exactly two argv shapes (serve on 127.0.0.1, a TUI on
                   http://127.0.0.1:N); `pair`, `--service`, another host, a
                   loose password file are refused; the password reaches
                   OpenCode as OPENCODE_PASSWORD only, never argv; secrets and
                   OPENBEAST_* are scrubbed; auto-update and models fetch off
  recipes          opencode-service (one per host, free port) and
                   opencode-attach (needs a running service); eval interlock
  proxy            an allowlist: reads need den/den-read, writes need den and
                   a same origin; pairing, credentials, config, RPC and PTY
                   tokens are 404 and never reach OpenCode; the den's password
                   is added upstream, the caller's credential never forwarded;
                   no Set-Cookie / WWW-Authenticate comes back
  status           the event stream -> den_status: busy=working, a finished
                   turn=done, a permission or form=blocked, a failure=error;
                   no message text kept; pushes id-only through the den path
  units            service mode renders a systemd / launchd unit on loopback
  real OpenCode    (skipped loudly without `opencode`): 401 without the
                   password, 200 with it, and no relay egress from `serve`
                   even with remote configured in OpenCode's service.json

Run: python3 -m pytest tests/test_den_opencode.py -q
"""
import base64
import http.server
import json
import os
import shutil
import socket
import socketserver
import stat
import subprocess
import sys
import tempfile
import threading
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS = os.path.join(REPO, "agents")
TESTS = os.path.dirname(os.path.abspath(__file__))
for _p in (AGENTS, TESTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import chat_server  # noqa: E402
import den  # noqa: E402
import den_api  # noqa: E402
import den_opencode as oc  # noqa: E402
import den_status  # noqa: E402
from test_chat_server import Rig  # noqa: E402
from test_den_api import CHAT_KEY, DEN_KEY, READ_KEY, FakeHolder, add_entry, hdr  # noqa: E402

WRAPPER = os.path.join(REPO, "scripts", "den", "opencode-serve")
BASH = "/bin/bash"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------------------
# A fake OpenCode server (stdlib): Basic auth, a few routes, an event stream
# ---------------------------------------------------------------------------


class FakeOpenCode:
    """Binds port 0 unless told a port, and reports the one it got in
    .port: picking a free number first and binding it later races any other
    process on the host (ocenv's serve() exports .port as DEN_OPENCODE_PORT)."""

    def __init__(self, password: str, port: int | None = None):
        self.password = password
        self.seen = []                      # (method, path, headers, body)
        self.events = []                    # dicts to stream on /api/event
        self.pending_perms = []
        self.answer_401 = False
        self.location = None                # GET /api/location's directory
        self.ctype = {}                     # path -> Content-Type to answer with
        fake = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _auth_ok(self):
                want = "Basic " + base64.b64encode(f"opencode:{fake.password}".encode()).decode()
                return self.headers.get("Authorization") == want and not fake.answer_401

            def _send(self, code, body=b"", ctype="application/json", extra=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Set-Cookie", "oc=1")
                if code == 401:
                    self.send_header("WWW-Authenticate", 'Basic realm="Secure Area"')
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _handle(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                fake.seen.append((self.command, self.path, dict(self.headers), body))
                if not self._auth_ok():
                    return self._send(401, b'{"_tag":"UnauthorizedError"}')
                path = self.path.split("?", 1)[0]
                if path == "/api/event":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    self.wfile.write(b'data: {"type":"server.connected","data":{}}\n\n')
                    self.wfile.flush()
                    deadline = time.monotonic() + 3
                    sent = 0
                    while time.monotonic() < deadline:
                        while sent < len(fake.events):
                            self.wfile.write(b"data: " + json.dumps(fake.events[sent]).encode()
                                             + b"\n\n")
                            self.wfile.flush()
                            sent += 1
                        self.wfile.write(b": heartbeat\n\n")
                        self.wfile.flush()
                        time.sleep(0.05)
                    self.close_connection = True
                    return
                if path == "/api/permission/request":
                    return self._send(200, json.dumps({"location": {}, "data": fake.pending_perms}).encode())
                if path == "/api/form":
                    return self._send(200, b'{"location":{},"data":[]}')
                if path == "/api/location":
                    return self._send(200, json.dumps({"directory": fake.location}).encode())
                if path in fake.ctype:
                    return self._send(200, b"<script>alert(1)</script>", ctype=fake.ctype[path])
                if path.startswith("/api/session"):
                    return self._send(200, json.dumps({"data": [], "echo": body.decode()}).encode())
                return self._send(200, b'{"ok":true}')

            do_GET = do_POST = do_PATCH = do_DELETE = do_PUT = _handle

        class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.server = S(("127.0.0.1", port or 0), H)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture()
def ocenv(tmp_path, monkeypatch):
    """den + M5 on, a short den dir, a fake `opencode` executable, a port."""
    short = tempfile.mkdtemp(prefix="obdoc-", dir="/tmp")
    work = tmp_path / "work"
    (work / "proj").mkdir(parents=True)
    fake_oc = tmp_path / "bin" / "opencode"
    fake_oc.parent.mkdir()
    fake_oc.write_text("#!/bin/sh\nexit 0\n")
    fake_oc.chmod(0o755)
    port = free_port()
    monkeypatch.setenv("OPENBEAST_BEAST_DEN", "true")
    monkeypatch.setenv("BEAST_DEN", "true")
    monkeypatch.setenv("DEN_OPENCODE", "true")
    monkeypatch.setenv("DEN_OPENCODE_PORT", str(port))
    monkeypatch.setenv("OPENBEAST_DEN_OPENCODE_BIN", str(fake_oc))
    monkeypatch.setenv("OPENBEAST_DEN_DIR", os.path.join(short, "den"))
    monkeypatch.setenv("OPENBEAST_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
    monkeypatch.setenv("DEN_WORK_ROOTS", str(work))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    for k in ("DEN_OPENCODE_MODE", "OPENBEAST_DEN_OPENCODE_MODE", "OPENBEAST_EVAL",
              "OPENBEAST_TASK_PATHS", "OPENBEAST_DEN_TERMINAL",
              "OPENBEAST_DEN_OPENCODE_PORT"):     # it would win over serve()'s port
        monkeypatch.delenv(k, raising=False)
    env = {"tmp": tmp_path, "work": work, "port": port, "oc": str(fake_oc), "short": short}

    def serve(password):
        """A FakeOpenCode bound first, on a port the kernel picked, then
        exported as DEN_OPENCODE_PORT (no window for another process to take
        it). The caller closes it."""
        fake = FakeOpenCode(password)
        monkeypatch.setenv("DEN_OPENCODE_PORT", str(fake.port))
        env["port"] = fake.port
        return fake

    env["serve"] = serve
    yield env
    shutil.rmtree(short, ignore_errors=True)


# ---------------------------------------------------------------------------
# Off by default
# ---------------------------------------------------------------------------


def test_off_by_default_no_route_no_recipe(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_server, "_SCOPE_PREFIX", [])
    rig = Rig(tmp_path, monkeypatch)
    short = tempfile.mkdtemp(prefix="obdoc-", dir="/tmp")
    try:
        monkeypatch.setenv("OPENBEAST_BEAST_DEN", "true")
        monkeypatch.setenv("OPENBEAST_RUN_DIR", str(rig.run))
        monkeypatch.setenv("OPENBEAST_DEN_DIR", os.path.join(short, "den"))
        monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
        for k in ("DEN_OPENCODE", "OPENBEAST_DEN_OPENCODE"):
            monkeypatch.delenv(k, raising=False)
        monkeypatch.setattr(den_api, "make_holder", lambda d: FakeHolder())
        h = rig.enroll("den-dev", DEN_KEY, ["den"])
        c = rig.client
        assert rig._app.state.den is not None
        assert rig._app.state.den_opencode is None
        assert c.get("/api/den/opencode", headers=h).status_code == 404
        assert c.get("/api/den/opencode/api/session", headers=h).status_code == 404
        assert "opencode-service" not in c.get("/api/den/terms", headers=h).json()["recipes"]
        assert "opencode-service" not in den.recipes()
        with pytest.raises(den.DenError, match="unknown recipe"):
            den.plan_terminal("opencode-service")
        rig._app.state.den.stop()
    finally:
        shutil.rmtree(short, ignore_errors=True)


def test_cli_refuses_when_off(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
    for k in ("BEAST_DEN", "OPENBEAST_BEAST_DEN", "DEN_OPENCODE", "OPENBEAST_DEN_OPENCODE"):
        monkeypatch.delenv(k, raising=False)
    assert oc.main(["status"]) == 3
    monkeypatch.setenv("BEAST_DEN", "true")
    assert oc.main(["status"]) == 3          # den on, M5 off
    assert oc.enabled() is False


def test_den_sh_dispatches_opencode(ocenv):
    env = dict(os.environ)
    r = subprocess.run([BASH, os.path.join(REPO, "scripts", "den.sh"), "opencode",
                        "password-path"], capture_output=True, text=True, env=env, timeout=30)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == os.path.join(ocenv["short"], "den", "opencode.password")
    env.pop("DEN_OPENCODE")
    r = subprocess.run([BASH, os.path.join(REPO, "scripts", "den.sh"), "opencode", "status"],
                       capture_output=True, text=True, env=env, timeout=30)
    assert r.returncode == 3 and "DEN_OPENCODE=false" in r.stderr


def test_cli_refuses_inside_a_den_terminal(ocenv, monkeypatch):
    monkeypatch.setenv("OPENBEAST_DEN_TERMINAL", "d-1700000000-0badc0de")
    assert oc.main(["password-path"]) == 2


# ---------------------------------------------------------------------------
# The password file
# ---------------------------------------------------------------------------


def test_password_generated_once_0600(ocenv):
    path = oc.ensure_password()
    st = os.lstat(path)
    assert stat.S_IMODE(st.st_mode) == 0o600 and stat.S_ISREG(st.st_mode)
    pw = oc.read_password()
    assert len(pw) >= 40
    oc.ensure_password()
    assert oc.read_password() == pw, "an existing password is kept"
    assert stat.S_IMODE(os.lstat(os.path.dirname(path)).st_mode) == 0o700


def test_password_file_refusals(ocenv):
    path = oc.ensure_password()
    os.chmod(path, 0o640)
    with pytest.raises(oc.OpenCodeError, match="600"):
        oc.read_password()
    with pytest.raises(oc.OpenCodeError):
        oc.ensure_password()
    os.unlink(path)
    target = ocenv["tmp"] / "elsewhere"
    target.write_text("x" * 40)
    target.chmod(0o600)
    os.symlink(target, path)
    with pytest.raises(oc.OpenCodeError, match="regular"):
        oc.read_password()
    with pytest.raises(oc.OpenCodeError):
        oc.ensure_password()              # O_EXCL|O_NOFOLLOW: never writes through
    assert target.read_text() == "x" * 40
    os.unlink(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    os.write(fd, b"short\n")
    os.close(fd)
    with pytest.raises(oc.OpenCodeError, match="usable"):
        oc.read_password()


def test_basic_auth_header():
    assert oc.basic_auth("pw") == "Basic " + base64.b64encode(b"opencode:pw").decode()


# ---------------------------------------------------------------------------
# The wrapper (scripts/den/opencode-serve), under /bin/bash (3.2 on macOS)
# ---------------------------------------------------------------------------


def _echo_opencode(tmp_path):
    exe = tmp_path / "echo-opencode"
    exe.write_text("#!/bin/sh\n"
                   "printf 'ARGV:%s\\n' \"$*\"\n"
                   "env | sort\n")
    exe.chmod(0o755)
    return str(exe)


def _pwfile(tmp_path, content="p" * 43, mode=0o600):
    p = tmp_path / "pw"
    p.write_text(content + "\n")
    p.chmod(mode)
    return str(p)


def _wrap(args, env_extra=None):
    env = {"PATH": "/usr/bin:/bin", "HOME": "/tmp", "OPENBEAST_SECRET_THING": "x",
           "API_KEY": "leak", "GH_TOKEN": "leak", "SOME_PASSWORD": "leak",
           "OPENBEAST_DEN_TERMINAL": "d-1700000000-0badc0de",
           "CHAT_NOTIFY_URL": "https://ntfy.example/t"}
    env.update(env_extra or {})
    return subprocess.run([BASH, WRAPPER] + args, capture_output=True, text=True,
                          env=env, timeout=20)


def test_wrapper_serve_exact_shape_and_env(tmp_path):
    exe, pw = _echo_opencode(tmp_path), _pwfile(tmp_path)
    r = _wrap(["serve", pw, exe, "serve", "--hostname", "127.0.0.1", "--port", "49380"])
    assert r.returncode == 0, r.stderr
    out = r.stdout
    # --stdio: OpenCode drops OPENCODE_PASSWORD from its own environment once
    # read, so no tool or shell it starts inherits it (review 2026-12-15).
    assert "ARGV:serve --stdio --hostname 127.0.0.1 --port 49380\n" in out
    assert f"OPENCODE_PASSWORD={'p' * 43}\n" in out
    assert "p" * 43 not in out.split("ARGV:", 1)[1].split("\n", 1)[0], "never on argv"
    assert "OPENCODE_DISABLE_AUTOUPDATE=1" in out and "OPENCODE_DISABLE_MODELS_FETCH=1" in out
    for leak in ("OPENBEAST_SECRET_THING", "API_KEY=", "GH_TOKEN", "SOME_PASSWORD",
                 "CHAT_NOTIFY_URL"):
        assert leak not in out, leak
    assert "OPENBEAST_DEN_TERMINAL=d-1700000000-0badc0de" in out


def test_wrapper_attach_shape(tmp_path):
    exe, pw = _echo_opencode(tmp_path), _pwfile(tmp_path)
    r = _wrap(["attach", pw, exe, "--server", "http://127.0.0.1:49380", str(tmp_path)])
    assert r.returncode == 0, r.stderr
    assert f"ARGV:--server http://127.0.0.1:49380 {tmp_path}\n" in r.stdout
    assert f"OPENCODE_PASSWORD={'p' * 43}" in r.stdout


@pytest.mark.parametrize("args", [
    ["serve", "--hostname", "0.0.0.0", "--port", "49380"],
    ["serve", "--hostname", "127.0.0.1", "--port", "49380", "--service"],
    ["serve", "--service", "--hostname", "127.0.0.1", "--port", "49380"],
    ["pair", "--remote"],
    ["serve", "--hostname", "127.0.0.1", "--port", "49380;id"],
    ["serve", "--hostname", "192.0.2.20", "--port", "49380"],
    ["serve", "--hostname", "127.0.0.1", "--port", "49380", "--cors", "*"],
])
def test_wrapper_refuses_other_serve_shapes(tmp_path, args):
    exe, pw = _echo_opencode(tmp_path), _pwfile(tmp_path)
    r = _wrap(["serve", pw, exe] + args)
    assert r.returncode == 64 and "ARGV:" not in r.stdout, (args, r.stdout)


@pytest.mark.parametrize("args", [
    ["--server", "http://192.0.2.10:49380", "/tmp"],
    ["--server", "https://rig.tailnet.example:8445", "/tmp"],
    ["--server", "http://127.0.0.1:49380", "relative"],
    ["--server", "http://127.0.0.1:49380", "/tmp", "--auto"],
    ["pair", "--remote", "/tmp"],
])
def test_wrapper_refuses_other_attach_shapes(tmp_path, args):
    exe, pw = _echo_opencode(tmp_path), _pwfile(tmp_path)
    r = _wrap(["attach", pw, exe] + args)
    assert r.returncode == 64 and "ARGV:" not in r.stdout, args


def test_wrapper_refuses_loose_or_linked_password(tmp_path):
    exe = _echo_opencode(tmp_path)
    ok = ["serve", "--hostname", "127.0.0.1", "--port", "49380"]
    for mode in (0o640, 0o604, 0o660):
        pw = _pwfile(tmp_path, mode=mode)
        r = _wrap(["serve", pw, exe] + ok)
        assert r.returncode == 64 and "600" in r.stderr, oct(mode)
    pw = _pwfile(tmp_path)
    link = tmp_path / "pwlink"
    os.symlink(pw, link)
    assert _wrap(["serve", str(link), exe] + ok).returncode == 64
    assert _wrap(["serve", _pwfile(tmp_path, content="short"), exe] + ok).returncode == 64
    assert _wrap(["serve", pw, "opencode"] + ok).returncode == 64, "relative opencode"
    assert _wrap(["run", pw, exe] + ok).returncode == 64


# ---------------------------------------------------------------------------
# Recipes
# ---------------------------------------------------------------------------


def test_service_recipe_plan(ocenv):
    plan = den.plan_terminal("opencode-service", cwd=str(ocenv["work"] / "proj"))
    pwf = oc.password_path()
    assert plan["argv"] == [WRAPPER, "serve", pwf, ocenv["oc"], "serve", "--hostname",
                            "127.0.0.1", "--port", str(ocenv["port"])]
    assert os.path.exists(pwf), "the password is generated on first use"
    assert oc.read_password() not in json.dumps(plan)
    assert not plan["read_only"] and not plan["eval"]
    assert "opencode-service" in den.recipes() and "opencode-attach" in den.recipes()


def test_service_recipe_refusals(ocenv, monkeypatch):
    with pytest.raises(den.DenError, match="no argument"):
        den.plan_terminal("opencode-service", "x", cwd=str(ocenv["work"]))
    with pytest.raises(den.DenError, match="DEN_WORK_ROOTS"):
        den.plan_terminal("opencode-service", cwd="/")
    # a busy port
    with socket.socket() as s:
        s.bind(("127.0.0.1", ocenv["port"]))
        s.listen(1)
        with pytest.raises(den.DenError, match="in use"):
            den.plan_terminal("opencode-service", cwd=str(ocenv["work"]))
    # one per host
    with monkeypatch.context() as m:
        m.setattr(oc, "_live_service_terms", lambda: [{"tid": "d-1700000000-00000001"}])
        with pytest.raises(den.DenError, match="already runs"):
            den.plan_terminal("opencode-service", cwd=str(ocenv["work"]))
    # service mode: not a den terminal
    with monkeypatch.context() as m:
        m.setenv("DEN_OPENCODE_MODE", "service")
        with pytest.raises(den.DenError, match="user unit"):
            den.plan_terminal("opencode-service", cwd=str(ocenv["work"]))


def test_attach_recipe_needs_a_service(ocenv):
    with pytest.raises(den.DenError, match="not running"):
        den.plan_terminal("opencode-attach", cwd=str(ocenv["work"] / "proj"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", ocenv["port"]))
        s.listen(1)
        plan = den.plan_terminal("opencode-attach", cwd=str(ocenv["work"] / "proj"))
    assert plan["argv"][:3] == [WRAPPER, "attach", oc.password_path()]
    assert plan["argv"][3:] == [ocenv["oc"], "--server", f"http://127.0.0.1:{ocenv['port']}",
                                os.path.realpath(str(ocenv["work"] / "proj"))]


def test_wrapper_accepts_what_the_plan_builds(ocenv, tmp_path):
    """The two halves agree: the argv den_opencode plans passes the wrapper."""
    plan = den.plan_terminal("opencode-service", cwd=str(ocenv["work"]))
    exe = _echo_opencode(tmp_path)
    argv = list(plan["argv"])
    argv[3] = exe
    r = subprocess.run([BASH] + argv, capture_output=True, text=True, timeout=20,
                       env={"PATH": "/usr/bin:/bin"})
    assert r.returncode == 0, r.stderr
    assert f"--port {ocenv['port']}" in r.stdout


# ---------------------------------------------------------------------------
# The proxy allowlist
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("method,path,want", [
    ("GET", "api/session", ("content", "session")),
    ("GET", "api/session/ses_01ABC", ("content", "session-read")),
    ("GET", "api/session/ses_01ABC/message", ("content", "session-read")),
    ("GET", "api/event", ("content", "event")),
    ("GET", "api/permission/request", ("content", "permission")),
    ("GET", "api/fs/read/src/a.py", ("write", "fs-read")),     # review 2026-12-15
    ("GET", "api/fs/list", ("write", "fs")),
    ("GET", "api/fs/find", ("write", "fs")),
    ("POST", "api/session", ("write", "session-new")),
    ("POST", "api/session/ses_1/prompt", ("write", "session-act")),
    ("POST", "api/session/ses_1/permission/per_1/reply", ("write", "permission-reply")),
    ("POST", "api/session/ses_1/form/frm_1/reply", ("write", "form-reply")),
    ("DELETE", "api/session/ses_1", ("write", "session-delete")),
    ("PATCH", "api/session/ses_1", ("write", "session-edit")),
    ("POST", "api/pair", None),
    ("GET", "auth/connect/abc", None),
    ("GET", "api/credential", None),
    ("POST", "api/credential", None),
    ("GET", "api/config", None),
    ("PATCH", "api/experimental/config", None),
    ("POST", "api/rpc/x/y", None),
    ("POST", "api/pty/p1/connect-token", None),
    ("GET", "api/pty/p1/connect", None),
    ("POST", "api/integration/x/connect/key", None),
    ("POST", "api/plugin/update", None),
    ("POST", "api/debug/heap-dump", None),
    ("GET", "api/session/../config", None),
    ("GET", "api/fs/read/../../etc/passwd", None),
    ("GET", "api//session", None),
    ("PUT", "api/session/ses_1", None),
    ("GET", "", None),
    ("GET", "index.html", None),
    ("POST", "api/session/ses_1/permission", None),
])
def test_route_allowlist(method, path, want):
    assert oc.route_for(method, path) == want


# ---------------------------------------------------------------------------
# Status from the event stream
# ---------------------------------------------------------------------------


def _feed(model, *events):
    for ev in events:
        oc.apply_reports(model, oc.reports_for(ev))
    return model.state, model.kind


def test_event_mapping_states():
    m = den_status.StatusModel()
    assert _feed(m, {"type": "server.connected", "data": {}}) == ("idle", None)
    assert _feed(m, {"type": "session.status", "data": {"sessionID": "ses_a",
                                                         "status": {"type": "busy"}}}) == ("working", None)
    assert _feed(m, {"type": "permission.asked", "data": {
        "id": "per_1", "sessionID": "ses_a", "action": "bash",
        "resources": ["rm -rf TOPSECRET"], "message": "TOPSECRET"}}) == ("blocked", "permission")
    assert _feed(m, {"type": "permission.replied", "data": {
        "sessionID": "ses_a", "requestID": "per_1", "reply": "once"}}) == ("working", None)
    assert _feed(m, {"type": "form.created", "data": {"form": {
        "id": "frm_1", "sessionID": "ses_a", "title": "TOPSECRET", "fields": []}}}) == ("blocked", "question")
    assert _feed(m, {"type": "form.replied", "data": {"id": "frm_1", "sessionID": "ses_a",
                                                      "answer": {}}}) == ("working", None)
    assert _feed(m, {"type": "session.idle", "data": {"sessionID": "ses_a"}}) == ("done", None)
    assert _feed(m, {"type": "session.execution.failed",
                     "data": {"sessionID": "ses_b", "error": "TOPSECRET"}}) == ("error", None)
    assert _feed(m, {"type": "session.deleted", "data": {"sessionID": "ses_b"}}) == ("done", None)
    assert "TOPSECRET" not in repr(m), "no text from the stream is kept"


def test_event_mapping_idle_without_work_is_not_done():
    m = den_status.StatusModel()
    assert _feed(m, {"type": "session.status", "data": {"sessionID": "s",
                                                         "status": {"type": "idle"}}}) == ("idle", None)
    assert _feed(m, {"type": "session.execution.started", "data": {"sessionID": "s"}})[0] == "working"
    assert _feed(m, {"type": "session.execution.interrupted",
                     "data": {"sessionID": "s", "reason": "x"}})[0] == "idle"


def test_event_mapping_ignores_junk_and_hashes_long_ids():
    for junk in (None, [], "x", {"type": 3}, {"type": "permission.asked", "data": "x"},
                 {"type": "session.status", "data": {"status": {"type": "busy"}}},
                 {"type": "tui.toast.show", "data": {"message": "hi"}}):
        assert oc.reports_for(junk) == []
    r = oc.reports_for({"type": "session.status", "data": {
        "sessionID": "x" * 200 + "/../../", "status": {"type": "busy"}}})
    assert len(r) == 1 and r[0].id.startswith("opencode/h") and "/.." not in r[0].id


def test_seed_reports_pending_permissions():
    m = den_status.StatusModel()
    oc.apply_reports(m, oc.seed_reports(
        {"data": [{"id": "per_9", "sessionID": "ses_z", "action": "edit", "resources": []}]},
        {"data": []}))
    assert (m.state, m.kind) == ("blocked", "permission")


def test_sse_decoder():
    d = oc.SseDecoder()
    out = [d.line(x) for x in (b": heartbeat\n", b"\n", b"event: m\n", b"data: {\"a\":\n",
                               b"data: 1}\n", b"\n", b"data:x\r\n", b"\r\n")]
    assert [o for o in out if o is not None] == ['{"a":\n1}', "x"]


def test_watcher_reads_fake_stream(ocenv):
    pw = oc.read_password(oc.ensure_password())
    fake = ocenv["serve"](pw)
    fake.pending_perms = [{"id": "per_0", "sessionID": "ses_0", "action": "x", "resources": []}]
    fake.events = [{"type": "session.status", "data": {"sessionID": "ses_1", "status": {"type": "busy"}}}]
    seen = []
    w = oc.EventWatcher(lambda s, k, r: seen.append((s, k)), timeout=5)
    try:
        w.read_once()
    finally:
        fake.close()
    assert ("blocked", "permission") in seen, seen        # seeded on connect
    assert w.events >= 2
    auths = {h.get("Authorization") for _, p, h, _ in fake.seen}
    assert auths == {oc.basic_auth(pw)}


def test_probe_against_fake(ocenv):
    pw = oc.read_password(oc.ensure_password())
    fake = ocenv["serve"](pw)
    try:
        pr = oc.probe()
        assert pr == {"port": ocenv["port"], "listening": True, "password_enforced": True,
                      "auth_ok": True}
        rows = oc.doctor_rows()
        assert any(lv == "pass" and "password enforced" in t for lv, t, _ in rows), rows
    finally:
        fake.close()
    pr = oc.probe()
    assert pr["listening"] is False


def test_doctor_warns_about_opencodes_own_remote(ocenv):
    cfg = ocenv["tmp"] / "xdg" / "opencode"
    cfg.mkdir(parents=True)
    (cfg / "service.json").write_text(json.dumps({"remote": {"route": "abc"}}))
    rows = oc.doctor_rows()
    assert any(lv == "warn" and "OpenTunnel" in t for lv, t, _ in rows)
    (cfg / "service.json").write_text(json.dumps({"password": "x"}))
    assert not any("OpenTunnel" in t for _, t, _ in oc.doctor_rows())


# ---------------------------------------------------------------------------
# Through beast-chat: tiers, the allowlist, the password, status and push
# ---------------------------------------------------------------------------


@pytest.fixture()
def ocworld(ocenv, tmp_path, monkeypatch):
    monkeypatch.setattr(chat_server, "_SCOPE_PREFIX", [])
    rig = Rig(tmp_path, monkeypatch)
    monkeypatch.setenv("OPENBEAST_RUN_DIR", str(rig.run))
    monkeypatch.setenv("OPENBEAST_CHAT_AUTH_RECHECK_S", "0.05")
    holder = FakeHolder()
    monkeypatch.setattr(den_api, "make_holder", lambda d: holder)
    monkeypatch.setattr(den_api, "mem_available_gib", lambda: None)
    pw = oc.read_password(oc.ensure_password())
    fake = ocenv["serve"](pw)
    w = dict(ocenv, rig=rig, holder=holder, fake=fake, pw=pw)
    w["den"] = rig.enroll("den-dev", DEN_KEY, ["den"])
    w["read"] = rig.enroll("read-dev", READ_KEY, ["den-read"])
    w["chat"] = rig.enroll("chat-dev", CHAT_KEY, ["chat"])
    rig.client
    w["api"] = rig._app.state.den
    w["bridge"] = rig._app.state.den_opencode
    yield w
    w["api"].stop()
    fake.close()


def test_proxy_tiers(ocworld):
    c, w = ocworld["rig"].client, ocworld
    url = "/api/den/opencode/api/session"
    assert c.get(url).status_code == 404, "a login alone never reads"
    assert c.get(url, headers=w["chat"]).status_code == 404, "chat is not den"
    assert c.get(url, headers=w["read"]).status_code == 200
    assert c.get(url, headers=w["den"]).status_code == 200
    assert c.post(url, headers=hdr(w["read"]), json={}).status_code == 404, "den-read never writes"
    assert c.post(url, headers=hdr(w["chat"]), json={}).status_code == 404
    r = c.post(url, headers=hdr(w["den"]), json={"title": "hello"})
    assert r.status_code == 200 and json.loads(r.json()["echo"]) == {"title": "hello"}
    foreign = dict(w["den"], Origin="https://evil.example")
    assert c.post(url, headers=foreign, json={}).status_code == 404
    assert c.get("/api/den/opencode", headers=w["read"]).json()["password_enforced"] is True


def test_proxy_injects_password_and_forwards_no_credential(ocworld):
    c, w = ocworld["rig"].client, ocworld
    w["fake"].seen.clear()
    r = c.get("/api/den/opencode/api/session?limit=5", headers=dict(w["den"], Cookie="a=b"))
    assert r.status_code == 200
    assert "set-cookie" not in r.headers and "www-authenticate" not in r.headers
    method, path, headers, _ = w["fake"].seen[-1]
    assert (method, path) == ("GET", "/api/session?limit=5")
    assert headers.get("Authorization") == oc.basic_auth(w["pw"])
    low = {k.lower() for k in headers}
    assert not low & {"cookie", "tailscale-user-login", "x-openbeast-local", "origin"}
    assert DEN_KEY not in json.dumps(headers)


def test_proxy_unpublished_paths_never_reach_opencode(ocworld):
    c, w = ocworld["rig"].client, ocworld
    w["fake"].seen.clear()
    for method, path in (("POST", "api/pair"), ("GET", "api/credential"),
                         ("GET", "api/config"), ("POST", "api/rpc/a/b"),
                         ("GET", "api/session/%2e%2e/config"),
                         ("POST", "api/pty/p/connect-token"), ("GET", "doc")):
        r = c.request(method, f"/api/den/opencode/{path}", headers=hdr(w["den"]))
        assert r.status_code == 404, (method, path, r.status_code)
    assert w["fake"].seen == []
    audit = (w["rig"].run / "den-audit.jsonl").read_text()
    assert "not published" in audit
    assert w["pw"] not in audit and DEN_KEY not in audit


def test_proxy_upstream_down_and_refused(ocworld):
    c, w = ocworld["rig"].client, ocworld
    w["fake"].answer_401 = True
    r = c.get("/api/den/opencode/api/session", headers=w["den"])
    assert r.status_code == 502 and w["pw"] not in r.text
    w["fake"].close()
    r = c.get("/api/den/opencode/api/session", headers=w["den"])
    assert r.status_code == 503


def test_proxy_event_stream(ocworld):
    c, w = ocworld["rig"].client, ocworld
    w["fake"].events = [{"type": "session.status", "data": {"sessionID": "s1",
                                                            "status": {"type": "busy"}}}]
    got = b""
    with c.stream("GET", "/api/den/opencode/api/event", headers=w["read"]) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        for chunk in r.iter_bytes():
            got += chunk
            if b"session.status" in got:
                break
    assert b"server.connected" in got and b"session.status" in got


def test_status_lands_on_the_service_terminal_and_pushes_id_only(ocworld):
    w, api, bridge = ocworld, ocworld["api"], ocworld["bridge"]
    sent = []

    class N:
        public_url = "https://chat.example"

        def send(self, **kw):
            sent.append(kw)
            return True

    api.notifier = N()
    tid = add_entry(w, recipe="opencode-service", arg=None)
    bridge.watcher.resync(None, None)                  # first sight: silent
    bridge.watcher.handle({"type": "session.status", "data": {
        "sessionID": "ses_1", "status": {"type": "busy"}}})
    bridge.watcher.handle({"type": "permission.asked", "data": {
        "id": "per_1", "sessionID": "ses_1", "action": "bash",
        "resources": ["TOPSECRET"], "message": "TOPSECRET"}})
    assert api.models[tid].state == "blocked" and api.models[tid].kind == "permission"
    deadline = time.monotonic() + 5
    while not sent and time.monotonic() < deadline:
        time.sleep(0.02)
    assert [m["title"] for m in sent] == [f"den local {tid[-8:]} blocked"]
    assert "TOPSECRET" not in json.dumps(sent)
    view = w["rig"].client.get("/api/den/terms", headers=w["den"]).json()["terms"]
    assert [t["status"]["state"] for t in view if t["tid"] == tid] == ["blocked"]


def test_service_mode_push_names_the_service(ocworld):
    api, bridge = ocworld["api"], ocworld["bridge"]
    sent = []

    class N:
        public_url = "https://chat.example"

        def send(self, **kw):
            sent.append(kw)
            return True

    api.notifier = N()
    bridge.watcher.resync(None, None)
    bridge.watcher.handle({"type": "session.execution.started", "data": {"sessionID": "s"}})
    bridge.watcher.handle({"type": "session.execution.failed", "data": {"sessionID": "s",
                                                                        "error": "TOPSECRET"}})
    deadline = time.monotonic() + 5
    while not sent and time.monotonic() < deadline:
        time.sleep(0.02)
    assert [m["title"] for m in sent] == ["den local opencode error"]
    assert sent[0]["click"] == "https://chat.example/#/den"
    assert "TOPSECRET" not in json.dumps(sent)


def test_eval_interlock_refuses_opencode_recipes(ocworld, monkeypatch):
    c, w = ocworld["rig"].client, ocworld
    monkeypatch.setenv("OPENBEAST_EVAL", "1")
    w["fake"].close()                                  # free the port for the plan
    r = c.post("/api/den/terms", headers=hdr(w["den"]),
               json={"recipe": "opencode-service", "cwd": str(w["work"]), "dry_run": True})
    assert r.status_code == 409 and "eval" in r.json()["detail"]


def test_service_recipe_through_the_api(ocworld):
    c, w = ocworld["rig"].client, ocworld
    w["fake"].close()
    body = {"recipe": "opencode-service", "cwd": str(w["work"] / "proj")}
    dry = c.post("/api/den/terms", headers=hdr(w["den"]), json=dict(body, dry_run=True))
    assert dry.status_code == 200, dry.text
    assert dry.json()["argv"][1] == "serve" and "127.0.0.1" in dry.json()["argv"]
    r = c.post("/api/den/terms", headers=hdr(w["den"]),
               json=dict(body, confirm_sha256=dry.json()["plan_sha256"]))
    assert r.status_code == 201, r.text
    tid = r.json()["term"]["tid"]
    assert w["holder"].panes[tid]
    assert w["pw"] not in json.dumps(r.json()) + json.dumps(dry.json())


# ---------------------------------------------------------------------------
# Service mode units
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("system", ["Linux", "Darwin"])
def test_units_render_loopback_only(ocenv, monkeypatch, system):
    monkeypatch.setattr(oc.platform, "system", lambda: system)
    monkeypatch.setenv("HOME", str(ocenv["tmp"] / "home"))
    path, text = oc.render_unit(str(ocenv["work"]))
    assert "127.0.0.1" in text and str(ocenv["port"]) in text
    assert "--service" not in text and " pair" not in text and "0.0.0.0" not in text
    assert oc.WRAPPER in text and oc.password_path() in text
    if system == "Linux":
        assert path.endswith("systemd/user/beast-den-opencode.service")
        assert "ExecStart=" in text and "openbeast-stack" not in text.split("[Service]")[1]
    else:
        assert path.endswith("Library/LaunchAgents/local.openbeast.den-opencode.plist")
        assert "<key>RunAtLoad</key><false/>" in text
    assert oc.service_ctl("start")[0] in ("systemctl", "launchctl")


def test_unit_install_writes_without_starting(ocenv, monkeypatch, capsys):
    monkeypatch.setattr(oc.platform, "system", lambda: "Linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(ocenv["tmp"] / "cfg"))
    monkeypatch.setenv("DEN_OPENCODE_MODE", "service")
    called = []
    monkeypatch.setattr(oc.subprocess, "call", lambda argv: called.append(argv) or 0)
    assert oc.main(["unit", "--install", "--cwd", str(ocenv["work"])]) == 0
    p = ocenv["tmp"] / "cfg" / "systemd" / "user" / "beast-den-opencode.service"
    assert p.exists() and stat.S_IMODE(p.stat().st_mode) == 0o600
    assert called == [], "install never starts anything"
    assert oc.main(["start"]) == 0
    assert called == [["systemctl", "--user", "start", "beast-den-opencode.service"]]
    assert oc.main(["stop"]) == 0
    assert called[-1] == ["systemctl", "--user", "stop", "beast-den-opencode.service"]


# ---------------------------------------------------------------------------
# Real OpenCode (skips loudly without it)
# ---------------------------------------------------------------------------


def _real_opencode():
    for c in (shutil.which("opencode"), "/opt/homebrew/bin/opencode"):
        if c and os.access(c, os.X_OK):
            return c
    return None


@pytest.mark.skipif(_real_opencode() is None, reason="SKIPPED LOUDLY: no opencode on this host")
def test_real_opencode_password_and_no_relay_egress(tmp_path):
    """The wrapper around the real `opencode serve`: 401 without the
    password, 200 with it, and no connection toward the OpenTunnel relay,
    even with `remote` set in OpenCode's own service.json. All egress is
    pointed at a local listener that only records what was attempted."""
    real = os.path.realpath(_real_opencode())
    xdg = tmp_path / "x"
    for d in ("cfg/opencode", "data", "state", "cache"):
        (xdg / d).mkdir(parents=True)
    (xdg / "cfg/opencode/service.json").write_text(json.dumps(
        {"remote": {"route": "deadbeefdeadbeef"}, "remoteAccepted": True}))
    pw = _pwfile(tmp_path, content="t" * 43)
    attempts = []
    trap = socket.socket()
    trap.bind(("127.0.0.1", 0))
    trap.listen(16)
    trap.settimeout(0.2)
    stop = threading.Event()

    def record():
        while not stop.is_set():
            try:
                conn, _ = trap.accept()
            except OSError:
                continue
            with conn:
                conn.settimeout(1)
                try:
                    attempts.append(conn.recv(200).split(b"\r\n")[0])
                except OSError:
                    attempts.append(b"?")

    threading.Thread(target=record, daemon=True).start()
    proxy = f"http://127.0.0.1:{trap.getsockname()[1]}"
    port = free_port()
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "XDG_CONFIG_HOME": str(xdg / "cfg"),
           "XDG_DATA_HOME": str(xdg / "data"), "XDG_STATE_HOME": str(xdg / "state"),
           "XDG_CACHE_HOME": str(xdg / "cache"), "HTTPS_PROXY": proxy, "HTTP_PROXY": proxy,
           "ALL_PROXY": proxy, "NO_PROXY": "127.0.0.1,localhost"}
    proc = subprocess.Popen([BASH, WRAPPER, "serve", pw, real, "serve", "--hostname",
                             "127.0.0.1", "--port", str(port)], env=env, cwd=str(tmp_path),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 30
        while not oc.port_open(port) and time.monotonic() < deadline:
            time.sleep(0.2)
        assert oc.port_open(port), "opencode serve did not come up"
        st, _, _ = oc.request("GET", "/api/session", p=port, auth=False)
        assert st == 401
        st = None
        while time.monotonic() < deadline:       # 503 while it warms up
            st, _, _ = oc.request("GET", "/api/session", p=port, pw="t" * 43)
            if st == 200:
                break
            time.sleep(0.3)
        assert st == 200
        time.sleep(6)          # the relay is dialled within ~1 s under --service
        assert not [a for a in attempts if b"opentunnel" in a.lower()], attempts
        assert attempts == [], f"unexpected egress from opencode serve: {attempts}"
        # Review 2026-12-15: under `serve --stdio` no child inherits the
        # password. The session shell action runs a command as the agent's
        # shell tool would; plain `serve` showed OPENCODE_PASSWORD here.
        st, _, raw = oc.request("POST", "/api/session", p=port, pw="t" * 43, body=b"{}",
                                headers={"Content-Type": "application/json"})
        assert st == 200, raw
        doc = json.loads(raw)
        sid = doc.get("id") or (doc.get("data") or {}).get("id")
        cmd = json.dumps({"command": "echo ENV-$(env | grep -c PASSWORD)-END"}).encode()
        st, _, raw = oc.request("POST", f"/api/session/{sid}/shell", p=port, pw="t" * 43,
                                body=cmd, headers={"Content-Type": "application/json"},
                                timeout=30)
        assert st in (200, 204), raw
        out = b""
        end = time.monotonic() + 20
        while b"-END" not in out and time.monotonic() < end:
            _, _, out = oc.request("GET", f"/api/session/{sid}/message", p=port, pw="t" * 43)
            time.sleep(0.3)
        assert b"ENV-0-END" in out.replace(b"\\n", b"\n"), out[-400:]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        stop.set()
        trap.close()


# Review 2026-12-15: D8 covers the OpenCode recipes, its proxy and service start.
def test_eval_lock_refuses_opencode_service_from_the_cli(ocenv, monkeypatch):
    monkeypatch.setattr(den, "eval_lock_reason", lambda: "arm X")
    # A fake holder: if the refusal ever moved after the spawn, a real one
    # would start a tmux server and an opencode terminal nothing stops.
    holder = FakeHolder()
    with pytest.raises(den.DenError, match="eval"):
        den.Den(holder=holder).new("opencode-service", None, cwd=str(ocenv["work"] / "proj"))
    assert holder.terminals() == {}


def test_eval_lock_refuses_service_mode_start(ocenv, monkeypatch, capsys):
    monkeypatch.setenv("DEN_OPENCODE_MODE", "service")
    monkeypatch.setattr(oc, "unit_path", lambda: str(ocenv["tmp"] / "unit"))
    (ocenv["tmp"] / "unit").write_text("x")
    monkeypatch.setattr(den, "eval_lock_reason", lambda: "arm X")
    called = []
    monkeypatch.setattr(oc.subprocess, "call", lambda *a, **k: called.append(a) or 0)
    assert oc.main(["start"]) == 1
    assert not called and "eval" in capsys.readouterr().err


def test_proxy_refuses_writes_while_an_eval_runs(ocworld, monkeypatch):
    c, w = ocworld["rig"].client, ocworld
    monkeypatch.setenv("OPENBEAST_EVAL", "1")
    url = "/api/den/opencode/api/session"
    w["fake"].seen.clear()
    r = c.post(url, headers=hdr(w["den"]), json={"title": "x"})
    assert r.status_code == 409 and "eval" in r.json()["detail"]
    assert not [s for s in w["fake"].seen if s[0] == "POST"]
    assert c.get(url, headers=w["den"]).status_code == 200      # reads still pass


# Review 2026-12-15: the service-mode unit sits under M4's controls.
def test_service_unit_is_under_the_dens_m4_controls(ocenv, monkeypatch):
    import den_spark
    monkeypatch.setattr(oc.platform, "system", lambda: "Linux")
    _path, text = oc.render_unit(str(ocenv["work"]))
    svc = text.split("[Service]")[1]
    assert "Slice=beast-den.slice" in svc and "OOMScoreAdjust=1000" in svc
    assert "Restart=no" in svc and "Restart=on-failure" not in svc
    assert "\n[Install]" not in text and "WantedBy" not in text   # never at boot
    monkeypatch.setattr(den_spark, "mem_max_gib", lambda: 2.0)
    _path, text = oc.render_unit(str(ocenv["work"]))
    assert f"MemoryMax={2 * 1024 ** 3}" in text and "MemorySwapMax=0" in text


def test_drain_stops_the_opencode_service(monkeypatch):
    import den_spark
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(den_spark.shutil, "which", lambda n: "/usr/bin/systemctl")
    assert den_spark._opencode_service_drain(True, run=run) == "beast-den-opencode.service"
    assert calls == [["systemctl", "--user", "is-active", "--quiet",
                      "beast-den-opencode.service"]]
    calls.clear()
    den_spark._opencode_service_drain(False, run=run)
    assert calls[-2] == ["systemctl", "--user", "stop", "beast-den-opencode.service"]
    for results, success in [([0, 1], False), ([0, 0, 0], False), ([0, 0, 3], True)]:
        def fake(a, **kw):
            return subprocess.CompletedProcess(a, results.pop(0))
        assert bool(den_spark._opencode_service_drain(False, run=fake)) == success
    calls.clear()
    assert den_spark._opencode_service_drain(
        False, run=lambda a, **k: calls.append(a) or subprocess.CompletedProcess(a, 3)) is None
    assert len(calls) == 1                                       # not running: no stop


# Review 2026-12-15: mode S never offers recipes that cannot start there.
def test_mode_s_does_not_offer_the_opencode_recipes(ocenv, monkeypatch):
    monkeypatch.setenv("DEN_MODE", "S")
    assert not set(den.OPENCODE_RECIPES) & set(den.recipes())
    for r in den.OPENCODE_RECIPES:
        with pytest.raises(den.DenError, match="mode S"):
            den.plan_terminal(r, None, cwd=str(ocenv["work"] / "proj"))
    monkeypatch.setenv("DEN_MODE", "O")
    assert set(den.OPENCODE_RECIPES) <= set(den.recipes())


# Review 2026-12-15: the password goes only to this account's own listener.
def test_proc_net_tcp_listener_uids(tmp_path):
    f = tmp_path / "tcp"
    f.write_text(
        "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
        "   0: 0100007F:C0E4 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1001        0 1\n"
        "   1: 0100007F:C0E4 0100007F:9999 01 00000000:00000000 00:00000000 00000000  1000        0 2\n"
        "   2: 00000000:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 3\n")
    assert oc._proc_net_listener_uids(0xC0E4, str(f)) == {1001}
    assert oc._proc_net_listener_uids(0x1F90, str(f)) == {0}
    assert oc._proc_net_listener_uids(1, str(f)) == set()
    assert oc._proc_net_listener_uids(1, str(tmp_path / "absent")) is None


def test_no_password_to_a_listener_of_another_account(ocenv, monkeypatch):
    pw = oc.read_password(oc.ensure_password())
    fake = ocenv["serve"](pw)
    try:
        oc._OWNER_OK.clear()
        monkeypatch.setattr(oc, "_proc_net_listener_uids", lambda p, path=None: {os.geteuid() + 1})
        monkeypatch.setattr(oc, "_lsof_listener_uids", lambda p, run=None: {os.geteuid() + 1})
        fake.seen.clear()
        with pytest.raises(den.DenError, match="not this account"):
            oc.request("GET", "/api/session", p=ocenv["port"])
        w = oc.EventWatcher(lambda *a: None, timeout=2)
        w.read_once()
        assert "not this account" in w.problem
        assert not [h for _, _, h, _ in fake.seen if h.get("Authorization")]
        assert oc.probe()["auth_ok"] is None
        # ours again: it goes through
        oc._OWNER_OK.clear()
        monkeypatch.setattr(oc, "_proc_net_listener_uids", lambda p, path=None: {os.geteuid()})
        monkeypatch.setattr(oc, "_lsof_listener_uids", lambda p, run=None: {os.geteuid()})
        assert oc.request("GET", "/api/session", p=ocenv["port"])[0] == 200
    finally:
        fake.close()
        oc._OWNER_OK.clear()


def test_the_real_check_accepts_our_own_listener(ocenv):
    pw = oc.read_password(oc.ensure_password())
    fake = ocenv["serve"](pw)
    try:
        oc._OWNER_OK.clear()
        oc.check_listener_is_ours(ocenv["port"])         # /proc/net/tcp or lsof, live
    finally:
        fake.close()
        oc._OWNER_OK.clear()


# ---------------------------------------------------------------------------
# Review 2026-12-15 (adversarial review of #440)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("query", [
    "location%5Bdirectory%5D=/", "location[directory]=/", "location=/",
    "directory=/home", "project=x", "subpath=a", "limit=5&location%5Bdirectory%5D=%2F",
    "LOCATION=/", "limit=1;location=/", "workspace=w"])
def test_query_refuses_location_and_unknown_names(query):
    with pytest.raises(oc.ProxyRefusal) as e:
        oc.clean_query(query)
    assert e.value.status == 400


def test_query_allowlist_is_reencoded():
    pairs, q = oc.clean_query("limit=5&search=a+b&path=src%2Fx")
    assert pairs == [("limit", "5"), ("search", "a b"), ("path", "src/x")]
    assert q == "limit=5&search=a%20b&path=src%2Fx"
    assert oc.clean_query("") == ([], "")


def test_body_may_not_choose_where_to_run():
    oc.check_body(b"")
    oc.check_body(b'{"title": "location directory are fine as words"}')
    for bad in (b'{"location": {"directory": "/"}}', b'{"directory": "/etc"}'):
        with pytest.raises(oc.ProxyRefusal, match="may not set"):
            oc.check_body(bad)
    with pytest.raises(oc.ProxyRefusal, match="JSON"):
        oc.check_body(b"not json")


def test_confine_fs(tmp_path):
    work = tmp_path / "work"
    (work / "proj").mkdir(parents=True)
    (work / "proj" / "a.txt").write_text("a")
    secret = tmp_path / "home" / ".ssh"
    secret.mkdir(parents=True)
    (secret / "id_ed25519").write_text("k")
    os.symlink(secret, work / "proj" / "keys")
    roots, deny = [os.path.realpath(work)], [os.path.realpath(work / "proj" / ".den")]
    loc = str(work / "proj")
    oc.confine_fs("fs-read", "api/fs/read/a.txt", [], loc, roots, deny)
    oc.confine_fs("fs", "api/fs/list", [("path", ".")], loc, roots, deny)
    for name, path, pairs in (("fs-read", "api/fs/read/keys/id_ed25519", []),
                              ("fs", "api/fs/list", [("path", "keys")]),
                              ("fs", "api/fs/list", [("path", "../../home")]),
                              ("fs", "api/fs/list", [("path", "/etc")]),
                              ("fs-read", "api/fs/read/.den/opencode.password", [])):
        with pytest.raises(oc.ProxyRefusal) as e:
            oc.confine_fs(name, path, pairs, loc, roots, deny)
        assert e.value.status == 403, (name, path, pairs)
    with pytest.raises(oc.ProxyRefusal, match="outside"):
        oc.confine_fs("fs", "api/fs/find", [], str(tmp_path / "home"), roots, deny)
    with pytest.raises(oc.ProxyRefusal) as e:
        oc.confine_fs("fs", "api/fs/find", [], None, roots, deny)
    assert e.value.status == 503


def test_response_headers_never_carry_an_active_type():
    h = oc.response_headers("fs-read", {"content-type": "text/html", "etag": "x"})
    assert h["content-type"] == "application/octet-stream"
    assert h["content-disposition"] == "attachment" and h["etag"] == "x"
    for route, upstream, want in (("session", "application/json", "application/json"),
                                  ("session", "text/html; charset=utf-8", "application/octet-stream"),
                                  ("session", "image/svg+xml", "application/octet-stream"),
                                  ("session", "", "application/octet-stream")):
        h = oc.response_headers(route, {"content-type": upstream, "set-cookie": "a=b"})
        assert h["content-type"] == want
        assert h["X-Content-Type-Options"] == "nosniff"
        assert "sandbox" in h["Content-Security-Policy"] and "set-cookie" not in h


def test_proxy_fs_is_write_tier_and_confined(ocworld):
    c, w = ocworld["rig"].client, ocworld
    proj = w["work"] / "proj"
    (proj / "page.html").write_text("<script>alert(1)</script>")
    outside = w["tmp"] / "outside"
    outside.mkdir()
    (outside / "secret").write_text("s")
    os.symlink(outside, proj / "out")
    w["fake"].location = str(proj)
    w["fake"].ctype["/api/fs/read/page.html"] = "text/html"
    url = "/api/den/opencode/api/fs/read/page.html"
    assert c.get(url, headers=w["read"]).status_code == 404, "den-read never reads files"
    assert c.get(url, headers=dict(w["den"], Origin="https://evil.example")).status_code == 404
    r = c.get(url, headers=w["den"])
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["content-disposition"] == "attachment"
    assert "sandbox" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    w["fake"].seen.clear()
    assert c.get("/api/den/opencode/api/fs/read/out/secret", headers=w["den"]).status_code == 403
    assert c.get("/api/den/opencode/api/fs/list?path=out", headers=w["den"]).status_code == 403
    assert not [p for _, p, _, _ in w["fake"].seen if "/api/fs/" in p]


def test_proxy_refuses_location_in_query_and_body(ocworld):
    c, w = ocworld["rig"].client, ocworld
    w["fake"].location = str(w["work"] / "proj")
    w["fake"].seen.clear()
    for path in ("api/fs/read/a.txt?location%5Bdirectory%5D=/Users",
                 "api/vcs/diff?location%5Bdirectory%5D=%2Fetc",
                 "api/session?directory=/", "api/agent?location=x"):
        r = c.get(f"/api/den/opencode/{path}", headers=w["den"])
        assert r.status_code == 400, (path, r.status_code)
    r = c.post("/api/den/opencode/api/session", headers=hdr(w["den"]),
               json={"location": {"directory": "/"}})
    assert r.status_code == 400 and "may not set" in r.json()["detail"]
    assert w["fake"].seen == [], "nothing refused reached OpenCode"
    audit = (w["rig"].run / "den-audit.jsonl").read_text()
    assert w["pw"] not in audit


def test_launchd_plist_never_restarts(ocenv, monkeypatch):
    monkeypatch.setattr(oc.platform, "system", lambda: "Darwin")
    monkeypatch.setenv("HOME", str(ocenv["tmp"] / "home"))
    _path, text = oc.render_unit(str(ocenv["work"]))
    assert "<key>KeepAlive</key><false/>" in text and "SuccessfulExit" not in text
    assert "<key>RunAtLoad</key><false/>" in text


def test_systemd_values_escape_specifiers_and_refuse_newlines(ocenv, monkeypatch):
    monkeypatch.setattr(oc.platform, "system", lambda: "Linux")
    monkeypatch.setenv("LANG", "en_US.UTF-8%n")
    _path, text = oc.render_unit(str(ocenv["work"]))
    assert 'Environment="LANG=en_US.UTF-8%%n"' in text
    assert oc._unit_value("a$b", exec_line=True) == "a$$b"
    monkeypatch.setenv("TZ", "UTC\nExecStartPre=/bin/sh -c id")
    with pytest.raises(oc.OpenCodeError, match="line break"):
        oc.render_unit(str(ocenv["work"]))


def test_doctor_warns_that_the_account_can_read_the_password(ocenv):
    rows = oc.doctor_rows()
    assert any(lv == "warn" and "prompt-injected agent" in t for lv, t, _ in rows), rows


# ---------------------------------------------------------------------------
# Review 2026-12-25 (S4-11)
# ---------------------------------------------------------------------------


# U005-3: a client that leaves before Starlette first iterates the stream
# never runs the generator's finally; the BackgroundTask frees the slot.
def test_an_unstarted_event_stream_frees_its_slot_once(ocworld):
    import asyncio

    from fastapi import HTTPException
    from fastapi.responses import StreamingResponse
    w, bridge = ocworld, ocworld["bridge"]
    principal = {"device": "den-dev", "login": "op", "verified": True}
    resp = bridge.stream(None, principal, "/api/event", {}, "event",
                         StreamingResponse, asyncio, HTTPException)
    assert bridge.streams == {"den-dev": 1}
    assert resp.background is not None, "a second release path is wired"
    asyncio.run(resp.background())                 # gen() was never iterated
    assert bridge.streams == {}
    asyncio.run(resp.background())                 # idempotent
    assert bridge.streams == {}
    rows = [json.loads(x) for x in
            (w["rig"].run / "den-audit.jsonl").read_text().splitlines() if x.strip()]
    assert [r["outcome"] for r in rows if r["route"] == "event"] == \
        ["stream_open", "stream_close"], "exactly one close"
    # and the device is not wedged at 429: two more streams still open
    for _ in range(oc.STREAMS_PER_DEVICE):
        r = bridge.stream(None, principal, "/api/event", {}, "event",
                          StreamingResponse, asyncio, HTTPException)
        asyncio.run(r.background())
    assert bridge.streams == {}


# C02-6: a connection failure and a lost stream drop the cached owner check.
def test_connection_failure_forgets_the_listener_owner(ocenv):
    p = ocenv["port"]
    oc._OWNER_OK.clear()
    try:
        oc._OWNER_OK[p] = time.monotonic()               # a fresh positive answer
        with pytest.raises(OSError):
            oc.request("GET", "/api/session", p=p, pw="x", timeout=1)  # nothing listens
        assert p not in oc._OWNER_OK, "the next request must check the listener again"
        pw = oc.read_password(oc.ensure_password())
        fake = FakeOpenCode(pw, port=p)
        try:
            w = oc.EventWatcher(lambda *a: None, timeout=2)
            fake.close()                                 # the service dies
            oc._OWNER_OK[p] = time.monotonic()
            w.read_once()
            assert p not in oc._OWNER_OK
        finally:
            fake.close()
    finally:
        oc._OWNER_OK.clear()


def test_watcher_stream_end_forgets_the_listener_owner(ocenv, monkeypatch):
    pw = oc.read_password(oc.ensure_password())
    fake = ocenv["serve"](pw)
    try:
        oc._OWNER_OK.clear()
        monkeypatch.setattr(oc, "_proc_net_listener_uids", lambda p, path=None: {os.geteuid()})
        monkeypatch.setattr(oc, "_lsof_listener_uids", lambda p, run=None: {os.geteuid()})
        w = oc.EventWatcher(lambda *a: None, timeout=2)
        t = threading.Thread(target=w.read_once, daemon=True)
        t.start()
        deadline = time.monotonic() + 5
        while not w.connected and time.monotonic() < deadline:
            time.sleep(0.02)
        assert w.connected and ocenv["port"] in oc._OWNER_OK
        fake.close()                                     # the stream ends
        w.stop()
        t.join(timeout=5)
        assert ocenv["port"] not in oc._OWNER_OK
    finally:
        fake.close()
        oc._OWNER_OK.clear()


# C02-3: credentials, the device file and the live checkout stay out of
# reach even when DEN_WORK_ROOTS is the whole home.
def test_confine_fs_denies_credentials_and_the_live_checkout(tmp_path, monkeypatch):
    home = tmp_path / "home"
    for d in (".ssh", ".config/openbeast", ".aws", "work/proj"):
        (home / d).mkdir(parents=True)
    (home / ".ssh" / "id_x").write_text("k")
    (home / ".netrc").write_text("machine x")
    (home / ".config" / "openbeast" / "DEVICES.md").write_text("d")
    live = home / "openbeast"
    live.mkdir()
    (live / "openbeast.conf").write_text("X=1")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setattr(den, "REPO_DIR", str(live))
    deny = oc.fs_denied_dirs()
    assert os.path.realpath(live) in deny
    assert os.path.realpath(home / ".config" / "opencode") in deny
    roots = [os.path.realpath(home)]
    loc = str(home / "work" / "proj")
    oc.confine_fs("fs", "api/fs/list", [("path", ".")], loc, roots, deny)  # work is fine
    # a service running in ~/.config reaches the device file by a plain name
    for name, path, pairs in (("fs-read", "api/fs/read/openbeast/DEVICES.md", []),
                              ("fs", "api/fs/list", [("path", "openbeast")])):
        with pytest.raises(oc.ProxyRefusal) as e:
            oc.confine_fs(name, path, pairs, str(home / ".config"), roots, deny)
        assert e.value.status == 403
    # a service started in a subdirectory of ~ that holds the keys: a symlink
    os.symlink(home / ".ssh", home / "work" / "proj" / "keys")
    os.symlink(home / ".netrc", home / "work" / "proj" / "netrc")
    os.symlink(live, home / "work" / "proj" / "live")
    for rel in ("keys/id_x", "netrc", "live/openbeast.conf"):
        with pytest.raises(oc.ProxyRefusal) as e:
            oc.confine_fs("fs-read", f"api/fs/read/{rel}", [], loc, roots, deny)
        assert e.value.status == 403, rel
    # the service in ~ itself: every fs route is refused, and says why
    for name, path, pairs in (("fs-read", "api/fs/read/.ssh/id_x", []),
                              ("fs", "api/fs/list", [("path", "work")])):
        with pytest.raises(oc.ProxyRefusal, match="home directory") as e:
            oc.confine_fs(name, path, pairs, str(home), roots, deny)
        assert e.value.status == 403


def test_doctor_warns_when_work_roots_is_home(ocenv, monkeypatch):
    monkeypatch.setenv("DEN_WORK_ROOTS", "~")
    rows = oc.doctor_rows()
    assert any(lv == "warn" and "whole home directory" in t for lv, t, _ in rows), rows
    monkeypatch.setenv("DEN_WORK_ROOTS", str(ocenv["work"]))
    assert not any("whole home directory" in t for _, t, _ in oc.doctor_rows())


# U005-2: on macOS, bootstrap only loads a RunAtLoad-false job; start also
# kickstarts it and waits for the port.
def test_macos_start_bootstraps_then_kickstarts(ocenv, monkeypatch):
    monkeypatch.setattr(oc.platform, "system", lambda: "Darwin")
    dom = f"gui/{os.geteuid()}"
    label = f"{dom}/{oc.LAUNCHD_LABEL}"
    for boot_rc in (0, 5, 37):
        calls = []

        def call(argv, calls=calls, boot_rc=boot_rc, **kw):
            calls.append(argv)
            return boot_rc if argv[1] == "bootstrap" else 0
        monkeypatch.setattr(oc, "port_open", lambda p=None, timeout=0.5: True)
        assert oc.service_start(call=call, wait_s=0) == 0, boot_rc
        assert calls[0][:3] == ["launchctl", "bootstrap", dom]
        assert ["launchctl", "kickstart", label] in calls, calls
        assert not any("-k" in c for c in calls), "a running service is never restarted"
    # bootstrap really failed (not just already loaded): no kickstart
    calls = []
    assert oc.service_start(call=lambda argv, **kw: calls.append(argv) or (
        5 if argv[1] in ("bootstrap", "print") else 0), wait_s=0) == 5
    assert not [c for c in calls if c[1] == "kickstart"]
    # kickstarted but nothing listens: a failure, not exit 0
    monkeypatch.setattr(oc, "port_open", lambda p=None, timeout=0.5: False)
    assert oc.service_start(call=lambda argv, **kw: 0, wait_s=0, sleep=lambda s: None) == 1


def test_linux_start_is_systemctl_start(ocenv, monkeypatch):
    monkeypatch.setattr(oc.platform, "system", lambda: "Linux")
    calls = []
    assert oc.service_start(call=lambda argv, **kw: calls.append(argv) or 0) == 0
    assert calls == [["systemctl", "--user", "start", "beast-den-opencode.service"]]
