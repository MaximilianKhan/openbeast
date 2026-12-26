#!/usr/bin/env python3
"""Suite-stats generator checks + doc-drift guard.

  - collect() agrees with a naive recount of evals/tasks/*.json
  - headline docs (README.md, evals/README.md, AGENTS.md) cite the CURRENT
    base-task, effective-unit and scored-unit counts — the "313 / 323 / 223 units" drift class can't
    come back silently
  - every render mode produces output containing the headline numbers

Run: pytest tests/test_suite_stats.py
"""

import glob
import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "evals"))

import suite_stats  # noqa: E402


def naive_counts():
    base = units = 0
    for path in glob.glob(os.path.join(REPO, "evals", "tasks", "*.json")):
        with open(path) as f:
            spec = json.load(f)
        base += 1
        units += len(spec["variants"]) if spec.get("variants") else 1
    return base, units


def test_collect_matches_naive_recount():
    s = suite_stats.collect()
    base, units = naive_counts()
    assert s["base_tasks"] == base
    assert s["effective_units"] == units
    assert sum(s["difficulty_units"].values()) == units
    assert sum(s["language_units"].values()) == units


def test_docs_cite_current_counts():
    """The real guard: --check exits 0 only when README, evals/README and AGENTS.md cite
    the current headline numbers."""
    r = subprocess.run(
        [sys.executable, os.path.join(REPO, "evals", "suite_stats.py"), "--check"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, f"doc drift detected:\n{r.stdout}{r.stderr}"


def test_render_modes_contain_headlines():
    s = suite_stats.collect()
    for text in (suite_stats.render_text(s), suite_stats.render_markdown(s)):
        assert str(s["base_tasks"]) in text
        assert str(s["effective_units"]) in text


def test_variantless_task_keeps_its_language():
    """179_git_bisect_revert is variant-less and declares language shell: it
    is one shell unit, not a python one (review U030-3)."""
    with open(os.path.join(REPO, "evals", "tasks", "179_git_bisect_revert.json")) as f:
        assert json.load(f)["language"] == "shell"
    s = suite_stats.collect()
    assert s["language_units"]["shell"] == 1
    naive_py = 0
    for path in glob.glob(os.path.join(REPO, "evals", "tasks", "*.json")):
        with open(path) as f:
            spec = json.load(f)
        if spec.get("variants"):
            naive_py += sum(1 for v in spec["variants"] if v.get("language", "python") == "python")
        elif (spec.get("language") or "python").lower() == "python":
            naive_py += 1
    assert s["language_units"]["python"] == naive_py


def test_check_covers_agents_md_and_its_phrasings(tmp_path, monkeypatch, capsys):
    """--check reads AGENTS.md and the 'N scored units' and 'N-task / M-unit'
    phrasings (review U030-4): a stale count in either fails it."""
    assert "AGENTS.md" in suite_stats.CHECKED_DOCS
    s = suite_stats.collect()
    m = s["manifest"]
    lib = f"{s['base_tasks']}-task / {s['effective_units']}-unit"
    good = f"v5: {m['scored_units']} scored\nunits, a {lib} library.\n"
    monkeypatch.setattr(suite_stats, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(suite_stats, "CHECKED_DOCS", ["A.md"])
    (tmp_path / "A.md").write_text(good)
    assert suite_stats.check_docs(s) == 0
    for stale in (f"{m['scored_units'] + 1} scored units",
                  f"{s['base_tasks'] - 1}-task / {s['effective_units']}-unit",
                  f"{s['base_tasks']}-task / {s['effective_units'] + 3}-unit"):
        (tmp_path / "A.md").write_text(good + stale + "\n")
        assert suite_stats.check_docs(s) == 1, stale
    assert "DRIFT in A.md" in capsys.readouterr().out
