#!/usr/bin/env python3
"""The improvement bar of a wave of arms, measured in unit flips.

Max 2026-12-18: an arm's effect is read in UNIT FLIPS against every draw of
its control, not as a pass count against one draw. Wave 2 on Qwen4
(docs/reports/QWEN4_WAVE2-2026-12-16.md section 3) first set the bar at
control + 4 raw passes; the control's own seed re-draw then flipped 16 units
(9 gained, 7 lost) with nothing changed, and most of what the arms gained
were units that re-draw gained too.

THE RULE. Take the control's draws C1..Ck (k >= 2). A unit is CONCORDANT when
every control draw gives it the same verdict: P = passed by all of them,
F = failed by all of them. A unit the draws split on is a known coin flip and
counts for nothing. For an arm A:

    G = |A passes  within F|   (gains no control draw made)
    L = |A fails   within P|   (losses no control draw made)
    N = G - L
    p_gain = P(X >= G),  p_loss = P(X >= L),  X ~ Binomial(G + L, 1/2)

The arm is an EFFECT (gain) when p_gain <= 0.05, a measured LOSS when
p_loss <= 0.05, and otherwise "not separated from noise". Its seed repeat
CONFIRMS a gain when the repeat's own p_gain <= 0.10 (the old protocol's
looser second bar, +3 after +4, kept as a looser alpha).

Why this test. Under no effect a further draw of the control disagrees with
two agreeing draws on unit u with probability q_u(1 - q_u) (q_u its pass
rate), which is half the chance two draws split on it; so the expected
G + L of a null arm is half the control-vs-control churn (16 / 2 = 8 for the
two j4 draws), and it is symmetric. That is McNemar's exact test (evals/
ablation.py's sign test) on the units both draws agree on. It conditions on
the arm's own discordant count, so an arm that churns more needs a larger
net; at the null's ~8 discordant units it asks for about +6 net (7 to 1),
at 5 for 5 to 0.

Rows: a unit counts as passed when its (merged) row passed and is not an
infrastructure row (v5_board.merge_runs / infra_reason, the board's merge).
A unit the board withholds from any compared run (exclusions.json) and a lost
unit are dropped from that comparison, as ablation.py drops them.

usage:
  python3 evals/wave_bar.py                      # the Qwen4 wave-2 preset
  python3 evals/wave_bar.py --controls ID ID --arms ID ... [--repeat ARM=REPEAT]
  python3 evals/wave_bar.py --file LABEL=results.json   # an arm not yet boarded
  python3 evals/wave_bar.py --json
"""

from __future__ import annotations

import argparse
import json
import os
import sys

EVALS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EVALS_DIR)

import ablation  # noqa: E402  (binom_cdf: one definition of the exact tail)
import v5_board  # noqa: E402

ALPHA = 0.05          # an arm's own draw
ALPHA_REPEAT = 0.10   # its seed repeat, read only after the first draw cleared ALPHA

# The Qwen4 wave-2 preset (docs/reports/QWEN4_WAVE2-2026-12-16.md).
WAVE2_CONTROLS = ("Q4-T2-J4-H11", "Q4-T2-J4-H11-S1")
WAVE2_ARMS = ("Q4-T2-J4-T10-H11", "Q4-T2-J4-FA-H11", "Q4-T2-J4-FA-H11-S1",
              "Q4-T2-J4-RB-H11", "Q4-T2-J4-AL-H11", "Q4-T2-J4-REX-H11",
              "Q4-T2-J4-NOTH-H11", "Q4-T2-J4-COMBO-H11")
WAVE2_REPEATS = {"Q4-T2-J4-FA-H11-S1": "Q4-T2-J4-FA-H11"}


def upper_tail(k: int, n: int) -> float:
    """P(X >= k), X ~ Binomial(n, 1/2)."""
    return 1.0 - ablation.binom_cdf(k - 1, n)


