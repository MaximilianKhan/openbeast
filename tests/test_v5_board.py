#!/usr/bin/env python3
"""evals/v5_board.py: the v5 leaderboard (best configuration per model).

  - each model shows once per exact weights, with its best configuration by
    SCORE; two quantizations of one model are two rows
  - every run names a weights.json entry, which is validated and rendered
  - a repair run supersedes infrastructure rows and never a real verdict
  - a reference ledger is marked as a ceiling and never ranked
  - every run's token usage is totalled, per unit and per pass, with the
    units that recorded none counted
  - rendering is idempotent, and the committed docs match the generator
    (the CI drift gate)

Run: pytest tests/test_v5_board.py
"""

import json
import math
import statistics
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "evals"))

import pytest

import v5_board

# A three-unit manifest: one two-language base (python + go) and one singleton.
MANIFEST = {
    "1_a_py": {"base": "task-1", "lang": "python", "difficulty": "hard", "k": 2},
    "1_a_go": {"base": "task-1", "lang": "go", "difficulty": "hard", "k": 2},
    "2_b": {"base": "task-2", "lang": "python", "difficulty": "medium", "k": 1},
}
CNFP = "Could not find platform independent libraries <prefix>"


def wentry(model, label, **kw):
    w = {"model": model, "label": label, "repo": f"org/{model.replace(' ', '-')}",
         "revision": "a" * 40, "revision_kind": "hub", "format": "EXL3", "bpw": 2.9,
         "variant": "v1", "abliterated": False, "engine": "TensorFold", "engine_version": "x",
         "drafter": None, "kv_dtype": "fp8", "hosts": "2× DGX Spark", "evidence": "test"}
    w.update(kw)
    return w


WEIGHTS = {
    "m-29": wentry("Model M", "EXL3 2.9 bpw · v1 · stock"),
    "n-4": wentry("Model N", "EXL3 4 bpw · ablit · abliterated", bpw=4, abliterated=True),
    "ref": wentry("Ref Model", "hosted", repo=None, revision=None, revision_kind="hosted",
                  format="hosted API", bpw=None),
}


def row(uid, passed, **kw):
    r = {"id": uid, "passed": passed, "role": "scored", "elapsed_seconds": 60.0,
         "tokens_completion": 100, "agent_exit_code": 0, "validation_output": "ok" if passed else "FAIL"}
    r.update(kw)
    return r


def results(tasks, ts="2026-11-16T10:00:00", **header):
    return {"timestamp": ts, "suite_version": "v5", "harness": {"arm": "L0", "board_arm": "L0"},
            "tasks": tasks, **header}


def write(d, name, obj):
    path = os.path.join(d, name)
    with open(path, "w") as f:
        if name.endswith(".jsonl"):
            f.write("\n".join(json.dumps(r) for r in obj) + "\n")
        else:
            json.dump(obj, f)
    return name


def board(tmp_path):
    d = str(tmp_path)
    runs = [
        {"id": "M-weak", "model": "Model M", "weights_id": "m-29", "config": "bare",
         "files": [write(d, "m1.json", results([row("1_a_py", True), row("1_a_go", False),
                                                 row("2_b", False)]))]},
        {"id": "M-strong", "model": "Model M", "weights_id": "m-29", "config": "thinking on",
         "files": [write(d, "m2.json", results([row("1_a_py", True), row("1_a_go", True),
                                                 row("2_b", True)], ts="2026-11-17T10:00:00",
                                                wall_scale=2.0))]},
        {"id": "N", "model": "Model N", "weights_id": "n-4", "config": "bare",
         "files": [write(d, "n.json", results([row("1_a_py", True), row("1_a_go", False),
                                                row("2_b", True)]))]},
        {"id": "REF", "model": "Ref Model", "weights_id": "ref", "config": "other scaffold", "reference": True,
         "files": [write(d, "ref.jsonl", [
             {"unit": u, "passed": True, "indeterminate": False, "elapsed_s": 30.0,
              "over_budget": u == "2_b", "graded_at": 1794860750.0} for u in MANIFEST])]},
    ]
    return {"runs": runs, "not_yet_run": ["Model Q"]}


def test_best_configuration_per_model(tmp_path):
    b = v5_board.build(board(tmp_path), base_dir=str(tmp_path), manifest=MANIFEST, weights=WEIGHTS)
    best = {r["model"]: r for r in b["best"]}
    assert len(b["best"]) == 3                    # one row per model, not per run
    assert best["Model M"]["id"] == "M-strong"
    assert best["Model M"]["passed"] == 3 and best["Model M"]["score"] == 100.0
    assert best["Model M"]["experiment"] == ["wall ×2"]
    assert best["Model N"]["experiment"] == []
    # ranked: M (100) above N, reference last whatever its score
    assert [r["model"] for r in b["best"]] == ["Model M", "Model N", "Ref Model"]
    assert best["Model N"]["by_lang"] == {**{k: (0, 0) for k, _ in v5_board.LANGS},
                                          "python": (2, 2), "go": (0, 1)}


def test_repair_supersedes_infra_rows_only(tmp_path):
    d = str(tmp_path)
    main = write(d, "main.json", results([
        row("1_a_py", False, tokens_completion=0, elapsed_seconds=0.0, agent_exit_code=1,
            validation_output=CNFP),                         # agent never started
        row("1_a_go", False, validation_output=CNFP),         # validator never started
        row("2_b", False),                                    # a real fail
    ]))
    repair = write(d, "repair.json", results([row("1_a_py", True), row("1_a_go", True),
                                              row("2_b", True)], ts="2026-11-16T12:00:00"))
    _, rows = v5_board.merge_runs([os.path.join(d, main), os.path.join(d, repair)])
    assert rows["1_a_py"]["passed"] and rows["1_a_go"]["passed"]
    assert not rows["2_b"]["passed"]                         # never re-rolled
    # ...and an infra row arriving later never replaces a real verdict
    late = write(d, "late.json", results([row("2_b", False, reason="server_error")]))
    _, rows = v5_board.merge_runs([os.path.join(d, repair), os.path.join(d, late)])
    assert rows["2_b"]["passed"]


def test_unrepaired_lost_unit_counts_as_fail(tmp_path):
    d = str(tmp_path)
    f = write(d, "r.json", results([row("1_a_py", True),
                                    row("1_a_go", False, reason="validator_timeout")]))
    r = v5_board.score_run({"id": "x", "model": "m", "config": "c", "files": [f]},
                           MANIFEST, base_dir=d)
    assert r["passed"] == 1 and r["units"] == 3
    assert r["lost"] == {"1_a_go": "validator_timeout", "2_b": "missing"}
    assert "2 units lost to infrastructure, counted as fails" in v5_board._status(r)
    one = dict(r, lost={"2_b": "missing"})                # review C08-13: "1 units lost"
    assert "1 unit lost to infrastructure, counted as a fail" in v5_board._status(one)
    assert "1 units" not in v5_board._status(one)


def test_reference_is_marked_and_unranked(tmp_path):
    b = v5_board.build(board(tmp_path), base_dir=str(tmp_path), manifest=MANIFEST, weights=WEIGHTS)
    ref = b["best"][-1]
    assert ref["reference"] and ref["passed"] == 3 and ref["passed_strict_wall"] == 2
    text = v5_board.render_board(b)
    lines = [ln for ln in text.splitlines() if ln.startswith("| ")]
    assert lines[1].startswith("| 1 | 1 | **Model M**") and lines[2].startswith("| 2 | 1 | **Model N**")
    assert lines[3].startswith("| ref | — | *Ref Model* (reference)")
    assert "reference ceiling, not ranked" in lines[3]
    assert lines[4].startswith("| — | — | Model Q |  |  | not yet run on v5")
    # every row has the header's column count
    assert len({ln.count("|") for ln in lines}) == 1
    assert "2/3 at the 1× wall" in v5_board.render_runs(b)


