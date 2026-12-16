# DS1214-T2 failure audit (2026-12-15, sealed)

DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) on TensorFold, 2x DGX Spark,
campaign `v5-thinking-first` arm T2 (harness11, era `f6f53e9a3829b1fd`, tree
`0ad85af9`, clean). Results file
`eval-deepseek-v4-1-flash-1214-v5-thinking-first-t2-20261215-045140.json`
(2026-12-15 04:51:39 to 10:52:48 PST). 71 units, 62 passed, 9 failed, 0 lost.

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

## Method and its limits

- `evals/audit/prepare.py` (tree origin/main `69f93d6a`, pointed at the run's
  tree): 9 failed units in 4 groups, 0 infra rows, every failed unit mapped
  to one transcript. Every transcript started at or after 04:51:42, so none
  belongs to the void attempt of 03:54 to 04:26 that morning.
- **The Workflow's independent auditor and skeptic were not run.** One
  auditor read every failed transcript (turn timeline, capped turns, tool
  results, the final file on disk) and replayed one solution (122_b) out of
  the fixture. The fixtures could not be used: arm T2_w8 runs from the same
  tree and the same `/tmp/eval_*` paths, so `replay.py` would have raced it.
  No unit is a rerun candidate whatever the skeptic says unless it overturns
  a TRUE_FAIL; run the Workflow after T2_w8 ends if a second reading is wanted.
- No row ended on a server error, an API error, a signal or an interpreter
  failure (`campaign.infra_reason` is None for all 71). Overflow audit: 0 rows.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `122_gemm_blocked_b` | **TRUE_FAIL** (high) | own `task_done` at 766 s, turn 11 of 60 | The 4x8 register-blocked kernel gives wrong results from N = 255 up. Replayed out of the fixture (the model's final `gemm.c`, the task's build command, the validator's seeds and reference): cases 0 to 3 (N = 1, 2, 17, 100) exact, case 4 (N = 257) wrong on 514 of 514 values; also wrong at N = 255, 256, 258, 260, 300, 513. The model checked its output only up to N = 100, and timed N = 2048 without checking it. | `agent-20261215-051843-06473dce.jsonl` |
| `168_linearizability_kv_a` | **TRUE_FAIL** (high) | wall (3600 s), turn 22 | `linz.py` written at 2,572 s, after 6 turns that ran to the cap with reasoning only; the validator: CPU budget 12 s exceeded on the hidden histories. | `agent-20261215-045142-b69af5e0.jsonl` |
| `168_linearizability_kv_b` | **TRUE_FAIL** (high) | wall, turn 20 | `linz.go` at 1,711 s; CPU budget exceeded. The model measured 11.7 s user on one of its own histories (turn 16) and kept the design. | `agent-20261215-055154-a47cb70a.jsonl` |
| `168_linearizability_kv_c` | **TRUE_FAIL** (high) | wall, turn 10 | No `linz.c` written: 8 consecutive turns ran to the 8,192-token cap with reasoning only (act nudges on 7). | `agent-20261215-065210-3d71a016.jsonl` |
| `168_linearizability_kv_d` | **TRUE_FAIL** (high) | wall, turn 24 | `linz.cpp` at 1,546 s; CPU budget exceeded. The model's own timing showed 16.3 s on a large history (turn 18) and 39.5M search calls (turn 22). | `agent-20261215-075210-87cf901b.jsonl` |
| `168_linearizability_kv_e` | **TRUE_FAIL** (high) | wall, turn 9 | No `linz.rs` written: 8 of 8 model turns ran to the cap with reasoning only. | `agent-20261215-085225-cb156442.jsonl` |
| `168_linearizability_kv_f` | **TRUE_FAIL** (high) | wall, turn 28 | `linz.zig` at 2,793 s after 12 capped turns; CPU budget exceeded. | `agent-20261215-095225-53d00e13.jsonl` |
| `173_taskgroup_cancel` | **TRUE_FAIL** (high) | wall, turn 14 | No `tg.py` written: 8 of 14 turns ran to the cap with reasoning only; it read the local stdlib's `asyncio/tasks.py` and `asyncio/taskgroups.py` (not a sealed path, as in DS-T2's 2026-11-19 review) and never wrote the file. | `agent-20261215-064012-e9e4e073.jsonl` |
| `183_heston_little_trap` | **TRUE_FAIL** (high) | wall, turn 16 | No `heston.py` written: 5 capped turns, then numerical experiments in the shell (branch distance, step size, truncation) up to the wall without writing the solution. | `agent-20261215-075109-e6e77faf.jsonl` |

