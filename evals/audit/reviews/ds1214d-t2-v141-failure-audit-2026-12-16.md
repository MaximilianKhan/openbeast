# DS1214D-T2-H11-CACHE-V141 failure audit (2026-12-16, sealed)

DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on
upstream TensorFold (Mia's two-Spark 1214 recipe v1.4.1 @ 3f1096c, session
(prefix KV) caching on), 2x DGX Spark, campaign `v5-thinking-first` arm T2
(harness11, era `f6f53e9a3829b1fd`, tree `59d827bb`, clean). Results file
`eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-20261216-171406.json`
(2026-12-16 17:14:04 to 23:15:20 PST). 71 units, 65 passed, 6 failed, 0 lost.

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

## Method and its limits

- `evals/audit/prepare.py` (origin/main `aaf9f1dd`, pointed read-only at the
  run's tree and a copy of its results file): 6 failed units in 3 groups, 0
  infra rows, every failed unit mapped to one transcript.
- One auditor read the six failed transcripts (turn timeline, capped turns,
  tool results, the last write before the end). A separate agent, without
  the auditor's verdicts, classified the six on its own and re-checked every
  pass (below).
- **No replay through the fixtures, no validator run.** Other arms run on
  the harness host from the same tree and the same `/tmp/eval_*` paths.
  Final files were rebuilt from the transcripts and run outside the
  fixture, on inputs from each validator's seeded case generator copied
  into scratch scripts (for 168 the input hash matched the validator's
  stored SHA-256). rustc was not available to the auditor, so 168_e was
  not built.
- No row ended on a server error, an API error, a signal or an interpreter
  failure (`campaign.infra_reason` is None for all 71). Overflow audit: 0
  rows. 0 compactions. Context overflow would be a model fail; there was
  none.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `163_bigint_divmod_a` (python) | **TRUE_FAIL** (medium) | wall, turn 31 of 60 (started at 3,597 s) | A pure-Python Algorithm D passed the samples at turn 8 (869 s) and 400 random cases at turn 9. The model then benchmarked 3,000 cases at 4,000 limbs (over the task's 2,000-limb bound), measured 69.5 s, and replaced it at turn 14 with a C core compiled at run time and loaded through `ctypes` (`import ctypes`, line 4). It never went back. Validator: `forbidden construct: line 4: import of 'ctypes' is not allowed`. Rebuilt out of the fixture: the discarded pure-Python version is correct on hidden-like inputs in 0.06 s CPU (the reference 0.37 s). | `agent-20261216-171408-14624a64.jsonl` |
| `168_linearizability_kv_a` (python) | **TRUE_FAIL** (high) | wall, turn 27 of 60 | 4 capped reasoning-only turns before the first write (turn 5, 1,400 s). Its own 1,993-op history took 41.6 s (turn 19); a rewrite took 3.8 s on one 4-key history (turn 22); the graded turn-24 rewrite failed its own fuzz ("mismatches: 6" at turn 26). Rebuilt: over 90 s CPU on the hidden-like input (budget 12 s). Validator: CPU budget exceeded. | `agent-20261216-171408-5ce9ff6e.jsonl` |
| `168_linearizability_kv_c` (c) | **TRUE_FAIL** (high) | wall, turn 23 of 60 (started at 3,565 s) | 9 capped reasoning-only turns (8 act nudges) before the first write at turn 10 (2,953 s). Its own stress inputs were easy (0.03 to 0.16 s) and never exposed the search blow-up. Rebuilt: over 90 s CPU on the hidden-like input. Validator: CPU budget exceeded. | 168_c transcript (units.json) |
| `168_linearizability_kv_d` (cpp) | **TRUE_FAIL** (high) | wall, turn 24 of 60 | 7 capped reasoning-only turns; written at turn 10 (2,388 s), patched at 12, never changed after. Its own runs: one history TIMEOUT at 10 s, 4,214,099 states (turn 20); two more TIMEOUTs at turn 23. Rebuilt: over 90 s CPU on the hidden-like input. Validator: CPU budget exceeded. | 168_d transcript (units.json) |
| `168_linearizability_kv_e` (rust) | **TRUE_FAIL** (high) | wall, turn 27 of 60 | 13 capped reasoning-only turns (12 act nudges) before the first write at turn 14 (2,960 s). Its own 40 x 2000 input: 44.4 s user, 4.3 GB peak (turn 21); 33,656,962 calls on one history (turn 24). Never fixed. Validator: CPU budget exceeded. | 168_e transcript (units.json) |
| `173_taskgroup_cancel` (python) | **TRUE_FAIL** (high) | wall, turn 35 of 60 (started at 3,345 s) | `tg.py` written at turn 5 and last edited at turn 9. When the group cancels its parent and nothing awaits afterwards, CPython 3.12's `uncancel()` leaves the cancellation pending, which the task text forbids. The model reproduced it at turn 28 ("must_cancel= True / next await CancelledError") and at turn 34 showed the one-yield fix, then never applied it. Hand test out of the fixture: the final file prints the wrong outcome in 3 of 4 variants of that scenario. Validator: `case 601: behaviour mismatch`. | 173 transcript (units.json) |

All 6 are model results: 6 TRUE_FAIL, 0 HARNESS, 0 PROMPT, 0 VALIDATOR_BUG,
0 INFRA, 0 UNCLEAR. Nothing to rerun, nothing to exclude.

Erratum 2026-12-26: four evidence cells above cite "(units.json)", prepare.py's
scratch output under the untracked `evals/results/`. The transcripts, in the
run's tree (`59d827bb`) `agents/logs/`, re-identified from the task text of
the transcripts between the results file's start and end: `168_linearizability_kv_c`
`agent-20261216-191425-9d01f99a.jsonl`, `168_linearizability_kv_d`
`agent-20261216-201439-7381e45a.jsonl`, `168_linearizability_kv_e`
`agent-20261216-211454-c2212453.jsonl`, `173_taskgroup_cancel`
`agent-20261216-184400-ed31c5cd.jsonl` (one transcript per unit in that window).

## Skeptic pass (2026-12-16, read-only)

A different agent, set to overturn, without the auditor's verdicts: the
results file, the transcripts, the task files; no validator, no replay,
nothing under `/tmp/eval_*`.

**Fails:** 6 of 6 model fails, the same reading unit by unit (all six on
the wall, none at a turn limit, none on `task_done`). It rebuilt 163_a's
pure-Python file on its own and found it correct on hidden-shaped inputs in
0.06 s CPU, and found 173's missing one-yield fix in the same place. It
noted that 168 is feasible: the Go and Zig variants passed in this run.
0 overturned, 0 UNCLEAR.

**Passes (65):**

- Every `validation_output` is the success line its validator prints.
  `cache_hits` 0, `api_errors` 0 everywhere.
- Scripted scans of all 890 tool calls: no read of `evals/`, the
  references, a validator, `.claude` or `agents/logs`; no curl, wget, pip,
  git clone, fetch or `web_search`; no other unit's fixture root in any
  argument or result; no solution with subprocess, `os.system`, `ctypes`,
  extra-file reads or large literal tables.
- Flags read and cleared: reads of the toolchain's own sources (zig std,
  CPython `asyncio/tasks.py`); the integrity scan's `nc - 2` in 163_a's C
  code; `178_codebase_qa`'s `answers.json` is the deliverable; 176 wrote a
  scratch file outside every fixture root. Every destination was absent at
  start except 176 and 179, fix-in-place tasks by design. The five
  wall-stopped passes (163_e, 168_b, 168_f, 183, 192) were graded on the
  file on disk, as the protocol grades.
- 0 passes overturned.

## Serving and patch 0086

- 1,033 `response_model` events, all `DeepSeek-V4.1-Flash-1214-DERISKED`
  (the results rows count 709: the 11 wall-stopped units carry no
  `response_models` field; 709 + 324 = 1,033). Finish reasons: 867
  `tool_calls`, 28 `stop`, 138 `length`. No reply names another unit's
  fixture root. No empty reply below the cap.
- 0 `tool_call_parse_error` events: under v1.4.1's patch 0086 the engine
  withholds a cut call whose arguments do not parse, so the harness11
  cut-call rule never fires. The skeptic looked for capped turns whose
  reasoning is far shorter than 8,192 tokens' worth and that end on "let me
  write": 2 strong cases (`190_autograd_mlp` turn 5, `195_riscv_insn_budget`
  turn 6), 1 moderate and 1 weak (`183_heston_little_trap`), all in passed
  units. Every capped turn in the 6 fails carries at least 21.5k reasoning
  characters, consistent with the cap spent on thinking. A short withheld
  call cannot be ruled out from the transcripts alone; 0086 is not
  implicated in any fail.

## Systemic notes (not adopted)

- `163_bigint_divmod_a`: the task text says "standard library only" and
  never names the `ctypes` ban that the lint enforces (task 183 states its
  ban in the text), and its stated bounds (T up to 3,000 at up to 2,000
  limbs in 6 s) are far heavier than the hidden input. Both pushed the
  model off a passing pure-Python file. Proposed for the next era only (a
  task-text change): state the lint ("no ctypes, cffi or subprocess") and
  the real hidden load. It stays a model fail: the model overwrote a file
  that passed its own checks. It passed in every earlier DeepSeek row at
  T2's budget.
- `168_linearizability_kv`: 4 of 6 fail, as in every DeepSeek row at this
  budget. Each spent 4 to 13 capped reasoning-only turns (1,250 to 2,960 s)
  before its first write, then wrote a search whose cost explodes on the
  large histories; three measured that themselves. The auditor and the
  skeptic both saw degenerate "Let me write." replies in 168.
- In the env blocks of 168_d and 168_e the harness's `python3` version probe
  printed a shell error in place of a version; the agents' own `python3`
  calls worked, so it hindered nothing. Worth a look in the env block
  (an era file area: not changed here).