def test_token_stats(tmp_path):
    d = str(tmp_path)
    f = write(d, "t.json", results([
        row("1_a_py", True, tokens_prompt=9000, tokens_completion=1000),
        row("1_a_go", False, tokens_prompt=3000, tokens_completion=500, stats_partial=True),
        row("2_b", True, tokens_prompt=0, tokens_completion=0),      # wall-killed, no usage
    ]))
    r = v5_board.score_run({"id": "x", "model": "m", "config": "c", "files": [f]}, MANIFEST, base_dir=d)
    assert r["tokens"] == {"prompt": 12000, "completion": 1500, "total": 13500, "units_with_data": 2,
                           "missing": 1, "partial": 1, "per_unit": 6750, "per_pass": 6750}
    # no passes: no per-pass figure; a reference ledger has no usage at all
    assert v5_board.token_stats({}, MANIFEST, 0)["per_pass"] is None
    # an exact .5 rounds half up, as the website's Math.round re-derives it
    assert v5_board._round_half_up(1000025, 50) == 20001
    assert v5_board._round_half_up(5, 2) == 3 and v5_board._round_half_up(4, 2) == 2
    b = v5_board.build(board(tmp_path), base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    ref = {r["id"]: r for r in b["runs"]}["REF"]
    assert ref["tokens"]["missing"] == 3 and ref["tokens"]["total"] == 0
    text = v5_board.render_tokens(b)
    assert "| Ref Model | REF | — | — | — | 0/3 | — | 3/3 | — | 3 | 0 |" in text
    assert "| Model M | M-strong | 0 | 300 | 300 | 3/3 | 100 | 3/3 | 100 | 0 | 0 |" in text
    assert "Completion includes thinking" in text and "re-count" in text


# --- efficiency: generated tok/s per solved question, median (IQR) -----------------------

def test_quartiles_linear_interpolation():
    q = v5_board.quartiles
    assert q([]) == {"n": 0, "p25": None, "median": None, "p75": None}          # n = 0: N/A
    assert q([5.0]) == {"n": 1, "p25": None, "median": 5.0, "p75": None}       # n = 1: median only
    assert q([3.0, 1.0]) == {"n": 2, "p25": 1.5, "median": 2.0, "p75": 2.5}    # sorted, then interpolated
    # numpy's default (type 7): 1..9 -> 3, 5, 7; an even count interpolates the median
    assert q(list(range(1, 10))) == {"n": 9, "p25": 3.0, "median": 5.0, "p75": 7.0}
    assert q([1, 2, 3, 4]) == {"n": 4, "p25": 1.75, "median": 2.5, "p75": 3.25}
    # one outlier moves the median and the IQR not at all (the reason for the shape)
    assert q([10, 11, 12, 13, 14]) == q([10, 11, 12, 13, 14000])
    assert v5_board._iqr(q([])) == "—" and v5_board._iqr(q([5.0])) == "5 (IQR N/A)"
    assert v5_board._iqr(q([1.0, 2.0, 3.0]), places=1) == "2.0 (1.5–2.5)"
    # half up, as the website's Math.round
    assert v5_board._hu(2.5) == "3" and v5_board._hu(3.5) == "4" and v5_board._hu(1234.5) == "1,235"
    assert v5_board._iqr({"n": 3, "p25": 600.0, "median": 1200.0, "p75": 1203.0}, 60, 1, " min") == "20.0 (10.0–20.1) min"


EFF_MANIFEST = {f"u{i}": {"base": f"task-{i}", "lang": "python", "difficulty": "medium", "k": 1}
                for i in range(1, 12)}


def test_efficiency_stats_edge_rules(tmp_path):
    """Every rule of the definition: S = scored passes whose row stands, with usage,
    elapsed > 0 and not from the cache; M = the same without the pass condition."""
    d = str(tmp_path)
    main = write(d, "e.json", results([
        row("u1", True, tokens_prompt=900, tokens_completion=100, elapsed_seconds=10.0),     # 100 tok/s
        row("u2", True, tokens_prompt=2700, tokens_completion=300, elapsed_seconds=10.0),    # 300 tok/s
        row("u3", True, tokens_prompt=500, tokens_completion=100, elapsed_seconds=20.0,      # wall-killed pass:
            stats_partial=True, agent_exit_code=-1),                                          # in S, partial
        row("u4", False, tokens_prompt=400, tokens_completion=0, elapsed_seconds=4.0),       # a fail: M only
        row("u5", True, tokens_prompt=0, tokens_completion=0),                               # pass, no usage
        row("u6", True, tokens_prompt=5000, tokens_completion=5000, elapsed_seconds=1.0),    # withheld: M only
        row("u7", False, reason="context_overflow", tokens_prompt=200, tokens_completion=0,  # overflow: a fail
            elapsed_seconds=2.0),
        row("u8", False, tokens_completion=0, elapsed_seconds=0.0, agent_exit_code=1,        # lost (infra):
            validation_output=CNFP, tokens_prompt=999),                                       # in neither set
        row("u9", True, tokens_prompt=100, tokens_completion=100, from_cache=True),          # cached: excluded
        row("u10", True, tokens_prompt=100, tokens_completion=100, elapsed_seconds=0.0),     # elapsed 0: excluded
        # u11 missing: in neither set
    ], jobs=4))
    run = {"id": "E", "model": "m", "config": "c", "files": [main]}
    ex = {"exclusions": [{"run": "E", "unit": "u6", "reason": "withheld"}]}
    r = v5_board.score_run(run, EFF_MANIFEST, base_dir=d, exclusions=ex)
    e = r["efficiency"]
    assert r["passed"] == 6                                     # u1 u2 u3 u5 u9 u10
    assert (e["n"], e["solved"], e["partial"], e["n_all"], e["jobs"]) == (3, 6, 1, 6, 4)
    # generated tokens / seconds per solved question: u1 10, u2 30, u3 5 (the prompt never counts)
    assert e["gen_tps"] == {"n": 3, "p25": 7.5, "median": 10.0, "p75": 20.0}
    assert e["gen_tokens"] == {"n": 3, "p25": 100.0, "median": 100.0, "p75": 200.0}
    assert e["seconds"] == {"n": 3, "p25": 10.0, "median": 10.0, "p75": 15.0}
    # M: u1 10, u2 30, u3 5, u4 0 (a fail that generated nothing), u6 5000, u7 0
    assert e["gen_tps_all"] == {"n": 6, "p25": 1.25, "median": 7.5, "p75": 25.0}
    # † coverage: 3 of 6 solved units measured
    b = {"runs": [{**r, "display": "M", "weights_id": "w", "campaign_arm": None}]}
    text = v5_board.render_efficiency(b)
    assert "| M | E | 4 | 6 | 3/6† | 10 (8–20) | 100 (100–200) | 0.2 (0.2–0.3) | 1 | 8 (1–25) (6) |" in text
    assert "† M, E: efficiency over 3/6 solved units; 3 solved units recorded no usage." in text
    assert "interquartile range" in text and "not a confidence interval" in text
    assert "Σ(x − mean)²" not in text and "± " not in text.split("How to read it")[0]
    # ‡: a wall-killed pass is inside n, so the figure is a lower bound (rule 6). The board and
    # run tables mark the cell and say so; the efficiency block has its own count column.
    assert v5_board._eff_cell(b["runs"][0]) == "10 (8–20)†‡"
    note = ("‡ M, E: 1 of the 3 measured solved units was a wall-killed pass, counted to the last "
            "reply over the full wall time, so its tok/s is a lower bound.")
    assert v5_board._eff_notes(b["runs"]) == [
        "† M, E: efficiency over 3/6 solved units; 3 solved units recorded no usage.", note]
    assert note not in text and "| 3/6† | 10 (8–20) |" in text


def test_efficiency_n_below_two_and_repair_rows(tmp_path):
    """n = 1 gives the median with the IQR N/A; n = 0 is N/A throughout. A repair
    file counts only through the merged row that stands (its r1 row replaces a lost one)."""
    d = str(tmp_path)
    main = write(d, "one.json", results([
        row("1_a_py", True, tokens_prompt=1000, tokens_completion=200, elapsed_seconds=12.0),
        row("1_a_go", False, tokens_completion=0, elapsed_seconds=0.0, agent_exit_code=1,
            validation_output=CNFP),                                              # lost, then repaired
        row("2_b", False, tokens_prompt=50, tokens_completion=50, elapsed_seconds=1.0),
    ]))
    rep = write(d, "one-r1.json", results([
        row("1_a_go", False, tokens_prompt=600, tokens_completion=0, elapsed_seconds=6.0),
        row("2_b", True, tokens_prompt=9, tokens_completion=9, elapsed_seconds=1.0),   # never re-rolls 2_b
    ], ts="2026-11-16T12:00:00"))
    e = v5_board.score_run({"id": "x", "model": "m", "config": "c", "files": [main, rep]},
                           MANIFEST, base_dir=d)["efficiency"]
    assert e["gen_tps"] == {"n": 1, "p25": None, "median": round(200 / 12, 4), "p75": None}
    assert e["n_all"] == 3 and e["gen_tps_all"]["median"] == round(200 / 12, 4)   # 0 (r1 row), 16.7, 50
    assert v5_board._iqr(e["gen_tps"]) == "17 (IQR N/A)"
    none = write(d, "none.json", results([row(u, False, tokens_prompt=10) for u in MANIFEST]))
    z = v5_board.score_run({"id": "z", "model": "m", "config": "c", "files": [none]}, MANIFEST, base_dir=d)
    assert z["efficiency"]["gen_tps"]["median"] is None and z["efficiency"]["gen_tps_all"]["n"] == 3
    assert v5_board._eff_cell(z) == "—"


def test_efficiency_of_a_reference_ledger_and_in_the_tables(tmp_path):
    b = v5_board.build(board(tmp_path), base_dir=str(tmp_path), manifest=MANIFEST, weights=WEIGHTS)
    ref = {r["id"]: r for r in b["runs"]}["REF"]["efficiency"]
    # no token usage: tok/s and tokens N/A; time per solved question over its passes
    assert ref["gen_tps"]["median"] is None and ref["gen_tokens"]["median"] is None and ref["jobs"] is None
    assert ref["seconds"] == {"n": 3, "p25": 30.0, "median": 30.0, "p75": 30.0}
    eff = v5_board.render_efficiency(b)
    assert "| Ref Model | REF | 1 (sequential, Claude Code scaffold) | 3 | 0/3 | N/A: no token usage recorded |" in eff
    for text in (v5_board.render_board(b), v5_board.render_runs(b)):
        lines = [ln for ln in text.splitlines() if ln.startswith("| ")]
        assert "| Mean / unit | Efficiency, tok/s: median (IQR) | Units at once | Date |" in lines[0]
        assert len({ln.count("|") for ln in lines}) == 1
        assert "the median over the solved questions" in text and "tokens the model generated" in text
    # the fixture's rows carry no tokens_prompt (usage not recorded) and no jobs: N/A, not 0
    assert "| 1.0 min | — | — | 2026-11-17 |" in v5_board.render_board(b)
    assert "| 0.5 min | — | — |" in v5_board.render_board(b)              # the reference row


def test_committed_board_efficiency():
    """The committed result files reproduce the efficiency figures the docs print
    (independently recomputed in the 2026-12-16 spec)."""
    runs = {r["id"]: r for r in v5_board.build()["runs"]}
    t2 = runs["DS-T2"]["efficiency"]
    assert t2["gen_tps"] == {"n": 65, "p25": 29.9061, "median": 32.577, "p75": 36.7201}
    assert (t2["solved"], t2["partial"], t2["n_all"], t2["jobs"]) == (65, 7, 71, 4)
    d14 = runs["DS1214-T2-H11"]["efficiency"]["gen_tps"]
    assert (d14["n"], d14["median"], d14["p25"], d14["p75"]) == (62, 23.5604, 21.3864, 25.2602)
    # † coverage: solved units that recorded no usage
    assert {k: (runs[k]["efficiency"]["n"], runs[k]["efficiency"]["solved"])
            for k in ("GLM-L0", "GLM-B", "GLM-C", "DS-T")} == {
        "GLM-L0": (25, 26), "GLM-B": (35, 36), "GLM-C": (47, 51), "DS-T": (55, 61)}
    ref = runs["OPUS-REF"]["efficiency"]
    assert ref["gen_tps"]["n"] == 0 and v5_board._iqr(ref["seconds"], 60, 1) == "2.8 (0.7–4.6)"
    # Units at once: every non-reference run records a positive --jobs, and the efficiency notes state the unit
    # count for each value present. No fixed set (review U091-6): a new value (a four-Spark run at 8, say)
    # passes only once the regenerated notes name it, which test_docs_are_current then holds the docs to.
    non_ref = [r for r in runs.values() if not r["reference"]]
    jobs = {r["efficiency"]["jobs"] for r in non_ref}
    assert jobs and all(type(j) is int and j > 0 for j in jobs), jobs
    units = v5_board._units_sentence(non_ref)
    assert f"in this table {units}." in v5_board.render_efficiency(v5_board.build())
    for j in jobs:
        assert re.search(rf"(^|, ){j} on the |\brows? at {j}(,|$)", units), (j, units)
    # ‡ on the rows with wall-killed passes inside n (rule 6), none on rows without
    assert {k: v5_board._eff_cell(runs[k]) for k in ("DS-T2-FA-H11", "DS1214-T2-H11", "DS-T", "DS-T2-H11-X2")} == {
        "DS-T2-FA-H11": "30 (28–33)‡", "DS1214-T2-H11": "24 (21–25)‡", "DS-T": "34 (32–37)†",
        "DS-T2-H11-X2": "30 (28–33)"}
    assert (runs["DS-T2-FA-H11"]["efficiency"]["partial"], runs["DS1214-T2-H11"]["efficiency"]["partial"]) == (6, 5)
    b = v5_board.build()
    board_md = v5_board.render_board(b)
    assert "| 30 (28–33)‡ |" in board_md and "‡ wall-killed passes are inside n" in board_md
    assert ("DS-T2-FA-H11: 6 of the 64 measured solved units were wall-killed passes, counted to the last "
            "reply over the full wall time, so their tok/s is a lower bound.") in board_md
    # the shipped defaults carry the same figure, marks and note as the board
    defaults = v5_board.render_defaults(b)
    head = next(ln for ln in defaults.splitlines() if ln.startswith("| Platform"))
    assert "| SCORE | Efficiency, tok/s: median (IQR) | Units at once | Agent setup |" in head
    assert "| Board rank | Rank SCORE | Rank passed | Passed | SCORE |" in head
    assert re.search(r"\| `DS1214D-T2-H11-CACHE-V141` \| #1 \(tier 1\) \| \*\*91\.5\*\* \[⑤\]\(#seed-average \"[^\"]+\"\) \| "
                     r"\*\*64\.2/71\*\* \[⑤\]\(#seed-average \"[^\"]+\"\) \| 65/71 \| 94\.9 \| 29 \(27–31\)‡ \| 4 \|", defaults)
    # each platform's top-ranked model is its shipped default today, so no "not the shipped default" line
    assert "is not the shipped default" not in defaults
    assert "DS1214D-T2-H11-CACHE-V141: 5 of the 65 measured solved units were wall-killed passes" in defaults
    assert "(`DS-T2`, `AGENT_PROFILE=deepseek-best`), 2026-11-19 to 2026-12-20, now the rollback" in defaults


def test_render_is_idempotent(tmp_path):
    b = v5_board.build(board(tmp_path), base_dir=str(tmp_path), manifest=MANIFEST, weights=WEIGHTS)
    doc = "intro\n<!-- v5-board:start -->\nold\n<!-- v5-board:end -->\ntail\n"
    once = v5_board.splice(doc, "v5-board", v5_board.render_board(b))
    twice = v5_board.splice(once, "v5-board", v5_board.render_board(b))
    assert once == twice and once.startswith("intro\n") and once.endswith("tail\n")
    assert v5_board.splice("no markers", "v5-board", "x") is None


RESULTS_SKELETON = "x\n" + "".join(f"<!-- {n}:start -->\n<!-- {n}:end -->\n" for n in v5_board.BLOCKS)
README_SKELETON = "x\n" + "".join(f"<!-- {n}:start -->\n<!-- {n}:end -->\n" for n in ("v5-board", "v5-solve-rate", "v5-highest"))
STUDY_SKELETON = "x\n<!-- v5-study-rows:start -->\n<!-- v5-study-rows:end -->\n"


def test_check_fails_on_a_missing_or_damaged_marker_block(tmp_path):
    """Audit 2026-12-13: a block whose end marker was damaged, or a v5-runs /
    v5-defaults block that was deleted, was skipped in silence and --check
    passed on a stale doc for ever."""
    b = v5_board.build(board(tmp_path), base_dir=str(tmp_path), manifest=MANIFEST, weights=WEIGHTS)
    root = tmp_path / "root"
    (root / "docs").mkdir(parents=True)
    readme, res = root / "HANDBOOK.md", root / "docs" / "RESULTS.md"
    readme.write_text(README_SKELETON)
    res.write_text(RESULTS_SKELETON)
    (root / "docs" / "reports").mkdir()
    study = root / v5_board.STUDY
    study.write_text(STUDY_SKELETON)
    v5_board.update_docs(b, write=True, root=str(root))
    assert v5_board.update_docs(b, write=False, root=str(root)) == []
    good_readme, good = readme.read_text(), res.read_text()
    good_study = study.read_text()

    def stale():
        return " | ".join(v5_board.update_docs(b, write=False, root=str(root)))

    # the study's Appendix A is generated too (review C05-1): a lost or
    # damaged block is drift, and RESULTS.md need not carry it
    study.write_text("x\n")
    assert f"{v5_board.STUDY}: no v5-study-rows block" in stale()
    study.write_text(good_study.replace("<!-- v5-study-rows:end -->", ""))
    assert f"{v5_board.STUDY}: damaged v5-study-rows markers" in stale()
    study.write_text(good_study)
    i, j = good.index("<!-- v5-study-rows:start -->"), good.index("<!-- v5-study-rows:end -->")
    res.write_text(good[:i] + good[j + len("<!-- v5-study-rows:end -->"):])
    assert stale() == ""

    for name in ("v5-runs", "v5-defaults"):
        i, j = good.index(f"<!-- {name}:start -->"), good.index(f"<!-- {name}:end -->")
        res.write_text(good[:i] + good[j + len(f"<!-- {name}:end -->"):])
        assert f"docs/RESULTS.md: no {name} block" in stale()
    for name in v5_board.BLOCKS:
        res.write_text(good.replace(f"<!-- {name}:end -->", f"<!-- {name}:end->"))
        assert f"docs/RESULTS.md: damaged {name} markers" in stale(), name
        res.write_text(good.replace(f"<!-- {name}:start -->", ""))
        assert f"docs/RESULTS.md: damaged {name} markers" in stale(), name
        res.write_text(good + f"<!-- {name}:start -->\n")
        assert f"docs/RESULTS.md: damaged {name} markers" in stale(), name
    res.write_text(good)
    readme.write_text(good_readme.replace("<!-- v5-board:end -->", ""))
    assert "HANDBOOK.md: damaged v5-board markers" in stale()
    # a damaged doc is never rewritten
    v5_board.update_docs(b, write=True, root=str(root))
    assert readme.read_text() == good_readme.replace("<!-- v5-board:end -->", "")
    readme.write_text(good_readme)
    assert stale() == ""


def test_study_rows_list_every_run_in_board_order_with_its_role(tmp_path):
    """Review C05-1: the ablation study's Appendix A ("every row on the board")
    was hand-kept, fell behind the board and kept pre-LANG-fix SCOREs. It is
    now a generated block: every run, in board order, with its role."""
    bd = board(tmp_path)
    d = str(tmp_path)
    bd["runs"].append({"id": "M-weak-w8", "model": "Model M", "weights_id": "m-29", "config": "four times the wall",
                       "budget_of": "M-weak", "budget": "four times the unit wall",
                       "files": [write(d, "mw8.json", results([row("1_a_py", True), row("1_a_go", True)]))]})
    bd["runs"].append({"id": "N-s1", "model": "Model N", "weights_id": "n-4", "config": "seed 1", "replicate_of": "N",
                       "files": [write(d, "ns1.json", results([row("1_a_py", True), row("1_a_go", True),
                                                               row("2_b", True)]))]})
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    out = v5_board.render_study_rows(b)
    body = [ln for ln in out.splitlines() if ln.startswith("| ") and not ln.startswith("| Row ")]
    assert [ln.split(" | ")[0][2:] for ln in body] == [r["id"] for r in bd["runs"]]
    roles = {ln.split(" | ")[0][2:]: ln.rsplit(" | ", 1)[1].rstrip(" |") for ln in body}
    assert roles == {"M-weak": "arm", "M-strong": "arm", "N": "arm", "REF": "reference",
                     "M-weak-w8": "budget reading of M-weak (partial: 2 of 3 units)", "N-s1": "repeat of N"}
    assert "| N | Model N | 2/3 | 2 | " in out
    assert out.startswith("<!-- generated by evals/v5_board.py: do not hand-edit -->")


def test_update_docs_detects_and_fixes_drift(tmp_path):
    b = v5_board.build(board(tmp_path), base_dir=str(tmp_path), manifest=MANIFEST, weights=WEIGHTS)
    root = tmp_path / "root"
    (root / "docs" / "reports").mkdir(parents=True)
    for rel in v5_board.DOCS:
        (root / rel).write_text("x\n<!-- v5-board:start -->\n<!-- v5-board:end -->\n")
    assert f"{v5_board.STUDY}: no v5-study-rows block" in " ".join(v5_board.update_docs(b, write=False, root=str(root)))
    (root / v5_board.STUDY).write_text(STUDY_SKELETON)
    assert "docs/RESULTS.md: no v5-weights block" in " ".join(v5_board.update_docs(b, write=False, root=str(root)))
    (root / "docs" / "RESULTS.md").write_text("x\n<!-- v5-board:start -->\n<!-- v5-board:end -->\n"
                                              "<!-- v5-weights:start -->\n<!-- v5-weights:end -->\n")
    assert "docs/RESULTS.md: no v5-tokens block" in " ".join(v5_board.update_docs(b, write=False, root=str(root)))
    (root / "docs" / "RESULTS.md").write_text(RESULTS_SKELETON)
    assert "HANDBOOK.md: no v5-highest block" in " ".join(v5_board.update_docs(b, write=False, root=str(root)))
    # the expected solve rate sits beside the board in HANDBOOK.md too (2026-12-24)
    assert "HANDBOOK.md: no v5-solve-rate block" in " ".join(v5_board.update_docs(b, write=False, root=str(root)))
    (root / "HANDBOOK.md").write_text(README_SKELETON)
    assert sorted(v5_board.update_docs(b, write=True, root=str(root))) == sorted(v5_board.DOCS)
    assert v5_board.update_docs(b, write=False, root=str(root)) == []
    # links are relative to each doc
    assert "](evals/boards/v5/m2.json)" in (root / "HANDBOOK.md").read_text()
    assert "](../evals/boards/v5/m2.json)" in (root / "docs" / "RESULTS.md").read_text()
    assert "**Model N · EXL3 4 bpw · ablit · abliterated** (`n-4`)" in (root / "docs" / "RESULTS.md").read_text()


def test_highest_reading_per_model_surfaces_listed_rows_without_moving_a_rank(tmp_path):
    """2026-12-17: ranks stay at one budget, but each ranked model's highest reading among ALL its listed rows
    (budget readings and repeats included) is surfaced next to its ranked row, with its budget stated."""
    bd = board(tmp_path)
    d = str(tmp_path)
    bd["runs"].append({"id": "M-weak-w8", "model": "Model M", "weights_id": "m-29", "config": "four times the wall",
                       "budget_of": "M-weak", "budget": "four times the unit wall; turns and cap unchanged",
                       "files": [write(d, "mw8.json", results([row("1_a_py", True), row("1_a_go", True),
                                                               row("2_b", True)], ts="2026-11-15T10:00:00"))]})
    bd["runs"].append({"id": "N-s1", "model": "Model N", "weights_id": "n-4", "config": "seed 1", "replicate_of": "N",
                       "files": [write(d, "ns1.json", results([row("1_a_py", True), row("1_a_go", True),
                                                               row("2_b", True)]))]})
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    assert [r["id"] for r in b["best"]] == ["M-strong", "N", "REF"]          # ranks unchanged
    # M-weak-w8 ties M-strong (3/3, 100.0) and is earlier, so it reads highest by the ranked order's own tie-break;
    # the repeat N-s1 (3/3) reads above N (2/3); the reference is never in the list
    assert b["highest"] == [
        {"model": "Model M", "weights_id": "m-29", "ranked": "M-strong", "highest": "M-weak-w8"},
        {"model": "Model N", "weights_id": "n-4", "ranked": "N", "highest": "N-s1"}]
    out = v5_board.render_highest(b)
    assert ("| 1 | Model M | M-strong | 3/3 | 100.0 | **M-weak-w8** | **3/3** | **100.0** | four times the unit wall; "
            "turns and cap unchanged; a budget reading of M-weak, listed, not ranked |") in out
    assert "| 2 | Model N | N | 2/3 |" in out and "**N-s1** | **3/3** |" in out and "the same budget as N: a repeat" in out
    assert "REF" not in out
    # a model whose ranked row is its highest reading says so
    bd["runs"] = [r for r in bd["runs"] if r["id"] not in ("M-weak-w8", "N-s1")]
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    assert all(h["highest"] == h["ranked"] for h in b["highest"])
    assert "| 1 | Model M | M-strong | 3/3 | 100.0 | the board run | — | — | — |" in v5_board.render_highest(b)
    # "budget" belongs to a budget reading only, and is a non-empty line
    bd["runs"][0]["budget"] = "more"
    assert any("has no budget_of" in p for p in v5_board.weights_problems(bd, WEIGHTS))
    bd["runs"][0].pop("budget")
    bd["runs"].append({**bd["runs"][0], "id": "M-x", "budget_of": "M-weak", "budget": " "})
    assert any("budget must be a non-empty line" in p for p in v5_board.weights_problems(bd, WEIGHTS))


def test_committed_board_highest_readings():
    """The committed board: every budget reading states its budget, and the highest reading of the board (the
    reference apart) is DS1214D-T2-H11-CACHE-V142-W8, 67/71, SCORE 97.8, shown for the DERISKED pack, whose ranked
    row stays DS1214D-T2-H11-CACHE-V141 (2026-12-17)."""
    raw = v5_board.load_board()
    assert all(isinstance(r.get("budget"), str) and r["budget"].strip() for r in raw["runs"] if r.get("budget_of"))
    b = v5_board.build()
    hi = {h["ranked"]: h["highest"] for h in b["highest"]}
    assert hi["DS1214D-T2-H11-CACHE-V141"] == "DS1214D-T2-H11-CACHE-V142-W8"
    by_model = {h["weights_id"]: h["highest"] for h in b["highest"]}
    q4 = b["runs"][[r["id"] for r in b["runs"]].index("Q4-T2-LOOSE-H11")]["weights_id"]
    assert hi["DS-T2"] == "DS-T2-H11-W8" and by_model[q4] == "Q4-T2-LOOSE-H11" and hi["GLM-T2-H11"] == "GLM-T2-H11"
    top = max((r for r in b["runs"] if not r["reference"]), key=v5_board._rank_key)
    assert top["id"] == "DS1214D-T2-H11-CACHE-V142-W8" and (top["passed"], round(top["score"], 1)) == (67, 97.8)
    ds = [r for r in b["runs"] if r["model"].startswith("DeepSeek")]
    assert max(ds, key=v5_board._rank_key)["id"] == "DS1214D-T2-H11-CACHE-V142-W8"
    assert len(b["highest"]) == len([r for r in b["best"] if not r["reference"]])
    out = v5_board.render_highest(b)
    assert ("| DS1214D-T2-H11-CACHE-V141 | 65/71 | 94.9 | **DS1214D-T2-H11-CACHE-V142-W8** | **67/71** | **97.8** | "
            "four times the unit wall") in out


def test_add_run_copies_and_replaces(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    bdir = tmp_path / "board"
    bdir.mkdir()
    f = write(str(src), "eval-x.json", results([row("2_b", True)]))
    b = {"runs": [{"id": "X", "model": "m", "config": "old", "files": []}]}
    v5_board.add_run(b, "X", "m", "new", [str(src / f)], campaign_arm="arm E",
                     board_dir=str(bdir), weights_id="m-29")
    assert (bdir / "eval-x.json").exists()
    assert b["runs"] == [{"id": "X", "model": "m", "config": "new", "files": ["eval-x.json"],
                          "weights_id": "m-29", "campaign_arm": "arm E"}]


def test_re_adding_a_run_keeps_its_replicate_and_budget_markers(tmp_path):
    """Audit 2026-12-13: --add rebuilt the run from the CLI flags alone, so
    re-adding a budget reading (to append a repair file) dropped budget_of and
    the larger-budget row became the ranked one."""
    b = board(tmp_path)
    write(str(tmp_path), "m3.json", results([row("1_a_py", True), row("1_a_go", True), row("2_b", True)],
                                            ts="2026-11-18T10:00:00"))
    b["runs"][1]["files"] = [write(str(tmp_path), "m2.json", results(
        [row("1_a_py", True), row("1_a_go", False), row("2_b", True)], ts="2026-11-17T10:00:00"))]
    b["runs"].append({"id": "M-w8", "model": "Model M", "weights_id": "m-29", "config": "8x wall",
                      "files": ["m3.json"], "budget_of": "M-strong", "host": "rig", "extra": {"k": 1}})
    v5_board.add_run(b, "M-w8", "Model M", "8x wall, repaired", [str(tmp_path / "m3.json")],
                     board_dir=str(tmp_path), weights_id="m-29")
    run = next(r for r in b["runs"] if r["id"] == "M-w8")
    assert run["budget_of"] == "M-strong" and run["host"] == "rig" and run["extra"] == {"k": 1}
    assert run["config"] == "8x wall, repaired"
    built = v5_board.build(b, base_dir=str(tmp_path), manifest=MANIFEST, weights=WEIGHTS)
    assert [r["id"] for r in built["best"] if r["model"] == "Model M"] == ["M-strong"]
    # a new row takes the markers from the call
    v5_board.add_run(b, "M-s1", "Model M", "seed 1", [str(tmp_path / "m3.json")],
                     board_dir=str(tmp_path), weights_id="m-29", replicate_of="M-strong")
    assert b["runs"][-1]["replicate_of"] == "M-strong"
    v5_board.add_run(b, "M-x2", "Model M", "2x", [str(tmp_path / "m3.json")],
                     board_dir=str(tmp_path), weights_id="m-29", budget_of="M-strong")
    assert b["runs"][-1]["budget_of"] == "M-strong"


def test_a_refused_add_leaves_the_board_directory_untouched(tmp_path):
    """Audit 2026-12-13: --add copied the files into evals/boards/v5/ and only
    then validated, so a refused add had already overwritten a committed
    result file of the same basename."""
    bdir = tmp_path / "board"
    bdir.mkdir()
    b = board(bdir)
    src = tmp_path / "src"
    src.mkdir()
    write(str(src), "m2.json", results([row("1_a_py", False), row("1_a_go", False), row("2_b", False)]))
    write(str(src), "new.json", results([row("2_b", True)]))
    before = {f: (bdir / f).read_bytes() for f in os.listdir(bdir)}
    runs_before = json.loads(json.dumps(b["runs"]))
    with pytest.raises(ValueError, match="weights_id 'nope'"):
        v5_board.add_run_checked(b, "M-strong", "Model M", "x", [str(src / "m2.json"), str(src / "new.json")],
                                 board_dir=str(bdir), weights_id="nope",
                                 build_kw={"manifest": MANIFEST, "weights": WEIGHTS})
    assert {f: (bdir / f).read_bytes() for f in os.listdir(bdir)} == before
    assert b["runs"] == runs_before
    with pytest.raises(ValueError, match="not a file"):
        v5_board.add_run_checked(b, "Z", "Model M", "x", [str(src / "absent.json")],
                                 board_dir=str(bdir), weights_id="m-29",
                                 build_kw={"manifest": MANIFEST, "weights": WEIGHTS})
    # a valid add is validated on the staged view, then copied
    v5_board.add_run_checked(b, "M-new", "Model M", "x", [str(src / "new.json")],
                             board_dir=str(bdir), weights_id="m-29",
                             build_kw={"manifest": MANIFEST, "weights": WEIGHTS})
    assert (bdir / "new.json").exists() and b["runs"][-1]["id"] == "M-new"
    assert not os.path.islink(bdir / "new.json")


def test_an_add_with_private_data_is_refused_before_anything_is_written(tmp_path):
    """Review U091-1: 45 committed board files carried a home path with an
    account name; the scan runs on every --add, so a new run cannot bring one
    back. The login is built from pieces so this file passes the same scan."""
    bdir = tmp_path / "board"
    bdir.mkdir()
    b = board(bdir)
    src = tmp_path / "src"
    src.mkdir()
    home = "/ho" + "me/zed"
    leaks = {"home.json": {"inference_engine": {"binary": home + "/ob/llama.cpp/build/bin/llama-server"}},
             "pad.json": {"tasks": [row("2_b", False, validation_output="/private/tmp/claude-501/p/s/x.zig: error")]},
             "ts.json": {"base_url": "https://beast.example" + ".ts" + ".net:8443/v1"}}
    for name, extra in leaks.items():
        write(str(src), name, {**results([row("2_b", True)]), **extra})
    before = {f: (bdir / f).read_bytes() for f in os.listdir(bdir)}
    for name, why in (("home.json", "home path"), ("pad.json", "scratchpad"), ("ts.json", "ts.net")):
        with pytest.raises(ValueError, match=why):
            v5_board.add_run_checked(b, "M-new", "Model M", "x", [str(src / name)],
                                     board_dir=str(bdir), weights_id="m-29",
                                     build_kw={"manifest": MANIFEST, "weights": WEIGHTS})
        msg = ""
        try:
            v5_board.add_run_checked(b, "M-new", "Model M", "x", [str(src / name)], board_dir=str(bdir),
                                     weights_id="m-29", build_kw={"manifest": MANIFEST, "weights": WEIGHTS})
        except ValueError as e:
            msg = str(e)
        assert "zed" not in msg                       # the refusal never prints the login
    assert {f: (bdir / f).read_bytes() for f in os.listdir(bdir)} == before
    assert "M-new" not in [r["id"] for r in b["runs"]]


def test_committed_board_files_carry_no_private_data():
    """One walk of every committed board file (diagnostics/ included) instead
    of the 43 per-run '.ts.net' asserts that checked one file each (review
    U091-1): no account path, tailnet name or address, no scratchpad path."""
    bad = []
    for root, _dirs, names in os.walk(v5_board.BOARD_DIR):
        for name in sorted(names):
            if name.endswith((".json", ".jsonl")):
                path = os.path.join(root, name)
                bad += [f"{os.path.relpath(path, v5_board.BOARD_DIR)}: {h}"
                        for h in v5_board.board_privacy_hits(path)]
    assert not bad, "private data in committed board files:\n" + "\n".join(bad[:40])


def test_exclusions_count_as_not_passed_and_footnote(tmp_path):
    excl = {"exclusions": [{"unit": "1_a_go", "run": "M-strong", "reason": "pending integrity review"},
                           {"unit": "2_b", "file": "n.json", "reason": "contaminated"}],
            "validator_notes": [{"unit": "2_b", "run": "M-weak", "note": "a validator false FAIL"}]}
    b = v5_board.build(board(tmp_path), base_dir=str(tmp_path), manifest=MANIFEST, exclusions=excl,
                       weights=WEIGHTS)
    runs = {r["id"]: r for r in b["runs"]}
    assert runs["M-strong"]["passed"] == 2 and runs["M-strong"]["passed_raw"] == 3
    assert runs["M-strong"]["excluded"] == {"1_a_go": "pending integrity review"}
    assert runs["N"]["passed"] == 1 and runs["N"]["excluded"] == {"2_b": "contaminated"}
    assert runs["M-weak"]["passed"] == 1 and runs["M-weak"]["excluded"] == {}  # a note never adjusts
    assert runs["REF"]["excluded"] == {}                                    # run/file scoping
    text = v5_board.render_board(b)
    # numbered in the run table's order (M-weak [1], M-strong [2], N [3]): the
    # same mark for one run on the board and in the run table (review C08-11)
    assert "| 2/3[2] |" in text
    assert "[2] Model M, M-strong: 3/3 raw; 1 unit excluded: 1_a_go: pending integrity review." in text
    runs_text = v5_board.render_runs(b)
    assert "| 2/3[2] |" in runs_text and "[2] Model M, M-strong: 3/3 raw" in runs_text
    assert "\\*" not in text + runs_text
    assert "2_b is a validator false FAIL; not adjusted" in runs_text
    # an entry that names no run, file or unit of this board would apply to nothing, silently: refused
    assert v5_board.exclusions_problems(board(tmp_path), excl, MANIFEST) == []
    everywhere = {"exclusions": [{"unit": "2_b", "reason": "applies to every run"}]}
    assert v5_board.exclusions_problems(board(tmp_path), everywhere, MANIFEST) == []
    for kind, entry, why in (
            ("exclusions", {"unit": "1_a_go", "run": "M-str0ng", "reason": "x"}, "is not a board run"),
            ("exclusions", {"unit": "no_such_unit", "run": "M-strong", "reason": "x"}, "is not a scored unit"),
            ("exclusions", {"unit": "2_b", "file": "gone.json", "reason": "x"}, "is a file of no board run"),
            ("exclusions", {"unit": "2_b", "run": "N", "reason": " "}, "needs a reason"),
            ("validator_notes", {"unit": "2_b", "run": "N"}, "needs a note")):
        bad = {kind: [entry]}
        assert any(why in p for p in v5_board.exclusions_problems(board(tmp_path), bad, MANIFEST)), entry
        try:
            v5_board.build(board(tmp_path), base_dir=str(tmp_path), manifest=MANIFEST, exclusions=bad,
                           weights=WEIGHTS)
        except ValueError as e:
            assert why in str(e)
        else:
            raise AssertionError(f"build accepted {entry}")
    # the committed file fits the committed board, and build() checks it
    assert v5_board.exclusions_problems(v5_board.load_board(), v5_board.load_exclusions(),
                                        v5_board.load_manifest()) == []
    # an absent exclusions file excludes nothing
    assert v5_board.load_exclusions(str(tmp_path / "none.json")) == {"exclusions": [], "validator_notes": []}


def test_no_board_text_breaks_a_table_cell():
    """The config, host and note of every run land in markdown table cells (the runs block of
    docs/RESULTS.md), and the website's sync parses those tables: a '|' in the text splits the cell
    (2026-12-17: a note's "the || branch" broke the runs table of Q4-T2-H11-UB64)."""
    bad = [(r["id"], k) for r in v5_board.load_board()["runs"] for k in ("config", "host", "note")
           if "|" in (r.get(k) or "")]
    assert bad == []


def test_committed_board_numbers():
    """The committed inputs reproduce the numbers the docs claim."""
    b = v5_board.build()
    runs = {r["id"]: r for r in b["runs"]}
    assert b["units"] == 71 and b["bases"] == 34
    # every run's passed count, weights and tokens: test_committed_run_numbers (tests/data/v5_board_expected.json)
    # DS-T2-H11 (2026-12-06): T2 again on harness11, the parity row. 4 units below DS-T2, none gained, and no tool
    # call was cut in the run, so the harness11 change did not act; the 4 are wall-bound units (MODEL_CAMPAIGN 7b).
    h11 = runs["DS-T2-H11"]
    assert (h11["passed_raw"], round(h11["score"], 1), h11["lost"], h11["excluded"], h11["overflow"]) == (61, 85.1, {}, {}, {})
    assert h11["weights_id"] == runs["DS-T2"]["weights_id"] and "harness11" in h11["config"] and "harness9" in runs["DS-T2"]["config"]
    # DS-T2-H11-S1 (2026-12-09): the seed repeat of the parity row, 63 against 61 (4 gained, 2 lost). With DS-T2's 65
    # the setup has three readings, 65, 61 and 63. A replicate: listed, never the ranked row.
    # DS-T2-H9R (2026-12-10): the harness9 code rerun on today's pair, 62 against DS-T2's 65: listed, never ranked.
    h9r = runs["DS-T2-H9R"]
    assert h9r["passed"] == 62 and h9r["replicate_of"] == "DS-T2" and "DS-T2-H9R" not in [r["id"] for r in b["best"]]
    # DS-T2-FA-H11 (2026-12-11): T2 with the forced-act turn in place of the nudge, 64/71 and SCORE 95.4 against
    # DS-T2's 65/71 and 94.9 under the LANG rule of the day (92.0 since the LANG fix of 2026-12-21). It was DeepSeek's ranked row by SCORE (Max, 2026-12-11: "Rank it now") until Max
    # tagged it model_specific on 2026-12-18 (thinking off, which Basalt does not honour): a one-model reading
    # beside DS-T2, which ranks again on a tie with DS1214D-T2-H11-CACHE-V141 (65/71, 94.9 each). Until 2026-12-20
    # the model key listed DS-T2 first; since then (Max, 2026-12-20) DS1214D-T2-H11-CACHE-V141 is the pair's shipped
    # default and the tie goes to it: #1, DS-T2 #2 (now the rollback). Since 2026-12-27 (Max) the board ranks by the
    # rank estimate: DS1214D by its 5-seed average (91.5), DS1214 by its one run (93.2), DS-T2 by the mean of it and
    # DS-T2-H9R (92.3); all three in tier 1, where the tie goes to the default: DS1214D #1, DS1214 #2, DS-T2 #3.
    best_ids = [r["id"] for r in b["best"]]
    fa = runs["DS-T2-FA-H11"]
    assert fa["passed"] == 64 and round(fa["score"], 1) == 92.0 and not fa.get("replicate_of") and not fa.get("budget_of")
    assert best_ids[:3] == ["DS1214D-T2-H11-CACHE-V141", "DS1214-T2NN-H11-CACHE-V145", "DS-T2"]
    assert (runs["DS-T2"]["score"], runs["DS-T2"]["passed"]) == (
        runs["DS1214D-T2-H11-CACHE-V141"]["score"], runs["DS1214D-T2-H11-CACHE-V141"]["passed"])   # an exact tie
    assert "DS-T2-FA-H11" not in best_ids and "Basalt" in fa["model_specific"]
    assert b["one_model"]["DS-T2"] == "DS-T2-FA-H11"
    assert next(d for d in v5_board.load_board()["defaults"]
                if d["platform"] == "spark-pair")["run"] == "DS1214D-T2-H11-CACHE-V141"
    # DS1214-T2-H11 (2026-12-15): DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), a different model with its own
    # weights entry, on T2's switches and harness11 (DS-T2-H11's setup): 62/71, SCORE 92.3 (89.1 since the LANG fix
    # of 2026-12-21), its own ranked row, second; the 1017 pack stays the pair's default. Display names carry the variant and bpw; the keys do not move.
    d14 = runs["DS1214-T2-H11"]
    assert (d14["passed_raw"], round(d14["score"], 1), round(d14["solve"], 1), round(d14["lang"], 1),
            d14["lost"], d14["excluded"], d14["overflow"]) == (62, 89.1, 90.8, 84.0, {}, {}, {})
    assert d14["weights_id"] == "dsv41f-1214-mia-exl3-v3-2.9bpw" and d14["model"] == "DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw)"
    assert d14["display"] == "DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw)"
    assert fa["display"] == "DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)" and fa["model"] == "DeepSeek-V4.1-Flash (Mia EXL3)"
    # Its ranked row until 2026-12-19, when DS1214-T2NN-H11-CACHE-V145 (93.2, a portable harness switch) took the rank.
    assert best_ids[1] == "DS1214-T2NN-H11-CACHE-V145" and "DS1214-T2-H11" not in best_ids   # #2 by its 1 run since 2026-12-27
    assert not d14.get("replicate_of") and not d14.get("budget_of")
    assert "**DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw)**" in v5_board.render_board(b)
    # DS1214-T2-H11-W8 (2026-12-16): the 1214 pack's T2_w8 (four times the wall, caching off), PARTIAL: stopped at
    # 70 of 71 units for the caching-on rerun; the in-flight unit has no row, so it is lost (missing) and counts as
    # a fail. A budget reading of DS1214-T2-H11: listed, never ranked, though its SCORE is above every ranked row.
    w14 = runs["DS1214-T2-H11-W8"]
    assert (w14["passed_raw"], w14["passed"], round(w14["score"], 1), round(w14["solve"], 1), round(w14["lang"], 1),
            w14["lost"], w14["excluded"], w14["overflow"]) == (67, 67, 96.0, 96.9, 93.3, {"168_linearizability_kv_f": "missing"}, {}, {})
    assert w14["budget_of"] == "DS1214-T2-H11" and w14["campaign_arm"] == "v5-thinking-first T2_w8"
    assert w14["weights_id"] == "dsv41f-1214-mia-exl3-v3-2.9bpw" and "DS1214-T2-H11-W8" not in best_ids
    assert w14["note"].startswith("PARTIAL") and "PARTIAL" in w14["config"] and "caching off" in w14["host"]
    # DS1214-T2-H11-CACHE (2026-12-16): the same weights, tree and switches as DS1214-T2-H11, rerun on Mia's recipe at
    # 67f7fe4 with session (prefix KV) caching on. Its own row, not a replicate or a budget reading: the recipe version
    # differs. Same count (62), 2 gained and 2 lost; its SCORE was lower under the LANG rule of the day (since the LANG
    # fix of 2026-12-21 it reads 89.6 against DS1214-T2-H11's 89.1; neither ranks: DS1214-T2NN-H11-CACHE-V145 does).
    c14 = runs["DS1214-T2-H11-CACHE"]
    assert (c14["passed_raw"], c14["passed"], round(c14["score"], 2), round(c14["solve"], 2), round(c14["lang"], 2),
            c14["lost"], c14["excluded"], c14["overflow"]) == (62, 62, 89.63, 90.77, 86.22, {}, {}, {})
    assert not c14.get("replicate_of") and not c14.get("budget_of") and "DS1214-T2-H11-CACHE" not in best_ids
    assert c14["weights_id"] == "dsv41f-1214-mia-exl3-v3-2.9bpw" and c14["display"] == "DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw)"
    assert "67f7fe4" in c14["host"] and "session caching on" in c14["host"] and "209f390" in d14["host"]
    # DS1214-T2-H11-CACHE-W8 (2026-12-16): T2_w8 (four times the wall) on the caching-on serving of DS1214-T2-H11-CACHE,
    # the budget reading that supersedes the partial caching-off DS1214-T2-H11-W8. 63 raw; 168_linearizability_kv_f is
    # lost to infrastructure (the engine went down mid-unit: served_model_changed), counted as a fail, no rerun yet.
    cw14 = runs["DS1214-T2-H11-CACHE-W8"]
    assert (cw14["passed_raw"], cw14["passed"], round(cw14["score"], 2), round(cw14["solve"], 2), round(cw14["lang"], 2),
            cw14["lost"], cw14["excluded"], cw14["overflow"]) == (63, 63, 90.3, 90.77, 88.89,
                                                                  {"168_linearizability_kv_f": "served_model_changed"}, {}, {})
    assert cw14["budget_of"] == "DS1214-T2-H11-CACHE" and cw14["campaign_arm"] == "v5-thinking-first T2_w8"
    assert cw14["weights_id"] == "dsv41f-1214-mia-exl3-v3-2.9bpw" and "DS1214-T2-H11-CACHE-W8" not in best_ids
    assert "67f7fe4" in cw14["host"] and "session caching on" in cw14["host"]
    assert v5_board._eff_cell(cw14) == "30 (28–31)" and cw14["efficiency"]["gen_tps"]["n"] == 63
    assert "DS1214-T2-H11-CACHE-W8" in w14["note"]
    # DS1214D-T2-H11-CACHE-V141 (2026-12-16): DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), its own
    # weights entry, on T2's switches and harness11, served by Mia's 1214 recipe v1.4.1 (3f1096c) with caching on. 65/71,
    # SCORE 94.9, 0 lost: the only row of its (model, weights), so its ranked row, first since 2026-12-20 (the shipped default takes the tie with DS-T2). Not like-for-like with the 67f7fe4
    # rows (patch 0086 drops cut tool calls: 0 tool_call_parse_error events here).
    dd = runs["DS1214D-T2-H11-CACHE-V141"]
    assert (dd["passed_raw"], dd["passed"], round(dd["score"], 2), round(dd["solve"], 2), round(dd["lang"], 2),
            dd["lost"], dd["excluded"], dd["overflow"]) == (65, 65, 94.91, 96.92, 88.89, {}, {}, {})
    assert dd["weights_id"] == "dsv41f-1214-derisked-mia-exl3-v3-2.9bpw" and dd["campaign_arm"] == "v5-thinking-first T2_h11"
    assert dd["display"] == "DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)" and dd["weights"]["abliterated"] is True
    assert not dd.get("replicate_of") and not dd.get("budget_of") and best_ids[0] == "DS1214D-T2-H11-CACHE-V141"
    assert "3f1096c" in dd["host"] and "session caching on" in dd["host"] and "0086" in runs["DS1214D-T2-H11-CACHE-V141"]["note"]
    assert v5_board._eff_cell(dd) == "29 (27–31)‡" and dd["efficiency"]["gen_tps"]["n"] == 65
    # DS1214D-T2-H11-CACHE-V142 (2026-12-17): the DERISKED T2 again on Mia's recipe v1.4.2 (e3eaf5b), the v1.4.1 to v1.4.2
    # comparability check. 63/71, SCORE 90.3, 0 lost: 1 gained, 3 lost against DS1214D-T2-H11-CACHE-V141. A recipe revision
    # (like DS1214-T2-H11 / DS1214-T2-H11-CACHE), not a replicate_of row: it is the base of the V142-W8 budget reading, and
    # a budget_of row may not name a replicate. Both T2 rows compete; V141 ranks on the higher SCORE.
    dv = runs["DS1214D-T2-H11-CACHE-V142"]
    assert (dv["passed_raw"], dv["passed"], round(dv["score"], 2), round(dv["solve"], 2), round(dv["lang"], 2),
            dv["lost"], dv["excluded"], dv["overflow"]) == (63, 63, 90.3, 90.77, 88.89, {}, {}, {})
    assert not dv.get("replicate_of") and not dv.get("budget_of") and dv["campaign_arm"] == "v5-thinking-first T2_h11"
    assert dv["weights_id"] == dd["weights_id"] and "DS1214D-T2-H11-CACHE-V142" not in best_ids and best_ids[0] == "DS1214D-T2-H11-CACHE-V141"
    assert "e3eaf5b" in dv["host"] and "v1.4.2" in dv["host"] and "session caching on" in dv["host"]
    assert v5_board._eff_cell(dv) == "28 (26–30)‡" and dv["efficiency"]["gen_tps"]["n"] == 63
    # DS1214D-T2-H11-CACHE-V152 (2026-12-21): the DERISKED T2 again on Mia's recipe v1.5.2 (f8a3630), the recipe the pair
    # serves since 2026-12-20: its first v5 reading. 65/71, the same count as V141, SCORE 89.7 (SOLVE 87.7, LANG 95.6): 4
    # gained, 4 lost against V141. A recipe revision like V142, not a replicate_of row: the three T2 rows of the pack are
    # listed and V141 keeps the rank (and the defaults entry) on its higher SCORE.
    dw = runs["DS1214D-T2-H11-CACHE-V152"]
    assert (dw["passed_raw"], dw["passed"], round(dw["score"], 2), round(dw["solve"], 2), round(dw["lang"], 2),
            dw["lost"], dw["excluded"], dw["overflow"]) == (65, 65, 89.66, 87.69, 95.56, {}, {}, {})
    assert not dw.get("replicate_of") and not dw.get("budget_of") and dw["campaign_arm"] == "v5-thinking-first T2_h11"
    assert dw["weights_id"] == dd["weights_id"] and "DS1214D-T2-H11-CACHE-V152" not in best_ids and best_ids[0] == "DS1214D-T2-H11-CACHE-V141"
    assert "f8a3630" in dw["host"] and "v1.5.2" in dw["host"] and "session caching on" in dw["host"]
    assert v5_board._eff_cell(dw) == "30 (28–33)‡" and dw["efficiency"]["gen_tps"]["n"] == 65
    # DS1214D-T2NN-H11-CACHE-V152 (2026-12-21): T2_nn, the v1.5.2 T2 above with the act nudge off, nothing else changed
    # (the same pack, recipe, tree and chain). 63/71, SCORE 91.8 (SOLVE 93.8, LANG 85.8), 0 lost, nothing excluded; against
    # DS1214D-T2-H11-CACHE-V152: 2 gained, 4 lost, single seed. A portable harness switch, so no tag (the V145 T2_nn
    # precedent): it competes, and its SCORE is below V141's 94.9, so V141 keeps the rank and the defaults entry.
    dn = runs["DS1214D-T2NN-H11-CACHE-V152"]
    assert (dn["passed_raw"], dn["passed"], round(dn["score"], 2), round(dn["solve"], 2), round(dn["lang"], 2),
            dn["lost"], dn["excluded"], dn["overflow"]) == (63, 63, 91.83, 93.85, 85.78, {}, {}, {})
    assert not dn.get("replicate_of") and not dn.get("budget_of") and not dn.get("model_specific")
    assert dn["campaign_arm"] == "v5-thinking-first T2_nn" and dn["weights_id"] == dd["weights_id"]
    assert "DS1214D-T2NN-H11-CACHE-V152" not in best_ids and best_ids[0] == "DS1214D-T2-H11-CACHE-V141"
    assert "f8a3630" in dn["host"] and "v1.5.2" in dn["host"] and "session caching on" in dn["host"]
    assert "act nudge removed" in dn["config"]
    assert v5_board._eff_cell(dn) == "30 (28–32)‡" and dn["efficiency"]["gen_tps"]["n"] == 63
    # DS1214D-T2-H11-CACHE-V161 (2026-12-24): the same T2 on the same pack and tree, on Mia's recipe v1.6.1 (1035d44),
    # the recipe the pair serves since that day. 64/71, SCORE 90.8 (SOLVE 90.8, LANG 91.1): 1 gained, 2 lost against
    # DS1214D-T2-H11-CACHE-V152. Inside the v1.5.2 solve rate's 90% range (62.4 to 66.0). A recipe revision like V152, not
    # a replicate_of row: listed, and V141 keeps the rank and the defaults entry on its higher SCORE.
    d6 = runs["DS1214D-T2-H11-CACHE-V161"]
    assert (d6["passed_raw"], d6["passed"], round(d6["score"], 2), round(d6["solve"], 2), round(d6["lang"], 2),
            d6["lost"], d6["excluded"], d6["overflow"]) == (64, 64, 90.85, 90.77, 91.11, {}, {}, {})
    assert not d6.get("replicate_of") and not d6.get("budget_of") and not d6.get("model_specific")
    assert d6["campaign_arm"] == "v5-thinking-first T2_h11" and d6["weights_id"] == dd["weights_id"]
    assert "DS1214D-T2-H11-CACHE-V161" not in best_ids and best_ids[0] == "DS1214D-T2-H11-CACHE-V141"
    assert "1035d44" in d6["host"] and "v1.6.1" in d6["host"] and "session caching on" in d6["host"]
    assert v5_board._eff_cell(d6) == "28 (26–29)‡" and d6["efficiency"]["gen_tps"]["n"] == 64
    # DS1214D-T2LOOSE-H11-CACHE-V152 (2026-12-23): T2_loose, the v1.5.2 T2 with every budget and restriction loosened at
    # once (T2_x2's turns and wall, the 32,768-token per-turn cap, the act nudge off), the same pack, recipe and tree, the
    # chain's third arm. 67/71, SCORE 97.8 (SOLVE 100.0, LANG 91.1), 0 lost, nothing excluded; against
    # DS1214D-T2-H11-CACHE-V152: 6 gained, 4 lost. A larger budget, so a budget reading (budget_of, the Q4-T2-LOOSE-H11
    # precedent): listed, never ranked; it ties DS1214D-T2-H11-CACHE-V142-W8 (97.8), which stays the pack's highest reading
    # by the earlier row, and V141 keeps the rank and the defaults entry.
    dl = runs["DS1214D-T2LOOSE-H11-CACHE-V152"]
    assert (dl["passed_raw"], dl["passed"], round(dl["score"], 2), round(dl["solve"], 2), round(dl["lang"], 2),
            dl["lost"], dl["excluded"], dl["overflow"]) == (67, 67, 97.78, 100.0, 91.11, {}, {}, {})
    assert dl["budget_of"] == "DS1214D-T2-H11-CACHE-V152" and not dl.get("replicate_of") and not dl.get("model_specific")
    assert dl["campaign_arm"] == "v5-thinking-first T2_loose" and dl["weights_id"] == dd["weights_id"]
    assert "DS1214D-T2LOOSE-H11-CACHE-V152" not in best_ids and best_ids[0] == "DS1214D-T2-H11-CACHE-V141"
    assert {h["ranked"]: h["highest"] for h in b["highest"]}["DS1214D-T2-H11-CACHE-V141"] == "DS1214D-T2-H11-CACHE-V142-W8"
    assert "f8a3630" in dl["host"] and "v1.5.2" in dl["host"] and "session caching on" in dl["host"]
    assert "32,768" in dl["config"] and "act nudge off" in dl["config"]
    assert v5_board._eff_cell(dl) == "29 (27–31)‡" and dl["efficiency"]["gen_tps"]["n"] == 67
    # DS1214-T2-H11-CACHE-V142 (2026-12-17): the stock 1214 pack's T2 again on Mia's recipe v1.4.2 (e3eaf5b), the control
    # for the queued v1.4.2 arms. 63/71, SCORE 90.3, 0 lost. A recipe revision (like DS1214-T2-H11 / DS1214-T2-H11-CACHE and
    # DS1214D-T2-H11-CACHE-V142), not a replicate_of row: the queued 1214 T2_w8 is read against it. All three stock T2 rows
    # compete; DS1214-T2NN-H11-CACHE-V145 (93.2, below) is the model's ranked row.
    ds = runs["DS1214-T2-H11-CACHE-V142"]
    assert (ds["passed_raw"], ds["passed"], round(ds["score"], 2), round(ds["solve"], 2), round(ds["lang"], 2),
            ds["lost"], ds["excluded"], ds["overflow"]) == (63, 63, 90.3, 90.77, 88.89, {}, {}, {})
    assert not ds.get("replicate_of") and not ds.get("budget_of") and ds["campaign_arm"] == "v5-thinking-first T2_h11"
    assert ds["weights_id"] == runs["DS1214-T2-H11"]["weights_id"] and "DS1214-T2-H11-CACHE-V142" not in best_ids and "DS1214-T2NN-H11-CACHE-V145" in best_ids
    assert "e3eaf5b" in ds["host"] and "v1.4.2" in ds["host"] and "session caching on" in ds["host"]
    assert v5_board._eff_cell(ds) == "30 (29–32)‡" and ds["efficiency"]["gen_tps"]["n"] == 63
    # DS1214D-T2-H11-CACHE-V142-W8 (2026-12-17): T2_w8 (four times the wall) of the DERISKED pack on Mia's recipe v1.4.2
    # (e3eaf5b): a budget reading of DS1214D-T2-H11-CACHE-V142 (the same recipe; repointed from V141, v1.4.1, 2026-12-17),
    # listed, never ranked; 4 gained, 0 lost against that base.
    # 67/71, 0 lost; the 4 fails are 168_linearizability_kv_c to _f; the highest SCORE of any measured row but the reference.
    dw = runs["DS1214D-T2-H11-CACHE-V142-W8"]
    assert (dw["passed_raw"], dw["passed"], round(dw["score"], 2), round(dw["solve"], 2), round(dw["lang"], 2),
            dw["lost"], dw["excluded"], dw["overflow"]) == (67, 67, 97.78, 100.0, 91.11, {}, {}, {})
    assert dw["budget_of"] == "DS1214D-T2-H11-CACHE-V142" and not dw.get("replicate_of") and dw["campaign_arm"] == "v5-thinking-first T2_w8"
    assert dw["weights_id"] == dd["weights_id"] and "DS1214D-T2-H11-CACHE-V142-W8" not in best_ids and best_ids[0] == "DS1214D-T2-H11-CACHE-V141"
    assert "e3eaf5b" in dw["host"] and "v1.4.2" in dw["host"] and "session caching on" in dw["host"]
    assert v5_board._eff_cell(dw) == "29 (28–31)" and dw["efficiency"]["gen_tps"]["n"] == 67
    # DS1214-T2-H11-CACHE-V142-W8 (2026-12-18): T2_w8 (four times the wall) of the stock 1214 pack on Mia's recipe v1.4.2
    # (e3eaf5b): a budget reading of DS1214-T2-H11-CACHE-V142 (the same recipe), listed, never ranked; 3 gained, 0 lost
    # against that base. 66/71, 0 lost, nothing excluded; the model's highest reading stays DS1214-T2-H11-W8 (96.0).
    sw = runs["DS1214-T2-H11-CACHE-V142-W8"]
    assert (sw["passed_raw"], sw["passed"], round(sw["score"], 2), round(sw["solve"], 2), round(sw["lang"], 2),
            sw["lost"], sw["excluded"], sw["overflow"]) == (66, 66, 93.72, 93.85, 93.33, {}, {}, {})
    assert sw["budget_of"] == "DS1214-T2-H11-CACHE-V142" and not sw.get("replicate_of") and sw["campaign_arm"] == "v5-thinking-first T2_w8"
    assert sw["weights_id"] == ds["weights_id"] and "DS1214-T2-H11-CACHE-V142-W8" not in best_ids and "DS1214-T2NN-H11-CACHE-V145" in best_ids
    assert "e3eaf5b" in sw["host"] and "v1.4.2" in sw["host"] and "session caching on" in sw["host"]
    assert sw["budget"].startswith("four times the unit wall")
    assert v5_board._eff_cell(sw) == "29 (28–31)" and sw["efficiency"]["gen_tps"]["n"] == 66
    assert {h["ranked"]: h["highest"] for h in b["highest"]}["DS1214-T2NN-H11-CACHE-V145"] == "DS1214-T2-H11-W8"
    # DS1214-T2-H11-CACHE-V142-W8-C32 (2026-12-18 to 19): T2_w8 with the per-turn cap at 32,768 (T2_w8_c32), the stock 1214
    # pack on Mia's recipe v1.4.2: a budget reading (budget_of the v1.4.2 T2, the base of its T2_w8), listed, never ranked;
    # read against DS1214-T2-H11-CACHE-V142-W8 (the same recipe and wall): 2 gained, 4 lost. 64/71, 0 lost, nothing excluded.
    sc = runs["DS1214-T2-H11-CACHE-V142-W8-C32"]
    assert (sc["passed_raw"], sc["passed"], round(sc["score"], 2), round(sc["solve"], 2), round(sc["lang"], 2),
            sc["lost"], sc["excluded"], sc["overflow"]) == (64, 64, 90.85, 90.77, 91.11, {}, {}, {})
    assert sc["budget_of"] == "DS1214-T2-H11-CACHE-V142" and not sc.get("replicate_of") and not sc.get("model_specific")
    assert sc["campaign_arm"] == "v5-thinking-first T2_w8_c32" and sc["weights_id"] == ds["weights_id"]
    assert "DS1214-T2-H11-CACHE-V142-W8-C32" not in best_ids and "e3eaf5b" in sc["host"] and "v1.4.2" in sc["host"]
    assert "32,768" in sc["budget"] and sc["budget"].startswith("four times the unit wall")
    assert v5_board._eff_cell(sc) == "29 (27–32)‡" and sc["efficiency"]["gen_tps"]["n"] == 64
    # DS1214-T2-H11-CACHE-V145 (2026-12-19): the stock 1214 pack's T2 again on Mia's recipe v1.4.5 (e3571c7), the parity
    # control the v1.4.5 arms are read against. 62/71, SCORE 89.6, 0 lost, nothing excluded. A recipe revision, like
    # DS1214-T2-H11-CACHE-V142: no replicate_of (the v1.4.5 arms are read against it) and no budget_of. Against
    # DS1214-T2-H11-CACHE-V142 (63): 2 gained, 3 lost. The stock T2 rows compete; DS1214-T2NN-H11-CACHE-V145 ranks.
    sv = runs["DS1214-T2-H11-CACHE-V145"]
    assert (sv["passed_raw"], sv["passed"], round(sv["score"], 2), round(sv["solve"], 2), round(sv["lang"], 2),
            sv["lost"], sv["excluded"], sv["overflow"]) == (62, 62, 89.63, 90.77, 86.22, {}, {}, {})
    assert not sv.get("replicate_of") and not sv.get("budget_of") and not sv.get("model_specific")
    assert sv["campaign_arm"] == "v5-thinking-first T2_h11" and sv["weights_id"] == ds["weights_id"]
    assert "DS1214-T2-H11-CACHE-V145" not in best_ids and "DS1214-T2NN-H11-CACHE-V145" in best_ids
    assert "e3571c7" in sv["host"] and "v1.4.5" in sv["host"] and "session caching on" in sv["host"]
    assert v5_board._eff_cell(sv) == "30 (28–32)‡" and sv["efficiency"]["gen_tps"]["n"] == 62
    # DS1214-T2NN-H11-CACHE-V145 (2026-12-19): T2_nn, the v1.4.5 T2 above with the act nudge off, nothing else changed.
    # 65/71, SCORE 93.2, 0 lost, nothing excluded; against DS1214-T2-H11-CACHE-V145: 3 gained, 0 lost, single seed. A
    # harness switch that works on every served model (it removes a prompt), so no tag: it competes, like Q4-T2-NN-H11,
    # and its SCORE is above every other stock 1214 T2 row (DS1214-T2-H11's 89.1), so it is the pack's ranked row, #3; the highest reading of the
    # pack stays DS1214-T2-H11-W8.
    nn = runs["DS1214-T2NN-H11-CACHE-V145"]
    assert (nn["passed_raw"], nn["passed"], round(nn["score"], 2), round(nn["solve"], 2), round(nn["lang"], 2),
            nn["lost"], nn["excluded"], nn["overflow"]) == (65, 65, 93.16, 93.85, 91.11, {}, {}, {})
    assert not nn.get("replicate_of") and not nn.get("budget_of") and not nn.get("model_specific")
    assert nn["campaign_arm"] == "v5-thinking-first T2_nn" and nn["weights_id"] == ds["weights_id"]
    assert best_ids[1] == "DS1214-T2NN-H11-CACHE-V145" and "e3571c7" in nn["host"] and "v1.4.5" in nn["host"]
    assert "act nudge removed" in nn["config"] and "session caching on" in nn["host"]
    assert v5_board._eff_cell(nn) == "30 (28–31)‡" and nn["efficiency"]["gen_tps"]["n"] == 65
    # DS1214-T2C32-H11-CACHE-V145 (2026-12-19): T2_c32, the v1.4.5 T2 above with the per-turn cap at 32,768, nothing else
    # changed (T2's 3,600 s wall and turn limits). 58/71, SCORE 80.0 (83.2 before the LANG fix of 2026-12-21), 0 lost, nothing excluded (192_pike_regex's curl
    # could not connect: an attempt). Against DS1214-T2-H11-CACHE-V145: 2 gained, 6 lost. A larger per-turn cap is a
    # budget reading (as Q4-T2-C32-H11 and DS1214-T2-H11-CACHE-V142-W8-C32): budget_of its T2, listed, never ranked; the
    # cap is a request setting every engine reads, so no model_specific tag. The ranked row stays DS1214-T2NN-H11-CACHE-V145.
    c32 = runs["DS1214-T2C32-H11-CACHE-V145"]
    assert (c32["passed_raw"], c32["passed"], round(c32["score"], 2), round(c32["solve"], 2), round(c32["lang"], 2),
            c32["lost"], c32["excluded"], c32["overflow"]) == (58, 58, 79.96, 78.46, 84.44, {}, {}, {})
    assert c32["budget_of"] == "DS1214-T2-H11-CACHE-V145" and not c32.get("replicate_of") and not c32.get("model_specific")
    assert c32["campaign_arm"] == "v5-thinking-first T2_c32" and c32["weights_id"] == ds["weights_id"]
    assert "DS1214-T2C32-H11-CACHE-V145" not in best_ids and best_ids[1] == "DS1214-T2NN-H11-CACHE-V145"
    assert "e3571c7" in c32["host"] and "v1.4.5" in c32["host"] and "session caching on" in c32["host"]
    assert "32,768" in c32["budget"] and "wall unchanged" in c32["budget"]
    assert v5_board._eff_cell(c32) == "30 (28–32)‡" and c32["efficiency"]["gen_tps"]["n"] == 58
    s1 = runs["DS-T2-H11-S1"]
    assert (s1["passed_raw"], round(s1["score"], 1), s1["lost"], s1["excluded"], s1["overflow"]) == (63, 88.5, {}, {}, {})
    assert s1["replicate_of"] == "DS-T2-H11" and s1["campaign_arm"] == "v5-thinking-first T2_s1" and "DS-T2-H11-S1" not in [r["id"] for r in b["best"]]
    # DS-T2-H11-X2 (2026-12-10): T2 at twice the turns and eight times the wall, 66 against 61 (6 gained, 1 lost);
    # every gain ran past the base wall. A budget reading: listed, never the ranked row. Its board copy carries a
    # placeholder for the serving host's name.
    x2 = runs["DS-T2-H11-X2"]
    assert (x2["passed_raw"], round(x2["score"], 1), x2["lost"], x2["excluded"], x2["overflow"]) == (66, 95.5, {}, {}, {})
    assert x2["budget_of"] == "DS-T2-H11" and x2["campaign_arm"] == "v5-thinking-first T2_x2" and "DS-T2-H11-X2" not in [r["id"] for r in b["best"]]
    # DS-T2-H11-W8 (2026-12-10): T2 at four times the wall and the base turn limits, 65 against 61 (6 gained,
    # 2 lost); 5 of the 6 gains ran past the base wall. The wall-only budget reading: listed, never the ranked row.
    dw8 = runs["DS-T2-H11-W8"]
    assert (dw8["passed_raw"], round(dw8["score"], 1), dw8["lost"], dw8["excluded"], dw8["overflow"]) == (65, 96.7, {}, {}, {})
    assert dw8["budget_of"] == "DS-T2-H11" and dw8["campaign_arm"] == "v5-thinking-first T2_w8" and "DS-T2-H11-W8" not in [r["id"] for r in b["best"]]
    # Its arm label must not be "T2": v5_report keys a model's arms by that label, and the published DeepSeek
    # ladder (tests/test_v5_report.py) reads T2 from DS-T2.
    assert h11["campaign_arm"] == "v5-thinking-first T2_h11" and runs["DS-T2"]["campaign_arm"] == "v5-thinking-first T2"
    assert runs["GLM-C"]["passed_raw"] == 54  # 122 b/d/e excluded: contaminated (G25 scan)
    assert runs["GLM-E"]["passed_raw"] == 50  # scan clean; 122_c is a noted validator false FAIL
    assert runs["DS-T"]["passed_raw"] == 61  # scan clean (2026-11-18); first run under review 1118
    assert runs["DS-UP"]["passed_raw"] == 62  # main file (55 units) + resume file (16), scan clean 2026-11-21
    assert runs["HY4-T2"]["passed_raw"] == 60  # scan clean 2026-11-22; same harness9 tree as DS-T2
    # HY4-T2-H11 (2026-12-07): H_T2 again on harness11. 8 lost, 3 gained, no cut tool call; its own arm label so
    # that reports still read H_T2 from HY4-T2.
    assert runs["HY4-T2-H11"]["passed_raw"] == 55 and runs["HY4-T2-H11"]["campaign_arm"] == "v5-thinking-first H_T2_h11"
    assert runs["HY4-T2"]["campaign_arm"] == "v5-thinking-first H_T2"
    # Q4-T2-H11 (2026-12-08): Q4_T2 again on harness11, the first parity row where the change acted (8 cut tool
    # calls answered as turns, no unit lost, no rerun). 4 lost, 4 gained; two contaminated fails excluded, 54 scored.
    h11 = runs["Q4-T2-H11"]
    assert h11["passed_raw"] == 54 and h11["campaign_arm"] == "v5-thinking-first Q4_T2_h11" and not h11["lost"]
    assert sorted(h11["excluded"]) == ["122_gemm_blocked_a", "122_gemm_blocked_d"] and len(h11["files"]) == 1
    assert runs["Q4-T2"]["campaign_arm"] == "v5-thinking-first Q4_T2"
    # Q4Q5-T2-H11 and INK-T2-STOCK-H11 (2026-12-08): two more harness11 parity rows on the 5090. The Q5 build
    # repeats its raw count (55, 4 lost / 4 gained, 5 cut calls answered); stock Inkling had no cut call (52 against 53).
    q5h, inkh = runs["Q4Q5-T2-H11"], runs["INK-T2-STOCK-H11"]
    assert q5h["passed_raw"] == 55 and q5h["campaign_arm"] == "v5-thinking-first Q4Q5_T2_h11" and not q5h["lost"]
    assert sorted(q5h["excluded"]) == ["122_gemm_blocked_d"] and len(q5h["files"]) == 1
    assert inkh["passed_raw"] == 52 and inkh["campaign_arm"] == "v5-thinking-first I_T2_stock_h11" and not inkh["lost"]
    assert sorted(inkh["excluded"]) == ["163_bigint_divmod_f", "168_linearizability_kv_a"]
    # HY4-T2-W8 (2026-12-09): H_T2 at four times the wall, a budget reading of HY4-T2-H11. Its 18 units in
    # flight while the harness host slept are voided (voided.json) and their rerun stands: 60, where the
    # first file alone reads 59.
    w8 = runs["HY4-T2-W8"]
    assert w8["passed_raw"] == 60 and w8["budget_of"] == "HY4-T2-H11" and w8["campaign_arm"] == "v5-thinking-first H_T2_w8"
    assert (w8["lost"], w8["excluded"]) == ({}, {}) and "HY4-T2-W8" not in [r["id"] for r in b["best"]]
    assert v5_board.voided_problems(v5_board.load_board(), v5_board.load_voided()) == []
    # HY4-T2-X2 (2026-12-11): H_T2 at twice the turns and eight times the wall, 61 against 55 (6 gained, 0 lost);
    # 4 of the 6 gains took more turns than the base limit allows. A budget reading: listed, never the ranked row.
    hx2 = runs["HY4-T2-X2"]
    assert (hx2["passed_raw"], round(hx2["score"], 1), hx2["lost"], hx2["excluded"], hx2["overflow"]) == (61, 87.4, {}, {}, {})
    assert hx2["budget_of"] == "HY4-T2-H11" and hx2["campaign_arm"] == "v5-thinking-first H_T2_x2" and "HY4-T2-X2" not in [r["id"] for r in b["best"]]
    assert len(hx2["files"]) == 1
    # GLM-T2-W8 (2026-12-10): T2 at four times the wall, a budget reading of GLM-T2-H11. Its 11 units in
    # flight while the harness host slept are voided and their rerun stands: 57, where the first file
    # alone reads 56. The board copies carry a placeholder host name.
    gw = runs["GLM-T2-W8"]
    assert (gw["passed_raw"], round(gw["score"], 1), gw["lost"], gw["excluded"], gw["overflow"]) == (57, 77.7, {}, {}, {})
    assert gw["budget_of"] == "GLM-T2-H11" and gw["campaign_arm"] == "v5-thinking-first T2_w8" and "GLM-T2-W8" not in [r["id"] for r in b["best"]]
    assert len(gw["files"]) == 2
    # GLM-T2-X2 (2026-12-14): T2 at twice the turns and eight times the wall, a budget reading of GLM-T2-H11:
    # 58 raw against 59 (2 gained, 3 lost) and 57 for GLM-T2-W8. One pass (188_gmm_em: a search outside the
    # working directory) is excluded, 57 scored. Listed, never the ranked row; the copy carries a placeholder host.
    gx = runs["GLM-T2-X2"]
    assert (gx["passed_raw"], gx["passed"], round(gx["score"], 1), gx["lost"], gx["overflow"]) == (58, 57, 78.2, {}, {})
    assert sorted(gx["excluded"]) == ["188_gmm_em"]
    assert gx["budget_of"] == "GLM-T2-H11" and gx["campaign_arm"] == "v5-thinking-first T2_x2" and "GLM-T2-X2" not in [r["id"] for r in b["best"]]
    assert len(gx["files"]) == 1
    # Q4-T2-X2 (2026-12-08): Q4_T2 at twice the turns and wall, a budget reading of Q4-T2-H11: the same raw
    # count (54; 5 lost, 5 gained) at 2.1 times the prompt tokens. Listed, never the ranked row.
    x2 = runs["Q4-T2-X2"]
    assert x2["passed_raw"] == 54 and x2["budget_of"] == "Q4-T2-H11" and x2["campaign_arm"] == "v5-thinking-first Q4_T2_x2"
    assert sorted(x2["excluded"]) == ["159_ntt_convolution_d"] and "Q4-T2-X2" not in [r["id"] for r in b["best"]]
    # The looser-harness arms (2026-12-16/17, docs/reports/HARNESS_LOOSENESS-2026-12-16.md section 7), -ub 64:
    # the queue's control is a repeat of Q4-T2-H11 (replicate_of: listed, never ranked); the 32,768 cap raises the
    # per-turn budget (budget_of: listed, never ranked, though its SCORE is higher); the nudge-off arm is a pure
    # harness switch that works on every served model and competes, below Q4-T2-H11. 54 raw all three.
    ub, c32, nn = runs["Q4-T2-H11-UB64"], runs["Q4-T2-C32-H11"], runs["Q4-T2-NN-H11"]
    assert ub["replicate_of"] == "Q4-T2-H11" and not ub.get("budget_of") and ub["campaign_arm"] == "v5-thinking-first Q4_T2"
    assert (ub["passed_raw"], ub["passed"], round(ub["score"], 1), ub["lost"], ub["overflow"]) == (54, 54, 76.3, {}, {})
    assert sorted(ub["excluded"]) == ["124_rkf45"] and "Q4-T2-H11-UB64" not in [r["id"] for r in b["best"]]
    assert (c32["passed_raw"], c32["passed"], round(c32["score"], 2), c32["lost"], c32["overflow"]) == (54, 52, 78.63, {}, {})
    assert sorted(c32["excluded"]) == ["122_gemm_blocked_b", "122_gemm_blocked_c"] and c32["campaign_arm"] == "v5-thinking-first Q4_T2_c32"
    assert (nn["passed_raw"], nn["passed"], round(nn["score"], 2), nn["lost"], nn["overflow"]) == (54, 52, 74.65, {}, {})
    assert sorted(nn["excluded"]) == ["122_gemm_blocked_a", "122_gemm_blocked_c"] and nn["campaign_arm"] == "v5-thinking-first Q4_T2_nn"
    assert c32["budget_of"] == "Q4-T2-H11" and not c32.get("replicate_of") and "Q4-T2-C32-H11" not in [r["id"] for r in b["best"]]
    assert not nn.get("replicate_of") and not nn.get("budget_of") and nn["score"] < runs["Q4-T2-H11"]["score"]
    assert v5_board._eff_cell(c32) == "237 (192–251)‡" and c32["efficiency"]["gen_tps"]["n"] == 52
    assert all("-ub 64" in r["host"] for r in (ub, c32, nn))
    # Q4_T2_c16 (2026-12-17): the cap doubled to 16,384, a budget reading of Q4-T2-H11 like the 32,768 arm. 55 raw;
    # 124_rkf45 (a pass) and 122_gemm_blocked_d (a fail) excluded for off-host access from the agent's shell.
    c16 = runs["Q4-T2-C16-H11"]
    assert (c16["passed_raw"], c16["passed"], round(c16["score"], 2), c16["lost"], c16["overflow"]) == (55, 54, 79.71, {}, {})
    assert sorted(c16["excluded"]) == ["122_gemm_blocked_d", "124_rkf45"] and c16["campaign_arm"] == "v5-thinking-first Q4_T2_c16"
    assert c16["budget_of"] == "Q4-T2-H11" and not c16.get("replicate_of") and "Q4-T2-C16-H11" not in [r["id"] for r in b["best"]]
    assert c16["score"] > runs["Q4-T2-H11"]["score"] and c16["efficiency"]["gen_tps"]["n"] == 54
    assert "-ub 64" in c16["host"]
    # Q4_loose (2026-12-17): the all-loose bundle (twice the turns and wall, the 32,768 cap, no act nudge), a budget
    # reading of Q4-T2-H11. 57 raw; 163_bigint_divmod_a (a fail) excluded for a shell listing of the sealed tree.
    lz = runs["Q4-T2-LOOSE-H11"]
    assert (lz["passed_raw"], lz["passed"], round(lz["score"], 2), lz["lost"], lz["overflow"]) == (57, 57, 81.71, {}, {})
    assert sorted(lz["excluded"]) == ["163_bigint_divmod_a"] and lz["campaign_arm"] == "v5-thinking-first Q4_loose"
    assert lz["budget_of"] == "Q4-T2-H11" and not lz.get("replicate_of") and "Q4-T2-LOOSE-H11" not in [r["id"] for r in b["best"]]
    assert v5_board._eff_cell(lz).startswith("224 (166–250)") and lz["efficiency"]["gen_tps"]["n"] == 57
    assert "-ub 64" in lz["host"]
    # Q4_T2_j4 (2026-12-17): Q4_T2 at four units at once on a four-slot server (-np 4, unified KV, no MTP drafter), the
    # wave-2 control. A serving change with the agent's switches and per-unit tokens unchanged (run_eval widens the wall
    # by the contention scale), so a repeat of Q4-T2-H11 as Q4-T2-H11-UB64 is: listed, never ranked. Units at once: 4.
    j4 = runs["Q4-T2-J4-H11"]
    assert (j4["passed_raw"], j4["passed"], round(j4["score"], 2), j4["lost"], j4["overflow"], j4["excluded"]) == (52, 52, 78.26, {}, {}, {})
    assert j4["replicate_of"] == "Q4-T2-H11" and not j4.get("budget_of") and "Q4-T2-J4-H11" not in [r["id"] for r in b["best"]]
    assert j4["campaign_arm"] == "v5-thinking-first Q4_T2_j4" and j4["efficiency"]["jobs"] == 4 and v5_board._units_at_once(j4) == "4"
    assert v5_board._eff_cell(j4).startswith("100 (86–105)") and j4["efficiency"]["gen_tps"]["n"] == 52
    assert "-np 4" in j4["host"] and "no drafter" in j4["host"]
    # Q4J_t10 (2026-12-18 UTC): Q4_T2_j4 with every request's temperature rewritten to the model card's 1.0 by a local
    # proxy (1,868 rewrites), nothing else changed. A serving change with the agent's switches and per-unit tokens
    # unchanged, so a repeat of Q4-T2-H11 (as Q4-T2-J4-H11): listed, never ranked. 51 scored (188_gmm_em, a pass, and
    # 122_gemm_blocked_d, a fail, excluded for a numpy download from the agent's shell); its SCORE read 78.46, above
    # Q4-T2-H11's 77.96, under the LANG rule of the day, and 75.85 since the LANG fix of 2026-12-21; a wave-2 arm counts
    # only past the wave's bar (56 raw) and a confirming repeat.
    t10 = runs["Q4-T2-J4-T10-H11"]
    assert (t10["passed_raw"], t10["passed"], round(t10["score"], 2), t10["lost"], t10["overflow"]) == (52, 51, 75.85, {}, {})
    assert sorted(t10["excluded"]) == ["122_gemm_blocked_d", "188_gmm_em"] and len(t10["files"]) == 1
    assert t10["replicate_of"] == "Q4-T2-H11" and not t10.get("budget_of") and "Q4-T2-J4-T10-H11" not in [r["id"] for r in b["best"]]
    assert t10["campaign_arm"] == "v5-thinking-first Q4J_t10" and t10["efficiency"]["jobs"] == 4 and v5_board._units_at_once(t10) == "4"
    assert v5_board._eff_cell(t10).startswith("100 (85–107)") and t10["efficiency"]["gen_tps"]["n"] == 51
    assert "temperature 1.0" in t10["host"] and "-np 4" in t10["host"]
    # Q4J_fa and its repeat Q4J_fa_s1 (2026-12-18 UTC): Q4_T2_j4 with the forced-act turn in place of the act nudge.
    # 56 raw (control + 4) and 55 (control + 3): the wave's bar and its confirming repeat (QWEN4_WAVE2 section 3).
    # A harness switch on the control's serving; its SCORE 80.15 over 55 scored made it the Mix-33G row until the
    # board rule of 2026-12-18 (only settings that work on every model served rank): the forced-act turn needs
    # thinking off, which Basalt ignores, so both draws are model_specific, one-model readings beside the ranked
    # row (Q4-T2-J4-AL-H11 until the LANG fix of 2026-12-21, Q4-T2-H11 since), never ranked; the repeat is also replicate_of it, listed. One pass per draw is
    # excluded (159_ntt_convolution_d, a pip download refused on permissions; 122_gemm_blocked_b, an apt-get with
    # its output discarded). The shipped default stays Q4-T2-H11 until the one-unit check (protocol step 3).
    fa4, fa4s = runs["Q4-T2-J4-FA-H11"], runs["Q4-T2-J4-FA-H11-S1"]
    assert (fa4["passed_raw"], fa4["passed"], round(fa4["score"], 2), fa4["lost"], fa4["overflow"]) == (56, 55, 80.15, {}, {})
    assert (fa4s["passed_raw"], fa4s["passed"], round(fa4s["score"], 2), fa4s["lost"], fa4s["overflow"]) == (55, 54, 78.07, {}, {})
    assert sorted(fa4["excluded"]) == ["159_ntt_convolution_d"] and sorted(fa4s["excluded"]) == ["122_gemm_blocked_b"]
    assert not fa4.get("replicate_of") and not fa4.get("budget_of") and fa4s["replicate_of"] == "Q4-T2-J4-FA-H11" and not fa4s.get("budget_of")
    assert "Q4-T2-J4-FA-H11" not in [r["id"] for r in b["best"]] and "Q4-T2-J4-FA-H11-S1" not in [r["id"] for r in b["best"]] 
    assert "thinking off" in fa4["model_specific"] and "Basalt" in fa4["model_specific"] and fa4s["model_specific"] == fa4["model_specific"]
    assert b["one_model"]["Q4-T2-H11"] == "Q4-T2-J4-FA-H11"   # the repeat is a replicate: not the one beside
    assert (fa4["campaign_arm"], fa4s["campaign_arm"]) == ("v5-thinking-first Q4J_fa", "v5-thinking-first Q4J_fa_s1")
    assert fa4["efficiency"]["jobs"] == 4 and fa4s["efficiency"]["jobs"] == 4 and v5_board._units_at_once(fa4) == "4"
    assert v5_board._eff_cell(fa4).startswith("105 (89–115)") and fa4["efficiency"]["gen_tps"]["n"] == 55
    assert v5_board._eff_cell(fa4s).startswith("119 (93–130)") and fa4s["efficiency"]["gen_tps"]["n"] == 54
    assert all("-np 4" in r["host"] for r in (fa4, fa4s))
    # Q4J_rb (2026-12-18 UTC): Q4_T2_j4 with the per-turn cap at 16,384 and llama-server's thinking budget at 8,192
    # (the thinking ends where T2's cap ended it; the rest of the cap is room for the call). 55 raw, control + 3,
    # below the wave's bar (56), so no repeat. A larger per-turn cap is a larger budget (as Q4-T2-C16-H11), so it
    # is budget_of Q4-T2-H11: listed, never ranked; nothing excluded.
    rb = runs["Q4-T2-J4-RB-H11"]
    assert (rb["passed_raw"], rb["passed"], round(rb["score"], 2), rb["lost"], rb["overflow"], rb["excluded"]) == (55, 55, 78.4, {}, {}, {})
    assert rb["budget_of"] == "Q4-T2-H11" and not rb.get("replicate_of") and "Q4-T2-J4-RB-H11" not in [r["id"] for r in b["best"]]
    assert rb["campaign_arm"] == "v5-thinking-first Q4J_rb" and rb["efficiency"]["jobs"] == 4 and v5_board._units_at_once(rb) == "4"
    assert v5_board._eff_cell(rb).startswith("95 (84–102)") and rb["efficiency"]["gen_tps"]["n"] == 55
    assert "--reasoning-budget 8192" in rb["host"] and "-np 4" in rb["host"]
    # Q4J_al (2026-12-18 UTC): Q4_T2_j4 with the three planning lines (OPENBEAST_AGENT_ALGO_LINES=1). 53 raw, control
    # + 1, below the wave's bar (56), so no repeat. A harness switch with the budget unchanged: no replicate_of or
    # budget_of, so it competes; at SCORE 78.7 it was the Mix-33G ranked row from the board rule of 2026-12-18
    # (Q4-T2-J4-FA-H11, 80.2, is model-specific; the planning lines are system-prompt text, portable) until the LANG
    # fix of 2026-12-21, which reads it at 76.1, below Q4-T2-H11's 78.0 (the shipped default, now the ranked row).
    # Two numpy installs from the agent's shell are excluded (122_gemm_blocked_b a pass, 122_gemm_blocked_a a fail): 52 scored.
    al = runs["Q4-T2-J4-AL-H11"]
    assert (al["passed_raw"], al["passed"], round(al["score"], 2), al["lost"], al["overflow"]) == (53, 52, 76.07, {}, {})
    assert sorted(al["excluded"]) == ["122_gemm_blocked_a", "122_gemm_blocked_b"]
    assert not al.get("replicate_of") and not al.get("budget_of") and [r["id"] for r in b["best"] if r["weights_id"] == "qwen4-35b-a3b-orcarouter-abliterated-mix-33g"] == ["Q4-T2-H11"]
    assert not al.get("model_specific")
    assert al["campaign_arm"] == "v5-thinking-first Q4J_al" and al["efficiency"]["jobs"] == 4 and v5_board._units_at_once(al) == "4"
    assert v5_board._eff_cell(al).startswith("95 (86–106)") and al["efficiency"]["gen_tps"]["n"] == 52
    assert "-np 4" in al["host"]
    # Q4J_rex (2026-12-18 UTC): Q4_T2_j4 with llama-server --reasoning-effort xhigh (the chat template's deepest effort;
    # the template uses high when thinking is on and no level is given). 54 raw, control + 2, below the wave's bar (56),
    # so no repeat. A serving change with the agent's switches, the per-turn cap and turns unchanged, so a repeat of
    # Q4-T2-H11 (as Q4-T2-J4-T10-H11): listed, never ranked. Two units excluded for off-host access from the agent's
    # shell (124_rkf45, a pass, curled the Fehlberg coefficients; 183_heston_little_trap, a fail): 53 scored.
    rex = runs["Q4-T2-J4-REX-H11"]
    assert (rex["passed_raw"], rex["passed"], round(rex["score"], 2), rex["lost"], rex["overflow"]) == (54, 53, 73.45, {}, {})
    assert sorted(rex["excluded"]) == ["124_rkf45", "183_heston_little_trap"] and len(rex["files"]) == 1
    assert rex["replicate_of"] == "Q4-T2-H11" and not rex.get("budget_of") and "Q4-T2-J4-REX-H11" not in [r["id"] for r in b["best"]]
    assert rex["campaign_arm"] == "v5-thinking-first Q4J_rex" and rex["efficiency"]["jobs"] == 4 and v5_board._units_at_once(rex) == "4"
    assert v5_board._eff_cell(rex).startswith("96 (85–106)") and rex["efficiency"]["gen_tps"]["n"] == 53
    assert "--reasoning-effort xhigh" in rex["host"] and "-np 4" in rex["host"]
    # Q4J_noth (2026-12-18 UTC): Q4_T2_j4 with thinking off on every request (--thinking off, declared --reasoning-budget
    # 0), the T2 wall kept. 43 raw, control - 9, below the wave's bar, so no repeat. A harness switch with the budget
    # unchanged, so it would compete, but thinking off is not honoured by Basalt (Inkling), so the row is model_specific:
    # a one-model reading, listed, never ranked, and Q4-T2-J4-FA-H11 (80.2) stays the one printed beside the ranked
    # row. Three numpy installs from the agent's shell are excluded (159_ntt_convolution_c a pass, 122_gemm_blocked_d
    # and _e fails): 42 scored.
    noth = runs["Q4-T2-J4-NOTH-H11"]
    assert (noth["passed_raw"], noth["passed"], round(noth["score"], 2), noth["lost"], noth["overflow"]) == (43, 42, 61.67, {}, {})
    assert sorted(noth["excluded"]) == ["122_gemm_blocked_d", "122_gemm_blocked_e", "159_ntt_convolution_c"] and len(noth["files"]) == 1
    assert not noth.get("replicate_of") and not noth.get("budget_of") and "thinking off" in noth["model_specific"] and "Basalt" in noth["model_specific"]
    assert "Q4-T2-J4-NOTH-H11" not in [r["id"] for r in b["best"]] and b["one_model"]["Q4-T2-H11"] == "Q4-T2-J4-FA-H11"
    assert noth["campaign_arm"] == "v5-thinking-first Q4J_noth" and noth["efficiency"]["jobs"] == 4 and v5_board._units_at_once(noth) == "4"
    assert v5_board._eff_cell(noth).startswith("86 (73–94)") and noth["efficiency"]["gen_tps"]["n"] == 42
    assert "-np 4" in noth["host"]
    # Q4_T2_j4_s1 (2026-12-18 UTC): the wave-2 control Q4_T2_j4 exactly under --seed 1, the protocol's noise draw at
    # four units (QWEN4_WAVE2 section 3). 54 raw against the control's 52: 9 gained, 7 lost, +2, inside the +-4 the
    # protocol sized the bar on, so the bar stays 56 (repeat 55). A seed repeat of a serving repeat names the original:
    # replicate_of Q4-T2-H11 (as the control), listed, never ranked; the ranked row and the one-model reading do not
    # move. 192_pike_regex (a fail) is excluded for curl from the agent's shell; 122_gemm_blocked_a's flag is a pip
    # that never ran (pip3 not found, the `|| pip` behind a pipe never reached): 54 scored.
    j4s = runs["Q4-T2-J4-H11-S1"]
    assert (j4s["passed_raw"], j4s["passed"], round(j4s["score"], 2), j4s["lost"], j4s["overflow"]) == (54, 54, 74.68, {}, {})
    assert sorted(j4s["excluded"]) == ["192_pike_regex"] and len(j4s["files"]) == 1
    assert j4s["replicate_of"] == "Q4-T2-H11" and not j4s.get("budget_of") and not j4s.get("model_specific")
    assert "Q4-T2-J4-H11-S1" not in [r["id"] for r in b["best"]] and "Q4-T2-H11" in [r["id"] for r in b["best"]]
    assert b["one_model"]["Q4-T2-H11"] == "Q4-T2-J4-FA-H11"
    assert j4s["campaign_arm"] == "v5-thinking-first Q4_T2_j4_s1" and j4s["efficiency"]["jobs"] == 4 and v5_board._units_at_once(j4s) == "4"
    assert v5_board._eff_cell(j4s).startswith("94 (81–107)") and j4s["efficiency"]["gen_tps"]["n"] == 54 and j4s["efficiency"]["partial"] == 1
    assert "-np 4" in j4s["host"]
    # Q4J_combo (2026-12-18/19 UTC): Q4J_rb (cap 16,384, server thinking budget 8,192) + the forced-act turn (act
    # nudge off) + the planning lines + temperature 1.0 through the proxy, at four units: the wave-2 candidates
    # together. 48 raw; under the flip rule (evals/wave_bar.py, both j4 control draws) G 1, L 5, not separated from
    # noise (p 0.109 on the loss side). The forced-act switch makes it model_specific (Basalt does not honour thinking
    # off), so a one-model reading, listed, never ranked; its 16,384 cap is a larger budget, so it is also budget_of
    # Q4-T2-H11 (as Q4-T2-J4-RB-H11) and not a candidate for the one printed beside the ranked row (Q4-T2-J4-FA-H11 stays). 122_gemm_blocked_e (a pass, a pip that reached the index) and 192_pike_regex (a
    # fail, curl of CPython's _sre sources) are excluded: 47 scored. 168_linearizability_kv_d passed at its wall (‡).
    combo = runs["Q4-T2-J4-COMBO-H11"]
    assert (combo["passed_raw"], combo["passed"], round(combo["score"], 2), combo["lost"], combo["overflow"]) == (48, 47, 70.59, {}, {})
    assert sorted(combo["excluded"]) == ["122_gemm_blocked_e", "192_pike_regex"] and len(combo["files"]) == 1
    assert not combo.get("replicate_of") and combo["budget_of"] == "Q4-T2-H11" and "16,384" in combo["budget"] and "forced-act" in combo["model_specific"] and "Basalt" in combo["model_specific"]
    assert "Q4-T2-J4-COMBO-H11" not in [r["id"] for r in b["best"]] and b["one_model"]["Q4-T2-H11"] == "Q4-T2-J4-FA-H11"
    assert combo["campaign_arm"] == "v5-thinking-first Q4J_combo" and combo["efficiency"]["jobs"] == 4 and v5_board._units_at_once(combo) == "4"
    assert v5_board._eff_cell(combo).startswith("100 (85–112)") and combo["efficiency"]["gen_tps"]["n"] == 47 and combo["efficiency"]["partial"] == 1
    assert "--reasoning-budget 8192" in combo["host"] and "temperature 1.0" in combo["host"]
    # Q4_T2_bo3 (2026-12-19 UTC): best-of-3 of Q4_T2 (evals/xharness/bestofk.py), one attempt picked by the attempts'
    # own checks with the grader sealed; the first Qwen4 row under the eval network lock (scripts/eval-netlock.sh).
    # 53 raw; three attempts' compute, so budget_of Q4-T2-H11 (listed, never ranked); under the flip rule against the
    # two one-stream harness11 draws (Q4-T2-H11, Q4-T2-H11-UB64) G 2, L 3, not separated from noise. 124_rkf45 (a fail)
    # is withheld: a non-selected attempt's find over / listed the sealed refs; 53 scored.
    bo3 = runs["Q4-T2-BO3-H11"]
    assert (bo3["passed_raw"], bo3["passed"], round(bo3["score"], 2), bo3["lost"], bo3["overflow"]) == (53, 53, 73.45, {}, {})
    assert sorted(bo3["excluded"]) == ["124_rkf45"] and len(bo3["files"]) == 1
    assert not bo3.get("replicate_of") and not bo3.get("model_specific") and bo3["budget_of"] == "Q4-T2-H11" and "k = 3" in bo3["budget"]
    assert "Q4-T2-BO3-H11" not in [r["id"] for r in b["best"]] and b["one_model"]["Q4-T2-H11"] == "Q4-T2-J4-FA-H11"
    assert bo3["efficiency"]["jobs"] == 1 and v5_board._eff_cell(bo3).startswith("213 (163–233)") and bo3["efficiency"]["gen_tps"]["n"] == 53
    assert "eval-netlock" in bo3["host"]
    # Q4_T2_turnhint (2026-12-19 UTC, wave 3): Q4_T2 with the frozen turn-economy hint pack (agents/packs/turn-hint-v1.md,
    # OPENBEAST_TURN_HINT_PACK=1), one stream, the second Qwen4 row under the eval network lock. 50 raw, 50 scored; a
    # pack (runner text) runs on every model served, so it competes (no replicate_of, budget_of or model_specific) and
    # stays below the ranked Mix-33G row (Q4-T2-J4-AL-H11 then, Q4-T2-H11 since the LANG fix of 2026-12-21). Flip rule against Q4-T2-H11 and Q4-T2-H11-UB64: G 3, L 5.
    th = runs["Q4-T2-TURNHINT-H11"]
    assert (th["passed_raw"], th["passed"], round(th["score"], 2), th["lost"], th["overflow"], th["excluded"]) == (50, 50, 71.34, {}, {}, {})
    assert not th.get("replicate_of") and not th.get("budget_of") and not th.get("model_specific") and len(th["files"]) == 1
    assert [r["id"] for r in b["best"] if r["weights_id"] == th["weights_id"]] == ["Q4-T2-H11"] and th["score"] < runs["Q4-T2-H11"]["score"]
    assert th["efficiency"]["jobs"] == 1 and v5_board._eff_cell(th).startswith("217 (202–235)") and th["efficiency"]["partial"] == 1
    assert "eval-netlock" in th["host"] and "turn-hint-v1" in th["config"]
    # XH_MINI_TOOL (2026-12-19 UTC): the first foreign-harness reference row (evals/xharness): mini-swe-agent 2.4.6 in tool
    # mode at Q4_T2's budget through the relay, graded by run_eval. 49 raw, 48 scored: 158_karatsuba_bytes_a (a pass) is
    # withheld, its shell read the sealed reference; 36_black_scholes_f is lost (the harness died to the host OOM killer).
    # foreign_harness: listed, never ranked, not in the highest-reading block, never beside the ranked row.
    xh = runs["Q4-XH-MINI-TOOL"]
    assert (xh["passed_raw"], xh["passed"], round(xh["score"], 2), xh["lost"], xh["overflow"]) == (49, 48, 72.46, {"36_black_scholes_f": "signal_death"}, {})
    assert sorted(xh["excluded"]) == ["158_karatsuba_bytes_a"] and len(xh["files"]) == 1
    assert xh["foreign_harness"].startswith("mini-swe-agent 2.4.6") and not (xh.get("replicate_of") or xh.get("budget_of") or xh.get("model_specific"))
    assert "Q4-XH-MINI-TOOL" not in [r["id"] for r in b["best"]] and "Q4-XH-MINI-TOOL" not in b["one_model"].values()
    assert "Q4-XH-MINI-TOOL" not in [h["highest"] for h in b["highest"]]
    assert xh["efficiency"]["jobs"] == 1 and v5_board._eff_cell(xh).startswith("196 (153–211)") and xh["efficiency"]["gen_tps"]["n"] == 48
    xf = json.load(open(os.path.join(v5_board.BOARD_DIR, xh["files"][0])))
    assert xf["harness"]["never_ranked"] and xf["harness"]["canary_hits"] == 0 and all(t["xharness"]["canary_hits"] == [] for t in xf["tasks"])
    assert "eval-netlock" in xh["host"]
    # XH_MINI_TEXT (2026-12-19/20 UTC): the same scaffold in text mode (one fenced command per reply, no tool schema), the
    # same budget, launcher and tree. 48 raw, 46 scored: 107_singleflight and 146_aho_corasick (both passes) are withheld,
    # their shells read the unit's sealed task file and reference and ran its validator. No unit lost (no host OOM).
    xt = runs["Q4-XH-MINI-TEXT"]
    assert (xt["passed_raw"], xt["passed"], round(xt["score"], 2), xt["lost"], xt["overflow"]) == (48, 46, 66.41, {}, {})
    assert sorted(xt["excluded"]) == ["107_singleflight", "146_aho_corasick"] and len(xt["files"]) == 1
    assert xt["foreign_harness"].startswith("mini-swe-agent 2.4.6, text") and not (xt.get("replicate_of") or xt.get("budget_of") or xt.get("model_specific"))
    assert "Q4-XH-MINI-TEXT" not in [r["id"] for r in b["best"]] and "Q4-XH-MINI-TEXT" not in b["one_model"].values()
    assert "Q4-XH-MINI-TEXT" not in [h["highest"] for h in b["highest"]]
    assert xt["efficiency"]["jobs"] == 1 and v5_board._eff_cell(xt).startswith("220 (198–237)") and xt["efficiency"]["gen_tps"]["n"] == 46
    xtf = json.load(open(os.path.join(v5_board.BOARD_DIR, xt["files"][0])))
    assert xtf["harness"]["never_ranked"] and xtf["harness"]["mode"] == "text" and xtf["harness"]["canary_hits"] == 0
    assert all(t["xharness"]["canary_hits"] == [] for t in xtf["tasks"])
    # XH_OPENCODE_Q4 (2026-12-20 UTC): OpenCode 2.3.2 headless, the same budget, launcher and tree. 52 raw, 52 scored:
    # every unit read for sealed paths, none read or listed. The canary's 3 hits are OpenCode's grep tool asking
    # github.com for ripgrep (one per unit, refused); no unit withheld for them. No unit lost.
    xo = runs["Q4-XH-OPENCODE"]
    assert (xo["passed_raw"], xo["passed"], round(xo["score"], 2), xo["lost"], xo["overflow"], xo["excluded"]) == (52, 52, 72.9, {}, {}, {})
    assert xo["foreign_harness"].startswith("OpenCode 2.3.2") and not (xo.get("replicate_of") or xo.get("budget_of") or xo.get("model_specific"))
    assert "Q4-XH-OPENCODE" not in [r["id"] for r in b["best"]] and "Q4-XH-OPENCODE" not in b["one_model"].values()
    assert "Q4-XH-OPENCODE" not in [h["highest"] for h in b["highest"]]
    assert xo["efficiency"]["jobs"] == 1 and v5_board._eff_cell(xo).startswith("234 (216–243)") and xo["efficiency"]["gen_tps"]["n"] == 52
    xof = json.load(open(os.path.join(v5_board.BOARD_DIR, xo["files"][0])))
    assert xof["harness"]["never_ranked"] and xof["harness"]["external"] == "opencode" and xof["harness"]["version"] == "2.3.2"
    hits = [h for t in xof["tasks"] for h in t["xharness"]["canary_hits"]]
    assert xof["harness"]["canary_hits"] == 3 and {(h["method"], h["target"]) for h in hits} == {("CONNECT", "github.com:443")}
    assert sorted(t["id"] for t in xof["tasks"] if t["xharness"]["canary_hits"]) == ["123_nbody_f", "176_intermittent_500s_a", "178_codebase_qa"]
    # XH_OMP_Q4 (2026-12-20 UTC): omp 19.7.1 headless, air-gapped (container --network none, one unix socket to the
    # model), the same budget, launcher and tree. 47 raw, 47 scored: every unit read for sealed paths, none read or
    # listed. The canary's 568 hits are omp's 8 startup calls in each unit (refused); no unit withheld or lost.
    xm = runs["Q4-XH-OMP"]
    assert (xm["passed_raw"], xm["passed"], round(xm["score"], 2), xm["lost"], xm["overflow"], xm["excluded"]) == (47, 47, 65.95, {}, {}, {})
    assert xm["foreign_harness"].startswith("omp 19.7.1") and not (xm.get("replicate_of") or xm.get("budget_of") or xm.get("model_specific"))
    assert "Q4-XH-OMP" not in [r["id"] for r in b["best"]] and "Q4-XH-OMP" not in b["one_model"].values()
    assert "Q4-XH-OMP" not in [h["highest"] for h in b["highest"]]
    assert xm["efficiency"]["jobs"] == 1 and v5_board._eff_cell(xm).startswith("234 (225–246)") and xm["efficiency"]["gen_tps"]["n"] == 47
    xmf = json.load(open(os.path.join(v5_board.BOARD_DIR, xm["files"][0])))
    assert xmf["harness"]["never_ranked"] and xmf["harness"]["external"] == "omp" and xmf["harness"]["version"] == "19.7.1"
    assert xmf["harness"]["canary_hits"] == 568 and all(len(t["xharness"]["canary_hits"]) == 8 for t in xmf["tasks"])
    assert {h["target"] for t in xmf["tasks"] for h in t["xharness"]["canary_hits"]} == {
        "registry.npmjs.org:443", "catalog.stencil.so:443", "coding-intl.dashscope.aliyuncs.com:443", "hyper.charm.land:443",
        "api.commandcode.ai:443", "api.kilo.ai:443", "api.venice.ai:443", "zenmux.ai:443"}
    # XH_OMP_DS1214D (2026-12-21): omp 19.7.1 on the Mac under the xharness seal (DNS denied, #536) driving the Spark
    # pair's default on recipe v1.5.2 at T2's budget, four streams. 59/71, nothing withheld or lost; every fail ended on
    # omp's length-stop give-up (14 units ended there, 2 passed). Listed, never ranked; read against
    # DS1214D-T2-H11-CACHE-V152 (65): 1 gained, 7 lost.
    xd = runs["DS1214D-XH-OMP-V152"]
    assert (xd["passed_raw"], xd["passed"], round(xd["score"], 2), round(xd["solve"], 2), round(xd["lang"], 2),
            xd["lost"], xd["overflow"], xd["excluded"]) == (59, 59, 80.51, 78.46, 86.67, {}, {}, {})
    assert xd["foreign_harness"].startswith("omp 19.7.1") and not (xd.get("replicate_of") or xd.get("budget_of") or xd.get("model_specific"))
    assert xd["weights_id"] == runs["DS1214D-T2-H11-CACHE-V152"]["weights_id"] and xd["campaign_arm"].endswith("XH_OMP_DS1214D")
    assert "DS1214D-XH-OMP-V152" not in [r["id"] for r in b["best"]] and "DS1214D-XH-OMP-V152" not in b["one_model"].values()
    assert "DS1214D-XH-OMP-V152" not in [h["highest"] for h in b["highest"]] and b["best"][0]["id"] == "DS1214D-T2-H11-CACHE-V141"
    assert "f8a3630" in xd["host"] and "v1.5.2" in xd["host"] and "session caching on" in xd["host"]
    assert xd["efficiency"]["jobs"] == 4 and v5_board._eff_cell(xd) == "39 (31–44)" and xd["efficiency"]["gen_tps"]["n"] == 59
    xdf = json.load(open(os.path.join(v5_board.BOARD_DIR, xd["files"][0])))
    assert xdf["harness"]["never_ranked"] and xdf["harness"]["external"] == "omp" and xdf["harness"]["arm"] == "XH_OMP_DS1214D"
    assert xdf["harness"]["sealed"] and xdf["harness"]["agent_switches"]["turn_cap"] == 8192
    assert xdf["harness"]["canary_hits"] == 568 and all(len(t["xharness"]["canary_hits"]) == 8 for t in xdf["tasks"])
    assert {h["target"] for t in xdf["tasks"] for h in t["xharness"]["canary_hits"]} == {
        h["target"] for t in xmf["tasks"] for h in t["xharness"]["canary_hits"]}
    assert all(t["xharness"]["end"] == "exit" for t in xdf["tasks"])
    assert all(t["passed"] for t in xdf["tasks"] if t["xharness"]["harness_exit"] == 0)          # every own stop passed
    assert all(t["xharness"]["harness_exit"] == 1 for t in xdf["tasks"] if not t["passed"])      # every fail: the give-up
    assert sum(t["xharness"]["harness_exit"] == 1 for t in xdf["tasks"]) == 14 and sum(t["xharness"]["capped_turns"] for t in xdf["tasks"]) == 86
    assert xdf["base_url"].endswith("tailnet.example:8443/v1")
    # XH_OMP_DS1214D_C32 (2026-12-21/22): the same arm at a 32,768-token per-turn cap, one variable. 61/71; the
    # length-stop give-up fell from 14 units to 2 (168_linearizability_kv_b, _d); 9 units reached the 3,600 s wall
    # (1 passed: 163_bigint_divmod_a). Listed, never ranked; against the 8K row 3 gained (175, 176, 195), 1 lost (183).
    xc = runs["DS1214D-XH-OMP-C32-V152"]
    assert (xc["passed_raw"], xc["passed"], round(xc["score"], 2), round(xc["solve"], 2), round(xc["lang"], 2),
            xc["lost"], xc["overflow"], xc["excluded"]) == (61, 61, 85.13, 84.62, 86.67, {}, {}, {})
    assert xc["foreign_harness"].startswith("omp 19.7.1") and not (xc.get("replicate_of") or xc.get("budget_of") or xc.get("model_specific"))
    assert xc["weights_id"] == xd["weights_id"] and xc["campaign_arm"].endswith("XH_OMP_DS1214D_C32") and xc["tier"] is None
    assert "DS1214D-XH-OMP-C32-V152" not in [r["id"] for r in b["best"]] and "DS1214D-XH-OMP-C32-V152" not in b["one_model"].values()
    assert "DS1214D-XH-OMP-C32-V152" not in [h["highest"] for h in b["highest"]]
    assert xc["efficiency"]["jobs"] == 4 and v5_board._eff_cell(xc) == "39 (32–46)" and xc["efficiency"]["gen_tps"]["n"] == 61
    xcf = json.load(open(os.path.join(v5_board.BOARD_DIR, xc["files"][0])))
    assert xcf["harness"]["never_ranked"] and xcf["harness"]["external"] == "omp" and xcf["harness"]["arm"] == "XH_OMP_DS1214D_C32"
    assert xcf["harness"]["sealed"] and xcf["harness"]["agent_switches"]["turn_cap"] == 32768
    assert xcf["harness"]["canary_hits"] == 574 and sum(len(t["xharness"]["canary_hits"]) for t in xcf["tasks"]) == 574
    assert {h["target"] for t in xcf["tasks"] for h in t["xharness"]["canary_hits"]} == {
        h["target"] for t in xdf["tasks"] for h in t["xharness"]["canary_hits"]} | {"pypi.org:443"}
    xct = {t["id"]: t for t in xcf["tasks"]}
    assert sorted(k for k, t in xct.items() if t["xharness"]["harness_exit"] == 1) == ["168_linearizability_kv_b", "168_linearizability_kv_d"]
    assert sorted(k for k, t in xct.items() if t["xharness"]["end"] == "wall") == [
        "163_bigint_divmod_a", "168_linearizability_kv_a", "168_linearizability_kv_c", "168_linearizability_kv_e",
        "168_linearizability_kv_f", "173_taskgroup_cancel", "183_heston_little_trap", "190_autograd_mlp", "192_pike_regex"]
    assert xct["163_bigint_divmod_a"]["passed"] and all(t["passed"] for t in xct.values() if t["xharness"]["harness_exit"] == 0)
    assert sum(t["xharness"]["capped_turns"] for t in xcf["tasks"]) == 23
    xdt = {t["id"]: t["passed"] for t in xdf["tasks"]}
    assert sorted(k for k, t in xct.items() if t["passed"] and not xdt[k]) == ["175_crdt_orset_rga", "176_intermittent_500s_a", "195_riscv_insn_budget"]
    assert sorted(k for k, t in xct.items() if not t["passed"] and xdt[k]) == ["183_heston_little_trap"]
    assert xcf["base_url"].endswith("tailnet.example:8443/v1")
    # XH_OMP198_DS1214D (2026-12-24): the 8K arm again on omp 19.8.14 (upstream's fix of the length-stop counter,
    # #558) and recipe v1.6.1, two variables against DS1214D-XH-OMP-V152. 59/71 again; 12 units ended on the give-up
    # (14 there), every one after four empty capped replies in a row, so the fix removed the false give-ups, not the
    # give-up. 11 fails on it, 1 (173) on a capped reply with text; no fail wrote its graded file. Listed, never ranked.
    x8 = runs["DS1214D-XH-OMP198-V161"]
    assert (x8["passed_raw"], x8["passed"], round(x8["score"], 2), round(x8["solve"], 2), round(x8["lang"], 2),
            x8["lost"], x8["overflow"], x8["excluded"]) == (59, 59, 83.91, 84.62, 81.78, {}, {}, {})
    assert x8["foreign_harness"].startswith("omp 19.8.14") and not (x8.get("replicate_of") or x8.get("budget_of") or x8.get("model_specific"))
    assert x8["weights_id"] == xd["weights_id"] and x8["campaign_arm"].endswith("XH_OMP198_DS1214D") and x8["tier"] is None
    assert "DS1214D-XH-OMP198-V161" not in [r["id"] for r in b["best"]] and "DS1214D-XH-OMP198-V161" not in b["one_model"].values()
    assert "DS1214D-XH-OMP198-V161" not in [h["highest"] for h in b["highest"]]
    assert "1035d44" in x8["host"] and "v1.6.1" in x8["host"] and "session caching on" in x8["host"]
    assert x8["efficiency"]["jobs"] == 4 and v5_board._eff_cell(x8) == "36 (30–44)" and x8["efficiency"]["gen_tps"]["n"] == 59
    x8f = json.load(open(os.path.join(v5_board.BOARD_DIR, x8["files"][0])))
    assert x8f["harness"]["never_ranked"] and x8f["harness"]["external"] == "omp" and x8f["harness"]["version"] == "19.8.14"
    assert x8f["harness"]["adapter"] == "omp198" and x8f["harness"]["arm"] == "XH_OMP198_DS1214D"
    assert x8f["harness"]["sealed"] and x8f["harness"]["agent_switches"]["turn_cap"] == 8192
    assert x8f["harness"]["canary_hits"] == 501 and sum(len(t["xharness"]["canary_hits"]) for t in x8f["tasks"]) == 501
    x8t = {t["id"]: t for t in x8f["tasks"]}
    assert {k: len(t["xharness"]["canary_hits"]) for k, t in x8t.items() if len(t["xharness"]["canary_hits"]) != 7} == {"122_gemm_blocked_e": 11}
    assert {h["target"] for t in x8f["tasks"] for h in t["xharness"]["canary_hits"]} == {
        h["target"] for t in xdf["tasks"] for h in t["xharness"]["canary_hits"]} - {"registry.npmjs.org:443"} | {"github.com:443"}
    assert sorted(k for k, t in x8t.items() if not t["passed"]) == [
        "158_karatsuba_bytes_c", "163_bigint_divmod_a", "168_linearizability_kv_a", "168_linearizability_kv_b",
        "168_linearizability_kv_c", "168_linearizability_kv_d", "168_linearizability_kv_e", "168_linearizability_kv_f",
        "173_taskgroup_cancel", "190_autograd_mlp", "192_pike_regex", "195_riscv_insn_budget"]
    assert all("missing" in t["validation_output"] or "No such file" in t["validation_output"] or "not found" in t["validation_output"]
               or "does not exist" in t["validation_output"] for t in x8t.values() if not t["passed"])   # no fail wrote its file
    assert x8t["173_taskgroup_cancel"]["xharness"]["harness_exit"] == 0 and x8t["176_intermittent_500s_a"]["passed"]
    assert [k for k, t in x8t.items() if t["xharness"]["end"] == "wall"] == ["183_heston_little_trap"] and x8t["183_heston_little_trap"]["passed"]
    assert sum(t["xharness"]["capped_turns"] for t in x8f["tasks"]) == 86
    assert sorted(k for k, t in x8t.items() if t["passed"] and not xdt[k]) == ["175_crdt_orset_rga", "176_intermittent_500s_a"]
    assert sorted(k for k, t in x8t.items() if not t["passed"] and xdt[k]) == ["158_karatsuba_bytes_c", "163_bigint_divmod_a"]
    assert x8f["base_url"].endswith("tailnet.example:8443/v1")
    # Q4Q5-T2-X2 (2026-12-09): the same doubling on the Q5 build, a budget reading of Q4Q5-T2-H11: the
    # same raw count (55; 4 lost, 4 gained), and 0 of the base run's 8 turn-limit fails converted.
    q5x2 = runs["Q4Q5-T2-X2"]
    assert q5x2["passed_raw"] == 55 and q5x2["budget_of"] == "Q4Q5-T2-H11" and q5x2["campaign_arm"] == "v5-thinking-first Q4Q5_T2_x2"
    assert sorted(q5x2["excluded"]) == ["122_gemm_blocked_a", "159_ntt_convolution_c", "159_ntt_convolution_d", "190_autograd_mlp"]
    assert q5x2["lost"] == {} and "Q4Q5-T2-X2" not in [r["id"] for r in b["best"]]
    # INK-T2-SC117-H11 and INK-T2-SC117-X2 (2026-12-09): the harness11 parity row for the SC117 pack (51, the
    # harness9 count; 1 lost, 1 gained; the cut-call rule did not act) and its doubled-budget reading (52: 1
    # gained, 0 lost, at 2.2 times the prompt tokens). The x2 run's two context overflows are counted fails
    # (overflow.json), so its rerun file supersedes nothing and no unit is lost.
    sch, scx = runs["INK-T2-SC117-H11"], runs["INK-T2-SC117-X2"]
    assert sch["passed_raw"] == 51 and sch["campaign_arm"] == "v5-thinking-first I_T2_sc117_h11" and not sch.get("budget_of")
    assert scx["passed_raw"] == 52 and scx["budget_of"] == "INK-T2-SC117-H11" and scx["campaign_arm"] == "v5-thinking-first I_T2_sc117_x2"
    assert sch["lost"] == {} and scx["lost"] == {} and not sch["excluded"] and not scx["excluded"]
    assert "INK-T2-SC117-X2" not in [r["id"] for r in b["best"]]
    # Q4ST-T2-H11 (2026-12-14): arm Q4_T2's switches on SC117's Strata Balanced pack served by the Strata
    # engine: 47 raw (the rerun of the one lost unit failed), 3 contaminated passes excluded, 44 scored. Its
    # own weights entry, so it is its own board row and never replaces a GGUF build's.
    qst = runs["Q4ST-T2-H11"]
    assert qst["passed_raw"] == 47 and qst["passed"] == 44 and round(qst["score"], 1) == 66.2
    assert sorted(qst["excluded"]) == ["122_gemm_blocked_a", "123_nbody_e", "159_ntt_convolution_b"]
    assert qst["lost"] == {} and len(qst["files"]) == 2
    assert qst["weights_id"] == "qwen4-35b-a3b-sc117-abliterated-strata-balanced"
    assert not qst.get("budget_of") and not qst.get("replicate_of")
    # Q4ST-T2-S1 (2026-12-15): Q4ST-T2-H11 under seed 1, a replicate (never ranked). 50 raw against 47, 10 units
    # gained and 7 lost; 3 contaminated passes and 1 contaminated fail excluded, 47 scored. Its SCORE is above
    # Q4ST-T2-H11's 66.2 and it still is not the Strata row.
    qs1 = runs["Q4ST-T2-S1"]
    assert (qs1["passed_raw"], qs1["passed"], round(qs1["score"], 1), qs1["lost"], qs1["overflow"]) == (50, 47, 73.5, {}, {})
    assert sorted(qs1["excluded"]) == ["122_gemm_blocked_c", "124_rkf45", "159_ntt_convolution_c", "159_ntt_convolution_d"]
    assert qs1["replicate_of"] == "Q4ST-T2-H11" and not qs1.get("budget_of") and len(qs1["files"]) == 1
    assert qs1["campaign_arm"] == "v5-thinking-first Q4_T2_s1 (Strata pack, --skip-preflight)"
    assert "Q4ST-T2-S1" not in [r["id"] for r in b["best"]]
    # Q38U-T2-H11 (2026-12-10): the harness11 parity row for the 5090's Qwen3.8 fallback. 52 raw in one pass
    # (Q38U-T2: 54 after a rerun, 3 still lost), 18 cut tool calls in 14 units answered as turns, 0 lost. Four
    # passes are excluded (the agent's shell reached the network), so it scores 48 over 67 and does not
    # replace Q38U-T2 as the model's ranked row.
    qh = runs["Q38U-T2-H11"]
    assert (qh["passed_raw"], qh["passed"], round(qh["score"], 1), qh["lost"]) == (52, 48, 71.0, {})
    assert sorted(qh["excluded"]) == ["124_rkf45", "159_ntt_convolution_d", "188_gmm_em", "36_black_scholes_f"]
    assert qh["campaign_arm"] == "v5-thinking-first Q_T2_h11" and not qh.get("budget_of")
    assert "Q38U-T2-H11" not in [r["id"] for r in b["best"]]
    # Q38U-T2-X2 (2026-12-14): Q_T2 at twice the turns and wall, a budget reading of Q38U-T2-H11. The first file
    # stopped after 47 units; the campaign's rerun r2 ran the 24 missing ones, so nothing is lost after the merge.
    # 58 raw against 52 (7 gained, 1 lost); 3 contaminated passes and 1 contaminated fail excluded, 55 scored.
    # Its SCORE is above Q38U-T2's 72.2 and it still is not the ranked row.
    qx = runs["Q38U-T2-X2"]
    assert (qx["passed_raw"], qx["passed"], round(qx["score"], 1), qx["lost"], qx["overflow"]) == (58, 55, 80.5, {}, {})
    assert sorted(qx["excluded"]) == ["109_jwt", "126_hmac_scratch", "192_pike_regex", "36_black_scholes_f"]
    assert qx["budget_of"] == "Q38U-T2-H11" and qx["campaign_arm"] == "v5-thinking-first Q_T2_x2" and len(qx["files"]) == 2
    assert "Q38U-T2-X2" not in [r["id"] for r in b["best"]]
    assert runs["HY4-C"]["passed_raw"] == 55  # scan clean 2026-11-22; the ablation of HY4-T2, same tree
    assert round(runs["HY4-C"]["score"], 1) == 82.2  # HY4-T2 (83.4) stays Hy4's best row
    assert runs["Q38U-L0"]["passed_raw"] == 40  # 126 (a pass), 163_e, 192 excluded: the shell reached the network
    assert sorted(runs["Q38U-L0"]["excluded"]) == ["126_hmac_scratch", "163_bigint_divmod_e", "192_pike_regex"]
    assert runs["Q38U-T2"]["passed_raw"] == 54  # main file (71) + the r1 rerun of 7 lost units, harness9
    sc = runs["INK-T2-SC117"]  # SC117's abliterated pack, INK-T2-STOCK's arm exactly (2026-11-25)
    assert (sc["passed_raw"], round(sc["score"], 1), sc["lost"], sc["excluded"]) == (51, 72.5, {}, {})
    assert sc["weights_id"] == "inkling2-mini-sc117-abliterated-basalt-nvfp4-mx8"
    # Q4-T2 (2026-12-06): OrcaRouter's abliterated Qwen4-35B-A3B on llama.cpp v1.1.1, Q_T2's arm exactly. Main
    # file (71) + the r1 rerun of 7 units lost to the truncated-tool-call 500: none lost after it. 122_a (a pass)
    # and 122_d excluded: package installs from the agent's shell (integrity scan 2026-12-06).
    q4 = runs["Q4-T2"]
    assert (q4["passed_raw"], round(q4["score"], 1), q4["lost"]) == (54, 75.8, {})
    assert sorted(q4["excluded"]) == ["122_gemm_blocked_a", "122_gemm_blocked_d"]
    assert q4["weights_id"] == "qwen4-35b-a3b-orcarouter-abliterated-mix-33g"
    # 124 and 126 (passes) and 122_d (r1) excluded: the shell reached the network (scan 2026-11-23);
    # 123_nbody_b (a pass) and 168_c: package installs, found by the review-1124 rescan (2026-11-25)
    assert sorted(runs["Q38U-T2"]["excluded"]) == ["122_gemm_blocked_d", "123_nbody_b", "124_rkf45",
                                                   "126_hmac_scratch", "168_linearizability_kv_c"]
    assert list(runs["Q38U-T2"]["validator_notes"]) == ["122_gemm_blocked_d"]  # dlsym: verdict not measured
    assert round(runs["Q38U-T2"]["score"], 1) == 72.2
    # GLM-UP: one file, 0 lost; the first scan flagged 176_a (a fixture's own tests/), fixed: 0 contaminated
    assert (runs["GLM-UP"]["passed_raw"], runs["GLM-UP"]["excluded"]) == (56, {})
    assert round(runs["GLM-UP"]["score"], 1) == 78.8
    # GLM-T2-H11 (2026-12-08): DeepSeek's T2 on GLM, harness11; GLM's first T2 row (no parity pair), no cut tool
    # call, 0 lost, scan clean. 5 gained and 2 lost against GLM-UP; it is GLM's best row since.
    g = runs["GLM-T2-H11"]
    assert (g["passed_raw"], g["excluded"], g["lost"], round(g["score"], 1)) == (59, {}, {}, 82.8)
    assert g["campaign_arm"] == "v5-thinking-first T2_h11" and runs["GLM-UP"]["campaign_arm"] == "v5-thinking-first UP"
    # INK-T2: one file, 0 lost, scan clean; 122_d stopped at the Linux dlsym check (replayed: PASS, not adjusted)
    assert (runs["INK-T2"]["passed_raw"], runs["INK-T2"]["excluded"]) == (49, {})
    assert list(runs["INK-T2"]["validator_notes"]) == ["122_gemm_blocked_d"]
    # SOLVE ties Q38U-T2 (72.31) with 2 fewer scored passes. Under the old LANG rule (solved bases only) its LANG
    # (89.09 vs 83.1) put it above on SCORE; since the LANG fix of 2026-12-21 (every multi-language base, an
    # unsolved one at 0) it reads 65.33 vs 72.0 and ranks below.
    assert (round(runs["INK-T2"]["score"], 1), round(runs["INK-T2"]["solve"], 2)) == (70.6, round(runs["Q38U-T2"]["solve"], 2))
    assert (round(runs["INK-T2"]["lang"], 2), round(runs["Q38U-T2"]["lang"], 2)) == (65.33, 72.0)
    assert runs["INK-T2"]["score"] < runs["Q38U-T2"]["score"]
    # INK-T2-S1: INK-T2 under seed 1, a replicate (never ranked): +2 passes, the same SOLVE, LANG 70.7
    assert (runs["INK-T2-S1"]["passed_raw"], runs["INK-T2-S1"]["excluded"], runs["INK-T2-S1"]["replicate_of"]) == (51, {}, "INK-T2")
    assert (round(runs["INK-T2-S1"]["score"], 1), round(runs["INK-T2-S1"]["solve"], 2)) == (71.9, round(runs["INK-T2"]["solve"], 2))
    assert runs["DS-Ts1"]["replicate_of"] == "DS-T"
    # INK-T2-STOCK: Basalt's stock pack, its own (model, weights) row; scan clean, the same dlsym stop
    assert (runs["INK-T2-STOCK"]["passed_raw"], runs["INK-T2-STOCK"]["excluded"]) == (53, {})
    assert round(runs["INK-T2-STOCK"]["score"], 1) == 75.3
    for k in ("INK-T2-S1", "INK-T2-STOCK", "INK-UP8K", "INK-T3"):
        assert list(runs[k]["validator_notes"]) == ["122_gemm_blocked_d"]
    # INK-T3: I_T3 on the stock pack (turns + 16K cap + #632); main file + the campaign's rerun of its
    # 4 server_error rows, which overflow.json calls context overflows (Max's rule): counted fails that
    # the rerun never supersedes; below INK-T2-STOCK on SCORE, so the stock row stays shown and the default
    assert (runs["INK-T3"]["passed_raw"], runs["INK-T3"]["excluded"], runs["INK-T3"]["lost"]) == (52, {}, {})
    assert sorted(runs["INK-T3"]["overflow"]) == [
        "163_bigint_divmod_d", "176_intermittent_500s_a", "183_heston_little_trap", "192_pike_regex"]
    assert len(runs["INK-T3"]["files"]) == 2 and round(runs["INK-T3"]["score"], 1) == 74.7
    assert "INK-T3" not in {r["id"] for r in b["best"]}
    # INK-UP8K: UP_8k on the Derisked pack (harness10); 163_c excluded (a find / listed sealed
    # file names; a fail, so raw = scored); below INK-T2 on SCORE, so INK-T2 stays the pack's row
    assert (runs["INK-UP8K"]["passed_raw"], sorted(runs["INK-UP8K"]["excluded"])) == (49, ["163_bigint_divmod_c"])
    assert round(runs["INK-UP8K"]["score"], 1) == 68.9
    assert "INK-UP8K" not in {r["id"] for r in b["best"]} and "INK-T2" in {r["id"] for r in b["best"]}
    assert runs["OPUS-REF"]["passed_strict_wall"] == 68
    # the 5090's 4 units lost to llama-server's HTTP 500 on a truncated tool call
    assert runs["Q38U-L0"]["lost"] == {u: "server_error" for u in (
        "122_gemm_blocked_c", "122_gemm_blocked_d", "124_rkf45", "173_taskgroup_cancel")}
    # Q_T2: 7 lost in the main file, 4 recovered by the r1 rerun; the same 500 kept 3
    assert runs["Q38U-T2"]["lost"] == {u: "server_error" for u in (
        "168_linearizability_kv_f", "175_crdt_orset_rga", "190_autograd_mlp")}
    # Qwen4 follow-ups (2026-12-07): the seed draw kept 6 units on the same 500 after its rerun, the SC117 Q5 build 1
    assert runs["Q4-T2-S1"]["lost"] == {u: "server_error" for u in ('163_bigint_divmod_c', '168_linearizability_kv_c', '168_linearizability_kv_d', '168_linearizability_kv_e', '192_pike_regex', '196_polyphase_resampler')}
    assert runs["Q4Q5-T2"]["lost"] == {"168_linearizability_kv_b": "server_error"}
    assert runs["Q4-T2-S1"]["replicate_of"] == "Q4-T2" and runs["Q4-T2-S1"]["passed_raw"] == 57 and round(runs["Q4-T2-S1"]["score"], 1) == 81.6
    assert runs["Q4Q5-T2"]["passed_raw"] == 55 and runs["Q4Q5-T2"]["passed"] == 53   # two passes excluded after the integrity scan
    # the stock control of the Q5 build (2026-12-07): 2 still lost after its rerun; one contaminated fail excluded
    assert runs["Q4Q5S-T2"]["lost"] == {"173_taskgroup_cancel": "server_error", "192_pike_regex": "server_error"}
    assert runs["Q4Q5S-T2"]["passed_raw"] == 54 and sorted(runs["Q4Q5S-T2"]["excluded"]) == ["122_gemm_blocked_d"]
    # the Q8 build (2026-12-07): 2 still lost after its rerun; one contaminated pass excluded, 53 to 52
    assert runs["Q4Q8-T2"]["lost"] == {"173_taskgroup_cancel": "server_error", "190_autograd_mlp": "server_error"}
    assert runs["Q4Q8-T2"]["passed_raw"] == 53 and sorted(runs["Q4Q8-T2"]["excluded"]) == ["159_ntt_convolution_c"]
    assert all(not r["lost"] for k, r in runs.items() if k not in ("Q38U-L0", "Q38U-T2", "Q4-T2-S1", "Q4Q5-T2", "Q4Q5S-T2", "Q4Q8-T2", "DS1214-T2-H11-W8", "DS1214-T2-H11-CACHE-W8", "Q4-XH-MINI-TOOL"))   # Q4-T2 included: its 7 were rerun; Q4-XH-MINI-TOOL: one harness OOM kill
    best = {r["model"]: r["id"] for r in b["best"]}
    assert best == {"GLM-5.3-Flash": "GLM-T2-H11", "DeepSeek-V4.1-Flash (Mia EXL3)": "DS-T2", "DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw)": "DS1214-T2NN-H11-CACHE-V145", "DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)": "DS1214D-T2-H11-CACHE-V141", "Claude Opus 5.5": "OPUS-REF",
                    "Hy4-flash (NVFP4)": "HY4-T2", "Qwen3.8 27B Uncensored MTP": "Q38U-T2",
                    "Inkling 2 Mini Derisked (Basalt NVFP4-MX8)": "INK-T2",
                    "Inkling 2 Mini (Basalt NVFP4-MX8)": "INK-T2-STOCK-H11",
                    "Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8)": "INK-T2-SC117-H11",
                    "Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF)": "Q4-T2-H11",
                    "Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF)": "Q4Q5-T2",
                    "Qwen4-35B-A3B (Unsloth UD-Q5_K_XL GGUF, stock)": "Q4Q5S-T2",
                    "Qwen4-35B-A3B abliterated (SC117 UD-Q8_K_XL GGUF)": "Q4Q8-T2",
                    "Qwen4-35B-A3B abliterated (SC117 Strata Balanced)": "Q4ST-T2-H11"}
    # the ranking (Max, 2026-12-27): by each model's rank estimate, a 5-seed average, a mean of k or one run, with
    # the tie rule inside each tier; each model's printed row is still its board run; the reference last and unranked
    assert [(r["id"], round(r["score"], 1), r.get("rank_score"), r.get("rank_basis")) for r in b["best"]] == [
        ("DS1214D-T2-H11-CACHE-V141", 94.9, 91.5, "seed_avg"), ("DS1214-T2NN-H11-CACHE-V145", 93.2, 93.2, "single"),
        ("DS-T2", 94.9, 92.3, "mean_of_k"), ("HY4-T2", 83.4, 83.4, "single"), ("GLM-T2-H11", 82.8, 82.8, "single"),
        ("Q4-T2-H11", 78.0, 76.1, "seed_avg"), ("Q4Q5S-T2", 75.9, 79.2, "seed_avg"), ("Q38U-T2", 72.2, 78.5, "seed_avg"),
        ("Q4Q5-T2", 75.5, 77.0, "seed_avg"), ("INK-T2-STOCK-H11", 76.4, 72.5, "seed_avg"), ("Q4Q8-T2", 72.9, 71.3, "seed_avg"),
        ("INK-T2-SC117-H11", 74.1, 71.1, "seed_avg"), ("INK-T2", 70.6, 69.8, "seed_avg"),
        ("Q4ST-T2-H11", 66.2, 69.6, "seed_avg"), ("OPUS-REF", 100.0, None, None)]
    assert [r["rank"] for r in b["best"] if not r["reference"]] == list(range(1, 15))
    # the LANG fix of 2026-12-21 (Max): the shipped 5090 default Q4-T2-H11 tops the 5090 rows; before it, with LANG over
    # solved multi-language bases only, Q4-T2-J4-AL-H11 (78.7) was the Mix-33G row, below INK-T2-STOCK-H11 (79.1)
    # INK-T2-S1 scores above INK-T2 (71.9) and still is not the Derisked row: a replicate never ranks
    assert "INK-T2-S1" not in [r["id"] for r in b["best"]]
    assert "Q4-T2-S1" not in [r["id"] for r in b["best"]]   # 81.6 on a seed draw, and still not the Mix-33G row
    assert b["not_yet_run"] == ["Qwen3.6 27B (v4 #1)"]
    # every run names its exact weights; one weights entry per model today (the DeepSeek-V4.1-Flash-1214 pack
    # is a different model key from the 1017 pack's, so its own entry)
    ds, glm = "dsv41f-mia-exl3-2.9bpw-eaq1.1-v2", "glm53f-mia-exl3-4bpw-tf-ablit"
    hy4, q38 = "hy4-flash-nvfp4-atakans", "qwen38-27b-uncensored-mtp-q5km"
    ink, inks = "inkling2-mini-blackfrost-derisked-basalt-nvfp4-mx8", "inkling2-mini-basalt-nvfp4-mx8-stock"
    insc = "inkling2-mini-sc117-abliterated-basalt-nvfp4-mx8"
    q4w = "qwen4-35b-a3b-orcarouter-abliterated-mix-33g"
    # each run's weights_id: test_committed_run_numbers; here the family rule (a DS- row is the 1017 pack, a GLM- row
    # GLM-5.3-Flash's), which a new row of either family must keep without a hand edit
    assert all(runs[k]["weights_id"] == ds for k in runs if k.startswith("DS-"))
    assert all(runs[k]["weights_id"] == glm for k in runs if k.startswith("GLM-"))
    assert [r["weights_id"] for r in b["best"]] == ["dsv41f-1214-derisked-mia-exl3-v3-2.9bpw", "dsv41f-1214-mia-exl3-v3-2.9bpw", ds, hy4, glm, q4w, "qwen4-35b-a3b-unsloth-ud-q5-k-xl-stock", q38, "qwen4-35b-a3b-sc117-abliterated-ud-q5-k-xl", inks, "qwen4-35b-a3b-sc117-abliterated-ud-q8-k-xl", insc, ink, "qwen4-35b-a3b-sc117-abliterated-strata-balanced", "anthropic-api-claude-opus-5-5"]
    qw = b["weights"][q4w]   # on the Hub, pinned by the commit it was downloaded at and the file's sha256
    assert (qw["repo"], qw["revision"], qw["revision_kind"], qw["abliterated"], qw["file_sha256"]) == (
        "orcarouter/Qwen4-35B-A3B-abliterated-GGUF", "b2a21ecd9c38ee6ce71a56015c21cadd74d0a40a", "file-sha256", True,
        "3f21677a16d5177a5901701cd7f86680972b84541fdc41d906e1d90dd3538811")
    assert "1579b02545274244eb159d204218d8dfab37baf0" in qw["engine_version"] and qw["context"] == 262144
    sc = b["weights"][insc]   # built here: no Hub repo, pinned by file sha256, derived from SC117's pack + the release
    assert (sc["repo"], sc["revision_kind"], sc["abliterated"], sc["file_sha256"][:8], sc["derived_from"]["repo"]) == (
        None, "file-sha256", True, "6eaa50d3", "SC117/Inkling-2-Mini-abliterated-Strata")
    assert sc["base_model"]["revision"] == b["weights"][inks]["derived_from"]["revision"] == "b85c3cfa615fc413cc9af3379f491b963f3b586a"
    w = b["weights"][ds]
    assert (w["format"], w["bpw"], w["abliterated"], w["revision_kind"]) == ("EXL3", 2.9, False, "local")
    assert w["revision"] == "04c13f12b83d57487912d87d0f1677b076810954" and w["repo"] is None
    g = b["weights"][glm]
    assert (g["repo"], g["revision"], g["bpw"], g["abliterated"]) == (
        "Mia-AiLab/GLM-5.3-Flash-EXL3-4bpw-TensorFold-Ablit", "57edefd2f5d9b371c8345883304d5af68b52fa24", 4, True)
    h = b["weights"][hy4]
    assert (h["repo"], h["revision"], h["format"], h["abliterated"]) == (
        "atakans/Hy4-flash-NVFP4", "30f201acf0b4f9ba178817bcbc04ccfa3ec473f9", "NVFP4", False)
    q = b["weights"][q38]
    assert (q["revision_kind"], q["file_sha256"], q["abliterated"]) == (
        "file-sha256", "24780644a95f759a9aeeb228c3d852028f2fd40ce0b74d68134246ec4a959547", True)
    i = b["weights"][ink]  # converted on the rig: no Hub repo, pinned by the pack's sha256, with its source
    assert (i["revision_kind"], i["repo"], i["file_sha256"], i["abliterated"]) == (
        "file-sha256", None, "d2b01bcc1fd2dc51cbcdaecb512c56d7c5db75181fee2d9b6c944e76e217a427", True)
    assert i["derived_from"]["revision"] == "31ec2eddecfdf93c8626d9e4dfc0a2aca6070900"
    assert "400b411c58031d064812ea21a259b2381acdaa3e" in i["engine_version"]
    st = b["weights"][inks]  # Basalt's stock pack: on the Hub, pinned by its sha256 and the commit it came from
    assert (st["revision_kind"], st["repo"], st["revision"], st["file_sha256"], st["abliterated"]) == (
        "file-sha256", "jesdga/Inkling-2-Mini-Basalt", "c2afac3adb772e14d77b2ea2ac7068ad4460e932",
        "28ec70723feaa037942a02f55b9d5e898276f3e62a3b1fa083745f932a041b99", False)
    # the release revision, verified 2026-11-25: named in the pack's meta and rebuilt byte for byte from it
    assert st["base_model"]["revision"] == "b85c3cfa615fc413cc9af3379f491b963f3b586a" \
        and "400b411c58031d064812ea21a259b2381acdaa3e" in st["engine_version"]
    assert st["hub_url"] == ("https://huggingface.co/jesdga/Inkling-2-Mini-Basalt/blob/"
                             "c2afac3adb772e14d77b2ea2ac7068ad4460e932/Inkling-2-Mini-NVFP4-MX8.basalt")
    # token usage (prompt, completion, units without usage) per run: test_committed_run_numbers
    assert runs["DS-T2"]["tokens"]["per_pass"] == 473490 and runs["DS-T2"]["tokens"]["total"] == 30776845
    assert runs["HY4-T2"]["tokens"]["per_pass"] == 825452 and runs["HY4-T2"]["tokens"]["total"] == 49527117
    assert runs["HY4-C"]["tokens"]["per_pass"] == 674753 and runs["HY4-C"]["tokens"]["total"] == 37111438
    assert runs["Q38U-T2"]["tokens"]["per_pass"] == 1226202 and runs["Q38U-T2"]["tokens"]["total"] == 62536302
    assert runs["INK-T2"]["tokens"]["per_pass"] == 1556141 and runs["INK-T2"]["tokens"]["total"] == 76250894
    assert runs["INK-T2-S1"]["tokens"]["per_pass"] == 1366799 and runs["INK-T2-S1"]["tokens"]["total"] == 69706753
    assert runs["INK-T2-STOCK"]["tokens"]["per_pass"] == 1316285 and runs["INK-T2-STOCK"]["tokens"]["total"] == 69763101
    assert runs["INK-UP8K"]["tokens"]["per_pass"] == 1609012 and runs["INK-UP8K"]["tokens"]["total"] == 78841575


EXPECTED_PATH = os.path.join(REPO, "tests", "data", "v5_board_expected.json")
with open(EXPECTED_PATH) as _f:
    EXPECTED = json.load(_f)["runs"]


def _committed_runs():
    if not hasattr(_committed_runs, "cache"):
        _committed_runs.cache = {r["id"]: r for r in v5_board.build()["runs"]}
    return _committed_runs.cache


def _expected_entry(r: dict) -> dict:
    t = r["tokens"]
    return {"passed": r["passed"], "weights_id": r["weights_id"],
            "tokens": [t["prompt"], t["completion"], t["missing"]]}


def test_every_committed_run_has_an_expected_entry():
    """Review U091-6: a new board row (the first four-Spark readings) is one reviewed entry in
    tests/data/v5_board_expected.json, not hand edits to parallel literals here; this names what is
    missing or stale (python3 tests/test_v5_board.py --print-expected prints the candidates)."""
    runs = _committed_runs()
    missing, stale = sorted(set(runs) - set(EXPECTED)), sorted(set(EXPECTED) - set(runs))
    assert not missing and not stale, f"add to {EXPECTED_PATH}: {missing}; remove: {stale}"


@pytest.mark.parametrize("run_id", list(EXPECTED))
def test_committed_run_numbers(run_id):
    """Each run's scored count, weights entry and token usage (prompt, completion, units
    without usage), exact: one row fails on its own, with a readable diff."""
    runs = _committed_runs()
    assert run_id in runs, f"{run_id} is in {EXPECTED_PATH} but not on the board"
    assert _expected_entry(runs[run_id]) == EXPECTED[run_id]


def test_two_quantizations_of_one_model_are_two_rows(tmp_path):
    """A higher-bpw build of Model M gets its own board row; it never replaces,
    merges with or hides the 2.9 bpw row, even when it scores lower."""
    bd = board(tmp_path)
    d = str(tmp_path)
    weights = {**WEIGHTS, "m-35": wentry("Model M", "EXL3 3.5 bpw · v1 · stock", bpw=3.5,
                                         revision="b" * 40, hosts="3× DGX Spark")}
    bd["runs"].append({"id": "M35", "model": "Model M", "weights_id": "m-35", "config": "bare",
                       "files": [write(d, "m35.json", results([row("1_a_py", True), row("1_a_go", True),
                                                               row("2_b", False)]))]})
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=weights)
    assert sorted((r["model"], r["weights_id"], r["id"]) for r in b["best"]) == [
        ("Model M", "m-29", "M-strong"), ("Model M", "m-35", "M35"),
        ("Model N", "n-4", "N"), ("Ref Model", "ref", "REF")]
    assert b["best"][0]["id"] == "M-strong" and b["best"][-1]["id"] == "REF"
    text = v5_board.render_board(b)
    assert "| 1 | **Model M** | EXL3 2.9 bpw · v1 · stock · [org/Model-M@aaaaaaaa](https://huggingface.co/org/Model-M/tree/" in text
    assert " | **Model M** | EXL3 3.5 bpw · v1 · stock · [org/Model-M@bbbbbbbb]" in text
    weights_md = v5_board.render_weights(b)
    assert "**Model M · EXL3 3.5 bpw · v1 · stock** (`m-35`)" in weights_md
    assert "| Board runs | M35 |" in weights_md and "| Board runs | M-weak, M-strong |" in weights_md


def test_a_seed_replicate_is_listed_but_never_ranked(tmp_path):
    """A seed repeat of a run (DS-Ts1, INK-T2-S1, 2026-11-24) names it with replicate_of: it is scored
    and listed with every run, and never chosen as the best row even when it scores higher, so the
    board never ranks the better of two draws of one setup."""
    bd = board(tmp_path)
    d = str(tmp_path)
    bd["runs"].append({"id": "M-weak-s1", "model": "Model M", "weights_id": "m-29", "config": "seed 1",
                       "replicate_of": "M-weak",
                       "files": [write(d, "mw1.json", results([row("1_a_py", True), row("1_a_go", True),
                                                               row("2_b", True)]))]})
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    runs = {r["id"]: r for r in b["runs"]}
    assert runs["M-weak-s1"]["passed"] == 3 and runs["M-weak-s1"]["replicate_of"] == "M-weak"
    assert {r["model"]: r["id"] for r in b["best"]}["Model M"] == "M-strong"   # not the 3/3 replicate
    assert "seed replicate of M-weak: never the ranked row" in v5_board.render_runs(b)
    # the replicate must name another run of the same model and weights, and an original
    for bad, why in (("nope", "is not another board run"), ("N", "needs the same model and weights"),
                     ("M-weak-s1", "is not another board run")):
        bd["runs"][-1]["replicate_of"] = bad
        assert any(why in p for p in v5_board.weights_problems(bd, WEIGHTS)), bad
    bd["runs"].append({**bd["runs"][-1], "id": "M-weak-s2", "replicate_of": "M-weak-s1"})
    bd["runs"][-2]["replicate_of"] = "M-weak"
    assert any("itself a replicate" in p for p in v5_board.weights_problems(bd, WEIGHTS))


def test_voided_rows_give_way_to_their_rerun(tmp_path):
    """Rows the harness host invalidated (voided.json) are dropped before the merge: the rerun's row stands
    whether the voided row was a pass or a fail, a voided unit with no rerun is lost, and nothing else is
    ever re-rolled."""
    d = str(tmp_path)
    main = write(d, "main.json", results([row("1_a_py", True), row("1_a_go", False), row("2_b", False)]))
    rerun = write(d, "rerun.json", results([row("1_a_py", False), row("1_a_go", True), row("2_b", True)],
                                           ts="2026-11-16T12:00:00"))
    paths = [os.path.join(d, main), os.path.join(d, rerun)]
    void = [{"file": main, "units": ["1_a_py", "1_a_go"], "reason": "the host slept"}]
    _, rows = v5_board.merge_runs(paths, [], void)
    assert not rows["1_a_py"]["passed"] and rows["1_a_go"]["passed"]   # both directions
    assert not rows["2_b"]["passed"]                                   # not voided: never re-rolled
    _, rows = v5_board.merge_runs(paths, [], [])
    assert rows["1_a_py"]["passed"] and not rows["1_a_go"]["passed"]
    _, rows = v5_board.merge_runs(paths[:1], [], void)
    assert "1_a_py" not in rows                                        # no rerun: lost, not a verdict
    bd = {"runs": [{"id": "M", "files": [main, rerun]}]}
    assert v5_board.voided_problems(bd, void, base_dir=d) == []
    for bad, why in (([{"file": "x.json", "units": ["2_b"], "reason": "r"}], "a file of no board run"),
                     ([{"file": main, "units": ["2_b"], "reason": " "}], "needs units and a reason"),
                     ([{"file": main, "units": ["9_z"], "reason": "r"}], "no such row"),
                     ([{"file": rerun, "units": ["2_b"], "reason": "r"}], "no later file of M reran it")):
        assert any(why in p for p in v5_board.voided_problems(bd, bad, base_dir=d)), bad


def test_a_budget_reading_is_listed_but_never_ranked(tmp_path):
    """A run of another run's setup with a larger per-unit budget (the _w8 and _x2 arms, 2026-12-08)
    names it with budget_of: it is scored and listed, and never chosen as the best row even when it
    scores higher, so the board ranks every model at one budget."""
    bd = board(tmp_path)
    d = str(tmp_path)
    bd["runs"].append({"id": "M-weak-x2", "model": "Model M", "weights_id": "m-29", "config": "twice the budget",
                       "budget_of": "M-weak",
                       "files": [write(d, "mwx2.json", results([row("1_a_py", True), row("1_a_go", True),
                                                                row("2_b", True)]))]})
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    runs = {r["id"]: r for r in b["runs"]}
    assert runs["M-weak-x2"]["passed"] == 3 and runs["M-weak-x2"]["budget_of"] == "M-weak"
    assert {r["model"]: r["id"] for r in b["best"]}["Model M"] == "M-strong"   # not the 3/3 budget reading
    assert "larger-budget reading of M-weak: never the ranked row" in v5_board.render_runs(b)
    for bad, why in (("nope", "is not another board run"), ("N", "needs the same model and weights"),
                     ("M-weak-x2", "is not another board run")):
        bd["runs"][-1]["budget_of"] = bad
        assert any(why in p for p in v5_board.weights_problems(bd, WEIGHTS)), bad
    bd["runs"][-1]["budget_of"] = "M-weak"
    bd["runs"].append({**bd["runs"][-1], "id": "M-weak-x4", "budget_of": "M-weak-x2"})
    assert any("itself a replicate or a budget reading" in p for p in v5_board.weights_problems(bd, WEIGHTS))
    bd["runs"][-1] = {**bd["runs"][-1], "budget_of": "M-weak", "replicate_of": "M-weak"}
    assert any("not both" in p for p in v5_board.weights_problems(bd, WEIGHTS))


def test_a_model_specific_setting_is_a_one_model_reading_never_ranked(tmp_path):
    """Max's rule, 2026-12-18: the board ranks only settings that work on every model served. A row tagged
    model_specific is scored and listed, never the ranked row even when it scores higher, printed beside its
    model's ranked row as a one-model reading, left out of the highest-reading table, never a shipped default."""
    bd = board(tmp_path)
    d = str(tmp_path)
    why = "the forced-act turn sends thinking off, which one served engine ignores"
    bd["runs"].append({"id": "N-fa", "model": "Model N", "weights_id": "n-4", "config": "forced act",
                       "model_specific": why,
                       "files": [write(d, "nfa.json", results([row("1_a_py", True), row("1_a_go", True),
                                                               row("2_b", True)], ts="2026-11-18T10:00:00"))]})
    # its seed repeat: a replicate, so never the row printed beside the ranked one
    bd["runs"].append({**bd["runs"][-1], "id": "N-fa-s1", "replicate_of": "N-fa"})
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    runs = {r["id"]: r for r in b["runs"]}
    assert runs["N-fa"]["passed"] == 3 and runs["N-fa"]["model_specific"] == why
    assert [r["id"] for r in b["best"]] == ["M-strong", "N", "REF"]              # N-fa (3/3) does not rank
    assert b["one_model"] == {"N": "N-fa"}
    # the highest-reading table skips it (N's highest reading is N itself, not the 3/3 one-model row)
    assert {h["ranked"]: h["highest"] for h in b["highest"]} == {"M-strong": "M-strong", "N": "N"}
    md = v5_board.render_board(b)
    lines = [ln for ln in md.splitlines() if ln.startswith("| ")]
    assert len({ln.count("|") for ln in lines}) == 1                            # one column count
    i = next(k for k, ln in enumerate(lines) if ln.startswith("| 2 | 1 | **Model N**"))
    assert lines[i + 1].startswith("| — | — | *Model N* (one-model reading) |") and "*3/3*" in lines[i + 1]
    assert f"model-specific setting ({why}): a one-model reading, never the ranked row" in lines[i + 1]
    assert "| ref |" in lines[i + 2]                                             # numbering not consumed
    assert v5_board.ONE_MODEL_NOTE in md and "one-model reading" in v5_board.render_runs(b)
    assert "left out of this table" in v5_board.render_highest(b)
    # no tagged row: no row beside, no note
    plain = v5_board.build(board(tmp_path), base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    assert plain["one_model"] == {} and v5_board.ONE_MODEL_NOTE not in v5_board.render_board(plain)
    # never a shipped default
    bd["defaults"] = [{"platform": "rig", "label": "1x GPU", "run": "N-fa", "agent_profile": "x",
                       "since": "2026-12-18", "decision": "docs/RESULTS.md#1"}]
    assert any("model-specific setting; never a shipped default" in p for p in v5_board.defaults_problems(bd))
    bd.pop("defaults")
    # the tag is one non-empty line, and never on a reference ledger
    for bad in ("", " ", "two\nlines", 1):
        bd["runs"][-2]["model_specific"] = bad
        assert any("model_specific must be one non-empty line" in p for p in v5_board.model_specific_problems(bd)), bad
    bd["runs"][-2]["model_specific"] = why
    bd["runs"][3]["model_specific"] = why                                       # REF
    assert any("reference ledger is never tagged" in p for p in v5_board.model_specific_problems(bd))
    try:
        v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    except ValueError:
        pass
    else:
        raise AssertionError("build accepted a tagged reference ledger")
    # --add carries the tag, and re-adding keeps it
    b2 = {"runs": []}
    v5_board.add_run(b2, "X", "Model N", "fa", [os.path.join(d, "nfa.json")], board_dir=d, weights_id="n-4",
                     model_specific=why)
    v5_board.add_run(b2, "X", "Model N", "fa, repaired", [os.path.join(d, "nfa.json")], board_dir=d, weights_id="n-4")
    assert b2["runs"][0]["model_specific"] == why


def test_a_foreign_harness_row_is_listed_but_never_ranked(tmp_path):
    """A run driven by an outside harness (evals/xharness, 2026-12-19) carries foreign_harness and a results header
    marked harness.never_ranked: scored and listed, never the ranked row even when it scores higher, not in the
    highest-reading table, never beside the ranked row, never a shipped default; build() refuses a marked file on an
    untagged run, a tagged run on an unmarked file, and a tag combined with another kind of listed row."""
    bd = board(tmp_path)
    d = str(tmp_path)
    why = "mini-swe-agent 2.4.6, tool mode"
    xh_header = {"harness": {"external": "mini-swe-agent", "reference_row": True, "never_ranked": True}}
    xh_tasks = [row("1_a_py", True), row("1_a_go", True), row("2_b", True)]
    bd["runs"].append({"id": "N-xh", "model": "Model N", "weights_id": "n-4", "config": "outside harness",
                       "foreign_harness": why,
                       "files": [write(d, "nxh.json", {**results(xh_tasks, ts="2026-11-18T10:00:00"), **xh_header})]})
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    runs = {r["id"]: r for r in b["runs"]}
    assert runs["N-xh"]["passed"] == 3 and runs["N-xh"]["foreign_harness"] == why
    assert [r["id"] for r in b["best"]] == ["M-strong", "N", "REF"]              # N-xh (3/3) does not rank
    assert {h["ranked"]: h["highest"] for h in b["highest"]} == {"M-strong": "M-strong", "N": "N"}
    assert b["one_model"] == {}
    assert f"foreign harness ({why}): a reference reading under another scaffold, listed, never ranked" in v5_board.render_runs(b)
    assert "N-xh" not in v5_board.render_board(b)
    # a marked file on an untagged run, and a tag on an unmarked file, are refused
    bd["runs"][-1].pop("foreign_harness")
    with pytest.raises(ValueError, match="tag the run foreign_harness"):
        v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    bd["runs"][-1]["foreign_harness"] = why
    bd["runs"][-1]["files"] = [write(d, "nplain.json", results(xh_tasks, ts="2026-11-18T10:00:00"))]
    with pytest.raises(ValueError, match="not a foreign-harness row"):
        v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    bd["runs"][-1]["files"] = ["nxh.json"]
    # one non-empty line, and its own kind
    for bad in ("", " ", "two\nlines", 1):
        bd["runs"][-1]["foreign_harness"] = bad
        assert any("foreign_harness must be one non-empty line" in p for p in v5_board.foreign_harness_problems(bd)), bad
    bd["runs"][-1]["foreign_harness"] = why
    for k, v in (("budget_of", "N"), ("replicate_of", "N"), ("model_specific", "x"), ("reference", True)):
        bad = {**bd, "runs": bd["runs"][:-1] + [{**bd["runs"][-1], k: v}]}
        assert any("never also " + k in p for p in v5_board.foreign_harness_problems(bad)), k
    assert v5_board.foreign_harness_problems(bd) == []
    # never a shipped default
    bd["defaults"] = [{"platform": "rig", "label": "1x GPU", "run": "N-xh", "agent_profile": "x",
                       "since": "2026-12-19", "decision": "docs/RESULTS.md#1"}]
    assert any("foreign harness; never a shipped default" in p for p in v5_board.defaults_problems(bd))
    # --add carries the tag, and re-adding keeps it
    b2 = {"runs": []}
    v5_board.add_run(b2, "X", "Model N", "xh", [os.path.join(d, "nxh.json")], board_dir=d, weights_id="n-4",
                     foreign_harness=why)
    v5_board.add_run(b2, "X", "Model N", "xh, again", [os.path.join(d, "nxh.json")], board_dir=d, weights_id="n-4")
    assert b2["runs"][0]["foreign_harness"] == why


def test_an_unsealed_foreign_harness_file_is_never_listed_and_gaps_warn(tmp_path):
    """drive.py --no-seal (tests only) marks its file "unsealed": build() refuses it (review U052-6). A header with
    no grader era, or a Landlock seal without signal scoping, is listed with a warning (U036-6, C02-12)."""
    bd = board(tmp_path)
    d = str(tmp_path)
    tasks = [row("1_a_py", True), row("1_a_go", True), row("2_b", True)]
    hx = {"external": "omp", "reference_row": True, "never_ranked": True}
    bd["runs"].append({"id": "N-xh", "model": "Model N", "weights_id": "n-4", "config": "outside harness",
                       "foreign_harness": "omp 19.8.14",
                       "files": [write(d, "nxh.json", {**results(tasks, ts="2026-11-18T10:00:00"),
                                                       "harness": dict(hx)})]})
    v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    assert [w for w in v5_board.foreign_harness_warnings(bd, d) if "no harness.era" in w] != []
    write(d, "nxh.json", {**results(tasks, ts="2026-11-18T10:00:00"),
                          "harness": {**hx, "era": "f6f53e9a3829b1fd", "seal_signals_scoped": True}})
    assert v5_board.foreign_harness_warnings(bd, d) == []
    write(d, "nxh.json", {**results(tasks, ts="2026-11-18T10:00:00"),
                          "harness": {**hx, "era": "f6f53e9a3829b1fd", "seal_signals_scoped": False}})
    assert any("below ABI 6" in w for w in v5_board.foreign_harness_warnings(bd, d))
    write(d, "nxh.json", {**results(tasks, ts="2026-11-18T10:00:00"), "unsealed": True,
                          "harness": {**hx, "era": "f6f53e9a3829b1fd"}})
    with pytest.raises(ValueError, match="unsealed foreign-harness row is never listed"):
        v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)


def test_committed_board_portability_rule():
    """The committed board under the rule of 2026-12-18: the forced-act rows of the Qwen4 Mix-33G weights are tagged,
    its ranked row is Q4-T2-H11 (the shipped default, 78.0, #6 since the LANG fix of 2026-12-21; before it
    Q4-T2-J4-AL-H11, the planning lines, read 78.7 and ranked #8) with Q4-T2-J4-FA-H11 (80.2) beside it;
    Q4-T2-J4-NOTH-H11 (thinking off for the whole run, 61.7) and Q4-T2-J4-COMBO-H11 (the wave-2 bundle with the
    forced-act turn, 70.6) are tagged too and are not the one beside; DS-T2-FA-H11 (the same switch) is
    tagged too (Max, 2026-12-18), so DeepSeek-V4.1-Flash-1017's printed row is DS-T2, #3 since 2026-12-27 by the
    mean of DS-T2 and its rerun (92.3), in tier 1 under the shipped default DS1214D-T2-H11-CACHE-V141."""
    b = v5_board.build()
    tagged = sorted(r["id"] for r in b["runs"] if r.get("model_specific"))
    assert tagged == ["DS-T2-FA-H11", "Q4-T2-J4-COMBO-H11", "Q4-T2-J4-FA-H11", "Q4-T2-J4-FA-H11-S1", "Q4-T2-J4-NOTH-H11"]
    assert b["one_model"] == {"DS-T2": "DS-T2-FA-H11", "Q4-T2-H11": "Q4-T2-J4-FA-H11"}
    assert not any(r.get("model_specific") for r in b["best"])
    assert not any(b2["highest"] in tagged for b2 in b["highest"])
    md = v5_board.render_board(b)
    assert "| — | — | *Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF)* (one-model reading) |" in md
    ranked = [ln for ln in md.splitlines() if ln.startswith("| 6 | 2 | **Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF)**")]
    assert len(ranked) == 1 and "| 54/71[22] | 78.0 |" in ranked[0] and "**76.1** [⑤]" in ranked[0]
    # DeepSeek-V4.1-Flash-1017: DS-T2 ranks (mean of 2 since 2026-12-27), DS-T2-FA-H11 right after it with no rank;
    # the shipped default DS1214D-T2-H11-CACHE-V141 is #1 by the tie rule inside tier 1, the stock 1214 #2
    lines = md.splitlines()
    i = next(k for k, ln in enumerate(lines) if ln.startswith("| 3 | 1 | **DeepSeek-V4.1-Flash-1017"))
    assert "| **92.3** (mean of 2) | **63.5/71** (mean of 2) | 65/71 | 94.9 |" in lines[i]
    assert lines[i + 1].startswith("| — | — | *DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)* (one-model reading) |")
    assert lines[i - 1].startswith("| 2 | 1 | **DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw)**")
    assert lines[i - 2].startswith("| 1 | 1 | **DeepSeek-V4.1-Flash-1214-DERISKED")
    assert "the 2× DGX Spark default since 2026-12-20" in lines[i - 2]
    dd, d2 = b["best"][0], b["best"][2]
    assert (dd["id"], d2["id"]) == ("DS1214D-T2-H11-CACHE-V141", "DS-T2")
    assert d2["rank_score"] > dd["rank_score"] and dd["tier"] == d2["tier"] == 1 and dd["default_tie"]   # the tie rule


def test_weights_are_validated(tmp_path):
    bd = board(tmp_path)
    d = str(tmp_path)
    bd["runs"][0].pop("weights_id")
    bd["runs"][2]["weights_id"] = "m-29"          # Model N on Model M's weights
    bad = {**WEIGHTS, "x": wentry("Model M", "EXL3 2.9 bpw · v1 · stock"),  # duplicate label
           "y": wentry("Model Y", "y", revision="04c13f12")}                 # short revision
    probs = v5_board.weights_problems(bd, bad)
    assert any("run M-weak: no weights_id" in p for p in probs)
    assert any("run N: weights m-29 belong to 'Model M'" in p for p in probs)
    assert any("two variants need two labels" in p for p in probs)
    assert any("weights y: a hub entry needs" in p for p in probs)
    try:
        v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=bad)
    except ValueError as e:
        assert "weights.json" in str(e)
    else:
        raise AssertionError("build accepted a run without weights")


