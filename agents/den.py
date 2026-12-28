#!/usr/bin/env python3
"""beast-den core: persistent terminals, the registry, recipes and status.

A den terminal is a program (a shell, OpenCode, a log watcher, an allowlisted
CLI agent) that keeps running when every viewer goes away, and that any
viewer can attach to again later. tmux holds the terminals; this module owns
everything around tmux: where its server lives, which programs it may run,
the registry of terminals, and the status each program reports.

Design: docs/BEAST_DEN.md. The whole feature is OFF unless `BEAST_DEN=true`
(env or openbeast.conf). This module is the core both front ends drive: the
local CLI (scripts/den.sh) and beast-chat's `/api/den/*` routes
(agents/den_api.py, M2, behind beast-chat's existing auth). It adds no
network listener of its own. The optional herdr-core holder is
agents/den_herdr.py, Spark enablement (memory budget, shedder, drain) is
agents/den_spark.py (M4), and OpenCode's service is agents/den_opencode.py
(M5).

Layout (all under the run dir, `$OPENBEAST_RUN_DIR` or `<repo>/.run`):

    den/                0700, checked to be ours and not a symlink
      tmux.sock         the den's own tmux server (never the user's default)
      terms.json        the registry, 0600, rewritten atomically under flock
      .terms.lock       flock target for every registry read-modify-write
      .watch.lock       flock held by the one watcher that answers probes
    den-recipes.json    optional, 0600: the `cli` recipe allowlist

One tmux server per host, on its own socket, started on demand with a
scrubbed environment and the committed scripts/den/tmux.conf. Each terminal
is its own tmux session named by its terminal id (tid). A `hub` session links
every terminal's window, so ONE read-only control-mode client on the hub sees
the raw output of every terminal (`%output`), before tmux's own parser runs.
That is how OSC 7501 status is readable although tmux never forwards it.

Terminal ids are `d-<epoch>-<8 hex>`, where `epoch` is the tmux server's
start time. A registry entry whose epoch is not the running server's (a
reboot, a server crash) can never be live again: reconcile marks it `lost`,
and nothing is ever respawned.

Recipes are resolved HERE, on the host. A client names a recipe and an
argument; it never sends argv. Eval entry points are refused in every recipe
(scripts/job.sh stays the measured path for evals).

The holder seam (docs/BEAST_DEN.md §6, How the terminals are held):
`Holder` is the interface a backend implements: five data-path methods
(spawn, snapshot, send, resize, events) plus the lifecycle calls the den
needs (start, epoch, terminals, kill, close). tmux is the default backend;
an optional herdr-core one (DEN_BACKEND=herdr, agents/den_herdr.py) is the
other. tests/test_den_holder_conformance.py is the suite both must pass.

Stdlib only. Runs on Linux and macOS with tmux >= 3.2.
"""

from __future__ import annotations

import abc
import argparse
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import pwd
import queue
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from typing import Iterator

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import den_status  # noqa: E402
import obconf  # noqa: E402  openbeast.conf read as lib/conf.sh reads it

REPO_DIR = os.environ.get("OPENBEAST_REPO_DIR") or os.path.dirname(_HERE)
TMUX_CONF = os.path.join(REPO_DIR, "scripts", "den", "tmux.conf")
DEN_EXEC = os.path.join(REPO_DIR, "scripts", "den", "den-exec")

#: tmux client flags (`-f`) and `attach -r` need 3.2.
TMUX_MIN_VERSION = (3, 2)

TID_RE = re.compile(r"d-[0-9]{6,12}-[0-9a-f]{8}\Z")
HUB = "hub"
RECIPES = ("shell", "opencode", "watch-job", "watch-session", "cli")
#: OpenCode's own service and a TUI attached to it (milestone M5,
#: agents/den_opencode.py). Offered only with DEN_OPENCODE=true.
OPENCODE_RECIPES = ("opencode-service", "opencode-attach")
TERM_STATES = ("live", "exited", "lost")

#: Scripts that start an eval run. A den terminal never runs one: evals are
#: measured through scripts/job.sh with /dev/null stdin.
EVAL_ENTRY_POINTS = ("evals/profile.py", "evals/campaign.py",
                     "evals/run_eval.py", "evals/benchmark_all.py")

DEFAULT_SIZE = (120, 36)
DEFAULT_MAX_TERMINALS = 8
#: Non-live registry entries kept for `ls` after they end.
KEEP_ENDED = 100
#: Longest unix socket path we hand to tmux (sun_path is 104 bytes on macOS).
MAX_SOCKET_PATH = 100
#: Probe replies allowed per terminal: burst, then one per this many seconds.
PROBE_BURST, PROBE_EVERY_S = 4, 0.5

_TMUX_TIMEOUT_S = 15


class DenError(Exception):
    """A refusal or failure with a message fit to show the operator."""


# ---------------------------------------------------------------------------
# Configuration (env first, then openbeast.conf; never sources conf.sh)
# ---------------------------------------------------------------------------


def _conf_path() -> str:
    return (os.environ.get("OPENBEAST_CONF") or "").strip() or os.path.join(
        REPO_DIR, "openbeast.conf")


def conf_value(key: str) -> str | None:
    """KEY from the environment (OPENBEAST_KEY first, then KEY), else
    openbeast.conf's last `KEY=` line, else None. The same precedence
    lib/conf.sh gives: an OPENBEAST_* override wins over the file, so den.sh
    and beast-chat read the same limits.

    The file is read by the shared port of _ob_conf_value (agents/obconf.py:
    a quoted value may carry a trailing `# comment`), and the result is then
    cut at the first whitespace + `#` (obconf.strip_comment), which is what
    conf.sh's DEN_* export loop does to these keys before den.py sees them
    in the env (`${v%%[[:space:]]#*}`): every den key is one word, a number
    or a path, so `DEN_MAX_TERMINALS=4  # small box` is 4 whether it came
    from the env or the file. Not for a key whose value may hold " #" (a
    secret): none is read through here."""
    for name in ("OPENBEAST_" + key, key):
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    val = obconf.conf_value(key, _conf_path())
    if val is None:
        return None
    return obconf.strip_comment(val).strip() or None


def enabled() -> bool:
    """BEAST_DEN is true. Off by default. _ob_bool's rule (obconf.as_bool):
    a non-boolean is false, with a warning."""
    return obconf.as_bool(conf_value("BEAST_DEN"), False, "BEAST_DEN")


def mode() -> str:
    """`O` (operator, the default) or `S` (isolated: DEN_MODE=S, after
    scripts/den/setup-isolated.sh; agents/den_isolated.py). Anything else
    reads as O."""
    return "S" if (conf_value("DEN_MODE") or "O").strip().upper() in ("S", "ISOLATED") else "O"


def default_holder(ddir: str | None = None) -> "Holder":
    """The holder this host's mode and backend ask for (make_holder)."""
    return make_holder(ddir)


#: Recipes that run an agent; an eval arm's lock refuses them.
AGENT_RECIPES = ("opencode", "cli") + OPENCODE_RECIPES


def eval_lock_reason() -> str | None:
    """Why the den holds back now: an eval arm holds eval-arm.lock
    (agents/eval_lock.py, D8). Stale locks (their eval is gone) are not."""
    import eval_lock  # noqa: PLC0415
    return eval_lock.live_reason(run_dir())


def _int_conf(key: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(obconf.first_word(conf_value(key)) or default)))
    except ValueError:
        return default


def run_dir() -> str:
    return (os.environ.get("OPENBEAST_RUN_DIR") or "").strip() or os.path.join(
        REPO_DIR, ".run")


def den_dir() -> str:
    return (os.environ.get("OPENBEAST_DEN_DIR") or "").strip() or os.path.join(
        run_dir(), "den")


# ---------------------------------------------------------------------------
# Shared by the den's front ends: the audit file and memguard's floor
# ---------------------------------------------------------------------------

#: <run>/den-audit.jsonl is rotated to .1 at this size (beast-chat's cap).
AUDIT_MAX_BYTES = 50 * 1024 * 1024
#: Used when recipe-engines.json cannot be read.
MEMGUARD_FLOOR_DEFAULT_GIB = 2.5
RECIPE_ENGINES = os.path.join(REPO_DIR, "scripts", "backends", "data",
                              "recipe-engines.json")


