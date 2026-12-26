#!/usr/bin/env python3
"""Choose each ranked v5 model's UNCERTAIN SET for the solve-rate campaign
(docs/reports/SOLVE_RATE_PLAN-2026-12-21.md, section 2).

The rule is fixed before any repeat is seen, and reads only the committed
board (evals/boards/v5/board.json and its result files, with the board's own
validity: infra rows, voided rows, overflow relabel, exclusions):

  siblings(m)  every board row of the model's weights (model, weights_id) in
               the v5-thinking-first campaign that is not the reference, not a
               budget reading, not a model-specific setting and not a foreign
               harness. Seed and serving replicates ARE siblings: they are
               repeats of the same setup.
  D(m)         units whose valid outcome differs across siblings(m) (at least
               one pass and one fail), plus units with no valid outcome there.
  R(m)         units whose Rasch-predicted pass probability for m lies in
               [0.1, 0.9]. The 1PL model is fitted over EVERY non-reference
               board run (budget, model-specific, foreign-harness rows and
               replicates included: they inform unit difficulty), missing
               cells masked, with a light ridge; m's ability is the mean of its
               siblings' abilities.
  U(m) = D(m) | R(m)   the units repeated k = 5 times (seeds 1001..1005).

Every unit outside U(m) has the SAME valid outcome on every sibling row; that
outcome is used as-is (the stated assumption of the plan, section 2.3).

  python3 evals/solve_rate/select_sets.py                 # the table
  python3 evals/solve_rate/select_sets.py --json OUT      # the sets file
  python3 evals/solve_rate/select_sets.py --manifests DIR # one sub-manifest per
      model, evals/suites/_lost-sr-<tag>.json style (a gitignored name: they
      belong in an eval tree on the host, never in the repo)

Read-only: it writes only the files named on the command line.
"""
import argparse
import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EVALS = os.path.dirname(HERE)
sys.path.insert(0, EVALS)

import v5_board  # noqa: E402

P_LO, P_HI = 0.1, 0.9
K = 5
SEEDS = [1001, 1002, 1003, 1004, 1005]
RIDGE = 0.01

