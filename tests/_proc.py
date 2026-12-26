"""Portable process-liveness helpers for the tests (Linux and macOS).

Several tests ask "is that pid still a running process?". Reading
/proc/<pid>/stat answers it only on Linux: on a Mac client (where the runner,
tools and the CDP browser also run) a check built on /proc alone either
skipped the whole module or, worse, always said "dead" and could never fail
(review U088-1, U089-7, U090-9). These helpers read /proc when it exists and
fall back to `ps -o stat=` otherwise. A zombie counts as dead: it has exited
and only waits for its parent to reap it.

    import _proc
    _proc.alive(pid)               # running (not gone, not a zombie)
    _proc.gone(pid, timeout=5)     # polls until not alive()
    _proc.wait_exited(pid)         # child of this process: wait for its exit
                                   # WITHOUT reaping it (it stays a zombie)
"""
import os
import subprocess
import time


def state(pid: int) -> str:
    """The process state letter ('R', 'S', 'Z', ...), or '' when the pid is gone."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            # comm may hold spaces and parens: the state follows the LAST ')'.
            return f.read().rsplit(")", 1)[1].split()[0]
    except FileNotFoundError:
        if os.path.isdir("/proc/self"):
            return ""                 # procfs host: no entry means gone
    except (OSError, IndexError):
        pass
    try:
        out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)],
                             capture_output=True, text=True, timeout=10, check=False,
                             stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        out = ""
    return out[:1]


def alive(pid: int) -> bool:
    """True while pid is a live process (a zombie is dead)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass                          # exists, owned by someone else
    st = state(pid)
    return bool(st) and st != "Z"


def gone(pid: int, timeout: float = 5.0) -> bool:
    """True once pid is no longer alive. A SIGKILLed process stays a zombie
    until its parent reaps it, so a single check races; poll instead."""
    deadline = time.monotonic() + timeout
    while alive(pid):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


def wait_exited(pid: int) -> None:
    """Block until this process's child `pid` has exited, leaving it unreaped
    (a zombie). os.waitid with WNOWAIT exists on Linux and macOS."""
    if hasattr(os, "waitid"):
        os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
        return
    deadline = time.monotonic() + 10       # no waitid: poll for the zombie
    while state(pid) not in ("Z", "") and time.monotonic() < deadline:
        time.sleep(0.01)
