#!/usr/bin/env python3
"""beast-gate (agents/edge.py) — the identity-aware inference edge.

These tests pin the security contract that makes the gate worth having:
fail-closed auth, a strict path allowlist, client tenancy knobs stripped,
per-device admission control, and an audit trail that records cost without
recording content or key material.

Run: python3 -m pytest tests/test_edge.py -q
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import sys

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "agents"))

DEVICE_KEY = "a" * 64
REVOKED_KEY = "b" * 64


def _registry(tmp_path, *, slot=None, rate=None, revoked=False):
    run = tmp_path / ".run"
    run.mkdir(exist_ok=True)
    reg = {
        "version": 1,
        "devices": [
            {"id": "laptop", "label": "Test laptop",
             "key_sha256": hashlib.sha256(DEVICE_KEY.encode()).hexdigest(),
             "enrolled_at": "2026-07-30T00:00:00Z", "revoked_at": None,
             "slot": slot, "rate_limit_per_min": rate, "last_seen": None},
            {"id": "stolen", "label": "Lost laptop",
             "key_sha256": hashlib.sha256(REVOKED_KEY.encode()).hexdigest(),
             "enrolled_at": "2026-07-30T00:00:00Z",
             "revoked_at": "2026-07-30T01:00:00Z" if revoked else None,
             "slot": None, "rate_limit_per_min": None, "last_seen": None},
        ],
    }
    (run / "clients.json").write_text(json.dumps(reg))
    return run / "clients.json"


@pytest.fixture
def edge(tmp_path, monkeypatch):
    """Fresh module bound to a scratch REPO_DIR (module-level config).

    Locality is proven by a token file, NOT by the peer address — see
    _local_token. So the DEFAULT in these tests is a remote caller, which is
    the honest default: behind `tailscale serve` every tailnet caller arrives
    from 127.0.0.1, and an earlier peer-based check therefore protected
    nothing. Tests meaning "rig-local tooling" pass _local_headers().
    """
    monkeypatch.setenv("OPENBEAST_REPO_DIR", str(tmp_path))
    monkeypatch.delenv("OPENBEAST_EDGE_ALLOW_ANON", raising=False)
    monkeypatch.delenv("OPENBEAST_API_KEY", raising=False)
    monkeypatch.setenv("OPENBEAST_EDGE_RATE_LIMIT", "120")
    monkeypatch.setenv("OPENBEAST_EDGE_MAX_INFLIGHT", "2")
    import edge as _edge
    importlib.reload(_edge)
    return _edge


def _local_headers(edge):
    """Headers proving rig-local access (what start.sh/doctor/healthcheck send)."""
    return {"X-OpenBeast-Local": edge._local_token()}


class _FakeResponse:
    def __init__(self, status=200, body=b'{"usage":{"prompt_tokens":10,'
                                        b'"completion_tokens":5}}'):
        self.status_code = status
        self.headers = {"content-type": "application/json"}
        self._body = body

    async def aiter_raw(self):
        yield self._body

    async def aclose(self):
        pass


def _stub_upstream(edge, captured):
    """Capture what the gate would send upstream; never make a real call."""
    class _Client:
        def build_request(self, method, url, content=None, headers=None):
            captured["method"] = method
            captured["url"] = url
            captured["content"] = content
            captured["headers"] = headers or {}
            return object()

        async def send(self, req, stream=False):
            return _FakeResponse()

        async def get(self, url, timeout=None):
            class R:
                status_code = 200
                text = '{"status":"ok"}'
            return R()

        async def aclose(self):
            pass

    app = edge.app
    orig = edge._lifespan

    @edge.asynccontextmanager
    async def _lifespan(a):
        a.state.client = _Client()
        a.state.registry = edge.Registry()
        a.state.limiter = edge.Limiter()
        yield

    app.router.lifespan_context = _lifespan
    return orig


class TestAuthFailsClosed:
    def test_no_registry_is_closed_not_open(self, edge):
        # The 2026-07-17 RBAC lesson: absent config must never mean "open".
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            r = c.post("/v1/chat/completions", json={"messages": []})
        assert r.status_code == 401
        assert "no_registry" in r.text

    def test_anon_opt_in_allows(self, tmp_path, monkeypatch):
        monkeypatch.setenv("OPENBEAST_REPO_DIR", str(tmp_path))
        monkeypatch.setenv("OPENBEAST_EDGE_ALLOW_ANON", "true")
        import edge as _edge
        importlib.reload(_edge)
        _stub_upstream(_edge, {})
        with TestClient(_edge.app) as c:
            r = c.post("/v1/chat/completions", json={"messages": []})
        assert r.status_code == 200

    def test_auth_matrix(self, edge, tmp_path):
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            assert c.post("/v1/chat/completions",
                          json={"messages": []}).status_code == 401
            assert c.post("/v1/chat/completions", json={"messages": []},
                          headers={"Authorization": "Bearer wrong"}
                          ).status_code == 401
            assert c.post("/v1/chat/completions", json={"messages": []},
                          headers={"Authorization": f"Bearer {DEVICE_KEY}"}
                          ).status_code == 200

    def test_revoked_device_refused_without_restart(self, edge, tmp_path):
        path = _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            assert c.post("/v1/chat/completions", json={"messages": []},
                          headers={"Authorization": f"Bearer {REVOKED_KEY}"}
                          ).status_code == 200
            # Revoke on disk mid-flight; the gate hot-reloads on mtime.
            data = json.loads(path.read_text())
            for d in data["devices"]:
                if d["id"] == "stolen":
                    d["revoked_at"] = "2026-07-30T02:00:00Z"
            os.utime(path, (0, 0))          # force a different mtime
            path.write_text(json.dumps(data))
            assert c.post("/v1/chat/completions", json={"messages": []},
                          headers={"Authorization": f"Bearer {REVOKED_KEY}"}
                          ).status_code == 401

    def test_corrupt_registry_keeps_last_good_map(self, edge, tmp_path):
        path = _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            assert c.post("/v1/chat/completions", json={"messages": []},
                          headers={"Authorization": f"Bearer {DEVICE_KEY}"}
                          ).status_code == 200
            path.write_text("{ this is not json")
            os.utime(path, None)
            # Must not fall back to "no registry => 401 for everyone" churn
            # NOR open up; the last good map stands.
            assert c.post("/v1/chat/completions", json={"messages": []},
                          headers={"Authorization": f"Bearer {DEVICE_KEY}"}
                          ).status_code == 200


class TestPathAllowlist:
    @pytest.mark.parametrize("path", [
        "/lora-adapters",        # global model mutation
        "/slots",                # other tenants' metadata
        "/props",
        "/v1/stream/abc",        # read/cancel another generation
        "/infill",
        "/tokenize",
        "/apply-template",
        "/metrics",
    ])
    def test_dangerous_routes_are_404(self, edge, tmp_path, path):
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            r = c.get(path, headers={"Authorization": f"Bearer {DEVICE_KEY}"})
        # 404 not 403: a remote caller learns nothing about what exists.
        assert r.status_code == 404

    def test_allowed_routes_pass(self, edge, tmp_path):
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            for p in ("/v1/models", "/v1/chat/completions"):
                r = c.post(p, json={"messages": []},
                           headers={"Authorization": f"Bearer {DEVICE_KEY}"})
                assert r.status_code == 200, p


class TestTenancyKnobs:
    def test_client_id_slot_is_stripped(self, edge, tmp_path):
        _registry(tmp_path)
        cap = {}
        _stub_upstream(edge, cap)
        with TestClient(edge.app) as c:
            c.post("/v1/chat/completions",
                   json={"messages": [], "id_slot": 7},
                   headers={"Authorization": f"Bearer {DEVICE_KEY}"})
        sent = json.loads(cap["content"])
        # Unauthenticated upstream: wraps modulo slot count onto someone
        # else's slot AND jumps the deferred queue. Never forwarded.
        assert "id_slot" not in sent

    _INTERNAL = {"chat_parser": "x" * 32, "chat_format": 3,
                 "generation_prompt": "<|im_start|>assistant",
                 "message_delimiters": ["<a>", "<b>"]}

    @pytest.mark.parametrize("path,base", [
        ("/v1/chat/completions", {"messages": [{"role": "user",
                                                "content": "hi"}]}),
        ("/v1/completions", {"prompt": "hi"}),
        ("/v1/embeddings", {"input": "hi"}),
    ])
    def test_server_internal_knobs_are_stripped(self, edge, tmp_path,
                                                path, base):
        # Review R10-01: `chat_parser` reaches CVE-2026-107183 (a UAF in
        # llama.cpp < b11393) on our pin; none of these are OpenAI fields.
        _registry(tmp_path)
        cap = {}
        _stub_upstream(edge, cap)
        with TestClient(edge.app) as c:
            r = c.post(path, json={**base, **self._INTERNAL},
                       headers={"Authorization": f"Bearer {DEVICE_KEY}"})
        assert r.status_code == 200
        sent = json.loads(cap["content"])
        for k in self._INTERNAL:
            assert k not in sent, k
        for k, v in base.items():
            assert sent[k] == v

    def test_ordinary_openai_fields_pass_through_unchanged(self, edge,
                                                           tmp_path):
        # Negative control: the strip touches only the named knobs.
        _registry(tmp_path)
        cap = {}
        _stub_upstream(edge, cap)
        body = {"model": "m", "messages": [{"role": "user", "content": "hi"}],
                "temperature": 0.2, "top_p": 0.9, "max_tokens": 64,
                "stop": ["\n\n"], "seed": 7, "n": 1,
                "tools": [{"type": "function",
                           "function": {"name": "f", "parameters": {}}}],
                "tool_choice": "auto",
                "response_format": {"type": "json_object"},
                "logit_bias": {"50256": -100}, "user": "u",
                "presence_penalty": 0.1, "frequency_penalty": 0.1,
                # a client option (assistant prefill), not server plumbing:
                # stripping it broke prefill through the gate
                "continue_final_message": True,
                # a nested `chat_format` is message content, not a knob
                "metadata": {"chat_format": "kept"}}
        with TestClient(edge.app) as c:
            c.post("/v1/chat/completions", json=body,
                   headers={"Authorization": f"Bearer {DEVICE_KEY}"})
        assert json.loads(cap["content"]) == body

    def test_server_side_affinity_is_injected(self, edge, tmp_path):
        _registry(tmp_path, slot=3)
        cap = {}
        _stub_upstream(edge, cap)
        with TestClient(edge.app) as c:
            c.post("/v1/chat/completions",
                   json={"messages": [], "id_slot": 7},
                   headers={"Authorization": f"Bearer {DEVICE_KEY}"})
        assert json.loads(cap["content"])["id_slot"] == 3

    def test_boolean_slot_is_not_a_slot_index(self, edge, tmp_path):
        # JSON true is a Python int subclass: without the guard it would be
        # forwarded as id_slot=1 — pinning the device onto slot 1.
        _registry(tmp_path, slot=True)
        cap = {}
        _stub_upstream(edge, cap)
        with TestClient(edge.app) as c:
            c.post("/v1/chat/completions",
                   json={"messages": [], "id_slot": 7},
                   headers={"Authorization": f"Bearer {DEVICE_KEY}"})
        assert "id_slot" not in json.loads(cap["content"])

    def test_streaming_requests_get_include_usage(self, edge, tmp_path):
        # Streaming is the default chat path; without include_usage upstream
        # never emits a usage chunk and every metered token reads null.
        _registry(tmp_path)
        cap = {}
        _stub_upstream(edge, cap)
        with TestClient(edge.app) as c:
            c.post("/v1/chat/completions",
                   json={"messages": [], "stream": True},
                   headers={"Authorization": f"Bearer {DEVICE_KEY}"})
            sent = json.loads(cap["content"])
            assert sent["stream_options"] == {"include_usage": True}
            # A caller's own stream_options are MERGED, not replaced.
            c.post("/v1/chat/completions",
                   json={"messages": [], "stream": True,
                         "stream_options": {"include_usage": False,
                                            "other": 1}},
                   headers={"Authorization": f"Bearer {DEVICE_KEY}"})
            sent = json.loads(cap["content"])
            assert sent["stream_options"] == {"include_usage": True, "other": 1}
            # Negative control: a non-streaming body is left alone.
            c.post("/v1/chat/completions", json={"messages": []},
                   headers={"Authorization": f"Bearer {DEVICE_KEY}"})
            assert "stream_options" not in json.loads(cap["content"])

    def test_device_key_never_reaches_upstream(self, edge, tmp_path):
        _registry(tmp_path)
        cap = {}
        _stub_upstream(edge, cap)
        with TestClient(edge.app) as c:
            c.post("/v1/chat/completions", json={"messages": []},
                   headers={"Authorization": f"Bearer {DEVICE_KEY}"})
        assert DEVICE_KEY not in json.dumps(cap["headers"])

    def test_conversation_id_is_namespaced_per_device(self, edge, tmp_path):
        _registry(tmp_path)
        cap = {}
        _stub_upstream(edge, cap)
        with TestClient(edge.app) as c:
            c.post("/v1/chat/completions", json={"messages": []},
                   headers={"Authorization": f"Bearer {DEVICE_KEY}",
                            "X-Conversation-Id": "shared-guessable-id"})
        sent = cap["headers"].get("X-Conversation-Id")
        # Upstream keys stream sessions on this header with no ownership
        # check — an un-namespaced id lets one device cancel another's.
        assert sent and sent != "shared-guessable-id"


def _nested(depth: int) -> bytes:
    """A chat body carrying a client id_slot plus `depth` levels of junk."""
    return (b'{"id_slot":3,"stream":true,"messages":[],"pad":'
            + b"[" * depth + b"]" * depth + b"}")


class TestBodyFailsClosed:
    """A body the gate cannot parse used to be forwarded VERBATIM — client
    id_slot intact, no include_usage, and (past ~50k nesting levels, where
    Python's json gives up but llama-server's parser does not) a payload
    whose deep copy overflows llama-server's stack. Refuse, never forward."""

    HDR = {"Authorization": f"Bearer {DEVICE_KEY}",
           "Content-Type": "application/json"}

    def _post(self, edge, tmp_path, content, path="/v1/chat/completions"):
        _registry(tmp_path, slot=0)
        cap = {}
        _stub_upstream(edge, cap)
        with TestClient(edge.app) as c:
            r = c.post(path, content=content, headers=self.HDR)
            inflight = _laptop_bucket(edge, c).inflight
        return r, cap, inflight

    def test_deeply_nested_body_never_reaches_upstream(self, edge, tmp_path):
        r, cap, inflight = self._post(edge, tmp_path, _nested(100_000))
        assert r.status_code == 400, r.text
        assert "content" not in cap, "unparseable body was forwarded upstream"
        assert inflight == 0, "400 path leaked the in-flight slot"
        row = json.loads((tmp_path / ".run" / "inference-audit.jsonl")
                         .read_text().strip().splitlines()[-1])
        assert row["status"] == 400 and row["outcome"] == "bad_request"

    def test_depth_cap_boundary(self, edge, tmp_path):
        # Just over the cap is refused BEFORE json.loads (which would parse
        # it fine) — the cap, not Python's recursion limit, is the guard.
        r, cap, _ = self._post(edge, tmp_path,
                               _nested(edge.MAX_JSON_DEPTH))  # +1 for the {}
        assert r.status_code == 400
        assert "content" not in cap
        # Negative control: a body within the cap is sanitized and forwarded.
        r, cap, _ = self._post(edge, tmp_path,
                               _nested(edge.MAX_JSON_DEPTH - 1))
        assert r.status_code == 200
        sent = json.loads(cap["content"])
        assert sent["id_slot"] == 0                  # server-side pin, not 3
        assert sent["stream_options"]["include_usage"] is True

    def test_brackets_inside_strings_do_not_count(self, edge, tmp_path):
        body = json.dumps({"messages": [{"role": "user",
                                         "content": "[" * 500 + '\\"{' * 50}]})
        r, cap, _ = self._post(edge, tmp_path, body.encode())
        assert r.status_code == 200 and "content" in cap

    def test_depth_scan_is_linear_on_unterminated_strings(self, edge):
        # Every '"' opens a string that never closes. The old token regex
        # failed each one and finditer rescanned the tail from the next
        # quote: O(n^2), 128 KB = 24 s of a frozen event loop. 1 MB would
        # have taken ~26 min; linear it is milliseconds.
        import time
        body = b'{"a":' + b'"\\' * (1 << 19)
        t = time.monotonic()
        assert edge._json_too_deep(body) is False
        assert time.monotonic() - t < 1.0
        # Negative control: unterminated tails still cannot hide real depth
        # that PRECEDES them, and brackets inside strings still do not count.
        assert edge._json_too_deep(b"[" * 10 + b'"\\', limit=5) is True
        assert edge._json_too_deep(b'"' + b"[" * 10, limit=5) is False
        assert edge._json_too_deep(b'"[[[[[[\\"[["' + b"[" * 3,
                                   limit=5) is False

    def test_unterminated_string_body_is_refused_fast(self, edge, tmp_path):
        import time
        t = time.monotonic()
        r, cap, _ = self._post(edge, tmp_path,
                               b'{"a":' + b'"\\' * (1 << 19))
        assert r.status_code == 400 and "content" not in cap
        assert time.monotonic() - t < 5.0

    def test_utf16_body_cannot_smuggle_depth_past_the_cap(self, edge, tmp_path):
        # json.loads(bytes) auto-detects UTF-16; "\u2200" encodes as 00 22 —
        # a stray quote byte that desynced the byte-level depth scan, so
        # the 2000-deep pad was counted as string content and forwarded.
        deep = edge.MAX_JSON_DEPTH + 100
        s = ('{"x":"\u2200","pad":' + "[" * deep + "]" * deep
             + ',"z":"\u2200","id_slot":3,"messages":[]}')
        for enc in ("utf-16-le", "utf-16", "utf-32"):
            r, cap, _ = self._post(edge, tmp_path, s.encode(enc))
            assert r.status_code == 400, (enc, r.text)
            assert "content" not in cap
        # Negative control: the same shallow body in UTF-8 (BOM or not) passes.
        ok = '{"x":"\u2200","id_slot":3,"messages":[]}'
        for raw in (ok.encode(), b"\xef\xbb\xbf" + ok.encode()):
            r, cap, _ = self._post(edge, tmp_path, raw)
            assert r.status_code == 200, r.text
            sent = json.loads(cap["content"])
            assert sent["x"] == "\u2200" and sent["id_slot"] == 0

    @pytest.mark.parametrize("content", [
        b"{ this is not json",
        b'[{"id_slot": 3}]',                  # valid JSON, not an object
        b'"just a string"',
        b"\xff\xfe{}",                        # not UTF-8
    ])
    def test_non_object_bodies_are_refused(self, edge, tmp_path, content):
        r, cap, inflight = self._post(edge, tmp_path, content)
        assert r.status_code == 400
        assert "content" not in cap
        assert inflight == 0

    @pytest.mark.parametrize("path", ["/v1/completions", "/v1/embeddings"])
    def test_every_json_endpoint_fails_closed(self, edge, tmp_path, path):
        r, cap, _ = self._post(edge, tmp_path, _nested(100_000), path=path)
        assert r.status_code == 400 and "content" not in cap


