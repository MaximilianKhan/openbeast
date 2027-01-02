"""evals/ablation.py — the paired-arm delta math (brief §5.2-§5.4).

Pinned: the exact McNemar p, the MDE table the brief computed (so the
`within_churn` flag means what the brief says), row validity (infra rows
never enter a pair), the Horvitz-Thompson regression estimate for a
stratified L2, sharing, pack strata, the cost-to-fix sign test, scores on
measured units, the provenance guard, and the pooled cross-model test.
"""

import json
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))

import ablation as A  # noqa: E402


# --- exact tests ---------------------------------------------------------------

def test_mcnemar_exact_values():
    assert A.mcnemar_p(0, 0) == 1.0
    assert A.mcnemar_p(10, 2) == pytest.approx(2 * 79 / 4096)          # 0.0386
    assert A.mcnemar_p(2, 10) == A.mcnemar_p(10, 2)                    # two-sided
    assert A.mcnemar_p(9, 2) == pytest.approx(2 * 67 / 2048)           # 0.0654
    assert A.mcnemar_p(26, 2) < 1e-5                                   # Tier-3 pooled
    assert A.mcnemar_p(5, 5) == 1.0


@pytest.mark.parametrize("n,q,r,want", [
    (15, 0.30, 1, 7.5),      # zig scored
    (15, 0.30, 2, 4.25),
    (15, 0.30, 4, 3.0),
    (60, 0.12, 1, 9.0),      # go+c+cpp+rust
    (60, 0.12, 2, 5.25),
    (75, 0.15, 1, 11.0),     # all compiled
    (75, 0.15, 2, 6.25),
])
def test_mde_reproduces_the_brief_table(n, q, r, want):
    assert A.mde(n, q, r) == want


def test_mde_with_probes_is_about_8_5():
    assert 8.0 <= A.mde(22, 0.30, 1) <= 9.0


# --- fixtures ------------------------------------------------------------------

def _row(uid, passed, lang="zig", **kw):
    r = {"id": uid, "passed": passed, "language": lang, "agent_exit_code": 0,
         "tokens_completion": 1000, "iterations": 5, "difficulty": "hard",
         "base_id": uid.rsplit("_", 1)[0], "variant_count": 6}
    r.update(kw)
    return r


def _results(rows, arm, **harness):
    return {"model_slug": "m", "suite_version": "v5", "tasks": rows,
            "inference_engine": {"build": 1},
            "harness": {"arm": arm, "arm_label": arm, "era": "e1", "pair_id": "p1",
                        **harness}}


# --- validity + contrasts ----------------------------------------------------------

def test_infra_rows_never_enter_a_pair():
    a = _results([_row("u1_f", False), _row("u2_f", False), _row("u3_f", True),
                  _row("u4_f", False)], "L0")
    b = _results([_row("u1_f", True),
                  _row("u2_f", False, reason="server_error"),
                  _row("u3_f", False, agent_exit_code=-9),
                  _row("u4_f", False, tokens_completion=0)], "L1")
    pairs, dropped, _ = A.pair(a, b)
    assert [p[0] for p in pairs] == ["u1_f"]
    assert dict(dropped) == {"u2_f": "server_error", "u3_f": "signal_death",
                             "u4_f": "no_output_fast"}


# Review U029-8: one validity rule. Every row campaign.infra_reason (the
# campaign report, and the board through v5_board.infra_reason) calls a
# verdict is a verdict in a pair, and every row it loses is dropped; ablation
# adds only the pairing's own reasons.
_VALIDITY_FIXTURES = [
    {},
    {"passed": True},
    {"reason": "server_error"},
    {"reason": "server_error", "passed": True},
    {"reason": "budget_skip"},
    {"reason": "context_overflow", "api_errors": 9},
    {"agent_exit_code": -9},
    {"agent_exit_code": -15, "passed": True},
    {"agent_exit_code": -1, "tokens_completion": 0, "elapsed_seconds": 3600},
    {"tokens_completion": 0, "elapsed_seconds": 0.4},
    {"tokens_completion": 0, "elapsed_seconds": 40},
    {"tokens_completion": 0, "elapsed_seconds": 40, "from_cache": True},
    {"api_errors": 3}, {"api_errors": 3, "api_errors_tail": 0},
    {"api_errors": 3, "api_errors_tail": 2},
    {"validation_output": "Could not find platform independent libraries <prefix>"},
    {"validation_output": "fork: retry: Resource temporarily unavailable"},
]


