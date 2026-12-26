"""budget-schedule proxy (evals/proxies/): the per-turn policy, the engine
field mapping, and the proxy's pass-through of everything else. Offline: a
fake engine on loopback records what it receives. No GPU, no network.

    uv run --no-project --with pytest --with openai python3 -m pytest tests/test_budget_schedule.py -q
(openai only for the two tests that import or run the real agents/runner.py;
they skip without it.)
"""
from __future__ import annotations

import concurrent.futures
import copy
import dataclasses
import http.client
import http.server
import json
import os
import socket
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals" / "proxies"))
sys.path.insert(0, str(ROOT / "tests" / "fakes"))

import probe_knobs  # noqa: E402
import schedule_policy as sp  # noqa: E402
import schedule_proxy  # noqa: E402
from fake_engine import FakeEngine  # noqa: E402

FX = json.loads((ROOT / "tests/fixtures/budget_schedule/runner_strings.json").read_text())
CAP = 8192
TOOLS = [{"type": "function", "function": {"name": n, "parameters": {"type": "object"}}}
         for n in ("bash", "write_file", "edit_file", "read_file", "task_done")]


# ── synthetic histories, shaped as the runner builds them ──

def body(history: list[dict] | None = None, cap: int | None = CAP, thinking: bool | None = True,
         **extra) -> dict:
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "Write /tmp/eval_x/a.py"}]
    msgs += history or []
    b = {"model": "m", "messages": msgs, "tools": TOOLS, "temperature": 0.6}
    if cap is not None:
        b["max_tokens"] = cap
    if thinking is not None:
        b["chat_template_kwargs"] = {"enable_thinking": thinking}
    b.update(extra)
    return b


def call(name: str, i: int, args: str = "{}") -> dict:
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": args}}]}


def result(i: int, text: str) -> dict:
    return {"role": "tool", "tool_call_id": f"c{i}", "content": text}


def turns(n: int) -> list[dict]:
    """n earlier assistant turns of reads (neutral)."""
    out = []
    for i in range(n):
        out += [call("bash", 100 + i), result(100 + i, "ok")]
    return out


def run(pol: str, b: dict, engine: str = "llama.cpp", fit: int | None = None):
    p = sp.build(pol)
    f = sp.extract(b)
    d = p.decide(f, b)
    fit_cap = sp.fit_max_tokens(f, fit) if fit else None
    return d, sp.apply_decision(b, d, sp.ENGINES[engine], fit_cap=fit_cap)


def log_lines(log: Path, n: int = 1, timeout: float = 10.0) -> list[str]:
    """The decision log's lines once it holds at least n. The proxy writes a
    line after the last byte is relayed, so a client can finish reading first
    (seen on a loaded host)."""
    deadline = time.monotonic() + timeout
    while True:
        lines = log.read_text().splitlines() if log.exists() else []
        if len(lines) >= n or time.monotonic() > deadline:
            return lines
        time.sleep(0.02)


# ── the runner's strings are still what the policy keys on ──

def test_fixture_matches_live_runner():
    pytest.importorskip("openai")
    sys.path.insert(0, str(ROOT / "agents"))
    import runner
    assert runner._capped_think_nudge(8192, "TAIL") == FX["capped_think_nudge"]
    assert runner._act_nudge(2, 16000) == FX["act_nudge"]
    assert runner._force_act_note(2) == FX["force_act_note"]
    assert runner.turns_notice(58, 60) == FX["turns_notice_3"]
    assert runner.turns_notice(60, 60) == FX["turns_notice_1"]
    assert runner.wall_notice(1000.0, 1800.0, set()) == FX["wall_notice"]
    src = (ROOT / "agents/runner.py").read_text()
    assert "Your last reply hit the {max_tokens:,}-token output cap" in src
    assert FX["task_done_nudge"] in src


@pytest.mark.parametrize("key,flag", [("capped_think_nudge", "capped_think"), ("act_nudge", "act_nudge"),
                                      ("force_act_note", "force_act"),
                                      ("capped_reply_nudge_prefix", "capped_reply")])
def test_nudges_detected(key, flag):
    b = body(turns(3) + [{"role": "assistant", "content": ""}, {"role": "user", "content": FX[key]}])
    f = sp.extract(b)
    assert getattr(f, flag) is True
    assert f.turn == 5


def test_turns_and_wall_notices_detected():
    for key, left in (("turns_notice_3", 3), ("turns_notice_1", 1)):
        h = turns(2) + [call("bash", 1), result(1, "ok"), {"role": "user", "content": FX[key]}]
        assert sp.extract(body(h)).turns_left == left
    h = turns(2) + [{"role": "user", "content": FX["task_done_nudge"] + "\n\n" + FX["wall_notice"]}]
    assert sp.extract(body(h)).wall_notice


# ── result classification ──