def audit_path(rdir: str | None = None) -> str:
    return os.path.join(rdir or run_dir(), "den-audit.jsonl")


def write_audit(row: dict, *, path: str | None = None,
                max_bytes: int = AUDIT_MAX_BYTES) -> None:
    """Append one JSON row to den-audit.jsonl (0600), rotating it to `.1`
    at `max_bytes`. The ONE writer: den_api's routes and den_spark's
    shedder and drain rows go through it, so every row has the same
    rotation and mode. `ts` is added when the row has none. Never raises:
    an audit that cannot be written never breaks a request or a shed."""
    path = path or audit_path()
    row = dict(row)
    row.setdefault("ts", datetime.datetime.now().isoformat(timespec="seconds"))
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with contextlib.suppress(OSError):
            if os.path.getsize(path) >= max_bytes:
                os.replace(path, path + ".1")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            with contextlib.suppress(OSError):
                os.fchmod(fd, 0o600)
            os.write(fd, (json.dumps(row) + "\n").encode())
        finally:
            os.close(fd)
    except Exception:                   # noqa: BLE001
        pass


def memguard_floor_gib(path: str | None = None) -> float:
    """memguard's floor from recipe-engines.json (hardware.spark), else 2.5.

    One reader for den_api's spawn gate and den_spark's thresholds. A value
    outside 0.5..64 GiB is treated as unreadable: a typo there must never
    move every den threshold to nonsense."""
    try:
        with open(path or RECIPE_ENGINES, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        v = float(doc["hardware"]["spark"]["memguard_floor_gib"])
        if 0.5 <= v <= 64:
            return v
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return MEMGUARD_FLOOR_DEFAULT_GIB


def secure_dir(path: str) -> str:
    """Create `path` 0700 (parents as needed) and prove it is ours.

    Refuses a symlink, a non-directory, or a directory another user owns: the
    tmux socket inside it is the den's whole authority on this host."""
    os.makedirs(path, mode=0o700, exist_ok=True)
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise DenError(f"{path} is not a plain directory")
    if st.st_uid != os.geteuid():
        raise DenError(f"{path} is owned by uid {st.st_uid}, not this account")
    if stat.S_IMODE(st.st_mode) != 0o700:
        os.chmod(path, 0o700)
    return path


def socket_path(ddir: str) -> str:
    """The tmux socket for den dir `ddir`.

    `<ddir>/tmux.sock`, unless that path is too long for a unix socket
    (macOS: 104 bytes). Then a 0700 directory of our own under /tmp, named
    by a hash of `ddir`, holds it, and `<ddir>/socket-path` records where."""
    sock = os.path.join(ddir, "tmux.sock")
    if len(os.fsencode(sock)) <= MAX_SOCKET_PATH:
        return sock
    tag = hashlib.sha256(os.fsencode(os.path.realpath(ddir))).hexdigest()[:12]
    alt = os.path.join("/tmp", f"openbeast-den-{os.geteuid()}", tag)
    secure_dir(os.path.dirname(alt))
    secure_dir(alt)
    return os.path.join(alt, "tmux.sock")


def _clean_path(path: str) -> str:
    """PATH without the den's own script directory (docs/BEAST_DEN.md §6)."""
    den_scripts = os.path.dirname(DEN_EXEC)
    keep = []
    for p in (path or "").split(os.pathsep):
        if not p or p.rstrip("/") == den_scripts or p.rstrip("/").endswith("/scripts/den"):
            continue
        keep.append(p)
    return os.pathsep.join(keep) or "/usr/bin:/bin"


#: The only variables the tmux server is started with. Its global
#: environment is what every terminal inherits, so nothing secret goes in.
_SERVER_ENV_KEEP = ("HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL",
                    "LC_CTYPE", "TMPDIR", "TZ")


def server_env() -> dict:
    env = {k: os.environ[k] for k in _SERVER_ENV_KEEP if os.environ.get(k)}
    env["PATH"] = _clean_path(os.environ.get("PATH", ""))
    m4 = _m4()
    if m4 is not None:
        env.update(m4.server_env_extra())    # the user bus, with DEN_SCOPES / DEN_SERVER_UNIT
    return env


def _m4():
    """agents/den_spark.py (beast-den M4: gates, scopes, the server's own
    unit), or None. Every hook it gives is a no-op with its key unset."""
    try:
        import den_spark
    except Exception:                       # noqa: BLE001  M4 is optional
        return None
    return den_spark


def find_tmux() -> str:
    """An absolute tmux >= 3.2, or DenError. `OPENBEAST_DEN_TMUX` wins."""
    cands = []
    forced = (os.environ.get("OPENBEAST_DEN_TMUX") or "").strip()
    if forced:
        cands.append(forced)
    else:
        w = shutil.which("tmux")
        if w:
            cands.append(w)
        cands += ["/opt/homebrew/bin/tmux", "/usr/local/bin/tmux",
                  os.path.expanduser("~/.local/bin/tmux")]
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            ver = tmux_version(c)
            if ver and ver >= TMUX_MIN_VERSION:
                return os.path.abspath(c)
    raise DenError("tmux >= %d.%d not found (set OPENBEAST_DEN_TMUX, or build it "
                   "from the ark)" % TMUX_MIN_VERSION)


def tmux_version(binary: str) -> tuple[int, int] | None:
    try:
        out = subprocess.run([binary, "-V"], capture_output=True, text=True,
                             timeout=5, stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+)\.(\d+)", out or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# The holder interface (docs/BEAST_DEN.md §6)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PaneInfo:
    """What a holder knows about one terminal's program."""
    dead: bool
    exit_status: int | None
    cols: int
    rows: int
    pid: int | None


class Holder(abc.ABC):
    """A backend that holds terminals. Any implementation must pass
    tests/test_den_holder_conformance.py.

    Contract, beyond the signatures:
      * a terminal outlives the process that spawned it and every viewer;
      * `spawn` runs argv with the given cwd and env, never through a shell
        the den did not choose; the child sees OPENBEAST_DEN_TERMINAL=<tid>
        and none of the holder's own variables (for tmux: no TMUX);
      * `events` yields (tid, seq, data) with the raw bytes the program
        wrote, unparsed. `seq` is the terminal's byte offset of `data`'s
        first byte. `data is None` marks a gap: bytes were lost, so a
        consumer repaints from `snapshot` and resets its parsers;
      * `send` writes exactly the bytes given into the terminal's input;
      * `epoch` changes whenever the held terminals could have been lost
        (a new server), and is None while nothing runs.
    """

    name = "abstract"

    # -- data path ---------------------------------------------------------
    @abc.abstractmethod
    def spawn(self, tid: str, argv: list, cwd: str, env: dict | None = None,
              size: tuple[int, int] = DEFAULT_SIZE) -> None: ...

    @abc.abstractmethod
    def snapshot(self, tid: str, *, joined: bool = False) -> bytes: ...

    @abc.abstractmethod
    def send(self, tid: str, data: bytes) -> None: ...

    @abc.abstractmethod
    def resize(self, tid: str, cols: int, rows: int) -> None: ...

    @abc.abstractmethod
    def events(self, timeout: float | None = None) -> Iterator[tuple]: ...

    # -- lifecycle ---------------------------------------------------------
    @abc.abstractmethod
    def start(self) -> str: ...

    @abc.abstractmethod
    def epoch(self) -> str | None: ...

    @abc.abstractmethod
    def terminals(self) -> dict: ...

    @abc.abstractmethod
    def kill(self, tid: str) -> bool: ...

    def close(self) -> None:
        """Release viewer-side resources. Never ends a terminal."""


def _unescape_control(data: bytes) -> bytes:
    """tmux control-mode escaping undone: `\\ooo` octal for every byte below
    0x20 and for the backslash itself; every other byte is literal."""
    if b"\\" not in data:
        return data
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        b = data[i]
        oct3 = data[i + 1:i + 4]
        if b == 0x5C and len(oct3) == 3 and all(0x30 <= c <= 0x37 for c in oct3):
            out.append(int(oct3, 8) & 0xFF)
            i += 4
        else:
            out.append(b)
            i += 1
    return bytes(out)


def _manual_size(session: str) -> tuple:
    """Appended to the new-session that creates `session`: its window gets
    `window-size manual` in the same tmux command, before any client sees it.

    Per window, never global: a global `window-size manual` makes tmux 3.4
    (Ubuntu 24.04's, so DGX OS 7's) segfault in spawn_window on every
    `new-session -d`, which killed the server before it ever ran
    (docs/BEAST_DEN.md §6)."""
    return (";", "set-option", "-w", "-t", f"={session}:", "window-size", "manual")


class TmuxHolder(Holder):
    """The tmux backend: one server on its own socket, one session per
    terminal, a hub session linking every terminal window, and one
    read-only control client on the hub for `events`."""

    name = "tmux"
    #: How long a dead pane may lack an exit status before it is reported
    #: dead anyway (see terminals()).
    DEAD_SETTLE_S = 2.0

    def __init__(self, ddir: str | None = None, *, tmux: str | None = None,
                 conf: str | None = None, den_exec: str | None = None,
                 pause_after: int = 30) -> None:
        self.dir = ddir or den_dir()
        self.tmux = tmux or find_tmux()
        self.conf = conf or TMUX_CONF
        self.den_exec = den_exec or DEN_EXEC
        self.pause_after = pause_after
        self._sock: str | None = None
        self._ctl: subprocess.Popen | None = None
        self._ctl_q: queue.Queue = queue.Queue()
        self._ctl_thread: threading.Thread | None = None
        self._ctl_lock = threading.Lock()
        self._panes: dict[str, str] = {}
        self._panes_at = 0.0
        self._seq: dict[str, int] = {}
        self._dead_unsettled: dict[str, float] = {}
        self._paste_raw: tuple | None = None

    # -- plumbing ----------------------------------------------------------
    @property
    def sock(self) -> str:
        if self._sock is None:
            secure_dir(self.dir)
            self._sock = socket_path(self.dir)
            if self._sock != os.path.join(self.dir, "tmux.sock"):
                with contextlib.suppress(OSError):
                    _atomic_write(os.path.join(self.dir, "socket-path"),
                                  (self._sock + "\n").encode())
        return self._sock

    def base_argv(self) -> list:
        return [self.tmux, "-S", self.sock, "-f", self.conf]

    def _run(self, *args: str, check: bool = True, input: bytes | None = None,
             cwd: str | None = None, prefix: list | None = None) -> subprocess.CompletedProcess:
        try:
            cp = subprocess.run(list(prefix or []) + self.base_argv() + list(args), input=input,
                                capture_output=True, env=server_env(),
                                cwd=cwd or "/", timeout=_TMUX_TIMEOUT_S,
                                stdin=None if input is not None else subprocess.DEVNULL)
        except subprocess.TimeoutExpired as exc:
            raise DenError(f"tmux {args[0]} timed out") from exc
        if check and cp.returncode != 0:
            err = cp.stderr.decode("utf-8", "replace").strip()
            raise DenError(f"tmux {args[0]} failed: {err or cp.returncode}")
        return cp

    def _target(self, tid: str) -> str:
        if not TID_RE.match(tid or ""):
            raise DenError(f"invalid terminal id: {tid!r}")
        return f"={tid}"

    # -- lifecycle ---------------------------------------------------------
    def epoch(self) -> str | None:
        if not os.path.exists(self.sock):
            return None
        cp = self._run("display-message", "-p", "-t", f"={HUB}:",
                       "#{start_time}", check=False)
        out = cp.stdout.decode().strip()
        return out if cp.returncode == 0 and out.isdigit() else None

    def start(self, *, unit: bool = True) -> str:
        """Start the server and its hub session if they are not running.
        Idempotent and race-safe; returns the epoch.

        beast-den M4 (agents/den_spark.py): with DEN_BOOT_GATE a new server
        waits for the box to be ready (DenError says why), and with
        DEN_SERVER_UNIT it starts in its own systemd --user unit, outside
        the stack's. `unit=False` is that unit's own ExecStart."""
        ep = self.epoch()
        if ep:
            return ep
        m4 = _m4() if unit else None
        prefix = m4.server_start_prefix() if m4 is not None else []
        hub = ("new-session", "-d", "-s", HUB, "-n", HUB, "-x", "80",
               "-y", "24", "-c", "/", "--",
               "/bin/sh", "-c", "while :; do sleep 86400; done",
               *_manual_size(HUB))
        try:
            cp = self._run(*hub, check=False, prefix=prefix)
            why = cp.stderr.decode("utf-8", "replace").strip()
        except OSError as exc:              # the prefix's binary is missing
            cp, why = None, str(exc)
        if prefix and not self.epoch():
            # No user bus for systemd-run (a session without lingering, a
            # container): start it plainly and say where it lives.
            print("[beast-den] could not start the tmux server in its own unit "
                  f"({why[:200]}); started it in this process's unit instead",
                  file=sys.stderr)
            cp = self._run(*hub, check=False)
        ep = self.epoch()
        if not ep:
            err = cp.stderr.decode("utf-8", "replace").strip()
            raise DenError(f"could not start the den tmux server: {err}")
        return ep

    def stop_server(self) -> None:
        """Kill the server and every terminal. Drain only (tests, M4 drain)."""
        self.close()
        self._run("kill-server", check=False)

    def terminals(self) -> dict:
        if self.epoch() is None:
            return {}
        rows = self._list_panes()
        if any(r[2] == "1" and r[3] is None and not r[7] for r in rows):
            # tmux 3.4 (Ubuntu 24.04's) at times leaves an exited pane's
            # process a zombie, unreaped, until another child of the server
            # exits: the pane reads dead, with no exit status, indefinitely.
            # A no-op job is such a child; its exit makes the server reap
            # every exited child and record the pane's status.
            self._run("run-shell", "true", check=False)
            rows = self._list_panes()
        out = {}
        panes = {}
        now = time.monotonic()
        unsettled = {}
        for name, pane, dead, code, w, h, pid, sig in rows:
            panes[pane] = name
            if dead == "1" and code is None and not sig:
                # Dead without a status: the pty closed before the server
                # reaped the program. Report it dead once the status is in,
                # or after DEAD_SETTLE_S without one (a tmux too old for
                # pane_dead_signal never gives a status for a signal death).
                first = self._dead_unsettled.get(pane, now)
                unsettled[pane] = first
                dead = "1" if now - first >= self.DEAD_SETTLE_S else "0"
            out[name] = PaneInfo(dead == "1", code, int(w or 0), int(h or 0),
                                 int(pid) if pid.isdigit() else None)
        self._panes, self._panes_at = panes, now
        self._dead_unsettled = unsettled
        return out

    def _list_panes(self) -> list:
        """(session, pane, dead, exit status or None, width, height, pid,
        dead signal) for every den terminal's pane."""
        cp = self._run("list-panes", "-a", "-F",
                       "#{session_name}\t#{pane_id}\t#{pane_dead}\t"
                       "#{pane_dead_status}\t#{window_width}\t#{window_height}\t"
                       "#{pane_pid}\t#{pane_dead_signal}", check=False)
        rows = []
        for line in cp.stdout.decode("utf-8", "replace").splitlines():
            parts = line.split("\t")
            if len(parts) != 8 or not TID_RE.match(parts[0]):
                continue
            status = parts[3]
            parts[3] = int(status) if status.lstrip("-").isdigit() else None
            rows.append(parts)
        return rows

    def kill(self, tid: str) -> bool:
        tgt = self._target(tid)
        cp = self._run("display-message", "-p", "-t", f"{tgt}:", "#{window_id}",
                       check=False)
        wid = cp.stdout.decode().strip()
        if cp.returncode != 0 or not wid.startswith("@"):
            return False
        # kill-window removes the window from every session it is linked
        # to (the hub too); the terminal's own session then has no window
        # and ends with it.
        self._run("kill-window", "-t", wid, check=False)
        self._run("kill-session", "-t", tgt, check=False)
        return True

    # -- data path ---------------------------------------------------------
    def spawn(self, tid, argv, cwd, env=None, size=DEFAULT_SIZE):
        self._target(tid)
        if not argv or not all(isinstance(a, str) and a for a in argv):
            raise DenError("empty argv")
        cols, rows = (max(10, min(1000, int(size[0]))), max(5, min(500, int(size[1]))))
        self.start()
        extra = []
        for k, v in (env or {}).items():
            if not re.match(r"[A-Z_][A-Z0-9_]*\Z", k) or k.startswith(("TMUX", "OPENBEAST_")):
                raise DenError(f"refused env name: {k!r}")
            extra += ["-e", f"{k}={v}"]
        # Three or more arguments: tmux execs them directly, no shell.
        cmd = self._pane_cmd(tid, argv)
        cp = self._run("new-session", "-d", "-s", tid, "-n", tid, "-x", str(cols),
                       "-y", str(rows), "-c", cwd, "-P", "-F", "#{window_id}",
                       *extra, "--", *cmd, *_manual_size(tid))
        try:
            wid = cp.stdout.decode().strip()
            if not wid.startswith("@"):
                raise DenError("tmux did not report the new window")
            self._run("link-window", "-d", "-s", wid, "-t", f"={HUB}:")
        except DenError:
            # The session exists but the registry will not get its entry
            # (new() does not save on an error): end it, or it would run
            # outside the registry, uncounted and unkillable by den.sh.
            self._run("kill-session", "-t", f"={tid}", check=False)
            raise
        self._panes_at = 0.0

    def _pane_cmd(self, tid: str, argv: list) -> list:
        """What tmux runs for a terminal: den-exec, then the program."""
        return [self.den_exec, tid, "--"] + list(argv)

    def snapshot(self, tid, *, joined=False):
        tgt = self._target(tid)
        flags = ["-J"] if joined else ["-e", "-N"]
        return self._run("capture-pane", "-p", *flags, "-S", "-", "-t", f"{tgt}:").stdout

    def send(self, tid, data):
        """Write `data` into the terminal's input, byte for byte.

        Through a private paste buffer with `paste-buffer -S -r`, which
        writes straight to the pane: no vis(3) escaping, no LF->CR, no copy
        mode in the way. `send-keys` is not used: tmux refuses it whenever
        the client it picks as "current" is read-only (the den's own hub
        viewer, or any `attach -r`)."""
        tgt = self._target(tid)
        if not isinstance(data, (bytes, bytearray)):
            raise DenError("send takes bytes")
        if not data:
            return
        buf = f"den-{secrets.token_hex(6)}"
        self._run("load-buffer", "-b", buf, "-", ";",
                  "paste-buffer", "-d", "-r", *self._paste_raw_flag(), "-b", buf,
                  "-t", f"{tgt}:", input=bytes(data))

    def _paste_raw_flag(self) -> tuple:
        """`-S` where paste-buffer has it, else nothing.

        Newer tmux (3.8 from the ark, Homebrew's) sanitizes pasted control
        characters with vis(3) unless given `-S`. tmux 3.4 (Ubuntu 24.04's)
        has no `-S` and refuses it, but pastes every byte raw already. Read
        from the server's own command table once, not guessed from a
        version number."""
        if self._paste_raw is None:
            cp = self._run("list-commands", "paste-buffer", check=False)
            m = re.search(r"\[-([A-Za-z]+)\]", cp.stdout.decode("utf-8", "replace"))
            self._paste_raw = ("-S",) if m and "S" in m.group(1) else ()
        return self._paste_raw

    def resize(self, tid, cols, rows):
        tgt = self._target(tid)
        cols, rows = int(cols), int(rows)
        if not (10 <= cols <= 1000 and 5 <= rows <= 500):
            raise DenError("size out of range")
        self._run("resize-window", "-t", f"{tgt}:", "-x", str(cols), "-y", str(rows))

    # -- the control client ------------------------------------------------
    def _pane_tid(self, pane: str) -> str | None:
        tid = self._panes.get(pane)
        if tid is None and time.monotonic() - self._panes_at > 0.2:
            self.terminals()
            tid = self._panes.get(pane)
        return tid

    def _ensure_control(self) -> bool:
        """Attach the hub viewer. False when no server runs: watching never
        starts a tmux server (only a spawn does)."""
        with self._ctl_lock:
            if self._ctl is not None and self._ctl.poll() is None:
                return True
            if self.epoch() is None:
                return False
            flags = "read-only,ignore-size"
            if self.pause_after:
                flags += f",pause-after={int(self.pause_after)}"
            self._ctl = subprocess.Popen(
                self.base_argv() + ["-C", "attach-session", "-t", f"={HUB}", "-f", flags],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, env=server_env(), cwd="/")
            self._ctl_thread = threading.Thread(target=self._read_control,
                                                args=(self._ctl,), daemon=True)
            self._ctl_thread.start()
            return True

    def _read_control(self, proc: subprocess.Popen) -> None:
        in_block = False
        q = self._ctl_q
        for raw in proc.stdout:
            line = raw.rstrip(b"\n")
            if in_block:
                if line.startswith((b"%end ", b"%error ")):
                    in_block = False
                continue
            if line.startswith(b"%begin "):
                in_block = True
                continue
            if line.startswith(b"%output "):
                _, pane, rest = (line.split(b" ", 2) + [b""])[:3]
                self._emit(pane.decode(), _unescape_control(rest))
            elif line.startswith(b"%extended-output "):
                head, _, rest = line.partition(b" : ")
                pane = head.split(b" ")[1].decode()
                self._emit(pane, _unescape_control(rest))
            elif line.startswith(b"%pause "):
                pane = line.split(b" ")[1].decode()
                tid = self._pane_tid(pane)
                with contextlib.suppress(OSError, ValueError):
                    proc.stdin.write(b"refresh-client -A '%s:continue'\n" % pane.encode())
                    proc.stdin.flush()
                if tid:
                    q.put((tid, self._seq.get(tid, 0), None))
            elif line.startswith((b"%window-add", b"%unlinked-window-add",
                                  b"%sessions-changed", b"%window-close",
                                  b"%unlinked-window-close")):
                self._panes_at = 0.0
            elif line.startswith(b"%exit"):
                break
        # Tagged with the process it came from: a stale end-of-stream must
        # never clear the handle of a control client started after it.
        q.put(("__eof__", proc))

    def _emit(self, pane: str, data: bytes) -> None:
        tid = self._pane_tid(pane)
        if tid is None or not data:
            return
        seq = self._seq.get(tid, 0)
        self._seq[tid] = seq + len(data)
        self._ctl_q.put((tid, seq, data))

    def events(self, timeout=None):
        """Yield (tid, seq, data) until `timeout` seconds pass with nothing
        new (None: forever) or the server goes away. With no server
        running it waits `timeout` and yields nothing."""
        if not self._ensure_control():
            if timeout:
                time.sleep(timeout)
            return
        while True:
            try:
                item = self._ctl_q.get(timeout=timeout)
            except queue.Empty:
                return
            if isinstance(item, tuple) and len(item) == 2 and item[0] == "__eof__":
                with self._ctl_lock:
                    if self._ctl is item[1]:
                        self._ctl = None
                        return
                continue                 # an older client's end: skip it
            yield item

    def close(self) -> None:
        with self._ctl_lock:
            proc, self._ctl = self._ctl, None
        with contextlib.suppress(queue.Empty):
            while True:
                self._ctl_q.get_nowait()
        if proc is not None and proc.poll() is None:
            with contextlib.suppress(OSError, ValueError):
                proc.stdin.close()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)