@pytest.mark.parametrize("kw", _VALIDITY_FIXTURES)
def test_pair_validity_is_campaigns_rule(kw):
    import campaign
    kw = dict(kw)
    passed = kw.pop("passed", False)
    row = _row("u", passed, elapsed_seconds=30)
    row.update(kw)
    assert A.invalid_reason(row) == campaign.infra_reason(row)


def test_pairing_reasons_are_added_on_top_of_campaigns_rule():
    import campaign
    assert A.invalid_reason(None) == "missing"
    for why in ("not_in_arm", "contaminated", "excluded", "voided"):
        row = _row("u", True, reason=why)
        assert campaign.infra_reason(row) is None and A.invalid_reason(row) == why
    assert A.INVALID_REASONS == campaign.INFRA_REASONS | A.PAIR_REASONS


def test_a_zero_token_fail_that_ran_and_an_eagain_validator_are_verdicts():
    # The rules ablation once had alone: both are counted fails on the board
    # and in the campaign report, so they are counted fails in a pair too.
    assert A.invalid_reason(_row("u", False, tokens_completion=0, elapsed_seconds=40)) is None
    assert A.invalid_reason(_row("u", False, tokens_completion=0, elapsed_seconds=1)) \
        == "no_output_fast"
    eagain = "thread constructor failed: Resource temporarily unavailable"
    assert A.invalid_reason(_row("u", False, validation_output=eagain)) is None
    assert A.invalid_reason(_row("u", False, reason="env_error",
                                 validation_output=eagain)) == "env_error"


def test_every_scoring_infra_reason_is_invalid_in_pairs():
    # The board drops a run on any INFRA_REASONS row (scoring.py); a pair must
    # never count such a row as a model fail (review 2026-11-24).
    import scoring
    assert scoring.INFRA_REASONS <= A.INVALID_REASONS
    assert A.invalid_reason(_row("u", False, reason="served_model_changed")) == "served_model_changed"


def test_recovered_api_errors_leave_a_verdict():
    # Review 1118 (run_eval, campaign.py, the board): only API errors that
    # ENDED the run lose the unit. A row from before api_errors_tail keeps the
    # old any-error rule.
    assert A.invalid_reason(_row("u", False, api_errors=3, api_errors_tail=0)) is None
    assert A.invalid_reason(_row("u", False, api_errors=3, api_errors_tail=2)) == "server_error"
    assert A.invalid_reason(_row("u", False, api_errors=3)) == "server_error"
    assert A.invalid_reason(_row("u", True, api_errors=3)) is None


def test_a_validator_whose_interpreter_did_not_start_is_not_a_verdict():
    out = "Could not find platform independent libraries <prefix>"
    assert A.invalid_reason(_row("u", False, validation_output=out)) == "interpreter_startup"
    assert A.invalid_reason(_row("u", True, validation_output=out)) is None
    import campaign
    assert campaign.infra_reason(_row("u", False, validation_output=out)) == "interpreter_startup"


def test_a_wall_timeout_is_a_verdict_not_an_infra_row():
    assert A.invalid_reason(_row("u", False, agent_exit_code=-1, tokens_completion=0,
                                 elapsed_seconds=3600)) is None


