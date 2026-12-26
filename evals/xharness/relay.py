#!/usr/bin/env python3
"""A loopback OpenAI-compatible relay that puts one arm's budgets in front of
any agent harness (stdlib only).

    harness (sandboxed) --> 127.0.0.1:<port> relay --> the real endpoint

What it does to every /v1/chat/completions request (RelayPolicy):

  * max_tokens := the arm's per-turn cap (T2: 8,192), whatever the harness
    sent; the other spellings of a reply cap (max_completion_tokens,
    llama.cpp's n_predict, max_new_tokens, max_output_tokens) are dropped, so
    the cap cannot be bypassed by spelling. A harness that sends a different
    cap is logged (harness_max_tokens; the other spellings: dropped_caps).
  * chat_template_kwargs.enable_thinking := the arm's thinking switch (T2: on),
    exactly as agents/runner.py sends it; harness-side reasoning knobs
    (reasoning_effort, reasoning, thinking at the top level;
    thinking_budget, reasoning_budget in chat_template_kwargs) are dropped
    and logged, so the model thinks the way the arm says, not the way the
    harness defaults. With the switch unset (the server's default) a
    harness's own chat_template_kwargs.enable_thinking is dropped too, so
    "unset" really means the server default.
  * a body the policy cannot apply (a chat_template_kwargs or stream_options
    that is not an object) gets HTTP 400 before any turn is reserved.
  * seed (when the arm names one), n := 1, model := the served id.
  * the bearer key is added HERE, from the relay's own process (--api-key-env):
    the harness gets a dummy key and never sees the real one. Any
    Authorization the harness sends is dropped. Requests carry
    X-OpenBeast-Gate-Defaults: off, as every eval-mode runner request does.
  * the turn budget: a model reply is a turn (as in the runner: max_iter
    counts replies). Once `max_turns` replies have been served, every further
    request gets HTTP 400 {"error": {"message": "turn budget exhausted"}} and
    `exhausted` is set, so the driver can stop a harness that retries.
    Requests in flight hold a reservation, so parallel requests cannot
    overshoot the budget.
  * the wall: past `deadline` (time.time()), requests are refused the same
    way ("wall budget exhausted"); the driver kills the harness at the wall.

A reply cut at the cap is passed through untouched (finish_reason "length"):
how the harness copes with a cut reply is part of what is measured. The relay
records it (capped) and flags a reply whose completion_tokens exceed the cap
(cap_exceeded: an engine that ignored max_tokens).

Logging, one format for every harness (relay.jsonl, one JSON object a line):
  {"kind": "turn", "turn": n, "t_start", "t_first_byte", "t_end", "latency_s",
   "stream", "status", "request": {"n_messages", "prefix_reused",
   "new_messages", "tools", "params", "policy"}, "response": {"content",
   "reasoning", "reasoning_chars", "tool_calls", "finish_reason", "model"},
   "usage": {...}, "capped", "cap_exceeded"}
  {"kind": "refused" | "upstream_error" | "aux", ...}
plus stats.json (the runner's OPENBEAST_AGENT_STATS_FILE keys: tokens_prompt,
tokens_completion, tokens_total, iterations, reasoning_turns) and relay.log
in the runner's stdout protocol ("[iter N/M]", "TOKENS: prompt= completion=
total="), so run_eval's own parsers read it.

Streaming (SSE) is passed through chunk by chunk; usage is requested from the
engine (stream_options.include_usage) and the usage-only chunk is withheld
from a harness that did not ask for it.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import http.server
import json
import os
import sys
import threading
import time
import urllib.parse

GATE_DEFAULTS_HEADER = "X-OpenBeast-Gate-Defaults"   # agents/runner.py, the same name
CHAT_PATHS = ("/v1/chat/completions", "/chat/completions")
MODELS_PATHS = ("/v1/models", "/models")
#: Request keys a harness may use to set its own thinking: dropped, so the
#: arm's switch is the only one the engine sees.
REASONING_KEYS = ("reasoning_effort", "reasoning", "thinking", "enable_thinking")
#: Other spellings of a per-reply cap: dropped, so max_tokens (the arm's) is the
#: only one the engine reads (llama-server prefers n_predict over max_tokens).
CAP_ALIASES = ("n_predict", "max_new_tokens", "max_output_tokens")
#: chat_template_kwargs keys a harness may use to set its own thinking: the arm
#: sets enable_thinking (or, unset, nothing), and the budgets never pass.
CTK_THINKING_KEYS = ("enable_thinking", "thinking_budget", "reasoning_budget")
EXHAUSTED_TURNS = "turn budget exhausted"
EXHAUSTED_WALL = "wall budget exhausted"
REASONING_LOG_CHARS = 20000      # tail of each turn's reasoning kept in the log


def relay_sha() -> str:
    """sha256[:12] of this file: the relay's identity in a results header."""
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


