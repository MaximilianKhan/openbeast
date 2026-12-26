#!/usr/bin/env python3
"""beast-den M2: the /api/den/* routes inside beast-chat (agents/den_api.py).

What is pinned, against the M2 acceptance list of the beast-den plan
(docs/BEAST_DEN.md §18, Milestones):

  off by default    with BEAST_DEN unset, no den route, no vendor route, the
                    console CSP unchanged, app.state.den is None
  tiers             list = identity; content = identity AND a den/den-read
                    key (a login alone is 404); write = a den key (`chat` is
                    not enough, `den-read` is not enough); every refusal is
                    404; revocation and scope expiry bite on the next request
  lease             one writer; input and resize need it; a second device is
                    refused unless it forces; taking it says when it resized
  bucket            two minutes of steady typing never meets a 429; a burst
                    past 40 posts does
  refusals          input to watch-* (read-only) and eval-flagged terminals;
                    agent recipes while an eval runs; a plan not reviewed
  XSS               a hostile title comes back as inert JSON text, and the
                    console's den code never assigns innerHTML
  audit             input is counts per lease, never the text or its hash
  isolation         den ids are 404 on beast-chat's ledger routes
  stream            hello, repaint, out, then end when the terminal goes;
                    a stale cursor repaints; revocation ends the stream
  vendor            /vendor/xterm/* serves only files matching VENDOR.lock

Most tests drive a fake holder (no tmux needed). The last group runs a real
tmux server in a short /tmp den dir and skips LOUDLY without tmux >= 3.2.

Run: python3 -m pytest tests/test_den_api.py -q
"""
import base64
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import warnings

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
import sessions  # noqa: E402
from den import PaneInfo  # noqa: E402
from test_chat_server import HDR_OK, Rig  # noqa: E402

DEN_KEY = "k-den-write-0123456789abcdef"
READ_KEY = "k-den-read-0123456789abcdef"
CHAT_KEY = "k-chat-only-0123456789abcdef"
ORIGIN = "http://127.0.0.1:3003"


class FakeHolder(den.Holder):
    """The holder contract with no tmux: panes in a dict, input recorded."""
    name = "fake"

    def __init__(self):
        self._epoch = "1700000000"
        self.panes = {}
        self.sent = []
        self.resized = []
        self.queue = []
        self.screen = b"$ hello\n$ "

    def spawn(self, tid, argv, cwd, env=None, size=den.DEFAULT_SIZE):
        self.panes[tid] = PaneInfo(False, None, size[0], size[1], 4242)

    def snapshot(self, tid, *, joined=False):
        if tid not in self.panes:
            raise den.DenError("no such terminal")
        return self.screen

    def send(self, tid, data):
        self.sent.append((tid, bytes(data)))

    def resize(self, tid, cols, rows):
        self.resized.append((tid, cols, rows))
        p = self.panes[tid]
        self.panes[tid] = PaneInfo(p.dead, p.exit_status, cols, rows, p.pid)

    def events(self, timeout=None):
        while self.queue:
            yield self.queue.pop(0)

    def start(self):
        return self._epoch

    def epoch(self):
        return self._epoch

    def terminals(self):
        return dict(self.panes)

    def kill(self, tid):
        return self.panes.pop(tid, None) is not None


@pytest.fixture()
def world(tmp_path, monkeypatch):
    """beast-chat with the den on, a fake holder and three device keys."""
    monkeypatch.setattr(chat_server, "_SCOPE_PREFIX", [])
    rig = Rig(tmp_path, monkeypatch)
    short = tempfile.mkdtemp(prefix="obdapi-", dir="/tmp")
    work = tmp_path / "work"
    (work / "proj").mkdir(parents=True)
    monkeypatch.setenv("OPENBEAST_BEAST_DEN", "true")
    monkeypatch.setenv("OPENBEAST_RUN_DIR", str(rig.run))
    monkeypatch.setenv("OPENBEAST_DEN_DIR", os.path.join(short, "den"))
    monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
    monkeypatch.setenv("DEN_WORK_ROOTS", str(work))
    monkeypatch.setenv("OPENBEAST_CHAT_AUTH_RECHECK_S", "0.05")
    for k in ("BEAST_DEN", "DEN_MAX_TERMINALS", "DEN_HOST_ROLE",
              "DEN_SPAWN_FLOOR_GIB", "OPENBEAST_DEN_SPAWN_FLOOR_GIB",
              "OPENBEAST_EVAL", "OPENBEAST_TASK_PATHS", "OPENBEAST_DEN_NOTIFY_TOPIC"):
        monkeypatch.delenv(k, raising=False)
    holder = FakeHolder()
    monkeypatch.setattr(den_api, "make_holder", lambda ddir: holder)
    # Not this Mac's free memory: the spawn gate is tested on its own.
    monkeypatch.setattr(den_api, "mem_available_gib", lambda: None)
    w = {"rig": rig, "holder": holder, "work": work, "tmp": tmp_path}
    w["den"] = rig.enroll("den-dev", DEN_KEY, ["den"])
    w["read"] = rig.enroll("read-dev", READ_KEY, ["den-read"])
    w["chat"] = rig.enroll("chat-dev", CHAT_KEY, ["chat"])
    rig.client                       # build the app now, with this env
    w["api"] = rig._app.state.den
    # Frequent heartbeats: a stream that sends nothing else still yields a
    # chunk, so _events reaches its deadline instead of hanging.
    w["api"].heartbeat = 0.5
    yield w
    w["api"].stop()
    shutil.rmtree(short, ignore_errors=True)


def hdr(*parts, origin=True):
    out = {}
    for p in parts:
        out.update(p)
    if origin:
        out.setdefault("Origin", ORIGIN)
    return out


def start_shell(w, title=None, headers=None):
    c = w["rig"].client
    h = headers or hdr(w["den"])
    body = {"recipe": "shell", "cwd": str(w["work"] / "proj")}
    if title is not None:
        body["title"] = title
    dry = c.post("/api/den/terms", headers=h, json=dict(body, dry_run=True))
    assert dry.status_code == 200, dry.text
    r = c.post("/api/den/terms", headers=h,
               json=dict(body, confirm_sha256=dry.json()["plan_sha256"]))
    assert r.status_code == 201, r.text
    return r.json()["term"]["tid"]