def test_contrast_counts_rescues_and_regressions_and_flags_churn():
    a_rows = [_row(f"u{i}_f", i < 5) for i in range(15)]        # 5/15 pass
    b_rows = [_row(f"u{i}_f", i < 10) for i in range(15)]       # 10/15: +5, 0 lost
    rep = A.report(_results(a_rows, "L0"), _results(b_rows, "L1"))
    zig = next(r for r in rep["contrasts"] if r["contrast"] == "zig")
    assert (zig["n"], zig["a_pass"], zig["b_pass"], zig["b"], zig["c"], zig["net"]) == \
        (15, 5, 10, 5, 0, 5)
    assert zig["p"] == pytest.approx(2 / 32)
    assert zig["mde"] == 7.5 and zig["within_churn"] is True
    assert zig["rescued"] == [f"u{i}_f" for i in range(5, 10)]
    # +9 on 15 is outside the churn floor
    b2 = [_row(f"u{i}_f", i < 14) for i in range(15)]
    z2 = next(r for r in A.report(_results(a_rows, "L0"), _results(b2, "L1"))["contrasts"]
              if r["contrast"] == "zig")
    assert z2["net"] == 9 and z2["within_churn"] is False and z2["p"] < 0.01


def test_pack_strata_are_reported_separately():
    a = [_row("163_x_f", False, stratum="heldout"), _row("159_y_f", False, stratum="insample"),
         _row("31_p_f", False, stratum="insample", role="probe")]
    b = [_row("163_x_f", True, stratum="heldout"), _row("159_y_f", True, stratum="insample"),
         _row("31_p_f", False, stratum="insample", role="probe")]
    rep = A.report(_results(a, "L0"), _results(b, "L1"))
    by = {r["contrast"]: r for r in rep["contrasts"]}
    assert (by["zig:heldout"]["n"], by["zig:heldout"]["b"]) == (1, 1)
    assert (by["zig:insample"]["n"], by["zig:insample"]["b"]) == (2, 1)


def test_shared_rows_are_concordant_and_skip_cost_to_fix():
    a = [_row("u1_a", True, lang="python")]
    b = [_row("u1_a", True, lang="python", shared_from="L0")]
    rep = A.report(_results(a, "L0"), _results(b, "L2"))
    py = next(r for r in rep["contrasts"] if r["contrast"] == "python")
    assert (py["b"], py["c"]) == (0, 0)
    assert rep["cost_to_fix"]["both_passed_measured"] == 0


def test_cost_to_fix_sign_test():
    a = [_row(f"u{i}_f", True, tokens_completion=5000, iterations=10) for i in range(8)]
    b = [_row(f"u{i}_f", True, tokens_completion=1000, iterations=4) for i in range(8)]
    ctf = A.report(_results(a, "L0"), _results(b, "L1"))["cost_to_fix"]
    assert ctf["tokens_completion"]["fewer_in_b"] == 8
    assert ctf["tokens_completion"]["median_delta"] == -4000
    assert ctf["tokens_completion"]["p"] == pytest.approx(2 / 256)
    # unrecorded tokens (wall timeout) never enter the statistic as a 0
    a[0]["agent_exit_code"] = -1
    ctf = A.report(_results(a, "L0"), _results(b, "L1"))["cost_to_fix"]
    assert ctf["tokens_completion"]["n"] == 7


# --- stratified L2: Horvitz-Thompson regressions -------------------------------

