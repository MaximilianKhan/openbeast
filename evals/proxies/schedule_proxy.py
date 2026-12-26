#!/usr/bin/env python3
"""budget-schedule: a loopback OpenAI-compatible proxy that applies a per-turn
schedule of thinking on/off, thinking budget, reasoning effort, max_tokens and
sampling, between the UNCHANGED runner (agents/runner.py) and the engine.

    python3 evals/proxies/schedule_proxy.py \
        --upstream http://127.0.0.1:8080 --engine llama.cpp --policy sandwich \
        --listen 127.0.0.1:18091 --log /path/schedule-<arm>.jsonl
    # prints "READY <port>" once listening; point --base-url at
    # http://127.0.0.1:<port>/v1

    python3 evals/proxies/schedule_proxy.py --explain body.json --engine tensorfold --policy sandwich
    # offline: the features, the decision and the rewritten fields for one body

What it does to a POST .../chat/completions whose body is a JSON object: reads
the features (evals/proxies/schedule_policy.py), asks the policy for a
decision, writes it in the engine's own fields, and forwards. Everything else
(every other path and method, non-JSON bodies, the response bytes, SSE streams,
error statuses and their headers such as Retry-After) passes through untouched.
Every chat request gets one JSONL line in --log: the features, the rule that
fired, the fields changed (before/after), the upstream status, the latency the
proxy added before forwarding, finish_reason, usage and reasoning characters.
No message text, header or key is ever logged.

Deterministic: the decision is a pure function of the request body (and the
fixed options). The proxy keeps no per-conversation state, so four runner
jobs through one proxy cannot bleed into each other.

Safety valves:
  * max_tokens is only ever lowered (fitting), never raised.
  * --strip-on-refusal (default on): when the engine answers 400 to a request
    the proxy added a budget or effort field to, and the error names it, the
    request is sent once more without the proxy's reasoning fields and the
    line is logged `refused_fallback`. TensorFold refuses a positive
    thinking_budget on an engine without budget support with exactly such a
    400 (docs/api.md), and an eval turn lost to it would be an infra loss.
  * --fit-context N|auto: omp-style output fitting, max_tokens cut to the
    room the window has left (never below 1,024), so a long unit does not hit
    the engine's overflow refusal.

Stdlib only. A harness change disguised as serving: record the policy name and
its sha (printed at start, in every log line) in the arm's --model-name.
"""
from __future__ import annotations

import argparse
import http.client
import http.server
import ipaddress
import json
import os
import socket
import sys
import threading
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import schedule_policy as sp  # noqa: E402

HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
       "trailers", "transfer-encoding", "upgrade", "content-length", "host", "accept-encoding"}
CHAT_SUFFIXES = ("/chat/completions",)
REASONING_FIELDS = ("thinking_budget", "reasoning_budget_tokens", "reasoning_effort",
                    "reasoning_budget_message")


class StreamTap:
    """Reads SSE bytes as they pass and keeps finish_reason, usage and the
    reasoning character count. Never alters the bytes."""

    def __init__(self):
        self.buf = b""
        self.finish = None
        self.usage = None
        self.reasoning_chars = 0
        self.content_chars = 0
        self.tool_calls = 0

    def feed(self, data: bytes) -> None:
        self.buf += data
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            if not line.startswith(b"data:"):
                continue
            payload = line[5:].strip()
            if not payload or payload == b"[DONE]":
                continue
            try:
                ev = json.loads(payload)
            except ValueError:
                continue
            if isinstance(ev, dict):
                self.take(ev, delta=True)

    def take(self, ev: dict, delta: bool) -> None:
        if ev.get("usage"):
            self.usage = ev["usage"]
        for ch in ev.get("choices") or []:
            if not isinstance(ch, dict):
                continue
            if ch.get("finish_reason"):
                self.finish = ch["finish_reason"]
            m = ch.get("delta" if delta else "message") or {}
            for k in ("reasoning_content", "reasoning"):
                if isinstance(m.get(k), str):
                    self.reasoning_chars += len(m[k])
            if isinstance(m.get("content"), str):
                self.content_chars += len(m["content"])
            tcs = m.get("tool_calls") or []
            if delta:
                self.tool_calls += sum(1 for t in tcs if isinstance(t, dict) and t.get("id"))
            else:
                self.tool_calls += len(tcs)

    def summary(self) -> dict:
        return {"finish_reason": self.finish, "usage": self.usage,
                "reasoning_chars": self.reasoning_chars, "content_chars": self.content_chars,
                "tool_calls": self.tool_calls}


