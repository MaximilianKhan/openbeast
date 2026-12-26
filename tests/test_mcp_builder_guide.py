"""The imported mcp-builder skill teaches code that works on the stack's own SDK.

Review 2026-12 (U075-13..16): the Python guide taught SDK 1.x `FastMCP`
(gone in the pinned mcp 2.x), the transport literal `streamable_http` (2.x
accepts only `streamable-http`), a `Context` API that does not exist
(`log_info`, `elicit(prompt=, input_type=)`, `report_progress(0.25, "msg")`),
an elicitation that asked the user for an API key, and Node HTTP examples
that listened on every interface with no Host/Origin check.

The text checks always run. The SDK checks execute the guide's own code
blocks (helpers it leaves undefined are stubbed) and drive the servers through
the SDK's in-memory client; they skip where `mcp` is not installed (the
agents venv has it, pinned in agents/requirements.txt).
"""
import inspect
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "skills" / "mcp-builder" / "reference"
PY_GUIDE = (REF / "python_mcp_server.md").read_text()
NODE_GUIDE = (REF / "node_mcp_server.md").read_text()
SKILL = (ROOT / "skills" / "mcp-builder" / "SKILL.md").read_text()


def _blocks(text, lang):
    return re.findall(rf"```{lang}\n(.*?)```", text, re.S)


def _one(marker):
    hits = [b for b in _blocks(PY_GUIDE, "python") if marker in b]
    assert len(hits) == 1, (marker, len(hits))
    return hits[0]


# --- text: always ---------------------------------------------------------

def test_python_code_uses_mcp2_names_only():
    code = "\n".join(_blocks(PY_GUIDE, "python"))
    assert "mcp.server.fastmcp" not in code
    assert "FastMCP(" not in code
    assert "ctx.fastmcp" not in code
    assert "lifespan_state" not in code
    assert "log_info" not in code
    assert 'transport="streamable_http"' not in code
    assert 'transport="streamable-http"' in code


def test_python_http_example_binds_loopback():
    code = "\n".join(_blocks(PY_GUIDE, "python"))
    assert 'host=os.environ.get("OPENBEAST_BIND", "127.0.0.1")' in code
    assert not re.search(r"host\s*=\s*.0\.0\.0\.0", code)


def test_no_example_elicits_a_secret():
    for text in (PY_GUIDE, NODE_GUIDE):
        for b in _blocks(text, "python") + _blocks(text, "typescript"):
            for m in re.finditer(r"elicit\((.*?)\)", b, re.S):
                assert not re.search(r"api.?key|password|token|secret", m.group(1), re.I), m.group(0)
    assert "never elicit secrets" in PY_GUIDE.lower()


def test_node_http_examples_bind_loopback_and_check_origin():
    code = "\n".join(_blocks(NODE_GUIDE, "typescript"))
    listens = re.findall(r"app\.listen\(([^)]*)\)", code)
    assert len(listens) == 2, listens
    for args in listens:
        assert "OPENBEAST_BIND" in args or "host" in args.split(",")[1], args
    assert "const host = process.env.OPENBEAST_BIND || '127.0.0.1'" in code
    assert code.count("app.use(localOnly)") == 2
    assert "req.headers.origin" in code and "req.headers.host" in code


def test_skill_points_offline_and_at_mcpserver():
    assert "MCPServer" in SKILL and "agents/requirements.txt" in SKILL
    assert 'source="mcp"' in SKILL
    assert "18 tools" not in SKILL
    assert "agents/runner.py`)" not in (REF / "evaluation.md").read_text()


# --- the installed SDK -----------------------------------------------------

try:
    import anyio
    import mcp.server.mcpserver as mcp_server_mod
except ImportError:  # no mcp 2.x here: the text checks above still ran
    mcp_server_mod = None

pytestmark_sdk = pytest.mark.skipif(mcp_server_mod is None, reason="mcp 2.x not installed")


@pytestmark_sdk
def test_every_mcp_import_in_the_guide_resolves():
    lines = [ln for b in _blocks(PY_GUIDE, "python") for ln in b.splitlines()
             if ln.startswith(("from mcp", "import mcp"))]
    assert lines
    for ln in lines:
        exec(ln, {})


@pytestmark_sdk
def test_run_signature_matches_the_guide():
    MCPServer = mcp_server_mod.MCPServer
    assert "streamable-http" in str(inspect.signature(MCPServer.run))
    with pytest.raises(ValueError):
        MCPServer("x").run(transport="streamable_http")
    assert "host" in inspect.signature(MCPServer.run_streamable_http_async).parameters
    assert "host" not in inspect.signature(MCPServer.__init__).parameters


def _client():
    from mcp.client import Client
    return Client


@pytestmark_sdk
def test_complete_example_registers_its_tool():
    pytest.importorskip("httpx")  # the example imports it; mcp 2.x does not require it
    g = {}
    exec(_one("example_search_users").replace('if __name__ == "__main__":', "if False:"), g)
    tools = anyio.run(g["mcp"].list_tools)
    assert [t.name for t in tools] == ["example_search_users"]
    assert tools[0].annotations.read_only_hint is True


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytestmark_sdk
def test_context_example_progress_logging_and_confirm_elicitation():
    import mcp.types as types
    Client = _client()
    deleted = []

    async def search_api(q):
        return [q]

    async def api_delete(rid):
        deleted.append(rid)

    g = {"search_api": search_api, "format_results": lambda r: ",".join(r),
         "api_delete": api_delete}
    exec(_one("delete_record"), g)
    server = g["mcp"]

    def answer(action, content=None):
        async def cb(context, params):
            return types.ElicitResult(action=action, content=content)
        return cb

    async def main():
        async with Client(server, elicitation_callback=answer("accept", {"confirm": True}),
                          raise_exceptions=True, mode="legacy") as c:
            r = await c.call_tool("advanced_search", {"query": "q1"})
            assert r.content[0].text == "q1"
            r = await c.call_tool("delete_record", {"record_id": "r1"})
            assert r.content[0].text == "Deleted record r1."
        async with Client(server, elicitation_callback=answer("decline"),
                          raise_exceptions=True, mode="legacy") as c:
            r = await c.call_tool("delete_record", {"record_id": "r2"})
            assert r.content[0].text.startswith("Not deleted")

    anyio.run(main)
    assert deleted == ["r1"]


@pytestmark_sdk
def test_lifespan_example_receives_the_server():
    Client = _client()

    class DB:
        async def query(self, q):
            return [q]

        async def close(self):
            pass

    async def connect_to_database():
        return DB()

    g = {"MCPServer": mcp_server_mod.MCPServer, "Context": mcp_server_mod.Context,
         "connect_to_database": connect_to_database, "load_configuration": dict,
         "format_results": lambda r: ",".join(r)}
    exec(_one("app_lifespan"), g)

    async def main():
        async with Client(g["mcp"], raise_exceptions=True) as c:
            r = await c.call_tool("query_data", {"query": "z"})
            assert r.content[0].text == "z"

    anyio.run(main)
