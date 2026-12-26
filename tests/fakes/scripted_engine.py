#!/usr/bin/env python3
"""A scripted OpenAI-compatible chat engine for harness plumbing tests
(evals/xharness). Stdlib only; loopback only.

It replays a list of harness-neutral STEPS, one per agent request, and records
every request it receives (GET /_scripted/requests). A step is a dict:

  {"bash": "<command>"}    run one shell command. Rendered as a tool call to
                           the request's tool named `bash` or `shell` (its other
                           REQUIRED string parameters get a short filler, so
                           one script drives mini-swe-agent, OpenCode and
                           omp), or, when the request offers no tools, as a
                           fenced block in mini-swe-agent's text protocol.
  {"done": "<summary>"}    finish. mini-swe-agent's protocol (its prompt names
                           COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT) gets that
                           echo as a bash call/block; any other harness gets
                           plain text and no tool call, which ends its turn.
  {"text": "<content>"}    a plain reply, no tool call.
  {"think": "<reasoning>"} a reply with only reasoning_content (pair with a
                           small max_tokens to model a capped thinking turn).
  any step may add "reasoning": str, "sleep": seconds, "finish_reason": str.
  a "bash" step may add "say": str, the content beside its tool call (in the
                           text protocol: the THOUGHT before the fence).

Cap behaviour: a reply's size is len(reasoning + content + arguments) // 4
"tokens"; when that exceeds the request's max_tokens the reply is cut there:
finish_reason "length", the tool call dropped (as llama.cpp and TensorFold do
with a call the cap cut). usage is always sent (completion_tokens = the size).

Requests matched by an AUX pattern (a harness's title or summary side call)
get a short text reply without consuming a step. Past the last step, every
request gets {"text": "nothing left in the script"} (finish_reason stop).

CLI: python3 tests/fakes/scripted_engine.py --script steps.json --port 0
     prints "READY <port>".
"""
from __future__ import annotations

import argparse
import http.server
import json
import re
import sys
import threading
import time

MINI_SUBMIT = "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"
MINI_TEXT_FENCE = "mswea_bash_command"
BASH_TOOL_NAMES = ("bash", "shell")
AUX_PATTERNS = (r"generate a (short )?title", r"\btitle\b.*\bconversation\b",
                r"summari[sz]e (this|the) conversation")


def _text_of(msg: dict) -> str:
    c = msg.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(p.get("text", "") for p in c if isinstance(p, dict))
    return ""