def concordant(controls: list[dict]) -> tuple[set, set]:
    """(P, F): units every control draw passed / failed. Each control is
    {"passed": set, "valid": set}; only units valid in every draw count."""
    valid = set.intersection(*(c["valid"] for c in controls))
    passed = [c["passed"] & valid for c in controls]
    both_pass = set.intersection(*passed)
    both_fail = valid - set.union(*passed)
    return both_pass, both_fail


def read_arm(arm: dict, controls: list[dict], alpha: float = ALPHA) -> dict:
    """The rule's numbers and verdict for one arm against the control draws."""
    both_pass, both_fail = concordant(controls)
    valid = arm["valid"]
    gains = sorted((both_fail & valid) & arm["passed"])
    losses = sorted((both_pass & valid) - arm["passed"])
    g, l = len(gains), len(losses)
    p_gain, p_loss = upper_tail(g, g + l), upper_tail(l, g + l)
    if g + l and p_gain <= alpha:
        verdict = "gain"
    elif g + l and p_loss <= alpha:
        verdict = "loss"
    else:
        verdict = "not separated from noise"
    per_control = []
    for c in controls:
        common = valid & c["valid"]
        per_control.append({"gained": len((arm["passed"] - c["passed"]) & common),
                            "lost": len((c["passed"] - arm["passed"]) & common)})
    # Raw pass counts (the count the old bar read), for reference only.
    raw = lambda r: r.get("raw", len(r["passed"]))  # noqa: E731
    mean = sum(raw(c) for c in controls) / len(controls)
    return {"gains": gains, "losses": losses, "G": g, "L": l, "N": g - l,
            "p_gain": p_gain, "p_loss": p_loss, "alpha": alpha, "verdict": verdict,
            "vs_controls": per_control, "vs_mean": raw(arm) - mean,
            "concordant": (len(both_pass), len(both_fail))}


def confirm(first: dict, repeat: dict) -> bool:
    """A gain counts only when its first draw cleared ALPHA and its seed
    repeat clears ALPHA_REPEAT on its own."""
    return (first["verdict"] == "gain" and repeat["G"] + repeat["L"] > 0
            and repeat["p_gain"] <= ALPHA_REPEAT)


# --- inputs --------------------------------------------------------------------------

def _from_rows(rows: dict, manifest: dict, withheld: set) -> dict:
    valid = {u for u in manifest if rows.get(u) is not None
             and not v5_board.infra_reason(rows[u]) and u not in withheld}
    passed = {u for u in valid if rows[u].get("passed")}
    raw = sum(1 for u in manifest if rows.get(u) is not None
              and not v5_board.infra_reason(rows[u]) and rows[u].get("passed"))
    return {"passed": passed, "valid": valid, "raw": raw,
            "scored": len(passed)}


def board_run(run_id: str, board: dict, manifest: dict, exclusions: dict,
              overflow: list, base_dir: str = v5_board.BOARD_DIR) -> dict:
    runs = {r["id"]: r for r in board["runs"]}
    if run_id not in runs:
        raise SystemExit(f"wave_bar: no board row {run_id}")
    run = runs[run_id]
    _, rows = v5_board.merge_runs([os.path.join(base_dir, f) for f in run["files"]], overflow)
    withheld = {e["unit"] for e in exclusions.get("exclusions", [])
                if v5_board.applies(e, run)}
    return {"id": run_id, **_from_rows(rows, manifest, withheld)}


def file_run(label: str, path: str, manifest: dict, overflow: list) -> dict:
    """A results file not yet on the board (no exclusions apply to it yet)."""
    _, rows = v5_board.merge_runs([path], overflow)
    return {"id": label, **_from_rows(rows, manifest, set())}


# --- output --------------------------------------------------------------------------

