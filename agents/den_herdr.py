#!/usr/bin/env python3
"""beast-den: the OPTIONAL herdr-core holder (`DEN_BACKEND=herdr`).

tmux stays the default and the reference backend. This module lets an
operator who already lives in herdr choose herdr-core to hold the den's
terminals instead. It implements agents/den.py's `Holder` interface and must
pass the same conformance suite (tests/test_den_holder_conformance.py, run
against a fake core when the real binary is absent).

Everything the den is stays in FRONT of herdr-core: the recipes, the
registry, the scopes, the writer lease, the audit, the eval refusals and the
404 rule all live in agents/den.py and agents/den_api.py exactly as with
tmux. herdr-core only holds PTYs. It is never reachable from the network and
never asked to do anything else.

herdr-core has no authorization of its own ("anyone who can connect to its
API can run commands", its docs/security.md), it hands agents cross-host
exec/send/file, it types a child's output into its parent's terminal, it
writes unencrypted screen snapshots to its state directory, and its next
release bundles a cloud/relay network. The mitigations, each enforced here
and checked by `doctor`:

* **Socket only, in a 0700 directory of ours.** The core runs on its own
  session (`HC_SESSION=den`) with `HC_SOCKET` inside `<den>/herdr/` (or a
  short 0700 fallback under /tmp). The pinned 0.1.23 has no TCP transport at
  all; HC_TRANSPORT is never passed.
* **A method allowlist, client side.** The den calls ten methods
  (ALLOWED_METHODS). machine.*, file.*, machine.exec, terminal.send/keys/put,
  templates, doc.* and every network method are refused before a byte is
  written. `hello` must advertise exactly the audited 0.1.23 API: a core
  that offers any method outside it (a network-era build) is refused.
* **No cross-host.** A den core with machines added is refused (spawn and
  start fail; doctor warns). The den never calls machine.add.
* **No auto-typing.** Every terminal starts with `no_parent` and
  `no_notify`, and the den's committed config sets `notes = false`
  (scripts/den/herdr-config.toml), so the core types nothing on its own.
* **Snapshots off disk.** `XDG_STATE_HOME` points at a 0700 directory on
  tmpfs (Linux: `$XDG_RUNTIME_DIR` or /dev/shm), so the screens herdr saves
  at handover never reach a disk; `restore_screen = false`, `history_mb = 2`.
  `stop_server` and `scripts/den/herdr.sh shred` overwrite and remove the
  state. macOS has no tmpfs: the state sits in `<den>/herdr/state` (0700)
  and doctor says so.
* **A pinned, audited binary, no updates.** Only a herdr-core whose sha256
  is in HERDR_PINS runs, found at DEN_HERDR_BIN or
  ~/.local/opt/herdr-core-<version>/herdr-core (installed from the ark by
  scripts/den/herdr.sh), never a PATH lookup (a user's own install updates
  itself). It is scanned for the network code's markers. The core's
  `HERDR_RELEASES_URL` points at a dead local port, so an accidental update
  fails at once and offline.

Design and threat notes: docs/HERDR_BACKEND.md.

Stdlib only.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import platform
import queue
import re
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from typing import Iterator

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import den  # noqa: E402
from den import DenError, PaneInfo, TID_RE  # noqa: E402

# ---------------------------------------------------------------------------
# The pin (docs/HERDR_BACKEND.md, Pinning). The ark catalog's herdr-core entry
# carries the same tarball hashes; tests/test_den_herdr.py checks they agree.
# ---------------------------------------------------------------------------

HERDR_VERSION = "0.1.23"
HERDR_PINS = {
    "0.1.23": {
        "commit": "d21484342a1431b018f41e753b328ad049983649",
        "generation": 1,
        "targets": {
            "linux-aarch64": {
                "tarball": "herdr-core-linux-aarch64.tar.gz",
                "sha256": "7ea2d4a3ed1d5b8b93331f72666aabf6e219dc73c1791a84ab4ff4a6ef93483d",
                "size": 3132165,
                "binary_sha256": "87417ce9148f3d6fe9e9da0db11e8f43281d5b4e7ec499cb23a940b16d203054",
            },
            "linux-x86_64": {
                "tarball": "herdr-core-linux-x86_64.tar.gz",
                "sha256": "c2779a183d8dae5183e08a3492b7fcb24e95d5da26386428365a884a9c02066d",
                "size": 3407044,
                "binary_sha256": "10efdba04b80f46be9c13a68fc28f9293084456f778f60c49f1ed0e4e6eedbee",
            },
            "darwin-arm64": {
                "tarball": "herdr-core-macos-aarch64.tar.gz",
                "sha256": "42627cb9328d181b80aaa82f64e4f404fd7df12f9f8c723269d7208d5ea76d09",
                "size": 5610084,
                "binary_sha256": "afd6f11c0ba7cc84ed69b5dd4eced3d997d72e8db2ed527b8bacc1fa5064f66d",
            },
        },
    },
}

#: The files the den installs from a release tarball. The macOS tarball also
#: carries a signed `Herdr Core.app`; the den runs the bare binary only.
INSTALL_MEMBERS = ("herdr-core", "LICENSE", "THIRD-PARTY-NOTICES")

#: Every method in 0.1.23's released.openrpc.json. A core whose `hello`
#: offers anything else is not the audited build and is refused.
RELEASED_METHODS = frozenset((
    "hello", "server.status", "server.stop", "server.restart", "terminal.run",
    "templates.list", "terminal.list", "terminal.get", "terminal.kill",
    "terminal.rm", "terminal.keep", "terminal.label", "terminal.read",
    "terminal.attach", "terminal.send", "terminal.wait", "terminal.keys",
    "terminal.interrupt", "terminal.put", "terminal.put_begin",
    "terminal.put_chunk", "terminal.put_finish", "terminal.put_abort",
    "machine.exec", "file.read", "file.write", "file.edit", "doc.get",
    "doc.set", "events.subscribe", "machine.add", "machine.list",
    "machine.connect", "machine.rename", "machine.rm", "rpc.discover",
))

#: The only methods the den ever sends. Input and resize go as frames on an
#: attach channel, never through terminal.send / terminal.keys.
ALLOWED_METHODS = frozenset((
    "hello", "server.status", "server.stop", "terminal.run", "terminal.list",
    "terminal.get", "terminal.kill", "terminal.rm", "terminal.read",
    "terminal.attach",
))

#: Method names whose presence means herdr's cloud/relay network is built in.
NETWORK_METHOD_RE = re.compile(r"^(network\.|login|invite|join|cloud|relay)")

#: Byte strings found in builds that carry the network code (iroh QUIC,
#: Herdr Cloud, its relays, the app's telemetry host) and absent from the
#: pinned 0.1.23 binaries (checked on all three at pin time).
NETWORK_MARKERS = (b"iroh::", b"iroh-relay", b"iroh_relay", b"cloud.herdr.dev",
                   b"relay-eu1.herdr.dev", b"relay-us1.herdr.dev",
                   b"telemetry.herdr.dev", b"herdr-invite/")

#: Where the core would fetch updates from: a closed local port, so `hc
#: update` and any machine install fail at once, offline, instead of
#: reaching releases.herdr.dev.
BLACKHOLE_RELEASES_URL = "http://127.0.0.1:9/"

HC_SESSION = "den"
LABEL = "openbeast.den"
HISTORY_LINES = 20000
CONFIG_TEMPLATE = os.path.join(den.REPO_DIR, "scripts", "den", "herdr-config.toml")
#: herdr-core puts holder sockets beside its own: "<sock>.holder.<8 hex>.sock".
_HOLDER_SUFFIX = len(".holder.") + 8 + len(".sock")
_SOCK_NAME = "h.sock"

# Frame kinds (schema/README.md, Framed mode).
DATA, CREDIT, CLOSE, RESIZE, FOCUS, FACTS, AUTOMATIC_INPUT, SIZE_CONTROL = range(8)
_HDR = struct.Struct("<IBI")
MAX_PAYLOAD = 16 << 20
_SEND_CHUNK = 1 << 20

_CALL_TIMEOUT_S = 15


class HerdrError(DenError):
    """A JSON-RPC error from herdr-core, with its stable `kind`."""

    def __init__(self, message: str, kind: str = "") -> None:
        super().__init__(message)
        self.kind = kind


# ---------------------------------------------------------------------------
# Pure pieces: platform, frames, hello and binary checks
# ---------------------------------------------------------------------------


def platform_key() -> str:
    """The ark platform name of this host (linux-x86_64, linux-aarch64,
    darwin-arm64), or '' for one herdr is not pinned on."""
    mach = platform.machine().lower()
    if sys.platform.startswith("linux"):
        if mach in ("x86_64", "amd64"):
            return "linux-x86_64"
        if mach in ("aarch64", "arm64"):
            return "linux-aarch64"
    if sys.platform == "darwin" and mach in ("arm64", "aarch64"):
        return "darwin-arm64"
    return ""


def pinned_binaries(plat: str | None = None) -> dict:
    """sha256 of every audited herdr-core binary for this platform -> version."""
    plat = plat if plat is not None else platform_key()
    out = {}
    for ver, pin in HERDR_PINS.items():
        tgt = pin["targets"].get(plat)
        if tgt:
            out[tgt["binary_sha256"]] = ver
    return out


def encode_frame(channel: int, kind: int, payload: bytes = b"") -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise DenError("herdr frame too large")
    return _HDR.pack(channel, kind, len(payload)) + payload


class FrameReader:
    """Incremental decoder of `[channel u32 LE][kind u8][len u32 LE][payload]`."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, data: bytes) -> list:
        self.buf += data
        out = []
        while len(self.buf) >= _HDR.size:
            channel, kind, length = _HDR.unpack_from(self.buf)
            if length > MAX_PAYLOAD:
                raise DenError("herdr frame exceeds 16 MiB")
            end = _HDR.size + length
            if len(self.buf) < end:
                break
            out.append((channel, kind, bytes(self.buf[_HDR.size:end])))
            del self.buf[:end]
        return out