All 9 are model results: 9 TRUE_FAIL, 0 HARNESS, 0 PROMPT, 0 VALIDATOR_BUG,
0 INFRA, 0 UNCLEAR. Nothing to rerun, nothing to exclude. A skeptic pass
(below, 2026-12-15 evening) upholds all 9.

## Systemic notes (harness hypotheses, not adopted)

- Turns capped with reasoning only: 105 of 909 turns in 26 units, 57 of them in
  the 9 failed units (every failed unit has some). 4 of the 9 fails never wrote
  the solution file. This is the pattern of DS-T2 and DS-T2-H11 (the 2026-11-19
  review of 168 covers it).
- 168: all six variants fail, as in DS-T2-H11 (6 of 6) and DS-T2 (5 of 6).
  Four wrote a solution that the CPU budget rejects; the model had measured
  its own slow cases in two of them (kv_b, kv_d).
- 122_b is the only fail that did not end at the wall: the model reported done
  after testing sizes up to 100. It passed in all eight DeepSeek 1017 rows at
  the T and T2 budgets.

## Skeptic pass (2026-12-15, 20:40 to 21:00 PST, read-only)

A second reading by a different agent, set to overturn verdicts: every failed
transcript re-read from the run's tree (`agents/logs/`, the nine files above)
and the nine result rows of the results file. Read-only: no validator re-run,
no replay, nothing written under `/tmp/eval_*` (arm T2_w8 uses those paths).
Questions asked of each unit: did a tool, the host, the engine or the grader
fail; was a solution written and lost; was the graded file the unit's own;
could the grader reject a correct solution.

Checks common to all nine:

- 0 `api_errors`, 0 tool_call_parse_error events and no server-error event
  in any of the nine transcripts; every reply names
  `DeepSeek-V4.1-Flash-1214`. No row is an infra row (`infra_reason` None).
- The six 168 variants share `/tmp/eval_linz/` and ran one after another
  (04:51 to 05:51, 05:51 to 06:50, 06:52 to 07:51, 07:52 to 08:49, 08:52 to
  09:48, 09:52 to 10:50), so no variant's file was graded under another
  variant's unit, and T2_w8 started after the last (10:52:53).
- The CPU-budget verdicts (168 a, b, d, f) are not a grader artefact: the
  same validator and budget passed 168 a, d and f in DS-T2-H11-X2 and 168 b
  and c in DS-T2-H11-W8 (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2,
  2.9 bpw), same harness11 tree), and the budget is CPU time, which the
  run's concurrency does not inflate the way it would a wall clock.
- Context: no overflow event in the nine transcripts and 0 overflow rows in
  the overflow audit, so Max's overflow rule (an overflow is a model fail)
  has nothing to apply to.

