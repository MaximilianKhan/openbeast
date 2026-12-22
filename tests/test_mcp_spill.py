"""MCP long-output spill (OPENBEAST_MCP_SPILL, agents/mcp_server.py).

Off by default: every wrapped tool returns exactly what agents/tools.py
returned. On: a result over OPENBEAST_MCP_SPILL_CHARS is saved in full under
the workspace (.openbeast/spill/) and the model gets head + pointer + tail,
and the pointer reads back through the same read_file tool.

Run: uv run --no-project --with pytest --with mcp python3 -m pytest tests/test_mcp_spill.py -q
"""
import os
import re
import stat
import sys

import pytest

pytest.importorskip("mcp")

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "agents"))

import mcp_server  # noqa: E402
import tools as _tools  # noqa: E402

LONG = "".join(f"line {i:05d} " + "x" * 40 + "\n" for i in range(1, 2001))  # ~100 KB


@pytest.fixture()
def ws(tmp_path, monkeypatch):
    """A workspace (tools._base_dir) and a clean spill env."""
    w = tmp_path / "ws"
    w.mkdir()
    for k in ("OPENBEAST_MCP_SPILL", "OPENBEAST_MCP_SPILL_CHARS", "OPENBEAST_MCP_SPILL_DIR",
              "OPENBEAST_MCP_SPILL_HEAD", "OPENBEAST_MCP_SPILL_TAIL",
              "OPENBEAST_MCP_SPILL_KEEP", "AGENT_WORKDIR"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPENBEAST_FILES_DIR", str(w))
    return w


def _pointer(out):
    m = re.search(r"full output saved to (\S+);", out)
    assert m, out
    return m.group(1)


# ---- default off: unchanged -------------------------------------------------

@pytest.mark.parametrize("flag", [None, "0", "", "false"])
def test_default_off_is_identity(ws, monkeypatch, flag):
    if flag is not None:
        monkeypatch.setenv("OPENBEAST_MCP_SPILL", flag)
    assert mcp_server._spill("bash", LONG) is LONG
    assert not (ws / ".openbeast").exists()


def test_default_off_wrappers_byte_identical(ws, monkeypatch):
    """The real wrappers return exactly what tools.py returns."""
    monkeypatch.setattr(_tools, "bash", lambda c, t=120: LONG)
    monkeypatch.setattr(_tools, "grep", lambda *a: LONG)
    monkeypatch.setattr(_tools, "list_files", lambda *a: LONG)
    monkeypatch.setattr(_tools, "fetch", lambda *a: LONG)
    monkeypatch.setattr(mcp_server._island, "web_refusal", lambda name: None)
    assert mcp_server.bash("x") == LONG
    assert mcp_server.grep("x") == LONG
    assert mcp_server.list_files() == LONG
    assert mcp_server.fetch("https://example.com/") == LONG
    assert not (ws / ".openbeast").exists()


# ---- on ------------------------------------------------------------------------

def test_below_threshold_unchanged(ws, monkeypatch):
    monkeypatch.setenv("OPENBEAST_MCP_SPILL", "1")
    short = "ok\n" * 100
    assert mcp_server._spill("bash", short) is short
    assert not (ws / ".openbeast").exists()


def test_above_threshold_head_tail_pointer(ws, monkeypatch):
    monkeypatch.setenv("OPENBEAST_MCP_SPILL", "1")
    out = mcp_server._spill("bash", LONG)
    assert len(out) < 8000 + 600
    assert out.startswith("line 00001 ")
    assert out.rstrip("\n").endswith("line 02000 " + "x" * 40)
    ptr = _pointer(out)
    assert ptr.startswith(".openbeast/spill/") and ptr.endswith(".log")
    full = ws / ptr
    assert full.read_text() == LONG                       # exact full output
    assert stat.S_IMODE(full.stat().st_mode) == 0o600
    assert stat.S_IMODE((ws / ".openbeast" / "spill").stat().st_mode) == 0o700
    assert (ws / ".openbeast" / "spill" / ".gitignore").read_text() == "*\n"
    # head and tail are whole lines
    head, _, rest = out.partition("\n… [")
    assert head.endswith("\n")
    tail = rest.split("] …\n", 1)[1]
    assert tail.startswith("line ")


def test_pointer_reads_back_through_read_file(ws, monkeypatch):
    monkeypatch.setenv("OPENBEAST_MCP_SPILL", "1")
    monkeypatch.setattr(_tools, "bash", lambda c, t=120: LONG)
    out = mcp_server.bash("make")
    ptr = _pointer(out)
    off = int(re.search(r"offset=(\d+)", out).group(1))
    back = mcp_server.read_file(ptr, offset=off, limit=3)
    assert f"{off}\tline {off:05d} " in back              # the first omitted line
    # and grep finds content that was omitted from the reply
    assert "line 01000" not in out
    assert "line 01000" in mcp_server.grep("line 01000", ptr)


def test_threshold_env_and_custom_dir(ws, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENBEAST_MCP_SPILL", "true")
    monkeypatch.setenv("OPENBEAST_MCP_SPILL_CHARS", "1000")
    d = tmp_path / "elsewhere"
    monkeypatch.setenv("OPENBEAST_MCP_SPILL_DIR", str(d))
    text = "y" * 1500
    out = mcp_server._spill("fetch", text)
    ptr = _pointer(out)
    assert os.path.isabs(ptr) and ptr.startswith(str(d))   # outside ws: absolute
    assert open(ptr).read() == text
    assert not (ws / ".openbeast").exists()


def test_unwritable_dir_returns_unchanged(ws, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENBEAST_MCP_SPILL", "1")
    blocker = tmp_path / "afile"
    blocker.write_text("not a dir")
    monkeypatch.setenv("OPENBEAST_MCP_SPILL_DIR", str(blocker / "spill"))
    assert mcp_server._spill("bash", LONG) is LONG


def test_prune_keeps_newest(ws, monkeypatch):
    monkeypatch.setenv("OPENBEAST_MCP_SPILL", "1")
    monkeypatch.setenv("OPENBEAST_MCP_SPILL_KEEP", "3")
    ptrs = [_pointer(mcp_server._spill("bash", LONG)) for _ in range(6)]
    logs = sorted(p.name for p in (ws / ".openbeast" / "spill").glob("*.log"))
    assert len(logs) == 3
    assert [os.path.basename(p) for p in ptrs[-3:]] == logs   # the newest three


def test_read_file_is_not_spilled(ws, monkeypatch):
    """read_file pages on its own and is the read-back path."""
    monkeypatch.setenv("OPENBEAST_MCP_SPILL", "1")
    (ws / "big.txt").write_text(LONG)
    out = mcp_server.read_file("big.txt", 1, 2000)
    assert "full output saved to" not in out


def test_identity_shard_workspace(ws, tmp_path, monkeypatch):
    """On the :3001 server the workspace is the caller's shard (ContextVar)."""
    monkeypatch.setenv("OPENBEAST_MCP_SPILL", "1")
    shard = tmp_path / "files" / "users" / "u1"
    shard.mkdir(parents=True)
    tok = _tools.set_base_dir_override(str(shard))
    try:
        out = mcp_server._spill("grep", LONG)
        ptr = _pointer(out)
        assert not os.path.isabs(ptr)                       # no FILES_DIR leak
        assert (shard / ptr).read_text() == LONG
        assert "line 00001" in mcp_server.read_file(ptr, 1, 2)
    finally:
        _tools.reset_base_dir_override(tok)
    assert not (ws / ".openbeast").exists()
