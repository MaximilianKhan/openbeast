#!/usr/bin/env python3
"""evals/v5_report.py: the tables of a v5 campaign report.

  - per arm: passes and SCORE as the board scores them, unit-hours, wall hits
  - an in-progress file is "N of M done" with no SCORE
  - deltas list the units gained and lost, by id, over units both arms ran
  - the output carries unit ids and verdicts only (it goes into docs/)
  - the committed DeepSeek board runs give the published ladder

Run: pytest tests/test_v5_report.py
"""

import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "evals"))

import v5_report  # noqa: E402

MANIFEST = {
    "1_a_py": {"base": "task-1", "lang": "python", "difficulty": "hard", "k": 2},
    "1_a_go": {"base": "task-1", "lang": "go", "difficulty": "hard", "k": 2},
    "2_b": {"base": "task-2", "lang": "python", "difficulty": "medium", "k": 1},
}
SECRET = "SECRET-VALIDATOR-DETAIL"


def row(uid, passed, secs=600.0, exit_code=0, turns=None):
    r = {"id": uid, "passed": passed, "role": "scored", "elapsed_seconds": secs,
         "tokens_completion": 100, "agent_exit_code": exit_code,
         "validation_output": "OK" if passed else f"FAIL: {SECRET}"}
    if turns is not None:
        r["iterations"] = turns
    return r


def write(d, name, tasks, cap=None):
    switches = {"thinking": "on"} | ({"turn_cap": cap} if cap else {})
    with open(os.path.join(d, name), "w") as f:
        json.dump({"timestamp": "2026-11-19T10:00:00", "suite_version": "v5",
                   "server": {"reasoning_budget": "16384"},
                   "harness": {"era": "era" + name[:2], "agent_switches": switches},
                   "tasks": tasks}, f)
    return name


def setup(tmp_path):
    d = str(tmp_path)
    board = {"runs": [
        {"id": "M-T", "model": "M", "config": "base", "campaign_arm": "camp T",
         "files": [write(d, "t.json", [row("1_a_py", True), row("1_a_go", False, 3600, -1),
                                       row("2_b", True, 3600, -1)])]},
        {"id": "M-T2", "model": "M", "config": "cap", "campaign_arm": "camp T2",
         "files": [write(d, "t2.json", [row("1_a_py", True), row("1_a_go", True, 3600, -1, 30),
                                        row("2_b", False, 1200)], cap=8192)]},
        {"id": "OTHER", "model": "N", "config": "x",
         "files": [write(d, "n.json", [row(u, False) for u in MANIFEST])]},
    ]}
    partial = os.path.join(d, "up.json")
    write(d, "up.json", [row("1_a_py", False, 300)])
    return board, partial


def build(tmp_path, **kw):
    board, partial = setup(tmp_path)
    return v5_report.build("M", [("UP", [partial])], board=board, base_dir=str(tmp_path),
                           manifest=MANIFEST, exclusions={}, context=("OTHER",),
                           pairs=["T:T2", "T2:UP", "T:NOPE"], **kw)


def test_an_unknown_explicit_pair_is_named(tmp_path):
    import pytest
    with pytest.raises(SystemExit, match="NOPE"):
        build(tmp_path, strict_pairs=True)


def test_arms_scores_and_process(tmp_path):
    r = build(tmp_path)
    arms = {a["label"]: a for a in r["arms"]}
    assert list(arms) == ["T", "T2", "UP"]               # campaign_arm's last word; extras last
    t, t2 = arms["T"], arms["T2"]
    assert (t["passed"], t2["passed"]) == (2, 2)
    assert t["complete"] and t2["complete"]
    assert t["unit_hours"] == round((600 + 3600 + 3600) / 3600, 2)
    assert (t["wall_hits"], t["wall_hit_passed"]) == (2, 1)
    assert t["wall_hit_turns"] is None                    # no turn counts on the rows
    assert t2["wall_hit_turns"] == [30, 30]
    assert t["turn_cap"] == 16384 and t2["turn_cap"] == 8192   # declared budget, else the switch
    assert [c["id"] for c in r["context"]] == ["OTHER"]


