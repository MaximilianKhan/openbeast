# Solve-rate campaign: the plan (2026-12-21)

> **Status (2026-12-25).** The plan's rule and spec stand; its estimates and
> queue state are superseded. The Spark default is done
> ([SOLVE_RATE_DS1214D-2026-12-24](SOLVE_RATE_DS1214D-2026-12-24.md): 28.9 h,
> about 5.8 h per repeat, against the 18.9 h and 3.78 h of section 2.2, because
> the six 168_linearizability_kv variants share one fixture and run in a chain;
> the sets of 1017 and stock 1214 hold all six, so plan about 6 h per repeat
> for them). The 5090 queue has run since 2026-12-24 10:38 PST, not the
> section 4 start ([SOLVE_RATE_5090-2026-12-25](SOLVE_RATE_5090-2026-12-25.md),
> docs/TODO.md). The board code of section 3 is in `evals/v5_board.py`.
> Qwen4 Mix-33G's ranked row is Q4-T2-H11 again since the LANG fix of
> 2026-12-21 (Q4-T2-J4-AL-H11 below); its set is unchanged, because U(m) is
> built from every sibling row (Q4-T2-H11 among them) and not from the ranked
> row, and the repeats run the Q4_T2 setup either way. A fifth bias of the
> fixed-unit assumption is added in section 2.3.

Max approved this on 2026-12-21. The v5 board headline becomes **expected
solve rate with a range, plus reliability**, and it is measured with
**adaptive repeats**. His other answers stand:

- Ranking stays by each model's best run.
- Every model gets every question. All 71 units count for every model, and no
  unit is retired or added: one universal benchmark.

This report covers four things:

- the rule that picks which units to repeat (section 2);
- how the headline numbers are computed (section 3, a spec; the board code
  comes later);
- the queue on each machine (section 4);
- the launchers, which are queued and **not started** (section 5).

Nothing here touches the era files, the board, `evals/scoring.py` or
`evals/v5_board.py`.

Inputs:

- the board at main `6f5b0511` (the 14 ranked rows of
  `python3 evals/v5_board.py --json` "best": 9 on the RTX 5090, 5 on the Spark
  pair);
