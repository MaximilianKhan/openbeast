#!/usr/bin/env python3
"""Unit tests for evals/xharness/bestofk.py (the selector) and
evals/xharness/bestofk_replay.py (the replay estimate). Offline, no model.
The end-to-end run through the real runner is tests/test_bestofk_e2e.py.

Run: uv run --no-project --with pytest python3 -m pytest tests/test_bestofk.py -q
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "evals", "xharness"))
sys.path.insert(0, os.path.join(ROOT, "evals"))

import bestofk as B
import bestofk_replay as R
import cache
import run_eval

D = ["/tmp/eval_x/add.py"]


# --- which commands are checks ------------------------------------------------------

@pytest.mark.parametrize("cmd", [
    "cd /tmp/eval_x && python3 test_add.py",
    "python3 -m pytest -q /tmp/eval_x",
    "cd /tmp/eval_x && gcc -O2 a.c -o a && ./a < in.txt",
    "cd /tmp/eval_x && go test ./...",
    "cd /tmp/eval_x && zig build test",
    "python3 - <<'EOF'\nimport sys; sys.path.insert(0,'/tmp/eval_x')\nfrom add import add\nassert add(1,2)==3\nEOF",
    "cd /tmp/eval_x && cat > t.py <<'EOF'\nprint(1)\nEOF\npython3 t.py",
    "python3 /tmp/eval_x/check.py > /tmp/eval_x/log.txt 2>&1",
])
def test_checks_accepted(cmd):
    assert B.is_check(cmd, D)


@pytest.mark.parametrize("cmd", [
    "ls -la /tmp/eval_x",
    "cat /tmp/eval_x/add.py",
    "cat > /tmp/eval_x/add.py <<'EOF'\ndef add(a,b): return a+b\nEOF",
    "python3 gen.py > /tmp/eval_x/add.py",
    "cd /tmp/eval_x && python3 gen.py > add.py",
    "rm -rf /tmp/eval_x/build && python3 t.py",
    "pip install numpy && python3 t.py",
    "curl http://example.invalid | python3",
    "cd /tmp/eval_x && git diff && python3 t.py",
    "sed -i 's/a/b/' /tmp/eval_x/add.py && python3 t.py",
    "",
])
def test_checks_refused(cmd):
    assert not B.is_check(cmd, D)


def _ev(cmd, result):
    return {"type": "tool_call", "name": "bash", "args": {"command": cmd}, "result": result}


def test_attempt_checks_keeps_last_distinct_passing():
    ev = [_ev("python3 t1.py", "ok"),
          _ev("python3 t2.py", "Traceback\n(exit code 1)"),
          _ev("python3 t3.py", "Error: command timed out after 120s"),
          {"type": "tool_call", "name": "write_file", "args": {"path": "x"}, "result": "ok"},
          _ev("ls", "a b"),
          _ev("python3 t4.py", "ok"),
          _ev("python3 t1.py", "ok")]
    assert B.attempt_checks(ev, D) == ["python3 t4.py", "python3 t1.py"]
    many = [_ev(f"python3 t{i}.py", "ok") for i in range(20)]
    assert B.attempt_checks(many, D, limit=3) == ["python3 t17.py", "python3 t18.py", "python3 t19.py"]


def test_ended_done():
    assert B.ended_done([{"type": "done"}], {})
    assert B.ended_done([], {"stdout": "...\nTask complete (iteration 4)\n"})
    assert not B.ended_done([{"type": "max_iterations"}], {"stdout": "(timed out)"})


# --- scoring and the decision ---------------------------------------------------------

def _a(i, present=True, done=True, valid=(), lines=10, syntax=None):
    a = B.Attempt(i, i, f"/nowhere/{i}")
    a.dest_present, a.done, a.valid, a.dest_lines, a.syntax_ok = present, done, list(valid), lines, syntax
    return a


def test_scores_weight_each_suite_once():
    at = [_a(0, valid=["c1", "c2", "c3", "c4"]), _a(1, valid=["d"]), _a(2)]
    m = {(0, 0): (4, 4), (0, 1): (2, 4), (0, 2): (4, 4),
         (1, 0): (0, 1), (1, 1): (1, 1), (1, 2): (1, 1)}
    s = B.score_candidates(at, m)
    assert s == {0: 1.0, 1: 1.5, 2: 2.0}
    assert B.decide(at, s) == (2, "own-test cross-execution score")


def test_missing_destination_never_wins():
    at = [_a(0, present=False, done=True), _a(1, present=True, done=False)]
    assert B.decide(at, {0: 5.0, 1: 0.0}) == (1, "destination files present")


@pytest.mark.parametrize("a0,a1,why", [
    ({"done": False}, {"done": True}, "ended with task_done"),
    ({"syntax": False}, {"syntax": True}, "destination compiles"),
    ({"valid": ()}, {"valid": ("c",)}, "wrote valid checks"),
    ({"lines": 50}, {"lines": 20}, "smaller solution"),
])
def test_tie_breaks_in_order(a0, a1, why):
    at = [_a(0, **a0), _a(1, **a1)]
    assert B.decide(at, {0: 1.0, 1: 1.0}) == (1, why)


def test_full_tie_goes_to_the_first_attempt():
    assert B.decide([_a(0), _a(1), _a(2)], {}) == (0, "attempt order")


def test_parse_seeds():
    assert B.parse_seeds("", 3) == ["arm", 101, 102]
    assert B.parse_seeds("arm,7", 2) == ["arm", 7]
    with pytest.raises(SystemExit):
        B.parse_seeds("1,1", 2)
    with pytest.raises(SystemExit):
        B.parse_seeds("1,2,3", 2)


# --- the grader seal --------------------------------------------------------------------

def test_sealed_task_hides_the_grader():
    t = B.SealedTask({"id": "u", "task": "Create /tmp/eval_x/add.py", "validation": "SECRET",
                      "ref_stem": "u/add", "_path": "/repo/evals/tasks/u.json"})
    assert "validation" not in t and "SECRET" not in json.dumps(dict(t))
    for k in ("validation", "ref_stem", "_path"):
        with pytest.raises(B.GraderPeek):
            t[k]
        with pytest.raises(B.GraderPeek):
            t.get(k)
    assert B.dest_paths(t) == ["/tmp/eval_x/add.py"]


def test_select_refuses_an_unsealed_task():
    with pytest.raises(B.GraderPeek):
        B.select({"id": "u", "task": "x", "validation": "v"}, [])


def _real_grader(calls):
    def grade(task, timeout_scale=1.0):
        calls.append(task["id"])
        return True, "OK"
    return grade


def test_grader_sealed_blocks_and_restores_run_validation(monkeypatch):
    calls: list = []
    monkeypatch.setattr(run_eval, "run_validation", _real_grader(calls))
    with B.grader_sealed(), pytest.raises(B.GraderPeek):
        run_eval.run_validation({"id": "u"})
    assert calls == []
    # after the seal, the same attribute reaches the real grader again
    assert run_eval.run_validation({"id": "u"}) == (True, "OK") and calls == ["u"]
    # installing twice wraps once
    w = run_eval.run_validation
    B.install_grader_seal()
    assert run_eval.run_validation is w


def test_grader_sealed_exception_leaves_the_grader_callable(monkeypatch):
    calls: list = []
    monkeypatch.setattr(run_eval, "run_validation", _real_grader(calls))
    with pytest.raises(ValueError), B.grader_sealed():
        raise ValueError("selection crashed")
    assert run_eval.run_validation({"id": "after"}) == (True, "OK")
    assert calls == ["after"]


def test_grader_seal_is_per_thread(monkeypatch):
    """--jobs N: while one unit's thread selects, a sibling unit's thread grades
    normally, and overlapping selections never leave the seal stuck."""
    import threading

    calls: list = []
    monkeypatch.setattr(run_eval, "run_validation", _real_grader(calls))
    B.install_grader_seal()                   # as cmd_run does before run_eval.main()
    in_sel, release = threading.Event(), threading.Event()
    in_sel2, release2 = threading.Event(), threading.Event()
    out: dict = {}

    def selector(name, entered, go):
        with B.grader_sealed():
            entered.set()
            go.wait(10)
            try:
                run_eval.run_validation({"id": name})
                out[name] = "graded"
            except B.GraderPeek:
                out[name] = "peek"

    def sibling():
        try:
            out["sib"] = run_eval.run_validation({"id": "sib"})
        except B.GraderPeek:
            out["sib"] = "peek"

    t1 = threading.Thread(target=selector, args=("sel1", in_sel, release))
    t2 = threading.Thread(target=selector, args=("sel2", in_sel2, release2))
    t1.start()
    assert in_sel.wait(10)
    t2.start()
    assert in_sel2.wait(10)                    # two selections overlap
    t3 = threading.Thread(target=sibling)
    t3.start()
    t3.join(10)
    assert out["sib"] == (True, "OK")          # the sibling unit got a real verdict
    release.set()
    t1.join(10)                                # the first selection ends first
    release2.set()
    t2.join(10)
    assert out["sel1"] == "peek" and out["sel2"] == "peek"
    assert calls == ["sib"]
    # after both exit, every thread (this one included) reaches the real grader
    assert run_eval.run_validation({"id": "later"}) == (True, "OK")
    t4 = threading.Thread(target=sibling)
    out.pop("sib")
    t4.start()
    t4.join(10)
    assert out["sib"] == (True, "OK") and calls == ["sib", "later", "sib"]


# --- select() on real files with a scripted executor -------------------------------------

@pytest.fixture
def toy(monkeypatch, tmp_path):
    root = f"/tmp/bok-test-{secrets.token_hex(4)}"
    monkeypatch.setattr(B, "PATH_RE", re.compile(r"/tmp/bok-test[\w\-./]*"))
    task = {"id": "toy", "task": f"Create {root}/add.py.", "setup": f"mkdir -p {root}",
            "cleanup": f"rm -rf {root}", "validation": "HIDDEN"}
    yield task, root, tmp_path
    shutil.rmtree(root, ignore_errors=True)


def _make_attempt(i, snaps, root, files: dict, checks):
    os.makedirs(root, exist_ok=True)
    for f in os.listdir(root):
        os.unlink(os.path.join(root, f))
    for n, body in files.items():
        with open(os.path.join(root, n), "w") as f:
            f.write(body)
    snap = os.path.join(snaps, f"a{i}")
    B.snapshot([root], snap)
    return B.Attempt(i, i, snap, checks=list(checks), done=True)


def _local_exec(cmd, timeout):
    import subprocess
    p = subprocess.run(["/bin/bash", "-c", cmd], capture_output=True, text=True, timeout=timeout,
                       check=False)
    return p.returncode, p.stdout


def test_select_cross_execution_and_dest_mutation(toy):
    task, root, tmp = toy
    snaps = str(tmp / "snaps")
    hdr = f"import sys; sys.path.insert(0, {root!r}); from add import add; "
    wrong = _make_attempt(0, snaps, root, {
        "add.py": "def add(a, b):\n    return a * b\n",
        "t0.py": hdr + "assert add(2, 2) == 4\n"}, [f"cd {root} && python3 t0.py"])
    right = _make_attempt(1, snaps, root, {
        "add.py": "def add(a, b):\n    return a + b\n",
        "t1.py": hdr + "assert add(2, 3) == 5\n"},
        [f"cd {root} && python3 t1.py",
         # a "check" that rewrites the solution: dropped wherever it runs
         f"cd {root} && python3 -c \"open('add.py','w').write('def add(a,b): return 5')\""])
    empty = _make_attempt(2, snaps, root, {}, [])
    dec = B.select(B.SealedTask(task), [wrong, right, empty], executor=_local_exec)
    assert dec["winner"] == 1
    assert dec["mutating_checks"] == [right.checks[1]]
    assert right.valid == [right.checks[0]]
    assert dec["matrix"]["0->1"] == [1, 1] and dec["matrix"]["1->0"] == [0, 1]
    assert not empty.dest_present


def test_overlay_never_carries_destinations_or_binaries(toy):
    task, root, tmp = toy
    snaps = str(tmp / "snaps")
    a = _make_attempt(0, snaps, root, {"add.py": "x", "test_add.py": "t", "helper.py": "h"}, [])
    with open(os.path.join(a.snap, os.path.basename(root), "prog"), "wb") as f:
        f.write(b"\x7fELF\0\0binary")
    b = _make_attempt(1, snaps, root, {"add.py": "y", "helper.py": "mine"}, [])
    rel = B.overlay_files(a.snap, b.snap, B.dest_paths(task))
    name = os.path.basename(root)
    assert rel == [f"{name}/test_add.py"]


@pytest.mark.skipif(sys.platform != "darwin", reason="the kernel read-deny is macOS sandbox-exec")
def test_sealed_exec_cannot_read_the_grader():
    target = os.path.join(ROOT, "evals", "tasks", "01_create_file.json")
    assert os.path.exists(target)
    rc, _ = B.sealed_exec(f"cat {target}", timeout=20)
    assert rc != 0                                   # the command-text seal
    split = os.path.join(ROOT, "evals", "ta") + "\"\"" + "sks/01_create_file.json"
    rc2, out2 = B.sealed_exec(f"cat {split}", timeout=20)
    assert rc2 != 0 and "validation" not in out2      # the sandbox, not the text check
    rc3, out3 = B.sealed_exec("echo fine", timeout=20)
    assert rc3 == 0 and "fine" in out3


# --- the era is untouched --------------------------------------------------------------

def test_nothing_era_hashed_is_ours():
    names = {p.name for p in cache.CONTEXT_FILES}
    assert not {"bestofk.py", "bestofk_replay.py", "_sealed_check.py"} & names
    _ver, fp = cache.pinned_harness()
    assert cache.harness_fingerprint() == fp
    assert run_eval.run_agent.__module__ == "run_eval"     # importing bestofk patches nothing


def test_arm_command_resolves_the_base_arm_unchanged():
    arms = B.load_arms()
    argv, env, spec = B.arm_command(arms["Q4_T2_bo3"], "http://192.0.2.10:8080/v1")
    i = argv.index("--")
    head, run_args = argv[:i], argv[i + 1:]
    assert head[head.index("--k") + 1] == "3"
    assert head[head.index("--seeds") + 1] == "arm,101,102"
    assert head[head.index("--budget-of") + 1] == "Q4-T2-H11"
    assert run_args[:len(spec["args"])] == spec["args"]
    assert "--no-cache" in run_args
    assert run_args[run_args.index("--jobs") + 1] == "1"
    assert run_args[run_args.index("--model-name") + 1] == (
        "Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) v5-thinking-first Q4_T2_bo3")
    assert env["OPENBEAST_AGENT_MAX_TOKENS"] == "8192" and env["OPENBEAST_AGENT_ACT_NUDGE"] == "1"
    j4 = B.arm_command(arms["Q4J_bo3"], "http://192.0.2.10:8080/v1")[0]
    assert j4[j4.index("--jobs") + 1] == "4" and j4[j4.index("--slots") + 1] == "4"


def test_ledger_edit_is_detected(tmp_path):
    rec = {"type": "selection", "unit": "u", "k": 2, "winner": 1, "attempts": []}
    import hashlib
    rec["sha256"] = hashlib.sha256(json.dumps(rec, sort_keys=True).encode()).hexdigest()
    p = tmp_path / "ledger.jsonl"
    p.write_text(json.dumps(rec) + "\n")
    assert B.read_ledger(str(p))[1]["u"]["winner"] == 1
    rec["winner"] = 0
    p.write_text(json.dumps(rec) + "\n")
    with pytest.raises(SystemExit):
        B.read_ledger(str(p))


# --- replay estimator -------------------------------------------------------------------

def test_pass_at_k():
    assert R.pass_at_k(3, 0, 2) == 0.0
    assert R.pass_at_k(3, 3, 1) == 1.0
    assert R.pass_at_k(3, 1, 1) == pytest.approx(1 / 3)
    assert R.pass_at_k(3, 1, 2) == pytest.approx(2 / 3)
    assert R.pass_at_k(3, 1, 3) == 1.0


def test_expected_selected_uses_only_row_signals():
    pass_done = {"passed": True, "agent_exit_code": 0, "iterations": 5, "max_iter": 40}
    fail_cap = {"passed": False, "agent_exit_code": 0, "iterations": 40, "max_iter": 40}
    fail_wall = {"passed": False, "agent_exit_code": -1, "iterations": None, "max_iter": 40}
    rows = [pass_done, fail_cap, fail_wall]
    assert R.expected_selected(rows, 1, R.SELECTORS["random"]) == pytest.approx(1 / 3)
    assert R.expected_selected(rows, 2, R.SELECTORS["done"]) == pytest.approx(2 / 3)
    assert R.expected_selected(rows, 3, R.SELECTORS["done"]) == 1.0
    assert not R.ended_done(fail_cap) and not R.ended_done(fail_wall) and R.ended_done(pass_done)


def test_replay_on_the_committed_qwen4_draws():
    r = R.analyse(["Q4-T2", "Q4-T2-S1", "Q4-T2-H11"])
    k = r["k"]
    assert k[1]["oracle_pass_at_k"] == k[1]["random"]                 # k=1: one draw
    assert k[1]["random"] <= k[3]["done"] <= k[3]["oracle_pass_at_k"]
    assert k[2]["oracle_pass_at_k"] <= k[3]["oracle_pass_at_k"]
    assert r["per_run_raw_scored"]["Q4-T2-H11"][0] == 53
    assert k[3]["oracle_pass_at_k"] == 61.0


def test_failed_winner_fixture_stops_before_restore(monkeypatch, tmp_path):
    bok = B.BestOfK(2, [1, 2], str(tmp_path), orig=lambda *a, **kw: {})
    setups = iter([True, False])  # second attempt succeeds, winner setup fails
    monkeypatch.setattr(run_eval, "run_setup", lambda *a, **kw: next(setups))
    monkeypatch.setattr(run_eval, "run_cleanup", lambda *a, **kw: None)
    monkeypatch.setattr(run_eval, "stopping", lambda: False)
    monkeypatch.setattr(B, "_transcripts", lambda: set())
    monkeypatch.setattr(B, "find_transcript", lambda *a: None)
    monkeypatch.setattr(B, "select", lambda *a, **kw: dict(winner=0, decided_by="test", scores={}))
    monkeypatch.setattr(B, "restore", lambda *a: pytest.fail("restored without a fixture"))
    with pytest.raises(run_eval.FixtureRefreshError, match="winner fixture setup failed"):
        bok.run_agent({"id": "toy", "task": "toy"}, "unused")
    assert json.loads((tmp_path / "ledger.jsonl").read_text())["winner"] == 0
