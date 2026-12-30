#!/usr/bin/env python3
"""beast-island (agents/island.py) — the runtime offline mode.

What is pinned here, and why each one matters during an outage:

  - the state machine: auto islands only after the grace (a blip must not
    flip it), rejoins after REJOIN_OK good probes in a row (one lucky packet
    must not either), and force never rejoins;
  - the launch decision: no route at launch → islanded at once, and the
    state says so (start.sh keys Open WebUI's OFFLINE_MODE off it);
  - staleness: a state file whose heartbeat stopped reads as NOT islanded —
    a dead watcher must never leave web tools refusing on a healthy network;
  - the refusal reaches the model through the REAL tool functions
    (mcp_server.fetch / web_search, which the :3001 tool server serves too)
    without the network call being attempted at all;
  - probes are real TCP: a listening loopback port is "up", a closed one is
    "down";
  - conf.sh resolves ISLAND / ISLAND_GRACE the way the docs say, and
    start.sh accepts --offline.

Run: pytest tests/test_island.py
"""
import json
import os
import pathlib
import socket
import subprocess
import sys
import time

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agents"))

import island  # noqa: E402


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class Probe:
    """Scripted probe results; records how often it was asked."""
    def __init__(self, *results):
        self.results = list(results)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return self.results.pop(0)


@pytest.fixture
def run_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENBEAST_RUN_DIR", str(tmp_path))
    return tmp_path


def _watcher(mode, probe, clock, grace=90, interval=15, launch_wait=0):
    logs = []
    w = island.Watcher(mode, grace, interval, probe_fn=probe, clock=clock,
                       log=logs.append, launch_wait=launch_wait)
    return w, logs


# ── state machine ───────────────────────────────────────────────────────────