# Per-model campaign tag, the arm the repeats run (the ranked row's setup on the
# harness11 tree), and the machine. Q4: the shipped default's setup Q4_T2 (the
# repeats of q4-flaky-run.sh, already measured), not the ranked row's -np 4 arm.
PLAN = {
    "dsv41f-1214-derisked-mia-exl3-v3-2.9bpw": ("ds1214d", "T2", "spark"),
    "dsv41f-mia-exl3-2.9bpw-eaq1.1-v2": ("ds1017", "T2", "spark"),
    "dsv41f-1214-mia-exl3-v3-2.9bpw": ("ds1214", "T2_nn", "spark"),
    "hy4-flash-nvfp4-atakans": ("hy4", "H_T2", "spark"),
    "glm53f-mia-exl3-4bpw-tf-ablit": ("glm", "T2", "spark"),
    "inkling2-mini-basalt-nvfp4-mx8-stock": ("inkstock", "I_T2_stock", "5090"),
    "qwen4-35b-a3b-unsloth-ud-q5-k-xl-stock": ("q4q5s", "Q4Q5S_T2", "5090"),
    "qwen4-35b-a3b-orcarouter-abliterated-mix-33g": ("q4", "Q4_T2", "5090"),
    "inkling2-mini-sc117-abliterated-basalt-nvfp4-mx8": ("inksc117", "I_T2_sc117", "5090"),
    "qwen4-35b-a3b-sc117-abliterated-ud-q5-k-xl": ("q4q5", "Q4Q5_T2", "5090"),
    "inkling2-mini-blackfrost-derisked-basalt-nvfp4-mx8": ("inkd", "I_T2", "5090"),
    "qwen4-35b-a3b-sc117-abliterated-ud-q8-k-xl": ("q4q8", "Q4Q8_T2", "5090"),
    "qwen38-27b-uncensored-mtp-q5km": ("q38u", "Q_T2", "5090"),
    "qwen4-35b-a3b-sc117-abliterated-strata-balanced": ("q4st", "Q4_T2", "5090"),
}
# A ranked model whose repeats serve something other than its arm's campaign
# spec: written into its set as "serve_override" so a driver reading the sets
# file alone does not serve or preflight-check the arm's own weights. q4st
# runs arm Q4_T2, whose served_model and weight hashes are Mix-33G; its board
# rows (Q4ST-T2-H11, Q4ST-T2-S1) ran "Q4_T2 (Strata pack, --skip-preflight)".
SERVE_OVERRIDE = {
    "qwen4-35b-a3b-sc117-abliterated-strata-balanced":
        "serve the SC117 Strata Balanced pack, not arm Q4_T2's Mix-33G served_model, "
        "and pass --skip-preflight (Q4_T2's weight hashes are Mix-33G's)",
}
JOBS = {"spark": 4, "5090": 1}
# Siblings come from the campaign every ranked row belongs to. The earlier v5-harness
# ladder (GLM-L0 .. GLM-E) and the bare L0 profile (Q38U-L0) differ by fixed harness
# defects, not by chance: counting them would call every unit the ladder fixed flaky.
CAMPAIGN = "v5-thinking-first"
# Units already repeated k = 5 times under this protocol before the rule was written:
# Qwen4 Mix-33G's flaky set (q4-flaky-run.sh, Q4F_r1..r5, seeds 1001..1005, arm Q4_T2),
# chosen 2026-12-21 from the harness11 rows, budget readings included. They are kept
# (more repeats never hurt); only U(m) minus these still has to run.
ALREADY = {"q4": [
    "122_gemm_blocked_b", "122_gemm_blocked_c", "122_gemm_blocked_d", "122_gemm_blocked_e",
    "123_nbody_c", "123_nbody_d", "124_rkf45", "126_hmac_scratch", "147_persistent_bst",
    "158_karatsuba_bytes_a", "158_karatsuba_bytes_b", "158_karatsuba_bytes_c",
    "158_karatsuba_bytes_d", "158_karatsuba_bytes_e", "163_bigint_divmod_a",
    "163_bigint_divmod_b", "163_bigint_divmod_c", "163_bigint_divmod_d", "163_bigint_divmod_e",
    "163_bigint_divmod_f", "167_q15_biquad_f", "168_linearizability_kv_a",
    "168_linearizability_kv_b", "168_linearizability_kv_c", "168_linearizability_kv_e",
    "168_linearizability_kv_f", "175_crdt_orset_rga", "176_intermittent_500s_a",
    "178_codebase_qa", "183_heston_little_trap", "195_riscv_insn_budget",
    "196_polyphase_resampler"]}
# A Spark full T2 run took 5.8 h against 5.0 h of summed unit time / 4 (DS1214D T2 on
# v1.5.2, 2026-12-20/21): 1.2 covers the packing loss; a small set also waits for its
# longest unit. The 5090 runs one stream (q4-flaky-run.sh's repeats came in under the
# summed unit time, so no factor); OVERHEAD_H is the serve start and gates per repeat.
SPARK_PACK = 1.2
OVERHEAD_H = 0.15


def load_runs():
    board = v5_board.load_board()
    manifest = v5_board.load_manifest()
    excl = v5_board.load_exclusions()
    runs = []
    for r in board["runs"]:
        if r.get("reference"):
            continue
        paths = [os.path.join(v5_board.BOARD_DIR, f) for f in r["files"]]
        header, rows = v5_board.merge_runs(paths)
        excluded = {e["unit"] for e in excl["exclusions"] if v5_board.applies(e, r)}
        obs, secs = {}, {}
        for u in manifest:
            row = rows.get(u)
            if row is None or v5_board.infra_reason(row) or u in excluded:
                continue
            obs[u] = bool(row.get("passed"))
            if isinstance(row.get("elapsed_seconds"), (int, float)):
                secs[u] = float(row["elapsed_seconds"])
        runs.append({"id": r["id"], "key": (r["model"], r.get("weights_id")),
                     "weights_id": r.get("weights_id"),
                     "sibling": not (r.get("budget_of") or r.get("model_specific")
                                     or r.get("foreign_harness"))
                                and (r.get("campaign_arm") or "").startswith(CAMPAIGN),
                     "jobs": header.get("jobs") or 1, "obs": obs, "secs": secs})
    return manifest, runs