@pytest.mark.parametrize("name,text,kind", [
    ("bash", "compiling\n(exit code 1)", "fail"),
    ("bash", "(exit code 2)", "fail"),
    ("bash", "test_a ... FAILED\n", "fail"),
    ("bash", "Traceback (most recent call last):\n  ...\nValueError", "fail"),
    ("bash", "3 passed in 0.1s", "pass"),
    ("bash", "1 passed, 2 failed", "fail"),
    ("bash", "0 failed, 4 passed", "pass"),
    ("bash", "hello", "ok"),
    ("write_file", "Wrote 120 bytes to /tmp/eval_x/a.py\ndiagnostics: OK (python)", "write"),
    ("write_file", "Wrote 1 bytes to /tmp/a.zig\n── diagnostics (zig) ──\nx\n── 2 errors ──", "fail"),
    ("edit_file", "Edited /tmp/a.c at line 3: ...\n── errors (rc=1) ──", "fail"),
    ("edit_file", "Error: old_string not found", "error"),
    ("read_file", "1: import os", "read"),
    ("grep", "a.py:1: x", "read"),
])
def test_classify(name, text, kind):
    assert sp.classify_result(name, text) == kind


# ── the sandwich schedule ──

def test_plan_turn_is_deep():
    d, ap = run("sandwich", body())
    assert d.rule == "plan->deep"
    assert ap.body["reasoning_budget_tokens"] == CAP - 2048


def test_failing_output_is_deep():
    d, ap = run("sandwich", body(turns(3) + [call("bash", 1), result(1, "E\n(exit code 1)")]))
    assert d.rule == "fail->deep" and ap.body["reasoning_budget_tokens"] == 6144


def test_mechanical_edit_is_light():
    d, ap = run("sandwich", body(turns(3) + [call("write_file", 1), result(1, "Wrote 9 bytes to /tmp/eval_x/a.py")]))
    assert d.rule == "mechanical->light" and ap.body["reasoning_budget_tokens"] == 1024


def test_verify_on_pass_and_final_turns():
    d, _ = run("sandwich", body(turns(3) + [call("bash", 1), result(1, "5 passed")]))
    assert d.rule == "verify->deep"
    h = turns(3) + [call("write_file", 1), result(1, "Wrote 9 bytes to /tmp/a"),
                    {"role": "user", "content": FX["turns_notice_3"]}]
    assert run("sandwich", body(h))[0].rule == "verify->deep"


def test_stall_beats_everything():
    h = turns(3) + [{"role": "assistant", "content": ""},
                    {"role": "user", "content": FX["capped_think_nudge"] + "\n\n" + FX["turns_notice_3"]}]
    d, ap = run("sandwich", body(h))
    assert d.rule == "stall->light" and ap.body["reasoning_budget_tokens"] == 1024


def test_default_is_normal():
    d, ap = run("sandwich", body(turns(3)))
    assert d.rule == "default->normal" and ap.body["reasoning_budget_tokens"] == 4096


def test_answer_room_static():
    for h in ([], turns(5), turns(5) + [call("bash", 1), result(1, "(exit code 1)")]):
        d, ap = run("answer_room", body(h))
        assert ap.body["reasoning_budget_tokens"] == 4096


def test_budget_8k_static_is_q4j_rb_on_tensorfold():
    """Arm T2_rb: a 16,384 cap from the runner, thinking_budget 8,192 on every
    reply (Q4J_rb's server budget, per request); the cap is never touched."""
    for h in ([], turns(5), turns(5) + [call("bash", 1), result(1, "(exit code 1)")]):
        d, ap = run("budget_8k", body(h, cap=16384), engine="tensorfold")
        assert d.rule == "static"
        assert ap.body["thinking_budget"] == 8192 and ap.body["max_tokens"] == 16384
        assert set(ap.changes) == {"thinking_budget"}
    # at T2's own cap it is clamped to leave answer room (why T2_rb raises the cap)
    _, ap = run("budget_8k", body(cap=CAP), engine="tensorfold")
    assert ap.body["thinking_budget"] == CAP - sp.MIN_ANSWER_ROOM
    # the runner's forced-act turn (thinking off) gets no budget
    _, ap = run("budget_8k", body(cap=16384, thinking=False), engine="tensorfold")
    assert "thinking_budget" not in ap.body


def test_sandwich_off_light_turns_thinking_off():
    h = turns(3) + [call("write_file", 1), result(1, "Wrote 9 bytes to /tmp/eval_x/a.py")]
    _, ap = run("sandwich_off", body(h))
    assert ap.body["chat_template_kwargs"] == {"enable_thinking": False}
    assert "reasoning_budget_tokens" not in ap.body
    _, ap = run("sandwich_off", body(h), engine="basalt")      # Basalt cannot turn it off
    assert ap.body["chat_template_kwargs"] == {"enable_thinking": True}
    assert any("does not honour" in n for n in ap.notes)


# ── engine field mapping ──

def test_engine_fields():
    b = body()
    assert run("sandwich", b, "tensorfold")[1].body["thinking_budget"] == 6144
    assert "reasoning_budget_tokens" not in run("sandwich", b, "tensorfold")[1].body
    assert run("sandwich", b, "basalt")[1].body["reasoning_budget_tokens"] == 6144
    for eng in ("vllm", "generic"):
        out = run("sandwich", b, eng)[1]
        assert out.changes == {} and out.notes


