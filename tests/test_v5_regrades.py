"""A regrade must match its raw artifact without mutating measured data."""

import hashlib
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import v5_board as board


@pytest.fixture
def sample(tmp_path):
    p = tmp_path / "run.json"
    p.write_bytes(b"archived")
    e = dict(file=p.name, unit="u", passed=True, verified_replays=2,
             file_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
             source_sha256="a" * 64, original_output="failed",
             validation_output="OK: passed")
    return p, e, {"u": dict(passed=False, validation_output="failed", tokens_completion=9)}


def test_regrade_copies_original(sample):
    p, e, rows = sample
    new = board.apply_regrades(rows, p, [e])
    assert new["u"]["passed"] and not rows["u"]["passed"]
    assert new["u"]["tokens_completion"] == 9
    assert new["u"]["original_validation_output"] == "failed"
    with pytest.raises(ValueError):
        board.apply_regrades(rows, p, [e, e])
    p.write_bytes(b"modified")
    with pytest.raises(ValueError):
        board.apply_regrades(rows, p, [e])


@pytest.mark.parametrize("change", [
    dict(verified_replays=1), dict(source_sha256=""), dict(passed=1),
    dict(original_output="another verdict"), dict(validation_output="FAIL: failed"),
    dict(unit="missing"), dict(passed=False),
])
def test_stale_or_unsupported_regrade(sample, change):
    p, e, rows = sample
    with pytest.raises(ValueError):
        board.apply_regrades(rows, p, [dict(e, **change)])
