#!/usr/bin/env python3
"""beast-den M4: Spark enablement — memory budget, gates, shedder, scopes,
the tmux server's own unit, and the drain step.

Everything here is OFF unless the den is on (BEAST_DEN=true) AND the
setting that names it is on. `DEN_SPARK=true` is the one switch for a DGX
Spark: it turns on every control below at once; each has its own key to
override it. With every key unset nothing here changes what the den does.

Why (docs/BEAST_DEN.md §15). On a DGX Spark memguard kills a rank when
MemAvailable stays under 2.5 GiB for 4 s (scripts/backends/data/
recipe-engines.json, hardware.spark.memguard_floor_gib). The GB10 freezes
rather than OOM-killing when memory runs out. A den terminal is a process on
that same box, so the den must give memory back BEFORE memguard has to act:

    floor  = memguard_floor_gib (2.5)              memguard kills a rank below
    kill   = floor + 1.0 (3.5 GiB)                 SIGKILL every non-pinned terminal
    stop   = floor + 1.5 (4.0 GiB)                 SIGSTOP terminals one at a time,
                                                   agent-type first, newest first
    spawn  = floor + 2.0 (4.5 GiB, or               no new terminal below; stopped
             DEN_SPAWN_FLOOR_GIB when higher)      terminals resume above, after a hold

The pieces, each with its key:

  DEN_SHED         the shedder: samples MemAvailable every 0.25 s and acts on
                   the thresholds above. Runs inside beast-chat's den pump
                   (attach_shedder) or on its own (`den-spark.sh shed`). One
                   per host (flock on <den>/.shed.lock). Pinned terminals
                   (`den-spark.sh pin <tid>`) are never touched.
  DEN_SCOPES       each terminal's program runs in its own systemd --user
                   scope, `beast-den-<tid>.scope` in `beast-den.slice`, with
                   MemoryMax = DEN_MEM_MAX, MemoryHigh 90 % of it and no swap,
                   and oom_score_adj 1000 (the kernel's first choice, before
                   any model rank). Portable fallback: without systemd (macOS,
                   or no user bus) den-exec still sets oom_score_adj where
                   /proc exists, and the shedder signals the terminal's whole
                   process tree (ps), which works on macOS and Linux alike.
                   (The shedder and the spawn gate act only where the kernel
                   reports MemAvailable, i.e. Linux: macOS has none.)
  DEN_SERVER_UNIT  the den's tmux server starts in its own unit
                   (`systemd-run --user --scope --unit beast-den-tmux
                   --slice beast-den.slice`), never inside the stack's
                   `openbeast-stack` unit, so `./stop.sh` and a stack restart
                   leave the terminals alone. The unit has no Restart= and no
                   [Install]: it never starts at boot and is never respawned.
  DEN_BOOT_GATE    the server is started only when the box is ready: uptime
                   at least DEN_BOOT_GRACE_S (300), DEN_BOOT_READY_URL (if
                   set) answering 2xx, and MemAvailable at or above the spawn
                   gate. A refused start says why; nothing retries it.
  DEN_DRAIN        what a drain ends: `all` (every non-pinned live terminal),
                   `agents` (opencode and cli only) or `off`. Default `all`
                   with DEN_SPARK, else `off`. Called before `beast-spark
                   down` and every model switch, `engine.sh use`, and
                   `spark-os-update.sh apply --tier full` / `reboot` (those
                   two include pinned terminals: a reboot ends them anyway).
  DEN_MAX_AGENT_TERMINALS
                   at most this many live agent-type terminals (opencode,
                   cli). Unset = only DEN_MAX_TERMINALS applies. Spark: 1.

The memory budget: `den-spark.sh budget --low GIB [--drift GIB]` prints
DEN_MEM_MAX = lowest measured MemAvailable - floor - 1 GiB safety - drift,
the plan's formula. On the 1017 era spark-1's low of about 5.1 GiB gave 1.6
(about 0.5 after the WebUI's drift). The Spark default,
DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw), reads 4.66 GiB at
its worst measured point (about 1.2) and the owner accepts about 3.5 GiB free
per Spark for the 1214 family, which leaves the den NOTHING and sits on the
kill line (docs/BEAST_DEN.md §15). `budget` and `status` warn when a low (or
the reading now) is under the spawn gate: there the den would refuse every
terminal, and under the stop or kill line it would shed at idle.

Offline: nothing here uses the network. DEN_BOOT_READY_URL is meant for a
loopback URL (the dashboard's /api/slot); unset, the boot gate is uptime and
memory only.

Not a rescue channel: when a Spark's unified memory is exhausted the box
freezes, the shedder with it. The shedder exists to keep that from
happening, not to recover from it.

Stdlib only. Imported lazily by agents/den.py and agents/den_api.py, so a den
with every key here unset never loads it.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import den  # noqa: E402
import obconf  # noqa: E402

#: Used when recipe-engines.json cannot be read (one value: agents/den.py).
MEMGUARD_FLOOR_DEFAULT_GIB = den.MEMGUARD_FLOOR_DEFAULT_GIB
SPAWN_MARGIN_GIB = 2.0
STOP_MARGIN_GIB = 1.5
#: Fixed, never a setting: the kill line must stay at least 1 GiB above
#: memguard's floor, so the den gives memory back before memguard kills a
#: model rank (tests/test_den_spark.py pins it).
KILL_MARGIN_GIB = 1.0
SAFETY_GIB = 1.0
#: The shedder samples this often (seconds), like memguard.
SAMPLE_S = 0.25
#: At most one stop or resume per this many seconds: each one frees (or
#: takes) memory, so the next decision waits to see its effect.
STEP_S = 1.0
#: A SIGSTOP that reached nothing is tried again after this long. Longer
#: than a step: a mode S terminal can never be stopped, and each attempt is
#: an audit row and a push, so a once-a-step retry would flood both.
STOP_RETRY_S = 30.0
#: MemAvailable must stay at or above the spawn gate this long before a
#: stopped terminal is resumed.
RESUME_HOLD_S = 5.0
#: The tmux view of pane pids is refreshed at most this often by the shedder.
TERMS_REFRESH_S = 2.0
AGENT_RECIPES = den.AGENT_RECIPES        # one list: agents/den.py
DRAIN_MODES = ("all", "agents", "off")
SERVER_UNIT = "beast-den-tmux"
SLICE = "beast-den.slice"
BOOT_GRACE_DEFAULT_S = 300

RECIPE_ENGINES = den.RECIPE_ENGINES
UNIT_TEMPLATES = os.path.join(den.REPO_DIR, "scripts", "den", "systemd")


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def _bool(key: str, default: bool) -> bool:
    """scripts/lib/conf.sh _ob_bool's rule, through agents/obconf.py: empty
    -> `default`; a word that is not a boolean -> False with one warning.
    This used to return `default` for a typo, so `DEN_SHED=ture` on a
    DEN_SPARK host (default on) stayed ON with no word said, where the
    shell's parser reads every boolean key as off (review X11-4)."""
    return obconf.as_bool(den.conf_value(key), default, key)