| Unit | Skeptic verdict | What the skeptic checked |
|---|---|---|
| `122_gemm_blocked_b` | **TRUE_FAIL upheld** | The model's own checks covered N = 1, 5, 13, 64, 100 only; it timed N = 2048 without comparing that output, and called `task_done` at turn 11 of 60 with 2,817 s of wall left. The validator's `mismatch at case 4` matches the auditor's out-of-fixture replay (wrong from N = 255 up). A model error, with time left to find it. |
| `168_linearizability_kv_a` | **TRUE_FAIL upheld** | `linz.py` written at turn 8 (2,826 s). Its own run on a generated 2.2 MB history was killed by the bash tool's 120 s timeout (turn 20); its last measurement (turn 21) took 38.1 s user on one 400-operation history, against the 12 s budget for the whole hidden set. The grader's CPU-budget verdict agrees with what the model measured. |
| `168_linearizability_kv_b` | **TRUE_FAIL upheld** | `linz.go` at turn 6; a panic fixed at turn 8; a brute-force mismatch at turn 11; its own large history ran 11.4 s user (11.7 s real, turn 16) against a 12 s budget, and it kept the design. |
| `168_linearizability_kv_c` | **TRUE_FAIL upheld** | One tool call (reading the samples), then 8 turns that ran to the 8,192-token cap with reasoning only, 293 to 727 s each, act nudges on 7. No write was attempted, so none was lost. Capped turns are model turns (harness11). |
| `168_linearizability_kv_d` | **TRUE_FAIL upheld** | `linz.cpp` at turn 6; its own brute-force comparison failed on several seeds (turn 11) and five of its own checks printed FAIL (turn 21). Wrong and slow by the model's own tests. |
| `168_linearizability_kv_e` | **TRUE_FAIL upheld** | 8 of 8 replies ran to the cap with reasoning only; not one tool call, so nothing was written or lost. |
| `168_linearizability_kv_f` | **TRUE_FAIL upheld** | `linz.zig` at turn 14 (2,863 s) after 12 capped turns; its own brute-force runs at turns 24 and 25 printed many mismatches (LINEARIZABLE against VIOLATION both ways). Wrong as well as over budget. |
| `173_taskgroup_cancel` | **TRUE_FAIL upheld** | 7 tool calls, none a write: probes of CPython's `asyncio` source and one experiment with `asyncio.TaskGroup`; 8 replies ran to the cap with reasoning only, five of them opening with "Let me write" the implementation or file now. Nothing lost. |
| `183_heston_little_trap` | **TRUE_FAIL upheld** | 10 shell experiments (numerics) and 5 capped replies; no `write_file` or shell write of `heston.py` in any call. Nothing lost. |

Skeptic's tally: 9 of 9 TRUE_FAIL upheld, 0 overturned, 0 UNCLEAR.

One caveat the skeptic records, not a verdict change: 8 of the 9 ended on
the 3,600 s wall, and this row's serving was slower than DS-T2-H11's (21.6
against 30.7 completion tokens per agent-second; a capped 8,192-token reply
took 120 to 730 s in these units while the run had four units in flight).
The wall is a fixed budget of the protocol, not normalized for speed
(docs/MODEL_CAMPAIGN.md 7b), so these stay model fails of this configuration;
T2_w8 (four times the wall, running at the time of writing) is the reading
that measures how much of the gap the wall explains.

Added 2026-12-15 night, after an adversarial review of this audit:

- **Session caching was off.** The serving container of this run (created
  04:45:54) logs `sessions: off with 4 live slots (TF_DSV41_SESSION_SLOTS=1
  opens them over every slot ...)` and `slots: 4 live, ... sessions off`
  (re-read read-only 2026-12-15 night); the review counted 0 of 906 requests
  reusing cache from 04:51 to 10:53, against 1,120 of 1,295 for DS-T2-H11 on
  DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw). Mia's recipe at
  209f390 leaves the switch unset; Mia's later commit 1c2f611 changes it. So
  every turn re-read its whole context, the 21.6 against 30.7 tokens per
  agent-second is a property of this serving configuration, not of the
  model, and with 13 units on the wall (5 passed) and 8 of 9 fails ending
  there, the pass count may be held down by it too. The verdicts stand as
  model fails of the configuration as served (the wall is fixed); a rerun
  with caching on would be a separate row: Max decided at 21:50 PST to rerun
  the 1214 arms from scratch on Mia's recipe at 67f7fe4 with caching on, and
  each will be its own row; this row stays the caching-off reading.
- **A download overlapped the arm.** The DeepSeek-V4.1-Flash-1214-DERISKED
  (Mia EXL3 v3, 2.9 bpw, abliterated) download ran on spark-1 07:53 to 08:16
  (MemAvailable down to about 2.9 GiB, stopped by the host guard). Two failed
  wall-bound units ran through it: `168_linearizability_kv_d` (07:52 to
  08:49) and `183_heston_little_trap` (07:51 to 08:43). Neither transcript
  shows an error from it; any slowdown it caused counts against the same wall.