class ScriptedEngine:
    def __init__(self, steps: list[dict], model: str = "scripted-model",
                 aux_patterns=AUX_PATTERNS):
        self.steps = list(steps)
        self.model = model
        self.aux = [re.compile(p, re.I) for p in aux_patterns]
        self.requests: list[dict] = []
        self.i = 0
        self._mu = threading.Lock()
        self._srv: http.server.ThreadingHTTPServer | None = None

    # -- rendering ---------------------------------------------------------------
    def _is_aux(self, body: dict) -> bool:
        msgs = body.get("messages") or []
        if body.get("tools"):
            return False
        head = " ".join(_text_of(m) for m in msgs[:2] if isinstance(m, dict))[:4000]
        return any(p.search(head) for p in self.aux)

    @staticmethod
    def _bash_tool(body: dict) -> dict | None:
        """The request's shell tool: `bash` (mini-swe-agent, omp) or `shell`
        (OpenCode 2.x), whose command parameter is `command`."""
        tools = {((t or {}).get("function") or {}).get("name"): (t or {}).get("function")
                 for t in body.get("tools") or []}
        for name in BASH_TOOL_NAMES:
            if name in tools:
                return tools[name]
        return None

    @staticmethod
    def _mini(body: dict) -> bool:
        return any(MINI_SUBMIT in _text_of(m) for m in (body.get("messages") or [])[:3]
                   if isinstance(m, dict))

    def render(self, step: dict, body: dict) -> tuple[dict, str]:
        """(message, finish_reason) for `step` under this request."""
        reasoning = step.get("reasoning") or step.get("think") or ""
        msg: dict = {"role": "assistant", "content": ""}
        finish = step.get("finish_reason") or "stop"
        cmd = step.get("bash")
        if "done" in step:
            if self._mini(body):
                cmd = f"echo {MINI_SUBMIT}"
            else:
                msg["content"] = step["done"] or "Done."
        if "text" in step:
            msg["content"] = step["text"]
        if cmd is not None:
            tool = self._bash_tool(body)
            if tool is not None:
                args = {"command": cmd}
                params = tool.get("parameters") or {}
                for req in params.get("required") or []:
                    if req not in args:
                        typ = ((params.get("properties") or {}).get(req) or {}).get("type")
                        args[req] = 120000 if typ in ("integer", "number") else "scripted step"
                msg["tool_calls"] = [{"id": f"call_{self.i}", "type": "function",
                                      "function": {"name": tool["name"], "arguments": json.dumps(args)}}]
                msg["content"] = step.get("say", "")
                finish = step.get("finish_reason") or "tool_calls"
            else:
                msg["content"] = (step.get("say", "THOUGHT: next step.") +
                                  f"\n\n```{MINI_TEXT_FENCE}\n{cmd}\n```")
        if reasoning:
            msg["reasoning_content"] = reasoning
        return msg, finish

    def reply(self, body: dict) -> tuple[dict, str, int, float]:
        with self._mu:
            self.requests.append(body)
            if self._is_aux(body):
                step = {"text": "Scripted title"}
            elif self.i < len(self.steps):
                step = self.steps[self.i]
                self.i += 1
            else:
                step = {"text": "nothing left in the script"}
        msg, finish = self.render(step, body)
        size = (len(msg.get("reasoning_content") or "") + len(msg.get("content") or "")
                + sum(len(tc["function"]["arguments"]) for tc in msg.get("tool_calls") or [])) // 4
        cap = body.get("max_tokens") or body.get("max_completion_tokens")
        if isinstance(cap, int) and cap > 0 and size > cap:
            budget = cap * 4
            r = (msg.get("reasoning_content") or "")[:budget]
            msg = {"role": "assistant", "content": (msg.get("content") or "")[:max(0, budget - len(r))]}
            if r:
                msg["reasoning_content"] = r
            finish, size = "length", cap
        return msg, finish, max(1, size), float(step.get("sleep") or 0)

    # -- server ------------------------------------------------------------------
    def start(self, port: int = 0) -> int:
        eng = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def _json(self, status, obj):
                data = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                p = self.path.split("?")[0].rstrip("/")
                if p in ("/v1/models", "/models"):
                    return self._json(200, {"object": "list", "data": [
                        {"id": eng.model, "object": "model", "owned_by": "scripted"}]})
                if p == "/_scripted/requests":
                    with eng._mu:
                        return self._json(200, {"requests": eng.requests, "step": eng.i})
                if p == "/health":
                    return self._json(200, {"status": "ok"})
                self._json(404, {"error": {"message": "no route"}})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                body["_headers"] = {k: v for k, v in self.headers.items()}
                if self.path.split("?")[0].rstrip("/") not in ("/v1/chat/completions",
                                                                "/chat/completions"):
                    return self._json(404, {"error": {"message": "no route"}})
                msg, finish, ct, sleep = eng.reply(body)
                if sleep:
                    time.sleep(sleep)
                usage = {"prompt_tokens": 100 + 10 * len(body.get("messages") or []),
                         "completion_tokens": ct}
                usage["total_tokens"] = usage["prompt_tokens"] + ct
                if not body.get("stream"):
                    return self._json(200, {
                        "id": "scripted", "object": "chat.completion", "model": eng.model,
                        "created": int(time.time()),
                        "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                        "usage": usage})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                base = {"id": "scripted", "object": "chat.completion.chunk", "model": eng.model,
                        "created": int(time.time())}

                def ev(delta, fin=None, **extra):
                    d = dict(base, choices=[{"index": 0, "delta": delta, "finish_reason": fin}], **extra)
                    self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
                    self.wfile.flush()
                ev({"role": "assistant", "content": ""})
                if msg.get("reasoning_content"):
                    ev({"reasoning_content": msg["reasoning_content"]})
                if msg.get("content"):
                    ev({"content": msg["content"]})
                for i, tc in enumerate(msg.get("tool_calls") or []):
                    ev({"tool_calls": [{"index": i, "id": tc["id"], "type": "function",
                                        "function": {"name": tc["function"]["name"], "arguments": ""}}]})
                    ev({"tool_calls": [{"index": i, "function": {"arguments": tc["function"]["arguments"]}}]})
                ev({}, finish)
                if (body.get("stream_options") or {}).get("include_usage"):
                    d = dict(base, choices=[], usage=usage)
                    self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

        self._srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        self._srv.daemon_threads = True
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return self._srv.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._srv.server_address[1]}/v1"

    def stop(self):
        if self._srv:
            self._srv.shutdown()
            self._srv.server_close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", required=True, help="JSON list of steps")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--model", default="scripted-model")
    a = ap.parse_args(argv)
    with open(a.script) as f:
        steps = json.load(f)
    eng = ScriptedEngine(steps, model=a.model)
    print(f"READY {eng.start(a.port)}", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        eng.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