def spark_mode() -> bool:
    """DEN_SPARK: the one switch that turns every M4 control on."""
    return _bool("DEN_SPARK", False)


def shed_enabled() -> bool:
    return den.enabled() and _bool("DEN_SHED", spark_mode())


def scopes_enabled() -> bool:
    return den.enabled() and _bool("DEN_SCOPES", spark_mode())


def server_unit_enabled() -> bool:
    return den.enabled() and _bool("DEN_SERVER_UNIT", spark_mode())


def boot_gate_enabled() -> bool:
    return den.enabled() and _bool("DEN_BOOT_GATE", spark_mode())


def drain_mode() -> str:
    raw = (den.conf_value("DEN_DRAIN") or "").strip().lower()
    if raw in DRAIN_MODES:
        return raw
    return "all" if spark_mode() else "off"


def _float_conf(key: str) -> float | None:
    raw = den.conf_value(key)
    if not raw:
        return None
    try:
        v = float(raw.split("#", 1)[0].strip())
    except ValueError:
        return None
    return v if v == v and v not in (float("inf"), float("-inf")) else None


def mem_max_gib() -> float | None:
    """DEN_MEM_MAX, the den's whole budget in GiB, or None (no budget)."""
    v = _float_conf("DEN_MEM_MAX")
    return v if v is not None and v > 0 else None


def max_agent_terminals() -> int | None:
    raw = den.conf_value("DEN_MAX_AGENT_TERMINALS")
    if not raw:
        return None
    try:
        return max(0, min(64, int(raw.split("#", 1)[0].strip())))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# The budget: floor and thresholds
# ---------------------------------------------------------------------------


#: memguard's floor from recipe-engines.json, else 2.5 (agents/den.py: the
#: one reader, shared with den_api's spawn gate).
memguard_floor_gib = den.memguard_floor_gib


@dataclass(frozen=True)
class Thresholds:
    floor: float
    spawn: float
    stop: float
    kill: float
    resume: float

    def as_dict(self) -> dict:
        return {"floor": self.floor, "spawn": self.spawn, "stop": self.stop,
                "kill": self.kill, "resume": self.resume}


def thresholds(floor: float | None = None) -> Thresholds:
    """The levels, all derived from memguard's floor.

    spawn: DEN_SPAWN_FLOOR_GIB, but never below floor + 2 (the rule
    den_api.spawn_floor_gib and conf.sh's lint apply too): a gate under the
    stop (floor + 1.5) or kill (floor + 1) line would start a terminal the
    next sample sheds. resume: at or above the spawn gate."""
    f = memguard_floor_gib() if floor is None else float(floor)
    conf = _float_conf("DEN_SPAWN_FLOOR_GIB")
    spawn = max(conf, f + SPAWN_MARGIN_GIB) if conf is not None else f + SPAWN_MARGIN_GIB
    resume = max(spawn, f + SPAWN_MARGIN_GIB)
    return Thresholds(f, round(spawn, 3), round(f + STOP_MARGIN_GIB, 3),
                      round(f + KILL_MARGIN_GIB, 3), round(resume, 3))


def budget_gib(lowest_available: float, *, floor: float | None = None,
               drift: float = 0.0, safety: float = SAFETY_GIB) -> float:
    """DEN_MEM_MAX by the plan's formula: lowest measured MemAvailable minus
    memguard's floor, a safety GiB and the WebUI's drift. Never negative."""
    f = memguard_floor_gib() if floor is None else float(floor)
    return max(0.0, round(float(lowest_available) - f - float(safety) - float(drift), 2))


# ---------------------------------------------------------------------------
# Reading MemAvailable
# ---------------------------------------------------------------------------


def meminfo_path() -> str:
    """/proc/meminfo, or OPENBEAST_DEN_MEMINFO (tests, and a drill with a
    synthetic file)."""
    return (os.environ.get("OPENBEAST_DEN_MEMINFO") or "").strip() or "/proc/meminfo"


def read_meminfo_gib(path: str | None = None) -> float | None:
    """MemAvailable in GiB from a meminfo file, or None."""
    try:
        with open(path or meminfo_path(), "r", encoding="ascii", errors="replace") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / (1024.0 * 1024.0)
    except (OSError, ValueError, IndexError):
        return None
    return None


def available_gib() -> float | None:
    """MemAvailable where the kernel reports one (Linux, or a test's meminfo
    file). None on macOS: it has no MemAvailable, and an estimate from
    vm_stat runs low on a busy Mac, so the shedder and the spawn gate stay
    Linux controls rather than freezing a laptop's terminals by mistake."""
    return read_meminfo_gib()


# ---------------------------------------------------------------------------
# Gates
# ---------------------------------------------------------------------------


def is_agent(recipe: str | None) -> bool:
    return recipe in AGENT_RECIPES


def spawn_refusal(recipe: str, live: list, *, avail: float | None = None,
                  th: Thresholds | None = None) -> str | None:
    """Why a new terminal of `recipe` may not start now, or None.

    `live` is the registry's live entries. The memory gate applies wherever
    MemAvailable is readable (Linux, or a test's meminfo file); the agent cap
    only when DEN_MAX_AGENT_TERMINALS is set."""
    th = th or thresholds()
    avail = read_meminfo_gib() if avail is None else avail
    if avail is not None and avail < th.spawn:
        return (f"not enough memory for a new terminal: {avail:.1f} GiB available, "
                f"the den needs {th.spawn:.1f} (memguard's {th.floor:.1f} GiB floor + "
                f"{th.spawn - th.floor:.1f})")
    cap = max_agent_terminals()
    if cap is not None and is_agent(recipe):
        n = sum(1 for t in live if is_agent(t.get("recipe")))
        if n >= cap:
            return (f"{n} agent terminal(s) are live (DEN_MAX_AGENT_TERMINALS={cap}); "
                    f"end one first")
    return None


