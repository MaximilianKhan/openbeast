# DS1214D-XH-OMP-V152 failure audit: omp's length-stop give-up on DeepSeek (2026-12-21, sealed)

DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on
upstream TensorFold (Mia's two-Spark 1214 recipe v1.5.2 @ `f8a3630`, image
`...-d8a2bd6625aa`, session (prefix KV) caching on, `SESSION_MARKS=0`,
`THINKING_BUDGET_LOW/MEDIUM=0`, `LOOP_GUARD=0`, the vision sidecar on and
idle), 2x DGX Spark, driven by **omp 19.7.1** (oh-my-pi; arm `XH_OMP_DS1214D`
of `evals/xharness/arms.json`, adapter `omp`, the pinned darwin-arm64 binary
`76f34ddc…`) on the Mac harness host under the xharness seal, at T2's budget
through the loopback relay (thinking on, 8,192-token per-turn cap, turns
40/60/100, wall scale 2.0: 3,600 s for the 60-turn units as in T2, unseeded,
`--jobs 4`). Tree `.claude/worktrees/xh-omp-ds1214d` @ `e44a1e2b` (clean),
harness11 (era `f6f53e9a`), relay `0a22aa456bec`. Results file
`eval-deepseek-v4-1-flash-1214-derisked-mia-exl3-v3-2-9-bpw-abliterated-xh-omp-20261221-104414.json`,
2026-12-21 10:44:14 to 15:18:12 PST. 71 units: 59 passed, 12 failed, 0 lost,
0 withheld.

Read against **DS1214D-T2-H11-CACHE-V152** (65/71: our runner, the same pack,
recipe and serve, the chain's arm before T2_nn) and **Q4-XH-OMP** (47/71: the
only other omp row, Qwen4-35B-A3B abliterated on the RTX 5090, run
2026-12-19/20 by the weekend queue; not a DeepSeek reading).

Kept under `evals/audit/` on purpose: it names what fail outputs and validator
lines say.

## Method and its limits

- Every unit's `relay.jsonl` (each reply's `finish_reason`, content, reasoning
  length and tool calls, and the next request's new messages, where omp's
  `Attempt #k/3` retry note appears), `harness.stdout` (omp's JSON events:
  every tool call with its input and output, and its `notice` events),
  `stats.json`, `launch.json`, the solutions directory and the grader's line.
- The control's per-unit capped-reply counts were re-derived for this audit
  from its 71 transcripts (`integrity_scan.py --json` on the ob-h11-v152 tree,
  then `capped_turns.py`): 71 units, 1,121 turns, 140 at the cap, 139 empty.
- omp's own source at the pinned commit (`e79d8af5`, tag v19.7.1),
  `packages/coding-agent/src/session/session-maintenance.ts` and
  `agent-session.ts`, for the give-up rule.
- **No replay through the validator was needed:** 11 of the 12 fails never
  wrote their graded file (`missing ...`, `no solution`, `lib.s not found`),
  and the twelfth (176_intermittent_500s_a) ran read-only commands only (10
  bash calls: `ls`, `cat`, `grep`, `awk`), so it was graded on the untouched
  fixture. There is no model-written code to rebuild in any fail.
- No API error, relay refusal, wall kill, turn-limit stop or missing usage in
  any unit; every one of the 771 replies named DeepSeek-V4.1-Flash-1214-DERISKED;
  the launcher verified the serve (gate model id, rank-0 sessions, image,
  recipe commit and tag) before and after the arm. Overflow audit: 0 rows.

## How omp's length-stop recovery actually counts