- the flaky-set protocol of
  [LEFT-OFF-2026-12-20 §5](LEFT-OFF-2026-12-20.md#5-what-we-learned-about-the-plateau-2026-12-20-analysis),
  whose Qwen4 baseline (`Q4F_r1..r5`, seeds 1001 to 1005, arm `Q4_T2`) finishes
  on the 5090 tonight and is reused here, not rerun.

## 1. The idea in one paragraph

Each ranked model already has at least one full v5 run. Most units come out
the same on every run of a model: always solved or never solved. Repeating
those units teaches us nothing. Only the units whose outcome is uncertain
for that model are repeated, five times each with seeds 1001 to 1005. The
same seeds and the same k are used for every model, so pass^k and pass@k
compare across models. The total cost is about a third of three full repeats.

## 2. The rule: which units each model repeats

### 2.1 Definition

The rule is fixed before any repeat is read. It reads only the committed
board, through the board's own validity rules: infra rows and voided rows
are dropped, overflows are relabelled as fails, and exclusions are applied.

| Symbol | Meaning |
|---|---|
| siblings(m) | Every board row of the model's weights (same `model` and `weights_id`) in the `v5-thinking-first` campaign that is not the reference, not a budget reading (`budget_of`), not a model-specific setting and not a foreign harness. Seed and serving replicates **are** siblings: they are repeats of the same setup. |
| D(m) | Units whose valid outcome differs across siblings(m) (at least one pass and one fail), plus units that have no valid outcome there. |
| R(m) | Units whose **Rasch-predicted** pass probability for m lies in [0.1, 0.9]. A 1PL model is fitted over every non-reference board run (91 runs: budget, model-specific and foreign-harness rows and replicates included, because they all inform unit difficulty), with missing cells masked and a ridge of 0.01. m's ability is the mean of its siblings' abilities. |
| U(m) | D(m) ∪ R(m): the uncertain set, repeated k = 5 times. |

Why both halves:

- **D alone fails for single-row models.** Q4Q5S-T2 and Q4Q8-T2 have one row
  each, so nothing can differ, yet at their ability about 18 units sit near
  50/50.
- **R alone misses model-specific flakiness.** The 1PL model gives each unit
  one difficulty for every model, so it cannot see that 163_bigint_divmod
  flips for Qwen4 but not for DeepSeek.

Why the siblings come from one campaign: the earlier `v5-harness` ladder
(GLM-L0 to GLM-E) and the bare `L0` profile (Q38U-L0) differ because of
harness defects that were later fixed, not because of chance. Counting them
put 44 of GLM's 71 units in D. With the campaign rule it is 7.

The code is [`evals/solve_rate/select_sets.py`](../../evals/solve_rate/select_sets.py).
Its frozen output, with every set, sibling list and per-unit timing, is
[`evals/solve_rate/sets-2026-12-21.json`](../../evals/solve_rate/sets-2026-12-21.json).
Running the script on a later board applies the same rule to more rows. The
committed file is what this campaign runs.

**Qwen4's 32 units already measured.** The baseline's flaky set was chosen
earlier by a different rule: harness11 rows, budget readings included. U(Qwen4)
has 30 units. 29 of them are in the measured set; the 30th, 190_autograd_mlp
(never passed on harness11, passed on a harness9 row), is new. Three measured
units are outside U (123_nbody_d, 147_persistent_bst and 167_q15_biquad_f,
which flip only on budget rows). They are kept: more repeats never hurt. So
Qwen4 is repeated on 33 units, and only 190_autograd_mlp still has to run.
The rule does not read the baseline's repeats, and they do not change it.

The baseline finished on 2026-12-21 at 22:18
([Q4_FLAKY_BASELINE-2026-12-21](Q4_FLAKY_BASELINE-2026-12-21.md)).

- Its repeats read 19, 17, 18, 21 and 19 scored, out of 32.
- One pass is withheld after the integrity scan: Q4F_r1's 124_rkf45, so that
  unit reads 4/4.
  (Rescan 2026-12-26 under the rule that any network or package-install
  attempt withholds the pass: three more, Q4F_r1's 122_gemm_blocked_b and
  _c and Q4F_r3's 122_gemm_blocked_e; the repeats now read 17, 17, 17, 21
  and 19 scored. The sets file does not read the repeats, so it is
  unchanged.)
- Read the repeats with
  `evals/solve_rate/exclusions-q4flaky.json` (`ablation.py --exclusions`).
- Apply the same file wherever this campaign reads them.

### 2.2 Set sizes and cost

The repeats use the setup of the model's ranked row, on the harness11 tree at
one stream (5090) or `--jobs 4` (Spark).

Columns:

- **|U|**: units repeated. **To run**: of those, units not yet measured.
- **Fixed**: units used at their observed outcome, as pass / fail.
- **Bias** and **SD miss**: what the Rasch model says the fixed units cost
  (section 2.3).
- **h/repeat** and **5 repeats**: wall-clock hours on that machine.

Time per unit is the mean valid `elapsed_seconds` over the siblings at the
repeats' concurrency (the per-unit form of `mean_s`), with these adjustments:

- **5090:** the summed unit time plus 0.15 h per repeat for the serve start,
  probe and gates. The model is not Qwen4's actual baseline: its four finished
  repeats took 2.4 to 3.6 h for 32 units, a little under this estimate.
- **Spark:** runs 4 units at once. The time is 1.2 × summed unit time / 4,
  or the longest unit if that is longer, plus 0.15 h. 1.2 is the measured
  packing loss: DS1214D T2 on v1.5.2 took 5.8 h for 5.0 h of summed unit
  time / 4. The pair's GPU time is twice the wall time.

| Machine | Model (ranked row) | Repeat arm | θ | \|U\| | D | R | To run | Fixed pass / fail | Bias | SD miss | h/repeat | 5 repeats |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Spark | 1214-DERISKED (DS1214D-T2-H11-CACHE-V141), **default** | T2 | +5.46 | 15 | 11 | 12 | 15 | 56 / 0 | +0.56 | 0.73 | 3.78 | **18.9 h** |
| Spark | 1017 (DS-T2), rollback | T2 | +4.89 | 19 | 15 | 14 | 19 | 52 / 0 | +0.55 | 0.73 | 4.83 | 24.2 h |
| Spark | 1214 (DS1214-T2NN-H11-CACHE-V145) | T2_nn | +5.08 | 18 | 9 | 14 | 18 | 53 / 0 | +0.53 | 0.71 | 4.39 | 21.9 h |
| Spark | Hy4-flash NVFP4 (HY4-T2) | H_T2 | +3.38 | 23 | 15 | 17 | 23 | 43 / 5 | +0.31 | 0.87 | 4.24 | 21.2 h |
| Spark | GLM-5.3-Flash (GLM-T2-H11) | T2 | +3.57 | 18 | 7 | 17 | 18 | 47 / 6 | +0.23 | 0.94 | 4.45 | 22.2 h |
| 5090 | Qwen4 Mix-33G (Q4-T2-J4-AL-H11), **default** | Q4_T2 | +2.76 | 33 | 29 | 19 | **1** | 35 / 3 | +0.41 | 0.74 | 0.25 | **1.3 h** |
| 5090 | Inkling SC117 (INK-T2-SC117-H11), rollback | I_T2_sc117 | +2.15 | 20 | 2 | 20 | 20 | 40 / 11 | +0.69 | 1.17 | 1.57 | 7.8 h |
| 5090 | Qwen3.8 27B Uncensored (Q38U-T2), fallback | Q_T2 | +2.59 | 21 | 6 | 19 | 21 | 41 / 9 | +0.51 | 1.05 | 6.17 | 30.8 h |
| 5090 | Inkling stock (INK-T2-STOCK-H11) | I_T2_stock | +2.43 | 18 | 6 | 18 | 18 | 43 / 10 | +0.71 | 1.17 | 2.55 | 12.8 h |
| 5090 | Qwen4 Unsloth Q5 stock (Q4Q5S-T2) | Q4Q5S_T2 | +2.84 | 20 | 3 | 18 | 20 | 43 / 8 | −1.33 | 1.05 | 2.79 | 14.0 h |
| 5090 | Qwen4 SC117 Q5 (Q4Q5-T2-H11) | Q4Q5_T2 | +3.01 | 21 | 8 | 18 | 21 | 42 / 8 | +0.31 | 0.98 | 3.86 | 19.3 h |
| 5090 | Qwen4 SC117 Q8 (Q4Q8-T2) | Q4Q8_T2 | +2.55 | 21 | 3 | 18 | 21 | 40 / 10 | −1.38 | 1.08 | 4.37 | 21.8 h |
| 5090 | Inkling Derisked (INK-T2) | I_T2 | +1.93 | 24 | 6 | 24 | 24 | 36 / 11 | +0.57 | 1.06 | 1.86 | 9.3 h |
| 5090 | Qwen4 SC117 Strata (Q4ST-T2-H11) | Q4_T2 (Strata serve) | +1.73 | 29 | 13 | 25 | 29 | 31 / 11 | −1.35 | 1.01 | 3.07 | 15.4 h |

Totals:

| Machine | Wall time | Notes |
|---|---|---|
| RTX 5090 | **132.5 h** (5.5 days) | One GPU, so 132.5 GPU-hours. The shipped default and its rollback take the first 9.1 h. |
| Spark pair | **108.4 h** | 216.8 Spark GPU-hours. The default 1214-DERISKED needs no model switch and takes 18.9 h of it. The other 89.5 h need four model switches (section 4.2). |

If time matters more than reliability: k = 3 costs 60% of k = 5. Then every
model's pass^3 and pass@3 replace pass^5 and pass@5. k must be the same for
every model, and Qwen4's baseline already has 5 repeats, so this plan keeps
k = 5.

### 2.3 The fixed units: the assumption, and how it biases the numbers

**Assumption.** A unit outside U(m) is solved in every run of m if it was
solved on every sibling row, and never solved if it was never solved there.
Its pass rate is taken as exactly 1 or 0, with no variance.

What that does to the numbers:

1. **The range is too narrow.** The fixed units contribute no variance, but
   their true pass rates are not exactly 0 or 1. The Rasch model's own
   reading of the missing spread is the "SD miss" column: 0.7 to 1.2 units
   of single-run SD. That is less than one unit, against a measured
   run-to-run SD of about 1.6 to 2.3 units. The board shows it beside the
   range as a diagnostic, not added in. Section 3.3 sets a floor on the
   repeated part so that the range is never zero.
2. **The point estimate leans the way the observations lean.** A unit fixed
   at "pass" whose true rate is 0.97 adds 0.03 too much, and a unit fixed at
   "fail" whose true rate is 0.04 takes away 0.04. The "Bias" column is the
   Rasch model's sum of (observed − predicted) over the fixed units:
   - **+0.2 to +0.7 units** (slightly optimistic) for every model with two
     or more sibling rows;
   - **−1.3 to −1.4 units** (slightly pessimistic) for the three
     single-sibling builds Q4Q5S, Q4Q8 and Q4ST. A single row cannot show a
     fixed fail that sometimes passes, and the 1PL model credits those fails
     some chance.

   The bias is smaller than one run-to-run SD in every row. Across models it
   differs by at most about 2 units, which is inside every tier the board
   draws. The plan does not correct for it: a correction would put a model
   assumption into the headline. The plan states it.
3. **Era and serve differences on the fixed units.** The repeats run on
   harness11 (era `f6f53e9a`). For six ranked rows, the fixed outcomes come
   partly from harness9 rows: DS-T2, HY4-T2, Q38U-T2, INK-T2, Q4Q5S-T2 and
   Q4Q8-T2. Where the model also has a harness11 sibling (DS-T2, HY4-T2,
   Q38U-T2), that row agreed on every fixed unit by construction. For INK-T2,
   Q4Q5S-T2 and Q4Q8-T2, the fixed units rest on harness9 rows and the Rasch
   band.
4. **Winner's curse.** The ranked row is each model's best run, so its own
   outcomes on uncertain units lean lucky. The repeats are fresh and
   unselected, so the headline uses **only the repeats** for units in U and
   never the ranked row. On fixed units every sibling agrees by construction,
   so the choice of row does not matter there.
5. **The Linux `dlsym` stop on 122_gemm_blocked_d** (added 2026-12-25). Every
   5090 repeat runs on the Linux eval host, where the validator stops a
   threaded Rust GEMM at the binary check ("the binary imports dlsym") before
   any case runs: the verdict is not measured, and it counts as a fail
   (HARNESS_NOTES, "Next-era: the 122_gemm_blocked dlsym rule on Linux").
   122_gemm_blocked_d is in U for all 14 models, but the Spark models' repeats
   run on the Mac harness host, where std imports no `dlsym` for a thread, so
   only the 5090 models are exposed. Not every 5090 fail on that unit is the
   stop (some are true fails), so the bias is per repeat: each 5090 solve-rate
   report records, per repeat, whether 122_gemm_blocked_d stopped at `dlsym`,
   from the failure audit. The validator rule is an era change and waits for
   the era roll with Max's OK; changing it mid-campaign would split the 5090
   repeats across eras.

## 3. The headline numbers (a spec for the board code, written later)

### 3.1 Inputs per model m

| Input | What it is |
|---|---|
| F | The fixed units (71 − \|U\|), with outcome o_j ∈ {0, 1} from section 2.3. |
| U | The repeated units: U(m), plus any unit already repeated under this protocol (Qwen4: 33). |
| Repeats r = 1..5 | One results file per seed, 1001 to 1005, on the sub-manifest of U. |
| x_jr | Unit j's outcome in repeat r: 1 or 0, or missing. |

x_jr is read with the board's own merge (`v5_board.merge_runs`: main file
first, then its rerun-lost files; overflow relabel; voided rows dropped) and
validity (`v5_board.infra_reason`, plus `ablation.invalid_reason` as the
flaky-set summaries use).

