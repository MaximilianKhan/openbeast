#!/usr/bin/env python3
"""Both browser helpers pick and launch the Chrome binary the same way, and
chat_cdp's websocket client stays in step across a read timeout.

tests/_cdp_pipe.py (artifact + e2e browser suites) read CHROME_BIN and
tests/chat_cdp.py (chat console) read OPENBEAST_TEST_CHROME, so setting one
steered only half the browser suites and the other half skipped quietly.

Run: python3 -m pytest tests/test_cdp_find_chrome.py -q
"""
from __future__ import annotations

import socket
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _cdp_pipe  # noqa: E402
import chat_cdp  # noqa: E402


@pytest.fixture
def fake_chrome(tmp_path, monkeypatch):
    exe = tmp_path / "my-chrome"
    exe.write_text("#!/bin/sh\nexit 0\n")
    exe.chmod(0o755)
    monkeypatch.delenv("CHROME_BIN", raising=False)
    monkeypatch.delenv("OPENBEAST_TEST_CHROME", raising=False)
    return exe


@pytest.mark.parametrize("var", ["CHROME_BIN", "OPENBEAST_TEST_CHROME"])
def test_either_variable_steers_every_browser_suite(fake_chrome, monkeypatch, var):
    monkeypatch.setenv(var, str(fake_chrome))
    assert _cdp_pipe.find_chrome() == str(fake_chrome)
    assert chat_cdp.find_chrome() == str(fake_chrome)


def test_a_non_executable_override_is_not_used(fake_chrome, monkeypatch):
    fake_chrome.chmod(0o644)
    monkeypatch.setenv("CHROME_BIN", str(fake_chrome))
    monkeypatch.setenv("PATH", str(fake_chrome.parent / "empty"))
    assert _cdp_pipe.find_chrome() is None and chat_cdp.find_chrome() is None


# --- launch rules (review U077-5) ---------------------------------------------

_SANDBOX_VARS = ("GITHUB_ACTIONS", "CI", "OPENBEAST_CHROME_NO_SANDBOX")


@pytest.mark.parametrize("env,off", [
    ({}, False),
    ({"CI": "true"}, True),
    ({"CI": "false"}, False),            # chat_cdp used to treat any CI as on
    ({"CI": "0"}, False),
    ({"GITHUB_ACTIONS": "true"}, True),  # chat_cdp used to ignore it
    ({"OPENBEAST_CHROME_NO_SANDBOX": "1"}, True),
])
def test_one_sandbox_rule_for_both_launchers(monkeypatch, env, off):
    for k in _SANDBOX_VARS:
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(_cdp_pipe.os, "geteuid", lambda: 1000)
    assert _cdp_pipe.sandbox_off() is off
    assert chat_cdp.sandbox_off is _cdp_pipe.sandbox_off
    assert chat_cdp.nice_prefix is _cdp_pipe.nice_prefix


def test_nice_prefix_uses_only_what_is_installed(monkeypatch):
    monkeypatch.setattr(_cdp_pipe.shutil, "which", lambda name: None)
    assert _cdp_pipe.nice_prefix() == []
    monkeypatch.setattr(_cdp_pipe.shutil, "which",
                        lambda name: "/bin/nice" if name == "nice" else None)
    assert _cdp_pipe.nice_prefix() == ["nice", "-n", "19"]


# --- the websocket client across a timeout (review U077-4) -----------------------

def _frame(text: str, fin: bool = True, opcode: int = 0x1) -> bytes:
    data = text.encode()
    head = bytes([(0x80 if fin else 0) | opcode])
    if len(data) < 126:
        return head + bytes([len(data)]) + data
    return head + bytes([126]) + struct.pack(">H", len(data)) + data


@pytest.fixture
def ws_pair():
    ours, chrome = socket.socketpair()
    ws = chat_cdp.WebSocket.__new__(chat_cdp.WebSocket)   # no handshake
    ws.sock, ws.buf, ws._parts = ours, bytearray(), []
    ours.settimeout(0.2)
    yield ws, chrome
    ours.close()
    chrome.close()


def test_a_timeout_mid_frame_does_not_desync_the_stream(ws_pair):
    ws, chrome = ws_pair
    big = "x" * 300                                   # a 16-bit length header
    frame = _frame(big)
    chrome.sendall(frame[:3])                         # header, half its length
    with pytest.raises(TimeoutError):
        ws.recv_text()
    chrome.sendall(frame[3:40])                       # part of the payload
    with pytest.raises(TimeoutError):
        ws.recv_text()
    chrome.sendall(frame[40:] + _frame("next"))
    assert ws.recv_text() == big                      # the same frame, whole
    assert ws.recv_text() == "next"                   # and still in step


def test_a_timeout_between_fragments_keeps_the_first_part(ws_pair):
    ws, chrome = ws_pair
    chrome.sendall(_frame("hello ", fin=False))
    with pytest.raises(TimeoutError):
        ws.recv_text()
    chrome.sendall(_frame("world", opcode=0x0))
    assert ws.recv_text() == "hello world"


def test_send_honours_its_own_timeout_not_the_sockets(ws_pair):
    """Browser.send(timeout=0.5) used to block for the socket's 30 s inside
    one recv; a reply that arrives later is skipped by its id."""
    import time
    ws, chrome = ws_pair
    ws.sock.settimeout(30)
    b = chat_cdp.Browser.__new__(chat_cdp.Browser)      # no chrome
    b.ws, b._id, b.events = ws, 0, []
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        b.send("Runtime.evaluate", timeout=0.5)
    assert time.monotonic() - started < 5
    chrome.recv(65536)                                  # the first request
    chrome.sendall(_frame('{"id": 1, "result": {"late": true}}')
                   + _frame('{"id": 2, "result": {"ok": true}}'))
    assert b.send("Runtime.evaluate", timeout=5) == {"ok": True}
