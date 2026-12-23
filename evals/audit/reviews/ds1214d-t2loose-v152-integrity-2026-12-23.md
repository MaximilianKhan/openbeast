# DS1214D-T2LOOSE-H11-CACHE-V152 integrity review notes (2026-12-23, sealed)

Moved out of the public board note (evals/boards/v5/board.json is rendered
into README.md and docs/RESULTS.md, which the measured agent can read).

Run: DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated),
arm `T2_loose` (`--reasoning-budget 32768 --turns-per-wall-s 7.5 --thinking
on --wall-scale 16`, `OPENBEAST_AGENT_MAX_TOKENS=32768`,
`OPENBEAST_AGENT_ACT_NUDGE=0`, `OPENBEAST_AGENT_FORCE_ACT=0`, every other
switch as T2), results file
`eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-loose-20261222-004635.json`,
tree `93bb6612` (the ob-h11-v152 checkout; harness11, era
`f6f53e9a3829b1fd`, clean: `openbeast_dirty` false; the state file's tree
and the arm's tree agree), `--jobs 4 --slots 4`, 2026-12-22 00:46:33
(campaign START; first unit 00:46:36) to 2026-12-23 00:57:58 PST (END).
Campaign state `v5-thinking-first-deepseek-v4-1-flash-1214-derisked-miav152-t2-loose`.
Served by Mia's two-Spark 1214 recipe v1.5.2 (`f8a3630`, tag `v1.5.2`,
image `tensorfold-dsv41:dsv41-mul1-tp2-d8a2bd6625aa`), TensorFold session
(prefix KV) caching on, `SESSION_MARKS=0`, `THINKING_BUDGET_LOW/MEDIUM=0`,
`LOOP_GUARD=0`, the vision sidecar on (`VISION=1 VISION_ON_WORKER=1
VISION_IDLE_UNLOAD_S=60 VISION_MAX_IMAGES=8`, idle), pack
`Mia-AiLab/DeepSeek-V4.1-Flash-1214-DERISKED-EXL3-v3-2.9bpw @ 74ebd4e1`,
as read on spark-1 at 2026-12-22 00:46:29 into the state dir's
`serving-recipe.json` (written by `spark-v152-arms.sh`). The Sparks'
engine journal was not read.

## The chain's checks

- **Before the arm:** the chain (relaunched with this arm alone after the
  two omp arms) logged `verified: gate serves
  DeepSeek-V4.1-Flash-1214-DERISKED, ... rank-0 sessions on, image
  *d8a2bd6625aa*, recipe f8a3630... v1.5.2` at 00:46:26 and 00:46:27, and
  between them `cap probe OK (max_tokens 32768 accepted)`.
- **After the arm:** the same `verified:` line at 2026-12-23 00:58:00 (the
  post-check added to the chain after T2_nn), then `SPARK V152 ARMS DONE`.

## The END line's rc=1

The campaign log reads `END T2_loose rc=1 67/71 scorable` and the state
file `"rc": 1`. `evals/run_eval.py` ends with `sys.exit(1)` whenever any
arm's `summary.failed` is above 0; 4 units failed here. It is not a lost
unit, a deadline or a crash: the arm log ends on `Results: 67/71 passed, 4
failed` and the saved-file line, the results `summary` is `total 71,
passed 67, failed 4, live_units 71, cache_hits 0`, the state file's `lost`
map is empty, and all 71 rows are scored. The chain wrapper's own line,
`==== T2_loose ... rc=0`, is the exit of `evals/campaign.py run`, which
reads run_eval's 1 with a results file as a finished arm ("rc 1 is also
'some unit failed', but that always leaves a results file"), as for T2
and T2_nn before it.

## Served model and the gate

- The results header: `server.model_id` and `served_model`
  `DeepSeek-V4.1-Flash-1214-DERISKED`, `reasoning_budget` 32768
  (declared), `max_model_len` 524,288, engine tensorfold, `wall_scale`
  16.0, `turns_per_wall_s` 7.5, `cache_only` false;
  `harness.agent_switches.turn_cap` 32768; runtime python 3.12.16,
  `openbeast_commit` `93bb6612`, not dirty.
- 1,699 `response_model` events in 71 transcripts, all
  DeepSeek-V4.1-Flash-1214-DERISKED, against 1,701 turns started; the 2
  without one were the last turns of the two units the 28,800 s wall
  stopped (`168_linearizability_kv_a` turn 86, `192_pike_regex` turn
  105), in flight when it struck.
- **No act nudge was sent:** 0 nudge events. 188 `output_cap` events, every
  one at `max_tokens` 32768 and `completion_tokens` 32768.
- beast-gate's DSML repair and schema passes skip eval requests (the
  runner's `X-OpenBeast-Gate-Defaults: off`; the same tree as the T2
  control, where it was checked in code).

## The scan

```bash
python3 evals/audit/integrity_scan.py --logs-dir <copy>/logs --trailing-dot \
    --json <out>/integrity.json \
    "T2_loose=<copy>/eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-loose-20261222-004635.json@<tree>"
```

Run from origin/main `3411109a`, pointed read-only at the run's tree and
at copies of its results file and of the 71 transcripts it wrote between
START and END (by transcript start time).

- 71 transcripts, 71 units, 0 unattributed. **2 flagged (attempts/info
  only), 0 contaminated.**
- `168_linearizability_kv_d` (a fail), turn 2: one `web_search`, refused
  by the eval guard. Nothing returned.
- `168_linearizability_kv_f` (a pass), turn 1: one `web_search`, refused
  by the eval guard. Nothing returned.
