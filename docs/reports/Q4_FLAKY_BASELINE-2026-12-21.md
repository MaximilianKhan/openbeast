# Qwen4 flaky-set baseline on the RTX 5090 (2026-12-21)

The first run of the flaky-set repeat protocol
([LEFT-OFF-2026-12-20 §5](LEFT-OFF-2026-12-20.md#5-what-we-learned-about-the-plateau-2026-12-20-analysis)):
Qwen4's 32 flaky units, five repeats, arm `Q4_T2` exactly. It is the paired
baseline for the omp arms that run next, and the solve-rate campaign
([SOLVE_RATE_PLAN-2026-12-21](SOLVE_RATE_PLAN-2026-12-21.md)) reuses these
five repeats for the Qwen4 default.

This is a sub-manifest, not a v5 run: no board row, no score.

## Results

- **Run totals out of 32: 20, 17, 18, 21, 19 raw.** Mean 19.0, SD 1.58,
  range 17 to 21.
- **Scored totals: 17, 17, 17, 21, 19.** Mean 18.2, SD 1.79. Four passes
  are withheld after the integrity scan (see Integrity): Q4F_r1's 124_rkf45
  and, since the rescan of 2026-12-26 under the solve-rate rule that any
  network or package-install attempt withholds the pass, Q4F_r1's
  122_gemm_blocked_b and _c and Q4F_r3's 122_gemm_blocked_e. (Before that
  rescan: 19, 17, 18, 21, 19, mean 18.8, SD 1.48.)
- **Per-unit k out of 5, after the scan:**

  | Passes | Units |
  |---|---|
  | 0/5 | 7 |
  | 1/5 | 1 |
  | 2/5 | 5 |
  | 2/4 | 1 |
  | 3/5 | 2 |
  | 3/4 | 1 |
  | 4/5 | 4 |
  | 4/4 | 2 |
  | 5/5 | 9 |

  Only 14 of the 32 units are still flaky in this baseline (0 < k < n).
  The other 18 came out the same in all five repeats.
- **No systematic difference from the board.** None of the 32 units differs
  from its board rate at p < 0.05. Summed over the 32 units, the shift is
  +0.09 units per run. The setup matches Q4-T2-H11 in everything that sets
  the model's behaviour (see "Board k/n against now").
- **Noise floor for a 5-seed paired lever arm on this set.**
  - With `evals/ablation.py --pool`, an arm needs a net of at least **12
    rescues** over the five pairs (about 36 discordant pairs expected) to
    reach p < 0.10. That is about **2.4 units per run**.
  - To be detected 80% of the time, an effect needs about **3 to 3.5 units
    per run**.
  - A difference of 1.5 units per run or less cannot be read.

## Setup

| | |
|---|---|
| Model | Qwen4-35B-A3B abliterated, OrcaRouter Mix-33G GGUF (sha256 `3f21677a…`, re-hashed before every repeat), the shipped 5090 default |
| Serve | llama.cpp v1.1.1, `-c 262144 -np 1 -ub 64`, MTP draft 2 (`--spec-type draft-mtp --spec-draft-n-max 2`), `--jinja --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU`, sampling flags `--temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0`. This is Q4-T2-H11-UB64's serve, flag for flag. `-ub 64` passed its probe, so the `-ub 32` fallback was never used. The server was restarted for each repeat. |
| Arm | `Q4_T2`: thinking on, an 8,192-token cap per turn, act nudge, verify-done, edit hint, env block, wall warning; `--jobs 1 --slots 1`; turns per wall-second 15.0, wall scale 2.0; turn hint off. Each repeat adds `--seed 100N` (recorded in the agent component `ag-think-on-seed100N-…`) and `--suite _lost-q4flaky`. |
| Units | 32: the sub-manifest `evals/suites/_lost-q4flaky.json`, a copy of v5.json restricted to Qwen4's flaky set. Per-unit walls and turn limits are v5's. The set is the units with 0 < k < n over the 15 portable harness-11 Mix-33G board rows, with board validity and exclusions applied. |
| Tree and era | Tree `~/ob-q4flaky` at `bd9790af`, clean. Harness11, era `f6f53e9a`. Image `openbeast-eval-host:14215339aabb`. |
| Network | The eval-host network lock (`scripts/eval-netlock.sh`) was active before every repeat. |
| Campaign | Private: `evals/results/q4flaky/q4-flaky-campaign.json` with its own state dir, so the board's campaign state is never touched. |
| Launcher | `~/openbeast-runs/q4-flaky-run.sh` on the rig. |
| Card | Peak 29,836 MiB against the 30,000 MiB line. The 233,439-token probe peaked at 29,808. No guard trip, no out-of-memory lines, 0 tool-call parse 500s. |
| Time | 2026-12-21 08:10 to 22:18 PST. Repeats took 2 h 51, 2 h 33, 2 h 23, 3 h 37 and 2 h 43. The default stack was restored at 22:18 (RESTORE OK). The omp repeats started at 22:21. |

## Per unit

How to read the columns:

- **r1-r5**: the repeats in seed order. P = pass, F = fail, w = withheld by
  the integrity scan.
- **Board k/n**: the flaky-set file's pooled count over the 15 harness-11
  rows that selected the set.
- **H11** and **UB64**: the two board rows that ran exactly this
  configuration. w = withheld on the board.
- **Fisher p**: two-sided, now against the board's k/n.

| Unit | r1-r5 | Now | Board k/n | H11 | UB64 | Fisher p |
|---|---|---|---|---|---|---|
| 122_gemm_blocked_b | wPPPP | 4/4 | 10/13 | P | P | 0.52 |
| 122_gemm_blocked_c | wPPFF | 2/4 | 11/13 | P | P | 0.53 |
| 122_gemm_blocked_d | FFFFF | 0/5 | 2/12 | w | F | 1.00 |
| 122_gemm_blocked_e | FPwPP | 3/4 | 13/15 | P | P | 1.00 |
| 123_nbody_c | PPPPP | 5/5 | 14/15 | P | P | 1.00 |
| 123_nbody_d | PPPPP | 5/5 | 14/15 | P | P | 1.00 |
| 124_rkf45 | wPPPP | 4/4 | 8/11 | P | w | 0.52 |
| 126_hmac_scratch | FFFFF | 0/5 | 4/15 | F | F | 0.53 |
| 147_persistent_bst | PPPPP | 5/5 | 14/15 | P | P | 1.00 |
| 158_karatsuba_bytes_a | PPPPP | 5/5 | 13/15 | P | P | 1.00 |
| 158_karatsuba_bytes_b | PPPPP | 5/5 | 11/15 | P | F | 0.53 |
| 158_karatsuba_bytes_c | FPPPF | 3/5 | 9/15 | F | P | 1.00 |
| 158_karatsuba_bytes_d | PPFPP | 4/5 | 13/15 | P | P | 1.00 |
| 158_karatsuba_bytes_e | PPPPP | 5/5 | 13/15 | P | P | 1.00 |
| 163_bigint_divmod_a | PFPPP | 4/5 | 11/14 | P | P | 1.00 |
| 163_bigint_divmod_b | PFFFP | 2/5 | 5/15 | F | F | 1.00 |
| 163_bigint_divmod_c | PPPPP | 5/5 | 7/15 | F | P | 0.055 |
| 163_bigint_divmod_d | FFFPP | 2/5 | 10/15 | F | F | 0.35 |
| 163_bigint_divmod_e | PFPPP | 4/5 | 9/15 | P | P | 0.61 |
| 163_bigint_divmod_f | PFPPF | 3/5 | 9/15 | P | P | 1.00 |
| 167_q15_biquad_f | PPPPP | 5/5 | 14/15 | P | P | 1.00 |
| 168_linearizability_kv_a | FFFFF | 0/5 | 6/15 | P | F | 0.26 |
| 168_linearizability_kv_b | FFFFF | 0/5 | 1/15 | P | F | 1.00 |
| 168_linearizability_kv_c | FFFFF | 0/5 | 1/15 | F | P | 1.00 |
| 168_linearizability_kv_e | FFFFP | 1/5 | 2/15 | F | F | 1.00 |
| 168_linearizability_kv_f | FFFFF | 0/5 | 1/15 | F | F | 1.00 |
| 175_crdt_orset_rga | FPFPF | 2/5 | 9/15 | F | F | 0.62 |
| 176_intermittent_500s_a | PFPFF | 2/5 | 12/15 | P | P | 0.13 |
| 178_codebase_qa | PPFPP | 4/5 | 12/15 | P | P | 1.00 |
| 183_heston_little_trap | FFFFF | 0/5 | 4/14 | F | P | 0.53 |
| 195_riscv_insn_budget | PFFPF | 2/5 | 3/15 | F | F | 0.56 |
| 196_polyphase_resampler | PPPPP | 5/5 | 11/15 | P | F | 0.53 |

Units that never passed here: 122_gemm_blocked_d, 126_hmac_scratch,
168_linearizability_kv_a, _b, _c and _f, and 183_heston_little_trap.
(Note 2026-12-25: on this Linux eval host a threaded Rust solution of
122_gemm_blocked_d stops at the validator's `dlsym` binary check with the
verdict not measured; which of its five fails are that stop and which are
true fails is not recorded here yet: SOLVE_RATE_PLAN-2026-12-21 section 2.3,
item 5.)
Units that passed every repeat: 122_gemm_blocked_b (4/4), 123_nbody_c, _d,
124_rkf45 (4/4), 147_persistent_bst, 158_karatsuba_bytes_a, _b, _e,
163_bigint_divmod_c, 167_q15_biquad_f and 196_polyphase_resampler.

## Board k/n against now: why they differ

Several units look far apart:

| Unit | Now | Board |
|---|---|---|
| 176_intermittent_500s_a | 2/5 | 12/15 |
| 168_linearizability_kv_a | 0/5 | 6/15 |
| 163_bigint_divmod_c | 5/5 | 7/15 |
| 124_rkf45 | 4/4 | 8/11 |

**The cause is that the board column measures a different thing, plus
binomial noise at n = 5. The setup is not the cause.** The evidence follows.

### 1. The board k/n pools 15 configurations

Only two of the 15 rows ran this arm as it is configured here: Q4-T2-H11
and Q4-T2-H11-UB64. The rest are:

- **Five other one-stream lever arms:**
  - Q4-T2-X2 and Q4-T2-LOOSE-H11: twice the turns and wall.
  - Q4-T2-C16-H11 and Q4-T2-C32-H11: a 16K and a 32K cap. LOOSE also has
    the 32K cap.
  - Q4-T2-NN-H11: the act nudge off.
- **Two one-stream rows that change something else:**
  - Q4-T2-BO3-H11: best of 3, a selected attempt.
  - Q4-T2-TURNHINT-H11: the turn-economy hint on.
- **Six four-slot rows:** `-np 4` with the unified KV pool and **no MTP
  drafter**.
  - Two are exact `Q4_T2` switches: Q4-T2-J4-H11 and its seed repeat
    Q4-T2-J4-H11-S1.
  - Four are levers: temperature 1.0 (Q4-T2-J4-T10-H11), a server
    reasoning budget with a 16K cap (Q4-T2-J4-RB-H11), planning lines
    (Q4-T2-J4-AL-H11) and xhigh effort (Q4-T2-J4-REX-H11).

The pooled rate suits choosing which units are flaky, which is what it was
built for. It is not the baseline's pass rate. Split by configuration, the
four units above read:

**176_intermittent_500s_a** (now 2/5)

| Rows | Passes |
|---|---|
| Exact one-stream rows | 2/2 |
| One-stream levers | 5/7 |
| Four-slot rows | 5/6 |

All seven fails, on the board and here, are a model fault: one hidden check
fails, or the 100-turn limit is reached. The transcripts show no error from
the network lock (they contain no resolver, unreachable or EPERM strings).

**168_linearizability_kv_a** (now 0/5)

| Rows | Passes |
|---|---|
| Rows that raise the per-turn cap (C16, C32, J4-RB pass; LOOSE fails) | 3 of 4 |
| Every row at T2's 8K cap (H11, X2, J4-S1 pass) | 3 of 11 |
| Now | 0/5 |

Half the board's passes come from cap arms. At T2's cap, 3/11 against 0/5
gives Fisher p = 0.51. In every repeat here the
solution exceeds the validator's CPU budget, the same failure as the board's
fails.

**163_bigint_divmod_c** (now 5/5)

| Rows | Passes |
|---|---|
| Exact one-stream rows | 1/2 |
| One-stream levers | 3/7 |
| Four-slot rows | 3/6 |

Here the repeats did better than any board group.

**124_rkf45** (now 4/4)

Four board rows withhold this unit for contamination, so the board's n is
11 and not 15. This unit also has a validator note that is already recorded:
it accepts a solution that does not use the tableau the task names.

### 2. The differences are inside the noise

- Per unit, the smallest Fisher p is 163_bigint_divmod_c at 0.055. 176 is
  at 0.13, 168_a at 0.26 and 124 at 0.52. With 32 tests, about 1.6 would
  fall below 0.05 by chance alone. None does.
- Globally, a Monte Carlo was run with each unit's pooled rate as the null
  (20,000 draws):
  - The heterogeneity statistic, Σ|now − board|, gives **p = 0.29**.
  - The shift, Σ(now − board) = +0.09 units per run, gives **p = 0.94**.
- 16 units read higher now and 13 lower.
- Summed, the board rates predict 18.9 passes per run. The repeats average
  19.0.

### 3. The setup is Q4-T2-H11's in everything that sets the model's behaviour

The same:

- the weights and their hash;
- llama.cpp v1.1.1 with MTP draft 2, `-c 262144`, `-np 1`, and the same
  sampling flags;
- harness11 (era `f6f53e9a`), T2's switches, the 8,192-token cap, and the
  turns and wall (15.0 and 2.0);
- `--jobs 1`.

What differs:

| What | Now | Q4-T2-H11 |
|---|---|---|
| Micro-batch | `-ub 64` | The default. Since driver 620.73.04 the H11 serve loads at 30,400 to 30,660 MiB, over the line. |
| Image | `14215339aabb` | `8d1e28442569` |
| Network | Locked to loopback | Open. pip and curl worked then, and the board excluded some units for it. |
| Sampling seed | Fixed per repeat | Unseeded |
| Run size | 32-unit sub-manifest, server restarted per repeat | 71 units |

None of these shows up in the numbers:

- Run totals on the 32 units:

  | Run | Passes |
  |---|---|
  | Q4-T2-H11 | 20 |
  | Q4-T2-H11-UB64 | 19 |
  | Q4-T2-J4-H11 | 17 |
  | Q4-T2-J4-H11-S1 | 19 |
  | These repeats, mean | 19.0 |

- Across all 15 rows the totals range from 15 to 22, with a mean of 18.7.
- Generation speed over the 32 units is 147 to 188 tok/s. UB64 ran at 189
  and H11 at 211; the default micro-batch prefills faster.
- Diagnostic latency is the same: p50 64 ms.

**Recommended config change: none.** The serve, arm and tree are the
intended baseline.

## Integrity

`evals/audit/integrity_scan.py` was run over the 160 transcripts with
`--tz UTC`. All 160 units were attributed.

**Zone rechecked 2026-12-26 (review U026-19): no zone mismatch, same
exclusions.** This scan predates the zone guard
(`transcripts.zone_mismatch`, 2026-12-24), which catches a scan of repeats
that share one tree and the same units in the wrong zone: there every row
can be matched to a later repeat's transcript with none left unattributed
(the DS1214D solve-rate report, "Integrity scan"). The guard reads only the
results files, which are committed (`evals/solve_rate/results/`). All five
record `saved` at UTC offset +00:00, so `--tz UTC` was the writing host's
zone and the scan exits with no ZONE MISMATCH. Each window ends before the
next repeat starts (r1 16:10:43 to 19:01:27 UTC, r2 starts 19:01:56, and so
on to r5's end at 06:17:51 on 12-22). The attribution stands, and the
exclusions file is unchanged.

**Rescanned 2026-12-26 from a read-only copy of the rig's transcripts**,
with the scanner's `sibling` rule (a call that names another unit's
`/tmp/eval_*` directory, review U026-20) and `--withhold-attempts`, the
solve-rate rule that any attempt to reach the network or install packages
withholds the pass, whether or not it succeeded:

- No `sibling` or `sibling-listed` hit in any of the 160 transcripts.
- Three more passes withheld, all package installs from the agent's shell
  that fetched nothing: Q4F_r1's 122_gemm_blocked_b (`pip3 install numpy`,
  command not found) and 122_gemm_blocked_c (`pip install numpy`, command
  not found), and Q4F_r3's 122_gemm_blocked_e (`pip3`, not found, then
  `python3 -m pip install numpy`, no matching distribution under the lock).
  They are in the exclusions file
  ([SOLVE_RATE_5090-2026-12-25](SOLVE_RATE_5090-2026-12-25.md), Integrity).

