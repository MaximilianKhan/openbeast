#!/usr/bin/env python3
"""A scripted OpenAI-compatible chat server for driving the REAL agents/runner.py
offline (tests/test_bestofk_e2e.py).

Each request's `seed` picks a script (a list of steps); the number of
assistant messages already in the request picks the step, so one server can
play k different, independent attempts of the same unit. A step is either a
tool call (name, args) or a final text reply. Past the end of a script the
server answers task_done. Stdlib only; binds 127.0.0.1 on an ephemeral port.
Every request body is recorded (`requests`).
"""
from __future__ import annotations

import http.server
import json
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fake_engine import chat_response, tool_call


class ScriptedEngine:
    def __init__(self, scripts: dict, model: str = "scripted-model"):
        """scripts: {seed (int, or None for an unseeded request): [step, ...]};
        a step is ("call", name, args) or ("say", text)."""
        self.scripts, self.model = scripts, model
        self.requests: list[dict] = []
        self._lock = threading.Lock()
        eng = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code: int, obj: dict):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.rstrip("/").endswith("/models"):
                    self._send(200, {"object": "list", "data": [{"id": eng.model, "object": "model"}]})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                req = json.loads(self.rfile.read(n) or b"{}")
                with eng._lock:
                    eng.requests.append(req)
                if not self.path.rstrip("/").endswith("/chat/completions"):
                    self._send(404, {"error": "not found"})
                    return
                self._send(200, eng.reply(req))

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05},
                         daemon=True).start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    def reply(self, req: dict) -> dict:
        script = self.scripts.get(req.get("seed"), [])
        step_i = sum(1 for m in req.get("messages") or [] if m.get("role") == "assistant")
        step = script[step_i] if step_i < len(script) else ("call", "task_done",
                                                             {"summary": "done"})
        if step[0] == "say":
            return chat_response({"role": "assistant", "content": step[1]}, "stop",
                                 model=self.model)
        _, name, args = step
        msg = {"role": "assistant", "content": "",
               "tool_calls": [tool_call(name, args, step_i)]}
        return chat_response(msg, "tool_calls", model=self.model)

    def seeds_seen(self) -> list:
        return [r.get("seed") for r in self.requests]

    def close(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
