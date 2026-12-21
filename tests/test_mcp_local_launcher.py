#!/usr/bin/env python3
"""scripts/mcp-local.sh: the project opencode.json's "local-tools" launcher
picks the first Python that imports `mcp` (OPENBEAST_MCP_PYTHON, the client
venv, then python3 and friends on PATH), and says so clearly when none does.

Run: python3 -m pytest tests/test_mcp_local_launcher.py -q
"""
from __future__ import annotations

import json
import os
import subprocess

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAUNCHER = os.path.join(REPO, "scripts", "mcp-local.sh")

# A fake python: "-c import mcp" succeeds only when it "has" mcp; any other
# run records which interpreter was chosen and with what arguments.
FAKE = '''#!/bin/sh
if [ "$1" = "-c" ]; then [ "%s" = yes ]; exit $?; fi
echo "RAN %s $*"
'''


def _py(d, name, has_mcp):
    p = d / name
    p.write_text(FAKE % ("yes" if has_mcp else "no", name))
    p.chmod(0o755)
    return p


def _run(tmp_path, path_bins, extra=None):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {"HOME": str(home), "PATH": "%s:/usr/bin:/bin" % path_bins}
    env.update(extra or {})
    return subprocess.run(["bash", LAUNCHER, "--x"], capture_output=True, text=True, env=env)


def test_skips_a_python_without_mcp(tmp_path):
    b = tmp_path / "bin"
    b.mkdir()
    _py(b, "python3", False)
    _py(b, "python3.13", True)
    r = _run(tmp_path, b)
    assert r.returncode == 0 and r.stdout.startswith("RAN python3.13 "), r.stdout + r.stderr
    assert r.stdout.split()[2].endswith("agents/mcp_server.py") and r.stdout.split()[3] == "--x"


def test_prefers_the_client_venv_then_an_explicit_choice(tmp_path):
    b = tmp_path / "bin"
    b.mkdir()
    _py(b, "python3", True)
    venv = tmp_path / "home" / ".openbeast-client" / "venv" / "bin"
    venv.mkdir(parents=True)
    _py(venv, "python3", True).write_text(FAKE % ("yes", "client-venv"))
    r = _run(tmp_path, b)
    assert r.stdout.startswith("RAN client-venv "), r.stdout + r.stderr
    own = _py(tmp_path, "mine", True)
    r = _run(tmp_path, b, {"OPENBEAST_MCP_PYTHON": str(own)})
    assert r.stdout.startswith("RAN mine "), r.stdout + r.stderr


def test_none_found_is_one_clear_line(tmp_path):
    b = tmp_path / "bin"
    b.mkdir()
    for n in ("python3", "python3.13", "python3.12", "python3.11"):
        _py(b, n, False)
    r = _run(tmp_path, b)
    assert r.returncode == 1 and "no Python with the 'mcp' package" in r.stderr and not r.stdout


def test_the_project_config_uses_the_launcher():
    cfg = json.load(open(os.path.join(REPO, "opencode.json")))
    assert cfg["mcp"]["local-tools"]["command"] == ["bash", "scripts/mcp-local.sh"]
