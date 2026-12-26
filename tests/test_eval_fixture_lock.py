"""Two harness processes on one host must not share a /tmp/eval_* fixture
root at the same time (review 1116).

Within one run_eval the units of a base share their fixture dir one after
another, but nothing serialised two processes: prove_task beside a
campaign, or two provers of one family, wiped each other's files
mid-validation, and the "missing biquad.py" FAILs looked like model
failures and were banked. run_eval.fixture_lock now holds an flock per
fixture root for each unit's whole lifecycle, in run_eval and in
prove_task's arms. No model, no server.
"""
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))
sys.path.insert(0, str(ROOT / "agents"))

import run_eval  # noqa: E402


@pytest.fixture(autouse=True)
def _private_lock_dir(tmp_path, monkeypatch):
    # every test (and the holder processes it starts) locks in its own dir
    monkeypatch.setenv("OPENBEAST_FIXTURE_LOCK_DIR", str(tmp_path / "locks"))


TASK = {"id": "lk_a", "setup": "mkdir -p /tmp/eval_lk_test_a && mkdir -p /tmp/eval_lk_test_b/x",
        "validation": {"type": "bash", "script": "test -f /tmp/eval_lk_test_a/s.py"}}

HOLDER = textwrap.dedent('''
    import sys, time
    sys.path.insert(0, {evals!r}); sys.path.insert(0, {agents!r})
    import run_eval
    with run_eval.fixture_lock({task!r}):
        print("held", flush=True)
        time.sleep(1.5)
''')


def test_fixture_roots_are_the_first_component_under_tmp():
    assert run_eval.fixture_roots(TASK) == ["/tmp/eval_lk_test_a", "/tmp/eval_lk_test_b"]
    assert run_eval.fixture_roots({"id": "none", "setup": "true"}) == []


