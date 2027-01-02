"""Check the historical inventory without running submitted code."""

from collections import Counter
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))

import v5_inventory as audit  # noqa: E402


def test_duplicate_changes_rejected_even_with_zero_net_delta():
    entry = dict(file="saved.json", unit="u", passed=True)
    with pytest.raises(ValueError, match="duplicate verdict"):
        audit.index_changes([entry, dict(entry, passed=False)])


def test_unmatched_entry_rejected():
    with pytest.raises(ValueError, match="unmatched verdicts"):
        audit.archive(audit.board.load_board(), {("invented.json", "u"): True})


def test_seed_drift_is_rejected_and_ledger_restored():
    spec = audit.board.load_board()
    loader = audit.board.load_regrades
    spec["solve_rate"][0]["repeats"].clear()
    with pytest.raises(ValueError, match="seed archive differs"):
        audit.snapshot(spec, loader(), True)
    assert audit.board.load_regrades is loader


def test_v51_inventory():
    data = audit.inventory()
    rows = data["archive"]
    assert len(rows) == len({(x["file"], x["unit"]) for x in rows})
    counts = Counter((r["kind"], r["unit"], r["revised"]) for r in rows
                     if r["raw"] != r["revised"])
    assert counts == {
        ("board", "122_gemm_blocked_d", True): 31,
        ("seed", "122_gemm_blocked_d", True): 34,
        ("board", "192_pike_regex", True): 2,
        ("board", "124_rkf45", False): 15,
        ("seed", "124_rkf45", False): 7,
    }
    for kind, n, files, failures in (("board", 6852, 110, 1498), ("seed", 1114, 59, 472),
                                     ("diagnostic", 306, 7, 194)):
        group = [x for x in rows if x["kind"] == kind]
        assert len(group) == n
        assert len({x["file"] for x in group}) == files
        assert sum(not x["raw"] for x in group) == failures
    local = [x for x in data["runs"] if not x["reference"]]
    assert len(local) == 95
    assert [sum(x[k] for x in local) for k in ("before", "after")] == [5290, 5308]
    assert len(data["seeds"]) == 50
    assert [sum(x[k]["P"] for x in data["seeds"]) for k in ("before", "after")] == [611, 638]
    assert all(x["before"]["-"] == x["after"]["-"] for x in data["seeds"])
    text = (ROOT / "docs/reports/V5_REGRADES_2027-01-02.md").read_text(encoding="utf-8")
    assert len(data["models"]) == 14
    assert "\n".join(map(audit.model_line, data["models"])) in text