def test_in_progress_arm_has_no_score(tmp_path):
    r = build(tmp_path)
    up = r["arms"][-1]
    assert not up["complete"] and up["done"] == 1 and not up["on_board"]
    md = v5_report.render(r)
    assert "0 of 1 done (in progress)" in md
    line = next(x for x in md.splitlines() if x.startswith("| UP | UP |"))
    assert line.count("—") >= 3                           # SCORE, SOLVE, LANG withheld


def test_deltas_by_unit_over_common_units(tmp_path):
    r = build(tmp_path)
    d = {(x["base"], x["arm"]): x for x in r["deltas"]}
    assert set(d) == {("T", "T2"), ("T2", "UP")}          # a pair with a missing arm is skipped
    assert d[("T", "T2")]["gained"] == ["1_a_go"] and d[("T", "T2")]["lost"] == ["2_b"]
    assert d[("T", "T2")]["net"] == 0
    assert d[("T2", "UP")]["compared"] == 1 and d[("T2", "UP")]["lost"] == ["1_a_py"]
    assert r["differ"] == ["1_a_go", "1_a_py", "2_b"]


def test_render_carries_ids_and_verdicts_only(tmp_path):
    md = v5_report.render(build(tmp_path))
    assert SECRET not in md                               # never a validator's output
    assert "| 2_b | P | F | · |" in md


def test_published_deepseek_ladder():
    """The committed board: T 61, T2 65 (+4, no regressions), T_s1 61, T3 65."""
    r = v5_report.build(v5_report.PRESETS["ds1017"])
    arms = {a["label"]: a for a in r["arms"]}
    assert {k: arms[k]["passed"] for k in ("T", "T_s1", "T2", "T3")} == \
        {"T": 61, "T_s1": 61, "T2": 65, "T3": 65}
    assert round(arms["T2"]["score"], 1) == 94.9
    d = {(x["base"], x["arm"]): x for x in r["deltas"]}
    assert d[("T", "T2")]["lost"] == [] and len(d[("T", "T2")]["gained"]) == 4
    assert len(d[("T2", "T3")]["gained"]) == len(d[("T2", "T3")]["lost"]) == 3
    # every arm names its exact weights, and the filter keeps one quantization
    assert {a["weights"] for a in r["arms"]} == {"EXL3 2.9 bpw · Mia EAQ v1.1-v2 · stock"}
    assert "| T2 | DS-T2 | EXL3 2.9 bpw · Mia EAQ v1.1-v2 · stock | yes |" in v5_report.render(r)
    one = v5_report.build(v5_report.DS1017_MODEL, weights_id="dsv41f-mia-exl3-2.9bpw-eaq1.1-v2")
    assert [a["id"] for a in one["arms"]] == [a["id"] for a in r["arms"]]
    assert v5_report.build(v5_report.DS1017_MODEL, weights_id="some-other-quant")["arms"] == []
    # every arm carries its efficiency as median (IQR) of generated tok/s (v5_board.efficiency_stats)
    md = v5_report.render(r)
    assert arms["T2"]["efficiency"]["gen_tps"]["median"] == 32.577
    assert "| T2 | 4 | 65/65 | 33 (30–37)‡ | 14,591 (5,683–42,548) | 8.3 (2.7–22.5) | 7 |" in md
    # † when solved units recorded no usage, ‡ when wall-killed passes are in n (a lower bound)
    assert "| T | 4 | 55/61† | 34 (32–37)† | 9,637 (5,361–28,874) | 5.5 (2.5–14.5) | 0 |" in md
    assert "† T, DS-T: efficiency over 55/61 solved units; 6 solved units recorded no usage." in md
    assert ("‡ T2, DS-T2: 7 of the 65 measured solved units were wall-killed passes, counted to the "
            "last reply over the full wall time, so their tok/s is a lower bound.") in md
    assert "| Claude Opus 5.5: OPUS-REF | — | 0/71 | — |" in md
    assert "| Claude Opus 5.5: OPUS-REF | — | 0/71 | — | — | 2.8 (0.7–4.6) | 0 |" in md


