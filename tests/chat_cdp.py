"""A tiny headless-Chromium driver for the beast-chat console tests.

Stdlib only: a minimal RFC 6455 client (text frames, masking, fragments,
ping/pong) and just enough of the Chrome DevTools Protocol to navigate,
evaluate, set headers and read the app manifest. No selenium, no playwright,
no websocket package — CI installs none of them.

find_chrome() returns None when no Chromium/Chrome is installed; callers
pytest.skip() on that. The browser is started under `nice -n 19` and
`ionice -c3` where they exist, with the sandbox rules of tests/_cdp_pipe.py,
killed by its recorded pid, and its profile directory removed.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request

# One finder for every browser suite (tests/_cdp_pipe.py): it honours both
# CHROME_BIN and OPENBEAST_TEST_CHROME, so setting either one steers the
# artifact, e2e and chat-console tests alike (it used to steer only half).
# The launch rules (sandbox, nice) are shared the same way (review U077-5).
from _cdp_pipe import SANDBOX_FLAGS, find_chrome, nice_prefix, sandbox_off  # noqa: E402,F401


class WebSocket:
    def __init__(self, url: str, timeout: float = 30.0):
        u = urllib.parse.urlsplit(url)
        self.sock = socket.create_connection((u.hostname, u.port or 80),
                                             timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + (("?" + u.query) if u.query else "")
        req = (f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\n"
               f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("websocket handshake: connection closed")
            resp += chunk
        head, _, rest = resp.partition(b"\r\n\r\n")
        self.buf = bytearray(rest)
        self._parts: list[bytes] = []      # fragments of a message in progress
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError(f"websocket handshake refused: {head[:80]!r}")

    def _fill(self, n: int) -> None:
        """Read until at least n bytes are buffered. Consumes nothing."""
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("websocket closed")
            self.buf += chunk

    def send_text(self, text: str) -> None:
        data = text.encode("utf-8")
        head = bytearray([0x81])
        n = len(data)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack(">H", n)
        else:
            head.append(0x80 | 127)
            head += struct.pack(">Q", n)
        mask = os.urandom(4)
        head += mask
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(head) + body)

    def _send_ctrl(self, opcode: int, payload: bytes = b"") -> None:
        mask = os.urandom(4)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes([0x80 | opcode, 0x80 | len(payload)]) + mask + body)

    def _frame(self) -> tuple[bool, int, bytes]:
        """One whole frame as (fin, opcode, payload).

        Nothing leaves self.buf until the WHOLE frame is buffered. The header
        used to be consumed first: a socket timeout before the payload arrived
        (a loaded box, a large DOM result) lost it, and the next read parsed
        payload bytes as a header, giving garbage lengths or a hang (review
        U077-4). Now a timeout leaves the buffer as it was and the next call
        parses the same frame again."""
        self._fill(2)
        b0, b1 = self.buf[0], self.buf[1]
        n, pos = b1 & 0x7F, 2
        if n == 126:
            self._fill(4)
            n, pos = struct.unpack(">H", bytes(self.buf[2:4]))[0], 4
        elif n == 127:
            self._fill(10)
            n, pos = struct.unpack(">Q", bytes(self.buf[2:10]))[0], 10
        mask = None
        if b1 & 0x80:
            self._fill(pos + 4)
            mask, pos = bytes(self.buf[pos:pos + 4]), pos + 4
        self._fill(pos + n)
        payload = bytes(self.buf[pos:pos + n])
        del self.buf[:pos + n]
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return bool(b0 & 0x80), b0 & 0x0F, payload

    def recv_text(self) -> str:
        """The next text message. A socket timeout (TimeoutError) leaves the
        stream in step: whole frames are consumed only once complete, and the
        fragments of a message in progress are kept on the instance."""
        while True:
            fin, opcode, payload = self._frame()
            if opcode == 0x9:
                self._send_ctrl(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x8:
                raise ConnectionError("websocket closed by peer")
            self._parts.append(payload)
            if fin:
                parts, self._parts = self._parts, []
                return b"".join(parts).decode("utf-8", "replace")

    def close(self) -> None:
        try:
            self._send_ctrl(0x8)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


class Browser:
    """One headless Chromium, one page, driven over CDP."""

    def __init__(self, width: int = 390, height: int = 844):
        exe = find_chrome()
        if not exe:
            raise RuntimeError("no chromium")
        self.profile = tempfile.mkdtemp(prefix="obchat-cdp-")
        argv = [exe, "--headless=new", "--remote-debugging-port=0",
                f"--user-data-dir={self.profile}", "--no-first-run",
                "--no-default-browser-check", "--disable-gpu",
                "--disable-extensions", "--disable-background-networking",
                "--disable-sync", "--mute-audio", "about:blank"]
        if sandbox_off():                      # _cdp_pipe.sandbox_off()
            argv[1:1] = SANDBOX_FLAGS
        self.proc = subprocess.Popen(nice_prefix() + argv, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL,
                                     start_new_session=True)
        port = None
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and port is None:
            try:
                with open(os.path.join(self.profile, "DevToolsActivePort")) as f:
                    port = int(f.read().split()[0])
            except (OSError, ValueError, IndexError):
                if self.proc.poll() is not None:
                    break
                time.sleep(0.1)
        if port is None:
            self.close()
            raise RuntimeError("chromium did not open a DevTools port")
        self.port = port
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list",
                                    timeout=10) as r:
            targets = json.loads(r.read())
        page = next((t for t in targets if t.get("type") == "page"), None)
        if page is None:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?about:blank",
                                         method="PUT")
            with urllib.request.urlopen(req, timeout=10) as r:
                page = json.loads(r.read())
        self.ws = WebSocket(page["webSocketDebuggerUrl"])
        self._id = 0
        self.events: list[dict] = []
        self.send("Page.enable")
        self.send("Runtime.enable")
        self.send("Network.enable")
        self.send("Emulation.setDeviceMetricsOverride",
                  {"width": width, "height": height, "deviceScaleFactor": 2,
                   "mobile": True})

    def send(self, method: str, params: dict | None = None,
             timeout: float = 30.0) -> dict:
        self._id += 1
        mid = self._id
        self.ws.send_text(json.dumps({"id": mid, "method": method,
                                      "params": params or {}}))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            # The socket's own 30 s timeout used to bound each read, so a
            # send(timeout=15) could block 30 s inside one recv (U077-4).
            self.ws.sock.settimeout(max(0.1, deadline - time.monotonic()))
            try:
                raw = self.ws.recv_text()
            except socket.timeout:
                break                          # the stream is still in step
            msg = json.loads(raw)
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result") or {}
            if "method" in msg:
                self.events.append(msg)
                del self.events[:-500]
        raise TimeoutError(method)

    def eval(self, expr: str, timeout: float = 30.0):
        r = self.send("Runtime.evaluate", {"expression": expr,
                                            "awaitPromise": True,
                                            "returnByValue": True},
                      timeout=timeout)
        if r.get("exceptionDetails"):
            raise RuntimeError(f"eval failed: {str(r['exceptionDetails'])[:400]}")
        return (r.get("result") or {}).get("value")

    def headers(self, headers: dict) -> None:
        self.send("Network.setExtraHTTPHeaders", {"headers": headers})

    def goto(self, url: str) -> None:
        self.send("Page.navigate", {"url": url})
        self.until("document.readyState === 'complete'", timeout=20)

    def until(self, expr: str, timeout: float = 15.0, poll: float = 0.1):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            try:
                # A DOM node serialises to {} (falsy in Python): report it as
                # true; anything else truthy comes back as itself.
                last = self.eval(
                    f"Promise.resolve((function(){{try{{return ({expr});}}"
                    f"catch(e){{return null;}}}})()).then(function(v){{"
                    f"return v ? ((typeof v === 'object' && v.nodeType) ? true : v)"
                    f" : null;}}, function(){{return null;}})", timeout=timeout)
            except (RuntimeError, TimeoutError):
                last = None
            if last:
                return last
            time.sleep(poll)
        raise AssertionError(f"timed out waiting for: {expr} (last={last!r})")

    def close(self) -> None:
        try:
            if hasattr(self, "ws"):
                self.ws.close()
        except Exception:
            pass
        if getattr(self, "proc", None) is not None and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, 9)   # its own session: the renderers too
            except OSError:
                self.proc.kill()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        shutil.rmtree(getattr(self, "profile", ""), ignore_errors=True)
