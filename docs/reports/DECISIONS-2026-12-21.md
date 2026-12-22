# Decision log, 2026-12-21

> One entry per decision taken on 2026-12-21 (PST, UTC-8), in the format of
> [DECISIONS-2026-11-25.md](DECISIONS-2026-11-25.md): the decision, who took
> it, the reason, the evidence, what it costs, the alternatives and why they
> lost, and the rollback. Max answered five questions about how the v5 board
> scores and ranks; all five are recorded here.

## Contents

1. [LANG counts every multi-language task, and the order moves](#1-lang-counts-every-multi-language-task-and-the-order-moves)
2. [Confidence tiers beside the ranks](#2-confidence-tiers-beside-the-ranks)
3. [A solve-rate and reliability headline with adaptive repeats: queued](#3-a-solve-rate-and-reliability-headline-with-adaptive-repeats-queued)
4. [A model still ranks by its best run](#4-a-model-still-ranks-by-its-best-run)
5. [One universal benchmark: no retired or harder tasks per tier](#5-one-universal-benchmark-no-retired-or-harder-tasks-per-tier)

---

## 1. LANG counts every multi-language task, and the order moves

**Decision.** On the v5 board, LANG (the language-breadth half of SCORE,
weight 0.25) is taken over **every** multi-language base task, each with its
difficulty weight, a task with p of its k ports passed earning p/k of it and
an unsolved one earning 0. SOLVE, the weights, the v4 rule and every pass
count stay as they were. The board, the README and the website take the new
order.

**When / who.** 2026-12-21, Max: "fix the LANG fix now ... move the order on
the repo and website".

**Reason.** Before, LANG averaged only over the multi-language tasks with at
least one pass. A first, partial pass added a small p/k term to that average,
so SCORE could fall while SOLVE rose: on the board of 2026-12-14, 108 (run,
failed unit) cases had the property that turning that one fail into a pass
would lower the row's SCORE, and Qwen4 ranked below Inkling for solving task
168 in 2 of 6 languages where Inkling solved none. A score that can punish a
pass is not a capability measure. Since the fix SCORE is monotonic in passes:
turning any fail of a run into a pass never lowers its SOLVE, LANG or SCORE
(`tests/test_scoring.py` checks it on random runs, `tests/test_v5_board.py`
on every fail of every committed run).

**Evidence.** 45 of the 92 board runs change SCORE (`evals/v5_board.py
--json`, before and after). The ranked order, old to new (SCORE, passes):

| # | Before | After |
|---:|---|---|
| 1 | DS1214D-T2-H11-CACHE-V141 94.9, 65 | DS1214D-T2-H11-CACHE-V141 94.9, 65 |
| 2 | DS-T2 94.9, 65 | DS-T2 94.9, 65 |
| 3 | DS1214-T2NN-H11-CACHE-V145 93.2, 65 | DS1214-T2NN-H11-CACHE-V145 93.2, 65 |
| 4 | HY4-T2 83.4, 60 | HY4-T2 83.4, 60 |
| 5 | GLM-T2-H11 82.8, 59 | GLM-T2-H11 82.8, 59 |
| 6 | INK-T2-STOCK-H11 79.1, 52 | **Q4-T2-H11 78.0, 54** (the shipped 5090 default) |
| 7 | Q4Q5S-T2 78.8, 54 | INK-T2-STOCK-H11 76.4, 52 |
| 8 | Q4-T2-J4-AL-H11 78.7, 52 | Q4Q5S-T2 75.9, 54 |
| 9 | INK-T2-SC117-H11 76.8, 51 | **Q4Q5-T2 75.5, 53** (in place of Q4Q5-T2-H11) |
| 10 | Q4Q5-T2-H11 76.7, 55 | INK-T2-SC117-H11 74.1, 51 |
| 11 | INK-T2 76.5, 49 | Q4Q8-T2 72.9, 52 |
| 12 | Q4Q8-T2 75.8, 52 | Q38U-T2 72.2, 51 |
| 13 | Q38U-T2 75.0, 51 | INK-T2 70.6, 49 |
| 14 | Q4ST-T2-H11 68.3, 44 | Q4ST-T2-H11 66.2, 44 |

The Spark rows and the DeepSeek, Hy4 and GLM ranked rows do not move. The
Qwen4 Mix-33G ranked row is the shipped default, Q4-T2-H11, again (the
planning-lines row Q4-T2-J4-AL-H11 reads 76.1); the SC117 Q5 build's ranked
row is its harness9 run, Q4Q5-T2. Inkling Derisked falls below Qwen3.8 (LANG
65.3 against 72.0 at the same SOLVE).

**What it costs.** SCOREs quoted in dated documents no longer match the
board. Live docs carry the new figure (and the old one where a past rank
depended on it); dated reports keep the figures they were written with, and
`docs/HARNESS_NOTES.md` says so at its head. The website's board needs a
resync (a separate change in the website repository).

**Alternatives.** Keep the old rule and document the non-monotonicity (the
state of 2026-12-14 to 2026-12-21): rejected, a pass must never cost. Drop
LANG from SCORE: rejected, language breadth is half of what the variants
measure.

**Rollback.** Revert the commit "v5 LANG: count every multi-language base, an
unsolved one at 0" (`evals/scoring.py`, `compute_solve_breadth`) and
regenerate with `python3 evals/v5_board.py --write`.

## 2. Confidence tiers beside the ranks

**Decision.** Every ranked row keeps its rank number and also gets a
**tier**: rows in one tier are neighbours the board cannot tell apart with
confidence. Shown in the board's Tier column, with a note under the board,
and in `--json` (`tier` on each ranked row, `tiers` with the details) for the
website.

**When / who.** 2026-12-21, Max: "show tiers with rankings".

**The rule** (`evals/v5_board.py`, `confidence_tiers`). Walk the ranked rows
in rank order (the reference ceiling is not tiered). A row joins the current
tier unless the tier's first row beats it with probability above 0.90; then
it starts the next tier (exactly 0.90 stays). The probability is a paired
bootstrap over the 34 base tasks (bases drawn with replacement, a base's
language ports together, every row on the same draws, SCORE recomputed on
each draw) plus run-to-run noise N(0, 2σ²) on the difference, integrated
exactly. σ comes from the board's replicate pairs: σ = sqrt(mean(d²) / 2) over
the SCORE differences of the 12 seed and serving repeats, **2.67 SCORE**.
20,000 draws from a fixed seed, standard library only: the same board always
prints the same tiers, and a test checks another seed gives the same.

**Evidence: the board on 2026-12-21.**

| Tier | Rows (rank) | Where it begins |
|---:|---|---|
| 1 | DS1214D-T2-H11-CACHE-V141 (1), DS-T2 (2), DS1214-T2NN-H11-CACHE-V145 (3) | |
| 2 | HY4-T2 (4), GLM-T2-H11 (5), Q4-T2-H11 (6), INK-T2-STOCK-H11 (7), Q4Q5S-T2 (8) | P 0.975 that tier 1's first row is above HY4-T2 |
| 3 | Q4Q5-T2 (9), INK-T2-SC117-H11 (10), Q4Q8-T2 (11), Q38U-T2 (12), INK-T2 (13) | P 0.906 that HY4-T2 is above Q4Q5-T2 |
| 4 | Q4ST-T2-H11 (14) | P 0.915 that Q4Q5-T2 is above it |

The boundary nearest the threshold, tier 3's, reads 0.903 to 0.913 across
seeds: a new row or a rerun can move it, and the tier says exactly that.

**What it costs.** A Tier column in the generated board (the website's sync
checks the board's header, so it needs the column too). About half a second
of board build.

**Cautions, recorded with the rule.** The leader of a tier is the best of a
model's measured configurations (decision 4), which favours a model with
many rows; and the bootstrap's spread over tasks already holds some run
noise, so adding σ makes the tiers a little wider, never narrower.

**Rollback.** Revert the commit "v5 board: confidence tiers beside the ranks"
and regenerate.

## 3. A solve-rate and reliability headline with adaptive repeats: queued

**Decision.** A headline built on solve rate and reliability, with repeats
of a row run adaptively where the board cannot separate neighbours, is
wanted, and is **queued**: a separate plan is being written. Nothing on the
board changes for it today.

**When / who.** 2026-12-21, Max.

## 4. A model still ranks by its best run

**Decision.** `best_per_model` keeps its selection rule: of the rows that may
rank (not a repeat, a budget reading, a one-model reading or a foreign
harness), a model's highest SCORE is its ranked row. The tiers (decision 2)
are computed on those rows.

**When / who.** 2026-12-21, Max: keep ranking each model by its best run.

**Alternatives.** Rank by the mean of a model's comparable runs, or by its
shipped setup: not taken. The selection effect of a best-of-several row is
stated beside the tiers instead.

## 5. One universal benchmark: no retired or harder tasks per tier

**Decision.** No easy units are retired and no harder top-tier tasks are
added: every tier is measured on the same 71 units, one universal benchmark
for every model.

**When / who.** 2026-12-21, Max.

**Reason.** A tier is about the evidence that separates rows, not a league
with its own questions; one question set keeps every row comparable with
every other.