def test_cross_model_pair_names_the_context_run_by_id(tmp_path):
    board, partial = setup(tmp_path)
    r = v5_report.build("M", [], board=board, base_dir=str(tmp_path), manifest=MANIFEST,
                        exclusions={}, context=("OTHER",), pairs=["OTHER:T2"])
    (d,) = r["deltas"]
    assert (d["base"], d["arm"]) == ("OTHER", "T2") and d["gained"] == ["1_a_go", "1_a_py"]
    assert r["differ"] == ["1_a_go", "2_b"]               # still over the model's own arms


def test_context_run_prints_its_weights_display_name(tmp_path):
    """Another model's run is printed by its weights entry's display name (exact
    variant and bpw), as the board prints it, so a regenerated block keeps it."""
    board, partial = setup(tmp_path)
    board["runs"][2]["weights_id"] = "n-pack"
    r = v5_report.build("M", [], board=board, base_dir=str(tmp_path), manifest=MANIFEST,
                        exclusions={}, context=("OTHER",), pairs=[],
                        weights={"n-pack": {"label": "pack", "display": "N-1017 (pack, 2.9 bpw)"}})
    md = v5_report.render(r)
    assert "| N-1017 (pack, 2.9 bpw): OTHER |" in md
    assert "| N: OTHER |" not in md


def test_published_hy4_against_deepseek():
    """HY4-T2 60/71 on DS-T2's harness9 tree: the board's cross-model pair."""
    r = v5_report.build("Hy4-flash (NVFP4)", context=("DS-T2",), pairs=["DS-T2:H_T2"])
    (h,) = [a for a in r["arms"] if a["id"] == "HY4-T2"]
    assert (h["passed"], round(h["score"], 1)) == (60, 83.4)
    (d,) = r["deltas"]
    assert (d["compared"], d["net"]) == (71, -5)


def test_published_hy4_ablation():
    """HY4-C 55/71 against HY4-T2 60/71 on one harness9 tree: T2's bundle +5 (7 gained, 2 lost)."""
    r = v5_report.build("Hy4-flash (NVFP4)", context=(), pairs=["H_C:H_T2"])
    assert {a["id"]: (a["passed"], round(a["score"], 1)) for a in r["arms"]} == {"HY4-T2": (60, 83.4), "HY4-T2-H11": (55, 79.9), "HY4-T2-W8": (60, 83.2), "HY4-T2-X2": (61, 87.4), "HY4-C": (55, 82.2)}
    (d,) = r["deltas"]
    assert (d["compared"], d["net"], len(d["gained"]), len(d["lost"])) == (71, 5, 7, 2)


def test_published_glm_up_control():
    """GLM-UP 56/71 (harness10): +5 over GLM-C on the board (3 of them C's exclusions),
    6 behind DS-UP on the same era and pair (0 gained)."""
    r = v5_report.build("GLM-5.3-Flash", context=("DS-UP",), pairs=["C:UP", "DS-UP:UP"])
    (u,) = [a for a in r["arms"] if a["id"] == "GLM-UP"]
    assert (u["passed"], round(u["score"], 1), u["era"]) == (56, 78.8, "9bcd5aa6030836d1")
    d = {(x["base"], x["arm"]): x for x in r["deltas"]}
    c = d[("C", "UP")]
    assert (c["net"], len(c["gained"]), c["lost"]) == (5, 7, ["163_bigint_divmod_a", "175_crdt_orset_rga"])
    assert {"122_gemm_blocked_b", "122_gemm_blocked_d", "122_gemm_blocked_e"} <= set(c["gained"])
    x = d[("DS-UP", "UP")]
    assert (x["compared"], x["net"], x["gained"]) == (71, -6, [])


