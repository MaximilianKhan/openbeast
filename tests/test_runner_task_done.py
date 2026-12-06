#!/usr/bin/env python3
"""The runner loop ends a run only on an ACCEPTED task_done.

tools.task_done can refuse ("NOT DONE — ..." from the R1 path guard), and a
local model can emit task_done with arguments that are not valid JSON or not
an object. Each of those must come back to the model as a correctable tool
turn — not end the run as "complete", and not crash it.

Pure unit tests: a scripted fake client, no llama-server.
Run: python3 -m pytest tests/test_runner_task_done.py -q
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "agents"))

import runner  # noqa: E402


class _Client:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.chat = self
        self.completions = self

    def create(self, model, messages, tools, temperature, **kw):
        self.calls.append([dict(m) for m in messages])
        return self.script.pop(0)


def _resp(name, raw_args, id_="1"):
    fn = type("F", (), {"name": name, "arguments": raw_args})()
    tc = type("T", (), {"id": id_, "function": fn})()
    msg = type("M", (), {"content": "", "tool_calls": [tc]})()
    return type("R", (), {
        "choices": [type("C", (), {"message": msg, "finish_reason": "tool_calls"})()],
        "usage": None})()


def _run(tmp_path, monkeypatch, script, max_iter=4):
    client = _Client(script)
    monkeypatch.setattr(runner, "OpenAI", lambda **kw: client)
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    log = tmp_path / "run.jsonl"
    out = runner.run_agent("task", max_iter=max_iter, log_file=str(log),
                           system_prompt="s", workdir=str(tmp_path))
    events = [json.loads(ln) for ln in log.read_text().splitlines()]
    return out, client, events


def _tool_results(call):
    return [m["content"] for m in call if m.get("role") == "tool"]


def test_refused_task_done_gives_the_model_another_turn(tmp_path, monkeypatch, capsys):
    want = tmp_path / "out" / "answer.py"
    monkeypatch.setenv("OPENBEAST_TASK_PATHS", json.dumps([str(want)]))

    def write_then_done():
        # Second response: the model fixes it — writes the file, then finishes.
        want.parent.mkdir(parents=True, exist_ok=True)
        want.write_text("x = 1\n")
        return _resp("task_done", '{"summary": "really done"}', "2")

    class _Script(list):
        def pop(self, i=0):
            item = super().pop(i)
            return item() if callable(item) else item

    client = _Client([])
    client.script = _Script([_resp("task_done", '{"summary": "done"}', "1"),
                             write_then_done])
    monkeypatch.setattr(runner, "OpenAI", lambda **kw: client)
    log = tmp_path / "run.jsonl"
    out = runner.run_agent("task", max_iter=4, log_file=str(log),
                           system_prompt="s", workdir=str(tmp_path))
    assert out == "really done"
    assert len(client.calls) == 2
    assert any(r.startswith("NOT DONE") for r in _tool_results(client.calls[1]))
    events = [json.loads(ln) for ln in log.read_text().splitlines()]
    done = [e for e in events if e["type"] == "done"]
    assert len(done) == 1 and done[0]["summary"] == "really done"
    assert "Task complete (iteration 2)" in capsys.readouterr().out


def test_refused_task_done_never_reports_complete(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("OPENBEAST_TASK_PATHS",
                       json.dumps([str(tmp_path / "never" / "answer.py")]))
    script = [_resp("task_done", '{"summary": "done"}', str(i)) for i in range(2)]
    out, client, events = _run(tmp_path, monkeypatch, script, max_iter=2)
    assert len(client.calls) == 2
    assert not any(e["type"] == "done" for e in events)
    assert "Task complete" not in capsys.readouterr().out
    assert out == "(max iterations reached)"


def test_invalid_json_task_done_is_a_correctable_turn(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("OPENBEAST_TASK_PATHS", raising=False)
    script = [_resp("task_done", '{"summary": "unterminated', "1"),
              _resp("task_done", '{"summary": "fixed"}', "2")]
    out, client, events = _run(tmp_path, monkeypatch, script)
    assert out == "fixed"
    assert len(client.calls) == 2
    assert any("not valid JSON" in r for r in _tool_results(client.calls[1]))
    assert [e["summary"] for e in events if e["type"] == "done"] == ["fixed"]


def test_non_object_args_do_not_crash_the_run(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENBEAST_TASK_PATHS", raising=False)
    script = [_resp("task_done", "[]", "1"),
              _resp("bash", '"ls"', "2"),
              _resp("task_done", "null", "3"),
              _resp("task_done", "{}", "4"),         # missing summary
              _resp("task_done", '{"summary": "ok"}', "5")]
    out, client, events = _run(tmp_path, monkeypatch, script, max_iter=6)
    assert out == "ok"
    assert len(client.calls) == 5
    errs = _tool_results(client.calls[4])
    assert sum(r.startswith("Error: bad tool call") for r in errs) == 4
    assert [e["summary"] for e in events if e["type"] == "done"] == ["ok"]


def test_accepted_task_done_still_ends_the_run(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENBEAST_TASK_PATHS", raising=False)
    out, client, events = _run(tmp_path, monkeypatch,
                               [_resp("task_done", '{"summary": "fin"}')])
    assert out == "fin" and len(client.calls) == 1
    assert events[-1]["type"] == "done"


def test_wrongly_typed_fields_do_not_crash_the_run(tmp_path, monkeypatch):
    # Valid JSON objects whose fields are null / numbers / objects: the
    # console summary must not raise outside the handler's try.
    monkeypatch.delenv("OPENBEAST_TASK_PATHS", raising=False)
    script = [_resp("bash", '{"command": 5}', "1"),
              _resp("bash", '{"command": null}', "2"),
              _resp("fetch", '{"url": 7}', "3"),
              _resp("update_plan", '{"steps": [], "explanation": 3}', "4"),
              _resp("task_done", '{"summary": {"a": 1}}', "5"),
              _resp("task_done", '{"summary": 5}', "6"),
              _resp("task_done", '{"summary": null}', "7"),
              _resp("task_done", '{"summary": "ok"}', "8")]
    out, client, events = _run(tmp_path, monkeypatch, script, max_iter=10)
    done = [e for e in events if e["type"] == "done"]
    assert len(done) == 1 and isinstance(done[0]["summary"], str)
    assert isinstance(out, str) and out == done[0]["summary"]
    # every call before the accepted task_done got a tool turn back
    assert len(client.calls) >= 5


def test_null_summary_is_returned_as_a_string(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENBEAST_TASK_PATHS", raising=False)
    out, client, events = _run(tmp_path, monkeypatch,
                               [_resp("task_done", '{"summary": null}', "1"),
                                _resp("task_done", '{"summary": "ok"}', "2")])
    assert isinstance(out, str)
    assert all(isinstance(e["summary"], str) for e in events if e["type"] == "done")


# ---- harness11: a tool call cut off by the output cap -------------------------------
#
# The reply ends at the cap in the middle of a call's arguments. Until harness11
# the raw text stayed in the history; llama-server parses every past call when it
# renders the history and answered each later request with HTTP 500, which the
# runner resent to the turn limit (4 to 7 units a run on the RTX 5090 rows).

def _cut_resp(name, raw_args, id_="1"):
    r = _resp(name, raw_args, id_)
    r.choices[0].finish_reason = "length"
    return r


def test_history_never_holds_unparseable_tool_arguments():
    f = runner._history_tool_args
    assert f('{"path": "a.py"}') == '{"path": "a.py"}'                 # a valid object is stored as sent
    for bad in ('{"path": "a.py", "content": "def f():\\n    retu', "[]", "null", '"ls"', "", None):
        stored = json.loads(f(bad))
        assert isinstance(stored, dict) and stored["_received_chars"] == len(bad or ""), bad
    long = '{"content": "' + "x" * 50_000
    stored = json.loads(f(long))
    assert stored["_received_chars"] == len(long) and len(stored["_unparsed_arguments"]) == runner._BAD_ARGS_KEEP_CHARS


def test_a_tool_call_cut_by_the_cap_is_a_turn_the_model_recovers_from(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENBEAST_TASK_PATHS", raising=False)
    monkeypatch.setenv("OPENBEAST_AGENT_MAX_TOKENS", "8192")
    cut = '{"path": "sol.py", "content": "def solve():\\n    return 4'
    script = [_cut_resp("write_file", cut, "1"),
              _resp("task_done", '{"summary": "recovered"}', "2")]
    out, client, events = _run(tmp_path, monkeypatch, script)
    assert out == "recovered" and len(client.calls) == 2              # one turn spent, no retry loop
    assert not (tmp_path / "sol.py").exists()                         # the cut call was not executed
    second = client.calls[1]
    for m in second:                                                  # what the server will parse next time
        for tc in m.get("tool_calls") or []:
            assert isinstance(json.loads(tc["function"]["arguments"]), dict)
    results = _tool_results(second)
    assert any("cut off by the 8,192-token output cap" in r and "Nothing was executed" in r for r in results), results
    ev = [e for e in events if e["type"] == "tool_call_parse_error"]
    assert len(ev) == 1 and ev[0]["tool"] == "write_file" and ev[0]["cut_by_cap"] is True and ev[0]["chars"] == len(cut)
    assert not any(e["type"] == "error" for e in events)              # never an API error


def test_bad_json_that_was_not_cut_keeps_its_own_message(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENBEAST_TASK_PATHS", raising=False)
    script = [_resp("task_done", '{"summary": "unterminated', "1"),
              _resp("task_done", '{"summary": "fixed"}', "2")]
    out, client, events = _run(tmp_path, monkeypatch, script)
    assert out == "fixed"
    results = _tool_results(client.calls[1])
    assert any("not valid JSON" in r for r in results) and not any("cut off" in r for r in results)
    ev = [e for e in events if e["type"] == "tool_call_parse_error"]
    assert len(ev) == 1 and ev[0]["cut_by_cap"] is False
    stored = [tc["function"]["arguments"] for m in client.calls[1] for tc in (m.get("tool_calls") or [])]
    assert stored and all(isinstance(json.loads(a), dict) for a in stored)