def load_est_s() -> dict:
    """{unit id: est_s} from the v5 manifest: the timing fallback for a model
    whose sibling rows recorded no elapsed time."""
    with open(v5_board.MANIFEST) as f:
        return {u["id"]: u.get("est_s") for u in json.load(f)["units"]}


def rasch(units, runs, iters=6000, lr=0.02):
    """Joint ML 1PL with a ridge on both sides; masked cells. Returns
    ({run id: theta}, {unit: b})."""
    U, N = len(units), len(runs)
    th, b = [0.0] * N, [0.0] * U
    cells = [[(j, 1.0 if r["obs"][u] else 0.0) for j, u in enumerate(units) if u in r["obs"]]
             for r in runs]
    for _ in range(iters):
        gth = [-RIDGE * t for t in th]
        gb = [-RIDGE * x for x in b]
        for i, cs in enumerate(cells):
            for j, x in cs:
                p = 1 / (1 + math.exp(-(th[i] - b[j])))
                gth[i] += x - p
                gb[j] -= x - p
        th = [t + lr * g for t, g in zip(th, gth)]
        b = [x + lr * g for x, g in zip(b, gb)]
        m = sum(b) / U
        b = [x - m for x in b]
    return {r["id"]: th[i] for i, r in enumerate(runs)}, dict(zip(units, b))


def select():
    manifest, runs = load_runs()
    units = list(manifest)
    theta, bdiff = rasch(units, runs)
    est_s = load_est_s()
    best = {(r["model"], r.get("weights_id")): r["id"] for r in v5_board.build()["best"]
            if not r["reference"]}
    out = []
    for key, ranked in best.items():
        wid = key[1]
        if wid not in PLAN:
            raise SystemExit(f"{wid}: a ranked model this plan does not know; add it to PLAN")
        tag, arm, machine = PLAN[wid]
        sib = [r for r in runs if r["key"] == key and r["sibling"]]
        if not sib:
            raise SystemExit(f"{wid}: no sibling rows in {CAMPAIGN} (ranked row {ranked}); the rule "
                             "needs at least one: add the row to the campaign or exclude the model")
        th = sum(theta[r["id"]] for r in sib) / len(sib)
        p = {u: 1 / (1 + math.exp(-(th - bdiff[u]))) for u in units}
        seen = {u: [r["obs"][u] for r in sib if u in r["obs"]] for u in units}
        differs = {u for u in units if not seen[u] or (any(seen[u]) and not all(seen[u]))}
        band = {u for u in units if P_LO <= p[u] <= P_HI}
        uset = differs | band
        done = set(ALREADY.get(tag, []))
        torun = uset - done
        fixed = {u: seen[u][0] for u in units if u not in uset | done}
        # timing: mean valid elapsed over siblings at the repeats' concurrency
        jobs = JOBS[machine]
        tsib = [r for r in sib if r["jobs"] == jobs] or sib
        allsecs = [s for r in tsib for s in r["secs"].values()]
        mean_all = sum(allsecs) / len(allsecs) if allsecs else None
        t = {}
        for u in uset | done:
            xs = [r["secs"][u] for r in tsib if u in r["secs"]]
            # no timed sibling row at all: the manifest's own estimate
            t[u] = (sum(xs) / len(xs) if xs else mean_all if mean_all is not None
                    else float(est_s.get(u) or 0.0))
        unit_s = sum(t[u] for u in torun)
        if not torun:
            wall_rep = 0.0
        elif machine == "spark":
            wall_rep = max(SPARK_PACK * unit_s / jobs, max(t[u] for u in torun)) / 3600 + OVERHEAD_H
        else:
            wall_rep = unit_s / 3600 + OVERHEAD_H
        out.append({
            "weights_id": wid, "model": key[0], "tag": tag, "arm": arm, "machine": machine,
            "ranked_row": ranked, "siblings": [r["id"] for r in sib],
            "theta": round(th, 3),
            "units": sorted(uset, key=units.index),
            "n": len(uset), "n_repeated": len(uset | done), "n_differs": len(differs), "n_band": len(band),
            "n_band_only": len(band - differs), "n_differs_only": len(differs - band),
            "fixed_pass": sum(1 for v in fixed.values() if v),
            "fixed_fail": sum(1 for v in fixed.values() if not v),
            # what the fixed units' assumption costs, by the Rasch model's own reading
            "fixed_bias": round(sum((1.0 if fixed[u] else 0.0) - p[u] for u in fixed), 2),
            "fixed_sd_missing": round(math.sqrt(sum(p[u] * (1 - p[u]) for u in fixed)), 2),
            "already_repeated": sorted(done, key=units.index),
            "to_run": sorted(torun, key=units.index), "n_to_run": len(torun),
            "unit_s_per_repeat": round(unit_s),
            "wall_h_per_repeat": round(wall_rep, 2),
            "wall_h_k5": round(K * wall_rep, 1),
            "unit_h_k5": round(K * unit_s / 3600, 1),
            "timing_rows": [r["id"] for r in tsib],
        })
        if wid in SERVE_OVERRIDE:
            out[-1]["serve_override"] = SERVE_OVERRIDE[wid]
    return manifest, out