#: Holder backends. tmux is the default; herdr-core is opt-in
#: (agents/den_herdr.py, docs/HERDR_BACKEND.md).
BACKENDS = ("tmux", "herdr")


def backend() -> str:
    """DEN_BACKEND: tmux (default) or herdr. Anything else is refused, never
    guessed."""
    val = (conf_value("DEN_BACKEND") or "tmux").strip().lower()
    if val not in BACKENDS:
        raise DenError(f"DEN_BACKEND={val!r} is not one of {', '.join(BACKENDS)}")
    return val


def make_holder(ddir: str | None = None) -> Holder:
    """The holder for den dir `ddir`: DEN_MODE picks O (the operator) or S
    (tmux as beast-den-svc, programs as beast-den-run); in mode O,
    DEN_BACKEND picks tmux (default) or the optional herdr-core. Mode S is
    built on tmux only, so S with DEN_BACKEND=herdr is refused, never
    silently run as either."""
    be = backend()
    if mode() == "S":
        if be != "tmux":
            raise DenError("DEN_MODE=S runs on tmux only; set DEN_BACKEND=tmux "
                           "or DEN_MODE=O (docs/BEAST_DEN_MODE_S.md)")
        import den_isolated  # noqa: PLC0415
        return den_isolated.IsolatedTmuxHolder(ddir or den_dir())
    if be == "herdr":
        import den_herdr     # only imported when chosen
        return den_herdr.HerdrHolder(ddir or den_dir())
    return TmuxHolder(ddir or den_dir())


