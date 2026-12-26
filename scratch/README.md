# scratch/ — campaign tooling and the records it produced

Tracked on purpose: these scripts produced the A/B verdicts and rows
recorded in the research journals (`research/langaware/`,
`research/lowrank/`), and they are the record of how those runs were made.
They are rig-specific (the RTX 5090 box's models; the repo is found relative
to each script, or from `OB_ROOT`) and are not part of the product — nothing under `scripts/` or `agents/` imports
them.

The campaign these scripts ran is over: the langaware program closed on
2026-09-30 and beast-rank was written up on 2026-10-09
([`research/FINDINGS.md`](../research/FINDINGS.md); every research note,
with its status: [`research/README.md`](../research/README.md)). Nothing
here is running or scheduled.

**Frozen: these scripts do not run against main as written.** They are the
record of the closed campaign, not tools to resume it:

- `--suite v5-fast` in them is today's `v4-fast`, the 112-unit pinned subset
  of the v4 suite (`evals/run_eval.py` `SUITE_ALIASES`; see the note in
  [`research/README.md`](../research/README.md)). Their rows are v4-era and
  never sit on the v5 board. `ab_verdict.py`, `tier3_zig_ab.sh`,
  `patchup_replace.py` and `row_validity.py` open `v4-fast.json` directly.
- The era hashes they assert (`WANT_ERA` and the like) are historical, so the
  preflights abort today on purpose.
- `E32R` in `campaign_master3.sh` and `patchup_tripwires.sh` points at a
  sibling research checkout of the time; the in-repo copy is
  `research/lowrank/experiments/32-t117-gsq-head-to-head/e32_cap_verdict.py`.
  `tier3_zig_ab.sh`'s header cites a roadmap file that no longer exists.
- `row_validity.py` is frozen at the 2026-09 classifier; v5 rows use
  `evals/ablation.py` and `evals/scoring.py` `INFRA_REASONS`.
- The merged `verdict-*.json` records (now in `evals/audit/archive-ab-phaseB/`)
  say `summary.total` 112 over 114 rows: `merge_minis.py` appended the mini
  rows without re-deriving the header. It does now; the records are left as
  they were made.

`archive/` is read-only history (mode 644, not executable): do not run its
scripts. They call their stage scripts by the pre-archive `scratch/<name>.sh`
paths, and some act on the main checkout (a `git pull`, a `gh pr merge`, a
`pkill -f llama-server`). A new measured run goes through `evals/campaign.py`
under `scripts/gpu-lease.sh` ([`docs/MODEL_CAMPAIGN.md`](../docs/MODEL_CAMPAIGN.md)).

| File | What it is |
|---|---|
| `campaign_master3.sh` | The last campaign master (2026-09-17): Tier-3 → greedy floor → stage F (IQ2), under `gpu-lease.sh`. Tier-3 finished; the greedy floor and stage F did not (below) |
| `tier3_zig_ab.sh` · `tier3_verdict.py` | The pre-registered zig mini-A/B and its verdict |
| `tier3_cells-*.txt` | Cell manifests: `-20260915` (begun, then handed back on 09-15), `-20260917` (the six cells of the 09-17 verdict), `-stageD`, `-fresh-20260929` (the fresh rerun) |
| `tier3-verdict.txt` | The 2026-09-17 SHIP verdict (net +13). Did not survive the re-audit (the file carries a SUPERSEDED banner) |
| `tier3-verdict-reaudit-2026-09-29.txt` | The re-audit of 09-17 on clean rows: UNRESOLVED |
| `tier3-verdict-fresh-20260930.txt` | The fresh rerun, 2026-09-30: SHIP (net +24), with its dated correction. This is the verdict of record |
| `greedy_floor.sh` · `greedy-floor-verdict.txt` | The churn-floor calibration (two untreated greedy rows). The verdict file records that fewer than two full rows banked: no floor was measured |
| `e32_capability3.sh` · `e32_refine.sh` · `patchup_tripwires.sh` · `row_validity.py` | E32 (`research/lowrank/experiments/32-*`): stage F (the IQ2 pair, started, not completed), our arm's correction adapters, and the row guards |
| `patchup_136.sh` · `patchup_replace.py` | Rerun and replace the one row a review subagent's `pkill` destroyed (2026-09-14) |
| `iq_stability_repro.sh` · `iq_load.py` | The IQ-artifact CUDA launch-timeout repro and its load generator (`research/lowrank/experiments/32-*/iq-stability-repro.md`) |
| `ab_verdict.py` · `run_verdict.sh` · `watch_rescues.py` · `merge_minis.py` | Verdict and analysis helpers |
| `verdict-*.json` · `b0_*_zig.txt` | Earlier A/B records (Phase A′/B). Moved to the sealed `evals/audit/archive-ab-phaseB/` on 2026-12-25: their rows keep validator output of units still in v5 |
| `flashnext_bench.sh` | One-shot decode and prefill bench of the Flash-Next model on `:8080` |
| `gpu_handback.sh` | Wait for a cell to bank, then confirm the card is free |
| `prune-2026-09-17.sh` | The one-shot disk prune Max approved for 2026-09-17 (dry run by default; `--go` refuses unless `PRUNE_ACK=2026-09-17`) |
| `spare-memory-meta.html` | The hand-built page that predates beast-artifact (its viewer test fixture) |
| `archive/` | Superseded masters and chains (`campaign_master*.sh`, `ab-*.sh`, `e32_capability*.sh`, `post_e32*.sh`, the orchestrator the research journal cites as `scratch/post_e32.sh`), kept for provenance. Each is headed `HISTORICAL, DO NOT RERUN`: they predate BEAST_ESCALATE, so `tests/test_escalation_wiring.py`'s assist-stripping guard skips this directory and checks only that the header is there. The pre-swap A0 cache rows (`ab-quarantine-preswap/`) moved to the sealed `evals/audit/archive-ab-quarantine-preswap/` on 2026-11-19: they hold v5 checker details |

Runtime logs go to `scratch/logs/<campaign>/` and are gitignored.
