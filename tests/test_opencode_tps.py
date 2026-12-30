#!/usr/bin/env python3
"""scripts/opencode/openbeast-tps/tps.js: the tok/s arithmetic of the
OpenCode sidebar/prompt-footer plugin, run with node.

  - a reply's rate is generated tokens (output + reasoning) over the stream
    time from the first token: the same figure as OpenCode's own reply footer
  - the last turn sums every assistant message since the last user message
    (tool-call turns have several); the session sums them all
  - time to first token is reported apart, never folded into the rate; it is
    the latest turn's first step's (the wait the person saw)
  - a reply still streaming (no time.streamed) is left out; no data, no rate

Run: python3 -m pytest tests/test_opencode_tps.py -q
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPS = os.path.join(REPO, "scripts", "opencode", "openbeast-tps", "tps.js")
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def _stats(msgs):
    code = ("import { stats, fmt } from %s;\nconst s = stats(%s);\n"
            "console.log(JSON.stringify({...s, f: fmt(s.turn)}))" % (json.dumps("file://" + TPS), json.dumps(msgs)))
    r = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def a(created, first, streamed, out, reasoning=0):
    return {"type": "assistant", "time": {"created": created, "firstToken": first, "streamed": streamed},
            "tokens": {"output": out, "reasoning": reasoning}}


def test_rates_turns_and_first_token():
    msgs = [{"type": "user"}, a(0, 1000, 3000, 60, 40),                # 100 tok in 2 s = 50
            {"type": "user"}, a(0, 500, 1500, 30), a(2000, 2200, 3200, 50, 10)]   # 90 tok in 2 s = 45
    s = _stats(msgs)
    assert s["turn"] == pytest.approx(45.0) and s["f"] == "45.0"
    assert s["session"] == pytest.approx(190 / 4.0)
    assert s["reply"] == pytest.approx(60 / 1.0)
    # U074-15: the turn's wait is its FIRST step's prefill (0.5 s), not the
    # last tool-call step's (0.2 s), which is kept apart as stepTtft.
    assert s["ttft"] == pytest.approx(0.5) and s["stepTtft"] == pytest.approx(0.2)
    assert s["replies"] == 3


def test_a_new_turn_without_a_first_token_shows_no_stale_wait():
    """A turn just sent has no assistant step yet: the previous turn's wait
    is not this one's."""
    s = _stats([{"type": "user"}, a(0, 1000, 3000, 60), {"type": "user"}])
    assert s.get("ttft") is None and s["stepTtft"] == pytest.approx(1.0)


def test_streaming_or_empty_gives_no_rate():
    s = _stats([{"type": "user"}, {"type": "assistant", "time": {"created": 0, "firstToken": 10}, "tokens": {"output": 5}}])
    assert s.get("turn") is None and s.get("session") is None and s["replies"] == 0 and s["f"] == ""
    assert _stats([])["replies"] == 0


def test_unknown_prefill_has_no_decode_speed():
    assert _stats([a(0, None, 1000, 42)]).get("turn") is None
