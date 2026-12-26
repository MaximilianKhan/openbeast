#!/usr/bin/env python3
"""beast-den's eval interlock (owner decision D8), end to end with the
marker evals/profile.py and evals/campaign.py now write
(agents/eval_lock.py).

While an eval arm holds eval-arm.lock:
  * agent-type terminals (opencode, cli) are refused, through the routes
    AND through den.py (scripts/den.sh), which did not check before;
  * every den terminal refuses input, at lease and at input, through the
    routes and through den.py; shells still start, with a warning;
  * eval entry points stay refused in every recipe, lock or not.
A stale lock (its eval is gone) holds nothing back. Doctor's facts say
which it is.
"""

import json
import os
import subprocess
import sys
import textwrap

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "agents"))

import den  # noqa: E402
import eval_lock  # noqa: E402
from test_den_api import (FakeHolder, hdr, start_shell, take, typed,  # noqa: E402,F401
                          world)


def _cli_recipe(w, argv):
    recipes = w["rig"].run / "den-recipes.json"
    recipes.write_text(json.dumps({"cli": {"mycli": {"argv": argv}}}))
    os.chmod(recipes, 0o600)


def _hold_in_child(tmp_path):
    prog = tmp_path / "arm.py"
    prog.write_text(textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {os.path.join(ROOT, 'agents')!r})
        import eval_lock
        with eval_lock.hold("evals/profile.py", "slug"):
            print("held", flush=True)
            time.sleep(60)
    """))
    p = subprocess.Popen([sys.executable, str(prog)], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "held"
    return p


@pytest.fixture()
def lock_at_run(world, monkeypatch):
    """The marker paths the den reads: its run dir plus a host-wide one."""
    hostwide = world["tmp"] / "state" / "eval-arm.lock"
    monkeypatch.setenv("OPENBEAST_EVAL_LOCK",
                       f"{world['rig'].run / 'eval-arm.lock'}:{hostwide}")
    return world


def test_a_live_arm_refuses_agents_and_every_input_and_shells_warn(lock_at_run, tmp_path):
    w = lock_at_run
    c = w["rig"].client
    tid = start_shell(w)
    lease = take(w, tid).json()["lease"]
    assert typed(w, tid, b"ls\r", lease).status_code == 200
    _cli_recipe(w, ["sh"])
    arm = _hold_in_child(tmp_path)
    try:
        r = c.post("/api/den/terms", headers=hdr(w["den"]),
                   json={"recipe": "cli", "arg": "mycli", "cwd": str(w["work"]),
                         "dry_run": True})
        assert r.status_code == 409 and "evals/profile.py" in r.json()["detail"]
        r = c.post("/api/den/terms", headers=hdr(w["den"]),
                   json={"recipe": "shell", "cwd": str(w["work"]), "dry_run": True})
        assert r.status_code == 200 and "eval" in r.json()["warnings"][0]
        # Input to a writable shell is refused while the arm runs.
        before = list(w["holder"].sent)
        r = typed(w, tid, b"make bench\r", lease)
        assert r.status_code == 409 and "while an eval runs" in r.json()["detail"]
        r = take(w, tid)
        assert r.status_code == 409 and "while an eval runs" in r.json()["detail"]
        assert w["holder"].sent == before
        # A lease taken before the arm started keeps no resize either (C02-5).
        resized = list(w["holder"].resized)
        r = c.post(f"/api/den/terms/{tid}/resize",
                   headers=dict(hdr(w["den"]), **{"X-Den-Lease": lease}),
                   json={"cols": 100, "rows": 30})
        assert r.status_code == 409 and "while an eval runs" in r.json()["detail"]
        assert w["holder"].resized == resized
    finally:
        arm.terminate()
        arm.wait(timeout=10)
    # The arm ended: the lock is gone, input flows again.
    assert not (w["rig"].run / "eval-arm.lock").exists()
    lease = take(w, tid).json()["lease"]
    assert typed(w, tid, b"ls\r", lease).status_code == 200


def test_a_stale_lock_holds_nothing_back(lock_at_run, tmp_path):
    w = lock_at_run
    arm = _hold_in_child(tmp_path)
    arm.kill()                                  # SIGKILL: no chance to clean up
    arm.wait(timeout=10)
    assert (w["rig"].run / "eval-arm.lock").exists()
    assert eval_lock.state(str(w["rig"].run))["stale"]
    tid = start_shell(w)
    lease = take(w, tid).json()["lease"]
    assert typed(w, tid, b"ls\r", lease).status_code == 200
    _cli_recipe(w, ["sh"])
    r = w["rig"].client.post("/api/den/terms", headers=hdr(w["den"]),
                             json={"recipe": "cli", "arg": "mycli",
                                   "cwd": str(w["work"]), "dry_run": True})
    assert r.status_code == 200 and not r.json()["warnings"]


def test_den_py_itself_refuses_under_the_lock(lock_at_run, tmp_path):
    """scripts/den.sh never went through the routes' check: den.py now does."""
    w = lock_at_run
    d = w["api"].den
    _cli_recipe(w, ["sh"])
    tid = d.new("shell", cwd=str(w["work"]))["tid"]
    d.send_input(tid, b"x")
    arm = _hold_in_child(tmp_path)
    try:
        with pytest.raises(den.DenError, match="agent terminals wait"):
            d.new("cli", "mycli", cwd=str(w["work"]))
        with pytest.raises(den.DenError, match="no input while an eval runs"):
            d.send_input(tid, b"y")
        assert d.new("shell", cwd=str(w["work"]))["recipe"] == "shell"
    finally:
        arm.terminate()
        arm.wait(timeout=10)
    d.send_input(tid, b"z")