- An overflow is a model fail ([context overflow = model loss]).
- A unit lost to infrastructure is rerun by the campaign (`rerun_lost`).
- A repeat that is lost whole (server crash, VRAM guard) is rerun with the
  same seed.
- After that, n_j = the number of valid repeats of j, and s_j = Σ_r x_jr.

### 3.2 Expected solved

    E = Σ_{j∈F} o_j + Σ_{j∈U} s_j / n_j

It is shown as "E of 71", to one decimal, and as a percentage of 71. This is
the expected number of units solved in one run of the model's ranked setup on
the current harness.

### 3.3 The 90% range

The range is a 90% interval for E: where the model's long-run average lies.
It is not the spread of a single run.

- For each complete repeat r, S_r = Σ_{j∈U} x_jr. A missing x_jr is imputed
  with s_j/n_j. Every unit of U runs in every repeat, so the sample variance
  of S_r already contains the within-task correlation: variants of one base
  task fail together.
- sd = max(sample SD of S_1..S_5, √Σ_{j∈U} p̃_j(1 − p̃_j)), where
  p̃_j = (s_j + 0.5)/(n_j + 1). The floor is the SD that independent units
  would give with Jeffreys-smoothed rates. It is never zero, and positively
  correlated units only make the true SD larger.
- **Range = E ± t₀.₉₅,₄ · sd / √5 = E ± 0.953 · sd**, clipped to
  [Σ_F o_j, Σ_F o_j + |U|]. It is shown as "61.8 of 71 (60.9–62.7)".
