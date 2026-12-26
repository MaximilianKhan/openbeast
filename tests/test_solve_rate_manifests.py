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


# --- select(): a synthetic board (review findings U052-13, U052-14) ---------

import pytest  # noqa: E402

_STRATA = "qwen4-35b-a3b-sc117-abliterated-strata-balanced"


def _synthetic(monkeypatch, rows, wid="w-new"):
    """Three units, a fixed ranked row per model, and the runs given."""
    units = [u["id"] for u in _v5_units()][:3]
    manifest = {u: {} for u in units}
    monkeypatch.setattr(select_sets, "load_runs", lambda: (manifest, rows))
    monkeypatch.setattr(select_sets, "rasch",
                        lambda us, rs: ({r["id"]: 0.0 for r in rs}, {u: 0.0 for u in us}))
    monkeypatch.setattr(select_sets.v5_board, "build",
                        lambda: {"best": [{"model": "M", "weights_id": wid, "id": "M-T2",
                                           "reference": False}]})
    monkeypatch.setitem(select_sets.PLAN, wid, ("new", "T2", "spark"))
    return units


def _run(rid, units, wid="w-new", sibling=True, secs=True):
    return {"id": rid, "key": ("M", wid), "weights_id": wid, "sibling": sibling, "jobs": 4,
            "obs": {u: True for u in units},
            "secs": {u: 100.0 for u in units} if secs else {}}


def test_new_model_without_siblings_is_a_clear_error(monkeypatch):
    units = [u["id"] for u in _v5_units()][:3]
    _synthetic(monkeypatch, [_run("M-T2", units, sibling=False)])
    with pytest.raises(SystemExit) as e:
        select_sets.select()
    assert "w-new" in str(e.value) and "no sibling rows" in str(e.value)


def test_untimed_siblings_fall_back_to_the_manifest_estimate(monkeypatch):
    units = [u["id"] for u in _v5_units()][:3]
    _synthetic(monkeypatch, [_run("M-T2", units, secs=False), _run("M-T2b", units, secs=False)])
    _manifest, sets = select_sets.select()
    est = select_sets.load_est_s()
    # p = 0.5 for every unit in the stub, so the whole manifest is the band
    assert sets[0]["unit_s_per_repeat"] == round(sum(est[u] for u in units))


def test_strata_set_records_its_serve_override(monkeypatch):
    units = [u["id"] for u in _v5_units()][:3]
    _synthetic(monkeypatch, [_run("Q4ST-T2", units, wid=_STRATA)], wid=_STRATA)
    monkeypatch.setitem(select_sets.PLAN, _STRATA, ("q4st", "Q4_T2", "5090"))
    _manifest, sets = select_sets.select()
    assert sets[0]["arm"] == "Q4_T2"
    assert "Strata" in sets[0]["serve_override"] and "--skip-preflight" in sets[0]["serve_override"]