def test_stratified_c_is_horvitz_thompson():
    """L0: 6 fails + 12 passes. L2 reruns all 6 fails (4 rescued) and a
    third of the passes (4 of 12; 1 regressed). b = 4 exactly; each sampled
    regression stands for 1/pi = 3 regressions in the population."""
    f = 1 / 3
    a = [_row(f"f{i}_f", False) for i in range(6)] + [_row(f"p{i}_f", True) for i in range(12)]
    b = [_row(f"f{i}_f", i < 4) for i in range(6)]
    b += [_row(f"p{i}_f", i != 0) for i in range(4)]                       # p0 regressed
    b += [_row(f"p{i}_f", False, reason="not_in_arm") for i in range(4, 12)]
    pi = {f"f{i}_f": 1.0 for i in range(6)}
    pi.update({f"p{i}_f": f for i in range(4)})
    rep = A.report(_results(a, "L0"),
                   _results(b, "L2", arm_meta={"stratified": True, "pi": pi}))
    z = next(r for r in rep["contrasts"] if r["contrast"] == "zig")
    assert z["p_label"] == "stratified"
    assert (z["n"], z["sampled"], z["unsampled"]) == (18, 10, 8)
    assert z["b"] == 4 and z["c"] == 1
    assert z["c_hat"] == pytest.approx(3.0)
    assert z["c_hat_se"] == pytest.approx(math.sqrt((1 - f) / f ** 2), abs=0.01)
    assert z["net"] == pytest.approx(1.0)
    assert z["p"] == A.mcnemar_p(4, 3)
    assert not rep["dropped"]                     # unsampled is not "invalid"
    # U029-3: B's scores are on every L0 fail and a third of the passes.
    assert rep["b"]["scores"]["stratified"] is True
    assert "stratified" not in rep["a"]["scores"]
    assert rep["delta_provenance"] is None
    text = A.render(rep)
    assert "(stratified sample, not comparable with A)" in text
    assert "no delta (stratified)" in text


def test_pool_refuses_a_stratified_arm(tmp_path, capsys):
    """U029-2: raw c of a stratified B undercounts regressions by ~1/pi."""
    a = _results([_row("f0_f", False), _row("p0_f", True), _row("p1_f", True)], "L0")
    b = _results([_row("f0_f", True), _row("p0_f", False),
                  _row("p1_f", False, reason="not_in_arm")], "L2",
                 arm_meta={"stratified": True, "pi": {"f0_f": 1.0, "p0_f": 0.5}})
    with pytest.raises(ValueError, match="--pool needs full arms"):
        A.pool([(a, b)])
    pa, pb = tmp_path / "a.json", tmp_path / "b.json"
    pa.write_text(json.dumps(a))
    pb.write_text(json.dumps(b))
    with pytest.raises(SystemExit):
        A.main(["--pool", str(pa), str(pb)])
    assert "--pool needs full arms" in capsys.readouterr().err


def test_stratified_unsampled_counts_only_the_arm_population():
    """A unit that was never a candidate of the stratified draw (the manifest
    gives it no L2, or a later cut removed its language or the probes) is not
    'unsampled': it must not add to n or appear as a measured contrast."""
    a = [_row("f0_f", False), _row("p0_f", True), _row("p1_f", True),
         _row("r0_e", True, lang="rust"), _row("r1_e", True, lang="rust"),
         _row("pr_f", True, role="probe")]
    b = [_row("f0_f", True), _row("p0_f", True),
         _row("p1_f", False, reason="not_in_arm"),
         _row("r0_e", False, lang="rust", reason="not_in_arm"),
         _row("r1_e", False, lang="rust", reason="not_in_arm"),
         _row("pr_f", False, role="probe", reason="not_in_arm")]
    pi = {"f0_f": 1.0, "p0_f": 0.5}
    # fallback for a file without a recorded population: the recorded cuts
    meta = {"stratified": True, "pi": pi, "cuts": ["stratified_l2", "drop_probes_l2",
                                                    "drop_rust_l2"]}
    pairs, dropped, uns = A.pair(_results(a, "L0"), _results(b, "L2", arm_meta=meta))
    assert [u for u, _ in uns] == ["p1_f"]
    assert dict(dropped) == {"r0_e": "not_in_arm", "r1_e": "not_in_arm", "pr_f": "not_in_arm"}
    rep = A.report(_results(a, "L0"), _results(b, "L2", arm_meta=meta))
    by = {r["contrast"]: r for r in rep["contrasts"]}
    assert "rust" not in by
    assert (by["zig"]["n"], by["zig"]["sampled"], by["zig"]["unsampled"]) == (3, 2, 1)
    # a recorded population decides alone
    meta2 = {"stratified": True, "pi": pi, "cuts": [],
             "population": ["f0_f", "p0_f", "p1_f", "r0_e"]}
    _p, dropped, uns = A.pair(_results(a, "L0"), _results(b, "L2", arm_meta=meta2))
    assert [u for u, _ in uns] == ["p1_f", "r0_e"]
    assert sorted(u for u, _ in dropped) == ["pr_f", "r1_e"]


