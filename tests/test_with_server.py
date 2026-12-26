"""skills/webapp-testing/scripts/with_server.py: the server lifecycle helper.

Agents are told to run it as a black box, so its lifecycle is pinned here:
a chatty server does not block (output goes to a log, not an unread pipe),
the command's exit code propagates, the server's whole process group is gone
afterwards, an occupied port is refused, and a server that exits early fails
at once with its log tail. Stdlib only, offline, short timeouts.
"""
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "webapp-testing" / "scripts" / "with_server.py"
PY = sys.executable

pytestmark = pytest.mark.skipif(not hasattr(os, "killpg"), reason="needs POSIX process groups")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _group_alive(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _run(args, timeout=60):
    return subprocess.run([PY, str(SCRIPT), *args], capture_output=True, text=True, timeout=timeout)


def test_chatty_server_runs_command_propagates_rc_and_group_is_gone(tmp_path):
    port = _free_port()
    pidfile = tmp_path / "pgid"
    # The shell writes its own pid (= the group id: own session), starts a
    # background child that would outlive a plain terminate(), prints ~200 KB
    # (far past a pipe buffer) and only then serves.
    server = (
        f"echo $$ > {pidfile}; sleep 300 & "
        f"{PY} -c \"import sys; sys.stdout.write('x' * 200000 + '\\n'); sys.stdout.flush()\"; "
        f"exec {PY} -m http.server {port} --bind 127.0.0.1"
    )
    client = (
        "import urllib.request, sys; "
        f"urllib.request.urlopen('http://127.0.0.1:{port}/', timeout=5).read(); sys.exit(7)"
    )
    pgid = None
    try:
        r = _run(["--server", server, "--port", str(port), "--timeout", "20",
                  "--log-dir", str(tmp_path / "logs"), "--", PY, "-c", client])
        pgid = int(pidfile.read_text().strip())
        assert r.returncode == 7, r.stdout + r.stderr
        assert "Server ready" in r.stdout
        log = tmp_path / "logs" / f"server-{port}.log"
        assert log.stat().st_size > 100_000
        deadline = time.time() + 5
        while _group_alive(pgid) and time.time() < deadline:
            time.sleep(0.1)
        assert not _group_alive(pgid), "server process group survived with_server.py"
    finally:
        if pgid and _group_alive(pgid):
            os.killpg(pgid, signal.SIGKILL)


def test_occupied_port_is_refused(tmp_path):
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        port = busy.getsockname()[1]
        marker = tmp_path / "started"
        t0 = time.time()
        r = _run(["--server", f"touch {marker}; sleep 30", "--port", str(port), "--timeout", "20",
                  "--log-dir", str(tmp_path), "--", PY, "-c", "pass"])
    assert r.returncode != 0
    assert f"port {port} already in use" in r.stderr
    assert not marker.exists(), "the server was started on an occupied port"
    assert time.time() - t0 < 10


def test_crashing_server_fails_fast_with_exit_code_and_log_tail(tmp_path):
    port = _free_port()
    t0 = time.time()
    r = _run(["--server", "echo boom-marker; exit 3", "--port", str(port), "--timeout", "30",
              "--log-dir", str(tmp_path), "--", PY, "-c", "pass"])
    assert r.returncode != 0
    assert "exited with code 3" in r.stderr
    assert "boom-marker" in r.stderr
    assert time.time() - t0 < 10, "a crashed server waited out the timeout"
