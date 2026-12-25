#!/usr/bin/env python3
"""The `tailscale serve` stand-in in tests/_artifact_live.py, on its own.

IdentityProxy read a request body from Content-Length only and forwarded a
chunked request's Transfer-Encoding header with no body, so upstream waited
30 s for chunks and the browser test saw a hang instead of the server's
answer. It now refuses a chunked request with 411 before dialling upstream.
A stdlib upstream records what arrives; no artifact server is started.

Run: pytest tests/test_artifact_live_proxy.py
"""
import http.client
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _artifact_live import IdentityProxy  # noqa: E402


class _Upstream:
    def __init__(self):
        seen = self.seen = []

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                seen.append({"login": self.headers.get("Tailscale-User-Login"),
                             "te": self.headers.get("Transfer-Encoding"),
                             "body": self.rfile.read(n)})
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                       daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


def _post(port, body, headers):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("POST", "/api/artifacts", body=body, headers=headers)
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()


def test_a_sized_body_is_forwarded_with_the_proxys_identity():
    with _Upstream() as up, IdentityProxy(up.port, "max@example.com") as px:
        status, data = _post(px.port, b'{"html": "x"}', {
            "Content-Type": "application/json",
            "Tailscale-User-Login": "forged@example.com"})
    assert (status, data) == (200, b"ok")
    assert up.seen == [{"login": "max@example.com", "te": None,
                        "body": b'{"html": "x"}'}]


def test_a_chunked_body_is_refused_loudly_not_forwarded_empty():
    def chunks():
        yield b'{"html": '
        yield b'"x"}'
    with _Upstream() as up, IdentityProxy(up.port, "max@example.com") as px:
        # http.client sends an iterable body with no length chunked, and
        # sets Transfer-Encoding itself
        status, data = _post(px.port, chunks(), {
            "Content-Type": "application/json"})
    assert status == 411 and b"chunked" in data
    assert up.seen == []