def holder_for(name: str, ddir: str | None = None) -> Holder:
    """The holder a registry entry names (its `holder`), whatever DEN_MODE
    and DEN_BACKEND say now: a terminal started before a switch is still
    ended through the backend that holds it."""
    if name == "tmux":
        return TmuxHolder(ddir or den_dir())
    if name == "tmux-s":
        import den_isolated  # noqa: PLC0415
        return den_isolated.IsolatedTmuxHolder(ddir or den_dir())
    if name == "herdr":
        import den_herdr  # noqa: PLC0415
        return den_herdr.HerdrHolder(ddir or den_dir())
    raise DenError(f"unknown den backend {name!r}")


# ---------------------------------------------------------------------------
# The registry (.run/den/terms.json)
# ---------------------------------------------------------------------------


def _atomic_write(path: str, data: bytes) -> None:
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


class Registry:
    """The den's own list of terminals. It is NOT the session ledger
    (.run/sessions): den ids never appear in beast-chat's ledger routes.

    Every write is a read-modify-write under an exclusive flock and lands
    atomically at 0600, and only when the terms changed (beast-chat's pump
    reconciles every 2 s; an unchanged registry is not rewritten).

    A file that cannot be READ (EACCES, EIO, EMFILE) raises DenError: the
    terminals it lists are still running, and forgetting them would leave
    them uncounted and unkillable. A file that cannot be PARSED is moved
    aside to terms.json.corrupt-<ts>, only by a writer (edit(), under the
    exclusive lock) whose `recover(terms)` is set (Den sets it), which is
    called first to re-adopt what the holder still holds (if it raises, the
    file stays and nothing is written). A reader (all())
    and a bare Registry's edit() never move it: they raise DenError until a
    Den's next write repairs it."""

    def __init__(self, ddir: str | None = None) -> None:
        self.dir = ddir or den_dir()
        self.path = os.path.join(self.dir, "terms.json")
        self.lock_path = os.path.join(self.dir, ".terms.lock")
        #: Called with the (empty) terms list when edit() found a corrupt
        #: file, BEFORE it is moved aside; it appends what the holder still
        #: runs, and if it raises nothing is moved or written.
        self.recover = None
        #: The path the last corrupt registry was moved to, if any.
        self.set_aside: str | None = None
        self._corrupt = False

    def _load(self, *, writer: bool = False) -> list:
        try:
            with open(self.path, "rb") as fh:
                raw = fh.read()
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise DenError(f"cannot read the den registry {self.path}: {exc}") from exc
        try:
            doc = json.loads(raw.decode("utf-8"))
            terms = doc.get("terms") if isinstance(doc, dict) else None
            if not isinstance(terms, list):
                raise ValueError("no terms list")
        except ValueError as exc:             # JSONDecodeError, UnicodeDecodeError
            if not writer:
                raise DenError(f"the den registry {self.path} is corrupt ({exc}); "
                               "the next write moves it aside") from exc
            if self.recover is None:
                # A bare Registry (den_spark's shed note, a tool) cannot
                # re-adopt what the holder runs: moving the file aside here
                # and writing [] would orphan every live terminal. Only a
                # Den's registry (recover set) repairs it.
                raise DenError(f"the den registry {self.path} is corrupt ({exc}); "
                               "the den's next write (den.sh ls) repairs it") from exc
            self._corrupt = True          # edit() re-adopts, then moves it aside
            return []
        return [t for t in terms if isinstance(t, dict)
                and TID_RE.match(str(t.get("tid", "")))]

    @contextlib.contextmanager
    def edit(self):
        """Yield the terms list under the lock; it is saved on clean exit
        when it changed (or when a corrupt file was just moved aside)."""
        secure_dir(self.dir)
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self._corrupt = False
            terms = self._load(writer=True)
            repaired = self._corrupt
            if repaired:
                # Re-adopt first: if the holder cannot be read, the corrupt
                # file stays where it is and nothing is written over it.
                self.recover(terms)
                aside = f"{self.path}.corrupt-{int(time.time())}"
                try:
                    os.replace(self.path, aside)
                except OSError as e:
                    raise DenError(f"the den registry {self.path} is corrupt and "
                                   f"could not be moved aside: {e}") from e
                self.set_aside = aside
                print(f"[beast-den] the registry was corrupt; moved it to {aside} "
                      f"and re-adopted {len(terms)} terminal(s) the holder runs",
                      file=sys.stderr)
            before = json.dumps(terms, sort_keys=True)
            yield terms
            if repaired or json.dumps(terms, sort_keys=True) != before:
                _atomic_write(self.path, json.dumps(
                    {"version": 1, "terms": terms}, indent=1, sort_keys=True).encode())
        finally:
            os.close(fd)

    def all(self) -> list:
        secure_dir(self.dir)
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH)
            return self._load()
        finally:
            os.close(fd)

    def get(self, tid: str) -> dict | None:
        for t in self.all():
            if t.get("tid") == tid:
                return t
        return None

    @staticmethod
    def new_tid(epoch: str, taken) -> str:
        if not str(epoch).isdigit():
            raise DenError("holder epoch is not numeric")
        taken = set(taken)
        while True:
            tid = f"d-{epoch}-{secrets.token_hex(4)}"
            if tid not in taken:
                return tid


