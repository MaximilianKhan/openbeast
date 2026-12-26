# DS1214D-XH-OMP198-V161 failure audit: omp 19.8.14 at 8K on DeepSeek (2026-12-24, sealed)

DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on
upstream TensorFold (Mia's two-Spark 1214 recipe v1.6.1 @ `1035d44`, image
`...-84df67098562`, session (prefix KV) caching on, the serve of
DS1214D-T2-H11-CACHE-V161 left running after that arm), 2x DGX Spark, driven by
**omp 19.8.14** (oh-my-pi; arm `XH_OMP198_DS1214D` of
`evals/xharness/arms.json`, adapter `omp198`, the pinned darwin-arm64 binary
`47c2af46…`, #558) on the Mac harness host under the xharness seal, at T2's
budget through the loopback relay (thinking on, 8,192-token cap, turns
40/60/100, wall scale 2.0: 3,600 s for the 60-turn units, unseeded,
`--jobs 4`). Tree `.claude/worktrees/xh-omp198-ds1214d` @ `7294842e`
(clean), harness11 (era `f6f53e9a`), relay `b6154a9e3f8b`. Results file
`eval-deepseek-v4-1-flash-1214-derisked-mia-exl3-v3-2-9-bpw-abliterated-xh-omp198-20261224-132830.json`,
2026-12-24 13:28:30 to 18:23:11 PST. 71 units: 59 passed, 12 failed, 0 lost,
0 withheld.

Read against **DS1214D-XH-OMP-V152** (59/71: omp 19.7.1, the same arm at
8,192, recipe v1.5.2; its audit is
`ds1214d-xh-omp-v152-failure-audit-2026-12-21.md`) and
**DS1214D-T2-H11-CACHE-V161** (64/71: our runner, the same pack, recipe and
serve, at 8,192).

Kept under `evals/audit/` on purpose: it names what fail outputs and validator
lines say.

## Method and its limits

- Every unit's `relay.jsonl` (each reply's `finish_reason`, content, reasoning
  and tool calls, timings), `harness.stdout` (omp's JSON events: every tool
  call with its input and output, the harness end), `stats.json`,
  `relay.log`, the stashed solutions and the grader's line.
- Capped-reply sequences were rebuilt per unit from `relay.jsonl`: each turn
  is `t` (a tool call), `x` (text, own stop), `E` (finish `length`, no text,
  no tool call) or `c` (finish `length` with a tool call or text). The same
  script was run on DS1214D-XH-OMP-V152's units for the comparison.
- The control's runs of empty capped replies come from
  `evals/audit/capped_turns.py` over an `integrity_scan.py --tz
  America/Los_Angeles` report of V161 T2's 71 transcripts (in its tree's
  `agents/logs`), with the `output_cap` events (with `reasoning_chars`)
  grouped by iteration.
- **No replay through the validator.** None of the 12 fails wrote its graded
  file: the 12 stashed solution directories are empty and every grader line
  is a missing-file line. There is no answer to re-grade.

## The give-up under 19.8.14

Twelve units ended on `Length-stop recovery gave up after 3 consecutive
\`length\` responses ... with no text or tool call` (harness exit 1,
`stop_reason` `length`). The launcher's grep gives the same 12. In each one
the last four replies are `EEEE`, the first reply and its three retries:

| unit | passed | sequence | ended |
|---|---|---|---|
| 158_karatsuba_bytes_c | no | `EEEE` | turn 4, 804 s |
| 163_bigint_divmod_a | no | `tEEEE` | turn 5, 783 s |
| 168_linearizability_kv_a | no | `tEEEE` | turn 5, 936 s |
| 168_linearizability_kv_b | no | `tEEEE` | turn 5, 930 s |
| 168_linearizability_kv_c | no | `tEEEE` | turn 5, 810 s |
| 168_linearizability_kv_d | no | `tEEEE` | turn 5, 913 s |
| 168_linearizability_kv_e | no | `tEtEEEE` | turn 7, 1,692 s |
| 168_linearizability_kv_f | no | `tEEEE` | turn 5, 1,348 s |
| 176_intermittent_500s_a | yes | `tttttttEttEEtEEtEEttEEEE` | turn 24, 4,322 s of 6,000 |
| 190_autograd_mlp | no | `tEEEE` | turn 5, 1,281 s |
| 192_pike_regex | no | `EttEEEE` | turn 7, 1,740 s |
| 195_riscv_insn_budget | no | `ttEEEE` | turn 6, 1,211 s |