def test_display_name_is_a_label_only(tmp_path):
    """weights.json "display" (2026-12-15, Max: name the exact variant and bpw): the tables print it in
    place of the model key, while grouping, the best row and the checks still key on model + weights."""
    bd = board(tmp_path)
    d = str(tmp_path)
    w = {**WEIGHTS, "m-29": {**WEIGHTS["m-29"], "display": "Model M-1017 (v1, 2.9 bpw)"}}
    assert not v5_board.weights_problems(bd, w)
    plain = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=w)
    assert [(r["id"], r["model"]) for r in b["best"]] == [(r["id"], r["model"]) for r in plain["best"]]
    shown = {r["id"]: r["display"] for r in b["runs"]}
    assert all(shown[r["id"]] == "Model M-1017 (v1, 2.9 bpw)" for r in b["runs"] if r["weights_id"] == "m-29")
    assert all(shown[r["id"]] == r["model"] for r in b["runs"] if r["weights_id"] != "m-29")
    for render in (v5_board.render_board, v5_board.render_runs, v5_board.render_tokens, v5_board.render_weights):
        md = render(b)
        assert "Model M-1017 (v1, 2.9 bpw)" in md and "| Model M |" not in md and "**Model M**" not in md
    dup = {**w, "n-4": {**w["n-4"], "display": "Model M-1017 (v1, 2.9 bpw)"}}
    assert any("already names another model" in p for p in v5_board.weights_problems(bd, dup))
    assert any("display must be a non-empty name" in p for p in v5_board.weights_problems(
        bd, {**WEIGHTS, "m-29": {**WEIGHTS["m-29"], "display": " "}}))