class RelayPolicy:
    """The arm's request policy. `thinking` is "on", "off" or None (send
    nothing: the server's default, as the runner does with the switch unset)."""

    def __init__(self, cap: int = 8192, thinking: str | None = "on", seed: int | None = None,
                 max_turns: int = 0, served_model: str | None = None,
                 temperature: float | None = None, deadline: float | None = None):
        if thinking not in ("on", "off", None):
            raise ValueError(f"thinking must be on, off or None, not {thinking!r}")
        self.cap = int(cap)
        self.thinking = thinking
        self.seed = seed
        self.max_turns = int(max_turns or 0)
        self.served_model = served_model
        self.temperature = temperature
        self.deadline = deadline

    def describe(self) -> dict:
        return {"cap": self.cap, "thinking": self.thinking, "seed": self.seed,
                "max_turns": self.max_turns, "served_model": self.served_model,
                "temperature": self.temperature}

    def apply(self, body: dict) -> tuple[dict, dict]:
        """(the body to forward, what was changed). Never touches messages
        or tools: the harness's conversation is forwarded as it sent it.
        Raises TypeError/ValueError on a body it cannot apply (the relay
        answers 400)."""
        out = dict(body)
        changed: dict = {}
        caps = {k: out.pop(k) for k in CAP_ALIASES if k in out}
        if caps:
            changed["dropped_caps"] = caps
        hm = out.pop("max_completion_tokens", None)
        hm = out.get("max_tokens", hm)
        if self.cap > 0:
            out["max_tokens"] = self.cap
        else:
            out.pop("max_tokens", None)
        if hm != out.get("max_tokens"):
            changed["harness_max_tokens"] = hm
        dropped = {k: out.pop(k) for k in REASONING_KEYS if k in out}
        if dropped:
            changed["dropped"] = dropped
        raw_ctk = out.get("chat_template_kwargs")
        if raw_ctk is not None and not isinstance(raw_ctk, dict):
            raise ValueError("chat_template_kwargs is not an object")
        ctk = dict(raw_ctk or {})
        if self.thinking is not None:
            if ctk.get("enable_thinking") != (self.thinking == "on"):
                changed["harness_enable_thinking"] = ctk.get("enable_thinking")
        dropped_ctk = {k: ctk.pop(k) for k in CTK_THINKING_KEYS
                       if k in ctk and not (k == "enable_thinking" and self.thinking is not None)}
        if dropped_ctk:
            changed["dropped_ctk"] = dropped_ctk
        if self.thinking is not None:
            ctk["enable_thinking"] = self.thinking == "on"
        if ctk:
            out["chat_template_kwargs"] = ctk
        else:
            out.pop("chat_template_kwargs", None)
        if self.seed is not None:
            out["seed"] = int(self.seed)
        if self.temperature is not None:
            if out.get("temperature") != self.temperature:
                changed["harness_temperature"] = out.get("temperature")
            out["temperature"] = self.temperature
        if out.get("n") not in (None, 1):
            changed["harness_n"] = out["n"]
        out.pop("n", None)
        if self.served_model and out.get("model") != self.served_model:
            changed["harness_model"] = out.get("model")
            out["model"] = self.served_model
        if out.get("stream"):
            raw_so = out.get("stream_options")
            if raw_so is not None and not isinstance(raw_so, dict):
                raise ValueError("stream_options is not an object")
            so = dict(raw_so or {})
            changed["harness_include_usage"] = bool(so.get("include_usage"))
            so["include_usage"] = True
            out["stream_options"] = so
        return out, changed


def _usage_of(u) -> dict | None:
    if not isinstance(u, dict):
        return None
    out = {}
    for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
        v = u.get(k)
        if isinstance(v, int) and not isinstance(v, bool):
            out[k] = v
    for k in ("completion_tokens_details", "prompt_tokens_details"):
        if isinstance(u.get(k), dict):
            out[k] = u[k]
    return out or None