def table(controls: list[dict], arms: list[dict], repeats: dict) -> tuple[list[dict], str]:
    reads, out = [], []
    both_pass, both_fail = concordant(controls)
    cids = " / ".join(f"{c['id']} ({c['raw']})" for c in controls)
    out.append(f"Controls: {cids}; concordant units: {len(both_pass)} passed by all, "
               f"{len(both_fail)} failed by all; the rest flipped between control draws.")
    head = ["arm", "raw/scored"] + [f"+/- vs {c['id']}" for c in controls] + \
           ["raw vs mean", "G", "L", "N", "p", "verdict"]
    out.append("| " + " | ".join(head) + " |")
    out.append("|" + "---|" * len(head))
    by_id = {}
    for a in arms:
        # A repeat is read as one only when its first draw is in the table
        # (listed before it); alone it is read as any arm.
        repeat_of = repeats.get(a["id"]) if repeats.get(a["id"]) in by_id else None
        r = read_arm(a, controls, ALPHA_REPEAT if repeat_of else ALPHA)
        by_id[a["id"]] = r
        verdict = r["verdict"]
        if repeat_of:
            if by_id[repeat_of]["verdict"] != "gain":
                verdict = f"repeat of a draw that was not a gain ({r['verdict']})"
            else:
                verdict = "confirms" if confirm(by_id[repeat_of], r) else "does not confirm"
        p = r["p_loss"] if r["N"] < 0 else r["p_gain"]
        cells = [a["id"], f"{a['raw']}/{a['scored']}"] + \
                [f"+{v['gained']}/-{v['lost']}" for v in r["vs_controls"]] + \
                [f"{r['vs_mean']:+g}", str(r["G"]), str(r["L"]), f"{r['N']:+d}",
                 f"{p:.3f}", verdict]
        out.append("| " + " | ".join(cells) + " |")
        reads.append({"arm": a["id"], "raw": a["raw"], "scored": a["scored"],
                      "repeat_of": repeat_of, **r, "verdict": verdict})
    out.append("")
    out.append(f"G: passes on units every control draw failed; L: fails on units every "
               f"control draw passed; N = G - L; p: one-sided exact sign test on G vs L "
               f"(the gain tail when N >= 0, the loss tail when N < 0). Gain or loss at "
               f"p <= {ALPHA}; a seed repeat confirms a gain at p <= {ALPHA_REPEAT}.")
    for r in reads:
        if r["gains"] or r["losses"]:
            out.append(f"- {r['arm']}: gains {', '.join(r['gains']) or '-'}; "
                       f"losses {', '.join(r['losses']) or '-'}")
    return reads, "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--controls", nargs="+", default=list(WAVE2_CONTROLS),
                    help="board row ids of the control's draws (at least 2)")
    ap.add_argument("--arms", nargs="*", default=None, help="board row ids of the arms")
    ap.add_argument("--file", action="append", default=[], metavar="LABEL=PATH",
                    help="an arm from a results file not yet on the board")
    ap.add_argument("--repeat", action="append", default=[], metavar="REPEAT=FIRST",
                    help="REPEAT is the seed repeat of FIRST (labels or row ids)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if len(args.controls) < 2:
        ap.error("--controls needs at least two draws of the control")
    preset = args.arms is None
    arm_ids = list(WAVE2_ARMS) if preset else args.arms
    repeats = dict(WAVE2_REPEATS) if preset else {}
    for spec in args.repeat:
        rep, _, first = spec.partition("=")
        repeats[rep] = first
    board, manifest = v5_board.load_board(), v5_board.load_manifest()
    exclusions, overflow = v5_board.load_exclusions(), v5_board.load_overflow()
    controls = [board_run(c, board, manifest, exclusions, overflow) for c in args.controls]
    arms = [board_run(a, board, manifest, exclusions, overflow) for a in arm_ids]
    for spec in args.file:
        label, _, path = spec.partition("=")
        arms.append(file_run(label, path, manifest, overflow))
    reads, text = table(controls, arms, repeats)
    if args.json:
        print(json.dumps({"controls": [c["id"] for c in controls], "arms": reads}, indent=1))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