class ScheduleProxy:
    def __init__(self, upstream: str, policy: sp.Policy, engine: sp.EngineProfile,
                 listen: tuple[str, int] = ("127.0.0.1", 0), log_path: str | None = None,
                 fit_ctx: int | None = None, api_key: str | None = None,
                 timeout: float = 7200.0, strip_on_refusal: bool = True):
        u = urllib.parse.urlsplit(upstream.rstrip("/"))
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ValueError(f"--upstream must be http(s)://host[:port][/prefix], not {upstream!r}")
        self.u = u
        self.prefix = u.path.rstrip("/")
        self.policy, self.engine = policy, engine
        self.fit_ctx, self.api_key, self.timeout = fit_ctx, api_key, timeout
        self.strip_on_refusal = strip_on_refusal
        self.sha = sp.policy_sha(policy, engine, {"fit_ctx": fit_ctx, "strip": strip_on_refusal})
        self.log_path = log_path
        self._lock = threading.Lock()
        self.seq = 0
        self.stats = {"requests": 0, "chat": 0, "rewritten": 0, "refused_fallback": 0,
                      "upstream_errors": 0, "rules": {}}
        self.srv = http.server.ThreadingHTTPServer(listen, _handler(self))
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        self.host = listen[0]

    # ── lifecycle ──
    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> "ScheduleProxy":
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05},
                         daemon=True).start()
        return self

    def stop(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()

    # ── upstream ──
    def conn(self) -> http.client.HTTPConnection:
        port = self.u.port or (443 if self.u.scheme == "https" else 80)
        cls = http.client.HTTPSConnection if self.u.scheme == "https" else http.client.HTTPConnection
        return cls(self.u.hostname, port, timeout=self.timeout)

    def log(self, rec: dict) -> None:
        if not self.log_path:
            return
        line = json.dumps(rec, sort_keys=True, default=str) + "\n"
        with self._lock:
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(line)

    def plan(self, body: dict) -> tuple[dict, dict]:
        """(new body, log record) for one chat body. Pure apart from counters."""
        f = sp.extract(body)
        d = self.policy.decide(f, body)
        fit = None
        if self.fit_ctx:
            fit = sp.fit_max_tokens(f, self.fit_ctx)
        ap = sp.apply_decision(body, d, self.engine, fit_cap=fit)
        rec = {"policy": self.policy.name, "sha": self.sha, "engine": self.engine.name,
               "rule": d.rule, "features": f.summary(), "changes": ap.changes, "notes": ap.notes,
               "fit_cap": fit}
        return ap.body, rec


def _handler(px: ScheduleProxy):
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _read_body(self) -> bytes:
            if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                out = b""
                while True:
                    size = int(self.rfile.readline().split(b";")[0].strip() or b"0", 16)
                    if size == 0:
                        self.rfile.readline()
                        return out
                    out += self.rfile.read(size)
                    self.rfile.readline()
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(n) if n else b""

        def _local(self, code: int, obj: dict) -> None:
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):  # noqa: N802
            if self.path.startswith("/_schedule/"):
                with px._lock:
                    st = json.loads(json.dumps(px.stats))
                return self._local(200, {"policy": px.policy.name, "sha": px.sha,
                                         "engine": px.engine.name, "fit_ctx": px.fit_ctx, **st})
            self._proxy()

        def do_POST(self):  # noqa: N802
            self._proxy()

        do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = do_POST  # noqa: N815

        def _proxy(self):
            t0 = time.perf_counter()
            raw = self._read_body() if self.command not in ("GET", "HEAD") else b""
            with px._lock:
                px.stats["requests"] += 1
                px.seq += 1
                seq = px.seq
            rec = None
            send = raw
            original = None
            if self.command == "POST" and self.path.split("?")[0].endswith(CHAT_SUFFIXES) and raw:
                try:
                    body = json.loads(raw)
                except ValueError:
                    body = None
                if isinstance(body, dict):
                    new, rec = px.plan(body)
                    original = body
                    if rec["changes"]:
                        # ensure_ascii: a lone surrogate (which json.loads
                        # accepts) must survive the round trip as an escape
                        send = json.dumps(new, separators=(",", ":")).encode()
                    rec.update(seq=seq, ts=round(time.time(), 3), path=self.path.split("?")[0],
                               stream=bool(body.get("stream")))
                    with px._lock:
                        px.stats["chat"] += 1
                        px.stats["rewritten"] += bool(rec["changes"])
                        px.stats["rules"][rec["rule"]] = px.stats["rules"].get(rec["rule"], 0) + 1
            added_ms = (time.perf_counter() - t0) * 1000
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
            if px.api_key:
                headers = {k: v for k, v in headers.items() if k.lower() != "authorization"}
                headers["Authorization"] = f"Bearer {px.api_key}"
            try:
                resp, c = self._forward(send, headers)
                if (resp.status == 400 and rec is not None and px.strip_on_refusal
                        and any(k in rec["changes"] for k in REASONING_FIELDS)):
                    err = resp.read()
                    c.close()
                    low = err.decode("utf-8", "replace").lower()
                    named = [k for k in rec["changes"] if k in REASONING_FIELDS
                             and (k in low or "budget" in low or "effort" in low)]
                    if named:
                        retry = dict(json.loads(send))
                        for k in REASONING_FIELDS:
                            if k in rec["changes"]:
                                if rec["changes"][k][0] == "<absent>":
                                    retry.pop(k, None)
                                else:
                                    retry[k] = original[k]
                        rec["refused_fallback"] = named
                        with px._lock:
                            px.stats["refused_fallback"] += 1
                        resp, c = self._forward(json.dumps(retry, separators=(",", ":")).encode(),
                                                headers)
                    else:
                        return self._relay_buffered(resp.status, resp.getheaders(), err, rec,
                                                    added_ms, t0)
            except (OSError, http.client.HTTPException) as e:
                with px._lock:
                    px.stats["upstream_errors"] += 1
                if rec is not None:
                    rec.update(status=502, error=type(e).__name__, added_ms=round(added_ms, 3))
                    px.log(rec)
                return self._local(502, {"error": {"message": f"schedule proxy: upstream unreachable "
                                                              f"({type(e).__name__})",
                                                   "type": "upstream_error", "code": 502}})
            try:
                self._relay(resp, rec, added_ms, t0)
            finally:
                c.close()

        def _forward(self, data: bytes, headers: dict):
            c = px.conn()
            hdrs = dict(headers)
            if data or self.command in ("POST", "PUT", "PATCH"):
                hdrs["Content-Length"] = str(len(data))
            c.request(self.command, px.prefix + self.path, body=data or None, headers=hdrs)
            return c.getresponse(), c

        def _send_head(self, status: int, headers, length: int | None):
            self.send_response(status)
            for k, v in headers:
                if k.lower() not in HOP:
                    self.send_header(k, v)
            if length is None:
                self.send_header("Transfer-Encoding", "chunked")
            else:
                self.send_header("Content-Length", str(length))
            self.end_headers()

        def _relay_buffered(self, status, headers, data: bytes, rec, added_ms, t0):
            self._send_head(status, headers, len(data))
            if self.command != "HEAD":
                self.wfile.write(data)
            self._finish_log(rec, status, added_ms, t0, data=data)

        def _relay(self, resp, rec, added_ms, t0):
            length = resp.getheader("Content-Length")
            chunked = length is None and self.command != "HEAD" and resp.status not in (204, 304)
            if not chunked:
                data = resp.read()
                return self._relay_buffered(resp.status, resp.getheaders(), data, rec, added_ms, t0)
            self._send_head(resp.status, resp.getheaders(), None)
            tap = StreamTap() if rec is not None else None
            try:
                while True:
                    data = resp.read1(65536)
                    if not data:
                        break
                    if tap:
                        tap.feed(data)
                    self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                if rec is not None:
                    rec["client_gone"] = True     # closing upstream (finally) cancels the engine
            except (OSError, http.client.HTTPException) as e:
                if rec is not None:
                    rec["upstream_cut"] = type(e).__name__
                self.close_connection = True
            if rec is not None:
                self._finish_log(rec, resp.status, added_ms, t0, tap=tap)

        def _finish_log(self, rec, status, added_ms, t0, data: bytes | None = None, tap=None):
            if rec is None:
                return
            rec.update(status=status, added_ms=round(added_ms, 3),
                       total_ms=round((time.perf_counter() - t0) * 1000, 1))
            if tap is None and data is not None and status == 200:
                tap = StreamTap()
                try:
                    obj = json.loads(data)
                    if isinstance(obj, dict):
                        tap.take(obj, delta=False)
                except ValueError:
                    pass
            if tap is not None:
                rec.update(tap.summary())
            px.log(rec)

    return H