def check_hello(hello: dict, version: str | None = None) -> None:
    """Refuse a core that is not the audited build: the wrong protocol
    generation or version, or any method outside 0.1.23's released API (a
    build with the network code advertises network.* / login / join)."""
    if not isinstance(hello, dict):
        raise DenError("herdr-core sent no hello")
    want = version or HERDR_VERSION
    pin = HERDR_PINS.get(want) or {}
    if hello.get("generation") != pin.get("generation", 1):
        raise DenError(f"herdr-core speaks protocol generation {hello.get('generation')!r}, "
                       f"not {pin.get('generation', 1)}")
    if str(hello.get("version")) != want:
        raise DenError(f"herdr-core {hello.get('version')!r} is running on the den socket; "
                       f"only the audited {want} is allowed")
    methods = hello.get("methods")
    if not isinstance(methods, list):
        raise DenError("herdr-core's hello lists no methods")
    net = sorted(m for m in methods if NETWORK_METHOD_RE.match(str(m)))
    if net:
        raise DenError("herdr-core offers its cloud/relay network (" + ", ".join(net[:4]) +
                       "): refused; the den runs only the pinned build without it")
    extra = sorted(set(map(str, methods)) - RELEASED_METHODS)
    if extra:
        raise DenError("herdr-core offers methods outside the audited 0.1.23 API (" +
                       ", ".join(extra[:4]) + "): refused")
    if not ALLOWED_METHODS <= set(methods):
        missing = sorted(ALLOWED_METHODS - set(methods))
        raise DenError("herdr-core lacks methods the den needs: " + ", ".join(missing))


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def scan_markers(path: str) -> list:
    """The NETWORK_MARKERS present in a file (a binary or a tarball member)."""
    found = set()
    tail = b""
    keep = max(len(m) for m in NETWORK_MARKERS)
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            hay = tail + chunk
            for m in NETWORK_MARKERS:
                if m in hay:
                    found.add(m.decode())
            tail = hay[-keep:]
    return sorted(found)


def verify_binary(path: str, pins: dict | None = None) -> str:
    """Prove `path` is an audited herdr-core; return its version.

    A regular file of this account (or root), not writable by group or
    others, whose sha256 is pinned, with none of the network markers. The
    binary is never run to find out."""
    pins = pinned_binaries() if pins is None else pins
    try:
        st = os.stat(path)
    except OSError as exc:
        raise DenError(f"herdr-core not found at {path}") from exc
    if not stat.S_ISREG(st.st_mode):
        raise DenError(f"{path} is not a regular file")
    if st.st_uid not in (os.geteuid(), 0):
        raise DenError(f"{path} is owned by uid {st.st_uid}, not this account or root")
    if stat.S_IMODE(st.st_mode) & 0o022:
        raise DenError(f"{path} is writable by group or others")
    if not os.access(path, os.X_OK):
        raise DenError(f"{path} is not executable")
    sha = sha256_file(path)
    ver = pins.get(sha)
    if not ver:
        raise DenError(f"{path} (sha256 {sha[:16]}…) is not an audited herdr-core; "
                       f"install the pinned {HERDR_VERSION} with scripts/den/herdr.sh install")
    marks = scan_markers(path)
    if marks:
        raise DenError(f"{path} carries herdr's network code ({', '.join(marks)}): refused")
    return ver


def peer_cred(sock: socket.socket) -> tuple | None:
    """(pid, uid) of the process at the other end of a connected unix
    socket, from the kernel (SO_PEERCRED on Linux, LOCAL_PEERPID and
    LOCAL_PEERCRED on macOS), or None where neither exists."""
    try:
        if sys.platform.startswith("linux"):
            raw = sock.getsockopt(socket.SOL_SOCKET, getattr(socket, "SO_PEERCRED", 17),
                                  struct.calcsize("3i"))
            pid, uid, _gid = struct.unpack("3i", raw)
            return pid, uid
        if sys.platform == "darwin":
            sol_local, local_peercred, local_peerpid = 0, 0x001, 0x002
            pid = struct.unpack("i", sock.getsockopt(sol_local, local_peerpid, 4))[0]
            raw = sock.getsockopt(sol_local, local_peercred, 76)    # struct xucred
            _ver, uid = struct.unpack_from("II", raw)
            return pid, uid
    except (OSError, struct.error):
        return None
    return None


def process_exe(pid: int) -> str | None:
    """A path that opens the executable `pid` runs: /proc/<pid>/exe on Linux
    (the mapped file itself, even if replaced on disk since), proc_pidpath
    on macOS. None if unknown."""
    if pid is None or int(pid) <= 0:
        return None
    if sys.platform.startswith("linux"):
        p = f"/proc/{int(pid)}/exe"
        return p if os.path.exists(p) else None
    if sys.platform == "darwin":
        import ctypes  # noqa: PLC0415
        import ctypes.util  # noqa: PLC0415
        try:
            lib = ctypes.CDLL(ctypes.util.find_library("proc") or "/usr/lib/libproc.dylib")
            buf = ctypes.create_string_buffer(4096)
            n = lib.proc_pidpath(ctypes.c_int(int(pid)), buf, ctypes.c_uint32(4096))
        except (OSError, AttributeError):
            return None
        return buf.value.decode("utf-8", "replace") if n > 0 else None
    return None


def check_running_core(sock: socket.socket, pins: dict) -> str:
    """Prove the process serving the den socket runs an audited binary: its
    peer pid's executable hashes to a pin, and it is this account's.
    Returns the pinned version; raises DenError otherwise. The hello's
    version string alone is what any program can claim."""
    cred = peer_cred(sock)
    if cred is None:
        raise DenError("cannot tell which process serves the den's herdr socket; refused")
    pid, uid = cred
    if uid != os.geteuid():
        raise DenError(f"the den's herdr socket is served by uid {uid}, not this account")
    exe = process_exe(pid)
    if not exe:
        raise DenError(f"cannot read the executable of herdr-core pid {pid}; refused")
    try:
        sha = sha256_file(exe)
    except OSError as exc:
        raise DenError(f"cannot read the executable of herdr-core pid {pid}: "
                       f"{exc.strerror or exc}") from exc
    ver = pins.get(sha)
    if not ver:
        raise DenError(f"the process serving the den's herdr socket (pid {pid}, sha256 "
                       f"{sha[:16]}…) is not an audited herdr-core; refused")
    return ver


def default_bin(version: str = HERDR_VERSION) -> str:
    return os.path.expanduser(f"~/.local/opt/herdr-core-{version}/herdr-core")


def find_herdr() -> str:
    """The herdr-core the den runs: DEN_HERDR_BIN (env OPENBEAST_DEN_HERDR_BIN
    or openbeast.conf), else the ark install. Never a PATH lookup: a user's
    own herdr install updates itself, the den's never does."""
    forced = den.conf_value("DEN_HERDR_BIN")
    path = os.path.expanduser(forced) if forced else default_bin()
    if not os.path.isfile(path):
        raise DenError(f"herdr-core {HERDR_VERSION} not installed at {path} (DEN_BACKEND=herdr): "
                       "install it from the ark with scripts/den/herdr.sh install --from <drive> "
                       "--run, or set DEN_BACKEND=tmux")
    return os.path.abspath(path)