def test_stratified_fallback_drops_units_the_manifest_gives_no_l2():
    arms = A._manifest_arms("v5")
    l0_only = sorted(u for u, x in arms.items() if "L2" not in x)
    in_l2 = sorted(u for u, x in arms.items() if "L2" in x)
    if not (l0_only and len(in_l2) >= 2):
        pytest.skip("v5 manifest has no L0-only unit")
    ids = [in_l2[0], in_l2[1], l0_only[0]]
    a = [_row(u, True, lang="python") for u in ids]
    b = [_row(ids[0], True, lang="python")] + \
        [_row(u, False, lang="python", reason="not_in_arm") for u in ids[1:]]
    meta = {"stratified": True, "pi": {ids[0]: 0.5}, "cuts": ["stratified_l2"]}
    _p, dropped, uns = A.pair(_results(a, "L0"), _results(b, "L2", arm_meta=meta))
    assert [u for u, _ in uns] == [ids[1]]
    assert dropped == [(ids[2], "not_in_arm")]


def test_unstratified_not_in_arm_rows_are_dropped_not_counted():
    a = [_row("u1_f", True), _row("u2_f", True)]
    b = [_row("u1_f", True), _row("u2_f", False, reason="not_in_arm")]
    pairs, dropped, uns = A.pair(_results(a, "L0"), _results(b, "L2"))
    assert [p[0] for p in pairs] == ["u1_f"] and dropped == [("u2_f", "not_in_arm")] and not uns


# --- scores, provenance, exposure, pool --------------------------------------------

def test_scores_on_measured_units_only():
    rows = [_row("b1_a", True, lang="python", variant_count=2), _row("b1_f", False, variant_count=2),
            _row("s1", True, lang="python", variant_count=1, base_id=None),
            _row("p_f", False, role="probe"), _row("z_f", False, reason="budget_skip")]
    s = A.arm_scores(_results(rows, "L0"))
    assert s["n"] == 3                            # probe + budget skip excluded
    assert s["solve"] == 100.0 and s["lang"] == 50.0      # LANG over the k>1 base only


def test_provenance_guard(tmp_path, capsys):
    a = _results([_row("u1_f", True)], "L0")
    b = _results([_row("u1_f", True)], "L1", era="e2")
    assert A.provenance_mismatches(a, b) == ["harness.era: 'e1' vs 'e2'"]
    pa, pb = tmp_path / "a.json", tmp_path / "b.json"
    pa.write_text(json.dumps(a))
    pb.write_text(json.dumps(b))
    assert A.main([str(pa), str(pb)]) == 1
    assert "NOT A CLEAN PAIR" in capsys.readouterr().out
    assert A.main([str(pa), str(pb), "--force"]) == 0


def test_exposure_rate():
    rows = [_row("u1_f", True), _row("u2_f", False), _row("u3_a", True, lang="python",
                                                           shared_from="L0")]
    b = _results(rows, "L2", diag_scope=["zig", "go"],
                 diag_exposure={"units_exposed": 1, "units_hint_fired": 1,
                                "units_card_fired": 0})
    e = A.exposure(b)
    assert e == {"units_exposed": 1, "units_run_in_scope": 2, "rate": 0.5,
                 "units_hint_fired": 1, "units_card_fired": 0}


def test_pooled_sign_test_across_models():
    def pr(b_n, c_n, model):
        a = [_row(f"u{i}_f", False) for i in range(b_n)] + \
            [_row(f"v{i}_f", True) for i in range(c_n)]
        b = [_row(f"u{i}_f", True) for i in range(b_n)] + \
            [_row(f"v{i}_f", False) for i in range(c_n)]
        ra, rb = _results(a, "L0"), _results(b, "L1")
        ra["model_slug"] = rb["model_slug"] = model
        return ra, rb
    res = A.pool([pr(5, 1, "m1"), pr(4, 0, "m2"), pr(3, 1, "m3")])
    assert (res["b"], res["c"], res["net"]) == (12, 2, 10)
    assert res["p"] == A.mcnemar_p(12, 2) and res["p"] < 0.05
    assert [s["model"] for s in res["strata"]] == ["m1", "m2", "m3"]
    # each model alone is within its churn floor; the pool is not
    assert all(A.mcnemar_p(s["b"], s["c"]) > 0.05 for s in res["strata"])


