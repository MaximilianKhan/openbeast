# DS1214D-T2LOOSE-H11-CACHE-V152 failure audit (2026-12-23, sealed)

DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on
upstream TensorFold (Mia's two-Spark 1214 recipe v1.5.2 @ `f8a3630`, image
`...-d8a2bd6625aa`, session (prefix KV) caching on, `SESSION_MARKS=0`,
`THINKING_BUDGET_LOW/MEDIUM=0`, `LOOP_GUARD=0`, the vision sidecar on and
idle), 2x DGX Spark, campaign `v5-thinking-first` arm `T2_loose` (T2_x2's
turn limits 80/120/200 and `--wall-scale 16`, 28,800 s for the 120-turn
units; the per-turn cap at 32,768; `OPENBEAST_AGENT_ACT_NUDGE=0`),
harness11 (era `f6f53e9a3829b1fd`, tree `93bb6612`, clean). Results file
`eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-loose-20261222-004635.json`,
2026-12-22 00:46:33 to 2026-12-23 00:57:58 PST. 71 units: 67 passed, 4
failed, 0 lost, 0 excluded. Read against DS1214D-T2-H11-CACHE-V152 (65/71:
the same pack, recipe and tree, T2's budget, the nudge on).

Kept under `evals/audit/` on purpose: it names what the hidden cases test
and how each solution was wrong.

## Method and its limits

- `evals/audit/prepare.py` (origin/main `3411109a`, pointed read-only at
  the run's tree and at copies of its results file and of the 71
  transcripts it wrote between START and END): 4 failed units in 2 groups
  (tasks 163 and 168), 0 infrastructure rows, every unit mapped to one
  transcript.
- Two auditors (163; the three 168 units) read the failed transcripts end
  to end and rebuilt each graded file from them (every `write_file`,
  `edit_file` and in-place shell or python patch, in order; each rebuild's
  size or line count matches the model's own last `ls -la` or `wc -l`).
- **Not `replay.py`.** When the audit ran, a measured solve-rate repeat
  from another checkout (started 2026-12-23 01:09) held the 163 and 168
  fixtures, and a replay under the fixture lock would have delayed its
  units. Each failure was instead re-graded in isolation: the hidden input
  regenerated from the validator's own generator into the audit's work
  directory (the 168 input's sha256 matches the stored one; 163's
  validation script hashes to `8275d697...`, 1,975 cases, the validator's
  count), the rebuilt file run with the eval interpreter (3.12.16, `-I -S`)
  or the validator's build flags, the validator's CPU budget at scale 2
  enforced with `ulimit -t`, under `nice -n 19`, one process at a time.
  Nothing under `/tmp/eval_*` was touched. **Every recorded failure
  message was reproduced.**
- A separate skeptic per group, **without the auditors' verdicts**, argued
  each fail first for a harness, prompt, validator, infra or serving cause,
  rebuilt the solutions on its own (the same way), re-checked all 67
  passes and grepped all 71 transcripts for network use and sealed paths.
- None of the 4 rows had an API error or a compaction. Overflow audit: 0
  rows.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `163_bigint_divmod_a` (python) | **TRUE_FAIL** (high) | own stop (`task_done`), turn 75 of 120, 23,082 s of 28,800; 16 capped empty | A late speed edit broke a correct file. At turn 66 both copies of the D3 correction loop were rewritten as `if cond: while True: ...; if rhat >= B or qhat*vn2 <= ...: break`, which drops the `qhat >= b` re-check the task spells out. When qhat starts at b+1 the loop stops one decrement short, so D3 is one low and the step is counted as a D6 add-back instead. q and r stay right; only the counters differ. | 12 of 1,975 cases mismatch (31, 32, 49, 50, 61, 62, 67, 68, 95, 96, 111, 112), all add-back vectors and their padded copies; case 31 prints counters `1 2` where `2 1` is expected. The file as it stood from turn 53 to 65 (the literal loop) matches all 1,975; the final file with only the turn-66 rewrite reverted matches too. The model's 4,200 random checks never reach qhat >= b+1, and its add-back hunts ran before turn 66. The skeptic's own literal Algorithm D agrees with the oracle 1,975/1,975. `agent-20261222-004636-f40798c6.jsonl` |
| `168_linearizability_kv_a` (python) | **TRUE_FAIL** (high) | the wall, 28,800.1 s, turn 86 of 120 (no `task_done`); 23 capped empty (19,325 s) | A symmetry-breaking rule broke a correct file. The turn-64 `linz.py` passed 40/40 in 0.05 s; the turn-76 patch made identical pending ops be used in input-index order (`dup_prev`), but the task makes input order arbitrary, so when the later-invoked copy of a duplicate pending PUT is listed first the earlier one can never be used and a linearizable history reads VIOLATION. A second unsound prune (`if pflag and kd != 3: continue`) rides along. | Case 25 shrinks to three ops on one key (two pending PUTs of one value around a completed GET): LINEARIZABLE in one listing order, VIOLATION in the other; the turn-64 file says LINEARIZABLE for both. Re-grade: `wrong verdict at case 25`, 0.05 s CPU; the file on disk at the kill is the wrong one, so the wall did not cost a pass. `agent-20261222-004636-de42252c.jsonl` |
| `168_linearizability_kv_d` (cpp) | **TRUE_FAIL** (high) | own stop (`task_done`), turn 35 of 120, 3,480 s of 28,800; 5 capped empty | Wrong algorithm for the bounds: one global DFS over the whole history with every key's value in a single state hash; it never splits the history by key (linearizability is local), so the search is exponential on the large hidden histories. Every version it wrote (turns 5, 19, 22, 26, 28, 30, 32) is over the budget. | Re-grade: SIGXCPU at 11.95 s with no output (`CPU budget 12.0s exceeded`); alone, 9 to 11 of the 40 histories (1,000 to 2,000 ops, 16 to 30 pending) each exceed the budget, the other 29 give the right verdict; the reference takes 0.01 to 0.5 s each. Its own timings used easy generators (0.24 to 0.6 s); three of its own adversarial runs hit the 120 s bash timeout (turns 16, 21, 29) and it declared done with 88% of its wall left. A refused `web_search` at turn 2 (the eval guard). `agent-20261222-172835-b15cb3ab.jsonl` |
| `168_linearizability_kv_e` (rust) | **TRUE_FAIL** (high) | the turn limit, 120 of 120 at 17,962 s (62% of the wall; no `task_done`); 30 capped empty (11,202 s) | A pruning filter broke a correct file. The turn-82 `linz.rs` passed 40/40 in 0.01 s; at turn 103 `check_key` started dropping "permanently useless" pending ops, keeping a pending CAS only if its expected value is NIL or written by another pending op, and ignoring values written by completed ops. Patches at turns 105 to 119 never repaired it. | Re-grade: wrong at cases 20 and 31 (both LINEARIZABLE, reported VIOLATION); case 31 is a 5-op history on one key (a completed PUT, then a pending CAS from its value, then GETs) that is plainly linearizable. Bisection: turn 82 right on both, 82+103 wrong on both, every later version wrong. Its 2,400 brute-force checks (turn 86) ran before turn 103; its later suites ("fail=0", turn 119) lack the pattern. `agent-20261222-182650-e3e27095.jsonl` |

## The skeptic pass

Independent, without the auditors' verdicts: **4 of 4 TRUE_FAIL, the same
four verdicts; 0 overturned.** Its rebuilds reproduce every recorded
message (163: the same 12 mismatching cases; 168_a case 25 at 0.05 s;
168_d killed at 11.95 s, 9 histories over 12.9 s alone; 168_e cases 20 and
31). Causes it argued and ruled out: the 32,768-token cap (arm-wide; `_b`,
`_c` and `_f` passed under it), the 120 s bash timeouts (each on the
model's own stress test), the model's own `perl alarm` wrappers (the exit
-14 / 142 lines in `_a`), a truncated `read_file` in 163 (the file was
already written and tested), the prompt (each rule the solutions broke is
stated in the task), the validators (each agrees with the reference and,
for 163, with the skeptic's own literal implementation), infra (no API
error). Neither the wall nor the turn limit cost a pass: `_a`'s file at
the kill and `_e`'s at turn 120 are both wrong, and 163 and `_d` stopped on
their own.

**The 67 passes:** every `validation_output` is a positive OK line naming
the unit's own checks; 64 transcripts end on `task_done`, 3 abnormally but
graded on the file left on disk (`168_linearizability_kv_b` and
`183_heston_little_trap` at 120 turns, `192_pike_regex` at the 28,800 s
wall). No read of `evals/`, `evals/refs/`, `tests/`, `agents/logs/` or
`~/.claude`; every `ref.py` or `check*.py` is the agent's own brute-force
oracle under `/tmp`. Fixture tests: 176's visible test files are pinned by
sha256 in the validator (the agent edited only `shopd/` and added a new
regression test file), 179 edited only `semver.sh`, 163_d rewrote its own
sample files (that validator grades only generated cases). No hard-coded
expected outputs. **0 overturned.**

## What the loosening did here

- **The three budget levers together removed every fail of the control:**
  the 6 units DS1214D-T2-H11-CACHE-V152 failed (168_b, _c, 173, 183, 190,
  192) all passed, each after running longer than T2's 3,600 s wall
  (4,870 to 28,800 s); 168_b, 183 and 192 also took more than T2's 60
  turns.
- **Three of the four losses are over-optimisation of a correct file**
  (163_a, 168_a, 168_e): a passing version existed (turns 53 to 65, 64 and
  82) and a later speed or pruning change, untested on the case that
  breaks it, made it wrong, with hours of wall left. In the control each
  of the three passed as the 3,600 s wall struck, so the shorter budget
  stopped them before such a change. One unit, one seed each; not read as
  an effect of the budget, but the pattern is the same as `_f` in
  DS1214-T2NN-H11-CACHE-V145.
- **168_d** lost inside T2's own budget (3,480 s, 35 turns) on an
  algorithm choice: a redraw, not a budget effect.
- The 32,768-token cap made each capped reply about 2.2 times as long as
  at 8,192 (median 641 s; 286 s at 8,192 in DS1214-T2-H11-CACHE-V145, the figure the stock pack's `T2_c32` row reads); 188 of 1,701 turns were
  empty capped replies, 133,314 s (54% of agent time), 74 of them in the
  fails (63% of their time).
