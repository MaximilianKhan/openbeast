#!/usr/bin/env python3
"""beast-den holder conformance suite, against a REAL holder (tmux).

Any backend that implements agents/den.py's `Holder` must pass this file.
tmux is the default backend. The optional herdr-core holder
(agents/den_herdr.py) runs the same tests twice: against a FAKE core
(tests/fixtures/herdr/fake_herdr_core.py, always) and against the real
pinned herdr-core when one is installed (`herdr-live`; skipped with the
reason otherwise). Without tmux >= 3.2 the whole module is skipped LOUDLY
(a warning and a skip reason that say so).

Each test gets its own den dir under /tmp (short, so the unix socket path
fits) and its own tmux server, killed at teardown. Nothing touches the
user's tmux server, the real .run/, or the session ledger.

M1 acceptance items from the plan (docs/BEAST_DEN.md §18, Milestones) covered here, on a Mac:
  T1  a terminal outlives the process that started it, and that process's
      whole process group being killed (what stop.sh / a beast-chat restart
      does to its own children)
  T2  `attach -r` from a second client never resizes the window (and a
      writer attach does, so the check is not vacuous)
  T3  raw `%output` of a terminal window linked into the hub reaches the
      hub's single control client, OSC 7501 bytes intact
  T4  OSC 7501 blocked/done and BEL from a fixture program become den states
  T5  the probe reply is exactly PROBE_REPLY, and nothing answers without a
      den watcher
  T6  TMUX is absent from a terminal's environment; the marker is present
  T7  the holder contract itself (spawn/snapshot/send/resize/events, epoch,
      terminals, kill, close)
T8 (a tmux build from the ark with the network off) is not runnable here.
"""

import fcntl
import json
import os
import pty
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import textwrap
import threading
import time
import warnings

import pytest

AGENTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agents")
sys.path.insert(0, AGENTS)

import den  # noqa: E402
import den_herdr  # noqa: E402
import den_status  # noqa: E402

try:
    TMUX = den.find_tmux()
except den.DenError as exc:
    msg = f"SKIPPED LOUDLY: beast-den holder conformance needs tmux >= 3.2 ({exc})"
    warnings.warn(msg)
    pytest.skip(msg, allow_module_level=True)

PY = sys.executable


def wait_for(cond, timeout=8.0, step=0.05):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(step)
    return cond()


def make_tmux(ddir):
    return den.TmuxHolder(ddir, tmux=TMUX)


FAKE_HERDR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "fixtures", "herdr", "fake_herdr_core.py")
_FAKE_BIN = []


def fake_herdr_bin():
    """An executable `herdr-core` that runs the fake (0755, ours), and the
    pin map that admits exactly it."""
    if not _FAKE_BIN:
        d = tempfile.mkdtemp(prefix="obfh-", dir="/tmp")
        path = os.path.join(d, "herdr-core")
        with open(path, "w") as fh:
            fh.write(f"#!/bin/sh\nexec {PY} {FAKE_HERDR} \"$@\"\n")
        os.chmod(path, 0o755)
        _FAKE_BIN.append(path)
    path = _FAKE_BIN[0]
    return path, {den_herdr.sha256_file(path): den_herdr.HERDR_VERSION}


def fake_core_pins():
    """The pins the RUNNING fake core passes (den_herdr.check_running_core):
    it is this interpreter running the fake script, so its executable is
    this process's."""
    exe = den_herdr.process_exe(os.getpid())
    return {den_herdr.sha256_file(exe): den_herdr.HERDR_VERSION} if exe else {}


def make_fake_herdr(ddir):
    path, pins = fake_herdr_bin()
    return den_herdr.HerdrHolder(ddir, herdr=path, pins=pins, core_pins=fake_core_pins())


