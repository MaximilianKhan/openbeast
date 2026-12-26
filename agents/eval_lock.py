#!/usr/bin/env python3
"""The eval-arm interlock marker: `eval-arm.lock` (owner decision D8).

While an eval arm runs, `evals/profile.py` and `evals/campaign.py` hold this
marker; beast-den reads it and refuses what could contaminate the arm
(agent-type terminals, and input to every den terminal), and doctor shows it.

Where it lives (both are written, both are read):

  <run>/eval-arm.lock        <run> = $OPENBEAST_RUN_DIR, else <repo>/.run of
                             the checkout the eval runs from. The path
                             docs/BEAST_DEN.md names.
  <state>/eval-arm.lock      <state> = $XDG_STATE_HOME/openbeast, else
                             ~/.local/state/openbeast. Host-wide for this
                             account: an arm that runs from a clone (the
                             eval-checkout rule) is still seen by the den of
                             the live checkout.

`OPENBEAST_EVAL_LOCK` overrides both with a colon-separated list of paths
(tests point it at a temp file); `OPENBEAST_EVAL_LOCK=off` writes nothing
(the den then sees only a hand-written lock and the environment markers).

The file is JSON, `{"v": 1, "holders": [...]}`, one record per live eval
process: pid, the process start time (so a reused pid is not mistaken for
the eval), the tool, a short detail, and when. Several evals may hold it at
once; it is rewritten atomically under an flock on a sibling
`.eval-arm.lock.flock` and removed when the last holder leaves.

Removal on exit: normal return, exceptions, atexit, and SIGTERM / SIGINT /
SIGHUP (the handler releases, then hands the signal to whatever handler was
there before, so run_eval's reaper still runs). Waiting for the sibling
flock gives up after FLOCK_TIMEOUT_S: a stuck process holding it can never
block a campaign start (the hold is then a warning, as for any write error).
A holder record with a pid <= 0 is never alive.

SCOPE: the marker is HOST-LOCAL. It lives on the host the eval process runs
on, and only that host's den reads it. An arm driven from the Mac against
the Sparks' gate holds the Mac's marker; spark-1's den never sees it
(docs/BEAST_DEN.md §14 and docs/TODO.md: publishing it to the target host). SIGKILL cannot be caught:
that is what the stale check is for. A holder whose pid is gone, or whose
pid now belongs to a process started at another time, is stale; a lock with
only stale holders is reported as stale and IGNORED by the den, and the next
eval to start prunes it.

A file that is not this JSON (an empty file someone `touch`ed, say) counts
as a LIVE lock, held by hand: fail closed. Remove it by hand.

Stdlib only; safe to import from evals/ and agents/ alike. Never raises out
of `hold()` into the eval: a lock it cannot write is a warning, never a
reason to stop a measured run.
"""

from __future__ import annotations

import atexit
import contextlib
import datetime
import fcntl
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time

LOCK_NAME = "eval-arm.lock"
#: Process-env markers of an eval run (evals/run_eval.py sets them in every
#: task's environment). The ONE copy: beast-den's interlock (den_api),
#: Continue (chat_continue) and the instinct client all import it from here,
#: so they never disagree about what an eval is. This module is outside the
#: era hash, so changing the tuple never rolls the era.
EVAL_MARKERS = ("OPENBEAST_EVAL", "OPENBEAST_TASK_PATHS")
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SIGNALS = tuple(s for s in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGINT", None),
                             getattr(signal, "SIGHUP", None)) if s is not None)


def _state_dir() -> str:
    base = (os.environ.get("XDG_STATE_HOME") or "").strip() or \
        os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "openbeast")


def lock_paths(run_dir: str | None = None, *, for_write: bool = True) -> list:
    """The marker paths, in order. [] for writing when it is turned off
    (`OPENBEAST_EVAL_LOCK=off`); reading then still looks at the default
    paths, so a hand-written lock keeps counting."""
    forced = (os.environ.get("OPENBEAST_EVAL_LOCK") or "").strip()
    if forced and forced.lower() in ("off", "0", "false", "no"):
        if for_write:
            return []
        forced = ""
    if forced:
        return [p for p in forced.split(":") if p]
    run = run_dir or (os.environ.get("OPENBEAST_RUN_DIR") or "").strip() or \
        os.path.join(_REPO, ".run")
    out = [os.path.join(run, LOCK_NAME), os.path.join(_state_dir(), LOCK_NAME)]
    seen, uniq = set(), []
    for p in out:
        rp = os.path.realpath(p)
        if rp not in seen:
            seen.add(rp)
            uniq.append(p)
    return uniq


# ---------------------------------------------------------------------------
# Process identity (pid + start time, so a reused pid is not the eval)
# ---------------------------------------------------------------------------


def _boot_id() -> str | None:
    try:
        with open("/proc/sys/kernel/random/boot_id") as fh:
            return fh.read().strip() or None
    except OSError:
        return None


