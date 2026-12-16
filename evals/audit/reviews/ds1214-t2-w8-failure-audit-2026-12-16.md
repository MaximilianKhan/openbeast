# DS1214-T2-H11-W8 failure audit (2026-12-16, sealed)

DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) on upstream TensorFold
(Mia's two-Spark 1214 recipe @ 209f390, session caching off), 2x DGX
Spark, campaign `v5-thinking-first` arm T2_w8 (T2 at `--wall-scale 8`:
unit wall 14,400 s for the 60-turn units, turn limits unchanged), harness11
(era `f6f53e9a3829b1fd`, tree `0ad85af9`, clean). Results file
`eval-deepseek-v4-1-flash-1214-v5-thinking-first-t2-w8-20261215-105255.json`
(2026-12-15 10:52:53 to 23:39:02 PST). **Partial:** stopped by the
coordinator at 70 of 71 units for the caching-on rerun (Mia's recipe at
67f7fe4). 70 rows: 67 passed, 3 failed; 1 unit lost.

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

## Method and its limits

- `evals/audit/prepare.py` (origin/main `68ba5636`, pointed at the run's
  tree): 70 units, 3 failed units in 3 groups, 0 infra rows, every failed
  unit mapped to one transcript, every transcript started after 10:52:53.
- One auditor read the three failed transcripts (turn timeline, capped
  turns, tool results, the last write before the end). A separate agent then
  ran a read-only skeptic pass set to overturn verdicts (below).
- **No replay, no validator run.** The caching-on rerun was running from
  the same tree and the same `/tmp/eval_*` paths, so `replay.py` and the
  Workflow's fixture steps would have raced it. The verdicts rest on the
  transcripts, the result rows and the task files.
- No row ended on a server error, an API error, a signal or an interpreter
  failure (`campaign.infra_reason` is None for all 70). Overflow audit: 0
  rows. No unit reached the 14,400 s wall (longest 11,398 s).

## The lost unit

`168_linearizability_kv_f` (zig) started at 23:21:34, after `_e` released
`/tmp/eval_linz`. When the arm stopped at 23:39:02 it had 8 turns: 7
replies, 6 of them at the 8,192 cap with reasoning only (4 act nudges), and
one tool call (reading the samples). No solution file was written. It has
no result row. The board counts a unit missing from the merged rows as lost
(`evals/v5_board.py`, `run_stats`: reason `missing`) and a lost unit as a
fail; it is not rerun here, because the arm is superseded by the caching-on
rerun rather than repaired. Not a verdict: the unit was never judged.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `163_bigint_divmod_e` (rust) | **TRUE_FAIL** (high) | turn limit (60), 7,937 s | A version passed all its own correctness sets (t1 to t5, 3,000-case random, `COUNTERS OK`) at turn 45; after one more restructure (turn 46, later kept as `divmod_v5.rs`), at turn 51 the model rewrote the multiply-subtract with u128 two-limb steps for speed (3.78 s against 5.81 s), its own checks failed at turn 52 (`value mismatch`), the turn-53 fix did not hold, and it debugged until the turn limit without copying the v5 file back; at turn 59 `divmod_v5` printed the right quotient and the current build the wrong one. Validator: `mismatch at case 27 of 1975`. | `agent-20261215-165644-996d2065.jsonl` |
| `168_linearizability_kv_e` (rust) | **TRUE_FAIL** (high) | turn limit (60), 4,111 s | Replies 2 to 9 ran to the cap with reasoning only (7 act nudges) before `linz.rs` was written at 1,098 s. Its own brute-force comparison agreed from about 1,210 s on; its own timings stayed slow (one 148-op history 5.4 s CPU, 56M states; after pruning 1.1 s; a generated hard history 2.0 then 3.3 s). Turn 58 wrote a partial restructure into `linz.rs` and printed "need restructure"; turns 59 and 60 were a grep and a `read_file`, so the graded file is an untested edit. Validator: CPU budget 12 s exceeded on the hidden histories. A web search at turn 18 was refused by the eval guard. | `agent-20261215-221249-9c91c009.jsonl` |
| `183_heston_little_trap` | **TRUE_FAIL** (high) | turn limit (60), 10,641 s | 22 replies ran to the cap with reasoning only. The version of turn 48 matched the samples to 1e-10 and its own reference to 4e-13 on 40 random cases (140 cases in 0.31 s); a worst-case timing probe hit the bash tool's 120 s timeout at turn 51; at turn 59 the model widened the integration step for speed and its own sample run printed `5.7852662877` against `5.7851554344` (error about 1.1e-4 against the task's 1e-6); turn 60 ran to the cap planning the revert. The graded file is the turn-59 version. Validator: `case 0: price mismatch (100 of 140 cases wrong)`. | `agent-20261215-160112-7cf0b8fa.jsonl` |