def test_published_inkling_against_qwen38():
    """INK-T2 49/71 (SCORE 70.6 since the LANG fix of 2026-12-21; 76.5 before) on Q38U-T2's harness9 tree, one stream, the same rig container:
    below it on SCORE since the LANG fix (above it before), -3 on the board's view (Q38U-T2's excluded passes count as its fails; -4 before
    the 2026-11-25 rescan excluded 123_nbody_b, DECISIONS-2026-11-25 section 5)."""
    r = v5_report.build("Inkling 2 Mini Derisked (Basalt NVFP4-MX8)", context=("Q38U-T2",), pairs=["Q38U-T2:I_T2"])
    (i,) = [a for a in r["arms"] if a["id"] == "INK-T2"]
    assert (i["passed"], round(i["score"], 1), i["era"], i["turn_cap"]) == (49, 70.6, "036638ddd68698ce", 8192)
    assert (i["wall_hits"], i["lost"], i["excluded"]) == (0, {}, [])
    (d,) = r["deltas"]
    assert (d["compared"], d["net"]) == (68, -3)
    assert sorted(d["gained"]) == ["122_gemm_blocked_b", "123_nbody_b", "124_rkf45", "126_hmac_scratch"]
    assert len(d["lost"]) == 7 and "163_bigint_divmod_a" in d["lost"]


def test_published_inkling_seed_and_stock():
    """I_T2_s1 (seed 1) and I_T2_stock (Basalt's stock pack), 2026-11-24: the seed flipped 2 units, both
    gains; the stock pack against Derisked +4 (5 gained, 1 lost), and +1 over Q38U-T2 on the board's view
    (level before the 2026-11-25 rescan)."""
    r = v5_report.build("Inkling 2 Mini Derisked (Basalt NVFP4-MX8)", context=("INK-T2-STOCK", "Q38U-T2"),
                        pairs=["I_T2:I_T2_s1", "I_T2:INK-T2-STOCK", "I_T2_s1:INK-T2-STOCK", "Q38U-T2:INK-T2-STOCK"])
    (s1,) = [a for a in r["arms"] if a["id"] == "INK-T2-S1"]
    assert (s1["passed"], round(s1["score"], 1), s1["era"], s1["wall_hits"], s1["lost"]) == (
        51, 71.9, "036638ddd68698ce", 0, {})
    d = {(x["base"], x["arm"]): x for x in r["deltas"]}
    seed = d[("I_T2", "I_T2_s1")]
    assert (seed["compared"], seed["net"], sorted(seed["gained"]), seed["lost"]) == (
        71, 2, ["122_gemm_blocked_e", "158_karatsuba_bytes_c"], [])
    st = d[("I_T2", "INK-T2-STOCK")]
    assert (st["compared"], st["net"], len(st["gained"]), st["lost"]) == (71, 4, 5, ["178_codebase_qa"])
    assert d[("I_T2_s1", "INK-T2-STOCK")]["net"] == 2
    q = d[("Q38U-T2", "INK-T2-STOCK")]
    assert (q["compared"], q["net"], len(q["gained"]), len(q["lost"])) == (68, 1, 5, 4)   # level before the rescan


def test_published_sc117_against_stock_and_derisked():
    """I_T2_sc117 (SC117's abliterated pack, INK-T2-STOCK's arm exactly), 2026-11-25: 51/71, SCORE 72.5 (75.3 before the LANG fix);
    -2 against the stock pack (1 gained, 3 lost), +2 against Derisked (3 gained, 1 lost)."""
    r = v5_report.build("Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8)", context=("INK-T2-STOCK", "INK-T2"),
                        pairs=["INK-T2-STOCK:I_T2_sc117", "INK-T2:I_T2_sc117"])
    (a,) = [x for x in r["arms"] if x["id"] == "INK-T2-SC117"]
    assert (a["passed"], round(a["score"], 1), a["era"], a["turn_cap"], a["wall_hits"], a["lost"], a["excluded"]) == (
        51, 72.5, "036638ddd68698ce", 8192, 0, {}, [])
    d = {(x["base"], x["arm"]): x for x in r["deltas"]}
    st = d[("INK-T2-STOCK", "I_T2_sc117")]
    assert (st["compared"], st["net"], st["gained"], sorted(st["lost"])) == (
        71, -2, ["178_codebase_qa"], ["163_bigint_divmod_c", "175_crdt_orset_rga", "196_polyphase_resampler"])
    dr = d[("INK-T2", "I_T2_sc117")]
    assert (dr["compared"], dr["net"], len(dr["gained"]), dr["lost"]) == (71, 2, 3, ["175_crdt_orset_rga"])


