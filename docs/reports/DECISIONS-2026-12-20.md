# Decision log, 2026-12-20

> One entry per decision taken on 2026-12-20 (PST, UTC-8), in the format of
> [DECISIONS-2026-11-25.md](DECISIONS-2026-11-25.md): the decision, who took
> it, the reason, the evidence, what it costs, the alternatives and why they
> lost, and the rollback.

## Contents

1. [DeepSeek-V4.1-Flash-1214-DERISKED is the Spark pair default](#1-deepseek-v41-flash-1214-derisked-is-the-spark-pair-default)
2. [The Spark pair serves it by default: beast-spark dsd, recipe v1.5.2](#2-the-spark-pair-serves-it-by-default-beast-spark-dsd-recipe-v152)
3. [Vision on for DERISKED, for beast-noca](#3-vision-on-for-derisked-for-beast-noca)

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
ranked reading is on v1.4.1. *(Added 2026-12-21: the v5 reading on v1.5.2 is
`DS1214D-T2-H11-CACHE-V152`, 65/71, SCORE 89.7: the same count, 4 units gained
and 4 lost against the v1.4.1 row, inside the spread of a repeat; the ranked row
and this entry stay on v1.4.1 by its higher SCORE.)*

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

## 2. The Spark pair serves it by default: beast-spark dsd, recipe v1.5.2

> **Superseded in part on 2026-12-24 (see the [addendum](#addendum-2026-12-24-recipe-v161) below):** the pair serves
> the same model, still through `beast-spark dsd`, on Mia's 1214 recipe **v1.6.1**. The record below stands.

**Decision (Max, 2026-12-20 ~14:40 and ~15:10 PST).** The pair serves
DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) by default, on
Mia's two-Spark 1214 recipe at its latest release, **v1.5.2** (`f8a3630`, tag v1.5.2 =
upstream HEAD on 2026-12-20; image `tensorfold-dsv41:dsv41-mul1-tp2-d8a2bd6625aa`), not on
v1.4.2, where its rows were measured. DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2,
2.9 bpw) stays the one-command rollback. Nothing is deleted.

**How.** `beast-spark dsd` (`beastdsd`) serves the adopted recipe `dsv41-1214d` and
makes it the boot selection: its unit, which has no `[Install]` section, is linked into
`~/.config/systemd/user/default.target.wants` (what `systemctl --user add-wants` does)
and 1017's and GLM's units are disabled. `beast-spark ds` (`beastds`) and `beast-spark glm`
remove the link once they serve. `boot-check` points `openbeast.conf` at the selection.
`AGENT_PROFILE=deepseek-best` (the T2 setup) stays in `openbeast.conf`; clients follow
the served id through `/api/slot`. Runbook:
[SPARK_HYDRA](../SPARK_HYDRA.md#the-default-deepseek-v41-flash-1214-derisked).

**The recipe upgrade.** `~/openbeast-runs/ds1214d-v152-window.sh` on spark-1 moved the
DERISKED clone from v1.4.2 (`e3eaf5b`) to v1.5.2. v1.4.3 to v1.5.2 changed no prepared
key, session identity or served id; v1.4.3's opt-in thinking caps and loop guard stay
pinned off (`THINKING_BUDGET_LOW/MEDIUM=0`, `LOOP_GUARD=0`); v1.4.6 to v1.5.2 defaults are
taken as shipped (`MAX_TOKENS` 262,144 when a request omits it, `GRAPHS_MAX` 24,
`PROGRAMS_MAX` 64, derived runtime floors, the v1.5.2 memory-reclaim defaults);
`POOL_TOKENS` stays 786,432. In the window, v1.5.2 passed conformance, the canary and
`prompt_reuse` with sessions on, and freed 2.4 / 2.3 GiB MemAvailable on spark-1 /
spark-2 against v1.4.2 measured in the same window (8.4 / 8.4 GiB after load against
5.9 / 6.1). There is **no v5 reading on v1.5.2 yet**. *(Added 2026-12-21: it is
`DS1214D-T2-H11-CACHE-V152`, 65/71, SCORE 89.7; [RESULTS](../RESULTS.md).)*

**Rollback.** The model: `beast-spark ds` (DeepSeek-V4.1-Flash-1017). The recipe, to
v1.4.2: `beast-spark ds`, `git checkout -B main e3eaf5b` in the clone, `prepare.sh`,
then `beast-spark dsd` (SPARK_HYDRA, "Recipe rollback").

<a id="addendum-2026-12-24-recipe-v161"></a>**Addendum 2026-12-24: recipe v1.6.1.** On Max's word of 2026-12-23
("mia updated her 2x recipe, please update our engine and all after this next run"), the pair's default,
DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), moved to Mia's 1214 recipe **v1.6.1**
(`1035d44`; image `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562`) in the window of 2026-12-24 (06:06 to 07:18 PST),
still served by `beast-spark dsd` (unit `beast-recipe-dsv41-1214d`). Evidence: **DS1214D-T2-H11-CACHE-V161, 64/71,
SCORE 90.8**, inside the v1.5.2 solve rate's 90% range (E 64.2, 62.4 to 66.0): no regression. beast-gate's tool-schema
pass is off for this serve (`GATE_SCHEMA_COMPAT=0`, 2026-12-24). Rollback: the model, unchanged, `beast-spark ds`
(DeepSeek-V4.1-Flash-1017, Mia EXL3 EAQ v1.1-v2, 2.9 bpw); the recipe, to v1.5.2 (`f8a3630`), a re-prepare of about
1 h because its prepared folder was deleted on 2026-12-24, with `GATE_SCHEMA_COMPAT` set back to 1
([SPARK_HYDRA](../SPARK_HYDRA.md#recipe-rollback-v161-to-v152)). Record:
[MIA_1214_RECIPE_V161-2026-12-23.md](MIA_1214_RECIPE_V161-2026-12-23.md).

## 3. Vision on for DERISKED, for beast-noca

**Decision (Max, 2026-12-20 evening).** Turn on Mia's vision sidecar for the
default serve, so that NVIDIA NOCA ([BEAST_NOCA.md](../BEAST_NOCA.md)) can use
DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) both to
plan and to act on screenshots. The alternative, Qwen3.8 27B Vision on the
RTX 5090, would have displaced the 5090 default.

**Applied 21:51 PST**, after Max released the Sparks, in the untracked
`scripts/local.sh` of the DERISKED clone (backup
`local.sh.bak-20261220-novision`), then a restart of
`beast-recipe-dsv41-1214d.service` under the model-switch lock. The serve was
back in 5.5 minutes:

```
VISION=1                 # was 0
VISION_ON_WORKER=1       # sidecar dsv41-vision on spark-2, off the command center host
VISION_IDLE_UNLOAD_S=60  # weights unloaded after 60 s idle; no preload at boot
VISION_MAX_IMAGES=8      # bounds peak embedding memory
```

**Measured in the window:**

| Check | Result |
|---|---|
| Image understanding through beast-gate | correct on a 64x32 probe (x3), on 4 and on 8 screenshots of 1280x800 (9 s for 4) |
| Vision weights | 0.90 GiB of shard 41 (`vision.*`, `aligner.*`); the sidecar reports 0.98 GiB CUDA allocated; load 5.5 s |
| MemAvailable after boot | spark-1 9.0 GiB, spark-2 8.5 GiB |
| spark-2 at worst | 5.86 GiB (probes), 4.93 GiB (4 screenshots), 4.96 GiB (8 screenshots): above the 3.5 GiB floor |
| spark-2 idle (weights unloaded) | 7.0 GiB; the sidecar keeps about 1 GiB of CUDA runtime |
| spark-1 | 8.7-9.0 GiB throughout (the sidecar is on spark-2) |
| memguard | no event |
| Tool calls | unchanged (`bash {"command":"ls"}` round trip) |

The old note "no 6 GiB vision sidecar beside the command center" overstated
the cost: the weights are 0.9 GiB and the process keeps about 1 GiB idle.

**Rollback.** `VISION=0` in `local.sh` (or restore the backup), then
`systemctl --user restart beast-recipe-dsv41-1214d.service` under
`flock ${XDG_RUNTIME_DIR:-/tmp}/spark-model.lock`. No v5 row is affected:
eval requests carry no images.