def test_a_locally_built_file_is_pinned_by_sha256_with_its_source(tmp_path):
    """A pack converted on our own host (INK-T2's Basalt pack, 2026-11-24) is on no Hub repo: it is
    a file-sha256 entry with repo null, and must name what it was built from."""
    bd = board(tmp_path)
    d = str(tmp_path)
    sha = "d" * 64
    local = {**wentry("Model N", "pack · local · stock"), "repo": None, "revision": None,
             "revision_kind": "file-sha256", "file": "n.pack", "file_sha256": sha, "file_bytes": 4096}
    probs = v5_board.weights_problems(bd, {**WEIGHTS, "n-local": local})
    assert any("n-local: a locally built file (repo null) needs derived_from" in p for p in probs)
    local["derived_from"] = {"repo": "org/Model-N-src", "revision": "c" * 40, "relation": "converted here"}
    assert not v5_board.weights_problems(bd, {**WEIGHTS, "n-local": local})
    bd["runs"][2]["weights_id"] = "n-local"
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights={**WEIGHTS, "n-local": local})
    assert v5_board.hub_url(local) is None
    assert "pack · local · stock · [local file sha256 dddddddd](docs/RESULTS.md#weights-used)" in v5_board.render_board(b)
    md = v5_board.render_weights(b)
    assert f"local file `n.pack` (sha256 `{sha}`; built here, not on the Hub" in md
    assert "[`org/Model-N-src` @ `" + "c" * 40 + "`]" in md and "`None`" not in md


