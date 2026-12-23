"""evals/solve_rate/select_sets.py: the sub-manifests it writes must pass the
same validation run_eval applies at start (suite_manifest.validate_manifest).

2026-12-23: they kept v5.json's coverage floor (12 categories x 6 languages),
so run_eval refused every solve-rate repeat of a 15-unit set in about a second.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EVALS = os.path.join(os.path.dirname(HERE), "evals")
sys.path.insert(0, EVALS)
sys.path.insert(0, os.path.join(EVALS, "solve_rate"))

import select_sets  # noqa: E402
import suite_manifest  # noqa: E402


def _v5_units():
    with open(os.path.join(EVALS, "suites", "v5.json")) as f:
        return [u for u in json.load(f)["units"] if u.get("role", "scored") == "scored"]


def _write(tmp_path, ids):
    sets = [{"tag": "t", "model": "M", "weights_id": "w", "to_run": ids}]
    select_sets.write_manifests(sets, str(tmp_path))
    with open(tmp_path / "_lost-sr-t.json") as f:
        return json.load(f)


def test_small_set_passes_validation(tmp_path):
    ids = [u["id"] for u in _v5_units()][:3]
    man = _write(tmp_path, ids)
    assert [u["id"] for u in man["units"]] == ids
    assert suite_manifest.validate_manifest(man) == []
    assert set(man["coverage_floor"].values()) == {0}


def test_full_floor_would_have_refused(tmp_path):
    # The guard is real: the same three units under v5.json's own floor fail.
    man = _write(tmp_path, [u["id"] for u in _v5_units()][:3])
    with open(os.path.join(EVALS, "suites", "v5.json")) as f:
        man["coverage_floor"] = json.load(f)["coverage_floor"]
    assert any("coverage floor" in e for e in suite_manifest.validate_manifest(man))


def test_suite_version_is_kept(tmp_path):
    man = _write(tmp_path, [_v5_units()[0]["id"]])
    assert man["suite"] == "v5"
