"""evals/solve_rate/board_import.py: a model's finished solve-rate repeats become its board.json
"solve_rate" entry in one command, and every committed entry that lists its "files" is rebuilt
from them here, letter for letter (docs/reports/SOLVE_RATE_PLAN-2026-12-21.md, sections 2 and 3)."""
import json
import os
import sys
from argparse import Namespace

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "evals"))
sys.path.insert(0, os.path.join(REPO, "evals", "solve_rate"))

import board_import  # noqa: E402
import v5_board  # noqa: E402

TAGS = {s["weights_id"]: s["tag"] for s in board_import.load_sets()["sets"]}


def _committed_with_files():
    bd = v5_board.load_board()
    ids = {r["id"]: r for r in bd["runs"]}
    return [(e, TAGS[ids[e["run"]]["weights_id"]]) for e in bd.get("solve_rate", []) if e.get("files")]


@pytest.mark.parametrize("entry,tag", _committed_with_files(), ids=lambda x: x if isinstance(x, str) else x["run"])
def test_committed_entry_rebuilds_from_its_files(entry, tag):
    a = Namespace(tag=tag, run=entry["run"], platform=entry["platform"], recipe=entry["recipe"],
                  date=entry["date"], report=entry["report"], note=entry.get("note"), copy=True,
                  exclusions=[os.path.join(REPO, x) for x in entry.get("exclusions", [])])
    paths = [board_import.resolve(f) for f in entry["files"]]
    got = board_import.entry_for(a, v5_board.load_board(), v5_board.load_manifest(), board_import.load_sets(), paths)
    for k in ("repeats", "fixed", "headline", "k", "seeds", "files", "model", "arm"):
        assert got[k] == entry[k], k


def test_every_committed_entry_lists_its_files():
    """From the 2026-12-25 campaign on, every entry carries its repeats' result files."""
    bd = v5_board.load_board()
    assert {e["run"] for e in bd["solve_rate"]} == {e["run"] for e, _ in _committed_with_files()}


def test_committed_files_are_scrubbed():
    for f in os.listdir(board_import.RESULTS_DIR):
        with open(os.path.join(board_import.RESULTS_DIR, f), encoding="utf-8") as fh:
            text = fh.read()
        assert not board_import.TAILNET.search(text), f
        assert not board_import.HOME.search(text), f


def _results(d, name, seed, rows):
    p = os.path.join(d, name)
    with open(p, "w") as f:
        json.dump({"timestamp": "2026-12-24T10:00:00", "harness": {"era": "e1", "agent_switches": {"seed": seed}},
                   "runtime": {"openbeast_dirty": False}, "base_url": "https://box.tail0000.ts.net:8443/v1",
                   "tasks": [{"id": u, "passed": ok, "agent_exit_code": 0, "tokens_completion": 10,
                              "agent_seed": seed, **extra} for u, ok, extra in rows]}, f)
    return p


def test_repeats_merge_reruns_and_withhold_exclusions(tmp_path):
    """A rerun file replaces only an infrastructure row of its seed; an exclusions entry withholds its
    file's row (a '-'); a seed without a file refuses the import."""
    d = str(tmp_path)
    seeds = [1, 2]
    files = [_results(d, "eval-x-r1-20261224-100000.json", 1, [("a", True, {}), ("b", False, {})]),
             _results(d, "eval-x-r2-20261224-110000.json", 2,
                      [("a", True, {}), ("b", False, {"api_errors": 3, "reason": "server_error"})]),
             _results(d, "eval-x-r2-20261224-120000.json", 2, [("b", True, {})])]
    reps, by_seed = board_import.build_repeats(
        files, seeds, [{"unit": "a", "file": "eval-x-r1-20261224-100000.json", "reason": "contaminated"}])
    assert reps == {"a": "-P", "b": "FP"}
    assert by_seed[2] == ["eval-x-r2-20261224-110000.json", "eval-x-r2-20261224-120000.json"]
    with pytest.raises(SystemExit):
        board_import.build_repeats(files[:1], seeds, [])


def test_copy_scrubs_host_names(tmp_path, monkeypatch):
    out = tmp_path / "results"
    monkeypatch.setattr(board_import, "RESULTS_DIR", str(out))
    p = _results(str(tmp_path), "eval-y-r1-20261224-100000.json", 1, [("a", True, {})])
    board_import.copy_scrubbed([p])
    text = (out / "eval-y-r1-20261224-100000.json").read_text()
    assert ".ts.net" not in text and "box.tailnet.example" in text
    bad = _results(str(tmp_path), "eval-z-r1-20261224-100000.json", 1, [("a", True, {"validation_output": "/home/someone/x/"})])
    with pytest.raises(SystemExit):
        board_import.copy_scrubbed([bad])
