"""Private inference is opt-in, identity-bound, bounded and read-only."""
import io
import json
import os
import socket
import struct
from email.message import Message
from types import SimpleNamespace

import pytest

from extensions.dashboard import watch


@pytest.fixture
def config(tmp_path):
    tmp_path.chmod(0o700)
    key = tmp_path / "key"
    key.write_text("z" * 64)
    key.chmod(0o600)
    config = {"origin": "https://monitor.example.ts.net:8447", "login": "operator",
              "gate_port": 8090, "key_file": str(key)}
    path = tmp_path / "beast-watch.json"
    path.write_text(json.dumps(config))
    path.chmod(0o600)
    return tmp_path


def test_settings_require_private_paths(config):
    assert watch.settings(config)[1] == "z" * 64
    for path, original in ((config, 0o700), (config / "key", 0o600), (config / "beast-watch.json", 0o600)):
        path.chmod(0o755)
        with pytest.raises(ValueError):
            watch.settings(config)
        path.chmod(original)


def request(monkeypatch, cfg):
    monkeypatch.setattr(socket, "SO_PEERCRED", 17, raising=False)
    conn = SimpleNamespace(family=socket.AF_UNIX,
                           getsockopt=lambda *_: struct.pack("3i", 123, os.geteuid(), 0))
    payload = b'{"question":"How is the ring?","history":[]}'
    headers = Message()
    for k, v in (("Host", cfg["origin"][8:]), ("Origin", cfg["origin"]),
                 ("Content-Type", "application/json"), ("Tailscale-User-Login", cfg["login"]),
                 ("X-Beast-Watch", "1"), ("Content-Length", str(len(payload)))):
        headers[k] = v
    codes = []
    return SimpleNamespace(connection=conn, headers=headers, rfile=io.BytesIO(payload),
                           wfile=io.BytesIO(), send_response=codes.append, codes=codes,
                           send_header=lambda *_: None, end_headers=lambda: None, _too_slow=lambda: None)


def test_identity_and_csrf(monkeypatch, config):
    cfg, _ = watch.settings(config)
    h = request(monkeypatch, cfg)
    assert watch.allowed(h, cfg, True)
    h.headers.replace_header("Host", "localhost")
    assert watch.allowed(h, cfg, True)
    h.headers.replace_header("Origin", "http://localhost")
    assert not watch.allowed(h, cfg, True)
    h.connection.family = socket.AF_INET
    assert not watch.allowed(h, cfg)
    h.connection.family = socket.AF_UNIX
    h.connection.getsockopt = lambda *_: struct.pack("3i", 123, os.geteuid() + 101, 0)
    assert not watch.allowed(h, cfg)
    for key in ("Host", "Origin", "Content-Type", "X-Beast-Watch", "Tailscale-User-Login"):
        h = request(monkeypatch, cfg)
        h.headers[key] = "duplicate"
        assert not watch.allowed(h, cfg, True)
        del h.headers[key]
        assert not watch.allowed(h, cfg, True)
        h.headers[key] = "other"
        assert not watch.allowed(h, cfg, True)


def slot(busy=0, queue=0):
    return {"model": {"id": "example"}, "healthy": True, "slots": {"total": 4, "busy": busy},
            "capacity": {"queue_deferred": queue}}


def test_capacity_and_limits(monkeypatch, config):
    chat = watch.Chat(config)
    assert watch.available(slot(3))
    for doc in ({}, slot(4), slot(-1), slot(None), slot(queue=None), slot(queue=1), slot(False),
                dict(slot(), healthy=False), dict(slot(), model={})):
        assert not watch.available(doc)
    def ask(code, **headers):
        h = request(monkeypatch, chat.cfg)
        for k, v in headers.items():
            h.headers[k] = v
        chat.handle(h, lambda: {}, lambda: slot(4))
        assert h.codes == [code]
    ask(400, **{"Content-Length": "1"})
    ask(400, **{"Transfer-Encoding": "chunked"})
    ask(503)
    ask(429)
    with chat.lock:
        ask(429)


def test_untrusted_turns_and_stream():
    for value in ([], {"question": "a", "history": [], "tools": []},
                  {"question": "b", "history": [{"role": "system"}]},
                  {"question": "x" * 1201, "history": []}, {"question": "   ", "history": []}):
        with pytest.raises(ValueError):
            watch.messages(json.dumps(value).encode())
    turns = watch.messages(b'{"question":"why?","history":[["how?","fine"]]}')
    assert [m["role"] for m in turns] == ["user", "assistant", "user"]
    data = b'data: {"choices":[{"delta":{"reasoning_content":"private","content":"yes"}}]}\n'
    assert list(watch.chunks(io.BytesIO(data + b"data: [DONE]\n"))) == ["yes"]
    for body in (data, b"x" * 32769, b'data: {"error":"ignored"}\n'):
        with pytest.raises(ValueError):
            list(watch.chunks(io.BytesIO(body)))


def test_snapshot_is_allowlisted():
    nodes = [dict(name="first", state="up", last_ok_age_s=1, gpu={"temp_c": 45, "raw": "secret"},
                  procs={"name": "secret"}), dict(name="second", state="up", last_ok_age_s=30,
                                                ram={"used_mib": 100})]
    data = watch.snapshot({"generated_at": 1, "nodes": nodes},
                          {"model": {"id": "local", "endpoint": "secret"}, "service_list": [],
                           "serving": {"streams": {"raw": "secret"}, "auth": "secret"}},
                          {"active": [{"level": "warn", "detail": "secret"}]})
    assert data["nodes"][0]["gpu"] == {"temp_c": 45}
    assert "ram" not in data["nodes"][1] and "secret" not in json.dumps(data)


def test_gate_is_fixed_and_streams_only_answers(monkeypatch, config):
    chat = watch.Chat(config)
    h = request(monkeypatch, chat.cfg)

    class Gate:
        def __init__(self, host, port, timeout):
            assert (host, port) == ("127.0.0.1", 8090)
            self.sock = None

        def request(self, method, path, body, headers):
            assert method == "POST" and path == "/v1/chat/completions"
            assert headers["Authorization"] == "Bearer " + chat.key
            payload = json.loads(body)
            assert "tools" not in payload and payload["stream"] and payload["model"] == "example"
            assert payload["messages"][0]["role"] == "system"

        def getresponse(self):
            stream = io.BytesIO(b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n')
            stream.status = 200
            return stream

        def close(self):
            pass

    monkeypatch.setattr(watch.http.client, "HTTPConnection", Gate)
    chat.handle(h, lambda: {"unix_time": 12}, slot)
    assert h.codes == [200]
    lines = [json.loads(line) for line in h.wfile.getvalue().splitlines()]
    assert lines == [{"sampled": 12, "model": "example"}, {"text": "ok"}, {"done": True}]
    assert not chat.lock.locked()


def test_path_totals_are_not_hop_counts():
    edge = {"lanes": [{"state": "up"}, {"state": "up"}]}
    cluster = {"generated_at": 1, "nodes": [], "ring": {"edges": [edge] * 4}}
    summary = watch.snapshot(cluster, {"model": {}, "service_list": [], "serving": {}}, {"active": []})
    counts = summary["cluster_totals"]
    assert (counts["hops"], counts["paths"], counts["verified_paths"]) == (4, 8, 8)