def add_entry(w, **fields):
    """A registry entry the fake holder holds, for recipes the fake cannot
    plan (watch-job needs a ledger job; eval flags come from the ledger)."""
    tid = den.Registry.new_tid(w["holder"]._epoch, [])
    w["holder"].spawn(tid, ["/bin/sh"], "/", None, (80, 24))
    entry = {"tid": tid, "recipe": "watch-job", "arg": "x", "title": "t",
             "cwd": "/", "argv": ["/usr/bin/tail"], "host": "local",
             "started_by": "test", "created": "2026-12-15T00:00:00Z",
             "state": "live", "eval": False, "read_only": False, "lease": None,
             "epoch": w["holder"]._epoch, "holder": "fake", "exit_status": None,
             "ended": None, "sha256": "0" * 64}
    entry.update(fields)
    with w["api"].den.registry.edit() as terms:
        terms.append(entry)
    w["api"].reconcile(force=True)
    return tid


def take(w, tid, headers=None, **body):
    r = w["rig"].client.post(f"/api/den/terms/{tid}/lease",
                             headers=headers or hdr(w["den"]), json=body)
    return r


def typed(w, tid, data, lease, headers=None):
    h = dict(headers or hdr(w["den"]))
    if lease:
        h["X-Den-Lease"] = lease
    return w["rig"].client.post(f"/api/den/terms/{tid}/input", headers=h,
                                json={"data": base64.b64encode(data).decode()})


def audit_rows(w):
    path = w["rig"].run / "den-audit.jsonl"
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


# ---------------------------------------------------------------------------
# Off by default
# ---------------------------------------------------------------------------

