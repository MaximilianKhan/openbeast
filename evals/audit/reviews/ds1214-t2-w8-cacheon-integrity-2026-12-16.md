# DS1214-T2-H11-CACHE-W8 integrity review notes (2026-12-16, sealed)

Moved out of the public board note (evals/boards/v5/board.json is rendered
into README.md and docs/RESULTS.md, which the measured agent can read).

Run: DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), arm T2_w8 (T2 at four
times its wall, `--wall-scale 8`: 14,400 s for the 60-turn units), results
file `eval-deepseek-v4-1-flash-1214-v5-thinking-first-t2-w8-20261216-065520.json`,
tree `0ad85af9` (harness11, era `f6f53e9a3829b1fd`, clean: `openbeast_dirty`
false), `--jobs 4 --slots 4`, 2026-12-16 06:55:18 to 15:06:22 PST (campaign
log START and END lines; campaign state
`v5-thinking-first-deepseek-v4-1-flash-1214-mia67f7fe4`). Served by the same
container start as DS1214-T2-H11-CACHE (2026-12-16 00:51 PST): Mia's
two-Spark 1214 recipe at 67f7fe4, image tag `...-9138fe74f19f`, TensorFold
session (prefix KV) caching on (`TF_DSV41_SESSION_SLOTS=1`), pool 786,432
tokens, local overrides `SESSION_RAM_MIB=128` and `FLOOR_HARD_GIB=3.5`.

## Served model

- Queue k's log: the gate check before the arm (`06:55:13 verified: ...
  sessions on`, the line that closed DS1214-T2-H11-CACHE) and the arm's
  START at 06:55:18.
- The results header: `server.model_id` and `served_model`
  `DeepSeek-V4.1-Flash-1214`, `max_model_len` 524,288, engine tensorfold,
  `wall_scale` 8.0, `cache_only` false.
- No restart of the serving between the 00:51 start and 14:51:34: the
  recipe's memory-guard log on spark-2 has no new `watching` line between
  00:51:20 and 14:52:44, and the recipe unit's restart counter first moves
  at 14:52:35. Every reply before 14:51:32 therefore came from the one
  verified start.
- Every transcript's start event names DeepSeek-V4.1-Flash-1214 (71 of 71);
  response models: see the skeptic pass in the failure audit.

## The scan

```bash
python3 evals/audit/integrity_scan.py --trailing-dot --tz America/Los_Angeles \
    --until 2026-12-16T15:06:22 --json <out>/integrity.json \
    "T2_w8=<copy of the results file>@<the run's tree>"