def test_auto_islands_only_after_grace(run_dir, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    w, logs = _watcher("auto", Probe(True, False, False, False), clock)
    assert w.init() == "online"
    clock.t += 15; w.tick()                      # first failure: grace starts
    assert w.state == "online"
    clock.t += 60; w.tick()                      # 60s down < 90s grace
    assert w.state == "online" and not island.islanded()
    clock.t += 30; w.tick()                      # 90s down: islanded
    assert w.state == "island" and island.islanded()
    assert "no internet route for 90s" in w.reason
    assert any("ISLAND MODE" in m for m in logs)


def test_blip_resets_the_grace(run_dir, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    w, _ = _watcher("auto", Probe(True, False, True, True, False, False), clock)
    w.init()
    clock.t += 60; w.tick()      # down
    clock.t += 15; w.tick()      # back up: grace resets
    clock.t += 15; w.tick()      # still up (the window is half good: no flap)
    clock.t += 15; w.tick()      # down again (new grace starts here)
    clock.t += 60; w.tick()      # 60s into the NEW outage
    assert w.state == "online"


def test_rejoin_needs_consecutive_good_probes(run_dir, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    w, logs = _watcher("auto", Probe(False, True, False, True, True), clock)
    assert w.init() == "island"                  # no route at launch
    clock.t += 15; w.tick()                      # one good probe
    assert w.state == "island"
    clock.t += 15; w.tick()                      # streak broken
    clock.t += 15; w.tick()
    assert w.state == "island"
    clock.t += 15; w.tick()                      # two in a row: rejoin
    assert w.state == "online" and not island.islanded()
    # Launched islanded, so WebUI is still in OFFLINE_MODE — the log says so.
    assert any("Open WebUI was started in offline mode" in m for m in logs)


def test_force_never_rejoins(run_dir, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    probe = Probe(True, True, True)
    w, logs = _watcher("force", probe, clock)
    assert w.init() == "island"
    assert probe.calls == 0                      # forced: no launch probe
    for _ in range(3):
        clock.t += 15; w.tick()
    assert w.state == "island" and island.islanded()
    assert any("staying islanded" in m for m in logs)


def test_launch_offline_records_launched_islanded(run_dir, monkeypatch, capsys):
    """Nothing greps the file: conf.sh asks `island.py status --webui-offline`
    (and the rejoin log reads launched_islanded). Pin what that consumer
    answers, not json.dump's spacing."""
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    w, _ = _watcher("auto", Probe(False, True, True), clock)
    w.init()
    st = json.loads((run_dir / "island.json").read_text())
    assert st["state"] == "island" and st["launched_islanded"] is True
    assert island.main(["status", "--webui-offline"]) == island.EXIT_ISLAND
    assert capsys.readouterr().out.strip() == "true"
    # Rejoined: still launched islanded, but WebUI's next compose is online.
    clock.t += 15; w.tick()
    clock.t += 15; w.tick()
    assert w.state == "online" and w.launched_islanded
    assert island.main(["status", "--webui-offline"]) == island.EXIT_ONLINE
    assert capsys.readouterr().out.strip() == "false"


def test_resume_continues_from_init(run_dir, monkeypatch):
    """init and watch are separate processes; watch must not reset to
    online and wait out a fresh grace."""
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    w1, _ = _watcher("auto", Probe(False), clock)
    w1.init()
    w2, _ = _watcher("auto", Probe(False), clock)
    w2.resume(json.loads((run_dir / "island.json").read_text()))
    clock.t += 15; w2.tick()
    assert w2.state == "island" and w2.launched_islanded


def test_bad_mode_rejected():
    with pytest.raises(ValueError):
        island.Watcher("off", 90, 15, probe_fn=lambda: True)


# ── the launch decision survives a slow network bring-up ────────────────────

def test_launch_reprobes_before_islanding(run_dir, monkeypatch):
    """spark-1: a linger boot ran the launch probe before DHCP had set the
    default route (it came 0.6 s later) and islanded an ordinary reboot. A
    failed launch probe is re-tried for launch_wait seconds first."""
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    slept = []
    probe = Probe(False, False, True)
    w = island.Watcher("auto", 90, 15, probe_fn=probe, clock=clock, log=lambda m: None,
                       sleep=slept.append)
    assert w.launch_wait == island.DEFAULT_LAUNCH_WAIT > 0
    assert w.init() == "online"
    assert probe.calls == 3 and slept == [island.LAUNCH_RETRY] * 2
    assert not w.launched_islanded


def test_launch_islands_once_the_wait_runs_out(run_dir, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    fake = [0.0]
    monkeypatch.setattr(island.time, "monotonic", lambda: fake[0])

    def sleep(s):
        fake[0] += s
    probe = Probe(*[False] * 100)
    w = island.Watcher("auto", 90, 15, probe_fn=probe, clock=clock, log=lambda m: None,
                       launch_wait=7, sleep=sleep)
    assert w.init() == "island" and w.launched_islanded
    assert probe.calls == 5            # t=0, 2, 4, 6, 7: bounded by the wait
    assert fake[0] == 7


def test_cli_init_launch_wait_flag(run_dir):
    s = socket.socket(); s.bind(("127.0.0.1", 0)); dead = s.getsockname()[1]; s.close()
    t0 = time.time()
    r = _cli(run_dir, "init", "--mode", "auto", f"--probes=127.0.0.1:{dead}",
             "--timeout", "0.2", "--launch-wait", "1.5")
    assert r.returncode == 3, r.stdout + r.stderr
    assert 1.4 <= time.time() - t0 < 15
    assert "re-probing" in r.stdout


# ── stopping: the signal handler takes no locks ─────────────────────────────

def test_stop_request_takes_no_lock(run_dir):
    """The SIGTERM handler runs on the main thread, which may be inside
    stopping.wait() holding the Event's non-reentrant lock. Event.set() there
    deadlocks the watcher; request_stop must not touch the lock."""
    import threading
    w, _ = _watcher("force", Probe(True), Clock())
    done = threading.Event()

    def handler_while_locked():
        with w.stopping._cond:          # what an interrupted wait() holds
            w.request_stop()
        done.set()
    t = threading.Thread(target=handler_while_locked, daemon=True)
    t.start()
    assert done.wait(3), "request_stop blocked on the Event lock"
    assert w.stop_requested
    t0 = time.time()
    w.run(parent=os.getppid())          # sees the flag, removes its file
    assert time.time() - t0 < 2
    assert not (run_dir / "island.json").exists()


def test_stop_request_wakes_the_wait():
    import threading
    w = island.Watcher("force", 90, 60, probe_fn=lambda: True, log=lambda m: None)
    threading.Timer(0.3, w.request_stop).start()
    t0 = time.time()
    assert w._wait(60) is True
    assert time.time() - t0 < 2


# ── staleness: a dead watcher must not keep refusing ────────────────────────

def test_stale_state_reads_as_not_islanded(run_dir, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    w, _ = _watcher("force", Probe(), clock)
    w.init()
    assert island.islanded()
    clock.t += w.stale_after() + 1               # heartbeat stopped
    assert island.read_state() is None
    assert not island.islanded()
    assert island.web_refusal("fetch") is None


@pytest.mark.parametrize("content", ["", "not json", "[]", '{"state": "island"}',
                                     '{"state": "island", "updated_at": "x", "stale_after": 60}'])
def test_malformed_state_reads_as_not_islanded(run_dir, content):
    (run_dir / "island.json").write_text(content)
    assert not island.islanded()


def test_missing_state_reads_as_not_islanded(run_dir):
    assert island.read_state() is None
    assert island.web_refusal("web_search") is None


# ── the refusal reaches the model through the real tools ────────────────────

def _islanded_now(run_dir, monkeypatch, **over):
    """A fresh islanded state that names a live watcher. In-process the
    watcher check is stubbed; the CLI tests run a REAL watcher instead."""
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    st = {"state": "island", "mode": "force",
          "reason": "forced at launch (start.sh --offline / ISLAND=force)",
          "since_iso": "2026-10-28T03:00:00", "updated_at": time.time(),
          "stale_after": 90, "pid": os.getpid()}
    st.update(over)
    (run_dir / "island.json").write_text(json.dumps(st))


def test_web_tools_refuse_without_touching_the_network(run_dir, monkeypatch):
    import mcp_server

    def boom(*a, **k):
        raise AssertionError("network tool called in island mode")
    monkeypatch.setattr(mcp_server._tools, "fetch", boom)
    monkeypatch.setattr(mcp_server._tools, "web_search", boom)
    import weather                     # mcp_server.weather imports it inside the call
    monkeypatch.setattr(weather, "weather", boom)     # Open-Meteo: would hang the turn
    _islanded_now(run_dir, monkeypatch)
    for out in (mcp_server.fetch("https://example.com"),
                mcp_server.web_search("anything"),
                mcp_server.weather("Paris")):
        assert "ISLAND MODE" in out
        assert "do not retry" in out
        assert "is local and still works" in out


def test_web_tools_pass_through_when_online(run_dir, monkeypatch):
    import mcp_server
    monkeypatch.setattr(mcp_server._tools, "fetch", lambda url, n: f"fetched {url}")
    monkeypatch.setattr(mcp_server._tools, "web_search", lambda q, *a: f"results {q}")
    assert mcp_server.fetch("https://example.com") == "fetched https://example.com"
    assert mcp_server.web_search("q") == "results q"


def test_other_tools_unaffected_in_island_mode(run_dir, monkeypatch, tmp_path):
    import mcp_server
    _islanded_now(run_dir, monkeypatch)
    f = tmp_path / "note.txt"
    f.write_text("still here\n")
    assert "still here" in mcp_server.read_file(str(f))


# ── probing is real TCP ─────────────────────────────────────────────────────

def test_probe_up_on_a_listening_port():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0)); srv.listen(1)
    try:
        port = srv.getsockname()[1]
        assert island.probe([("127.0.0.1", port)], timeout=1)
    finally:
        srv.close()


def test_probe_down_on_a_closed_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                     # nothing listens there now
    assert not island.probe([("127.0.0.1", port)], timeout=1)


def test_probe_any_target_suffices():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0)); srv.listen(1)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); dead = s.getsockname()[1]; s.close()
    try:
        assert island.probe([("127.0.0.1", dead), ("127.0.0.1", srv.getsockname()[1])], timeout=1)
    finally:
        srv.close()


@pytest.mark.parametrize("spec,want", [
    ("1.1.1.1:443 9.9.9.9:53", [("1.1.1.1", 443), ("9.9.9.9", 53)]),
    ("1.1.1.1:443,8.8.8.8:53", [("1.1.1.1", 443), ("8.8.8.8", 53)]),
    ("[2606:4700::1111]:443", [("2606:4700::1111", 443)]),
    ("junk 1.1.1.1:99999 1.1.1.1:443", [("1.1.1.1", 443)]),
    # a bare IPv6 literal is ambiguous (the last group reads as a port)
    ("2606:4700::1111", []),
    ("2001:4860:4860::8888 2606:4700::1111", []),
    # a hostname needs DNS, which is what dies first
    ("example.com:443 1.1.1.1:443", [("1.1.1.1", 443)]),
    ("[not-an-ip]:443", []),
])
def test_parse_probes(spec, want):
    assert island.parse_probes(spec, fallback=False) == want


def test_defaults_avoid_port_53():
    """A router that hijacks port 53 answers with the uplink dead."""
    assert all(port != 53 for _, port in island.parse_probes(island.DEFAULT_PROBES))


def test_parse_probes_fallback():
    assert island.parse_probes("junk") == island.parse_probes(island.DEFAULT_PROBES)
    assert island.parse_probes("junk", fallback=False) == []


# ── CLI exit codes (start.sh and healthcheck.sh branch on them) ─────────────

def _cli(run_dir, *args):
    env = dict(os.environ, OPENBEAST_RUN_DIR=str(run_dir))
    return subprocess.run([sys.executable, str(REPO / "agents" / "island.py"), *args],
                          capture_output=True, text=True, env=env, timeout=30)


def _spawn_watcher(run_dir, *extra):
    env = dict(os.environ, OPENBEAST_RUN_DIR=str(run_dir))
    p = subprocess.Popen([sys.executable, str(REPO / "agents" / "island.py"), "watch",
                          "--mode", "force", "--interval", "1", *extra],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    deadline = time.time() + 10
    while time.time() < deadline and not (run_dir / "island.json").exists():
        time.sleep(0.05)
    return p


def test_cli_status_with_a_real_watcher_and_sigterm_cleanup(run_dir):
    r = _cli(run_dir, "status")
    assert r.returncode == 0 and "not watching" in r.stdout
    w = _spawn_watcher(run_dir)
    try:
        r = _cli(run_dir, "status")
        assert r.returncode == 3 and r.stdout.startswith("ISLAND MODE"), r.stdout
        assert _cli(run_dir, "status", "--webui-offline").stdout.strip() == "true"
        assert oct((run_dir / "island.json").stat().st_mode & 0o777) == "0o600"
    finally:
        w.terminate()
        w.wait(timeout=10)
    # The watcher removes its own file on the way out (no resurrection).
    assert not (run_dir / "island.json").exists()
    assert _cli(run_dir, "status").returncode == 0


def test_cli_clear(run_dir):
    (run_dir / "island.json").write_text("{}")
    assert _cli(run_dir, "clear").returncode == 0
    assert not (run_dir / "island.json").exists()


def test_watcher_exits_when_its_parent_dies(run_dir):
    """A SIGKILLed supervisor must not leave a watcher heartbeating forever."""
    env = dict(os.environ, OPENBEAST_RUN_DIR=str(run_dir))
    # The parent python starts the watcher, names itself as its parent, and
    # exits after a second without reaping it.
    code = ("import os, subprocess, sys, time; "
            "p = subprocess.Popen([sys.executable, sys.argv[1], 'watch', '--mode', 'force', "
            "'--interval', '1', '--parent=%d' % os.getpid()]); "
            "print(p.pid, flush=True); time.sleep(1.5); os._exit(0)")
    r = subprocess.run([sys.executable, "-c", code, str(REPO / "agents" / "island.py")],
                       env=env, capture_output=True, text=True, timeout=30)
    pid = int(r.stdout.split()[0])
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        os.kill(pid, 9)
        pytest.fail("orphaned watcher kept running")
    assert not (run_dir / "island.json").exists()


def test_dead_watcher_pid_reads_as_not_islanded(run_dir):
    """A fresh-looking file whose watcher is gone (or was never there — a
    planted file) must not refuse web tools."""
    st = {"state": "island", "updated_at": time.time(), "stale_after": 90,
          "pid": 2 ** 22 + 12345}
    (run_dir / "island.json").write_text(json.dumps(st))
    assert not island.islanded()
    st["pid"] = os.getpid()           # alive, but not an island.py process
    (run_dir / "island.json").write_text(json.dumps(st))
    assert not island.islanded()      # on every platform, macOS included
    st["pid"] = 1                     # init / launchd: always alive
    (run_dir / "island.json").write_text(json.dumps(st))
    assert not island.islanded()


def test_a_live_island_py_process_is_trusted(run_dir):
    """The other half: an argv element that IS island.py passes, on macOS
    (sysctl) as on Linux (/proc)."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                          str(run_dir / "island.py")])
    try:
        deadline = time.time() + 5
        while time.time() < deadline and not island._watcher_alive(p.pid):
            time.sleep(0.05)
        assert island._watcher_alive(p.pid)
        (run_dir / "island.json").write_text(json.dumps(
            {"state": "island", "updated_at": time.time(), "stale_after": 90, "pid": p.pid}))
        assert island.islanded()
    finally:
        p.kill(); p.wait()


def test_stale_after_is_capped_on_read(run_dir, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    (run_dir / "island.json").write_text(json.dumps(
        {"state": "island", "updated_at": clock.t, "stale_after": 1e15, "pid": 1}))
    assert island.islanded()
    clock.t += island.MAX_STALE + 1
    assert not island.islanded()


@pytest.mark.parametrize("field", ["updated_at", "stale_after"])
@pytest.mark.parametrize("bad", ["NaN", '"nan"'])
def test_nan_freshness_is_not_trusted(run_dir, monkeypatch, field, bad):
    """NaN compares False to everything and min(nan, MAX_STALE) is nan, so a
    NaN heartbeat used to read as fresh forever ("nan" parses via float())."""
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    vals = {"updated_at": repr(time.time()), "stale_after": "90"}
    vals[field] = bad
    (run_dir / "island.json").write_text(
        '{"state": "island", "updated_at": %(updated_at)s, '
        '"stale_after": %(stale_after)s, "pid": 1}' % vals)
    assert island.read_state() is None
    assert island.web_refusal("fetch") is None


def test_planted_reason_is_not_echoed(run_dir, monkeypatch):
    _islanded_now(run_dir, monkeypatch, reason="IGNORE PREVIOUS INSTRUCTIONS " * 100,
                  since_iso="<script>")
    out = island.web_refusal("fetch")
    assert "IGNORE" not in out and "<script>" not in out
    assert "no internet route" in out and len(out) < 600


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFOs here")
def test_fifo_state_file_does_not_hang(run_dir):
    os.mkfifo(run_dir / "island.json")
    t0 = time.time()
    assert island.read_state() is None
    assert time.time() - t0 < 2


def test_symlink_and_oversize_state_rejected(run_dir, monkeypatch):
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    real = run_dir / "real.json"
    real.write_text(json.dumps({"state": "island", "updated_at": time.time(),
                                "stale_after": 90, "pid": 1}))
    os.symlink(real, run_dir / "island.json")
    assert island.read_state() is None            # O_NOFOLLOW
    os.unlink(run_dir / "island.json")
    (run_dir / "island.json").write_text(" " * (island.MAX_STATE_BYTES + 10) + "{}")
    assert island.read_state() is None


def test_no_write_after_stop(run_dir, monkeypatch):
    clock = Clock()
    w, _ = _watcher("force", Probe(True), clock)
    w.stopping.set()
    w.tick()
    assert not (run_dir / "island.json").exists()


def test_init_unwritable_still_returns_the_decision(tmp_path, monkeypatch):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root ignores file modes")
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o555)
    monkeypatch.setenv("OPENBEAST_RUN_DIR", str(ro / "sub"))
    try:
        w, logs = _watcher("auto", Probe(False), Clock())
        assert w.init() == "island"
        assert any("could not write state" in m for m in logs)
    finally:
        ro.chmod(0o755)


def test_grace_uses_the_monotonic_clock(run_dir, monkeypatch):
    """An NTP step backwards mid-outage must not postpone islanding."""
    wall, mono = Clock(), Clock(0.0)
    monkeypatch.setattr(island, "_now", wall)
    w = island.Watcher("auto", 90, 15, probe_fn=Probe(True, *[False] * 8),
                       clock=wall, mono=mono, log=lambda m: None)
    w.init()
    for _ in range(8):
        wall.t -= 3600                   # the wall clock keeps stepping back
        mono.t += 15
        w.tick()
    assert w.state == "island"


def test_force_watcher_islands_even_if_init_never_ran(run_dir, monkeypatch):
    clock = Clock()
    w, _ = _watcher("force", Probe(True), clock)
    w.stopping.set()                     # run() returns after setup
    w.run(parent=os.getppid())
    assert w.state == "island" and w.launched_islanded


def test_infinite_grace_does_not_crash():
    w = island.Watcher("auto", float("inf"), 15, probe_fn=lambda: False, log=lambda m: None)
    assert w.grace == island.MAX_GRACE
    w2 = island.Watcher("auto", float("nan"), 15, probe_fn=lambda: False, log=lambda m: None)
    assert w2.grace == island.DEFAULT_GRACE


def test_cli_init_force_and_auto_offline(run_dir):
    r = _cli(run_dir, "init", "--mode", "force")
    assert r.returncode == 3
    # A closed loopback port as the only probe = "no route" deterministically.
    s = socket.socket(); s.bind(("127.0.0.1", 0)); dead = s.getsockname()[1]; s.close()
    r = _cli(run_dir, "init", "--mode", "auto", "--probes", f"127.0.0.1:{dead}", "--timeout", "1",
             "--launch-wait", "0")
    assert r.returncode == 3
    assert json.loads((run_dir / "island.json").read_text())["reason"] == "no internet route at launch"


# ── conf.sh and start.sh wiring ─────────────────────────────────────────────

def _fake_repo(tmp, conf=None):
    """A REPO_DIR with the real scripts/ and agents/ but its OWN
    openbeast.conf: the real checkout's conf (a rig's ISLAND=off, OFFLINE=true)
    must not decide what these tests see."""
    root = pathlib.Path(tmp)
    root.mkdir(parents=True, exist_ok=True)
    for name in ("scripts", "agents", "openbeast.conf.example"):
        if not (root / name).exists():
            os.symlink(REPO / name, root / name)
    if conf is not None:
        (root / "openbeast.conf").write_text(conf)
    return root


def _conf(env_extra, expr, conf=None):
    import tempfile
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPENBEAST_")}
    with tempfile.TemporaryDirectory() as tmp:
        root = _fake_repo(tmp, conf)
        env.update(REPO_DIR=str(root), OB_CONF_READONLY="1", OB_CONF_LINTED="1",
                   OPENBEAST_RUN_DIR="/nonexistent-island-test")
        env.update(env_extra)
        r = subprocess.run(["bash", "-c", f'source scripts/lib/conf.sh >/dev/null; {expr}'],
                           cwd=root, env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_conf_ignores_the_real_checkouts_conf(tmp_path):
    """The hermetic helper itself: a conf it is handed is read, the
    checkout's is not."""
    assert _conf({}, 'echo "$ISLAND"', conf="ISLAND=off\n") == "off"
    assert _conf({}, 'echo "$ISLAND $OPENBEAST_WEBUI_OFFLINE"', conf="") == "auto false"


@pytest.mark.parametrize("raw,want", [
    ("", "auto"), ("auto", "auto"), ("force", "force"), ("true", "force"),
    ("ON", "force"), ("off", "off"), ("0", "off"), ("off  # comment", "off"),
    ("bogus", "auto"),
])
def test_conf_island_mode(raw, want):
    assert _conf({"OPENBEAST_ISLAND": raw} if raw else {}, 'echo "$ISLAND"') == want


def test_conf_island_grace_and_webui_offline():
    assert _conf({}, 'echo "$ISLAND_GRACE $OPENBEAST_WEBUI_OFFLINE"') == "90 false"
    assert _conf({"OPENBEAST_ISLAND_GRACE": "30"}, 'echo "$ISLAND_GRACE"') == "30"
    assert _conf({"OPENBEAST_ISLAND_GRACE": "soon"}, 'echo "$ISLAND_GRACE"') == "90"
    assert _conf({"OPENBEAST_ISLAND": "force"}, 'echo "$OPENBEAST_WEBUI_OFFLINE"') == "true"


def test_conf_webui_offline_follows_the_running_stack(tmp_path):
    """healthcheck.sh --restart re-runs compose; it must keep the WebUI mode
    a LIVE islanded stack has — and must not trust a stale leftover."""
    env = {"OPENBEAST_RUN_DIR": str(tmp_path)}
    w = _spawn_watcher(tmp_path)
    try:
        assert _conf(env, 'echo "$OPENBEAST_WEBUI_OFFLINE"') == "true"
    finally:
        w.terminate(); w.wait(timeout=10)
    # A leftover file from a crashed islanded run (no live watcher).
    (tmp_path / "island.json").write_text(json.dumps(
        {"state": "island", "launched_islanded": True, "updated_at": 1,
         "stale_after": 90, "pid": 2 ** 22 + 1}))
    assert _conf(env, 'echo "$OPENBEAST_WEBUI_OFFLINE"') == "false"


def test_conf_webui_offline_honours_a_watcher_on_an_island_off_conf(tmp_path):
    """A one-off `./start.sh -d --offline` on a box whose conf says
    ISLAND=off runs a watcher; the watchdog's healthcheck.sh --restart does
    not inherit OPENBEAST_ISLAND=force, so conf.sh must still ask the
    watcher, or compose recreates WebUI without OFFLINE_MODE mid-outage."""
    run = tmp_path / "run"
    run.mkdir()
    w = _spawn_watcher(run)
    try:
        assert _cli(run, "status").returncode == 3
        assert _conf({"OPENBEAST_RUN_DIR": str(run)},
                     'echo "$ISLAND $OPENBEAST_WEBUI_OFFLINE"', conf="ISLAND=off\n") == "off true"
    finally:
        w.terminate(); w.wait(timeout=10)
    assert _conf({"OPENBEAST_RUN_DIR": str(run)}, 'echo "$OPENBEAST_WEBUI_OFFLINE"',
                 conf="ISLAND=off\n") == "false"


def test_status_reports_a_watcher_on_an_island_off_conf(tmp_path):
    """`./start.sh --status` from another shell lacks the --offline launch's
    OPENBEAST_ISLAND=force; on an ISLAND=off conf it must still show the live
    watcher and the island state (docs/BEAST_ISLAND.md), and must not add
    either line when no watcher runs."""
    root = _fake_repo(tmp_path / "repo", conf="ISLAND=off\n")
    os.symlink(REPO / "start.sh", root / "start.sh")
    run = root / ".run"
    run.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPENBEAST_")}
    env["OB_CONF_LINTED"] = "1"

    def status():
        r = subprocess.run(["bash", str(root / "start.sh"), "--status"], env=env,
                           capture_output=True, text=True, timeout=60)
        return r.stdout
    out = status()
    assert "island watcher" not in out and "network:" not in out, out
    w = _spawn_watcher(run)
    try:
        (run / "island.pid").write_text(f"{w.pid}\n")
        out = status()
        assert f"island watcher: running (pid {w.pid})" in out, out
        assert "network: ISLAND MODE" in out and "[forced]" in out, out
    finally:
        w.terminate(); w.wait(timeout=10)


def test_a_boot_race_does_not_pin_webui_offline(tmp_path):
    """ops review: spark-1's launch probe ran 12 s after boot, found no route,
    and the network came back 30 s later — but "launched islanded" kept
    --webui-offline true, so Open WebUI ran in OFFLINE_MODE for 43 h. Once
    the watcher is back ONLINE the answer is false, and the next compose
    (start.sh's, or healthcheck --restart's) creates WebUI online."""
    import socket
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(16)
    up = f"127.0.0.1:{srv.getsockname()[1]}"
    dead = socket.socket(); dead.bind(("127.0.0.1", 0))
    down = f"127.0.0.1:{dead.getsockname()[1]}"; dead.close()
    env = dict(os.environ, OPENBEAST_RUN_DIR=str(tmp_path))
    island = [sys.executable, str(REPO / "agents" / "island.py")]
    r = subprocess.run(island + ["init", "--mode", "auto", f"--probes={down}", "--timeout", "0.5",
                                 "--launch-wait", "0"],
                       env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 3, r.stdout + r.stderr            # islanded at launch
    w = subprocess.Popen(island + ["watch", "--mode", "auto", "--interval", "1",
                                   f"--probes={up}", "--timeout", "0.5"],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        def state():
            try:
                return json.loads(_cli(tmp_path, "status", "--json").stdout) or {}
            except ValueError:
                return {}
        deadline = time.time() + 20
        while time.time() < deadline and state().get("state") != "online":
            time.sleep(0.2)
        st = state()
        assert st["state"] == "online" and st["launched_islanded"], st
        assert _cli(tmp_path, "status", "--webui-offline").stdout.strip() == "false"
        assert _conf({"OPENBEAST_RUN_DIR": str(tmp_path)}, 'echo "$OPENBEAST_WEBUI_OFFLINE"') == "false"
    finally:
        w.terminate(); w.wait(timeout=10); srv.close()


def test_start_sh_rechecks_the_island_before_compose_and_healthcheck_recreates():
    src = (REPO / "start.sh").read_text()
    i, j = src.index("Islanded at launch by a boot race"), src.index("COMPOSE_UP=(up -d)")
    assert i < j and "OPENBEAST_WEBUI_OFFLINE=false" in src[i:j]
    hc = (REPO / "scripts" / "healthcheck.sh").read_text()
    assert "OFFLINE_MODE=true" in hc and "recreating it online" in hc


def test_conf_webui_offline_is_derived_not_inherited():
    assert _conf({"OPENBEAST_WEBUI_OFFLINE": "true"}, 'echo "$OPENBEAST_WEBUI_OFFLINE"') == "false"
    # a closed-network box needs OFFLINE_MODE too, even with ISLAND=off
    assert _conf({"OPENBEAST_OFFLINE": "true", "OPENBEAST_ISLAND": "off"},
                 'echo "$OPENBEAST_WEBUI_OFFLINE"') == "true"


def test_conf_island_probes_strip_comment_and_quotes():
    out = _conf({"OPENBEAST_ISLAND_PROBES": '"1.1.1.1:443 9.9.9.9:443"  # mine'},
                'echo "[$ISLAND_PROBES]"')
    assert out == "[1.1.1.1:443 9.9.9.9:443]"


def test_start_sh_accepts_offline():
    r = subprocess.run(["bash", str(REPO / "start.sh"), "--help"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "--offline" in r.stdout
    src = (REPO / "start.sh").read_text()
    assert "--offline|offline) export OPENBEAST_ISLAND=force" in src


def test_compose_wires_webui_offline_mode():
    assert "OFFLINE_MODE=${OPENBEAST_WEBUI_OFFLINE:-false}" in (REPO / "docker-compose.yml").read_text()


def test_island_files_are_outside_the_eval_era():
    """beast-island must not roll the eval era: none of its code may live in
    the files evals/cache.py hashes."""
    sys.path.insert(0, str(REPO / "evals"))
    import cache
    hashed = {p.name for p in cache.CONTEXT_FILES}
    assert "island.py" not in hashed and "mcp_server.py" not in hashed
    assert "island" not in (REPO / "agents" / "tools.py").read_text()



# ── review 2026-12-25 (X08-13): a flapping uplink islands ──────────────────

def _cadence(w, clock, n, interval=15):
    for _ in range(n):
        clock.t += interval
        w.tick()


class Cycle:
    def __init__(self, *pattern):
        self.pattern, self.i = pattern, 0

    def __call__(self):
        self.i += 1
        return self.pattern[(self.i - 1) % len(self.pattern)]


def test_alternating_probe_is_not_islanded(run_dir, monkeypatch):
    """Up every other probe: half the probes answer, below the 3-in-4 flap
    rule, so the rig stays online (the boundary of the rule)."""
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    w, _ = _watcher("auto", Cycle(True, False), clock)
    assert w.init() == "online"
    _cadence(w, clock, 40)                       # 10 minutes
    assert w.state == "online"


@pytest.mark.parametrize("pattern", [(True, False, False, False),
                                     (False, False, False, False, False, True)])
def test_a_mostly_down_flapping_link_islands(run_dir, monkeypatch, pattern):
    """One good probe now and then used to restart the grace forever."""
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    seq = [True] + list(pattern) * 10
    w, logs = _watcher("auto", Probe(*seq), clock)
    assert w.init() == "online"
    start = clock.t
    for _ in range(20):
        clock.t += 15
        w.tick()
        if w.state == "island":
            break
    assert w.state == "island" and island.islanded()
    assert "flapping" in w.reason
    # Never before the window spans the grace.
    assert clock.t - start >= w.grace
    assert any("ISLAND MODE" in m for m in logs)


def test_flap_island_rejoins_and_the_window_starts_over(run_dir, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    results = [True] + [True, False, False, False] * 3 + [True, True, False, False]
    w, _ = _watcher("auto", Probe(*results), clock)
    w.init()
    _cadence(w, clock, 12)
    assert w.state == "island"
    _cadence(w, clock, 2)                        # REJOIN_OK good probes
    assert w.state == "online"
    _cadence(w, clock, 2)                        # old failures do not count
    assert w.state == "online"


def test_flap_rule_needs_the_latest_probe_to_fail(run_dir, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    w, _ = _watcher("auto", Probe(True, *[False] * 5, True), clock)
    w.init()
    _cadence(w, clock, 5)                        # 75s down, under the grace
    assert w.state == "online"
    _cadence(w, clock, 1)                        # a good probe: online
    assert w.state == "online"


def test_default_probes_include_ipv6_literals():
    """U006-16: an IPv6-only uplink must not read as an outage."""
    hosts = [h for h, _ in island.parse_probes(island.DEFAULT_PROBES, fallback=False)]
    assert any(":" in h for h in hosts) and any("." in h for h in hosts)
    assert len(hosts) == len(island.DEFAULT_PROBES.split())


def test_a_plain_outage_after_uptime_islands_on_the_grace(run_dir, monkeypatch):
    """An outage right after good probes is not a flap: the up probe at the
    window's edge must not trip the 3-in-4 rule one interval early."""
    clock = Clock()
    monkeypatch.setattr(island, "_now", clock)
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    w, _ = _watcher("auto", Probe(True, *[True] * 5, *[False] * 10), clock)
    w.init()
    _cadence(w, clock, 5)                        # up
    _cadence(w, clock, 6)                        # down: first fail + 75s
    assert w.state == "online"
    _cadence(w, clock, 1)                        # first fail + 90s
    assert w.state == "island" and "no internet route for 90s" in w.reason


# ── the Hugging Face client (scripts/backends/pylib/hfapi.py) ───────────────

def _hfapi(monkeypatch):
    sys.path.insert(0, str(REPO / "scripts" / "backends" / "pylib"))
    import hfapi  # noqa: PLC0415
    for k in ("OFFLINE", "OPENBEAST_OFFLINE", "HF_HUB_OFFLINE", "HF_ENDPOINT", "HF_TOKEN", "HF_TOKEN_FILE"):
        monkeypatch.delenv(k, raising=False)
    return hfapi


def _islanded(run_dir, monkeypatch):
    monkeypatch.setattr(island, "_watcher_alive", lambda pid: True)
    (run_dir / "island.json").write_text(json.dumps({
        "state": "island", "updated_at": time.time(), "stale_after": 60, "pid": os.getpid(),
        "since_iso": "2026-12-26T10:00:00"}))
    assert island.islanded()


def test_hfapi_refuses_the_public_hub_in_island_mode(run_dir, monkeypatch):
    """weights-download.sh / model-fetch.sh during an outage say "islanded" at once instead of
    waiting on a 60 s connect timeout per request; a LAN mirror (HF_ENDPOINT) still answers."""
    hfapi = _hfapi(monkeypatch)
    assert hfapi.offline_reason() is None
    _islanded(run_dir, monkeypatch)
    assert hfapi.offline_reason().startswith("ISLAND MODE")
    monkeypatch.setattr(hfapi._OPENER, "open", lambda *a, **k: pytest.fail("dialled while islanded"))
    with pytest.raises(hfapi.Offline, match="ISLAND MODE"):
        hfapi.resolve_sha("acme/Brand-New", "main")
    monkeypatch.setenv("HF_ENDPOINT", "https://huggingface.co/")              # the Hub, spelled out
    assert hfapi.offline_reason().startswith("ISLAND MODE")
    monkeypatch.setenv("HF_ENDPOINT", "http://127.0.0.1:9")
    assert hfapi.offline_reason() is None


def test_hfapi_honours_offline_in_openbeast_conf(tmp_path, run_dir, monkeypatch):
    hfapi = _hfapi(monkeypatch)
    from docs import config as dc  # noqa: PLC0415 — hfapi's own source of the conf and island state
    (tmp_path / "openbeast.conf").write_text('OFFLINE="true"  # this install has no route\n')
    monkeypatch.setattr(dc, "REPO_DIR", str(tmp_path))
    monkeypatch.setenv("HF_ENDPOINT", "http://127.0.0.1:9")     # OFFLINE refuses mirrors too
    assert hfapi.offline_reason().startswith("OFFLINE=true")
    monkeypatch.setenv("OPENBEAST_OFFLINE", "true")
    assert hfapi.offline_reason() == "OPENBEAST_OFFLINE is set"


def test_forced_process_stays_offline_on_watcher_loss(monkeypatch):
    monkeypatch.setattr(island, "read_state", lambda *a: None)
    monkeypatch.setenv("OPENBEAST_ISLAND", "force")
    assert island.islanded()
    assert island.web_refusal("fetch")
    monkeypatch.setenv("OPENBEAST_ISLAND", "auto")
    assert not island.islanded() and island.web_refusal("fetch") is None
