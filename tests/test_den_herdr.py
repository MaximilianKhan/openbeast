#!/usr/bin/env python3
"""beast-den's OPTIONAL herdr-core backend (agents/den_herdr.py).

The Holder contract itself is tests/test_den_holder_conformance.py, which
runs every holder test against a fake herdr-core (and the real pinned one
when installed). This file covers what is herdr-specific: the frame codec,
the method allowlist, the hello check that refuses a network-era build, the
binary pin and network-code scan, the paths (socket in a 0700 directory,
state on tmpfs, shredded on stop), the committed config, the scrubbed core
environment, what every terminal.run carries (no parent, no notify), the
refusal of a core with machines added, the backend switch, doctor's rows
about the operator's own herdr installs, and the offline install from a
tarball. None of it needs tmux or the network.

Each test that starts the fake core uses its own den dir under /tmp and
stops (and shreds) the core at teardown.
"""

import contextlib
import io
import json
import os
import shutil
import socket
import stat
import sys
import tarfile
import tempfile
import threading
import time

import pytest

AGENTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agents")
sys.path.insert(0, AGENTS)

import den  # noqa: E402
import den_herdr as dh  # noqa: E402

PY = sys.executable
FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "fixtures", "herdr", "fake_herdr_core.py")
#: What the RUNNING fake core's executable hashes to: this interpreter
#: (dh.check_running_core checks the process, not the wrapper script).
_EXE = dh.process_exe(os.getpid())
CORE_PINS = {dh.sha256_file(_EXE): dh.HERDR_VERSION} if _EXE else {}


def wait_for(cond, timeout=8.0, step=0.05):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(step)
    return cond()


@pytest.fixture
def tmpd():
    d = tempfile.mkdtemp(prefix="obdh-", dir="/tmp")
    yield d
    shutil.rmtree(d, ignore_errors=True)


def write_fake(dirpath, **knobs):
    """An executable herdr-core running the fake. The core starts with the
    den's scrubbed environment, so test knobs are baked into the wrapper."""
    path = os.path.join(dirpath, "herdr-core")
    os.makedirs(dirpath, exist_ok=True)
    env = "".join(f"{k}={v} " for k, v in knobs.items())
    with open(path, "w") as fh:
        fh.write(f"#!/bin/sh\n{env}exec {PY} {FAKE} \"$@\"\n")
    os.chmod(path, 0o755)
    return path


@pytest.fixture
def fake_bin(tmpd):
    return write_fake(os.path.join(tmpd, "bin"))


@pytest.fixture
def knob_holder(tmpd, isolate):
    """A holder whose fake core starts with the given test knobs."""
    made = []

    def make(**knobs):
        b = write_fake(os.path.join(tmpd, "kbin%d" % len(made)), **knobs)
        h = dh.HerdrHolder(os.path.join(tmpd, "kden%d" % len(made)), herdr=b,
                           pins={dh.sha256_file(b): dh.HERDR_VERSION}, core_pins=CORE_PINS)
        made.append(h)
        return h
    yield make
    for h in made:
        h.close()
        try:
            h.stop_server()
        except den.DenError:
            # A refused core (wrong version, network methods) fails the
            # hello check: end it by its own CLI, then shred.
            _kill_fake(h)