def test_effort_written_only_where_read():
    p = sp.build({"kind": "static", "tier": {"effort": "low"}})
    for eng, present in (("llama.cpp", True), ("tensorfold", True), ("generic", False)):
        b = body()
        ap = sp.apply_decision(b, p.decide(sp.extract(b), b), sp.ENGINES[eng])
        assert ("reasoning_effort" in ap.body) is present


# ── invariants ──

def test_messages_and_tools_untouched():
    b = body(turns(4) + [call("bash", 1), result(1, "(exit code 3)")])
    snap = copy.deepcopy(b)
    _, ap = run("sandwich", b)
    assert b == snap                              # input not mutated
    for k in snap:
        if k not in ap.changes:
            assert ap.body[k] == snap[k]
    assert set(ap.changes) == {"reasoning_budget_tokens"}


def test_max_tokens_never_raised():
    b = body(cap=4000)
    p = sp.Static(sp.Tier())
    d = sp.Decision("x", max_tokens=32768)
    ap = sp.apply_decision(b, d, sp.ENGINES["llama.cpp"])
    assert ap.body["max_tokens"] == 4000
    ap = sp.apply_decision(b, sp.Decision("x", max_tokens=1000), sp.ENGINES["llama.cpp"])
    assert ap.body["max_tokens"] == 1000
    assert p.decide(sp.extract(b), b).max_tokens is None


def test_client_thinking_off_is_kept():
    """The runner's forced-act turn sends enable_thinking=false: never re-enabled,
    and no budget is written for a turn that does not think."""
    b = body(turns(3) + [{"role": "assistant", "content": ""},
                         {"role": "user", "content": FX["capped_think_nudge"] + "\n\n" + FX["force_act_note"]}],
             thinking=False)
    p = sp.build({"kind": "static", "tier": {"thinking": True, "budget": 2000}})
    ap = sp.apply_decision(b, p.decide(sp.extract(b), b), sp.ENGINES["llama.cpp"])
    assert ap.body["chat_template_kwargs"] == {"enable_thinking": False}
    assert "reasoning_budget_tokens" not in ap.body


def test_budget_clamped_below_cap():
    b = body(cap=1500)
    p = sp.build({"kind": "static", "tier": {"budget": 5000}})
    ap = sp.apply_decision(b, p.decide(sp.extract(b), b), sp.ENGINES["llama.cpp"])
    assert ap.body["reasoning_budget_tokens"] == 1500 - sp.MIN_ANSWER_ROOM
    _, ap = run("sandwich", body(cap=1000))       # deep: room is at most half the cap
    assert ap.body["reasoning_budget_tokens"] == 500
    _, ap = run("sandwich", body(cap=None))       # no cap, answer-room tier: nothing sent
    assert ap.changes == {}


def test_tensorfold_zero_budget_not_sent():
    b = body()
    p = sp.build({"kind": "static", "tier": {"budget": 0}})
    ap = sp.apply_decision(b, p.decide(sp.extract(b), b), sp.ENGINES["tensorfold"])
    assert "thinking_budget" not in ap.body
    ap = sp.apply_decision(b, p.decide(sp.extract(b), b), sp.ENGINES["llama.cpp"])
    assert ap.body["reasoning_budget_tokens"] == 0     # llama.cpp: 0 = close at once


def test_deterministic_and_sha():
    b = body(turns(7) + [call("bash", 1), result(1, "x\n(exit code 1)")])
    outs = {json.dumps(run("sandwich", copy.deepcopy(b))[1].body, sort_keys=True) for _ in range(5)}
    assert len(outs) == 1
    e = sp.ENGINES["llama.cpp"]
    assert sp.policy_sha(sp.build("sandwich"), e) == sp.policy_sha(sp.build("sandwich"), e)
    assert sp.policy_sha(sp.build("sandwich"), e) != sp.policy_sha(sp.build("sandwich_off"), e)
    assert sp.policy_sha(sp.build("sandwich"), e) != sp.policy_sha(sp.build("sandwich", 1.0), e)


def test_temperature_override():
    _, ap = run("passthrough", body())
    assert ap.changes == {}
    p = sp.build("passthrough", temperature=1.0)
    b = body()
    ap = sp.apply_decision(b, p.decide(sp.extract(b), b), sp.ENGINES["llama.cpp"])
    assert ap.changes == {"temperature": [0.6, 1.0]}
    p = sp.build("sandwich", temperature=1.0)
    ap = sp.apply_decision(b, p.decide(sp.extract(b), b), sp.ENGINES["llama.cpp"])
    assert ap.body["temperature"] == 1.0 and ap.body["reasoning_budget_tokens"] == 6144


def test_fit_max_tokens():
    small = body()
    big = body([{"role": "user", "content": "x" * 600_000}])
    assert run("passthrough", small, fit=262144)[1].changes == {}     # fits: never raised
    _, ap = run("passthrough", big, fit=262144)
    est = int(sp.extract(big).prompt_chars / 3.0 * 1.1) + 16 * sp.extract(big).n_messages
    assert ap.body["max_tokens"] == max(1024, min(CAP, 262144 - est))
    huge = body([{"role": "user", "content": "x" * 900_000}])
    assert run("passthrough", huge, fit=262144)[1].body["max_tokens"] == 1024   # floor
    _, ap = run("sandwich", big, fit=262144)      # the budget follows the fitted cap
    assert ap.body["reasoning_budget_tokens"] <= ap.body["max_tokens"] - sp.MIN_ANSWER_ROOM


