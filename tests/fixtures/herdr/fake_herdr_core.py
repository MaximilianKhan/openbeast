#!/usr/bin/env python3
"""A fake herdr-core 0.1.23 for beast-den's herdr backend tests.

It speaks the subset of herdr-core's protocol (schema/README.md and
released.openrpc.json at tag v0.1.23) that agents/den_herdr.py uses: plain
JSON-RPC lines, `hello {framed: true}`, framed mode, and the methods
server.status, server.stop, terminal.run, terminal.list, terminal.get,
terminal.kill, terminal.rm, terminal.read and terminal.attach (first paint,
then the program's raw bytes; DATA in, RESIZE, CREDIT, CLOSE). Real PTYs,
real child processes. It is NOT herdr: no ghostty screen model, no holder
handover, no notes, no machines. It exists so the Holder conformance suite
and the herdr-specific tests run on a host without the real binary.

CLI, like the real binary:
  fake_herdr_core.py --version
  fake_herdr_core.py server start
  fake_herdr_core.py serve            (the daemon itself; `server start` forks it)
Only these: `server stop` / `server status` are not faked (den_herdr stops
the core over RPC, server.stop), and `attach` refuses with rc 2.

It reads HC_SOCKET (required), HC_SESSION, XDG_STATE_HOME and
XDG_CONFIG_HOME exactly where the real core does, writes its state (a core
id, a call log, the environment and config it started with, saved screens
at stop) under $XDG_STATE_HOME/herdr-core/<session>/, and refuses a socket
directory that is not 0700.

Test knobs (environment of `server start`):
  FAKE_HERDR_VERSION        the version hello reports (default 0.1.23)
  FAKE_HERDR_EXTRA_METHODS  comma list added to hello.methods
  FAKE_HERDR_MACHINES       "1": terminal.list reports one machine
"""

import errno
import fcntl
import json
import os
import re
import secrets
import signal
import socket
import stat
import struct
import subprocess
import sys
import termios
import threading
import time

VERSION = os.environ.get("FAKE_HERDR_VERSION", "0.1.23")
METHODS = [
    "hello", "server.status", "server.stop", "server.restart", "terminal.run",
    "templates.list", "terminal.list", "terminal.get", "terminal.kill",
    "terminal.rm", "terminal.keep", "terminal.label", "terminal.read",
    "terminal.attach", "terminal.send", "terminal.wait", "terminal.keys",
    "terminal.interrupt", "terminal.put", "terminal.put_begin",
    "terminal.put_chunk", "terminal.put_finish", "terminal.put_abort",
    "machine.exec", "file.read", "file.write", "file.edit", "doc.get",
    "doc.set", "events.subscribe", "machine.add", "machine.list",
    "machine.connect", "machine.rename", "machine.rm", "rpc.discover",
]
DATA, CREDIT, CLOSE, RESIZE = 0, 1, 2, 3
HDR = struct.Struct("<IBI")
TAIL = 1 << 20
PROBE = b"\x1b]7501;?"
#: What herdr-core 0.1.23 answers, observed against the real binary.
PROBE_ANSWER = (b"\x1b]7501;?:states=idle,working,done,blocked,error"
                b":kinds=permission,question,auth\x1b\\")


def paths():
    sock = os.environ.get("HC_SOCKET")
    if not sock:
        sys.exit("fake herdr-core: HC_SOCKET is required in tests")
    session = os.environ.get("HC_SESSION") or "default"
    state_home = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    cfg_home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return (sock, os.path.join(state_home, "herdr-core", session),
            os.path.join(cfg_home, "herdr-core", "config.toml"))


def private_dir(path):
    os.makedirs(path, mode=0o700, exist_ok=True)
    st = os.stat(path)
    if stat.S_IMODE(st.st_mode) & 0o077:
        sys.exit(f"fake herdr-core: {path} is not private")


class RpcError(Exception):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


class Conn:
    def __init__(self, sock, server):
        self.sock = sock
        self.server = server
        self.framed = False
        self.wlock = threading.Lock()
        self.next_channel = 1
        self.alive = True

    def send_raw(self, data):
        try:
            with self.wlock:
                self.sock.sendall(data)
        except OSError:
            self.alive = False

    def frame(self, channel, kind, payload=b""):
        self.send_raw(HDR.pack(channel, kind, len(payload)) + payload)

    def reply(self, msg):
        data = json.dumps(msg).encode()
        if self.framed:
            self.frame(0, DATA, data)
        else:
            self.send_raw(data + b"\n")