def test_off_by_default_leaves_every_den_route_absent(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    for k in ("OPENBEAST_BEAST_DEN", "BEAST_DEN"):
        monkeypatch.delenv(k, raising=False)
    key = rig.enroll("d", DEN_KEY, ["den", "chat"])
    c = rig.client
    assert rig._app.state.den is None
    for path in ("/api/den/terms", "/api/den/health", "/vendor/xterm/xterm.js",
                 "/api/den/terms/d-1700000000-0badcafe/screen"):
        r = c.get(path, headers=key)
        assert r.status_code == 404 and r.json() == {"detail": "Not Found"}, path
    r = c.post("/api/den/terms", headers=key, json={"recipe": "shell"})
    assert r.status_code == 404
    page = c.get("/")
    csp = page.headers["content-security-policy"]
    assert csp == chat_server.console_csp(page.text, False)
    script = csp.split("script-src", 1)[1].split(";", 1)[0]
    assert "'self'" not in script and "'unsafe-inline'" not in script
    assert script.split() and all(t.startswith("'sha256-") for t in script.split())
    paths = {getattr(r, "path", "") for r in rig._app.routes}
    assert not any(p.startswith(("/api/den", "/vendor")) for p in paths)


def test_false_and_junk_are_off(monkeypatch):
    for v, want in (("false", False), ("0", False), ("", False), ("nope", False),
                    ("true", True), ("TRUE  # on", True), ("1", True)):
        monkeypatch.setenv("OPENBEAST_BEAST_DEN", v)
        monkeypatch.delenv("BEAST_DEN", raising=False)
        assert chat_server.den_enabled() is want, v
        assert den_api.enabled() is want, v
    monkeypatch.setenv("OPENBEAST_BEAST_DEN", "false")
    monkeypatch.setenv("BEAST_DEN", "true")
    assert chat_server.den_enabled() is False     # conf.sh's resolved value wins


def test_on_the_console_may_load_the_vendored_script_and_its_own_inline_code(world):
    """script-src is 'self' (the vendored xterm.js) plus the sha256 of each
    inline script the console itself carries — never 'unsafe-inline', so
    injected markup cannot run beside a key that types into terminals."""
    page = world["rig"].client.get("/")
    csp = page.headers["content-security-policy"]
    assert csp == chat_server.console_csp(page.text, True)
    script = csp.split("script-src", 1)[1].split(";", 1)[0].split()
    assert script[0] == "'self'" and "'unsafe-inline'" not in script
    inline = re.findall(r"<script\b[^>]*>(.*?)</script>", page.text, re.S)
    want = {"'sha256-" + base64.b64encode(hashlib.sha256(b.encode()).digest()).decode() + "'"
            for b in inline}
    assert set(script[1:]) == want and len(want) == 2
    assert "connect-src 'self'" in csp and "default-src 'none'" in csp
    assert "http" not in csp


# ---------------------------------------------------------------------------
# Tiers, 404s, revocation, expiry
# ---------------------------------------------------------------------------

def test_auth_tiers(world):
    c = world["rig"].client
    tid = start_shell(world)
    anon = world["rig"].anon
    # LIST: identity of any kind, or a den/den-read key; nothing -> 404
    assert anon.get("/api/den/terms").status_code == 404
    assert anon.get("/api/den/health").status_code == 404
    assert c.get("/api/den/terms").status_code == 200              # login
    assert anon.get("/api/den/terms", headers=world["read"]).status_code == 200
    assert anon.get("/api/den/terms", headers=world["chat"]).status_code == 200
    # CONTENT: a login alone is not enough; den-read or den is
    screen = f"/api/den/terms/{tid}/screen"
    assert c.get(screen).status_code == 404
    assert c.get(screen, headers=world["chat"]).status_code == 404
    assert c.get(screen, headers=world["read"]).status_code == 200
    assert c.get(screen, headers=world["den"]).status_code == 200
    assert anon.get(screen, headers=world["read"]).status_code == 200   # key alone
    assert c.get(screen, headers={"Authorization": "Bearer nope"}).status_code == 404
    # WRITE: only den
    for h in ({}, world["read"], world["chat"], {"Authorization": "Bearer nope"}):
        r = c.post(f"/api/den/terms/{tid}/lease", headers=hdr(h), json={})
        assert r.status_code == 404 and r.json() == {"detail": "Not Found"}
        r = c.post("/api/den/terms", headers=hdr(h), json={"recipe": "shell"})
        assert r.status_code == 404
    assert take(world, tid).status_code == 200
    # The locality token passes every tier (it proves the operator's box).
    assert c.get(screen, headers=world["rig"].local).status_code == 200
    # Unknown and malformed ids are 404, never 409.
    for bad in ("d-1700000000-00000000", "not-a-tid", "..%2F..%2Fetc"):
        assert c.get(f"/api/den/terms/{bad}/screen", headers=world["den"]).status_code == 404


def test_revocation_and_expiry_bite_on_the_next_request(world):
    c = world["rig"].client
    tid = start_shell(world)
    screen = f"/api/den/terms/{tid}/screen"
    assert c.get(screen, headers=world["read"]).status_code == 200
    path = world["rig"].run / "clients.json"
    doc = json.loads(path.read_text())
    for d in doc["devices"]:
        if d["id"] == "read-dev":
            d["revoked_at"] = "2026-12-15T00:00:00Z"
        if d["id"] == "den-dev":
            d["scope_expires"] = {"den": "2020-01-01T00:00:00Z"}
    path.write_text(json.dumps(doc))
    os.utime(path, (time.time() + 5, time.time() + 5))
    assert c.get(screen, headers=world["read"]).status_code == 404       # revoked read
    assert take(world, tid).status_code == 404                           # expired write
    # An expiry in the future, or an unparseable one, behave as written.
    doc = json.loads(path.read_text())
    for d in doc["devices"]:
        if d["id"] == "den-dev":
            d["scope_expires"] = {"den": "2999-01-01T00:00:00Z"}
    path.write_text(json.dumps(doc))
    os.utime(path, (time.time() + 9, time.time() + 9))
    assert take(world, tid).status_code == 200
    assert chat_server._scope_expired({"scope_expires": {"den": "soon"}}, "den")
    assert not chat_server._scope_expired({"scope_expires": {"chat": "soon"}}, "den")


def test_chat_scope_does_not_imply_den_and_den_does_not_imply_chat(world):
    c = world["rig"].client
    r = c.post("/api/chat/sessions", headers=world["den"],
               json={"kind": "job", "cmd": "true", "dry_run": True})
    assert r.status_code == 404
    r = c.post("/api/den/terms", headers=hdr(world["chat"]),
               json={"recipe": "shell", "dry_run": True})
    assert r.status_code == 404


def test_a_foreign_origin_is_refused_on_writes(world):
    tid = start_shell(world)
    r = take(world, tid, headers=dict(world["den"], Origin="https://evil.example"))
    assert r.status_code == 404
    r = take(world, tid, headers=dict(world["den"]))          # no Origin: curl
    assert r.status_code == 200
    h = dict(world["rig"].local, Origin="https://evil.example")
    assert take(world, tid, headers=h).status_code == 404


def test_den_ids_never_reach_the_chat_ledger_routes(world):
    tid = start_shell(world)
    c = world["rig"].client
    for verb, path in (("post", f"/api/chat/sessions/{tid}/stop"),
                       ("post", f"/api/chat/sessions/{tid}/send"),
                       ("get", f"/api/chat/sessions/{tid}")):
        r = getattr(c, verb)(path, headers=world["rig"].local,
                             **({"json": {"text": "x"}} if verb == "post" else {}))
        assert r.status_code == 404, path
    assert not any(tid in str(r) for r in sessions.list_sessions(limit=1000))


# ---------------------------------------------------------------------------
# New terminals: review, confirm, eval interlock, memory gate
# ---------------------------------------------------------------------------

def test_new_needs_a_reviewed_plan(world):
    c = world["rig"].client
    body = {"recipe": "shell", "cwd": str(world["work"] / "proj")}
    r = c.post("/api/den/terms", headers=hdr(world["den"]), json=body)
    assert r.status_code == 409 and "dry_run" in r.json()["detail"]
    r = c.post("/api/den/terms", headers=hdr(world["den"]),
               json=dict(body, confirm_sha256="0" * 64))
    assert r.status_code == 409 and "review again" in r.json()["detail"]
    r = c.post("/api/den/terms", headers=hdr(world["den"]),
               json={"recipe": "bogus", "dry_run": True})
    assert r.status_code == 400
    r = c.post("/api/den/terms", headers=hdr(world["den"]),
               json={"recipe": "shell", "cwd": REPO, "dry_run": True})
    assert r.status_code == 409          # outside DEN_WORK_ROOTS (and the live checkout)
    assert not world["holder"].panes


def test_agent_recipes_wait_for_an_eval_shells_warn(world, monkeypatch):
    recipes = world["rig"].run / "den-recipes.json"
    recipes.write_text(json.dumps({"cli": {"mycli": {"argv": ["sh"]}}}))
    os.chmod(recipes, 0o600)
    c = world["rig"].client
    monkeypatch.setenv("OPENBEAST_EVAL", "1")
    r = c.post("/api/den/terms", headers=hdr(world["den"]),
               json={"recipe": "cli", "arg": "mycli", "cwd": str(world["work"]),
                     "dry_run": True})
    assert r.status_code == 409 and "eval" in r.json()["detail"]
    r = c.post("/api/den/terms", headers=hdr(world["den"]),
               json={"recipe": "shell", "cwd": str(world["work"]), "dry_run": True})
    assert r.status_code == 200 and r.json()["warnings"]
    monkeypatch.delenv("OPENBEAST_EVAL")
    (world["rig"].run / "eval-arm.lock").write_text("arm")
    r = c.post("/api/den/terms", headers=hdr(world["den"]),
               json={"recipe": "cli", "arg": "mycli", "cwd": str(world["work"]),
                     "dry_run": True})
    assert r.status_code == 409 and "eval-arm.lock" in r.json()["detail"]


def test_spawn_floor_refuses_and_never_sits_at_memguard(world, monkeypatch):
    monkeypatch.setattr(den_api, "mem_available_gib", lambda: 3.0)
    c = world["rig"].client
    body = {"recipe": "shell", "cwd": str(world["work"])}
    dry = c.post("/api/den/terms", headers=hdr(world["den"]), json=dict(body, dry_run=True))
    assert dry.json()["spawn_floor_gib"] == 4.5
    r = c.post("/api/den/terms", headers=hdr(world["den"]),
               json=dict(body, confirm_sha256=dry.json()["plan_sha256"]))
    assert r.status_code == 409 and "memory" in r.json()["detail"]
    monkeypatch.setenv("DEN_SPAWN_FLOOR_GIB", "2.0")         # at/below memguard
    assert den_api.spawn_floor_gib() == 4.5
    monkeypatch.setenv("DEN_SPAWN_FLOOR_GIB", "2.8")      # under floor + 2
    assert den_api.spawn_floor_gib() == 4.5
    monkeypatch.setenv("DEN_SPAWN_FLOOR_GIB", "5")
    assert den_api.spawn_floor_gib() == 5.0
    monkeypatch.setattr(den_api, "mem_available_gib", lambda: 5.5)
    r = c.post("/api/den/terms", headers=hdr(world["den"]),
               json=dict(body, confirm_sha256=dry.json()["plan_sha256"]))
    assert r.status_code == 201


# ---------------------------------------------------------------------------
# The writer lease and the observer that never resizes
# ---------------------------------------------------------------------------

def test_lease_single_writer_and_resize_warning(world):
    tid = start_shell(world)
    h = world["holder"]
    assert typed(world, tid, b"ls\r", None).status_code == 409       # no lease
    r = world["rig"].client.post(f"/api/den/terms/{tid}/resize",
                                 headers=hdr(world["den"]), json={"cols": 50, "rows": 20})
    assert r.status_code == 409 and not h.resized                   # observer: no resize
    r = take(world, tid, cols=120, rows=36)                          # same size
    assert r.status_code == 200 and r.json()["resized"] is False
    lease = r.json()["lease"]
    assert typed(world, tid, b"ls\r", "wrong").status_code == 409
    assert typed(world, tid, b"ls\r", lease).status_code == 200
    assert h.sent[-1] == (tid, b"ls\r")
    # A second device with den: refused, then takes over with force.
    other = world["rig"].enroll("den-two", "k-den-two-0123456789", ["den"])
    r = take(world, tid, headers=hdr(other), cols=60, rows=20)
    assert r.status_code == 409 and "force" in r.json()["detail"]
    r = take(world, tid, headers=hdr(other), cols=60, rows=20, force=True)
    body = r.json()
    assert r.status_code == 200 and body["took_over"] and body["resized"]
    assert body["previous"] == [120, 36] and body["size"] == [60, 20]
    assert "resized the window" in body["warning"]
    assert typed(world, tid, b"x", lease).status_code == 409       # the old lease is gone
    listing = world["rig"].client.get("/api/den/terms", headers=world["den"]).json()
    me = [t for t in listing["terms"] if t["tid"] == tid][0]
    assert me["lease"] == {"held": True, "mine": False, "device": None}
    assert me["size"] == [60, 20]
    r = world["rig"].client.post(f"/api/den/terms/{tid}/lease", headers=hdr(other),
                                 json={"action": "release"})
    assert r.json()["held"] is False


def test_lease_renew_keeps_the_id_and_in_flight_input(world):
    """The console renews by taking again every minute. The holder's renew
    must keep the lease id: input already in flight with it still lands."""
    tid = start_shell(world)
    first = take(world, tid, cols=120, rows=36).json()
    again = take(world, tid, cols=120, rows=36).json()
    assert again["lease"] == first["lease"] and again["took_over"] is False
    assert typed(world, tid, b"still-mine", first["lease"]).status_code == 200
    # A forced takeover by another device still issues a new id.
    other = world["rig"].enroll("den-three", "k-den-three-0123456789", ["den"])
    r = take(world, tid, headers=hdr(other), force=True).json()
    assert r["lease"] != first["lease"]
    assert typed(world, tid, b"x", first["lease"]).status_code == 409


def test_the_local_operator_can_take_the_lease_and_type(world):
    """The locality token (the host's own console) is the principal with
    device 'local' (chat_server's read_gate): its lease is filed under
    'local', its input matches that lease, and the list calls it mine."""
    tid = start_shell(world)
    local = hdr(world["rig"].local)
    r = take(world, tid, headers=local)
    assert r.status_code == 200, r.text
    lease = r.json()["lease"]
    assert typed(world, tid, b"from-the-box", lease, headers=local).status_code == 200
    terms = world["rig"].client.get("/api/den/terms", headers=local).json()["terms"]
    mine = [t for t in terms if t["tid"] == tid]
    assert mine and mine[0]["lease"]["mine"] is True


def test_lease_lapses(world, monkeypatch):
    tid = start_shell(world)
    lease = take(world, tid).json()["lease"]
    api = world["api"]
    base = time.monotonic()
    monkeypatch.setattr(api, "clock", lambda: base + den_api.LEASE_TTL_S + 5)
    assert typed(world, tid, b"x", lease).status_code == 409


# ---------------------------------------------------------------------------
# The token bucket
# ---------------------------------------------------------------------------

def test_two_minutes_of_sustained_typing_never_429():
    now = [0.0]
    b = den_api.Bucket(clock=lambda: now[0])
    refused = 0
    for i in range(120 * 15):                 # 15 posts a second, 2 minutes
        now[0] = i / 15.0
        refused += bool(b.take(8))
    assert refused == 0
    # A paste of 60 KB right after still fits the byte bucket's burst.
    now[0] += 1.0
    assert b.take(60 * 1024) == 0


def test_a_burst_past_the_bucket_is_429_with_retry_after(world):
    tid = start_shell(world)
    lease = take(world, tid).json()["lease"]
    api = world["api"]
    frozen = time.monotonic()
    api.clock = lambda: frozen
    codes = [typed(world, tid, b"a", lease).status_code for _ in range(45)]
    assert codes[:40] == [200] * 40 and set(codes[40:]) == {429}
    r = typed(world, tid, b"a", lease)
    assert int(r.headers["retry-after"]) >= 1
    # The bucket is the den's own: beast-chat's write limiter is untouched.
    assert world["rig"].client.get("/api/chat/sessions").status_code == 200


def test_bytes_bucket_caps_sustained_bulk():
    now = [0.0]
    b = den_api.Bucket(clock=lambda: now[0])
    assert b.take(64 * 1024) == 0
    assert b.take(1024) > 0
    now[0] = 1.0
    assert b.take(32 * 1024) == 0


# ---------------------------------------------------------------------------
# Input refusals: watch-* (read-only) and eval-flagged
# ---------------------------------------------------------------------------

def test_read_only_and_eval_terminals_take_no_input_ever(world):
    ro = add_entry(world, recipe="watch-job", read_only=True)
    ev = add_entry(world, recipe="watch-session", read_only=True, eval=True)
    ev2 = add_entry(world, recipe="cli", read_only=False, eval=True)
    for tid in (ro, ev, ev2):
        r = take(world, tid)
        assert r.status_code == 409 and "no input" in r.json()["detail"], tid
        assert typed(world, tid, b"rm -rf /\r", "any").status_code == 409
        view = [t for t in world["rig"].client.get(
            "/api/den/terms", headers=world["den"]).json()["terms"] if t["tid"] == tid][0]
        assert view["input"] is False
    assert not world["holder"].sent
    # Even with a lease forced into place, input still refuses.
    world["api"].leases[ev2] = {"id": "L", "tid": ev2, "device": "den-dev",
                                "at": world["api"].clock(), "principal": {}}
    assert typed(world, ev2, b"x", "L").status_code == 409
    assert not world["holder"].sent


# ---------------------------------------------------------------------------
# XSS: a hostile title stays text
# ---------------------------------------------------------------------------

HOSTILE = '<img src=x onerror="alert(1)"><script>alert(2)</script>'


def test_hostile_title_is_inert_json_text(world):
    tid = start_shell(world, title=HOSTILE)
    r = world["rig"].client.get("/api/den/terms", headers=world["den"])
    assert r.headers["content-type"].startswith("application/json")
    term = [t for t in r.json()["terms"] if t["tid"] == tid][0]
    assert term["title"] == HOSTILE[:80]                 # exactly what was given
    assert "nosniff" in world["rig"].client.get(
        "/vendor/xterm/xterm.js").headers["x-content-type-options"]


def _den_js():
    html = open(os.path.join(AGENTS, "chat_ui", "console.html"), encoding="utf-8").read()
    m = re.search(r"// --- beast-den.*?// --- end beast-den", html, re.S)
    assert m, "the console's den block is marked // --- beast-den … // --- end beast-den"
    return m.group(0)


def test_console_den_code_never_parses_markup():
    js = _den_js()
    assert "innerHTML" not in js and "outerHTML" not in js
    # Keys go through keyGet/keySet (sessionStorage with the den on).
    assert "localStorage" not in js
    assert "insertAdjacentHTML" not in js and "document.write" not in js
    assert "eval(" not in js and "new Function" not in js
    # OSC titles from the program are shown with textContent only.
    assert re.search(r"onTitleChange\(function\(t\)\{[^}]*textContent", js)
    # Links from terminal output open only after a confirm.
    assert "confirm(" in js and "linkHandler" in js
    # The device key travels in a header, never a URL.
    assert not re.search(r"[?&](key|token)=", js)
    # The page blanks when hidden, and observers never resize.
    assert "visibilitychange" in js
    assert re.search(r"resize.*lease|lease.*resize", js, re.S)


# ---------------------------------------------------------------------------
# Audit: counts, never text
# ---------------------------------------------------------------------------

def test_audit_has_byte_counts_never_text(world):
    tid = start_shell(world)
    lease = take(world, tid).json()["lease"]
    secret = b"export API_TOKEN=hunter2-do-not-log\r"
    for chunk in (secret[:10], secret[10:]):
        assert typed(world, tid, chunk, lease).status_code == 200
    world["api"].flush_stale_tallies(force=True)
    raw = (world["rig"].run / "den-audit.jsonl").read_text()
    assert "hunter2" not in raw and "API_TOKEN" not in raw
    for needle in (secret, secret[:10], secret[10:]):
        assert hashlib.sha256(needle).hexdigest() not in raw
        assert base64.b64encode(needle).decode() not in raw
    rows = audit_rows(world)
    tally = [r for r in rows if r["route"] == "input"]
    assert len(tally) == 1
    assert tally[0]["posts"] == 2 and tally[0]["bytes"] == len(secret)
    assert tally[0]["term"] == tid and tally[0]["device"] == "den-dev"
    assert set(tally[0]) >= {"lease", "window_s", "refused"}
    routes = {r["route"] for r in rows}
    assert {"POST /terms", "POST /lease"} <= routes
    mode = os.stat(world["rig"].run / "den-audit.jsonl").st_mode & 0o777
    assert mode == 0o600


def test_denials_are_audited_and_sampled(world):
    tid = start_shell(world)
    anon = world["rig"].anon
    for _ in range(den_api.AUDIT_DENIALS_PER_MIN + 20):
        anon.get(f"/api/den/terms/{tid}/screen")
    denials = [r for r in audit_rows(world) if r["route"] == "GET /screen"
               and r["outcome"] == "http_404"]
    assert 0 < len(denials) <= den_api.AUDIT_DENIALS_PER_MIN


def test_input_denials_before_the_lease_are_audited_per_device(world):
    """Review 2026-12-25 (C02-9): a missing or forged x-den-lease, bad base64
    or an unknown terminal raised before any tally, so it left no row. Each
    is now an `input` row, sampled per device so a stuck client cannot
    flood the file."""
    tid = start_shell(world)
    take(world, tid)
    assert typed(world, tid, b"x", "forged").status_code == 409
    h = dict(hdr(world["den"]), **{"X-Den-Lease": "forged"})
    r = world["rig"].client.post(f"/api/den/terms/{tid}/input", headers=h,
                                 json={"data": "%%%not-base64"})
    assert r.status_code == 400
    rows = [r for r in audit_rows(world) if r["route"] == "input"]
    assert [r["outcome"] for r in rows] == ["http_409", "http_400"]
    assert all(r["device"] == "den-dev" and r["term"] == tid for r in rows)
    for _ in range(den_api.AUDIT_DENIALS_PER_MIN + 20):
        typed(world, tid, b"x", "forged")
    rows = [r for r in audit_rows(world) if r["route"] == "input"]
    assert len(rows) <= den_api.AUDIT_DENIALS_PER_MIN


def test_the_list_calls_a_key_holders_own_lease_mine(world):
    """Review 2026-12-25 (U004-4): a tailnet login plus a den key, or a den
    key alone, listed its own lease as someone else's ("mine": false)."""
    tid = start_shell(world)
    for client in (world["rig"].client, world["rig"].anon):     # login + key, key alone
        assert take(world, tid, headers=hdr(world["den"])).status_code == 200
        listing = client.get("/api/den/terms", headers=world["den"]).json()
        me = [t for t in listing["terms"] if t["tid"] == tid][0]
        assert me["lease"] == {"held": True, "mine": True, "device": "den-dev"}
    # Another device's key still sees it as not its own.
    listing = world["rig"].anon.get("/api/den/terms", headers=world["read"]).json()
    me = [t for t in listing["terms"] if t["tid"] == tid][0]
    assert me["lease"] == {"held": True, "mine": False, "device": None}


# ---------------------------------------------------------------------------
# Kill, list, exited terminals
# ---------------------------------------------------------------------------

def test_kill_releases_lease_and_terminal(world):
    tid = start_shell(world)
    lease = take(world, tid).json()["lease"]
    c = world["rig"].client
    assert c.post(f"/api/den/terms/{tid}/kill", headers=hdr(world["read"]),
                  json={}).status_code == 404
    r = c.post(f"/api/den/terms/{tid}/kill", headers=hdr(world["den"]), json={})
    assert r.status_code == 200 and r.json()["state"] == "exited"
    assert typed(world, tid, b"x", lease).status_code == 409
    assert c.get(f"/api/den/terms/{tid}/screen", headers=world["den"]).status_code == 409
    assert tid not in [t["tid"] for t in c.get("/api/den/terms").json()["terms"]]
    assert tid in [t["tid"] for t in c.get("/api/den/terms?all=1").json()["terms"]]


def test_list_shows_status_without_text(world):
    tid = start_shell(world)
    api = world["api"]
    api.feed(tid, b"\x1b]7501;state=blocked:kind=permission:title=" +
             base64.b64encode(b"SECRET-TITLE") + b"\x1b\\")
    r = world["rig"].client.get("/api/den/terms", headers=world["read"])
    term = [t for t in r.json()["terms"] if t["tid"] == tid][0]
    assert term["status"]["state"] == "blocked"
    assert "SECRET-TITLE" not in r.text and "U0VDUkVU" not in r.text


def test_reader_mode_is_plain_text(world):
    tid = start_shell(world)
    world["holder"].screen = b"line one\nline two\n\n"
    r = world["rig"].client.get(f"/api/den/terms/{tid}/screen?reader=1",
                                headers=world["read"])
    assert r.json() == {"tid": tid, "reader": True, "text": "line one\nline two"}


# ---------------------------------------------------------------------------
# Probe replies and push
# ---------------------------------------------------------------------------

def test_probe_is_answered_only_by_the_lock_holder(world):
    tid = start_shell(world)
    api = world["api"]
    api.stop()                                       # the pump took the lock
    api.feed(tid, b"\x1b]7501;?\x1b\\")
    assert not world["holder"].sent                  # no watch lock: no reply
    assert api._try_watch()
    api.feed(tid, b"\x1b]7501;?\x1b\\")
    assert world["holder"].sent == [(tid, den.den_status.PROBE_REPLY)]


@pytest.mark.parametrize("flag", ["read_only", "eval"])
def test_probe_in_a_read_only_or_eval_terminal_is_never_answered(world, flag):
    tid = start_shell(world)
    api = world["api"]
    api.stop()
    assert api._try_watch()
    api.reconcile(True)
    with api.lock:
        api.terms[tid] = dict(api.terms[tid], **{flag: True})
    api.feed(tid, b"\x1b]7501;?\x1b\\")
    assert not world["holder"].sent


def test_push_is_id_only_and_never_on_first_sight(world):
    sent = []

    class N:
        public_url = "https://chat.example"

        def send(self, **kw):
            sent.append(kw)
            return True

    api = world["api"]
    api.notifier = N()
    tid = start_shell(world)
    api.feed(tid, b"working on it\x1b]7501;state=working\x1b\\")
    api.feed(tid, b"\x1b]7501;state=blocked:title=" + base64.b64encode(b"TOPSECRET") + b"\x1b\\")
    deadline = time.monotonic() + 5
    while not sent and time.monotonic() < deadline:
        time.sleep(0.02)
    assert len(sent) == 1
    msg = sent[0]
    assert msg["title"] == f"den local {tid[-8:]} blocked"
    assert "TOPSECRET" not in json.dumps(msg) and "working on it" not in json.dumps(msg)
    assert msg["click"] == f"https://chat.example/#/den/{tid}"


# ---------------------------------------------------------------------------
# The stream
# ---------------------------------------------------------------------------

def _events(resp, want, timeout=10.0):
    """Read SSE frames until `want(frames)` is true."""
    frames, buf = [], ""
    deadline = time.monotonic() + timeout
    for chunk in resp.iter_text():
        if time.monotonic() > deadline:
            return frames
        buf += chunk
        while "\n\n" in buf:
            block, buf = buf.split("\n\n", 1)
            ev = {"id": None, "event": None, "data": None}
            for line in block.split("\n"):
                if line.startswith("id: "):
                    ev["id"] = line[4:]
                elif line.startswith("event: "):
                    ev["event"] = line[7:]
                elif line.startswith("data: "):
                    ev["data"] = json.loads(line[6:])
            if ev["event"]:
                frames.append(ev)
        if want(frames) or time.monotonic() > deadline:
            return frames
    return frames


def _seen(frames, event, flag):
    """Set `flag` once a frame named `event` has arrived; always False, so
    it can ride in front of a want() without ending the read."""
    if any(x["event"] == event for x in frames):
        flag.set()
    return False


def test_stream_hello_repaint_out_end(world):
    tid = start_shell(world)
    api = world["api"]
    c = world["rig"].client
    world["holder"].screen = b"$ prompt\n"
    painted = threading.Event()

    def later():
        # Live bytes go in only once the repaint is out: the repaint sets
        # the subscriber's cursor at the ring's end, so bytes fed before it
        # (a slow stream start on a loaded box) belong to the snapshot, and
        # this fake snapshot never carries them.
        painted.wait(10)
        api.feed(tid, b"live bytes \xe2\x9c\x93")
        time.sleep(0.3)
        world["holder"].kill(tid)
        api.reconcile(force=True)

    threading.Thread(target=later, daemon=True).start()
    with c.stream("GET", f"/api/den/terms/{tid}/stream", headers=world["read"]) as r:
        assert r.status_code == 200
        frames = _events(r, lambda f: _seen(f, "repaint", painted)
                         or any(x["event"] == "end" for x in f))
    names = [f["event"] for f in frames]
    assert names[0] == "hello" and names[1] == "repaint"
    assert base64.b64decode(frames[1]["data"]["data"]).startswith(b"$ prompt")
    out = b"".join(base64.b64decode(f["data"]["data"]) for f in frames if f["event"] == "out")
    assert out == "live bytes ✓".encode()
    assert names[-1] == "end" and frames[-1]["data"]["reason"] == "gone"
    deadline = time.monotonic() + 5
    while api.subs.get(tid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not api.subs.get(tid), "a closed stream still counts as a viewer"
    # A viewer slot whose response never started is given back by GC.
    v = den_api._Viewer(api, tid)
    api.subs[tid] = 1
    del v
    assert not api.subs.get(tid)
    ids = [f["id"] for f in frames if f["event"] == "out"]
    ring = api.rings.get(tid)
    assert ids[-1].endswith(":" + str(len(out)))
    # A cursor this ring never issued (a restart, a gap) is repainted.
    assert ring is None or ring.parse("ffffffff:0") is None


def test_a_gap_repaints_a_caught_up_subscriber(world):
    """tmux dropped output (%pause): a subscriber that was caught up must
    be repainted, not handed the post-gap bytes on a screen that missed
    the lost ones."""
    tid = start_shell(world)
    api = world["api"]
    c = world["rig"].client
    world["holder"].screen = b"$ prompt\n"
    painted, caught_up = threading.Event(), threading.Event()

    def later():
        painted.wait(10)                      # the first repaint is out
        api.feed(tid, b"before")
        caught_up.wait(10)                    # the subscriber caught up
        api.feed(tid, None)                   # the gap
        api.feed(tid, b"after")
        time.sleep(0.6)
        world["holder"].kill(tid)
        api.reconcile(force=True)

    threading.Thread(target=later, daemon=True).start()
    with c.stream("GET", f"/api/den/terms/{tid}/stream", headers=world["read"]) as r:
        frames = _events(r, lambda f: _seen(f, "repaint", painted)
                         or _seen(f, "out", caught_up)
                         or any(x["event"] == "end" for x in f))
    names = [f["event"] for f in frames]
    first_out = names.index("out")
    assert base64.b64decode(frames[first_out]["data"]["data"]) == b"before"
    assert "repaint" in names[first_out + 1:], names
    after_gap = names.index("repaint", first_out + 1)
    leaked = [base64.b64decode(f["data"]["data"]) for f in frames[first_out + 1:after_gap]
              if f["event"] == "out"]
    assert not leaked, "post-gap bytes reached a stale screen"


def test_stream_ends_when_the_key_is_revoked(world):
    tid = start_shell(world)
    c = world["rig"].client

    def revoke():
        time.sleep(0.3)
        path = world["rig"].run / "clients.json"
        doc = json.loads(path.read_text())
        for d in doc["devices"]:
            if d["id"] == "read-dev":
                d["revoked_at"] = "now"
        path.write_text(json.dumps(doc))
        os.utime(path, (time.time() + 5, time.time() + 5))

    threading.Thread(target=revoke, daemon=True).start()
    with c.stream("GET", f"/api/den/terms/{tid}/stream", headers=world["read"]) as r:
        frames = _events(r, lambda f: any(x["event"] == "end" for x in f))
    assert frames[-1]["event"] == "end" and frames[-1]["data"]["reason"] == "unauthorized"


def test_stream_needs_content_tier_and_caps_viewers(world):
    tid = start_shell(world)
    c = world["rig"].client
    assert c.get(f"/api/den/terms/{tid}/stream").status_code == 404        # login only
    world["api"].subs[tid] = den_api.SUBS_PER_TERM
    assert c.get(f"/api/den/terms/{tid}/stream", headers=world["read"]).status_code == 429
    # One device cannot hold the whole pool: a per-device cap, too.
    world["api"].subs.pop(tid, None)
    world["api"].subs_by_dev["read-dev"] = den_api.SUBS_PER_DEVICE
    r = c.get(f"/api/den/terms/{tid}/stream", headers=world["read"])
    assert r.status_code == 429 and "per device" in r.json()["detail"]
    world["api"].subs_by_dev.clear()


def test_screen_reads_have_a_per_device_rate(world, monkeypatch):
    tid = start_shell(world)
    c = world["rig"].client
    monkeypatch.setattr(den_api, "READ_RATE_PER_MIN", 3)
    codes = [c.get(f"/api/den/terms/{tid}/screen", headers=world["read"]).status_code
             for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    # Its own budget: the device's writes are untouched.
    assert take(world, tid).status_code == 200


def test_ring_bounds_and_gaps():
    ring = den_api.Ring(cap=10)
    ring.append(b"0123456789")
    ring.append(b"abcde")
    assert ring.start == 5 and ring.end == 15 and ring.size == 10
    assert ring.read(5) == b"56789abcde"
    assert ring.read(4) is None                    # fell out: repaint
    cur = ring.cursor()
    assert ring.parse(cur) == 15
    ring.gap()
    assert ring.parse(cur) is None                 # every old cursor repaints
    ring.append(b"x" * 25)
    assert ring.size == 10 and ring.read(ring.start) == b"x" * 10


def test_ring_coalesces_small_writes_and_reads_caught_up_fast():
    ring = den_api.Ring()
    for _ in range(200_000):
        ring.append(b"x")
    assert len(ring.chunks) <= den_api.RING_BYTES // den_api.RING_COALESCE + 2
    assert ring.read(ring.end) == b""
    assert ring.read(ring.end - 3) == b"xxx"
    # Fast is tested as a property, not a wall-clock bound (which flakes on
    # a loaded host): a caught-up read never touches the chunks, and a read
    # near the end visits only the last few, however many the ring holds.
    class Counting(type(ring.chunks)):
        visits = 0

        def __getitem__(self, i):
            Counting.visits += 1
            return super().__getitem__(i)

        def __iter__(self):
            raise AssertionError("read() iterated every chunk")

    ring.chunks = Counting(ring.chunks)
    assert len(ring.chunks) > 10
    for _ in range(1000):
        assert ring.read(ring.end) == b""
    assert Counting.visits == 0
    assert ring.read(ring.end - 3) == b"xxx"
    assert 0 < Counting.visits <= 4
    # Positions inside a coalesced chunk still read exactly.
    r2 = den_api.Ring(cap=64)
    for ch in b"abcdefghij":
        r2.append(bytes([ch]))
    assert r2.read(3) == b"defghij" and r2.read(10) == b""


def test_repaint_bytes_crlf_clip_and_cursor():
    body = den_api.repaint_bytes(b"a\nb\n", (3, 1))
    assert body == b"a\r\nb\x1b[0m\x1b[2;4H"
    big = b"x" * 100 + b"\n" + b"y" * den_api.SNAPSHOT_MAX
    out = den_api.repaint_bytes(big, None)
    assert len(out) <= den_api.SNAPSHOT_MAX and b"x" not in out[:10]


# ---------------------------------------------------------------------------
# Vendored xterm.js
# ---------------------------------------------------------------------------

def test_vendor_files_match_the_lock_and_are_served(world):
    lock = json.load(open(den_api.VENDOR_LOCK))
    names = {"@xterm/xterm": "6.0.0", "@xterm/addon-fit": "0.11.0"}
    assert {p["name"]: p["version"] for p in lock["packages"]} == names
    c = world["rig"].client
    for pkg in lock["packages"]:
        assert pkg["integrity"].startswith("sha512-")
        assert pkg["tarball"].startswith("https://registry.npmjs.org/")
        assert pkg["license"] == "MIT"
        for name, meta in pkg["files"].items():
            data = open(os.path.join(den_api.VENDOR_DIR, name), "rb").read()
            assert hashlib.sha256(data).hexdigest() == meta["sha256"], name
            r = c.get(f"/vendor/xterm/{name}")
            assert r.status_code == 200 and r.content == data
    assert c.get("/vendor/xterm/VENDOR.lock").status_code == 404
    assert c.get("/vendor/xterm/../den_api.py").status_code == 404


def test_a_tampered_vendor_file_is_not_served(tmp_path):
    for name in os.listdir(den_api.VENDOR_DIR):
        shutil.copy(os.path.join(den_api.VENDOR_DIR, name), tmp_path / name)
    with open(tmp_path / "xterm.js", "ab") as fh:
        fh.write(b"\n;fetch('https://evil.example')")
    got = den_api.load_vendor(str(tmp_path / "VENDOR.lock"))
    assert "xterm.js" not in got and "addon-fit.js" in got


# ---------------------------------------------------------------------------
# Against a real tmux (skips loudly without one)
# ---------------------------------------------------------------------------

try:
    TMUX = den.find_tmux()
except den.DenError as exc:
    TMUX = None
    _NO_TMUX = f"SKIPPED LOUDLY: the real-tmux den API tests need tmux >= 3.2 ({exc})"
    warnings.warn(_NO_TMUX)
else:
    _NO_TMUX = ""


@pytest.fixture()
def real(world, monkeypatch):
    if TMUX is None:
        pytest.skip(_NO_TMUX)
    ddir = os.environ["OPENBEAST_DEN_DIR"]
    holder = den.TmuxHolder(ddir, tmux=TMUX)
    api = world["api"]
    api.den = den.Den(holder=holder, ddir=ddir)
    recipes = world["rig"].run / "den-recipes.json"
    recipes.write_text(json.dumps({"cli": {"cat": {"argv": ["cat"]}}}))
    os.chmod(recipes, 0o600)
    world["holder"] = holder
    yield world
    api.stop()
    holder.stop_server()


def test_real_tmux_type_and_read_back(real):
    c = real["rig"].client
    body = {"recipe": "cli", "arg": "cat", "cwd": str(real["work"]), "cols": 80, "rows": 24}
    dry = c.post("/api/den/terms", headers=hdr(real["den"]), json=dict(body, dry_run=True))
    assert dry.status_code == 200, dry.text
    r = c.post("/api/den/terms", headers=hdr(real["den"]),
               json=dict(body, confirm_sha256=dry.json()["plan_sha256"]))
    assert r.status_code == 201, r.text
    tid = r.json()["term"]["tid"]
    lease = take(real, tid, cols=80, rows=24).json()["lease"]
    api = real["api"]
    api.start()
    assert typed(real, tid, b"den-hello-1\r", lease).status_code == 200

    def screen_has(text):
        s = c.get(f"/api/den/terms/{tid}/screen?reader=1", headers=real["read"]).json()
        return text in s.get("text", "")

    deadline = time.monotonic() + 8
    while not screen_has("den-hello-1") and time.monotonic() < deadline:
        time.sleep(0.1)
    assert screen_has("den-hello-1")
    # The stream repaints, then carries the next bytes live.

    def later():
        time.sleep(0.5)
        typed(real, tid, b"den-live-2\r", lease)

    threading.Thread(target=later, daemon=True).start()
    with c.stream("GET", f"/api/den/terms/{tid}/stream", headers=real["read"]) as resp:
        frames = _events(resp, lambda f: b"den-live-2" in b"".join(
            base64.b64decode(x["data"]["data"]) for x in f if x["event"] == "out"))
    assert frames[1]["event"] == "repaint"
    assert b"den-hello-1" in base64.b64decode(frames[1]["data"]["data"])
    assert b"den-live-2" in b"".join(base64.b64decode(f["data"]["data"])
                                     for f in frames if f["event"] == "out")
    # A resize by the lease holder sticks; the window size follows it.
    r = c.post(f"/api/den/terms/{tid}/resize", headers=dict(hdr(real["den"]), **{
        "X-Den-Lease": lease}), json={"cols": 100, "rows": 30})
    assert r.status_code == 200
    assert real["holder"].terminals()[tid].cols == 100
    r = c.post(f"/api/den/terms/{tid}/kill", headers=hdr(real["den"]), json={})
    assert r.status_code == 200
    assert tid not in real["holder"].terminals()


def test_real_terminal_survives_a_beast_chat_restart(real, monkeypatch):
    """T1 for the API: stopping the den inside beast-chat (what a beast-chat
    restart does) leaves tmux and the pane alone, and a fresh app finds the
    terminal live, with the same program, and can type into it."""
    rig = real["rig"]
    c = rig.client
    body = {"recipe": "cli", "arg": "cat", "cwd": str(real["work"]), "cols": 80, "rows": 24}
    dry = c.post("/api/den/terms", headers=hdr(real["den"]), json=dict(body, dry_run=True))
    r = c.post("/api/den/terms", headers=hdr(real["den"]),
               json=dict(body, confirm_sha256=dry.json()["plan_sha256"]))
    assert r.status_code == 201, r.text
    tid = r.json()["term"]["tid"]
    holder = real["holder"]
    pid = holder.terminals()[tid].pid
    real["api"].start()
    real["api"].stop()                               # beast-chat going down
    info = holder.terminals().get(tid)
    assert info is not None and not info.dead and info.pid == pid
    # A new beast-chat: a fresh app and a fresh holder on the same den dir.
    ddir = os.environ["OPENBEAST_DEN_DIR"]
    monkeypatch.setattr(den_api, "make_holder", lambda d: den.TmuxHolder(ddir, tmux=TMUX))
    rig._app = None
    c2 = rig.client
    new_api = rig._app.state.den
    try:
        listing = c2.get("/api/den/terms", headers=real["den"]).json()
        me = [t for t in listing["terms"] if t["tid"] == tid]
        assert me and me[0]["state"] == "live"
        lease = c2.post(f"/api/den/terms/{tid}/lease", headers=hdr(real["den"]),
                        json={"cols": 80, "rows": 24}).json()["lease"]
        h = dict(hdr(real["den"]), **{"X-Den-Lease": lease})
        r = c2.post(f"/api/den/terms/{tid}/input", headers=h,
                    json={"data": base64.b64encode(b"after-restart\r").decode()})
        assert r.status_code == 200
        deadline = time.monotonic() + 8
        while (b"after-restart" not in holder.snapshot(tid, joined=True)
               and time.monotonic() < deadline):
            time.sleep(0.1)
        assert b"after-restart" in holder.snapshot(tid, joined=True)
        assert holder.terminals()[tid].pid == pid
    finally:
        new_api.stop()