def _live_herdr_reason():
    try:
        path = den_herdr.find_herdr()
        den_herdr.verify_binary(path)
    except den.DenError as exc:
        return f"herdr-core {den_herdr.HERDR_VERSION} is not installed and pinned here ({exc})"
    if not os.environ.get("OPENBEAST_TEST_HERDR_LIVE"):
        return ("a pinned herdr-core is installed, but the live run starts a real core "
                "(launchd/systemd --user): set OPENBEAST_TEST_HERDR_LIVE=1 to run it")
    return ""


def make_live_herdr(ddir):
    reason = _live_herdr_reason()
    if reason:
        pytest.skip(reason)
    den_exec = None
    if den_herdr.tcc_protected(den.REPO_DIR):
        # macOS: the real core is a launchd job outside the terminal's
        # privacy grant, so it cannot read a checkout under ~/Documents
        # (docs/HERDR_BACKEND.md, macOS). Run a copy of den-exec from /tmp.
        d = tempfile.mkdtemp(prefix="obde-", dir="/tmp")
        den_exec = os.path.join(d, "den-exec")
        shutil.copy2(den.DEN_EXEC, den_exec)
        os.chmod(den_exec, 0o755)
    return den_herdr.HerdrHolder(ddir, den_exec=den_exec)


BACKENDS = [("tmux", make_tmux), ("herdr-fake", make_fake_herdr),
            ("herdr-live", make_live_herdr)]


@pytest.fixture
def ddir():
    d = tempfile.mkdtemp(prefix="obden-", dir="/tmp")
    yield os.path.join(d, "den")
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture(params=BACKENDS, ids=[b[0] for b in BACKENDS])
def holder(request, ddir):
    h = request.param[1](ddir)
    yield h
    h.close()
    h.stop_server()


@pytest.fixture
def progs(ddir):
    """Fixture programs, written next to the den dir."""
    root = os.path.join(os.path.dirname(ddir), "progs")
    os.makedirs(root)

    def write(name, body):
        path = os.path.join(root, name)
        with open(path, "w") as fh:
            fh.write(textwrap.dedent(body))
        return path
    write.root = root
    return write


def tid_for(h):
    return den.Registry.new_tid(h.start(), [])


ENV_DUMP = """
    import json, os, sys, time
    out = sys.argv[1]
    with open(out + ".tmp", "w") as fh:
        json.dump({"cwd": os.getcwd(), "argv": sys.argv[2:], "env": dict(os.environ)}, fh)
    os.rename(out + ".tmp", out)
    time.sleep(60)
"""

RAW_READER = """
    import os, sys, tty, binascii, select, time
    out, n = sys.argv[1], int(sys.argv[2])
    tty.setraw(0)
    sys.stdout.write("ready\\r\\n"); sys.stdout.flush()
    got = b""
    end = time.time() + 15
    while len(got) < n and time.time() < end:
        r, _, _ = select.select([0], [], [], 0.5)
        if r:
            got += os.read(0, n - len(got))
    with open(out + ".tmp", "w") as fh:
        fh.write(binascii.hexlify(got).decode())
    os.rename(out + ".tmp", out)
    time.sleep(60)
"""

GO_THEN_WRITE = """
    import os, sys, time
    go, payload = sys.argv[1], bytes.fromhex(sys.argv[2])
    while not os.path.exists(go):
        time.sleep(0.05)
    os.write(1, payload)
    time.sleep(60)
"""


def _load(path):
    with open(path) as fh:
        return json.load(fh)


# --- T7: the contract --------------------------------------------------------

def test_spawn_runs_argv_in_cwd_without_a_shell(holder, progs, tmp_path):
    prog = progs("env_dump.py", ENV_DUMP)
    out = os.path.join(progs.root, "env.json")
    tid = tid_for(holder)
    tricky = ["$(touch pwned)", "a;b", "*", "two words"]
    holder.spawn(tid, [PY, prog, out] + tricky, str(tmp_path), None, (100, 30))
    assert wait_for(lambda: os.path.exists(out))
    got = _load(out)
    assert got["argv"] == tricky
    assert os.path.realpath(got["cwd"]) == os.path.realpath(tmp_path)
    assert not os.path.exists(tmp_path / "pwned")