def _is_tmpfs(path: str) -> bool:
    """Linux: `path` sits on a tmpfs or ramfs mount (never a disk)."""
    try:
        with open("/proc/self/mounts", "r", encoding="utf-8", errors="replace") as fh:
            mounts = [ln.split() for ln in fh]
    except OSError:
        return False
    real = os.path.realpath(path)
    best, fstype = "", ""
    for parts in mounts:
        if len(parts) < 3:
            continue
        mnt = parts[1].replace("\\040", " ")
        if (real == mnt or real.startswith(mnt.rstrip("/") + "/")) and len(mnt) >= len(best):
            best, fstype = mnt, parts[2]
    return fstype in ("tmpfs", "ramfs")


#: macOS folders the privacy system (TCC) guards per app. herdr-core runs
#: as its own launchd job, outside the terminal's grant: a den checkout in
#: one of these makes every den terminal hang opening den-exec.
_TCC_DIRS = ("Documents", "Desktop", "Downloads", "Library/Mobile Documents")


def tcc_protected(path: str, home: str | None = None) -> bool:
    if sys.platform != "darwin":
        return False
    home = os.path.realpath(home or os.path.expanduser("~"))
    real = os.path.realpath(path)
    return any(real == os.path.join(home, d) or real.startswith(os.path.join(home, d) + os.sep)
               for d in _TCC_DIRS)


def config_text() -> str:
    with open(CONFIG_TEMPLATE, "r", encoding="utf-8") as fh:
        return fh.read()


def _shred_dirfd(dfd: int, me: int) -> int:
    """Shred everything in the directory open at `dfd`, descriptor-relative:
    no path is ever re-resolved, so a name swapped for a symlink between
    the listing and the open is refused (O_NOFOLLOW), never followed."""
    n = 0
    try:
        names = os.listdir(dfd)
    except OSError:
        return 0
    for name in names:
        try:
            st = os.stat(name, dir_fd=dfd, follow_symlinks=False)
        except OSError:
            continue
        if stat.S_ISDIR(st.st_mode):
            if st.st_uid != me:
                continue                         # never descend into another's
            try:
                cfd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dfd)
            except OSError:
                continue
            try:
                cst = os.fstat(cfd)
                if stat.S_ISDIR(cst.st_mode) and cst.st_uid == me and \
                        (cst.st_dev, cst.st_ino) == (st.st_dev, st.st_ino):
                    n += _shred_dirfd(cfd, me)
            finally:
                os.close(cfd)
            with contextlib.suppress(OSError):
                os.rmdir(name, dir_fd=dfd)
        elif stat.S_ISREG(st.st_mode):
            with contextlib.suppress(OSError):
                fd = os.open(name, os.O_RDWR | os.O_NOFOLLOW | os.O_NOCTTY | os.O_NONBLOCK,
                             dir_fd=dfd)
                try:
                    fst = os.fstat(fd)
                    if stat.S_ISREG(fst.st_mode) and fst.st_uid == me:
                        left = fst.st_size
                        while left > 0:
                            # A short write overwrote only what it says it did
                            # (review U005-13): count down by the bytes written.
                            w = os.write(fd, b"\0" * min(left, 1 << 20))
                            if w <= 0:
                                break
                            left -= w
                        os.fsync(fd)
                        if left <= 0:
                            n += 1
                finally:
                    os.close(fd)
            with contextlib.suppress(OSError):
                os.unlink(name, dir_fd=dfd)
        else:
            # A symlink, socket or fifo: removing the name touches nothing
            # it points at.
            with contextlib.suppress(OSError):
                os.unlink(name, dir_fd=dfd)
    return n


def _shred_tree(root: str) -> int:
    """Overwrite every regular file under `root` with zeros, fsync, unlink,
    then remove the tree. Returns the number of files shredded. On tmpfs the
    overwrite is moot but harmless; on a disk it is the best a user-space
    tool can do (no promise on SSDs or copy-on-write filesystems).

    Only a tree that is ours: `root` must be a real directory (not a
    symlink) owned by this user with no group or other access (what
    den.secure_dir makes). A /dev/shm path another account planted is left
    alone, and the walk is descriptor-relative with O_NOFOLLOW throughout."""
    me = os.geteuid()
    try:
        st = os.lstat(root)
    except OSError:
        return 0
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != me or stat.S_IMODE(st.st_mode) & 0o077:
        return 0
    try:
        dfd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return 0
    try:
        fst = os.fstat(dfd)
        if (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino) or fst.st_uid != me:
            return 0
        n = _shred_dirfd(dfd, me)
    finally:
        os.close(dfd)
    with contextlib.suppress(OSError):
        os.rmdir(root)
    return n


# ---------------------------------------------------------------------------
# One framed connection to herdr-core
# ---------------------------------------------------------------------------