@pytest.fixture
def isolate(monkeypatch, tmpd):
    """No conf, no real run dir, no backend override from the caller."""
    monkeypatch.setenv("OPENBEAST_CONF", os.path.join(tmpd, "absent.conf"))
    monkeypatch.setenv("OPENBEAST_RUN_DIR", os.path.join(tmpd, "run"))
    for k in ("DEN_BACKEND", "OPENBEAST_DEN_BACKEND", "DEN_HERDR_BIN",
              "OPENBEAST_DEN_HERDR_BIN", "DEN_HERDR_STATE_DIR",
              "OPENBEAST_DEN_HERDR_STATE_DIR", "HC_SOCKET", "HC_SESSION",
              "HC_TRANSPORT", "FAKE_HERDR_VERSION", "FAKE_HERDR_EXTRA_METHODS",
              "FAKE_HERDR_MACHINES"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def holder(tmpd, fake_bin, isolate):
    h = dh.HerdrHolder(os.path.join(tmpd, "den"), herdr=fake_bin,
                       pins={dh.sha256_file(fake_bin): dh.HERDR_VERSION}, core_pins=CORE_PINS)
    yield h
    h.close()
    h.stop_server()


def _kill_fake(h):
    """End a fake core the den refused to talk to (it fails the hello
    check, so server.stop cannot be sent): by the pid in its state."""
    import signal
    try:
        with open(os.path.join(fake_state(h), "pid")) as fh:
            os.kill(int(fh.read().strip()), signal.SIGKILL)
    except (OSError, ValueError):
        pass
    time.sleep(0.1)
    dh._shred_tree(h.state_candidates()[0])


def fake_state(h):
    return os.path.join(h.state_candidates()[0], "herdr-core", dh.HC_SESSION)


# --- frames -------------------------------------------------------------------

def test_frame_roundtrip_split_anywhere():
    frames = [(0, dh.DATA, b'{"a":1}'), (3, dh.RESIZE, b"\x50\x00\x18\x00"),
              (7, dh.CLOSE, b""), (2, dh.DATA, bytes(range(256)) * 10)]
    wire = b"".join(dh.encode_frame(*f) for f in frames)
    for cut in (1, 2, 5, 9, 13, 100, len(wire)):
        fr, got = dh.FrameReader(), []
        for i in range(0, len(wire), cut):
            got += fr.feed(wire[i:i + cut])
        assert got == frames


def test_oversized_frame_refused():
    fr = dh.FrameReader()
    with pytest.raises(den.DenError):
        fr.feed(dh._HDR.pack(1, dh.DATA, dh.MAX_PAYLOAD + 1))


# --- the hello check and the allowlist ------------------------------------------

def good_hello(**over):
    h = {"generation": 1, "version": dh.HERDR_VERSION, "framed": True,
         "core": {"id": "x", "name": "x"}, "methods": sorted(dh.RELEASED_METHODS),
         "features": []}
    h.update(over)
    return h


def test_hello_accepts_the_audited_api():
    dh.check_hello(good_hello())


@pytest.mark.parametrize("extra", ["network.join", "login", "invite", "join",
                                   "network.status", "relay.claim"])
def test_hello_refuses_a_network_era_build(extra):
    with pytest.raises(den.DenError, match="network|outside"):
        dh.check_hello(good_hello(methods=sorted(dh.RELEASED_METHODS) + [extra]))


def test_hello_refuses_unknown_methods_version_and_generation():
    with pytest.raises(den.DenError, match="outside the audited"):
        dh.check_hello(good_hello(methods=sorted(dh.RELEASED_METHODS) + ["terminal.teleport"]))
    with pytest.raises(den.DenError, match="only the audited"):
        dh.check_hello(good_hello(version="0.1.24"))
    with pytest.raises(den.DenError, match="generation"):
        dh.check_hello(good_hello(generation=2))
    with pytest.raises(den.DenError, match="lacks"):
        dh.check_hello(good_hello(methods=["hello"]))


def test_allowlist_is_inside_the_released_api_and_excludes_the_dangerous():
    assert dh.ALLOWED_METHODS <= dh.RELEASED_METHODS
    for m in ("machine.exec", "machine.add", "machine.connect", "file.read", "file.write",
              "file.edit", "terminal.send", "terminal.keys", "terminal.put",
              "terminal.put_begin", "doc.set", "events.subscribe", "server.restart",
              "terminal.keep", "templates.list"):
        assert m not in dh.ALLOWED_METHODS, m


class _NoSock:
    def sendall(self, data):            # pragma: no cover - must never be reached
        raise AssertionError("a refused method reached the socket")


def test_refused_methods_never_reach_the_socket():
    c = dh.HerdrConn.__new__(dh.HerdrConn)
    c.sock = _NoSock()
    c.dead = False
    c._wlock = threading.Lock()
    c._plock = threading.Lock()
    c._pending = {}
    c._next_id = 1
    for m in ("machine.exec", "file.write", "terminal.send", "network.join", "machine.add"):
        with pytest.raises(den.DenError, match="allowlist"):
            c.call(m, {})


# --- the binary ---------------------------------------------------------------

def test_verify_binary_pin_mode_owner_and_markers(tmpd):
    p = os.path.join(tmpd, "herdr-core")
    with open(p, "wb") as fh:
        fh.write(b"\x7fELF fake binary")
    os.chmod(p, 0o755)
    sha = dh.sha256_file(p)
    with pytest.raises(den.DenError, match="not an audited"):
        dh.verify_binary(p, pins={})
    assert dh.verify_binary(p, pins={sha: "0.1.23"}) == "0.1.23"
    os.chmod(p, 0o775)
    with pytest.raises(den.DenError, match="writable"):
        dh.verify_binary(p, pins={sha: "0.1.23"})
    os.chmod(p, 0o755)
    with open(p, "ab") as fh:
        fh.write(b"..https://cloud.herdr.dev/..iroh::endpoint..")
    sha = dh.sha256_file(p)
    with pytest.raises(den.DenError, match="network code"):
        dh.verify_binary(p, pins={sha: "0.1.23"})
    assert dh.scan_markers(p) == ["cloud.herdr.dev", "iroh::"]


def test_scan_finds_a_marker_across_a_chunk_boundary(tmpd):
    p = os.path.join(tmpd, "big")
    with open(p, "wb") as fh:
        fh.write(b"\0" * ((1 << 20) - 5) + b"relay-eu1.herdr.dev" + b"\0" * 10)
    assert dh.scan_markers(p) == ["relay-eu1.herdr.dev"]


def test_find_herdr_never_looks_on_path(tmpd, isolate, monkeypatch):
    own = os.path.join(tmpd, "path", "herdr-core")
    os.makedirs(os.path.dirname(own))
    with open(own, "w") as fh:
        fh.write("#!/bin/sh\n")
    os.chmod(own, 0o755)
    monkeypatch.setenv("PATH", os.path.dirname(own) + ":" + os.environ["PATH"])
    monkeypatch.setenv("HOME", tmpd)
    with pytest.raises(den.DenError, match="not installed"):
        dh.find_herdr()
    monkeypatch.setenv("DEN_HERDR_BIN", own)
    assert dh.find_herdr() == own


def test_pins_agree_with_the_ark_catalog():
    sys.path.insert(0, AGENTS)
    from ark import catalog
    cat = catalog.load()
    entries = {e.name: e for e in cat.select(only=("herdr-core",))}
    assert entries["herdr-core"].version == dh.HERDR_VERSION
    assert entries["herdr-core"].update == "manual"      # ark update never moves it
    pin = dh.HERDR_PINS[dh.HERDR_VERSION]
    assert entries["herdr-core"].commit == pin["commit"]
    arts = {a.platform: a for a in cat.artifacts if getattr(a, "entry", "") == "herdr-core"}
    assert set(arts) == set(pin["targets"])
    for plat, tgt in pin["targets"].items():
        assert arts[plat].sha256 == tgt["sha256"], plat
        assert arts[plat].size == tgt["size"], plat
        assert arts[plat].url.endswith(tgt["tarball"]), plat
        assert arts[plat].install == "manual"
    assert not catalog.lint(cat)


# --- paths, config, environment -----------------------------------------------

def test_socket_dir_is_0700_and_a_long_den_dir_falls_back(tmpd, fake_bin, isolate):
    h = dh.HerdrHolder(os.path.join(tmpd, "den"), herdr=fake_bin, pins={})
    st = os.lstat(os.path.dirname(h.sock))
    assert stat.S_IMODE(st.st_mode) == 0o700 and st.st_uid == os.geteuid()
    assert h.sock == os.path.join(tmpd, "den", "herdr", "h.sock")
    deep = os.path.join(tmpd, "d" * 60, "e" * 40, "den")
    h2 = dh.HerdrHolder(deep, herdr=fake_bin, pins={})
    assert len(h2.sock) + dh._HOLDER_SUFFIX <= den.MAX_SOCKET_PATH
    assert stat.S_IMODE(os.lstat(os.path.dirname(h2.sock)).st_mode) == 0o700
    with open(os.path.join(deep, "herdr", "socket-path")) as fh:
        assert fh.read().strip() == h2.sock


def test_state_goes_to_tmpfs_on_linux_else_inside_the_den_dir(tmpd, fake_bin, isolate,
                                                              monkeypatch):
    h = dh.HerdrHolder(os.path.join(tmpd, "den"), herdr=fake_bin, pins={})
    cands = h.state_candidates()
    assert cands[-1] == os.path.join(tmpd, "den", "herdr", "state")
    if sys.platform.startswith("linux") and len(cands) > 1:
        assert dh._is_tmpfs(os.path.dirname(cands[0]))
    else:
        assert len(cands) == 1 or not sys.platform.startswith("linux")
    st = os.lstat(h.state_home)
    assert stat.S_IMODE(st.st_mode) == 0o700
    over = os.path.join(tmpd, "ram", "state")
    monkeypatch.setenv("DEN_HERDR_STATE_DIR", over)
    h3 = dh.HerdrHolder(os.path.join(tmpd, "den3"), herdr=fake_bin, pins={})
    assert h3.state_candidates() == [over]


def test_is_tmpfs_reads_the_mount_table(monkeypatch, tmpd):
    table = os.path.join(tmpd, "mounts")
    with open(table, "w") as fh:
        fh.write("/dev/sda1 / ext4 rw 0 0\ntmpfs /run/user/1000 tmpfs rw 0 0\n"
                 "tmpfs /dev/shm tmpfs rw 0 0\n")
    real_open = open

    def fake_open(path, *a, **kw):
        return real_open(table if path == "/proc/self/mounts" else path, *a, **kw)
    monkeypatch.setattr("builtins.open", fake_open)
    monkeypatch.setattr(dh.os.path, "realpath", lambda p: p)
    assert dh._is_tmpfs("/run/user/1000/openbeast-den-herdr-x")
    assert dh._is_tmpfs("/dev/shm/x")
    assert not dh._is_tmpfs("/home/me/.run/den/herdr/state")


def test_committed_config_turns_the_dangerous_parts_off():
    text = dh.config_text()
    val = {k: dh._toml_value(text, k) for k in
           ("notes", "restore_screen", "history_mb", "draft_wait", "socket", "cloud_url")}
    assert val["notes"] == "false"
    assert val["restore_screen"] == "false"
    assert float(val["history_mb"]) <= 2
    assert val["socket"] is None and val["cloud_url"] is None   # HC_SOCKET decides; no cloud


def test_core_env_is_scrubbed_and_points_updates_at_a_dead_port(holder, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "s3cret")
    monkeypatch.setenv("OPENBEAST_CHAT_KEY", "s3cret")
    monkeypatch.setenv("HC_TRANSPORT", "tcp")
    env = holder.core_env()
    assert "s3cret" not in json.dumps(env)
    assert "HC_TRANSPORT" not in env
    assert env["HERDR_RELEASES_URL"] == dh.BLACKHOLE_RELEASES_URL
    assert env["HC_SOCKET"] == holder.sock and env["HC_SESSION"] == "den"
    assert env["XDG_CONFIG_HOME"].startswith(holder.base)
    assert env["HERDR_TELEMETRY"] == "0"


# --- against the fake core ------------------------------------------------------

def test_start_writes_the_config_and_the_core_starts_clean(holder):
    holder.start()
    st = fake_state(holder)
    with open(os.path.join(st, "started-config.toml")) as fh:
        assert fh.read() == dh.config_text()
    assert stat.S_IMODE(os.stat(holder.config_path).st_mode) == 0o600
    with open(os.path.join(st, "started-env.json")) as fh:
        env = json.load(fh)
    assert env["HERDR_RELEASES_URL"] == dh.BLACKHOLE_RELEASES_URL
    assert "HC_TRANSPORT" not in env


def test_every_run_has_no_parent_no_notify_and_the_den_label(holder, tmpd, monkeypatch):
    seen = []
    real = dh.HerdrConn.call

    def spy(self, method, params=None, timeout=15):
        seen.append((method, params))
        return real(self, method, params, timeout)
    monkeypatch.setattr(dh.HerdrConn, "call", spy)
    tid = den.Registry.new_tid(holder.start(), [])
    holder.spawn(tid, ["/bin/sleep", "30"], tmpd)
    runs = [p for m, p in seen if m == "terminal.run"]
    assert len(runs) == 1
    p = runs[0]
    assert p["no_parent"] is True and p["no_notify"] is True
    assert p["keep"] is False and p["name"] == tid
    assert p["labels"] == {dh.LABEL: "1"}
    assert p["argv"][:3] == [holder.den_exec, tid, "--"]
    assert "on" not in p and "caller" not in p          # never another machine


def test_only_allowlisted_methods_reach_the_core(holder, tmpd):
    tid = den.Registry.new_tid(holder.start(), [])
    holder.spawn(tid, ["/bin/sh", "-c", "cat"], tmpd, None, (100, 30))
    holder.send(tid, b"x\r")
    holder.resize(tid, 90, 25)
    holder.snapshot(tid)
    list(holder.events(timeout=0.3))
    holder.terminals()
    holder.kill(tid)
    with open(os.path.join(fake_state(holder), "calls.log")) as fh:
        methods = set(fh.read().split())
    assert methods <= dh.ALLOWED_METHODS, methods - dh.ALLOWED_METHODS
    assert {"terminal.run", "terminal.attach", "terminal.read"} <= methods


def test_a_core_with_machines_added_is_refused(knob_holder, tmpd, monkeypatch):
    h = knob_holder(FAKE_HERDR_MACHINES="1")
    with pytest.raises(den.DenError, match="machines added"):
        h.start()
    with pytest.raises(den.DenError, match="machines added"):
        h.spawn("d-123456789012-abcdef12", ["/bin/sleep", "5"], tmpd)
    monkeypatch.setenv("DEN_BACKEND", "herdr")
    rows = dh.doctor_rows(h.dir, home=tmpd, env={}, holder_factory=lambda d: h)
    assert any(r[0] == "warn" and "machines added" in r[1] for r in rows)


def test_a_network_era_core_on_the_socket_is_refused(knob_holder):
    h = knob_holder(FAKE_HERDR_EXTRA_METHODS="network.join,login")
    with pytest.raises(den.DenError, match="network"):
        h.start()


def test_a_core_of_another_version_is_refused(knob_holder):
    h = knob_holder(FAKE_HERDR_VERSION="0.2.0")
    with pytest.raises(den.DenError, match="only the audited"):
        h.start()


def test_stop_server_shreds_the_saved_screens(holder, tmpd):
    tid = den.Registry.new_tid(holder.start(), [])
    holder.spawn(tid, ["/bin/sh", "-c", "echo topsecret; sleep 30"], tmpd)
    assert wait_for(lambda: b"topsecret" in holder.snapshot(tid))
    state = holder.state_candidates()[0]
    holder.stop_server()
    assert not os.path.exists(state), os.listdir(state)
    assert holder.epoch() is None


def test_shred_refuses_while_the_core_runs(holder):
    holder.start()
    with pytest.raises(den.DenError, match="running"):
        holder.shred_state()


def test_shred_tree_overwrites_then_removes(tmpd):
    root = os.path.join(tmpd, "st")
    os.makedirs(os.path.join(root, "screens"))
    os.chmod(root, 0o700)
    p = os.path.join(root, "screens", "t1")
    with open(p, "wb") as fh:
        fh.write(b"secret" * 100)
    os.symlink("/etc/hosts", os.path.join(root, "link"))
    assert dh._shred_tree(root) == 1
    assert not os.path.exists(root)
    assert os.path.exists("/etc/hosts")                 # a link is removed, never followed


def test_a_failed_run_leaves_no_terminal_behind(holder, tmpd, monkeypatch):
    tid = den.Registry.new_tid(holder.start(), [])
    real = dh.HerdrConn.call

    def flaky(self, method, params=None, timeout=15):
        r = real(self, method, params, timeout)
        if method == "terminal.run":
            raise den.DenError("terminal.run timed out (test)")
        return r
    monkeypatch.setattr(dh.HerdrConn, "call", flaky)
    with pytest.raises(den.DenError):
        holder.spawn(tid, ["/bin/sleep", "60"], tmpd)
    monkeypatch.setattr(dh.HerdrConn, "call", real)
    assert tid not in holder.terminals()


def test_kill_never_touches_a_terminal_without_the_den_label(holder, tmpd):
    holder.start()
    holder._call("terminal.run", {"argv": ["/bin/sleep", "30"], "cwd": tmpd,
                                  "name": "d-123456789012-abcdef12"})
    assert holder.kill("d-123456789012-abcdef12") is False
    assert holder._call("terminal.get", {"terminal": "d-123456789012-abcdef12"})["state"] == "live"
    assert "d-123456789012-abcdef12" not in holder.terminals()


def test_input_never_resizes_a_terminal(holder, tmpd):
    tid = den.Registry.new_tid(holder.start(), [])
    holder.spawn(tid, ["/bin/sh", "-c", "cat"], tmpd, None, (132, 40))
    holder.send(tid, b"hello\r")
    time.sleep(0.2)
    info = holder.terminals()[tid]
    assert (info.cols, info.rows) == (132, 40)


def test_the_den_never_double_answers_a_probe():
    assert dh.HerdrHolder.answers_probes is True
    assert not getattr(den.TmuxHolder, "answers_probes", False)


def test_attach_argv_and_env(holder):
    argv = holder.attach_argv("d-123456789012-abcdef12", read_only=True)
    assert argv == [holder.herdr, "attach", "d-123456789012-abcdef12", "--observe"]
    assert "--observe" not in holder.attach_argv("d-123456789012-abcdef12", read_only=False)
    env = holder.attach_env({"HC_SOCKET": "/elsewhere", "TMUX": "x", "HOME": "/h",
                             "XDG_STATE_HOME": "/mine"})
    assert env["HC_SOCKET"] == holder.sock and env["HC_SESSION"] == "den"
    assert "TMUX" not in env and env["HOME"] == "/h"
    assert env["XDG_STATE_HOME"] == holder.core_env()["XDG_STATE_HOME"]


# --- the backend switch -------------------------------------------------------

def test_backend_defaults_to_tmux_and_refuses_junk(isolate, monkeypatch):
    assert den.backend() == "tmux"
    monkeypatch.setenv("DEN_BACKEND", "herdr")
    assert den.backend() == "herdr"
    monkeypatch.setenv("DEN_BACKEND", "zellij")
    with pytest.raises(den.DenError, match="not one of"):
        den.backend()


def test_make_holder_picks_herdr_only_when_asked(isolate, monkeypatch, tmpd, fake_bin):
    monkeypatch.setenv("DEN_BACKEND", "herdr")
    monkeypatch.setenv("DEN_HERDR_BIN", fake_bin)
    h = den.make_holder(os.path.join(tmpd, "den"))
    assert isinstance(h, dh.HerdrHolder) and h.herdr == fake_bin
    monkeypatch.setenv("DEN_HERDR_BIN", os.path.join(tmpd, "absent"))
    with pytest.raises(den.DenError, match="not installed"):
        den.make_holder(os.path.join(tmpd, "den"))
    monkeypatch.setenv("DEN_BACKEND", "tmux")
    try:
        h = den.make_holder(os.path.join(tmpd, "den"))
        assert isinstance(h, den.TmuxHolder)
    except den.DenError as exc:                         # no tmux on this host
        assert "tmux" in str(exc)


def test_den_api_uses_the_backend_switch(isolate, monkeypatch, tmpd, fake_bin):
    import den_api
    monkeypatch.setenv("DEN_BACKEND", "herdr")
    monkeypatch.setenv("DEN_HERDR_BIN", fake_bin)
    assert isinstance(den_api.make_holder(os.path.join(tmpd, "den")), dh.HerdrHolder)


# --- doctor: the operator's own herdr ------------------------------------------

def _rows(home, ddir, env=None):
    return [r for r in dh.user_config_rows(home, ddir, env or {}) if r[0] == "warn"]


def test_doctor_quiet_when_no_herdr_is_configured(tmpd):
    assert dh.user_config_rows(tmpd, os.path.join(tmpd, "run", "den"), {}) == []


def test_doctor_warns_when_anything_points_herdr_at_the_den(tmpd):
    ddir = os.path.join(tmpd, "run", "den")
    os.makedirs(ddir)
    sock = os.path.join(ddir, "herdr", "h.sock")
    assert _rows(tmpd, ddir, {"HC_SOCKET": sock})
    assert _rows(tmpd, ddir, {"HC_SESSION": "den"})
    assert _rows(tmpd, ddir, {"HC_TRANSPORT": "tcp"})
    with open(os.path.join(tmpd, ".zshrc"), "w") as fh:
        fh.write(f"export HC_SOCKET={sock}\n")
    assert any(".zshrc" in r[1] for r in _rows(tmpd, ddir))
    os.unlink(os.path.join(tmpd, ".zshrc"))
    os.makedirs(os.path.join(tmpd, ".config", "herdr-core"))
    with open(os.path.join(tmpd, ".config", "herdr-core", "config.toml"), "w") as fh:
        fh.write(f'socket = "{sock}"\ncloud_url = "https://cloud.herdr.dev"\n')
    msgs = " ".join(r[1] for r in _rows(tmpd, ddir))
    assert "socket" in msgs and "cloud_url" in msgs


def test_doctor_leaves_the_operators_own_herdr_alone_when_it_is_separate(tmpd):
    ddir = os.path.join(tmpd, "run", "den")
    os.makedirs(os.path.join(tmpd, ".config", "herdr-core"))
    with open(os.path.join(tmpd, ".config", "herdr-core", "config.toml"), "w") as fh:
        fh.write("history_mb = 10\nnotes = true\n")
    with open(os.path.join(tmpd, ".zshrc"), "w") as fh:
        fh.write("export HC_SESSION=work\n")
    assert _rows(tmpd, ddir, {"HC_SOCKET": "/run/user/1000/herdr-core/default.sock"}) == []


def test_doctor_warns_on_app_telemetry_and_tui_phone_home(tmpd):
    ddir = os.path.join(tmpd, "run", "den")
    os.makedirs(os.path.join(tmpd, ".config", "herdr-app"))
    with open(os.path.join(tmpd, ".config", "herdr-app", "settings.json"), "w") as fh:
        json.dump({"updates": "off"}, fh)
    assert any("telemetry" in r[1] for r in _rows(tmpd, ddir))
    assert _rows(tmpd, ddir, {"HERDR_TELEMETRY": "0"}) == []
    with open(os.path.join(tmpd, ".config", "herdr-app", "settings.json"), "w") as fh:
        json.dump({"telemetry": False, "updates": "off"}, fh)
    assert _rows(tmpd, ddir) == []
    os.makedirs(os.path.join(tmpd, ".config", "herdr"))
    with open(os.path.join(tmpd, ".config", "herdr", "config.toml"), "w") as fh:
        fh.write("[update]\nversion_check = false\n")
    msgs = [r[1] for r in _rows(tmpd, ddir)]
    assert len(msgs) == 1 and "manifest_check" in msgs[0]
    with open(os.path.join(tmpd, ".config", "herdr", "config.toml"), "w") as fh:
        fh.write("[update]\nversion_check = false\nmanifest_check = false\n")
    assert _rows(tmpd, ddir) == []


def test_doctor_warns_on_an_own_herdr_core_with_network_code(tmpd):
    ddir = os.path.join(tmpd, "run", "den")
    os.makedirs(os.path.join(tmpd, ".local", "bin"))
    with open(os.path.join(tmpd, ".local", "bin", "herdr-core"), "wb") as fh:
        fh.write(b"\0\0iroh-relay\0\0")
    assert any("network" in r[1] for r in _rows(tmpd, ddir))


def test_doctor_rows_for_the_dens_core(holder, tmpd, monkeypatch):
    monkeypatch.setenv("DEN_BACKEND", "herdr")
    rows = dh.doctor_rows(holder.dir, home=tmpd, env={}, holder_factory=lambda d: holder)
    assert ("pass" in {r[0] for r in rows})
    assert any("has not run" in r[1] or "not running" in r[1] for r in rows)
    holder.start()
    rows = dh.doctor_rows(holder.dir, home=tmpd, env={}, holder_factory=lambda d: holder)
    text = " ".join(r[1] for r in rows)
    assert "0700" in text and "answers" in text
    assert not [r for r in rows if r[0] == "warn" and "privacy" not in r[1]], rows


def test_doctor_rows_never_create_the_den_dir(tmpd, fake_bin, isolate, monkeypatch):
    monkeypatch.setenv("DEN_BACKEND", "herdr")
    ddir = os.path.join(tmpd, "fresh", "den")
    h = dh.HerdrHolder(ddir, herdr=fake_bin, pins={dh.sha256_file(fake_bin): "0.1.23"})
    dh.doctor_rows(ddir, home=tmpd, env={}, holder_factory=lambda d: h)
    assert not os.path.exists(ddir)


def test_doctor_flags_a_checkout_under_macos_privacy_folders(tmpd):
    home = os.path.join(tmpd, "home")
    os.makedirs(os.path.join(home, "Documents", "x"))
    if sys.platform == "darwin":
        assert dh.tcc_protected(os.path.join(home, "Documents", "x"), home=home)
        assert not dh.tcc_protected(os.path.join(home, "openbeast"), home=home)
    else:
        assert not dh.tcc_protected(os.path.join(home, "Documents", "x"), home=home)


# --- install from the ark -------------------------------------------------------

def _tarball(path, members):
    with tarfile.open(path, "w:gz") as tf:
        for name, data, kind in members:
            ti = tarfile.TarInfo(name)
            if kind == "link":
                ti.type = tarfile.SYMTYPE
                ti.linkname = "/etc/passwd"
                tf.addfile(ti)
            else:
                ti.size = len(data)
                ti.mode = 0o755
                tf.addfile(ti, io.BytesIO(data))


def _pins_for(tarball, binary):
    return {"9.9.9": {"commit": "0" * 40, "generation": 1, "targets": {"linux-x86_64": {
        "tarball": os.path.basename(tarball), "sha256": dh.sha256_file(tarball),
        "size": os.path.getsize(tarball),
        "binary_sha256": __import__("hashlib").sha256(binary).hexdigest()}}}}


def test_install_dry_run_then_run_from_a_drive(tmpd):
    binary = b"\x7fELF herdr-core 9.9.9"
    drive = os.path.join(tmpd, "drive")
    tdir = os.path.join(drive, "files", "herdr-core", "9.9.9", "linux-x86_64")
    os.makedirs(tdir)
    tb = os.path.join(tdir, "herdr-core-linux-x86_64.tar.gz")
    _tarball(tb, [("herdr-core", binary, "file"), ("LICENSE", b"Apache", "file"),
                  ("Herdr Core.app/Contents/MacOS/herdr-core", b"app", "file")])
    pins = _pins_for(tb, binary)
    dest = os.path.join(tmpd, "opt", "herdr-core-9.9.9")
    out = []
    dh.install(drive, run=False, prefix=dest, version="9.9.9", plat="linux-x86_64",
               pins=pins, out=out.append)
    assert not os.path.exists(dest) and any("dry run" in o for o in out)
    dh.install(drive, run=True, prefix=dest, version="9.9.9", plat="linux-x86_64",
               pins=pins, out=out.append)
    assert sorted(os.listdir(dest)) == ["LICENSE", "herdr-core"]    # never the .app
    assert stat.S_IMODE(os.stat(os.path.join(dest, "herdr-core")).st_mode) == 0o755
    with open(os.path.join(dest, "herdr-core"), "rb") as fh:
        assert fh.read() == binary


def test_install_refuses_a_wrong_tarball_a_wrong_binary_and_links(tmpd):
    binary = b"\x7fELF herdr-core 9.9.9"
    tb = os.path.join(tmpd, "herdr-core-linux-x86_64.tar.gz")
    _tarball(tb, [("herdr-core", binary, "file")])
    pins = _pins_for(tb, binary)
    dest = os.path.join(tmpd, "opt")
    bad = json.loads(json.dumps(pins))
    bad["9.9.9"]["targets"]["linux-x86_64"]["sha256"] = "0" * 64
    with pytest.raises(den.DenError, match="not the pinned"):
        dh.install(tb, run=True, prefix=dest, version="9.9.9", plat="linux-x86_64",
                   pins=bad, out=lambda *_: None)
    bad = json.loads(json.dumps(pins))
    bad["9.9.9"]["targets"]["linux-x86_64"]["binary_sha256"] = "0" * 64
    with pytest.raises(den.DenError, match="unpacked binary"):
        dh.install(tb, run=True, prefix=dest, version="9.9.9", plat="linux-x86_64",
                   pins=bad, out=lambda *_: None)
    assert not os.path.exists(dest)
    _tarball(tb, [("herdr-core", b"", "link")])
    pins = _pins_for(tb, binary)
    with pytest.raises(den.DenError, match="not a regular file"):
        dh.install(tb, run=True, prefix=dest, version="9.9.9", plat="linux-x86_64",
                   pins=pins, out=lambda *_: None)
    with pytest.raises(den.DenError, match="no --from"):
        dh.install(None, version="9.9.9", plat="linux-x86_64", pins=pins, out=lambda *_: None)
    with pytest.raises(den.DenError, match="not pinned"):
        dh.install(tb, version="0.0.1", plat="linux-x86_64", pins=pins, out=lambda *_: None)


def test_install_never_touches_the_network(tmpd, monkeypatch):
    def no_net(*a, **k):
        raise AssertionError("install opened a socket")
    monkeypatch.setattr(socket, "socket", no_net)
    monkeypatch.setattr(socket, "create_connection", no_net)
    binary = b"\x7fELF x"
    tb = os.path.join(tmpd, "herdr-core-linux-x86_64.tar.gz")
    _tarball(tb, [("herdr-core", binary, "file")])
    d = dh.install(tb, run=True, prefix=os.path.join(tmpd, "o"), version="9.9.9",
                   plat="linux-x86_64", pins=_pins_for(tb, binary), out=lambda *_: None)
    # and the install did happen, offline: the binary is at dest/herdr-core
    with open(os.path.join(d, "herdr-core"), "rb") as fh:
        assert fh.read() == binary
    assert os.access(os.path.join(d, "herdr-core"), os.X_OK)


# Review 2026-12-15: M4's boot gate and server unit apply to herdr-core too.
def test_boot_gate_refuses_a_new_core(holder, monkeypatch):
    import den_spark

    def refuse():
        raise den.DenError("the box booted 10 s ago (DEN_BOOT_GATE)")
    monkeypatch.setattr(den_spark, "server_start_prefix", refuse)
    with pytest.raises(den.DenError, match="DEN_BOOT_GATE"):
        holder.start()
    assert holder.epoch() is None                 # nothing started


def test_server_unit_prefix_wraps_the_core_start(holder, monkeypatch, tmpd):
    import den_spark
    log = os.path.join(tmpd, "prefix.log")
    wrapper = os.path.join(tmpd, "wrap.sh")
    with open(wrapper, "w") as fh:
        fh.write('#!/bin/sh\necho "$@" >> %s\nexec "$@"\n' % log)
    os.chmod(wrapper, 0o755)
    monkeypatch.setattr(den_spark, "server_start_prefix", lambda: [wrapper])
    assert holder.start()
    with open(log) as fh:
        assert "server start" in fh.read()


# Review 2026-12-15: shred only a tree that is ours, never through a symlink.
def test_shred_tree_refuses_a_tree_that_is_not_ours(tmpd):
    victim = os.path.join(tmpd, "victim")
    os.makedirs(victim)
    keep = os.path.join(victim, "precious")
    with open(keep, "wb") as fh:
        fh.write(b"keep me")
    # a planted root that is open to others (what /dev/shm would hold)
    planted = os.path.join(tmpd, "planted")
    os.makedirs(planted)
    os.chmod(planted, 0o777)
    with open(os.path.join(planted, "f"), "wb") as fh:
        fh.write(b"x")
    assert dh._shred_tree(planted) == 0 and os.path.exists(os.path.join(planted, "f"))
    # a root that is a symlink to our files
    link_root = os.path.join(tmpd, "linkroot")
    os.symlink(victim, link_root)
    assert dh._shred_tree(link_root) == 0
    # a subdirectory swapped for a symlink to our files
    root = os.path.join(tmpd, "st2")
    os.makedirs(root, mode=0o700)
    os.chmod(root, 0o700)
    os.symlink(victim, os.path.join(root, "screens"))
    dh._shred_tree(root)
    with open(keep, "rb") as fh:
        assert fh.read() == b"keep me"
    assert not os.path.exists(root)


# --- review 2026-12-15 --------------------------------------------------------

def test_running_core_is_checked_by_its_executable_not_its_hello(tmpd):
    """check_running_core hashes the PEER process's executable (from the
    kernel's socket credentials), not the version string the hello claims."""
    a, b = socket.socketpair(socket.AF_UNIX)
    try:
        assert dh.peer_cred(a) == (os.getpid(), os.geteuid())
        assert dh.check_running_core(a, CORE_PINS) == dh.HERDR_VERSION
        with pytest.raises(den.DenError, match="not an audited herdr-core"):
            dh.check_running_core(a, {"0" * 64: dh.HERDR_VERSION})
    finally:
        a.close()
        b.close()


def test_a_core_whose_binary_is_not_pinned_is_refused(tmpd, fake_bin, isolate):
    """A core that says the pinned version in its hello, but runs another
    binary, is refused when the den connects."""
    h = dh.HerdrHolder(os.path.join(tmpd, "den"), herdr=fake_bin,
                       pins={dh.sha256_file(fake_bin): dh.HERDR_VERSION},
                       core_pins={"0" * 64: dh.HERDR_VERSION})
    try:
        with pytest.raises(den.DenError, match="not an audited herdr-core"):
            h.start()
        assert h._conn is None
    finally:
        _kill_fake(h)


def test_send_uses_the_connection_its_channel_belongs_to(holder):
    """_writer returns (connection, writer) together: a reconnect in another
    thread between the two reads must never put input on a channel number
    the NEW connection gave to another terminal."""
    sent = []

    class Conn:
        dead = False

        def __init__(self, name):
            self.name = name

        def frame(self, ch, kind, payload=b""):
            sent.append((self.name, ch, kind, payload))

    old, new = Conn("old"), Conn("new")
    holder._writer = lambda tid: (old, [5, 80, 24])
    holder._wconn = new
    try:
        holder.send("d-123456789012-abcdef12", b"x")
        with contextlib.suppress(den.DenError):
            holder.resize("d-123456789012-abcdef12", 90, 30)
    finally:
        del holder._writer
        holder._wconn = None
    assert sent and all(name == "old" for name, *_ in sent), sent


def test_events_end_when_the_core_connection_is_replaced(holder, tmpd):
    tid = den.Registry.new_tid(holder.start(), [])
    holder.spawn(tid, ["/bin/sh", "-c", "while :; do echo tick; sleep 0.1; done"], tmpd)
    gen = holder.events(timeout=None)
    first = next(gen)
    assert first[0] == tid
    old = holder._conn
    with holder._lock:
        holder._drop_conn()
    assert holder._connect() is not old               # a "restarted" core
    t0 = time.monotonic()
    # Drained on a daemon thread with a deadline: the regression this test
    # catches is a generator that never ends, which a bare list(gen) turns
    # into a hang of the whole run instead of one failure (review U082-2).
    rest, done = [], threading.Event()

    def drain():
        rest.extend(gen)                              # ends; never credits the old one
        done.set()
    threading.Thread(target=drain, daemon=True).start()
    assert done.wait(10), "events() did not end after the core connection was replaced"
    assert time.monotonic() - t0 < 3
    assert all(item[0] == tid for item in rest)


# --- review 2026-12-25 (S4-11) ---------------------------------------------------

def test_doctor_expands_home_in_rc_files(tmpd):
    # U005-12: the usual way to write it keeps a literal $HOME / ${HOME} / ~
    ddir = os.path.join(tmpd, "run", "den")
    os.makedirs(ddir)
    for val in ('"$HOME/run/den/herdr/h.sock"', "${HOME}/run/den/herdr/h.sock",
                "~/run/den/herdr/h.sock", "'$HOME/run/den/herdr/h.sock'"):
        with open(os.path.join(tmpd, ".bashrc"), "w") as fh:
            fh.write(f"export HC_SOCKET={val}\n")
        assert any(".bashrc" in r[1] for r in _rows(tmpd, ddir)), val
    with open(os.path.join(tmpd, ".bashrc"), "w") as fh:
        fh.write('export HC_SOCKET="$HOME/elsewhere/h.sock"\n')
    assert _rows(tmpd, ddir) == []


def test_shred_counts_down_by_the_bytes_written(tmpd, monkeypatch):
    # U005-13: a short write must not leave the tail un-zeroed
    root = os.path.join(tmpd, "st")
    os.makedirs(root)
    os.chmod(root, 0o700)
    p = os.path.join(root, "screen")
    with open(p, "wb") as fh:
        fh.write(b"secret" * 1000)
    keep = os.path.join(tmpd, "keep")                     # same inode, outside the tree
    os.link(p, keep)
    real = os.write

    def short(fd, data):
        return real(fd, data[:max(1, len(data) // 7)])
    monkeypatch.setattr(dh.os, "write", short)
    try:
        assert dh._shred_tree(root) == 1
    finally:
        monkeypatch.setattr(dh.os, "write", real)
    with open(keep, "rb") as fh:
        assert fh.read() == b"\0" * 6000
    # a write that makes no progress is not counted as shredded
    os.makedirs(root)
    os.chmod(root, 0o700)
    with open(p, "wb") as fh:
        fh.write(b"secret")
    monkeypatch.setattr(dh.os, "write", lambda fd, data: 0)
    try:
        assert dh._shred_tree(root) == 0
    finally:
        monkeypatch.setattr(dh.os, "write", real)


def test_kill_drops_the_terminals_seq(holder, tmpd):
    # U005-14: one counter per terminal ever seen would grow forever
    tid = den.Registry.new_tid(holder.start(), [])
    holder.spawn(tid, ["/bin/sh", "-c", "cat"], tmpd)
    holder._seq[tid] = 42
    assert holder.kill(tid) is True
    assert tid not in holder._seq
