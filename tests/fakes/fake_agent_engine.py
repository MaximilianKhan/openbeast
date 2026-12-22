#!/usr/bin/env python3
"""A scripted, tool-calling fake of the OpenAI chat API plus beast-slot, for
the frontend setup scripts (scripts/frontends/*.sh, docs/FRONTENDS.md).

Stdlib only. It plays the rig a frontend (Goose, Qwen Code, omp, Aider) talks
to, offline, with no GPU:

  GET  /v1/models            the served id; 401 without the device key
  POST /v1/chat/completions  stream or not; 401 without the device key
  GET  /api/slot             a beast-slot v2 document (public, like the rig's)
  GET  /_fake/requests       what every chat request carried (tools offered,
                             tool results seen), for the test to assert on
  GET  /health               {"status":"ok"}

The chat policy is stateless, decided from each request alone, so a harness's
side requests (titles, next-speaker checks, summaries) never derail it:

  * no `tools` in the request               -> a short plain answer ("ok")
  * tools offered, no tool result yet       -> ONE tool call: the first offered
    tool whose name matches --tool-regex, with --tool-args (JSON) as arguments
  * a tool result is already in the messages -> the final answer:
    "DONE <first line of the last tool result>"

--edit-mode whole replies (no tools) with an Aider "whole" edit block instead:
the file name on one line, then a fenced block holding the new contents.

The key is read from a file (--key-file), never argv. Prints "READY <port>".
"""
from __future__ import annotations

import argparse
import http.server
import json
import re
import sys
import threading
import time

REQUESTS: list[dict] = []
_LOCK = threading.Lock()


def _last_tool_result(messages):
    for m in reversed(messages or []):
        if not isinstance(m, dict):
            continue
        if m.get("role") == "tool":
            c = m.get("content")
            if isinstance(c, list):
                c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
            return str(c or "")
    return None


def _first_text(messages, n=160):
    """The start of the last user message: enough to tell a side request
    (a title, a summary) from the task itself."""
    for m in reversed(messages or []):
        if isinstance(m, dict) and m.get("role") == "user":
            c = m.get("content")
            if isinstance(c, list):
                c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
            return str(c or "")[:n]
    return ""


def _tool_names(tools):
    out = []
    for t in tools or []:
        fn = (t or {}).get("function") or {}
        if fn.get("name"):
            out.append(fn["name"])
    return out