def _laptop_bucket(edge, client):
    """Buckets are keyed by ENROLLMENT uid, not the reusable device id."""
    uid = edge.device_uid({"id": "laptop", "enrolled_at": "2026-07-30T00:00:00Z"})
    return client.app.state.limiter._buckets[uid]


class TestSlotAccounting:
    """The in-flight counter is the device's admission budget: any path that
    increments without releasing wedges that device at 429 permanently."""

    def test_slot_released_after_normal_request(self, edge, tmp_path):
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            for _ in range(6):
                r = c.post("/v1/chat/completions", json={"messages": []},
                           headers={"Authorization": f"Bearer {DEVICE_KEY}"})
                assert r.status_code == 200
            b = _laptop_bucket(edge, c)
        assert b.inflight == 0, "in-flight slot leaked across requests"

    def test_slot_released_when_upstream_errors(self, edge, tmp_path):
        _registry(tmp_path)
        cap = {}
        _stub_upstream(edge, cap)
        with TestClient(edge.app) as c:
            async def boom(req, stream=False):
                raise edge.httpx.ConnectError("upstream down")
            c.app.state.client.send = boom
            r = c.post("/v1/chat/completions", json={"messages": []},
                       headers={"Authorization": f"Bearer {DEVICE_KEY}"})
            assert r.status_code == 502
            assert _laptop_bucket(edge, c).inflight == 0

    def test_release_is_idempotent(self, edge):
        b = edge.Bucket(60, 2)
        b.reserve()
        b.release()
        b.release()
        assert b.inflight == 0      # never negative — that would grant extra

    def test_reserve_is_atomic_check_and_increment(self, edge):
        b = edge.Bucket(1000, 2)
        assert b.reserve() is None
        assert b.reserve() is None
        # Third concurrent request must be refused, not admitted-then-counted.
        assert b.reserve() == "max_inflight"
        assert b.inflight == 2


