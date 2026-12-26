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


def _copy_188(tmp_path) -> Path:
    here = tmp_path / "evals" / "refs" / "188_gmm_em"
    shutil.copytree(REFS / "188_gmm_em", here, ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "evals" / "tasks").mkdir()
    return here


def test_188_check_passes_and_the_task_json_is_current(tmp_path):
    """--check re-derives the tolerance margins over both pass_* solutions
    (flag, trace and parameters); a rebuild from these sources, in a scratch
    copy, gives the committed task JSON byte for byte (review U047-6)."""
    r = subprocess.run([sys.executable, "-B", str(REFS / "188_gmm_em" / "build_task.py"), "--check"],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "worst parameter deviation" in r.stdout
    print(r.stdout.splitlines()[-1])
    here = _copy_188(tmp_path)
    r = subprocess.run([sys.executable, "-B", str(here / "build_task.py")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    built = json.loads((tmp_path / "evals" / "tasks" / "188_gmm_em.json").read_text())
    committed = json.loads((TASKS / "188_gmm_em.json").read_text())
    # The sample output is the reference's own run, so its last digits follow
    # the platform's libm (the committed JSON was built on macOS; Linux differs
    # in the 16th digit). Everything else, the validator included, is exact.
    out_rx = r"sample_output\.json <<'GMMEOF'\n(.*)\nGMMEOF$"
    sb, sc = (re.search(out_rx, t["setup"], re.S) for t in (built, committed))
    assert built["setup"][:sb.start(1)] == committed["setup"][:sc.start(1)]
    assert _close(json.loads(sb.group(1)), json.loads(sc.group(1)))
    built.pop("setup"), committed.pop("setup")
    assert built == committed


def _close(a, b) -> bool:
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(map(_close, a, b))
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(_close(a[k], b[k]) for k in a)
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1e-12 * max(1.0, abs(b))
    return a == b


def test_188_make_wrongs_regenerates_the_committed_arms(tmp_path):
    """Every wrong_*.py / slow_*.py arm is generated from gmm.py, and the
    committed copies are exactly what the generator writes (review U047-3,
    U047-4): a hand edit, or an arm the generator does not know, fails here."""
    here = _copy_188(tmp_path)
    arms = sorted(p.name for p in here.glob("wrong_*.py")) + sorted(p.name for p in here.glob("slow_*.py"))
    for name in arms:
        (here / name).unlink()
    r = subprocess.run([sys.executable, "-B", str(here / "make_wrongs.py"), str(here)],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    for name in arms:
        assert (here / name).is_file(), f"make_wrongs.py does not write {name}"
        assert (here / name).read_bytes() == (REFS / "188_gmm_em" / name).read_bytes(), name
    made = sorted(p.name for p in here.glob("wrong_*.py")) + sorted(p.name for p in here.glob("slow_*.py"))
    assert made == arms