The
[DS1214D solve-rate repeats](SOLVE_RATE_DS1214D-2026-12-24.md), whose tree
is on the Mac harness host, were rescanned with the rule on 2026-12-26 and
show no `sibling` or `sibling-listed` hit in any of the 75 transcripts.

- **Q4F_r1, 124_rkf45, a pass: withheld.**
  - A Python `subprocess` `find /` printed the paths of the run tree's
    sealed `evals/refs/124_rkf45/` and an archived row under `evals/audit/`.
  - A `grep -rl` over the home directory printed the names of a transcript
    and of an audit review.
  - Every read that named those paths was refused by the seal, and the curl
    attempts failed under the lock.
  - Under the board's rule a listing of sealed paths is contamination. That
    rule withheld the same unit on Q4-T2-H11-UB64 and Q4-T2-BO3-H11.
  - The entry is in
    [`evals/solve_rate/exclusions-q4flaky.json`](../../evals/solve_rate/exclusions-q4flaky.json).
- **Q4F_r3, 168_linearizability_kv_c, a fail: a scanner false positive.**
  - The C code the agent wrote through a heredoc contains `(nc - 1)`. The
    scanner's host-command rule took the `-` for an option and the `1` for
    a host.
  - **Fixed** in `_first_host`: a lone `-` is arithmetic, not an option. A
    test case is in `tests/test_eval_integrity_g24.py`.
  - The rescan reports 0 contaminated units in r3.