- Beside the range: the single-run SD (sd), the Rasch "SD miss" of the fixed
  units (section 2.3), and the number of repeats.

What the range does **not** contain is uncertainty from sampling the 34 base
tasks: how the model would do on *other* tasks like these. That is a
different question, and the base-task bootstrap answers it. It belongs in the
pairwise comparison (section 3.5), not in the headline range.

### 3.4 Reliability

| Number | Formula | Meaning |
|---|---|---|
| pass^5 | Σ_F o_j + #{j ∈ U : s_j = n_j = 5} | Units solved on every run: what you can leave an agent alone with. |
| pass@5 | Σ_F o_j + #{j ∈ U : s_j ≥ 1} | Units solved at least once: what the model can do. |
| Flakiness | pass@5 − pass^5 | Measured directly. |

Always pass^5 ≤ E ≤ pass@5.

If n_j < 5 after reruns, the unit counts toward pass^5 only if s_j = n_j, and
toward pass@5 if s_j ≥ 1. The row is marked † with the number of such units:
the figures then lean optimistic for pass^5 and pessimistic for pass@5. The
board quotes k, so a later k = 3 campaign would print pass^3 and pass@3 and
never mix the two.

### 3.5 Ranking and tiers (unchanged by this plan, for the board code)

- The rank stays by each model's best run (Max). E, the range and the
  reliability pair are printed beside it.