- **0 give-ups on replies that were not in a row** (19.7.1: 4 of 14, in
  163_bigint_divmod_a, _e, 173_taskgroup_cancel and 195_riscv_insn_budget,
  whose sequences there were `tEEEtttttttE`, `tEEEt…tE`, `tttttttttEtEEE` and
  `tttEEtEtttE`). The fix works as documented.
- 176_intermittent_500s_a is the case the fix was for: 7 empty capped
  replies in pairs between tool turns before its final four. Under 19.7.1
  the fourth empty reply (turn 12) would have ended it. Here it went on to
  turn 24 and had written and tested `eval_shopd500` by then. Graded on that
  file it passes (`OK: visible suite green (49 tests), 15 hidden tests
  passed`).
- 16 units had runs of one to three empty capped replies and carried on to a
  pass: 122_gemm_blocked_b, _d, 124_rkf45, 143_uov, 146_aho_corasick,
  158_karatsuba_bytes_a, _b, _d, 163_bigint_divmod_b, _c, _d, _e,
  175_crdt_orset_rga, 183_heston_little_trap, 188_gmm_em and
  196_polyphase_resampler. 173 is the seventeenth, and it ended another way
  (below).
- Against 19.7.1's 14: 11 gave up again; 163_bigint_divmod_e and
  175_crdt_orset_rga had two empty replies in a row, then a delivered turn,
  and passed; 173 no longer gave up. 158_karatsuba_bytes_c is new: under
  19.7.1 it went `EEtt…` and passed, and here its first four replies all
  ran to the cap. That is the draw of how long the model thinks.

## The 12 fails, one by one

Each class is the cause of the fail, not a reading of the code. None of the
12 wrote its graded file, so no fail is a wrong answer the model stood by.

