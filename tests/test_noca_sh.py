#!/usr/bin/env python3
"""scripts/noca.sh (beast-noca) against a fake noca CLI and a fake beast-gate.

Everything runs with a throwaway HOME. `noca`, `docker`, `multipass`, `lsof`
and `cosign` are stubs that record their argv (and, for noca, whether the
gate key is in its environment) to a log; the gate is a stdlib HTTP server
on loopback that checks the bearer, lists a model and answers or refuses an
image.

  - changing commands are dry runs without --run: no noca call changes state
  - routes: provider "openbeast" (type local) at the gate's origin, the key
    named by --api-key-env only, both aliases to the served model; the router
    starts with the key in its ENVIRONMENT; the key is on no argv and in no
    output
  - existing provider/routes are updated and replaced, not duplicated
  - up --run: gateway, router, VM, sandbox, link, probe, in that order; a
    second up reuses the VM and the sandbox
  - doctor: names a model that refuses images, a key file that is not 0600,
    and is "ready" when everything is in place
  - key --api-key-stdin stores 0600 and refuses a malformed key
  - install --run: refuses a sha256 that does not match the pin, installs a
    matching one and links ~/.local/bin/noca, never over a foreign file
  - run: waits to completion and prints the result; stops with exit 3 when
    the agent waits for an answer, exit 4 when it paused with nothing open,
    exit 5 when the state cannot be read NOCA_UNKNOWN_LIMIT times in a row
  - doctor warns (never fails) when the local agent image or OpenShell is
    not the pinned one

Run: python3 -m pytest tests/test_noca_sh.py -q
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = "c0ffee" + "0" * 58
MODEL = "DeepSeek-V4.1-Flash-1214-DERISKED"

FAKE_NOCA = r'''#!/usr/bin/env python3
import hashlib, json, os, sys
log = os.environ["FAKE_LOG"]
st_path = os.environ["FAKE_STATE"]
st = json.load(open(st_path)) if os.path.exists(st_path) else {"providers": [], "routes": [], "vms": [], "sandboxes": [], "task": []}
key = os.environ.get("OPENBEAST_NOCA_GATE_KEY")
with open(log, "a") as f:
    f.write(json.dumps({"tool": "noca", "argv": sys.argv[1:],
                        "key_env_sha": hashlib.sha256(key.encode()).hexdigest() if key else None,
                        "docker_host": os.environ.get("DOCKER_HOST")}) + "\n")
a = [x for x in sys.argv[1:] if x not in ("-o", "json")]
js = "-o" in sys.argv
def save(): json.dump(st, open(st_path, "w"))
def out(o): print(json.dumps(o))
if a[:1] == ["version"]:
    print("noca 0.0.1 (fake)")
    if os.environ.get("FAKE_OPENSHELL"): print("openshell " + os.environ["FAKE_OPENSHELL"])
elif a[:3] == ["router", "provider", "list"]: out({"providers": st["providers"]})
elif a[:3] == ["router", "provider", "create"]:
    st["providers"].append({"name": a[a.index("--name") + 1]}); save()
elif a[:3] == ["router", "route", "list"]: out({"routes": st["routes"]})
elif a[:3] == ["router", "route", "add"]:
    st["routes"].append({"alias": a[a.index("--alias") + 1], "model": a[a.index("--model") + 1]}); save()
elif a[:3] == ["router", "route", "remove"]:
    st["routes"] = [r for r in st["routes"] if r["alias"] != a[3]]; save()
elif a[:2] == ["vm", "list"]: out({"vms": st["vms"]}) if js else print("vm table")
elif a[:2] == ["vm", "create"]:
    vm = {"id": "vm-%d" % (len(st["vms"]) + 1), "display_name": "noca-vm-%d" % (len(st["vms"]) + 1)}
    st["vms"].append(vm); save(); out({"vm": vm})
elif a[:2] == ["sandbox", "list"]: out({"sandboxes": st["sandboxes"]}) if js else print("sandbox table")
elif a[:2] == ["sandbox", "create"]:
    st["sandboxes"].append({"name": a[a.index("--name") + 1]}); save()
elif a[:2] == ["task", "status"]:
    seq = st.get("task") or ["completed"]
    s = seq.pop(0) if len(seq) > 1 else seq[0]
    st["task"] = seq; save(); out({"state": s})
elif a[:2] == ["task", "result"]: print("RESULT: the desktop shows a file manager")
elif a[:3] == ["task", "feedback", "list"]:
    reqs = st.get("feedback", [{"id": "req-1", "kind": "approval", "status": "pending"}])
    out({"requests": reqs}) if js else print("\n".join("%s %s: run `ls`" % (r["id"], r.get("kind")) for r in reqs) or "no requests")
'''

STUB = r'''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"tool": os.path.basename(sys.argv[0]), "argv": sys.argv[1:]}) + "\n")
name = os.path.basename(sys.argv[0])
if name == "docker":
    if sys.argv[1:3] == ["image", "inspect"]:
        d = os.environ.get("FAKE_REPODIGESTS")
        if not d: sys.exit(1)               # not pulled
        print(d)
    elif "version" in sys.argv: print(os.environ.get("FAKE_ENGINE", "27.3.1"))
    elif "--format" in sys.argv: print("linux")
elif name == "multipass": print("multipass 1.15.0")
elif name == "cosign": print("GitVersion: v3.1.3")
elif name == "lsof": sys.exit(1)        # as the real one does when nothing listens
elif name == "brew":
    if "--cask" in sys.argv: print("sudo: a password is required"); sys.exit(1)
'''


class Gate:
    def __init__(self, vision=True):
        self.vision = vision
        g = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _ok(self):
                return self.headers.get("Authorization") == "Bearer " + KEY

            def _send(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if not self._ok():
                    return self._send(401, {"error": {"message": "unauthorized"}})
                self._send(200, {"data": [{"id": MODEL}]})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(n)
                if not self._ok():
                    return self._send(401, {"error": {"message": "unauthorized"}})
                if g.vision:
                    return self._send(200, {"choices": [{"message": {"content": "Red."}}]})
                self._send(400, {"error": {"message": "this server accepts text parts only; image, audio and video inputs are unsupported"}})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class Env:
    def __init__(self, tmp, gate, key=True, noca=True):
        self.tmp = tmp
        self.home = tmp / "home"
        self.home.mkdir()
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.log = tmp / "calls.jsonl"
        self.state = tmp / "fake-noca-state.json"
        self.repo = tmp / "repo"
        for rel in ("scripts/noca.sh", "scripts/noca/pins.json", "scripts/lib/curl_auth.sh"):
            (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(os.path.join(REPO, rel), self.repo / rel)
        for t in ("docker", "multipass", "cosign", "lsof"):
            p = self.bin / t
            p.write_text(STUB)
            p.chmod(0o755)
        self.noca = self.home / ".openbeast-client" / "noca" / "bin" / "noca"
        if noca:
            self.noca.parent.mkdir(parents=True)
            self.noca.write_text(FAKE_NOCA)
            self.noca.chmod(0o755)
        self.keyfile = self.home / ".config" / "openbeast" / "noca-gate.key"
        if key:
            self.keyfile.parent.mkdir(parents=True)
            self.keyfile.write_text(KEY + "\n")
            self.keyfile.chmod(0o600)
        (self.home / ".openbeast-client.env").write_text(
            "OPENBEAST_AGENT_INFERENCE_URL='%s/v1'\n" % gate.url)

    def run(self, *args, stdin=None, extra=None):
        env = {"HOME": str(self.home), "PATH": "%s:/usr/bin:/bin:/usr/sbin:/sbin" % self.bin,
               "FAKE_LOG": str(self.log), "FAKE_STATE": str(self.state),
               "NOCA_COSIGN_BIN": str(self.bin / "cosign"), "NOCA_POLL_S": "0",
               "DOCKER_HOST": "unix:///tmp/fake-docker.sock"}
        env.update(extra or {})
        r = subprocess.run(["bash", str(self.repo / "scripts" / "noca.sh"), *args],
                           capture_output=True, text=True, env=env, input=stdin, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def calls(self, tool="noca"):
        if not self.log.exists():
            return []
        return [c for c in map(json.loads, self.log.read_text().splitlines()) if c["tool"] == tool]

    def set_state(self, **kw):
        st = {"providers": [], "routes": [], "vms": [], "sandboxes": [], "task": []}
        st.update(kw)
        self.state.write_text(json.dumps(st))


MUTATING = {("router", "provider", "create"), ("router", "provider", "update"), ("router", "route", "add"),
            ("router", "route", "remove"), ("router", "start"), ("gateway", "start"), ("vm", "create"),
            ("sandbox", "create"), ("sandbox", "link"), ("router", "probe"), ("gateway", "stop"),
            ("sandbox", "destroy"), ("vm", "destroy")}


def _is_mutating(argv):
    a = [x for x in argv if x not in ("-o", "json")]
    return tuple(a[:3]) in MUTATING or tuple(a[:2]) in MUTATING


@pytest.fixture
def gate():
    g = Gate()
    yield g
    g.close()


def test_dry_runs_change_nothing(tmp_path, gate):
    e = Env(tmp_path, gate)
    for cmd in ("routes", "up", "down", "uninstall"):
        rc, out = e.run(cmd)
        assert rc == 0, (cmd, out)
        assert "would:" in out and "dry run" in out, (cmd, out)
    assert not [c for c in e.calls() if _is_mutating(c["argv"])], e.calls()


def test_routes_point_at_the_gate_and_keep_the_key_off_argv(tmp_path, gate):
    e = Env(tmp_path, gate)
    rc, out = e.run("routes", "--run")
    assert rc == 0, out
    calls = e.calls()
    create = [c for c in calls if c["argv"][:3] == ["router", "provider", "create"]][0]["argv"]
    assert create[create.index("--type") + 1] == "local"
    assert create[create.index("--base-url") + 1] == gate.url           # origin, no /v1
    assert create[create.index("--api-key-env") + 1] == "OPENBEAST_NOCA_GATE_KEY"
    routes = {tuple(c["argv"][c["argv"].index("--alias") + 1:c["argv"].index("--alias") + 2]): c["argv"]
              for c in calls if c["argv"][:3] == ["router", "route", "add"]}
    assert set(routes) == {("noca/planning",), ("noca/general",)}
    for argv in routes.values():
        assert argv[argv.index("--model") + 1] == MODEL and argv[argv.index("--provider") + 1] == "openbeast"
    start = [c for c in calls if c["argv"][:2] == ["router", "start"]]
    assert start and start[0]["key_env_sha"] == hashlib.sha256(KEY.encode()).hexdigest()
    assert all(c["key_env_sha"] is None for c in calls if c["argv"][:2] != ["router", "start"])
    assert KEY not in e.log.read_text() and KEY not in out


def test_existing_provider_and_routes_are_updated_not_duplicated(tmp_path, gate):
    e = Env(tmp_path, gate)
    e.set_state(providers=[{"name": "openbeast"}],
                routes=[{"alias": "noca/planning", "model": "old"}, {"alias": "noca/general", "model": "old"}])
    rc, out = e.run("routes", "--run", "--general", "Qwen3.8-27B-Vision")
    assert rc == 0, out
    argvs = [c["argv"] for c in e.calls()]
    assert any(a[:3] == ["router", "provider", "update"] for a in argvs)
    assert not any(a[:3] == ["router", "provider", "create"] for a in argvs)
    assert sum(1 for a in argvs if a[:3] == ["router", "route", "remove"]) == 2
    st = json.loads(e.state.read_text())
    assert sorted((r["alias"], r["model"]) for r in st["routes"]) == [
        ("noca/general", "Qwen3.8-27B-Vision"), ("noca/planning", MODEL)]


def test_up_runs_in_order_and_reuses_what_exists(tmp_path, gate):
    e = Env(tmp_path, gate)
    rc, out = e.run("up", "--run")
    assert rc == 0, out
    seq = [tuple(c["argv"][:2]) for c in e.calls() if _is_mutating(c["argv"])]
    order = [("gateway", "start"), ("router", "provider"), ("router", "start"), ("vm", "create"),
             ("sandbox", "create"), ("sandbox", "link"), ("router", "probe")]
    idx = [next(i for i, s in enumerate(seq) if s == o) for o in order]
    assert idx == sorted(idx), seq
    link = [c["argv"] for c in e.calls() if c["argv"][:2] == ["sandbox", "link"]][0]
    assert link[2:4] == ["openbeast", "noca-vm-1"]
    assert "VM=noca-vm-1" in (e.home / ".openbeast-client" / "noca" / "state").read_text()
    n = len(e.calls())
    rc, out = e.run("up", "--run")
    assert rc == 0, out
    later = [c["argv"] for c in e.calls()[n:]]
    assert not any(a[:2] in (["vm", "create"], ["sandbox", "create"]) for a in later), later
    assert all(c["docker_host"] == "unix:///tmp/fake-docker.sock" for c in e.calls())


def test_doctor_names_a_model_without_vision(tmp_path):
    g = Gate(vision=False)
    try:
        e = Env(tmp_path, g)
        rc, out = e.run("doctor")
        assert rc != 0 and "refuses images" in out and "accepts text parts only" in out, out
        assert "port 8090 free" in out and "gate device key" in out, out       # doctor ran every check
        g.vision = True
        rc, out = e.run("doctor")
        assert rc == 0 and "accepts screenshots" in out and out.rstrip().endswith("ready"), out
        e.keyfile.chmod(0o644)
        rc, out = e.run("doctor")
        assert rc != 0 and "mode 0600" in out, out
        assert KEY not in out
    finally:
        g.close()


def test_doctor_flags_an_engine_too_old_for_openshell(tmp_path, gate):
    e = Env(tmp_path, gate)
    rc, out = e.run("doctor", extra={"FAKE_ENGINE": "20.10.16", "NOCA_SKIP_VISION_PROBE": "1"})
    assert rc != 0 and "too old for OpenShell" in out, out
    rc, out = e.run("doctor", extra={"FAKE_ENGINE": "27.3.1", "NOCA_SKIP_VISION_PROBE": "1"})
    assert "Docker engine 27.x" in out and "too old" not in out, out


def test_key_stdin_stores_0600_and_refuses_junk(tmp_path, gate):
    e = Env(tmp_path, gate, key=False)
    rc, out = e.run("key", "--api-key-stdin", stdin="not-a-key\n")
    assert rc != 0 and not e.keyfile.exists()
    rc, out = e.run("key", "--api-key-stdin", stdin=KEY + "\n")
    assert rc == 0, out
    assert stat.S_IMODE(e.keyfile.stat().st_mode) == 0o600 and e.keyfile.read_text().strip() == KEY
    assert KEY not in out
    rc, out = e.run("key")
    assert "clients.sh enroll mac-noca" in out


def _release(tmp_path, body=b"#!/bin/sh\necho 'noca 0.0.1 (fake)'\n"):
    rel = tmp_path / "release"
    rel.mkdir()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        ti = tarfile.TarInfo("noca")
        ti.size = len(body)
        ti.mode = 0o755
        t.addfile(ti, io.BytesIO(body))
    data = buf.getvalue()
    return rel, data, hashlib.sha256(data).hexdigest()


def _plat():
    import platform
    m = platform.machine().lower()
    return "%s_%s" % ("darwin" if platform.system() == "Darwin" else "linux",
                      "arm64" if m in ("arm64", "aarch64") else "amd64")


def test_install_checks_the_pin_and_never_clobbers(tmp_path, gate):
    e = Env(tmp_path, gate, noca=False)
    rel, data, sha = _release(tmp_path)
    (rel / ("noca_0.0.1_%s.tar.gz" % _plat())).write_bytes(data)
    base = "file://%s" % rel
    rc, out = e.run("install", "--run", extra={"NOCA_RELEASE_BASE": base})
    assert rc != 0 and "sha256 mismatch" in out and not e.noca.exists(), out
    pins = json.loads((e.repo / "scripts/noca/pins.json").read_text())
    pins["noca"]["cli_sha256"][_plat()] = sha
    (e.repo / "scripts/noca/pins.json").write_text(json.dumps(pins))
    foreign = e.home / ".local" / "bin" / "noca"
    foreign.parent.mkdir(parents=True)
    foreign.write_text("someone else's noca\n")
    rc, out = e.run("install", "--run", extra={"NOCA_RELEASE_BASE": base})
    assert rc == 0 and "sha256 matches the pin" in out, out
    assert e.noca.exists() and os.access(e.noca, os.X_OK)
    assert foreign.read_text() == "someone else's noca\n" and "not ours: left alone" in out
    foreign.unlink()
    rc, out = e.run("install", "--run", extra={"NOCA_RELEASE_BASE": base})
    assert rc == 0 and os.readlink(foreign) == str(e.noca), out


def test_install_gets_the_cli_even_when_a_brew_step_fails(tmp_path, gate):
    e = Env(tmp_path, gate, noca=False)
    (e.bin / "brew").write_text(STUB)
    (e.bin / "brew").chmod(0o755)
    os.remove(e.bin / "multipass")
    rel, data, sha = _release(tmp_path)
    (rel / ("noca_0.0.1_%s.tar.gz" % _plat())).write_bytes(data)
    pins = json.loads((e.repo / "scripts/noca/pins.json").read_text())
    pins["noca"]["cli_sha256"][_plat()] = sha
    (e.repo / "scripts/noca/pins.json").write_text(json.dumps(pins))
    rc, out = e.run("install", "--run", extra={"NOCA_RELEASE_BASE": "file://%s" % rel})
    assert e.noca.exists(), out
    if _plat().startswith("darwin"):
        assert "needs your admin password" in out and rc == 0, out


def test_run_waits_and_stops_for_answers(tmp_path, gate):
    e = Env(tmp_path, gate)
    e.set_state(task=["running", "running", "completed"])
    rc, out = e.run("run", "Describe the desktop.", "--task-id", "t1")
    assert rc == 0 and "RESULT: the desktop shows a file manager" in out, out
    start = [c["argv"] for c in e.calls() if c["argv"][:2] == ["task", "start"]][0]
    assert start[2:] == ["openbeast", "--task-id", "t1", "--query", "Describe the desktop."]
    e.set_state(task=["running", "awaiting_input"])
    rc, out = e.run("run", "Open the terminal.", "--task-id", "t2")
    assert rc == 3 and "req-1 approval" in out and "respond --task-id t2" in out, out
    # Paused with every request answered (or none): not "waiting for you".
    e.set_state(task=["running", "paused"], feedback=[{"id": "req-1", "status": "answered"}])
    rc, out = e.run("run", "Open the terminal.", "--task-id", "t3")
    assert rc == 4 and "nothing is waiting" in out and "resume --task-id t3" in out, out
    assert "waiting for you" not in out, out
    # Paused with an open request: still waiting for you.
    e.set_state(task=["running", "paused"], feedback=[{"id": "req-2", "status": "pending"}])
    rc, out = e.run("run", "Open the terminal.", "--task-id", "t4")
    assert rc == 3 and "waiting for you" in out, out
    rc, out = e.run("resume", "--task-id", "t3")
    assert rc == 0, out
    assert [c["argv"] for c in e.calls()][-1][:4] == ["task", "start", "openbeast", "--task-id"], out


def test_run_gives_up_when_the_state_cannot_be_read(tmp_path, gate):
    """Review U066-13: an empty state (gateway, router or sandbox down)
    matched no case and `run` polled forever."""
    e = Env(tmp_path, gate)
    e.set_state(task=[""])
    rc, out = e.run("run", "Describe the desktop.", "--task-id", "t5",
                    extra={"NOCA_UNKNOWN_LIMIT": "3"})
    assert rc == 5 and "could not be read 3 times" in out and "status --task-id t5" in out, out
    assert sum(1 for c in e.calls() if c["argv"][:2] == ["task", "status"]) == 3
    # an unknown state between readable ones resets the count
    e.set_state(task=["", "", "running", "", "", "completed"])
    rc, out = e.run("run", "Describe the desktop.", "--task-id", "t6",
                    extra={"NOCA_UNKNOWN_LIMIT": "3"})
    assert rc == 0 and "RESULT:" in out, out


def test_doctor_checks_the_pinned_agent_image_and_openshell(tmp_path, gate):
    """Review U074-2: pins.json recorded the agent image digest and the
    OpenShell version, and nothing compared them."""
    e = Env(tmp_path, gate)
    pins = json.loads((e.repo / "scripts/noca/pins.json").read_text())["noca"]
    img = pins["agent_image"]
    base = {"NOCA_SKIP_VISION_PROBE": "1"}
    rc, out = e.run("doctor", extra=base)
    assert rc == 0 and "not in the local engine yet" in out and "OpenShell version not reported" in out, out
    for d in (img["digest"], img["arm64"], img["amd64"]):
        rc, out = e.run("doctor", extra={**base, "FAKE_REPODIGESTS": "%s@%s" % (img["repository"], d),
                                         "FAKE_OPENSHELL": pins["openshell"]})
        assert rc == 0 and "matches the pinned digest" in out, out
        assert "OpenShell %s (pinned)" % pins["openshell"] in out, out
    rc, out = e.run("doctor", extra={**base, "FAKE_REPODIGESTS": "%s@sha256:%s" % (img["repository"], "e" * 64),
                                     "FAKE_OPENSHELL": "v0.2.0"})
    assert "not the digest pinned" in out and "e" * 64 in out, out
    assert "OpenShell v0.2.0 is not the pinned" in out, out
    assert rc == 0 and out.rstrip().endswith("ready"), out           # warnings, not failures
