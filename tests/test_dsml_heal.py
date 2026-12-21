#!/usr/bin/env python3
"""agents/dsml_heal.py: beast-gate's repair of DSML tool calls that leaked
into reply text (GATE_DSML_HEAL).

  - the leaked variant seen 2026-12-20 (`<｜DSML｜ calls>` / `<｜DSML｜ invoke`)
    and the canonical block both parse to calls; values follow patch 0100
  - a cut, unclosed, unknown-tool or text-wrapped block is never a call
  - streamed: split at any byte boundary and per token, the block becomes a
    tool_calls delta with finish_reason tool_calls; text before it stays;
    a stream with no block is relayed byte for byte; a block that does not
    parse comes back as the same text
  - non-streamed: content becomes tool_calls

Run: python3 -m pytest tests/test_dsml_heal.py -q
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agents"))
import dsml_heal as dh  # noqa: E402

TOOLS = {"bash", "read"}
LEAKED = ('<｜DSML｜ calls>\n<｜DSML｜ invoke name="bash">\n'
          '<｜DSML｜ parameter name="command" string="true">cd /x && git log --oneline -8 | head -40'
          '</｜DSML｜ parameter>\n</｜DSML｜ invoke>\n</｜DSML｜ calls>')
CANON = ('<｜DSML｜tool_calls>\n<｜DSML｜invoke name="read">\n'
         '<｜DSML｜parameter name="path" string="true">a.txt</｜DSML｜parameter>\n'
         '<｜DSML｜parameter name="limit" string="false">20</｜DSML｜parameter>\n'
         '<｜DSML｜parameter name="raw">{"a": [1, 2]}</｜DSML｜parameter>\n'
         '</｜DSML｜invoke>\n<｜DSML｜invoke name="bash">\n'
         '<｜DSML｜parameter name="command" string="true">ls</｜DSML｜parameter>\n'
         '</｜DSML｜invoke>\n</｜DSML｜tool_calls>')


def test_the_leaked_variant_parses():
    calls = dh.parse_block(LEAKED, TOOLS)
    assert calls == [{"name": "bash", "arguments": json.dumps(
        {"command": "cd /x && git log --oneline -8 | head -40"})}]


def test_the_canonical_block_and_value_rules():
    calls = dh.parse_block(CANON, TOOLS)
    assert [c["name"] for c in calls] == ["read", "bash"]
    assert json.loads(calls[0]["arguments"]) == {"path": "a.txt", "limit": 20, "raw": {"a": [1, 2]}}


def test_what_is_never_a_call():
    cut = LEAKED[:LEAKED.index("</｜DSML｜ parameter>")]           # cut by the output cap
    assert dh.parse_block(cut, TOOLS) is None
    assert dh.parse_block(LEAKED.replace("</｜DSML｜ invoke>", ""), TOOLS) is None
    assert dh.parse_block(LEAKED, {"read"}) is None                 # tool not offered
    assert dh.parse_block(LEAKED, set()) is None                    # no tools at all
    assert dh.parse_block(LEAKED + "\nand then some prose", TOOLS) is None
    assert dh.parse_block("<｜DSML｜ calls>\n</｜DSML｜ calls>", TOOLS) is None
    assert dh.parse_block('<｜DSML｜ calls><｜DSML｜ invoke name="bash"><｜DSML｜ bogus>x'
                          '</｜DSML｜ bogus></｜DSML｜ invoke></｜DSML｜ calls>', TOOLS) is None
    assert dh.parse_block("x = 1 < 2", TOOLS) is None


# ---- streaming ----

def _sse(contents, finish="stop", reasoning=None, usage=True):
    evs = [{"id": "c1", "object": "chat.completion.chunk", "model": "m",
            "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}]}]
    for r in reasoning or []:
        evs.append({"id": "c1", "object": "chat.completion.chunk", "model": "m",
                    "choices": [{"index": 0, "delta": {"reasoning_content": r}, "finish_reason": None}]})
    for c in contents:
        evs.append({"id": "c1", "object": "chat.completion.chunk", "model": "m",
                    "choices": [{"index": 0, "delta": {"content": c}, "finish_reason": None}]})
    evs.append({"id": "c1", "object": "chat.completion.chunk", "model": "m",
                "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
    if usage:
        evs.append({"id": "c1", "object": "chat.completion.chunk", "model": "m", "choices": [],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 7}})
    raw = b"".join(b"data: " + json.dumps(e, ensure_ascii=False).encode() + b"\n\n" for e in evs)
    return raw + b"data: [DONE]\n\n"


def _run(raw, step, tools=TOOLS):
    h = dh.StreamHealer(tools)
    out = b"".join(h.feed(raw[i:i + step]) for i in range(0, len(raw), step)) + h.close()
    return out, h


def _read(out):
    text, calls, fins, done, usage = "", {}, [], False, None
    for ev in out.split(b"\n\n"):
        ev = ev.strip()
        if not ev:
            continue
        assert ev.startswith(b"data: "), ev
        p = ev[6:]
        if p == b"[DONE]":
            done = True
            continue
        o = json.loads(p)
        usage = o.get("usage") or usage
        for ch in o["choices"]:
            d = ch["delta"]
            text += d.get("content") or ""
            for tc in d.get("tool_calls") or []:
                c = calls.setdefault(tc["index"], {"name": "", "arguments": ""})
                c["name"] += tc["function"].get("name") or ""
                c["arguments"] += tc["function"].get("arguments") or ""
            if ch.get("finish_reason"):
                fins.append(ch["finish_reason"])
    return text, calls, fins, done, usage


def _tokens(s, n=3):
    return [s[i:i + n] for i in range(0, len(s), n)]


def test_a_streamed_leak_becomes_a_tool_call_at_any_split():
    raw = _sse(["Let me check the repo.\n\n"] + _tokens(LEAKED), reasoning=["think"])
    for step in (1, 7, 64, len(raw)):
        out, h = _run(raw, step)
        text, calls, fins, done, usage = _read(out)
        assert text == "Let me check the repo.\n\n", (step, text)
        assert "DSML" not in out.decode()
        assert list(calls.values()) == [{"name": "bash", "arguments": json.dumps(
            {"command": "cd /x && git log --oneline -8 | head -40"})}]
        assert fins == ["tool_calls"] and done and usage["completion_tokens"] == 7
        assert h.healed == 1
        assert b'"reasoning_content": "think"' in out


def test_a_stream_without_a_block_is_relayed_byte_for_byte():
    raw = _sse(["Hello", " world", ", no tools here."])
    for step in (1, 5, len(raw)):
        out, h = _run(raw, step)
        assert out == raw and h.healed == 0


def test_a_lone_angle_bracket_is_held_then_sent():
    raw = _sse(["if a <", " b then", " x <", "｜not dsml"])
    out, h = _run(raw, 3)
    text, calls, fins, *_ = _read(out)
    assert text == "if a < b then x <｜not dsml" and not calls and fins == ["stop"]


def test_a_block_that_does_not_parse_comes_back_as_text():
    cut = LEAKED[:LEAKED.index("</｜DSML｜ parameter>")]
    raw = _sse(["ok "] + _tokens(cut), finish="length")
    out, h = _run(raw, 11)
    text, calls, fins, *_ = _read(out)
    assert text == "ok " + cut and not calls and fins == ["length"] and h.healed == 0
    out, h = _run(_sse(_tokens(LEAKED)), 5, tools={"read"})              # bash not offered
    text, calls, fins, *_ = _read(out)
    assert text == LEAKED and not calls and fins == ["stop"]


def test_engine_tool_calls_keep_their_indexes():
    tc = {"index": 0, "id": "call_a", "type": "function", "function": {"name": "read", "arguments": "{}"}}
    evs = [{"id": "c", "choices": [{"index": 0, "delta": {"tool_calls": [tc]}, "finish_reason": None}]},
           {"id": "c", "choices": [{"index": 0, "delta": {"content": LEAKED}, "finish_reason": "stop"}]}]
    raw = b"".join(b"data: " + json.dumps(e, ensure_ascii=False).encode() + b"\n\n" for e in evs)
    out, h = _run(raw, 9)
    _, calls, fins, *_ = _read(out)
    assert sorted(calls) == [0, 1] and calls[1]["name"] == "bash" and fins == ["tool_calls"]


# ---- non-streamed ----

def test_a_json_reply_is_repaired():
    body = {"id": "x", "choices": [{"index": 0, "finish_reason": "stop", "message": {
        "role": "assistant", "content": "Checking.\n" + LEAKED}}], "usage": {"completion_tokens": 3}}
    new, n = dh.heal_json(json.dumps(body, ensure_ascii=False).encode(), TOOLS)
    o = json.loads(new)
    m = o["choices"][0]["message"]
    assert n == 1 and m["content"] == "Checking." and o["choices"][0]["finish_reason"] == "tool_calls"
    assert m["tool_calls"][0]["function"]["name"] == "bash" and m["tool_calls"][0]["id"].startswith("call_dsml_")
    assert o["usage"] == {"completion_tokens": 3}
    plain = json.dumps({"choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}]}).encode()
    assert dh.heal_json(plain, TOOLS) is None


# ---- through beast-gate (agents/edge.py) ----

import importlib  # noqa: E402

import pytest  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_edge import DEVICE_KEY, _registry  # noqa: E402

TOOL_DEF = [{"type": "function", "function": {"name": "bash", "parameters": {"type": "object"}}}]


@pytest.fixture
def gate(tmp_path, monkeypatch):
    def make(heal_env=None):
        monkeypatch.setenv("OPENBEAST_REPO_DIR", str(tmp_path))
        monkeypatch.delenv("OPENBEAST_EDGE_ALLOW_ANON", raising=False)
        monkeypatch.delenv("OPENBEAST_API_KEY", raising=False)
        if heal_env is None:
            monkeypatch.delenv("OPENBEAST_GATE_DSML_HEAL", raising=False)
        else:
            monkeypatch.setenv("OPENBEAST_GATE_DSML_HEAL", heal_env)
        import edge as _edge
        importlib.reload(_edge)
        _registry(tmp_path)
        return _edge
    return make


def _upstream(edge, chunks, ctype="text/event-stream"):
    class _Resp:
        status_code = 200
        headers = {"content-type": ctype}

        async def aiter_raw(self):
            for c in chunks:
                yield c

        async def aclose(self):
            pass

    class _Client:
        def build_request(self, method, url, content=None, headers=None):
            return object()

        async def send(self, req, stream=False):
            return _Resp()

        async def aclose(self):
            pass

    @edge.asynccontextmanager
    async def _lifespan(a):
        a.state.client = _Client()
        a.state.registry = edge.Registry()
        a.state.limiter = edge.Limiter()
        yield

    edge.app.router.lifespan_context = _lifespan


def _post(edge, body, headers=None):
    with TestClient(edge.app) as c:
        return c.post("/v1/chat/completions", json=body,
                      headers={"Authorization": f"Bearer {DEVICE_KEY}", **(headers or {})})


def _split(raw, n=13):
    return [raw[i:i + n] for i in range(0, len(raw), n)]


def test_the_gate_repairs_a_streamed_leak_by_default(gate):
    edge = gate()
    assert edge.DSML_HEAL is True
    raw = _sse(["Checking.\n"] + _tokens(LEAKED))
    _upstream(edge, _split(raw))
    r = _post(edge, {"model": "m", "stream": True, "messages": [], "tools": TOOL_DEF})
    text, calls, fins, done, _ = _read(r.content)
    assert r.status_code == 200 and text == "Checking.\n" and fins == ["tool_calls"] and done
    assert calls[0]["name"] == "bash"
    assert sum(edge._METRICS["dsml_healed"].values()) == 1


@pytest.mark.parametrize("why", ["flag off", "eval header", "no tools", "tool_choice none"])
def test_the_gate_leaves_the_reply_alone(gate, why):
    edge = gate("off" if why == "flag off" else None)
    raw = _sse(_tokens(LEAKED))
    _upstream(edge, _split(raw))
    body = {"model": "m", "stream": True, "messages": [], "tools": TOOL_DEF}
    if why == "no tools":
        body.pop("tools")
    if why == "tool_choice none":
        body["tool_choice"] = "none"
    hdrs = {"x-openbeast-gate-defaults": "off"} if why == "eval header" else None
    r = _post(edge, body, hdrs)
    assert r.content == raw, why
    assert not edge._METRICS["dsml_healed"]


def test_the_gate_repairs_a_json_reply(gate):
    edge = gate("on")
    body = {"id": "x", "choices": [{"index": 0, "finish_reason": "stop", "message": {
        "role": "assistant", "content": LEAKED}}], "usage": {"prompt_tokens": 2, "completion_tokens": 3}}
    raw = json.dumps(body, ensure_ascii=False).encode()
    _upstream(edge, _split(raw, 50), ctype="application/json")
    r = _post(edge, {"model": "m", "messages": [], "tools": TOOL_DEF})
    o = r.json()
    assert o["choices"][0]["finish_reason"] == "tool_calls"
    assert o["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "bash"
    assert o["choices"][0]["message"]["content"] is None


# ---- unoffered names (the 2026-12-20 cause: `bash` where OpenCode offers `shell`) ----

OPENCODE = {"shell": (frozenset({"command", "description", "timeout"}), frozenset({"command"})),
            "openbeast-tools_bash": (frozenset({"command", "timeout"}), frozenset({"command"})),
            "read": (frozenset({"filePath", "offset", "limit"}), frozenset({"filePath"})),
            "openbeast-tools_edit_file": (frozenset({"path", "old", "new"}), frozenset({"path"}))}


def test_an_unoffered_name_maps_to_the_one_tool_it_means():
    calls = dh.parse_block(LEAKED, OPENCODE)
    assert [c["name"] for c in calls] == ["openbeast-tools_bash"]          # the MCP prefix first
    only_shell = {"shell": OPENCODE["shell"]}
    assert dh.parse_block(LEAKED, only_shell)[0]["name"] == "shell"         # else the synonym
    assert dh.resolve_name("edit_file", {"path": "a"}, OPENCODE) == "openbeast-tools_edit_file"


def test_no_single_fit_stays_text():
    two = {"a_bash": OPENCODE["openbeast-tools_bash"], "b_bash": OPENCODE["openbeast-tools_bash"]}
    assert dh.parse_block(LEAKED, two) is None                               # ambiguous
    wrong_args = {"openbeast-tools_bash": (frozenset({"cmd"}), frozenset({"cmd"}))}
    assert dh.parse_block(LEAKED, wrong_args) is None                        # arguments do not fit
    plan_mode = {"read": OPENCODE["read"], "grep": (None, frozenset())}
    write = LEAKED.replace('name="bash"', 'name="write"')
    assert dh.parse_block(write, plan_mode) is None                          # withheld on purpose


def test_the_gate_maps_an_unoffered_bash_through_opencode_tools(gate):
    edge = gate()
    tools = [{"type": "function", "function": {"name": n, "parameters": {
        "type": "object", "properties": {k: {"type": "string"} for k in props},
        "required": sorted(req)}}} for n, (props, req) in OPENCODE.items()]
    _upstream(edge, _split(_sse(_tokens(LEAKED))))
    r = _post(edge, {"model": "m", "stream": True, "messages": [], "tools": tools})
    _, calls, fins, *_ = _read(r.content)
    assert fins == ["tool_calls"] and calls[0]["name"] == "openbeast-tools_bash", r.content[:300]