def test_cli_runs_and_writes_nothing():
    before = subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True).stdout
    out = subprocess.run([sys.executable, os.path.join(REPO, "evals", "v5_report.py")],
                         capture_output=True, text=True, check=True).stdout
    assert out.startswith("<!-- generated by evals/v5_report.py")
    after = subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True).stdout
    assert before == after


def test_write_splices_only_the_block(tmp_path):
    doc = tmp_path / "r.md"
    doc.write_text("head\n<!-- v5-report:start -->\nold\n<!-- v5-report:end -->\ntail\n")
    assert v5_report.write_block(str(doc), "NEW") == 0
    assert doc.read_text() == "head\n<!-- v5-report:start -->\nNEW\n<!-- v5-report:end -->\ntail\n"
    bare = tmp_path / "bare.md"
    bare.write_text("no block\n")
    assert v5_report.write_block(str(bare), "NEW") == 1
    assert bare.read_text() == "no block\n"


def test_a_bare_run_reports_the_spark_pair_default():
    """Review U031-13: the default was DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ
    v1.1-v2, 2.9 bpw), the rollback since 2026-12-20; a bare run now reports
    the model of board.json's spark-pair default, and the 1017 campaign's pairs
    come only with that model (--preset ds1017)."""
    import v5_board
    board = v5_board.load_board()
    runs = {r["id"]: r for r in board["runs"]}
    want = next(runs[d["run"]]["model"] for d in board["defaults"] if d["platform"] == "spark-pair")
    assert v5_report.default_model(board) == want != v5_report.DS1017_MODEL
    assert "DERISKED" in want
    r = v5_report.build()
    assert r["model"] == want and r["arms"] and r["deltas"] == []
    import pytest
    with pytest.raises(SystemExit, match="pass --model"):
        v5_report.default_model({"runs": [], "defaults": []})


def test_preset_and_model_disagree_is_an_error():
    p = subprocess.run([sys.executable, os.path.join(REPO, "evals", "v5_report.py"),
                        "--preset", "ds1017", "--model", "GLM-5.3-Flash"], capture_output=True, text=True)
    assert p.returncode == 2 and "drop --model" in p.stderr


def test_an_arm_with_no_unit_done_prints_a_dash(tmp_path):
    """Review U031-14: the time table's mean cell read 'None'."""
    board, _ = setup(tmp_path)
    empty = os.path.join(str(tmp_path), "e.json")
    write(str(tmp_path), "e.json", [row("9_not_in_suite", False)])
    r = v5_report.build("M", [("E", [empty])], board=board, base_dir=str(tmp_path),
                        manifest=MANIFEST, exclusions={}, context=(), pairs=[])
    md = v5_report.render(r)
    line = next(x for x in md.splitlines() if x.startswith("| E | 0 |"))
    assert "None" not in line and "| — |" in line


# --- the committed report blocks (review U026-1, U026-22, U027-6) ---------------------

import glob  # noqa: E402

import pytest  # noqa: E402

REPORTS_WITH_BLOCK = sorted(
    os.path.relpath(p, REPO) for p in glob.glob(os.path.join(REPO, "docs", "reports", "*.md"))
    if "<!-- v5-report:start -->" in open(p, encoding="utf-8").read().splitlines())


def test_the_reports_with_a_block_are_found():
    assert len(REPORTS_WITH_BLOCK) >= 7
    assert "docs/reports/V5_DEEPSEEK_CAMPAIGN-2026-11-20.md" in REPORTS_WITH_BLOCK


@pytest.mark.parametrize("doc", REPORTS_WITH_BLOCK)
def test_every_committed_report_block_is_current(doc):
    """Each report's generated block is what its own documented --write command
    prints from the committed board now; a scoring change that moves a SCORE
    must regenerate the blocks with it (docs/reports/README.md)."""
    fresh, msg = v5_report.check_doc(os.path.join(REPO, doc))
    assert fresh, msg


