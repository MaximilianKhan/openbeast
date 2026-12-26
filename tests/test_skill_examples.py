"""Skill examples must not shadow eval tasks (review finding U074-1).

A skill is context the local model reads while it works. When a skill's
worked example uses the same function as an eval task (api-design once used
`historical_var`, the entry point of evals/tasks/42_value_at_risk.json, with
values that contradicted that task's interpolation rule), a model that loads
the skill during that unit is handed a competing, wrong specification.

This test collects every snake_case function a task's prompt asks for (an
identifier with an underscore followed by "(") and fails if any skill
document defines or calls one. Offline and cheap: it only reads files.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CALL = re.compile(r"\b([A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]*)\s*\(")


def _task_entry_points() -> dict[str, set[str]]:
    names: dict[str, set[str]] = {}
    for f in sorted((ROOT / "evals" / "tasks").glob("*.json")):
        data = json.loads(f.read_text())
        # A multi-language task keeps its prompts in its variants.
        texts = [data.get("task", "")] + [
            v.get("task", "") for v in data.get("variants", []) if isinstance(v, dict)]
        for text in texts:
            for name in CALL.findall(text):
                names.setdefault(name, set()).add(f.name)
    return names


def _skill_docs() -> list[Path]:
    skills = ROOT / "skills"
    return sorted(skills.glob("*/SKILL.md")) + sorted(skills.glob("*/references/*.md"))


def test_task_entry_points_are_found():
    names = _task_entry_points()
    # Guards the extractor itself: if the task format changes and nothing is
    # collected, the collision check below would pass vacuously.
    assert "historical_var" in names
    assert len(names) > 20


def test_no_skill_reuses_an_eval_task_function():
    names = _task_entry_points()
    hits = []
    for doc in _skill_docs():
        used = set(CALL.findall(doc.read_text()))
        for name in sorted(used & names.keys()):
            hits.append(f"{doc.relative_to(ROOT)}: {name} "
                        f"(task {', '.join(sorted(names[name]))})")
    assert not hits, ("skill examples reuse eval task functions; pick an "
                      "unrelated example:\n" + "\n".join(hits))