def reconcile_terms(terms: list, epoch: str | None, panes: dict,
                    now: str | None = None, holder: str | None = None) -> list:
    """Bring `live` entries in line with what the holder holds, in place.

    Returns the tids that became `lost`: a live entry whose epoch is not the
    running server's (the host rebooted, or the server died) can never come
    back. An entry of the running epoch whose pane ended (or vanished) is
    `exited`. Nothing is respawned. Old ended entries are pruned."""
    now = now or _now_iso()
    lost = []
    for t in terms:
        if t.get("state") != "live":
            continue
        if holder is not None and t.get("holder") and t.get("holder") != holder:
            # Another backend's terminal (DEN_BACKEND or DEN_MODE changed):
            # this holder cannot see it, which says nothing about whether it
            # still runs. It stays live, visible and killable (Den.kill).
            continue
        if epoch is None or str(t.get("epoch")) != str(epoch):
            t.update(state="lost", ended=now)
            lost.append(t["tid"])
            continue
        info = panes.get(t["tid"])
        if info is None:
            t.update(state="exited", ended=now, exit_status=None)
        elif info.dead:
            t.update(state="exited", ended=now, exit_status=info.exit_status)
    ended = [t for t in terms if t.get("state") != "live"]
    if len(ended) > KEEP_ENDED:
        ended.sort(key=lambda t: str(t.get("ended") or t.get("created") or ""))
        drop = {id(t) for t in ended[:len(ended) - KEEP_ENDED]}
        terms[:] = [t for t in terms if id(t) not in drop]
    return lost


# ---------------------------------------------------------------------------
# Recipes (resolved on the host; the client never sends argv)
# ---------------------------------------------------------------------------


