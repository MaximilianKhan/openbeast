"""evals/wave_bar.py: the improvement bar in unit flips (Max 2026-12-18).

Pinned: units the control draws split on count for nothing; gains and losses
are read only on units every control draw agrees on; the exact one-sided
sign-test thresholds (5-0 and 7-1 clear 0.05, 6-1 does not); a measured
loss; the seed-repeat confirmation at 0.10; withheld units drop out; and the
committed Qwen4 wave-2 readings.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))

import wave_bar as W  # noqa: E402

UNITS = [f"u{i:02d}" for i in range(40)]


def run(passed, valid=None):
    valid = set(UNITS) if valid is None else set(valid)
    return {"passed": set(passed) & valid, "valid": valid}


# Two control draws: u00-u19 passed by both, u20-u29 split (u20-u24 C1 only,
# u25-u29 C2 only), u30-u39 failed by both.
C1 = run(UNITS[:25])
C2 = run(UNITS[:20] + UNITS[25:30])


def test_concordant_sets():
    both_pass, both_fail = W.concordant([C1, C2])
    assert both_pass == set(UNITS[:20])
    assert both_fail == set(UNITS[30:])


def test_split_units_count_for_nothing():
    # Passing every split unit is +5 against each draw and +10 vs C1's fails,
    # but every one of those is a unit the control itself flips on.
    arm = run(UNITS[:30])
    r = W.read_arm(arm, [C1, C2])
    assert (r["G"], r["L"], r["N"]) == (0, 0, 0)
    assert r["verdict"] == "not separated from noise"
    assert r["vs_controls"] == [{"gained": 5, "lost": 0}, {"gained": 5, "lost": 0}]


@pytest.mark.parametrize("gains,losses,verdict", [
    (5, 0, "gain"),                       # p = 1/32
    (4, 0, "not separated from noise"),   # p = 1/16
    (6, 1, "not separated from noise"),   # p = 8/128
    (7, 1, "gain"),                       # p = 9/256
    (1, 7, "loss"),
    (0, 4, "not separated from noise"),
])
def test_sign_test_thresholds(gains, losses, verdict):
    arm = run(UNITS[:20 - losses] + UNITS[20:30] + UNITS[30:30 + gains])
    r = W.read_arm(arm, [C1, C2])
    assert (r["G"], r["L"]) == (gains, losses)
    assert r["verdict"] == verdict


def test_exact_tail():
    assert W.upper_tail(5, 5) == pytest.approx(1 / 32)
    assert W.upper_tail(7, 8) == pytest.approx(9 / 256)
    assert W.upper_tail(0, 0) == 1.0


def test_repeat_confirms_at_the_looser_alpha():
    first = W.read_arm(run(UNITS[:20] + UNITS[30:35]), [C1, C2])            # 5-0
    rep = W.read_arm(run(UNITS[:20] + UNITS[30:34]), [C1, C2], W.ALPHA_REPEAT)  # 4-0, p 1/16
    assert first["verdict"] == "gain" and W.confirm(first, rep)
    weak = W.read_arm(run(UNITS[:20] + UNITS[30:33]), [C1, C2], W.ALPHA_REPEAT)  # 3-0, p 1/8
    assert not W.confirm(first, weak)
    not_gain = W.read_arm(run(UNITS[:20] + UNITS[30:34]), [C1, C2])
    assert not W.confirm(not_gain, rep)


def test_withheld_units_drop_out():
    # u30 withheld from the arm: its pass there is neither a gain nor counted.
    valid = set(UNITS) - {"u30"}
    arm = run(UNITS[:20] + UNITS[30:35], valid)
    r = W.read_arm(arm, [C1, C2])
    assert r["G"] == 4 and "u30" not in r["gains"]
    # withheld from a control: it leaves the concordant sets for every arm
    both_pass, both_fail = W.concordant([C1, run(UNITS[:20] + UNITS[25:30], valid)])
    assert "u30" not in both_fail


def test_three_control_draws():
    c3 = run(UNITS[:19] + UNITS[30:31])   # u19 and u30 now split as well
    both_pass, both_fail = W.concordant([C1, C2, c3])
    assert both_pass == set(UNITS[:19]) and both_fail == set(UNITS[31:])


def test_committed_wave2_readings():
    """The committed board: no thinking-on wave-2 arm separates from the two
    j4 control draws; thinking off reads as a loss."""
    reads, text = W.table(*_wave2())
    got = {r["arm"]: (r["G"], r["L"], r["verdict"]) for r in reads}
    assert got["Q4-T2-J4-FA-H11"] == (2, 2, "not separated from noise")
    assert got["Q4-T2-J4-NOTH-H11"][2] == "loss"
    assert got["Q4-T2-J4-COMBO-H11"] == (1, 6, "not separated from noise")   # N -5, p 0.0625
    for arm in ("Q4-T2-J4-T10-H11", "Q4-T2-J4-RB-H11", "Q4-T2-J4-AL-H11", "Q4-T2-J4-REX-H11"):
        assert got[arm][2] == "not separated from noise", arm
    assert got["Q4-T2-J4-FA-H11-S1"][2].startswith("repeat of a draw that was not a gain")
    assert "46 passed by all, 8 failed by all" in text


def _wave2():
    import v5_board
    board, manifest = v5_board.load_board(), v5_board.load_manifest()
    exc, ov = v5_board.load_exclusions(), v5_board.load_overflow()
    controls = [W.board_run(c, board, manifest, exc, ov) for c in W.WAVE2_CONTROLS]
    arms = [W.board_run(a, board, manifest, exc, ov) for a in W.WAVE2_ARMS]
    return controls, arms, dict(W.WAVE2_REPEATS)


def test_committed_bestofk_reading():
    """Q4_T2_bo3 (best-of-3 of Q4_T2, one stream) read against the two one-stream harness11 draws of its base
    setup, Q4-T2-H11 and Q4-T2-H11-UB64: 2 gained and 3 lost on the units both agree on, not separated from noise."""
    import v5_board
    board, manifest = v5_board.load_board(), v5_board.load_manifest()
    exc, ov = v5_board.load_exclusions(), v5_board.load_overflow()
    controls = [W.board_run(c, board, manifest, exc, ov) for c in ("Q4-T2-H11", "Q4-T2-H11-UB64")]
    reads, text = W.table(controls, [W.board_run("Q4-T2-BO3-H11", board, manifest, exc, ov)], {})
    r = reads[0]
    assert (r["G"], r["L"], r["verdict"]) == (2, 3, "not separated from noise") and round(r["p_loss"], 3) == 0.5
    assert r["gains"] == ["163_bigint_divmod_d", "175_crdt_orset_rga"]
    assert r["losses"] == ["158_karatsuba_bytes_d", "163_bigint_divmod_f", "178_codebase_qa"]
    assert "49 passed by all, 11 failed by all" in text


def test_committed_turnhint_reading():
    """Q4_T2_turnhint (Q4_T2 with the turn-economy hint pack, one stream) read against the same two one-stream harness11
    draws: 3 gained and 5 lost on the units both agree on, not separated from noise."""
    import v5_board
    board, manifest = v5_board.load_board(), v5_board.load_manifest()
    exc, ov = v5_board.load_exclusions(), v5_board.load_overflow()
    controls = [W.board_run(c, board, manifest, exc, ov) for c in ("Q4-T2-H11", "Q4-T2-H11-UB64")]
    reads, text = W.table(controls, [W.board_run("Q4-T2-TURNHINT-H11", board, manifest, exc, ov)], {})
    r = reads[0]
    assert (r["G"], r["L"], r["N"], r["verdict"]) == (3, 5, -2, "not separated from noise") and round(r["p_loss"], 3) == 0.363
    assert r["gains"] == ["163_bigint_divmod_b", "163_bigint_divmod_d", "175_crdt_orset_rga"]
    assert r["losses"] == ["122_gemm_blocked_b", "122_gemm_blocked_e", "158_karatsuba_bytes_e", "176_intermittent_500s_a", "178_codebase_qa"]
    assert "49 passed by all, 11 failed by all" in text


def test_committed_xh_mini_tool_reading():
    """XH_MINI_TOOL (mini-swe-agent in tool mode, a foreign-harness reference row) read against the two one-stream
    harness11 draws: 2 gained and 5 lost on the units both agree on, not separated from noise. A reference reading
    of the scaffold, never a verdict; 158_karatsuba_bytes_a (withheld) and 36_black_scholes_f (lost) are dropped."""
    import v5_board
    board, manifest = v5_board.load_board(), v5_board.load_manifest()
    exc, ov = v5_board.load_exclusions(), v5_board.load_overflow()
    controls = [W.board_run(c, board, manifest, exc, ov) for c in ("Q4-T2-H11", "Q4-T2-H11-UB64")]
    reads, text = W.table(controls, [W.board_run("Q4-XH-MINI-TOOL", board, manifest, exc, ov)], {})
    r = reads[0]
    assert (r["G"], r["L"], r["N"], r["verdict"]) == (2, 5, -3, "not separated from noise") and round(r["p_loss"], 3) == 0.227
    assert r["gains"] == ["126_hmac_scratch", "163_bigint_divmod_d"]
    assert r["losses"] == ["122_gemm_blocked_e", "123_nbody_d", "163_bigint_divmod_a", "163_bigint_divmod_e", "163_bigint_divmod_f"]
    assert "49 passed by all, 11 failed by all" in text


def test_committed_xh_mini_text_reading():
    """XH_MINI_TEXT (mini-swe-agent in text mode, a foreign-harness reference row) read against the two one-stream
    harness11 draws: 1 gained and 6 lost on the units both agree on, not separated from noise (p 0.06). A reference
    reading of the scaffold, never a verdict; 107_singleflight and 146_aho_corasick (withheld) are dropped."""
    import v5_board
    board, manifest = v5_board.load_board(), v5_board.load_manifest()
    exc, ov = v5_board.load_exclusions(), v5_board.load_overflow()
    controls = [W.board_run(c, board, manifest, exc, ov) for c in ("Q4-T2-H11", "Q4-T2-H11-UB64")]
    reads, text = W.table(controls, [W.board_run("Q4-XH-MINI-TEXT", board, manifest, exc, ov)], {})
    r = reads[0]
    assert (r["G"], r["L"], r["N"], r["verdict"]) == (1, 6, -5, "not separated from noise") and round(r["p_loss"], 3) == 0.062
    assert r["gains"] == ["126_hmac_scratch"]
    assert r["losses"] == ["122_gemm_blocked_b", "122_gemm_blocked_e", "158_karatsuba_bytes_a", "163_bigint_divmod_a",
                           "163_bigint_divmod_e", "188_gmm_em"]
    assert "49 passed by all, 11 failed by all" in text


def test_committed_xh_opencode_reading():
    """XH_OPENCODE_Q4 (OpenCode headless, a foreign-harness reference row) read against the two one-stream harness11
    draws: 1 gained and 3 lost on the units both agree on, not separated from noise (p 0.31). A reference reading of
    the scaffold, never a verdict; no unit is withheld."""
    import v5_board
    board, manifest = v5_board.load_board(), v5_board.load_manifest()
    exc, ov = v5_board.load_exclusions(), v5_board.load_overflow()
    controls = [W.board_run(c, board, manifest, exc, ov) for c in ("Q4-T2-H11", "Q4-T2-H11-UB64")]
    reads, text = W.table(controls, [W.board_run("Q4-XH-OPENCODE", board, manifest, exc, ov)], {})
    r = reads[0]
    assert (r["G"], r["L"], r["N"], r["verdict"]) == (1, 3, -2, "not separated from noise") and round(r["p_loss"], 3) == 0.312
    assert r["gains"] == ["163_bigint_divmod_b"]
    assert r["losses"] == ["122_gemm_blocked_e", "163_bigint_divmod_e", "163_bigint_divmod_f"]
    assert "49 passed by all, 11 failed by all" in text


def test_committed_xh_omp_reading():
    """XH_OMP_Q4 (omp headless, air-gapped, a foreign-harness reference row) read against the two one-stream
    harness11 draws: 0 gained and 5 lost on the units both agree on, a loss under the rule (p 0.031). A reference
    reading of the scaffold, never a verdict, and never ranked; no unit is withheld."""
    import v5_board
    board, manifest = v5_board.load_board(), v5_board.load_manifest()
    exc, ov = v5_board.load_exclusions(), v5_board.load_overflow()
    controls = [W.board_run(c, board, manifest, exc, ov) for c in ("Q4-T2-H11", "Q4-T2-H11-UB64")]
    reads, text = W.table(controls, [W.board_run("Q4-XH-OMP", board, manifest, exc, ov)], {})
    r = reads[0]
    assert (r["G"], r["L"], r["N"], r["verdict"]) == (0, 5, -5, "loss") and round(r["p_loss"], 3) == 0.031
    assert r["gains"] == []
    assert r["losses"] == ["158_karatsuba_bytes_e", "163_bigint_divmod_a", "163_bigint_divmod_e", "163_bigint_divmod_f",
                           "176_intermittent_500s_a"]
    assert "49 passed by all, 11 failed by all" in text