class TestFanOut:
    """EDGE_MAX_INFLIGHT bounds GENERATIONS, not HTTP requests. llama-server
    makes one task per element of a prompt/input array, plus n-1 children
    per prompt — so one admitted request used to be able to fill every slot
    and queue thousands of tasks ahead of every other tenant."""

    HDR = {"Authorization": f"Bearer {DEVICE_KEY}"}

    def _post(self, edge, tmp_path, path, body, hold=0):
        _registry(tmp_path)
        cap = {}
        _stub_upstream(edge, cap)
        with TestClient(edge.app) as c:
            # Prime the bucket (it is created on first contact) so `hold`
            # in-flight units can be taken before the request under test.
            c.get("/v1/models", headers=self.HDR)
            cap.clear()
            b = _laptop_bucket(edge, c)
            for _ in range(hold):
                assert b.reserve() is None
            r = c.post(path, json=body, headers=self.HDR)
            inflight = b.inflight
        return r, cap, inflight

    def test_prompt_array_times_n_is_refused(self, edge, tmp_path):
        r, cap, inflight = self._post(
            edge, tmp_path, "/v1/completions",
            {"prompt": ["x"] * 2000, "n": 4, "max_tokens": 4096})
        assert r.status_code == 400 and "8000 generations" in r.text
        assert "content" not in cap, "fan-out request reached upstream"
        assert inflight == 0

    @pytest.mark.parametrize("path,body", [
        ("/v1/chat/completions", {"messages": [], "n": 3}),
        ("/v1/chat/completions", {"messages": [], "n_cmpl": 3, "n": 1}),
        ("/v1/embeddings", {"input": ["a", "b", "c"]}),
        ("/v1/completions", {"prompt": ["a", "b"], "n": 2}),
    ])
    def test_over_cap_shapes_are_refused(self, edge, tmp_path, path, body):
        r, cap, _ = self._post(edge, tmp_path, path, body)   # cap is 2
        assert r.status_code == 400 and "content" not in cap

    @pytest.mark.parametrize("path,body", [
        # Negative controls: shapes that are ONE generation upstream.
        ("/v1/completions", {"prompt": [1, 2, 3, 4, 5]}),     # token ids
        ("/v1/completions", {"prompt": ["a", 7]}),            # mixed = one
        ("/v1/completions", {"prompt": "plain", "n": True}),  # bool is not n
        ("/v1/embeddings", {"input": "one", "n": 9}),         # no children
        ("/v1/completions", {"prompt": ["a", "b"]}),          # 2 == cap
    ])
    def test_within_cap_is_forwarded(self, edge, tmp_path, path, body):
        r, cap, inflight = self._post(edge, tmp_path, path, body)
        assert r.status_code == 200 and "content" in cap
        assert inflight == 0, "fan-out units not all released"

    def test_fan_out_needs_free_units_not_just_one(self, edge, tmp_path):
        # One generation already in flight: a 2-prompt request needs 2 units
        # and only 1 is free — 429, and nothing it took stays held.
        r, cap, inflight = self._post(edge, tmp_path, "/v1/completions",
                                      {"prompt": ["a", "b"]}, hold=1)
        assert r.status_code == 429 and "content" not in cap
        assert inflight == 1
        # Control: a single-prompt request still fits in the free unit.
        r, cap, inflight = self._post(edge, tmp_path, "/v1/completions",
                                      {"prompt": "a"}, hold=1)
        assert r.status_code == 200

    def test_reserve_more_is_all_or_nothing(self, edge):
        b = edge.Bucket(1000, 3)
        assert b.reserve() is None
        assert b.reserve_more(3) == "max_inflight"
        assert b.inflight == 1                    # took nothing on refusal
        assert b.reserve_more(2) is None
        assert b.inflight == 3
        b.release(3)
        assert b.inflight == 0


