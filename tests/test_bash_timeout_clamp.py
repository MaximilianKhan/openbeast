#!/usr/bin/env python3
"""bash's model-chosen timeout is clamped on the MCP and :3001 surfaces
(agents/mcp_server.py; review S4-03, U007-2).

Run: python3 -m pytest tests/test_bash_timeout_clamp.py -q
"""
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "agents"))

pytest.importorskip("mcp")
import mcp_server  # noqa: E402

_URL_ENV = ("OPENBEAST_AGENT_INFERENCE_URL", "OPENBEAST_INFERENCE_URL",
            "OPENBEAST_CONSUMER_BASE", "OPENBEAST_HYDRA_URL",
            "OPENBEAST_AGENT_BASE_URLS")


@pytest.fixture()
def clean_env(monkeypatch):
    for name in _URL_ENV + ("OPENBEAST_BASH_MAX_TIMEOUT",):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


# --- U007-2: bash timeout clamp -----------------------------------------------

def test_bash_timeout_is_clamped(clean_env):
    clamp = mcp_server._clamp_bash_timeout
    assert clamp(120) == 120
    assert clamp(999_999) == 1800
    assert clamp("999999") == 1800
    assert clamp(0) == 1 and clamp(-5) == 1
    assert clamp("junk") == 120 and clamp(None) == 120
    clean_env.setenv("OPENBEAST_BASH_MAX_TIMEOUT", "60")
    assert clamp(120) == 60
    clean_env.setenv("OPENBEAST_BASH_MAX_TIMEOUT", "nonsense")
    assert clamp(5000) == 1800


def test_bash_tool_passes_the_clamped_value(clean_env):
    seen = []
    clean_env.setattr(mcp_server._tools, "bash", lambda c, t: seen.append(t) or "ok")
    mcp_server.bash("true", 10 ** 9)
    mcp_server.bash("true", -1)
    assert seen == [1800, 1]
