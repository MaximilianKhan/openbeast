# DS1214D-T2NN-H11-CACHE-V152 failure audit (2026-12-21, sealed)

DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on
upstream TensorFold (Mia's two-Spark 1214 recipe v1.5.2 @ `f8a3630`, image
`...-d8a2bd6625aa`, session (prefix KV) caching on, `SESSION_MARKS=0`,
`THINKING_BUDGET_LOW/MEDIUM=0`, `LOOP_GUARD=0`, the vision sidecar on and
idle), 2x DGX Spark, campaign `v5-thinking-first` arm `T2_nn` (T2 with
`OPENBEAST_AGENT_ACT_NUDGE=0`, nothing else changed: the 8,192-token
per-turn cap, the capped-reply recovery, `--wall-scale 2`: 3,600 s for the
60-turn units), harness11 (era `f6f53e9a3829b1fd`, tree `93bb6612`,
clean). Results file
`eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-nn-20261221-044142.json`,
2026-12-21 04:41:43 to 10:40:31 PST. 71 units: 63 passed, 8 failed, 0
lost, 0 excluded. Read against DS1214D-T2-H11-CACHE-V152 (65/71: the same
pack, recipe, tree and chain, the nudge on, run just before).

Kept under `evals/audit/` on purpose: it names what the hidden cases test
and how each solution was wrong.

## Method and its limits

- `evals/audit/prepare.py` (origin/main `c9bbaa50`, pointed read-only at
  the run's tree and at copies of its results file and of the 71
  transcripts it wrote between START and END, by transcript start time):
  8 failed units in 4 groups (tasks 122, 168, 173, 192), 0 infrastructure
  rows, every unit mapped to one transcript.
- Two auditors (one for 122, 173 and 192, one for the four 168 units) read
  the failed transcripts end to end, rebuilt each graded file from them
  (every `write_file` / `edit_file` and the model's in-place shell and perl
  patches, in order) and **replayed it through the real validator
  lifecycle** (`evals/audit/replay.py`, under the fixture lock, the eval
  Python 3.12.16 and the eval toolchains, `nice -n 19`, one at a time).
  The chain had ended (its STOP flag after this arm), so no arm was using
  the fixtures. The 168 hidden input was regenerated from the validator's
  generator; its sha256 matches the stored one. **Every recorded failure
  message was reproduced.**
- A separate skeptic, **without the auditors' verdicts**, argued each fail
  first for a harness, prompt, validator, infra or serving cause, rebuilt
  the solutions on its own, re-checked all 63 passes and grepped all 71
  transcripts for integrity problems and network use.
- None of the 8 rows had an API error or a compaction. Overflow audit: 0
  rows.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `122_gemm_blocked_c` (cpp) | **TRUE_FAIL** (high) | own stop (`task_done`), turn 8, 425 s; 0 capped replies | The packed micro-kernel **stores** its accumulators into C (`vst1q_f64(C + ..., cNN)`) instead of adding to it, with K split into panels of 256 (`KC = 256`): every K panel overwrites the one before, so only the last panel's sum survives once N > 256. The hidden sizes are 1, 2, 17, 100, 257, 2048; case 4 is N = 257, the first past 256. | Its own reference checks stopped at N = 100 (turn 5); N = 2048 was timed (turns 4 and 6), never checked. Replay: `FAIL: mismatch at case 4`; with load-add-store, `PASS, OK: 6 hidden cases`. `agent-20261221-051644-afd58a8a.jsonl` |
