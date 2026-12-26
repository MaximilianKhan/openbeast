#!/usr/bin/env python3
"""The eval-arm marker (agents/eval_lock.py, owner decision D8).

evals/profile.py and evals/campaign.py hold `eval-arm.lock` while an arm
runs; beast-den reads it. Covered here:

  * D8's premise: neither file is an input of the eval era (cache.py's
    CONTEXT_FILES and run_eval's HARNESS_FUNCTIONS), so holding the marker
    moves no era;
  * hold/release, several holders at once, removal by the last one;
  * removal on exceptions, SIGTERM, SIGINT and SIGHUP, chaining to the
    handler that was there before (run_eval's reaper);
  * stale locks (a dead pid, a reused pid) are reported and ignored, and
    pruned by the next eval; a hand-written lock counts and is never
    overwritten;
  * profile.py and campaign.py hold it around a measured run, and not for
    a dry run.

Every test points OPENBEAST_EVAL_LOCK at its own temp files; conftest.py
already keeps the whole session off the real paths.
"""

import json
import os
import signal
import subprocess
import sys
import textwrap
import time

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
AGENTS = os.path.join(ROOT, "agents")
EVALS = os.path.join(ROOT, "evals")
sys.path.insert(0, AGENTS)
sys.path.insert(0, EVALS)

import eval_lock  # noqa: E402


@pytest.fixture()
def lockenv(tmp_path, monkeypatch):
    a, b = tmp_path / "run" / "eval-arm.lock", tmp_path / "state" / "eval-arm.lock"
    monkeypatch.setenv("OPENBEAST_EVAL_LOCK", f"{a}:{b}")
    return a, b


def _holders(p):
    return json.loads(p.read_text())["holders"]


