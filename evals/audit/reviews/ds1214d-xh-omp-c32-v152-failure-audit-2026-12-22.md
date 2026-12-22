# DS1214D-XH-OMP-C32-V152 failure audit: omp at a 32K cap on DeepSeek (2026-12-22, sealed)

DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on
upstream TensorFold (Mia's two-Spark 1214 recipe v1.5.2 @ `f8a3630`, image
`...-d8a2bd6625aa`, session (prefix KV) caching on, `SESSION_MARKS=0`,
`THINKING_BUDGET_LOW/MEDIUM=0`, `LOOP_GUARD=0`, the vision sidecar on and
idle), 2x DGX Spark, driven by **omp 19.7.1** (oh-my-pi; arm
`XH_OMP_DS1214D_C32` of `evals/xharness/arms.json`, adapter `omp`, the pinned
darwin-arm64 binary `76f34ddc…`) on the Mac harness host under the xharness
seal, at T2's budget with **one change, the per-turn cap 32,768** (the
adapter's `models.yml` `maxTokens` follows it), through the loopback relay
(thinking on, turns 40/60/100, wall scale 2.0: 3,600 s for the 60-turn units,
unseeded, `--jobs 4`). Tree `.claude/worktrees/xh-omp-ds1214d` @ `e44a1e2b`
(clean), harness11 (era `f6f53e9a`), relay `0a22aa456bec`. Results file
`eval-deepseek-v4-1-flash-1214-derisked-mia-exl3-v3-2-9-bpw-abliterated-xh-omp-c32-20261221-151826.json`,
2026-12-21 15:18:26 to 2026-12-22 00:46:11 PST. 71 units: 61 passed, 10
failed, 0 lost, 0 withheld.

Read against **DS1214D-XH-OMP-V152** (59/71: the same arm at 8,192, the
row before it on the same serve; its audit is
`ds1214d-xh-omp-v152-failure-audit-2026-12-21.md`) and
**DS1214D-T2-H11-CACHE-V152** (65/71: our runner, the same pack, recipe and
serve, at 8,192).

Kept under `evals/audit/` on purpose: it names what fail outputs and validator
lines say.

## Method and its limits

- Every unit's `relay.jsonl` (each reply's `finish_reason`, content,
  reasoning and tool calls, timings), `harness.stdout` (omp's JSON events:
  every tool call with its input and output), `stats.json`, `relay.log`, the
  stashed solutions and the grader's line.
- **No replay through the validator.** Five fails never wrote their graded
  file (four of them `missing ...`, 183 `no solution`). The other five fail
  with validator lines that name the fault (CPU budget, a crash, a mismatch,
  7 of 192 cases wrong); each of them was still working when the wall
  struck, so none is a finished answer the model stood by, and four of the
  five fail in the control too. The verdicts below rest on the transcripts
  and those lines.
- No API error, relay refusal or turn-limit stop in any unit; every one of
  the 980 replies named DeepSeek-V4.1-Flash-1214-DERISKED; the launcher
  verified the serve before and after the arm. 9 replies have no usage: each
  was in flight when the wall stopped its unit and settled afterwards
  (163_bigint_divmod_a 2, the other seven wall units 1 each). Overflow
  audit: 0 rows.
- **One relay exception, no lost data.** In 163_bigint_divmod_a the two
  late settles wrote `stats.json.tmp` at once and the second
  `os.replace` found it gone (FileNotFoundError in the handler thread).
  The unit directory was intact; the turn had been counted before the
  write, and the unit's `stats.json` carries both late turns (35). Fixed
  after the arm: #547 (a removed unit dir) and #548 (the actual race: the
  stats write is serialized).

## What the cap changed

| | 8K (DS1214D-XH-OMP-V152) | 32K (this row) |
|---|---|---|
| Passed | 59 | 61 |
| Units ended on omp's length-stop give-up | 14 (2 passed) | 2 (0 passed) |
| Units ended at the 3,600 s wall | 0 | 9 (1 passed) |
| Replies at the cap | 86 of 771 (78 empty) | 23 of 980 (22 empty) |
| Median time of a capped reply | 250 s (p10 178, p90 336) | 897 s (p10 560, p90 1,253) |
| Agent-hours | 11.0 | 19.9 |

The 14 give-up units of the 8K row, at 32K:

| 8K outcome | Units | At 32K |
|---|---|---|
| Gave up, passed anyway (2) | 163_bigint_divmod_a, _e | both pass again (_a at the wall, turn 35; _e on its own stop, turn 46) |
| Gave up, the control passes: the give-up cost them (7) | 168_linearizability_kv_a, _d, _e, _f, 175_crdt_orset_rga, 176_intermittent_500s_a, 195_riscv_insn_budget | **3 rescued** (175 turn 32, 1,644 s; 176 turn 26, 3,779 s of 6,000; 195 turn 25, 3,580 s); **3 ran out the wall** (168_a, _e with no file, _f with a file that crashes); **1 gave up again** (168_d) |
| Gave up, the control fails too (5) | 168_linearizability_kv_b, _c, 173_taskgroup_cancel, 190_autograd_mlp, 192_pike_regex | 168_b gave up again; the other 4 reached the wall and fail on a written file |

So the 32K cap removed 12 of the 14 give-ups and recovered 3 of the 7
give-up losses; the 168_linearizability_kv family, which needs the longest
thinking before its first write, moved from the give-up to the wall.

## The 2 give-ups

