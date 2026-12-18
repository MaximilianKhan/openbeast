#!/usr/bin/env python3
"""Best-of-k end to end, offline: the REAL agents/runner.py, spawned by the
REAL run_eval.run_agent, against a scripted OpenAI-compatible server
(tests/fakes/scripted_agent_engine.py). Three attempts that differ by seed:

  seed 1: a WRONG add (a * b) and a weak test that passes on it (add(2,2)==4)
  seed 2: a correct add and a test that the wrong one fails (add(2,3)==5)
  seed 3: writes nothing

Asserts: three attempts ran with three seeds; selection picked seed 2 by the
cross-execution score; the grader was never called during selection and is
called once, by the caller, on the restored winner; the oracle subcommand
grades every attempt afterwards without touching the selection.

Fixtures live under /tmp/bok-test-<hex> (never /tmp/eval_*: live evals use
those). Transcripts the runner writes to agents/logs are removed afterwards.
Run: uv run --no-project --with pytest --with openai python3 -m pytest tests/test_bestofk_e2e.py -q
"""
from __future__ import annotations

import json
import os
import re
import runpy
import secrets
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "evals", "xharness"))
sys.path.insert(0, os.path.join(ROOT, "tests", "fakes"))

pytest.importorskip("openai")

import bestofk
import run_eval
from scripted_agent_engine import ScriptedEngine


def _scripts(root: str) -> dict:
    hdr = f"import sys\nsys.path.insert(0, {root!r})\nfrom add import add\n"
    return {
        1: [("call", "write_file", {"path": f"{root}/add.py",
                                    "content": "def add(a, b):\n    return a * b\n"}),
            ("call", "write_file", {"path": f"{root}/test_a1.py",
                                    "content": hdr + "assert add(2, 2) == 4\nprint('ok')\n"}),
            ("call", "bash", {"command": f"cd {root} && python3 test_a1.py"}),
            ("call", "task_done", {"summary": "add written and tested"})],
        2: [("call", "write_file", {"path": f"{root}/add.py",
                                    "content": "def add(a, b):\n    return a + b\n"}),
            ("call", "write_file", {"path": f"{root}/test_a2.py",
                                    "content": hdr + "assert add(2, 3) == 5\nassert add(2, 2) == 4\n"
                                               "print('ok')\n"}),
            ("call", "bash", {"command": f"cd {root} && python3 test_a2.py"}),
            ("call", "task_done", {"summary": "add written and tested"})],
        3: [("call", "bash", {"command": "echo thinking"}),
            ("call", "task_done", {"summary": "gave up"})],
    }


@pytest.fixture
def unit(tmp_path, monkeypatch):
    root = f"/tmp/bok-test-{secrets.token_hex(4)}"
    task = {"id": "bok_toy_add", "name": "toy add", "difficulty": "easy",
            "setup": f"mkdir -p {root}",
            "task": f"Create {root}/add.py with a function add(a, b) that returns a + b.",
            "validation": "HIDDEN GRADER: add(7, 5) == 12",
            "cleanup": f"rm -rf {root}", "max_iter": 6}
    monkeypatch.setattr(bestofk, "PATH_RE", re.compile(r"/tmp/bok-test[\w\-./]*"))
    for k in ("OPENBEAST_AGENT_SEED", "OPENBEAST_TASK_PATHS", "OPENBEAST_BEAST_CHAT"):
        monkeypatch.delenv(k, raising=False)
    eng = ScriptedEngine(_scripts(root))
    before = bestofk._transcripts()
    yield task, root, eng, tmp_path
    eng.close()
    shutil.rmtree(root, ignore_errors=True)
    for p in bestofk._transcripts() - before:
        os.unlink(p)


def _read(path) -> str:
    with open(path) as f:
        return f.read()


def _jsonl(path) -> list[dict]:
    return [json.loads(x) for x in _read(path).splitlines()]


def _grader(calls: list):
    """A stand-in for run_eval.run_validation: the hidden case add(7, 5) == 12,
    graded on whatever is in the fixture."""
    def grade(task, timeout_scale=1.0):
        calls.append(task["id"])
        root = re.search(r"/tmp/bok-test-[0-9a-f]+", task["task"]).group(0)
        try:
            add = runpy.run_path(os.path.join(root, "add.py"))["add"]
            return add(7, 5) == 12, "OK" if add(7, 5) == 12 else "FAIL: add(7,5)"
        except Exception as e:     # noqa: BLE001
            return False, f"FAIL: {e}"
    return grade


