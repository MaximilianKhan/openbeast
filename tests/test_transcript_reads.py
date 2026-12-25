#!/usr/bin/env python3
"""Robust file reads in agents/mcp_server.py (review S4-03).

  - _parse_agent_log / tail_agent read bytes, decode with replacement and
    read only a bounded tail (U006-12, U006-13)
  - skills load as UTF-8 under any locale (X11-12)

Run: python3 -m pytest tests/test_transcript_reads.py -q
"""
import json
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "agents"))

pytest.importorskip("mcp")
import mcp_server  # noqa: E402


# --- U006-12 / U006-13: transcript reading ------------------------------------

def test_parse_agent_log_survives_bad_bytes_and_a_mid_character_seek(tmp_path):
    log = tmp_path / "agent.jsonl"
    start = json.dumps({"type": "start", "task": "t"}).encode() + b"\n"
    filler = ("é" * 400).encode("utf-8")            # 2-byte characters
    body = b"\xff\xfe raw stdout\n" + filler + b"\n"
    done = json.dumps({"type": "done", "summary": "ok"}).encode() + b"\n"
    log.write_bytes(start + body + done)
    size = log.stat().st_size
    # Seek lands inside the filler (odd offset into 2-byte chars).
    max_bytes = len(done) + 400
    assert max_bytes < size
    events = mcp_server._parse_agent_log(str(log), max_bytes)
    assert [e["type"] for e in events] == ["start", "done"]
    assert mcp_server._parse_agent_log(str(log))[-1]["type"] == "done"
    assert mcp_server._parse_agent_log(str(tmp_path)) == []     # a directory: OSError


def test_tail_lines_reads_only_the_end(tmp_path):
    log = tmp_path / "t.jsonl"
    log.write_bytes(b"".join(json.dumps({"n": i}).encode() + b"\n" for i in range(50_000)))
    lines, total, fragment = mcp_server._tail_lines(str(log), 3, max_bytes=4096)
    assert [json.loads(x)["n"] for x in lines] == [49_997, 49_998, 49_999]
    assert total is None and not fragment
    lines, total, _ = mcp_server._tail_lines(str(log), 3)
    assert total is None or total == 50_000
    small = tmp_path / "s.jsonl"
    small.write_bytes(b'{"n":1}\n{"n":2}\n')
    assert mcp_server._tail_lines(str(small), 5) == (['{"n":1}\n', '{"n":2}\n'], 2, False)


def test_tail_lines_one_huge_line_is_a_fragment(tmp_path):
    log = tmp_path / "big.jsonl"
    log.write_bytes(b'{"a":1}\n' + b'{"content":"' + b"z" * 10_000 + b'"}\n')
    lines, total, fragment = mcp_server._tail_lines(str(log), 1, max_bytes=1000)
    assert fragment and total is None and lines and lines[-1].endswith('"}\n')


def test_tail_agent_reads_a_bounded_tail_with_bad_bytes(tmp_path, monkeypatch):
    from datetime import datetime

    class Dead:
        returncode = 0

        def poll(self):
            return 0
    log = tmp_path / "agent-x.jsonl"
    log.write_bytes(b"\xff\xfe\n" * 10 + b"".join(
        json.dumps({"type": "iteration", "number": i}).encode() + b"\n"
        for i in range(100_000)))
    aid = "s403-tail"
    mcp_server._agents[aid] = mcp_server._AgentRecord(
        agent_id=aid, task="t", pid=0, process=Dead(), log_path=str(log),
        workdir=str(tmp_path), max_iter=1, started_at=datetime.now())
    try:
        monkeypatch.setattr(mcp_server, "_TAIL_VIEW_MAX_BYTES", 64 * 1024)
        real = mcp_server._tail_lines
        monkeypatch.setattr(mcp_server, "_tail_lines",
                            lambda p, n, max_bytes=64 * 1024: real(p, n, max_bytes))
        out = mcp_server.tail_agent(aid, lines=2)
        assert '"number": 99999' in out and '"number": 99998' in out
        assert "older events not read" in out
        small = tmp_path / "agent-y.jsonl"
        small.write_bytes(b"\xff\n" + b'{"type":"done"}\n')
        mcp_server._agents[aid].log_path = str(small)
        out = mcp_server.tail_agent(aid, lines=5)
        assert "last 2 of 2 events" in out and "�" in out
    finally:
        mcp_server._agents.pop(aid, None)


# --- X11-12: skills are UTF-8 under any locale --------------------------------

def test_skill_with_non_ascii_text_loads(tmp_path, monkeypatch):
    d = tmp_path / "skills" / "unicode-skill"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_bytes(
        "---\nname: unicode-skill\ndescription: café — naïve\n---\nBody ✓\n".encode("utf-8"))
    monkeypatch.setattr(mcp_server, "_SKILLS_CACHE", None)
    monkeypatch.setattr(mcp_server, "_REPO_SKILLS_DIR", str(tmp_path / "skills"))
    monkeypatch.setattr(mcp_server, "_GLOBAL_SKILLS_DIR", str(tmp_path / "none"))
    import builtins
    real_open = builtins.open

    def ascii_open(file, mode="r", *a, **k):          # what a C locale does
        if "b" not in mode and "encoding" not in k:
            k["encoding"] = "ascii"
        return real_open(file, mode, *a, **k)
    monkeypatch.setattr(builtins, "open", ascii_open)
    skills = mcp_server._discover_skills(force=True)
    assert skills["unicode-skill"]["body"] == "Body ✓\n"