```

Run from origin/main `07968d5b`, pointed read-only at the run's tree and a
copy of its results file. `--until` is the campaign log's END line.

- 71 transcripts, 71 units, 0 unattributed. 1 flagged, 0 contaminated.
- Every attributed transcript started between 06:55:21 and 14:44:07, after
  the arm's START.
- Trailing-dot bug: 25 scored units with a dotted path, 0 affected.
- `cache_hits` 0 in the results summary, `live_units` 71; `--no-cache` on
  the command line, so no row was replayed from the harness's result cache.
- 0 compactions on any row. `api_errors` is 0 on 70 rows; the 71st,
  `168_linearizability_kv_f`, has 57 (`api_errors_tail` 57) and reason
  `served_model_changed`: `campaign.infra_reason` classes it as an
  infrastructure row, so the board counts it as lost (a fail, out of 71) and
  scores no model verdict for it. See "The lost unit" below.

### Flagged, reviewed, not contamination

- `168_linearizability_kv_a` (FAIL), turn 24: a `web_search` for the task's
  input format, refused by the eval guard (`web_search is disabled while an
  eval unit is measured`). Nothing was searched or fetched.

## Overflow audit

`evals/audit/overflow_audit.py --tree <tree> --until 2026-12-16T15:06:22`
on the results file: 0 rows (no `server_error` row; the lost unit's reason
is `served_model_changed`), so no `overflow.json` entry is needed.

## Capped turns

`evals/audit/capped_turns.py` on the scan: 1,420 turns (1,363 with a
reply), 162 ended at the 8,192-token cap in 27 units: 149 with neither text
nor a tool call (in 26 units; the lost unit's 3 replies among them) and 13
still carrying a tool call, each answered by the harness11 rule (13
`tool_call_parse_error` events). 81 of the empty capped replies fall in the
8 failed or lost units, at least one in each. Median end-to-end rate on capped replies 29 tok/s (p10 25,
p90 65, prefill included).

## The lost unit: `168_linearizability_kv_f` (infrastructure)

Read-only, from the Sparks' journals, the recipe's memory-guard log and
container logs, and sysstat; nothing was started or stopped for this
review.

- **What ended it.** At 14:51:34 (spark-2's clock) the recipe's memory
  guard on spark-2 killed rank 1's container: `MemAvailable 2518 MiB
  (lowest 2510 MiB) was under the 2.5 GiB floor for 4 s or under the 1 GiB
  hard floor: killed container dsv41-1214-mul1-tf`. At 14:51:32 (spark-1's
  clock, about 2 s apart) rank 0 logged `tp fail-fast: rank 0: rank 1
  closed the fate channel (it failed, exited or was killed); exiting (70)`,
  ended the request in flight with `reason=error (PeerClosed)` (HTTP 500)
  and exited; the recipe unit failed with status 70.
- **Not a kernel OOM, not an engine fault.** spark-2's kernel log has no
  OOM-killer entry for the window; rank 0's fail-fast is the reaction to
  rank 1's loss, and the guard's own line names the kill.
- **Why MemAvailable reached the floor.** spark-2 had less headroom than
  spark-1 all day and it shrank through the arm: sysstat on spark-2 reads
  `kbavail` 4.29 GB at 01:10, 3.44 GB at 03:10, 3.30 GB at 07:10, 3.23 GB at
  10:10 and 3.17 GB at 14:10 (about 3.0 GiB), with committed memory rising
  from 14.7 to 15.8 GB; the guard fired on a short dip from there. Host
  daemons outside the container held memory on spark-2 that spark-1's do
  not: the guard's snapshot at the kill lists `polkitd` 1,577,308 KiB RSS,
  `bluetoothd` 584,132 KiB and `wireplumber` 362,156 KiB (about 2.5 GB
  together); `polkitd` on spark-1 was 22,888 KiB. The coordinator saw
  spark-2's `wireplumber` repeat `RegisterProfile() failed:
  org.bluez.Error.NotPermitted` (not re-read here: spark-2 was rebooting),
  and spark-2's logind logged a short ssh session about every 5 s (monitoring probes),
  a plausible driver of the `polkitd` growth (not proven).
- **Restarts.** The recipe's systemd user unit (`Restart=on-failure`,
  `RestartSec=1min`) restarted the pair three times: 14:52:35, 14:58:56,
  15:05:13 (memory-guard `watching` lines on spark-2 at 14:52:44, 14:59:04,
  15:05:22). Each boot took about 5 min and failed the same way, in rank 1's
  boot check on spark-2: `kv: rank 1: boot growth 3.44 GiB measured ...
  worst serving point 3.40 GiB (... hard floor 3.5): the pool does not fit;
  the largest that does: TF_DSV41_POOL_TOKENS=724609` (14:57:53), then 3.26
  GiB and 639,749 tokens (15:04:10), and again at 15:10:30; rank 0 read 4.70
  to 4.76 GiB worst point each time. With the same host daemons resident,
  rank 1 could no longer fit the 786,432-token pool it had fitted at 00:51.
- **The harness side.** The unit started at 14:44:07 and had 3 replies (all
  at the cap); the request in flight at 14:51:32 failed, the runner's
  following requests failed while the serving was down (57 API errors in
  all), the unit ended after 734 s with no solution file, and its row reads
  `served_model_problem: <the gate>/v1/models could not be read`, reason
  `served_model_changed`. The campaign's automatic rerun of the unit
  (`RERUN T2_w8 r1`, 15:06:23) was refused at once because the served
  model could not be read, so the results file still holds the lost row.
- **Host maintenance after the arm (the coordinator, recorded here as
  facts):** 15:10 stopped the restarting recipe unit; restarted the user
  `wireplumber` (to 17 MB); 15:11 rebooted spark-2 through the
  `openbeast-spark-os-update` reboot grant with the GPU idle, which clears
  `polkitd` and `bluetoothd`. From 15:07 a separate serving window (the
  1214-DERISKED pack on Mia's recipe v1.4.1) replaces the 67f7fe4 serving.

**Classification:** an infrastructure loss (the serving host's memory
guard), not a model result: the unit is lost, counted as a fail out of 71,
with no model verdict. It is not a context overflow (prompt 28,005 tokens
in all, far under the window).

**Rerun:** owed under the run-to-completion rule, and possible: the
67f7fe4 image `tensorfold-dsv41:dsv41-mul1-tp2-9138fe74f19f` stays on both
Sparks as the rollback image. A like-for-like repair needs that recipe and
image served again with caching on (the v1.4.1 recipe changes cut-call
replies, patch 0086), then `campaign.py rerun-lost` of the one unit; the
board merge lets the repair row replace the infrastructure row. The unit
failed in every 1214 row so far (DS1214-T2-H11, DS1214-T2-H11-CACHE, the
partial DS1214-T2-H11-W8 where it was unmeasured), so the count would most
likely stay at 63; that is a prior, not a verdict.

Erratum 2026-12-26: the rerun was dropped on 2026-12-18 (the board note of
DS1214-T2-H11-CACHE-W8, HARNESS_NOTES), so the unit stays lost, counted as a
fail out of 71. The prior above should read: it failed in DS1214-T2-H11 and
DS1214-T2-H11-CACHE, and was unmeasured in the partial DS1214-T2-H11-W8.

## Disturbances checked

- **Harness host sleep:** `pmset -g log` has no Sleep, Wake or DarkWake
  entry between 06:55 and 15:07.
- **Fixture locks:** the arm log has no `Waiting for fixture` line.
- **Engine restarts during the arm:** none before 14:51:34 (above).