class TestRegistryFreshness:
    def test_enrolling_the_first_device_needs_no_restart(self, edge, tmp_path):
        # The gate boots with NO registry (start.sh prints "enroll a device"),
        # then the operator enrolls one. Without a reload on the configured
        # path, that device 401s forever.
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            assert c.post("/v1/chat/completions", json={"messages": []},
                          headers={"Authorization": f"Bearer {DEVICE_KEY}"}
                          ).status_code == 401
            _registry(tmp_path)          # enroll happens now
            assert c.post("/v1/chat/completions", json={"messages": []},
                          headers={"Authorization": f"Bearer {DEVICE_KEY}"}
                          ).status_code == 200

    def test_gate_never_writes_the_registry(self, edge, tmp_path):
        # The authorization source must not be rewritten by the data path:
        # an unlocked read-modify-write here can resurrect a revoked device.
        path = _registry(tmp_path)
        before = path.read_bytes()
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            for _ in range(5):
                c.post("/v1/chat/completions", json={"messages": []},
                       headers={"Authorization": f"Bearer {DEVICE_KEY}"})
        assert path.read_bytes() == before, "gate mutated clients.json"
        # last_seen lands in the gate-owned sidecar instead.
        seen = tmp_path / ".run" / "clients-lastseen.json"
        assert seen.exists() and "laptop" in json.loads(seen.read_text())

    def test_first_touch_writes_even_on_a_freshly_booted_host(self, edge, tmp_path, monkeypatch):
        # Regression: the throttle used 0.0 as the "never touched" sentinel and
        # compared against time.monotonic(), which is time since BOOT. On a host
        # up for less than the interval (CI runners, a rig rebooting), the very
        # first last-seen write for every device was silently skipped.
        _registry(tmp_path)
        reg = edge.Registry(str(tmp_path / ".run" / "clients.json"))
        # edge.time IS the stdlib module: patch it for this one call only, and
        # through monkeypatch so it is restored whatever happens (U083-5).
        with monkeypatch.context() as m:
            m.setattr(edge.time, "monotonic", lambda: 3.0)   # 3 s since boot
            reg.touch("laptop")
        seen = tmp_path / ".run" / "clients-lastseen.json"
        assert seen.exists(), "first touch skipped on a freshly booted host"
        assert "laptop" in json.loads(seen.read_text())

    def test_touch_is_throttled_after_the_first(self, edge, tmp_path):
        _registry(tmp_path)
        reg = edge.Registry(str(tmp_path / ".run" / "clients.json"))
        reg.touch("laptop")
        seen = tmp_path / ".run" / "clients-lastseen.json"
        first = seen.read_text()
        seen.write_text('{"laptop": "sentinel"}')
        reg.touch("laptop")                       # immediately again
        assert seen.read_text() == '{"laptop": "sentinel"}', \
            "touch rewrote inside the throttle window (write amplification)"
        assert first                              # the first one did land

    def test_rate_limit_change_takes_effect_live(self, edge, tmp_path):
        path = _registry(tmp_path, rate=100)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            hdr = {"Authorization": f"Bearer {DEVICE_KEY}"}
            assert c.post("/v1/chat/completions", json={"messages": []},
                          headers=hdr).status_code == 200
            data = json.loads(path.read_text())
            data["devices"][0]["rate_limit_per_min"] = 1
            path.write_text(json.dumps(data))
            os.utime(path, None)
            codes = [c.post("/v1/chat/completions", json={"messages": []},
                            headers=hdr).status_code for _ in range(4)]
        assert 429 in codes, "clients.sh rate change never took effect"


class TestAdmissionControl:
    def test_rate_limit_returns_429(self, edge, tmp_path):
        _registry(tmp_path, rate=2)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            hdr = {"Authorization": f"Bearer {DEVICE_KEY}"}
            codes = [c.post("/v1/chat/completions", json={"messages": []},
                            headers=hdr).status_code for _ in range(4)]
        assert 429 in codes
        assert codes[0] == 200

    def test_health_is_not_rate_limited(self, edge, tmp_path):
        _registry(tmp_path, rate=1)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            hdr = {"Authorization": f"Bearer {DEVICE_KEY}"}
            for _ in range(5):
                assert c.get("/health", headers=hdr).status_code == 200


class TestAuditAndMetrics:
    def test_audit_records_cost_not_content(self, edge, tmp_path):
        _registry(tmp_path)
        _stub_upstream(edge, {})
        secret = "the-user-private-prompt-text"
        with TestClient(edge.app) as c:
            c.post("/v1/chat/completions",
                   json={"messages": [{"role": "user", "content": secret}],
                         "model": "heretic-v2"},
                   headers={"Authorization": f"Bearer {DEVICE_KEY}"})
        audit = (tmp_path / ".run" / "inference-audit.jsonl").read_text()
        assert secret not in audit
        assert DEVICE_KEY not in audit
        row = json.loads(audit.strip().splitlines()[-1])
        assert row["device"] == "laptop"
        assert row["prompt_tokens"] == 10
        assert row["completion_tokens"] == 5
        assert row["model"] == "heretic-v2"
        # Correlation handle + enrollment identity: the two fields that make
        # "who used what, when" answerable across device-id reuse.
        assert row["request_id"] and len(row["request_id"]) == 16
        assert row["device_uid"] == edge.device_uid(
            {"id": "laptop", "enrolled_at": "2026-07-30T00:00:00Z"})

    def test_request_id_is_returned_to_the_caller(self, edge, tmp_path):
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            r = c.post("/v1/chat/completions", json={"messages": []},
                       headers={"Authorization": f"Bearer {DEVICE_KEY}"})
        rid = r.headers.get("x-openbeast-request-id")
        assert rid, "no correlation id returned"
        audit = (tmp_path / ".run" / "inference-audit.jsonl").read_text()
        assert rid in audit, "returned id does not match the audit row"

    def test_reenrolled_device_id_does_not_inherit_history(self, edge, tmp_path):
        # `clients.sh remove laptop-air` then `enroll laptop-air` is a
        # DIFFERENT physical device wearing the same name. It must not inherit
        # the previous holder's audit identity or rate/in-flight counters.
        a = edge.device_uid({"id": "laptop", "enrolled_at": "2026-07-30T00:00:00Z"})
        b = edge.device_uid({"id": "laptop", "enrolled_at": "2026-08-15T09:00:00Z"})
        assert a != b

    def test_authenticated_denials_are_audited(self, edge, tmp_path):
        # A KNOWN device hitting its limit is audited (it has an identity to
        # attribute). Unauthenticated rejects are counted + logged instead —
        # see test_unauth_denials_do_not_grow_the_audit_file.
        _registry(tmp_path, rate=1)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            hdr = {"Authorization": f"Bearer {DEVICE_KEY}"}
            for _ in range(4):
                c.post("/v1/chat/completions", json={"messages": []},
                       headers=hdr)
        audit = (tmp_path / ".run" / "inference-audit.jsonl").read_text()
        assert "rate_limited" in audit

    def test_unauth_denial_is_counted_in_metrics(self, edge, tmp_path):
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            c.post("/v1/chat/completions", json={"messages": []},
                   headers={"Authorization": "Bearer nope"})
            body = c.get("/gate/metrics", headers=_local_headers(edge)).text
        assert 'openbeast_edge_denied_total{reason="bad_key"}' in body

    def test_metrics_exposes_per_device_tokens(self, edge, tmp_path):
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            c.post("/v1/chat/completions", json={"messages": []},
                   headers={"Authorization": f"Bearer {DEVICE_KEY}"})
            body = c.get("/gate/metrics", headers=_local_headers(edge)).text
        assert 'openbeast_edge_prompt_tokens_total{device="laptop"}' in body
        assert DEVICE_KEY not in body

    def test_unauth_denials_do_not_flood_the_stack_log(self, edge, tmp_path,
                                                       capsys, monkeypatch):
        # stdout IS .run/stack.log in daemon mode. A keyless loop used to
        # append one line per request, forever — the unbounded growth the
        # audit file was deliberately protected from.
        _registry(tmp_path)
        _stub_upstream(edge, {})
        clock = [1000.0]
        monkeypatch.setattr(edge, "_clock", lambda: clock[0])
        with TestClient(edge.app) as c:
            for i in range(200):
                # A fresh random-looking key each time: the budget must not
                # be per key, or rotating keys would defeat it.
                c.post("/v1/chat/completions", json={"messages": []},
                       headers={"Authorization": f"Bearer k{i}"})
            burst = capsys.readouterr().out
            clock[0] += edge._DENY_LOG_WINDOW_S + 1
            c.post("/v1/chat/completions", json={"messages": []},
                   headers={"Authorization": "Bearer late"})
            later = capsys.readouterr().out
            body = c.get("/gate/metrics", headers=_local_headers(edge)).text
        denied = [ln for ln in burst.splitlines() if "denied bad_key" in ln]
        # Negative control: the first denials ARE logged (diagnosability).
        assert 1 <= len(denied) <= edge._DENY_LOG_BURST
        assert "suppressed 190 more 'denied bad_key'" in later
        assert "denied bad_key" in later            # new window logs again
        # Metrics still carry the exact count.
        assert 'openbeast_edge_denied_total{reason="bad_key"} 201' in body

    def test_unauth_denials_do_not_grow_the_audit_file(self, edge, tmp_path):
        # The gate is published at the tailnet root, so an unauthenticated
        # caller must not be able to append to the audit file at will.
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            for _ in range(20):
                c.post("/v1/chat/completions", json={"messages": []},
                       headers={"Authorization": "Bearer nope"})
        audit = tmp_path / ".run" / "inference-audit.jsonl"
        assert not audit.exists() or audit.read_text().strip() == ""

    def test_authenticated_refusals_have_a_bounded_audit(self, edge, tmp_path,
                                                         monkeypatch):
        # Review U005-4: an ENROLLED device in a retry loop appended one audit
        # row per 429, unbounded. Now: the first rows of a window, then one
        # summary row with the suppressed count; metrics stay exact.
        _registry(tmp_path, rate=1)
        _stub_upstream(edge, {})
        clock = [1000.0]
        monkeypatch.setattr(edge, "_clock", lambda: clock[0])
        hdr = {"Authorization": f"Bearer {DEVICE_KEY}"}
        audit = tmp_path / ".run" / "inference-audit.jsonl"
        with TestClient(edge.app) as c:
            for _ in range(1000):
                c.post("/v1/chat/completions", json={"messages": []},
                       headers=hdr)
            rows = [json.loads(x) for x in audit.read_text().splitlines()]
            refused = [r for r in rows if r["outcome"] == "rate_limited"]
            # 1 admitted + 999 refused: only the burst is written.
            assert len(refused) == edge._REFUSAL_AUDIT_BURST
            assert len(rows) <= edge._REFUSAL_AUDIT_BURST + 1
            clock[0] += edge._REFUSAL_AUDIT_WINDOW_S + 1
            c.post("/v1/chat/completions", json={"messages": []}, headers=hdr)
            body = c.get("/gate/metrics", headers=_local_headers(edge)).text
        rows = [json.loads(x) for x in audit.read_text().splitlines()]
        summary = [r for r in rows if r["outcome"] == "rate_limited_suppressed"]
        assert len(summary) == 1
        assert summary[0]["suppressed"] == 999 - edge._REFUSAL_AUDIT_BURST
        assert summary[0]["device"] == "laptop" and summary[0]["status"] == 429
        # The new window audits again (diagnosability), right after the summary.
        assert rows[-1]["outcome"] == "rate_limited"
        assert rows[-2]["outcome"] == "rate_limited_suppressed"
        assert 'openbeast_edge_denied_total{reason="rate_limited"} 1000' in body


