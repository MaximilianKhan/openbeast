"""research/lowrank/experiments/24-yaqa-lite/paired_stats.py: the
paired per-chunk tool refuses unequal chunk counts unless --truncate is
given, and refuses fewer than 2 chunks instead of dividing by zero."""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PS = REPO / "research/lowrank/experiments/24-yaqa-lite/paired_stats.py"


def ppl_log(path, vals):
    path.write_text("".join(f"[{k}]{v:.4f}," for k, v in enumerate(vals, 1)))
    return path


def run(*args):
    return subprocess.run([sys.executable, str(PS), *map(str, args)],
                          capture_output=True, text=True)


def test_equal_counts_pair(tmp_path):
    a = ppl_log(tmp_path / "a.log", [10.0, 9.5, 9.2, 9.0])
    b = ppl_log(tmp_path / "b.log", [10.2, 9.8, 9.4, 9.3])
    r = run("ppl", a, b)
    assert r.returncode == 0, r.stderr
    assert "n = 4" in r.stdout


def test_unequal_counts_fatal_without_truncate(tmp_path):
    a = ppl_log(tmp_path / "a.log", [10.0, 9.5, 9.2])
    b = ppl_log(tmp_path / "b.log", [10.2, 9.8, 9.4, 9.3])
    r = run("ppl", a, b)
    assert r.returncode != 0
    assert "--truncate" in r.stderr
    r = run("ppl", a, b, "--truncate")
    assert r.returncode == 0, r.stderr
    assert "n = 3" in r.stdout and "WARNING" in r.stdout


def test_single_chunk_refused(tmp_path):
    a = ppl_log(tmp_path / "a.log", [10.0])
    b = ppl_log(tmp_path / "b.log", [10.2])
    r = run("ppl", a, b)
    assert r.returncode != 0
    assert "at least 2" in r.stderr
    assert "ZeroDivisionError" not in r.stderr