def write_manifests(sets, outdir):
    with open(v5_board.MANIFEST) as f:
        man = json.load(f)
    os.makedirs(outdir, exist_ok=True)
    for s in sets:
        keep = set(s["to_run"])
        if not keep:
            continue
        m = dict(man)
        m["description"] = (f"TEMP (untracked, campaign.py): solve-rate uncertain set of {s['model']} "
                            f"({s['weights_id']}), {len(keep)} units to repeat, rule of "
                            "docs/reports/SOLVE_RATE_PLAN-2026-12-21.md (evals/solve_rate/sets-2026-12-21.json)")
        m["units"] = [u for u in man["units"] if u["id"] in keep]
        # A handful of units covers no floor: relax it to zero the way
        # campaign.write_sub_manifest does, or run_eval refuses the suite
        # at start (2026-12-23: every Spark repeat, 1 s each).
        m["coverage_floor"] = {k: 0 for k in man.get("coverage_floor") or {}} or {
            "cell_min": 0, "categories": 0, "languages": 0}
        assert len([u for u in m["units"] if u.get("role", "scored") == "scored"]) == len(keep), s["tag"]
        with open(os.path.join(outdir, f"_lost-sr-{s['tag']}.json"), "w") as f:
            json.dump(m, f, indent=1)
            f.write("\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json")
    ap.add_argument("--manifests")
    a = ap.parse_args()
    manifest, sets = select()
    print(f"{'tag':9} {'mach':5} {'arm':11} {'theta':>6} {'|U|':>4} {'D':>3} {'R':>3} {'Ronly':>5} "
          f"{'fix+':>4} {'fix-':>4} {'bias':>5} {'sdmiss':>6} {'run':>4} {'h/rep':>6} {'wall k5':>7}")
    for s in sets:
        print(f"{s['tag']:9} {s['machine']:5} {s['arm']:11} {s['theta']:+6.2f} {s['n']:4} {s['n_differs']:3} "
              f"{s['n_band']:3} {s['n_band_only']:5} {s['fixed_pass']:4} {s['fixed_fail']:4} "
              f"{s['fixed_bias']:+5.2f} {s['fixed_sd_missing']:6.2f} {s['n_to_run']:4} {s['wall_h_per_repeat']:6.2f} {s['wall_h_k5']:7.1f}")
    for s in sets:
        if s.get("serve_override"):
            print(f"{s['tag']}: {s['serve_override']}")
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"rule": {"p_band": [P_LO, P_HI], "k": K, "seeds": SEEDS, "ridge": RIDGE,
                                "doc": "docs/reports/SOLVE_RATE_PLAN-2026-12-21.md"},
                       "units": list(manifest), "sets": sets}, f, indent=1)
            f.write("\n")
    if a.manifests:
        write_manifests(sets, a.manifests)


if __name__ == "__main__":
    main()