def proc_start(pid: int) -> str | None:
    """An opaque token for when `pid` started, or None if unknown."""
    try:
        with open(f"/proc/{int(pid)}/stat") as fh:
            stat = fh.read()
        # comm may hold spaces or parens: the fields after the LAST ')'.
        fields = stat.rsplit(")", 1)[1].split()
        return f"{_boot_id() or '-'}:{fields[19]}"
    except (OSError, IndexError, ValueError):
        pass
    if sys.platform.startswith("linux"):
        return None
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(int(pid))],
                             capture_output=True, text=True, timeout=5,
                             stdin=subprocess.DEVNULL, env={"LC_ALL": "C", "PATH": "/bin:/usr/bin"})
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    tok = " ".join(out.stdout.split())
    return tok or None


def pid_alive(pid) -> bool:
    """A positive pid that names a running process. 0 and negatives are
    never a holder: os.kill(0, 0) and os.kill(-1, 0) test a process GROUP
    and always succeed, which would make any such record live forever."""
    try:
        if isinstance(pid, bool) or int(pid) <= 0:
            return False
        os.kill(int(pid), 0)
    except (TypeError, ValueError, ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        return True
    return True


def holder_alive(h: dict) -> bool:
    """A holder record names a running process, and the same one."""
    if not isinstance(h, dict):
        return False
    pid = h.get("pid")
    if not pid_alive(pid):
        return False
    want = h.get("start")
    if not want:
        return True
    got = proc_start(int(pid))
    return got is None or got == want


# ---------------------------------------------------------------------------
# Reading (beast-den, doctor)
# ---------------------------------------------------------------------------


def _read(path: str):
    """(doc, error). doc None and error None: no file."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(65536)
    except FileNotFoundError:
        return None, None
    except OSError as exc:
        return None, f"unreadable: {exc.__class__.__name__}"
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, "not the eval tooling's JSON (a hand-written lock)"
    if not isinstance(doc, dict) or not isinstance(doc.get("holders"), list):
        return None, "not the eval tooling's JSON (a hand-written lock)"
    return doc, None


def state(run_dir: str | None = None, paths: list | None = None) -> dict:
    """What the marker says now.

    {"live": bool, "stale": bool, "paths": [...present...], "holders":
    [live holder records], "stale_holders": [...], "hand": bool,
    "reason": str}. `live` is what the den acts on. A lock with only dead
    holders is `stale` (and not live); a lock that is not the tooling's JSON
    is live and `hand`."""
    out = {"live": False, "stale": False, "paths": [], "holders": [],
           "stale_holders": [], "hand": False, "reason": ""}
    if paths is None:
        paths = lock_paths(run_dir, for_write=False)
        if run_dir:
            # The den's own run dir is always read, whatever the override.
            mine = os.path.join(run_dir, LOCK_NAME)
            if os.path.realpath(mine) not in {os.path.realpath(p) for p in paths}:
                paths = [mine] + paths
    for p in paths:
        doc, err = _read(p)
        if doc is None and err is None:
            continue
        out["paths"].append(p)
        if doc is None:
            out["live"] = out["hand"] = True
            out["reason"] = out["reason"] or f"{p}: {err}"
            continue
        for h in doc["holders"]:
            if holder_alive(h):
                if h not in out["holders"]:
                    out["holders"].append(h)
            elif h not in out["stale_holders"]:
                out["stale_holders"].append(h)
    if out["holders"]:
        out["live"] = True
        h = out["holders"][0]
        out["reason"] = out["reason"] or (
            f"{h.get('tool', 'an eval')} pid {h.get('pid')} holds the eval-arm lock"
            + (f" ({h['detail']})" if h.get("detail") else ""))
    if out["stale_holders"] and not out["live"]:
        out["stale"] = True
        out["reason"] = "stale eval-arm lock (its eval is gone); the next eval prunes it"
    return out


def live_reason(run_dir: str | None = None) -> str | None:
    """Why the den must hold back right now, or None."""
    st = state(run_dir)
    return st["reason"] if st["live"] else None


# ---------------------------------------------------------------------------
# Writing (evals/profile.py, evals/campaign.py)
# ---------------------------------------------------------------------------


#: Longest wait for the sibling flock (seconds). A campaign start must never
#: block on a stuck holder of the flock (a hung or stopped process): past
#: this, the edit raises OSError, which hold() turns into a warning.
FLOCK_TIMEOUT_S = 5.0


@contextlib.contextmanager
def _flocked(path: str, timeout: float | None = None):
    d = os.path.dirname(path) or "."
    os.makedirs(d, mode=0o700, exist_ok=True)
    fd = os.open(os.path.join(d, "." + os.path.basename(path) + ".flock"),
                 os.O_RDWR | os.O_CREAT, 0o600)
    try:
        end = time.monotonic() + (FLOCK_TIMEOUT_S if timeout is None else timeout)
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    raise OSError(f"{path}: its flock is held elsewhere; gave up after "
                                  f"{FLOCK_TIMEOUT_S if timeout is None else timeout:.0f} s")
                time.sleep(0.05)
        yield
    finally:
        os.close(fd)


def _write(path: str, holders: list) -> None:
    if not holders:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)
        return
    d = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".eval-arm-")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump({"v": 1, "holders": holders}, fh, indent=1)
            fh.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _edit(path: str, fn) -> None:
    with _flocked(path):
        doc, err = _read(path)
        if err is not None:
            # A hand-written lock: leave it as it is (it stays live), never
            # overwrite what a person put there.
            raise OSError(f"{path}: {err}; left as it is")
        holders = [h for h in (doc or {}).get("holders", []) if holder_alive(h)]
        _write(path, fn(holders))


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Hold:
    """One eval process's hold on the marker. Use `hold()`."""

    def __init__(self, tool: str, detail: str = "", paths: list | None = None) -> None:
        self.paths = list(lock_paths() if paths is None else paths)
        self.rec = {"pid": os.getpid(), "start": proc_start(os.getpid()),
                    "tool": str(tool)[:64], "detail": str(detail or "")[:160],
                    "since": _now()}
        self.held: list = []
        self._saved: dict = {}
        # Re-entrant: _on_signal calls release() in the main thread, and the
        # signal can land while that same thread is inside release()'s
        # critical section (atexit, hold()'s finally). A plain Lock would
        # deadlock there and the process would ignore its SIGTERM. Re-entry
        # is safe: the inner call takes the list, the outer one then finds
        # it empty (or re-runs _edit, which is idempotent).
        self._lock = threading.RLock()

    def _me(self, h) -> bool:
        return isinstance(h, dict) and h.get("pid") == self.rec["pid"] and \
            h.get("start") == self.rec["start"]

    def acquire(self) -> "Hold":
        for p in self.paths:
            try:
                _edit(p, lambda hs: [h for h in hs if not self._me(h)] + [self.rec])
                self.held.append(p)
            except OSError as exc:
                print(f"eval-arm lock: could not write {p} ({exc}); the den will "
                      f"not see this arm there", file=sys.stderr)
        atexit.register(self.release)
        if threading.current_thread() is threading.main_thread():
            for sig in _SIGNALS:
                with contextlib.suppress(ValueError, OSError):
                    # An ignored signal (nohup's SIGHUP) stays ignored: a
                    # caught handler resets to SIG_DFL across exec, so every
                    # child started during the hold would lose nohup's
                    # protection. An ignored signal never ends us, so it
                    # needs no release hook.
                    if signal.getsignal(sig) is signal.SIG_IGN:
                        continue
                    self._saved[sig] = signal.signal(sig, self._on_signal)
        return self

    def release(self) -> None:
        with self._lock:
            held, self.held = self.held, []
        for p in held:
            with contextlib.suppress(OSError):
                _edit(p, lambda hs: [h for h in hs if not self._me(h)])

    def restore_signals(self) -> None:
        for sig, h in self._saved.items():
            with contextlib.suppress(ValueError, OSError, TypeError):
                if signal.getsignal(sig) == self._on_signal:
                    signal.signal(sig, h)
        self._saved = {}

    def _on_signal(self, signum, frame):
        prev = self._saved.get(signum, signal.SIG_DFL)
        if prev is signal.SIG_IGN:
            return                      # the process ignores it: keep the hold
        self.release()
        if callable(prev):
            prev(signum, frame)
            return
        if signum == getattr(signal, "SIGINT", None) and prev is signal.default_int_handler:
            raise KeyboardInterrupt
        signal.signal(signum, signal.SIG_DFL)
        os.kill(os.getpid(), signum)


@contextlib.contextmanager
def hold(tool: str, detail: str = "", paths: list | None = None):
    """Hold the eval-arm marker for the duration of the block."""
    h = Hold(tool, detail, paths).acquire()
    try:
        yield h
    finally:
        h.release()
        h.restore_signals()


#: `--check`'s exit code while an arm holds the lock. The same 4 as
#: `scripts/gpu-lease.sh check` ("somebody else's, do not touch the card"),
#: so a shell caller branches on both the same way.
CHECK_LIVE_RC = 4


def main(argv=None) -> int:
    """`python3 agents/eval_lock.py [--json | --check]`: print the marker's state.

    `--check` is the question a script that changes the GPU or the stack
    asks first (scripts/update.sh, scripts/engine-gate.sh, scripts/video.sh
    up): exit CHECK_LIVE_RC (4) with the reason while an arm holds the lock,
    0 otherwise (none, or stale)."""
    argv = list(sys.argv[1:] if argv is None else argv)
    st = state()
    if "--check" in argv:
        if st["live"]:
            print(f"live: {st['reason']}")
            return CHECK_LIVE_RC
        print("stale: " + st["reason"] if st["stale"] else "none")
        return 0
    if "--json" in argv:
        print(json.dumps(st, indent=1))
    elif st["live"]:
        print(f"live: {st['reason']}")
    elif st["stale"]:
        print(f"stale: {st['reason']}")
    else:
        print("none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
