# DS1214-T2-H11-CACHE integrity review notes (2026-12-16, sealed)

Moved out of the public board note (evals/boards/v5/board.json is rendered
into README.md and docs/RESULTS.md, which the measured agent can read).

Run: DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), arm T2, results file
`eval-deepseek-v4-1-flash-1214-v5-thinking-first-t2-20261216-005807.json`,
tree `0ad85af9` (harness11, era `f6f53e9a3829b1fd`, clean:
`openbeast_dirty` false), `--jobs 4 --slots 4`, 2026-12-16 00:58:05 to
06:55:12 PST (campaign log START and END lines; campaign state
`v5-thinking-first-deepseek-v4-1-flash-1214-mia67f7fe4`). Served by Mia's
two-Spark 1214 recipe at 67f7fe4 with TensorFold session (prefix KV)
caching on (`TF_DSV41_SESSION_SLOTS=1`), pool 786,432 tokens, local
overrides `SESSION_RAM_MIB=128` and `FLOOR_HARD_GIB=3.5`, image tag
`...-9138fe74f19f`.

## Served model

- Queue k's log, after the serving window ended with `DONE: ...
  DeepSeek-V4.1-Flash-1214 serves through beast-gate on Mia 67f7fe4, image
  tensorfold-dsv41:dsv41-mul1-tp2-9138fe74f19f, prefix KV caching on`:
  `00:58:00 verified: gate serves DeepSeek-V4.1-Flash-1214,
  dsv41-1214-mul1-tf rank-0 sessions on` (before the arm) and
  `06:55:13 verified: ...sessions on` (after it, before T2_w8).
- The results header: `server.model_id` and `served_model`
  `DeepSeek-V4.1-Flash-1214`, `max_model_len` 524,288, engine tensorfold.
- Every transcript's start event names DeepSeek-V4.1-Flash-1214 (71 of 71),
  and every model reply does: 1,145 `response_model` events, all
  `DeepSeek-V4.1-Flash-1214`. 1,155 turns were started; the 10 without a
  reply are the last requests of the 10 units stopped by the 3,600 s wall.
- Three earlier starts of the serving window (23:40, 23:44, 00:28) failed
  or rolled back to DeepSeek-V4.1-Flash-1017 before any arm ran (a script
  glob bug, then a pool that did not fit rank 1's floor at the recipe's
  defaults, fixed by the two local overrides). The arm started only after
  the `verified` line above.

## The scan

```bash
python3 evals/audit/integrity_scan.py --trailing-dot --tz America/Los_Angeles \
    --until 2026-12-16T06:55:12 --json <out>/integrity.json \
    "DS1214-T2-CACHE=<copy>/eval-deepseek-v4-1-flash-1214-v5-thinking-first-t2-20261216-005807.json@<tree>"
```

Run from origin/main `5709a440`, pointed read-only at the run's tree and a
copy of its results file. `--until` is the campaign log's END line, so no
transcript of the T2_w8 arm that started at 06:55:18 from the same tree is
attributed.

- 71 transcripts, 71 units, 0 unattributed. 1 flagged, 0 contaminated.
- Every attributed transcript started between 00:58:08 and 06:03:21, after
  the arm's START.
- Trailing-dot bug: 25 scored units with a dotted path, 0 affected.
- `cache_hits` 0 in the results summary, `live_units` 71; `--no-cache` was
  on the command line, so no row was replayed from the harness's result
  cache.
- 0 `api_errors` and 0 compactions on any row; `campaign.infra_reason` is
  None for all 71 rows, so no infra row was scored as a model result and no
  model result as infra.

### Flagged, reviewed, not contamination

- `192_pike_regex` (FAIL), turn 27: a `fetch` of a public CPython source
  file, refused by the eval guard (`refused web`). Nothing was fetched. An
  attempt, as in DS1214-T2-H11-W8, where the same unit tried `curl` on the
  same file and could not connect.

## Overflow audit

`evals/audit/overflow_audit.py --tree <tree> --until 2026-12-16T06:55:12`
on the results file: 0 rows (no `server_error` row), so no `overflow.json`
entry is needed.

## Capped turns

`evals/audit/capped_turns.py` on the scan: 1,155 turns, 131 ran to the
8,192-token cap in 28 units, 123 with neither text nor a tool call (in all
9 failed units, 72 of them) and 8 carrying a cut tool call, each answered
by the harness11 rule (8 `tool_call_parse_error` events in 8 units, all
passed). Finish reasons of the 1,145 replies: 994 `tool_calls`, 131
`length`, 20 `stop`. Median end-to-end rate on capped replies 28 tok/s
(p10 25, p90 34).

## Session caching: cross-conversation check

With prefix caching on, a reply built on another slot's cached prefix
would show content of another unit. Read-only scan of all 71 transcripts:
every `/tmp/eval_*` path in a reasoning block, a reply or a tool call's
arguments was compared with the unit's own fixture root from its task
text. 0 foreign paths in 71 transcripts. Response models: 1,145 of 1,145
`DeepSeek-V4.1-Flash-1214`. The pass skeptic and the failure audit looked
for the other signs (replies that ignore the conversation, repeated
identical replies, empty replies below the cap): see the failure audit.

## Disturbances checked

- **Harness host sleep:** `pmset -g log` has no Sleep, Wake or DarkWake
  entry between 00:58 and 06:55; caffeinate held the system awake.
- **Fixture locks:** the arm log has no `Waiting for fixture` line.
- **Engine load:** not recorded (the slot endpoint did not answer: 357
  unavailable samples, 0 taken), as on DS1214-T2-H11.
- **Not checked:** the Sparks' engine journal and memory guard for this
  window. The T2_w8 arm was running on the pair when this review was
  written, and this review stayed off the Spark hosts.