class TestClientIdentityHeadersNeverReachUpstream:
    """Review X03-5: the gate stripped identity headers from a fixed list,
    so X-OpenWebUI-User-Jwt, X-OpenWebUI-Chat-Id and Tailscale-User-* a
    device typed went upstream. Now the whole family goes, by prefix."""

    def _sent(self, edge, tmp_path, headers):
        _registry(tmp_path)
        captured = {}
        _stub_upstream(edge, captured)
        with TestClient(edge.app) as c:
            r = c.post("/v1/chat/completions", json={"messages": []},
                       headers={"Authorization": f"Bearer {DEVICE_KEY}",
                                **headers})
        assert r.status_code == 200, r.text
        return {k.lower(): v for k, v in captured["headers"].items()}

    def test_identity_family_is_stripped(self, edge, tmp_path):
        hdrs = self._sent(edge, tmp_path, {
            "X-OpenWebUI-User-Jwt": "forged.jwt.token",
            "X-OpenWebUI-Chat-Id": "someone-elses-chat",
            "X-OpenWebUI-User-Role": "admin",
            "Tailscale-User-Login": "admin@example.com",
            "Tailscale-User-Name": "Admin",
            "X-OpenBeast-Device": "not-me",
            "X-OpenBeast-Device-Key": "k" * 32,
            "X-OpenBeast-Local": "guessed-token",
            "X-OpenBeast-Future-Thing": "x",
        })
        leaked = [k for k in hdrs if k.startswith(
            ("x-openwebui-", "tailscale-"))]
        assert leaked == [], leaked
        # The gate's own namespace: only the device id it re-asserts.
        assert [k for k in hdrs if k.startswith("x-openbeast-")] == \
            ["x-openbeast-device"]
        assert hdrs["x-openbeast-device"] == "laptop"

    def test_engine_headers_still_pass(self, edge, tmp_path):
        # Negative control: ordinary headers an engine may read survive, and
        # the request id still passes untouched with HYDRA off.
        hdrs = self._sent(edge, tmp_path, {
            "Accept": "text/event-stream", "User-Agent": "openai-python",
            "X-OpenBeast-Request-Id": "client-chosen",
            "X-Conversation-Id": "conv-1"})
        assert hdrs["accept"] == "text/event-stream"
        assert hdrs["user-agent"] == "openai-python"
        assert hdrs["x-openbeast-request-id"] == "client-chosen"
        assert hdrs["x-conversation-id"] != "conv-1"     # namespaced, kept

    def test_prefixes_are_hydras(self, edge):
        import hydra
        assert hydra._IDENTITY_PREFIXES == edge.IDENTITY_HEADER_PREFIXES


class _ChunkedResponse(_FakeResponse):
    """Upstream that yields its body in 16 KB pieces, as aiter_raw() does."""

    def __init__(self, body: bytes, size: int = 16384):
        super().__init__(body=body)
        self._size = size

    async def aiter_raw(self):
        for i in range(0, len(self._body), self._size):
            yield self._body[i:i + self._size]


def _last_audit(tmp_path) -> dict:
    return json.loads((tmp_path / ".run" / "inference-audit.jsonl")
                      .read_text().strip().splitlines()[-1])


