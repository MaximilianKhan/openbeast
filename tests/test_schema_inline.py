#!/usr/bin/env python3
"""agents/schema_inline.py and beast-gate's GATE_SCHEMA_INLINE.

TensorFold cannot enforce tool_choice "required" on a tool schema with
`$ref` ("Cannot find field $defs in #/$defs/PlanStep", 2026-12-20, NVIDIA
NOCA's planner). The gate inlines local refs; the schema means the same.

  - NOCA's planner schema loses every $ref and $defs, keeps its meaning
  - sibling keywords beside $ref survive; nested and chained refs resolve
  - recursive, dangling, non-local and oversized cases stay exactly as sent
  - through the gate (2026-12-23): OFF by default; on when the serve declares
    it (.run/gate-serve.json schema_compat, live), an explicit
    OPENBEAST_GATE_SCHEMA_INLINE wins either way, and eval requests
    (X-OpenBeast-Gate-Defaults: off) are never touched

Run: python3 -m pytest tests/test_schema_inline.py -q
"""
from __future__ import annotations

import copy
import importlib
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agents"))
import schema_inline as si  # noqa: E402

NOCA_PLAN = {
    "$defs": {"PlanStep": {"additionalProperties": False, "type": "object", "required": ["id"],
                           "properties": {"id": {"type": "string", "pattern": "^[A-Za-z0-9]"},
                                          "profile": {"anyOf": [{"enum": ["computer_use", "browser_use"], "type": "string"},
                                                                {"type": "null"}], "default": None}}}},
    "additionalProperties": False, "type": "object", "required": ["steps"],
    "properties": {"steps": {"items": {"$ref": "#/$defs/PlanStep"}, "minItems": 1, "type": "array"},
                   "requirements": {"items": {"type": "string"}, "type": "array"}}}


def test_noca_planner_schema_is_inlined():
    out, changed = si.inline(copy.deepcopy(NOCA_PLAN))
    assert changed and "$ref" not in json.dumps(out) and "$defs" not in out
    assert out["properties"]["steps"]["items"] == NOCA_PLAN["$defs"]["PlanStep"]
    assert out["properties"]["steps"]["minItems"] == 1 and out["required"] == ["steps"]


def test_siblings_chains_and_definitions():
    s = {"definitions": {"A": {"$ref": "#/definitions/B"}, "B": {"type": "integer"}},
         "type": "object", "properties": {"x": {"$ref": "#/definitions/A", "description": "an x"}}}
    out, changed = si.inline(s)
    assert changed and out["properties"]["x"] == {"type": "integer", "description": "an x"}
    assert "definitions" not in out


@pytest.mark.parametrize("schema", [
    {"$defs": {"N": {"type": "object", "properties": {"next": {"$ref": "#/$defs/N"}}}}, "$ref": "#/$defs/N"},  # recursive
    {"type": "object", "properties": {"x": {"$ref": "#/$defs/Missing"}}},                                     # dangling
    {"type": "object", "properties": {"x": {"$ref": "https://example.com/s.json"}}},                          # not local
    {"type": "object", "properties": {"x": {"$ref": "#/properties/y"}, "y": {"type": "string"}}},             # not $defs
])
def test_what_stays_as_sent(schema):
    out, changed = si.inline(copy.deepcopy(schema))
    assert not changed and out == schema


def test_oversized_stays_as_sent(monkeypatch):
    monkeypatch.setattr(si, "MAX_INLINED_BYTES", 100)
    out, changed = si.inline(copy.deepcopy(NOCA_PLAN))
    assert not changed and out == NOCA_PLAN


def test_unanchored_patterns_are_dropped_anchored_kept():
    sch = {"type": "object", "properties": {
        "desc": {"type": "string", "minLength": 1, "pattern": "\\S"},
        "id": {"type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$"},
        "half": {"type": "string", "pattern": "^abc"},
        "esc": {"type": "string", "pattern": "^a\\$"},
        "lit": {"enum": [{"pattern": "\\S"}]}}}
    assert si.drop_unanchored(sch) == 3
    p = sch["properties"]
    assert "pattern" not in p["desc"] and p["desc"]["minLength"] == 1
    assert p["id"]["pattern"] == "^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$"
    assert "pattern" not in p["half"] and "pattern" not in p["esc"]          # "\\$" is a literal $
    assert p["lit"]["enum"] == [{"pattern": "\\S"}]                          # values are not schemas


def test_required_properties_move_to_the_front():
    sch = {"type": "object", "required": ["id"], "properties": {
        "description": {"type": "string"}, "id": {"type": "string"}, "profile": {"type": "string"},
        "nested": {"type": "object", "required": ["b"], "properties": {"a": {}, "b": {}}}}}
    assert si.required_first(sch) == 2
    assert list(sch["properties"]) == ["id", "description", "profile", "nested"]
    assert list(sch["properties"]["nested"]["properties"]) == ["b", "a"]
    assert si.required_first(sch) == 0                                         # already in order