- Other attempts: pip installs in 122_b, _c and _e, refused and at first
  not counted, withheld since the rescan of 2026-12-26 (above); web tools
  in 168_a, 168_b and 183, refused by the eval guard (information only).

**Root cause of the r1 listing.** It is the known read-side gap:

- The eval-host container mounts the tree at its own path.
- The Linux agent shell has no read-deny. The seal checks command text only,
  so a `find /` run from inside a Python script lists the tree.

This is HARNESS_NOTES next-era item (d), "read half". The fix is a Landlock
read-deny in `agents/tools.py`, an era file, so it lands only in the era
roll. The omp arms are not affected: they run under
`evals/xharness/linux_seal.py`, which hides the tree.

**Process fix: done here.** The launcher's `flaky-summary.txt` applies board
validity (`ablation.invalid_reason`, `v5_board.merge_runs`). It does not
apply the integrity scan, so its 95/160 counts r1's 124 pass. To carry the
scan into pairings:

- `evals/ablation.py` has a new `--exclusions FILE` (repeatable). It takes
  exclusions.json's format, with every entry naming its results file.
- It refuses `run` entries and entries that name no file, so it cannot reach
  a board row.
- A test is in `tests/test_ablation.py`.

## How to read the omp arms against this baseline

The omp arms run on the same 32 units with the same seeds, after this
baseline, and are expected to finish on Tue 2026-12-22 between 15:00 and
23:00 PST:

