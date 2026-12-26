"""tests/_proc.py: the portable process-liveness helpers (review U088-1,
U089-7, U090-9). They must give the same answers with and without /proc, so
a liveness assertion on a macOS client can fail like it does on Linux."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _proc  # noqa: E402


@pytest.fixture(params=["host", "no-proc"])
def mode(request, monkeypatch):
    if request.param == "no-proc":
        # Force the ps fallback even on Linux.
        real_open = open

        def no_proc_open(path, *a, **kw):
            if str(path).startswith("/proc/"):
                raise FileNotFoundError(path)
            return real_open(path, *a, **kw)
        monkeypatch.setattr("builtins.open", no_proc_open)
        monkeypatch.setattr(_proc.os.path, "isdir",
                            lambda p, _r=os.path.isdir: False if p == "/proc/self" else _r(p))
    return request.param


def test_a_running_child_is_alive(mode):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert _proc.alive(p.pid)
        assert _proc.state(p.pid) not in ("", "Z")
        assert not _proc.gone(p.pid, 0.2)
    finally:
        p.kill()
        p.wait()


def test_an_unreaped_child_is_a_zombie_and_dead(mode):
    pid = os.fork()
    if pid == 0:
        os._exit(0)
    try:
        _proc.wait_exited(pid)                  # exited, NOT reaped
        assert _proc.state(pid) == "Z"
        assert not _proc.alive(pid)
        assert _proc.gone(pid, 0.2)
    finally:
        os.waitpid(pid, 0)


def test_a_reaped_pid_is_gone(mode):
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    assert _proc.state(p.pid) == ""
    assert not _proc.alive(p.pid)
    assert _proc.gone(p.pid, 0.2)