class TestMeteringEdges:
    """The audit is the accountability ledger: a reply the client received
    usage for must not be metered as null, and an aborted stream must not be
    recorded as a clean "ok"."""

    HDR = {"Authorization": f"Bearer {DEVICE_KEY}"}

    def _big_reply(self) -> bytes:
        # ~355 KB non-streaming JSON, logprobs-heavy; llama-server puts usage
        # LAST (nlohmann sorts keys). Content quoting "usage" must not fool
        # the tail parser.
        lp = [{"token": "x", "logprob": -0.1, "top_logprobs": [
            {"token": "y", "logprob": -2.0}] * 20}] * 500
        return json.dumps({
            "choices": [{"message": {"content": 'say "usage": {"a": 1}'},
                         "logprobs": {"content": lp}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 300},
        }).encode()

    def test_oversize_json_reply_is_still_metered(self, edge, tmp_path):
        body = self._big_reply()
        assert len(body) > 262144 + 16384        # really past the buffer
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            c.app.state.client.send = (
                lambda req, stream=False: _async(_ChunkedResponse(body)))
            r = c.post("/v1/chat/completions", json={"messages": []},
                       headers=self.HDR)
        assert r.json()["usage"]["completion_tokens"] == 300
        row = _last_audit(tmp_path)
        assert (row["prompt_tokens"], row["completion_tokens"]) == (1000, 300)
        assert row["outcome"] == "ok"

    def test_usage_from_json_tail_skips_non_objects(self, edge):
        tail = b'..."text":"x","usage":{"prompt_tokens":4,"completion_tokens":2}}'
        assert edge._usage_from_json_tail(tail) == {
            "prompt_tokens": 4, "completion_tokens": 2}
        assert edge._usage_from_json_tail(b'{"usage": 5}') is None
        assert edge._usage_from_json_tail(b'no usage here') is None

    def test_client_abort_is_not_audited_as_ok(self, edge, tmp_path):
        # Drive the handler directly: TestClient buffers the whole body, so
        # it cannot abort mid-stream. Closing the body iterator after one
        # chunk is exactly what Starlette does when the socket goes away.
        import asyncio
        from starlette.requests import Request
        _registry(tmp_path)
        sse = b"".join(b'data: {"choices":[{"delta":{"content":"t"}}]}\n\n'
                       for _ in range(50))
        app = edge.app
        app.state.registry = edge.Registry()
        app.state.limiter = edge.Limiter()

        class _Client:
            def build_request(self, *a, **kw):
                return object()

            async def send(self, req, stream=False):
                return _ChunkedResponse(sse, size=64)

        app.state.client = _Client()
        payload = json.dumps({"messages": [], "stream": True}).encode()

        async def receive():
            return {"type": "http.request", "body": payload,
                    "more_body": False}

        scope = {"type": "http", "method": "POST", "app": app,
                 "path": "/v1/chat/completions", "raw_path": b"",
                 "query_string": b"", "root_path": "", "scheme": "http",
                 "server": ("127.0.0.1", 8090), "client": ("127.0.0.1", 1),
                 "headers": [(b"authorization",
                              f"Bearer {DEVICE_KEY}".encode()),
                             (b"content-type", b"application/json")]}

        async def run(abort: bool):
            resp = await edge.gate(Request(scope, receive))
            it = resp.body_iterator
            if abort:
                await it.__anext__()
                await it.aclose()             # the client hung up
            else:
                async for _ in it:
                    pass
            await resp.background()

        asyncio.run(run(abort=True))
        row = _last_audit(tmp_path)
        assert row["outcome"] == "client_disconnect", row
        assert _laptop_bucket_app(edge, app).inflight == 0
        # Negative control: the same stream read to the end is "ok".
        asyncio.run(run(abort=False))
        assert _last_audit(tmp_path)["outcome"] == "ok"
        # And each request wrote exactly ONE row (the sweep did not add one).
        rows = (tmp_path / ".run" / "inference-audit.jsonl").read_text()
        assert len(rows.strip().splitlines()) == 2


    def test_midstream_upstream_fault_is_not_blamed_on_client(self, edge,
                                                              tmp_path):
        import asyncio
        import httpx
        from starlette.requests import Request
        _registry(tmp_path)
        app = edge.app
        app.state.registry = edge.Registry()
        app.state.limiter = edge.Limiter()

        class _Dying(_ChunkedResponse):
            def __init__(self, exc):
                super().__init__(b'data: {"choices":[]}\n\n' * 4, size=16)
                self._exc = exc

            async def aiter_raw(self):
                async for c in super().aiter_raw():
                    yield c
                    if self._exc is not None:
                        raise self._exc     # llama-server died mid-body

        exc_box = {}

        class _Client:
            def build_request(self, *a, **kw):
                return object()

            async def send(self, req, stream=False):
                return _Dying(exc_box["exc"])

        app.state.client = _Client()
        payload = json.dumps({"messages": [], "stream": True}).encode()

        async def receive():
            return {"type": "http.request", "body": payload,
                    "more_body": False}

        scope = {"type": "http", "method": "POST", "app": app,
                 "path": "/v1/chat/completions", "raw_path": b"",
                 "query_string": b"", "root_path": "", "scheme": "http",
                 "server": ("127.0.0.1", 8090), "client": ("127.0.0.1", 1),
                 "headers": [(b"authorization",
                              f"Bearer {DEVICE_KEY}".encode()),
                             (b"content-type", b"application/json")]}

        async def run():
            resp = await edge.gate(Request(scope, receive))
            try:
                async for _ in resp.body_iterator:
                    pass
            except httpx.HTTPError:
                pass
            await resp.background()

        cases = [(httpx.ReadError("boom"), "upstream_error", 502),
                 (httpx.RemoteProtocolError("peer closed"), "upstream_error",
                  502),
                 (httpx.ReadTimeout("slow"), "upstream_timeout", 504),
                 (None, "ok", 200)]         # negative control
        for exc, outcome, status in cases:
            exc_box["exc"] = exc
            asyncio.run(run())
            row = _last_audit(tmp_path)
            assert (row["outcome"], row["status"]) == (outcome, status), row
            assert _laptop_bucket_app(edge, app).inflight == 0


async def _async(v):
    return v


def _laptop_bucket_app(edge, app):
    uid = edge.device_uid({"id": "laptop", "enrolled_at": "2026-07-30T00:00:00Z"})
    return app.state.limiter._buckets[uid]


class TestIntrospectionAuth:
    """/gate/health and /gate/metrics carry the device roster and per-device
    usage. The gate is mounted at the tailnet ROOT, so remote callers must
    not read them; loopback tooling still must."""

    def _remote(self, edge, tmp_path, path, key=None):
        _registry(tmp_path)
        _stub_upstream(edge, {})
        hdr = {"Authorization": f"Bearer {key}"} if key else {}
        with TestClient(edge.app) as c:
            # No local token => a remote tailnet caller, the default.
            return c.get(path, headers=hdr)

    def test_remote_metrics_without_key_is_404(self, edge, tmp_path):
        assert self._remote(edge, tmp_path, "/gate/metrics").status_code == 404

    def test_remote_metrics_with_valid_device_key_allowed(self, edge, tmp_path):
        r = self._remote(edge, tmp_path, "/gate/metrics", key=DEVICE_KEY)
        assert r.status_code == 200

    def test_remote_health_hides_roster(self, edge, tmp_path):
        r = self._remote(edge, tmp_path, "/gate/health")
        assert r.status_code == 200          # liveness stays public
        assert "devices" not in r.json()     # roster size does not
        assert "upstream" not in r.json()

    def test_peer_address_alone_does_not_grant_introspection(self, edge, tmp_path):
        # THE regression that matters: `tailscale serve` reverse-proxies into
        # 127.0.0.1, so a remote tailnet caller arrives looking exactly like
        # loopback. Any peer-address-based exemption protects nothing.
        #
        # client=("127.0.0.1", ...) is load-bearing. TestClient's DEFAULT peer
        # is "testclient", which is not in any loopback list — so without this
        # the test would pass against the very implementation it exists to
        # catch, i.e. it could not fail. The assertion below is only
        # meaningful because this request genuinely presents as loopback.
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app, client=("127.0.0.1", 54321)) as c:
            assert c.get("/gate/metrics").status_code == 404, (
                "introspection granted on peer address alone — a "
                "tailscale-serve caller would read the device roster")
            # And prove the harness can actually observe the vulnerable
            # behavior: restore a peer-based check and watch it open up.
            import edge as _e
            orig = _e._is_local
            _e._is_local = lambda r: _e._peer(r) in ("127.0.0.1", "::1")
            try:
                vulnerable = c.get("/gate/metrics").status_code
            finally:
                _e._is_local = orig
        assert vulnerable == 200, (
            "harness cannot distinguish the vulnerable implementation — this "
            "test would pass either way and is therefore worthless")

    def test_non_ascii_local_header_does_not_500(self, edge, tmp_path):
        # Starlette decodes header bytes as latin-1 and hmac.compare_digest
        # raises TypeError on non-ASCII str — so one 0x80-0xFF byte from an
        # unauthenticated caller used to become an unhandled 500 plus a
        # traceback per request in .run/stack.log (unbounded log growth by
        # someone holding no key).
        _registry(tmp_path)
        _stub_upstream(edge, {})
        # Raw BYTES on purpose: httpx refuses to encode a non-ASCII header
        # string, but the wire can carry 0x80-0xFF (h11 accepts obs-text), and
        # that is exactly how a hostile caller reaches the server.
        with TestClient(edge.app) as c:
            r = c.get("/gate/metrics",
                      headers={b"X-OpenBeast-Local": b"\xe9abc"})
        assert r.status_code == 404, f"got {r.status_code}, want a clean 404"

    def test_wrong_local_token_refused(self, edge, tmp_path):
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            r = c.get("/gate/metrics",
                      headers={"X-OpenBeast-Local": "f" * 32})
        assert r.status_code == 404

    def test_local_token_file_is_private(self, edge, tmp_path):
        edge._local_token()
        p = tmp_path / ".run" / "edge-local.token"
        assert p.exists()
        assert oct(p.stat().st_mode)[-3:] == "600"

    def _fake_uvicorn(self, monkeypatch):
        """Record what main() would serve; never start a real server."""
        import types
        ran = {}

        class Config:
            def __init__(self, app, **kw):
                ran["config"] = kw

        class Server:
            def __init__(self, config):
                pass

            def run(self, sockets=None):
                ran["sockets"] = sockets

        fake = types.SimpleNamespace(Config=Config, Server=Server,
                                     run=lambda *a, **k: ran.setdefault(
                                         "unbound_run", True))
        monkeypatch.setitem(sys.modules, "uvicorn", fake)
        return ran

    def _edge_on(self, tmp_path, monkeypatch, port):
        monkeypatch.setenv("OPENBEAST_REPO_DIR", str(tmp_path))
        monkeypatch.setenv("OPENBEAST_BIND", "127.0.0.1")
        monkeypatch.setenv("OPENBEAST_EDGE_PORT", str(port))
        import edge as _edge
        importlib.reload(_edge)
        return _edge

    def test_failed_second_start_keeps_the_live_token(self, tmp_path,
                                                      monkeypatch):
        # A LIVE gate owns the port and the token file holds its secret. A
        # second start must die on the bind WITHOUT rotating that secret —
        # otherwise doctor/start.sh present a token the live gate rejects.
        import socket
        busy = socket.socket()
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        try:
            _edge = self._edge_on(tmp_path, monkeypatch, busy.getsockname()[1])
            ran = self._fake_uvicorn(monkeypatch)
            tok = tmp_path / ".run" / "edge-local.token"
            tok.parent.mkdir(exist_ok=True)
            tok.write_text("live-gate-secret")
            with pytest.raises(SystemExit) as ei:
                _edge.main()
            assert ei.value.code == 1
            assert tok.read_text() == "live-gate-secret", \
                "failed start rotated the live gate's locality token"
            assert not ran, "server started despite losing the bind"
        finally:
            busy.close()

    def test_successful_start_mints_then_serves_bound_socket(self, tmp_path,
                                                             monkeypatch):
        # Negative control: owning the port DOES mint, and uvicorn is handed
        # the pre-bound socket rather than binding (again) itself.
        _edge = self._edge_on(tmp_path, monkeypatch, 0)      # any free port
        ran = self._fake_uvicorn(monkeypatch)
        _edge.main()
        try:
            tok = (tmp_path / ".run" / "edge-local.token").read_text()
            assert tok and tok == _edge._local_token()
            assert ran.get("sockets") and len(ran["sockets"]) == 1
            assert "unbound_run" not in ran
        finally:
            for s in ran.get("sockets") or []:
                s.close()

    def test_loopback_health_keeps_detail(self, edge, tmp_path):
        _registry(tmp_path)
        _stub_upstream(edge, {})
        with TestClient(edge.app) as c:
            body = c.get("/gate/health", headers=_local_headers(edge)).json()
        assert body["devices"] == 2 and "upstream" in body