class HerdrConn:
    """JSON-RPC on channel 0 of a framed connection, streams on the rest.

    Only ALLOWED_METHODS ever leave this object. Stream frames (any channel
    but 0) go to `on_stream(channel, kind, payload)`; the end of the
    connection is `on_stream(None, None, self)`."""

    def __init__(self, path: str, on_stream, *, version: str = HERDR_VERSION,
                 timeout: float = 10.0) -> None:
        self.path = path
        self.on_stream = on_stream
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        try:
            self.sock.connect(path)
            self.hello = self._plain_hello()
            check_hello(self.hello, version)
        except BaseException:
            self.sock.close()
            raise
        self.sock.settimeout(None)
        self.dead = False
        self._wlock = threading.Lock()
        self._plock = threading.Lock()
        self._pending: dict = {}
        self._next_id = 1
        self._reader = threading.Thread(target=self._read, daemon=True,
                                        name="den-herdr-reader")
        self._reader.start()

    def _plain_hello(self) -> dict:
        req = {"jsonrpc": "2.0", "id": 0, "method": "hello",
               "params": {"framed": True, "generation": 1}}
        self.sock.sendall(json.dumps(req).encode() + b"\n")
        line = bytearray()
        while not line.endswith(b"\n"):          # byte by byte: frames follow
            b = self.sock.recv(1)
            if not b:
                raise DenError("herdr-core closed the connection during hello")
            line += b
            if len(line) > (1 << 20):
                raise DenError("herdr-core's hello is too long")
        msg = json.loads(line.decode("utf-8"))
        if "error" in msg:
            raise HerdrError(str(msg["error"].get("message")),
                             str((msg["error"].get("data") or {}).get("kind", "")))
        res = msg.get("result") or {}
        if not res.get("framed"):
            raise DenError("herdr-core did not switch to framed mode")
        return res

    def _read(self) -> None:
        fr = FrameReader()
        try:
            while True:
                data = self.sock.recv(1 << 16)
                if not data:
                    break
                for channel, kind, payload in fr.feed(data):
                    if channel == 0:
                        if kind != DATA:
                            continue
                        try:
                            msg = json.loads(payload.decode("utf-8"))
                        except ValueError:
                            continue
                        mid = msg.get("id") if isinstance(msg, dict) else None
                        if mid is None:
                            continue             # notifications: never subscribed
                        with self._plock:
                            slot = self._pending.get(mid)
                        if slot is not None:
                            slot[1] = msg
                            slot[0].set()
                    else:
                        self.on_stream(channel, kind, payload)
        except (OSError, DenError):
            pass
        finally:
            self.dead = True
            with self._plock:
                for slot in self._pending.values():
                    slot[0].set()
            with contextlib.suppress(Exception):
                self.on_stream(None, None, self)

    def frame(self, channel: int, kind: int, payload: bytes = b"") -> None:
        if self.dead:
            raise DenError("the herdr-core connection is closed")
        data = encode_frame(channel, kind, payload)
        try:
            with self._wlock:
                self.sock.sendall(data)
        except OSError as exc:
            self.dead = True
            raise DenError(f"herdr-core write failed: {exc}") from exc

    def call(self, method: str, params: dict | None = None,
             timeout: float = _CALL_TIMEOUT_S):
        if method not in ALLOWED_METHODS:
            raise DenError(f"herdr method {method!r} is not on the den's allowlist")
        with self._plock:
            mid = self._next_id
            self._next_id += 1
            slot = [threading.Event(), None]
            self._pending[mid] = slot
        try:
            req = {"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}}
            self.frame(0, DATA, json.dumps(req).encode())
            if not slot[0].wait(timeout):
                raise DenError(f"herdr {method} timed out")
            msg = slot[1]
            if msg is None:
                raise DenError(f"herdr-core went away during {method}")
            if "error" in msg:
                err = msg["error"] or {}
                raise HerdrError(f"herdr {method}: {err.get('message')}",
                                 str((err.get("data") or {}).get("kind", "")))
            return msg.get("result")
        finally:
            with self._plock:
                self._pending.pop(mid, None)

    def close(self) -> None:
        self.dead = True
        with contextlib.suppress(OSError):
            self.sock.shutdown(socket.SHUT_RDWR)
        with contextlib.suppress(OSError):
            self.sock.close()


# ---------------------------------------------------------------------------
# The holder
# ---------------------------------------------------------------------------


class HerdrHolder(den.Holder):
    """Terminals held by a pinned herdr-core on the den's own socket.

    One core per host, session `den`, started on demand with a scrubbed
    environment and the committed config. Each den terminal is a herdr
    terminal NAMED by its tid and labelled `openbeast.den=1`. `events`
    observes every live den terminal on one framed connection; input and
    resize ride a second connection, as a passive (`resumed`) leader attach
    per terminal, so they never claim a size the den did not ask for.

    Differences from tmux, by design of herdr-core (docs/HERDR_BACKEND.md):
    an observer stream starts with a rendered first paint, so every
    (re)attach is reported as a gap and consumers repaint; `snapshot` is
    herdr's plain-text read (no colours); `attach_argv` runs `herdr-core
    attach` (detach with ctrl+\\)."""

    name = "herdr"
    #: herdr-core answers a program's OSC 7501 feature probe itself (it is a
    #: 7501 terminal), in every terminal, watcher or not. The den then never
    #: adds a reply of its own (agents/den.py watch, the den_api pump).
    answers_probes = True

    def __init__(self, ddir: str | None = None, *, herdr: str | None = None,
                 pins: dict | None = None, den_exec: str | None = None,
                 state_dir: str | None = None, core_pins: dict | None = None) -> None:
        self.dir = ddir or den.den_dir()
        self.herdr = herdr or find_herdr()
        self.pins = pinned_binaries() if pins is None else pins
        #: sha256 -> version of what the RUNNING core's executable may hash
        #: to (check_running_core). The binary pins; tests running a fake
        #: core through an interpreter pass the interpreter's.
        self.core_pins = self.pins if core_pins is None else core_pins
        self.den_exec = den_exec or den.DEN_EXEC
        self._state_override = state_dir or den.conf_value("DEN_HERDR_STATE_DIR")
        self.version: str | None = None
        self._sock: str | None = None
        self._state: str | None = None
        self._lock = threading.RLock()
        self._conn: HerdrConn | None = None
        self._wconn: HerdrConn | None = None
        self._q: queue.Queue = queue.Queue()
        self._obs: dict[int, str] = {}           # observer channel -> tid
        self._obs_by_tid: dict[str, int] = {}
        self._seq: dict[str, int] = {}
        self._writers: dict[str, list] = {}      # tid -> [channel, cols, rows]
        self._wchan: dict[int, str] = {}

    # -- paths and environment ---------------------------------------------
    @property
    def base(self) -> str:
        return den.secure_dir(os.path.join(self.dir, "herdr"))

    @property
    def sock(self) -> str:
        if self._sock is None:
            base = self.base
            sock = os.path.join(base, _SOCK_NAME)
            if len(os.fsencode(sock)) + _HOLDER_SUFFIX > den.MAX_SOCKET_PATH:
                tag = hashlib.sha256(os.fsencode(os.path.realpath(self.dir))).hexdigest()[:12]
                alt = os.path.join("/tmp", f"openbeast-den-{os.geteuid()}", tag + "h")
                den.secure_dir(os.path.dirname(alt))
                den.secure_dir(alt)
                sock = os.path.join(alt, _SOCK_NAME)
                with contextlib.suppress(OSError):
                    den._atomic_write(os.path.join(base, "socket-path"), (sock + "\n").encode())
            self._sock = sock
        return self._sock

    def state_candidates(self) -> list:
        """Where the core's state may go, best first: tmpfs on Linux."""
        tag = hashlib.sha256(os.fsencode(os.path.realpath(self.dir))).hexdigest()[:12]
        out = []
        if self._state_override:
            return [os.path.abspath(os.path.expanduser(self._state_override))]
        if sys.platform.startswith("linux"):
            for root in ((os.environ.get("XDG_RUNTIME_DIR") or "").strip(), "/dev/shm"):
                if root and os.path.isabs(root) and os.path.isdir(root) and _is_tmpfs(root):
                    out.append(os.path.join(root, f"openbeast-den-herdr-{tag}"))
        out.append(os.path.join(self.dir, "herdr", "state"))     # computed, never created here
        return out

    @property
    def state_home(self) -> str:
        if self._state is None:
            self._state = den.secure_dir(self.state_candidates()[0])
        return self._state

    def state_on_tmpfs(self) -> bool:
        return sys.platform.startswith("linux") and _is_tmpfs(self.state_home)

    @property
    def config_home(self) -> str:
        return den.secure_dir(os.path.join(self.base, "config"))

    @property
    def config_path(self) -> str:
        return os.path.join(self.config_home, "herdr-core", "config.toml")

    def core_env(self) -> dict:
        """The environment the core starts with: the den's scrubbed server
        environment plus herdr's own paths. Nothing secret, no HC_TRANSPORT,
        updates pointed at a dead port, telemetry off."""
        env = den.server_env()
        for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"):
            v = os.environ.get(k)
            if v:                    # systemd --user needs them on Linux
                env[k] = v
        env.update({
            "HC_SOCKET": self.sock,
            "HC_SESSION": HC_SESSION,
            "XDG_STATE_HOME": self.state_home,
            "XDG_CONFIG_HOME": self.config_home,
            "XDG_DATA_HOME": den.secure_dir(os.path.join(self.base, "data")),
            "HERDR_RELEASES_URL": BLACKHOLE_RELEASES_URL,
            "HERDR_TELEMETRY": "0",
            "DO_NOT_TRACK": "1",
        })
        return env

    def write_config(self) -> str:
        """The committed config, written 0600 when it differs."""
        want = config_text().encode()
        path = self.config_path
        den.secure_dir(os.path.dirname(path))
        try:
            with open(path, "rb") as fh:
                if fh.read() == want:
                    return path
        except OSError:
            pass
        den._atomic_write(path, want)
        return path

    def verify(self) -> str:
        if self.version is None:
            self.version = verify_binary(self.herdr, self.pins)
        return self.version

    @staticmethod
    def _target(tid: str) -> str:
        if not TID_RE.match(tid or ""):
            raise DenError(f"invalid terminal id: {tid!r}")
        return tid

    # -- connections -------------------------------------------------------
    def _on_stream(self, channel, kind, payload, conn=None) -> None:
        """Queue one stream frame, tagged with the connection it came on:
        channel numbers are per connection, so a frame still queued from a
        connection that is gone must never be read as the new one's."""
        self._q.put((conn, channel, kind, payload))

    def _on_wstream(self, channel, kind, payload) -> None:
        if channel is None:
            return
        if kind == DATA and payload:
            # The writer never reads its stream: credit it back at once so
            # the core never queues output for it.
            with contextlib.suppress(DenError):
                if self._wconn is not None:
                    self._wconn.frame(channel, CREDIT, struct.pack("<I", len(payload)))
        elif kind == CLOSE:
            with self._lock:
                tid = self._wchan.pop(channel, None)
                if tid is not None and (self._writers.get(tid) or [None])[0] == channel:
                    self._writers.pop(tid, None)

    def _socket_ready(self) -> bool:
        sock = self.sock
        try:
            st = os.lstat(sock)
        except OSError:
            return False
        if not stat.S_ISSOCK(st.st_mode):
            raise DenError(f"{sock} is not a socket")
        dst = os.lstat(os.path.dirname(sock))
        if dst.st_uid != os.geteuid() or stat.S_IMODE(dst.st_mode) & 0o077:
            raise DenError(f"{os.path.dirname(sock)} is not a 0700 directory of this account")
        return True

    def _connect(self) -> HerdrConn | None:
        """The main connection, or None when no core listens. A core that
        fails the hello check raises: that is never a silent 'not running'."""
        with self._lock:
            if self._conn is not None and not self._conn.dead:
                return self._conn
            self._drop_conn()
            if not self._socket_ready():
                return None
            box: list = []

            def on_stream(channel, kind, payload):
                self._on_stream(channel, kind, payload, box[0] if box else None)

            try:
                conn = HerdrConn(self.sock, on_stream,
                                 version=self.version or self._pin_version())
            except (OSError, socket.timeout):
                return None
            box.append(conn)
            try:
                self._check_core(conn)
            except BaseException:
                conn.close()
                raise
            self._conn = conn
            return self._conn

    def _check_core(self, conn: "HerdrConn") -> None:
        """check_running_core on every fresh connection (connections are
        long-lived; a pid cache would trust a reused pid)."""
        check_running_core(conn.sock, self.core_pins)

    def _pin_version(self) -> str:
        with contextlib.suppress(DenError):
            return self.verify()
        return HERDR_VERSION

    def _wconnect(self) -> HerdrConn:
        with self._lock:
            if self._wconn is not None and not self._wconn.dead:
                return self._wconn
            self._writers.clear()
            self._wchan.clear()
            if self._wconn is not None:
                self._wconn.close()
            if not self._socket_ready():
                raise DenError("herdr-core is not running")
            wc = HerdrConn(self.sock, self._on_wstream,
                           version=self.version or self._pin_version())
            try:
                self._check_core(wc)
            except BaseException:
                wc.close()
                raise
            self._wconn = wc
            return self._wconn

    def _drop_conn(self) -> None:
        conn, self._conn = self._conn, None
        self._obs.clear()
        self._obs_by_tid.clear()
        if conn is not None:
            conn.close()

    def _call(self, method: str, params: dict | None = None, timeout=_CALL_TIMEOUT_S):
        c = self._connect()
        if c is None:
            raise DenError("herdr-core is not running")
        return c.call(method, params, timeout=timeout)

    # -- lifecycle ---------------------------------------------------------
    def epoch(self) -> str | None:
        """Digits derived from the core's permanent id, which lives in the
        state directory: it survives a core restart (the holder keeps the
        terminals) and changes when the state is wiped, which a reboot does
        on tmpfs and stop_server does by shredding."""
        c = self._connect()
        if c is None:
            return None
        try:
            st = c.call("server.status")
        except HerdrError:
            raise
        except DenError:
            if c.dead:                   # the core went away mid-call
                return None
            raise
        core_id = str(((st or {}).get("core") or {}).get("id") or "")
        if not core_id:
            return None
        n = int(hashlib.sha256(core_id.encode()).hexdigest()[:12], 16) % 10 ** 12
        return str(n).zfill(12)

    def _list(self, all_: bool = True) -> dict:
        return self._call("terminal.list", {"all": all_, "labels": {LABEL: "1"}}) or {}

    def _refuse_machines(self, listing: dict | None = None) -> None:
        listing = listing if listing is not None else self._list(all_=False)
        if listing.get("machines"):
            raise DenError("the den's herdr-core has machines added (cross-host exec, send and "
                           "file): refused. Remove them, or shred its state: "
                           "scripts/den/herdr.sh shred --run")

    def start(self) -> str:
        ep = self.epoch()
        if ep:
            self._refuse_machines()
            return ep
        # beast-den M4, as for tmux: DEN_BOOT_GATE holds a NEW core until the
        # box is ready (DenError says why), and DEN_SERVER_UNIT starts it in
        # the den's own systemd --user scope, outside beast-chat's unit.
        m4 = den._m4()
        prefix = m4.server_start_prefix() if m4 is not None else []
        self.verify()
        self.write_config()
        argv = [self.herdr, "server", "start"]
        try:
            cp = None
            if prefix:
                with contextlib.suppress(OSError):
                    cp = subprocess.run(list(prefix) + argv, env=self.core_env(), cwd="/",
                                        capture_output=True, timeout=30,
                                        stdin=subprocess.DEVNULL)
            if cp is None or cp.returncode != 0:
                if prefix:
                    print("[beast-den] could not start herdr-core in its own unit; "
                          "started it in this process's unit instead", file=sys.stderr)
                cp = subprocess.run(argv, env=self.core_env(),
                                    cwd="/", capture_output=True, timeout=30,
                                    stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DenError(f"could not start herdr-core: {exc}") from exc
        end = time.monotonic() + 10
        while time.monotonic() < end:
            ep = self.epoch()
            if ep:
                self._refuse_machines()
                return ep
            time.sleep(0.05)
        err = (cp.stderr or b"").decode("utf-8", "replace").strip()
        raise DenError(f"could not start herdr-core: {err or cp.returncode}")

    def status(self) -> dict | None:
        c = self._connect()
        if c is None:
            return None
        st = c.call("server.status") or {}
        listing = self._list(all_=True)
        return {"version": st.get("version"), "pid": st.get("pid"),
                "uptime_ms": st.get("uptime_ms"),
                "terminals": len(listing.get("terminals") or []),
                "machines": len(listing.get("machines") or []),
                "methods": len(c.hello.get("methods") or [])}

    def stop_server(self) -> None:
        """End the core and every terminal, then shred its state. Drain only
        (tests, `herdr.sh shred`, the M4 drain)."""
        self.close()
        with contextlib.suppress(DenError, OSError):
            c = self._connect()
            if c is not None:
                with contextlib.suppress(DenError):
                    c.call("server.stop", timeout=30)
        self.close()
        end = time.monotonic() + 10
        while time.monotonic() < end:
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.settimeout(0.5)
                s.connect(self.sock)
                s.close()
            except OSError:
                break
            time.sleep(0.05)
        self.shred_state()

    def shred_state(self) -> int:
        """Overwrite and remove the core's state (screens, history, records).
        Refused while a core answers on the den socket."""
        with contextlib.suppress(OSError):
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(0.5)
            try:
                s.connect(self.sock)
                raise DenError("herdr-core is running; stop it before shredding its state")
            finally:
                s.close()
        n = 0
        for cand in self.state_candidates():
            n += _shred_tree(cand)
        self._state = None
        return n

    def terminals(self) -> dict:
        if self.epoch() is None:
            return {}
        out = {}
        for t in self._list(all_=True).get("terminals") or []:
            name = str(t.get("name") or "")
            if "/" in str(t.get("address", "")) or not TID_RE.match(name):
                continue
            live = t.get("state") == "live"
            code = t.get("exit_code")
            pid = t.get("pid")
            out[name] = PaneInfo(not live, None if live or not isinstance(code, int) else code,
                                 int(t.get("cols") or 0), int(t.get("rows") or 0),
                                 pid if isinstance(pid, int) and pid > 0 else None)
        return out

    def _get(self, tid: str) -> dict | None:
        try:
            t = self._call("terminal.get", {"terminal": tid})
        except HerdrError as exc:
            if exc.kind == "not_found" or "no terminal" in str(exc):
                return None
            raise
        if not isinstance(t, dict) or (t.get("labels") or {}).get(LABEL) != "1":
            return None                          # never touch a terminal not ours
        return t

    def kill(self, tid: str) -> bool:
        self._target(tid)
        t = self._get(tid)
        if t is None:
            return False
        if t.get("state") == "live":
            with contextlib.suppress(HerdrError):
                self._call("terminal.kill", {"terminal": tid})
            end = time.monotonic() + 5
            while time.monotonic() < end:
                t = self._get(tid)
                if t is None or t.get("state") != "live":
                    break
                time.sleep(0.05)
        with contextlib.suppress(HerdrError):
            self._call("terminal.rm", {"terminal": tid})
        with self._lock:
            w = self._writers.pop(tid, None)
            if w:
                self._wchan.pop(w[0], None)
            ch = self._obs_by_tid.pop(tid, None)
            if ch is not None:
                self._obs.pop(ch, None)
            # The terminal is gone for good: its byte counter goes too, or a
            # long-lived beast-chat keeps one per terminal ever seen (review
            # U005-14). Never on a CLOSE frame: a live terminal is observed
            # again and its seq must continue.
            self._seq.pop(tid, None)
        return True

    # -- data path ---------------------------------------------------------
    def spawn(self, tid, argv, cwd, env=None, size=den.DEFAULT_SIZE):
        self._target(tid)
        if not argv or not all(isinstance(a, str) and a for a in argv):
            raise DenError("empty argv")
        cols, rows = (max(10, min(1000, int(size[0]))), max(5, min(500, int(size[1]))))
        extra = {}
        for k, v in (env or {}).items():
            if not re.match(r"[A-Z_][A-Z0-9_]*\Z", k) or \
                    k.startswith(("TMUX", "OPENBEAST_", "HC_", "HERDR_")):
                raise DenError(f"refused env name: {k!r}")
            extra[k] = str(v)
        self.start()
        self._refuse_machines()
        params = {"argv": [self.den_exec, tid, "--"] + list(argv), "cwd": cwd,
                  "env": extra, "name": tid, "labels": {LABEL: "1"},
                  "no_parent": True, "no_notify": True, "keep": False, "rm": False,
                  "size": {"cols": cols, "rows": rows}}
        try:
            self._call("terminal.run", params, timeout=30)
        except DenError:
            # A run that timed out may still have started (spawn_pending):
            # end it, or it would run outside the registry.
            with contextlib.suppress(DenError):
                self.kill(tid)
            raise

    def snapshot(self, tid, *, joined=False):
        self._target(tid)
        r = self._call("terminal.read", {"terminal": tid, "lines": HISTORY_LINES}) or {}
        data = str(r.get("text") or "").encode("utf-8")
        if not joined:
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        return data

    def _writer(self, tid: str) -> tuple:
        """(connection, [channel, cols, rows]) for `tid`'s input, read
        together under the lock: a channel is only meaningful on the
        connection it was opened on, and a reconnect in another thread
        (which clears every writer) must never send this terminal's bytes on
        a channel the new connection gave to another terminal."""
        with self._lock:
            w = self._writers.get(tid)
            wc = self._wconn
            if w is not None and wc is not None and not wc.dead:
                return wc, w
            t = self._get(tid)
            if t is None:
                raise DenError(f"no den terminal {tid}")
            if t.get("state") != "live":
                raise DenError(f"den terminal {tid} has ended")
            wc = self._wconnect()
            cols, rows = int(t.get("cols") or 80), int(t.get("rows") or 24)
            # `resumed`: join passively, so attaching claims no size; the
            # first input then claims control AT the current size.
            r = wc.call("terminal.attach", {"terminal": tid, "cols": cols, "rows": rows,
                                            "observe": False, "resumed": True})
            w = [int(r["channel"]), cols, rows]
            self._writers[tid] = w
            self._wchan[w[0]] = tid
            return wc, w

    def send(self, tid, data):
        self._target(tid)
        if not isinstance(data, (bytes, bytearray)):
            raise DenError("send takes bytes")
        if not data:
            return
        wc, w = self._writer(tid)
        data = bytes(data)
        for i in range(0, len(data), _SEND_CHUNK):
            wc.frame(w[0], DATA, data[i:i + _SEND_CHUNK])

    def resize(self, tid, cols, rows):
        self._target(tid)
        cols, rows = int(cols), int(rows)
        if not (10 <= cols <= 1000 and 5 <= rows <= 500):
            raise DenError("size out of range")
        wc, w = self._writer(tid)
        wc.frame(w[0], RESIZE, struct.pack("<HH", cols, rows))
        w[1], w[2] = cols, rows
        end = time.monotonic() + 3
        while time.monotonic() < end:
            t = self._get(tid)
            if t is not None and (t.get("cols"), t.get("rows")) == (cols, rows):
                return
            time.sleep(0.02)
        raise DenError("herdr-core did not apply the size")

    # -- events ------------------------------------------------------------
    def _sync_observers(self) -> list:
        """Attach an observer to every live den terminal not yet observed;
        return the tids newly attached (each starts with a gap)."""
        new = []
        c = self._connect()
        if c is None:
            raise DenError("herdr-core is not running")
        listing = c.call("terminal.list", {"all": False, "labels": {LABEL: "1"}}) or {}
        live = {}
        for t in listing.get("terminals") or []:
            name = str(t.get("name") or "")
            if t.get("state") == "live" and TID_RE.match(name) and \
                    "/" not in str(t.get("address", "")):
                live[name] = t
        with self._lock:
            for tid in list(self._obs_by_tid):
                if tid not in live:
                    ch = self._obs_by_tid.pop(tid)
                    self._obs.pop(ch, None)
                    with contextlib.suppress(DenError):
                        c.frame(ch, CLOSE)
        for tid, t in live.items():
            if tid in self._obs_by_tid:
                continue
            try:
                r = c.call("terminal.attach", {
                    "terminal": tid, "cols": int(t.get("cols") or 80),
                    "rows": int(t.get("rows") or 24), "observe": True, "history": 0})
            except HerdrError:
                continue                     # it ended between list and attach
            ch = int(r["channel"])
            with self._lock:
                self._obs[ch] = tid
                self._obs_by_tid[tid] = ch
            new.append(tid)
        return new

    def events(self, timeout=None):
        """Yield (tid, seq, data) until `timeout` seconds pass with nothing
        new (None: forever) or the core goes away. With no core running it
        waits `timeout` and yields nothing: watching never starts a core."""
        c = self._connect()
        if c is None:
            if timeout:
                time.sleep(timeout)
            return
        idle_until = None if timeout is None else time.monotonic() + timeout
        next_sync = 0.0
        while True:
            if self._conn is not c:
                # The core restarted (or close() ran): this generator's
                # channels and credits belong to a connection that is gone.
                # The caller calls events() again on the new one.
                return
            now = time.monotonic()
            if now >= next_sync:
                next_sync = now + 0.5
                try:
                    new = self._sync_observers()
                except DenError:
                    return
                if self._conn is not c:
                    return
                for tid in new:
                    yield (tid, self._seq.get(tid, 0), None)
            if idle_until is not None and now >= idle_until:
                return
            wait = 0.5 if idle_until is None else max(0.01, min(0.5, idle_until - now))
            try:
                src, channel, kind, payload = self._q.get(timeout=wait)
            except queue.Empty:
                continue
            if channel is None:
                if payload is c:
                    with self._lock:
                        if self._conn is c:
                            self._drop_conn()
                    return
                continue                     # an older connection's end
            if self._conn is not c:
                return
            if src is not c:
                continue                     # queued by a connection that is gone
            tid = self._obs.get(channel)
            if tid is None:
                continue
            if kind == DATA and payload:
                with contextlib.suppress(DenError):
                    c.frame(channel, CREDIT, struct.pack("<I", len(payload)))
                seq = self._seq.get(tid, 0)
                self._seq[tid] = seq + len(payload)
                if idle_until is not None:
                    idle_until = time.monotonic() + timeout
                yield (tid, seq, payload)
            elif kind == CLOSE:
                with self._lock:
                    if self._obs.pop(channel, None) is not None:
                        self._obs_by_tid.pop(tid, None)

    def close(self) -> None:
        """Release both connections. Never ends a terminal: herdr-core
        discards a closed viewer's queue and keeps the program."""
        with self._lock:
            self._drop_conn()
            wc, self._wconn = self._wconn, None
            self._writers.clear()
            self._wchan.clear()
        if wc is not None:
            wc.close()
        with contextlib.suppress(queue.Empty):
            while True:
                self._q.get_nowait()

    # -- the local attach (scripts/den.sh attach) ---------------------------
    def attach_argv(self, tid: str, *, read_only: bool) -> list:
        self._target(tid)
        self.verify()
        argv = [self.herdr, "attach", tid]
        if read_only:
            argv.append("--observe")             # never types, never resizes
        return argv

    def attach_env(self, base: dict) -> dict:
        env = {k: v for k, v in base.items()
               if not k.startswith(("TMUX", "HC_", "HERDR_", "XDG_STATE_HOME", "XDG_CONFIG_HOME"))}
        core = self.core_env()
        for k in ("HC_SOCKET", "HC_SESSION", "XDG_STATE_HOME", "XDG_CONFIG_HOME",
                  "XDG_DATA_HOME", "HERDR_RELEASES_URL"):
            env[k] = core[k]
        return env


# ---------------------------------------------------------------------------
# Doctor: the den's own core and the operator's own herdr, side by side
# ---------------------------------------------------------------------------

#: Shell start-up files an operator's login reads. HC_SOCKET / HC_SESSION
#: there would point every herdr client the operator runs (the desktop app,
#: the phone over ssh, `hc`) at the den's core, around the den's authz.
_RC_FILES = (".profile", ".bashrc", ".bash_profile", ".bash_login", ".zshrc",
             ".zshenv", ".zprofile", ".zlogin", ".ssh/environment",
             ".config/fish/config.fish")


def _read(path: str, limit: int = 1 << 20) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return ""


def _toml_value(text: str, key: str, section: str = "") -> str | None:
    """A top-level (or [section]) `key = value` from a small TOML file, as
    text without quotes. Enough for the flags doctor reads."""
    cur = ""
    found = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.match(r"^\[([^\]]+)\]$", line)
        if m:
            cur = m.group(1).strip()
            continue
        m = re.match(r"^([A-Za-z0-9_\-.]+)\s*=\s*(.+)$", line)
        if m and m.group(1) == key and cur == section:
            found = m.group(2).strip().strip("\"'")
    return found


def user_config_rows(home: str, ddir: str, env: dict | None = None) -> list:
    """(level, message, fix) rows about the operator's OWN herdr installs
    (desktop app, TUI, a self-updating herdr-core) and anything that would
    point them at the den's core. Checked whatever DEN_BACKEND says."""
    env = os.environ if env is None else env
    rows = []
    den_real = os.path.realpath(ddir)
    tag = hashlib.sha256(os.fsencode(den_real)).hexdigest()[:12]

    def points_at_den(val: str) -> bool:
        v = val.strip().strip("\"'")
        # An rc line most often says "$HOME/..." or "${HOME}/...": expand it
        # (and ~) against the home being checked, not the cwd (review U005-12).
        for var in ("${HOME}", "$HOME"):
            if v == var or v.startswith(var + "/"):
                v = home + v[len(var):]
        if v == "~" or v.startswith("~/"):
            v = home + v[1:]
        v = os.path.realpath(os.path.expanduser(v))
        return v.startswith(den_real + os.sep) or f"openbeast-den-{os.geteuid()}" in v \
            or f"openbeast-den-herdr-{tag}" in v

    for k in ("HC_SOCKET",):
        if env.get(k) and points_at_den(env[k]):
            rows.append(("warn", f"{k} in this environment points at the den's herdr-core — "
                         "every herdr client started from here reaches the den's terminals "
                         "around its scopes, lease and audit",
                         f"unset {k} (docs/HERDR_BACKEND.md, Using the herdr apps)"))
    if env.get("HC_SESSION") == HC_SESSION:
        rows.append(("warn", "HC_SESSION=den in this environment selects the den's herdr session",
                     "unset HC_SESSION (docs/HERDR_BACKEND.md, Using the herdr apps)"))
    if env.get("HC_TRANSPORT"):
        rows.append(("warn", "HC_TRANSPORT is set — a newer herdr-core would listen on loopback "
                     "TCP instead of a unix socket", "unset HC_TRANSPORT"))
    for rel in _RC_FILES:
        text = _read(os.path.join(home, rel))
        if not text:
            continue
        for line in text.splitlines():
            s = line.split("#", 1)[0]
            m = re.search(r"\bHC_SOCKET\s*[= ]\s*(\S+)", s)
            if m and points_at_den(m.group(1)):
                rows.append(("warn", f"~/{rel} sets HC_SOCKET to the den's herdr-core — the "
                             "herdr apps over ssh would reach the den's terminals around its "
                             "authz", f"remove it from ~/{rel}"))
            if re.search(r"\bHC_SESSION\s*[= ]\s*[\"']?den\b", s):
                rows.append(("warn", f"~/{rel} sets HC_SESSION=den — herdr clients would select "
                             "the den's session", f"remove it from ~/{rel}"))
            if re.search(r"\bHC_TRANSPORT\s*[= ]", s):
                rows.append(("warn", f"~/{rel} sets HC_TRANSPORT — a newer herdr-core would "
                             "listen on loopback TCP", f"remove it from ~/{rel}"))
    cfg_home = os.path.join(home, ".config")
    core_cfg = _read(os.path.join(cfg_home, "herdr-core", "config.toml"))
    if core_cfg:
        sock = _toml_value(core_cfg, "socket")
        if sock and points_at_den(sock):
            rows.append(("warn", "your own herdr-core config sets `socket` to the den's core",
                         "remove `socket` from ~/.config/herdr-core/config.toml"))
        if _toml_value(core_cfg, "cloud_url"):
            rows.append(("warn", "your own herdr-core config sets cloud_url (Herdr Cloud) — "
                         "never join a network on a den host", "remove cloud_url"))
    app = _read(os.path.join(cfg_home, "herdr-app", "settings.json"))
    if app:
        try:
            doc = json.loads(app)
        except ValueError:
            doc = {}
        if isinstance(doc, dict):
            if doc.get("telemetry", True) is not False and env.get("HERDR_TELEMETRY") != "0" \
                    and not env.get("DO_NOT_TRACK"):
                rows.append(("warn", "the Herdr desktop app sends daily telemetry "
                             "(telemetry.herdr.dev) — it is on unless turned off",
                             'set "telemetry": false in ~/.config/herdr-app/settings.json'))
            if str(doc.get("updates", "on")).lower() != "off" and \
                    env.get("HERDR_APP_NO_UPDATE") != "1":
                rows.append(("info", "the Herdr desktop app checks releases.herdr.dev hourly "
                             "and updates itself", 'set "updates": "off" for an offline-first host'))
    tui = _read(os.path.join(cfg_home, "herdr", "config.toml"))
    if tui:
        for key in ("version_check", "manifest_check"):
            if (_toml_value(tui, key, "update") or "true").lower() != "false":
                rows.append(("warn", f"the Herdr TUI's [update] {key} is on — it calls herdr.dev"
                             + (" and applies remote screen-detection rules"
                                if key == "manifest_check" else ""),
                             f"set {key} = false under [update] in ~/.config/herdr/config.toml"))
    own = os.path.join(home, ".local", "bin", "herdr-core")
    if os.path.isfile(own):
        with contextlib.suppress(OSError):
            marks = scan_markers(own)
            if marks:
                rows.append(("warn", "your own ~/.local/bin/herdr-core carries herdr's "
                             "cloud/relay network code — never `hc login` or `hc join` on a "
                             "den host", "keep it, but never enroll it; the den runs its own pin"))
    return rows


def _core_rows(h: "HerdrHolder", ddir: str) -> list:
    """Rows about the den's own herdr-core. Report only: paths are computed,
    never created or chmod'ed, and a core is asked, never started."""
    rows = []
    base = os.path.join(ddir, "herdr")
    state = h.state_candidates()[0]
    if sys.platform.startswith("linux"):
        if _is_tmpfs(os.path.dirname(state)):
            rows.append(("pass", f"herdr-core's state (saved screens) goes to tmpfs ({state}), "
                         "never to disk", ""))
        else:
            rows.append(("warn", f"herdr-core's state would be on disk ({state}) — screens it "
                         "saves at handover can hold secrets",
                         "make $XDG_RUNTIME_DIR or /dev/shm available, or set "
                         "DEN_HERDR_STATE_DIR to a tmpfs path"))
    else:
        rows.append(("info", f"herdr-core's state is on disk ({state}, 0700): macOS has no "
                     "tmpfs; it is shredded when the den's core stops", ""))
    if tcc_protected(os.path.dirname(h.den_exec)):
        rows.append(("warn", "this checkout is under a macOS privacy-protected folder "
                     "(Documents, Desktop, Downloads, iCloud): herdr-core runs as its own "
                     "launchd job and cannot open scripts/den/den-exec there, so every den "
                     "terminal hangs at start",
                     "run the den from a checkout outside those folders, or use DEN_BACKEND=tmux"))
    if not os.path.isdir(base):
        rows.append(("info", "the den's herdr-core has not run on this host yet (the first "
                     "terminal starts it)", ""))
        return rows
    sock = os.path.join(base, _SOCK_NAME)
    rec = _read(os.path.join(base, "socket-path")).strip()
    if rec:
        sock = rec
    sdir = os.path.dirname(sock)
    try:
        st = os.lstat(sdir)
        ok = (stat.S_ISDIR(st.st_mode) and st.st_uid == os.geteuid()
              and stat.S_IMODE(st.st_mode) == 0o700)
    except OSError:
        ok = False
    if ok:
        rows.append(("pass", "herdr-core's socket directory is 0700 and ours (unix socket "
                     "only, no TCP)", ""))
    else:
        rows.append(("warn", f"{sdir} is not a 0700 directory of this account — the socket is "
                     "the den core's whole authority", f"remove {sdir}; the den recreates it"))
        return rows
    cfg = os.path.join(base, "config", "herdr-core", "config.toml")
    text = _read(cfg)
    if text and text != config_text():
        rows.append(("warn", "the den's herdr-core config differs from the committed "
                     "scripts/den/herdr-config.toml (notes, restore_screen, history)",
                     "the den rewrites it at the next core start"))
    h._sock = sock
    st = h.status()
    if st is None:
        rows.append(("info", "the den's herdr-core is not running (the first terminal "
                     "starts it)", ""))
    else:
        rows.append(("pass", f"the den's herdr-core {st['version']} answers: "
                     f"{st['terminals']} den terminal(s)", ""))
        if st["machines"]:
            rows.append(("warn", "the den's herdr-core has machines added (cross-host "
                         "exec/send/file) — the den refuses to use it",
                         "scripts/den/herdr.sh shred --run"))
    return rows


def doctor_rows(ddir: str | None = None, *, home: str | None = None,
                env: dict | None = None, holder_factory=None) -> list:
    """Every herdr row doctor prints: the backend switch, the den's own core
    (when DEN_BACKEND=herdr) and the operator's own herdr configs."""
    ddir = ddir or den.den_dir()
    home = home or os.path.expanduser("~")
    rows = []
    try:
        backend = den.backend()
    except DenError as exc:
        rows.append(("warn", str(exc), "set DEN_BACKEND=tmux or herdr"))
        backend = "tmux"
    if backend == "herdr":
        try:
            h = (holder_factory or HerdrHolder)(ddir)
        except DenError as exc:
            rows.append(("warn", str(exc), "scripts/den/herdr.sh install --from <ark drive> --run"))
            h = None
        if h is not None:
            try:
                ver = h.verify()
                rows.append(("pass", f"herdr-core {ver} at {h.herdr} matches its pin "
                             "(sha256, no network code)", ""))
            except DenError as exc:
                rows.append(("warn", str(exc), "scripts/den/herdr.sh install --from <ark drive> --run"))
            try:
                rows += _core_rows(h, ddir)
            except DenError as exc:
                rows.append(("warn", f"the den's herdr-core: {exc}", ""))
            finally:
                h.close()
    rows += user_config_rows(home, ddir, env)
    return rows


# ---------------------------------------------------------------------------
# Install from the ark (scripts/den/herdr.sh install)
# ---------------------------------------------------------------------------


def find_tarball(src: str, version: str, plat: str, name: str) -> str:
    """A tarball path from `--from`: the file itself, or an ark drive (or a
    directory) holding files/herdr-core/<version>/<platform>/<name>."""
    src = os.path.abspath(os.path.expanduser(src))
    if os.path.isfile(src):
        return src
    for cand in (os.path.join(src, "files", "herdr-core", version, plat, name),
                 os.path.join(src, "herdr-core", version, plat, name),
                 os.path.join(src, name)):
        if os.path.isfile(cand):
            return cand
    raise DenError(f"no {name} under {src} (expected files/herdr-core/{version}/{plat}/{name}); "
                   "put it on the drive with ./scripts/ark.sh fetch herdr-core")


def install(src: str | None, *, run: bool = False, prefix: str | None = None,
            version: str = HERDR_VERSION, plat: str | None = None,
            pins: dict | None = None, out=print) -> str:
    """Verify the release tarball against the pin and unpack the bare binary
    (plus its licence files) into ~/.local/opt/herdr-core-<version>/.
    Dry-run unless `run`. Offline: it reads a file, never the network, and
    never runs the binary."""
    plat = plat or platform_key()
    pins = pins or HERDR_PINS
    if version not in pins:
        raise DenError(f"herdr-core {version} is not pinned (audited: {', '.join(pins)})")
    tgt = pins[version]["targets"].get(plat)
    if not tgt:
        raise DenError(f"herdr-core {version} is not pinned for {plat or 'this platform'}")
    dest = os.path.abspath(os.path.expanduser(prefix or os.path.dirname(default_bin(version))))
    if not src:
        out(f"plan: install herdr-core {version} ({plat}) into {dest}")
        out(f"no source given: pass --from <ark drive|{tgt['tarball']}> "
            "(fetch onto a drive with ./scripts/ark.sh fetch herdr-core)")
        raise DenError("no --from source")
    tarball = find_tarball(src, version, plat, tgt["tarball"])
    sha = sha256_file(tarball)
    if sha != tgt["sha256"]:
        raise DenError(f"{tarball}: sha256 {sha} is not the pinned {tgt['sha256']}; refused")
    out(f"verified {tarball} (sha256 {sha[:16]}…, pinned)")
    out(f"plan: unpack {', '.join(INSTALL_MEMBERS)} into {dest} (0755), "
        f"binary sha256 must be {tgt['binary_sha256'][:16]}…")
    if not run:
        out("dry run: nothing written (add --run)")
        return dest
    parent = os.path.dirname(dest)
    os.makedirs(parent, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".herdr-core-", dir=parent)
    try:
        with tarfile.open(tarball, "r:gz") as tf:
            for want in INSTALL_MEMBERS:
                try:
                    m = tf.getmember(want)
                except KeyError:
                    if want == "herdr-core":
                        raise DenError("the tarball has no herdr-core binary") from None
                    continue
                if not m.isreg():
                    raise DenError(f"tarball member {want} is not a regular file; refused")
                fh = tf.extractfile(m)
                path = os.path.join(tmp, want)
                with open(path, "wb") as outf:
                    shutil.copyfileobj(fh, outf)
                os.chmod(path, 0o755 if want == "herdr-core" else 0o644)
        bsha = sha256_file(os.path.join(tmp, "herdr-core"))
        if bsha != tgt["binary_sha256"]:
            raise DenError(f"the unpacked binary's sha256 {bsha} is not the pinned "
                           f"{tgt['binary_sha256']}; refused")
        marks = scan_markers(os.path.join(tmp, "herdr-core"))
        if marks:
            raise DenError(f"the binary carries herdr's network code ({', '.join(marks)}); refused")
        os.chmod(tmp, 0o755)
        if os.path.exists(dest):
            old = f"{dest}.old-{int(time.time())}"
            os.replace(dest, old)
            shutil.rmtree(old, ignore_errors=True)
        os.replace(tmp, dest)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    out(f"installed {os.path.join(dest, 'herdr-core')}")
    return dest


# ---------------------------------------------------------------------------
# CLI (scripts/den/herdr.sh)
# ---------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="herdr.sh", description=(
        "beast-den's optional herdr-core backend: install from the ark, check, "
        "status, shred. Dry-run unless --run."))
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("install", help="verify the pinned tarball and unpack it")
    i.add_argument("--from", dest="src", metavar="DRIVE|TARBALL")
    i.add_argument("--prefix", metavar="DIR")
    i.add_argument("--run", action="store_true")
    c = sub.add_parser("check", help="the binary, the den's core and your own herdr configs")
    c.add_argument("--json", action="store_true")
    s = sub.add_parser("status", help="is the den's herdr-core running")
    s.add_argument("--json", action="store_true")
    sub.add_parser("doctor", help="rows for scripts/doctor.sh (level<TAB>message<TAB>fix)")
    sh = sub.add_parser("shred", help="overwrite and remove the den core's state")
    sh.add_argument("--run", action="store_true")
    sc = sub.add_parser("scan", help="sha256, pin and network-code markers of a binary")
    sc.add_argument("path")
    sub.add_parser("pin", help="print the pinned version and hashes")
    return p


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    if os.geteuid() == 0:
        print("herdr.sh: refusing to run as root; the den runs as the operator.", file=sys.stderr)
        return 2
    if os.environ.get("OPENBEAST_DEN_TERMINAL"):
        print("herdr.sh: refusing to run inside a den terminal.", file=sys.stderr)
        return 2
    try:
        if args.cmd == "pin":
            print(json.dumps({"version": HERDR_VERSION, **HERDR_PINS[HERDR_VERSION]}, indent=1))
            return 0
        if args.cmd == "install":
            install(args.src, run=args.run, prefix=args.prefix)
            return 0
        if args.cmd == "scan":
            sha = sha256_file(args.path)
            marks = scan_markers(args.path)
            bins = {t["binary_sha256"]: (v, p) for v, pin in HERDR_PINS.items()
                    for p, t in pin["targets"].items()}
            tars = {t["sha256"]: (v, p) for v, pin in HERDR_PINS.items()
                    for p, t in pin["targets"].items()}
            ver = bins.get(sha)
            print(f"sha256   {sha}")
            print("pinned   " + ("binary %s %s" % ver if ver else
                                 "tarball %s %s" % tars[sha] if sha in tars else "no"))
            print(f"network  {', '.join(marks) if marks else 'none of the markers'}")
            return 0 if (ver or sha in tars) and not marks else 1
        if args.cmd in ("check", "doctor"):
            rows = doctor_rows()
            if args.cmd == "doctor":
                for lvl, msg, fix in rows:
                    print(f"{lvl}\t{msg}\t{fix}".replace("\n", " "))
                return 0
            if args.json:
                print(json.dumps([{"level": a, "message": b, "fix": c} for a, b, c in rows], indent=1))
            else:
                for lvl, msg, fix in rows:
                    print(f"{lvl.upper():5} {msg}" + (f"\n      fix: {fix}" if fix else ""))
                if not rows:
                    print("nothing to report")
            return 1 if any(r[0] == "warn" for r in rows) else 0
        if args.cmd == "status":
            h = HerdrHolder()
            try:
                st = h.status()
            finally:
                h.close()
            if args.json:
                print(json.dumps({"running": st is not None, **(st or {})}))
            elif st is None:
                print("the den's herdr-core is not running")
            else:
                print(f"herdr-core {st['version']} pid {st['pid']}: {st['terminals']} den "
                      f"terminal(s), {st['machines']} machine(s)")
            return 0
        if args.cmd == "shred":
            h = HerdrHolder(herdr=os.path.expanduser(den.conf_value("DEN_HERDR_BIN")
                                                     or default_bin()))
            if not args.run:
                for cand in h.state_candidates():
                    print(f"plan: shred {cand}" + ("" if os.path.isdir(cand) else " (absent)"))
                print("dry run: nothing removed (add --run); the den's core must be stopped "
                      "first, which ends every den terminal")
                return 0
            n = h.shred_state()
            print(f"shredded {n} file(s)")
            return 0
    except DenError as exc:
        print(f"herdr.sh: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