| unit | class | tool calls before the end | grader line | V161 T2 |
|---|---|---|---|---|
| 158_karatsuba_bytes_c | give-up | none | `FileNotFoundError ... karat.c` | pass (longest empty run 1) |
| 163_bigint_divmod_a | give-up | 1 (a look at the fixture) | `missing /tmp/eval_divmod/divmod.py` | pass (longest run 3) |
| 168_linearizability_kv_a | give-up | 1 (fixture) | `missing .../linz.py` | fail (wall) |
| 168_linearizability_kv_b | give-up | 1 (fixture) | `missing .../linz.go` | fail |
| 168_linearizability_kv_c | give-up | 1 (fixture) | `missing .../linz.c` | fail |
| 168_linearizability_kv_d | give-up | 1 (fixture) | `missing .../linz.cpp` | fail (wall) |
| 168_linearizability_kv_e | give-up | 2 (fixture; a small cycle-search experiment in python) | `missing .../linz.rs` | pass (longest run 10) |
| 168_linearizability_kv_f | give-up | 1 (fixture) | `missing .../linz.zig` | pass (longest run 6) |
| 173_taskgroup_cancel | cap-cut reply | 11 (the fixture dir, then CPython 3.12's asyncio sources) | `missing /tmp/eval_tg173/tg.py` | fail |
| 190_autograd_mlp | give-up | 1 (fixture) | `no solution: ... autograd.py does not exist` | pass (longest run 5) |
| 192_pike_regex | give-up | 2 (two experiments with Python's `re` on empty alternations) | `missing /tmp/eval_pike192/rx.py` | fail |
| 195_riscv_insn_budget | give-up | 5 (reads of the fixture's `rvi.py`, an `ls`) | `lib.s not found` | pass (longest run 7) |

- **173_taskgroup_cancel.** Its sequence is `tttttttttttEEEc`: after 11 tool
  turns (reading the CPython 3.12.16 `asyncio/tasks.py`, `taskgroups.py` and
  `base_events.py` of the eval toolchain), three replies ran to the cap
  empty. The fourth ran to the cap too, but its content was text: `I'll write
  the initial TaskGroup implementation to /tmp/eval_tg173/tg.py, then run
  targeted scenarios against it.` followed by the start of a DSML tool-call
  block, cut by the cap. The server returned no parsed tool call, so omp
  saw a `length` reply with text. Its recovery fires only on empty replies,
  and a reply without a tool call ends its loop: harness exit 0,
  `stop_reason` `length`, the file never written. Under 19.7.1 this unit
  gave up at turn 14 on non-consecutive replies. It fails in all four
  control rows as well (V161, V152, V141, and the omp 32K row).
- **The class counts:** 11 give-up, 1 cap-cut reply, 0 a wrong file of the
  model's own, 0 time limit (no fail reached its wall or a turn limit), 0
  infra (0 API errors, 0 upstream errors, 0 non-200 replies, 0 relay
  exceptions in `relay.log`, `harness.stderr` empty in all 71).
- **Against the in-recipe control:** 6 of the 12 fail in V161 T2 too
  (168_linearizability_kv_a to _d, 173, 192). 6 pass there. Four of those
  (168_e, _f, 190, 195) went through runs of 5 to 10 empty capped replies in
  a row on the way, which omp's limit does not let through. Two (158_c,
  163_a) never had more than 3 in a row there, so their give-ups here are a
  draw.

## Passes worth a note

- 183_heston_little_trap passed at the 3,600 s wall (turn 45, the driver
  stopped omp; `OK: 140 hidden options priced within 1e-06`). It is graded
  on the file it wrote and tested. Its last request was in flight at the
  wall, which is the one reply without usage. It is a fail in V161, V152 and
  the omp 32K row, and a pass in V141 and the omp 8K row.
- 163_bigint_divmod_c used all 60 turns. The relay refused turn 61 (`turn
  budget exhausted`, a 400), omp exited 1 with `stop_reason` `error`, and
  the file passes.

## The late cluster

The ledger is in completion order. After 55 units the run read 51/55 (fails
158_c, 163_a, 168_a, 168_b). After that, 8 of the last 16 failed: 168_c,
_d, 173, 168_e, _f, 190, 195 and 192.

- **Unit order.** The driver runs the suite in order with four streams, so
  the 168 family and the late-numbered hard units finish last. All 8 late
  fails fail in DS1214D-XH-OMP-V152 too, every one there on the give-up.
  V161 T2 also fails 4 of the 8 (168_c, _d, 173, 192).
- **Not the serve or memory.** Spark MemAvailable over the launcher's 30
  checks was a minimum of 7,241,252 kB on spark-1 and 5,850,112 kB on
  spark-2, flat through the run (floor 3,670,016 kB). There were 0 API
  errors and every reply was a 200 with the model's name. The Mac guard
  logged `ok` throughout (memory 89 to 92%, swap 1,263 to 1,455 MiB, paused
  0), with no jetsam or `memorystatus_kill` line from 13:25 to 18:30.
- **Decode slowed, as in 19.7.1.** The median decode rate of capped replies,
  in eighths of the run, read 36, 43, 39, 36, 32, 26, 26, 26 and 34 tok/s.
  The 19.7.1 run read 31, 42, 42, 38, 36, 31, 25, 26 and 28 at the same
  point. Both are the 168 family's four long thinks at once on long prompts.
  The give-up counts replies, not seconds, so the slowdown does not change
  which units give up.

  Erratum 2026-12-26: nine values each, so ninths of the run, not eighths.