def detect_ctx(upstream: str, api_key: str | None, timeout: float = 10.0) -> int | None:
    """The served window: llama.cpp /props n_ctx, else /v1/models max_model_len
    or context_length (vLLM, TensorFold). None when nothing says."""
    import urllib.request
    base = upstream.rstrip("/")
    hdr = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    for path, pick in (
        ("/props", lambda j: (j.get("default_generation_settings") or {}).get("n_ctx") or j.get("n_ctx")),
        ("/v1/models", lambda j: next((m.get("max_model_len") or m.get("context_length")
                                       or (m.get("meta") or {}).get("n_ctx_train")
                                       for m in j.get("data") or [] if isinstance(m, dict)), None)),
    ):
        try:
            with urllib.request.urlopen(urllib.request.Request(base + path, headers=hdr),
                                        timeout=timeout) as r:
                v = pick(json.load(r))
                if isinstance(v, int) and v > 0:
                    return v
        except (OSError, ValueError):
            continue
    return None


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--upstream", help="the engine (or gate) origin, e.g. http://127.0.0.1:8080")
    ap.add_argument("--listen", default="127.0.0.1:0", help="HOST:PORT (default loopback, any port)")
    ap.add_argument("--engine", default="generic", choices=sorted(sp.ENGINES))
    ap.add_argument("--policy", default="passthrough",
                    help=f"built-in ({', '.join(sp.BUILTIN)}) or a policy JSON file")
    ap.add_argument("--temperature", type=float, help="set temperature on every chat request")
    ap.add_argument("--fit-context", default="off", help="N | auto | off: omp-style max_tokens fitting")
    ap.add_argument("--log", help="JSONL decision log (appended)")
    ap.add_argument("--api-key-env", help="send this env var's key upstream (replaces the client's)")
    ap.add_argument("--timeout", type=float, default=7200.0, help="upstream read timeout, s")
    ap.add_argument("--no-strip-on-refusal", action="store_true")
    ap.add_argument("--allow-remote-listen", action="store_true",
                    help="allow a non-loopback --listen host together with --api-key-env "
                         "(the proxy then hands that key to anyone who reaches the port)")
    ap.add_argument("--explain", help="offline: print the decision for one request body (JSON file)")
    a = ap.parse_args(argv)

    policy = sp.build(a.policy, a.temperature)
    engine = sp.ENGINES[a.engine]
    if a.explain:
        body = json.loads(Path(a.explain).read_text(encoding="utf-8"))
        f = sp.extract(body)
        d = policy.decide(f, body)
        fit_ctx = int(a.fit_context) if a.fit_context.isdigit() and int(a.fit_context) else None
        fit = sp.fit_max_tokens(f, fit_ctx) if fit_ctx else None
        out = sp.apply_decision(body, d, engine, fit_cap=fit)
        # the serving sha: the same extra the proxy hashes (the window, not the fitted cap)
        sha = sp.policy_sha(policy, engine, {"fit_ctx": fit_ctx, "strip": not a.no_strip_on_refusal})
        print(json.dumps({"policy": policy.name, "sha": sha,
                          "features": f.summary(), "rule": d.rule, "changes": out.changes,
                          "notes": out.notes}, indent=2, default=str))
        return 0
    if not a.upstream:
        ap.error("--upstream is required (or --explain)")
    host, _, port = a.listen.rpartition(":")
    host = host or "127.0.0.1"
    if a.api_key_env and not a.allow_remote_listen and not _is_loopback(host.strip("[]")):
        # every method and path is forwarded with the key: off loopback the
        # proxy would be an open relay holding a device credential
        ap.error(f"--listen {a.listen}: not loopback, and --api-key-env injects a key upstream "
                 "(pass --allow-remote-listen to mean it)")
    key = os.environ.get(a.api_key_env, "") if a.api_key_env else None
    if a.api_key_env and not key:
        ap.error(f"{a.api_key_env} is empty")
    fit = None
    if a.fit_context == "auto":
        fit = detect_ctx(a.upstream, key)
        if fit is None:
            print("schedule-proxy: --fit-context auto: the window is unknown, fitting off",
                  file=sys.stderr)
    elif a.fit_context not in ("off", "", "0"):
        fit = int(a.fit_context)
    px = ScheduleProxy(a.upstream, policy, engine, listen=(host, int(port or 0)),
                       log_path=a.log, fit_ctx=fit, api_key=key, timeout=a.timeout,
                       strip_on_refusal=not a.no_strip_on_refusal)
    print(f"schedule-proxy: policy {policy.name} sha {px.sha} engine {engine.name} "
          f"fit_ctx {fit or 'off'} -> {px.u.scheme}://{px.u.hostname}:{px.u.port or ''}{px.prefix}",
          file=sys.stderr)
    print(f"READY {px.port}", flush=True)
    try:
        px.srv.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        px.srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