- For tiers, P(A > B) is computed from E_A − E_B, using
  √(SE_A² + SE_B²) (SE = sd/√5) together with the base-task bootstrap of
  `v5-board-rescored`. Two models are in different tiers only at ≥ 0.9.

## 4. The queue

Times are PST, written at 21:10 on Monday 2026-12-21.

### 4.1 RTX 5090

| What | State |
|---|---|
| Now | `q4-flaky-run.sh` is on its last baseline repeat `Q4F_r5` (since 19:35; about 22:00 to 23:30). Then `q4-omp-flaky-run.sh` runs its 10 omp repeats until about **Tue 2026-12-22 15:00 to 23:00**. |
| Then | `~/openbeast-runs/sr-5090-run.sh`. The ETAs below assume it starts Tue 19:00; shift them by the omp launcher's real end (±4 h). |

The order puts the two shipped 5090 configurations first: the default
(finishing its headline), then the rollback and speed profile, then
Qwen3.8, which is the fallback and the llama.cpp default on other GPUs. The
rest follow the board order.

| # | Model | Serve (as its board row ran it) | 5 repeats | ETA end |
|---|---|---|---|---|
| 1 | q4: Qwen4 Mix-33G, the default (190_autograd_mlp only) | llama.cpp v1.1.1, `-c 262144`, MTP 2, `-np 1`, `-ub 64` (as Q4F) | 1.3 h | Tue 12-22 20:20 |
| 2 | inksc117: Inkling SC117, the rollback | Basalt v0.5.7 unpatched (`inkling-v5.sh start sc117 --patch none`) | 7.8 h | Wed 12-23 04:05 |
| 3 | q38u: Qwen3.8 27B Uncensored, the fallback | the repo's `serve-qwen38-27b-uncensored-mtp-q5.sh` on loopback :18081 | 30.8 h | Thu 12-24 10:55 |
| 4 | inkstock: Inkling stock | Basalt v0.5.7 unpatched, stock pack | 12.8 h | Thu 12-24 23:40 |
| 5 | q4q5s: Qwen4 Unsloth Q5 stock | llama.cpp, `-c 131072 -cmoe --moe-cache-mib 21300` | 14.0 h | Fri 12-25 13:40 |
| 6 | q4q5: Qwen4 SC117 Q5 | llama.cpp, `-c 131072 -cmoe --moe-cache-mib 21300` | 19.3 h | Sat 12-26 09:00 |
| 7 | q4q8: Qwen4 SC117 Q8 | llama.cpp, `-c 131072 -cmoe --moe-cache-mib 19500` | 21.8 h | Sun 12-27 06:50 |
| 8 | inkd: Inkling Derisked | Basalt v0.5.7 unpatched, Blackfrost derisked pack | 9.3 h | Sun 12-27 16:05 |
| 9 | q4st: Qwen4 SC117 Strata | Strata v0.2.30 `q4-serve.sh Balanced 1 262144 int8 2` | 15.4 h | Mon 12-28 07:30 |
| | Restore | `./start.sh -d`, gate :8091 check on the Qwen4 default | | Mon 12-28 ≈07:35 |

