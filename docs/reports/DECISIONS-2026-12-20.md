# Decision log, 2026-12-20

> One entry per decision taken on 2026-12-20 (PST, UTC-8), in the format of
> [DECISIONS-2026-11-25.md](DECISIONS-2026-11-25.md): the decision, who took
> it, the reason, the evidence, what it costs, the alternatives and why they
> lost, and the rollback.

## Contents

1. [DeepSeek-V4.1-Flash-1214-DERISKED is the Spark pair default](#1-deepseek-v41-flash-1214-derisked-is-the-spark-pair-default)

---

## 1. DeepSeek-V4.1-Flash-1214-DERISKED is the Spark pair default

**Decision.** The DGX Spark pair's shipped default model changes from
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the default since
2026-11-18 (its T2 agent setup since 2026-11-19, board row `DS-T2`), to
**DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)**
with the same agent setup, `AGENT_PROFILE=deepseek-best` (campaign arm T2).
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) stays the pair's
**rollback**. The board's `"defaults"` entry for the pair names the ranked
row of the new weights, `DS1214D-T2-H11-CACHE-V141`, and the new default is
**#1 on the v5 board**.

**When / who.** 2026-12-20, about 14:40 PST, Max. The instruction: make
DeepSeek-V4.1-Flash-1214-DERISKED the #1 row and the default model of the
Spark pair, on the website and in the repository. It replaces the decision
of 2026-12-18 that made `DS-T2` #1 (after `DS-T2-FA-H11` was tagged
model-specific).

**Reason.** Max's call, in line with the model policy (stock allowed,
uncensored preferred: honest, neutral answers for professionals). On the
suite the two models read the same at T2's budget.

**Evidence (v5, 71 units, single seed on every row).**

| Row | Weights | Recipe | Passed | SCORE | Role |
|---|---|---|---:|---:|---|
| `DS1214D-T2-H11-CACHE-V141` | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | Mia two-Spark 1214 recipe v1.4.1 (3f1096c) | 65/71 | 94.9 | ranked row, the default's entry |
| `DS1214D-T2-H11-CACHE-V142` | the same | v1.4.2 (e3eaf5b) | 63/71 | 90.3 | the same T2 on the next recipe revision; listed |
| `DS1214D-T2-H11-CACHE-V142-W8` | the same | v1.4.2 (e3eaf5b) | 67/71 | 97.8 | four times the unit wall; a budget reading, never ranked |
| `DS-T2` | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | — (harness9) | 65/71 | 94.9 | the previous default, now the rollback |

The 1017 pack's four same-setup T2 readings span 61 to 65, so two units
either way is inside the spread of a repeat. `DS1214D-T2-H11-CACHE-V141` and
`DS-T2` tie on passes and on SCORE.

**What the board says, and what the pair serves.** Default since
2026-12-20; it serves on Mia's two-Spark recipe **v1.5.2**, which has no v5
reading yet; the ranked reading is the **v1.4.1** run
(`DS1214D-T2-H11-CACHE-V141`), the higher SCORE of the two measured recipe
revisions under the board's rule for recipe revisions. The same T2 on
v1.4.2 read 63/71: 1 unit gained and 3 lost, all four at the edge of the
3,600 s wall in one run or the other
([MIA_1214_RECIPE_V142-2026-12-16](MIA_1214_RECIPE_V142-2026-12-16.md)).
The board's `"defaults"` note and the ranked row's note say this.

**The board rule this needed (minimal).** The board ranks by SCORE, then
passes. Between the ranked rows of two models at the same SCORE and passes,
`evals/v5_board.py` had fallen back to the model key, which listed `DS-T2`
first. From 2026-12-20 such an exact tie goes to the row a platform
currently ships as its default (`best_per_model`, module docstring "A TIE
GOES TO THE SHIPPED DEFAULT"). Nothing else changes: a default is never
lifted above a higher SCORE or more passes; the choice of each model's
ranked row is untouched; seed and serving replicates, budget readings,
model-specific rows and foreign-harness rows still never rank, and
`defaults_problems()` still refuses any of them as a default. The portable
rule of 2026-12-18 holds: the ranked row is T2, a setup that runs on every
served model. Every generated block (board, highest reading, every run,
shipped defaults) now marks a current default's row with "the ... default
since ...".

**What it costs.** Nothing measured on the suite at equal budget (the same
count and SCORE). The served recipe (v1.5.2) has no v5 reading yet; the
ranked reading is on v1.4.1.

**Alternatives.** Name the v1.4.2 row (`DS1214D-T2-H11-CACHE-V142`, 63/71)
in the `"defaults"` entry: it is not the served recipe either, it is not
the ranked row of the weights, and the instruction names the ranked row. Rank
the default first regardless of SCORE: rejected, the board stays a SCORE
ranking and the rule decides exact ties only.

**Rollback.** Point `board.json` `"defaults"` (spark-pair) back at `DS-T2`
(its `"previous"` entry) and regenerate with `python3 evals/v5_board.py
--write`; on the Sparks, switch the served model back to
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the runbook's
DeepSeek path ([SPARK_HYDRA](../SPARK_HYDRA.md)).