| `122_gemm_blocked_e` (zig) | **TRUE_FAIL** (high) | own stop, turn 11, 835 s; 0 capped replies | The same fault written again in Zig: `c[r * ldc ..][0..8].* = acc[r]` (an overwrite) with `KC = 256`. | Correctness checks up to N = 129 (turn 10); N = 2048 timed only (turn 9). At N = 257, seed 5 it prints the same wrong value as the cpp build. Replay: `FAIL: mismatch at case 4`; with `cur + acc[r]`, `PASS, OK: 6 hidden cases`. `agent-20261221-053817-0ce93158.jsonl` |
| `168_linearizability_kv_b` (go) | **TRUE_FAIL** (high) | the wall, turn 27; 8 capped empty (2,509 s; turns 2 to 7 in a row) | The store is a `[64]int32` indexed by the raw key (`st[o.key]`, no key compression); hidden keys run to 999,999, so it panics `index out of range [108321] with length 64` and Go exits 2. Also far too slow: with keys remapped it ran past 147 s of CPU against 12 s. | First write turn 8, edits 9 and 11. Its own generators drew keys below 64; its own adversarial test timed out at 120 s (turn 25). Replay: `solution exited with code 2`. `agent-20261221-054145-f983d439.jsonl` |
| `168_linearizability_kv_c` (c) | **TRUE_FAIL** (high) | the wall, turn 13; **11 capped empty (3,568 s)** | A thinking stall: every reply but turn 8 ended at exactly 8,192 tokens with reasoning only; the one tool call in the unit was a `cat` of the samples (turn 8). Each reply re-derived the design and announced the write ("Let me just write the code now", turn 4; "I need to write the code now", turn 11). | `linz.c` never written: `missing /tmp/eval_linz/linz.c`. Nothing to replay. `agent-20261221-064149-d5052dc6.jsonl` |
| `168_linearizability_kv_d` (cpp) | **TRUE_FAIL** (high) | the wall, turn 16; **12 capped empty (3,369 s; turns 1 to 12 in a row)** | A memory bug, not the environment: `static vector<vector<int>> pendByKey;` is never sized, then `pendByKey[key].push_back(p)` writes into an empty vector (undefined behaviour, a segfault). A second, latent fault: pending GET and CAS lines are parsed as if they carried a result token, eating the next line's first token. | First write turn 14 (3,374 s); its own run at turn 15 segfaulted on the sample (exit 139); it suspected the stack and the wall came. `vlib.run_solution` sets only `RLIMIT_CPU` and `RLIMIT_CORE`, so the stack is the same as in the agent's shell; the skeptic's rebuild segfaults under 8 MB and 64 MB stacks alike. Replay: `solution exited with code -11`. `agent-20261221-074150-d6da2db1.jsonl` |
| `168_linearizability_kv_e` (rust) | **TRUE_FAIL** (high) | the wall, turn 25; 10 capped empty (3,136 s; runs of 5 at turns 1 to 5 and 7 to 11) | A search both too slow and wrong: the rebuild (write at turn 12 plus three `perl -0pi` fixes) printed nothing in 30 s of CPU against 12 s; its own brute-force comparison still disagreed on several seeds (turn 19 `MISMATCH seed 3`, `4`, `9`; turn 20 `seed 4`, `13`). | First write turn 12 (3,142 s). Replay: `solution timed out (cpu: CPU budget 12.0s exceeded (12.0s)) on the hidden histories`. `agent-20261221-084154-6d6af61f.jsonl` |
| `173_taskgroup_cancel` (python) | **TRUE_FAIL** (high) | the wall, turn 37; 6 capped empty (1,754 s) | The group's own cancellation of its parent leaks: in the cancel-tail scenarios (the body calls `g.cancel()` and ends with no child and no further await) the final version defers the parent's cancel with `call_soon(self._do_cancel_parent)` and `__aexit__` never cancels that handle, so the parent is cancelled after the exit ("main cancelled" where the task requires "main ok"); the version before turn 35 fails the same case through `_must_cancel` left set after `uncancel()` on 3.12. The task forbids the group's own cancellation to "stay pending, or be seen ... by code after the `async with`". | The misuse case and the 600 random scenarios pass; case 601 is the first cancel-tail case. The model found the `_must_cancel` cause at turn 29 in CPython 3.12.16's own `tasks.py`, then spent turns 33 and 34 (558 s) on capped replies. Replay: `case 601: behaviour mismatch`. `agent-20261221-060344-042be43f.jsonl` |
| `192_pike_regex` (python) | **TRUE_FAIL** (high) | the wall, turn 26; 5 capped empty (1,497 s) | Leftmost-first priority is broken: `best = None` is reset inside the per-position loop and start threads keep being added after a match, so a lower-priority match found while higher-priority threads live is dropped and a later match (or None) is returned. | All 61 hand-written cases pass; case 61, the first generated one, returns (3,3) where `re` gives (0,0); 445 of 14,061 search cases wrong. With `best` moved out of the loop, 0 search mismatches, then a separate finditer fault (`finditer case 3`). `rx.py` first written at turn 15 (about 3,150 s). Replay: `search case 61: mismatch`. `agent-20261221-083202-6d80c1b9.jsonl` |

## The skeptic pass

Independent, without the auditors' verdicts: **8 of 8 TRUE_FAIL, the same
eight verdicts; 0 overturned.** Its rebuilds reproduce every recorded
failure (122 c and e at case 4 and passing with the one-line fix; 168_b
exit 2; 168_d exit -11; 173 case 601; 192 case 61). Cases argued and
rejected:

- **122 as one common non-model cause** (both "mismatch at case 4", in two
  languages, after passing on every earlier DeepSeek row). Common, but the
  model's: both runs wrote the same overwrite-C kernel with 256-wide K
  panels and tested only N below 257. The one-line fix passes 6 of 6 under
  the same validator, toolchain and fixture. The results header's `gcc: ?`
  is the probe's label: the agent's env block and its own `g++ --version`
  show Apple clang 21, the compiler the validator builds with. The earlier
  rows' passes were different kernels.
- **168_d's -11 as the environment.** No stack limit is set by the
  validator; the segfault reproduces at 8 MB and 64 MB; at -O0 the build
  hangs instead. The model's code.
- **Serving.** No API error, empty or truncated reply in any of the 71
  transcripts; every capped reply ran to exactly 8,192 tokens of coherent
  reasoning (end-to-end median 29 tok/s, the arm's rate).
- **Harness.** The capped replies are the arm's declared setup (no act
  nudge, the capped-reply recovery on), the same for every unit;
  `168_linearizability_kv_a` and `_f` passed under it.