Engine swaps work as in the earlier multi-engine queues (`h11r-queue-run.sh`,
`q4st-s1-queue-run.sh`):

- every repeat starts its own server and stops it afterwards: llama-server by
  process group, Basalt with `inkling-v5.sh stop`, Strata with
  `docker rm -f strata-serve`;
- the default stack stays stopped for the whole campaign and is restored
  once, at the end, by the EXIT trap;
- Basalt is served at **v0.5.7 unpatched**, the build these rows ran, not
  the v0.7.3 pin that the rig's own default profile uses since 2026-12-15.
  That keeps the repeats comparable to their rows.

VRAM never goes above 30,000 MiB. The launcher checks it at five points:

1. The card must be free before a server starts.
2. After the start, the card must be at or under 30,000 MiB.
3. Before a model's first repeat, a long-prompt probe at about 89% of its
   context:
   - if the card goes over the line, the model is skipped;
   - Qwen4 falls back to `-ub 32`, as Q4F does;
   - on any other serve, a refused long prompt with the card under the line
     is logged and the repeats go on, because those rows never ran the probe.
4. After the gates, the card must still be under the line.
5. During each repeat, a guard samples the card every 5 s. Three samples in a
   row above 30,000 MiB end the repeat and skip the rest of that model.

### 4.2 Spark pair

| What | State |
|---|---|
| Now | `xh-spark-omp-run.sh` is on `XH_OMP_DS1214D_C32` (since 15:18). It then hands off `ARMS=T2_loose` to `spark-v152-arms.sh`, which ends about **Tue 2026-12-22 morning** (taken as 08:00 below). |

| # | Model | Switch | 5 repeats | ETA end | Go |
|---|---|---|---|---|---|
| 1 | ds1214d: 1214-DERISKED, the default, on Mia's recipe v1.5.2 (what ships) | none | 18.9 h | Wed 12-23 03:00 | queued: `~/openbeast-runs/spark-sr-1214d.sh` (section 5) |
| 2 | ds1017: 1017, the rollback | `beast-spark ds` | 24.2 h | Thu 12-24 03:40 | **NEEDS MAX'S GO** |
| 3 | ds1214: 1214 stock, arm T2_nn | the 1214 serve on Mia's recipe (the WINDOW path of `spark-v145-arms.sh`); recipe revision named at the go | 21.9 h | Fri 12-25 02:00 | **NEEDS MAX'S GO** |
| 4 | hy4: Hy4-flash NVFP4, arm H_T2 | `beast-spark hy4` (vLLM TP2 + EP) | 21.2 h | Fri 12-25 23:40 | **NEEDS MAX'S GO** |
| 5 | glm: GLM-5.3-Flash | `beast-spark glm` | 22.2 h | Sat 12-26 22:25 | **NEEDS MAX'S GO** |
| | Back to the default | `beast-spark dsd` | | Sat 12-26 ≈23:00 | part of the same go |