def decide(body, tool_re, tool_args, edit_mode=None, edit_file=None, edit_text=None):
    """(kind, payload): kind is "text" or "tool"."""
    msgs = body.get("messages") or []
    if edit_mode == "whole":
        return "text", f"{edit_file}\n```\n{edit_text}\n```\n"
    tools = _tool_names(body.get("tools"))
    if not tools:
        return "text", "ok"
    res = _last_tool_result(msgs)
    if res is not None:
        first = next((ln for ln in res.splitlines() if ln.strip()), "").strip()
        return "text", f"DONE {first}"
    pick = next((n for n in tools if re.search(tool_re, n)), None)
    if pick is None:
        return "text", "NO_MATCHING_TOOL among: " + ", ".join(tools)
    return "tool", {"name": pick, "arguments": json.dumps(tool_args)}


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "fake-agent-engine/1"
    cfg: dict = {}

    def log_message(self, *a):
        pass

    def _send(self, code, obj, ctype="application/json"):
        b = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _authed(self):
        key = self.cfg.get("key")
        if not key:
            return True
        return self.headers.get("Authorization", "") == "Bearer " + key

    def _path(self):
        return self.path.split("?", 1)[0].rstrip("/")

    def do_GET(self):  # noqa: N802
        p = self._path()
        if p in ("/health", ""):
            return self._send(200, {"status": "ok"})
        if p == "/api/slot":
            c = self.cfg
            return self._send(200, {
                "beast_slot": 2, "min_client": 1, "healthy": True,
                "model": {"id": c["model"], "ctx": c["ctx"]},
                "slots": {"total": 1, "busy": 0},
                "capacity": {"ctx_shared": True, "ctx_total": c["ctx"], "queue_deferred": 0},
                "services": {"model": True, "tools": True, "webui": False, "search": False},
                "auth": "device" if c.get("key") else "open",
                "admission": {"max_tokens_default": 8192},
            })
        if p == "/_fake/requests":
            with _LOCK:
                return self._send(200, list(REQUESTS))
        if p.endswith("/models"):
            if not self._authed():
                return self._send(401, {"error": {"message": "device key required"}})
            return self._send(200, {"object": "list", "data": [
                {"id": self.cfg["model"], "object": "model", "owned_by": "openbeast",
                 "max_model_len": self.cfg["ctx"]}]})
        return self._send(404, {"error": {"message": "not found"}})

    def do_POST(self):  # noqa: N802
        p = self._path()
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if not p.endswith("/chat/completions"):
            return self._send(404, {"error": {"message": "not found: " + p}})
        if not self._authed():
            with _LOCK:
                REQUESTS.append({"path": p, "status": 401})
            return self._send(401, {"error": {"message": "device key required"}})
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            return self._send(400, {"error": {"message": "bad json"}})
        c = self.cfg
        kind, payload = decide(body, c["tool_re"], c["tool_args"], c.get("edit_mode"),
                               c.get("edit_file"), c.get("edit_text"))
        with _LOCK:
            REQUESTS.append({
                "path": p, "status": 200, "stream": bool(body.get("stream")),
                "model": body.get("model"), "tools": _tool_names(body.get("tools")),
                "n_messages": len(body.get("messages") or []),
                "first_chars": _first_text(body.get("messages")),
                "tool_result": _last_tool_result(body.get("messages")),
                "reply": kind, "payload": payload,
                "max_tokens": body.get("max_tokens") or body.get("max_completion_tokens"),
            })
        if kind == "tool":
            msg = {"role": "assistant", "content": None, "tool_calls": [
                {"id": "call_1", "type": "function", "function": payload}]}
            finish = "tool_calls"
        else:
            msg = {"role": "assistant", "content": payload}
            finish = "stop"
        usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        if not body.get("stream"):
            return self._send(200, {"id": "chatcmpl-fake", "object": "chat.completion",
                                    "created": int(time.time()), "model": c["model"],
                                    "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                                    "usage": usage})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

        def frame(delta, fin=None, extra=None):
            ch = {"id": "chatcmpl-fake", "object": "chat.completion.chunk",
                  "created": int(time.time()), "model": c["model"],
                  "choices": [{"index": 0, "delta": delta, "finish_reason": fin}]}
            if extra:
                ch.update(extra)
            self.wfile.write(b"data: " + json.dumps(ch).encode() + b"\n\n")
            self.wfile.flush()

        frame({"role": "assistant", "content": ""})
        if kind == "tool":
            frame({"tool_calls": [{"index": 0, "id": "call_1", "type": "function",
                                   "function": {"name": payload["name"], "arguments": ""}}]})
            frame({"tool_calls": [{"index": 0, "function": {"arguments": payload["arguments"]}}]})
        else:
            frame({"content": payload})
        frame({}, finish)
        if (body.get("stream_options") or {}).get("include_usage"):
            ch = {"id": "chatcmpl-fake", "object": "chat.completion.chunk",
                  "created": int(time.time()), "model": c["model"], "choices": [], "usage": usage}
            self.wfile.write(b"data: " + json.dumps(ch).encode() + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()
        self.close_connection = True


def serve(port=0, **cfg):
    Handler.cfg = cfg
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--model", default="fake-qwen4-35b-a3b")
    ap.add_argument("--ctx", type=int, default=131072)
    ap.add_argument("--key-file", default="")
    ap.add_argument("--tool-regex", default=r"(^|[^a-z])bash$")
    ap.add_argument("--tool-args", default='{"command": "echo FRONTEND_OK"}')
    ap.add_argument("--edit-mode", choices=["whole"], default=None)
    ap.add_argument("--edit-file", default="hello.txt")
    ap.add_argument("--edit-text", default="FRONTEND_OK")
    a = ap.parse_args(argv)
    key = open(a.key_file).read().strip() if a.key_file else ""
    srv = serve(a.port, model=a.model, ctx=a.ctx, key=key, tool_re=a.tool_regex,
                tool_args=json.loads(a.tool_args), edit_mode=a.edit_mode,
                edit_file=a.edit_file, edit_text=a.edit_text)
    print(f"READY {srv.server_address[1]}", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
