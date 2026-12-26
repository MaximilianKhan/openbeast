"""A loopback canary proxy: evidence that a harness tried to leave the box.

The seal already denies every outbound connection but loopback, and a denied
connect leaves no trace a test can read. So the driver also points the
harness's proxy variables (HTTP_PROXY, HTTPS_PROXY, ALL_PROXY, both cases,
NODE_USE_ENV_PROXY for Node) at this recorder, with NO_PROXY covering only
loopback. A client that honours them (Python requests/httpx/litellm, Bun,
Node with NODE_USE_ENV_PROXY) sends its CONNECT or absolute-URI request here
instead; the canary records the target host and refuses with 403. Its hits
go into the results header (harness.canary_hits): zero hits plus the seal is
the offline claim, and any hit names the feature that phoned home.

It cannot see a client that ignores proxy variables (the seal still blocks
that one). Name resolution is denied by the seal itself on macOS since
2026-12-21 (seal.DNS_DENY: the mDNSResponder socket and mach services); on
Linux the network is the container's rule. The residual gaps are written
down in evals/xharness/README.md.
"""
from __future__ import annotations

import http.server
import threading
import time
import urllib.parse


class Canary:
    def __init__(self):
        self.hits: list[dict] = []
        self._mu = threading.Lock()
        self._srv: http.server.ThreadingHTTPServer | None = None

    def start(self) -> int:
        can = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def _hit(self):
                target = self.path
                host = (target.split(":")[0] if self.command == "CONNECT"
                        else urllib.parse.urlsplit(target).hostname or self.headers.get("Host", ""))
                with can._mu:
                    can.hits.append({"t": time.time(), "method": self.command, "host": host,
                                     "target": target[:300]})
                self.send_response(403, "blocked by the xharness canary")
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_CONNECT = do_GET = do_POST = do_PUT = do_HEAD = do_DELETE = do_PATCH = _hit

        self._srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self._srv.daemon_threads = True
        threading.Thread(target=self._srv.serve_forever, daemon=True, name="xh-canary").start()
        return self._srv.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._srv.server_address[1]}"

    def env(self) -> dict:
        u = self.url
        e = {"NO_PROXY": "127.0.0.1,localhost,::1", "no_proxy": "127.0.0.1,localhost,::1",
             "NODE_USE_ENV_PROXY": "1"}
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            e[k] = e[k.lower()] = u
        return e

    def snapshot(self) -> list[dict]:
        with self._mu:
            return list(self.hits)

    def stop(self):
        if self._srv:
            self._srv.shutdown()
            self._srv.server_close()
