#!/usr/bin/env python3
"""What would best-of-k have scored, from runs we already have? A measured
bound before any hardware (spike 3, evals/xharness/bestofk.py).

Input: board rows (evals/boards/v5/board.json) that are repeat draws of ONE
setup (same weights, serve, switches and budget; seed or harness-era repeats).
For every unit, the n draws' verdicts and their grader-free row signals.

Reported per group, for k = 1..n:
  * oracle pass@k: the unbiased estimator 1 - C(n-c, k) / C(n, k) per unit
    (c of n draws passed), summed over units. A ceiling: it needs a perfect
    verifier. NEVER a score.
  * selector estimates, each the expectation over every k-subset of the draws,
    ties broken uniformly at random, using only what a selector may see
    without the grader (the result row, no validation output):
      random      the k-attempt draw picked at random (= mean single draw)
      done        prefer an attempt that ended before its turn limit and
                  wall (ended with task_done), else random
      done_short  `done`, then the fewest turns
      done_cheap  `done`, then the fewest completion tokens
The self-test selector that bestofk.py implements needs each attempt's files
and transcript; the committed rows carry neither, so it cannot be replayed
here. Its expected place is between `done` and the oracle.

Units: raw passes (infra rows are missing draws, integrity exclusions not
applied); the board's scored counts are printed next to them.

  python3 evals/xharness/bestofk_replay.py                 # the default groups
  python3 evals/xharness/bestofk_replay.py --group Q4-T2,Q4-T2-S1,Q4-T2-H11 --json
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EVALS_DIR = os.path.dirname(HERE)
if EVALS_DIR not in sys.path:
    sys.path.insert(0, EVALS_DIR)

import v5_board

DEFAULT_GROUPS = [
    ("Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF), T2 budget",
     ["Q4-T2", "Q4-T2-S1", "Q4-T2-H11"]),
    ("Qwen4-35B-A3B abliterated (SC117 Strata Balanced), T2 budget",
     ["Q4ST-T2-H11", "Q4ST-T2-S1"]),
    ("Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF), T2 budget",
     ["Q4Q5-T2", "Q4Q5-T2-H11"]),
]


def pass_at_k(n: int, c: int, k: int) -> float:
    if n - c < k:
        return 1.0
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def ended_done(row: dict) -> bool:
    """The attempt stopped on its own (task_done), not on the turn limit or the
    wall: a row signal, no grader output."""
    if row.get("agent_exit_code") not in (0, None):
        return False                     # -1: killed at the wall
    it, mi = row.get("iterations"), row.get("max_iter")
    if it is None:
        return False
    return not (isinstance(mi, int) and it >= mi)


SELECTORS = {
    "random": lambda r: (),
    "done": lambda r: (ended_done(r),),
    "done_short": lambda r: (ended_done(r), -(r.get("iterations") or 10 ** 6)),
    "done_cheap": lambda r: (ended_done(r), -(r.get("tokens_completion") or 10 ** 12)),
}


def expected_selected(rows: list[dict], k: int, key) -> float:
    """E[pass] of the selected attempt over every k-subset of `rows`, ties at
    random. `key` sees only grader-free fields."""
    tot, cnt = 0.0, 0
    for sub in itertools.combinations(rows, k):
        best = max(key(r) for r in sub)
        top = [r for r in sub if key(r) == best]
        tot += sum(bool(r.get("passed")) for r in top) / len(top)
        cnt += 1
    return tot / cnt if cnt else 0.0


def draws_for(group: list[str], board: dict, manifest: dict) -> tuple[dict, dict]:
    """{unit: [row per draw that measured it]}, {run id: (raw, scored)}."""
    runs = {r["id"]: r for r in board["runs"]}
    excl = v5_board.load_exclusions()
    per_unit: dict = {u: [] for u in manifest}
    counts = {}
    for rid in group:
        run = runs[rid]
        _h, rows = v5_board.merge_runs([os.path.join(v5_board.BOARD_DIR, f) for f in run["files"]])
        s = v5_board.score_run(run, manifest, exclusions=excl)
        counts[rid] = (s.get("passed_raw"), s.get("passed"))
        for u in manifest:
            r = rows.get(u)
            if r is not None and not v5_board.infra_reason(r):
                per_unit[u].append(r)
    return per_unit, counts


def analyse(group: list[str], board: dict | None = None, manifest: dict | None = None) -> dict:
    board = board or v5_board.load_board()
    manifest = manifest or v5_board.load_manifest()
    per_unit, counts = draws_for(group, board, manifest)
    n = len(group)
    out = {"runs": group, "per_run_raw_scored": counts, "units": len(manifest), "k": {}}
    full = {u: rs for u, rs in per_unit.items() if len(rs) == n}
    short = sorted(u for u, rs in per_unit.items() if len(rs) != n)
    out["units_with_all_draws"] = len(full)
    out["units_missing_a_draw"] = short
    always = sum(1 for rs in full.values() if all(r.get("passed") for r in rs))
    never = sum(1 for rs in full.values() if not any(r.get("passed") for r in rs))
    out["always_pass"], out["never_pass"] = always, never
    out["flip_units"] = sorted(u for u, rs in full.items()
                               if 0 < sum(bool(r.get("passed")) for r in rs) < n)
    for k in range(1, n + 1):
        row = {"oracle_pass_at_k": 0.0}
        for name in SELECTORS:
            row[name] = 0.0
        for rs in per_unit.values():
            m = len(rs)
            if m == 0:
                continue
            kk = min(k, m)
            c = sum(bool(r.get("passed")) for r in rs)
            row["oracle_pass_at_k"] += pass_at_k(m, c, kk)
            for name, key in SELECTORS.items():
                row[name] += expected_selected(rs, kk, key)
        out["k"][k] = {x: round(v, 2) for x, v in row.items()}
    # How often the cheap signal separates a passing from a failing draw.
    sep = {"done_pass": 0, "done_fail": 0, "notdone_pass": 0, "notdone_fail": 0}
    for rs in per_unit.values():
        for r in rs:
            sep[("done" if ended_done(r) else "notdone") + ("_pass" if r.get("passed") else "_fail")] += 1
    out["done_signal_table"] = sep
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--group", action="append",
                   help="comma list of board run ids that are repeat draws of one setup")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    groups = ([(g, g.split(",")) for g in a.group] if a.group else DEFAULT_GROUPS)
    res = []
    for label, g in groups:
        r = analyse(g)
        r["label"] = label
        res.append(r)
    if a.json:
        print(json.dumps(res, indent=2))
        return 0
    for r in res:
        print(f"\n{r['label']}: draws {', '.join(r['runs'])}")
        print("  per draw (raw / scored): " + ", ".join(
            f"{k} {v[0]}/{v[1]}" for k, v in r["per_run_raw_scored"].items()))
        print(f"  units with every draw: {r['units_with_all_draws']}; always pass "
              f"{r['always_pass']}, never pass {r['never_pass']}, flip {len(r['flip_units'])}")
        print(f"  done signal (draw rows): {r['done_signal_table']}")
        print("   k  oracle pass@k  random  done  done_short  done_cheap")
        for k, v in r["k"].items():
            print(f"  {k:>2}  {v['oracle_pass_at_k']:>12}  {v['random']:>6}  {v['done']:>4}  "
                  f"{v['done_short']:>10}  {v['done_cheap']:>10}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
