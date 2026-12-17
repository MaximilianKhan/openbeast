# DS1214D-T2-H11-CACHE-V142-W8 failure audit (2026-12-17, sealed)

DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on
upstream TensorFold (Mia's two-Spark 1214 recipe v1.4.2 @ `e3eaf5b`, image
`...-61b951c4bf15`, session (prefix KV) caching on), 2x DGX Spark, campaign
`v5-thinking-first` arm T2_w8 (T2 at four times its wall, `--wall-scale 8`:
14,400 s for the 60-turn units; turn limits and the 8,192-token per-turn cap
unchanged), harness11 (era `f6f53e9a3829b1fd`, tree `59d827bb`, clean).
Results file
`eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-w8-20261217-004241.json`,
2026-12-17 00:42:38 to 09:44:09 PST. 71 units: 67 passed, 4 failed, 0 lost.

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

## Method and its limits

- `evals/audit/prepare.py` (origin/main `5b82527b`, pointed at the run's
  tree and copies of its results file and transcripts): 4 failed units in 1
  group (task 168), 0 infrastructure rows, every unit mapped to one
  transcript.
- One auditor read the four failed transcripts and rebuilt each final
  solution from them (every `write_file` / `edit_file` and the model's own
  python heredoc rewrites, applied in order) and built it with the task's
  own build command. The hidden input was regenerated in a scratch dir from
  the generator and cases embedded in the validation script (its sha256
  matches the validator's stored hash). The rebuilt programs were run on
  it, split per history, on 400 small random histories against an
  independent exhaustive checker (which agrees 400 of 400 with the task's
  reference) and on 12 fresh generator seeds at 1,500 to 2,000 ops.
- A separate skeptic, **without the auditor's verdicts**, argued each fail
  first for a harness, prompt, validator or infra cause, rebuilt the four
  solutions on its own, checked the hidden input against the task's stated
  bounds (pending ops at most 45 of 48, keys at most 30 of 64, at most 11 of
  12 in progress), re-checked every pass and grepped every transcript for
  integrity problems and network use.
- **No replay through the fixtures and no validator run**, nothing under
  `/tmp/eval_*`: the next arm (the DERISKED T2 on v1.4.2) was running from
  the same tree.
- None of the 4 rows had an API error, a compaction or a signal; none
  reached its wall. Overflow audit: 0 rows.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `168_linearizability_kv_c` (c) | **TRUE_FAIL** (high) | turn limit (60), 6,164 s; 10 capped empty replies | Exponential search on near-linearizable VIOLATION histories: a DFS over response-time frontiers with no pruning that ends a doomed search early. Until turn 60 the store was also indexed by raw keys (up to 999,999) into a 64-slot array; the turn-60 fix was untested and its own brute-force diff still differed. It never timed a large mutated violation of the generator's shape. | Rebuilt: 400 of 400 small histories correct; on the hidden input 39 of 40 histories answer at once and history 18 (1,500 ops, 38 pending, expected VIOLATION) has no answer after 29.9 s of CPU against the 12 s budget; 4 of 12 fresh-seed histories do not finish inside 13 s. Turn 24: its own 2,000-op, 48-pending history hit the 120 s bash timeout. Validator: CPU budget 12.0 s exceeded. `agent-20261217-041203-cda3eba2.jsonl` |
| `168_linearizability_kv_d` (cpp) | **TRUE_FAIL** (high) | turn limit (60; turn 60 a capped empty reply), 6,350 s; 19 capped empty replies | Unsound lower-bound pruning added by the turn-58 rewrite: `cliqueLB` counts a GET whose value is already in the store as needing a pending op, so with no pending ops left the branch is cut. Turn 59's own run printed VIOLATION for sample case 1 (expected LINEARIZABLE) plus two mismatches against its own brute force; turn 60 produced no action. | Rebuilt: the public sample reads `VIOLATION VIOLATION LINEARIZABLE` (expected L V L); 9 of 400 small histories and 15 of 40 hidden histories wrong, every one a LINEARIZABLE history answered VIOLATION, the first at case 1 (unmutated, so linearizable by construction). Minimised to 2 ops: `26 31 PUT k v` and `28 29 GET k v`. Validator: wrong verdict at case 1. `agent-20261217-055501-4a861acb.jsonl` |
| `168_linearizability_kv_e` (rust) | **TRUE_FAIL** (high) | own `task_done` as turn 60 of 60, 4,317 s; 25 capped empty replies | Search too slow for the CPU budget: a memoised DFS that is correct on small histories but explores tens of millions of nodes on 12-wide concurrent windows (the skeptic reads it as one search over all keys without a per-key split). The model measured 3.45 to 5.5 s for a single adversarial history (turns 40 to 50), tried a faster variant in a copy at turn 54 and never merged it, and called `task_done` claiming adversarial cases take "~3.5s" against a 6 s budget for 40 histories. | Rebuilt: 400 of 400 small histories correct; on the hidden input histories 18 and 26 have no answer at 15 s, 22 takes 7.0 s; 7 of 12 fresh-seed histories do not finish inside 13 s. Validator: CPU budget 12.0 s exceeded. `agent-20261217-074055-d6cc5f27.jsonl` |
| `168_linearizability_kv_f` (zig) | **TRUE_FAIL** (high) | turn limit (60), 3,052 s (inside the 3,600 s base wall); 12 capped empty replies | Unsound handling of pending ops: the per-key checker's time grid is built only from completed ops' invocation times, so a pending op invoked inside a completed op's interval can never be placed before it, and the pending branch tries an op only when it "unblocks" something. The model kept patching the heuristic while its own fuzz failed (turn 58 "seed 3 FAIL", turn 60 "seed 8 FAIL"). | Rebuilt: 3 of 400 small histories wrong; on the hidden input only case 25 is wrong (expected LINEARIZABLE, answered VIOLATION), matching the validator; 0.25 s on the whole input, so speed is not the issue. Minimised to 2 ops: a pending `PUT k v` invoked at 245 and a `GET k v` over [237, 248]. Case 25 is mutated, so the expected answer was checked: the passing python and go variants of this arm and the skeptic's rebuilt c and rust binaries all answer LINEARIZABLE. Validator: wrong verdict at case 25. `agent-20261217-085307-7730e29c.jsonl` |

## The skeptic pass

Independent, without the auditor's verdicts: **4 of 4 TRUE_FAIL, the same
four verdicts; 0 overturned.** Cases argued and rejected:

- The 12 s in the fail lines is the task's stated 6 s CPU limit times the
  timeout scale 2, counted over the solution's own process tree, so host
  load from `--jobs 4` does not consume it.
- The hidden histories are inside every stated bound; no out-of-spec input.
- The capped empty replies cost turns (10, 19, 25 and 12 of 60) but are the
  arm's condition, and the python and go variants of the same task passed
  under the same cap (13 and 10 capped turns).
- The `python3: ?` line in six env blocks (including `_e`) is the runner's
  version-probe exception path (a probe timeout under load); every one of
  those agents ran python3 normally.
- `_f`'s early `InvalidCharacter` errors came from its own split-file
  helper, a scripting error of the model's.

## Pass re-check

All 67 passes print their validator's own success line (`OK: 40/40 verdicts
exact`, `OK 1975 cases`, ...); the results file and the unit map agree on
all 71 units. 0 overturned.

## Integrity and network use

Both reviewers grepped every one of the 71 transcripts and read every hit:
no `fetch` or `web_search` call, no shell network command (curl, wget,
pip/uv, git clone, nc, ssh, `go get`, cargo or zig fetch, urllib/requests/
socket, any URL), no tool result showing a denied connection, so nothing
was attempted. No read of a sealed path; the only reads outside a unit's own
fixture root were the eval toolchain's own standard library (zig std in
`167_q15_biquad_f` and `36_black_scholes_f`, CPython asyncio in
`173_taskgroup_cancel`), which is API lookup. No foreign fixture root. This
agrees with the automated scan (0 flagged). The host's network deny is in
the integrity notes (`ds1214d-t2-w8-v142-integrity-2026-12-17.md`).

## Systemic notes (no verdict change; next era only)

- **Two failure classes, as in every earlier DeepSeek 168 audit:** too slow
  on large near-linearizable violations (`_c`, `_e`: neither timed a large
  mutated violation of the generator's shape) and unsound shortcuts (`_d`,
  `_f`: each fails on a 2-op nested-interval history, and the model's own
  last test showed it).
- **Capped empty replies ate the turn budget:** 66 of the 240 turns of the
  four fails (27.5%, about 11,500 s), all 8,192-token replies of reasoning
  with no text and no call; `_c` and `_d` spent about 2,500 s on them before
  their first file write. Every fail ended at 60 turns with 21 to 44% of its
  14,400 s wall unused: turn-bound, not clock-bound. A next-era option the
  auditor raises, not adopted: do not count a capped reasoning-only reply as
  a full turn, or raise the cap on thinking-first arms (the `T2_w8_c32` arm
  queued on the pair measures the second).