def test_answer_room_follows_the_fitted_cap():
    """U037-4: under --fit-context the answer room is kept at the cap sent,
    min(room, cap // 2), not computed at the client's 8,192 and then clamped
    to 256 tokens of answer."""
    eng = sp.ENGINES["tensorfold"]
    for pol, h, room in (("answer_room", [], 4096),                 # static
                         ("sandwich", [], 2048),                    # plan->deep
                         ("sandwich", turns(3), 4096)):             # default->normal
        b = body(h)
        d = sp.build(pol).decide(sp.extract(b), b)
        assert d.answer_room == room and d.budget == CAP - room
        for fit in (3000, 1024, 6000):
            ap = sp.apply_decision(b, d, eng, fit_cap=fit)
            assert ap.body["max_tokens"] == fit
            assert ap.body["thinking_budget"] == fit - min(room, fit // 2)
            assert fit - ap.body["thinking_budget"] >= min(room, fit // 2)
        ap = sp.apply_decision(b, d, eng)                          # no fitting: as before
        assert ap.body["thinking_budget"] == CAP - room and "max_tokens" not in ap.changes
    # a fixed-budget tier carries no room: still only clamped below the cap
    b = body(cap=16384)
    d = sp.build("budget_8k").decide(sp.extract(b), b)
    assert d.answer_room is None
    assert sp.apply_decision(b, d, eng, fit_cap=4000).body["thinking_budget"] == 4000 - sp.MIN_ANSWER_ROOM
    # a Decision max_tokens cut is a lowered cap too
    b = body()
    d = sp.build("answer_room").decide(sp.extract(b), b)
    ap = sp.apply_decision(b, dataclasses.replace(d, max_tokens=2000), eng)
    assert ap.body["thinking_budget"] == 1000


def test_policy_file(tmp_path):
    f = tmp_path / "p.json"
    f.write_text(json.dumps({"name": "mine", "kind": "sandwich", "tiers": {
        "deep": {"budget": 7000}, "normal": {"budget": 3000}, "light": {"budget": 500}}}))
    p = sp.build(str(f))
    assert p.name == "mine"
    b = body()
    assert sp.apply_decision(b, p.decide(sp.extract(b), b), sp.ENGINES["llama.cpp"]).body[
        "reasoning_budget_tokens"] == 7000
    with pytest.raises(ValueError):
        sp.Sandwich({"deep": sp.Tier()})


# ── the proxy over loopback ──

@pytest.fixture
def engine():
    e = FakeEngine("llama", chunks=10)
    yield e
    e.stop()


def start_proxy(upstream: str, policy="sandwich", engine="llama.cpp", **kw):
    return schedule_proxy.ScheduleProxy(upstream, sp.build(policy), sp.ENGINES[engine], **kw).start()


def post(url: str, b: dict | bytes, headers: dict | None = None, path="/v1/chat/completions"):
    u = url.split("//", 1)[1]
    host, port = u.split(":")
    c = http.client.HTTPConnection(host, int(port), timeout=30)
    data = b if isinstance(b, bytes) else json.dumps(b).encode()
    c.request("POST", path, body=data, headers={"Content-Type": "application/json", **(headers or {})})
    r = c.getresponse()
    out = r.status, dict(r.getheaders()), r.read()
    c.close()
    return out


def test_proxy_rewrites_and_logs(engine, tmp_path):
    log = tmp_path / "d.jsonl"
    px = start_proxy(engine.url, log_path=str(log))
    try:
        b = body(turns(2) + [call("bash", 1), result(1, "(exit code 1)")])
        st, _, data = post(px.url, b)
        assert st == 200 and json.loads(data)["choices"][0]["message"]["content"]
        got = engine.requests[-1]["body"]
        assert got["reasoning_budget_tokens"] == 6144
        assert got["messages"] == b["messages"] and got["tools"] == b["tools"]
        rec = json.loads(log_lines(log)[-1])
        assert rec["rule"] == "fail->deep" and rec["status"] == 200 and rec["sha"] == px.sha
        assert rec["features"]["turn"] == 4 and rec["finish_reason"] == "stop"
        assert rec["reasoning_chars"] == len("thinking")
        assert '"messages"' not in json.dumps(rec) and "exit code" not in json.dumps(rec)   # no text logged
    finally:
        px.stop()


class RawRecorder:
    """Records raw request bytes and headers; answers by a script."""

    def __init__(self, respond=None):
        self.seen: list[tuple[str, dict, bytes]] = []
        self.respond = respond or (lambda path, hdrs, raw: (200, {"Content-Type": "application/json"},
                                                            b'{"choices":[]}'))
        rec = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _do(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                rec.seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}, raw))
                code, hdrs, out = rec.respond(self.path, self.headers, raw)
                self.send_response(code)
                for k, v in hdrs.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            do_GET = do_POST = _do

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