def _uptime_s(path: str | None = None) -> float | None:
    """Seconds since boot: /proc/uptime (OPENBEAST_DEN_UPTIME for tests and
    drills), else macOS's kern.boottime."""
    forced = (os.environ.get("OPENBEAST_DEN_UPTIME") or "").strip()
    try:
        with open(path or forced or "/proc/uptime", "r", encoding="ascii") as fh:
            return float(fh.read().split()[0])
    except (OSError, ValueError, IndexError):
        pass
    if sys.platform == "darwin" and not forced and not path:
        try:
            out = subprocess.run(["sysctl", "-n", "kern.boottime"], capture_output=True,
                                 text=True, timeout=5).stdout
            m = re.search(r"sec = (\d+)", out)
            if m:
                return max(0.0, time.time() - int(m.group(1)))
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def _url_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        req = urllib.request.Request(url, method="GET")
        # A redirect is never followed: the gate names one URL.
        opener = urllib.request.build_opener(_NoRedirect)
        with opener.open(req, timeout=timeout) as r:
            return 200 <= r.status < 300
    except (urllib.error.URLError, OSError, ValueError):
        return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # noqa: D401
        return None


def boot_refusal(*, uptime_path: str | None = None, avail: float | None = None,
                 url_ok: Callable[[str], bool] = _url_ok,
                 th: Thresholds | None = None) -> str | None:
    """Why the den's tmux server may not start yet, or None.

    Only consulted when DEN_BOOT_GATE is on. A refusal is final for that
    request: nothing retries, nothing respawns. The operator asks again."""
    grace = BOOT_GRACE_DEFAULT_S
    raw = den.conf_value("DEN_BOOT_GRACE_S")
    if raw:
        with contextlib.suppress(ValueError):
            grace = max(0, min(86400, int(raw.split("#", 1)[0].strip())))
    up = _uptime_s(uptime_path)
    if grace and up is not None and up < grace:
        return (f"the host booted {int(up)} s ago; the den's server starts after "
                f"{grace} s (DEN_BOOT_GRACE_S), once the model has its memory")
    url = (den.conf_value("DEN_BOOT_READY_URL") or "").strip()
    if url:
        if not url.startswith(("http://", "https://")):
            return f"DEN_BOOT_READY_URL is not an http(s) URL: {url!r}"
        if not url_ok(url):
            return f"the stack is not ready yet ({url} did not answer 2xx)"
    th = th or thresholds()
    avail = read_meminfo_gib() if avail is None else avail
    if avail is not None and avail < th.spawn:
        return (f"not enough memory to start the den: {avail:.1f} GiB available, "
                f"{th.spawn:.1f} needed")
    return None


# ---------------------------------------------------------------------------
# Hooks for agents/den.py (lazy; every one is a no-op with its key off)
# ---------------------------------------------------------------------------


def _has_systemd_run() -> bool:
    return sys.platform.startswith("linux") and shutil.which("systemd-run") is not None


def server_env_extra() -> dict:
    """What the tmux server's environment needs beyond den.server_env() for
    systemd --user to be reachable from it (the per-terminal scopes, and the
    server's own unit): the user's runtime dir and bus. Neither is secret.
    Empty unless DEN_SCOPES or DEN_SERVER_UNIT is on."""
    out = {}
    for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"):
        v = (os.environ.get(k) or "").strip()
        if v:
            out[k] = v
    # Checked only when there is something to add: every tmux call builds
    # this environment, and the settings are read from openbeast.conf.
    if not out or not (scopes_enabled() or server_unit_enabled()):
        return {}
    return out


def server_start_prefix() -> list:
    """Called by TmuxHolder.start() before it starts a NEW server.

    Raises den.DenError when the boot gate refuses. Returns the argv prefix
    that puts the server in its own unit (DEN_SERVER_UNIT on Linux with
    systemd-run), else []."""
    if boot_gate_enabled():
        why = boot_refusal()
        if why:
            raise den.DenError(why)
    if server_unit_enabled() and _has_systemd_run():
        return ["systemd-run", "--user", "--scope", "--quiet", "--collect",
                f"--unit={SERVER_UNIT}", f"--slice={SLICE}", "--"]
    return []


def exec_env(plan: dict) -> dict:
    """The DEN_EXEC_* variables den-exec reads (and unsets) for one terminal.

    Empty with DEN_SCOPES off, so a terminal's start is exactly as before."""
    if not scopes_enabled():
        return {}
    kind = "agent" if is_agent(plan.get("recipe")) else (
        "watch" if str(plan.get("recipe", "")).startswith("watch-") else "shell")
    env = {"DEN_EXEC_SCOPE": "systemd", "DEN_EXEC_KIND": kind, "DEN_EXEC_OOM": "1000",
           "DEN_EXEC_SLICE": SLICE}
    mm = mem_max_gib()
    if mm:
        max_b = int(mm * 1024 ** 3)
        env["DEN_EXEC_MEM_MAX"] = str(max_b)
        env["DEN_EXEC_MEM_HIGH"] = str(int(max_b * 0.9))
    return env


def check_spawn(plan: dict, live: list) -> None:
    """Called by Den.new before a spawn. Raises den.DenError on a refusal."""
    why = spawn_refusal(plan.get("recipe", ""), live)
    if why:
        raise den.DenError(why)


# ---------------------------------------------------------------------------
# Pins
# ---------------------------------------------------------------------------


