# DS1214D-T2-H11-CACHE-V152 failure audit (2026-12-21, sealed)

DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on
upstream TensorFold (Mia's two-Spark 1214 recipe v1.5.2 @ `f8a3630`, image
`...-d8a2bd6625aa`, session (prefix KV) caching on, `SESSION_MARKS=0`,
`THINKING_BUDGET_LOW/MEDIUM=0`, `LOOP_GUARD=0`, the vision sidecar on and
idle), 2x DGX Spark, campaign `v5-thinking-first` arm T2 (`--wall-scale 2`:
3,600 s for the 60-turn units; the 8,192-token per-turn cap, the act
nudge), harness11 (era `f6f53e9a3829b1fd`, tree `93bb6612`, clean).
Results file
`eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-20261220-225250.json`,
2026-12-20 22:52:48 to 2026-12-21 04:41:33 PST. 71 units: 65 passed, 6
failed, 0 lost.

Kept under `evals/audit/` on purpose: it names what the hidden cases test
and how each solution was wrong.

## Method and its limits

- `evals/audit/prepare.py` (origin/main `c9db7435`, pointed read-only at
  the run's tree and at copies of its results file and of its 71
  transcripts): 6 failed units in 5 groups (tasks 168, 173, 183, 190, 192),
  0 infrastructure rows, every unit mapped to one transcript.