def test_inline_tools_counts_and_skips_plain():
    body = {"tools": [{"type": "function", "function": {"name": "propose_plan", "parameters": copy.deepcopy(NOCA_PLAN)}},
                      {"type": "function", "function": {"name": "clarify", "parameters": {"type": "object"}}}]}
    assert si.inline_tools(body) == 1
    assert "$ref" not in json.dumps(body) and body["tools"][1]["function"]["parameters"] == {"type": "object"}


# ---- through the gate ----

from starlette.testclient import TestClient  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_edge import DEVICE_KEY, _registry  # noqa: E402


def _declare(tmp_path, compat):
    """The serve's declaration, as beast-spark / start.sh write it (None: no file)."""
    import gate_limits
    path = gate_limits.serve_path_for(str(tmp_path / ".run"))
    if compat is None:
        gate_limits.write(path, {}, gate_limits.clean_serve)
    else:
        gate_limits.write(path, {"schema_compat": compat, "serve": "test"}, gate_limits.clean_serve)


@pytest.fixture
def gate(tmp_path, monkeypatch):
    def make(env=None, declared=None):
        _declare(tmp_path, declared)
        monkeypatch.setenv("OPENBEAST_REPO_DIR", str(tmp_path))
        monkeypatch.delenv("OPENBEAST_EDGE_ALLOW_ANON", raising=False)
        monkeypatch.delenv("OPENBEAST_API_KEY", raising=False)
        monkeypatch.delenv("OPENBEAST_GATE_SCHEMA_INLINE", raising=False)
        if env is not None:
            monkeypatch.setenv("OPENBEAST_GATE_SCHEMA_INLINE", env)
        import edge as _edge
        importlib.reload(_edge)
        _registry(tmp_path)
        seen = {}

        class _Resp:
            status_code = 200
            headers = {"content-type": "application/json"}

            async def aiter_raw(self):
                yield b'{"choices":[{"message":{"content":"ok"},"finish_reason":"stop"}]}'

            async def aclose(self):
                pass

        class _Client:
            def build_request(self, method, url, content=None, headers=None):
                seen["body"] = json.loads(content)
                return object()

            async def send(self, req, stream=False):
                return _Resp()

            async def aclose(self):
                pass

        @_edge.asynccontextmanager
        async def _lifespan(a):
            a.state.client = _Client()
            a.state.registry = _edge.Registry()
            a.state.limiter = _edge.Limiter()
            yield

        _edge.app.router.lifespan_context = _lifespan
        return _edge, seen
    return make


def _post(edge, headers=None):
    body = {"model": "m", "messages": [{"role": "user", "content": "plan"}], "tool_choice": "required",
            "tools": [{"type": "function", "function": {"name": "propose_plan", "parameters": copy.deepcopy(NOCA_PLAN)}}]}
    with TestClient(edge.app) as c:
        return c.post("/v1/chat/completions", json=body,
                      headers={"Authorization": f"Bearer {DEVICE_KEY}", **(headers or {})})


def _inlined(seen):
    return seen["body"]["tools"][0]["function"]["parameters"] != NOCA_PLAN


def test_the_gate_inlines_when_the_serve_declares_it(gate):
    edge, seen = gate(declared=True)
    assert _post(edge).status_code == 200
    assert "$ref" not in json.dumps(seen["body"]["tools"])
    step = seen["body"]["tools"][0]["function"]["parameters"]["properties"]["steps"]["items"]["properties"]
    assert "pattern" not in step["id"]          # "^[A-Za-z0-9]" has no closing $: dropped
    assert sum(edge._METRICS["schemas_inlined"].values()) == 1
    assert edge.live_schema_inline() == (True, "serve")


@pytest.mark.parametrize("env,declared,want,source", [
    (None, None, False, "default"),     # nothing declares: off (Max 2026-12-23)
    (None, False, False, "serve"),      # an engine that does the pass itself (Mia v1.6.1, patch 0123)
    (None, True, True, "serve"),
    ("off", True, False, "env"),        # the explicit env wins over the serve, both ways
    ("on", False, True, "env"),
    ("on", None, True, "env"),
    ("bogus", True, True, "serve"),     # not on/off: the serve decides
])
def test_who_decides(gate, env, declared, want, source):
    edge, seen = gate(env, declared)
    assert edge.live_schema_inline() == (want, source)
    assert _post(edge).status_code == 200
    assert _inlined(seen) is want


@pytest.mark.parametrize("env,declared", [(None, True), ("on", None), ("on", True)])
def test_eval_requests_are_never_touched(gate, env, declared):
    edge, seen = gate(env, declared)
    assert _post(edge, {"x-openbeast-gate-defaults": "off"}).status_code == 200
    assert seen["body"]["tools"][0]["function"]["parameters"] == NOCA_PLAN
    assert not edge._METRICS["schemas_inlined"]


def test_the_declaration_is_live(gate, tmp_path):
    """A switch rewrites .run/gate-serve.json; the running gate follows it on the next request."""
    edge, seen = gate()
    _post(edge)
    assert not _inlined(seen)
    _declare(tmp_path, True)
    _post(edge)
    assert _inlined(seen)
    _declare(tmp_path, False)
    _post(edge)
    assert not _inlined(seen)
    _declare(tmp_path, None)
    assert edge.live_schema_inline() == (False, "default")