def test_passthrough_is_byte_identical():
    rr = RawRecorder()
    px = start_proxy(rr.url, policy="passthrough")
    try:
        raw = json.dumps(body(turns(3)), indent=1, ensure_ascii=False).encode()
        post(px.url, raw, {"X-OpenBeast-Gate-Defaults": "off", "Authorization": "Bearer k1"})
        path, hdrs, got = rr.seen[-1]
        assert got == raw and path == "/v1/chat/completions"
        assert hdrs["x-openbeast-gate-defaults"] == "off" and hdrs["authorization"] == "Bearer k1"
        post(px.url, b"not json at all")                     # non-JSON body: forwarded as is
        assert rr.seen[-1][2] == b"not json at all"
        post(px.url, b'{"x":1}', path="/v1/embeddings")       # other paths: untouched
        assert rr.seen[-1][2] == b'{"x":1}' and rr.seen[-1][0] == "/v1/embeddings"
    finally:
        px.stop()
        rr.stop()


def test_lone_surrogate_survives():
    rr = RawRecorder()
    px = start_proxy(rr.url)
    try:
        raw = b'{"model":"m","max_tokens":8192,"messages":[{"role":"user","content":"a\\ud800b"}]}'
        st, _, _ = post(px.url, raw)
        assert st == 200
        assert json.loads(rr.seen[-1][2])["messages"][0]["content"] == "a\ud800b"
    finally:
        px.stop()
        rr.stop()


def test_api_key_replaced(engine):
    rr = RawRecorder()
    px = start_proxy(rr.url, policy="passthrough", api_key="upstream-key")
    try:
        post(px.url, body(), {"Authorization": "Bearer not-needed"})
        assert rr.seen[-1][1]["authorization"] == "Bearer upstream-key"
    finally:
        px.stop()
        rr.stop()


def _sse_lines(raw: bytes) -> list[bytes]:
    return [ln for ln in raw.split(b"\n") if ln.startswith(b"data:")]


def test_streaming_passes_through(tmp_path):
    eng = FakeEngine("llama", chunks=12, tok_ms=40)
    log = tmp_path / "s.jsonl"
    px = start_proxy(eng.url, log_path=str(log))
    try:
        b = body(stream=True, stream_options={"include_usage": True})
        _, _, direct = post(eng.url, b)
        host, port = px.url.split("//")[1].split(":")
        c = http.client.HTTPConnection(host, int(port), timeout=30)
        c.request("POST", "/v1/chat/completions", body=json.dumps(b).encode(),
                  headers={"Content-Type": "application/json"})
        r = c.getresponse()
        assert r.status == 200 and r.getheader("Content-Type") == "text/event-stream"
        reads = []
        while True:
            data = r.read1(65536)
            if not data:
                break
            reads.append(data)
        c.close()
        # chunks arrive as they are made: a proxy that buffered the whole reply
        # would hand it over in one piece. Counted, not timed, so a loaded host
        # cannot fail it (review U079-8).
        assert len(reads) > 1, reads
        assert _sse_lines(b"".join(reads)) == _sse_lines(direct)
        rec = json.loads(log_lines(log)[-1])
        assert rec["stream"] and rec["finish_reason"] == "stop" and rec["usage"]["completion_tokens"] == 12
        assert rec["content_chars"] == sum(len(f"tok{i} ") for i in range(12))
        assert eng.requests[-1]["body"]["reasoning_budget_tokens"] == 6144
    finally:
        px.stop()
        eng.stop()


@pytest.mark.parametrize("fault,status", [("http_429", 429), ("http_500", 500), ("overflow_400", 400),
                                          ("http_401", 401)])
def test_errors_pass_through(engine, fault, status):
    px = start_proxy(engine.url)
    try:
        st_d, h_d, direct = post(engine.url, body(), {"X-Fake-Fault": fault})
        st, h, via = post(px.url, body(), {"X-Fake-Fault": fault})
        assert st == st_d == status and via == direct
        if status == 429:
            assert h.get("Retry-After") == "1"
    finally:
        px.stop()


def test_upstream_down_is_502():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    px = start_proxy(f"http://127.0.0.1:{port}")
    try:
        st, _, data = post(px.url, body())
        assert st == 502 and json.loads(data)["error"]["code"] == 502
    finally:
        px.stop()


def test_refusal_falls_back_once(tmp_path):
    def respond(path, hdrs, raw):
        b = json.loads(raw)
        if b.get("thinking_budget"):
            return 400, {"Content-Type": "application/json"}, json.dumps(
                {"error": {"message": "thinking_budget is not supported by this engine"}}).encode()
        return 200, {"Content-Type": "application/json"}, json.dumps(
            {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}).encode()
    rr = RawRecorder(respond)
    log = tmp_path / "r.jsonl"
    px = start_proxy(rr.url, engine="tensorfold", log_path=str(log))
    try:
        st, _, _ = post(px.url, body())
        assert st == 200
        assert len(rr.seen) == 2
        assert "thinking_budget" in json.loads(rr.seen[0][2])
        assert "thinking_budget" not in json.loads(rr.seen[1][2])
        rec = json.loads(log_lines(log)[-1])
        assert rec["refused_fallback"] == ["thinking_budget"]
        # an unrelated 400 is passed through, not retried
        rr.respond = lambda p, h, r: (400, {"Content-Type": "application/json"},
                                      b'{"error":{"message":"context overflow"}}')
        st, _, data = post(px.url, body())
        assert st == 400 and b"overflow" in data and len(rr.seen) == 3
    finally:
        px.stop()
        rr.stop()