class _Accum:
    """Builds one reply from a non-stream body or from SSE chunks."""

    def __init__(self):
        self.content: list[str] = []
        self.reasoning: list[str] = []
        self.tool_calls: dict[int, dict] = {}
        self.finish_reason = None
        self.usage = None
        self.model = None

    def message(self, msg: dict):
        if not isinstance(msg, dict):
            return
        if isinstance(msg.get("content"), str):
            self.content.append(msg["content"])
        for k in ("reasoning_content", "reasoning"):
            if isinstance(msg.get(k), str):
                self.reasoning.append(msg[k])
                break
        for i, tc in enumerate(msg.get("tool_calls") or []):
            idx = tc.get("index", i) if isinstance(tc, dict) else i
            slot = self.tool_calls.setdefault(idx, {"id": None, "name": "", "arguments": ""})
            if not isinstance(tc, dict):
                continue
            if tc.get("id"):
                slot["id"] = tc["id"]
            fn = tc.get("function") or {}
            if fn.get("name"):
                slot["name"] += fn["name"]
            if isinstance(fn.get("arguments"), str):
                slot["arguments"] += fn["arguments"]

    def body(self, d: dict):
        self.model = d.get("model") or self.model
        ch = (d.get("choices") or [{}])[0] if d.get("choices") else {}
        self.message(ch.get("message") or {})
        self.finish_reason = ch.get("finish_reason") or self.finish_reason
        self.usage = _usage_of(d.get("usage")) or self.usage

    def chunk(self, d: dict):
        self.model = d.get("model") or self.model
        for ch in d.get("choices") or []:
            self.message(ch.get("delta") or {})
            if ch.get("finish_reason"):
                self.finish_reason = ch["finish_reason"]
        if d.get("usage"):
            self.usage = _usage_of(d["usage"]) or self.usage

    def result(self) -> dict:
        reasoning = "".join(self.reasoning)
        return {"content": "".join(self.content),
                "reasoning": reasoning[-REASONING_LOG_CHARS:],
                "reasoning_chars": len(reasoning),
                "tool_calls": [self.tool_calls[k] for k in sorted(self.tool_calls)],
                "finish_reason": self.finish_reason, "model": self.model}


