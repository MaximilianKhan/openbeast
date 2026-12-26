#!/usr/bin/env python3
"""The suite's own isolation (tests/conftest.py), so it cannot rot unseen.

Run: python3 -m pytest tests/test_suite_hermetic.py -q
"""
from __future__ import annotations

import os
import shutil
import subprocess

import pytest

import conftest


@pytest.mark.parametrize("tool", conftest.HOST_PROBES)
def test_host_probes_are_stubs_that_find_nothing_and_say_who_asked(tool):
    path = shutil.which(tool)
    assert path and path.startswith(conftest._PROBE_DIR), path
    log = os.environ["OPENBEAST_TEST_PROBE_LOG"]
    before = open(log).read() if os.path.exists(log) else ""
    r = subprocess.run([tool, "--probe-check"], capture_output=True, text=True)
    assert r.returncode == 1 and r.stdout == ""
    new = open(log).read()[len(before):]
    assert f"{tool} --probe-check" in new and "test_suite_hermetic.py" in new


@pytest.mark.host_probes
def test_the_marker_puts_the_real_tools_back():
    """Negative control: opted out, nothing resolves to a stub."""
    for tool in conftest.HOST_PROBES:
        path = shutil.which(tool)
        assert path is None or not path.startswith(conftest._PROBE_DIR), path


def test_run_eval_provenance_sees_no_gpu_and_no_server(monkeypatch):
    """What the stubs are for: evals/run_eval.py's host captures answer from
    the stubs, whatever is running on this box."""
    import sys
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent.parent / "evals"))
    sys.modules.pop("run_eval", None)
    import run_eval
    assert run_eval.capture_gpu_info() == {}
    assert run_eval.capture_server_config("http://localhost:8080/v1") == {}


def test_server_env_drops_the_hosts_settings_but_keeps_the_suites(monkeypatch):
    """A real server a test starts sees none of the operator's OpenBeast
    settings, but keeps what this conftest set for the session (U080-2)."""
    live = {"OPENBEAST_CHAT_OPERATORS": "max@example.com",
            "OPENBEAST_CHAT_NOTIFY_URL": "https://ntfy.example/t",
            "OPENBEAST_INFERENCE_URL": "http://127.0.0.1:8080",
            "OPENBEAST_BASH_WRAPPER": "sandlock run --",
            "BEAST_ARTIFACT": "true", "BEAST_DEN": "true",
            "DEN_WORK_ROOTS": "/srv", "DASHBOARD_PORT": "3002"}
    for k, v in live.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("HOME_LIKE_SETTING", "kept")
    env = conftest.server_env({"OPENBEAST_CHAT_PORT": "1"})
    assert not set(live) & set(env), set(live) & set(env)
    for k in conftest.SUITE_ENV_KEYS:
        if k in os.environ:
            assert env[k] == os.environ[k], k
    assert env["OPENBEAST_TEST_PROBE_LOG"] and env["OPENBEAST_EVAL_LOCK"]
    assert env["HOME_LIKE_SETTING"] == "kept" and env["PATH"] == os.environ["PATH"]
    assert env["OPENBEAST_CHAT_PORT"] == "1"          # the caller's own keys


def test_free_port_is_bindable():
    import socket
    port = conftest.free_port()
    with socket.socket() as s:
        s.bind(("127.0.0.1", port))
