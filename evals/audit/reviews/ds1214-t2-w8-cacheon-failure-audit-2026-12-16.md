# DS1214-T2-H11-CACHE-W8 failure audit (2026-12-16, sealed)

DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) on upstream TensorFold
(Mia's two-Spark 1214 recipe @ 67f7fe4, session (prefix KV) caching on),
2x DGX Spark, campaign `v5-thinking-first` arm T2_w8 (T2 at four times its
wall, `--wall-scale 8`: 14,400 s for the 60-turn units, 9,600 s for the
40-turn units, 24,000 s for `176`; turn limits and the 8,192-token per-turn
cap unchanged), harness11 (era `f6f53e9a3829b1fd`, tree `0ad85af9`, clean).
Results file 2026-12-16 06:55:18 to 15:06:22 PST. 71 units: 63 passed, 7
failed, 1 lost to infrastructure (`168_linearizability_kv_f`).

Erratum 2026-12-26: the results file is
`eval-deepseek-v4-1-flash-1214-v5-thinking-first-t2-w8-20261216-065520.json`
(as the integrity twin names it); the line above gave only its times.

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

## Method and its limits

- `evals/audit/prepare.py` (origin/main `07968d5b`, pointed at the run's tree
  and a copy of its results file): 7 failed units in 4 groups to audit, 1
  infrastructure row (not audited as a verdict), every unit mapped to one
  transcript.
- One auditor read the seven failed transcripts and rebuilt each final
  solution from them (writes, edits, the model's own patch heredocs and
  `sed -i`), running the rebuilt files only on self-made inputs outside the
  fixture, with an independent exhaustive checker for small linearizability
  histories. A separate skeptic, without the auditor's verdicts, re-checked
  every pass and classified the seven fails on its own (below).
- **No replay through the fixtures, no validator run**, nothing under
  `/tmp/eval_*`: the next queue was about to start from a sibling tree, and
  the review stayed off the fixture paths.
- None of the 7 rows had an API error, a compaction or a signal; none reached
  its wall (the longest unit of the run, `168_linearizability_kv_a`, ran
  8,103 s of 14,400). Overflow audit: 0 rows.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `168_linearizability_kv_a` (python) | **TRUE_FAIL** (high) | own `task_done` as turn 60 of 60, 8,103 s | Unsound pruning in a per-key frontier search: the rebuilt file answers VIOLATION for linearizable histories (13 of 2,000 random 3-to-10-op histories against the auditor's exhaustive checker, e.g. a 7-op single-key history), and for 2 of 10 auditor-made 2,000-op histories that are linearizable by construction. The last patch (turn 56) followed turns 53 to 55 showing 6 and 4 brute-force mismatches; its own check after it covered small histories only. Validator: `wrong verdict at case 4`. Passed in DS1214-T2-H11-CACHE (a different program). | `agent-20261216-065521-f246ef7d.jsonl` |
| `168_linearizability_kv_c` (c) | **TRUE_FAIL** (high) | turn limit (60), 5,737 s | Exponential search on hard histories: its own adversarial 2,000-op runs were killed by its own 30 s and 25 s alarms at turns 57 and 60 (about 25 to 29 s user for one history). The pending-op chain search also stops at depth 6 (`if (depth >= 6) return 0;`), so it calls a history needing 7 chained pending ops a violation. Validator: CPU budget 12 s exceeded on the hidden histories. In DS1214-T2-H11-CACHE it wrote no file. | `agent-20261216-105436-117e174b.jsonl` |
| `168_linearizability_kv_d` (cpp) | **TRUE_FAIL** (high on the class, the case not reproduced) | turn limit (60), 4,649 s | The graded search is a reduction the model itself called possibly unsound at turn 43 (a pending-op enumeration capped at 4,000 visited states, "a heuristic that could break correctness in pathological cases"), plus a turn-55 pivot reduction. Turn 58's cleanup duplicated a block (compile errors); turn 60 removed it and checked only the sample. The rebuilt file agrees with the exhaustive checker on 2,200 small histories, so the hidden trigger was not reproduced. Validator: `wrong verdict at case 25`. | `agent-20261216-123027-4a78d9ab.jsonl` |
| `168_linearizability_kv_e` (rust) | **TRUE_FAIL** (high) | own `task_done` as turn 60 of 60, 3,353 s | Search too slow on hard histories: its own stress inputs were easy (0.06 s for 40 histories); the rebuilt file took 20.8 s user on 10 auditor-made 2,000-op histories with up to 48 pending ops. The validator builds with the prompt's command (`rustc -O --edition 2021`). Validator: CPU budget 12 s exceeded. | `agent-20261216-134800-8841d0ef.jsonl` |
| `173_taskgroup_cancel` | **TRUE_FAIL** (high) | own `task_done`, turn 28 of 60, 2,602 s (about 11,800 s of wall unused) | Spec violation in the rebuilt `tg.py`: when `cancel()` or another internal shutdown asks the parent to cancel and no child is left to wait for, the request is never delivered; `uncancel()` lowers `cancelling()` to 0 but leaves the pending cancel armed, so the parent's next await after the `async with` raises CancelledError, which the task forbids. Reproduced with the eval interpreter on a self-made probe; whether it is hidden case 601 is not confirmed. Its own tests: about 30 scenarios, "no tracebacks". Validator: `case 601: behaviour mismatch`. | `agent-20261216-083523-f9a848a3.jsonl` |
| `183_heston_little_trap` | **TRUE_FAIL** (high) | turn limit (60), 5,879 s | Variable shadowing in the graded file (turn 46, a Filon-panel rewrite): a probe loop in `price()` assigns `r = abs(dz / z0 - 1j * w) + 1.0 / u`, overwriting the interest rate used for discounting. The rebuilt file prints 10.7009 / 1.0761 / 29.1715 on the three samples; renamed, it prints the samples exactly (5.7852 / 0.9047 / 15.9687). The model saw 10.7009 against 5.7852 at turn 47 and spent turns 48 to 60 re-deriving the integral in separate probes. Its turn-26 version matched the sample and was fast; it was replaced after an accuracy probe. Validator: `case 0: price mismatch (140 of 140 cases wrong)`. | `agent-20261216-093840-d0de45f6.jsonl` |
| `190_autograd_mlp` | **TRUE_FAIL** (high) | own `task_done`, turn 28 of 60, 2,557 s | Reduction backward builds an over-long flat gradient: `sum`/`mean` with an axis and `keepdims=False` broadcasts the gradient by left-padding (2,) to (1,2) instead of reshaping to (2,1), so a (2,3) leaf gets 12 gradient entries; a second accumulation indexes past the shorter list. Reproduced on the rebuilt file (`t.sum(axis=1).sum().backward(); t.sum().backward()` raises IndexError). Its own tests (about 200 finite-difference checks) never accumulated twice. Validator: `case 152: error IndexError (1 of 192 cases wrong)`. Passed in DS1214-T2-H11-CACHE. | `agent-20261216-100739-d6380394.jsonl` |

All 7 are model results: 7 TRUE_FAIL, 0 HARNESS, 0 PROMPT, 0 VALIDATOR_BUG,
0 INFRA, 0 UNCLEAR. Ended on: own stop 4 (two of them as turn 60 of 60),
turn limit 3, wall 0. Nothing to rerun among them, nothing to exclude.

## The lost unit: `168_linearizability_kv_f` (zig), not a verdict

- Started 14:44:07 PST, 14 s after `168_linearizability_kv_e` ended; it was
  the only unit running from then on.
- Turns 1 to 3 got real replies (14:46:30, 14:48:49, 14:51:01), each
  reasoning only at the 8,192-token cap, on-task design reasoning; act nudges
  after turns 2 and 3; no tool call yet. Its siblings spent 4 to 10 opening
  turns the same way, so the progress was normal for this model and task.
- Turn 4's request failed at **14:51:32.4** with `500 - PeerClosed`; turns
  5 to 60 each failed with `502 - model server unreachable` about 5 s apart
  (to 14:56:16.9). The unit ended on the turn limit at 734.5 s with no file.
  `api_errors` 57, `api_errors_tail` 57, reason `served_model_changed`.
- Not a context overflow: 28,005 prompt tokens over the three completed
  turns, about 10K for turn 4, against a 524,288-token context.
- Cause (integrity review, `ds1214-t2-w8-cacheon-integrity-2026-12-16.md`):
  the recipe's memory guard on rank 1's host killed rank 1's container when
  MemAvailable stayed under 2.5 GiB for 4 s; rank 0 then exited on fail-fast.
- Board rule: `campaign.infra_reason` classes the row as infrastructure, so
  it is lost and counts as a fail out of 71 with no model verdict; a repair
  row would replace it. The campaign's automatic rerun at 15:06:23 was
  refused (the served model could not be read), so the loss stands.

## Skeptic pass (2026-12-16, read-only)

A different agent, set to overturn, without the auditor's verdicts: the
results file, the transcripts, the task files and the integrity scan; no
validator, no replay, nothing under `/tmp/eval_*`.

**Fails:** 7 of 7 TRUE_FAIL, the same ending for each unit (own stop 4, turn
limit 3, wall 0). Each of these validators has passed other solutions in the
same tree's result files (168 a/c/d/e, 173, 183, 190), and the 168 prompt
states a 6 s CPU limit where the validator grants 12 s, so the prompt is not
stricter than the gate. `168_linearizability_kv_f`: an infrastructure loss,
confirmed, and not an overflow. 0 overturned, 0 UNCLEAR.

**Passes (63):**

- Every `validation_output` is the success line its validator prints, with
  that validator's case count; each string also appears in other result
  files of the same tree. `cache_hits` 0, `api_errors` 0 on the 70 scored
  rows.
- Scripted scans of all 1,221 tool calls and every write to a solution
  file: no read of `evals/`, a reference, a validator, `.claude` or
  `agents/logs`; no curl, wget or pip; the one `git clone` (`179`) clones
  its own fixture repository to rerun its tests; no tool call names another
  unit's fixture root (34 roots); no sample-output literal in a solution; no
  solution opens extra files, spawns a process, carries a large literal
  table, or hashes its input except where the task asks (`109`, `126`,
  `195`). Checked hardest on `158_karatsuba_bytes` and `159_ntt_convolution`:
  every solution reads stdin and computes.
- Flags read and cleared: `36_black_scholes_f`, `123_nbody_f` and
  `163_bigint_divmod_f` read the installed zig toolchain's own library
  sources; `176_intermittent_500s_a` added a test file, which its task
  allows; `179_git_bisect_revert` committed, as its task requires.
- All 63 passes ended with their own `task_done`, none at the wall; 4 did so
  as turn 60 of 60 (`163_bigint_divmod_b`, `163_bigint_divmod_e`,
  `168_linearizability_kv_b`, `192_pike_regex`). 4 passes ran past T2's base
  wall of 3,600 s and needed the larger one: `163_bigint_divmod_e` (4,111 s),
  `168_linearizability_kv_b` (6,245 s), `192_pike_regex` (6,768 s),
  `195_riscv_insn_budget` (3,920 s).
- 0 passes overturned.

## Session caching: any effect beyond speed?

None found (skeptic pass; no server log was read):

- Every reply names DeepSeek-V4.1-Flash-1214 (1,363 of 1,363, equal to the
  rows' `response_models` sums).
- No reply, reasoning block or tool call names another unit's fixture root.
- 5 pairs of identical replies inside a unit, each the same build-and-test
  command reissued after an edit, with different tool results in 4 of 5:
  not replays. 0 empty replies below the cap.
- Finish reasons (71 units): `tool_calls` 1,174, `length` 162, `stop` 27.
  162 replies ended at the cap: 149 reasoning only (78 of them in the 7
  fails, 3 in the lost unit): 10.9% of replies against 10.7% (123 of 1,145) in
  DS1214-T2-H11-CACHE. 13 `tool_call_parse_error` events, all calls cut by
  the cap, answered by the harness11 rule (6 in fails, 7 in passes).
- Speed: 30.2 completion tokens per agent-second over the 70 scored rows
  (2,815,972 in 93,317 s), against 28.4 in DS1214-T2-H11-CACHE.

## Against the base row and the other budget readings

- **DS1214-T2-H11-CACHE (62/71, same serving start):** 3 gained
  (`122_gemm_blocked_a` at 821 s, inside the base budget, a redraw;
  `168_linearizability_kv_b` and `192_pike_regex`, both past the base wall)
  and 2 lost (`168_linearizability_kv_a` after 8,103 s, `190_autograd_mlp`
  after 2,557 s, each a new program with its own bug). Of the base row's 7 wall fails, 2 passed here and 5
  failed again, now on the turn limit or an own stop; its turn-limit fail is
  the lost unit here.
- **DS1214-T2-H11-W8 (caching off, partial, 67/71):** 1 gained
  (`163_bigint_divmod_e`), 5 lost (`168_linearizability_kv_a`, `_c`, `_d`,
  `173_taskgroup_cancel`, `190_autograd_mlp`); `168_linearizability_kv_f` is
  unmeasured in both.
- **DS-T2-H11-W8 (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw),
  65/71):** 2 gained, 4 lost.

## Systemic notes (not adopted)

- `168_linearizability_kv`: 4 of the 5 judged variants fail (b passes). Two
  classes, both in the model's search: cost that explodes on hard histories
  (c, e) and unsound pruning (a; c's depth cap; d's self-declared capped
  enumeration). Its own large tests were easy generated histories or were
  killed by its own alarms; its exhaustive checks covered tiny histories.
- With four times the wall no unit reached the wall: the base row's
  wall-bound fails became turn-bound or self-stopped. 81 of the 149
  reasoning-only capped replies are in the 8 failed or lost units.
- Two fails ended against the model's own visible evidence: `183` printed
  the wrong sample price and did not fix the file; `168_c` saw its own
  alarms at turn 60.
- The infrastructure loss spent a unit's 60 turns in about 5 minutes of
  errors against an unreachable server. A harness idea for a later era (not
  adopted, era files untouched): stop a unit, or stop counting turns, after
  a run of consecutive API errors, so an outage cannot burn a unit's turn
  budget.
