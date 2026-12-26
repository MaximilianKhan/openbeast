"""The archived v3.5 task generators in evals/scripts/ never write into the
live evals/tasks: importing them writes nothing, --out is required, and the
repo's own evals/tasks is refused (review finding U052-11)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "evals" / "scripts"
TASKS = ROOT / "evals" / "tasks"
GENERATORS = {"easy_setups.py": 5, "medium_setups.py": 9, "hard_setups.py": 6}


def _tasks_mtimes() -> dict[str, int]:
    return {p.name: p.stat().st_mtime_ns for p in TASKS.glob("*.json")}


@pytest.mark.parametrize("name", sorted(GENERATORS))
def test_import_writes_nothing(name):
    before = _tasks_mtimes()
    spec = importlib.util.spec_from_file_location(f"_gen_{name[:-3]}", SCRIPTS / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert _tasks_mtimes() == before


@pytest.mark.parametrize("name", sorted(GENERATORS))
def test_out_required_and_live_tasks_refused(name):
    before = _tasks_mtimes()
    for argv in ([], ["--out", str(TASKS)], ["--out", str(TASKS / ".." / "tasks")]):
        r = subprocess.run([sys.executable, str(SCRIPTS / name), *argv],
                           capture_output=True, text=True, timeout=60)
        assert r.returncode != 0, (argv, r.stdout)
    assert _tasks_mtimes() == before


@pytest.mark.parametrize("name,count", sorted(GENERATORS.items()))
def test_writes_into_out_dir(name, count, tmp_path):
    out = tmp_path / "regen"
    r = subprocess.run([sys.executable, str(SCRIPTS / name), "--out", str(out)],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    files = sorted(out.glob("*.json"))
    assert len(files) == count
    for f in files:
        assert json.loads(f.read_text())["variants"]