class Pins:
    """<den>/pins.json, 0600: terminals the shedder and drains never touch
    (a drain for a reboot or a full OS update still includes them)."""

    def __init__(self, ddir: str | None = None) -> None:
        self.dir = ddir or den.den_dir()
        self.path = os.path.join(self.dir, "pins.json")
        self.lock = os.path.join(self.dir, ".pins.lock")

    def all(self) -> set:
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            return {t for t in doc.get("pinned", []) if isinstance(t, str)
                    and den.TID_RE.match(t)}
        except (OSError, ValueError, AttributeError):
            return set()

    def set(self, tid: str, on: bool) -> set:
        if not den.TID_RE.match(tid or ""):
            raise den.DenError(f"invalid terminal id: {tid!r}")
        den.secure_dir(self.dir)
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            pins = self.all()
            (pins.add if on else pins.discard)(tid)
            den._atomic_write(self.path, json.dumps(
                {"version": 1, "pinned": sorted(pins)}).encode())
            return pins
        finally:
            os.close(fd)


# ---------------------------------------------------------------------------
# Signalling a terminal: its scope, else its process tree
# ---------------------------------------------------------------------------


def scope_unit(tid: str) -> str:
    return f"beast-den-{tid}.scope"


def process_tree(root: int, run=subprocess.run) -> list:
    """`root` and every descendant, from `ps` (Linux and macOS alike),
    deepest first. [root] when ps cannot be read."""
    try:
        out = run(["ps", "-A", "-o", "pid=", "-o", "ppid="], capture_output=True,
                  text=True, timeout=5, stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return [root]
    kids: dict = {}
    for line in (out or "").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            kids.setdefault(int(parts[1]), []).append(int(parts[0]))
    order, stack, seen = [], [root], set()
    while stack:
        p = stack.pop()
        if p in seen:
            continue
        seen.add(p)
        order.append(p)
        stack.extend(kids.get(p, []))
    return list(reversed(order))


class Signaller:
    """Sends a signal to everything one terminal runs.

    Its systemd scope first (`systemctl --user kill`: every process in the
    cgroup, a daemonised grandchild too); without one, the pane's process
    tree from `ps`. Never the tmux server, never the hub."""

    def __init__(self, *, run=subprocess.run, kill=os.kill,
                 use_scopes: bool | None = None) -> None:
        self.run = run
        self.kill = kill
        self.use_scopes = scopes_enabled() if use_scopes is None else use_scopes

    def signal(self, tid: str, pid: int | None, sig: int) -> str:
        if self.use_scopes and shutil.which("systemctl"):
            try:
                cp = self.run(["systemctl", "--user", "kill",
                               f"--signal={signal.Signals(sig).name}",
                               scope_unit(tid)], capture_output=True, timeout=10,
                              stdin=subprocess.DEVNULL)
                if cp.returncode == 0:
                    return "scope"
            except (OSError, subprocess.SubprocessError):
                pass
        if not pid or pid <= 1:
            return "none"
        sent = False
        for p in process_tree(pid, self.run):
            if p <= 1 or p == os.getpid():
                continue
            try:
                self.kill(p, sig)
                sent = True
            except (ProcessLookupError, PermissionError):
                continue
        return "tree" if sent else "none"


# ---------------------------------------------------------------------------
# The shedder
# ---------------------------------------------------------------------------


@dataclass
class Action:
    action: str        # "stop" | "kill" | "resume"
    tid: str
    avail: float
    level: str         # "stop" | "kill" | "recovered"
    how: str = ""      # "scope" | "tree" | "holder" | "none" (failed) | "dry-run"

    def as_dict(self) -> dict:
        return {"action": self.action, "tid": self.tid, "avail_gib": round(self.avail, 2),
                "level": self.level, "how": self.how}


def shed_order(terms: list, pinned: set) -> list:
    """Agent-type terminals first, then the rest; newest first in each.
    Pinned ones are left out."""
    cand = [t for t in terms if t.get("state") == "live" and t.get("tid") not in pinned]
    # Two stable sorts: newest first by `created` (an ISO stamp; the tid
    # breaks a tie the same way every time), then agents before the rest.
    cand.sort(key=lambda t: (str(t.get("created") or ""), str(t.get("tid"))), reverse=True)
    cand.sort(key=lambda t: 0 if is_agent(t.get("recipe")) else 1)
    return cand


class Shedder:
    """The decision loop, pure apart from what it is handed.

    `read_mem()` -> GiB or None; `terms()` -> registry entries; `pid_of(tid)`
    -> the pane's pid; `signaller.signal(tid, pid, sig)`; `clock()` ->
    monotonic seconds; `pins()` -> set of pinned tids; `on_action(Action)`
    for the audit and the push. tick() is one sample."""

    def __init__(self, *, read_mem, terms, pid_of, signaller, clock=time.monotonic,
                 pins=lambda: set(), on_action=None, th: Thresholds | None = None,
                 step_s: float = STEP_S, resume_hold_s: float = RESUME_HOLD_S,
                 dry_run: bool = False, hard_kill=None,
                 state_path: str | None = None,
                 stop_retry_s: float = STOP_RETRY_S) -> None:
        self.read_mem = read_mem
        self.terms = terms
        self.pid_of = pid_of
        self.signaller = signaller
        self.clock = clock
        self.pins = pins
        self.on_action = on_action
        self.th = th or thresholds()
        self.step_s = step_s
        self.stop_retry_s = stop_retry_s
        self.resume_hold_s = resume_hold_s
        self.dry_run = dry_run
        #: tid -> bool, the kill level's fallback when no signal reached the
        #: terminal (TermSource.kill: through the holder).
        self.hard_kill = hard_kill
        self.stopped: list = []          # tids, in the order they were stopped
        self.killed: set = set()
        #: tid -> clock of a SIGSTOP that reached nothing (a pid briefly
        #: unreadable from tmux, a mode S terminal). The stop level moves on
        #: to the next terminal in the same step (a failed signal freed
        #: nothing, so there is no effect to wait for) and tries this one
        #: again after stop_retry_s; memory back at the resume line forgets
        #: them all. The kill level still ends them.
        self.unstoppable: dict = {}
        #: tid -> clock of a kill that reached nothing: retried once a step.
        self._kill_failed: dict = {}
        #: The stopped tids on disk (<den>/shed-stopped.json): a shedder that
        #: died without resuming them hands them to the next one, which
        #: resumes them by the usual rule.
        self.state_path = state_path
        self.adopt()
        self._last_step = float("-inf")
        self._recovered_since: float | None = None
        self.last_avail: float | None = None

    def _act(self, action: str, tid: str, avail: float, level: str, sig: int) -> Action:
        how = "dry-run"
        if not self.dry_run:
            how = self.signaller.signal(tid, self.pid_of(tid), sig)
            if how == "none" and action == "kill" and self.hard_kill is not None:
                with contextlib.suppress(Exception):
                    if self.hard_kill(tid):
                        how = "holder"
        a = Action(action, tid, avail, level, how)
        if self.on_action is not None:
            with contextlib.suppress(Exception):
                self.on_action(a)
        return a

    def adopt(self) -> None:
        """Take over what an earlier shedder left stopped (on disk)."""
        if self.state_path and not self.dry_run:
            for tid in load_stopped(self.state_path):
                if tid not in self.stopped:
                    self.stopped.append(tid)

    def _save(self) -> None:
        if self.state_path and not self.dry_run:
            save_stopped(self.state_path, self.stopped)

    def release(self) -> list:
        """SIGCONT every terminal this shedder stopped: it is going away and
        nothing else would ever resume them."""
        out = []
        while self.stopped:
            tid = self.stopped.pop()
            out.append(self._act("resume", tid, self.last_avail or 0.0, "release",
                                 signal.SIGCONT))
        self._save()
        return out

    def tick(self) -> list:
        before = list(self.stopped)
        try:
            return self._tick()
        finally:
            if self.stopped != before:
                self._save()

    def _tick(self) -> list:
        avail = self.read_mem()
        self.last_avail = avail
        if avail is None:
            return []
        now = self.clock()
        terms = self.terms() or []
        live = {t.get("tid") for t in terms if t.get("state") == "live"}
        # Forget terminals that ended (killed, exited, drained).
        self.stopped = [t for t in self.stopped if t in live]
        self.killed &= live
        self.unstoppable = {k: v for k, v in self.unstoppable.items() if k in live}
        self._kill_failed = {k: v for k, v in self._kill_failed.items() if k in live}
        pinned = self.pins() or set()
        order = [t for t in shed_order(terms, pinned) if t["tid"] not in self.killed]
        out: list = []
        if avail <= self.th.kill:
            # floor + 1 GiB: every non-pinned terminal goes, in one sample.
            self._recovered_since = None
            for t in order:
                tid = t["tid"]
                if now - self._kill_failed.get(tid, float("-inf")) < self.step_s:
                    continue
                a = self._act("kill", tid, avail, "kill", signal.SIGKILL)
                out.append(a)
                if a.how == "none":
                    self._kill_failed[tid] = now  # nothing reached it: retried next step
                    continue
                self._kill_failed.pop(tid, None)
                self.killed.add(tid)
                if tid in self.stopped:
                    self.stopped.remove(tid)
            if out:
                self._last_step = now
            return out
        if avail <= self.th.stop:
            # floor + 1.5 GiB: one more terminal frozen per step, agents and
            # the newest first, until memory stops falling below the line.
            self._recovered_since = None
            if now - self._last_step >= self.step_s:
                for t in order:
                    tid = t["tid"]
                    if tid in self.stopped or \
                            now - self.unstoppable.get(tid, float("-inf")) < self.stop_retry_s:
                        continue
                    a = self._act("stop", tid, avail, "stop", signal.SIGSTOP)
                    out.append(a)
                    self._last_step = now
                    if a.how == "none":
                        self.unstoppable[tid] = now   # retried later; try the next one now
                        continue
                    self.unstoppable.pop(tid, None)
                    self.stopped.append(tid)
                    break
            return out
        if avail >= self.th.resume:
            self.unstoppable.clear()          # recovered: a later stop tries them all
        if avail >= self.th.resume and self.stopped:
            if self._recovered_since is None:
                self._recovered_since = now
            if now - self._recovered_since >= self.resume_hold_s and \
                    now - self._last_step >= self.step_s:
                # The last one stopped (the lightest) comes back first.
                tid = self.stopped.pop()
                out.append(self._act("resume", tid, avail, "recovered", signal.SIGCONT))
                self._last_step = now
            return out
        if avail < self.th.resume:
            # Between the stop line and the resume line: hold what is stopped.
            self._recovered_since = None
        return out


class TermSource:
    """Registry entries and pane pids for the shedder, cached so a 0.25 s
    loop never runs tmux four times a second."""

    def __init__(self, ddir: str | None = None, holder=None, clock=time.monotonic,
                 refresh_s: float = TERMS_REFRESH_S) -> None:
        self.dir = ddir or den.den_dir()
        self.registry = den.Registry(self.dir)
        self._holder = holder
        self.clock = clock
        self.refresh_s = refresh_s
        self._terms: list = []
        self._at = float("-inf")

    @property
    def holder(self):
        if self._holder is None:
            # The holder this host's mode and backend use (mode S's tmux
            # behind sudo, herdr-core): a plain TmuxHolder there sees no
            # server, so every pid is None and nothing is ever signalled.
            self._holder = den.make_holder(self.dir)
        return self._holder

    def kill(self, tid: str) -> bool:
        """End a terminal through its holder (tmux kill-session through
        den-tmux, herdr's terminal.kill): the kill level's fallback where the
        shedder cannot signal the processes itself (mode S runs them as
        another user behind a root-owned sudo)."""
        try:
            holder = self.holder
            entry = next((t for t in self._terms if t.get("tid") == tid), None) or {}
            if entry.get("holder") and entry["holder"] != holder.name:
                holder = den.holder_for(entry["holder"], self.dir)   # pre-switch terminal
            return bool(holder.kill(tid))
        except (OSError, den.DenError):
            return False

    def terms(self) -> list:
        now = self.clock()
        if now - self._at >= self.refresh_s:
            with contextlib.suppress(OSError, den.DenError):
                self._terms = self.registry.all()
            self._at = now
        return self._terms

    def pid_of(self, tid: str) -> int | None:
        with contextlib.suppress(OSError, den.DenError):
            info = self.holder.terminals().get(tid)
            return info.pid if info else None
        return None


STOPPED_FILE = "shed-stopped.json"


def load_stopped(path: str) -> list:
    """The tids a shedder left SIGSTOPped, oldest first; [] when none."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    tids = data.get("stopped") if isinstance(data, dict) else None
    return [t for t in tids if isinstance(t, str) and den.TID_RE.match(t)] \
        if isinstance(tids, list) else []


def save_stopped(path: str, tids: list) -> None:
    with contextlib.suppress(OSError, den.DenError):
        den.secure_dir(os.path.dirname(path))
        den._atomic_write(path, json.dumps({"version": 1, "stopped": list(tids)}).encode())


def _audit_row(run_dir: str, who: str, term: str | None, outcome: str,
               extra: dict | None = None) -> None:
    """One line in <run>/den-audit.jsonl, in den_api's schema (ts, login,
    device, verified, peer, route, term, outcome, ms, then the extras), and
    through the den's one writer (den.write_audit: 0600, rotated at
    AUDIT_MAX_BYTES). `who` is the actor, 'den-shed' or 'den-drain': it is
    the login, the device and the route, so a reader filtering on any of
    them finds the rows an operator needs after a memory event."""
    row = {"login": who, "device": who, "verified": True, "peer": None,
           "route": who, "term": term, "outcome": outcome, "ms": 0}
    for k, v in (extra or {}).items():
        row.setdefault(k, v)
    den.write_audit(row, path=den.audit_path(run_dir))


class ShedThread:
    """The shedder's loop, one per host: it holds <den>/.shed.lock while it
    runs, so beast-chat's pump and a standalone `den-spark.sh shed` never
    both act."""

    def __init__(self, shedder: Shedder, ddir: str, *, sample_s: float = SAMPLE_S) -> None:
        self.shedder = shedder
        self.dir = ddir
        self.sample_s = sample_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._fd: int | None = None
        self.problem = ""

    def _lock(self) -> bool:
        if self._fd is not None:
            return True
        try:
            den.secure_dir(self.dir)
            fd = os.open(os.path.join(self.dir, ".shed.lock"), os.O_RDWR | os.O_CREAT, 0o600)
        except (OSError, den.DenError):
            return False
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        self._fd = fd
        with contextlib.suppress(Exception):
            self.shedder.adopt()        # the last holder's stopped terminals
        return True

    def run(self, duration: float | None = None) -> None:
        deadline = None if duration is None else time.monotonic() + duration
        try:
            while not self._stop.is_set():
                if deadline is not None and time.monotonic() >= deadline:
                    break
                if self._lock():
                    try:
                        self.shedder.tick()
                    except Exception as exc:            # noqa: BLE001  never dies
                        self.problem = f"{type(exc).__name__}: {exc}"
                self._stop.wait(self.sample_s if self._fd is not None else 5.0)
        finally:
            # Leaving (beast-chat stops, --for ends, SIGTERM): whatever this
            # shedder froze is resumed while it still holds the lock, so a
            # terminal is never left stopped with nobody to resume it.
            if self._fd is not None:
                with contextlib.suppress(Exception):
                    self.shedder.release()
            self._unlock()

    def _unlock(self) -> None:
        fd, self._fd = self._fd, None
        if fd is not None:
            with contextlib.suppress(OSError):
                os.close(fd)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self.run, name="den-shed", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t is not None:
            t.join(timeout=5)

    @property
    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()


def make_shedder(ddir: str | None = None, *, on_action=None, dry_run: bool = False,
                 holder=None) -> Shedder:
    ddir = ddir or den.den_dir()
    src = TermSource(ddir, holder=holder)
    pins = Pins(ddir)
    run_dir = den.run_dir()

    def _record(a: Action) -> None:
        # "none": no signal reached the terminal; a failure, never "done".
        _audit_row(run_dir, "den-shed", a.tid,
                   "failed" if a.how == "none" else "ok", a.as_dict())
        if a.action == "kill" and a.how != "none":
            with contextlib.suppress(OSError, den.DenError):
                with den.Registry(ddir).edit() as terms:
                    for e in terms:
                        if e.get("tid") == a.tid:
                            e["shed"] = {"action": "kill", "avail_gib": round(a.avail, 2)}
        if on_action is not None:
            on_action(a)

    return Shedder(read_mem=available_gib,
                   terms=src.terms, pid_of=src.pid_of, signaller=Signaller(),
                   pins=pins.all, on_action=_record, dry_run=dry_run,
                   hard_kill=src.kill, state_path=os.path.join(ddir, STOPPED_FILE))


def attach_shedder(api) -> None:
    """den_api.DenApi.start() calls this: with DEN_SHED on, the shedder runs
    beside the pump and pushes (id-only) on every action."""
    if getattr(api, "_den_shed", None) is not None or not shed_enabled():
        return
    if getattr(api, "den", None) is None:
        return

    def push(a: Action) -> None:
        with contextlib.suppress(Exception):
            what = a.action if a.how != "none" else f"{a.action} FAILED"
            api._send(f"den {api._role()} {a.tid[-8:]} shed {what}",
                      f"den terminal {a.tid[-8:]}: {what} at "
                      f"{a.avail:.1f} GiB available (memory shedder)",
                      api._link(a.tid))

    # Its own holder object: the pump's holder keeps state its reader
    # thread uses, and the shedder only ever lists panes.
    t = ShedThread(make_shedder(api.ddir, on_action=push), api.ddir)
    api._den_shed = t
    t.start()


def detach_shedder(api) -> None:
    t = getattr(api, "_den_shed", None)
    if t is not None:
        t.stop()
        api._den_shed = None


# ---------------------------------------------------------------------------
# Drain
# ---------------------------------------------------------------------------


def _opencode_service_drain(dry_run: bool, run=subprocess.run) -> str | None:
    """Stop beast-den-opencode.service when it runs (Linux user unit).
    Returns its name when it was (or would be) stopped."""
    unit = "beast-den-opencode.service"
    if not shutil.which("systemctl"):
        return None
    try:
        cp = run(["systemctl", "--user", "is-active", "--quiet", unit],
                 capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
        if cp.returncode != 0:
            return None
        if not dry_run:
            stopped = run(["systemctl", "--user", "stop", unit], capture_output=True, timeout=60,
                stdin=subprocess.DEVNULL)
            if stopped.returncode:
                return None
            state = run(["systemctl", "--user", "is-active", "--quiet", unit],
                        capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
            if state.returncode != 3:
                return None
    except (OSError, subprocess.SubprocessError):
        return None
    return unit


def drain(reason: str, *, include_pinned: bool = False, mode: str | None = None,
          dry_run: bool = False, d: "den.Den | None" = None) -> dict:
    """End den terminals before a model switch, `beast-spark down` or an OS
    update. Never starts a tmux server; a host with no den, or the den off,
    drains nothing and says so.

    Returns {"mode", "reason", "drained": [tid], "kept": [tid], "skipped": str|None}."""
    reason = den._plain_title(reason)[:80] or "drain"
    out = {"mode": mode, "reason": reason, "drained": [], "kept": [], "skipped": None}
    if not den.enabled():
        out["skipped"] = "beast-den is off"
        return out
    mode = mode or drain_mode()
    out["mode"] = mode
    if mode not in DRAIN_MODES:
        out["skipped"] = f"DEN_DRAIN={mode!r} is not one of {', '.join(DRAIN_MODES)}"
        return out
    if mode == "off":
        out["skipped"] = "DEN_DRAIN=off"
        return out
    try:
        d = d or den.Den()
        live = [t for t in d.list() if t.get("state") == "live"]
    except den.DenError as exc:
        out["skipped"] = f"no den to drain ({exc})"
        return out
    pinned = Pins(d.dir).all()
    frozen = set(load_stopped(os.path.join(d.dir, STOPPED_FILE)))
    for t in live:
        tid = t["tid"]
        if (tid in pinned and not include_pinned) or \
                (mode == "agents" and not is_agent(t.get("recipe"))):
            out["kept"].append(tid)
            continue
        if not dry_run:
            if tid in frozen:
                # A SIGSTOPped program never handles the hangup tmux sends.
                with contextlib.suppress(Exception):
                    info = d.holder.terminals().get(tid)
                    Signaller().signal(tid, info.pid if info else None, signal.SIGCONT)
            try:
                d.kill(tid)
            except den.DenError:
                out["kept"].append(tid)
                continue
            with contextlib.suppress(OSError, den.DenError):
                with d.registry.edit() as terms:
                    for e in terms:
                        if e.get("tid") == tid:
                            e["drained"] = reason
        out["drained"].append(tid)
    # OpenCode's service mode (M5) is a user unit, not a registry terminal:
    # it is an agent, so every drain but `off` stops it too.
    oc = _opencode_service_drain(dry_run)
    if oc:
        out["drained"].append(oc)
    if not dry_run and (out["drained"] or out["kept"]):
        _audit_row(den.run_dir(), "den-drain", None, "ok", {
            "reason": reason, "mode": mode, "drained": len(out["drained"]),
            "kept": len(out["kept"])})
    return out


# ---------------------------------------------------------------------------
# systemd unit templates
# ---------------------------------------------------------------------------


UNIT_FILES = ("beast-den.slice", "beast-den-tmux.service", "beast-den-shed.service")


def render_units(*, python: str | None = None, mem_max: float | None = None,
                 templates: str = UNIT_TEMPLATES) -> dict:
    """{filename: text} for the den's three user units, with @REPO@, @PY@
    and the slice's memory limits filled in. Nothing is written or enabled."""
    mm = mem_max_gib() if mem_max is None else mem_max
    if mm:
        mem = f"MemoryHigh={int(mm * 1024 ** 3 * 0.9)}\nMemoryMax={int(mm * 1024 ** 3)}"
    else:
        mem = "# MemoryMax: set DEN_MEM_MAX (den-spark.sh budget) and render again"
    subst = {"@REPO@": den.REPO_DIR, "@PY@": python or sys.executable or "/usr/bin/python3",
             "@MEMORY@": mem}
    out = {}
    for name in UNIT_FILES:
        with open(os.path.join(templates, name + ".in"), "r", encoding="utf-8") as fh:
            text = fh.read()
        for k, v in subst.items():
            text = text.replace(k, v)
        out[name] = text
    return out