All 3 are model results: 3 TRUE_FAIL, 0 HARNESS, 0 PROMPT, 0 VALIDATOR_BUG,
0 INFRA, 0 UNCLEAR. Nothing to rerun, nothing to exclude.

## Skeptic pass (2026-12-16, 01:45 to 01:50 PST, read-only)

A different agent, set to overturn: the three transcripts, their result
rows and the task files; no validator, no replay, nothing under
`/tmp/eval_*`.

| Unit | Skeptic verdict | What the skeptic checked |
|---|---|---|
| `163_bigint_divmod_e` | **TRUE_FAIL upheld** | Correct as of turn 46; the turn-51 rewrite failed the model's own five sets at turn 52; the last write to `divmod.rs` was turn 53; at turn 59 the old binary printed the right answer and was never copied back. The other five language variants pass the same validator (`OK 1975 cases`). |
| `168_linearizability_kv_e` | **TRUE_FAIL upheld** | The budget is CPU time over the process tree (6 s x scale 2), so the four units in flight do not inflate it; the model's own runs showed single histories at 1.1 to 5.4 s; the graded file is the turn-58 edit, never compiled or run by the model; variants a to d pass. No foreign or missing file in `/tmp/eval_linz`: its helpers (brute.py, the generators, h0 to h39) were present each time it reused them. |
| `183_heston_little_trap` | **TRUE_FAIL upheld** | The turn-48 version was accurate; the turn-59 step change broke the first sample by about 1.1e-4, which the model saw; the validator's check is `abs(got - want) <= 1e-6`, as the task text states. |

Skeptic's tally: 3 of 3 TRUE_FAIL upheld, 0 overturned, 0 UNCLEAR.

Infrastructure checks common to the three: `api_errors` 0; the tool errors
were the bash tool's own 120 s timeouts and one cut-call notice per unit
(the harness11 rule, nothing executed, no write lost); none of the three
overlaps the 20:55 to 21:40 window of local test runs on the harness host
(163_e ended 19:09, 183 ended 18:58, 168_e started 22:12); the variants of
each family ran one after another on their shared fixture root.

## Systemic notes (harness hypotheses, not adopted)

- All three fails ran out of turns, none reached the wall: with four times
  the wall the turn limit binds, as on DS-T2-H11-W8, where the
  turn limit ended 4 of 6 fails. 7 units ran out of turns here and 4 passed with a passing
  file on disk.
- Two of the three (163_e, 183) ended on a late speed edit that broke a
  version the model had already verified; in both it saw the break. A
  keep-the-last-passing-version rule would be a harness change (era file),
  not adopted.
- Replies at the cap with reasoning only: 174 of 1,478 turns in 26 units,
  42 of them in the three fails. 19 capped replies carried a cut tool call
  and were answered by the harness11 rule.

## Serving note

Session (prefix) caching was off for the whole arm, as for DS1214-T2-H11
(same container start, 04:45:45 PST; container log `sessions: off`). 20.2
completion tokens per agent-second against 29.3 for DS-T2-H11-W8 on
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) over the same 70
units, with caching on. No unit reached this arm's wall, so the slower
serving did not end any unit here; it does make every time figure of the row
a reading of this serving configuration. The caching-on rerun (Mia's recipe
at 67f7fe4, in progress since 2026-12-16 00:58) will be its own row and
supersedes this one at this budget.