def test_selection_picks_the_attempt_that_passes_the_others_tests(unit, monkeypatch):
    task, root, eng, tmp = unit
    calls: list = []
    monkeypatch.setattr(run_eval, "run_validation", _grader(calls))
    bok = bestofk.BestOfK(3, [1, 2, 3], str(tmp / "bok"), check_timeout=30, log=lambda *a: None)

    # process()'s order: cleanup, setup, agent (the wrapper), pre_validate, grade.
    run_eval.run_cleanup(task, log=lambda *a: None)
    assert run_eval.run_setup(task, log=lambda *a: None)
    res = bok.run_agent(task, eng.base_url, 6, timeout_scale=1.0, env_overlay={}, wall_s=120)

    assert calls == [], "the grader ran before or during selection"
    assert {s for s in eng.seeds_seen()} == {1, 2, 3}

    rows = _jsonl(bok.ledger)
    sel = next(r for r in rows if r["type"] == "selection")
    by = {a["idx"]: a for a in sel["attempts"]}
    assert by[0]["done"] and by[1]["done"] and by[2]["done"]
    assert by[0]["checks"] == [f"cd {root} && python3 test_a1.py"]
    assert by[1]["valid"] == [f"cd {root} && python3 test_a2.py"]
    assert not by[2]["dest_present"]
    assert sel["matrix"] == {"0->0": [1, 1], "0->1": [1, 1], "1->0": [0, 1], "1->1": [1, 1]}
    assert sel["winner"] == 1 and sel["decided_by"] == "own-test cross-execution score"
    assert sel["scores"] == {"0": 1.0, "1": 2.0, "2": 0.0}

    # the winner is what the fixture holds now; the caller grades it once
    with open(os.path.join(root, "add.py")) as f:
        assert "a + b" in f.read()
    assert not os.path.exists(os.path.join(root, "test_a1.py"))
    passed, _out = run_eval.run_validation(task)
    assert passed and calls == ["bok_toy_add"]
    # the row carries all three attempts' compute
    assert res["tokens"]["total"] == sum((a["tokens"] or {}).get("total", 0) for a in sel["attempts"])

    # oracle, post hoc: every attempt graded, the selection untouched
    monkeypatch.setattr(run_eval, "load_tasks", lambda ids=None: [task])
    led_before = _read(bok.ledger)
    assert bestofk.main(["oracle", "--ledger", str(tmp / "bok")]) == 0
    assert _read(bok.ledger) == led_before
    orc = _jsonl(tmp / "bok" / "oracle.jsonl")
    assert {(o["attempt"], o["passed"], o["selected"]) for o in orc} == {
        (0, False, False), (1, True, True), (2, False, False)}
    s = bestofk.summarize({sel["unit"]: sel}, {"bok_toy_add": {"passed": passed}}, orc)
    assert s["score_selected"] == 1 and s["oracle_pass_at_k"] == 1
    assert s["oracle_attempt_passes"] == [0, 1, 0] and s["selection_regret_units"] == []


def test_a_selector_that_reads_the_grader_fails_loudly(unit, monkeypatch):
    task, _root, eng, tmp = unit

    def peeking_executor(cmd, timeout):
        run_eval.run_validation(task)          # a bug that reaches for the grader
        return 0, ""

    bok = bestofk.BestOfK(2, [1, 2], str(tmp / "bok"), executor=peeking_executor,
                          check_timeout=30, log=lambda *a: None)
    run_eval.run_cleanup(task, log=lambda *a: None)
    assert run_eval.run_setup(task, log=lambda *a: None)
    with pytest.raises(bestofk.GraderPeek):
        bok.run_agent(task, eng.base_url, 6, timeout_scale=1.0, env_overlay={}, wall_s=120)
    # nothing was recorded as a selection
    rows = _jsonl(bok.ledger) if os.path.exists(bok.ledger) else []
    assert not [r for r in rows if r.get("type") == "selection"]