def test_get_paths_and_stats(engine):
    px = start_proxy(engine.url)
    try:
        host, port = px.url.split("//")[1].split(":")
        for path in ("/v1/models", "/_schedule/stats"):
            c = http.client.HTTPConnection(host, int(port), timeout=10)
            c.request("GET", path)
            r = c.getresponse()
            j = json.loads(r.read())
            c.close()
            assert r.status == 200
        assert j["policy"] == "sandwich" and j["sha"] == px.sha and j["requests"] == 1
    finally:
        px.stop()


def test_concurrent_requests_do_not_bleed(engine):
    px = start_proxy(engine.url)
    try:
        cases = [body(), body(turns(3)), body(turns(3) + [call("write_file", 1), result(1, "Wrote 1 bytes to x")]),
                 body(turns(3) + [call("bash", 1), result(1, "(exit code 1)")])]
        cases = [copy.deepcopy(c) for c in cases * 4]
        for i, c in enumerate(cases):
            c["model"] = f"m{i}"
        with concurrent.futures.ThreadPoolExecutor(8) as ex:
            list(ex.map(lambda c: post(px.url, c), cases))
        want = {f"m{i}": run("sandwich", c)[1].body["reasoning_budget_tokens"] for i, c in enumerate(cases)}
        got = {r["body"]["model"]: r["body"]["reasoning_budget_tokens"] for r in engine.requests}
        assert got == want
    finally:
        px.stop()


def test_added_latency_is_negligible(tmp_path):
    """Direct vs through the proxy, 120 sequential requests on loopback with an
    agent-sized body (62 messages, ~100K characters). The proxy's own decision time
    (added_ms in the log) and the end-to-end difference are both small next to
    a turn (seconds). The end-to-end bound needs an idle host, so it runs
    only with OPENBEAST_PERF_TESTS=1 (tests/conftest.py)."""
    eng = FakeEngine("llama")
    log = tmp_path / "l.jsonl"
    px = start_proxy(eng.url, log_path=str(log))
    try:
        h = []
        for i in range(30):
            h += [call("bash", i, json.dumps({"command": "x" * 200})), result(i, "y" * 3000)]
        b = body(h)
        for _ in range(5):                                  # warm up
            post(eng.url, b), post(px.url, b)
        d, p = [], []
        for _ in range(120):
            t = time.perf_counter(); post(eng.url, b); d.append(time.perf_counter() - t)
            t = time.perf_counter(); post(px.url, b); p.append(time.perf_counter() - t)
        added = (statistics.median(p) - statistics.median(d)) * 1000
        recs = [json.loads(x) for x in log_lines(log, 125)]
        decide = statistics.median(r["added_ms"] for r in recs)
        print(f"\nmedian direct {statistics.median(d)*1000:.2f} ms, via proxy {statistics.median(p)*1000:.2f} ms, "
              f"added {added:.2f} ms; decision {decide:.3f} ms")
        assert decide < 10.0                 # the proxy's own code, from its log
        if os.environ.get("OPENBEAST_PERF_TESTS") == "1":   # end-to-end wall bound: opt-in (U079-8)
            assert added < 25.0
    finally:
        px.stop()
        eng.stop()


# ── the real runner, unchanged, through the proxy ──

def test_real_runner_through_proxy(tmp_path):
    pytest.importorskip("openai")
    eng = FakeEngine("llama")
    log = tmp_path / "r.jsonl"
    px = start_proxy(eng.url, log_path=str(log))
    try:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("OPENBEAST_", "BEAST_"))}
        env.update(OPENBEAST_AGENT_MAX_TOKENS="8192", OPENBEAST_AGENT_THINKING="on",
                   HOME=str(tmp_path), OPENBEAST_AGENT_INFERENCE_URL=px.url + "/v1")
        r = subprocess.run([sys.executable, str(ROOT / "agents/runner.py"), "--base-url", px.url + "/v1",
                            "--max-iter", "6", "--workdir", str(tmp_path), "--log-dir", str(tmp_path / "logs"),
                            "say hello"], env=env, capture_output=True, text=True, timeout=120)
        assert "[iter 6/6]" in r.stdout, r.stdout[-2000:] + r.stderr[-2000:]
        recs = [json.loads(x) for x in log_lines(log, 6)]
        assert [x["features"]["turn"] for x in recs] == [1, 2, 3, 4, 5, 6]
        # turn 1 plans; 2-3 are ordinary; 4-6 carry the runner's turns notice
        assert [x["rule"] for x in recs] == ["plan->deep"] + ["default->normal"] * 2 + ["verify->deep"] * 3
        assert [x["features"]["turns_left"] for x in recs[3:]] == [3, 2, 1]
        sent = [x["body"] for x in eng.requests if x["path"].endswith("/chat/completions")]
        assert [s["reasoning_budget_tokens"] for s in sent] == [6144, 4096, 4096, 6144, 6144, 6144]
        assert all(s["max_tokens"] == 8192 and s["temperature"] == 0.6 for s in sent)
        assert all(s["chat_template_kwargs"] == {"enable_thinking": True} for s in sent)
    finally:
        px.stop()
        eng.stop()