def test_child_env_scrubbed_t6(holder, progs, tmp_path, monkeypatch):
    # Pollute the environment the server is started from: none of it may
    # reach a terminal.
    monkeypatch.setenv("TMUX", "/tmp/somebody-else,1,0")
    monkeypatch.setenv("TMUX_PANE", "%9")
    monkeypatch.setenv("OPENBEAST_CHAT_KEY", "secret")
    monkeypatch.setenv("BEAST_GATE_TOKEN", "secret")
    monkeypatch.setenv("PATH", os.path.join(den.REPO_DIR, "scripts", "den") + ":" + os.environ["PATH"])
    prog = progs("env_dump.py", ENV_DUMP)
    out = os.path.join(progs.root, "env.json")
    tid = tid_for(holder)
    holder.spawn(tid, [PY, prog, out], str(tmp_path))
    assert wait_for(lambda: os.path.exists(out))
    env = _load(out)["env"]
    assert "TMUX" not in env and "TMUX_PANE" not in env
    assert env.get("OPENBEAST_DEN_TERMINAL") == tid
    assert not [k for k in env if k.startswith("OPENBEAST_") and k != "OPENBEAST_DEN_TERMINAL"]
    assert "BEAST_GATE_TOKEN" not in env
    # herdr-core sets HC_TERMINAL_ID / HC_TERMINAL_SOCKET / HC_SCOPE: a
    # program must not learn the den core's socket from them.
    assert not [k for k in env if k.startswith(("HC_", "HERDR_"))]
    assert "scripts/den" not in env.get("PATH", "")


def test_snapshot_and_send_exact_bytes(holder, progs, tmp_path):
    prog = progs("raw.py", RAW_READER)
    out = os.path.join(progs.root, "raw.hex")
    payload = "é✓".encode() + b"\x1b[A\x03\x04\r\n\x7fA" + bytes(range(0x20, 0x7f))
    tid = tid_for(holder)
    holder.spawn(tid, [PY, prog, out, str(len(payload))], str(tmp_path))
    assert wait_for(lambda: b"ready" in holder.snapshot(tid))
    holder.send(tid, payload)
    assert wait_for(lambda: os.path.exists(out))
    with open(out) as fh:
        assert bytes.fromhex(fh.read()) == payload
    assert b"ready" in holder.snapshot(tid, joined=True)


def test_resize_and_size(holder, tmp_path):
    tid = tid_for(holder)
    holder.spawn(tid, ["/bin/sleep", "60"], str(tmp_path), None, (100, 30))
    info = wait_for(lambda: holder.terminals().get(tid))
    assert (info.cols, info.rows) == (100, 30)
    holder.resize(tid, 90, 25)
    info = holder.terminals()[tid]
    assert (info.cols, info.rows) == (90, 25)
    with pytest.raises(den.DenError):
        holder.resize(tid, 5, 2)


def test_events_raw_bytes_via_hub_t3(holder, progs, tmp_path):
    prog = progs("go.py", GO_THEN_WRITE)
    # No LF: the pty's own ONLCR turns it into CR LF, which is correct raw
    # output but not the bytes written.
    payload = (b"hello \x1b]7501;state=working:progress=5\x1b\\ mid \x07"
               b"\x1b]9;note\x07 \\ backslash \x01\x7f " + "ü".encode() + b"\r")
    tids, gos = [], []
    for i in range(2):                    # two terminals, ONE control client
        tid = tid_for(holder)
        go = os.path.join(progs.root, f"go{i}")
        holder.spawn(tid, [PY, prog, go, payload.hex()], str(tmp_path))
        tids.append(tid)
        gos.append(go)
    got = {t: [] for t in tids}
    done = threading.Event()

    def collect():
        while not done.is_set():          # events() returns when idle
            for tid, seq, data in holder.events(timeout=0.2):
                if tid in got and data is not None:
                    got[tid].append((seq, data))

    th = threading.Thread(target=collect)
    th.start()
    time.sleep(0.5)                       # the control client is attached
    for g in gos:
        open(g, "w").close()

    def complete():
        return all(payload in b"".join(d for _, d in got[t]) for t in tids)
    try:
        assert wait_for(complete, timeout=10)
    finally:
        done.set()
        th.join(timeout=10)
    for t in tids:
        pos = 0
        for seq, data in got[t]:
            assert seq == pos             # offsets are contiguous
            pos += len(data)


