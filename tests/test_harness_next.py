#!/usr/bin/env python3
"""Unit tests for the next-era helpers (agents/harness_next/) and their replay.

Pure tests: no engine, no network, no /tmp/eval_* paths (the helpers are fed
strings and event tuples; the one runner test uses a scripted fake client in
pytest's tmp_path, as tests/test_runner_task_done.py does).
Run: python3 -m pytest tests/test_harness_next.py -q
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "agents"), str(ROOT / "evals"), str(ROOT / "evals" / "audit")]

from harness_next import draft as D  # noqa: E402
from harness_next import overwrite as O  # noqa: E402
from harness_next import stall as S  # noqa: E402
from harness_next import textcall as TC  # noqa: E402
from harness_next import turn_hint as TH  # noqa: E402

W = "/tmp/eval_x"


# ------------------------------------------------------------------ stall

def _feed(det, calls):
    fires = []
    for c in calls:
        fires += det.observe_reply(1)
        fires += det.observe_call(*c)
    return fires


def test_renamed_test_files_with_the_same_result_fire():
    # 183_heston on Qwen4: test2.py ... test35.py, the same failing output each time.
    out = "price 10.4506 expected 10.4573\nMISMATCH\n(exit code 1)"
    calls = []
    for i in range(2, 12):
        calls.append(("write_file", {"path": f"{W}/test{i}.py", "content": f"# try {i}\n"},
                      f"Wrote 9 bytes to /private{W}/test{i}.py"))
        calls.append(("bash", {"command": f"cd {W} && python3 test{i}.py"}, out))
    det = S.StallDetector()
    fires = _feed(det, calls)
    pats = [f.pattern for f in fires]
    assert "same_result" in pats and "error_repeat" in pats and "file_churn" in pats
    first_same = next(f for f in fires if f.pattern == "same_result")
    assert first_same.reply_index == 8          # the 4th run (replies alternate write/run)
    churn = next(f for f in fires if f.pattern == "file_churn")
    assert churn.count == 8 and "numbered scratch files" in churn.message


def test_the_runner_repeat_guard_would_not_see_that_loop():
    # The current guard keys on (call args, result) three times IN A ROW; the
    # command text differs every time, so it never matches.
    import runner  # noqa: PLC0415
    keys = {runner._call_key("bash", {"command": f"python3 test{i}.py"}) for i in range(2, 6)}
    assert len(keys) == 4


def test_a_fix_loop_with_changing_errors_does_not_fire():
    det = S.StallDetector()
    calls = []
    for i in range(10):
        calls.append(("edit_file", {"path": f"{W}/sol.py", "old_string": "a", "new_string": "b"},
                      f"Edited {W}/sol.py at line {i}"))
        calls.append(("bash", {"command": f"cd {W} && python3 sol.py < in.txt"},
                      f"Traceback (most recent call last):\nValueError: case {i} wrong\n(exit code 1)"))
    assert [f for f in _feed(det, calls) if f.pattern != "monologue"] == []


def test_ab_pingpong_fires_at_six():
    det = S.StallDetector(cfg=S.StallConfig(patterns=frozenset({"ab_pingpong"})))
    a = ("bash", {"command": "make"}, "built")
    b = ("bash", {"command": "./run"}, "result 3 BUG")
    fires = _feed(det, [a, b, a, b, a, b])
    assert [f.pattern for f in fires] == ["ab_pingpong"]
    assert fires[0].call_index == 6


def test_heredoc_writes_and_acknowledgements_are_not_observations():
    det = S.StallDetector(cfg=S.StallConfig(patterns=frozenset({"same_result"})))
    calls = [("bash", {"command": f"cd {W} && cat > part{i}.go <<'EOF'\nfunc f{i}() {{}}\nEOF\necho done"},
              "done\n") for i in range(6)]
    calls += [("bash", {"command": "go build ./..."}, "BUILD_OK") for _ in range(5)]
    assert _feed(det, calls) == []


def test_generic_error_lines_keep_their_context():
    det = S.StallDetector(cfg=S.StallConfig(patterns=frozenset({"error_repeat"})))
    calls = [("bash", {"command": "python3 t.py"},
              f"Traceback (most recent call last):\n  File \"t.py\", line {i}\n    assert f({i}) == {i}\n"
              "AssertionError\n(exit code 1)") for i in range(6)]
    assert _feed(det, calls) == []
    same = [("bash", {"command": f"python3 t.py --seed {i}"},
             "Traceback (most recent call last):\n  File \"t.py\", line 9\n    assert f(3) == 3\n"
             "AssertionError\n(exit code 1)") for i in range(4)]
    fires = _feed(S.StallDetector(cfg=S.StallConfig(patterns=frozenset({"error_repeat"}))), same)
    assert [f.pattern for f in fires] == ["error_repeat"]


def test_numbered_inputs_are_not_churn():
    det = S.StallDetector(cfg=S.StallConfig(patterns=frozenset({"file_churn"})))
    calls = [("bash", {"command": f"python3 gen.py {i} > hard{i}.txt && ./sol < hard{i}.txt"}, f"ans {i}")
             for i in range(12)]
    assert _feed(det, calls) == []


def test_a_pattern_rearms_for_a_recurring_message():
    det = S.StallDetector(cfg=S.StallConfig(patterns=frozenset({"same_result"}), rearm=6))
    calls = [("bash", {"command": f"python3 t{i % 3}.py"}, "result: 41 (want 42)") for i in range(20)]
    fires = _feed(det, calls)
    assert len(fires) >= 2
    assert all(b.call_index - a.call_index >= 6 for a, b in zip(fires, fires[1:]))


def test_normalization_drops_timings_addresses_and_file_numbers():
    a = "test7.py: ok in 0.31s at 0x7ffee4b2c9a0\nreal 0m1.20s"
    b = "test12.py: ok in 2.5 ms at 0x7ffee4b2d000\nreal 0m0.90s"
    assert S.result_key(a) == S.result_key(b)
    assert S.result_key("answer 41") != S.result_key("answer 42")


def test_monologue_is_reported_once_per_streak():
    det = S.StallDetector()
    fires = []
    for _ in range(5):
        fires += det.observe_reply(0)
    assert [f.pattern for f in fires] == ["monologue"]


# ------------------------------------------------------------------ textcall

DSML_OK = ('Writing now.\n\n<｜DSML｜ calls>\n<｜DSML｜ invoke name="write_file">\n'
           '<｜DSML｜ parameter name="path" string="true">/tmp/eval_x/a.py</｜DSML｜ parameter>\n'
           '<｜DSML｜ parameter name="content" string="true">print(1)\n</｜DSML｜ parameter>\n'
           '</｜DSML｜ invoke>\n</｜DSML｜ calls>')
DSML_CUT = ('<｜DSML｜ calls>\n<｜DSML｜ invoke name="write_file">\n'
            '<｜DSML｜ parameter name="path" string="true">/tmp/eval_x/a.go</｜DSML｜ parameter>\n'
            '<｜DSML｜ parameter name="content" string="true">package main\n\nfunc main() {\n\tfor i := 0')


def test_complete_dsml_text_becomes_a_structured_call():
    v = TC.classify(finish_reason="stop", content=DSML_OK, reasoning="", has_tool_calls=False)
    assert v.kind == "text_call"
    assert v.calls[0].name == "write_file"
    assert v.calls[0].arguments == {"path": "/tmp/eval_x/a.py", "content": "print(1)\n"}


def test_cut_dsml_text_is_a_cut_call_with_its_tool():
    v = TC.classify(finish_reason="length", content=DSML_CUT, reasoning="Let me write it.",
                    has_tool_calls=False, engine="tensorfold-mia-1017")
    assert (v.kind, v.tool) == ("cut_text", "write_file")
    msg = TC.cut_message(v.tool, 8192)
    assert "write_file" in msg and "8,192" in msg and "nothing was executed" in msg


def test_ascii_bars_and_non_string_params():
    t = ('<|DSML|invoke name="bash"><|DSML|parameter name="command" string="true">ls</|DSML|parameter>'
         '<|DSML|parameter name="timeout" string="false">30</|DSML|parameter></|DSML|invoke>')
    c = TC.find_text_calls(t)
    assert c[0].complete and c[0].arguments == {"command": "ls", "timeout": 30}


def test_markup_inside_a_code_fence_is_a_quote():
    quoted = "The format is:\n```\n" + DSML_OK.split("\n\n", 1)[1] + "\n```\nthat's all."
    assert TC.find_text_calls(quoted) == []


def test_hermes_qwen_xml_and_glm_forms():
    h = '<tool_call>{"name": "bash", "arguments": {"command": "ls"}}</tool_call>'
    q = "<tool_call>\n<function=read_file>\n<parameter=path>\n/tmp/eval_x/a.py\n</parameter>\n</function>\n</tool_call>"
    g = "<tool_call>edit_file<arg_key>path</arg_key><arg_value>/tmp/eval_x/a.py</arg_value></tool_call>"
    assert [(c.name, c.arguments) for c in TC.find_text_calls(h)] == [("bash", {"command": "ls"})]
    assert TC.find_text_calls(q)[0].arguments == {"path": "/tmp/eval_x/a.py"}
    assert TC.find_text_calls(g)[0].name == "edit_file"
    cut = "<tool_call>\n<function=write_file>\n<parameter=content>\nimport sys\n"
    v = TC.classify(finish_reason="length", content=cut, reasoning="", has_tool_calls=False)
    assert (v.kind, v.tool) == ("cut_text", "write_file")


def test_unknown_tool_names_are_not_run():
    g = "<tool_call>edit<arg_key>path</arg_key><arg_value>/tmp/eval_x/a.py</arg_value></tool_call>"
    v = TC.classify(finish_reason="stop", content=g, reasoning="", has_tool_calls=False,
                    tools={"edit_file", "bash"})
    assert v.kind == "prose"


def test_withheld_cut_call_is_inferred_from_a_closed_reasoning():
    # Mia v1.4.1 patch 0086: the cut call is dropped, content is empty, finish is length.
    r = "...so the loop bound is n-1. Good.\n\nLet me write the file now."
    v = TC.classify(finish_reason="length", content="", reasoning=r, has_tool_calls=False,
                    engine="tensorfold-mia-1214-v141")
    assert v.kind == "withheld_cut"
    # Cut mid-word: the cap ended the thinking itself.
    v = TC.classify(finish_reason="length", content="", reasoning="...and then the carry propag",
                    has_tool_calls=False, engine="tensorfold-mia-1214-v141")
    assert v.kind == "think_only"
    # A server that returns cut calls never withholds one.
    v = TC.classify(finish_reason="length", content="", reasoning=r, has_tool_calls=False,
                    engine="tensorfold-mia-1214-67f7fe4")
    assert v.kind == "think_only"


def test_strata_answer_room_makes_every_empty_capped_reply_a_cut_answer():
    r = "...the partial order, with\n\nI have thought about this long enough; time to give my answer.\n"
    v = TC.classify(finish_reason="length", content="", reasoning=r, has_tool_calls=False, engine="strata")
    assert v.kind == "withheld_cut"


def test_a_reply_with_structured_calls_is_left_alone():
    assert TC.classify(finish_reason="stop", content=DSML_OK, reasoning="",
                       has_tool_calls=True).kind == "none"


# ------------------------------------------------------------------ draft

def test_last_long_fenced_block_wins_and_tail_flag():
    early = "```python\n" + "\n".join(f"x{i} = {i}" for i in range(30)) + "\n```\n"
    late = "```python\ndef f(a):\n" + "\n".join(f"    a += {i}" for i in range(20)) + "\n    return a\n```\n"
    text = early + "prose " * 3000 + "\n" + late + "So that is the plan."
    d = D.extract_draft(text, dest="/tmp/eval_x/sol.py")
    assert d.code.startswith("def f(a):") and d.complete and d.fenced and d.in_tail
    assert d.lang == "python"


def test_a_fence_cut_by_the_cap_is_incomplete_and_outside_the_tail_when_long():
    body = "\n".join(f"    let v{i} = {i};" for i in range(800))
    text = "Plan.\n```rust\nfn main() {\n" + body
    d = D.extract_draft(text, dest="/tmp/eval_x/sol.rs")
    assert d and not d.complete and d.lang == "rust" and not d.in_tail


def test_unfenced_code_run_is_found_and_prose_is_not():
    code = "#include <stdio.h>\n" + "\n".join(f"int f{i}(int x) {{ return x + {i}; }}" for i in range(10))
    text = "Let me think about the carry.\n\n" + code + "\n\nThat should work. Now the test.\n"
    d = D.extract_draft(text, dest="/tmp/eval_x/sol.c")
    assert d and not d.fenced and d.code.startswith("#include") and d.lang == "c"
    assert D.extract_draft("We need to consider the carry. " * 200, dest="/tmp/eval_x/sol.c") is None


def test_a_block_in_another_language_is_not_the_destinations_draft():
    text = "```python\n" + "\n".join(f"print({i})" for i in range(12)) + "\n```"
    assert D.extract_draft(text, dest="/tmp/eval_x/sol.zig") is None


def test_offer_message_and_similarity():
    d = D.extract_draft("```go\npackage main\n" + "\n".join(f"var v{i} = {i}" for i in range(10)) + "\n```",
                        dest="/tmp/eval_x/a.go")
    m = D.offer_message(d, "/tmp/eval_x/.draft-3.go")
    assert "/tmp/eval_x/.draft-3.go" in m and "11-line go" in m
    assert D.similarity(d.code, d.code + "\nfunc main() {}\n") == 1.0
    assert D.similarity(d.code, "unrelated text here") == 0.0


# ------------------------------------------------------------------ overwrite

SOL = f"{W}/sol.py"


def test_rewrite_of_a_file_that_passed_its_check_warns_once():
    g = O.OverwriteGuard([SOL])
    g.observe_call("write_file", {"path": SOL, "content": "v1"}, f"Wrote 2 bytes to /private{SOL}", 3)
    g.observe_call("bash", {"command": f"cd {W} && python3 sol.py < in.txt | diff - expected.txt && echo SAMPLE_OK"},
                   "SAMPLE_OK\n", 4)
    assert g.check_write(SOL, "v1", 5) is None            # the same bytes: nothing replaced
    w = g.check_write(SOL, "v2", 5)
    assert w and w.passed_at == 4 and w.lastgood == "v1" and "graded" in w.message
    g.observe_call("write_file", {"path": SOL, "content": "v2"}, "Wrote 2 bytes", 5)
    assert g.check_write(SOL, "v3", 6) is None            # v2 never passed


def test_no_warning_without_a_real_check():
    g = O.OverwriteGuard([SOL])
    g.observe_call("write_file", {"path": SOL, "content": "v1"}, "Wrote 2 bytes", 1)
    # A profile run prints "ok"-free timing output; a plain run is not a check.
    g.observe_call("bash", {"command": "python3 -c 'import cProfile; import sol'"},
                   "816001 function calls in 0.147 seconds\nOrdered by: cumulative time", 2)
    g.observe_call("bash", {"command": "python3 sol.py < in.txt"}, "ok", 3)
    assert g.check_write(SOL, "v2", 4) is None


def test_check_passed_rules():
    assert O.check_passed("pytest -q", "12 passed, 0 failed")
    assert not O.check_passed("python3 test_sol.py", "3 passed, 1 failed")
    assert not O.check_passed("python3 test_sol.py", "OK\n(exit code 1)")
    assert O.check_passed("diff a b", "")
    assert not O.check_passed("python3 test_sol.py", "x" * 2000, result_cut=True)


def test_edits_and_heredocs_are_tracked_and_sed_makes_content_unknown():
    g = O.OverwriteGuard([SOL])
    g.observe_call("write_file", {"path": SOL, "content": "a = 1\n"}, "Wrote 6 bytes", 1)
    g.observe_call("edit_file", {"path": SOL, "old_string": "1", "new_string": "2"}, "Edited ...", 2)
    assert g.current(SOL).content == "a = 2\n"
    g.observe_call("bash", {"command": "python3 test_sol.py && echo ALL PASS"}, "ALL PASS", 3)
    ws = g.observe_call("bash", {"command": f"cd {W} && cat > sol.py <<'EOF'\na = 3\nEOF"}, "", 4)
    assert len(ws) == 1 and ws[0].lastgood == "a = 2\n"
    g.observe_call("bash", {"command": f"cd {W} && sed -i '' 's/3/4/' sol.py"}, "", 5)
    assert g.current(SOL).digest is None
    assert g.check_write(SOL, "a = 5\n", 6) is None


def test_other_files_are_not_guarded():
    g = O.OverwriteGuard([SOL])
    g.observe_call("write_file", {"path": f"{W}/scratch.py", "content": "x"}, "Wrote 1 bytes", 1)
    assert g.check_write(f"{W}/scratch.py", "y", 2) is None


# ------------------------------------------------------------------ turn hint

def test_batchable_pairs():
    w = ("write_file", {"path": "t.py", "content": "x"}, "Wrote 1 bytes")
    big = ("write_file", {"path": "t.py", "content": "x" * 9000}, "Wrote 9000 bytes")
    b = ("bash", {"command": "python3 t.py"}, "ok")
    r = ("read_file", {"path": "a"}, "...")
    got = TH.batchable_pairs([[w], [b], [big], [b], [r], [r], [w, b]])
    assert got == {"write_then_run": 1, "read_then_read": 1, "replies": 7, "multi_call_replies": 1}
    assert "one reply" in TH.HINT and "cap" in TH.HINT


def test_several_calls_in_one_reply_cost_one_turn(tmp_path, monkeypatch):
    """Pins the runner behaviour the hint relies on (harness11, read only):
    one reply = one iteration, however many calls it holds."""
    import runner  # noqa: PLC0415

    def call(name, args, i):
        fn = type("F", (), {"name": name, "arguments": json.dumps(args)})()
        return type("T", (), {"id": f"c{i}", "function": fn})()

    def resp(calls):
        msg = type("M", (), {"content": "", "tool_calls": calls})()
        return type("R", (), {"choices": [type("C", (), {"message": msg, "finish_reason": "tool_calls"})()],
                              "usage": None})()

    target = tmp_path / "a.py"
    script = [resp([call("write_file", {"path": str(target), "content": "print(42)\n"}, 1),
                    call("bash", {"command": f"python3 {target}"}, 2),
                    call("read_file", {"path": str(target)}, 3)]),
              resp([call("task_done", {"summary": "done"}, 4)])]

    class _Client:
        def __init__(self):
            self.chat = self.completions = self

        def create(self, **kw):
            return script.pop(0)

    monkeypatch.setattr(runner, "OpenAI", lambda **kw: _Client())
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    monkeypatch.delenv("OPENBEAST_TASK_PATHS", raising=False)
    log = tmp_path / "run.jsonl"
    out = runner.run_agent("task", max_iter=2, log_file=str(log), system_prompt="s", workdir=str(tmp_path))
    ev = [json.loads(ln) for ln in log.read_text().splitlines()]
    assert out == "done"
    assert [e["number"] for e in ev if e["type"] == "iteration"] == [1, 2]
    assert [e["name"] for e in ev if e["type"] == "tool_call"] == ["write_file", "bash", "read_file", "task_done"]
    assert next(e for e in ev if e["type"] == "done")["iterations"] == 2


def test_a_hint_pack_switch_in_packs_flag_would_not_move_the_era(tmp_path):
    """The zero-era route for the hint: packs_flag is outside HARNESS_FUNCTIONS,
    so a change there moves the pack1-<sha8> component, never the fingerprint.
    A change to run_agent (the control) does move it."""
    import cache  # noqa: PLC0415
    src = (ROOT / "evals" / "run_eval.py").read_text()
    base = cache.harness_fingerprint(ROOT / "evals" / "run_eval.py")
    tree = ast.parse(src)
    pf = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "packs_flag")
    ra = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_agent")
    assert "packs_flag" not in cache.HARNESS_FUNCTIONS and "run_agent" in cache.HARNESS_FUNCTIONS
    lines = src.splitlines(keepends=True)

    def patched(fn):
        body0 = fn.body[1] if isinstance(fn.body[0], ast.Expr) else fn.body[0]
        indent = " " * body0.col_offset
        new = lines[:body0.lineno - 1] + [f"{indent}_turn_hint = env_hint = None  # hint switch\n"] \
            + lines[body0.lineno - 1:]
        p = tmp_path / f"run_eval_{fn.name}.py"
        p.write_text("".join(new))
        return p

    assert cache.harness_fingerprint(patched(pf)) == base
    assert cache.harness_fingerprint(patched(ra)) != base
    assert not any(str(p).endswith("run_eval.py") for p in cache.CONTEXT_FILES)


# ------------------------------------------------------------------ replay

def _write_transcript(path, task, replies):
    ev = [{"type": "start", "task": task, "timestamp": "2026-12-01T10:00:00", "model": "m"}]
    for i, r in enumerate(replies, 1):
        ev.append({"type": "iteration", "number": i, "timestamp": f"2026-12-01T10:00:{i:02d}"})
        ev.append({"type": "response_model", "iteration": i, "model": "m", "finish_reason": r.get("finish", "tool_calls")})
        if r.get("reasoning"):
            ev.append({"type": "reasoning", "iteration": i, "chars": len(r["reasoning"]), "capped": True,
                       "truncated": False, "text": r["reasoning"]})
        if r.get("capped_empty"):
            ev.append({"type": "output_cap", "iteration": i, "max_tokens": 8192, "reasoning_chars": 1})
        for name, args, res in r.get("calls", []):
            ev.append({"type": "tool_call", "name": name, "args": args, "result": res})
    Path(path).write_text("\n".join(json.dumps(e) for e in ev) + "\n")


def test_replay_unit_runs_every_helper(tmp_path):
    import next_era_replay as R  # noqa: PLC0415
    task = f"Write {SOL} that reads stdin."
    draft = "Let me write it.\n```python\n" + "\n".join(f"v{i} = {i}" for i in range(12)) + "\n```\n"
    replies = [{"finish": "length", "reasoning": draft, "capped_empty": True},
               {"calls": [("write_file", {"path": SOL, "content": "\n".join(f"v{i} = {i}" for i in range(12))},
                           "Wrote 80 bytes")]},
               {"calls": [("bash", {"command": f"cd {W} && python3 sol.py | diff - exp && echo OK"}, "OK")]},
               {"calls": [("write_file", {"path": SOL, "content": "broken"}, "Wrote 6 bytes")]}]
    for i in range(2, 10):
        replies.append({"calls": [("bash", {"command": f"python3 test{i}.py"}, "MISMATCH at 3\n(exit code 1)")]})
    p = tmp_path / "agent-1.jsonl"
    _write_transcript(p, task, replies)
    u = R.replay_unit({"unit": "u", "passed": False, "end": "turns", "iterations": 12, "max_iter": 12,
                       "elapsed": 10, "transcript": str(p), "dests": R.dests_of(task)}, None)
    assert u["dests"] == [SOL]
    assert {f[0] for f in u["stall"]["fires"]} >= {"same_result", "file_churn", "error_repeat"}
    assert u["draft"]["capped_empty"][0]["draft"] and u["draft"]["capped_empty"][0]["reuse"] == 1.0
    assert u["overwrite"]["warnings"][0]["passed_at"] == 3
    assert u["overwrite"]["end_regressions"][0]["path"] == "sol.py"
    s = R.summarize([u])
    assert s["stall"]["any"]["units_fail"] == 1 and s["overwrite"]["end_regression_units_fail"] == ["u"]


def test_dests_of_keeps_sources_only():
    import next_era_replay as R  # noqa: PLC0415
    t = "Write /tmp/eval_q/q.zig. Read /tmp/eval_q/sample_input.txt and compare to /tmp/eval_q/sample_output.txt."
    assert R.dests_of(t) == ["/tmp/eval_q/q.zig"]


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-q"]))