def _under(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def _is_eval_entry(arg: str) -> bool:
    norm = os.path.normpath(str(arg)).replace(os.sep, "/")
    return any(norm == e or norm.endswith("/" + e) for e in EVAL_ENTRY_POINTS)


def work_roots() -> list:
    raw = conf_value("DEN_WORK_ROOTS") or (
        "/var/lib/beast-den/work" if mode() == "S" else os.path.expanduser("~"))
    out = []
    for r in raw.split(":"):
        r = r.strip()
        if r:
            out.append(os.path.realpath(os.path.expanduser(r)))
    return out


def _work_cwd(cwd: str | None) -> str:
    roots = work_roots()
    if not roots:
        raise DenError("DEN_WORK_ROOTS is empty")
    path = os.path.realpath(os.path.expanduser(cwd)) if cwd else roots[0]
    if not os.path.isdir(path):
        raise DenError(f"not a directory: {cwd}")
    if not any(_under(path, r) for r in roots):
        raise DenError("cwd is outside DEN_WORK_ROOTS")
    live = os.path.realpath(REPO_DIR)
    if _under(path, live):
        raise DenError("cwd is inside the live checkout; work in a clone")
    return path


def _ledger():
    import sessions          # agents/sessions.py, the beast-chat ledger
    return sessions


def _regular_file(path: str) -> bool:
    try:
        return stat.S_ISREG(os.stat(path).st_mode)
    except OSError:
        return False


def _tail() -> str:
    t = shutil.which("tail") or "/usr/bin/tail"
    return os.path.abspath(t)


def _log_roots() -> list:
    sess = _ledger()
    roots = [sess.SESSIONS_DIR, os.path.join(_HERE, "logs")]
    extra = (os.environ.get("OPENBEAST_CHAT_LOG_DIR") or "").strip()
    if extra:
        roots.append(extra)
    return [os.path.realpath(r) for r in roots]


def cli_recipes() -> dict:
    """The `cli` allowlist from <run>/den-recipes.json. The file must be a
    0600-or-stricter regular file of ours; anything else is ignored."""
    path = os.path.join(run_dir(), "den-recipes.json")
    try:
        st = os.lstat(path)
    except OSError:
        return {}
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() \
            or stat.S_IMODE(st.st_mode) & 0o077:
        raise DenError("den-recipes.json must be a 0600 file owned by this account")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        raise DenError(f"den-recipes.json is unreadable: {exc}") from exc
    cli = doc.get("cli") if isinstance(doc, dict) else None
    return cli if isinstance(cli, dict) else {}


def opencode_enabled() -> bool:
    """DEN_OPENCODE=true (M5). Off by default."""
    return obconf.as_bool(conf_value("DEN_OPENCODE"), False, "DEN_OPENCODE")


def recipes() -> tuple:
    """The recipes this host offers: RECIPES, plus M5's two with
    DEN_OPENCODE=true, except in mode S (they cannot start there)."""
    return RECIPES + (OPENCODE_RECIPES if opencode_enabled() and mode() != "S" else ())


def plan_terminal(recipe: str, arg: str | None = None, *, cwd: str | None = None,
                  title: str | None = None) -> dict:
    """Resolve a recipe into the exact terminal the den would start.

    The plan's sha256 covers everything that decides what runs; a caller
    that showed the plan to the operator passes it back as confirm_sha256."""
    if recipe in OPENCODE_RECIPES and opencode_enabled() and mode() == "S":
        # The wrapper (scripts/den/opencode-serve) is the operator's, not
        # root-owned, and the password file is the operator's 0600: den-run
        # refuses the first, the wrapper the second.
        raise DenError(f"{recipe} is not offered in mode S (DEN_MODE=S): OpenCode's service "
                       "runs as the operator; use DEN_MODE=O or the plain `opencode` "
                       "recipe (docs/BEAST_DEN_OPENCODE.md)")
    if recipe not in recipes():
        raise DenError(f"unknown recipe: {recipe!r} (one of {', '.join(recipes())})")
    read_only = False
    is_eval = False
    isolated = mode() == "S"
    if isolated:
        import den_isolated  # noqa: PLC0415
    if isolated and recipe in ("watch-job", "watch-session"):
        raise DenError(f"{recipe} reads the operator's ledger and is not offered in "
                       "mode S (DEN_MODE=S); use beast-chat's views")
    if recipe == "shell":
        if arg:
            raise DenError("shell takes no argument")
        sh = pwd.getpwuid(os.geteuid()).pw_shell or "/bin/sh"
        if not os.path.isabs(sh) or not os.access(sh, os.X_OK):
            sh = "/bin/sh"
        argv = den_isolated.shell_argv() if isolated else [sh, "-l"]
        cwd = _work_cwd(cwd)
    elif recipe == "opencode":
        if arg:
            raise DenError("opencode takes no argument")
        exe = den_isolated.which("opencode") if isolated else shutil.which("opencode")
        if not exe:
            raise DenError("opencode is not installed on this host")
        argv = [os.path.abspath(exe)]
        cwd = _work_cwd(cwd)
    elif recipe in OPENCODE_RECIPES:
        if arg:
            raise DenError(f"{recipe} takes no argument")
        import den_opencode  # noqa: PLC0415  (M5, only when asked for)
        cwd = _work_cwd(cwd)
        argv = den_opencode.plan_argv(recipe, cwd)
    elif recipe in ("watch-job", "watch-session"):
        sess = _ledger()
        try:
            sess._safe_id(arg or "")
        except ValueError as exc:
            raise DenError(f"{recipe} needs a ledger id") from exc
        rec = sess.get(arg)
        want = "job" if recipe == "watch-job" else "agent"
        if rec is None or rec.get("kind") != want:
            raise DenError(f"no {want} session {arg!r}")
        if recipe == "watch-job":
            path = os.path.realpath(os.path.join(sess.SESSIONS_DIR, f"{arg}.log"))
            roots = [os.path.realpath(sess.SESSIONS_DIR)]
        else:
            path = os.path.realpath(str(rec.get("transcript") or ""))
            roots = _log_roots()
        if not any(_under(path, r) for r in roots) or not _regular_file(path):
            raise DenError(f"{recipe}: the log is missing or outside the allowed roots")
        argv = [_tail(), "-n", "+1", "-F", path]
        cwd = os.path.dirname(path)
        read_only = True
        is_eval = any(e in json.dumps(rec) for e in EVAL_ENTRY_POINTS) or \
            bool((rec.get("meta") or {}).get("eval"))
    else:  # cli
        name = arg or ""
        if not re.match(r"[a-z0-9][a-z0-9_-]{0,31}\Z", name):
            raise DenError("cli needs an allowlisted name")
        entry = cli_recipes().get(name)
        if not isinstance(entry, dict) or not isinstance(entry.get("argv"), list) \
                or not entry["argv"] or len(entry["argv"]) > 32 \
                or not all(isinstance(a, str) and a and "\x00" not in a
                           for a in entry["argv"]):
            raise DenError(f"cli recipe {name!r} is not in den-recipes.json")
        exe = den_isolated.which(entry["argv"][0]) if isolated \
            else shutil.which(entry["argv"][0])
        if not exe:
            raise DenError(f"cli recipe {name!r}: {entry['argv'][0]} is not installed")
        argv = [os.path.abspath(exe)] + list(entry["argv"][1:])
        read_only = bool(entry.get("read_only"))
        cwd = _work_cwd(cwd)
    if any(_is_eval_entry(a) for a in argv):
        raise DenError("eval entry points never run in a den terminal; use scripts/job.sh")
    title = _plain_title(title) or f"{recipe} {arg or os.path.basename(cwd) or cwd}"
    body = {"recipe": recipe, "arg": arg or None, "argv": argv, "cwd": cwd,
            "read_only": read_only, "eval": is_eval}
    if isolated:
        body["mode"] = "S"           # in the sha: a mode switch is a new plan
    sha = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return dict(body, title=title, sha256=sha)


def _plain_title(t: str | None) -> str:
    t = "".join(c for c in str(t or "") if c.isprintable())
    return t.strip()[:80]


# ---------------------------------------------------------------------------
# The den: registry + recipes + holder + status
# ---------------------------------------------------------------------------


class Den:
    def __init__(self, holder: Holder | None = None, ddir: str | None = None) -> None:
        self.dir = ddir or den_dir()
        self.holder = holder or make_holder(self.dir)
        self.registry = Registry(self.dir)
        self.registry.recover = self._recover
        #: (epoch, panes, terms) as the last reconcile() saw them, so a
        #: caller that needs all three (den_api's pump) does not ask the
        #: holder and the registry a second time.
        self.last_seen: tuple | None = None

    def _recover(self, terms: list) -> None:
        """A corrupt registry is about to be moved aside (Registry.edit, under
        the exclusive lock): re-adopt every terminal the holder still runs, so
        none is left outside the registry, uncounted against the caps and
        invisible to the shedder, drain and `den.sh kill`. What the lost
        entry said (recipe, flags) is gone, so a recovered terminal is
        recipe `unknown` and READ-ONLY: it might have been eval-flagged or
        a watcher, and input is never guessed. Kill and read still work."""
        # A holder that cannot be read raises (DenError, OSError): the edit
        # then fails with the corrupt file left in place, never [] over
        # terminals that still run.
        epoch = self.holder.epoch()
        panes = self.holder.terminals() if epoch else {}
        have = {t.get("tid") for t in terms}
        now = _now_iso()
        for tid, info in sorted(panes.items()):
            if tid in have or info.dead or not TID_RE.match(tid):
                continue
            terms.append({
                "tid": tid, "recipe": "unknown", "arg": None,
                "title": f"recovered {tid[-8:]}", "cwd": None, "argv": [],
                "host": _plain_title(conf_value("DEN_HOST_ROLE") or "local")[:32],
                "started_by": "recovered", "created": now, "state": "live",
                "eval": False, "read_only": True, "lease": None, "epoch": epoch,
                "holder": self.holder.name, "exit_status": None, "ended": None,
                "sha256": None, "recovered": True,
            })

    def reconcile(self) -> list:
        """Mark lost/exited entries; return the tids newly lost.

        The holder is read UNDER the registry lock. new() holds that lock
        across spawn and append, so a snapshot taken inside it always
        includes a terminal just made; one taken before it could miss the
        pane and mark a running terminal `exited`. What it saw is kept in
        `last_seen` (epoch, panes, a copy of the terms)."""
        with self.registry.edit() as terms:
            epoch = self.holder.epoch()
            panes = self.holder.terminals() if epoch else {}
            lost = reconcile_terms(terms, epoch, panes, holder=self.holder.name)
            self.last_seen = (epoch, panes, [dict(t) for t in terms])
            return lost

    def list(self) -> list:
        self.reconcile()
        return sorted(self.registry.all(), key=lambda t: str(t.get("created") or ""))

    def new(self, recipe: str, arg: str | None = None, *, cwd: str | None = None,
            title: str | None = None, started_by: str = "cli",
            confirm_sha256: str | None = None,
            size: tuple[int, int] = DEFAULT_SIZE) -> dict:
        plan = plan_terminal(recipe, arg, cwd=cwd, title=title)
        if confirm_sha256 is not None and confirm_sha256 != plan["sha256"]:
            raise DenError("the plan changed since it was shown; review it again")
        if recipe in AGENT_RECIPES:
            lock = eval_lock_reason()
            if lock:
                raise DenError(f"agent terminals wait while an eval runs: {lock}")
        self.reconcile()
        limit = _int_conf("DEN_MAX_TERMINALS", DEFAULT_MAX_TERMINALS, 1, 64)
        m4 = _m4()
        if m4 is not None:
            # Before the server starts: a refused terminal starts nothing.
            m4.check_spawn(plan, [t for t in self.registry.all() if t.get("state") == "live"])
        epoch = self.holder.start()
        with self.registry.edit() as terms:
            live = [t for t in terms if t.get("state") == "live"]
            if len(live) >= limit:
                raise DenError(f"{len(live)} den terminals are live (DEN_MAX_TERMINALS={limit})")
            if m4 is not None:
                m4.check_spawn(plan, live)       # again under the lock (M4)
            tid = Registry.new_tid(epoch, (t["tid"] for t in terms))
            self.holder.spawn(tid, plan["argv"], plan["cwd"],
                              (m4.exec_env(plan) if m4 is not None else None) or None,
                              size)
            entry = {
                "tid": tid, "recipe": plan["recipe"], "arg": plan["arg"],
                "title": plan["title"], "cwd": plan["cwd"], "argv": plan["argv"],
                "host": _plain_title(conf_value("DEN_HOST_ROLE") or "local")[:32],
                "started_by": _plain_title(started_by)[:64] or "cli",
                "created": _now_iso(), "state": "live", "eval": plan["eval"],
                "read_only": plan["read_only"], "lease": None, "epoch": epoch,
                "holder": self.holder.name, "exit_status": None, "ended": None,
                "sha256": plan["sha256"],
            }
            terms.append(entry)
        return entry

    def _live(self, tid: str, *, exited_ok: bool = False) -> dict:
        """The registry entry of a terminal the holder still holds.

        `exited_ok`: also one whose program ended but whose window tmux
        keeps (remain-on-exit), so its last screen stays readable."""
        if not TID_RE.match(tid or ""):
            raise DenError(f"invalid terminal id: {tid!r}")
        self.reconcile()
        t = self.registry.get(tid)
        if t is None:
            raise DenError(f"no den terminal {tid}")
        state = t.get("state")
        held = str(t.get("epoch")) == str(self.holder.epoch()) and \
            tid in self.holder.terminals()
        if state == "live" or (exited_ok and state == "exited" and held):
            return t
        raise DenError(f"den terminal {tid} is {state}")

    def kill(self, tid: str) -> dict:
        if not TID_RE.match(tid or ""):
            raise DenError(f"invalid terminal id: {tid!r}")
        t = self.registry.get(tid)
        if t is None:
            raise DenError(f"no den terminal {tid}")
        holder = self.holder
        other = t.get("holder")
        if other and other != holder.name and t.get("state") in ("live", "exited"):
            # Started under another backend: end it through that one.
            holder = holder_for(other, self.dir)
        if t.get("state") in ("live", "exited") and \
                str(t.get("epoch")) == str(holder.epoch()):
            # An exited program's window is still held (remain-on-exit);
            # kill is what releases it and its scrollback.
            holder.kill(tid)
        with self.registry.edit() as terms:
            for e in terms:
                if e["tid"] == tid and e.get("state") == "live":
                    e.update(state="exited", ended=_now_iso(), killed=True)
                    t = e
        return t

    def send_input(self, tid: str, data: bytes) -> None:
        """Operator input. Refused for read-only (watch-*) and eval-flagged
        terminals for their whole life."""
        t = self._live(tid)
        if t.get("read_only") or t.get("eval"):
            raise DenError(f"den terminal {tid} takes no input")
        lock = eval_lock_reason()
        if lock:
            raise DenError(f"den terminals take no input while an eval runs: {lock}")
        self.holder.send(tid, data)

    def attach_argv(self, tid: str, *, read_only: bool) -> list:
        t = self._live(tid, exited_ok=True)
        if not isinstance(self.holder, TmuxHolder):
            other = getattr(self.holder, "attach_argv", None)
            if other is None:
                raise DenError(f"attach is not supported by the {self.holder.name} holder")
            return other(tid, read_only=bool(read_only or t.get("read_only") or t.get("eval")
                                             or t.get("state") != "live"))
        argv = self.holder.base_argv() + ["attach-session", "-t", f"={tid}"]
        if read_only or t.get("read_only") or t.get("eval") or t.get("state") != "live":
            # -r is read-only AND ignore-size: an observer never resizes.
            argv += ["-r", "-f", "read-only,ignore-size"]
        return argv

    @contextlib.contextmanager
    def _watch_lock(self):
        """True for the one watcher on this host that may answer probes."""
        secure_dir(self.dir)
        fd = os.open(os.path.join(self.dir, ".watch.lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                yield True
            except OSError:
                yield False
        finally:
            os.close(fd)

    def watch(self, tids=None, *, duration: float | None = None,
              poll: float = 1.0, answer_probes: bool = True) -> Iterator[dict]:
        """Yield status changes for live terminals (all, or `tids`).

        Each item is a dict: {"tid", "event": "state", "state", "prev",
        "kind"} or {"tid", "event": "attention", "source"}. Report text never
        leaves this loop. While it runs, and only if it holds the host's
        watch lock, the den answers OSC 7501 probes with PROBE_REPLY."""
        want = set(tids or [])
        parsers: dict = {}
        models: dict = {}
        last: dict = {}
        bucket: dict = {}
        # Terminals that may take input: live, not read-only, not eval. A
        # probe in any other one is never answered (input to those is
        # refused for their whole life, the den's own replies included).
        writable: set = set()
        deadline = None if duration is None else time.monotonic() + duration
        with self._watch_lock() as owner:
            # A holder whose server answers probes itself (herdr-core) must
            # not get a second reply from the den: that would be input.
            answer = answer_probes and owner and \
                not getattr(self.holder, "answers_probes", False)
            next_poll = 0.0
            while True:
                now = time.monotonic()
                if deadline is not None and now >= deadline:
                    return
                if now >= next_poll:
                    next_poll = now + poll
                    self.reconcile()
                    writable.clear()
                    for t in self.registry.all():
                        tid = t["tid"]
                        if want and tid not in want:
                            continue
                        if (t.get("state") == "live" and not t.get("read_only")
                                and not t.get("eval")):
                            writable.add(tid)
                        m = models.setdefault(tid, den_status.StatusModel())
                        parsers.setdefault(tid, den_status.StatusParser())
                        if t.get("state") != "live" and not m.is_exited:
                            m.exited(t.get("exit_status"))
                        if last.get(tid) != m.state:
                            yield {"tid": tid, "event": "state", "state": m.state,
                                   "prev": last.get(tid), "kind": m.kind}
                            last[tid] = m.state
                wait = min(poll, max(0.05, (deadline - now) if deadline else poll))
                for tid, _seq, data in self.holder.events(timeout=wait):
                    if (want and tid not in want) or tid not in models:
                        continue
                    if data is None:
                        parsers[tid].reset()
                        continue
                    m = models[tid]
                    for ev in parsers[tid].feed(data):
                        if isinstance(ev, den_status.Probe):
                            if answer and tid in writable and \
                                    self._probe_ok(bucket, tid):
                                with contextlib.suppress(DenError):
                                    self.holder.send(tid, den_status.PROBE_REPLY)
                            continue
                        m.apply(ev)
                        if isinstance(ev, den_status.Attention):
                            yield {"tid": tid, "event": "attention", "source": ev.source}
                    if last.get(tid) != m.state:
                        yield {"tid": tid, "event": "state", "state": m.state,
                               "prev": last.get(tid), "kind": m.kind}
                        last[tid] = m.state
                    if time.monotonic() >= next_poll or (
                            deadline is not None and time.monotonic() >= deadline):
                        break

    @staticmethod
    def _probe_ok(bucket: dict, tid: str) -> bool:
        now = time.monotonic()
        tokens, at = bucket.get(tid, (float(PROBE_BURST), now))
        tokens = min(float(PROBE_BURST), tokens + (now - at) / PROBE_EVERY_S)
        if tokens < 1:
            bucket[tid] = (tokens, now)
            return False
        bucket[tid] = (tokens - 1, now)
        return True


# ---------------------------------------------------------------------------
# CLI (scripts/den.sh is the entry point)
# ---------------------------------------------------------------------------


def _age(created: str) -> str:
    try:
        then = datetime.datetime.strptime(created, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return "?"
    s = int((datetime.datetime.now(datetime.timezone.utc) - then).total_seconds())
    for unit, n in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= n:
            return f"{s // n}{unit}"
    return f"{max(s, 0)}s"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="den.sh", description=(
        "beast-den: persistent terminals held by tmux (local CLI). "
        "Off unless BEAST_DEN=true."))
    sub = p.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="start a terminal from a recipe")
    n.add_argument("recipe", choices=recipes())
    n.add_argument("arg", nargs="?", help="ledger id (watch-*) or cli name")
    n.add_argument("--cwd")
    n.add_argument("--title")
    n.add_argument("--dry-run", action="store_true", help="print the plan only")
    n.add_argument("--confirm", metavar="SHA256", help="start only this exact plan")
    n.add_argument("--json", action="store_true")
    ls = sub.add_parser("ls", help="list terminals")
    ls.add_argument("--json", action="store_true")
    ls.add_argument("--all", action="store_true", help="include ended terminals")
    a = sub.add_parser("attach", help="attach this terminal to a den terminal")
    a.add_argument("-r", "--read-only", action="store_true",
                   help="observe only: no input, never resizes")
    a.add_argument("tid")
    k = sub.add_parser("kill", help="end a terminal")
    k.add_argument("tid")
    w = sub.add_parser("watch", help="print status changes as they happen")
    w.add_argument("tids", nargs="*")
    w.add_argument("--for", dest="duration", type=float, metavar="SECONDS")
    w.add_argument("--json", action="store_true")
    sub.add_parser("socket", help="print the den tmux socket path")
    return p


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    if not enabled():
        print("beast-den is off (BEAST_DEN=false). Set BEAST_DEN=true in "
              "openbeast.conf to use it.", file=sys.stderr)
        return 3
    if os.geteuid() == 0:
        print("den.sh: refusing to run as root; the den runs as the operator.",
              file=sys.stderr)
        return 2
    if os.environ.get("OPENBEAST_DEN_TERMINAL"):
        print("den.sh: refusing to run inside a den terminal.", file=sys.stderr)
        return 2
    try:
        if args.cmd == "socket":
            print(make_holder(den_dir()).sock)
            return 0
        den = Den()
        if args.cmd == "new":
            if args.dry_run:
                plan = plan_terminal(args.recipe, args.arg, cwd=args.cwd, title=args.title)
                if args.json:
                    print(json.dumps(plan, indent=1))
                else:
                    print(f"recipe   {plan['recipe']} {plan['arg'] or ''}".rstrip())
                    print(f"argv     {' '.join(plan['argv'])}")
                    print(f"cwd      {plan['cwd']}")
                    print(f"input    {'refused' if plan['read_only'] or plan['eval'] else 'allowed'}")
                    print(f"sha256   {plan['sha256']}")
                return 0
            t = den.new(args.recipe, args.arg, cwd=args.cwd, title=args.title,
                        confirm_sha256=args.confirm)
            print(json.dumps(t) if args.json else t["tid"])
            return 0
        if args.cmd == "ls":
            terms = [t for t in den.list() if args.all or t.get("state") == "live"]
            if args.json:
                print(json.dumps(terms, indent=1))
                return 0
            if not terms:
                print("no den terminals")
                return 0
            print(f"{'TID':<24} {'STATE':<7} {'RECIPE':<13} {'AGE':>5}  TITLE")
            for t in terms:
                print(f"{t['tid']:<24} {t.get('state', '?'):<7} "
                      f"{t.get('recipe', '?'):<13} {_age(t.get('created')):>5}  "
                      f"{t.get('title', '')}")
            return 0
        if args.cmd == "attach":
            argv = den.attach_argv(args.tid, read_only=args.read_only)
            env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
            if hasattr(den.holder, "attach_env"):
                env = den.holder.attach_env(env)
            os.execve(argv[0], argv, env)
        if args.cmd == "kill":
            t = den.kill(args.tid)
            print(f"{t['tid']} {t.get('state')}")
            return 0
        if args.cmd == "watch":
            try:
                for ev in den.watch(args.tids, duration=args.duration):
                    if args.json:
                        print(json.dumps(ev), flush=True)
                    elif ev["event"] == "state":
                        kind = f" ({ev['kind']})" if ev.get("kind") else ""
                        print(f"{ev['tid']} {ev['state']}{kind}", flush=True)
                    else:
                        print(f"{ev['tid']} attention {ev['source']}", flush=True)
            except KeyboardInterrupt:
                pass
            finally:
                den.holder.close()
            return 0
    except DenError as exc:
        print(f"den.sh: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    # den_spark, den_isolated, den_herdr and den_opencode `import den`: make
    # that this module, not a second copy, so their DenError is the one
    # main() catches (a refused spawn is a message and exit 1, never a
    # traceback) and their holders subclass these classes.
    sys.modules.setdefault("den", sys.modules[__name__])
    sys.exit(main())