# ── the knob probe ──

class KnobEngine(RawRecorder):
    """Thinks 20,000 chars unless told otherwise; `mode` says what it honours."""

    def __init__(self, mode: str):
        def respond(path, hdrs, raw):
            if path == "/v1/models":
                return 200, {"Content-Type": "application/json"}, json.dumps(
                    {"data": [{"id": "m", "capabilities": {"thinking_budget": mode == "honour"}}]}).encode()
            if path == "/props":
                return 404, {}, b""
            b = json.loads(raw)
            think = 0 if mode == "nothink" else 20_000
            if (b.get("chat_template_kwargs") or {}).get("enable_thinking") is False and mode == "honour":
                think = 0
            for k in ("reasoning_budget_tokens", "thinking_budget"):
                if k in b:
                    if mode == "refuse":
                        return 400, {"Content-Type": "application/json"}, b'{"error":{"message":"no budget"}}'
                    if mode == "honour":
                        think = min(think, b[k] * 3)
            msg = {"content": "1, 2", "reasoning_content": "r" * think}
            if mode == "inline":          # no reasoning parser: the think block stays in content
                msg = {"content": "<think>" + "r" * think + "</think>1, 2"}
            return 200, {"Content-Type": "application/json"}, json.dumps({"choices": [{
                "message": msg, "finish_reason": "stop"}],
                "usage": {"completion_tokens": think // 3 + 5}}).encode()
        super().__init__(respond)


@pytest.mark.parametrize("mode,budget,off", [("honour", "HONOURED", "HONOURED"),
                                             ("ignore", "IGNORED", "IGNORED"),
                                             ("refuse", "REFUSED", "IGNORED")])
def test_probe_verdicts(mode, budget, off):
    k = KnobEngine(mode)
    try:
        res = probe_knobs.probe(k.url, "m", sp.ENGINES["tensorfold"], pad_chars=1000)
        assert res["verdicts"]["budget"] == budget and res["verdicts"]["off"] == off
        assert res["server"]["capabilities"]["thinking_budget"] is (mode == "honour")
        sent = json.loads(k.seen[-1][2])
        assert len(sent["messages"][0]["content"]) > 1000          # the pad reached the engine
    finally:
        k.stop()


@pytest.mark.parametrize("mode,budget,off", [("nothink", "INCONCLUSIVE", "INCONCLUSIVE"),
                                             ("inline", "IGNORED", "IGNORED")])
def test_probe_off_is_not_vacuous(mode, budget, off):
    """U037-9: a base that did not think cannot prove thinking off, and a
    think left inline in content counts as reasoning."""
    k = KnobEngine(mode)
    try:
        res = probe_knobs.probe(k.url, "m", sp.ENGINES["tensorfold"], pad_chars=0)
        assert res["verdicts"]["budget"] == budget and res["verdicts"]["off"] == off
        if mode == "inline":
            assert res["runs"]["base"]["reasoning_chars"] == 20_000
            assert res["runs"]["base"]["content_chars"] == len("1, 2")
            assert res["runs"]["base"]["inline_think"] is True
    finally:
        k.stop()


def test_probe_split_inline_think():
    f = probe_knobs._split_inline_think
    assert f("plain") == (0, 5)
    assert f("<think>abc</think>ok") == (3, 2)
    assert f("<think>abc") == (3, 0)                  # cut at the cap mid-think
    assert f("abc</think>ok") == (3, 2)               # the template opened the block


def test_probe_unreachable_is_error_not_traceback(capsys):
    """U037-10: a refused connection (or a timeout) is status 0 and ERROR, and
    main() prints every run and exits 1 instead of a traceback."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                       # nothing listens there now
    url = f"http://127.0.0.1:{port}"
    res = probe_knobs.probe(url, "m", sp.ENGINES["tensorfold"], timeout=5)
    assert {r["status"] for r in res["runs"].values()} == {0}
    assert all(r["error"] for r in res["runs"].values())
    assert res["verdicts"] == {"budget": "ERROR", "off": "ERROR"}
    assert probe_knobs.main(["--url", url, "--model", "m", "--engine", "tensorfold",
                             "--timeout", "5"]) == 1
    out = capsys.readouterr().out
    assert "verdict budget: ERROR" in out and "verdict off: ERROR" in out


def test_explain_sha_is_the_serving_sha(tmp_path, capsys):
    """U037-12: --explain prints the sha a serving proxy with the same options logs."""
    f = tmp_path / "b.json"
    f.write_text(json.dumps(body(turns(2))))
    for fit_args, fit, strip_args, strip in (([], None, [], True),
                                             (["--fit-context", "262144"], 262144, [], True),
                                             ([], None, ["--no-strip-on-refusal"], False)):
        assert schedule_proxy.main(["--explain", str(f), "--engine", "tensorfold",
                                    "--policy", "sandwich", *fit_args, *strip_args]) == 0
        got = json.loads(capsys.readouterr().out)["sha"]
        px = schedule_proxy.ScheduleProxy("http://127.0.0.1:9", sp.build("sandwich"),
                                          sp.ENGINES["tensorfold"], fit_ctx=fit,
                                          strip_on_refusal=strip)
        try:
            assert got == px.sha
        finally:
            px.srv.server_close()


def test_remote_listen_with_a_key_is_refused(monkeypatch, capsys):
    """U037-3: the proxy injects --api-key-env's key on every method and path,
    so binding it off loopback is refused unless --allow-remote-listen."""
    monkeypatch.setenv("SCHED_TEST_KEY", "k")
    for listen in ("0.0.0.0:0", "192.0.2.7:18091", "[::]:18091"):
        with pytest.raises(SystemExit) as e:
            schedule_proxy.main(["--upstream", "http://127.0.0.1:9", "--listen", listen,
                                 "--api-key-env", "SCHED_TEST_KEY"])
        assert e.value.code == 2
        assert "not loopback" in capsys.readouterr().err
    lb = schedule_proxy._is_loopback
    assert lb("127.0.0.1") and lb("127.8.9.10") and lb("::1") and lb("localhost") and lb("LOCALHOST")
    assert not lb("0.0.0.0") and not lb("") and not lb("::") and not lb("example.test")
    assert not lb("198.51.100.1")


def test_explain_cli(tmp_path, capsys):
    f = tmp_path / "b.json"
    f.write_text(json.dumps(body(turns(2) + [call("bash", 1), result(1, "(exit code 1)")])))
    assert schedule_proxy.main(["--explain", str(f), "--engine", "tensorfold", "--policy", "sandwich"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["rule"] == "fail->deep" and out["changes"]["thinking_budget"] == ["<absent>", 6144]


def test_run_arm_wrapper(tmp_path):
    """run_arm.sh: starts the proxy, substitutes {sched}, points the campaign's
    --base-url at the proxy, logs, and stops the proxy afterwards."""
    eng = FakeEngine("llama")
    stub = tmp_path / "campaign_stub.py"
    stub.write_text(
        "import json, os, sys, urllib.request\n"
        f"sys.path.insert(0, {str(ROOT / 'evals')!r})\n"
        "import campaign\n"
        "args = sys.argv[1:]\n"
        "open(sys.argv[0] + '.args', 'w').write(json.dumps(args))\n"
        "base = args[args.index('--base-url') + 1]\n"
        "camp = campaign.load_campaign('v5-thinking-first')\n"
        "json.dump({'tag': os.environ.get('OPENBEAST_SCHED_PROXY'),\n"
        "           'stats': campaign._sched_stats(base),\n"
        "           'ar': campaign.sched_problems(camp, ['T2_ar'], base),\n"
        "           'rb': campaign.sched_problems(camp, ['T2_rb'], base)},\n"
        "          open(sys.argv[0] + '.sched', 'w'))\n"
        "b = {'model': 'm', 'max_tokens': 8192, 'messages': [{'role': 'user', 'content': 'hi'}]}\n"
        "urllib.request.urlopen(urllib.request.Request(base + '/chat/completions', json.dumps(b).encode(),\n"
        "                       {'Content-Type': 'application/json'})).read()\n"
        "sys.exit(3)\n")
    try:
        r = subprocess.run(["bash", str(ROOT / "evals/proxies/run_arm.sh"), "--upstream", eng.url,
                            "--engine", "tensorfold", "--policy", "answer_room", "--log-dir", str(tmp_path / "logs"),
                            "--", "--only", "T2", "--model-name", "X sched:{sched}"],
                           env={**os.environ, "CAMPAIGN_PY": str(stub), "PY": sys.executable},
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 3, r.stderr                    # the campaign's exit code
        args = json.loads((tmp_path / "campaign_stub.py.args").read_text())
        assert args[0] == "run" and args[1:3] == ["--only", "T2"]
        name = args[args.index("--model-name") + 1]
        assert name.startswith("X sched:answer_room@") and len(name.split("@")[1]) == 12
        assert args[args.index("--base-url") + 1].startswith("http://127.0.0.1:")
        assert eng.requests[-1]["body"]["thinking_budget"] == 4096
        # U037-2: the campaign sees the policy tag, and the proxy at --base-url
        # confirms it, so T2_ar passes and T2_rb (budget_8k) is refused.
        sched = json.loads((tmp_path / "campaign_stub.py.sched").read_text())
        assert sched["tag"] == "answer_room@" + name.split("@")[1]
        assert sched["stats"]["policy"] == "answer_room" and sched["stats"]["sha"] == name.split("@")[1]
        assert sched["ar"] == [] and len(sched["rb"]) == 1 and "budget_8k" in sched["rb"][0]
        logs = list((tmp_path / "logs").glob("schedule-answer_room-*.jsonl"))
        assert len(logs) == 1 and json.loads(logs[0].read_text())["sha"] == name.split("@")[1]
        port = int(args[args.index("--base-url") + 1].split(":")[2].split("/")[0])
        with pytest.raises(OSError):                          # the proxy is gone
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
    finally:
        eng.stop()