def test_profile_mode_reads_the_three_arms(tmp_path, capsys):
    paths = {}
    for arm, passed in (("L0", 3), ("L1", 6), ("L2", 7)):
        rows = [_row(f"u{i}_f", i < passed) for i in range(10)]
        p = tmp_path / f"{arm}.json"
        p.write_text(json.dumps(_results(rows, arm)))
        paths[arm] = str(p)
    st = tmp_path / "profile.json"
    st.write_text(json.dumps({"results": paths}))
    out = tmp_path / "rep.json"
    assert A.main(["--profile", str(st), "--json", str(out)]) == 0
    reps = json.loads(out.read_text())
    assert [(r["a"]["file_arm"], r["b"]["file_arm"]) for r in reps] == \
        [("L0", "L1"), ("L1", "L2"), ("L0", "L2")]


# --- integrity exclusions (evals/boards/v5/exclusions.json) -------------------------

def test_board_exclusions_drop_the_unit_as_contaminated():
    board = {"runs": [{"id": "R-L0", "files": ["eval-m-L0-1.json"]}]}
    excl = {"exclusions": [
        {"unit": "u2_f", "run": "R-L0", "reason": "contaminated: the scan flagged it"},
        {"unit": "u3_f", "file": "eval-m-L0-1.json", "reason": "withheld for another reason"},
        {"unit": "u1_f", "run": "OTHER", "reason": "contaminated: another run"},
        {"unit": "u4_f", "file": "eval-m-L1-1.json", "reason": "contaminated: another file"}]}
    a = _results([_row("u1_f", False), _row("u2_f", True), _row("u3_f", True),
                  _row("u4_f", False)], "L0")
    b = _results([_row("u1_f", True), _row("u2_f", True), _row("u3_f", True),
                  _row("u4_f", True)], "L1")
    A.apply_exclusions(a, "/x/eval-m-L0-1.json", excl, board)
    pairs, dropped, _ = A.pair(a, b)
    assert [p[0] for p in pairs] == ["u1_f", "u4_f"]
    assert dict(dropped) == {"u2_f": "contaminated", "u3_f": "excluded"}
    # a file no board row lists matches only file entries (and entries naming neither)
    b2 = _results([_row("u4_f", True), _row("u1_f", True)], "L1")
    A.apply_exclusions(b2, "eval-m-L1-1.json", excl, board)
    assert [t.get("reason") for t in b2["tasks"]] == ["contaminated", None]


def test_extra_exclusions_for_runs_off_the_board(tmp_path, capsys):
    """--exclusions: a sub-manifest's repeats carry their integrity exclusions
    in a sidecar file, every entry naming its results file."""
    a = _results([_row("u1_f", False), _row("u2_f", True)], "L0")
    b = _results([_row("u1_f", True), _row("u2_f", False)], "L1")
    pa, pb = tmp_path / "eval-m-L0-1.json", tmp_path / "eval-m-L1-1.json"
    pa.write_text(json.dumps(a))
    pb.write_text(json.dumps(b))
    side = tmp_path / "x.json"
    side.write_text(json.dumps({"exclusions": [
        {"unit": "u2_f", "file": "eval-m-L0-1.json", "reason": "contaminated: listed refs"}]}))
    out = tmp_path / "rep.json"
    assert A.main(["--pool", "--exclusions", str(side), "--json", str(out), str(pa), str(pb)]) == 0
    res = json.loads(out.read_text())
    assert (res["b"], res["c"]) == (1, 0)          # u2_f's pair dropped, u1_f a rescue
    assert A.main(["--pool", "--json", str(out), str(pa), str(pb)]) == 0
    assert (json.loads(out.read_text())["b"], json.loads(out.read_text())["c"]) == (1, 1)
    # an entry that could reach a board row is refused
    side.write_text(json.dumps({"exclusions": [{"unit": "u2_f", "run": "R-L0", "reason": "x"}]}))
    with pytest.raises(SystemExit):
        A.main(["--pool", "--exclusions", str(side), str(pa), str(pb)])
    assert "must name a unit and a file" in capsys.readouterr().err