class Term:
    def __init__(self, tid, name, labels, argv, cwd, cols, rows):
        self.address = tid
        self.name = name
        self.labels = labels
        self.argv = argv
        self.cwd = cwd
        self.cols, self.rows = cols, rows
        self.state = "live"
        self.exit_code = None
        self.reason = None
        self.pid = None
        self.master = None
        self.proc = None
        self.buf = bytearray()
        self.viewers = []                 # [conn, channel, observe]
        self.created_ms = int(time.time() * 1000)
        self.finished_ms = None

    def record(self):
        return {"address": self.address, "name": self.name, "labels": dict(self.labels),
                "argv": list(self.argv), "cwd": self.cwd, "state": self.state,
                "created_ms": self.created_ms, "screen": "exact", "cols": self.cols,
                "rows": self.rows, "pid": self.pid if self.state == "live" else None,
                "exit_code": self.exit_code, "reason": self.reason,
                "finished_ms": self.finished_ms, "keep": False, "rm": False,
                "notify": False, "parent": None, "records": {}, "reported": False}


ANSI = re.compile(rb"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-_]")


class Server:
    def __init__(self):
        self.sock_path, self.state, self.config = paths()
        private_dir(os.path.dirname(self.sock_path))
        private_dir(self.state)
        self.lock = threading.RLock()
        self.terms = {}
        self.n = 0
        self.started = time.time()
        idf = os.path.join(self.state, "core-id")
        try:
            with open(idf) as fh:
                self.core_id = fh.read().strip()
        except OSError:
            self.core_id = secrets.token_hex(8)
            with open(idf, "w") as fh:
                fh.write(self.core_id)
        self.instance = secrets.token_hex(4)
        self.calls = open(os.path.join(self.state, "calls.log"), "a", buffering=1)
        with open(os.path.join(self.state, "pid"), "w") as fh:
            fh.write(str(os.getpid()))
        with open(os.path.join(self.state, "started-env.json"), "w") as fh:
            json.dump(dict(os.environ), fh)
        try:
            with open(self.config) as fh:
                cfg = fh.read()
        except OSError:
            cfg = None
        with open(os.path.join(self.state, "started-config.toml"), "w") as fh:
            fh.write(cfg if cfg is not None else "<absent>")
        self.stopping = False

    # -- terminals -----------------------------------------------------------
    def find(self, ref):
        with self.lock:
            for t in sorted(self.terms.values(), key=lambda t: (t.state != "live", -t.created_ms)):
                if ref in (t.address, t.name):
                    return t
        raise RpcError("not_found", f"no terminal {ref}")

    def run(self, p):
        argv = p.get("argv") or []
        if not argv:
            raise RpcError("usage", "the fake needs argv")
        name = p.get("name")
        with self.lock:
            if name and any(t.name == name and t.state == "live" for t in self.terms.values()):
                raise RpcError("conflict", f"a live terminal is named {name}")
            self.n += 1
            tid = f"t{self.n}"
        cwd = p.get("cwd") or "/"
        if not os.path.isdir(cwd):
            raise RpcError("usage", f"no folder {cwd}")
        size = p.get("size") or {"cols": 200, "rows": 120}
        t = Term(tid, name, p.get("labels") or {}, argv, cwd, int(size["cols"]), int(size["rows"]))
        master, slave = os.openpty()
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", t.rows, t.cols, 0, 0))
        env = dict(os.environ)
        env.update(p.get("env") or {})
        env.update({"HC_TERMINAL_ID": tid, "HC_TERMINAL_SOCKET": self.sock_path,
                    "HC_SCOPE": "fake", "TERM": "xterm-256color"})
        try:
            proc = subprocess.Popen(argv, stdin=slave, stdout=slave, stderr=slave, cwd=cwd,
                                    env=env, start_new_session=True, close_fds=True)
        except OSError as exc:
            os.close(master)
            os.close(slave)
            raise RpcError("spawn", str(exc))
        os.close(slave)
        t.master, t.proc, t.pid = master, proc, proc.pid
        with self.lock:
            self.terms[tid] = t
        threading.Thread(target=self.pump, args=(t,), daemon=True).start()
        return t.record()

    def pump(self, t):
        while True:
            try:
                data = os.read(t.master, 65536)
            except OSError as exc:
                if exc.errno == errno.EINTR:
                    continue
                data = b""
            if not data:
                break
            if PROBE in data and t.state == "live":
                # herdr-core is a 7501 terminal: it answers the feature
                # probe itself, in every terminal (split probes not faked).
                try:
                    os.write(t.master, PROBE_ANSWER)
                except OSError:
                    pass
            with self.lock:
                t.buf += data
                if len(t.buf) > TAIL:
                    del t.buf[:len(t.buf) - TAIL]
                viewers = list(t.viewers)
            for conn, ch, _obs in viewers:
                conn.frame(ch, DATA, data)
        code = t.proc.wait()
        with self.lock:
            if t.state == "live":
                t.state = "finished"
                t.reason = t.reason or ("exited" if code >= 0 else "killed")
                t.exit_code = code if code >= 0 else None
                t.finished_ms = int(time.time() * 1000)
            viewers, t.viewers = list(t.viewers), []
        try:
            os.close(t.master)
        except OSError:
            pass
        for conn, ch, _obs in viewers:
            conn.frame(ch, CLOSE, json.dumps({"reason": t.reason, "exit_code": t.exit_code,
                                              "signal": None}).encode())

    def kill_term(self, t, reason="killed"):
        if t.state != "live":
            return
        t.reason = reason
        try:
            os.killpg(t.proc.pid, signal.SIGTERM)
        except OSError:
            pass
        end = time.time() + 2
        while time.time() < end and t.proc.poll() is None:
            time.sleep(0.02)
        if t.proc.poll() is None:
            try:
                os.killpg(t.proc.pid, signal.SIGKILL)
            except OSError:
                pass

    def text(self, t):
        raw = ANSI.sub(b"", bytes(t.buf))
        raw = raw.replace(b"\r\n", b"\n").replace(b"\r", b"")
        return raw.decode("utf-8", "replace")

    # -- dispatch --------------------------------------------------------------
    def call(self, conn, method, p):
        self.calls.write(method + "\n")
        if method == "hello":
            extra = [m for m in os.environ.get("FAKE_HERDR_EXTRA_METHODS", "").split(",") if m]
            return {"generation": 1, "version": VERSION, "framed": bool(p.get("framed")),
                    "core": {"id": self.core_id, "name": "fake"},
                    "methods": METHODS + extra, "features": []}
        if method == "server.status":
            with self.lock:
                live = sum(t.state == "live" for t in self.terms.values())
                fin = len(self.terms) - live
            return {"core": {"id": self.core_id, "name": "fake"}, "version": VERSION,
                    "pid": os.getpid(), "uptime_ms": int((time.time() - self.started) * 1000),
                    "holders": [{"pid": os.getpid(), "instance": self.instance,
                                 "current": True, "terminals": live}],
                    "holder": None, "live": live, "finished": fin}
        if method == "server.stop":
            threading.Thread(target=self.stop, daemon=True).start()
            return {"stopped": True}
        if method == "terminal.run":
            return self.run(p)
        if method == "terminal.list":
            want = p.get("labels") or {}
            with self.lock:
                ts = [t.record() for t in self.terms.values()
                      if (p.get("all") or t.state == "live")
                      and all(t.labels.get(k) == v for k, v in want.items())]
            machines = [{"name": "far", "state": "connected"}] \
                if os.environ.get("FAKE_HERDR_MACHINES") == "1" else []
            return {"terminals": ts, "hidden_finished": 0, "machines": machines}
        if method == "terminal.get":
            return self.find(p["terminal"]).record()
        if method == "terminal.kill":
            t = self.find(p["terminal"])
            self.kill_term(t)
            return t.record()
        if method == "terminal.rm":
            t = self.find(p["terminal"])
            if t.state == "live":
                raise RpcError("usage", f"{t.address} is still running")
            with self.lock:
                self.terms.pop(t.address, None)
            return {"removed": t.address}
        if method == "terminal.read":
            t = self.find(p["terminal"])
            return {"text": self.text(t), "complete": True, "how": "history", "why": None}
        if method == "terminal.attach":
            if not conn.framed:
                raise RpcError("usage", "attach needs framed mode")
            t = self.find(p["terminal"])
            if t.state != "live":
                raise RpcError("unavailable", f"{t.address} has finished")
            ch = conn.next_channel
            conn.next_channel += 1
            observe = bool(p.get("observe"))
            reply = {"channel": ch, "terminal": t.record(), "resize_notifications": False,
                     "automatic_input": False}
            return reply, (t, ch, observe)
        raise RpcError("method_not_found", f"the fake has no {method}")

    def stream(self, conn, channel, kind, payload):
        with self.lock:
            hit = None
            for t in self.terms.values():
                for v in t.viewers:
                    if v[0] is conn and v[1] == channel:
                        hit = (t, v)
        if hit is None:
            return
        t, v = hit
        if kind == DATA and not v[2] and t.state == "live":
            os.write(t.master, payload)
        elif kind == RESIZE and not v[2] and len(payload) >= 4 and t.state == "live":
            cols, rows = struct.unpack("<HH", payload[:4])
            fcntl.ioctl(t.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            with self.lock:
                t.cols, t.rows = cols, rows
        elif kind == CLOSE:
            with self.lock:
                if v in t.viewers:
                    t.viewers.remove(v)
            conn.frame(channel, CLOSE)

    def handle(self, sock):
        conn = Conn(sock, self)
        buf = bytearray()
        try:
            while conn.alive:
                data = sock.recv(65536)
                if not data:
                    break
                buf += data
                while True:
                    if not conn.framed:
                        nl = buf.find(b"\n")
                        if nl < 0:
                            break
                        line, buf = bytes(buf[:nl]), buf[nl + 1:]
                        self.dispatch(conn, line)
                    else:
                        if len(buf) < HDR.size:
                            break
                        ch, kind, ln = HDR.unpack_from(buf)
                        if len(buf) < HDR.size + ln:
                            break
                        payload = bytes(buf[HDR.size:HDR.size + ln])
                        del buf[:HDR.size + ln]
                        if ch == 0:
                            self.dispatch(conn, payload)
                        else:
                            self.stream(conn, ch, kind, payload)
        except OSError:
            pass
        finally:
            with self.lock:
                for t in self.terms.values():
                    t.viewers = [v for v in t.viewers if v[0] is not conn]
            try:
                sock.close()
            except OSError:
                pass

    def dispatch(self, conn, raw):
        try:
            msg = json.loads(raw.decode())
        except ValueError:
            return
        mid, method, p = msg.get("id"), msg.get("method"), msg.get("params") or {}
        extra = None
        try:
            res = self.call(conn, method, p)
            if isinstance(res, tuple):
                res, extra = res
            out = {"jsonrpc": "2.0", "id": mid, "result": res}
        except RpcError as exc:
            out = {"jsonrpc": "2.0", "id": mid, "error": {
                "code": -32000, "message": str(exc), "data": {"kind": exc.kind, "hint": ""}}}
        except Exception as exc:          # noqa: BLE001
            out = {"jsonrpc": "2.0", "id": mid, "error": {
                "code": -32603, "message": repr(exc), "data": {"kind": "internal"}}}
        if extra is not None:
            # Reply, first paint and joining the viewers under one lock: no
            # live byte can overtake the paint or fall between the two.
            t, ch, observe = extra
            with self.lock:
                conn.reply(out)
                conn.frame(ch, DATA, b"\x1b[H\x1b[2J" + bytes(t.buf[-65536:]))
                t.viewers.append([conn, ch, observe])
            return
        conn.reply(out)
        if method == "hello" and p.get("framed") and "result" in out:
            conn.framed = True

    def stop(self):
        time.sleep(0.05)
        self.stopping = True
        with self.lock:
            terms = list(self.terms.values())
        os.makedirs(os.path.join(self.state, "screens"), exist_ok=True)
        for t in terms:
            # What the real core does at handover: screens saved to state.
            with open(os.path.join(self.state, "screens", t.address), "wb") as fh:
                fh.write(bytes(t.buf))
            self.kill_term(t, "server_stop")
        try:
            os.unlink(self.sock_path)
        except OSError:
            pass
        os._exit(0)

    def serve(self):
        try:
            os.unlink(self.sock_path)
        except OSError:
            pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(self.sock_path)
        os.chmod(self.sock_path, 0o600)
        srv.listen(16)
        while not self.stopping:
            try:
                c, _ = srv.accept()
            except OSError:
                break
            threading.Thread(target=self.handle, args=(c,), daemon=True).start()


def can_connect(path):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(0.5)
    try:
        s.connect(path)
        return True
    except OSError:
        return False
    finally:
        s.close()


def main(argv):
    if argv[:1] in (["--version"], ["-V"]):
        print(f"herdr-core {VERSION}")
        return 0
    if argv[:1] == ["serve"]:
        Server().serve()
        return 0
    if argv[:1] == ["server"] and argv[1:2] == ["start"]:
        sock, _state, _cfg = paths()
        if can_connect(sock):
            return 0
        subprocess.Popen([sys.executable, os.path.abspath(__file__), "serve"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
        end = time.time() + 10
        while time.time() < end:
            if can_connect(sock):
                return 0
            time.sleep(0.02)
        print("fake herdr-core: did not come up", file=sys.stderr)
        return 1
    if argv[:1] == ["attach"]:
        print("fake herdr-core: attach is not faked", file=sys.stderr)
        return 2
    print(f"fake herdr-core: unsupported {argv}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
