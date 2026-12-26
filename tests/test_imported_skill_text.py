"""The imported process skills tell the truth about OpenBeast (review 2026-12-25, S8-18).

An imported skill is authoritative context for the local model, so an
instruction it cannot follow (a model argument start_skill_agent does not
take, a path that does not exist, a frontmatter name the gate rejects) is a
wasted or misleading turn. These pins catch the text drifting back.
"""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import skill_import  # noqa: E402


def _start_skill_agent_params() -> set[str]:
    tree = ast.parse((ROOT / "agents" / "mcp_server.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "start_skill_agent":
            a = node.args
            return {x.arg for x in a.args + a.kwonlyargs}
    raise AssertionError("start_skill_agent not found in agents/mcp_server.py")


def test_executing_plans_routes_the_reviewer_by_a_real_argument():
    body = (SKILLS / "executing-plans" / "SKILL.md").read_text()
    params = _start_skill_agent_params()
    if "model" not in params:
        assert "Specify the model" not in body
        assert "base_url" in params and "base_url=" in body


def test_writing_skills_template_name_passes_the_gate():
    body = (SKILLS / "writing-skills" / "SKILL.md").read_text()
    names = re.findall(r"^name: (\S+)$", body.split("\n---\n", 1)[1], re.M)
    assert names, "the frontmatter template is gone"
    for name in names:
        assert skill_import.NAME_RE.match(name), name


def test_writing_skills_examples_cite_skills_that_exist():
    cited = set()
    for md in (SKILLS / "writing-skills" / "examples").glob("*.md"):
        cited |= set(re.findall(r"\bskills/([A-Za-z0-9_.\[\]-]+)", md.read_text()))
    assert cited
    for name in cited:
        assert (SKILLS / name).exists(), f"skills/{name} does not exist"


def test_ledger_points_at_the_gate_design_and_hashes_like_verify():
    ledger = (SKILLS / "REMOTE_PROVENANCE.md").read_text()
    assert "docs/EXTERNAL_SKILLS_PLAN.md" in ledger
    assert (ROOT / "docs" / "EXTERNAL_SKILLS_PLAN.md").exists()
    hand = next(l for l in ledger.splitlines() if "find . -type f" in l)
    assert f"-not -path '*/{skill_import.BYTECODE_DIR}/*'" in hand