def test_the_header_names_the_exact_variant():
    """U026-22: the board keys 1017 runs by the short model name; the header prints
    the weights entry's display name (variant, quant and bpw), as the tables do."""
    r = v5_report.build(v5_report.PRESETS["ds1017"])
    assert r["model"] == v5_report.DS1017_MODEL
    first = v5_report.render(r).splitlines()[0]
    assert first == ("<!-- generated by evals/v5_report.py for DeepSeek-V4.1-Flash-1017 "
                     "(Mia EXL3 EAQ v1.1-v2, 2.9 bpw): do not hand-edit -->")


def test_header_falls_back_to_the_model_key_when_arms_differ(tmp_path):
    board, _ = setup(tmp_path)
    board["runs"][0]["weights_id"] = "a"
    board["runs"][1]["weights_id"] = "b"
    w = {"a": {"label": "a", "display": "M (a)"}, "b": {"label": "b", "display": "M (b)"}}
    r = v5_report.build("M", [], board=board, base_dir=str(tmp_path), manifest=MANIFEST,
                        exclusions={}, context=(), pairs=[], weights=w)
    assert r["display"] == "M"
    board["runs"][1]["weights_id"] = "a"
    r = v5_report.build("M", [], board=board, base_dir=str(tmp_path), manifest=MANIFEST,
                        exclusions={}, context=(), pairs=[], weights=w)
    assert r["display"] == "M (a)"


def _doc(tmp_path, body):
    d = tmp_path / "docs" / "reports"
    d.mkdir(parents=True)
    p = d / "R-2026-01-01.md"
    p.write_text(body)
    return p


def test_documented_command_is_the_last_write_of_this_doc(tmp_path, monkeypatch):
    monkeypatch.setattr(v5_report, "REPO_DIR", str(tmp_path))
    p = _doc(tmp_path, """```bash
python3 evals/v5_report.py --model "Old" --write docs/reports/R-2026-01-01.md
python3 evals/v5_report.py --model "Hy4-flash (NVFP4)" \\
    --context OPUS-REF --pair H_C:H_T2 \\
    --write docs/reports/R-2026-01-01.md   # the current one
python3 evals/v5_report.py --model "Other" --write docs/reports/OTHER.md
```
""")
    assert v5_report.documented_command(str(p)) == [
        "--model", "Hy4-flash (NVFP4)", "--context", "OPUS-REF", "--pair", "H_C:H_T2"]
    q = tmp_path / "docs" / "reports" / "none.md"
    q.write_text("python3 evals/v5_report.py --model X\n")
    assert v5_report.documented_command(str(q)) is None
    fresh, msg = v5_report.check_doc(str(q))
    assert not fresh and "--write" in msg


def test_check_flags_a_stale_block_and_passes_after_write(tmp_path, monkeypatch):
    monkeypatch.setattr(v5_report, "REPO_DIR", str(tmp_path))
    p = _doc(tmp_path, """python3 evals/v5_report.py --model "Hy4-flash (NVFP4)" --context OPUS-REF --pair H_C:H_T2 --write docs/reports/R-2026-01-01.md

prose stays
<!-- v5-report:start -->
stale
<!-- v5-report:end -->
tail
""")
    fresh, msg = v5_report.check_doc(str(p))
    assert not fresh and "stale" in msg and "--write docs/reports/R-2026-01-01.md" in msg
    r = v5_report.build("Hy4-flash (NVFP4)", context=("OPUS-REF",), pairs=["H_C:H_T2"])
    assert v5_report.write_block(str(p), v5_report.render(r)) == 0
    assert v5_report.check_doc(str(p))[0]
    text = p.read_text()
    assert "prose stays" in text and text.endswith("<!-- v5-report:end -->\ntail\n")


def test_check_takes_no_other_option():
    doc = os.path.join(REPO, REPORTS_WITH_BLOCK[0])
    p = subprocess.run([sys.executable, os.path.join(REPO, "evals", "v5_report.py"),
                        "--check", doc, "--model", "GLM-5.3-Flash"], capture_output=True, text=True)
    assert p.returncode == 2 and "--check takes no other option" in p.stderr
    ok = subprocess.run([sys.executable, os.path.join(REPO, "evals", "v5_report.py"), "--check",
                         *[os.path.join(REPO, d) for d in REPORTS_WITH_BLOCK]],
                        capture_output=True, text=True, cwd="/")
    assert ok.returncode == 0, ok.stderr