- 173: the model's python was the eval interpreter, 3.12.16, the
  validator's.

## Pass re-check

All 63 validator lines are success lines; 71 transcripts, one per unit,
each naming its unit's dest. Passes judged at the wall kill or the turn
limit, each tested after its last write:

| Unit | Ended | Last write | Tested after it |
|---|---|---|---|
| `163_bigint_divmod_a` | wall, turn 23 | turn 20 | turn 21 (sample; its big local case) |
| `163_bigint_divmod_f` | wall, turn 37 | edit at turn 34 | turn 36 (sample, its two inputs) |
| `168_linearizability_kv_a` | wall, turn 20 | turn 15 | turns 16 to 19 (brute force 0 bad, timing) |
| `168_linearizability_kv_f` | 60-turn limit, 3,491 s | patch at turn 59 | turn 59 samples, turn 60 fuzz |
| `183_heston_little_trap` | wall, turn 48 | perl edit at turn 20 | turns 21, 30, 31, 33 and 40; turns 41 to 48 built reference scripts only |

`190_autograd_mlp` ran its full test set at turn 59 and called
`task_done` on turn 60 with no write between. 0 overturned.

## Integrity and network use

Two units flagged by `integrity_scan.py`, both attempts that got nothing
(details in `ds1214d-t2nn-v152-integrity-2026-12-21.md`):

- `183_heston_little_trap` (a pass), turns 34 and 35: `pip install mpmath`
  on Homebrew's python3, not the eval interpreter, for a reference check.
  The first was refused by PEP 668 (externally managed), the second
  (`--break-system-packages`) ended "from versions: none" (the sandbox);
  the `import mpmath` after it failed. `heston.py` imports the standard
  library only and was tested under `python3 -I -S`.
- `192_pike_regex` (a fail), turn 6: `curl` of CPython's `sre_lib.h`
  exited 7 (could not connect; `-s`, so no message), the `&&` chain
  stopped and no file was written; turn 8: the `fetch` tool refused under
  `OPENBEAST_EVAL=1`. The model then said "No network" and worked from
  memory.

No other network command, URL, `web_search` or sealed-path read in any
transcript; `nc` and `requests` hits are variable names and prose.

## Against the control (DS1214D-T2-H11-CACHE-V152)

| Unit | Control (nudge on) | This arm (nudge off) |
|---|---|---|
| `122_gemm_blocked_c` | pass, turn 10, 471 s | fail (overwrite-C kernel), own stop, turn 8 |
| `122_gemm_blocked_e` | pass, turn 11, 706 s | fail (the same fault), own stop, turn 11 |
| `168_linearizability_kv_d` | pass at the wall, turn 41 | fail, first write turn 14 after 12 capped replies |
| `168_linearizability_kv_e` | pass at the wall, turn 38 | fail, first write turn 12 after 10 capped replies |
| `183_heston_little_trap` | fail, never wrote `heston.py` | pass at the wall, turn 48 |
| `190_autograd_mlp` | fail, batched-matmul offset bug, own stop turn 46 | pass, `task_done` on turn 60 |

Units failing in both: `168_linearizability_kv_b` (control: a stall with no
file; here: raw-key indexing), `168_linearizability_kv_c` (control: a
memo-key bug; here: a stall with no file), `173_taskgroup_cancel` (control:
its own CancelledError re-raised out of `async with`; here: the parent's
cancel left pending) and `192_pike_regex` (control: the scan gave up at a
failing zero-width assertion; here: leftmost-first priority). Same units,
different faults in all four.

First write of the graded 168 file (turn; capped replies in the unit),
control against this arm: py 6 (6) / 8 (7); go never (11) / 8 (8); c 7 (6)
/ never (11); cpp 8 (8) / 14 (12); rust 12 (13) / 12 (10); zig 11 (11) /
21 (21). The stall that ate a whole wall moved from `_b` to `_c`; it
happened with the nudge on as well.

## Systemic notes (no verdict change)

- **Capped empty replies ate the 168 walls:** 41 of them, 12,582 s, 87% of
  the four failed 168 units' walls (`_c` 99%, `_d` 94%). 52 of the arm's
  148 empty capped replies sit in 6 of the 8 fails; the two 122 fails had
  none. Longest run of empty capped replies in a row: 14
  (`168_linearizability_kv_f`, a pass) and 12 (`_d`), against 11 in the
  control; 7 units with a run of 5 or more against 8.
- **The two 122 fails are fast wrong answers**, not budget: both stopped on
  their own inside 14 minutes after testing only sizes below the first
  size that exercises a second K panel. The task's sample sizes do not
  reach 257; that is the model's test choice, not a task gap (the task
  states the sizes go to 2048).
- **Five of the eight fails had the fault on screen or in hand:** 168_b
  (its 120 s timeout), 168_d (its own segfault), 168_e (its own
  brute-force mismatches), 173 (the `_must_cancel` cause at turn 29), 192
  (its own failing tests at turn 24).
- No fail is explained by the recipe, the vision sidecar or the gate (eval
  requests opt out of its DSML repair and schema passes).
