"""tests/verify_agent_spawn.py is a manual research script (it needs a
served model); this pins the parts that need no model: the endpoint and
key handling, and that its CASES still label the router decision set."""
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

import verify_agent_spawn as vas  # noqa: E402


def test_endpoint_comes_from_the_base_url():
    assert vas.chat_url("http://127.0.0.1:8000/v1/") == "http://127.0.0.1:8000/v1/chat/completions"
    assert vas.chat_url(vas.DEFAULT_URL) == "http://127.0.0.1:8080/v1/chat/completions"


def test_bearer_only_when_a_key_is_set():
    assert "Authorization" not in vas.request_headers("")
    assert vas.request_headers("k1")["Authorization"] == "Bearer k1"


def test_start_agent_offers_the_real_parameters():
    (sa,) = [t for t in vas.MCP_TOOLS if t["function"]["name"] == "start_agent"]
    props = set(sa["function"]["parameters"]["properties"])
    tree = ast.parse((ROOT / "agents" / "mcp_server.py").read_text())
    (fn,) = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "start_agent"]
    assert props == {a.arg for a in fn.args.args}, "the copied start_agent schema drifted"


def test_cases_still_label_the_router_decision_set():
    rows = [json.loads(line) for line in
            (ROOT / "evals/decisions/router.spawn_intent/test.jsonl").read_text().splitlines()
            if line.strip()]
    battery = {r["input"]["user_turn"]: r["label"] for r in rows
               if r.get("group") == "battery-verify_agent_spawn"}
    expected = {p: ("spawn" if kind == "spawn" else "inline") for p, kind in vas.CASES}
    assert battery == expected