def install_units(target: str, **kw) -> list:
    """Write the rendered units into `target` (0644), nothing else: no
    daemon-reload, no enable, no start. Returns the paths written."""
    os.makedirs(target, exist_ok=True)
    written = []
    for name, text in render_units(**kw).items():
        p = os.path.join(target, name)
        den._atomic_write(p, text.encode())
        os.chmod(p, 0o644)
        written.append(p)
    return written


# ---------------------------------------------------------------------------
# CLI (scripts/den-spark.sh)
# ---------------------------------------------------------------------------


def headroom_warnings(avail: float | None, th: Thresholds | None = None,
                      *, what: str = "MemAvailable now") -> list:
    """What a MemAvailable reading means for the den, as warnings: [] when
    it is at or above the spawn gate (or unknown). Under the gate no new
    terminal starts; at or under the stop or kill line the shedder would
    freeze or kill terminals with no load at all, i.e. this host's serve
    leaves the den no headroom (the 1214 family's accepted 3.5 GiB floor
    is exactly the kill line)."""
    if avail is None:
        return []
    th = th or thresholds()
    a = round(float(avail), 2)
    if a <= th.kill:
        return [f"{what} {a} GiB is at or under the shedder's kill line ({th.kill}): "
                "with the shedder on, every non-pinned den terminal is SIGKILLed; "
                "keep the den off on this host, or shells only with DEN_SHED off"]
    if a <= th.stop:
        return [f"{what} {a} GiB is at or under the shedder's stop line ({th.stop}): "
                "the shedder would freeze den terminals at idle"]
    if a < th.spawn:
        return [f"{what} {a} GiB is under the spawn gate ({th.spawn}): "
                "no new den terminal can start"]
    return []


