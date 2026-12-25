#!/usr/bin/env python3
"""start_agent's spawn surface in agents/mcp_server.py (review S4-03).

  - start_agent(base_url=...) is model-controlled: only configured origins
    are accepted (X03-4)
  - the Inference label classifies by host (U006-14)
  - start_skill_agent forwards detach (U006-3)

Nothing is spawned: start_agent is driven only up to its refusal, and
start_skill_agent's call into start_agent is intercepted.

Run: python3 -m pytest tests/test_agent_spawn_hardening.py -q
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


# --- X03-4: base_url allowlist ------------------------------------------------

def test_empty_base_url_is_never_refused(clean_env):
    assert mcp_server._agent_base_url_refusal("") is None
    assert mcp_server._agent_base_url_refusal("   ") is None


def test_unconfigured_endpoint_is_refused(clean_env):
    for url in ("http://evil.example/v1", "https://evil.example:8443/v1",
                "http://100.101.102.103:8080/v1",        # tailnet: not wholesale
                "http://localhost:9999/v1",              # another loopback port
                "https://localhost:8080/v1",             # another scheme
                "file:///etc/passwd", "not a url"):
        refusal = mcp_server._agent_base_url_refusal(url)
        assert refusal and refusal.startswith("Error:"), url
        assert "OPENBEAST_AGENT_BASE_URLS" in refusal


def test_configured_endpoints_are_accepted(clean_env):
    assert mcp_server._agent_base_url_refusal("http://localhost:8080/v1") is None
    assert mcp_server._agent_base_url_refusal("http://127.0.0.1:8080/v1") is None
    clean_env.setenv("OPENBEAST_AGENT_INFERENCE_URL", "https://worker.example:8443/v1")
    clean_env.setenv("OPENBEAST_HYDRA_URL", "http://127.0.0.1:8095")
    clean_env.setenv("OPENBEAST_AGENT_BASE_URLS", " http://w2.example:8080 , https://w3.example ")
    for url in ("https://worker.example:8443/v1", "https://worker.example:8443/other",
                "http://localhost:8095/v1", "http://w2.example:8080/v1",
                "https://w3.example:443/v1"):
        assert mcp_server._agent_base_url_refusal(url) is None, url
    assert mcp_server._agent_base_url_refusal("http://worker.example:8443/v1")


def test_start_agent_refuses_before_spawning(clean_env, tmp_path):
    spawned = []
    clean_env.setattr(mcp_server.subprocess, "Popen",
                      lambda *a, **k: spawned.append(a) or (_ for _ in ()).throw(AssertionError))
    out = mcp_server.start_agent("t", workdir=str(tmp_path),
                                 base_url="http://evil.example/v1")
    assert out.startswith("Error: base_url http://evil.example/v1")
    assert spawned == []


# --- U006-14: the Inference label ---------------------------------------------

def test_inference_label_by_host(clean_env):
    label = mcp_server._inference_label
    assert label("http://localhost:8080/v1") == " (local)"
    assert label("http://127.0.0.1:9000/v1") == " (local)"     # loopback engine
    assert label("http://[::1]:8080/v1") == " (local)"
    assert label("") == " (local)"
    assert label("https://worker.example:8443/v1") == " (REMOTE worker)"
    assert label("https://w.example/v1", "thinks remotely") == " (REMOTE worker — thinks remotely)"
    clean_env.setenv("OPENBEAST_HYDRA_URL", "http://127.0.0.1:8095")
    assert label("http://127.0.0.1:8095/v1") == " (via beast-hydra (routed))"


def test_omission_rule_is_unchanged(clean_env):
    cmd = mcp_server._build_runner_cmd(task="t", log_path="/tmp/x", max_iter=1,
                                       workdir="/tmp", context_budget=1,
                                       base_url="http://127.0.0.1:8080/v1")
    assert "--base-url" in cmd       # string rule, exactly as before
    cmd = mcp_server._build_runner_cmd(task="t", log_path="/tmp/x", max_iter=1,
                                       workdir="/tmp", context_budget=1,
                                       base_url="http://localhost:8080/v1")
    assert "--base-url" not in cmd


# --- U006-3: start_skill_agent forwards detach --------------------------------

def test_start_skill_agent_forwards_detach(monkeypatch):
    calls = []
    monkeypatch.setattr(mcp_server, "_resolve_skill",
                        lambda name: {"body": "b", "path": "/x/SKILL.md", "source": "repo"})
    monkeypatch.setattr(mcp_server, "start_agent", lambda **kw: calls.append(kw) or "ok")
    mcp_server.start_skill_agent("s", "task", detach=True)
    mcp_server.start_skill_agent("s", "task")
    assert [c["detach"] for c in calls] == [True, False]