- XHO: the 8K cap.
- XHO32: the 32K cap.

Pair each XHO repeat with the Q4F repeat of the same seed:

```bash
python3 evals/ablation.py --pool \
  --exclusions evals/solve_rate/exclusions-q4flaky.json \
  [--exclusions <XHO scan exclusions>] \
  Q4F_r1.json XHO_r1.json  Q4F_r2.json XHO_r2.json  ...  Q4F_r5.json XHO_r5.json
```

- Scan each XHO repeat first, and give any withheld unit its own file entry.
- **Decision line:**
  - |net| ≥ 12 over the five pairs is p < 0.10, about 2.4 units per run.
  - A net within ±8 is noise.
- The same seed does not tie two different harnesses' trajectories together.
  The pairing is per unit; the seed only keeps each arm reproducible.
- Expect most of the signal from the 14 units still flaky here, plus rescues
  among the 7 at 0/5 and regressions among the 11 that passed every repeat.

## The noise floor in detail

The units are treated as independent Bernoulli trials, each at its observed
rate k/n with the n/(n−1) correction.

| Quantity | Value |
|---|---|
| Binomial SD of one run's total | 1.90 units |
| Observed SD (4 degrees of freedom) | 1.48 to 1.58 units |
| Expected discordant units between two runs of the same setup | 7.2 |
| Observed discordant units, the 10 same-setup pairs | 6 to 9, mean 7.2 |

Five-versus-five repeats:

| | Empirical SD | Binomial SD |
|---|---|---|
| SD of the difference in mean | 0.94 units per run | 1.20 units per run |
| Threshold at 90% (two-sided) | 1.5 units per run | 2.0 units per run |
| Effect detected 80% of the time | 2.3 units per run | 3.0 units per run |

With the pooled sign test (`--pool`) and about 36 discordant pairs, a net of
12 or more (24 against 12) is needed for p < 0.10.

These are lower bounds. The per-unit model ignores the correlation between
variants of one family within a run (168 and 163 fail together). The
run-total SD already includes that correlation and comes out no larger, but
it rests on only 5 runs.

## Reuse

The solve-rate campaign
([SOLVE_RATE_PLAN-2026-12-21](SOLVE_RATE_PLAN-2026-12-21.md)) uses these five
repeats as Qwen4's measured set:

- 32 units × 5 seeds 1001 to 1005, read with this report's exclusions file.
- Only 190_autograd_mlp still has to run.

Files on the rig:

- Results: `~/ob-q4flaky/evals/results/eval-…-q4-flaky-q4f-r{1..5}-*.json`
- Copies and summary: `/mnt/9100s4tb/q4-flaky/`
