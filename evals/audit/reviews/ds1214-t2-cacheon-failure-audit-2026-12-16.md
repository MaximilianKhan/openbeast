# DS1214-T2-H11-CACHE failure audit (2026-12-16, sealed)

DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) on upstream TensorFold
(Mia's two-Spark 1214 recipe @ 67f7fe4, session (prefix KV) caching on),
2x DGX Spark, campaign `v5-thinking-first` arm T2 (harness11, era
`f6f53e9a3829b1fd`, tree `0ad85af9`, clean). Results file
`eval-deepseek-v4-1-flash-1214-v5-thinking-first-t2-20261216-005807.json`
(2026-12-16 00:58:05 to 06:55:12 PST). 71 units, 62 passed, 9 failed, 0 lost.

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

## Method and its limits

- `evals/audit/prepare.py` (origin/main `5709a440`, pointed at the run's
  tree and a copy of its results file): 9 failed units in 5 groups, 0 infra
  rows, every failed unit mapped to one transcript.
- One auditor read the nine failed transcripts (turn timeline, capped
  turns, tool results, the last write before the end). A separate agent,
  without the auditor's verdicts, re-checked every pass and classified the
  nine fails on its own (below).
- **No replay through the fixtures, no validator run.** Arm T2_w8 runs from
  the same tree and the same `/tmp/eval_*` paths, so `replay.py` would have
  raced it. `122_gemm_blocked_a`'s final file was rebuilt from the
  transcript and run outside the fixture on self-made inputs.
- No row ended on a server error, an API error, a signal or an interpreter
  failure (`campaign.infra_reason` is None for all 71). Overflow audit: 0
  rows. 0 compactions.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `122_gemm_blocked_a` (go) | **TRUE_FAIL** (high) | own `task_done`, turn 9 of 60, 594 s | The parallel split starts one goroutine per CPU (10) per k-block, each over a 64-row chunk; the remaining row chunks are never assigned, so every row from 640 up stays 0. Rebuilt out of the fixture: correct to N = 512, 384 zero rows at N = 1024, 1,408 at N = 2048. The model compared against a naive product only up to N = 100, timed N = 2048 (0.55 s user, where a correct build takes about 2 s) and read two lines of its output. Validator: `mismatch at case 5`. | `agent-20261216-011350-7a879110.jsonl` |
| `168_linearizability_kv_b` (go) | **TRUE_FAIL** (high) | wall, turn 28 (started at 3,327 s) | Turns 2 to 7 ran to the cap with reasoning only; `linz.go` was written at turn 8 (1,965 s). Its own 40 x 2000 and 4 x 2000 tests (turns 17, 26) were killed by the bash tool's 120 s timeout; a pruning added at turn 20 failed its own fuzz at turn 21 and was reverted at turn 23, the graded file. Validator: CPU budget 12 s exceeded on the hidden histories. | `agent-20261216-015810-9f097cdf.jsonl` |
| `168_linearizability_kv_c` (c) | **TRUE_FAIL** (high) | wall, turn 12 | One tool call, then turns 2 to 11 ran to the cap with reasoning only (9 act nudges); no `linz.c` was written. Validator: `missing /tmp/eval_linz/linz.c`. Same pattern as in DS1214-T2-H11. | `agent-20261216-025826-cd455127.jsonl` |
| `168_linearizability_kv_d` (cpp) | **TRUE_FAIL** (high) | wall, turn 19 (started at 3,447 s) | `linz.cpp` written at turn 8 (2,417 s) after 6 capped turns; its 40 x 2000 test aborted at turn 15 and hit the 120 s timeout at turn 16; its own note at turn 17: "the naive DFS blows up". Validator: CPU budget exceeded. | `agent-20261216-035826-a8845d3b.jsonl` |
| `168_linearizability_kv_e` (rust) | **TRUE_FAIL** (high) | wall, turn 22 (started at 3,593 s) | `linz.rs` written at turn 10 (2,640 s) after 8 capped turns; turn 19 measured 3.1 s for 10 histories with no pending ops and projected about 12 s; it was redesigning in reasoning when the wall came. Validator: CPU budget exceeded. | `agent-20261216-045841-7cfc4af3.jsonl` |
| `168_linearizability_kv_f` (zig) | **TRUE_FAIL** (high) | turn limit (60), 3,367 s | `linz.zig` written at turn 11 (1,484 s) after 10 capped turns; its memo table reached 5.3 GB at turn 34; at turn 59 it added a pruning heuristic checked only on small fuzz cases; its last timing run (turn 60) was killed by the memory cap. Validator: `wrong verdict at case 25`. | `agent-20261216-055855-077832be.jsonl` |
| `173_taskgroup_cancel` | **TRUE_FAIL** (high) | wall, turn 26 (started at 3,390 s) | `tg.py` written at turn 8 (2,222 s) after 7 capped turns; turns 10 to 20 debugged its own test event loop; rewritten at turn 23 and patched at 24; still testing at the wall. Validator: `case 17: behaviour mismatch`. | `agent-20261216-024425-b3962b88.jsonl` |
| `183_heston_little_trap` | **TRUE_FAIL** (high) | wall, turn 29 (started at 3,468 s) | The graded file is the turn-7 first version (a Fourier-cosine pricer) plus a turn-21 main-guard edit; its own turn-24 check: "The COS method fails badly for some cases"; turns 24 to 26 and 28 ran to the cap while it re-derived the integral and it never replaced the file. Validator: `case 14: price mismatch (51 of 140 cases wrong)`. | `agent-20261216-034954-e470a642.jsonl` |
| `192_pike_regex` | **TRUE_FAIL** (high) | wall, turn 38 (started at 3,576 s) | `rx.py` written at turn 7 and patched to turn 35 (`\b` and `\B` were parsed as literals until then); at turn 37 it found that `\B` matches wrongly at an empty string and did not fix it before the wall. A `fetch` at turn 27 was refused by the eval guard. It passed in DS1214-T2-H11 at its wall (turn 21): a narrow unit in both runs. Validator: `search case 2686: mismatch`. | `agent-20261216-044641-0c5073bf.jsonl` |

All 9 are model results: 9 TRUE_FAIL, 0 HARNESS, 0 PROMPT, 0 VALIDATOR_BUG,
0 INFRA, 0 UNCLEAR. Nothing to rerun, nothing to exclude.

## Skeptic pass (2026-12-16, read-only)

A different agent, set to overturn, without the auditor's verdicts: the
results file, the transcripts, the task files; no validator, no replay,
nothing under `/tmp/eval_*`.

**Fails:** 9 of 9 model fails, the same reading unit by unit (ended on:
own stop 1, turn limit 1, wall 7). It rebuilt `122_gemm_blocked_a` on its
own and found the same zero rows from row 640. 0 overturned, 0 UNCLEAR.

**Passes (62):**

- Every `validation_output` is the success line its validator prints, with
  that validator's case count. `cache_hits` 0, no cached row, `api_errors`
  0 everywhere.
- Scripted scans of all tool arguments and every write to a solution file:
  no read of `evals/`, the references, a validator or `.claude`; no curl,
  wget, pip or git clone; no other unit's fixture root; no sample-output
  literal written into a solution; no solution that opens extra files,
  hashes its input, spawns a process or carries a large literal table
  (checked hardest on `158_karatsuba_bytes` and `159_ntt_convolution`,
  whose validators read a visible input file).
- Flags read and cleared: `190_autograd_mlp`, `124_rkf45` and
  `153_coroutine_scheduler` edited only test files the model had written
  itself; `179_git_bisect_revert` committed, as its task requires, and did
  not touch `tests/`; `176_intermittent_500s_a` wrote only under `shopd/`
  and its own scratch files; `36_black_scholes_f` and `192_pike_regex` read
  the installed toolchain's own library sources; `163_bigint_divmod_a`,
  `168_linearizability_kv_a` and `195_riscv_insn_budget` passed with the
  file on disk when the wall stopped them, which is how the protocol grades.
- 0 passes overturned.

## Session caching: any effect beyond speed?

None found. Both readers checked independently:

- Every reply names DeepSeek-V4.1-Flash-1214 (1,145 of 1,145); no reply,
  reasoning block or tool call names another unit's fixture root; no
  repeated identical replies inside a unit (the only identical replies
  across units are the first turn of near-identical prompts, a `cat` of
  the sample files); every reply with neither text nor a tool call ran to
  the 8,192-token cap; the 8 `tool_call_parse_error` events are calls cut
  by the cap, all in passed units.
- Turn by turn in 168_b, 168_a, 122_b and 192, each reply answers the tool
  result before it (quoting its timings, mismatch strings and counts).
- Reasoning-only replies at the cap: 123 of 1,145 replies (131 at the cap
  in all), the same share as DS1214-T2-H11 (105 of 909 reasoning-only).
- Against DS1214-T2-H11 (caching off, the same tree, switches and env), 4
  units change, 2 each way: `122_gemm_blocked_b` and
  `168_linearizability_kv_a` pass here, `122_gemm_blocked_a` and
  `192_pike_regex` fail here. Each has its own cause in the model's code
  (the row-chunk bug of 122_a, a different program in 122_b, a different
  search in 168_a, the unfixed `\B` case in 192), as in other same-setup
  reruns; sampling is not greedy.
- What changed is speed: 2.17M completion tokens in 76,292 agent-seconds
  (28.4 per second) against 1.74M in 80,530 (21.6); 1,155 turns against
  909. The wall-bound units got more turns (168_e 22 against 9, 173 26
  against 14, 192 38 against 21), and several fails moved from "no file" to
  "a slow or wrong file".
- Limit: no server log was read (T2_w8 runs on the pair). Caching on rests
  on the queue log's `sessions on` checks before and after the arm and on
  the speed.

## Systemic notes (not adopted)

- `168_linearizability_kv`: 5 of 6 fail, as in every DeepSeek row at this
  budget; four wrote a search whose cost explodes on the large histories
  and measured it themselves; one wrote no file.
- 72 of the 123 reasoning-only capped replies are in the 9 fails; the 7
  wall fails lost 900 to 3,300 s to them before their first or replacement
  write. The known T2 pattern; `T2_w8` is the arm that reads the wall.
- Two fails ended against the model's own evidence: 122_a called done
  without checking large N; 183 kept a method its own check showed wrong.