def test_exit_status_kept_on_exit(holder, tmp_path):
    tid = tid_for(holder)
    holder.spawn(tid, ["/bin/sh", "-c", "echo bye; exit 7"], str(tmp_path))
    info = wait_for(lambda: (holder.terminals().get(tid) or None) and
                    holder.terminals()[tid].dead and holder.terminals()[tid])
    assert info.dead and info.exit_status == 7
    assert b"bye" in holder.snapshot(tid)          # still readable


def test_kill_removes_terminal_and_hub_link(holder, tmp_path):
    a, b = tid_for(holder), tid_for(holder)
    holder.spawn(a, ["/bin/sleep", "60"], str(tmp_path))
    holder.spawn(b, ["/bin/sleep", "60"], str(tmp_path))
    assert set(holder.terminals()) == {a, b}
    assert holder.kill(a) is True
    assert set(holder.terminals()) == {b}
    assert holder.kill(a) is False
    if isinstance(holder, den.TmuxHolder):
        wins = holder._run("list-windows", "-t", "=hub").stdout.decode().splitlines()
        assert len(wins) == 2             # the hub's own window plus b


def test_epoch_lifecycle(holder, tmp_path):
    assert holder.epoch() is None
    e1 = holder.start()
    assert e1 and holder.epoch() == e1 and holder.start() == e1
    if hasattr(holder, "stop_server"):
        holder.stop_server()
        assert holder.epoch() is None
        time.sleep(1.1)                   # start_time has one-second resolution
        assert holder.start() != e1


def test_close_never_ends_terminals(holder, tmp_path):
    tid = tid_for(holder)
    holder.spawn(tid, ["/bin/sleep", "60"], str(tmp_path))
    list(holder.events(timeout=0.2))      # attach the viewer side
    holder.close()
    assert tid in holder.terminals() and not holder.terminals()[tid].dead


def test_a_failed_link_leaves_no_orphan_session(holder, tmp_path, monkeypatch):
    """spawn creates the session, then links it into the hub. If the link
    fails, the session is ended: nothing may run outside the registry."""
    if not isinstance(holder, den.TmuxHolder):
        pytest.skip("tmux-specific (herdr: test_den_herdr.py's failed-run test)")
    tid = tid_for(holder)
    real_run = holder._run

    def failing(*args, **kw):
        if args and args[0] == "link-window":
            raise den.DenError("link-window failed (test)")
        return real_run(*args, **kw)

    monkeypatch.setattr(holder, "_run", failing)
    with pytest.raises(den.DenError):
        holder.spawn(tid, ["/bin/sleep", "120"], str(tmp_path))
    monkeypatch.setattr(holder, "_run", real_run)
    assert tid not in holder.terminals()
    cp = real_run("has-session", "-t", f"={tid}", check=False)
    assert cp.returncode != 0, "the session outlived its failed spawn"


def test_bad_ids_refused(holder, tmp_path):
    for bad in ("hub", "=hub", "d-1-2", "x;kill-server"):
        with pytest.raises(den.DenError):
            holder.spawn(bad, ["/bin/sleep", "1"], str(tmp_path))
        with pytest.raises(den.DenError):
            holder.send(bad, b"x")


# --- T1: outlives its starter ------------------------------------------------