omp drops a reply that ends on `finish_reason: length` with no text and no
tool call (all thinking) unseen, appends "Previous response hit the 8192-token
output limit while still reasoning; it was discarded unseen ... Attempt
#k/3" and sends the same request again. At the fourth such reply it ends the
run (`notice`: "Length-stop recovery gave up after 3 consecutive `length`
responses ... with no text or tool call", exit 1).

**The count is per prompt, not per run of capped replies.** The README, the
arm's `read_against` text and the launcher notes said "the fourth in a row".
The relay logs show otherwise, and the source says why:

- The counter (`#incompleteRecoveryAttempts`) is cleared in `checkCompaction()`
  when the message it is given was delivered (session-maintenance.ts:4115),
  and on a new user prompt. But `checkCompaction()` runs from the
  `agent_end` handler (agent-session.ts:6426 to 6744) on the loop's **last**
  assistant message. A tool-call turn does not end omp's agent loop, so the
  delivered turns between two capped replies never reach that line.
- The only resets inside a unit are a capped reply that still carried a tool
  call (it ends the loop on a delivered message): 183_heston_little_trap's
  turn 17 and 163_bigint_divmod_c's turn 8.

In this arm, every unit with four empty capped replies ended (14 of 14), and
none with three or fewer did. Four of the 14 had a delivered turn between
them, so under the documented rule they would have gone on:

| Unit | Empty capped replies (turn) | Delivered turns between | Outcome |
|---|---|---|---|
| 163_bigint_divmod_a | 2, 3, 4, 12 | 5 to 11 (7 tool turns) | gave up at turn 12, pass |
| 163_bigint_divmod_e | 2, 3, 4, 21 | 5 to 20 (16) | gave up at turn 21, pass |
| 173_taskgroup_cancel | 10, 12, 13, 14 | 11 | gave up at turn 14, fail |
| 195_riscv_insn_budget | 4, 5, 7, 11 | 6, 8 to 10 | gave up at turn 11, fail (longest run of empty capped replies: 2) |

This is an omp bug, not a setting: the code's own comment says "a delivered
turn means the incomplete-recovery loop broke through: clear the counter".
No flag or config moves the reset (the notes' check of settings stands), and
Max's rule is not to patch omp. Accommodation: the 32,768-token cap arm
(`XH_OMP_DS1214D_C32`, running) lowers the number of capped replies, which is
the only lever for both the limit and the bug. Owed: an upstream report to
can1357/oh-my-pi (an outward action: Max's call, docs/TODO.md).

## The 12 fails

All 12 ended on omp's give-up. None reached its wall (each stopped 901 to
1,768 s into a 3,600 s wall; 176: 1,407 s of 6,000 s) or its turn limit, and
none had changed its graded file. **Infrastructure: 0 of 12.**

| Unit | Turns | Tool calls | Empty capped (turns) | Graded file | Control V152 | Control's empty capped replies | Verdict |
|---|---|---|---|---|---|---|---|
| 168_linearizability_kv_a (py) | 5, 929 s | 1 (`ls`/`cat` of the samples) | 2 to 5 | never written | pass (at the wall) | 6 | **HARNESS: the give-up cost it** |
| 168_linearizability_kv_b (go) | 5, 908 s | 1 | 2 to 5 | never written | fail (wall, no file) | 11 | harness stop; the control fails too |
| 168_linearizability_kv_c (c) | 5, 928 s | 1 | 2 to 5 | never written | fail (wall) | 6 | harness stop; the control fails too |
| 168_linearizability_kv_d (cpp) | 5, 901 s | 1 | 2 to 5 | never written | pass (at the wall) | 8 | **HARNESS: the give-up cost it** |
| 168_linearizability_kv_e (rust) | 5, 1,132 s | 1 | 2 to 5 | never written | pass (at the wall) | 13 | **HARNESS: the give-up cost it** |
| 168_linearizability_kv_f (zig) | 5, 1,457 s | 1 | 2 to 5 | never written | pass (turn 60, 2,898 s) | 11 | **HARNESS: the give-up cost it** |
| 173_taskgroup_cancel (py) | 14, 1,768 s | 10 (reads of CPython 3.12.16's asyncio source, small probes, an `mkdir` of the unit dir) | 10, 12, 13, 14 | never written | fail (wall) | n/a (fail) | harness stop (early, by the counting bug); the control fails too |
| 175_crdt_orset_rga (py) | 5, 1,080 s | 1 | 2 to 5 | never written | pass (turn 25, 2,053 s) | 6 | **HARNESS: the give-up cost it** |
| 176_intermittent_500s_a (py) | 9, 1,407 s | 10, all read-only | 6 to 9 | fixture unchanged; fails a hidden test | pass (turn 38, 2,661 s) | 2 (+1 with text) | **HARNESS: the give-up cost it** |
| 190_autograd_mlp (py) | 5, 1,285 s | 1 (`read`) | 2 to 5 | never written | fail (own stop, wrong result) | n/a (fail) | harness stop; the control fails too |
| 192_pike_regex (py) | 4, 1,337 s | 0 | 1 to 4 | never written | fail (wall) | n/a (fail) | harness stop; the control fails too |
| 195_riscv_insn_budget (asm) | 11, 1,540 s | 8 (read the interpreter, CRC table probes) | 4, 5, 7, 11 | never written | pass (turn 31, 3,513 s) | 9 | **HARNESS: the give-up cost it (by the counting bug)** |

What the verdicts mean:

- **HARNESS (7): the give-up cost the unit on this pairing.** The control
  passes it with the same model, pack, recipe, budget and wall, and in the
  control the model got there through more empty capped replies than omp
  allows: 6, 8, 13, 11, 6 and 9 for the six of them with a count past three
  (168_a, _d, _e, _f, 175, 195). In our runner a capped reply's reasoning
  tail is handed back once (the capped-reply recovery) and the act nudge
  follows; omp discards the reasoning unseen and, at the fourth, stops. 176
  is a different draw: the control had 2 empty capped replies in 38 turns,
  here 4 in a row after five read-only turns. These are harness-config
  losses in the sense the C32 arm tests: the per-turn cap is the one setting
  that moves them.
- **Harness stop, control fails too (5): not attributable to the give-up on
  this pairing.** Each still ended on the give-up with no graded file, so
  none is a verdict on a finished answer; but the paired control fails each
  (168_b and 192 on the wall, 168_c and 173 on the wall, 190 on a wrong
  result). Across the five DERISKED T2 readings on the board (V141, V142,
  V142-W8, V152, T2NN-V152) 190_autograd_mlp passes in 4, 168_b in 3, 192
  in 2, 173 in 1 (W8, four times the wall) and 168_c in none.
- **Model fail on a finished answer: 0.** Every fail was cut before an
  answer existed.

Root cause, one chain: on these units DeepSeek-V4.1-Flash-1214-DERISKED
spends whole 8,192-token replies in thinking before its first write (the
control's 168 units: 6 to 13 such replies each); omp throws each one away,
asks again, and ends the unit at the fourth (counted per prompt). Nine of the
12 (all six 168, 175, 190, 192) made at most one tool call, a look at the
fixture, before four empty capped replies in a row.

## The 14 length-stop units

| Outcome | Units | Count |
|---|---|---|
| Passed anyway: the graded file was written and tested before the give-up | 163_bigint_divmod_a (written turn 5, checked turns 8 and 10 "all ok", timed turn 11; gave up at turn 12), 163_bigint_divmod_e (sample diff OK at turn 17, timed 18 and 19, a check at 20; gave up at turn 21); both on the counting bug | **2** |
| Failed, and the give-up is what cost it (the control passes) | 168_linearizability_kv_a, _d, _e, _f, 175_crdt_orset_rga, 176_intermittent_500s_a, 195_riscv_insn_budget (195 on the counting bug) | **7** |
| Failed, the give-up ended it, the control fails it too | 168_linearizability_kv_b, _c, 173_taskgroup_cancel (on the counting bug), 190_autograd_mlp, 192_pike_regex | **5** |

So the arm's whole −6 against the control is in the length-stop units: 7 of
its 7 losses are units omp ended on the give-up, and its 1 gain
(183_heston_little_trap) is a unit that ran on (turn 35, own stop, 2,932 s;
4 capped replies, the fourth carrying a tool call, which reset the count).

## Flips against DS1214D-T2-H11-CACHE-V152

| Unit | Control (T2, our runner) | This arm (omp) |
|---|---|---|
| 168_linearizability_kv_a | pass at the wall, turn 29 | fail: give-up at turn 5, no file |
| 168_linearizability_kv_d | pass at the wall, turn 41 | fail: give-up at turn 5, no file |
| 168_linearizability_kv_e | pass at the wall, turn 38 | fail: give-up at turn 5, no file |
| 168_linearizability_kv_f | pass, turn 60, 2,898 s | fail: give-up at turn 5, no file |
| 175_crdt_orset_rga | pass, turn 25, 2,053 s | fail: give-up at turn 5, no file |
| 176_intermittent_500s_a | pass, turn 38, 2,661 s | fail: give-up at turn 9, fixture unchanged |
| 195_riscv_insn_budget | pass, turn 31, 3,513 s | fail: give-up at turn 11, no file |
| 183_heston_little_trap | fail at the wall, no `heston.py` | **pass**, own stop at turn 35, 2,932 s |

1 gained, 7 lost (one-sided exact sign test p 0.035). Under the flip rule
against V152 and V141 (61 passed by both, 2 failed by both): 0 gained, 4 lost
(168_linearizability_kv_f, 175, 176, 195), p 0.062, not separated from noise.
Against DS1214D-T2NN-H11-CACHE-V152: 2 gained (122_gemm_blocked_c, _e), 6
lost. All 12 fails here also fail in Q4-XH-OMP, there too on omp's
length-stop recovery.

## The passes

59 of 59 validator lines are success lines (`OK ...`). 57 passes ended on
omp's own stop (exit 0; every own stop in the arm passed), 2 on the give-up
(above). No pass ended at a wall or turn limit; the most turns used were 54
of 60 (163_bigint_divmod_f). 0 overturned.

## Systemic notes

- 86 of 771 replies ran to the cap (11.2%; the control: 140 of 1,121,
  12.5%): 78 empty (no text, no call), 8 carrying a tool call, 0 with text
  only; the cap was never exceeded. 56 of the 78 empty ones are in the 14
  give-up units.
- The arm used 11.0 agent-hours against the control's 20.0, and 771 turns
  against 1,121: the units omp ended early are the long ones in the control.
- Fix or setting, per issue: (1) the give-up itself: no omp setting changes
  it; the cap arm `XH_OMP_DS1214D_C32` is the configured accommodation and is
  running. (2) The per-prompt counting: an omp bug; the README, the arm text
  and HARNESS_NOTES now state the real rule; an upstream report is owed and
  needs Max. (3) Nothing in the serving, the seal or the relay contributed.