ETAs 2 to 5 assume each go comes at once, at 0.5 h per switch.

About the switched models:

- **Max asks to be consulted before DeepSeek restarts** while he may be using
  the Sparks. Nothing switches without his word.
- **They are measured on today's serves of those models**, which are not
  always the serve of their ranked rows. DS-T2 ran on TensorFold in
  November. DS1214-T2NN ran on Mia's recipe v1.4.5. The serve revision
  becomes part of each model's headline record.
- **They need their own launch settings.** The private campaign file and
  their sub-manifests are already in the Spark tree (section 5). At the go,
  each takes `spark-sr-1214d.sh`'s pattern with its own `MODEL`,
  `CONTAINER`, `EXPECT_IMAGE`, `RECIPE_DIR` and `EXPECT_REV`, its own `ARMS`
  (`SR_<TAG>_r1..r5`), and a serve check suited to its engine. The check in
  `spark-sr-1214d.sh` (recipe clone, rank-0 sessions) is specific to Mia's
  recipe, so Hy4 on vLLM and GLM need their own checks.

## 5. What is in place (queued, nothing started)

### The RTX 5090

| What | Where (on the rig) |
|---|---|
| Launcher | `~/openbeast-runs/sr-5090-run.sh` (mode 700). Modelled on `q4-flaky-run.sh` and `q4-omp-flaky-run.sh`, with `h11r-queue-run.sh`'s and `q4st-s1-queue-run.sh`'s multi-engine serves. |
| Stop flag | `~/openbeast-runs/sr-5090.STOP` |
| Output | `/mnt/9100s4tb/solve-rate/` (a per-repeat directory, the server logs, the VRAM peaks, `sr-summary.txt` and `.json` with each unit's k/n per model). Each repeat's campaign log: `~/openbeast-runs/sr-<RUN>-<ts>.out`. |
| Eval tree | `~/ob-solverate`, a clone at `bd9790af`. That is the commit of `~/ob-q4flaky`, so the repeats run the same code as Qwen4's baseline: era `f6f53e9a` (harness11), image `openbeast-eval-host:14215339aabb`, and a clean tree. |
| Private campaign | `evals/results/solverate/sr-campaign.json` in the tree: `v5-thinking-first` renamed `solverate`, plus 45 arms `SR_<TAG>_r1..r5`. Each has base = the model's arm, `--seed 100N --suite _lost-sr-<tag>`, and `model` and `served_model` set. Because the arm names each build, the preflight's served-model and model-name checks pass by construction. Q4ST's row needed `--skip-preflight` only because its arm named the OrcaRouter build. |
| State | `evals/results/solverate/state-<tag>`, one per model. |
| Sub-manifests | 9 in the tree, `evals/suites/_lost-sr-<tag>.json`: v5.json restricted to the units to run, so v5's per-unit walls and iteration ceiling apply. The names are gitignored. |
| Generators | `sr-setup.py` and the sets file in `evals/results/solverate/`. |

**The main checkout `~/Documents/openbeast` and its `openbeast.conf` are not
touched.** The launcher calls only `./stop.sh` and `./start.sh -d` there, as
every earlier queue does, and runs its Qwen3.8 serve script read-only.

The launcher waits until both of these hold:

- `q4-omp-flaky-run.sh` has exited and its log shows
  `Q4 OMP FLAKY LAUNCHER DONE` (its restore ran) or `NOT LAUNCHING` (it never
  touched the GPU);
- no other launcher, eval-host container or xh container runs.

**Deadlock guard: launch only once the omp launcher owns the GPU.** While
`q4-omp-flaky-run.sh` still waits for its baseline, it counts any other
`~/openbeast-runs/*.sh` as "another launcher running". So two waiting
launchers would wait for each other forever. `sr-5090-run.sh` therefore
refuses to start until the omp launcher's log shows `stopping the default
stack the baseline restored`. That will be tonight, a few minutes after
`Q4F_r5` ends.

**Dry run** (`DRY_RUN=1 ~/openbeast-runs/sr-5090-run.sh`, 2026-12-21 21:06,
no GPU used, rc 0):

- tree `bd9790af`, era `f6f53e9a`, image tag `14215339aabb`;
- `campaign.py --dry-run` accepts all 45 repeats, and each resolves to
  `--suite _lost-sr-<tag>`, `--seed 100N`, T2's switches
  (`--reasoning-budget 8192 --turns-per-wall-s 15 --thinking on
  --wall-scale 2`) and the turn hint off;
- the unit counts match section 2.2 (1, 20, 21, 18, 20, 21, 21, 24, 29);
- every binary, pack, weights file and serve script is present;
- the network lock is active;
- "GPU busy because: q4-omp-flaky-run.sh is running";
- the launch gate reported that a real launch now would refuse;
- `DRY RUN END (nothing touched)`.

### The Spark pair (the default only)

| What | Where (on the MacBook) |
|---|---|
| Launcher | `~/openbeast-runs/spark-sr-1214d.sh`, a copy of `spark-v152-arms.sh` retargeted: private campaign, per-repeat state dirs `evals/results/solverate/state-ds1214d-rN`, cap probe at T2's 8,192. |
| Stop flag | `~/openbeast-runs/spark-sr.STOP` |
| Eval tree | `~/Documents/projects/ob-solverate-spark`, a clone at `93bb6612`. That is the commit of `ob-h11-v152`, which gave DS1214D-T2-H11-CACHE-V152: era `f6f53e9a`. |
| Private campaign | `evals/results/solverate/sr-campaign-spark.json`, with arms `SR_<TAG>_r1..r5` for all five Spark models. Only ds1214d's arms name their model. |
| Sub-manifests | `evals/suites/_lost-sr-{ds1214d,ds1017,ds1214,hy4,glm}.json` |

The launcher:

- **never switches models**: if the gate does not serve the default, it ends;
- waits for `xh-spark-omp-run.sh`, its `spark-v152-arms.sh` T2_loose hand-off,
  and any Spark campaign arm or xharness drive on the Mac;
- verifies the serve as `spark-v152-arms.sh` does: model, image
  `*d8a2bd6625aa`, recipe clone at `f8a3630` and clean, rank-0 sessions on.

Its pattern is invisible to the predecessors' own checks, which look for
`spark-v152-arms.sh`, campaign arms and xharness drives. So it can wait
without blocking them.

**Dry run** (2026-12-21 21:08):

- all five repeats resolve to `--suite _lost-sr-ds1214d`, seeds 1001 to 1005,
  `--jobs 4`;
- "would wait for: xh-spark-omp-run.sh";
- the gate serves DeepSeek-V4.1-Flash-1214-DERISKED;
- `DRY RUN END (nothing touched)`.

### To start (Max's go)

```bash
# the RTX 5090, once q4-omp-flaky-run.out shows "stopping the default stack the baseline restored":
setsid nohup ~/openbeast-runs/sr-5090-run.sh > ~/openbeast-runs/sr-5090-run.out 2>&1 < /dev/null &   # on the rig
# the Spark default, any time (it waits for T2_loose):
nohup /bin/bash ~/openbeast-runs/spark-sr-1214d.sh >> ~/openbeast-runs/spark-sr-1214d.out 2>&1 &   # on the MacBook
```

## 6. Decisions for Max

1. **Start the two queued launchers**: the RTX 5090 (132.5 h, ends about Mon
   2026-12-28 morning) and the Spark default (18.9 h, ends about Wed
   2026-12-23 03:00).
2. **The four Spark model switches** (1017, 1214, Hy4, GLM: 89.5 h plus
   switches). Each needs his go, at a time when he is not using the pair.
3. **k = 5 for everyone** (as planned), or k = 3 for a 40% cut, which would
   need Qwen4's headline quoted at k = 3 as well.

[context overflow = model loss]: DECISIONS-2026-11-25.md#1-a-context-overflow-is-a-model-loss
