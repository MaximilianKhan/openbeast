#!/usr/bin/env python3
"""E33 addendum — model-vs-base separation at 27B.
Same recipe on both models (one llama-quantize step from BF16, our
48-chunk wikitext imatrix, MTP pin blk.64=q5_k, Q2_K): heretic (h27b-Q2K)
vs Qwen3.8 (q38-27b-Q2K-ours). Reference rows: Qwen3.8 UD-Q2_K_XL (Unsloth
recipe) to show how much of the earlier same-d gap was the base recipe.

Per-kind contrasts are PAIRED by tensor name (the two models share every
tensor name): d_t = cap_q38[t] - cap_heretic[t], bootstrap of mean(d_t)
over tensors. Equivalence is judged against a margin stated before the
paired rerun (MARGIN, absolute capture): a kind is "equivalent" when its
paired 95% CI lies inside +-MARGIN. A CI that merely spans zero is not
evidence of equality. (Before 2026-12-26 the contrast resampled the two
lanes independently and the verdict read "CI spans zero" as equality.)

Writes addendum_summary.txt (or --out PATH); --points PATH overrides the
points.csv location."""
import argparse
import csv
import os
from collections import defaultdict
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("OPENBEAST_ROOT") or HERE.parents[3])
ap = argparse.ArgumentParser()
ap.add_argument("--points", default=str(REPO / "research/lowrank/data/spectra-e33/points.csv"))
ap.add_argument("--out", default=str(HERE / "addendum_summary.txt"))
ARGS = ap.parse_args()
PTS = ARGS.points
MARGIN = 0.01   # equivalence margin, absolute capture (stated 2026-12-26)
LANES = {"h27b-Q2K": "heretic Q2_K(ours)", "q38-27b-Q2K-ours": "Qwen3.8 Q2_K(ours)",
         "q38-27b-UD-Q2KXL": "Qwen3.8 UD-Q2_K_XL"}
rng = np.random.default_rng(0)
rows = [r for r in csv.DictReader(open(PTS)) if r["config"] in LANES]
for r in rows:
    r["r"] = int(r["r"]); r["capture"] = float(r["capture"]); r["d_in"] = int(r["d_in"])
    r["wh"] = "fc" if r["whitener"].startswith("fc") else r["whitener"]
L = []
P = L.append
P("# E33 addendum — model-vs-base separation at d_model=5120 (same Q2_K recipe on both models)")
P(f"lanes: {LANES}; n tensors per lane: " + ", ".join(
    f"{c}={len(set(r['tensor'] for r in rows if r['config']==c))}" for c in LANES))
# 1. mean capture + prefactors
P("\n## mean capture over tensors, and prefactor c (c_model = cap·5120/r ; c_in = mean cap·d_in/r)")
for wh in ("diag", "fc"):
    for rk in (64, 128):
        P(f"  {wh:4s} r={rk:3d}: " + "  |  ".join(
            f"{LANES[c]}: cap={np.mean([r['capture'] for r in rows if r['config']==c and r['wh']==wh and r['r']==rk]):.3f} "
            f"c_model={np.mean([r['capture'] for r in rows if r['config']==c and r['wh']==wh and r['r']==rk])*5120/rk:.1f} "
            f"c_in={np.mean([r['capture']*r['d_in']/rk for r in rows if r['config']==c and r['wh']==wh and r['r']==rk]):.1f}"
            for c in LANES))
# 2. per kind, same-recipe delta: paired by tensor name, bootstrap CI of the
#    mean per-tensor difference, judged against +-MARGIN (UD delta for reference)
P(f"\n## per kind: Qwen3.8(ours) − heretic(ours), paired by tensor, mean of d_t, 95% bootstrap CI;"
  f" EQ = CI inside ±{MARGIN}  [UD-Q2_K_XL − heretic in brackets, paired]")


def by_tensor(c, wh, rk, kd):
    return {r["tensor"]: r["capture"] for r in rows
            if r["config"] == c and r["wh"] == wh and r["r"] == rk and r["kind"] == kd}


res = {}
for wh in ("diag", "fc"):
    for rk in (64, 128):
        kinds = sorted(set(r["kind"] for r in rows))
        for kd in kinds:
            a = by_tensor("h27b-Q2K", wh, rk, kd)
            b = by_tensor("q38-27b-Q2K-ours", wh, rk, kd)
            u = by_tensor("q38-27b-UD-Q2KXL", wh, rk, kd)
            common = sorted(set(a) & set(b))
            if not common:
                continue
            d = np.array([b[t] - a[t] for t in common])
            boots = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(1000)]
            lo, hi = np.percentile(boots, [2.5, 97.5])
            sig = "*" if (lo > 0 or hi < 0) else " "
            eq = "EQ" if (-MARGIN < lo and hi < MARGIN) else "  "
            cu = sorted(set(a) & set(u))
            du = float(np.mean([u[t] - a[t] for t in cu])) if cu else float("nan")
            res[(wh, rk, kd)] = (np.mean([a[t] for t in common]), np.mean([b[t] for t in common]),
                                 lo, hi, du, len(common))
            P(f"  {wh:4s} r={rk:3d} {kd:9s}: n={len(common):3d}  heretic {res[(wh, rk, kd)][0]:.3f}  "
              f"Qwen3.8 {res[(wh, rk, kd)][1]:.3f}  Δ={d.mean():+.4f} [{lo:+.4f},{hi:+.4f}]{sig} {eq}   "
              f"[UD Δ={du:+.3f}]")
# 3. tally
P("\n## tally: kinds where the paired difference is significant (CI excludes 0), and kinds"
  f" equivalent within ±{MARGIN} (CI inside the margin)")
for wh in ("diag", "fc"):
    for rk in (64, 128):
        ks = [(kd, v) for (w, r_, kd), v in res.items() if w == wh and r_ == rk]
        pos = [kd for kd, v in ks if v[2] > 0]; neg = [kd for kd, v in ks if v[3] < 0]
        eqk = [kd for kd, v in ks if -MARGIN < v[2] and v[3] < MARGIN]
        P(f"  {wh:4s} r={rk:3d}: Qwen3.8 higher at {len(pos)}/{len(ks)} kinds {pos}; lower at {len(neg)}/{len(ks)} {neg}; "
          f"equivalent at {len(eqk)}/{len(ks)}")
widest = max((max(abs(v[2]), abs(v[3])) for v in res.values()), default=float("nan"))
P(f"  largest |paired CI bound| over all {len(res)} contrasts: {widest:.4f}"
  f"  (all differences lie within ±{widest:.4f}, paired 95% CI)")
# 4. within-model rank exponent, same recipe
P("\n## within-model rank exponent b_r (per-tensor log-log slope, r in [32,256]), same recipe")
for wh in ("diag", "fc"):
    for c in LANES:
        byt = defaultdict(list)
        for r in rows:
            if r["config"] == c and r["wh"] == wh and 32 <= r["r"] <= 256:
                byt[r["tensor"]].append((np.log(r["r"]), np.log(r["capture"])))
        sl = [np.polyfit(*zip(*v), 1)[0] for v in byt.values() if len(v) >= 4]
        if sl:
            P(f"  {wh:4s} {LANES[c]:20s}: b_r = {np.mean(sl):.2f} ± {np.std(sl):.2f} (n={len(sl)})")
Path(ARGS.out).write_text("\n".join(L) + "\n")
print("\n".join(L))