class TestHydraCaller:
    """beast-hydra wiring (docs/BEAST_HYDRA_PLAN.md §6.7): with
    OPENBEAST_HYDRA_CALLER_TOKEN_FILE set, the gate vouches for the device it
    authenticated (X-Hydra-Caller) and hands hydra its request id; a client
    can never present its own caller token; unset = headers unchanged."""

    def _gate(self, tmp_path, monkeypatch, token_file):
        monkeypatch.setenv("OPENBEAST_REPO_DIR", str(tmp_path))
        monkeypatch.delenv("OPENBEAST_EDGE_ALLOW_ANON", raising=False)
        monkeypatch.delenv("OPENBEAST_API_KEY", raising=False)
        if token_file is None:
            monkeypatch.delenv("OPENBEAST_HYDRA_CALLER_TOKEN_FILE", raising=False)
        else:
            monkeypatch.setenv("OPENBEAST_HYDRA_CALLER_TOKEN_FILE", str(token_file))
        import edge as _edge
        importlib.reload(_edge)
        _registry(tmp_path)
        captured = {}
        _stub_upstream(_edge, captured)
        with TestClient(_edge.app) as c:
            r = c.post("/v1/chat/completions", json={"messages": []},
                       headers={"Authorization": f"Bearer {DEVICE_KEY}",
                                "X-Hydra-Caller": "forged-by-the-device",
                                "X-OpenBeast-Request-Id": "client-chosen"})
        assert r.status_code == 200
        hdrs = {k.lower(): v for k, v in captured["headers"].items()}
        return r, hdrs, captured

    def _token(self, tmp_path, mode=0o600):
        p = tmp_path / "hydra-caller.token"
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(fd, b"t" * 64 + b"\n")
        os.close(fd)
        os.chmod(p, mode)
        return p

    def test_token_and_request_id_reach_hydra(self, tmp_path, monkeypatch):
        r, hdrs, captured = self._gate(tmp_path, monkeypatch, self._token(tmp_path))
        # ONE request-id header, the gate's: the client's own is dropped, not
        # merely out-cased — two would let a remote device pick its id in
        # hydra's audit (review minor 6)
        rid = [v for k, v in captured["headers"].items() if k.lower() == "x-openbeast-request-id"]
        assert rid == [r.headers["X-OpenBeast-Request-Id"]], captured["headers"]
        assert hdrs["x-hydra-caller"] == "t" * 64
        assert hdrs["x-openbeast-request-id"] == r.headers["X-OpenBeast-Request-Id"]
        assert hdrs["x-openbeast-device"] == "laptop"
        # exactly one of each, whatever the casing
        assert [k for k in hdrs if k == "x-hydra-caller"] == ["x-hydra-caller"]

    def test_client_caller_token_is_stripped_without_hydra(self, tmp_path, monkeypatch):
        _, hdrs, _ = self._gate(tmp_path, monkeypatch, None)
        assert "x-hydra-caller" not in hdrs

    def test_unconfigured_forwards_what_it_always_did(self, tmp_path, monkeypatch):
        """HYDRA off: the request-id header is the client's own, untouched,
        exactly as before this wiring (byte-identical upstream)."""
        _, hdrs, _ = self._gate(tmp_path, monkeypatch, None)
        assert hdrs.get("x-openbeast-request-id") == "client-chosen"

    def test_open_token_file_is_never_sent(self, tmp_path, monkeypatch):
        _, hdrs, _ = self._gate(tmp_path, monkeypatch, self._token(tmp_path, 0o644))
        assert "x-hydra-caller" not in hdrs
        # ...while the gate's own request id still goes
        assert hdrs["x-openbeast-request-id"] != "client-chosen"

    def test_missing_token_file_sends_nothing(self, tmp_path, monkeypatch):
        _, hdrs, _ = self._gate(tmp_path, monkeypatch, tmp_path / "absent.token")
        assert "x-hydra-caller" not in hdrs

    def test_spoofable_set_names_the_caller_header(self, edge):
        assert "x-hydra-caller" in edge._CLIENT_SPOOFABLE