def wait_for(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


# --- D8's premise -------------------------------------------------------------

def test_profile_and_campaign_are_outside_the_era_hash():
    import cache
    names = {os.path.basename(str(p)) for p in cache.CONTEXT_FILES}
    assert names == {"system-prompt.md", "runner.py", "tools.py", "SUITE_VERSION",
                     "HARNESS_VERSION", "vlib.py"}
    assert "profile.py" not in names and "campaign.py" not in names
    # HARNESS_FUNCTIONS are read from run_eval.py's AST only.
    import inspect
    src = inspect.getsource(cache.harness_fingerprint)
    assert '"run_eval.py"' in src
    for fn in cache.HARNESS_FUNCTIONS:
        assert "lock" not in fn.lower()


def test_lock_paths_default_override_and_off(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENBEAST_EVAL_LOCK", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("OPENBEAST_RUN_DIR", str(tmp_path / "run"))
    assert eval_lock.lock_paths() == [str(tmp_path / "run" / "eval-arm.lock"),
                                      str(tmp_path / "xdg" / "openbeast" / "eval-arm.lock")]
    monkeypatch.setenv("OPENBEAST_EVAL_LOCK", "off")
    assert eval_lock.lock_paths() == []
    # Reading ignores =off: a hand-written lock still counts.
    assert len(eval_lock.lock_paths(for_write=False)) == 2
    monkeypatch.setenv("OPENBEAST_EVAL_LOCK", "/x/a.lock:/y/b.lock")
    assert eval_lock.lock_paths() == ["/x/a.lock", "/y/b.lock"]


# --- hold / release -------------------------------------------------------------

def test_hold_writes_both_paths_and_release_removes_them(lockenv):
    a, b = lockenv
    assert not eval_lock.state()["live"]
    with eval_lock.hold("evals/profile.py", "slug-x"):
        for p in (a, b):
            hs = _holders(p)
            assert len(hs) == 1 and hs[0]["pid"] == os.getpid()
            assert hs[0]["tool"] == "evals/profile.py" and hs[0]["detail"] == "slug-x"
            assert hs[0]["start"]
        st = eval_lock.state()
        assert st["live"] and "evals/profile.py" in st["reason"] and "slug-x" in st["reason"]
        assert eval_lock.live_reason()
    assert not a.exists() and not b.exists()
    assert eval_lock.live_reason() is None


def test_an_exception_still_releases(lockenv):
    a, _ = lockenv
    with pytest.raises(RuntimeError):
        with eval_lock.hold("evals/campaign.py"):
            assert a.exists()
            raise RuntimeError("arm failed")
    assert not a.exists()


def test_the_signal_handlers_are_restored(lockenv):
    before = signal.getsignal(signal.SIGTERM)
    with eval_lock.hold("t"):
        assert signal.getsignal(signal.SIGTERM) != before
    assert signal.getsignal(signal.SIGTERM) == before


HOLDER = textwrap.dedent("""
    import os, signal, sys, time
    sys.path.insert(0, {agents!r})
    import eval_lock
    mode = sys.argv[1]
    if mode == "chain":
        def prev(signum, frame):
            open(sys.argv[2], "w").write("prev ran, lock gone=%s" % (
                not os.path.exists(os.environ["OPENBEAST_EVAL_LOCK"].split(":")[0])))
            os._exit(143)
        signal.signal(signal.SIGTERM, prev)
    with eval_lock.hold("evals/profile.py", "child"):
        print("held", flush=True)
        time.sleep(60)
""")


def _child(tmp_path, *args):
    prog = tmp_path / "holder.py"
    prog.write_text(HOLDER.format(agents=AGENTS))
    p = subprocess.Popen([sys.executable, str(prog), *args], stdout=subprocess.PIPE,
                         text=True, env=dict(os.environ))
    assert p.stdout.readline().strip() == "held"
    return p


@pytest.mark.parametrize("sig", ["SIGTERM", "SIGINT", "SIGHUP"])
def test_a_signal_releases_the_lock(lockenv, tmp_path, sig):
    a, b = lockenv
    p = _child(tmp_path, "plain")
    assert eval_lock.state()["live"]
    p.send_signal(getattr(signal, sig))
    p.wait(timeout=10)
    assert p.returncode != 0
    assert not a.exists() and not b.exists()
    assert not eval_lock.state()["live"]


def test_the_signal_chains_to_the_previous_handler(lockenv, tmp_path):
    out = tmp_path / "prev.txt"
    p = _child(tmp_path, "chain", str(out))
    p.send_signal(signal.SIGTERM)
    p.wait(timeout=10)
    assert p.returncode == 143
    assert out.read_text() == "prev ran, lock gone=True"


def test_sigkill_leaves_a_stale_lock_that_is_ignored_then_pruned(lockenv, tmp_path):
    a, _ = lockenv
    p = _child(tmp_path, "plain")
    p.kill()
    p.wait(timeout=10)
    assert a.exists()
    st = eval_lock.state()
    assert not st["live"] and st["stale"] and st["stale_holders"][0]["pid"] == p.pid
    assert eval_lock.live_reason() is None
    with eval_lock.hold("evals/campaign.py"):
        hs = _holders(a)
        assert [h["pid"] for h in hs] == [os.getpid()]      # the dead one pruned
    assert not a.exists()


def test_a_reused_pid_is_stale(lockenv):
    a, _ = lockenv
    a.parent.mkdir(parents=True)
    a.write_text(json.dumps({"v": 1, "holders": [
        {"pid": os.getpid(), "start": "not-when-this-process-started", "tool": "x"}]}))
    st = eval_lock.state()
    assert st["stale"] and not st["live"]


def test_two_holders_the_lock_stays_until_the_last_leaves(lockenv, tmp_path):
    a, _ = lockenv
    p = _child(tmp_path, "plain")
    try:
        with eval_lock.hold("evals/campaign.py"):
            assert sorted(h["pid"] for h in _holders(a)) == sorted([p.pid, os.getpid()])
        assert [h["pid"] for h in _holders(a)] == [p.pid]
        assert eval_lock.state()["live"]
    finally:
        p.terminate()
        p.wait(timeout=10)
    assert not a.exists()


def test_a_hand_written_lock_is_live_and_never_overwritten(lockenv, capsys):
    a, b = lockenv
    a.parent.mkdir(parents=True)
    a.write_text("")                       # `touch eval-arm.lock`
    st = eval_lock.state()
    assert st["live"] and st["hand"] and "hand-written" in st["reason"]
    with eval_lock.hold("evals/profile.py"):
        assert a.read_text() == ""         # left as it is
        assert _holders(b)[0]["pid"] == os.getpid()
    assert "could not write" in capsys.readouterr().err
    assert a.read_text() == "" and not b.exists()
    assert eval_lock.state()["live"]       # still: a person put it there


def test_state_always_reads_the_dens_own_run_dir(lockenv, tmp_path):
    run = tmp_path / "den-run"
    run.mkdir()
    assert eval_lock.state(str(run))["live"] is False
    (run / "eval-arm.lock").write_text("arm")
    assert eval_lock.state(str(run))["live"] is True


def test_cli_prints_the_state(lockenv, capsys):
    assert eval_lock.main([]) == 0
    assert capsys.readouterr().out.strip() == "none"
    with eval_lock.hold("evals/profile.py", "m"):
        eval_lock.main(["--json"])
        assert json.loads(capsys.readouterr().out)["live"] is True


def test_cli_check_exits_4_only_while_an_arm_holds_it(lockenv, tmp_path, capsys):
    # The exit code scripts/update.sh, engine-gate.sh and video.sh up branch on.
    assert eval_lock.main(["--check"]) == 0
    assert capsys.readouterr().out.strip() == "none"
    with eval_lock.hold("evals/campaign.py", "arm T2"):
        assert eval_lock.main(["--check"]) == eval_lock.CHECK_LIVE_RC == 4
        out = capsys.readouterr().out
        assert out.startswith("live: ") and "evals/campaign.py" in out and "arm T2" in out
    assert eval_lock.main(["--check"]) == 0          # released: free again
    capsys.readouterr()
    # A stale lock (its eval is gone) does not block, as for the den.
    a, _ = lockenv
    a.parent.mkdir(parents=True, exist_ok=True)
    a.write_text(json.dumps({"v": 1, "holders": [{"pid": 2 ** 22 + 12345, "start": "x", "tool": "t"}]}))
    assert eval_lock.main(["--check"]) == 0
    assert capsys.readouterr().out.startswith("stale: ")
    # The subprocess form the shell scripts use.
    p = subprocess.run([sys.executable, os.path.join(AGENTS, "eval_lock.py"), "--check"],
                       capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stdout + p.stderr
    a.write_text("")                                 # a hand-written lock: live
    p = subprocess.run([sys.executable, os.path.join(AGENTS, "eval_lock.py"), "--check"],
                       capture_output=True, text=True, timeout=30)
    assert p.returncode == 4 and p.stdout.startswith("live: "), p.stdout + p.stderr


# --- the eval tools hold it -------------------------------------------------------

def test_profile_holds_the_lock_around_the_measured_run(lockenv, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("_ob_profile_t", os.path.join(EVALS, "profile.py"))
    prof = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prof)
    seen = {}

    def fake_run_profile(a, run_eval):
        seen["state"] = eval_lock.state()
        return 0

    monkeypatch.setattr(prof, "run_profile", fake_run_profile)
    import run_eval
    monkeypatch.setattr(run_eval, "detect_model", lambda url: "unknown")
    monkeypatch.setattr(run_eval, "_install_signal_reaper", lambda: None)
    # profile.main exports OPENBEAST_EVAL_ENV_ERA; register it with monkeypatch
    # first so teardown removes it even when an assertion below fails (U084-15).
    monkeypatch.setenv("OPENBEAST_EVAL_ENV_ERA", "")
    monkeypatch.delenv("OPENBEAST_EVAL_ENV_ERA")
    before = signal.getsignal(signal.SIGTERM)
    rc = prof.main(["--model-name", "m", "--skip-preflight", "--base-url",
                    "http://127.0.0.1:9/v1", "--no-provision", "--budget-h", "1"])
    assert rc == 0
    st = seen["state"]
    assert st["live"] and st["holders"][0]["tool"] == "evals/profile.py"
    assert st["holders"][0]["pid"] == os.getpid()
    assert not lockenv[0].exists()
    assert signal.getsignal(signal.SIGTERM) == before


def test_campaign_holds_it_for_run_and_rerun_never_for_a_dry_run(lockenv, monkeypatch):
    import campaign
    seen = []

    def fake(a, camp):
        seen.append((a.cmd, eval_lock.state()["live"]))
        return 0

    monkeypatch.setattr(campaign, "cmd_run", fake)
    monkeypatch.setattr(campaign, "cmd_rerun_lost", fake)
    base = ["--model-name", "m", "--base-url", "http://127.0.0.1:9/v1"]
    assert campaign.main(["run"] + base) == 0
    assert campaign.main(["run", "--dry-run"] + base) == 0
    assert campaign.main(["rerun-lost", "--arm", "A"] + base) == 0
    assert seen == [("run", True), ("run", False), ("rerun-lost", True)]
    assert not lockenv[0].exists()


# Review 2026-12-15: under nohup the hold must not undo SIG_IGN for SIGHUP,
# or every child started during the hold dies on a terminal hangup.
def test_an_ignored_sighup_stays_ignored_for_children(lockenv, tmp_path):
    prog = tmp_path / "nohup_holder.py"
    prog.write_text(textwrap.dedent("""
        import signal, subprocess, sys
        sys.path.insert(0, {agents!r})
        import eval_lock
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        with eval_lock.hold("evals/profile.py", "nohup"):
            assert signal.getsignal(signal.SIGHUP) is signal.SIG_IGN
            out = subprocess.run([sys.executable, "-c",
                                  "import signal; print(int(signal.getsignal(signal.SIGHUP)))"],
                                 capture_output=True, text=True).stdout.strip()
        print(out)
    """).format(agents=AGENTS))
    r = subprocess.run([sys.executable, str(prog)], capture_output=True, text=True,
                       env=dict(os.environ), timeout=30)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == str(int(signal.SIG_IGN))


# Review 2026-12-15: pid 0 and negatives test a process GROUP with kill(),
# which always succeeds; such a record must never hold the lock forever.
@pytest.mark.parametrize("pid", [0, -1, -2, True, "0"])
def test_a_holder_with_a_pid_at_or_below_zero_is_never_alive(lockenv, pid):
    a, _ = lockenv
    a.parent.mkdir(parents=True)
    a.write_text(json.dumps({"v": 1, "holders": [{"pid": pid, "tool": "x"}]}))
    assert eval_lock.pid_alive(pid) is False
    st = eval_lock.state()
    assert not st["live"] and st["stale"]


# Review 2026-12-15: a campaign start never blocks on a stuck flock holder.
def test_a_held_flock_times_out_and_hold_only_warns(lockenv, monkeypatch, capsys):
    a, b = lockenv
    a.parent.mkdir(parents=True)
    fd = os.open(str(a.parent / ".eval-arm.lock.flock"), os.O_RDWR | os.O_CREAT, 0o600)
    child = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""
        import fcntl, os, time
        fd = os.open({str(a.parent / '.eval-arm.lock.flock')!r}, os.O_RDWR)
        fcntl.flock(fd, fcntl.LOCK_EX)
        print("held", flush=True)
        time.sleep(60)
        """)], stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "held"
        monkeypatch.setattr(eval_lock, "FLOCK_TIMEOUT_S", 0.3)
        t0 = time.monotonic()
        with eval_lock.hold("campaign", "arm") as h:
            assert time.monotonic() - t0 < 5
            assert str(a) not in h.held and str(b) in h.held
        assert "could not write" in capsys.readouterr().err
    finally:
        child.kill()
        child.wait()
        os.close(fd)


# Review 2026-12-25 (U005-8): a signal that lands while release() holds its
# own lock (atexit, hold()'s finally) must not deadlock the eval process.
def test_a_signal_inside_release_does_not_deadlock(lockenv):
    import threading
    a, b = lockenv
    h = eval_lock.Hold("evals/profile.py", "arm", paths=[str(a), str(b)])
    for p in h.paths:                       # acquire() without the handlers
        eval_lock._edit(p, lambda hs: hs + [h.rec])
        h.held.append(p)
    chained = []
    h._saved[signal.SIGTERM] = lambda signum, frame: chained.append(signum)

    def inside_release():
        with h._lock:                       # the main thread's critical section
            h._on_signal(signal.SIGTERM, None)

    t = threading.Thread(target=inside_release, daemon=True)
    t.start()
    t.join(timeout=10)
    assert not t.is_alive(), "the signal handler deadlocked on release()'s lock"
    assert chained == [signal.SIGTERM]
    assert not a.exists() and not b.exists()
    h.release()                             # a second release is a no-op
    assert h.held == []


def test_eval_markers_have_one_home():
    """den_api, chat_continue and the instinct client share one tuple
    (U004-10), so they never disagree about what an eval is."""
    import chat_continue
    import den_api
    from instinct import client
    assert eval_lock.EVAL_MARKERS == ("OPENBEAST_EVAL", "OPENBEAST_TASK_PATHS")
    for mod in (den_api, chat_continue, client):
        assert mod.EVAL_MARKERS is eval_lock.EVAL_MARKERS, mod.__name__