def test_a_second_process_waits_for_the_fixture_root():
    src = HOLDER.format(evals=str(ROOT / "evals"), agents=str(ROOT / "agents"), task=TASK)
    holder = subprocess.Popen([sys.executable, "-c", src], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        said = []
        t0 = time.monotonic()
        with run_eval.fixture_lock(TASK, log=said.append):
            waited = time.monotonic() - t0
        assert waited >= 0.8, waited
        assert any("Waiting for fixture /tmp/eval_lk_test_a" in s and str(holder.pid) in s
                   for s in said), said
    finally:
        holder.kill()
        holder.wait()
    # uncontended: no wait, no message; a task without fixtures locks nothing
    said = []
    with run_eval.fixture_lock(TASK, log=said.append) as lk:
        assert lk.held == ["/tmp/eval_lk_test_a", "/tmp/eval_lk_test_b"]
    assert said == []
    with run_eval.fixture_lock({"id": "x", "setup": "true"}) as lk:
        assert lk.held == []


def test_the_lock_dies_with_its_holder():
    src = HOLDER.format(evals=str(ROOT / "evals"), agents=str(ROOT / "agents"), task=TASK)
    holder = subprocess.Popen([sys.executable, "-c", src], stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline().strip() == "held"
    holder.kill()
    holder.wait()
    said = []        # no wait loop: a dead holder's flock is gone (no wall bound)
    with run_eval.fixture_lock(TASK, wait=False, log=said.append):
        pass
    assert said == []


def test_threads_of_one_process_are_serialised_too():
    """Two units of different bases naming one root, under --jobs."""
    order = []
    entered = threading.Event()

    def first():
        with run_eval.fixture_lock(TASK, log=lambda *_: None):
            entered.set()
            time.sleep(0.5)
            order.append("first-out")

    th = threading.Thread(target=first)
    th.start()
    entered.wait(5)
    with run_eval.fixture_lock({"id": "lk_b", "setup": "mkdir -p /tmp/eval_lk_test_a"},
                               log=lambda *_: None):
        order.append("second-in")
    th.join()
    assert order == ["first-out", "second-in"]


def test_an_unsafe_lock_dir_degrades_with_a_warning(monkeypatch):
    def bad():
        raise OSError("/x/fixture-locks is not a private dir of ours")
    monkeypatch.setattr(run_eval, "_fixture_lock_dir", bad)
    said = []
    with run_eval.fixture_lock(TASK, log=said.append):
        pass
    assert said and "WARNING: no fixture lock" in said[0]


def test_lock_dir_is_private():
    d = run_eval._fixture_lock_dir()
    st = os.lstat(d)
    assert st.st_uid == os.getuid() and not (st.st_mode & 0o077)


def test_fixture_lock_refuses_a_second_process_and_is_reentrant(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENBEAST_FIXTURE_LOCK_DIR", str(tmp_path / "locks"))
    task = {"setup": "mkdir -p /tmp/eval_locktest_1116 /tmp/eval_locktest_1116b",
            "validation": {"script": "ls /tmp/eval_locktest_1116"}}
    assert run_eval.fixture_roots(task) == ["/tmp/eval_locktest_1116", "/tmp/eval_locktest_1116b"]
    holder = textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {str(ROOT / 'evals')!r}); sys.path.insert(0, {str(ROOT / 'agents')!r})
        import run_eval
        with run_eval.fixture_lock({task!r}, wait=False):
            print("held", flush=True)
            time.sleep(30)
    """)
    p = subprocess.Popen([sys.executable, "-c", holder], stdout=subprocess.PIPE, text=True,
                         env=dict(os.environ))
    try:
        assert p.stdout.readline().strip() == "held"
        with pytest.raises(run_eval.FixtureBusy, match=f"pid {p.pid}"):  # noqa: SIM117
            with run_eval.fixture_lock(task, wait=False):
                pass
        assert not run_eval._FIXTURE_LOCKS.get("/tmp/eval_locktest_1116", [None, 0])[1]
    finally:
        p.kill()
        p.wait()
    # the kernel dropped the dead holder's lock; re-entrant within a thread
    with run_eval.fixture_lock(task, wait=False):  # noqa: SIM117  (re-entry is the point)
        with run_eval.fixture_lock(task, wait=False), \
                run_eval.fixture_lock({"setup": "x /tmp/eval_locktest_1116"}, wait=False):
            pass
    assert run_eval._FIXTURE_LOCKS["/tmp/eval_locktest_1116"][1] == 0


def test_the_suite_locks_in_a_private_temp_dir_not_the_live_one():
    """conftest points the session's lock dir away from ~/.cache, so the lock
    tests never create or hold files a live sweep uses (review U084-5)."""
    import conftest
    assert os.environ["OPENBEAST_FIXTURE_LOCK_DIR"] != conftest.REAL_FIXTURE_LOCK_DIR
    assert "OPENBEAST_FIXTURE_LOCK_DIR" in conftest.SUITE_ENV_KEYS


HOLD_IN = textwrap.dedent('''
    import os, sys, time
    sys.path.insert(0, {evals!r}); sys.path.insert(0, {agents!r})
    os.environ["OPENBEAST_FIXTURE_LOCK_DIR"] = {lock_dir!r}
    import run_eval
    with run_eval.fixture_lock({task!r}):
        print("held", flush=True)
        time.sleep(30)
''')


def _hold(task, lock_dir):
    src = HOLD_IN.format(evals=str(ROOT / "evals"), agents=str(ROOT / "agents"),
                         lock_dir=str(lock_dir), task=task)
    p = subprocess.Popen([sys.executable, "-c", src], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "held"
    return p


def test_live_fixture_skips_while_a_live_unit_holds_the_real_lock(tmp_path, monkeypatch):
    """Tests that run a real unit's setup/cleanup take the lock in the REAL
    dir (the one a sweep holds) and are skipped, never rm -rf, while a unit
    on this host has it (review U084-1)."""
    import conftest
    real = tmp_path / "real-locks"
    real.mkdir(mode=0o700)
    monkeypatch.setattr(conftest, "REAL_FIXTURE_LOCK_DIR", str(real))
    session_dir = os.environ["OPENBEAST_FIXTURE_LOCK_DIR"]
    p = _hold(TASK, real)
    try:
        with pytest.raises(pytest.skip.Exception, match="a live unit holds the fixture"):
            with conftest.live_fixture(run_eval, TASK):
                raise AssertionError("ran under a live unit")
        assert os.environ["OPENBEAST_FIXTURE_LOCK_DIR"] == session_dir
        # the session dir is a different lock: a plain fixture_lock there gets in
        with run_eval.fixture_lock(TASK, wait=False):
            pass
    finally:
        p.kill()
        p.wait()
    with conftest.live_fixture(run_eval, TASK) as lk:      # free again: it runs
        assert lk.held == ["/tmp/eval_lk_test_a", "/tmp/eval_lk_test_b"]
    assert os.environ["OPENBEAST_FIXTURE_LOCK_DIR"] == session_dir


def test_the_variant_audit_reports_busy_and_leaves_a_live_fixture_alone(tmp_path, monkeypatch):
    """tests/audit_variants.py ran cleanup (rm -rf /tmp/eval_*) with no lock,
    so it could delete a live unit's fixture mid-validation (review U077-1).
    It now refuses with [BUSY], which counts as not passed."""
    import importlib
    monkeypatch.syspath_prepend(str(ROOT / "tests"))
    av = importlib.import_module("audit_variants")
    root = f"/tmp/eval_lk_audit_{os.getpid()}"
    task = {"id": "31_is_power_of_two_zz", "language": "python",
            "setup": f"mkdir -p {root}", "cleanup": f"rm -rf {root}",
            "validation": {"type": "bash", "script": f"test -f {root}/pow2.py"}}
    monkeypatch.setattr(av, "load_tasks", lambda ids: [dict(task)])
    monkeypatch.setitem(av.LEGACY_TARGETS, "31_is_power_of_two", ("pow2", root))
    os.makedirs(root, exist_ok=True)
    live = os.path.join(root, "live_unit_file")
    Path(live).write_text("a live unit's solution\n")
    p = _hold(task, os.environ["OPENBEAST_FIXTURE_LOCK_DIR"])
    try:
        bad = av.audit(["31_is_power_of_two"])
        assert len(bad) == 1 and bad[0].startswith("[BUSY] 31_is_power_of_two_zz"), bad
        assert f"pid {p.pid}" in bad[0]
        assert os.path.exists(live), "the audit deleted a fixture a live unit holds"
    finally:
        p.kill()
        p.wait()
        import shutil
        shutil.rmtree(root, ignore_errors=True)
    # free: the same unit runs (and passes: the reference lands at the dest)
    assert av.audit(["31_is_power_of_two"]) == []
    assert not os.path.exists(root)