class Relay:
    """One unit's relay. start() -> port; stop(). Thread-safe counters."""

    def __init__(self, upstream: str, policy: RelayPolicy, log_dir: str,
                 api_key: str | None = None, timeout_s: float = 1800.0):
        u = urllib.parse.urlsplit(upstream.rstrip("/"))
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ValueError(f"upstream must be an http(s) URL, not {upstream!r}")
        self.upstream = u
        self.base_path = u.path or ""
        if self.base_path.endswith("/v1"):
            self.base_path = self.base_path[:-3]
        self.policy = policy
        self._api_key = api_key
        self.timeout_s = timeout_s
        self.log_dir = log_dir
        os.makedirs(log_dir, exist_ok=True)
        self.log_path = os.path.join(log_dir, "relay.jsonl")
        self.stats_path = os.path.join(log_dir, "stats.json")
        self.text_path = os.path.join(log_dir, "relay.log")
        self._mu = threading.Lock()
        self._log_mu = threading.Lock()
        self._stats_mu = threading.Lock()
        self.turns = 0
        self.inflight = 0
        self.tokens_prompt = 0
        self.tokens_completion = 0
        self.reasoning_turns = 0
        self.capped_turns = 0
        self.cap_exceeded = 0
        self.usage_missing = 0
        self.upstream_errors = 0
        self.errors_since_turn = 0     # upstream errors after the last served reply
        self.refused = 0
        self.exhausted: str | None = None     # EXHAUSTED_TURNS / EXHAUSTED_WALL once hit
        self.t_exhausted: float | None = None
        self.response_models: dict = {}
        self._prev_messages: list = []
        self._server: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        for p in (self.log_path, self.text_path):
            open(p, "w").close()
        self._write_stats()

    # -- lifecycle ---------------------------------------------------------
    @property
    def port(self) -> int:
        return self._server.server_address[1] if self._server else 0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def start(self, port: int = 0) -> int:
        relay = self

        class H(_Handler):
            pass
        H.relay = relay
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True,
                                        name=f"xh-relay-{self.port}")
        self._thread.start()
        return self.port

    def stop(self):
        if self._server:
            self._server.shutdown()
            self._server.server_close()
        self._finish_text()

    # -- accounting ----------------------------------------------------------
    def snapshot(self) -> dict:
        with self._mu:
            return {"tokens_prompt": self.tokens_prompt,
                    "tokens_completion": self.tokens_completion,
                    "tokens_total": self.tokens_prompt + self.tokens_completion,
                    "iterations": self.turns, "reasoning_turns": self.reasoning_turns,
                    "capped_turns": self.capped_turns, "cap_exceeded": self.cap_exceeded,
                    "usage_missing": self.usage_missing,
                    "upstream_errors": self.upstream_errors,
                    "errors_since_turn": self.errors_since_turn, "refused": self.refused,
                    "exhausted": self.exhausted, "response_models": dict(self.response_models)}

    def _gone(self, what: str) -> bool:
        """True (and one stderr line) when the unit dir was torn down under us.

        A unit that hits its wall is removed while a late request may still be
        settling; its bookkeeping then has nowhere to go and must not crash the
        handler thread. The dir is never recreated."""
        if os.path.isdir(self.log_dir):
            return False
        print(f"xh-relay: unit dir gone, late {what} not written", file=sys.stderr)
        return True

    def _write_stats(self):
        # One writer at a time: concurrent settles (two requests in flight as a
        # unit's wall strikes) shared the one tmp name, so the second
        # os.replace found it already moved (FileNotFoundError, 163_bigint_divmod_a
        # in XH_OMP_DS1214D_C32, the unit dir intact). The snapshot is taken
        # under the same lock, so the last file written is the latest state.
        with self._stats_mu:
            if self._gone("stats"):
                return
            tmp = self.stats_path + ".tmp"
            try:
                with open(tmp, "w") as f:
                    json.dump(self.snapshot(), f)
                os.replace(tmp, self.stats_path)
            except FileNotFoundError:      # dir removed between the check and the write
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                self._gone("stats")

    def _append(self, path: str, text: str, what: str):
        if self._gone(what):
            return
        try:
            with self._log_mu, open(path, "a") as f:
                f.write(text)
        except FileNotFoundError:
            self._gone(what)

    def _finish_text(self):
        s = self.snapshot()
        with self._log_mu, open(self.text_path, "a") as f:
            f.write(f"TOKENS: prompt={s['tokens_prompt']} completion={s['tokens_completion']} "
                    f"total={s['tokens_total']}\n")
            f.write(f"REASONING_TURNS: {s['reasoning_turns']}\n")
            f.write(f"API_ERRORS: {s['upstream_errors']}\n")

    def log(self, row: dict):
        self._append(self.log_path, json.dumps(row, ensure_ascii=False) + "\n", "log row")

    def reserve(self) -> str | None:
        """Take a turn slot; the refusal text when there is none."""
        with self._mu:
            if self.policy.deadline is not None and time.time() >= self.policy.deadline:
                why = EXHAUSTED_WALL
            elif self.policy.max_turns and self.turns + self.inflight >= self.policy.max_turns:
                why = EXHAUSTED_TURNS
            else:
                self.inflight += 1
                return None
            self.refused += 1
            if self.exhausted is None:
                self.exhausted, self.t_exhausted = why, time.time()
            return why

    def settle(self, served: bool, result: dict | None = None, usage: dict | None = None) -> int:
        """Release the reservation; count a served reply as a turn."""
        with self._mu:
            self.inflight -= 1
            if not served:
                self.upstream_errors += 1
                self.errors_since_turn += 1
                return self.turns
            self.turns += 1
            self.errors_since_turn = 0
            n = self.turns
            if usage:
                self.tokens_prompt += int(usage.get("prompt_tokens") or 0)
                self.tokens_completion += int(usage.get("completion_tokens") or 0)
            else:
                self.usage_missing += 1
            if result:
                if result.get("reasoning_chars"):
                    self.reasoning_turns += 1
                if result.get("finish_reason") == "length":
                    self.capped_turns += 1
                if usage and self.policy.cap and (usage.get("completion_tokens") or 0) > self.policy.cap:
                    self.cap_exceeded += 1
                m = result.get("model")
                if m:
                    self.response_models[m] = self.response_models.get(m, 0) + 1
        self._append(self.text_path, f"[iter {n}/{self.policy.max_turns or 0}]\n", "iter line")
        self._write_stats()
        return n

    def message_delta(self, messages: list) -> tuple[int, list]:
        """(how many leading messages repeat the previous request, the rest)."""
        with self._mu:
            prev = self._prev_messages
            k = 0
            while k < len(prev) and k < len(messages) and prev[k] == messages[k]:
                k += 1
            self._prev_messages = messages
        return k, messages[k:]

    # -- upstream ------------------------------------------------------------
    def headers(self) -> dict:
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             GATE_DEFAULTS_HEADER: "off"}
        if self._api_key:
            h["Authorization"] = f"Bearer {self._api_key}"
        return h

    def connect(self) -> http.client.HTTPConnection:
        u = self.upstream
        cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        return cls(u.hostname, u.port, timeout=self.timeout_s)


