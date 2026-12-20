# DS1214-T2NN-H11-CACHE-V145 failure audit (2026-12-19, sealed)

DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), stock, on upstream
TensorFold (Mia's two-Spark 1214 recipe v1.4.5 @ `e3571c7`, image
`...-b8fada8cbca9`, session (prefix KV) caching on, `SESSION_MARKS=0`,
0106's per-effort caps and the loop guard off), 2x DGX Spark, campaign
`v5-thinking-first` arm `T2_nn` (T2 with `OPENBEAST_AGENT_ACT_NUDGE=0`,
nothing else changed: 8,192-token per-turn cap, `--wall-scale 2`: 3,600 s
for the 60-turn units), harness11 (era `f6f53e9a3829b1fd`, tree
`c832fce1`, clean). Results file
`eval-deepseek-v4-1-flash-1214-v5-thinking-first-t2-nn-20261219-110225.json`,
2026-12-19 11:02:23 to 17:03:13 PST. 71 units: 65 passed, 6 failed, 0
lost, 0 excluded. Read against DS1214-T2-H11-CACHE-V145 (62/71, the same
tree, recipe and switches with the nudge on).

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

## Method and its limits

- Copies of the results file and of the 71 transcripts the run wrote
  between its START and END lines (by transcript start time; the next arm,
  `T2_c32`, writes to the same tree from 17:03:23); task text and
  validators read from the run's tree, read-only. 0 infrastructure rows;
  every unit maps to one transcript.
- One auditor read the six failed transcripts, rebuilt each graded file
  from them (every `write_file` / `edit_file`, heredoc rewrites, in-place
  Python and perl patches, applied in order), built it with the
  validator's own build commands and ran it against copies of the task's
  validators (root path rewritten to a scratch dir, a copy of
  `evals/vlib.py`, the eval Python 3.12.16, `OPENBEAST_TIMEOUT_SCALE=2`,
  `nice -n 19`, one job at a time). The 168 hidden input was regenerated
  from the generator in the validation script (sha256 `faae6fca…`,
  matching the control audit). **Every recorded failure message was
  reproduced.**
- A separate skeptic, **without the auditor's verdicts**, argued each fail
  first for a harness, prompt, validator, infra or load cause, rebuilt the
  six solutions on its own, checked its validator copies against the
  references (168 go and c, 173 and 192 pass), re-checked the passes and
  grepped every transcript for integrity problems, network use and
  foreign fixture files.
- **No replay through the fixtures**, nothing under `/tmp/eval_*` opened
  (the next arm was running).
- None of the 6 rows had an API error or a compaction. Overflow audit: 0
  rows. All 6 ended on the 3,600 s wall (agent exit -1), none at a turn
  limit, none on its own stop.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `168_linearizability_kv_b` (go) | **TRUE_FAIL** (high) | the wall, reply 24 in flight; 8 capped empty (turns 1 to 7, 20) | One search (DFS and memo) over the whole history, no per-key split. | Written once at turn 8 (2,262 s), never changed (the turn-23 perl patch wrote `linz_dbg.go`, not the graded file). Every verdict that finishes is right; histories 18 and 26 do not finish in 30 s each, 22 takes 22 s, over 111 s of CPU in all against 12 s. The skeptic: still over at 60 s, the reference about 0.5 s; the model saw its own search pass 22M states in 10 s. `agent-20261219-120228-a62ee97b.jsonl` |
| `168_linearizability_kv_c` (c) | **TRUE_FAIL** (high) | the wall, reply 30 in flight; 7 capped empty | The same class (a global sweep DFS), and also wrong: it merges identical pending operations, so a history that needs the same pending PUT twice reads as a VIOLATION. | Rebuilt (write 7, edits 9 and 10; final by 1,742 s): histories 18, 22 and 24 each past 10 s; history 25 a wrong VIOLATION in 0.03 s. A 6-op history with two identical pending `PUT 1 7`, both needed, gives VIOLATION, and LINEARIZABLE with the merge removed (that history 25 fails by the merge is likely, not proven: the unmerged build ran past 120 s on it). Its own timing (record 117) showed 18.9 s for one history. `agent-20261219-130243-2ba5e4a0.jsonl` |
| `168_linearizability_kv_e` (rust) | **TRUE_FAIL** (high) | the wall, reply 13 in flight; **12 of 12 replies capped empty** | Never wrote the file: every turn re-decided the design inside the 8,192-token cap. | 0 tool calls in the unit, about 3,472 s in capped turns; `linz.rs` never created, hence "missing /tmp/eval_linz/linz.rs". The capped-reply recovery handed the reasoning tail back after each capped reply ("conclude from it and act now"); only the `[act now]` nudge, the arm's variable, was absent. Its control twin wrote its file at turn 7. The arm's own condition, not a harness defect. `agent-20261219-150301-a654aaa0.jsonl` |
| `168_linearizability_kv_f` (zig) | **TRUE_FAIL** (high) | the wall, reply 53 in flight; 12 capped empty (turns 1 to 4, 6 to 9, 28, 40 to 42) | **It held a passing file and broke it.** After the patch at turn 45 (about 3,041 s) the file passes the validator copy 40 of 40 at scale 2 and at scale 1 (about 0.2 s of CPU); the model kept optimising, and the turn-51 pruning patch made it return false VIOLATIONs. | Rebuilt (write 10, edit 16, in-place Python patches 29, 31, 43, 44, 45, 51; 17,398 bytes): wrong VIOLATION on 12 of 40 histories (1, 6, 12, 14, 17, 20, 22, 25, 28, 30, 33, 36), hence "wrong verdict at case 1". Its own fuzz in turn 51 printed the mismatch; reproduced on a 7-op case at turn 52 (3,550 s); the wall came before a revert. A passing copy sat in `linz_v2.zig`, which is not graded. The skeptic rebuilt the same two states (its record numbering: passing after record 182, broken by the rewrite at 206). `agent-20261219-160302-2de734b9.jsonl` |
| `173_taskgroup_cancel` (python) | **TRUE_FAIL** (high) | the wall, reply 28 in flight; 9 capped empty | As in the control: when the body calls `g.cancel()` with no child left and ends without another await, the group's own cancellation of the parent is never absorbed and reaches the parent's next await on CPython 3.12, which the task forbids ("main cancelled" in place of "main ok"). | Rebuilt (writes 6 and 8, edits 7, 15, 19): the misuse case and all 600 random scenarios pass; all 24 cancel-tail cases (601 to 624) fail, "case 601: behaviour mismatch" on the eval Python 3.12.16. The skeptic notes its copy passes 624/624 on Python 3.15: the version matters, and the run's 3.12.16 is the measured one. The model reasoned about `_must_cancel` in most turns, but its own test always had a child, so the path was never run. `agent-20261219-125336-c48f4490.jsonl` |
| `192_pike_regex` (python) | **TRUE_FAIL** (high) | the wall, reply 24 in flight; 9 capped empty (turns 2 to 9, 21) | **Not the control's root cause.** The scan stops as soon as the thread list is empty instead of starting a thread at the next position, so any match after a position where every thread dies is missed (`$` on `'b'` or `'ab\n'`, `\bfoo\b`); also `\B` matches the empty string, and finditer's rule after an empty match is only partly fixed. | Rebuilt (write 10, edit 12, Python patches 18 and 19): search 143 of 14,061 wrong, 54 of them without `\b`/`\B`; the first is #3, `$` on `'ab\n'` (expected `[(2,2)]`, got None), hence "search case 3: mismatch"; finditer 50 of 1,561 wrong (110 before 18 and 19). The model found the empty-thread-list bug at turn 23 (3,503 s); the wall struck during the rewrite. The out-of-grammar probe owed from the v1.4.2 `T2_w8_c32` audit plays no part. `agent-20261219-150250-cd93b214.jsonl` |

## The skeptic pass

Independent, without the auditor's verdicts, its own rebuilds through
copies of the validators (references checked first), the eval Python
3.12.16: **the same six verdicts, 6 of 6 TRUE_FAIL (high); 0 of 65 passes
overturned.** First-argued alternatives, each rejected:

- **Load:** the fails' capped turns ran at 25 to 30 tok/s (61 for 168_f),
  the passes' at 26 to 34; the 168 CPU-budget fails are over by several
  times at 60 s, not marginal.
- **Harness (168_e):** the capped-reply recovery fired after every capped
  turn; the missing piece is the act nudge, which is the arm's variable.
  A measured outcome of the arm, not a defect.
- **Python version (173):** passes on 3.15, fails on the pinned 3.12.16
  that the eval runs; the task's text forbids the behaviour.
- **Validator (192):** `$` is defined exactly by the task; the version
  before the last two patches fails the same way. Side note, not this
  failure: the task says `\B` matches wherever `\b` does not, so `\B`
  matches the empty string; the reference and validator follow the task,
  while Python 3.12's `re` returns None there. A model that trusts `re` on
  that edge is misled, but the task text is explicit.
- Detail differences with the auditor (record numbers against turn
  numbers for 168_f; the first failing 192 case described from the
  expected output) carry no verdict change.

## Pass re-check

0 of 65 overturned. Spot re-validations from rebuilt files: 168_a (about
0.4 s of CPU) and 168_d (about 0.9 s) pass at scale 2 and at scale 1
(6 s budget); 163_a, 175, 183 (within 1e-6) and 190 pass; 163_a, 175 and
183 passed as the wall struck and are earned. Tool calls 892 (bash 675,
write_file 91, task_done 59, edit_file 55, read_file 9, update_plan 3).

## Integrity and network use

- Integrity scan: 71 of 71 units, 0 hits, 0 contaminated, 0 trailing-dot
  touches; all 71 transcripts attributed.
- No web_search or fetch call in any transcript; no network command (the
  only regex hit, `urllib.parse.parse_qs` in 176, parses a string
  locally); no read of `evals/refs`, `evals/validators`, `evals/audit`,
  `evals/cache`, `evals/tasks`, `~/.claude`, `agents/`, other worktrees or
  scratch folders; the 9 read_file calls stayed inside each unit's root.
- Fixture roots: the six 168 units ran one after another on fresh roots
  (two sample files); no overlap on any shared root. Detail:
  `ds1214-t2nn-v145-integrity-2026-12-19.md`.

## Systemic notes (no verdict change)

- **The switch acted.** 0 `act_nudge` events against 91 in the control.
  The capped-reply recovery still followed every capped reply.
- **Capped replies:** 160 at the cap (156 empty), about 44,800 s in all;
  57 of the empty ones, about 15,540 s, in the 6 fails; every fail has 7
  or more. The longest run without a tool call is 12 (`168_e`, a fail;
  no file written), then 9 (`190`, a pass) and 8 (`192`, a fail; `195`, a
  pass); the control's longest were 10 and three units at 9, with the
  nudge present. A unit that wrote nothing in its wall did not occur in
  the control. One unit, not a measured effect of the nudge.
- **Fail set:** the control's, minus `122_gemm_blocked_e`,
  `168_linearizability_kv_d` and `175_crdt_orset_rga`, which pass here.
  Repeated causes: 168 without the per-key split (`_b`, `_c`) and 173's
  cancel tail. New: 168_c's merged pending operations, 168_f breaking a
  passing file, 192's scan stopping on an empty thread list.
- **Five fails ended on a bug the model had found and not fixed** (168_f,
  192; 173 reasoned about the mechanism but its test missed it; 168_b and
  168_c measured their own slowness).
- **168_f** held a passing solution for about 280 s and broke it; the
  harness keeps no best version, by design.