def status() -> dict:
    th = thresholds()
    avail = available_gib()
    return {"warnings": headroom_warnings(avail, th), "enabled": den.enabled(), "spark": spark_mode(), "shed": shed_enabled(),
            "scopes": scopes_enabled(), "server_unit": server_unit_enabled(),
            "boot_gate": boot_gate_enabled(), "drain": drain_mode(),
            "mem_max_gib": mem_max_gib(), "max_agent_terminals": max_agent_terminals(),
            "thresholds": th.as_dict(),
            "mem_available_gib": None if avail is None else round(avail, 2),
            "pinned": sorted(Pins().all()) if den.enabled() else []}


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="den-spark.sh", description=(
        "beast-den M4 on this host: the memory budget, gates, shedder, drain, "
        "pins and the den's systemd units. Off unless BEAST_DEN=true."))
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status", help="settings, thresholds and MemAvailable")
    s.add_argument("--json", action="store_true")
    b = sub.add_parser("budget", help="DEN_MEM_MAX from a measured MemAvailable low")
    b.add_argument("--low", type=float, required=True, metavar="GIB",
                   help="the lowest MemAvailable measured while serving")
    b.add_argument("--drift", type=float, default=0.0, metavar="GIB",
                   help="the WebUI's drift allowance")
    g = sub.add_parser("gate", help="would a new terminal start now?")
    g.add_argument("recipe", nargs="?", default="shell")
    sub.add_parser("boot-gate", help="may the den's tmux server start now? (exit 0 = yes)")
    sub.add_parser("server-start", help="start the den's tmux server (the unit's ExecStart)")
    sh = sub.add_parser("shed", help="run the memory shedder in the foreground")
    sh.add_argument("--once", action="store_true", help="one sample, then exit")
    sh.add_argument("--for", dest="duration", type=float, metavar="SECONDS")
    sh.add_argument("--dry-run", action="store_true", help="decide and print, never signal")
    dr = sub.add_parser("drain", help="end den terminals before maintenance")
    dr.add_argument("--reason", default="drain")
    dr.add_argument("--include-pinned", action="store_true")
    dr.add_argument("--mode", choices=DRAIN_MODES)
    dr.add_argument("--dry-run", action="store_true")
    dr.add_argument("--hook", action="store_true",
                    help="called from another script: never fail, quiet when off")
    dr.add_argument("--json", action="store_true")
    for name in ("pin", "unpin"):
        x = sub.add_parser(name, help=f"{name} a terminal (the shedder and drains skip pinned ones)")
        x.add_argument("tid")
    sub.add_parser("pins", help="list pinned terminals")
    u = sub.add_parser("units", help="print (or --install) the den's systemd user units")
    u.add_argument("--install", metavar="DIR", help="write them into DIR; never enables them")
    return p


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    if args.cmd == "drain" and args.hook:
        # A hook in beast-spark / engine.sh / spark-os-update: never fails
        # the caller, prints one line only when it did something.
        try:
            r = drain(args.reason, include_pinned=args.include_pinned, mode=args.mode)
        except Exception as exc:                      # noqa: BLE001
            print(f"[den] drain failed ({type(exc).__name__}: {exc}); continuing",
                  file=sys.stderr)
            return 0
        if r["drained"] or r["kept"]:
            print(f"[den] drain ({r['reason']}, DEN_DRAIN={r['mode']}): ended "
                  f"{len(r['drained'])}, kept {len(r['kept'])}", file=sys.stderr)
        return 0
    if args.cmd == "budget":
        th = thresholds()
        v = budget_gib(args.low, drift=args.drift)
        print(f"DEN_MEM_MAX={v}")
        print(f"# = {args.low} (lowest MemAvailable) - {th.floor} (memguard floor) "
              f"- {SAFETY_GIB} (safety) - {args.drift} (drift)", file=sys.stderr)
        for w in headroom_warnings(args.low, th, what="the measured low"):
            print(f"WARNING: {w}", file=sys.stderr)
        return 0
    if not den.enabled():
        print("beast-den is off (BEAST_DEN=false). Set BEAST_DEN=true in "
              "openbeast.conf to use it.", file=sys.stderr)
        return 3
    if os.geteuid() == 0:
        print("den-spark.sh: refusing to run as root; the den runs as the operator.",
              file=sys.stderr)
        return 2
    try:
        if args.cmd == "status":
            st = status()
            if args.json:
                print(json.dumps(st, indent=1))
            else:
                for k, v in st.items():
                    if k != "warnings":
                        print(f"{k:<20} {v}")
                for w in st["warnings"]:
                    print(f"WARNING: {w}")
            return 0
        if args.cmd == "gate":
            live = [t for t in den.Registry().all() if t.get("state") == "live"]
            why = spawn_refusal(args.recipe, live)
            print(why or "ok")
            return 1 if why else 0
        if args.cmd == "boot-gate":
            why = boot_refusal()
            print(why or "ok", file=sys.stderr if why else sys.stdout)
            return 1 if why else 0
        if args.cmd == "server-start":
            # The unit's ExecStart: it is already in the unit, so no prefix
            # and no second boot gate (ExecStartPre ran it).
            ep = den.TmuxHolder().start(unit=False)
            print(ep)
            return 0
        if args.cmd == "shed":
            sh = make_shedder(dry_run=args.dry_run,
                              on_action=lambda a: print(json.dumps(a.as_dict()), flush=True))
            if args.once:
                sh.tick()
                return 0
            t = ShedThread(sh, den.den_dir())
            # SIGTERM (systemctl stop) ends the loop the same way --for does,
            # so the stopped terminals are resumed on the way out.
            signal.signal(signal.SIGTERM, lambda *_: t._stop.set())
            try:
                t.run(args.duration)
            except KeyboardInterrupt:
                pass
            return 0
        if args.cmd == "drain":
            r = drain(args.reason, include_pinned=args.include_pinned, mode=args.mode,
                      dry_run=args.dry_run)
            if args.json:
                print(json.dumps(r, indent=1))
            else:
                if r["skipped"]:
                    print(f"nothing drained: {r['skipped']}")
                for tid in r["drained"]:
                    print(f"{tid} {'would end' if args.dry_run else 'ended'}")
                for tid in r["kept"]:
                    print(f"{tid} kept")
            return 0
        if args.cmd in ("pin", "unpin"):
            Pins().set(args.tid, args.cmd == "pin")
            print(f"{args.tid} {args.cmd}ned")
            return 0
        if args.cmd == "pins":
            for tid in sorted(Pins().all()):
                print(tid)
            return 0
        if args.cmd == "units":
            if args.install:
                for pth in install_units(args.install):
                    print(pth)
                print("written only: nothing enabled or started (docs/BEAST_DEN.md §15)",
                      file=sys.stderr)
            else:
                for name, text in render_units().items():
                    print(f"# ---- {name}\n{text}")
            return 0
    except den.DenError as exc:
        print(f"den-spark.sh: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