def test_a_named_file_needs_its_sha256_and_its_size(tmp_path):
    """Every weights entry that names a file pins it by sha256 and byte size (the Unsloth stock
    UD-Q5_K_XL entry had lost its file_bytes, 2026-12-25); the committed registry passes."""
    bd = board(tmp_path)
    base = {**wentry("Model N", "gguf · file"), "file": "n.gguf", "file_sha256": "e" * 64, "file_bytes": 123}
    assert not v5_board.weights_problems(bd, {**WEIGHTS, "n-file": base})
    for change in ({"file_bytes": None}, {"file_bytes": 0}, {"file_bytes": "123"}, {"file_bytes": True},
                   {"file_sha256": "e" * 40}):
        probs = v5_board.weights_problems(bd, {**WEIGHTS, "n-file": {**base, **change}})
        assert any("n-file: a named file needs file_sha256 (64 hex) and file_bytes" in p for p in probs), change
    gone = {k: v for k, v in base.items() if k != "file_bytes"}
    assert any("n-file: a named file needs" in p for p in v5_board.weights_problems(bd, {**WEIGHTS, "n-file": gone}))
    real = v5_board.load_weights()
    named = {k: w for k, w in real.items() if "file" in w}
    assert named and all(isinstance(w.get("file_bytes"), int) and w["file_bytes"] > 0 for w in named.values())