class _Handler(http.server.BaseHTTPRequestHandler):
    relay: Relay = None          # set per server class
    protocol_version = "HTTP/1.0"
    server_version = "xh-relay/1"

    def log_message(self, *a):   # quiet
        pass

    # -- helpers ---------------------------------------------------------------
    def _send_json(self, status: int, obj: dict):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(data)
        except OSError:
            pass

    def _path(self) -> str:
        return urllib.parse.urlsplit(self.path).path.rstrip("/") or "/"

    # -- GET -------------------------------------------------------------------
    def do_GET(self):
        r = self.relay
        p = self._path()
        if p not in MODELS_PATHS:
            r.log({"kind": "aux", "method": "GET", "path": p, "status": 404, "t": time.time()})
            return self._send_json(404, {"error": {"message": f"relay: no route {p}"}})
        try:
            c = r.connect()
            c.request("GET", r.base_path + "/v1/models", headers=r.headers())
            resp = c.getresponse()
            data = resp.read()
            status = resp.status
        except OSError as e:
            data, status = b"", 0
            r.log({"kind": "upstream_error", "path": p, "error": str(e)[:300], "t": time.time()})
        if status == 200:
            body = data
        elif r.policy.served_model:   # engines without /v1/models still name one model
            body = json.dumps({"object": "list", "data": [
                {"id": r.policy.served_model, "object": "model", "owned_by": "relay"}]}).encode()
        else:
            return self._send_json(502, {"error": {"message": "relay: upstream /v1/models failed"}})
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    # -- POST ------------------------------------------------------------------
    def do_POST(self):
        r = self.relay
        p = self._path()
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if p not in CHAT_PATHS:
            r.log({"kind": "aux", "method": "POST", "path": p, "status": 404, "t": time.time()})
            return self._send_json(404, {"error": {"message": f"relay: no route {p}"}})
        try:
            body = json.loads(raw or b"{}")
            if not isinstance(body, dict):
                raise ValueError("body is not an object")
        except ValueError as e:
            return self._send_json(400, {"error": {"message": f"relay: bad JSON: {e}"}})
        # The policy and the request log first, before a turn is reserved: a
        # body they cannot handle is the harness's 400, never a leaked
        # reservation (review U052-3).
        try:
            fwd, changed = r.policy.apply(body)
            msgs = body.get("messages") if isinstance(body.get("messages"), list) else []
            tools = body.get("tools") or []
            if not isinstance(tools, list):
                raise TypeError("tools is not a list")
            req_tools = [((t.get("function") or {}).get("name") or t.get("name"))
                         for t in tools if isinstance(t, dict)]
            params = {kk: vv for kk, vv in body.items() if kk not in ("messages", "tools")}
        except (TypeError, ValueError, AttributeError) as e:
            r.log({"kind": "bad_request", "error": str(e)[:300], "t": time.time()})
            return self._send_json(400, {"error": {"message": f"relay: bad request: {e}",
                                                   "type": "invalid_request_error"}})
        why = r.reserve()
        if why:
            r.log({"kind": "refused", "reason": why, "t": time.time(),
                   "turns": r.turns, "max_turns": r.policy.max_turns})
            return self._send_json(400, {"error": {"message": why, "type": "invalid_request_error",
                                                   "code": "budget_exhausted"}})
        # From here the reservation is settled exactly once (review U052-2): a
        # second settle would drive `inflight` below zero and let one turn past
        # the budget. A reply the engine produced is booked as a turn BEFORE it
        # is written to the harness, so a harness that hung up still costs it.
        settled = False
        try:
            k, new = r.message_delta(msgs)
            req_log = {"n_messages": len(msgs), "prefix_reused": k, "new_messages": new,
                       "tools": req_tools, "params": params, "policy": changed}
            t0 = time.time()
            stream = bool(fwd.get("stream"))
            acc = _Accum()
            self._t_first_byte = None
            status = 0
            try:
                c = r.connect()
                c.request("POST", r.base_path + "/v1/chat/completions",
                          body=json.dumps(fwd).encode(), headers=r.headers())
                resp = c.getresponse()
                status = resp.status
                if status != 200:
                    data = resp.read()
                    settled = True
                    r.settle(False)
                    r.log({"kind": "upstream_error", "status": status, "t_start": t0,
                           "t_end": time.time(), "body": data[:2000].decode("utf-8", "replace"),
                           "request": req_log})
                    self._write_down(status, resp.getheader("Content-Type") or "application/json", data)
                    return
                if not stream:
                    data = resp.read()
                    self._t_first_byte = time.time()
                    try:
                        acc.body(json.loads(data))
                    except ValueError:
                        pass
                    settled = True
                    self._book_turn(acc, t0, stream, status, req_log)
                    self._write_down(200, "application/json", data)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.end_headers()
                want_usage = bool(changed.get("harness_include_usage"))
                self._pipe_sse(resp, acc, want_usage)
            except (OSError, http.client.HTTPException) as e:
                if settled:
                    return
                settled = True
                r.settle(False)
                r.log({"kind": "upstream_error", "status": status, "t_start": t0, "t_end": time.time(),
                       "error": str(e)[:300], "request": req_log})
                try:
                    self._send_json(502, {"error": {"message": f"relay: upstream failed: {e}"}})
                except OSError:
                    pass
                return
            settled = True
            self._book_turn(acc, t0, stream, status, req_log)
        finally:
            if not settled:              # anything unexpected: release the slot
                r.settle(False)

    def _book_turn(self, acc: "_Accum", t0: float, stream: bool, status: int, req_log: dict):
        """Count a reply the engine produced as a turn and log it."""
        r = self.relay
        t1 = time.time()
        res = acc.result()
        n = r.settle(True, res, acc.usage)
        usage = acc.usage or {}
        r.log({"kind": "turn", "turn": n, "t_start": t0,
               "t_first_byte": self._t_first_byte, "t_end": t1,
               "latency_s": round(t1 - t0, 3), "stream": stream, "status": status,
               "request": req_log, "response": res, "usage": acc.usage,
               "capped": res.get("finish_reason") == "length",
               "cap_exceeded": bool(r.policy.cap and (usage.get("completion_tokens") or 0) > r.policy.cap)})

    def _write_down(self, status: int, ctype: str, data: bytes):
        """Write one whole reply to the harness; a harness that hung up is
        logged (harness_disconnected), never booked as an upstream error."""
        try:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)
            self.wfile.flush()
        except OSError as e:
            self.relay.log({"kind": "harness_disconnected", "status": status,
                            "error": str(e)[:300], "t": time.time()})

    def _pipe_sse(self, resp, acc: _Accum, want_usage: bool):
        """Forward SSE events as they arrive; feed each data line to acc."""
        buf = b""
        while True:
            line = resp.readline()
            if not line:
                break
            if self._t_first_byte is None:
                self._t_first_byte = time.time()
            buf += line
            if line not in (b"\n", b"\r\n"):
                continue
            event, buf = buf, b""
            forward = True
            for ln in event.splitlines():
                if not ln.startswith(b"data:"):
                    continue
                payload = ln[5:].strip()
                if payload == b"[DONE]":
                    continue
                try:
                    d = json.loads(payload)
                except ValueError:
                    continue
                acc.chunk(d)
                if not want_usage and not d.get("choices") and d.get("usage"):
                    forward = False     # the usage-only chunk the harness did not ask for
            if forward:
                try:
                    self.wfile.write(event)
                    self.wfile.flush()
                except OSError:
                    break
        if buf:
            try:
                self.wfile.write(buf)
            except OSError:
                pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run one relay in the foreground (manual use).")
    ap.add_argument("--upstream", required=True, help="the real base URL, e.g. http://127.0.0.1:8080/v1")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--cap", type=int, default=8192)
    ap.add_argument("--thinking", choices=("on", "off", "unset"), default="on")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--max-turns", type=int, default=0)
    ap.add_argument("--served-model")
    ap.add_argument("--api-key-env", default="OPENBEAST_API_KEY",
                    help="env var holding the bearer key (read here, never passed on)")
    ap.add_argument("--log-dir", required=True)
    a = ap.parse_args(argv)
    pol = RelayPolicy(cap=a.cap, thinking=None if a.thinking == "unset" else a.thinking,
                      seed=a.seed, max_turns=a.max_turns, served_model=a.served_model)
    r = Relay(a.upstream, pol, a.log_dir, api_key=os.environ.get(a.api_key_env) or None)
    port = r.start(a.port)
    print(f"READY {port}", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        r.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