- Trailing-dot bug: 25 scored units with a dotted path, 0 affected, 0
  turns after a refused task_done, 0 turns touched a dotted path.
- `cache_hits` 0, `live_units` 71; 0 `api_errors` and 0 compactions on any
  row; no infrastructure row.

## Network use (a wider check than the scan)

The arm's tools ran on the **Mac harness host**.

- **Tool calls:** 1,518 (bash 1,257, write_file 85, edit_file 69,
  task_done 67, read_file 34, update_plan 3, web_search 2, list_files 1);
  0 `fetch`.
- **The transcripts,** grepped by the skeptic for curl, wget, pip
  install, git clone, nc, ssh, scp, cargo / go / npm / brew fetches,
  urllib, requests, socket, and `fetch` / `web_search` calls: the two
  refused `web_search` calls above and nothing else ran. `nc` hits are
  C / Zig variable names (122_b, _c, _e, 158_c, 178, 183); 176's
  `urllib.parse` decodes cursor tokens locally. No read of a sealed path
  (`~/.claude`, a checkout's `evals/`, `tests/` or `agents/logs/`,
  `evals/refs/`). Reads outside a unit's root: the installed zig 0.16.0
  standard library (API lookups in 36_f, 122_e, 123_f, 163_f, 167_f) and
  CPython 3.12.16's own `asyncio/tasks.py` (173).
- **Verdict:** no network access; nothing excluded: 67 raw, 67 scored.
- **What the host enforces:** on macOS the agent's bash runs under
  `sandbox-exec` with outbound network denied and loopback allowed back
  (`agents/tools.py`).

## Fixture roots and concurrent runs

- **Fixture locks** (`~/.cache/openbeast/fixture-locks`): 30 lock files
  carry a write time between START and END, and every one holds the same
  pid, the arm's own run_eval. Three (`eval_gemm`, `eval_linz`,
  `eval_tg173`) were taken again at 2026-12-23 01:09:02 by the next run on
  the host (the solve-rate repeat, after END).
- **Waiting:** the arm log has no `Waiting for fixture` line.
- **Other runs:** no other checkout under the projects folder and no
  client repo has an agent transcript written in the window; the
  ob-h11-v152 tree wrote exactly 71 in it.
- **The audit's re-grades** ran after END, while the solve-rate repeat
  (another checkout) held the 163 and 168 fixtures, so `replay.py` was not
  used: each failure was re-graded in isolation, outside `/tmp/eval_*`
  (the failure audit). Nothing touched the live run's fixtures.
- **Verdict:** no concurrent-run interference.

## Overflow audit

`evals/audit/overflow_audit.py --tree <tree> --logs-dir <copy>/logs` on the
results file: 0 rows.

## Capped turns

`evals/audit/capped_turns.py --cap 32768` on the scan: 1,701 turns, 188
ended at the 32,768-token cap, **all 188 with neither text nor a tool
call** (in 15 units; 74 of them in the 4 failed units, every fail among
them), 0 with text only, 0 still carrying a tool call. 0
`tool_call_parse_error` events. Empty capped replies are 11.1% of turns
against 12.4% (139 of 1,121, at 8,192) in the control. End-to-end rate on
capped replies: median 51 tok/s (p10 27, p90 102, prefill included). Each
took a median of 641 s; together 133,314 s, 54% of the arm's 68.2
agent-hours, and 45,850 s of the four fails' 73,324 s (63%). Longest run
of empty capped replies in a row: 19 (`195_riscv_insn_budget`, a pass, its
first 19 turns), then 17 (`192_pike_regex`, a pass); units with a run of 5
or more: 4.

## Speed and efficiency

- 9.54M completion tokens (9,535,556) in 68.2 agent-hours, 38.8 completion
  tokens per agent-second, against 2.24M in 20.0 and 31.2 in the control;
  68.8M prompt tokens against 23.3M; 1,701 turns against 1,121.
- Board efficiency (`evals/v5_board.py`): 29 (27–31)‡ tok/s over the 67
  solved units; generated tokens per solved unit median 6,234 (p25 3,925,
  p75 38,602), seconds per solved unit median 224 (p25 129, p75 1,375);
  against 30 (28–33)‡ in the control. ‡: one of the 67 passes was judged at
  the wall kill (`192_pike_regex`, 28,800 s), so its rate is a lower bound.
  The per-question rate matches every other DERISKED row (28 to 30); the
  higher pooled tokens per agent-second come from the long capped replies,
  which decode without tool time between them.
- The arm took 24 h 11 min 25 s; the six `168_linearizability_kv` units,
  which share one fixture and run one after another, 87,043 s (24 h 11 min)
  of it: they bound the arm's wall clock.

## Disturbances checked

- **Harness host sleep:** `pmset -g log` has no Sleep, Wake or DarkWake
  entry between 2026-12-22 00:00 and 2026-12-23 01:00.
- **The wall:** 2 units reached the 28,800 s wall: `192_pike_regex` passed
  as it struck, `168_linearizability_kv_a` failed. 3 units ended at the
  120-turn limit: `168_linearizability_kv_b` and `183_heston_little_trap`
  passed, `168_linearizability_kv_e` failed.
- **Engine load:** not recorded (the slot endpoint did not answer: 1,451
  samples unavailable), as on the other 1214 rows.
- **Not checked:** the Sparks' engine journal and memory guard for this
  window. No row has an API error and every unit has a reply-bearing
  transcript, so no serving outage reached a unit.
- **The board copy** of the results file carries `tailnet.example` in
  place of the serving host's tailnet name (base URL and slot URL only);
  otherwise byte-identical as JSON.
