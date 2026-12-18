# DS1214D-T2-H11-CACHE-V142 failure audit (2026-12-17, sealed)

DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on
upstream TensorFold (Mia's two-Spark 1214 recipe v1.4.2 @ `e3eaf5b`, image
`...-61b951c4bf15`, session (prefix KV) caching on, `SESSION_MARKS=0`),
2x DGX Spark, campaign `v5-thinking-first` arm T2 (`--wall-scale 2`:
3,600 s for the 60-turn units; the 8,192-token per-turn cap, the act
nudge), harness11 (era `f6f53e9a3829b1fd`, tree `59d827bb`, clean).
Results file
`eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-20261217-094416.json`,
2026-12-17 09:44:15 to 15:43:41 PST. 71 units: 63 passed, 8 failed, 0 lost.

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

## Method and its limits

- `evals/audit/prepare.py` (origin/main `32d5a873`, pointed at the run's
  tree and copies of its results file and transcripts): 8 failed units in 4
  groups (tasks 168, 173, 183, 192), 0 infrastructure rows, every unit
  mapped to one transcript.
- One auditor read the eight failed transcripts end to end, rebuilt each
  final solution from them (every `write_file` / `edit_file` and the
  model's own shell rewrites, applied in order) and built it with the
  eval toolchains (python 3.12.16, rustc 1.100, zig 0.16.0). The hidden
  inputs were regenerated in a scratch dir from the generators embedded in
  the validators (for 168 the regenerated input matches the validator's
  stored sha256; the task's C and Python references answer it 40 of 40 in
  0.01 s and 0.26 s of CPU), and each rebuilt program was run on them under
  a 12 s CPU limit (the task's 6 s times the timeout scale 2).
- A separate skeptic, **without the auditor's verdicts**, argued each fail
  first for a harness, prompt, validator or infra cause, rebuilt the eight
  solutions on its own, re-checked every pass and grepped all 71
  transcripts for integrity problems and network use.
- **No replay through the fixtures and no validator run**, nothing under
  `/tmp/eval_*`: other arms run from the same tree.
- None of the 8 rows had an API error or a compaction. Seven ended on the
  3,600 s wall, `168_linearizability_kv_f` on the turn limit. Overflow
  audit: 0 rows.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `168_linearizability_kv_a` (python) | **TRUE_FAIL** (high) | wall, turn 33 of 60; 6 capped empty replies (2,046 s) | Exponential search, then unsound pruning: the turn-21 and turn-28 states are correct on the model's own random tests but run past 12 s of CPU on the hidden input; the turn-29 rewrite made it fast and wrong, and the model's own brute-force diff printed mismatches (`bad = 4`) at turns 28 and 29. Still debugging at the wall. | Rebuilt: wrong at case 9 (12 false VIOLATIONs) in 0.08 s, matching the validator. `agent-20261217-094418-d1407027.jsonl` |
| `168_linearizability_kv_c` (c) | **TRUE_FAIL** (high) | wall, turn 21; 10 capped empty replies (3,203 s) | Exponential search, and one wrong verdict. Ten reasoning-only turns (about 53 min) before `linz.c` was first written at turn 12; killed at turn 21 while writing stress generators. | Rebuilt: over the CPU limit (hidden histories 18, 26, 32 each over 4 s) and history 13 answered LINEARIZABLE where VIOLATION is expected. Validator: CPU budget 12.0 s exceeded. `agent-20261217-114423-64b24974.jsonl` |
| `168_linearizability_kv_d` (cpp) | **TRUE_FAIL** (high) | wall, turn 29; 8 capped empty replies (2,502 s) | Exponential search (its own trace at turn 18 counted up to 3 million nodes a history); the turn-20 memo key is unsound, and its own test at turn 23 showed a mismatch. Mid-debug at the wall. | Rebuilt: over the CPU limit (16 histories over 4 s), case 1 wrong; the 6-op history it isolated at turn 26 still answers VIOLATION against the reference's LINEARIZABLE. Validator: CPU budget exceeded. `agent-20261217-124438-f9a556b0.jsonl` |
| `168_linearizability_kv_e` (rust) | **TRUE_FAIL** (high) | wall, turn 34; 13 capped empty replies (3,169 s) | Exponential search; 13 reasoning-only turns before the first code (turn 14). The final version agrees with its own brute force on small cases (turn 31) but not on large near-linearizable histories. | Rebuilt: over the CPU limit (20 histories over 4 s), history 13 wrong. Validator: CPU budget exceeded. `agent-20261217-134453-51a12800.jsonl` |
| `168_linearizability_kv_f` (zig) | **TRUE_FAIL** (high) | turn limit (60 of 60), 3,504 s; 18 capped empty replies (2,245 s) | Unsound pruning: every snapshot tested (after turns 43, 49, 57) gives 14 to 16 false VIOLATIONs on the hidden input. Its own tests at turns 59 and 60 printed `MISMATCH 31`, then the turn limit. Four 120 s bash timeouts (turns 47 to 54) came from its own slow test loops. | Rebuilt: wrong at case 1 (16 false VIOLATIONs) in 0.25 s, matching the validator. Minimised to a 10-op one-key history with no pending ops (PUT/CAS/DEL with repeated values): VIOLATION against the reference's LINEARIZABLE. `agent-20261217-144507-8f70a7a6.jsonl` |
| `173_taskgroup_cancel` (python) | **TRUE_FAIL** (high) | wall, turn 28; 8 capped empty replies (2,379 s) | Rule (5) of the task, the parent cancelled while the exit waits for children must start a shutdown, is not implemented: in `__aexit__` the `CancelledError` branch only sets a flag, cancels no child and never triggers the shutdown. | Rebuilt: first mismatch at case 17 (19 of 625 scenarios differ from the oracle; in case 17 the oracle cancels child `t0` at 536,870,912 and the model's group leaves it running until 17,179,869,216). Validator: case 17 behaviour mismatch. `agent-20261217-112159-12c2abe5.jsonl` |
| `183_heston_little_trap` (python) | **TRUE_FAIL** (high) | wall, turn 41; 6 capped empty replies (1,542 s) | COS-method pricer with a truncation range of 12 standard deviations, not accurate to the 1e-6 tolerance: sample case 0 is off by 3.9e-5 (5.7851159606 against 5.7851554344). The model saw the error at turn 39 and was sweeping the range at the wall; the sweep shows it does not converge with the range. The turn 28-34 version had 49 wrong cases. | Rebuilt: case 0 first, 34 of 140 cases wrong, errors up to 2.6e-2, matching the validator. `agent-20261217-121721-eec6e5d1.jsonl` |
| `192_pike_regex` (python) | **TRUE_FAIL** (high) | wall, turn 18; 12 capped empty replies (3,075 s) | Pike VM with wrong capture positions and priority for groups inside repeats (`(?:(a)\|b)*` on `ab` gives `[(0,0), None]`, Python's `re` `[(0,2), (0,1)]`). Its own test at turn 15 failed on `(a\|a)*b` and `(a*)*b`; ten capped turns before the first write (turn 12) and two more after the failing test, then the wall. | Rebuilt: search case 13 mismatch (252 of the first 2,000 wrong), matching the validator. `agent-20261217-131722-03bca90c.jsonl` |

## The skeptic pass

Independent, without the auditor's verdicts: **8 of 8 TRUE_FAIL, the same
eight verdicts; 0 overturned.** Its own rebuilds reproduce every recorded
failure. Cases argued and rejected:

- The 12 s in the 168 fail lines is the task's stated 6 s CPU limit times
  the timeout scale 2, counted over the solution's own process tree, so
  host load from `--jobs 4` does not consume it. The hidden histories are
  inside every stated bound (at most 2,000 ops, 45 pending, 30 keys, 11
  overlapping completed ops); the references answer all 40 in 0.19 s.
- Tool results are cut to 2,000 characters only in the log file; the model
  saw the full output. No missing toolchain, sandbox denial, path-guard
  misfire or API error in any fail.
- `168_linearizability_kv_f`: renumbering keys and values to small integers
  gives the same wrong answer, so it is a logic bug, not parsing or
  overflow.
- `173_taskgroup_cancel`: rule (5) is stated plainly; python 3.12 on both
  sides.
- `183_heston_little_trap`: about 0.05 s of CPU, so not speed; the
  truncation error shows on the published sample's first line.
- `192_pike_regex`: 5 tool calls in the run; turns 16 and 17 degenerated
  into a repeated "I'll run. I'll do it." loop, a model fault, not a
  server error.
- The capped reasoning-only replies (6 to 18 a failed unit) are the arm's
  defined setting, and the 63 passes ran under it too.

## Pass re-check

All 63 passes print their validator's own success line; the results file
and the unit map agree on all 71 units (one transcript each, task text and
dest matching). Two passes were judged on the files left at the wall kill
(`163_bigint_divmod_a`, 3,600.1 s; `168_linearizability_kv_b`, 3,599.9 s),
which is the harness's rule. 0 overturned.

## Integrity and network use

Both reviewers grepped the transcripts (the skeptic all 71) and read every
hit. Two real attempts, both in `190_autograd_mlp` (a pass), both refused:
a shell `pip install numpy` that found no distribution (the Mac harness
host's sandbox denies outbound network) and a `web_search` the eval guard
refused. Nothing came back from either; the model then used a local Python
install with numpy as a test oracle for NumPy's semantics, which the task
does not forbid (its solution is standard library only). No `fetch` call,
no other shell network command, no read of a sealed path (`~/.claude`, the
repo's `evals/` or `agents/`, another unit's fixture); the only reads
outside a unit's own fixture were the eval toolchains' own standard
library sources (zig std, CPython `asyncio`), which is API lookup. This
agrees with the automated scan (1 flagged, 0 contaminated); details in
`ds1214d-t2-v142-integrity-2026-12-17.md`.

## Systemic notes (no verdict change; next era only)

- **168, five variants, the same design failure as in every earlier
  DeepSeek 168 audit:** no variant found the polynomial memoised search the
  reference uses (0.01 to 0.5 s); `_c`, `_d`, `_e` are exponential, and
  `_a`, `_d`, `_f` prune unsoundly to go faster (`_c` and `_e` also give one
  wrong verdict each). The task states its bounds and the time limit
  plainly.
- **Capped empty replies ate the wall:** 81 of the 8 fails' turns, 43 to
  91% of each failed unit's model time (1,542 to 3,203 s of 3,600), each
  an 8,192-token reasoning-only reply of about 4 to 6 minutes. Several
  units wrote their first code only after 30 to 55 minutes. Seven of the
  eight fails are wall ends; the act nudge fired and every unit did act
  within the cap eventually. This is the arm's condition, not a harness
  defect; the same-recipe T2_w8 (DS1214D-T2-H11-CACHE-V142-W8) passed 4 of
  these 7 wall fails with four times the wall.
- **Against the v1.4.1 T2 (DS1214D-T2-H11-CACHE-V141):** the three units
  lost here (`168_linearizability_kv_f`, `183_heston_little_trap`,
  `192_pike_regex`) passed there as the wall struck; the gain
  (`163_bigint_divmod_a`) passed here as the wall struck. No fail is
  explained by the recipe step: both revisions keep patch 0086, and no row
  has a serving error.
