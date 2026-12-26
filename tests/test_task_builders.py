"""The task builders under evals/refs/ are the source of their committed
task JSON: an edit to a validator, an oracle or a generator without a
rebuild would leave the JSON grading with the old one. These tests run each
builder's read-only --check (review U046-4) and pin that --check writes
nothing (U046-3). 179's builder needs git and bash to regenerate its
fixture, so it gets a textual check instead: the embedded generator and the
embedded validator are exactly the sources here."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REFS = ROOT / "evals" / "refs"
TASKS = ROOT / "evals" / "tasks"


def _snapshot(*dirs: Path) -> dict:
    return {p: p.read_bytes() for d in dirs for p in sorted(d.rglob("*")) if p.is_file()
            and "__pycache__" not in p.parts}


def test_178_check_is_current_and_writes_nothing():
    arms = REFS / "178_codebase_qa" / "arms"
    before = _snapshot(arms) | {TASKS / "178_codebase_qa.json":
                                (TASKS / "178_codebase_qa.json").read_bytes()}
    r = subprocess.run([sys.executable, "-B", str(REFS / "178_codebase_qa" / "build_task.py"),
                        "--check"], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    after = _snapshot(arms) | {TASKS / "178_codebase_qa.json":
                               (TASKS / "178_codebase_qa.json").read_bytes()}
    assert after == before


def test_178_check_reports_a_stale_arm(tmp_path):
    """A hand-edited arm is reported by --check, not overwritten."""
    work = tmp_path / "evals"
    shutil.copytree(REFS / "178_codebase_qa", work / "refs" / "178_codebase_qa",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (work / "tasks").mkdir()
    shutil.copy(TASKS / "178_codebase_qa.json", work / "tasks")
    arm = work / "refs" / "178_codebase_qa" / "arms" / "wrong_q7_sorted.json"
    arm.write_text("{}\n")
    r = subprocess.run([sys.executable, "-B", str(work / "refs" / "178_codebase_qa" / "build_task.py"),
                        "--check"], capture_output=True, text=True, timeout=120)
    assert r.returncode == 1
    assert "wrong_q7_sorted.json" in r.stdout and "178_codebase_qa.json" not in r.stdout
    assert arm.read_text() == "{}\n"


def test_183_check_is_current_and_flags_a_stale_json(tmp_path):
    r = subprocess.run([sys.executable, "-B", str(REFS / "183_heston_little_trap" / "build.py"),
                        "--check"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    work = tmp_path / "evals"
    shutil.copytree(REFS / "183_heston_little_trap", work / "refs" / "183_heston_little_trap",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (work / "tasks").mkdir()
    stale = work / "tasks" / "183_heston_little_trap.json"
    stale.write_text("{}\n")
    r = subprocess.run([sys.executable, "-B", str(work / "refs" / "183_heston_little_trap" / "build.py"),
                        "--check"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and "stale" in r.stdout
    assert stale.read_text() == "{}\n"


def test_179_embeds_its_generator_and_validator_verbatim():
    task = json.loads((TASKS / "179_git_bisect_revert.json").read_text())
    here = REFS / "179_git_bisect_revert"
    gen = (here / "gen_repo.py").read_text()
    assert task["setup"].endswith("<<'GEN179_EOF'\n" + gen + "GEN179_EOF")
    embedded = task["validation"]["script"]
    orig = re.search(r'^ORIG = "([0-9a-f]{40})"$', embedded, re.M).group(1)
    bad = re.search(r'^BAD = "([0-9a-f]{40})"$', embedded, re.M).group(1)
    r1, r2 = re.search(r"^R1, R2 = (\d+), (\d+)", embedded, re.M).groups()
    val = ((here / "validator.py").read_text()
           .replace("@@ORIG@@", orig).replace("@@BAD@@", bad)
           .replace("@@R1@@", r1).replace("@@R2@@", r2))
    assert val == embedded