def test_voided_rows_are_dropped_from_the_pair():
    """voided.json: the harness host invalidated the rows; the board drops them
    so the rerun stands, and a pair must not read them as verdicts."""
    void = [{"file": "eval-m-L1-1.json", "units": ["u2_f", "u3_f"], "reason": "host slept"},
            {"file": "eval-other.json", "units": ["u1_f"], "reason": "another file"}]
    a = _results([_row("u1_f", False), _row("u2_f", True), _row("u3_f", False)], "L0")
    b = _results([_row("u1_f", True), _row("u2_f", False), _row("u3_f", True)], "L1")
    A.apply_exclusions(b, "/x/eval-m-L1-1.json", {"exclusions": []}, {"runs": []},
                       overflow=[], voided=void)
    pairs, dropped, _ = A.pair(a, b)
    assert [p[0] for p in pairs] == ["u1_f"]
    assert dict(dropped) == {"u2_f": "voided", "u3_f": "voided"}
    assert b["tasks"][2]["reason_before_exclusion"] is None
    assert "voided" in A.INVALID_REASONS
    # [] applies none
    b2 = _results([_row("u2_f", False)], "L1")
    A.apply_exclusions(b2, "/x/eval-m-L1-1.json", {"exclusions": []}, {"runs": []},
                       overflow=[], voided=[])
    assert b2["tasks"][0].get("reason") is None


def test_committed_voided_ledger_reaches_the_cli_loader():
    import v5_board
    # The board files are this test's fixtures and are committed (a client's
    # sparse checkout has no evals/ or tests/ at all), so a missing one is a
    # moved or renamed board file: a failure, never a silent skip.
    void = v5_board.load_voided()
    assert void, "evals/boards/v5/voided.json is committed and lists voided units"
    e = void[0]
    p = ROOT / "evals" / "boards" / "v5" / e["file"]
    assert p.exists(), f"the voided ledger names {e['file']}, which is not on the board"
    res = A._load(str(p))
    got = {t["id"] for t in res["tasks"] if t.get("reason") == "voided"}
    assert got and got <= set(e["units"])


def test_cli_drops_q38u_l0s_contaminated_unit(capsys):
    """The committed Q38U-L0 file withholds 163_bigint_divmod_e (contaminated):
    the L0 -> L2 contrast must not pair it."""
    d = ROOT / "evals" / "boards" / "v5"
    l0 = d / "eval-qwen3-8-27b-uncensored-mtp-q5-k-m-L0-20261122-083815.json"
    l2 = d / "diagnostics" / "eval-qwen3-8-27b-uncensored-mtp-q5-k-m-L2-20261122-192701.json"
    for f in (l0, l2):
        assert f.exists(), f"committed Q38U board file moved: {f.relative_to(ROOT)}"
    rep = A.report(A._load(str(l0)), A._load(str(l2)))
    assert ("163_bigint_divmod_e", "contaminated") in [tuple(x) for x in rep["dropped"]]
    rust = next(r for r in rep["contrasts"] if r["contrast"] == "rust")
    assert rust["n"] == 6