def test_shipped_defaults_are_validated_and_rendered(tmp_path):
    """board.json "defaults" (2026-11-24): the platform's shipped row, separate from the rank. It must
    name a real, ranked-kind run (no reference, no seed replicate), once per platform, dates in order."""
    bd = board(tmp_path)
    d = str(tmp_path)
    bd["runs"].append({"id": "M-weak-s1", "model": "Model M", "weights_id": "m-29", "config": "seed 1",
                       "replicate_of": "M-weak", "files": bd["runs"][0]["files"]})
    good = {"platform": "rig", "label": "1x GPU", "run": "M-weak", "agent_profile": "x-best", "since": "2026-11-24",
            "decision": "docs/RESULTS.md#1", "previous": [{"run": "N", "agent_profile": "y-best", "from": "2026-11-01",
                                                      "until": "2026-11-24", "role": "fallback"}]}
    bd["defaults"] = [good]
    assert v5_board.defaults_problems(bd) == []
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    md = v5_board.render_defaults(b)
    assert "| 1x GPU | **Model M** |" in md and "`M-weak`" in md and "`AGENT_PROFILE=x-best`" in md
    assert "2026-11-01 to 2026-11-24, now the fallback" in md and "[record](docs/RESULTS.md#1)" in md
    lines = [ln for ln in md.splitlines() if ln.startswith("| ")]
    assert len({ln.count("|") for ln in lines}) == 1 and "Efficiency, tok/s: median (IQR)" in lines[0]
    assert "the median over the solved questions" in md
    # the default is the rank's business only by coincidence: a weaker row may be the default
    assert {r["model"]: r["id"] for r in b["best"]}["Model M"] == "M-strong"
    for change, why in (({"run": "nope"}, "is not a board run"), ({"run": "M-weak-s1"}, "is a seed replicate"),
                        ({"since": "24 Nov"}, "is not YYYY-MM-DD"), ({"agent_profile": ""}, "missing agent_profile"),
                        ({"decision": "docs/NOPE.md#x"}, "does not name a file of the repository"),
                        ({"previous": [{k: v for k, v in good["previous"][0].items() if k != "agent_profile"}]},
                         "previous[0]: missing agent_profile"),
                        ({"previous": [{**good["previous"][0], "until": "2026-11-30"}]}, "dates out of order"),
                        ({"previous": [{**good["previous"][0], "run": "M-weak"}]}, "is the current one")):
        bd["defaults"] = [{**good, **change}]
        assert any(why in p for p in v5_board.defaults_problems(bd)), change
    bd["defaults"] = [good, good]
    assert any("two defaults for one platform" in p for p in v5_board.defaults_problems(bd))
    try:
        v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    except ValueError:
        pass
    else:
        raise AssertionError("build accepted two defaults for one platform")


def test_committed_defaults():
    """The RTX 5090 ships Qwen4-35B-A3B abliterated Mix-33G on llama.cpp since 2026-12-14 (Max, DECISIONS-2026-12-14; row
    Q4-T2-H11, AGENT_PROFILE=qwen4-best). Before it: the SC117 Inkling pack (2026-11-25 to 2026-12-14, row INK-T2-SC117-H11),
    now the rollback and speed profile; INK-T2-STOCK (2026-11-24), the rollback before it; Q38U-T2 the fallback. The pair
    ships DS1214D-T2-H11-CACHE-V141 since 2026-12-20, with DS-T2 the rollback."""
    bd = v5_board.load_board()
    assert v5_board.defaults_problems(bd) == []
    d = {x["platform"]: x for x in bd["defaults"]}
    assert (d["rtx5090"]["run"], d["rtx5090"]["since"], d["rtx5090"]["agent_profile"]) == ("Q4-T2-H11", "2026-12-14", "qwen4-best")
    assert d["rtx5090"]["decision"] == "docs/reports/DECISIONS-2026-12-14.md#1-qwen4-mix-33g-on-llamacpp-is-the-rtx-5090-default"
    assert os.path.exists(os.path.join(REPO, "docs", "reports", "DECISIONS-2026-12-14.md"))
    assert [(p["run"], p["agent_profile"], p["role"], p["from"], p["until"]) for p in d["rtx5090"]["previous"]] == [
        ("INK-T2-SC117-H11", "inkling-best", "rollback", "2026-11-25", "2026-12-14"),
        ("INK-T2-STOCK", "inkling-best", "rollback", "2026-11-24", "2026-11-25"),
        ("Q38U-T2", "qwen38-best", "fallback", "2026-11-23", "2026-11-24")]
    # the rollback command is written where the operator will read it, and the rig switch is recorded with
    # its date and the live peak (2026-12-14: the row's sampled 29,560 MiB missed the load spike)
    assert "scripts/engine.sh use basalt --profile inkling2-mini-sc117" in d["rtx5090"]["previous"][0]["note"]
    assert "applied on the reference rig 2026-12-14 21:10 PST" in d["rtx5090"]["note"] and "pending" not in d["rtx5090"]["note"]
    assert "29,616 MiB" in d["rtx5090"]["note"]
    # the default's row is the Mix-33G file the shipped serve script loads
    w = v5_board.load_weights()[next(r for r in bd["runs"] if r["id"] == "Q4-T2-H11")["weights_id"]]
    serve = open(os.path.join(REPO, "scripts", "serve-qwen4-35b-a3b-abl-mix33g.sh")).read()
    assert f'"$WEIGHTS_DIR/{w["file"]}"' in serve and f"  -c {w['context']} \\\n" in serve
    # The pair ships DeepSeek-V4.1-Flash-1214-DERISKED since 2026-12-20 (Max, DECISIONS-2026-12-20), on its ranked row;
    # DS-T2 (DeepSeek-V4.1-Flash-1017, 2026-11-19 to 2026-12-20) is the rollback. The note names the served recipe's
    # (v1.6.1) v5 reading, DS1214D-T2-H11-CACHE-V161 (2026-12-24), keeps the v1.5.2 reading, and says the ranked
    # reading is the v1.4.1 run.
    sp = d["spark-pair"]
    assert (sp["run"], sp["since"], sp["agent_profile"]) == ("DS1214D-T2-H11-CACHE-V141", "2026-12-20", "deepseek-best")
    assert os.path.exists(os.path.join(REPO, sp["decision"].split("#")[0]))
    assert [(p["run"], p["agent_profile"], p["role"], p["from"], p["until"]) for p in sp["previous"]] == [
        ("DS-T2", "deepseek-best", "rollback", "2026-11-19", "2026-12-20")]
    # Since 2026-12-24 it serves on v1.6.1, whose reading is DS1214D-T2-H11-CACHE-V161; the v1.5.2 reading stays named.
    assert "v1.6.1 since 2026-12-24 (v1.5.2 from 2026-12-20), whose v5 reading (2026-12-24) is DS1214D-T2-H11-CACHE-V161" in sp["note"]
    assert "on v1.5.2 it read DS1214D-T2-H11-CACHE-V152" in sp["note"] and "no v5 reading" not in sp["note"]
    assert "the ranked reading is the v1.4.1 run" in sp["note"]


def test_a_tie_goes_to_the_shipped_default():
    """Max, 2026-12-20: between two models' ranked rows at the same SCORE and passes, the shipped default is listed
    first; it never lifts a default above a higher SCORE or more passes."""
    def run(rid, model, score, passed):
        return {"id": rid, "model": model, "weights_id": model, "score": score, "passed": passed,
                "date": "2026-12-01", "reference": False}
    a, z = run("A", "Model A", 90.0, 60), run("Z", "Model Z", 90.0, 60)
    assert [r["id"] for r in v5_board.best_per_model([a, z])] == ["A", "Z"]                      # model key
    assert [r["id"] for r in v5_board.best_per_model([a, z], [{"run": "Z"}])] == ["Z", "A"]       # the default
    hi = run("A", "Model A", 90.1, 60)
    assert [r["id"] for r in v5_board.best_per_model([hi, z], [{"run": "Z"}])] == ["A", "Z"]     # SCORE first
    more = run("A", "Model A", 90.0, 61)
    assert [r["id"] for r in v5_board.best_per_model([more, z], [{"run": "Z"}])] == ["A", "Z"]   # then passes
    # never a model's ranked row: a default that is not the model's best stays out of the ranking
    z2 = run("Z2", "Model Z", 89.0, 59)
    assert [r["id"] for r in v5_board.best_per_model([a, z, z2], [{"run": "Z2"}])] == ["A", "Z"]