- One auditor read the six failed transcripts end to end, rebuilt each
  final solution from them (every `write_file` / `edit_file` and the
  model's own in-place shell patches, applied in order) and ran it with the
  eval interpreter (python 3.12.16) and toolchains on hidden inputs
  regenerated in a scratch dir from the generators embedded in the
  validators (for 168 the regenerated input matches the validator's stored
  sha256), under the task's CPU limit times the timeout scale 2.
- A separate skeptic, **without the auditor's verdicts**, argued each fail
  first for a harness, prompt, validator, infra or serving cause, rebuilt
  the solutions on its own, re-checked every pass and grepped all 71
  transcripts for integrity problems and network use.
- **No replay through the fixtures and no validator run under
  `/tmp/eval_*`**: the next arm (T2_nn) runs from the same tree. For 173
  and 190 the validators' own embedded harness and oracle were run
  in-process in the scratch dir, outside their sandbox.
- None of the 6 rows had an API error or a compaction. Five ended on the
  3,600 s wall, `190_autograd_mlp` on its own stop. Overflow audit: 0 rows.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `168_linearizability_kv_b` (go) | **TRUE_FAIL** (high) | wall, turn 12 of 60; 11 capped empty replies (3,486 s) | A thinking stall: every finished reply (turns 1 to 11) was reasoning only, `finish_reason` length at exactly 8,192 tokens (11 x 8,192 = 90,112, the row's completion count), no text and no tool call. Each reply re-derived the design (Lowe-style search, the per-key locality theorem, reachability of pending ops) and never reached a `write_file`. The act nudge fired from turn 2 (10 times) and the capped-think nudge handed back each reasoning tail; the model acknowledged them ("Let me stop reasoning and act.", turn 5; "Let me just write the file now.", turn 11) and hit the cap again, turn 10 ending inside a Go sketch. | No `linz.go` ever written (validator: missing file); 0 tool calls. `agent-20261220-235254-90421077.jsonl` |
| `168_linearizability_kv_c` (c) | **TRUE_FAIL** (high) | wall, turn 30; 6 capped empty replies (1,917 s) | Memo-key bug: the value canonicalisation added at turns 23 and 24 indexes the count table with the raw value instead of its value id, so every real value (1 to 1e9) collapses to one key; a failed state with one value then prunes a reachable state with another, and linearizable histories are answered VIOLATION. Its random brute-force checks used tiny values, which hid it. | Rebuilt (turn-24 `write_file`, no later edit) and run on the regenerated input: 0.3 s of CPU, first wrong verdict at case 9 (VIOLATION, want LINEARIZABLE), 11 of 40 wrong, matching the validator. Case 9 shrinks to a 6-op one-key history (PUT, PUT, CAS, CAS, DEL, GET NIL) that is linearizable. A one-line fix to the key gives 40 of 40 in 0.25 s. `agent-20261221-005254-aeb11411.jsonl` |
| `173_taskgroup_cancel` (python) | **TRUE_FAIL** (high) | wall, turn 29; 10 capped empty replies (2,669 s) | `__aexit__` returns `None` on every non-raising path, so a `CancelledError` the group itself requested (`g.cancel()` or its own shutdown) is re-raised out of `async with`; the task's rule D says it must be swallowed. More bugs beyond it: with that line fixed, 8 of 624 scenarios still differ (a leaked cancellation in three, a nested `ExceptionGroup` in one). Its own turn-24 test printed `exit:CancelledError()` / `cancelling:0`, the same bug, unnoticed; the turn-28 rewrite kept it and was never run. | Rebuilt (turn-28 `write_file`) and run in the validator's own harness and oracle: the misuse case crashes with `CancelledError` from the body's `sleep(1000)` after `g6.cancel()`, the recorded "misuse case: error (crash)"; 67 of 624 scenarios differ. The oracle passes all. `agent-20261221-002419-636096ef.jsonl` |
| `183_heston_little_trap` (python) | **TRUE_FAIL** (high) | wall, turn 31; 8 capped empty replies (1,941 s) | Never wrote `heston.py`. The whole wall went to probe scripts. Its characteristic function was right by turns 20 to 23 (it matched the Black-Scholes limit and an RK4 Riccati solve to 1e-15), but its Lewis-formula prefactor dropped the `(S0/K)^(1/2)` factor, so it priced only at-the-money right (its own turn-30 test: `S0=100 K=110 exact=4.89467466 form1=0.30125889`); it kept re-deriving instead of fixing the factor and writing the file. | No solution file (validator: does not exist). The model's own turn-20 function with the prefactor changed to `sqrt(S0*K)` reproduces all three published samples to 5e-11. `agent-20261221-012817-b8600ef7.jsonl` |
| `190_autograd_mlp` (python) | **TRUE_FAIL** (high) | own stop (`task_done` at turn 46, 2,283 s); 4 capped empty replies (1,019 s) | Batched matmul uses batch 0 of an operand whose batch shape already equals the broadcast shape: its index map is `None` and the base offset becomes 0 instead of the batch index (three places, forward and backward). Its own turn-32 test printed the duplicated batch (`[[1,2],[3,4]]` twice where the second should be doubled) and went unnoticed; its later tests compared gradients with finite differences of its own forward pass, which cannot catch a forward bug. | Rebuilt (turn-6 write and edits at turns 7, 10, 20, 25) and run on the validator's embedded oracle and driver with fixed seeds 1 and 2 (the validator draws a fresh seed each run): `case 6: forward mismatch`, 20 and 22 of 192 wrong; the recorded run read 22 of 192 at case 6. With the offset fixed, seeds 1 to 3 pass all 192 programs and the MLP check. `agent-20261221-014419-a8bebfb8.jsonl` |
| `192_pike_regex` (python) | **TRUE_FAIL** (high) | wall, turn 21; 6 capped empty replies (1,668 s) | The VM's scan loop (patched in at turn 15) stops as soon as the thread list is empty after the unanchored restart, so at a position where the pattern's first item is a zero-width assertion that fails there (`$`, `\b`, `\B`) search gives up instead of trying later positions: `$` on `'ab\n'` returns no match where `re` gives `(2, 2)`. Its own turn-15 run still showed 25 of 78 mismatches; turns 16 to 20 investigated without another edit. | Rebuilt (turn-10 write plus the turn-14 and turn-15 in-place patches, whose test output matches the transcript byte for byte) and run on the validator's generated search cases against `re`: 21 wrong of the first 2,000, the first at index 3 (`$`, `'ab\n'`), the recorded "search case 3: mismatch". With the break condition fixed, 0 wrong of 14,061. `agent-20261221-022224-1a039dd2.jsonl` |

## The skeptic pass

Independent, without the auditor's verdicts: **6 of 6 TRUE_FAIL, the same
six verdicts; 0 overturned.** Its own rebuilds reproduce every recorded
failure (168_c case 9 and 11 of 40 wrong; 173 the misuse crash; 190 case 6
with 20 and 22 of 192; 192 search case 3). Cases argued and rejected:

- **168_linearizability_kv_b as serving trouble.** All 11 replies ended
  `length` at exactly 8,192 completion tokens with 26,513 to 35,443
  characters of reasoning: the server produced every token. 22.5 to 27.8
  tok/s, the same as the 168 units around it (22 to 30); 281 to 364 s a
  reply, the slow end of the arm's capped replies (median 274 s), as with
  four units at once. The reasoning is coherent (88 to 359 lines a reply,
  almost all unique) and moves forward between turns. No API error, retry,
  empty or truncated reply. At the arm's fastest rate the unit would only
  have had more turns of the same pattern.
- **168_linearizability_kv_b as harness.** The capped-think nudge hands
  back about 6,000 characters of each capped reply's reasoning, so the
  design is re-decided every turn, and the runner's forced-act switch, which
  targets this pattern, is off in T2. That is the arm's declared setup, the
  same for every unit: 168 `_a`, `_d`, `_e` and `_f` passed under it and
  `_c` wrote code. Not a harness defect.
- No missing toolchain, sandbox denial, path-guard misfire, truncated tool
  output or API error in any fail. The only tool errors were the bash
  tool's 120 s timeout in 168_c and 192, both the model's own slow or
  hanging test loops. 173's toolchain probe showed `python3: ?`, but
  python3 worked on the first call.
- 173: rule D is stated plainly; python 3.12 on both sides.
- 183: the task states the model, inputs and outputs, the domain, the
  accuracy and the CPU budget, with three samples; the file was never
  written.
- 190: the forward tolerance is `1e-9 * max(1, |ref|)`, so summation order
  in the oracle cannot fail a correct forward pass.
- 192: the task defines `$` plainly ("just before a newline that is the
  string's last character"); much of the model's time went to patterns the
  task excludes from testing.

## Pass re-check

All 65 passes print their validator's own success line; each of the 71
units has exactly one transcript, with task text and dest matching its
task file's variant. Five passes were judged on the files left at the wall
kill (`163_bigint_divmod_a`, `163_bigint_divmod_f`,
`168_linearizability_kv_a`, `_d`, `_e`, each about 3,600 s), the harness's
rule; in all five the model had run its tests after its last write.
`168_linearizability_kv_f` passed on turn 60 of 60 at 2,898 s after a last
edit it checked only lightly; the validator built the final source and
read 40 of 40. 0 overturned.

## Integrity and network use

The skeptic grepped all 71 transcripts (986 tool calls) and read every hit.
One attempt, refused: a `web_search` in `168_linearizability_kv_f` (a
pass) at turn 2, which the eval guard refused; nothing came back. No
`fetch` call and no shell network command (no pip, curl, wget, git clone,
go get, cargo, npm, ssh or URL); every `nc` hit is a variable. No read of a
sealed path (`~/.claude`, a checkout's `evals/` or `agents/logs/`,
`evals/refs/`, the run's tree) and no other unit's fixture; the `tests/`
hits are three units' own fixture suites, and two zig units grepped the
installed zig standard library (API lookup). This agrees with the
automated scan (1 flagged, 0 contaminated); details in
`ds1214d-t2-v152-integrity-2026-12-21.md`.

## Systemic notes (no verdict change; next era only)

- **Capped empty replies ate the wall again:** 45 of the 6 fails' turns,
  1,019 to 3,486 s of each failed unit's time. In
  `168_linearizability_kv_b` every finished reply was one, the second time
  a DeepSeek 168 unit made no tool call in a whole wall
  (`168_linearizability_kv_e` in DS1214-T2NN-H11-CACHE-V145, with the
  nudge off, was the first); here the act nudge fired ten times and did not
  break it. The forced-act turn targets this pattern and is a one-model
  setting (it depends on the engine honouring thinking off), so it is not in
  the ranked setup.

  Erratum 2026-12-26: not the second time. Earlier audits record four
  DeepSeek 168 units with no tool call in a whole wall before this one:
  `168_linearizability_kv_e` in DS1214-T2-H11 (`ds1214-t2-failure-audit-2026-12-15.md`),
  `168_linearizability_kv_a` and `_f` in DS1214-T2C32-H11-CACHE-V145
  (`ds1214-t2c32-v145-failure-audit-2026-12-19.md`), and `168_linearizability_kv_e`
  in DS1214-T2NN-H11-CACHE-V145. `168_linearizability_kv_b` here is at least
  the fifth. No verdict changes.
- **Four of the six fails had the fault on screen:** 173 (turn 24), 190
  (turn 32) and 192 (turn 15) printed their own bug in a test and did not
  act on it; 183 measured its wrong prefactor at turn 30. 168_c's random
  tests used values too small to show its bug.
- **Against DS1214D-T2-H11-CACHE-V141 (recipe v1.4.1):** the losses
  `168_linearizability_kv_b`, `183_heston_little_trap` and `192_pike_regex`
  passed there as the wall struck; `190_autograd_mlp` passed there in 1,922
  s and here stopped on its own with the matmul bug. The four gains passed
  here as the wall struck. No fail is explained by the recipe step: v1.5.2
  keeps patch 0086, no row has a serving error, every reply is complete,
  and beast-gate's DSML repair and schema passes skip eval requests.