class TestMutationSurvivors1009:
    """Guards a 2026-10-09 mutation pass deleted with this suite still green."""

    @pytest.mark.parametrize("chunked", [False, True], ids=["content-length", "chunked"])
    def test_body_cap_holds_on_each_path_and_frees_the_slot(self, edge, tmp_path,
                                                            monkeypatch, chunked):
        # Two checks, one per way a body can arrive: the declared length, and
        # the running total of a chunked body that declares none. Each was
        # deletable alone because only the first kind was ever sent.
        monkeypatch.setattr(edge, "MAX_BODY_BYTES", 1000)
        _registry(tmp_path)
        cap = {}
        _stub_upstream(edge, cap)
        big = b'{"messages":[],"pad":"' + b"x" * 5000 + b'"}'
        hdr = {"Authorization": f"Bearer {DEVICE_KEY}", "Content-Type": "application/json"}
        with TestClient(edge.app) as c:
            body = iter([big[:2500], big[2500:]]) if chunked else big
            r = c.post("/v1/chat/completions", content=body, headers=hdr)
            assert ("content-length" in r.request.headers) is (not chunked)
            assert r.status_code == 413 and "too large" in r.text
            assert not cap, "an over-cap body reached upstream"
            assert _laptop_bucket(edge, c).inflight == 0
            # control: under the cap, the same two paths go through
            small = b'{"messages":[]}'
            r = c.post("/v1/chat/completions", headers=hdr,
                       content=iter([small]) if chunked else small)
            assert r.status_code == 200

    def test_the_same_conversation_id_differs_between_devices(self, edge, tmp_path):
        # "sent != the id" also passes for a hash of the id ALONE, which
        # every device would share: the namespace is the device.
        _registry(tmp_path)
        sent = []
        for key in (DEVICE_KEY, REVOKED_KEY):          # "stolen" is not revoked here
            cap = {}
            _stub_upstream(edge, cap)
            with TestClient(edge.app) as c:
                r = c.post("/v1/chat/completions", json={"messages": []},
                           headers={"Authorization": f"Bearer {key}",
                                    "X-Conversation-Id": "shared-guessable-id"})
            assert r.status_code == 200
            sent.append(cap["headers"].get("X-Conversation-Id"))
        assert all(sent) and sent[0] != sent[1]
        # ...and stable for one device (control: it is a namespace, not noise)
        cap = {}
        _stub_upstream(edge, cap)
        with TestClient(edge.app) as c:
            c.post("/v1/chat/completions", json={"messages": []},
                   headers={"Authorization": f"Bearer {DEVICE_KEY}",
                            "X-Conversation-Id": "shared-guessable-id"})
        assert cap["headers"].get("X-Conversation-Id") == sent[0]

    def test_conversation_namespace_is_per_enrollment_not_per_id(self, edge):
        # A device id is reusable (remove + enroll): the re-enrolled device
        # must not map a conversation id to its predecessor's upstream tag.
        # A key rotation keeps enrolled_at and the nonce: same tag.
        class _Req:
            headers = {"X-Conversation-Id": "shared-guessable-id"}

        def tag(dev):
            return edge._upstream_headers(_Req(), dev)["X-Conversation-Id"]

        first = {"id": "laptop", "enrolled_at": "2026-07-30T00:00:00Z",
                 "enroll_nonce": "aaaa", "key_sha256": "k1"}
        rotated = dict(first, key_sha256="k2")
        again = dict(first, enrolled_at="2026-08-02T00:00:00Z", enroll_nonce="bbbb")
        assert tag(first) == tag(rotated)
        assert tag(first) != tag(again)
        assert tag({"id": "anon", "label": "unregistered"}) not in ("shared-guessable-id", tag(first))

    def test_a_token_file_left_world_readable_is_tightened(self, edge, tmp_path):
        # O_CREAT's mode applies to a NEW file only; a 0644 leftover keeps its
        # mode through O_TRUNC unless it is fchmod'ed.
        p = tmp_path / ".run" / "edge-local.token"
        p.parent.mkdir(exist_ok=True)
        p.write_text("stale")
        p.chmod(0o644)
        tok = edge._local_token()
        assert p.read_text() == tok != "stale"
        assert oct(p.stat().st_mode)[-3:] == "600"


def test_max_inflight_defaults_to_the_servers_slots(edge, monkeypatch):
    """Review 2026-11-16: the Spark pair serves 4 streams (INFERENCE_SLOTS=4)
    but the gate admitted 2 per device, so a Mac running 3-4 agents got 429s
    while streams sat idle. With EDGE_MAX_INFLIGHT unset the cap follows
    INFERENCE_SLOTS; an explicit EDGE_MAX_INFLIGHT still wins."""
    assert edge.default_max_inflight({}) == 2
    assert edge.default_max_inflight({"OPENBEAST_INFERENCE_SLOTS": "4"}) == 4
    assert edge.default_max_inflight({"OPENBEAST_INFERENCE_SLOTS": "0"}) == 2
    assert edge.default_max_inflight({"OPENBEAST_INFERENCE_SLOTS": "x"}) == 2
    assert edge.default_max_inflight({"OPENBEAST_INFERENCE_SLOTS": "4",
                                      "OPENBEAST_EDGE_MAX_INFLIGHT": "1"}) == 1
    monkeypatch.delenv("OPENBEAST_EDGE_MAX_INFLIGHT")
    monkeypatch.setenv("OPENBEAST_INFERENCE_SLOTS", "4")
    importlib.reload(edge)
    assert edge.MAX_INFLIGHT == 4
    b = edge.Bucket(1000, edge.MAX_INFLIGHT)
    assert [b.reserve() for _ in range(5)] == [None, None, None, None, "max_inflight"]


def test_a_malformed_numeric_knob_never_stops_the_gate(edge, monkeypatch, capsys):
    """X11-3: the gate int()/float()-ed its knobs at import, so a typo kept
    the only identity edge on the inference path from starting. Each one now
    warns, naming the key, and its default applies; a trailing comment is
    dropped, as conf.sh drops it."""
    import obconf
    monkeypatch.setattr(obconf, "_WARNED", set())
    bad = {"OPENBEAST_EDGE_MAX_BODY": "8MB", "OPENBEAST_EDGE_PORT": "99999",
           "OPENBEAST_EDGE_RATE_LIMIT": "120/min", "OPENBEAST_EDGE_MAX_INFLIGHT": "two"}
    for k, v in bad.items():
        monkeypatch.setenv(k, v)
    importlib.reload(edge)
    assert (edge.MAX_BODY_BYTES, edge.PORT, edge.RATE_LIMIT, edge.MAX_INFLIGHT) == \
        (8 * 1024 * 1024, 8090, 120, 2)
    err = capsys.readouterr().err
    for k in bad:
        assert k in err, f"no warning names {k}"
    monkeypatch.setenv("OPENBEAST_EDGE_RATE_LIMIT", "30  # small box")
    importlib.reload(edge)
    assert edge.RATE_LIMIT == 30
    assert edge.default_max_inflight({"OPENBEAST_EDGE_MAX_INFLIGHT": "x",
                                      "OPENBEAST_INFERENCE_SLOTS": "4"}) == 4


def test_the_upstream_timeouts_tolerate_a_typo(edge, monkeypatch, tmp_path):
    """`EDGE_READ_TIMEOUT=10m` (a natural edit after the gate's 504 hint)
    raised inside _lifespan: the gate never came up."""
    monkeypatch.setenv("OPENBEAST_EDGE_READ_TIMEOUT", "10m")
    monkeypatch.setenv("OPENBEAST_EDGE_CONNECT_TIMEOUT", "20")
    _registry(tmp_path)
    with TestClient(edge.app) as c:
        t = c.app.state.client.timeout
        assert (t.read, t.connect) == (600.0, 20.0)


def test_a_non_numeric_device_rate_falls_back_to_the_default(edge, capsys):
    """U005-6: a hand-edited `rate_limit_per_min: "fast"` was a bare int()
    outside gate()'s try — every request of that device an unaudited 500.
    It is parsed like max_inflight now: an int >= 1 (or digits), else the
    default, with one warning per device."""
    dev = {"id": "laptop", "enrolled_at": "t", "rate_limit_per_min": "fast"}
    assert edge.device_rate_limit(dev, 120) == 120
    assert "rate_limit_per_min='fast'" in capsys.readouterr().err
    assert edge.device_rate_limit(dev, 120) == 120
    assert capsys.readouterr().err == ""                       # once per device
    for v, want in ((None, 120), (0, 120), (30, 30), ("45", 45), (True, 120),
                    (-5, 120), (1.5, 120), ("1e3", 120)):
        assert edge.device_rate_limit({"id": "d", "enrolled_at": str(v),
                                       "rate_limit_per_min": v}, 120) == want, v
    b = edge.Limiter().bucket(dev)
    assert b.capacity == 120


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_mia4_tiles_explicit_only(edge, monkeypatch, fmt):
    import base64
    import io
    image = pytest.importorskip("PIL.Image")
    buf = io.BytesIO()
    image.new("RGB", (1024, 768)).save(buf, fmt)
    url = f"data:image/{fmt.lower()};base64," + base64.b64encode(buf.getvalue()).decode()
    parts = [{"type": "image_url", "image_url": {"url": url}},
             {"type": "text", "text": "[tiles] read"}]

    def sent():
        raw = json.dumps({"messages": [{"role": "user", "content": parts}]}).encode()
        return json.loads(edge._sanitize_body(raw, {})[0])["messages"][0]["content"]

    monkeypatch.delenv("OPENBEAST_MIA4_TILES", raising=False)
    assert sent() == parts
    monkeypatch.setenv("OPENBEAST_MIA4_TILES", "1")
    tiled = sent()
    assert len(tiled) == 5 and tiled[-1]["text"].endswith("read")
    for item in tiled[:4]:
        data = base64.b64decode(item["image_url"]["url"].split(",")[1])
        assert image.open(io.BytesIO(data)).size == (592, 444)
    parts[-1]["text"] = "read"
    assert sent() == parts
    parts[-1]["text"] = "[tiles] read"
    parts[0]["image_url"]["url"] = "data:image/png;base64,broken"
    with pytest.raises(edge.BadBody):
        sent()