def test_terminal_outlives_starter_process_group_t1(holder, ddir, tmp_path):
    # No server yet: the STARTER starts it, the way beast-chat or den.sh does
    # on a first spawn. Killing the starter's whole process group (a stack
    # stop) must leave that server, not a restarted one, holding the pane.
    assert holder.epoch() is None
    if isinstance(holder, den.TmuxHolder):
        make = f"den.TmuxHolder({ddir!r}, tmux={TMUX!r})"
    else:
        make = (f"den_herdr.HerdrHolder({ddir!r}, herdr={holder.herdr!r}, pins={holder.pins!r}, "
                f"core_pins={holder.core_pins!r})")
    code = textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {AGENTS!r})
        import den, den_herdr
        h = {make}
        tid = den.Registry.new_tid(h.start(), [])
        h.spawn(tid, ["/bin/sleep", "120"], {str(tmp_path)!r})
        print(tid, h.epoch(), flush=True)
        time.sleep(120)
    """)
    starter = subprocess.Popen([PY, "-c", code], stdout=subprocess.PIPE, text=True,
                               start_new_session=True)
    try:
        tid, epoch = starter.stdout.readline().split()
        assert den.TID_RE.match(tid) and epoch
        pid = holder.terminals()[tid].pid
        os.killpg(starter.pid, signal.SIGKILL)      # what a stack stop does
        starter.wait(timeout=5)
    finally:
        # A failure above must not leave the 120 s starter behind (the
        # holder fixture stops the server, not this process group).
        try:
            os.killpg(starter.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):    # already gone
            pass
        starter.wait(timeout=5)
        starter.stdout.close()
    time.sleep(0.3)
    assert holder.epoch() == epoch, "the holder's server died with its starter"
    info = holder.terminals().get(tid)
    assert info is not None and not info.dead and info.pid == pid
    os.kill(pid, 0)                                 # the program is alive


# --- T2: read-only attach never resizes ---------------------------------------

def _attach_in_pty(argv, cols, rows):
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env["TERM"] = "xterm-256color"
    proc = subprocess.Popen(argv, stdin=slave, stdout=slave, stderr=slave, env=env,
                            start_new_session=True)
    os.close(slave)
    drained = threading.Thread(target=lambda: _drain(master), daemon=True)
    drained.start()
    return proc, master


def _drain(fd):
    try:
        while os.read(fd, 65536):
            pass
    except OSError:
        pass


def _stop(proc, master):
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    os.close(master)


def test_read_only_attach_never_resizes_t2(ddir, progs, tmp_path, monkeypatch):
    run = os.path.dirname(ddir)
    monkeypatch.setenv("OPENBEAST_RUN_DIR", run)
    monkeypatch.setenv("DEN_WORK_ROOTS", str(tmp_path))
    with open(os.path.join(run, "den-recipes.json"), "w") as fh:
        json.dump({"cli": {"reader": {"argv": [PY, progs("raw.py", RAW_READER),
                                               os.path.join(progs.root, "ro.hex"), "1"]}}}, fh)
    os.chmod(os.path.join(run, "den-recipes.json"), 0o600)
    h = make_tmux(ddir)
    d = den.Den(holder=h, ddir=ddir)
    try:
        t = d.new("cli", "reader", cwd=str(tmp_path), size=(120, 40))
        tid = t["tid"]
        assert wait_for(lambda: b"ready" in h.snapshot(tid))
        ro, m1 = _attach_in_pty(d.attach_argv(tid, read_only=True), 60, 15)
        try:
            assert wait_for(lambda: h._run("display-message", "-p", "-t", f"={tid}:",
                                           "#{session_attached}").stdout.strip() == b"1")
            os.write(m1, b"x")            # a read-only client's keys go nowhere
            time.sleep(1.0)
            info = h.terminals()[tid]
            assert (info.cols, info.rows) == (120, 40)
            assert not os.path.exists(os.path.join(progs.root, "ro.hex"))
        finally:
            _stop(ro, m1)
        # Control: a WRITER attach of the same small size does resize, so the
        # check above is not vacuous.
        rw, m2 = _attach_in_pty(d.attach_argv(tid, read_only=False), 60, 15)
        try:
            assert wait_for(lambda: h.terminals()[tid].cols == 60, timeout=5)
        finally:
            _stop(rw, m2)
    finally:
        h.close()
        h.stop_server()


# --- T4 / T5: status through the whole path ------------------------------------

EMITTER = """
    import os, sys, time, base64
    go = sys.argv[1]
    while not os.path.exists(go):
        time.sleep(0.05)
    def w(b):
        os.write(1, b); time.sleep(0.4)
    w(b"\\x1b]7501;state=working:app=fixture\\x1b\\\\")
    w(b"\\x1b]7501;state=blocked:kind=question:msg=" + base64.b64encode(b"Proceed?") + b"\\x07")
    w(b"\\x07")
    w(b"\\x1b]7501;state=done\\x1b\\\\")
    time.sleep(60)
