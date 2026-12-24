#!/usr/bin/env python3
"""scripts/check-forced-schemas.py: the forced-call check a serve passes before it
declares GATE_SCHEMA_COMPAT=0 (beast-gate stops rewriting its tool schemas).

Hermetic: a stub engine on loopback answers as a fixed engine does (valid calls)
and as TensorFold before Mia's patch 0123 did (Mia issues #303-305): a $ref
schema refused, a one-character answer under an unanchored pattern, an optional
property listed before a required one never written. The check must pass the
first and fail every case of the second.

Run: python3 -m pytest tests/test_check_forced_schemas.py -q
"""
from __future__ import annotations

import http.server
import importlib.util
import json
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("cfs", REPO / "scripts" / "check-forced-schemas.py")
cfs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cfs)

GOOD = {"ref": {"steps": [{"id": "s1", "title": "a"}, {"id": "s2", "title": "b"}, {"id": "s3", "title": "c"}]},
        "pattern": {"conclusion": "Air scatters short blue wavelengths most. We see that light."},
        "order": {"description": "Fix the tap.", "id": "fix-tap", "priority": 2},
        "noca": {"steps": [{"id": "step1", "description": "Select it."}, {"id": "step2", "description": "Rename it."}],
                 "conclusion": "The file has a new name."}}
BUGGY = {"pattern": {"conclusion": "S"}, "order": {"id": "fix-tap"}}


def _case_of(tool):
    props = tool["parameters"].get("properties", {})
    if "conclusion" in props:
        return "noca" if "steps" in props else "pattern"
    return "ref" if "steps" in props else "order"


@pytest.fixture
def engine():
    seen = []

    def start(buggy):
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, doc):
                b = json.dumps(doc).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                self._send(200, {"data": [{"id": "stub-model"}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((dict(self.headers), body))
                tool = body["tools"][0]["function"]
                if buggy and "$defs" in tool["parameters"]:
                    return self._send(400, {"error": "Cannot find field $defs in #/$defs/Step"})
                c = _case_of(tool)
                args = BUGGY.get(c, GOOD[c]) if buggy else GOOD[c]
                self._send(200, {"choices": [{"message": {"content": None, "tool_calls": [
                    {"type": "function", "function": {"name": tool["name"], "arguments": json.dumps(args)}}]}}]})

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}"

    servers: list = []
    yield start, seen
    for s in servers:
        s.shutdown()


def test_a_fixed_engine_passes_every_case(engine, tmp_path, capsys):
    start, seen = engine
    key = tmp_path / "key"
    key.write_text("SECRET-k\n")
    url = start(buggy=False)
    assert cfs.main(["--url", url, "--key-file", str(key), "--named", "--gate-defaults-off"]) == 0
    assert "ALL PASS: 8/8" in capsys.readouterr().out
    hdrs, body = seen[0]
    assert body["tool_choice"] == "required" and body["model"] == "stub-model"
    assert "$defs" in body["tools"][0]["function"]["parameters"]       # sent as is: no pass on the way
    hdrs = {k.lower(): v for k, v in hdrs.items()}
    assert hdrs.get("authorization") == "Bearer SECRET-k" and hdrs.get("x-openbeast-gate-defaults") == "off"
    assert any(b["tool_choice"] == {"type": "function", "function": {"name": "create_task"}} for _, b in seen)


def test_the_pre_0123_engine_fails_every_case(engine, capsys):
    start, _ = engine
    assert cfs.main(["--url", start(buggy=True), "--key-file", "/dev/null", "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    why = {r["case"]: r["error"] for r in doc["results"]}
    assert set(why) == {"ref", "pattern", "order", "noca"} and not doc["ok"]
    assert "HTTP 400" in why["ref"] and "HTTP 400" in why["noca"]
    assert "cut short" in why["pattern"] and "no description" in why["order"]


def test_validate_follows_refs_and_searches_patterns():
    s = cfs.CASES["noca"]["schema"]
    assert cfs.validate(GOOD["noca"], s, s) == []
    bad = {"steps": [{"id": "-x", "extra": 1}], "conclusion": "   "}
    errs = " | ".join(cfs.validate(bad, s, s))
    assert "does not match" in errs and "unexpected property 'extra'" in errs
    assert cfs.validate({"steps": []}, s, s)                         # minItems, required conclusion
    assert cfs.main(["--cases", "nope"]) == 2