@pytest.mark.parametrize("entry", ["evals/profile.py", "evals/campaign.py",
                                   "evals/run_eval.py", "evals/benchmark_all.py"])
def test_eval_entry_points_stay_refused_lock_or_not(lock_at_run, tmp_path, entry):
    w = lock_at_run
    _cli_recipe(w, ["python3", os.path.join(ROOT, entry), "--help"])
    for held in (False, True):
        arm = _hold_in_child(tmp_path) if held else None
        try:
            r = w["rig"].client.post("/api/den/terms", headers=hdr(w["den"]),
                                     json={"recipe": "cli", "arg": "mycli",
                                           "cwd": str(w["work"]), "dry_run": True})
            assert r.status_code == 409, r.text
            assert "eval" in r.json()["detail"]
        finally:
            if arm:
                arm.terminate()
                arm.wait(timeout=10)


def _facts(repo, run, env):
    script = f'REPO_DIR="{repo}"; source "{repo}/scripts/lib/den_report.sh"; ob_den_facts'
    e = dict(os.environ, OPENBEAST_RUN_DIR=str(run), **env)
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=e).stdout
    return dict(l.split("=", 1) for l in out.splitlines() if "=" in l)


def test_doctor_facts_tell_live_stale_and_hand_written(tmp_path, monkeypatch):
    run = tmp_path / "run"
    run.mkdir()
    env = {"OPENBEAST_EVAL_LOCK": str(run / "eval-arm.lock")}
    monkeypatch.setenv("OPENBEAST_EVAL_LOCK", env["OPENBEAST_EVAL_LOCK"])
    arm = _hold_in_child(tmp_path)
    try:
        f = _facts(ROOT, run, env)
        assert f["eval_lock"] == "1" and "evals/profile.py" in f["eval_lock_why"]
    finally:
        arm.terminate()
        arm.wait(timeout=10)
    f = _facts(ROOT, run, env)
    assert f["eval_lock"] == "0" and f["eval_lock_stale"] == "0"
    (run / "eval-arm.lock").write_text(json.dumps(
        {"v": 1, "holders": [{"pid": 2 ** 22 + 7, "start": "x", "tool": "evals/profile.py"}]}))
    f = _facts(ROOT, run, env)
    assert f["eval_lock"] == "0" and f["eval_lock_stale"] == "1"
    (run / "eval-arm.lock").write_text("")
    f = _facts(ROOT, run, env)
    assert f["eval_lock"] == "1" and "hand-written" in f["eval_lock_why"]