| Unit | Turns, time | Empty capped replies (turn) | Graded file |
|---|---|---|---|
| 168_linearizability_kv_b (go) | 6, 2,655 s | 2, 3, 5, 6 (turn 4 delivered a tool call) | never written |
| 168_linearizability_kv_d (cpp) | 5, 3,573 s | 2, 3, 4, 5 | never written |

168_b is the per-prompt count of the 8K audit again: four empty capped
replies, not in a row, end the unit (evals/xharness/README.md, known gaps).

## The 10 fails

| Unit | End | Turns, tool calls | Empty 32K capped replies (turn) | Graded file / validator | Control V152 | 8K row | Verdict |
|---|---|---|---|---|---|---|---|
| 168_linearizability_kv_a (py) | wall | 5, 1 (a look at the samples) | 2, 3, 4; turn 5 in flight | never written | pass (at the wall) | give-up fail | **WALL: three 32K thinking replies took the wall** |
| 168_linearizability_kv_b (go) | give-up | 6, 2 | 2, 3, 5, 6 | never written | fail | give-up fail | harness stop (the counting bug); the control fails too |
| 168_linearizability_kv_c (c) | wall | 30, 26 | 2, 3, 4 | written turn 5; CPU budget exceeded on the hidden histories | fail | give-up fail | model fail at the wall: its last timing runs showed searches of millions of nodes |
| 168_linearizability_kv_d (cpp) | give-up | 5, 1 | 2 to 5 | never written | pass (at the wall) | give-up fail | **HARNESS: the give-up cost it again** |
| 168_linearizability_kv_e (rust) | wall | 4, 1 | 2, 3; turn 4 in flight | never written | pass (at the wall) | give-up fail | **WALL: 32K thinking replies took the wall** |
| 168_linearizability_kv_f (zig) | wall | 24, 22 | 2 | written by bash; exits -11 on the hidden histories | pass (turn 60) | give-up fail | model fail at the wall: its last call, a stress test, timed out at 300 s |
| 173_taskgroup_cancel (py) | wall | 43, 42 | none | written turn 13; behaviour mismatch on a hidden case | fail | give-up fail | model fail at the wall, still probing scenarios; the control fails too |
| 183_heston_little_trap (py) | wall | 32, 32 | none | no `heston.py` (worked in helper files `dev.py`, `compare.py`) | fail (no file) | **pass** (own stop) | model fail: never wrote the graded file in 32 turns; a different draw from 8K |
| 190_autograd_mlp (py) | wall | 5, 3 | 2, 3; turn 5 in flight | written turn 4 (sample OK); 7 of 192 cases wrong | fail | give-up fail | model fail on a written file; the control fails too |
| 192_pike_regex (py) | wall | 32, 30 | 6 | written by bash; search mismatch on a hidden case | fail | give-up fail | model fail at the wall, still editing; the control fails too |

What the verdicts mean:

- **WALL (2) and HARNESS (1): the three lost to the cap's cost or omp's
  give-up.** 168_a and _e spent the wall on two or three empty 32K replies
  (about 1,000 s each) and never wrote a file; 168_d's four empty 32K
  replies took 3,573 s before the give-up. In the control the same model
  reached a pass on each through 6, 13 and 8 empty 8K replies, each handed
  back by the runner's capped-reply recovery. These are harness-config
  losses: neither cap lets omp reach the control's path on these units.
- **Model fails (7).** Each had tool turns and, except 183, a written file;
  six of them were working when the wall struck. 168_f is the one of these
  the control passes (on turn 60 of 60); 183 is the one the 8K row passed.
- **Infrastructure: 0 of 10.** The relay exception above touched a pass,
  and no fail is explained by the serve, the seal or the relay.

## Flips

Against DS1214D-XH-OMP-V152 (8K): 3 gained (175_crdt_orset_rga,
176_intermittent_500s_a, 195_riscv_insn_budget: each a give-up loss there)
and 1 lost (183_heston_little_trap: a pass on its own stop at turn 35 there,
here 32 turns without writing `heston.py`).

Against DS1214D-T2-H11-CACHE-V152: 0 gained, 4 lost (168_linearizability_kv_a,
_d, _e, _f), one-sided exact sign test p 0.062. Under the flip rule against
V152 and V141 (61 passed by both, 2 failed by both): 0 gained, 1 lost
(168_linearizability_kv_f), p 0.50, not separated from noise. Against
DS1214D-T2-H11-CACHE-V141: 1 gained (163_bigint_divmod_a), 5 lost. All 10
fails also fail in Q4-XH-OMP.

## The passes

61 of 61 validator lines are success lines. 60 ended on omp's own stop
(exit 0; every own stop in the arm passed) and 1 at the wall
(163_bigint_divmod_a: written turn 14, rewritten turn 23 and tested, graded
on the file on disk). The most turns used by a pass were 53 of 60
(163_bigint_divmod_f). 0 overturned.

## Systemic notes

- 23 of 980 replies ran to the 32,768 cap (2.3%, in 10 units): 22 empty, 1
  carrying a tool call (195, turn 7), 0 with text only; the cap was never
  exceeded. 20 of the 22 empty ones are in the fails.
- The units omp ended early at 8K now run long: 980 turns against 771,
  2.56M completion tokens against 1.39M, 39.0M prompt tokens against 15.9M,
  19.9 agent-hours against 11.0.
- Fix or setting, per issue: (1) the give-up: the cap removes most of it, at
  the wall's price; no other omp setting moves it, and no patch to omp. (2)
  The per-prompt count: seen again (168_b); the upstream report owed in
  docs/TODO.md now has a second unit. (3) The relay's stats-write race:
  fixed (#547, #548). (4) Nothing in the serving or the seal contributed.