"""

PROBER = """
    import os, sys, tty, select, time
    go, out = sys.argv[1], sys.argv[2]
    tty.setraw(0)
    while not os.path.exists(go):
        time.sleep(0.05)
    os.write(1, b"\\x1b]7501;?\\x1b\\\\")
    got, end, last = b"", time.time() + 3, None
    while time.time() < end and (last is None or time.time() - last < 0.7):
        r, _, _ = select.select([0], [], [], 0.1)
        if r:
            got += os.read(0, 4096); last = time.time()
    with open(out + ".tmp", "wb") as fh:
        fh.write(got)
    os.rename(out + ".tmp", out)
    time.sleep(60)
"""


@pytest.fixture(params=BACKENDS, ids=[b[0] for b in BACKENDS])
def live_den(request, ddir, progs, tmp_path, monkeypatch):
    run = os.path.dirname(ddir)
    monkeypatch.setenv("OPENBEAST_RUN_DIR", run)
    monkeypatch.setenv("DEN_WORK_ROOTS", str(tmp_path))
    h = request.param[1](ddir)
    d = den.Den(holder=h, ddir=ddir)

    def recipes(**entries):
        path = os.path.join(run, "den-recipes.json")
        with open(path, "w") as fh:
            json.dump({"cli": entries}, fh)
        os.chmod(path, 0o600)
    d.recipes = recipes
    yield d
    h.close()
    h.stop_server()


#: herdr-core 0.1.23's own answer to `OSC 7501 ; ?` (observed live).
HERDR_PROBE_ANSWER = (b"\x1b]7501;?:states=idle,working,done,blocked,error"
                      b":kinds=permission,question,auth\x1b\\")


def _expected_probe_reply(holder):
    if getattr(holder, "answers_probes", False):
        return HERDR_PROBE_ANSWER
    return den_status.PROBE_REPLY


def _watch_in_thread(d, seconds):
    evs = []
    th = threading.Thread(target=lambda: evs.extend(d.watch(duration=seconds, poll=0.3)))
    th.start()
    return th, evs


def test_status_from_fixture_program_t4(live_den, progs, tmp_path):
    d = live_den
    go = os.path.join(progs.root, "go")
    d.recipes(emitter={"argv": [PY, progs("emit.py", EMITTER), go]})
    tid = d.new("cli", "emitter", cwd=str(tmp_path))["tid"]
    th, evs = _watch_in_thread(d, 6)
    assert wait_for(lambda: any(e["tid"] == tid for e in evs))
    time.sleep(0.5)
    open(go, "w").close()
    th.join(timeout=15)
    states = [e["state"] for e in evs if e["tid"] == tid and e["event"] == "state"]
    assert states == ["idle", "working", "blocked", "done"], evs
    blocked = [e for e in evs if e.get("state") == "blocked"][0]
    assert blocked["kind"] == "question"
    assert {"tid": tid, "event": "attention", "source": "bel"} in evs
    assert not any("Proceed" in json.dumps(e) for e in evs)    # text stays inside


def test_probe_reply_exact_t5(live_den, progs, tmp_path):
    d = live_den
    go, out = os.path.join(progs.root, "go"), os.path.join(progs.root, "probe.bin")
    d.recipes(prober={"argv": [PY, progs("probe.py", PROBER), go, out]})
    tid = d.new("cli", "prober", cwd=str(tmp_path))["tid"]
    th, evs = _watch_in_thread(d, 5)
    assert wait_for(lambda: any(e["tid"] == tid for e in evs))
    time.sleep(0.5)
    open(go, "w").close()
    assert wait_for(lambda: os.path.exists(out), timeout=8)
    th.join(timeout=10)
    with open(out, "rb") as fh:
        # Exactly one reply: the den's own, or (herdr) the core's and never
        # a second one from the den on top.
        assert fh.read() == _expected_probe_reply(d.holder)


def test_no_probe_reply_without_a_watcher(live_den, progs, tmp_path):
    d = live_den
    go, out = os.path.join(progs.root, "go"), os.path.join(progs.root, "probe.bin")
    d.recipes(prober={"argv": [PY, progs("probe.py", PROBER), go, out]})
    d.new("cli", "prober", cwd=str(tmp_path))
    open(go, "w").close()
    assert wait_for(lambda: os.path.exists(out), timeout=8)
    with open(out, "rb") as fh:
        # tmux: nobody reads status, so nobody answers. herdr-core answers
        # every probe itself (docs/HERDR_BACKEND.md, Status).
        want = HERDR_PROBE_ANSWER if getattr(d.holder, "answers_probes", False) else b""
        assert fh.read() == want


def test_exited_terminal_stays_readable_until_killed(live_den, tmp_path):
    d = live_den
    d.recipes(oneshot={"argv": ["/bin/sh", "-c", "echo finished-output; exit 3"]})
    tid = d.new("cli", "oneshot", cwd=str(tmp_path))["tid"]
    h = d.holder
    assert wait_for(lambda: h.terminals().get(tid) and h.terminals()[tid].dead)
    d.reconcile()
    t = d.registry.get(tid)
    assert t["state"] == "exited" and t["exit_status"] == 3
    argv = d.attach_argv(tid, read_only=False)       # forced read-only
    assert ("-r" if isinstance(h, den.TmuxHolder) else "--observe") in argv
    assert b"finished-output" in h.snapshot(tid)
    with pytest.raises(den.DenError):
        d.send_input(tid, b"x")
    d.kill(tid)
    assert tid not in h.terminals()                  # the window is released
    with pytest.raises(den.DenError):
        d.attach_argv(tid, read_only=True)


# --- the committed configuration ----------------------------------------------

def test_server_configuration_and_socket_dir(holder):
    if not isinstance(holder, den.TmuxHolder):
        pytest.skip("tmux-specific")
    holder.start()

    def opt(*args):
        return holder._run("show-options", *args).stdout.decode().strip()
    assert opt("-gv", "remain-on-exit") == "on"
    assert opt("-gv", "history-limit") == "20000"
    # manual per window, never global: a global value segfaults tmux 3.4
    # on every new-session -d (agents/den.py, _manual_size)
    assert opt("-gwv", "window-size") != "manual"
    assert opt("-wv", "-t", f"={den.HUB}:", "window-size") == "manual"
    holder.spawn("d-000001-00005a1e", ["/bin/sleep", "60"], "/")
    try:
        assert opt("-wv", "-t", "=d-000001-00005a1e:", "window-size") == "manual"
    finally:
        holder.kill("d-000001-00005a1e")
    assert opt("-gv", "allow-passthrough") == "off"
    assert opt("-sv", "set-clipboard") == "off"
    assert opt("-sv", "exit-empty") == "off"
    assert opt("-g", "update-environment") == "update-environment"   # empty array
    st = os.stat(os.path.dirname(holder.sock))
    assert st.st_mode & 0o777 == 0o700 and st.st_uid == os.geteuid()
    assert os.path.dirname(holder.sock) == holder.dir


def test_a_stale_control_eof_never_clears_a_newer_client(ddir):
    """The control reader's end-of-stream is tagged with its process: an
    old client's EOF, still queued when a new client started, is skipped,
    so a third client (and every %output twice) never follows."""
    h = den.TmuxHolder(ddir, tmux=TMUX)

    class Proc:
        def poll(self):
            return None

    old, new = Proc(), Proc()
    tid = "d-1700000000-00000000"
    h._ctl = new
    h._ctl_q.put(("__eof__", old))
    h._ctl_q.put((tid, 0, b"x"))
    assert list(h.events(timeout=0.2)) == [(tid, 0, b"x")]
    assert h._ctl is new
    h._ctl_q.put(("__eof__", new))
    assert list(h.events(timeout=0.2)) == []
    assert h._ctl is None


# --- tmux version differences (Ubuntu 24.04 ships tmux 3.4) -------------------

def _canned_holder(ddir, out_for):
    """A TmuxHolder whose tmux calls answer from `out_for(args)` and are logged."""
    h = den.TmuxHolder(ddir, tmux=TMUX)
    calls = []

    def run(*args, **kw):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=out_for(args), stderr=b"")
    h._run = run
    h.epoch = lambda: "1"
    return h, calls


@pytest.mark.parametrize("usage, flag", [
    (b"paste-buffer (pasteb) [-dprS] [-s separator] [-b buffer-name] [-t target-pane]\n", ["-S"]),
    (b"paste-buffer (pasteb) [-dpr] [-s separator] [-b buffer-name] [-t target-pane]\n", []),
])
def test_send_passes_paste_raw_only_where_tmux_has_it(ddir, usage, flag):
    """tmux 3.4 refuses `paste-buffer -S` (and pastes raw without it)."""
    h, calls = _canned_holder(ddir, lambda a: usage if a[0] == "list-commands" else b"")
    tid = "d-000001-0000abcd"
    h.send(tid, b"x")
    h.send(tid, b"y")
    assert sum(1 for c in calls if c[0] == "list-commands") == 1     # asked once
    pastes = [c for c in calls if c[0] == "load-buffer"]
    assert len(pastes) == 2
    for c in pastes:
        tail = list(c[c.index("paste-buffer"):])
        assert tail[:3] == ["paste-buffer", "-d", "-r"]
        assert ("-S" in tail) == bool(flag)


def test_a_dead_pane_waits_briefly_for_its_exit_status(ddir, monkeypatch):
    """tmux marks a pane dead at pty EOF and records the status when it reaps
    the child: a dead pane without one is not reported dead until the status
    arrives, or DEAD_SETTLE_S passes."""
    tid = "d-000001-0000abcd"
    row = {"status": "", "sig": ""}
    h, calls = _canned_holder(ddir, lambda a: (
        f"{tid}\t%1\t1\t{row['status']}\t80\t24\t42\t{row['sig']}\n".encode()
        if a[0] == "list-panes" else b""))
    clock = [100.0]
    monkeypatch.setattr(den.time, "monotonic", lambda: clock[0])
    assert h.terminals()[tid].dead is False
    # tmux 3.4 can leave the exited program unreaped: a no-op job nudges it
    assert [c[0] for c in calls] == ["list-panes", "run-shell", "list-panes"]
    clock[0] += 0.5
    assert h.terminals()[tid].dead is False
    row["status"] = "7"
    calls.clear()
    info = h.terminals()[tid]
    assert info.dead and info.exit_status == 7
    assert [c[0] for c in calls] == ["list-panes"]       # no nudge when settled
    row["status"] = ""                         # a signal death: no status, a signal
    row["sig"] = "9"
    assert h.terminals()[tid].dead is True
    row["sig"] = ""                            # never a status (old tmux, a signal)
    assert h.terminals()[tid].dead is False
    clock[0] += h.DEAD_SETTLE_S
    info = h.terminals()[tid]
    assert info.dead and info.exit_status is None