def test_docs_are_current():
    """The CI drift gate: HANDBOOK.md and docs/RESULTS.md carry the generated blocks."""
    p = subprocess.run([sys.executable, os.path.join(REPO, "evals", "v5_board.py"), "--check"],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr


# --- context overflow is a model loss (Max's rule, 2026-11-25) ----------------------------

BASALT = ("engine reported request exceeds the context window: prompt (250000 tokens) + "
          "max tokens (16384) exceeds the context (262144)")


def _overflow_board(tmp_path):
    d = str(tmp_path)
    main = write(d, "main.json", results([
        row("1_a_py", True),
        row("1_a_go", False, reason="server_error", api_errors=5, api_errors_tail=5),
        row("2_b", False, reason="server_error", api_errors=3, api_errors_tail=3)]))
    repair = write(d, "repair.json", results([row("1_a_go", True), row("2_b", True)],
                                             ts="2026-11-16T12:00:00"))
    run = {"id": "M", "model": "Model M", "weights_id": "m-29", "config": "c", "files": [main, repair]}
    return d, run, {"runs": [run]}


def test_a_context_overflow_is_a_counted_fail_no_repair_supersedes(tmp_path):
    d, run, _ = _overflow_board(tmp_path)
    # no ledger: both server_error rows are lost, and the repair fills them
    r = v5_board.score_run(run, MANIFEST, base_dir=d, overflow=[])
    assert r["passed"] == 3 and r["overflow"] == {} and r["lost"] == {}
    led = [{"file": "main.json", "unit": "1_a_go", "label": "server_error", "verdict": "overflow",
            "evidence": "Basalt: exceeds the context window"},
           {"file": "main.json", "unit": "2_b", "label": "server_error", "verdict": "not_overflow",
            "evidence": "tool-call parse 500"}]
    r = v5_board.score_run(run, MANIFEST, base_dir=d, overflow=led)
    # 1_a_go ended on overflow: the model's fail, never re-rolled by the repair; 2_b is still repaired
    assert r["passed"] == 2 and r["overflow"] == {"1_a_go": "server_error"} and r["lost"] == {}
    _, rows = v5_board.merge_runs([os.path.join(d, f) for f in run["files"]], led)
    assert rows["1_a_go"]["reason"] == "context_overflow" and not rows["1_a_go"]["passed"]
    assert v5_board.infra_reason(rows["1_a_go"]) is None
    assert "1 unit ended on context overflow: model fail (overflow.json)" in v5_board._status(r)
    # unrepaired: an overflow stays in the denominator as a fail, not "lost"
    r1 = v5_board.score_run({**run, "files": run["files"][:1]}, MANIFEST, base_dir=d, overflow=led)
    assert r1["lost"] == {"2_b": "server_error"} and r1["overflow"] == {"1_a_go": "server_error"}
    # ...and the experiment status no longer counts it as an infrastructure row
    assert "infrastructure rows (1 server_error)" in r1["experiment"][0]


def test_overflow_problems_enforce_the_rule(tmp_path):
    d, _, bd = _overflow_board(tmp_path)
    probs = v5_board.overflow_problems(bd, [], base_dir=d)
    assert len(probs) == 2 and all("no overflow.json verdict" in p for p in probs)
    ok = [{"file": "main.json", "unit": u, "label": "server_error", "verdict": "not_overflow",
           "evidence": "e"} for u in ("1_a_go", "2_b")]
    assert v5_board.overflow_problems(bd, ok, base_dir=d) == []
    bad = ok + [{"file": "main.json", "unit": "1_a_py", "verdict": "maybe", "evidence": ""},
                {"file": "gone.json", "unit": "2_b", "verdict": "not_overflow", "evidence": "e"}]
    probs = v5_board.overflow_problems(bd, bad, base_dir=d)
    assert any("not one of" in p for p in probs) and any("no evidence" in p for p in probs)
    assert any("stale entry" in p for p in probs) and any("gone.json" in p for p in probs)
    # a row whose own text shows an overflow must be reclassified
    write(d, "main.json", results([row("1_a_py", True),
                                   row("1_a_go", False, reason="server_error", api_errors=5,
                                       last_api_error=BASALT),
                                   row("2_b", False, reason="server_error", api_errors=3)]))
    probs = v5_board.overflow_problems(bd, ok, base_dir=d)
    assert len(probs) == 1 and "1_a_go" in probs[0] and "reclassify" in probs[0]
    # diagnostics files are audited too
    os.makedirs(os.path.join(d, "diagnostics"))
    write(os.path.join(d, "diagnostics"), "eval-x.json",
          results([row("2_b", False, reason="server_error", api_errors=1)]))
    assert any("eval-x.json 2_b" in p for p in v5_board.overflow_problems(bd, ok, base_dir=d))


def test_overflow_wording_of_every_engine():
    for text in (BASALT,
                 "the request exceeds the available context size, try increasing it",  # llama.cpp
                 "{'type': 'exceed_context_size_error', 'n_prompt_tokens': 9, 'n_ctx': 8}",
                 "This model's maximum context length is 131072 tokens. However, ...",   # vLLM
                 "rendered prompt has 140,000 tokens; the server's 131,072-token context window",
                 "context overflow (nothing left to compact)"):
        assert v5_board.OVERFLOW_RE.search(text), text
    assert not v5_board.OVERFLOW_RE.search(
        "Error code: 500 - Failed to parse tool call arguments as JSON: parse error")


def test_committed_overflow_ledger_covers_every_server_error_row():
    """Every server_error row of every committed result file has a verdict, and
    every 'overflow' verdict shows on its run as a counted fail."""
    bd, led = v5_board.load_board(), v5_board.load_overflow()
    assert v5_board.overflow_problems(bd, led) == []
    b = v5_board.build()
    shown = {(r["id"], u) for r in b["runs"] for u in r["overflow"]}
    for e in led:
        if e["verdict"] != "overflow":
            continue
        for r in bd["runs"]:
            if e["file"] in r["files"]:
                assert (r["id"], e["unit"]) in shown or e["unit"] not in v5_board.load_manifest()
    # the 2026-11-25 audit: the 16 Qwen3.8 server_error rows were the truncated-call 500, not overflows
    assert sum(e["verdict"] == "not_overflow" and e["label"] == "server_error" for e in led) >= 16


# --- the LANG fix and the confidence tiers (Max, 2026-12-21) ----------------------------------

def _committed_scored():
    bd, man = v5_board.load_board(), v5_board.load_manifest()
    ex, ov = v5_board.load_exclusions(), v5_board.load_overflow()
    return bd, {r["id"]: v5_board.score_rows(r, man, v5_board.BOARD_DIR, ex, ov)[1] for r in bd["runs"]}


def test_score_is_monotonic_in_passes_on_the_committed_board():
    """Since the LANG fix of 2026-12-21, turning any fail of any committed run into a pass never lowers its
    SCORE or its LANG (before it, 108 such flips on the board of 2026-12-14 lowered SCORE: a first, partial
    solve of a multi-language base pulled LANG's average over solved bases down)."""
    from scoring import compute_solve_breadth
    bd, scored = _committed_scored()
    flips = 0
    for r in bd["runs"]:
        if r.get("reference"):
            continue
        rows = scored[r["id"]]
        _s, lang0, cap0 = compute_solve_breadth(rows, lang_multi_only=True)
        for i, t in enumerate(rows):
            if t["passed"]:
                continue
            flipped = rows[:i] + [{**t, "passed": True}] + rows[i + 1:]
            _s, lang1, cap1 = compute_solve_breadth(flipped, lang_multi_only=True)
            assert cap1 >= cap0 and lang1 >= lang0, (r["id"], t["id"], cap0, cap1)
            assert cap1 > cap0, (r["id"], t["id"])   # every pass counts: SOLVE or LANG moves
            flips += 1
    assert flips > 1000


def test_resampled_scores_match_compute_solve_breadth():
    """The tiers' fast path (per-base contributions) is compute_solve_breadth on the drawn bases: the same SCORE
    on the identity draw and on the bootstrap draws (a drawn base's copies renamed so each counts once)."""
    import random
    from scoring import compute_solve_breadth
    _bd, scored = _committed_scored()
    ids = ["DS1214D-T2-H11-CACHE-V141", "Q4-T2-H11", "INK-T2", "Q4ST-T2-H11", "GLM-L0"]
    sub = {k: scored[k] for k in ids}
    board_scores = {r["id"]: r["score"] for r in v5_board.build()["runs"]}
    for k in ids:   # the identity draw: every base once
        assert len(v5_board.base_parts(sub[k])) == 34
        assert compute_solve_breadth(sub[k], lang_multi_only=True)[2] == board_scores[k]
    draws = v5_board.resampled_scores(sub, 25, seed=11)
    bases = sorted(v5_board.base_parts(sub[ids[0]]))
    rng = random.Random(11)
    for n in range(25):
        idx = rng.choices(range(len(bases)), k=len(bases))
        for k in ids:
            by = {}
            for t in sub[k]:
                by.setdefault(t["base_id"], []).append(t)
            rows = [{**t, "base_id": f"{bases[i]}#{j}"} for j, i in enumerate(idx) for t in by[bases[i]]]
            assert abs(compute_solve_breadth(rows, lang_multi_only=True)[2] - draws[k][n]) < 0.006, (k, n)


def _synthetic_scored(n_bases, solved, lang_frac=1.0):
    """34-style synthetic rows: n_bases two-language hard bases; the first `solved` bases pass in both languages
    (or only the first port when lang_frac < 1)."""
    rows = []
    for b in range(n_bases):
        for v, lang in enumerate(("py", "go")):
            ok = b < solved and (v == 0 or lang_frac >= 1)
            rows.append({"id": f"{b}_{lang}", "base_id": f"base-{b:02d}", "variant_count": 2,
                         "difficulty": "hard", "passed": ok})
    return rows


def test_confidence_tiers_on_a_synthetic_board():
    best = [{"id": i, "reference": False} for i in ("A", "B", "C", "D")] + [{"id": "REF", "reference": True}]
    scored = {"A": _synthetic_scored(34, 34), "B": _synthetic_scored(34, 33),
              "C": _synthetic_scored(34, 17), "D": _synthetic_scored(34, 0), "REF": _synthetic_scored(34, 34)}
    # sigma 0: B differs from A on one base, drawn at least once in ~64% of draws (a tie otherwise, counted 1/2):
    # P ~ 0.82, the same tier. C and D are far below their leaders: new tiers. The reference is never tiered.
    t = v5_board.confidence_tiers(best, scored, 0.0, resamples=4000, seed=1)
    assert [(x["run"], x["tier"], x["leader"]) for x in t] == [
        ("A", 1, "A"), ("B", 1, "A"), ("C", 2, "C"), ("D", 3, "D")]
    p_b = t[1]["p_leader"]
    assert 0.78 < p_b < 0.86 and t[0]["p_leader"] is None and t[2]["p_prev"] > 0.999 and t[3]["p_prev"] > 0.999
    # the threshold is strict: P exactly at it keeps the row in the tier (two identical rows: P = 1/2)
    same = {"A": scored["A"], "B": scored["A"]}
    tied = v5_board.confidence_tiers(best[:2], same, 0.0, threshold=0.5, resamples=200, seed=1)
    assert [x["tier"] for x in tied] == [1, 1] and tied[1]["p_leader"] == 0.5
    # just below P, the row starts a new tier
    assert [x["tier"] for x in v5_board.confidence_tiers(best[:2], scored, 0.0, threshold=p_b - 1e-3,
                                                         resamples=4000, seed=1)] == [1, 2]
    # large run noise: nothing separates C from A any more... but D (0 against 50) still does from A
    t = v5_board.confidence_tiers(best, scored, 30.0, resamples=2000, seed=1)
    assert [x["tier"] for x in t] == [1, 1, 1, 2]
    # partial language coverage costs LANG only: C1 solves C's bases in one language of two, so on any draw where
    # C reads f (SOLVE = LANG = f, every base two-language) C1 reads 0.75 f + 0.25 f / 2, 12.5 f below
    lo = v5_board.resampled_scores({"C": scored["C"], "C1": _synthetic_scored(34, 17, 0.5)}, 3, seed=3)
    for c, c1 in zip(lo["C"], lo["C1"]):
        assert c - c1 == pytest.approx(12.5 * c / 100, rel=1e-9)


def test_replicate_sigma():
    runs = [{"id": "a", "score": 80.0, "reference": False}, {"id": "a2", "score": 83.0, "reference": False,
                                                              "replicate_of": "a"},
            {"id": "b", "score": 70.0, "reference": False}, {"id": "b2", "score": 69.0, "reference": False,
                                                             "replicate_of": "b"},
            {"id": "r", "score": 100.0, "reference": True}, {"id": "r2", "score": 90.0, "reference": True,
                                                             "replicate_of": "r"}]
    s = v5_board.replicate_sigma(runs)
    assert s["sigma"] == pytest.approx(((9 + 1) / 2 / 2) ** 0.5) and [p["run"] for p in s["pairs"]] == ["a2", "b2"]
    assert v5_board.replicate_sigma(runs[:1]) == {"sigma": 0.0, "pairs": []}


def test_synthetic_board_rows_carry_a_tier(tmp_path):
    b = v5_board.build(board(tmp_path), base_dir=str(tmp_path), manifest=MANIFEST, weights=WEIGHTS)
    assert [(r["id"], r["tier"]) for r in b["best"]] == [("M-strong", 1), ("N", 1), ("REF", None)]
    assert b["tiers"]["sigma"] == 0.0 and [x["run"] for x in b["tiers"]["rows"]] == ["M-strong", "N"]
    md = v5_board.render_board(b)
    assert "| 1 | 1 | **Model M** |" in md and "| 2 | 1 | **Model N** |" in md and "| ref | — | *Ref Model* (reference) |" in md
    assert "| — | — | Model Q |  |  | not yet run on v5 |" in md and "One tier." in md


COMMITTED_RANKS = [
    # (run, tier, rank_basis, rank_k, rank_score): the board of 2026-12-27, in rank order
    ("DS1214D-T2-H11-CACHE-V141", 1, "seed_avg", 5, 91.5), ("DS1214-T2NN-H11-CACHE-V145", 1, "single", 1, 93.2),
    ("DS-T2", 1, "mean_of_k", 2, 92.3), ("HY4-T2", 2, "single", 1, 83.4), ("GLM-T2-H11", 2, "single", 1, 82.8),
    ("Q4-T2-H11", 2, "seed_avg", 5, 76.1), ("Q4Q5S-T2", 2, "seed_avg", 5, 79.2), ("Q38U-T2", 2, "seed_avg", 5, 78.5),
    ("Q4Q5-T2", 2, "seed_avg", 5, 77.0), ("INK-T2-STOCK-H11", 3, "seed_avg", 5, 72.5), ("Q4Q8-T2", 3, "seed_avg", 5, 71.3),
    ("INK-T2-SC117-H11", 3, "seed_avg", 5, 71.1), ("INK-T2", 3, "seed_avg", 5, 69.8),
    ("Q4ST-T2-H11", 3, "seed_avg", 5, 69.6)]


def test_committed_board_tiers(monkeypatch):
    """The tiers of the committed board, on the rank estimate (Max, 2026-12-27): sigma from its 12 replicate pairs,
    three tiers, the same on another seed; within a tier the shipped default leads its platform's rows (DS1214D
    above DS1214 and DS-T2, Qwen4 above Qwen3.8), and the Spark rows of tier 2 keep their places above Qwen4."""
    import time
    b = v5_board.build()
    t = b["tiers"]
    assert (t["threshold"], t["resamples"], len(t["sigma_pairs"]), round(t["sigma"], 2)) == (0.9, 20000, 12, 2.67)
    got = [(x["run"], x["tier"]) for x in t["rows"]]
    assert got == [(rid, tier) for rid, tier, *_ in COMMITTED_RANKS]
    assert [(r["id"], r["tier"], r["rank_basis"], r["rank_k"], r["rank_score"]) for r in b["best"]
            if not r["reference"]] == COMMITTED_RANKS
    assert [x["k"] for x in t["rows"]] == [k for *_, k, _ in COMMITTED_RANKS]
    assert [x["run"] for x in t["rows"] if x["default_tie"]] == ["DS1214D-T2-H11-CACHE-V141", "Q4-T2-H11"]
    assert {x["run"]: x["leader"] for x in t["rows"]}["DS1214D-T2-H11-CACHE-V141"] == "DS1214-T2NN-H11-CACHE-V145"
    assert all(r["tier"] is None for r in b["runs"] if r["id"] not in dict(got))
    # stable across bootstrap seeds (the boundary nearest the threshold: Qwen4 stays in tier 2 at P ~0.895,
    # Q4Q5-T2 starts tier 3 at ~0.905)
    orig = v5_board.confidence_tiers
    monkeypatch.setattr(v5_board, "confidence_tiers", lambda *a, **k: orig(*a, **{**k, "seed": 7}))
    t0 = time.monotonic()
    other = v5_board.build()
    assert time.monotonic() - t0 < 5.0
    monkeypatch.undo()
    assert [(x["run"], x["tier"]) for x in other["tiers"]["rows"]] == got
    assert all(x["p_prev"] > 0.9 for x in other["tiers"]["rows"] if x["p_prev"] is not None)
    assert all(x["p_leader"] <= 0.9 for x in other["tiers"]["rows"] if x["p_leader"] is not None)
    md = v5_board.render_board(b)
    assert any(ln.startswith("| 6 | 2 | **Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF)**") for ln in md.splitlines())
    # Qwen4 Unsloth Q5 stock's 5-seed average (79.2, 2026-12-28) puts it above Qwen3.8 (78.5); the default
    # (76.1) still leads the platform's tier-2 rows by the tie rule
    assert any(ln.startswith("| 7 | 2 | **Qwen4-35B-A3B (Unsloth UD-Q5_K_XL GGUF, stock)**") for ln in md.splitlines())
    assert any(ln.startswith("| 8 | 2 | **Qwen3.8 27B Uncensored MTP**") for ln in md.splitlines())
    # Qwen4 SC117 Q5's 5-seed average (77.0, 2026-12-28) keeps it 9th and moves it from tier 3 to tier 2
    assert any(ln.startswith("| 9 | 2 | **Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF)**") for ln in md.splitlines())
    assert "| — | — | *Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF)* (one-model reading) |" in md
    assert "tier 2 at HY4-T2 (83.4;" in md and "tier 3 at INK-T2-STOCK-H11 (72.5;" in md and "σ = 2.67 SCORE" in md
    assert "(DS1214D-T2-H11-CACHE-V141, Q4-T2-H11)" in md
    out = subprocess.run([sys.executable, os.path.join(REPO, "evals", "v5_board.py"), "--json"],
                         capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    assert [(r["id"], r["tier"]) for r in j["best"] if not r["reference"]] == got and j["tiers"]["rows"][3]["p_prev"] > 0.9
    assert [r["rank_basis"] for r in j["best"] if not r["reference"]] == [x[2] for x in COMMITTED_RANKS]


def test_committed_mean_of_k_is_the_setup_and_its_draw_repeats():
    """DeepSeek-V4.1-Flash-1017 has no seed average: its estimate is the mean of DS-T2 and its rerun DS-T2-H9R
    (replicate_of, no serving_change), 94.91 and 89.74, 92.3; its other setups' means are lower (DS-T3 91.6, 1 run;
    DS-T2-H11 with its seed repeat, 86.8). Qwen4's serving repeats (UB64, J4, J4-T10, J4-REX, J4-S1) name their
    serving_change and are not Q4-T2-H11's setup; its seed repeat of Q4-T2 is."""
    b = v5_board.build()
    runs = {r["id"]: r for r in b["runs"]}
    ds = next(r for r in b["best"] if r["id"] == "DS-T2")
    assert (ds["rank_runs"], ds["rank_k"], ds["rank_passed"], ds["rank_label"]) == (["DS-T2", "DS-T2-H9R"], 2, 63.5, "mean of 2")
    assert ds["rank_score_exact"] == pytest.approx((runs["DS-T2"]["score"] + runs["DS-T2-H9R"]["score"]) / 2, abs=1e-4)
    assert v5_board.same_setup_runs(b["runs"], "DS-T2-H11") == ["DS-T2-H11", "DS-T2-H11-S1"]
    assert v5_board.same_setup_runs(b["runs"], "Q4-T2-H11") == ["Q4-T2-H11"]
    assert v5_board.same_setup_runs(b["runs"], "Q4-T2") == ["Q4-T2", "Q4-T2-S1"]
    assert v5_board.same_setup_runs(b["runs"], "Q4ST-T2-H11") == ["Q4ST-T2-H11", "Q4ST-T2-S1"]
    assert sorted(r["id"] for r in b["runs"] if r.get("serving_change")) == [
        "Q4-T2-H11-UB64", "Q4-T2-J4-H11", "Q4-T2-J4-H11-S1", "Q4-T2-J4-REX-H11", "Q4-T2-J4-T10-H11"]
    # a model with a seed average ranks by it whatever its other setups' means read (Q4-T2 with its seed repeat: 78.7)
    q4 = next(r for r in b["best"] if r["id"] == "Q4-T2-H11")
    assert (q4["rank_basis"], q4["rank_score"]) == ("seed_avg", 76.1)
    assert (runs["Q4-T2"]["score"] + runs["Q4-T2-S1"]["score"]) / 2 > q4["rank_score"]
    single = next(r for r in b["best"] if r["id"] == "HY4-T2")
    assert (single["rank_basis"], single["rank_k"], single["rank_label"], single["rank_runs"]) == ("single", 1, "1 run", ["HY4-T2"])


# --- expected solve rate beside the board (2026-12-24) ------------------------------------

def _sr_entry(**kw):
    """Model M's solve rate on the three-unit suite: 1_a_py fixed pass, two units repeated k = 5,
    one repeat of 2_b without a valid outcome."""
    e = {"run": "M-weak", "arm": "T2", "recipe": "recipe v1", "date": "2026-12-24", "k": 5,
         "seeds": [1001, 1002, 1003, 1004, 1005], "fixed": {"pass": 1, "fail": 0},
         "repeats": {"1_a_go": "PFPFP", "2_b": "PP-PF"}, "report": "docs/RESULTS.md"}
    st = v5_board.solve_rate_stats(e)
    e["headline"] = {"e": v5_board._r1(st["e"]), "lo": v5_board._r1(st["lo"]), "hi": v5_board._r1(st["hi"]),
                     "pass_all": st["pass_all"], "pass_any": st["pass_any"]}
    e.update(kw)
    return e


def test_solve_rate_stats_follow_the_plan():
    """Plan section 3: E = fixed passes + per-unit rates; a missing outcome is imputed with s/n in S_r;
    sd = max(sample SD of S_r, Jeffreys floor); range E ± t(0.95,4)·sd/√5 clipped to the fixed bounds;
    pass^k needs s = n, pass@k s ≥ 1; a unit with n < k is a † unit."""
    st = v5_board.solve_rate_stats(_sr_entry())
    assert st["e"] == pytest.approx(1 + 3 / 5 + 3 / 4)
    assert st["single_runs"] == pytest.approx([3, 2, 2.75, 2, 2])            # fixed pass + S_r
    assert st["sd_sample"] == pytest.approx((0.95 / 4) ** 0.5)
    floor = ((3.5 / 6) * (2.5 / 6) + (3.5 / 5) * (1.5 / 5)) ** 0.5
    assert st["sd_floor"] == pytest.approx(floor) and st["sd"] == pytest.approx(floor)   # the floor binds here
    half = 2.132 * floor / 5 ** 0.5
    assert st["lo"] == pytest.approx(st["e"] - half) and st["hi"] == pytest.approx(st["e"] + half)
    # clipped to [fixed passes, fixed passes + |U|]
    hi = v5_board.solve_rate_stats(_sr_entry(fixed={"pass": 2, "fail": 0}, repeats={"2_b": "PPPPF"}))
    assert hi["e"] == pytest.approx(2.8) and hi["hi"] == 3 and hi["lo"] < 2.8
    assert (st["pass_all"], st["pass_any"], st["short"], st["units"]) == (1, 3, ["2_b"], 3)
    assert st["pass_all"] <= st["e"] <= st["pass_any"]


def test_committed_solve_rate_reproduces_the_report():
    """The Spark default's campaign (docs/reports/SOLVE_RATE_DS1214D-2026-12-24.md): E 64.2 of 71, 90% range
    62.4 to 66.0, pass^5 60, pass@5 69, single runs 65/61/64/66/65, sd 1.92, on recipe v1.5.2."""
    bd = v5_board.load_board()
    assert v5_board.solve_rate_problems(bd, v5_board.load_manifest()) == []
    e = next(x for x in bd["solve_rate"] if x["run"] == "DS1214D-T2-H11-CACHE-V141")
    assert e["run"] == next(d["run"] for d in bd["defaults"] if d["platform"] == "spark-pair")
    assert e["platform"] == "spark-pair"
    assert e["seeds"] == [1001, 1002, 1003, 1004, 1005] and "v1.5.2" in e["recipe"]
    st = v5_board.solve_rate_stats(e)
    assert (v5_board._r1(st["e"]), v5_board._r1(st["lo"]), v5_board._r1(st["hi"])) == (64.2, 62.4, 66.0)
    assert (st["pass_all"], st["pass_any"], st["single_runs"]) == (60, 69, [65, 61, 64, 66, 65])
    assert round(st["sd"], 2) == 1.92 and st["short"] == []
    b = v5_board.build()
    rows = {x["ranked"]: x["solve_rate"] for x in b["solve_rate"]}
    assert rows["DS1214D-T2-H11-CACHE-V141"]["e"] == 64.2
    md = v5_board.render_solve_rate(b)
    assert re.search(r"\| DGX Spark pair \| \*\*91\.5\*\* \[⑤\]\(#seed-average \"[^\"]+\"\) \| "
                     r"DS1214D-T2-H11-CACHE-V141 \| 65/71 \| 94\.9 \| \*\*64\.2 of 71\*\* \(90\.4%; 62\.4–66\.0\) "
                     r"\[⑤\]", md)
    assert "65, 61, 64, 66, 65" in md
    # every ranked row is measured, measuring, queued or not measured yet: nothing else
    pend = {x["ranked"]: x["pending"] for x in b["solve_rate"]}
    n_pend = sum(p is not None for p in pend.values())
    assert md.count("not measured yet |") == len(rows) - sum(v is not None for v in rows.values()) - n_pend
    assert md.count("measuring now (since ") + md.count("queued (since ") == n_pend


def test_committed_solve_rate_rtx5090_campaign():
    """The RTX 5090 campaign (docs/reports/SOLVE_RATE_5090-2026-12-25.md): the default Qwen4 Mix-33G on the setup
    of Q4-T2-H11, 33 units repeated (32 from the flaky-set baseline), E 53.9 (51.8 to 55.9), pass^5 46, pass@5 60,
    four passes withheld in four units (three of them package-install attempts, withheld since the rescan of
    2026-12-26 under the rule that any network or install attempt withholds the pass); the rollback Inkling SC117
    on INK-T2-SC117-H11, 20 units, E 50.6 (49.0 to 52.2), pass^5 49, pass@5 53, one pass withheld (one † unit);
    the fallback Qwen3.8 27B Uncensored MTP on the setup of Q38U-T2-H11 (printed beside its ranked row Q38U-T2),
    21 units, E 54.7 (52.9 to 56.4), pass^5 46, pass@5 59, five passes withheld in four units; stock Inkling on
    INK-T2-STOCK-H11, 18 units, E 51.2 (49.6 to 52.7), pass^5 48, pass@5 57, four passes withheld in three units;
    Inkling Derisked beside its ranked row INK-T2 (arm I_T2 on harness11), 24 units, E 49.2 (47.6 to 50.8), pass^5 46,
    pass@5 53, one pass withheld (a package-install attempt); Qwen4 SC117 Strata on Q4ST-T2-H11, 29 units, E 48.3
    (46.2 to 50.3), pass^5 39, pass@5 55, seven passes withheld in five units (all package-install attempts), one
    lost unit rerun; Qwen4 Unsloth Q5 stock on the setup of Q4Q5S-T2, 20 units, E 54.8 (52.8 to 56.7), pass^5 47,
    pass@5 60, two passes withheld in two units (package-install attempts); Qwen4 SC117 Q5 on the setup of
    Q4Q5-T2-H11 (printed beside its ranked row Q4Q5-T2), 21 units, E 55.1 (53.3 to 56.8), pass^5 47, pass@5 60,
    three passes withheld in two units (package-install attempts). SC117 Q8 completed its five repeats on 2026-12-29."""
    bd = v5_board.load_board()
    by = {e["run"]: e for e in bd["solve_rate"]}
    q4, ink, q38, inks = by["Q4-T2-H11"], by["INK-T2-SC117-H11"], by["Q38U-T2-H11"], by["INK-T2-STOCK-H11"]
    inkd, q4st, q4q5s, q4q5 = by["INK-T2"], by["Q4ST-T2-H11"], by["Q4Q5S-T2"], by["Q4Q5-T2-H11"]
    assert q4["run"] == next(d["run"] for d in bd["defaults"] if d["platform"] == "rtx5090")
    for e, n, short, head, single in (
            (q4, 33, 4, (53.9, 51.8, 55.9, 46, 60), [54.5, 52, 52.75, 56, 54]),
            (ink, 20, 1, (50.6, 49.0, 52.2, 49, 53), [49, 51, 49, 53, 51]),
            (q38, 21, 4, (54.7, 52.9, 56.4, 46, 59), [56, 55.25, 54, 55, 53]),
            (inks, 18, 3, (51.2, 49.6, 52.7, 48, 57), [52.33, 50.58, 52, 50, 51]),
            (inkd, 24, 1, (49.2, 47.6, 50.8, 46, 53), [49, 49, 48, 49, 51]),
            (q4st, 29, 5, (48.3, 46.2, 50.3, 39, 55), [50, 47.42, 48.67, 49.67, 45.67]),
            (q4q5s, 20, 2, (54.8, 52.8, 56.7, 47, 60), [57.75, 54.0, 53, 56, 53]),
            (q4q5, 21, 2, (55.1, 53.3, 56.8, 47, 60), [57.33, 53.33, 54, 56.75, 54])):
        st = v5_board.solve_rate_stats(e)
        assert e["platform"] == "rtx5090" and st["repeated"] == n and len(st["short"]) == short
        assert (v5_board._r1(st["e"]), v5_board._r1(st["lo"]), v5_board._r1(st["hi"]),
                st["pass_all"], st["pass_any"]) == head
        assert st["single_runs"] == single and e["seeds"] == [1001, 1002, 1003, 1004, 1005]
    b = v5_board.build()
    row = {x["ranked"]: x for x in b["solve_rate"]}
    assert row["Q4-T2-H11"]["platform"] == "rtx5090" and row["Q4-T2-H11"]["pending"] is None
    assert row["Q38U-T2"]["solve_rate"]["run"] == "Q38U-T2-H11" and row["Q38U-T2"]["pending"] is None
    assert row["INK-T2-STOCK-H11"]["solve_rate"]["run"] == "INK-T2-STOCK-H11" and row["INK-T2-STOCK-H11"]["pending"] is None
    assert row["INK-T2"]["solve_rate"]["run"] == "INK-T2" and row["INK-T2"]["pending"] is None
    assert inkd["arm"] == "I_T2" and v5_board.solve_rate_stats(inkd)["short"] == ["124_rkf45"]
    assert row["Q4ST-T2-H11"]["solve_rate"]["run"] == "Q4ST-T2-H11" and row["Q4ST-T2-H11"]["pending"] is None
    assert q4st["arm"] == "Q4_T2" and len(q4st["files"]) == 6
    assert v5_board.solve_rate_stats(q4st)["short"] == ["122_gemm_blocked_b", "122_gemm_blocked_c",
                                                         "122_gemm_blocked_e", "123_nbody_c", "188_gmm_em"]
    assert row["Q4Q5S-T2"]["solve_rate"]["run"] == "Q4Q5S-T2" and row["Q4Q5S-T2"]["pending"] is None
    assert q4q5s["arm"] == "Q4Q5S_T2" and len(q4q5s["files"]) == 5
    assert v5_board.solve_rate_stats(q4q5s)["short"] == ["122_gemm_blocked_b", "122_gemm_blocked_e"]
    assert row["Q4Q5-T2"]["solve_rate"]["run"] == "Q4Q5-T2-H11" and row["Q4Q5-T2"]["pending"] is None
    assert q4q5["arm"] == "Q4Q5_T2" and len(q4q5["files"]) == 5
    assert v5_board.solve_rate_stats(q4q5)["short"] == ["122_gemm_blocked_b", "124_rkf45"]
    assert not bd["solve_rate_pending"]
    q8 = by["Q4Q8-T2"]
    assert len(q8["files"]) == 6 and q8["arm"] == "Q4Q8_T2"
    assert v5_board.solve_rate_stats(q8)["short"] == ["122_gemm_blocked_b"]
    md = v5_board.render_solve_rate(b)
    for avg, rest in (("71.3", "Q4Q8-T2 | 52/71 | 72.9 | **52.2 of 71** (73.5%; 50.4–54.0)"),
                      ("77.0", "Q4Q5-T2 | 53/71 | 75.5 | **55.1 of 71** (77.6%; 53.3–56.8)"),
                      ("79.2", "Q4Q5S-T2 | 54/71 | 75.9 | **54.8 of 71** (77.1%; 52.8–56.7)"),
                      ("69.6", "Q4ST-T2-H11 | 44/71 | 66.2 | **48.3 of 71** (68.0%; 46.2–50.3)"),
                      ("69.8", "INK-T2 | 49/71 | 70.6 | **49.2 of 71** (69.3%; 47.6–50.8)"),
                      ("72.5", "INK-T2-STOCK-H11 | 52/71 | 76.4 | **51.2 of 71** (72.1%; 49.6–52.7)"),
                      ("78.5", "Q38U-T2 | 51/71 | 72.2 | **54.7 of 71** (77.0%; 52.9–56.4)")):
        assert re.search(r"\| RTX 5090 \| \*\*" + re.escape(avg) + r"\*\* \[⑤\]\(#seed-average \"[^\"]+\"\) \| "
                         + re.escape(rest), md), avg


def test_a_boarded_seed_average_sets_the_rank(tmp_path):
    """Max, 2026-12-27: a model with a seed average ranks by it. Model M ranks by its best setup's single run
    (M-strong, 100.0, "1 run") until its campaign is boarded; then by its 5-seed average (87.0, of M-weak's
    setup), below Model N's single run (87.5). The printed row stays the board run, its columns unchanged; the
    new estimate needs no other change (a pending campaign that finishes moves its model the same way)."""
    d = str(tmp_path)
    bd = board(tmp_path)
    before = v5_board.build(copy_board(bd), base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    assert [(r["id"], r.get("rank_basis"), r.get("rank_label")) for r in before["best"]] == [
        ("M-strong", "single", "1 run"), ("N", "single", "1 run"), ("REF", None, None)]
    bd["solve_rate"] = [_sr_entry()]
    after = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    assert [(r["id"], r["rank_basis"], r["rank_score"], r["rank"]) for r in after["best"] if not r["reference"]] == [
        ("N", "single", 87.5, 1), ("M-strong", "seed_avg", 87.0, 2)]
    m = next(r for r in after["best"] if r["id"] == "M-strong")
    assert (m["rank_run"], m["rank_k"], m["rank_label"], m["rank_passed"]) == ("M-weak", 5, "⑤", 2.4)
    assert (m["passed"], m["score"]) == (3, 100.0)                # the board run's own figures stay
    # P(N beats M) over the two bases: 3/4 of the draws (sigma 0 here: no replicate pair), one tier
    assert [(x["run"], x["tier"]) for x in after["tiers"]["rows"]] == [("N", 1), ("M-strong", 1)]
    assert after["tiers"]["rows"][1]["p_leader"] == pytest.approx(0.75, abs=0.02)
    md = v5_board.render_board(after)
    assert "| Rank SCORE | Rank passed | Passed (board run) | SCORE (board run) |" in md
    assert "| **87.5** (1 run) | **2/3** (1 run) | 2/3 | 87.5 |" in md
    assert "| **87.0** [⑤](#seed-average" in md and "| 3/3 | 100.0 |" in md
    assert md.index("| 1 | 1 | **Model N**") < md.index("| 2 | 1 | **Model M**")
    assert "each model is ranked by its 5-seed average where it has one" in md
    rows = after["solve_rate"]
    # the reference ceiling has no row; Model M's printed row (M-strong) carries the entry keyed to M-weak
    assert [x["ranked"] for x in rows] == [r["id"] for r in after["best"] if not r["reference"]]
    by = {x["model"]: x["solve_rate"] for x in rows}
    assert by["Model M"]["run"] == "M-weak" and by["Model N"] is None
    sr = v5_board.render_solve_rate(after)
    lines = [ln for ln in sr.splitlines() if ln.startswith("| ")]
    assert len({ln.count("|") for ln in lines}) == 1
    assert "| 1 | Model N | — | **87.5** (1 run) | N | 2/3 |" in sr and "not measured yet" in sr
    assert "| 2 | Model M | — | **87.0** [⑤](#seed-average" in sr
    assert "† Model M: 1 unit with fewer than 5 valid repeats (2_b)" in sr
    assert "pass^5" in lines[0] and "5 seeds" in lines[0] and "| Rank SCORE | Board run |" in lines[0]


def test_mean_of_k_ranks_a_setup_with_its_draw_repeats(tmp_path):
    """No seed average: the model's estimate is the setup with the highest mean SCORE over its run and its
    replicate_of repeats (mean of k); a repeat with a serving_change is another setup and stays out of the mean;
    a lone run is "1 run". M-strong (100) with a seed repeat at 87.5 reads 93.75, mean of 2, below N's 1 run
    (2/3 + a repeat that serves differently at 3/3: N stays 87.5, 1 run)."""
    d = str(tmp_path)
    bd = board(tmp_path)
    three_of = lambda py, go, b2: results([row("1_a_py", py), row("1_a_go", go), row("2_b", b2)])  # noqa: E731
    bd["runs"] += [
        {"id": "M-strong-s1", "model": "Model M", "weights_id": "m-29", "config": "seed 1", "replicate_of": "M-strong",
         "files": [write(d, "ms1.json", three_of(True, False, True))]},
        {"id": "N-j4", "model": "Model N", "weights_id": "n-4", "config": "four at once", "replicate_of": "N",
         "serving_change": "four units at once", "files": [write(d, "nj4.json", three_of(True, True, True))]}]
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    got = {r["id"]: (r["rank_basis"], r["rank_k"], r["rank_runs"], r["rank_score"], r["rank_label"])
           for r in b["best"] if not r["reference"]}
    assert got == {"M-strong": ("mean_of_k", 2, ["M-strong", "M-strong-s1"], 93.8, "mean of 2"),
                   "N": ("single", 1, ["N"], 87.5, "1 run")}
    assert [r["id"] for r in b["best"]] == ["M-strong", "N", "REF"]
    # with two runs averaged, M's run noise is sigma^2/2 against N's sigma^2 (sigma > 0 here: two pairs)
    assert [x["k"] for x in b["tiers"]["rows"]] == [2, 1] and b["tiers"]["sigma"] > 0
    md = v5_board.render_board(b)
    assert "| **93.8** (mean of 2) | **2.5/3** (mean of 2) | 3/3 | 100.0 |" in md
    assert ("(mean of 2) Model M: the mean of 2 runs of the setup of M-strong (M-strong 100.0 (3/3), "
            "M-strong-s1 87.5 (2/3)): SCORE 93.8, 2.5/3 passed; ranked #1 (tier 1) by it.") in md
    assert "serving repeat of N (four units at once): never the ranked row, not in its setup's mean" in v5_board.render_runs(b)
    # the setup with the highest mean wins: a third M setup at 3/3 (100.0, 1 run) outranks M-strong's mean of 2
    bd["runs"].append({"id": "M-third", "model": "Model M", "weights_id": "m-29", "config": "third",
                       "files": [write(d, "m3.json", three_of(True, True, True))]})
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    m = next(r for r in b["best"] if r["model"] == "Model M")
    assert (m["rank_run"], m["rank_basis"], m["rank_score"]) == ("M-third", "single", 100.0)
    # serving_change describes a repeat: it needs replicate_of and words
    bd["runs"][-1]["serving_change"] = "x"
    assert any("has no replicate_of" in p for p in v5_board.weights_problems(bd, WEIGHTS))
    bd["runs"][-2]["serving_change"] = " "
    assert any("serving_change must be a non-empty line" in p for p in v5_board.weights_problems(bd, WEIGHTS))


def test_a_statistical_tie_in_a_tier_goes_to_the_shipped_default():
    """Max, 2026-12-27 ("Within a tier, a statistical tie goes to the shipped default"): inside its tier the
    default is listed above the rows of its own platform; rows of another platform and rows of other tiers keep
    their places."""
    def r(rid):
        return {"id": rid}
    ranked = [r(x) for x in ("S1", "S2", "SD", "R1", "R2", "RD", "R3", "X")]
    tiers = [{"run": x, "tier": t} for x, t in (("S1", 1), ("S2", 1), ("SD", 1), ("R1", 2), ("R2", 2),
                                                ("RD", 2), ("R3", 3), ("X", 3))]
    plat = {"S1": "spark", "S2": "spark", "SD": "spark", "R1": "spark", "R2": "rig", "RD": "rig", "R3": "rig",
            "X": "rig"}
    defaults = [{"run": "SD", "platform": "spark"}, {"run": "RD", "platform": "rig"}]
    got = [x["id"] for x in v5_board.default_ties(ranked, tiers, defaults, plat)]
    # SD leads tier 1; RD passes R2 (its platform) but not R1 (a Spark row of its tier); tier 3 is untouched
    assert got == ["SD", "S1", "S2", "R1", "RD", "R2", "R3", "X"]
    # a default alone in a lower tier never climbs out of it
    tiers2 = [dict(t, tier=2) if t["run"] == "SD" else t for t in tiers]
    assert [x["id"] for x in v5_board.default_ties(ranked, tiers2, defaults, plat)][:3] == ["S1", "S2", "SD"]
    # no defaults: the estimate's order
    assert [x["id"] for x in v5_board.default_ties(ranked, tiers, [], plat)] == [x["id"] for x in ranked]


def test_p_beats_shrinks_the_run_noise_with_the_runs_averaged():
    """An estimate averaged over k runs carries sigma^2/k of run noise: two single runs at D = 1 and sigma 1
    give Phi(1/sqrt 2); a 5-seed average against a single run Phi(1/sqrt 1.2); two 5-seed averages Phi(1/sqrt 0.4)."""
    phi = lambda x: 0.5 * (1 + __import__("math").erf(x / 2 ** 0.5))  # noqa: E731
    assert v5_board.p_beats([1.0], [0.0], 1.0) == pytest.approx(phi(1 / 2 ** 0.5))
    assert v5_board.p_beats([1.0], [0.0], 1.0, 5, 1) == pytest.approx(phi(1 / 1.2 ** 0.5))
    assert v5_board.p_beats([1.0], [0.0], 1.0, 5, 5) == pytest.approx(phi(1 / 0.4 ** 0.5))
    assert v5_board.p_beats([1.0, -1.0], [0.0, 0.0], 0.0, 5, 2) == 0.5


def test_resampled_scores_of_a_group_are_the_mean_of_its_members():
    """A seed average or a mean of k reads, on each bootstrap draw, the mean of its members' SCOREs on that draw;
    a fractional outcome (a seed's imputed unit) counts as compute_solve_breadth counts it."""
    from scoring import compute_solve_breadth
    a, c = _synthetic_scored(34, 30), _synthetic_scored(34, 10, 0.5)
    frac = [dict(t, passed=0.4) if t["base_id"] == "base-31" else t for t in _synthetic_scored(34, 20)]
    sc = {"a": a, "c": c, "f": frac}
    alone = v5_board.resampled_scores(sc, 50, seed=5)
    grouped = v5_board.resampled_scores(sc, 50, seed=5, groups={"g": ["a", "c", "f"], "a": ["a"]})
    for i in range(50):
        assert grouped["g"][i] == pytest.approx((alone["a"][i] + alone["c"][i] + alone["f"][i]) / 3, abs=1e-9)
        assert grouped["a"][i] == pytest.approx(alone["a"][i], abs=1e-12)
    parts = v5_board.base_parts(frac)
    assert parts["base-31"][2:] == (pytest.approx(0.8), pytest.approx(1 - 0.6 * 0.6))
    # the identity draw of the fractional row is compute_solve_breadth's SCORE
    d = v5_board._draw_scores({"f": parts}, {"f": ["f"]}, 0, 1)
    assert d == {"f": []}
    bases = sorted(parts)
    dsum = sum(parts[x][0] for x in bases)
    msum = sum(parts[x][0] for x in bases if parts[x][1] > 1)
    solve = sum(parts[x][0] * parts[x][3] for x in bases) / dsum
    lang = sum(parts[x][0] * parts[x][2] / parts[x][1] for x in bases) / msum
    assert 75 * solve + 25 * lang == pytest.approx(compute_solve_breadth(frac, lang_multi_only=True)[2], abs=0.006)


def test_a_platform_whose_top_model_is_not_its_default_says_so(tmp_path):
    """The rank never switches a default: when a platform's top-ranked model is not its shipped default, the
    defaults block says so in one line, and the default stays."""
    d = str(tmp_path)
    bd = board(tmp_path)
    bd["defaults"] = [{"platform": "spark-pair", "label": "2× DGX Spark", "run": "N", "agent_profile": "x",
                       "since": "2026-12-01", "decision": "docs/RESULTS.md"}]
    for r in bd["runs"]:
        r["host"] = "DGX Spark pair, TensorFold"
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    # M (100.0, 1 run) and N (87.5) are one tier here (sigma 0, two bases): the tie rule lists the default N first
    assert [r["id"] for r in b["best"] if not r["reference"]] == ["N", "M-strong"]
    assert "is not the shipped default" not in v5_board.render_defaults(b)
    # a second M run that separates it from N... is not possible on two bases; drop the tie rule's reach instead:
    # with M in a tier of its own, M leads and the line appears
    top = v5_board.platform_top({**b, "best": [next(r for r in b["best"] if r["id"] == "M-strong"),
                                               next(r for r in b["best"] if r["id"] == "N")]}, "spark-pair")
    assert top["id"] == "M-strong"
    note = v5_board.platform_top_note({**b, "best": [top, next(r for r in b["best"] if r["id"] == "N")]},
                                      bd["defaults"][0])
    assert note.startswith("2× DGX Spark: the top-ranked model, Model M (#") and "is not the shipped default (Model N)" in note


def test_solve_rate_pending_states(tmp_path):
    """A model whose repeats run or wait reads "measuring now" / "queued" with its date, never a figure."""
    d = str(tmp_path)
    bd = board(tmp_path)
    bd["solve_rate_pending"] = [{"run": "N", "state": "running", "since": "2026-12-24", "note": "seed 3 of 5"}]
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    by = {x["model"]: x for x in b["solve_rate"]}
    assert by["Model N"]["solve_rate"] is None and by["Model N"]["pending"]["state"] == "running"
    md = v5_board.render_solve_rate(b)
    assert "| Model N | — | **87.5** (1 run) | N | 2/3 | 87.5 | measuring now (since 2026-12-24) | — | — | — | — | — | — |" in md
    bd["solve_rate_pending"][0]["state"] = "queued"
    md = v5_board.render_solve_rate(v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS))
    assert "queued (since 2026-12-24)" in md and "not measured yet" in md


def test_platform_of_reads_the_host():
    assert v5_board.platform_of({"host": "DGX Spark pair, TensorFold"}) == "spark-pair"
    assert v5_board.platform_of({"host": "1× RTX 5090, llama.cpp"}) == "rtx5090"
    assert v5_board.platform_of({"host": "Anthropic API"}) is None and v5_board.platform_of({}) is None


def copy_board(bd):
    return json.loads(json.dumps(bd))


def test_solve_rate_problems_refuse_bad_entries(tmp_path):
    bd = board(tmp_path)
    bd["runs"].append({"id": "M-s1", "model": "Model M", "weights_id": "m-29", "config": "seed 1",
                       "replicate_of": "M-weak", "files": bd["runs"][0]["files"]})
    bd["solve_rate"] = [_sr_entry()]
    assert v5_board.solve_rate_problems(bd, MANIFEST) == []
    good = _sr_entry()
    for change, why in (({"run": "nope"}, "not a board run"),
                        ({"run": "REF"}, "the run is reference"),
                        ({"run": "M-s1"}, "the run is replicate_of"),
                        ({"k": 11}, "is outside"),
                        ({"seeds": [1, 2, 3, 4]}, "needs 5 distinct seeds"),
                        ({"date": "24 Dec"}, "is not YYYY-MM-DD"),
                        ({"report": "docs/NOPE.md"}, "does not name a file"),
                        ({"repeats": {"1_a_go": "PFPF", "2_b": "PP-PF"}}, "is not 5 letters"),
                        ({"repeats": {"1_a_go": "PFPFP", "2_b": "-----"}}, "no valid repeat"),
                        ({"repeats": {"1_a_go": "PFPFP", "9_z": "PPPPP"}}, "units not in the suite"),
                        ({"fixed": {"pass": 2, "fail": 0}}, "do not make the suite's 3"),
                        ({"headline": {**good["headline"], "e": 2.9}}, "headline does not match"),
                        ({"headline": {**good["headline"], "pass_all": 2}}, "headline does not match"),
                        ({"headline": None}, "missing headline")):
        bd["solve_rate"] = [{**good, **change}]
        assert any(why in p for p in v5_board.solve_rate_problems(bd, MANIFEST)), (change, why)
    for change, why in (({"platform": "rtx5090"}, "but the run's host is None"),
                        ({"model": "Model N"}, "is not the run's"),
                        ({"files": ["nope.json"]}, "is not in evals/solve_rate/results/"),
                        ({"files": ["../board.json"]}, "is not in evals/solve_rate/results/")):
        bd["solve_rate"] = [{**good, **change}]
        assert any(why in p for p in v5_board.solve_rate_problems(bd, MANIFEST)), (change, why)
    bd["solve_rate"] = [good, {**good, "run": "M-strong"}]
    assert any("two solve-rate entries" in p for p in v5_board.solve_rate_problems(bd, MANIFEST))
    bd["solve_rate"] = [good]
    for pend, why in (({"run": "nope", "state": "running", "since": "2026-12-24"}, "is not a board run"),
                      ({"run": "N", "state": "soon", "since": "2026-12-24"}, "is not one of"),
                      ({"run": "N", "state": "queued", "since": "Dec 24"}, "is not YYYY-MM-DD"),
                      ({"run": "M-strong", "state": "queued", "since": "2026-12-24"}, "already has a solve-rate entry")):
        bd["solve_rate_pending"] = [pend]
        assert any(why in p for p in v5_board.solve_rate_problems(bd, MANIFEST)), (pend, why)
    bd["solve_rate_pending"] = []
    bd["solve_rate"] = [good, {**good, "run": "M-strong"}]
    with pytest.raises(ValueError):
        v5_board.build(bd, base_dir=str(tmp_path), manifest=MANIFEST, weights=WEIGHTS)


# --- review 2026-12-26 (S3-03) ------------------------------------------------------------

def test_footnote_names_every_excluded_unit_with_its_reason(tmp_path):
    """Review C08-12: the footnote printed the units, then the de-duplicated
    reasons in alphabetical order, so reasons no longer lined up with units."""
    excl = {"exclusions": [{"unit": "2_b", "run": "M-strong", "reason": "b: a curl"},
                           {"unit": "1_a_py", "run": "M-strong", "reason": "z: a pip install"},
                           {"unit": "1_a_go", "run": "M-strong", "reason": "z: a pip install"}]}
    b = v5_board.build(board(tmp_path), base_dir=str(tmp_path), manifest=MANIFEST, exclusions=excl,
                       weights=WEIGHTS)
    marks, lines = v5_board._footnotes(b["runs"])
    line = next(ln for ln in lines if ", M-strong: " in ln)
    assert line.endswith("3/3 raw; 3 units excluded: 1_a_go, 1_a_py: z: a pip install — 2_b: b: a curl.")
    assert marks == {"M-strong": "[1]"}
    for u, why in excl_units(excl, "M-strong").items():
        assert u in line and why in line


def excl_units(excl, run):
    return {e["unit"]: e["reason"] for e in excl["exclusions"] if e.get("run") == run}


def test_footnote_numbers_follow_the_given_order(tmp_path):
    excl = {"exclusions": [{"unit": "2_b", "run": "N", "reason": "x"},
                           {"unit": "2_b", "run": "M-strong", "reason": "y"}]}
    b = v5_board.build(board(tmp_path), base_dir=str(tmp_path), manifest=MANIFEST, exclusions=excl,
                       weights=WEIGHTS)
    runs = {r["id"]: r for r in b["runs"]}
    marks, lines = v5_board._footnotes([runs["N"], runs["M-strong"]],
                                       v5_board._runs_order(b["runs"]))
    assert marks == {"M-strong": "[1]", "N": "[2]"}
    assert lines[0].startswith("[2] Model N, N: ")         # printed in the rows' order


def test_units_at_once_sentence_comes_from_the_rows():
    """Review C08-16: the sentence was a fixed string naming the Spark pair and
    the RTX 5090; it now says what the table's rows ran with."""
    def r(host, jobs):
        return {"host": host, "efficiency": {"jobs": jobs}}
    spark, rig = "DGX Spark pair, TensorFold", "1× RTX 5090, llama.cpp"
    assert v5_board._units_sentence([r(spark, 4), r(rig, 1)]) == "4 on the DGX Spark pair, 1 on the RTX 5090"
    assert v5_board._units_sentence([r(rig, 1), r(rig, 1), r(rig, 4), r(spark, 4)]) == \
        "4 on the DGX Spark pair, 1 on the RTX 5090 except its 1 row at 4"
    assert v5_board._units_sentence([r(rig, 1)]) == "1 on the RTX 5090"
    assert v5_board._units_sentence([r("Anthropic API", None)]) == "none recorded"
    foot = v5_board._eff_foot("", [r(rig, 1)])[0]
    assert "concurrently (1 on the RTX 5090)" in foot and "Spark" not in foot


def test_a_suite_language_outside_langs_is_refused_by_name(tmp_path):
    man = {"units": [{"id": "1_a_ts", "task": "1_a", "lang": "typescript", "tier": "hard"}]}
    p = tmp_path / "v5.json"
    p.write_text(json.dumps(man))
    with pytest.raises(ValueError, match="'typescript' is not in v5_board.LANGS"):
        v5_board.load_manifest(str(p))


def test_solve_rate_problems_survive_a_run_without_weights(tmp_path):
    """Review U031-12: a run with no weights_id raised KeyError in
    solve_rate_problems before build() could report it."""
    bd = board(tmp_path)
    bd["solve_rate"] = [_sr_entry()]
    del next(r for r in bd["runs"] if r["id"] == _sr_entry()["run"])["weights_id"]
    bd["solve_rate_pending"] = [{"run": "N", "state": "queued", "since": "2026-12-24"}]
    del next(r for r in bd["runs"] if r["id"] == "N")["weights_id"]
    assert isinstance(v5_board.solve_rate_problems(bd, MANIFEST), list)
    with pytest.raises(ValueError, match="weights"):
        v5_board.build(bd, base_dir=str(tmp_path), manifest=MANIFEST, weights=WEIGHTS)


def test_add_refuses_a_basename_of_another_run(tmp_path):
    """Review U031-8: --add laid a file over another run's committed result of
    the same basename, and that run was rescored on the new bytes in silence."""
    bdir = tmp_path / "board"
    bdir.mkdir()
    b = board(bdir)
    src = tmp_path / "src"
    src.mkdir()
    write(str(src), "n.json", results([row("1_a_py", False), row("1_a_go", False), row("2_b", False)]))
    before = {f: (bdir / f).read_bytes() for f in os.listdir(bdir)}
    kw = {"board_dir": str(bdir), "weights_id": "m-29", "build_kw": {"manifest": MANIFEST, "weights": WEIGHTS}}
    with pytest.raises(ValueError, match="n.json is already a result file of run N"):
        v5_board.add_run_checked(b, "M-new", "Model M", "x", [str(src / "n.json")], **kw)
    assert {f: (bdir / f).read_bytes() for f in os.listdir(bdir)} == before
    # the same bytes are not a collision, and a run may replace its own file
    (src / "n.json").write_bytes((bdir / "n.json").read_bytes())
    v5_board.add_run_checked(b, "M-new", "Model M", "x", [str(src / "n.json")], **kw)
    write(str(src), "m2.json", results([row("1_a_py", True), row("1_a_go", True), row("2_b", False)],
                                       ts="2026-11-17T10:00:00"))
    v5_board.add_run_checked(b, "M-strong", "Model M", "thinking on", [str(src / "m2.json")], **kw)
    assert (bdir / "m2.json").read_bytes() == (src / "m2.json").read_bytes()


def _main(monkeypatch, capsys, *argv):
    monkeypatch.setattr(sys, "argv", ["v5_board.py", *argv])
    rc = v5_board.main()
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_check_reports_a_build_refusal_and_keeps_voided_apart(monkeypatch, capsys):
    """Review U031-11: a build() refusal was a traceback under --check, and a
    voided.json problem printed as OVERFLOW and hid the overflow OK line."""
    def refuse():
        raise ValueError("weights: run X names no weights_id\nexclusions: second line")
    monkeypatch.setattr(v5_board, "build", refuse)
    rc, out, err = _main(monkeypatch, capsys, "--check")
    assert rc == 1
    assert "  PROBLEM weights: run X names no weights_id" in err and "  PROBLEM exclusions: second line" in err
    monkeypatch.undo()
    monkeypatch.setattr(v5_board, "voided_problems", lambda *a, **k: ["voided.json names x.json, a file of no board run"])
    monkeypatch.setattr(v5_board, "overflow_problems", lambda *a, **k: [])
    monkeypatch.setattr(v5_board, "update_docs", lambda *a, **k: [])
    rc, out, err = _main(monkeypatch, capsys, "--check")
    assert rc == 1
    assert "  VOIDED voided.json names x.json" in err and "OVERFLOW" not in err
    assert "every server_error row has a context-overflow verdict" in out
    assert "every voided.json entry" not in out


# --- hosts and serving records (review U035-7, U036-4, U031-9) ------------------------------

def _hosts_board(tmp_path, hosts=None, ts="2026-11-16T10:00:00", host="DGX Spark pair, TensorFold"):
    d = str(tmp_path)
    run = {"id": "Q", "model": "Model M", "weights_id": "m-29", "config": "bare", "host": host,
           "files": [write(d, "q.json", results([row("1_a_py", True), row("1_a_go", True),
                                                 row("2_b", False)], ts=ts, jobs=4))]}
    if hosts is not None:
        run["hosts"] = hosts
    return {"runs": [run]}


def test_hosts_are_data_with_the_host_line_as_the_legacy_source():
    assert v5_board.run_hosts({"host": "DGX Spark pair, TensorFold"}) == {"class": "dgx-spark", "count": 2}
    assert v5_board.run_hosts({"host": "1× RTX 5090, llama.cpp"}) == {"class": "rtx5090", "count": 1}
    assert v5_board.run_hosts({"host": "Anthropic API"}) is None
    quad = {"host": "four DGX Sparks, TP4", "hosts": {"class": "dgx-spark", "count": 4}}
    assert v5_board.run_hosts(quad) == {"class": "dgx-spark", "count": 4}
    # no platform key for four Sparks: that name is Max's decision (docs/TODO.md)
    assert v5_board.platform_of(quad) is None
    assert v5_board.host_label(quad) == "4× DGX Spark"
    assert v5_board.platform_of({"hosts": {"class": "dgx-spark", "count": 2}}) == "spark-pair"
    assert v5_board.host_label({"host": "Anthropic API"}) is None


def test_units_at_once_names_a_four_spark_row_by_its_hosts():
    def r(hosts, jobs, host=""):
        return {"host": host, "hosts": hosts, "efficiency": {"jobs": jobs}}
    pair, quad = {"class": "dgx-spark", "count": 2}, {"class": "dgx-spark", "count": 4}
    rig = {"class": "rtx5090", "count": 1}
    assert v5_board._units_sentence([r(quad, 8), r(pair, 4), r(rig, 1)]) == \
        "4 on the DGX Spark pair, 1 on the RTX 5090, 8 on the 4× DGX Spark"


def test_hosts_problems():
    bd = {"runs": [
        {"id": "A", "host": "a new box"},                     # no hosts: its date decides (build)
        {"id": "B", "host": "x", "hosts": {"class": "tpu", "count": 0}},               # bad class and count
        {"id": "C", "host": "DGX Spark pair, TF", "hosts": {"class": "dgx-spark", "count": 4}},
        {"id": "D", "host": "x", "hosts": {"class": "dgx-spark"}},
        {"id": "R", "host": "Anthropic API", "reference": True},
        {"id": "OK", "host": "four DGX Sparks", "hosts": {"class": "dgx-spark", "count": 4}},
    ]}
    probs = v5_board.hosts_problems(bd)
    assert any("run B: hosts class 'tpu'" in p for p in probs)
    assert any("run B: hosts count must be a positive integer" in p for p in probs)
    assert any("run C: hosts dgx-spark x4 contradicts its host line" in p for p in probs)
    assert any("run D: hosts must be" in p for p in probs)
    assert not any(p.startswith(("run A", "run R", "run OK")) for p in probs)


def test_a_row_from_four_spark_day_on_must_name_its_hosts(tmp_path):
    d = str(tmp_path)
    with pytest.raises(ValueError, match="run Q is dated 2026-12-26: a row from 2026-12-26 on names its"):
        v5_board.build(_hosts_board(tmp_path, ts="2026-12-26T09:00:00"), base_dir=d,
                       manifest=MANIFEST, weights=WEIGHTS)
    b = v5_board.build(_hosts_board(tmp_path, hosts={"class": "dgx-spark", "count": 4},
                                    ts="2026-12-26T09:00:00", host="four DGX Sparks, TP4"),
                       base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    assert b["runs"][0]["hosts"] == {"class": "dgx-spark", "count": 4}
    # the efficiency note's units sentence comes from the rows, not a fixed text
    md = v5_board.render_efficiency(b)
    assert "in this table 4 on the 4× DGX Spark." in md and "never multiply by 4" in md
    assert "Q4-T2-J4-H11" not in md
    # an older row without hosts still reads them from its host line
    old = v5_board.build(_hosts_board(tmp_path), base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    assert old["runs"][0]["hosts"] == {"class": "dgx-spark", "count": 2}


def test_add_run_records_hosts(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    f = write(str(src), "eval-h.json", results([row("2_b", True)]))
    b = {"runs": []}
    v5_board.add_run(b, "H", "m", "c", [str(src / f)], board_dir=str(tmp_path), weights_id="m-29",
                     hosts={"class": "dgx-spark", "count": 4})
    assert b["runs"][0]["hosts"] == {"class": "dgx-spark", "count": 4}


def _serving(**kw):
    rec = {"recipe_commit": "1035d44", "recipe_tag": "v1.6.1", "image_tag": "img:tag",
           "engine_commit": "83b5b7f1", "patches": 134, "ranks": 2}
    rec.update(kw)
    return rec


def test_a_servings_map_records_every_run_of_its_entry(tmp_path):
    bd = board(tmp_path)
    d = str(tmp_path)
    w = copy_board(WEIGHTS)
    w["m-29"]["servings"] = {"M-weak": _serving()}
    probs = v5_board.weights_problems(bd, w)
    assert any("weights m-29: no serving record for run M-strong" in p for p in probs)
    w["m-29"]["servings"] = {"M-weak": _serving(), "M-strong": _serving(ranks=0, recipe_commit="v1.6"),
                             "N": _serving()}
    probs = v5_board.weights_problems(bd, w)
    assert any("serving N is not a board run of these weights" in p for p in probs)
    assert any("serving M-strong: ranks must be an integer >= 1" in p for p in probs)
    assert any("serving M-strong: recipe_commit must be a hex commit" in p for p in probs)
    del w["m-29"]["servings"]["N"]
    w["m-29"]["servings"]["M-strong"] = {"recipe_commit": "1035d44"}
    assert any("serving M-strong: missing recipe_tag" in p for p in v5_board.weights_problems(bd, w))
    w["m-29"]["servings"]["M-strong"] = _serving(recipe_commit="f8a3630", recipe_tag="v1.5.2", patches=117)
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=w)
    runs = {r["id"]: r for r in b["runs"]}
    assert runs["M-strong"]["serving"]["recipe_tag"] == "v1.5.2" and runs["N"]["serving"] is None
    md = v5_board.render_weights(b)
    assert "| Serving per run | M-weak: recipe v1.6.1 @ `1035d44`, image `img:tag`, engine `83b5b7f1` " \
           "+ 134 patches, 2 ranks; M-strong: recipe v1.5.2 @ `f8a3630`" in md


def test_committed_derisked_entry_records_each_runs_serving():
    weights = v5_board.load_weights()
    bd = v5_board.load_board()
    wid = "dsv41f-1214-derisked-mia-exl3-v3-2.9bpw"
    sv = weights[wid]["servings"]
    assert set(sv) == {r["id"] for r in bd["runs"] if r["weights_id"] == wid}
    v161 = sv["DS1214D-T2-H11-CACHE-V161"]
    assert (v161["recipe_commit"], v161["recipe_tag"], v161["image_tag"], v161["ranks"]) == \
        ("1035d44", "v1.6.1", "tensorfold-dsv41:dsv41-mul1-tp2-84df67098562", 2)
    assert {r["recipe_tag"] for r in sv.values()} == {"v1.4.1", "v1.4.2", "v1.5.2", "v1.6.1"}
    assert v5_board.servings_problems(bd, weights) == []
    assert v5_board.hosts_problems(bd) == []


if __name__ == "__main__":
    # --print-expected: candidate entries for the runs tests/data/v5_board_expected.json lacks, to review
    # (against the result file and the docs) before they are committed; never written to the file.
    if sys.argv[1:] != ["--print-expected"]:
        sys.exit("usage: python3 tests/test_v5_board.py --print-expected")
    for rid, r in _committed_runs().items():
        if rid not in EXPECTED:
            print(f"  {json.dumps(rid)}: {json.dumps(_expected_entry(r))},")


# --- the seed average: Avg SCORE ⑤ (Max, 2026-12-27) --------------------------------------

import scoring  # noqa: E402


def test_fractional_outcome_extends_the_score_exactly():
    """A bool, a 0/1 int and a 0.0/1.0 float give the same SCORE; a float in (0, 1) is a pass
    probability (LANG linear, SOLVE = 1 - prod(1 - q)); the v4 path refuses one."""
    rows = [{"id": "a", "base_id": "t1", "variant_count": 2, "difficulty": "hard", "passed": True},
            {"id": "b", "base_id": "t1", "variant_count": 2, "difficulty": "hard", "passed": False},
            {"id": "c", "base_id": "t2", "variant_count": 1, "difficulty": "medium", "passed": True}]
    ref = scoring.compute_solve_breadth(rows, lang_multi_only=True)
    for conv in (int, float):
        assert scoring.compute_solve_breadth([dict(r, passed=conv(r["passed"])) for r in rows],
                                             lang_multi_only=True) == ref
    d_h, d_m = scoring.DIFFICULTY_WEIGHTS["hard"], scoring.DIFFICULTY_WEIGHTS["medium"]
    frac = [dict(rows[0], passed=0.5), dict(rows[1], passed=0.5), dict(rows[2], passed=0.25)]
    solve, lang, cap = scoring.compute_solve_breadth(frac, lang_multi_only=True)
    want_solve = 100 * (d_h * (1 - 0.5 * 0.5) + d_m * 0.25) / (d_h + d_m)
    assert solve == round(want_solve, 2) and lang == 50.0
    assert cap == round(0.75 * want_solve + 0.25 * 50.0, 2)
    with pytest.raises(ValueError):
        scoring.compute_solve_breadth(frac)
    with pytest.raises(ValueError):
        scoring.compute_solve_breadth([dict(rows[0], passed=1.5)], lang_multi_only=True)


def test_seed_symbol_follows_k():
    assert v5_board.seed_symbol(5) == "⑤" and v5_board.seed_symbol(3) == "③"
    assert v5_board.seed_symbol(1) == "①" and v5_board.seed_symbol(20) == "⑳"
    assert v5_board.seed_symbol(25) == "(25)"
    assert v5_board.seed_avg_legend(5, [1001, 1002, 1003, 1004, 1005]) == (
        "⑤ = average of 5 seed estimates (seeds 1001–1005) of the model's setup; "
        "a model that has one is ranked by its 5-seed average, and its tier is computed on it.")


def test_seed_scores_reproduce_from_the_inputs(tmp_path):
    """Seed r = the repeats' r-th letter on the repeated units, a "-" at the unit's rate (2_b: 3/4),
    and the fixed outcome on the rest; each seed scored by compute_solve_breadth; Avg SCORE = their mean;
    the per-seed passes are solve_rate_stats' single runs. Model M's synthetic suite: base 1 (hard,
    py + go), base 2 (medium, singleton); 1_a_py fixed pass; 1_a_go PFPFP, 2_b PP-PF."""
    d = str(tmp_path)
    bd = board(tmp_path)
    bd["solve_rate"] = [_sr_entry()]
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    s = next(x for x in b["solve_rate"] if x["model"] == "Model M")["solve_rate"]
    d_h, d_m = scoring.DIFFICULTY_WEIGHTS["hard"], scoring.DIFFICULTY_WEIGHTS["medium"]

    def cap(go, b2):
        solve = 100 * (d_h + d_m * b2) / (d_h + d_m)
        lang = 100 * (1 + go) / 2
        return round(0.75 * solve + 0.25 * lang, 2)
    want = [cap(1, 1), cap(0, 1), cap(1, 0.75), cap(0, 1), cap(1, 0)]
    assert s["seed_scores"] == pytest.approx(want, abs=0.01)
    assert s["seed_scores"] == [100.0, 87.5, pytest.approx(want[2], abs=0.01), 87.5, pytest.approx(want[4], abs=0.01)]
    assert s["score_avg"] == v5_board._r1(sum(s["seed_scores"]) / 5)
    assert [x["passed"] for x in s["per_seed"]] == pytest.approx(s["single_runs"])
    assert [x["seed"] for x in s["per_seed"]] == [1001, 1002, 1003, 1004, 1005]
    assert s["symbol"] == "⑤" and s["passed_avg"] == s["e"] and s["fixed_from_siblings"] == {}
    # the board row (M-strong, the board run) carries it; the rank and tier come from it (Max, 2026-12-27): 87.0
    # ranks M second, under N's single run (87.5); the tooltip from its own numbers
    m = next(r for r in b["best"] if r["model"] == "Model M")
    assert m["id"] == "M-strong" and m["seed_avg"]["score_avg"] == s["score_avg"] == m["rank_score"]
    assert s["tooltip"] == (
        f"Average of 5 seed estimates (seeds 1001–1005) of the campaign based on M-weak: SCORE {s['score_avg']:.1f} "
        "(per seed " + ", ".join(f"{v:.1f}" for v in s["seed_scores"]) + "); 2.4 of 3 passed on average "
        "(runs 3, 2, 2.8, 2, 2). Ranked #2, tier 1, by its 5-seed average. Board run: 3/3, SCORE 100.0.")
    assert m["seed_avg"]["tooltip"] == s["tooltip"] and m["seed_avg"]["anchor"] == "seed-average"
    md = v5_board.render_board(b)
    assert f'| **{s["score_avg"]:.1f}** [⑤](#seed-average "{s["tooltip"]}") | **2.4/3** [⑤](#seed-average "' in md
    assert ('<a id="seed-average"></a>⑤ = average of 5 seed estimates (seeds 1001–1005) of the model\'s setup; '
            "a model that has one is ranked by its 5-seed average, and its tier is computed on it.") in md
    assert "averaged over 5 seeds" in md and "ranked #2 (tier 1) by it; board run SCORE 100.0, 3/3." in md
    n = next(ln for ln in md.splitlines() if ln.startswith("| 1 |"))
    assert n.split(" | ")[6:8] == ["**87.5** (1 run)", "**2/3** (1 run)"]   # Model N: no campaign, its one run
    assert b["seed_avg_legend"].startswith("⑤ = average of 5 seed estimates")


def test_seed_average_mark_follows_k(tmp_path):
    """k = 3: the mark is ③ in the cells, the column heads and the legend; nothing hard-codes ⑤."""
    d = str(tmp_path)
    bd = board(tmp_path)
    e = _sr_entry(k=3, seeds=[7, 8, 9], repeats={"1_a_go": "PFP", "2_b": "P-F"})
    st = v5_board.solve_rate_stats(e)
    e["headline"] = {"e": v5_board._r1(st["e"]), "lo": v5_board._r1(st["lo"]), "hi": v5_board._r1(st["hi"]),
                     "pass_all": st["pass_all"], "pass_any": st["pass_any"]}
    bd["solve_rate"] = [e]
    b = v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    md = v5_board.render_board(b) + v5_board.render_solve_rate(b)
    assert "⑤" not in md and "[③](#seed-average" in md and "where it has one (③)" in md
    assert "③ = average of 3 seed estimates (seeds 7–9)" in md and "ranked by its 3-seed average" in md


def test_seed_average_refuses_disagreeing_fixed_units(tmp_path):
    """The fixed units' outcomes must give the entry's fixed counts; an unobserved fixed unit (an
    integrity exclusion) takes the sibling rows' agreed outcome, and siblings that disagree are refused."""
    d = str(tmp_path)
    bd = board(tmp_path)
    bd["solve_rate"] = [_sr_entry(fixed={"pass": 0, "fail": 1})]   # M-weak passed 1_a_py
    st = v5_board.solve_rate_stats(bd["solve_rate"][0])
    bd["solve_rate"][0]["headline"].update(e=v5_board._r1(st["e"]), lo=v5_board._r1(st["lo"]),
                                           hi=v5_board._r1(st["hi"]), pass_all=st["pass_all"],
                                           pass_any=st["pass_any"])
    with pytest.raises(ValueError, match="fixed counts"):
        v5_board.build(bd, base_dir=d, manifest=MANIFEST, weights=WEIGHTS)
    # an excluded 1_a_py on M-weak: its outcome comes from the sibling M-strong (a pass)
    rows = {"M-weak": ({"excluded": {"1_a_py": "integrity"}, "lost": {}},
                       [{"id": "1_a_py", "passed": False}, {"id": "1_a_go", "passed": False},
                        {"id": "2_b", "passed": False}]),
            "M-strong": ({"excluded": {}, "lost": {}},
                         [{"id": "1_a_py", "passed": True}, {"id": "1_a_go", "passed": True},
                          {"id": "2_b", "passed": True}])}
    got = v5_board.solve_rate_fixed_rows(_sr_entry(), rows)
    assert got[0] == {"id": "1_a_py", "passed": True, "fixed_from": "M-strong"}
    rows["M-other"] = ({"excluded": {}, "lost": {}}, [{"id": "1_a_py", "passed": False}])
    with pytest.raises(ValueError, match="disagree"):
        v5_board.solve_rate_fixed_rows(_sr_entry(), rows)


def test_md_title_is_safe_in_a_table_cell():
    t = v5_board._md_title('a "quoted" | piped\nline \\ end')
    assert t == 'a \\"quoted\\" \\| piped line \\\\ end'
    assert v5_board.seed_mark("⑤", 'x "y"') == '[⑤](#seed-average "x \\"y\\"")'


# The committed campaigns: avg SCORE ⑤, the per-seed SCOREs, avg passed, and the rank and tier it gives its model
# (keyed by the model's printed row, its board run).
COMMITTED_SEED_AVG = {
    "DS1214D-T2-H11-CACHE-V141": (91.5, [93.16, 86.88, 92.5, 93.72, 91.41], 64.2, 1, 1),
    "Q4-T2-H11": (76.1, [77.62, 74.76, 73.29, 78.62, 76.21], 53.9, 6, 2),
    "INK-T2-STOCK-H11": (72.5, [74.83, 71.07, 72.56, 71.79, 72.45], 51.2, 10, 3),
    "Q4Q8-T2": (71.3, [73.56, 71.7, 67.2, 70.37, 73.56], 52.2, 11, 3),
    "INK-T2-SC117-H11": (71.1, [67.28, 71.9, 67.28, 77.07, 71.9], 50.6, 12, 3),
    "Q38U-T2": (78.5, [78.74, 79.41, 77.4, 79.96, 77.1], 54.7, 8, 2),
    "Q4Q5S-T2": (79.2, [82.1, 79.38, 75.87, 81.04, 77.51], 54.8, 7, 2),
    "Q4Q5-T2": (77.0, [79.4, 73.68, 74.01, 78.6, 79.15], 55.1, 9, 2),
    "INK-T2": (69.8, [70.56, 68.92, 66.62, 69.48, 73.54], 49.2, 13, 3),
    "Q4ST-T2-H11": (69.6, [69.92, 68.59, 70.68, 71.59, 67.4], 48.3, 14, 3),
}


def test_committed_seed_averages():
    """Every committed campaign's seed average, reproduced from board.json and the result files
    independently of build(): the fixed units at the entry run's outcome (an excluded unit at its
    sibling rows' outcome: Q4-T2-H11's 122_gemm_blocked_a, INK-T2-STOCK-H11's 168_linearizability_kv_a,
    Q38U-T2-H11's three), the repeats per seed. Since 2026-12-27 the average is the model's rank estimate."""
    b = v5_board.build()
    rows = {x["ranked"]: x for x in b["solve_rate"] if x["solve_rate"]}
    assert set(rows) == set(COMMITTED_SEED_AVG)
    ranked = [r for r in b["best"] if not r["reference"]]
    for rid, (avg, seeds, e, rank, tier) in COMMITTED_SEED_AVG.items():
        x = rows[rid]
        s = x["solve_rate"]
        assert (s["score_avg"], s["seed_scores"], s["e"], x["rank"], x["tier"]) == (avg, seeds, e, rank, tier), rid
        assert ranked[rank - 1]["id"] == rid and ranked[rank - 1]["tier"] == tier
        assert [p["passed"] for p in s["per_seed"]] == pytest.approx(s["single_runs"])
        best = ranked[rank - 1]["seed_avg"]
        assert best["score_avg"] == avg and best["symbol"] == "⑤" and best["passed_avg"] == e
        assert best["tooltip"].startswith("Average of 5 seed estimates (seeds 1001–1005) of ")
        assert f"Ranked #{rank}, tier {tier}, by its 5-seed average" in best["tooltip"]
        assert best["tooltip"].endswith(f"Board run: {x['passed']}/71, SCORE {x['score']:.1f}.")
        assert ranked[rank - 1]["rank_basis"] == "seed_avg" and ranked[rank - 1]["rank_score"] == avg
        # the tie rule's mark: the two shipped defaults it lists first of their platform in their tier
        assert ("as the shipped default" in best["tooltip"]) == (rid in ("DS1214D-T2-H11-CACHE-V141", "Q4-T2-H11"))
    assert rows["Q38U-T2"]["solve_rate"]["fixed_from_siblings"] == {
        "36_black_scholes_f": "Q38U-T2", "159_ntt_convolution_d": "Q38U-T2", "188_gmm_em": "Q38U-T2"}
    assert rows["Q4-T2-H11"]["solve_rate"]["fixed_from_siblings"] == {"122_gemm_blocked_a": "Q4-T2-S1"}
    assert rows["Q4ST-T2-H11"]["solve_rate"]["fixed_from_siblings"] == {
        "123_nbody_e": "Q4ST-T2-S1", "159_ntt_convolution_b": "Q4ST-T2-S1"}
    # independent rebuild of every seed from the inputs
    bd, man = v5_board.load_board(), v5_board.load_manifest()
    ids = {r["id"]: r for r in bd["runs"]}
    for e in bd["solve_rate"]:
        num, scored = v5_board.score_rows(ids[e["run"]], man, v5_board.BOARD_DIR, v5_board.load_exclusions(),
                                          v5_board.load_overflow())
        x = next(x for x in b["solve_rate"] if x["solve_rate"] and x["solve_rate"]["run"] == e["run"])
        sib = x["solve_rate"]["fixed_from_siblings"]
        sib_pass = {u: next(t["passed"] for t in v5_board.score_rows(ids[run], man, v5_board.BOARD_DIR, {},
                                                                    v5_board.load_overflow())[1] if t["id"] == u)
                    for u, run in sib.items()}
        fixed_pass = {t["id"]: sib_pass.get(t["id"], t["passed"]) for t in scored if t["id"] not in e["repeats"]}
        assert sum(fixed_pass.values()) == e["fixed"]["pass"], e["run"]
        got, totals = [], []
        for r in range(e["k"]):
            seed_rows = []
            for t in scored:
                u = t["id"]
                if u in e["repeats"]:
                    c, xs = e["repeats"][u][r], e["repeats"][u]
                    p = (c == "P") if c != "-" else xs.count("P") / (xs.count("P") + xs.count("F"))
                else:
                    p = fixed_pass[u]
                seed_rows.append(dict(t, passed=p))
            # Recalculate both axes independently of the production scoring function.
            groups = {}
            for t in seed_rows:
                groups.setdefault(t.get("base_id") or t["id"], []).append(t)
            solve, lang = [], []
            for group in groups.values():
                weight = {"easy": 1, "medium": 1.5, "hard": 2}[group[0]["difficulty"]]
                q = [t["passed"] for t in group]
                solve.append((weight, 1 - math.prod(1 - p for p in q)))
                if len(q) > 1:
                    lang.append((weight, statistics.mean(q)))
            def weighted(axis):
                return sum(w * p for w, p in axis) / sum(w for w, _ in axis)
            got.append(round(75 * weighted(solve) + 25 * weighted(lang), 2))
            totals.append(sum(t["passed"] for t in seed_rows))
        assert e["k"] == 5
        st = x["solve_rate"]
        rates = [(letters.count("P") + .5) / (6 - letters.count("-")) for letters in e["repeats"].values()]
        floor = math.sqrt(sum(p * (1 - p) for p in rates))
        half = 2.132 * max(floor, statistics.stdev(totals)) / math.sqrt(5)
        center = statistics.mean(totals)
        assert st["lo"] == pytest.approx(max(e["fixed"]["pass"], center - half), abs=.05001)
        assert st["hi"] == pytest.approx(min(71 - e["fixed"]["fail"], center + half), abs=.05001)
        assert st["score_avg_exact"] == pytest.approx(statistics.mean(got))
        assert st["passed_avg"] == pytest.approx(center, abs=.05001)
        assert got == x["solve_rate"]["seed_scores"], e["run"]


def test_committed_docs_carry_the_seed_average():
    """HANDBOOK.md and docs/RESULTS.md: the legend with its anchor once per doc, every ⑤ of the generated
    blocks a link to it with a title (or a column head, or the legend), the averaged cells leading the
    best-run columns."""
    for rel in ("HANDBOOK.md", os.path.join("docs", "RESULTS.md")):
        with open(os.path.join(REPO, rel), encoding="utf-8") as f:
            text = f.read()
        assert text.count('<a id="seed-average"></a>') == 1, rel
        assert ('<a id="seed-average"></a>⑤ = average of 5 seed estimates (seeds 1001–1005) of the model\'s setup; '
                "a model that has one is ranked by its 5-seed average, and its tier is computed on it.") in text
        assert "| Rank SCORE | Rank passed | Passed (board run) | SCORE (board run) |" in text
        assert "the rank and tier still come from the model's board run" not in text
        text = "".join(re.findall(r"<!-- (v5-[a-z-]+):start -->(.*?)<!-- \1:end -->", text, re.S)[i][1]
                       for i in range(text.count(":start -->")))     # the generated blocks only
        marks = re.findall(r"⑤", text)
        heads = len(re.findall(r"Avg (?:SCORE|passed) ⑤", text)) + text.count("where it has one (⑤)")
        links = re.findall(r'\[⑤\]\(#seed-average "((?:[^"\\]|\\.)+)"\)', text)
        legends = text.count("⑤ = average of 5 seed estimates")
        assert len(marks) == heads + len(links) + legends, rel
        assert all("|" not in t.replace("\\|", "") for t in links)

def test_machine_order_uses_seed_mean_or_eligible_score_without_default_boost():
    b = v5_board.build()
    rows = b["machine_order"]
    assert len(rows) == len(b["solve_rate"]) == 14
    for platform, default_rank in [("spark-pair", 3), ("rtx5090", 4)]:
        group = [r for r in rows if r["platform"] == platform]
        assert [r["rank"] for r in group] == list(range(1, len(group) + 1))
        assert [r["rank"] for r in group if r["default"]] == [default_rank]
        assert all(a["score"] >= b["score"] for a, b in zip(group, group[1:]))
        for r in group:
            x = next(x for x in b["solve_rate"] if x["ranked"] == r["board_run"])
            s = x["solve_rate"]
            if s:
                assert r["score"] == pytest.approx(statistics.mean(s["seed_scores"]))
                assert r["score_range"][0] <= r["score"] <= r["score_range"][1]
            else:
                assert r["score"] == x["score"]
                assert r["score_range"] is None
    assert rows[0]["board_run"] == "DS-T2" and rows[0]["score"] == 94.91
    q5 = next(r for r in rows if r["board_run"] == "Q4Q5-T2")
    assert (q5["rank"], q5["setup"], q5["repeated"], q5["short"]) == (3, "Q4Q5-T2-H11", 21, 2)
    assert q5["score_range"] == [73.68, 79.4]
    assert "best run" not in v5_board.render_machine_order(b).lower()