def test_a_context_overflow_is_a_model_fail_in_pairs():
    """Max's rule (2026-11-25): an overflow stays in the pair as the model's fail."""
    import scoring
    assert not scoring.MODEL_LOSS_REASONS & A.INVALID_REASONS
    assert not scoring.MODEL_LOSS_REASONS & scoring.INFRA_REASONS
    assert A.invalid_reason(_row("u", False, reason="context_overflow", api_errors=9)) is None
    # the board's overflow ledger relabels a server_error row before pairing
    led = [{"file": "eval-m-L0-1.json", "unit": "u2_f", "verdict": "overflow", "evidence": "e"},
           {"file": "eval-m-L0-1.json", "unit": "u3_f", "verdict": "not_overflow", "evidence": "e"}]
    a = _results([_row("u1_f", False), _row("u2_f", False, reason="server_error", api_errors=4),
                  _row("u3_f", False, reason="server_error", api_errors=4)], "L0")
    b = _results([_row("u1_f", True), _row("u2_f", True), _row("u3_f", True)], "L1")
    A.apply_exclusions(a, "/x/eval-m-L0-1.json", {"exclusions": []}, {"runs": []}, overflow=led)
    pairs, dropped, _ = A.pair(a, b)
    assert sorted(p[0] for p in pairs) == ["u1_f", "u2_f"]
    assert dict(dropped) == {"u3_f": "server_error"}
    assert a["tasks"][1]["reason"] == "context_overflow"
    assert a["tasks"][1]["reason_before_overflow"] == "server_error"


def test_committed_regrades_reach_ablation_in_file_order():
    """Both credits and debits must reach CLI pairs, even for seed-only result files."""
    import v5_board
    ledger = v5_board.load_regrades()
    assert {e["passed"] for e in ledger} == {False, True}
    for name in sorted({e["file"] for e in ledger}):
        paths = [ROOT / "evals" / folder / name for folder in ("boards/v5", "solve_rate/results")]
        path, = [p for p in paths if p.is_file()]
        raw = json.loads(path.read_bytes())["tasks"]
        loaded = A._load(str(path))["tasks"]
        assert [t["id"] for t in loaded] == [t["id"] for t in raw], name
        corrected = {e["unit"]: e for e in ledger if e["file"] == name}
        for original, current in zip(raw, loaded):
            change = corrected.pop(original["id"], None)
            if change is None:
                assert current["passed"] is original["passed"]
                continue
            assert current["passed"] is change["passed"] and current["passed"] is not original["passed"]
            assert current["original_validation_output"] == original["validation_output"]
            assert current["validation_output"] == change["validation_output"]
        assert not corrected, name


def test_regrade_precedes_exclusions_and_rejects_stale_input(tmp_path, monkeypatch):
    import hashlib
    import v5_board
    path = tmp_path / "eval-L0.json"
    raw = _results([_row("u2_f", False, validation_output="failed"), _row("u1_f", True)], "L0")
    path.write_text(json.dumps(raw))
    entry = dict(file=path.name, file_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                 source_sha256="b" * 64, unit="u2_f", passed=True, verified_replays=2,
                 original_output="failed", validation_output="OK: passed")
    monkeypatch.setattr(v5_board, "load_regrades", lambda: [entry])
    peer = _results([_row("u1_f", True), _row("u2_f", False)], "L1")
    corrected = A._load(str(path))
    assert corrected["tasks"][0]["passed"] is True
    # The raw fail/fail becomes a regression in both paired and pooled reports.
    other = tmp_path / "eval-L1.json"
    other.write_text(json.dumps(peer))
    out = tmp_path / "aggregate.json"
    assert A.main(["--pool", "--json", str(out), str(path), str(other)]) == 0
    result = json.loads(out.read_text())
    assert (result["b"], result["c"]) == (0, 1)
    extra = [dict(file=path.name, unit="u2_f", reason="contaminated: integrity scan")]
    withheld = A._load(str(path), extra)
    assert withheld["tasks"][0]["passed"] is True
    _, dropped, _ = A.pair(withheld, peer)
    assert dict(dropped) == {"u2_f": "contaminated"}
    assert json.loads(path.read_bytes()) == raw
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="stale regrade"):
        A._load(str(path), extra)
    raw["tasks"].append(raw["tasks"][0])
    path.write_text(json.dumps(raw))
    entry["file_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="duplicate unit"):
        A._load(str(path))
