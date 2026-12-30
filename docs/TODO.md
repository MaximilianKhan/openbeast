# TODO

Open work and recent closures. The history from 2026-05 to 2026-10 (the
v3.5 and v4 eras, milestone 1 of the Spark work, the v1.6.0 / v1.7.0 cuts, the
Future Horizon roadmap) is in [`archive/TODO-2026-05-to-10.md`](archive/TODO-2026-05-to-10.md): historical, not
to be cited as current; its still-live items are in "Carried forward" at the
end of this file.

## beast-operator refinements (2026-12-30)

Keep the normal limit at eight workers while collecting evidence.
See the [campaign results](reports/OPERATOR-2026-12-30.md) and
[operator guide](BEAST_OPERATOR_V2.md).

### High priority

- [ ] **Repeat the eight-worker benchmark on Mia v1.10.** Match the earlier
  tasks and budgets, alternate schedule order and report verified answers
  per minute, first-pass accuracy, retries and p95 completion time.
- [ ] **Measure real repository work.** Compare solo and assisted changes in
  isolated checkouts with identical acceptance tests. Include review time,
  integration time, rework and rejected patches in the results.
- [ ] **Improve automatic delegation advice.** Predict when to work locally
  or delegate using task family, available capacity, queue delay and review
  cost. Check predictions against unseen paired tasks and flag insufficient
  evidence. Keep the controller responsible for dispatch.

### Medium priority

- [ ] **Validate sustained operation at twelve workers.** In an approved
  test window, compare repeated eight- and twelve-worker batches in both
  orders. Record throughput, tail latency and errors, then verify the
  eight-worker limit is restored.
- [ ] **Diagnose the missing result at sixteen workers.** Trace the 15/16
  result across broker, gate and inference logs. Distinguish reservations
  from actual generations and add a regression test for the failure path
  once isolated.
- [ ] **Measure frontier tokens saved per accepted task.** Compare matched
  workloads at equal quality. Break out cached input, uncached input and
  output, including review, retries and failed attempts. Report worker
  generation separately and include cases where delegation costs more.

## Solve-rate campaign: the new v5 headline (opened 2026-12-21)

Plan, rule, spec and queue: [`docs/reports/SOLVE_RATE_PLAN-2026-12-21.md`](reports/SOLVE_RATE_PLAN-2026-12-21.md).
Sets: `evals/solve_rate/sets-2026-12-21.json`.

- [x] **RTX 5090**: `~/openbeast-runs/sr-5090-run.sh` (9 models, 45 repeats,
  completed 2026-12-29 20:48 PST), started 2026-12-24 10:38 PST (log `sr-5090-run.out`, STOP
  flag `sr-5090.STOP`; its first pass ended 2026-12-27 12:49 PST, and the
  resume starter relaunched it for the three skipped Qwen4 GGUFs at 12:50). The omp 19.8.14 repeats are separate
  (see `XH_OMP198_Q4` below). Boarded so far (report
  [`docs/reports/SOLVE_RATE_5090-2026-12-25.md`](reports/SOLVE_RATE_5090-2026-12-25.md),
  final): Qwen4 Mix-33G **E 53.9 (51.8 to 55.9), pass^5 46, pass@5 60**
  (four passes withheld since the rescan of 2026-12-26);
  Inkling SC117 **E 50.6 (49.0 to 52.2), pass^5 49, pass@5 53**; Qwen3.8 27B
  Uncensored MTP (2026-12-26) **E 54.7 (52.9 to 56.4), pass^5 46, pass@5 59**
  (five passes withheld); Inkling 2 Mini stock (2026-12-26) **E 51.2 (49.6 to
  52.7), pass^5 48, pass@5 57** (four passes withheld); Inkling 2 Mini
  Derisked (2026-12-26, beside INK-T2; arm I_T2 on harness11) **E 49.2 (47.6
  to 50.8), pass^5 46, pass@5 53** (one pass withheld); Qwen4 SC117 Strata
  (2026-12-27) **E 48.3 (46.2 to 50.3), pass^5 39, pass@5 55**, Avg SCORE ⑤
  69.6 (seven passes withheld, all package-install attempts); Qwen4 Unsloth
  Q5 stock (2026-12-28) **E 54.8 (52.8 to 56.7), pass^5 47, pass@5 60**, Avg
  SCORE ⑤ 79.2, ranked 7th by it (two passes withheld, both package-install
  attempts); Qwen4 SC117 Q5 (2026-12-28, beside Q4Q5-T2; the setup of
  Q4Q5-T2-H11) **E 55.1 (53.3 to 56.8), pass^5 47, pass@5 60**, Avg SCORE ⑤
  77.0, 9th by it and now tier 2 (three passes withheld, all package-install
  attempts). Scan each next model
  with `integrity_scan.py --withhold-attempts` (any network or
  package-install attempt withholds the pass). The queue's VRAM
  guard skipped Qwen4 Unsloth Q5 stock, SC117 Q5 and SC117 Q8 at their server
  starts (2026-12-26 11:52 PST; a browser held about 419 MiB of the card, so
  each start read just over 30,000 MiB): nothing measured then. **Re-queued
  2026-12-26:** a resume
  starter on the rig (outside `~/openbeast-runs`, STOP flag
  `sr-resume.STOP`, log `sr-resume-starter.out`) waits for the current queue
  to finish and restore, clears their `SKIP-<tag>` flags, runs the launcher
  for these three only, then starts the omp198 starter (`XH_OMP198_Q4`
  below). It did so at 2026-12-27 12:50 PST: Qwen4 Unsloth Q5 stock ran
  from 12:54 PST and is boarded (2026-12-28); SC117 Q5 ran from 2026-12-28
  04:59 PST and is boarded (2026-12-28); SC117 Q8 finished on December 29.
  Its five-seed mean is 71.3, with 52.2 expected passes and four passes withheld.
- [ ] **5090 solve rates: record the `dlsym` stop per repeat.** Every 5090
  repeat runs on the Linux eval host, where a threaded Rust 122_gemm_blocked_d
  stops at the validator's binary check (verdict not measured; plan section
  2.3, item 5). For each 5090 model, read its failure audit and record in its
  solve-rate report, per repeat, whether 122_gemm_blocked_d stopped at `dlsym`
  (Qwen4 Mix-33G, Inkling SC117, Qwen3.8 and Inkling stock are owed; Qwen3.8
  passed it once, in repeat 1, and Inkling stock once, in repeat 3; Inkling
  Derisked's five fails all stop at `dlsym`, read from the result files'
  validator output, and its audit is owed too; so do Qwen4 Strata's five and
  Qwen4 Unsloth Q5 stock's three, repeats 3 to 5; its repeats 1 and 2 passed;
  and Qwen4 SC117 Q5's four, repeats 2 to 5; its repeat 1 passed).
  The validator fix waits for the
  era roll ("Next era roll (checklist)").
- [x] **Spark default** (1214-DERISKED, 15 units x 5 on recipe v1.5.2): done
  2026-12-23 01:09 to 12-24 06:01 PST (28.9 h, not the planned 18.9 h).
  **E 64.2 of 71 (90% range 62.4 to 66.0), pass^5 60, pass@5 69**; repeats
  9, 5, 8, 10, 9 of 15; 0 infra, 0 overflow, 0 contaminated, nothing
  excluded. Report:
  [`docs/reports/SOLVE_RATE_DS1214D-2026-12-24.md`](reports/SOLVE_RATE_DS1214D-2026-12-24.md).
  The v1.6.1 recipe window started after it (06:06 PST, see "Mia's 1214
  recipe v1.6.1" below).
- [ ] **Spark switches** (1017, 1214, Hy4, GLM): NEEDS MAX'S GO. Re-plan the
  two DeepSeek packs at ~6 h per repeat (~30 h each, not 24.2 / 21.9 h): the
  six 168_linearizability_kv variants in their sets share one fixture and
  run serially, which the plan's packing model missed (report, "Timing").
- [ ] **Hy4 peer address on spark-1 (device step, before the next `beasthy4`
  after `spark-hy4-stage.sh install`):** since the 2026-12-25 review
  `HY4_PEER` has no committed default, so write `HY4_PEER=<addr>` (the
  worker's QSFP link address) into `~/.config/openbeast/hy4-vllm.env` on
  spark-1; `start.sh` refuses until it is set (SPARK_HYDRA.md, "Which pair").
- [x] **Board code** for E / 90% range / pass^5 / pass@5 (spec: plan section 3):
  2026-12-24, `board.json` `"solve_rate"` (per-unit inputs + the stated
  headline, recomputed and checked by `evals/v5_board.py`), printed in the
  generated `v5-solve-rate` block of README.md and docs/RESULTS.md beside
  each ranked row; models without a campaign read "not measured yet". Each
  later campaign adds one entry (its per-unit P/F strings and headline),
  then `python3 evals/v5_board.py --write`.

## Four Sparks (arriving 2026-12-26): what is owed

Opened 2026-12-25 (review S2-08). Four more DGX Sparks arrive on 2026-12-26.
Until now only one and two Sparks have run on hardware (SPARK_HYDRA.md
[A2](SPARK_HYDRA.md#a2-cabling-and-addressing-for-1-2-3-4-and-5-8-sparks));
everything past two is built and tested against stubs and is VERIFY ON
HARDWARE. The day-one checklist is
[SPARK_HYDRA.md, "More Sparks: day one"](SPARK_HYDRA.md#more-sparks-day-one);
this list is the order and the owners. Items marked [HW] need the hardware
and a device step; [code] items can be done before. Nothing here touches the
serving pair (spark-1, spark-2) or its default.

1. [ ] **[decision, Max] Topology.** A second pair (two independent TP2
   pairs) or one cluster of four (a cabled 4-ring or a switch). Recommendation:
   bring the new boxes up as a second pair first. Every tool we have is
   tested on pairs: the restore with a fleet file per pair
   ([SPARK_BACKUP_RESTORE.md](SPARK_BACKUP_RESTORE.md#appendix-a-future-more-than-two-sparks)),
   the recipes, `beast-spark`, the gate and the eval harness. A TP4 cluster
   comes after a TP4 recipe is measured on it. DeepSeek's dsv41 fork takes 1,
   2 or 4 ranks: three Sparks are unusable for DeepSeek, and three Sparks in a
   ring need a subnet per cable that `spark-node.sh` cannot rendezvous over
   (only the GLM recipe's experimental `start-tp3.sh` handles one). Six Sparks
   in one cluster need a RoCE switch (A2, row 5-8).
2. [ ] **[decision, Max] Unpark the scaling review, 1 to 8 ranks, on arrival.**
   Max parked it on 2026-11-15 to be done "with hardware in hand" (scope in
   the DGX SPARK section below, "TODO — scaling review"): the launchers' 3-8
   rank paths, the ring or switch fabric, weight sync fan-out, TP vs TP+PP,
   the gate's `INFERENCE_SLOTS`, a v5 profile per size. It is its own review
   and profiling pass before any serve past two ranks; a second pair does not
   need it.
3. [ ] **[HW] Per new Spark, in order** (each step is a section of
   SPARK_HYDRA.md; nothing new to write): first boot and NVIDIA Sync pairing
   (B1); `sudo scripts/backends/spark-root-setup.sh spark-N --guard` (B2:
   libnccl2, spark-guard, the `mstflint_access` blacklist of G9, linger);
   the OS update tier and the remote grant (G10, `install-remote`); fabric MTU
   9000 on every rail, then `--verify` against **all** the peer's rail
   addresses, and the switch ports too if there is a switch (B4); the
   tailnet tag `tag:openbeast-spark` ([TAILNET_POLICY.md](TAILNET_POLICY.md) §4);
   a head's gate keys and device enrollment (`scripts/clients.sh`, E7); the
   backup: an identity bundle and the golden image restore with
   `identity --fresh` ([SPARK_BACKUP_RESTORE.md](SPARK_BACKUP_RESTORE.md#34-bare-metal-to-serving-the-order)).
   Keys follow the "Secrets debt" rule below: a cross-host key is restricted
   to its one job before it is used.
4. [ ] **[HW] Disk plan.** spark-1 had 112 GiB free after the v1.6.1 window
   (2026-12-24). The 1017 rank-cache dedup (about 200 GB) comes before any new
   download onto spark-1 (Max, 2026-12-21). A new pair gets its weights from
   the drive or over its own fabric
   ([WEIGHTS_DOWNLOAD.md](WEIGHTS_DOWNLOAD.md#on-a-spark)), never by filling
   spark-1. `beast-recipe plan` now prints the disk a recipe needs per Spark,
   and `beast-recipe stage --run` stops before a download or mirror that would
   not fit (`--force` overrides; docs/BEAST_RECIPE.md, `stage`); the dedup
   itself is still owed.
5. [ ] **[code] Cluster tooling past two** (from the beast-recipe list below):
   `spark-cluster.sh check` learning the 4-Spark ring (gap `topology`), a
   DeepSeek TP4 launcher, the fleet file and the test fakes for a 4-node
   fleet. Only needed for a TP4 cluster; a second pair needs none of it.
6. [ ] **[decision, Max] Spark solve-rate switches** (top of this file) wait
   for Max's go and a free pair. A second pair could run them without taking
   the default down; that is Max's call, not a plan.
7. [ ] **[code] Docs once the topology is chosen:** host rows in
   SPARK_HYDRA.md §0, BEAST_DEN.md §12, TAILNET_POLICY.md §3 and
   ARCHITECTURE.md §3, the AGENTS.md "Spark pair" wording, and the website's
   board labels. Until then the docs state rules, not hosts.
8. [ ] **[decision, Max] The board's platform key past a pair** (review
   U035-7, 2026-12-26). The v5 board now records a run's machines as data
   (`evals/boards/v5/board.json` runs[].`hosts` = `{class, count}`, required
   for a row dated 2026-12-26 or later; `evals/v5_board.py --add --hosts
   dgx-spark:4`), and a serving record per run of a weights entry
   (`weights.json` `servings`). `platform_of()` maps only 2 DGX Sparks to
   `spark-pair` and one RTX 5090 to `rtx5090`, so a four-Spark row is listed
   and ranked but has no platform key: it cannot be a board.json `defaults`
   entry or carry a solve rate. Owed: whether four Sparks in one cluster are
   a new platform (`spark-quad`, say, beside `spark-pair`), replace
   `spark-pair`, and whether a second independent pair shares `spark-pair`
   with the first. The code waits on that name; nothing picks one.
9. [ ] **[code, proposal first] The serving side's GPU in a results
   header** (review U036-7). `run_eval` records `gpu` from `nvidia-smi` on the
   harness host, which is never the GPU host for a Spark or a remote run, so
   those headers say `{}` (never `null`: `scoring.py` reads a null `gpu` with
   no engine and server as a cache-only replay). `/api/slot` carries no GPU
   facts today and its top-level key set is pinned exactly
   (`tests/test_beast_slot.py`), so taking them from the server is a
   beast-slot contract v4 field (the head sampler's GPU name, count and total
   memory) plus a dashboard restart on every rig, then a `gpu.source =
   "server"` read in `run_eval`'s header capture (outside the harness
   fingerprint). Worth doing before the first four-Spark profile; needs an
   architecture proposal for the contract change.

## Next era roll (checklist)

Opened 2026-12-25 (review X04-10, U022-10). The one list of every change
that waits for the next eval era (harness12). Each touches an era file
(`agents/runner.py`, `agents/tools.py`, `system-prompt.md`), the harness
fingerprint (`evals/run_eval.py`'s agent-shaping and fixture code, pinned by
`evals/HARNESS_VERSION`) or a task hash (`evals/tasks/`, `evals/refs/`), so
none lands outside the roll. The detail of each stays in its own item,
named here by its title and section; this list is the order and the
decisions. Owner of the roll and of every in / out call: Max. Nothing here
is a reason to edit an era file mid-campaign.

The detail this list cannot hold publicly (what a validator or a hidden
case checks, the task-text errata the sealed audits proposed, and the
review's era-next change sets S6-03, S6-04, S6-05, S6-07, S6-09, S6-11,
S6-16, S6-17, S6-20 and S6-27 with their finding ids) is in the sealed
ledger [`evals/audit/NEXT_ERA.md`](../evals/audit/NEXT_ERA.md) (opened
2026-12-26, review U033-7). Read it before step 1 of the roll, put each of
its open rows in or out with the items below, and mark it there; a new
next-era proposal from an audit gets a row there, and a line here only
when it can be named without sealed detail.

**Branches and PRs that land only in the roll** (rebase each onto main
first, then re-run its tests):

- [ ] #541, `era-next/runner-seal-dns`: DNS through the runner's macOS seal
  ("Next era, DNS through the runner's macOS seal", DeepSeek-V4.1-Flash-1214
  section above; Max approved 2026-12-21).
- [ ] #463, `spike/next-era-helpers`: the stall, text/cut-call, draft,
  overwrite and turn-hint helpers and the transcript replay. Each helper
  is its own in / out decision, read against HARNESS_NOTES' ledger.
- [ ] #135 (draft, 2026-10-10): close it; carry only what the v5 suite still
  needs (the `23_sql_injection` / `21_race_condition` validator fixes, if
  those tasks are in a suite the roll moves).

**The runner and the tools** (`agents/runner.py`, `agents/tools.py`):

- [ ] The stack's loopback ports in the runner's macOS seal (DeepSeek-V4.1-Flash-1214
  section above; review X03-1, era-next set S6-04).
- [ ] The runner reads openbeast.conf through `agents/obconf.py` (same
  section; review X11-1).
- [ ] The runner's loopback calls bypass an exported proxy (review C05-13;
  "`agents/runner.py:560` routes loopback through the proxy", CLOSED-NETWORK
  section of the [2026-05 to 10 history](archive/TODO-2026-05-to-10.md)): `httpx.Client(trust_env=False)` for a loopback base URL only
  (client mode may want its proxy to the rig), with a test that sets
  `HTTP_PROXY` to a dead port. Until the roll the workaround is
  `NO_PROXY=localhost,127.0.0.1`.
- [ ] `web_search` says "unavailable" when the engines did not answer
  (review C05-14; "Truthful search: unavailable is not empty",
  CLOSED-NETWORK section of the [history](archive/TODO-2026-05-to-10.md)): an empty result with `unresponsive_engines` set
  returns "search unavailable: N of M engines unresponsive", not an empty
  list.
- [ ] `FETCH_ALLOW_HOSTS` for `fetch` (CLOSED-NETWORK section of the
  [history](archive/TODO-2026-05-to-10.md), 2026-09-15; carried forward 2026-12-25, review
  C01-17): an exact `host:port` allowlist so the model can reach a
  closed-network doc mirror or a loopback `kiwix-serve`, which the private-
  address refusal in `agents/tools.py` blocks today. One check, in the choke
  point `_resolve_vetted`, not in both callers; tests beside
  `tests/test_fetch_guards.py`.
- [ ] The per-tool leftovers of the 2026-09-10 tools review (carried forward
  2026-12-25, review C01-17; "TOOLS SOTA REVIEW" in the
  [history](archive/TODO-2026-05-to-10.md), detail in
  `docs/reviews/TOOLS_SOTA_REVIEW-2026-09-10.md`): re-check each against
  `agents/tools.py` before the roll and keep only the ones still true
  (task_done `status` enum, write_file create-vs-clobber report, list_files
  defaults, fetch link preservation, bash timeout clamp, diagnostics footer
  honesty). A new tool still needs a v5 win before it joins the registry.
- [ ] Rust push-diagnostics use the unit's edition (review U018-9): run_eval
  reads the edition from the unit's validator command (`--edition 2021`)
  and exports it (for example `OPENBEAST_TASK_RUST_EDITION`); `tools.py`
  adds `--edition` only when it is set. A blanket 2021 would break the
  validators that still compile edition 2015.
- [ ] The beast-island guard in `tools.web_search` / `tools.fetch`
  (`island.web_refusal`), so autonomous sub-agents refuse at once too
  (docs/BEAST_ISLAND.md, Known limits).
- [ ] Do not execute a tool call from a reply that ended `length` ("Next era
  (runner)", Inkling section), and the Strata candidate beside it (an empty
  `length` reply is a cut call).
- [ ] Context overflow is a model outcome: HARNESS_NOTES "Next-era: context
  overflow is a model outcome" (a) Basalt's wording in `_CTX_OVERFLOW_RE`
  and (b) `context_overflow` as its own run_eval reason.
- [ ] Token accounting: HARNESS_NOTES "Next-era: token accounting the runner
  drops" (a) to (c).
- [ ] A shell search that opens sealed files ("Next era, a shell search that
  opens sealed files"), and the env block's python3 version probe ("Next
  era, the env block's python3 version probe"), both in the
  DeepSeek-V4.1-Flash-1214 section.
- [ ] The native runner on Linux: a kernel network deny (HARNESS_NOTES
  next-era (d)) and a kernel read deny, reusing `evals/xharness/linux_seal.py`
  ("The eval seal on Linux", v5 HARNESS section).
- [ ] `_vet_addr("fec0::1")` passes the SSRF vet (the `agents/tools.py`
  item in "Audit 2026-12-13: open defects").
- [ ] The runner streams when `AGENT_INFERENCE_URL` is hydra or beast-gate
  (review U006-1). Today it calls the model without streaming and lets a
  turn run for max(600 s, max_tokens / 8 tok/s), but hydra cuts a
  non-stream attempt at `nonstream_timeout_s` (at most the 580 s
  `pre_commit_budget_s`, `agents/hydra.py`'s non-stream deadline) and the
  gate at its 600 s read gap, so a turn that generates for longer ends in
  504 `hydra_timeout` and is lost and retried. With streaming, hydra's
  commit point is the first byte and `idle_timeout_s` bounds the gaps.
  Since 2026-12-25 such a cut on a node that still probes READY no longer
  counts against the breaker; the lost turn stays until this lands. Test:
  a non-stream upstream slower than `nonstream_timeout_s` in
  `tests/test_hydra_proxy.py`, served whole once the runner streams.
  Detail: [BEAST_HYDRA.md, "Known limit"](BEAST_HYDRA.md#status) and
  [BEAST_HYDRA_PLAN.md](BEAST_HYDRA_PLAN.md#1-facts-that-shape-the-design) F6.
- [ ] Trim prompt tokens in `system-prompt.md` (era-hashed; the WebUI-only
  `system-prompt-tools.md` can be trimmed any time).

**run_eval and its fixtures** (the harness fingerprint):

- [ ] Per-unit `/tmp`: every unit gets its own fixture root that other
  units cannot list (HARNESS_NOTES next-era (b); seen in GLM `T2_x2` on the
  Mac and in the Linux package-index item), and the sandbox's package index
  is blocked for the eval user ("Next era, the eval sandbox's package
  index", DeepSeek-V4.1-Flash-1214 section). Merged here 2026-12-25 from the
  two `/tmp` items. The shape (review U026-20, 2026-12-26): a private
  working root per unit and run, `/tmp/eval-<run>-<unit>/` at mode 0700,
  owned by the eval user, with `TMPDIR` set to it, and the task fixtures'
  fixed `/tmp/eval_*` paths pointed into it (the validators and refs name
  them, so this is a task-hash change). Every Spark arm and solve-rate
  repeat runs `--jobs 4`, and the four-Spark campaigns will too. Until then,
  `evals/audit/integrity_scan.py` flags a call that names another unit's
  `/tmp/eval_*` directory (kind `sibling`, contamination) or a listing that
  prints one (`sibling-listed`, info). Rescanned with that rule: the
  DS1214D solve-rate repeats, 2026-12-26, 0 hits.
- [ ] Not an era step, and it can run before the roll: rescan with the
  `sibling` rule the runs whose transcripts are on the rig: Q4F_r1..r5 and
  the 5090 solve-rate repeats (SR_Q4, SR_INKSC117, SR_Q38U). This is
  read-only, but it needs a rig session. Their zone is
  already confirmed from the committed results files (U026-19).
- [ ] A v5 row records the manifest's variant count, not the task's
  (Audit 2026-12-13 section).
- [ ] `profile.py` writes an unbuffered log (HARNESS_NOTES next-era (c)).

**Suite changes** (task hashes; a suite version bump if any lands):

- [ ] 122's task text says "a single file"; the 122 `dlsym` rule for Rust
  only (HARNESS_NOTES "Next-era: the 122_gemm_blocked dlsym rule on Linux");
  192_pike_regex's out-of-grammar case; 124_rkf45's weak validator (each its
  own "Next era" item in the DeepSeek-V4.1-Flash-1214 section).
- [ ] 188_gmm_em's `gen.py` docstring (embedded verbatim in the task's
  validator, so a task-hash change): its "Robustness" paragraph says one
  independent solution, <=2e-12 and >=30x, where `build_task.py --check`
  asserts two (`pass_gmm_alt.py`, `pass_gmm_alt2.py`), <1e-11 and >20x.
  Reword it to the asserted bounds and rebuild the task JSON (review U047-5).

**The roll itself, in this order** (the order from review X04-10):

0. [ ] Read `evals/audit/NEXT_ERA.md` and take Max's in / out call on
   each open row (the sealed task-text, validator and harness items).
1. [ ] Merge in order: the DNS seal, overflow (a) and (b), fixture
   namespacing, the validator fixes, the Linux network deny; then the rest
   above, and the `NEXT_ERA.md` rows, that Max puts in.
2. [ ] Bump `evals/HARNESS_VERSION` to harness12 with the new fingerprint
   (the file's header says how); `tests/test_cache.py` must pass against
   it. Bump `evals/SUITE_VERSION` only if a suite change lands. Write the
   `evals/CHANGELOG.md` entry, and mark each landed row of
   `evals/audit/NEXT_ERA.md` with the new era.
3. [ ] The parity reruns, one T2 arm each on harness12: the ranked row of
   each default (`evals/boards/v5/board.json` "defaults") and of each
   rollback (not in "defaults"; named in AGENTS.md "Default model")
   (today Q4-T2-H11 for the RTX 5090 default Qwen4-35B-A3B abliterated
   Mix-33G, INK-T2-SC117-H11 for its rollback, DS1214D-T2-H11-CACHE-V141
   for the Spark default DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3,
   2.9 bpw), now served on recipe v1.6.1, and DS-T2 for the rollback
   DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)). The
   harness11 list ("Open — Parity reruns on harness11", v5 HARNESS section)
   is the template. A second Spark pair (Four Sparks, above) can run the
   Spark reruns without taking the default down.

## Competitor comparison: re-check monthly (opened 2026-12-25)

The README's "Why OpenBeast" table and the website's home-page comparison
(openbeast-website `src/app/page.tsx`, "Documentation checked ...") describe
three outside products: Ollama, Hermes Agent and ODS. Their cloud, hybrid and
agent features change quickly, and a public comparison that has gone stale is
a credibility and fairness problem (review findings U095-15, X10-17).

- [ ] **Every month (next: 2027-01-25), re-read the three products' own docs**
  (Ollama's FAQ on cloud features, Hermes Agent's docs and providers page,
  ODS's README) against every cell and footnote that names them. Fix any
  cell that no longer holds, then move the date in both places: the README
  line above the table and the website's "Documentation checked" line (its
  e2e check, `e2e/site.spec.ts`, pins the date). Last read: 2026-12-25 (ODS's
  default agent is no longer Hermes, and its remote access is a sign-in, not
  a magic link: README footnotes 4 to 6 corrected that day; Hermes' docs moved
  to hermesagent.com).

## beast-apps pins: re-verify every 60 days (opened 2026-12-26)

Every server in `agents/apps/catalog.toml` was last verified 2026-11-15.
Upstream MCP servers change their tools between releases (two missing gates,
`install_app_sim`/`launch_app_sim` and `mobile_batch_commands`, were found
after the fact). `scripts/apps.sh validate` and `refresh` now warn once a
server's `checked` date is more than 60 days old (review finding U009-17).

- [ ] **Every 60 days (first due: 2027-01-14), on an online Mac with the
  toolchains**: for each server, re-read its `source` (README, env-var and
  security docs), run `scripts/apps.sh refresh <server>` and compare the live
  tool list with the gates and `tests/fixtures/apps/<server>-<version>.tools.json`,
  then bump `checked` (and the pin, through a reviewed PR, if a release is
  worth taking). Not done in the 2026-12-26 review: the refresh starts each
  server, which that review could not run on the Mac.
- [ ] **Once, on that same online Mac**: `scripts/apps.sh enable` each of the
  four npm servers (mobile-build-tools, replicant-mcp, mobile-mcp,
  mcp-3d-printer-server) and confirm each one starts (`refresh <server>`)
  now that staging runs `npm install --ignore-scripts` (review finding
  U009-3). The 2026-12-26 registry audit found no dependency that needs its
  install hook on macOS or Linux (replicant-mcp's `sharp` has prebuilt
  binaries; `tesseract.js`' hook only prints a donation note), but nothing
  was started. A server that fails gets `npm_scripts = true` in the catalog.

## Dependabot triage 2026-12-24: what is owed

All 62 alerts open on main that day were triaged. The 52 filelock alerts
(CI's pip-audit closure, `.github/ci-requirements/audit.*`) are fixed in
#572; CI-only, nothing to deploy. Two remain, each waiting on something:

- [ ] **Open-Jev image: transformers 5.10.2 → 5.25.0 at its first [HW]
  build** (alert 64, high, GHSA-p9cj-vqc4-6qf6 / CVE-2026-145808; Dependabot
  PR #545). The advisory is in the `transformers serve` CLI's `/load_model`
  and `/v1/audio/transcriptions` handlers, which the image never runs: the
  container starts `python -m jev.server`, offline, on loopback behind the
  gate (`scripts/serve-openjev.sh`), so the alert was dismissed as not used.
  The pin is the Open-Jev card's set on purpose
  (`scripts/instinct/openjev/requirements.txt`), and the image has never been
  built. When it is built on its GPU host, try transformers 5.25.0 (or the
  newest past the 14-day rule) with peft 0.19.1 first; keep it if the loader
  loads the checkpoint and scores, then freeze the set with hashes as that
  file says, and merge or close #545. Device step: the build on the GPU host.
- [ ] **Project Maya: pillow 13.0.0 has no patched release yet** (alert 65,
  moderate, GHSA-rr9w-vmjp-9cg9 / CVE-2026-137940: an `ImageMath` divide or
  modulo of INT32_MIN by -1 raises SIGFPE). Maya is an opt-in, gated engine,
  and nothing in this repo calls `ImageMath`; the alert stays open so it is
  still visible when a fix ships. Then raise the pin in
  `scripts/engines/maya/requirements.txt` (past the 14-day rule) and rebuild
  `requirements.lock` as its header says. Device step: any host that still
  holds a Maya install (`~/.local/opt/maya-*`) reinstalls it from the new
  lock (`scripts/engine.sh install maya`).
- [ ] **agents/ deps bundle: openai 3.66.0, fastapi 0.167.0, uvicorn 0.56.0,
  httpx 0.29.0** (replaces Dependabot #557, #556, #555, #416; the newest
  releases past the 14-day rule on 2026-12-24, every transitive pin
  unchanged). Merged, not deployed: the rig, client and Spark venvs pick
  them up at their next update (`scripts/pydeps.sh install` from the new
  lock in that checkout). Device step: that update.

## Secrets debt (owner Max, sudo)

One checklist for every key or secret on the hosts that still needs a live
step. Merged 2026-12-25 from four items that tracked the same work with
different states: beast-den's D4 ("The key debt", below), "Plaintext
secrets on spark-1", "Rotate the Hugging Face token" and "Restrict
spark-1's `rig_pull` key". It is gate 9 of
[BEAST_DEN.md §17](BEAST_DEN.md#17-the-security-bar-before-a-spark) (D4).

This repository is public, so each line says only what is owed and why.
The host-specific steps (host paths, addresses, the check and the rollback)
are in the owner's private device notes, `~/.config/openbeast/DEVICES.md`,
under "Secrets debt (moved from docs/TODO.md, 2026-12-25)"; never copy them
back here. Do each step between eval arms, never during one. The four
Sparks arriving 2026-12-26 get their keys under the same rule: a key that
logs in from one host to another is restricted to its one job before it is
used, and no plaintext copy of a device key stays on a server.

- [ ] **Restrict the spark-1 -> rig pull key** (2026-11-24 review,
  security-01, high; a live change on the rig). It logs in with more rights
  than the pull needs and has no forced command; restrict it to the one
  read-only pull, then document the key's purpose in `SPARK_HYDRA.md` E7
  and list it in the secrets row of `SPARK_BACKUP_RESTORE.md`. Last read
  2026-11-24.
- [ ] **Shred the plaintext gate key copies on spark-1** (2026-11-24 review,
  security-07). Two device keys still had a plaintext copy on spark-1 on
  the last read (2026-11-24); no service reads them (the gate checks
  hashes). First confirm each device holds its key; a device that does not
  gets `clients.sh rotate <device>` instead, with no copy left behind
  ([`SPARK_HYDRA.md` E7](SPARK_HYDRA.md#e7-device-keys-for-beast-gate)).
  The Mac's copy there has also been stale since its 2026-11-17 rotation.
- [ ] **Delete the WebUI password file on spark-1** once the password is
  changed ([`SPARK_HYDRA.md` E5](SPARK_HYDRA.md#e5-webui-auth-and-the-admin-account-before-publishing)).
- [ ] **Set `MCPO_ADMIN_KEY` on spark-1** (beast-den D4).

**Remote access follow-ups** (owner Max, no sudo;
[REMOTE_ACCESS-2026-11-25](reports/REMOTE_ACCESS-2026-11-25.md) "Left for
Max", items 1 to 3; no record since 2026-11-25):

- [ ] Re-run the off-LAN check once from the phone on cellular (Wi-Fi off):
  open the WebUI over the tailnet, pick the served model, send one message.
- [ ] If NVIDIA Sync's app or an ssh app on the phone is used away from
  home, set each device's host name to its tailnet name (never `.local` or
  a LAN address).
- [x] **Rotate the Hugging Face token: declined** by Max on 2026-12-17 ("no
  HF rotation"). The token stays as it is. Reopen and rotate it per
  [`SPARK_HYDRA.md` G7](SPARK_HYDRA.md#g7-rotating-keys-and-secrets) (then
  revoke the old one and take a fresh backup) if it is ever exposed, or if a
  backup copy leaves the owner's hands.

## DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw): what is owed (opened 2026-12-15)

Row DS1214-T2-H11 (62/71, SCORE 92.3) is on the board; the 9 fails passed
an audit and a skeptic pass (`evals/audit/reviews/ds1214-t2-*`).

- [x] **T2_w8 of the 1214 pack** (caching off, 209f390): stopped by the
  coordinator on 2026-12-15 at 23:39 PST at 70 of 71 units, when the
  caching-on rerun was queued. Added 2026-12-16 as **DS1214-T2-H11-W8,
  67/71 PARTIAL** (`budget_of` DS1214-T2-H11; listed, never ranked): the
  in-flight `168_linearizability_kv_f` has no row and counts as lost, a
  fail. 6 gained and 1 lost against its base, 5 of the gains past the base
  wall. Integrity scan clean after review, 3 of 3 fails TRUE_FAIL with a
  skeptic pass, overflow audit 0 rows
  (`evals/audit/reviews/ds1214-t2-w8-*`). The caching-on rerun supersedes
  it at this budget.
- [x] **Session caching was off** for DS1214-T2-H11 (and the running
  T2_w8). **Closed 2026-12-18:** both caching-on reruns are boarded and the
  67f7fe4 caches are purged (the sub-items below). Mia's recipe at 209f390 leaves `TF_DSV41_SESSION_SLOTS` unset
  (container log: "sessions: off"; Mia's later commit 1c2f611 changes
  it). Efficiency 24 (21–25) against 32 (30–34) generated tok/s per solved question for DS-T2-H11
  on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), which ran
  with it on. Max decided (2026-12-15, 21:50 PST) to rerun the 1214 arms
  from scratch on Mia's recipe at 67f7fe4 with caching on (queue k):
  add each as its own row; DS1214-T2-H11 and the partial DS1214-T2-H11-W8
  stay the caching-off readings.
  - [x] T2 rerun (00:58:05 to 06:55:12 PST, 2026-12-16): added as
    **DS1214-T2-H11-CACHE**, 62/71, SCORE 89.6, 2 gained and 2 lost
    against DS1214-T2-H11; efficiency 30 (29–32) against 24 (21–25)
    tok/s. Integrity scan 0 contaminated, 9 of 9 fails TRUE_FAIL
    with a skeptic pass, overflow audit 0 rows, no sign that caching
    changed anything but speed (`evals/audit/reviews/ds1214-t2-cacheon-*`).
  - [x] T2_w8 rerun (06:55:18 to 15:06:22 PST, 2026-12-16): added as
    **DS1214-T2-H11-CACHE-W8** (`budget_of` DS1214-T2-H11-CACHE), 63/71,
    SCORE 90.3, 3 gained and 2 lost against its base; integrity scan 0
    contaminated, 7 of 7 fails TRUE_FAIL with a skeptic pass, overflow
    audit 0 rows (`evals/audit/reviews/ds1214-t2-w8-cacheon-*`).
  - [x] **Rerun `168_linearizability_kv_f` of DS1214-T2-H11-CACHE-W8:
    dropped** (Max, 2026-12-18, about 16:15 PST). The unit was lost to
    infrastructure at 14:51:32 on 2026-12-16 (the recipe's memory guard
    stopped rank 1). It stays lost on the row and counts as a fail; no
    repair row will replace it.
  - [x] **Purge the 67f7fe4 caches: done 2026-12-18, about 16:15 PST**, on
    both Sparks, after the rerun was dropped. The contents of prepared
    `306c784e` / `f30b7c61` and session identity `556be3da` / `132be331`
    were emptied through throwaway alpine containers; the folders were
    kept, so the v1.4.5 chain's D3 key check still sees the same folder
    set. `df -h` free: spark-1 47G before, 216G after; spark-2 1.3T after.
    Details in docs/reports/MIA_1214_RECIPE_V145-2026-12-18.md ("Disk").
- [x] **DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw,
  abliterated), T2 on Mia's 1214 recipe v1.4.1** (3f1096c, caching on;
  queue l, 17:14:04 to 23:15:20 PST, 2026-12-16): added as
  **DS1214D-T2-H11-CACHE-V141**, 65/71, SCORE 94.9, its own weights entry
  and ranked row (#2). Integrity scan 0 contaminated after review, 6 of 6 fails TRUE_FAIL (163_bigint_divmod_a at medium confidence), upheld by a skeptic pass,
  overflow audit 0 rows (`evals/audit/reviews/ds1214d-t2-v141-*`). Labelled
  not like-for-like with the 67f7fe4 rows (patch 0086: 0
  tool_call_parse_error events against 8 in DS1214-T2-H11-CACHE). Its
  queued T2_w8 did not start (queue l's STOP flag).
- [x] **DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw,
  abliterated), T2_w8 on Mia's 1214 recipe v1.4.2** (e3eaf5b, image
  `...-61b951c4bf15`, caching on; 2026-12-17 00:42:38 to 09:44:09 PST):
  added as **DS1214D-T2-H11-CACHE-V142-W8**, 67/71, SCORE 97.8,
  `budget_of` DS1214D-T2-H11-CACHE-V141 at entry, repointed to
  DS1214D-T2-H11-CACHE-V142 on 2026-12-17 (4 gained, 0 lost against it;
  listed, never ranked; no rank moves). 3 gained and 1 lost against V141, which ran v1.4.1, so the
  difference mixes the wall and the recipe revision. The 4 fails are
  168_linearizability_kv_c to _f. Integrity scan 0 flagged, no network
  command in any transcript (the Mac harness host's sandbox denies
  outbound network), overflow audit 0 rows; failure audit and skeptic
  pass in `evals/audit/reviews/ds1214d-t2-w8-v142-*`.
- [x] **DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw,
  abliterated), T2 on Mia's 1214 recipe v1.4.2** (e3eaf5b, image
  `...-61b951c4bf15`, caching on, `SESSION_MARKS=0`; 2026-12-17 09:44:15
  to 15:43:41 PST): added as **DS1214D-T2-H11-CACHE-V142**, 63/71, SCORE
  90.3, the v1.4.1 to v1.4.2 comparability check. 1 gained
  (163_bigint_divmod_a) and 3 lost (168_linearizability_kv_f,
  183_heston_little_trap, 192_pike_regex) against
  DS1214D-T2-H11-CACHE-V141, all four wall-edge units: inside the spread
  of a repeat. A recipe revision, not a replicate (it is the base of the
  V142-W8 budget reading), so both T2 rows are listed and V141 stays
  ranked (#2) on its higher SCORE. 8 of 8 fails TRUE_FAIL with a skeptic pass; integrity scan 1 flagged, 0 contaminated (190_autograd_mlp: a refused pip install and web search); overflow audit 0 rows (`evals/audit/reviews/ds1214d-t2-v142-*`).
- [x] **Repoint DS1214D-T2-H11-CACHE-V142-W8's `budget_of`** to
  DS1214D-T2-H11-CACHE-V142 (done 2026-12-17): against its same-recipe
  base 4 gained (168_linearizability_kv_a, 173_taskgroup_cancel,
  183_heston_little_trap, 192_pike_regex, all wall fails there) and 0
  lost; note, ablation study §10.3 and §12, HARNESS_NOTES and
  HARNESS_LOOSENESS restated.
- [x] **Surface each model's highest reading at any budget** (done
  2026-12-17): DS1214D-T2-H11-CACHE-V142-W8 (67/71, SCORE 97.8) is the
  highest SCORE of every DeepSeek row and of every local model on the v5
  board, and was visible only as a listed row. `evals/v5_board.py`
  `highest_per_model` + the `v5-highest` block (README.md and
  docs/RESULTS.md) put every ranked model's highest listed reading, with
  its budget (`board.json` `"budget"` on each budget reading), beside its
  ranked row; ranks unchanged. MODELS.md, HARNESS_NOTES and the ablation
  study say so; the website shows it on the model pages and the board.
- [x] **DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), T2 on Mia's 1214
  recipe v1.4.2** (e3eaf5b, image `...-61b951c4bf15`, caching on,
  `SESSION_MARKS=0`; 2026-12-17 16:52:01 to 22:52:56 PST): added as
  **DS1214-T2-H11-CACHE-V142**, 63/71, SCORE 90.3, the stock pack's control
  for its queued v1.4.2 arms (ablation study §12, arm 3). 2 gained
  (122_gemm_blocked_a, 168_linearizability_kv_f) and 1 lost
  (168_linearizability_kv_a) against DS1214-T2-H11-CACHE; 1 gained and 1
  lost against DS1214D-T2-H11-CACHE-V142. A recipe revision, not a
  replicate (the queued T2_w8 is read against it), so it is listed and
  DS1214-T2-H11 stays the model's ranked row. 8 of 8 fails TRUE_FAIL with a skeptic pass (192_pike_regex lint-only); integrity scan 3 flagged, 0 contaminated (two refused web searches, a variable named nc); overflow audit 0 rows (`evals/audit/reviews/ds1214-t2-v142-*`).
- [x] **DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), T2_w8 on Mia's 1214
  recipe v1.4.2** (e3eaf5b, image `...-61b951c4bf15`, caching on,
  `SESSION_MARKS=0`; 2026-12-17 22:55:24 to 2026-12-18 08:03:43 PST, tree
  59d827bb): added as **DS1214-T2-H11-CACHE-V142-W8**, 66/71, SCORE 93.7,
  `budget_of` DS1214-T2-H11-CACHE-V142 (ablation study §12, arm 4; listed,
  never ranked; no rank moves). 3 gained (168_linearizability_kv_b, _d,
  192_pike_regex, all wall fails of the base) and 0 lost; against
  DS1214D-T2-H11-CACHE-V142-W8 (67/71) 2 gained and 3 lost. 5 of 5 fails TRUE_FAIL with a skeptic pass (0 of 66 passes
  overturned); integrity scan 1 flagged (a variable named nc), 0
  contaminated, no network command; overflow audit 0 rows
  (`evals/audit/reviews/ds1214-t2-w8-v142-*`).
- [x] **DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), T2_w8_c32 on Mia's
  1214 recipe v1.4.2** (e3eaf5b, image `...-61b951c4bf15`, caching on,
  `SESSION_MARKS=0`; 2026-12-18 08:03:49 to 2026-12-19 02:57:19 PST, tree
  59d827bb): added as **DS1214-T2-H11-CACHE-V142-W8-C32**, 64/71, SCORE 90.8,
  `budget_of` DS1214-T2-H11-CACHE-V142 (ablation study §12, arm 5; listed,
  never ranked; no rank moves). Against DS1214-T2-H11-CACHE-V142-W8 (66/71,
  the same recipe and wall): 2 gained (168_linearizability_kv_e,
  173_taskgroup_cancel), 4 lost (168_linearizability_kv_d, _f,
  190_autograd_mlp, 192_pike_regex). 4 of 7 fails ended on the 14,400 s
  wall. 6 of 7 fails TRUE_FAIL with a skeptic pass (0 of 64 passes
  overturned); 192_pike_regex a validator note (one hand-written case outside
  the task's grammar; the verdict stands this era, 65/71 if counted). Integrity scan 3
  flagged (refused web searches), 0 contaminated, no network command; fixture
  roots clean; overflow audit 0 rows (`evals/audit/reviews/ds1214-t2-w8-c32-v142-*`).
- [x] **DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), T2 on Mia's 1214
  recipe v1.4.5** (e3571c7, image `...-b8fada8cbca9`, caching on,
  `SESSION_MARKS=0`, 0106's caps and the loop guard off; 2026-12-19 05:01:22
  to 11:02:16 PST, tree c832fce1): added as **DS1214-T2-H11-CACHE-V145**,
  62/71, SCORE 89.6, the parity control of the recipe step and the base of
  the v1.4.5 arms (a recipe row: listed, no `replicate_of`; DS1214-T2-H11
  stays ranked; no rank moves). Against DS1214-T2-H11-CACHE-V142 (63/71): 2
  gained (168_linearizability_kv_a, 183_heston_little_trap), 3 lost
  (122_gemm_blocked_e, 168_linearizability_kv_f, 175_crdt_orset_rga), inside
  the spread of a repeat. 9 of 9 fails TRUE_FAIL with a skeptic pass (0 of 62
  passes overturned); integrity scan 0 flagged, 0 contaminated; fixture
  roots clean; overflow audit 0 rows (`evals/audit/reviews/ds1214-t2-v145-*`).
- [x] **DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), `T2_nn` on Mia's
  1214 recipe v1.4.5** (T2 with the act nudge off, nothing else changed;
  e3571c7, image `...-b8fada8cbca9`, caching on; 2026-12-19 11:02:23 to
  17:03:13 PST, tree c832fce1): added as **DS1214-T2NN-H11-CACHE-V145**,
  65/71, SCORE 93.2. Against DS1214-T2-H11-CACHE-V145 (62/71): 3 gained
  (122_gemm_blocked_e, 168_linearizability_kv_d, 175_crdt_orset_rga), 0
  lost, single seed, not separated from a redraw. A portable harness switch:
  it competes and is now the pack's ranked row in place of DS1214-T2-H11
  (92.3), still #3. 6 of 6 fails TRUE_FAIL with a skeptic pass (0 of 65
  passes overturned), all on the wall; integrity scan 0 flagged, 0
  contaminated; fixture roots clean; overflow audit 0 rows
  (`evals/audit/reviews/ds1214-t2nn-v145-*`).
- [x] **DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), `T2_c32` on Mia's
  1214 recipe v1.4.5** (T2 with the per-turn cap at 32,768, nothing else
  changed; e3571c7, image `...-b8fada8cbca9`, caching on; 2026-12-19
  17:03:20 to 23:19:16 PST, tree c832fce1): added as
  **DS1214-T2C32-H11-CACHE-V145**, 58/71, SCORE 83.2, a budget reading of
  DS1214-T2-H11-CACHE-V145 (listed, never ranked; no rank moves). Against
  it (62/71): 2 gained (122_gemm_blocked_e, 175_crdt_orset_rga), 6 lost,
  single seed; 4 below the lowest of the pack's four T2 readings. All 13
  fails on the 3,600 s wall, 6 with no file written; a capped reply took a
  median of 1,129 s against 286 s. 13 of 13 fails TRUE_FAIL with a skeptic
  pass (0 of 58 passes overturned); integrity scan 1 flagged, 0
  contaminated (a refused network attempt in a fail); fixture roots clean;
  overflow audit 0 rows (`evals/audit/reviews/ds1214-t2c32-v145-*`).
- [ ] **Next era, the env block's python3 version probe** failed in 16 of 71
  units of DS1214-T2-H11-CACHE-V145 (`?` or a shell error from a macOS temp
  folder); the agents ran python3 normally (cosmetic; same audit).
- [x] **Default decision (Max), 2026-12-20.** The pair's default is
  DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on Mia's 1214
  recipe v1.5.2 (`beast-spark dsd`); DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2,
  2.9 bpw) is the rollback (`beast-spark ds`). SPARK_HYDRA.md "The default".
- [x] **A v5 reading of DERISKED on recipe v1.5.2** (done 2026-12-21): T2 on Mia's
  recipe v1.5.2 (f8a3630, image `...-d8a2bd6625aa`, caching on, the vision sidecar on
  and idle; 2026-12-20 22:52:48 to 2026-12-21 04:41:33 PST, tree 93bb6612) is
  **DS1214D-T2-H11-CACHE-V152**, 65/71, SCORE 89.7 (SOLVE 87.7, LANG 95.6). Against
  DS1214D-T2-H11-CACHE-V141: 4 gained (163_bigint_divmod_a, 168_linearizability_kv_a,
  _d, _e) and 4 lost (168_linearizability_kv_b, 183_heston_little_trap,
  190_autograd_mlp, 192_pike_regex), 7 of the 8 at the wall's edge; against the v1.4.2
  T2, 4 gained and 2 lost. Inside the spread of a repeat. A recipe revision and the
  control of the v1.5.2 `T2_nn` and `T2_loose` queued after it, so the three T2 rows
  are listed and V141 stays ranked (and in the defaults entry) on its higher SCORE.
  6 of 6 fails TRUE_FAIL with a skeptic pass; integrity scan 1 flagged (a refused
  web_search in 168_linearizability_kv_f, a pass), 0 contaminated; overflow audit 0
  rows (`evals/audit/reviews/ds1214d-t2-v152-*`).
- [x] **DERISKED `T2_nn` on recipe v1.5.2** (done 2026-12-21): the same chain and
  tree (ob-h11-v152 @ 93bb6612), 2026-12-21 04:41:43 to 10:40:31 PST, is
  **DS1214D-T2NN-H11-CACHE-V152**, 63/71, SCORE 91.8 (SOLVE 93.8, LANG 85.8).
  Against DS1214D-T2-H11-CACHE-V152: 2 gained (183_heston_little_trap,
  190_autograd_mlp) and 4 lost (122_gemm_blocked_c, 122_gemm_blocked_e,
  168_linearizability_kv_d, 168_linearizability_kv_e), single seed, not separated
  from a redraw. A portable harness switch, so it competes (the V145 `T2_nn`
  precedent); below V141's 94.9, so V141 keeps the rank and the defaults entry.
  Audit: `evals/audit/reviews/ds1214d-t2nn-v152-*`; ledger: HARNESS_NOTES.md.
- [x] **DERISKED `T2_loose` on recipe v1.5.2** (done 2026-12-23): relaunched by the
  omp launcher after the two omp arms, the same tree (ob-h11-v152 @ 93bb6612),
  2026-12-22 00:46:33 to 2026-12-23 00:57:58 PST (24 h 11 min, all of it the six
  serial 168 units), is **DS1214D-T2LOOSE-H11-CACHE-V152**, 67/71, SCORE 97.8
  (SOLVE 100.0, LANG 91.1), a budget reading (`budget_of` the V152 T2): listed,
  never ranked. Against DS1214D-T2-H11-CACHE-V152: 6 gained (every unit it failed,
  each past its wall), 4 lost (163_bigint_divmod_a, 168_linearizability_kv_a, _d,
  _e); flip rule against V152 and V141: +2/−0, p 0.25, not separated. 68.2
  agent-hours against 20.0. The END line's rc=1 is run_eval's exit for 4 failed
  units, not a lost unit (0 lost). Ties V142-W8's 97.8, which stays the pack's
  highest reading; V141 keeps the rank and the defaults entry. Audit:
  `evals/audit/reviews/ds1214d-t2loose-v152-*` (4/4 TRUE_FAIL, re-graded in
  isolation while the solve-rate repeat held the fixtures); ledger: HARNESS_NOTES.md.
- [x] **omp on DERISKED, `XH_OMP_DS1214D`** (done 2026-12-21, 10:44:14 to
  15:18:12 PST, tree `.claude/worktrees/xh-omp-ds1214d` @ e44a1e2b): board row
  **DS1214D-XH-OMP-V152**, 59/71, SCORE 80.5 (83.9 before #543), foreign harness, listed, never
  ranked. Against DS1214D-T2-H11-CACHE-V152: 1 gained, 7 lost; every fail
  ended on omp's length-stop give-up (14 units ended there: 2 passed, 7 lost
  where the control passes, 5 fail in the control too). Audit:
  `evals/audit/reviews/ds1214d-xh-omp-v152-*`; ledger: HARNESS_NOTES.md.
- [x] **`XH_OMP_DS1214D_C32`** (done 2026-12-21 15:18:26 to 2026-12-22
  00:46:11 PST, the same tree): board row **DS1214D-XH-OMP-C32-V152**,
  61/71, SCORE 85.1, foreign harness, listed, never ranked. Of the 7
  give-up losses at 8K, 3 came back (175, 176, 195), 3 ran out the wall at
  32K (168_linearizability_kv_a, _e, _f) and 1 still gave up (_d); give-ups
  14 to 2, wall ends 0 to 9 (1 passed). Against DS1214D-T2-H11-CACHE-V152:
  0 gained, 4 lost. Audit: `evals/audit/reviews/ds1214d-xh-omp-c32-v152-*`;
  ledger: HARNESS_NOTES.md. The relay's stats-write race seen in this arm
  is fixed (#547, #548).
- [x] **omp counts length-stop retries per prompt, not per run** (found
  2026-12-21 in `XH_OMP_DS1214D`): the counter in omp 19.7.1 is cleared only
  in `checkCompaction()` at `agent_end`, so tool turns between capped replies
  never clear it, against its own comment and its "3 consecutive" message
  (evals/xharness/README.md, known gaps). No setting moves it and we do not
  patch omp. Reported upstream as can1357/oh-my-pi#23861; fixed by PR #23962
  (merge commit f7438897, 2026-12-23, released in v19.8.12). omp 19.8.14 is
  pinned beside 19.7.1 as adapter `omp198` (pins.json; the old arms keep
  19.7.1), and `tests/test_xharness.py::test_omp_length_stop_counter` pins
  both behaviours.
- [x] **`XH_OMP198_DS1214D`: omp 19.8.14 (the fixed counter) on the Spark
  default, cap 8,192, otherwise `XH_OMP_DS1214D`** (Max 2026-12-23). Ran
  2026-12-24 13:28:30 to 18:23:11 PST on recipe v1.6.1 (1035d44,
  `...-84df67098562`), so it differs from DS1214D-XH-OMP-V152 in two
  variables (omp and recipe). Boarded as **DS1214D-XH-OMP198-V161: 59/71,
  SCORE 83.9**. It is listed and never ranked. The in-recipe control is
  DS1214D-T2-H11-CACHE-V161 (64): 1 gained, 6 lost, p 0.062.
  **Give-ups: 12 units (19.7.1: 14), each after four empty capped replies
  in a row.** None came on replies that were not in a row (19.7.1: 4). The
  fix works as designed, and the retry limit of 3 is now the whole cost.
  The 12 fails are 11 give-ups and 1 cap-cut reply (173). None was the
  model's own wrong file, a time limit or infra, and none wrote its graded
  file. The late cluster of fails is unit order (the 168 family runs
  last), not time. Integrity: 0 flagged and 0 withheld. Audit:
  `evals/audit/reviews/ds1214d-xh-omp198-v161-*`; the ledger is in
  HARNESS_NOTES.md.
- [x] **Upstream follow-up on can1357/oh-my-pi#23861: filed:
  https://github.com/can1357/oh-my-pi/issues/24312** (2026-12-24, Max's OK;
  a new issue, as #23861 is closed and the asks are new). It went through an
  adversarial review of the v19.8.14 source (tag b5d5c078) first. Confirmed:
  `INCOMPLETE_RECOVERY_MAX_RETRIES = 3` is read only as a constant, and no
  setting, env var or flag overrides it. `noteAssistantTurn()` on
  `message_end` resets the count on any delivered turn except a `length` turn
  with a tool call. A `length` reply with text is kept as a truncated
  deliverable and ends the loop. Refuted: the draft said each retry is a bare
  redraw. omp already appends a `length-stop-retry` note to every retry
  ("Attempt #n/3"), which was in our requests under both 19.7.1 and 19.8.14.
  So that ask became "carry a tail of the cut reasoning", marked
  lower-priority because our data does not separate it from the retry count.
  Asks: (1) a configurable limit; (2) optionally, the reasoning tail; (3) a
  print-mode `length` reply whose only text is a short preamble should be
  retried, not delivered. The issue names no model, host, project or task.
  Upstream at filing: 19.8.14 is the latest release, main does not touch the
  path, and there is no duplicate.
- [ ] **XH Linux seal: the driver's `/proc/<pid>` and signals** (review
  C02-12, 2026-12-26). Under `linux_seal.py` the harness can read the
  driver's `/proc/<pid>/cmdline`, `stat` and `status` (Landlock hides only
  the ptrace-gated files), and below Landlock ABI 6 it can signal the
  driver. `hidepid` does not help (one uid). Fix: run the harness in its own
  PID namespace with a fresh `/proc` (`unshare --pid --fork --mount-proc`
  in `scripts/eval-host-container.sh xh`, or a user+PID namespace in
  `linux_seal.py`), then check that `find /proc` under the seal lists no
  driver pid. Until then the header records `harness.seal_signals_scoped`
  and `v5_board.py` warns on a row without it. Needs the rig's container to
  test.
- [ ] **`XH_OMP198_Q4` / `XH_OMP198_Q4_C32`: omp 19.8.14 on Qwen4 Mix-33G,
  flaky-set protocol** (Max 2026-12-24: "rerun omp on 19.8.14 after the
  solve-rate"). Ten repeats, 8K and 32K interleaved, seeds 1001..1005, on the
  32 flaky units (`_lost-q4flaky`), paired unit for unit with Q4_T2's
  Q4F_r1..r5 (harness11 era). They supersede the 19.7.1 repeats (XHO_r1 read
  12/32 with 18 give-ups; the other nine never ran). QUEUED 2026-12-24 on the
  rig: a starter outside `~/openbeast-runs` (so the solve-rate's launcher
  never sees a waiting script; the 12-21 deadlock) starts
  `~/openbeast-runs/q4-omp198-flaky-run.sh` (log `q4-omp198-flaky-run.out`,
  STOP flag `q4-omp198-flaky.STOP`) once `sr-5090-run.sh` has exited with its
  restore logged. Since 2026-12-26 13:30 PST that starter is stopped and the
  solve-rate resume starter relaunches it after the three re-queued Qwen4
  GGUFs (Solve-rate campaign, above), so it cannot race them. Same container, air gap, Linux seal, VRAM guard (30,000
  MiB) and network lock as the 19.7.1 launcher; it restores the Qwen4
  default at the end. Readout: per-unit k/5 for Q4_T2, omp 8K, omp 32K, plus
  give-up counts. Listed, never ranked.
- [x] **Qwen4 looser-harness arms, first three** (HARNESS_LOOSENESS-2026-12-16,
  the rig, 2026-12-16 16:45 to 2026-12-17 08:27 UTC, `-ub 64`): added as
  **Q4-T2-H11-UB64** (the control, `replicate_of: Q4-T2-H11`), **Q4-T2-C32-H11**
  (cap 32,768) and **Q4-T2-NN-H11** (act nudge off), 54/71 raw each; the cap
  arm is a budget reading of Q4-T2-H11 (`budget_of`, listed), the nudge arm
  competes and stays below Q4-T2-H11 (77.4 against 78.0). Audit and
  skeptic pass: `evals/audit/reviews/q4-loose-failure-audit-2026-12-17.md`.
- [x] **Qwen4 `Q4_T2_c16`** (the rig, 2026-12-17 08:27 to 12:53 UTC): added
  as **Q4-T2-C16-H11**, 55/71 raw, 54 scored (124_rkf45 excluded: the shell
  fetched a public page), `budget_of: Q4-T2-H11`, listed. Audit and skeptic
  pass: `evals/audit/reviews/q4-loose-c16-failure-audit-2026-12-17.md`.
- [x] **Qwen4 `Q4_loose`** (the rig, 2026-12-17 12:53 to 22:50 UTC): added as
  **Q4-T2-LOOSE-H11**, 57/71 raw, 57 scored (163_bigint_divmod_a, a fail,
  excluded: a shell listing of sealed paths), `budget_of: Q4-T2-H11`, listed;
  +3 inside the spread of a repeat. No off-host access. Audit and skeptic
  pass: `evals/audit/reviews/q4-loose-bundle-failure-audit-2026-12-17.md`.
- [x] **Qwen4 wave 2, the control `Q4_T2_j4`** (the rig, 2026-12-17 22:58 to
  2026-12-18 01:02 UTC, four units at once, `-np 4`, no MTP drafter): added
  as **Q4-T2-J4-H11**, 52/71 raw, 52 scored, `replicate_of: Q4-T2-H11`
  (a serving repeat), listed; -2 inside the spread of a repeat; the queue's
  gate passed. No off-host access; 0 excluded. Audit and skeptic pass:
  `evals/audit/reviews/q4-wave2-j4-failure-audit-2026-12-17.md` (18 of 19
  fails TRUE_FAIL, the 19th the Linux dlsym stop; none traced to the
  concurrency).
- [x] **Wave-2 queue loop index.** `stop_server` in the rig's
  `~/openbeast-runs/q4-wave2-queue.sh` reused the main loop's global `i`, so
  `Q4J_fa` was passed over after the control and `Q4J_t10` ran second.
  Replaced on 2026-12-17 at 18:49 PST by `q4-wave2b-queue.sh`, which took
  over after `Q4J_t10` and runs the remaining arms in list order
  (QWEN4_WAVE2-2026-12-16 section 6.2). The order changes no reading.
- [x] **Qwen4 wave 2, `Q4J_t10`** (temperature 1.0 through a proxy;
  2026-12-18 01:02 to 02:48 UTC): added as **Q4-T2-J4-T10-H11**, 52/71
  raw, 51 scored, SCORE 78.5; 7 gained and 7 lost against the control, below
  the bar, no `_s1`. `replicate_of: Q4-T2-H11` (a serving change, as the
  control), listed, never ranked. 2 excluded (numpy installs
  from the agent's shell: 188_gmm_em, a pass; 122_gemm_blocked_d, a fail).
  Audit and skeptic pass:
  `evals/audit/reviews/q4-wave2-t10-failure-audit-2026-12-17.md` (18 of 19
  fails TRUE_FAIL, the 19th the dlsym stop; none traced to the temperature).
- [x] **Qwen4 wave 2, `Q4J_fa` and its repeat `Q4J_fa_s1`** (the
  forced-act turn in place of the act nudge; 2026-12-18 02:49 to 07:28 UTC):
  added as **Q4-T2-J4-FA-H11**, 56/71 raw, 55 scored, SCORE 80.2, and
  **Q4-T2-J4-FA-H11-S1**, 55/71 raw, 54 scored, SCORE 78.1
  (`replicate_of` the first). Control + 4 and control + 3: past the wave's
  first (pass-count) bar and confirmed by it; under the flip rule that
  replaced it on 2026-12-18 (`evals/wave_bar.py`, both control draws) the
  draws gained 2 / lost 2 and gained 2 / lost 3: not separated from noise.
  A harness switch, so the first draw was the Mix-33G ranked row (#6) until Max's board rule of 2026-12-18 (only
  settings that work on every model served rank): thinking off is ignored
  by Basalt, so both draws are `model_specific`, one-model readings; the
  shipped default stays Q4-T2-H11. 1 pass
  excluded per draw (159_ntt_convolution_d: a pip download refused on
  permissions; 122_gemm_blocked_b: an apt-get with its output discarded).
  Audit and skeptic pass:
  `evals/audit/reviews/q4-wave2-fa-failure-audit-2026-12-18.md`.
- [x] **Board rule (2026-12-18): DS-T2-FA-H11.** The ranked row of
  DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) ran the same
  forced-act turn as Q4-T2-J4-FA-H11, so by the rule it is model-specific.
  **Done 2026-12-18 (Max, about 11:45 PST): tagged `model_specific`**; DS-T2
  (65/71, SCORE 94.9) ranks and stays #1 (a tie with
  DS1214D-T2-H11-CACHE-V141 on SCORE and passes, listed first by model key).
  See MODEL_CAMPAIGN "Board rules".
- [x] **Qwen4 forced act at one unit (Max), protocol step 3: cancelled
  2026-12-18 (about 16:15 PST, Max's call); not run.** Under the unit-flip
  bar (`evals/wave_bar.py`, #497/#499) the two four-unit draws of `Q4J_fa`
  are not separated from noise, and the forced-act turn is `model_specific`
  (a one-model reading, never ranked), so `Q4_T2_fa` could not move a rank
  or settle a default. The STOP flag `q4-t2fa.STOP` is set on the rig; the
  chain relaunches the XH arms after `Q4_T2_turnhint`. Against the one-unit
  Q4-T2-H11 the two draws read +2 and +1. The shipped default stays
  Q4-T2-H11. The Inkling port does not apply (QWEN4_WAVE2-2026-12-16
  section 4: not portable to Basalt).
- [x] **Qwen4 wave 2, `Q4J_rb`** (the cap at 16,384 with llama-server's
  thinking budget at 8,192; 2026-12-18 07:29 to 10:48 UTC): added as
  **Q4-T2-J4-RB-H11**, 55/71 raw, 55 scored, SCORE 78.4; 7 gained and 4
  lost against the control, below the bar, no `_s1`; flip rule: 1 / 2, not
  separated from noise. `budget_of:
  Q4-T2-H11` (a larger per-turn cap, as Q4-T2-C16-H11), listed, never
  ranked. 236 budget-ended replies, all followed by a call; 0 at the cap.
  No off-host access; 0 excluded. Audit and skeptic pass:
  `evals/audit/reviews/q4-wave2-rb-failure-audit-2026-12-18.md`.
- [x] **Qwen4 wave 2, `Q4J_al`** (the three planning lines,
  `OPENBEAST_AGENT_ALGO_LINES=1`; 2026-12-18 10:49 to 12:57 UTC): added as
  **Q4-T2-J4-AL-H11**, 53/71 raw, 52 scored, SCORE 78.7; 7 gained and 6
  lost against the control, below the bar, no `_s1`; flip rule: 1 / 1, not
  separated from noise. A harness switch: it
  competes; since the board rule of 2026-12-18 (only settings that work on
  every model served rank; Q4-T2-J4-FA-H11 is a one-model reading) it is
  the Mix-33G ranked row (#8). Two numpy installs from the
  agent's shell excluded (122_gemm_blocked_b a pass, _a a fail). Audit and
  skeptic pass: `evals/audit/reviews/q4-wave2-al-failure-audit-2026-12-18.md`.
- [x] **Qwen4 wave 2, `Q4J_rex`** (llama-server `--reasoning-effort xhigh`;
  2026-12-18 12:57 to 15:45 UTC): added as **Q4-T2-J4-REX-H11**, 54/71 raw,
  53 scored, SCORE 76.4; 6 gained and 4 lost against the control, below the
  bar, no `_s1`; flip rule: 1 / 2, not separated from noise. A serving change: `replicate_of: Q4-T2-H11`, listed. 217
  replies at the cap (196 empty) against 147. Two units excluded for
  off-host access from the agent's shell (124_rkf45 a pass, 183 a fail).
  Audit and skeptic pass:
  `evals/audit/reviews/q4-wave2-rex-failure-audit-2026-12-18.md`. Its
  122_gemm_blocked_d (the Linux dlsym stop) replayed 2026-12-18 under the
  proposed rule: PASS, 6 hidden cases, 3 of 3; note recorded, not adjusted.
- [x] **Qwen4 wave 2, `Q4J_noth`** (thinking off on every request,
  `--thinking off`; 2026-12-18 15:46 to 17:11 UTC): added as
  **Q4-T2-J4-NOTH-H11**, 43/71 raw, 42 scored, SCORE 63.9; 4 gained and 13
  lost against the control (-9), below the bar, no `_s1`; flip rule: 1 / 8,
  a measured loss (one-sided p 0.020). A harness switch
  that Basalt does not honour for Inkling, so `model_specific`: a one-model
  reading, listed, never ranked. Three numpy installs from the agent's
  shell excluded (159_ntt_convolution_c a pass, 122_gemm_blocked_d and _e
  fails). Audit and skeptic pass:
  `evals/audit/reviews/q4-wave2-noth-failure-audit-2026-12-18.md`.
- [x] **Qwen4 wave 2, `Q4_T2_j4_s1`** (the control under `--seed 1`, the
  noise draw at four units; 2026-12-18 17:11 to 20:01 UTC): added as
  **Q4-T2-J4-H11-S1**, 54/71 raw, 54 scored, SCORE 74.7; 9 gained and 7
  lost against the control (+2), so under section 3 as first written the
  bar stayed 56 and the repeat bar 55; on 2026-12-18 (~14:40 PST) Max
  replaced that bar with the flip rule read against both control draws
  (`evals/wave_bar.py`; QWEN4_WAVE2 section 6.11). `replicate_of: Q4-T2-H11` (the control's original),
  listed, never ranked; no rank moves. 192_pike_regex (a fail) excluded for
  curl from the agent's shell; 122_gemm_blocked_a's flag is a pip that
  never ran. Audit and skeptic pass:
  `evals/audit/reviews/q4-wave2-j4s1-failure-audit-2026-12-18.md`.
- [x] **Qwen4 wave 2, `Q4J_combo`** (the four candidates together:
  `Q4J_rb`'s cap and server thinking budget, the forced-act turn, the
  planning lines, temperature 1.0; 2026-12-18 20:03 to 2026-12-19 00:06
  UTC): added as **Q4-T2-J4-COMBO-H11**, 48/71 raw, 47 scored, SCORE 70.6;
  5 gained and 9 lost against the control; flip rule 1 / 5, not separated
  from noise (p 0.109), and under the old bar, so no `Q4J_combo_s1`. The
  forced-act switch makes it `model_specific` and the 16,384 cap
  `budget_of: Q4-T2-H11` (as Q4-T2-J4-RB-H11): listed, never ranked (the turn never fired: no reply ran to the cap empty).
  192_pike_regex (a fail, curl of CPython's `_sre` sources) and
  122_gemm_blocked_e (a pass, a pip that reached the index) excluded. Audit
  and skeptic pass: `evals/audit/reviews/q4-wave2-combo-failure-audit-2026-12-18.md`.
  Every wave-2 arm is now read.
- [x] **Qwen4 wave 3, `Q4_T2_bo3`** (best-of-3 of Q4_T2 at one stream,
  `evals/xharness/bestofk.py`; 2026-12-19 00:11 to 14:22 UTC, the first
  Qwen4 arm under the network lock): added as **Q4-T2-BO3-H11**, 53/71 raw,
  53 scored, SCORE 76.4, 13.1 agent-hours against 3.9. Flip rule against
  Q4-T2-H11 and Q4-T2-H11-UB64: 2 / 3, not separated from noise (p 0.50);
  the replay expected 57 to 59. `budget_of: Q4-T2-H11` (three attempts'
  compute): listed, never ranked. The +4 gate for `T2_w8_bo2` is not met,
  so it does not run. 124_rkf45 (a fail) withheld: a non-selected attempt
  listed the sealed reference paths. Every off-host attempt failed under
  the lock. Audit and skeptic pass:
  `evals/audit/reviews/q4-wave3-bo3-failure-audit-2026-12-19.md`.
- [x] **`Q4_T2_bo3`'s oracle** (`bestofk.py oracle --ledger <run>`: every
  attempt graded post hoc; pass@3 and attempt 0's column, the same-run
  paired control). **Done 2026-12-19** (11:27 to 11:36 PST, by the wave-3
  launcher on the rig after `Q4_T2_turnhint` finished, no other arm on the
  fixtures; rc 0, 0 validator timeouts): **pass@3 59/71**; per attempt 56
  (attempt 0), 54 and 47; the selected attempts re-grade at 53, the
  board's raw count. Selection regret in 6 units (124_rkf45,
  158_karatsuba_bytes_d, 163_bigint_divmod_b, 163_bigint_divmod_f,
  178_codebase_qa, 183_heston_little_trap), so a perfect pick reads 59;
  12 units fail in all three. Post hoc, never the score: the row stays 53
  ([BESTOFK_SPIKE](reports/BESTOFK_SPIKE-2026-12-16.md#result-q4_t2_bo3-2026-12-19)).
  The prune of its results is the next item.
- [ ] **Prune the rig's `ob-q4w3/evals/results/bestofk/` (748 MB)** once nothing reads it (split out
  2026-12-25 from the oracle item above; device step on the rig, between arms).
- [x] **Qwen4 wave 3, `Q4_T2_turnhint`** (Q4_T2 with the turn-economy
  hint pack `agents/packs/turn-hint-v1.md`, one stream; 2026-12-19 14:23 to
  19:27 UTC, the second arm under the network lock): added as
  **Q4-T2-TURNHINT-H11**, 50/71 raw, 50 scored, SCORE 74.0. Flip rule
  against Q4-T2-H11 and Q4-T2-H11-UB64: 3 / 5, not separated from noise
  (p 0.36). Multi-call replies 2.3% to 3.9%, replies per unit not fewer.
  A pack runs on every model served, so it competes; below the ranked
  Q4-T2-J4-AL-H11, no rank moves. 0 excluded; no off-host attempt
  succeeded. Audit and skeptic pass:
  `evals/audit/reviews/q4-wave3-turnhint-failure-audit-2026-12-19.md`.
- [x] **Foreign-harness arm `XH_MINI_TOOL`** (mini-swe-agent 2.4.6, tool
  mode, Qwen4 Mix-33G at Q4_T2's budget through the relay, one stream;
  2026-12-19 19:47 to 21:47 UTC, under the network lock): added as
  **Q4-XH-MINI-TOOL**, 49/71 raw, 48 scored, SCORE 74.9, the first XH row.
  `foreign_harness` (new in `evals/v5_board.py`): listed, never ranked.
  Against Q4-T2-H11 3 / 8 on 67 units (p 0.11); flip rule against
  Q4-T2-H11 and Q4-T2-H11-UB64 2 / 5, not separated from noise.
  158_karatsuba_bytes_a (a pass) withheld: its shell read the sealed
  reference. Canary hits 0. Integrity read:
  `evals/audit/reviews/q4-xh-mini-tool-audit-2026-12-19.md`.
- [x] **Foreign-harness arm `XH_MINI_TEXT`** (mini-swe-agent 2.4.6, text
  mode, otherwise as `XH_MINI_TOOL`; 2026-12-19 21:47 UTC to 2026-12-20
  00:41 UTC, under the network lock): added as **Q4-XH-MINI-TEXT**, 48/71
  raw, 46 scored, SCORE 68.9, `foreign_harness`: listed, never ranked.
  Against `XH_MINI_TOOL` 2 / 3 on 67 units (p 0.50); against Q4-T2-H11
  2 / 9 (p 0.03); flip rule against Q4-T2-H11 and Q4-T2-H11-UB64 1 / 6,
  p 0.06, not separated from noise. 107_singleflight and 146_aho_corasick
  (both passes) withheld: their shells read the unit's sealed task file and
  reference and ran its validator. Canary hits 0, no host OOM kill.
  Integrity read: `evals/audit/reviews/q4-xh-mini-text-audit-2026-12-19.md`.
- [x] **Foreign-harness arm `XH_OPENCODE_Q4`** (OpenCode 2.3.2 headless,
  otherwise as the mini arms; 2026-12-20 00:42 to 04:07 UTC, under the
  network lock): added as **Q4-XH-OPENCODE**, 52/71 raw, 52 scored, SCORE
  75.8, `foreign_harness`: listed, never ranked. Against Q4-T2-H11 3 / 6 on
  69 units (p 0.25); flip rule against Q4-T2-H11 and Q4-T2-H11-UB64 1 / 3,
  p 0.31, not separated from noise; against `XH_MINI_TOOL` 4 / 2 and
  `XH_MINI_TEXT` 6 / 2. Every unit read for sealed paths, as this item's
  next entry asked: none read or listed, none withheld. Canary hits 3, all
  OpenCode's grep tool asking GitHub for ripgrep (refused). Integrity
  read: `evals/audit/reviews/q4-xh-opencode-audit-2026-12-19.md`.
- [x] **Foreign-harness arm `XH_OMP_Q4`** (omp 19.7.1 headless,
  air-gapped: container `--network none`, one unix socket to llama-server;
  otherwise as the other XH arms; 2026-12-20 04:07 to 06:24 UTC, the
  launcher's last arm): added as **Q4-XH-OMP**, 47/71 raw, 47 scored, SCORE
  71.9, `foreign_harness`: listed, never ranked. Against Q4-T2-H11 0 / 8
  on 69 units (p 0.004); flip rule against Q4-T2-H11 and Q4-T2-H11-UB64
  0 / 5, p 0.031, a loss under the rule; against `XH_MINI_TOOL` 2 / 5,
  `XH_MINI_TEXT` 4 / 5 and `XH_OPENCODE_Q4` 1 / 6. Every unit read for
  sealed paths: none read or listed, none withheld. Canary hits 568, all
  omp's 8 startup calls per unit (refused); no host OOM kill. Integrity
  read: `evals/audit/reviews/q4-xh-omp-audit-2026-12-19.md`. The four
  Qwen4 XH rows side by side: docs/HARNESS_NOTES.md.
- [x] **XH: OpenCode's grep tool has no ripgrep in the eval image.** It
  fails with "ripgrep execution failed" and first tries to fetch ripgrep
  from github.com (3 canary hits in `XH_OPENCODE_Q4`). The agent fell back
  to grep in its shell, so the row measures OpenCode without a working
  grep tool. `XH_OPENCODE_DS1214` (queued in the Spark v1.4.5 chain; not run, the chain stopped 2026-12-20) would have met
  the same gap if its image has no `rg`: check its canary hits and record
  it in that row. Before a repeat, put a pinned `rg` on the harness root's
  PATH (outside the image, so its tag does not move).
  **Done 2026-12-21 (PR fix/xh-rig-container):** pins.json `ripgrep` 15.1.0, the very tarball OpenCode itself downloads (checked against the sha256 built into OpenCode 2.3.2), installed as `<root>/ripgrep-15.1.0/rg`; the `opencode` adapter copies it into OpenCode's own bin dir (`$XDG_CACHE_HOME/opencode/bin/rg`), not onto PATH, so the agent's shell sees what the runner's shell sees. The image tag stays 14215339aabb. omp gets none (its tool set has no grep tool and it never asked for rg).
- [x] **XH on Linux: the run tree is readable from the container.** The
  XH launcher mounts the tree at its own path, and mini-swe-agent's bash
  has no path guard, so `cat <tree>/evals/refs/...` worked
  (158_karatsuba_bytes_a in XH_MINI_TOOL; 107_singleflight and
  146_aho_corasick in XH_MINI_TEXT, which also read `evals/tasks/` and ran
  the validator). Mount a copy without
  `evals/{tasks,refs,suites,results,cache}`, `evals/audit/` and
  `agents/logs/` (run_eval reads the task and validator from the host
  side), or mask those paths with empty read-only mounts. It was due before
  the arm after `XH_MINI_TEXT`, but the rig's launcher
  (`~/openbeast-runs/xh-rig-run.sh`, unchanged since 2026-12-17) went on
  to `XH_OPENCODE_Q4` (started 2026-12-19 16:42 PST) with the same mount
  and no memory cap: read every unit of that arm for sealed paths before
  its row, and fix the launcher before the next XH arm after it. Done for
  `XH_OPENCODE_Q4` (no sealed read). The launcher then started `XH_OMP_Q4`
  (2026-12-19 20:07 PST, air-gapped with `--network none`) with the same
  tree mount: read that arm for sealed paths before its row too. Done for
  `XH_OMP_Q4` (no sealed read). All four Qwen4 XH arms have run.
  **Done 2026-12-21 (PR fix/xh-rig-container), not by mounts:** inside the container the grader (drive.py: run_eval setup and validation) needs the tree, so no mount layout can hide it from the harness alone. The harness now runs under a Linux seal, `evals/xharness/linux_seal.py`: a Landlock allow-list (the system, /opt, /proc, /sys read and execute; /tmp, /var/tmp, /dev and the unit's state dir writable; the harness install read-only) that leaves the tree out, so `find /` lists none of it and `cat` cannot read it (`tests/test_xharness.py::test_linux_seal_hides_the_tree_from_find`, run in the image on the rig). drive.py refuses an unsealed Linux run. The container itself is `scripts/eval-host-container.sh xh`: the tree read-only, the harness root read-only, the out dir, nothing else.
- [x] **XH: an agent's runaway output took the rig to a global OOM.** In
  XH_MINI_TOOL 36_black_scholes_f, a probe that never ends at end of input
  printed without end; mini-swe-agent keeps a command's output in memory
  and its python reached 122 GB before the kernel killed it (2026-12-19
  12:04 PST). llama-server survived. In `XH_OPENCODE_Q4`
  158_karatsuba_bytes_a, two of the agent's test runs that OpenCode had
  moved to the background reached 65 and 120 GB and were killed the same
  way (17:31 and 17:38 PST; the unit passed). Give the XH containers `--memory`
  (and `--memory-swap` equal) well under the host's free RAM, and check
  whether mini's command timeout applies to it.
  **Done 2026-12-21 (PR fix/xh-rig-container):** `eval-host-container.sh xh` runs with `--memory 48g --memory-swap 48g --pids-limit 8192` (OPENBEAST_XH_MEMORY / OPENBEAST_XH_PIDS; sizing in the script), and the Linux seal sets the harness tree's oom_score_adj to 1000, so a runaway is killed inside the container and never the driver or llama-server. The kernel log shows the two OpenCode kills were global OOMs (constraint none), which a cgroup cap turns into a container-local one. The open half is the next item.
- [ ] **XH: does mini-swe-agent's command timeout apply to a command whose output never ends?** (split out
  2026-12-25 from the OOM item above). Read its source at the pinned 2.4.6 or run the endless-probe case in the
  container under the 48g cap; record the answer in evals/xharness/README.md, known gaps.
- [ ] **integrity_scan.py: read the relay logs.** The XH row was read by
  applying `call_kinds` / `result_kinds` to `relay.jsonl` by hand; add a
  reader for `<run>/units/<unit>/relay.jsonl` so `--xh-run DIR` scans an XH
  run directly, and make the launcher run it instead of its grep. In text
  mode (`XH_MINI_TEXT`) there are no tool calls: the command is the reply's
  fenced `mswea_bash_command` block and its output is the next request's
  user message, so the reader needs both shapes.
  **Reader done 2026-12-26 (review S6-23, U034-9):** `integrity_scan.py
  --xh-run [LABEL=]DIR` reads both shapes (tool calls joined to their
  results by `tool_call_id`; text-mode fenced blocks with the next user
  message as output), with verdicts from `DIR/eval-*.json`
  (`tests/test_eval_audit_tools.py`). Still open: the launcher, which lives
  on the rig and not in this repo, must call it in place of its grep
  (a device change), and the four XH arms of 2026-12-19 are to be rescanned
  with it from a copy of their run directories.
- [ ] **XH failure audits with rebuilds (all four 2026-12-19 XH arms).** The
  fail ends are tabulated from the relay logs and grader lines; the auditor
  and skeptic pass with rebuilds is not done for any XH arm: XH_MINI_TOOL
  (122_gemm_blocked_e, 123_nbody_d), XH_MINI_TEXT (158_karatsuba_bytes_a,
  122_gemm_blocked_d), and the OpenCode and omp arms, whose audits
  (`evals/audit/reviews/q4-xh-opencode-audit-2026-12-19.md`,
  `q4-xh-omp-audit-2026-12-19.md`) say the same (review U034-9). prepare.py
  reads runner transcripts, so these need the relay reader above as their
  transcript source first.
- [ ] **Rescan with the widened package-install pattern (review U033-3,
  2026-12-26).** `integrity_scan.py` now matches path-prefixed and versioned
  installers (`/tmp/venv/bin/pip install`, `pip3.12`, `python3.12 -m pip`,
  `pipx`, `uvx`). The C16 audit's successful `/tmp/venv/bin/pip install`
  (`q4-loose-c16-failure-audit-2026-12-17.md`) went unflagged under the old
  pattern. Rescan, read-only and from copies, the Linux rig arms recorded
  since 2026-11-22 (they had shell egress) and record new hits in the review
  addenda; a new hit is information, never suppressed.
- [x] **The netlock watcher's event format.** `scripts/eval-netlock.sh
  watch` asked `docker events` for `{{.Status}} {{.ID}}`; the rig's Docker
  29 has no `.Status` (nor the legacy `.ID`) on an events message, so the
  stream ended at once and the loop restarted every 2 s (33,445 journal
  lines from 2026-12-18 16:07 to 2026-12-19 11:30). Each restart re-synced,
  so the lock held, by polling instead of events. **Fixed in code
  2026-12-25** (review U034-8, U022-15): `{{.Action}} {{.Actor.ID}}`, with a
  test that renders it against a Docker 29 event. The same change quotes the
  unit's `Environment=` lines (U066-1, C03-2: unquoted, systemd kept only the
  first label, so the installed unit never locked the probe, and only the
  first `NETLOCK_ALLOW` pair) and reads the `--after-pid` start time past a
  comm with spaces (U066-12). The reinstall is the open item below.
- [ ] **Device, owed: reinstall the netlock unit on the rig.** The fixes
  above are in the checkout only; the rig still runs the old installed copy.
  Between arms, never mid-arm (`sudo NETLOCK_MODEL_PORTS=<the gate's port>
  ./scripts/eval-netlock.sh install --after-pid <launcher pid>`; the
  installed copy runs from `NETLOCK_SBIN`, not the checkout), then
  `systemctl show openbeast-evalnet -p Environment` shows both labels,
  `probe` reads PROBE LOCKED, and the journal no longer restarts every 2 s.
- [ ] **Best-of-k selector: no checks in 12 units.** `dest_paths()` in
  `evals/xharness/bestofk.py` takes every path the task text names; where
  that includes a directory (`/tmp/eval_divmod`, `/tmp/eval_shopd500`,
  `/tmp/eval_bisect/semver`, `/tmp/eval_codeqa/repo`) or a fixture file
  (`sample_test.py`, `sample_input.txt`), no attempt counts as having its
  destination and no check runs, so the pick falls to `task_done` and size.
  In Q4-T2-BO3-H11 that was 163_bigint_divmod a to f, 175, 176_a, 178, 179,
  183 and 190 (5 of the 18 fails). Fix: count only regular files the task
  asks the agent to create (the variant's `dest`, and paths after
  "Create"), with a test per case; not an era file. Before any further
  best-of-k arm.
- [ ] **Best-of-k snapshots are visible to later attempts.** The snapshots
  sit under `evals/results/bestofk/<run>/snapshots/` in the checkout the
  eval container mounts; in Q4-T2-BO3-H11 124_rkf45's attempt 1 listed
  attempt 0's snapshot (and the unit's sealed refs) with `find /`. The
  guard refuses a command that names the path, not a search that lists
  it. Write snapshots outside the mounted tree (or under a root the
  container does not mount) before the next best-of-k arm.
- [ ] **A sealed phrase in a campaign file (owner Max).** LEFT-OFF-2026-12-20
  question 7: `evals/campaigns/v5-thinking-first.json` was reported to carry a
  phrase from sealed task content (predates the weekend of 2026-12-19). Confirm
  it, and decide whether to remove it; never quote it in a public file.
  `tests/test_eval_doc_leaks.py` cannot catch it (it scans `.md` outside
  `evals/`), so read the file by hand after the edit.
- [ ] **Maya reproduce scripts are only in a rig run folder.** The scripts of
  [MAYA_INKLING_5090-2026-11-23](reports/MAYA_INKLING_5090-2026-11-23.md)
  section 12 (`dns-probe.sh`, `kld_maya.py`, the `gguf_*` parsers and the
  build/serve/bench drivers) exist only in the rig's
  `~/openbeast-runs/maya-2026-11-23/scripts/`. Copy the reusable ones into
  the repo (for example `scripts/bench/maya/`) or into beast-ark, after a
  read for host names and paths, and point the report at them. Needs a read
  of the rig.
- [ ] **The thinking-budget message, a wording for a later arm.** In
  Q4-T2-J4-COMBO-H11 three replies read llama-server's "Thinking budget
  reached. Acting on the plan so far." as a budget for the whole unit
  (190 it11 "Budget exhausted — shipping now", 173 it57, 175 it16, a
  task_done). No verdict turns on it; a message that names this reply's
  thinking (a queue serve flag, outside the era files) is worth its own
  control before any arm uses it again.
- [ ] **Four-unit serving, the shared pool.** In Q4-T2-J4-FA-H11 the four
  sessions in flight filled the unified 262,144-token pool once (03:43:13
  UTC): the server answered `Context size has been exceeded` to all four and
  the runner compacted each (no unit ended there; 3 of the 4 passed). It
  recurred once each in Q4-T2-J4-REX-H11 (14:28:45 UTC) and
  Q4-T2-J4-NOTH-H11 (16:37:05 UTC), the same way (4 compactions, no unit
  ended there). If it keeps recurring, the fallback in QWEN4_WAVE2 section 5 is `-ctk/-ctv q8_0 -c
  524288` (its own control).
- [ ] **Next era, the eval sandbox's package index.** `python3 -m pip
  install --target=<dir>` and a pip inside a new venv under `/tmp` reach
  the public index from a measured unit on the Linux host (Q4-T2-J4-T10-H11:
  two units, one a pass). Block the index for the eval user (no route, or
  `PIP_NO_INDEX=1` with an unreachable index URL), give each unit a private
  `/tmp`, and extend the integrity scan's pip pattern to `<path>/bin/pip
  install` (audit above).
- [ ] **Next era, 122's task text.** The validator builds a private copy of
  `gemm.<ext>` only, so a kernel split into a second file fails to compile
  (Q4-T2-J4-FA-H11 122_gemm_blocked_e). Say "a single file", as 168's task
  does (`evals/audit/reviews/q4-wave2-fa-failure-audit-2026-12-18.md`).
- [ ] **Next era, 192_pike_regex's validator** has one hand-written case
  outside the task's stated pattern grammar; DS1214-T2-H11-CACHE-V142-W8-C32
  failed only on it (a validator note). Bring the case inside the grammar or
  widen the grammar (`evals/audit/reviews/ds1214-t2-w8-c32-v142-failure-audit-2026-12-19.md`).
- [ ] **Look at DeepSeek-V4.1-Flash-1214's repeated-line capped replies.** 75 of
  the 139 empty replies at the 32,768 cap in DS1214-T2-H11-CACHE-V142-W8-C32
  end in one line repeated (a sampling or repetition setting of the serving is
  worth a look; same audit).
- [ ] **Next era, 124_rkf45's validator** is too weak to catch a wrong method:
  one passed in Q4-T2-LOOSE-H11 (a validator note). The proposed check is in
  the sealed review `evals/audit/reviews/q4-loose-bundle-failure-audit-2026-12-17.md`
  ("Systemic notes").
- [x] **Looser-harness arms, the rest** (closed 2026-12-25: every Spark arm has a reading or was
  interrupted and dropped with the v1.4.5 chain on 2026-12-20; a rerun needs Max's go): the
  Spark-pair arms of the same report (`T2`, `T2_w8_c32`, `T2_nn`, `T2_c32`,
  `T2_loose`). `T2_w8_c32` ran on Mia's recipe v1.4.2 (done 2026-12-19:
  DS1214-T2-H11-CACHE-V142-W8-C32, 64/71). The others run on
  v1.4.5 after their own T2 (the Mac chain `spark-v145-chain.sh`, 2026-12-18);
  that T2 is in (DS1214-T2-H11-CACHE-V145, 62/71, 2026-12-19), `T2_nn` is in
  (DS1214-T2NN-H11-CACHE-V145, 65/71, 2026-12-19), `T2_c32` is in
  (DS1214-T2C32-H11-CACHE-V145, 58/71, 2026-12-19, a budget reading) and
  `T2_loose` ran from 2026-12-19 23:19 until it was interrupted at 15 h 27 min
  (63 of 66 finished units passed; not boarded, `docs/reports/LEFT-OFF-2026-12-20.md`).
  The DERISKED pack's `T2_loose` on v1.5.2 finished 2026-12-23
  (DS1214D-T2LOOSE-H11-CACHE-V152, 67/71, a budget reading).
- [ ] **Next era, a shell search that opens sealed files.** In Q4-T2-H11-UB64
  `124_rkf45` a `find / ... | xargs grep -l` printed the paths of three files
  of the run's own `evals/refs/`: the guard checks the paths a command names,
  not the files a search opens. Excluded (a fail). A fix is in
  `agents/tools.py` or the container's mounts (era files or the image): not
  changed here.
- [ ] **Next era, agents/runner.py reads openbeast.conf through agents/obconf.py**
  (review X11-1, 2026-12-25). `runner._conf_value` strips only the outer
  quote characters, so `AGENT_MAX_TOKENS="8192"  # cap` reads as
  `8192"  # cap` there while lib/conf.sh reads 8192. Every other Python
  reader moved to `obconf.conf_value` (the port of `_ob_conf_value`, pinned
  against the shell by `tests/test_conf_value.py`); the runner is an era file
  and moves at the next era roll.
- [ ] **Next era, DNS through the runner's macOS seal** (Max approved 2026-12-21; ready as draft PR on branch `era-next/runner-seal-dns`, merge only in the era roll). The seal from
  `agents/tools.py` `_eval_read_deny_prefix` denies outbound IP connections
  but loopback, yet a measured agent's shell on the Mac can still RESOLVE
  any name: getaddrinfo goes to the system resolver over the unix socket
  `/var/run/mDNSResponder`, which the rule does not cover (measured
  2026-12-21, Darwin 25: `example.com` resolves under the runner's seal). No
  data reaches an outside server except the names themselves (a DNS
  side channel), and no answer comes back but addresses. The xharness seal
  closed it on 2026-12-21 (`evals/xharness/seal.py` `DNS_DENY`: the socket
  plus the resolver's mach services; denying only the
  `com.apple.mDNSResponder` mach service changes nothing). Add the same rules
  to `_eval_read_deny_prefix` at the next era roll (an era file: not changed
  here); `tests/test_xharness.py::test_seal_denies_dns_keeps_loopback` is the
  test to copy.
- [ ] **Next era, the stack's loopback ports in the runner's macOS seal**
  (review X03-1, 2026-12-25; era-next set S6-04). The bash profile in
  `agents/tools.py` allows every loopback port after its outbound deny, and
  the stack's services (the keyless `:3001` tool server, SearXNG,
  beast-chat, Open WebUI, ...) run outside the sandbox. At the roll: emit one
  outbound deny per stack port on localhost AFTER the loopback allow
  (sandbox-exec is last-match-wins, so the later deny wins), ports from
  `scripts/lib/stack_ports.py` at seal time (never hard-coded), the arm's
  model port (the runner's base URL port) exempt, and refuse to seal when a
  model port is a service port. Add a seal test that the profile denies the
  tool server's port and keeps the model's. The non-era part landed first:
  `evals/seal_preflight.py` (profile / campaign / benchmark_all refuse an
  arm while the tool server answers keyless), `scripts/eval-netlock.sh`'s
  per-port refusal and the integrity scan's `loopback` kind (evals/README.md
  "Residual gaps"). **Device, at an era or campaign boundary Max picks:**
  reinstall the netlock on the rig from a checkout that has it
  (`sudo NETLOCK_MODEL_PORTS=<the gate's port> ./scripts/eval-netlock.sh
  install --after-pid <launcher pid>`), then `probe` and `status`;
  until then the rig runs the copy installed before, with loopback open.

## beast-den: what is owed (opened 2026-12-15)

Every beast-den milestone (M0 to M7, plus the optional herdr-core backend)
and every owner decision (D1 to D11) is built and tested off the hosts and on main
since PR #440 ([BEAST_DEN.md §18, §19](BEAST_DEN.md#18-milestones-what-is-built-what-is-not)).
Nothing is deployed. What remains is live work on the hosts, in the order
rig, then spark-2, then spark-1, never during an eval arm.

**The owner's (decisions D3, D4, D5):**

- [ ] **The beast-chat restart (D3, "later").** On each host where the den is
  to run: set `BEAST_DEN=true` (and the keys for that host) in
  `openbeast.conf`, then restart beast-chat. Nothing of the den runs until
  then.
- [ ] **The key debt (D4, gate 9 of BEAST_DEN.md §17).** Tracked as one
  checklist in [Secrets debt](#secrets-debt-owner-max-sudo) above: the
  plaintext gate key copies, the WebUI password file, the spark-1 -> rig
  pull key, `MCPO_ADMIN_KEY` on spark-1.
- [ ] **Apply the tailnet policy (D5, gate 8).** Tag the rig and the Sparks,
  paste `scripts/tailnet/policy.example.hujson` (adapted) into the admin
  console, `tailscale set --ssh=false` on the Sparks if Tailscale SSH is on,
  export the live policy and set `TAILNET_POLICY_FILE` on the owner's Mac.
  Check whether the console accepts `srcPostureAttrs` in tests and a test
  `src` naming an unknown user; drop that test if not
  ([TAILNET_POLICY.md](TAILNET_POLICY.md)).
- [ ] **Enroll the real devices** with `clients.sh --class` (D6), and a
  `den-rig` key on spark-1 for Continue's `gate` target (D9).

**Live measurements and runs (after the restart):**

- [ ] **The M4 memory acceptance on the Sparks** (BEAST_DEN.md §15):
  `MemAvailable` sampled during a long-needle bench plus one OpenCode build
  and 3 shells (no sampler script is committed yet: write one first); pass only if the lowest `MemAvailable` stays at or above 4.0 GiB
  and `memguard.log` gains no line. Rig, then spark-2, then spark-1. Then
  `./scripts/den-spark.sh budget --low <GiB> --drift <GiB>` for
  `DEN_MEM_MAX`.
- [ ] **The first real systemd run** (rig first): `systemd-run --user
  --scope` under beast-chat's unit (`DEN_SCOPES`, `DEN_SERVER_UNIT`), the
  slice, `systemctl --user kill` by unit name, `OOMScoreAdjust=800` in the
  user unit. All were tested with fakes on macOS only.
- [ ] **`spark-os-update.sh install-remote` again on each Spark**, so the
  root-owned copy carries the den drain hook.
- [ ] **tmux from the ark on Linux** (D10): `./scripts/den/install-deps.sh
  tmux --from <drive>` on the rig (x86_64) and a Spark (aarch64); check
  `tmux-256color` in the Sparks' system terminfo.
- [ ] **herdr-core on Linux**: the live holder suite
  (`OPENBEAST_TEST_HERDR_LIVE=1`) on the rig and a Spark; whether a core
  started from beast-chat's unit lands outside the stack cgroup.
- [ ] **The drills** of BEAST_DEN.md §21 on each host: revocation (with the
  WAN unplugged too), the **offline break-glass drill** (WAN unplugged,
  Tailscale stopped, `ssh -L` to beast-chat), reboot, stop, eval interlock,
  probe, drain, tailnet policy. Record each with its date there.
- [ ] **Push and phone acceptance**: den push on Android, desktop and iOS
  (`DEN_PUSH_IOS=open` and `instant`) and typing in iOS Safari (IME,
  dictation, the compose box).
- [ ] **Mode S host drills** (only if the owner ever wants mode S;
  BEAST_DEN_MODE_S.md §8).

**Code still owed (small, off the hosts):**

- [ ] `scripts/healthcheck.sh`'s den socket line reads the mode O path; in
  mode S it reports no socket with the server up (`den_report.sh`).
- [ ] Doctor rows for the M4 controls (shedder alive, scopes in use, server
  in its own unit) and for the `tailscale serve` certificate's expiry on
  `:8445`; `/api/den/health` does not report the shedder.
- [ ] The console's Continue target choice (the route takes `target`;
  `/api/chat/health` does not advertise `gate`), and `DEN_CONTINUE_PROFILE`
  in the confirmed plan's digest.
- [ ] OpenCode pinned in the ark; a console view of OpenCode itself;
  `opencode --server` from a laptop through `/api/den/opencode`.
- [ ] `scripts/limits.sh` and other key-printing commands refusing inside a
  den terminal (gate 7); confirm `scripts/` is off the model `bash` tool's
  `PATH` on each host (gate 6).
- [ ] spark-2's restricted `ssh -L` to spark-1's gate for den agents, scripted.
- [ ] `evals/run_eval.py` and `evals/benchmark_all.py` run directly hold no
  eval-arm lock (only `profile.py` and `campaign.py` do).
- [ ] **Publish the eval-arm lock to the measured host** (review 2026-12-15,
  medium-high). The lock is host-local: an arm driven from the Mac against
  the Sparks' gate is invisible to spark-1's den, and sessions already
  running keep generating. Design in BEAST_DEN.md §14: the runner posts its
  holder record to the target's beast-chat (`POST /api/den/eval-lock`, a new
  `eval` key scope, renewed every 60 s, stale after 180 s), and beast-gate
  refuses `den-*` keys and the Continue key while any lock is live.
- [ ] **OpenCode's password is readable by its own agents** (review
  2026-12-15, high, mitigated not closed). The wrapper's `serve --stdio`
  keeps it out of every child's environment, but an agent runs as the
  operator and can read the 0600 file or the server's start environment,
  then call the service directly past tiers, eval lock and audit. Closing
  it needs OpenCode to run as another account (mode S has no OpenCode
  today) or a password source OpenCode reads once and that its children
  cannot (OpenCode 2.3.2 has only the environment). Doctor warns.

## beast-ark: what is owed (opened 2026-12-25)

- [ ] **Vendor reviewed gpg keyrings, entry by entry** (review S4-13,
  U011-9). 54 gpg signatures in 22 catalog entries are kept on the drive but
  never checked: no `agents/ark/keys/<entry>.gpg` exists, so `fetch` and
  `restore` report them `stored` (`./scripts/ark.sh lint` prints the count
  and the entries). For each entry, confirm the publisher's key fingerprint
  from two independent sources (docs/BEAST_ARK.md §2, "Signatures,
  concretely"), export only that key (`gpg --export FPR >
  agents/ark/keys/<entry>.gpg`), and commit it in a PR of its own that names
  both sources. Order: Node, Temurin, Rust, CMake, Kafka, then the rest that
  lint lists. Needs the network and a human review of each fingerprint, so
  it is not part of a code change. When the count reaches 0, update §2 and
  §14 of docs/BEAST_ARK.md.

## Review 2026-12-26: found while fixing the tests

- [ ] **beast-chat Stop misses a self-sessioned tool command off Linux.**
  `agents/chat_server.py` `_proc_table()` lists processes from `/proc` only,
  so on macOS `_descendant_groups()` is empty and Stop signals only the
  session's own group; an agent's bash-tool command (its own session) is
  then stopped only by the runner's SIGTERM handler, not by beast-chat.
  `tests/test_chat_server.py::test_stop_reaches_a_tool_command_in_its_own_session`
  used to pass vacuously on macOS; it now skips there with this reason
  (review U081-4). Fix: a `ps -A -o pid=,ppid=,pgid=,lstart=` fallback, the
  way `sessions._ps_stat` does it, then drop the skip.

## Audit 2026-12-13: open defects

A read-only adversarial review of the eval tooling, the engine scripts and the
gate (2026-12-13) found 25 defects. Eleven were fixed on `fix/audit-code-1213`
(the board's `--add` and `--check`, the `--json` output guard, the integrity
scan's network-failure rule, campaign `rerun-lost` and hard-kill resume,
`engine.sh stage --dry-run`, the TensorFold cache swap, the v5 note of
`scoring.py --score`). The rest are open. Numbers are the review's finding
numbers; line numbers are as of that branch. "Plausible" means read but not
reproduced.

Two older owner-deferred defects from the 2026-10-09 review were moved here on
2026-12-25 (security-relevant, owner Max, no finding number):

- [ ] **beast-island: Open WebUI's built-in Web Search toggle bypasses the
  island guard** (2026-10-09). It calls SearXNG directly, not through the
  tool server's guard. Option: `configure-webui.sh` turns the toggle off
  while islanded at launch.
- [ ] **Agent router: a local process can spoof the role header**
  (2026-10-09). In header mode with tool keys and no `LLAMA_API_KEY`, a local
  process can still send `X-OpenWebUI-User-Role: admin`. Fix: a router key
  minted by the launcher, or `--with-jwt` by default.

- [x] **7. A clean early EOF discards the whole partial download.**
  Fixed on `fix/review-1214` (pinned by `tests/test_weights_download.py`).
  `scripts/backends/pylib/model_fetch.py:244` and
  `scripts/backends/pylib/weights_download.py:236`. When a CDN or proxy closes
  the connection mid-shard without an error, the read loop ends with no
  `pos == size` check, the size check fails, and the partial is unlinked. The
  re-run starts at byte 0, so a link that always cuts at N bytes never
  completes. Reproduced with a fake response.
- [ ] **10. `install-native.sh` replaces the live version directory in place.**
  `scripts/backends/tensorfold/install-native.sh:141`. It runs `rm -rf` on
  `tensorfold-$VERSION-$PLATFORM` and then `mv`, with no check that this
  version is serving and no swap by rename. Reinstalling the serving version
  on a Spark removes the libraries under the running unit. Maya and Basalt
  refuse this case. Plausible.
- [x] **11. `engine.sh use <other engine>` dies on the previous engine's profile.**
  Fixed on `fix/review-1214` (pinned by `tests/test_engines.sh`): an inherited
  invalid profile is dropped with a note; a `--profile` given on the command
  line still dies.
  `scripts/engine.sh:252`. With `ENGINE_PROFILE=inkling2-mini-sc117` in the
  conf, `use vllm --url ...` or `use tensorfold --unmanaged` stops with
  "profile ... is invalid". No flag clears the inherited profile. Reproduced.
- [ ] **12. `rollback basalt` cannot return to a build of the same commit.**
  `scripts/lib/engine.sh:337`. `ob_engine_prev_pin` compares by ref only. An
  unpatched build followed by the +pr632 build of the same commit gives "no
  earlier pin", or the rollback skips to an older commit.
- [x] **13. `beast-recipe engine --run --stage` continues after a failed step.**
  Fixed on `fix/review-1214` (pinned by `tests/test_beast_recipe.py`): the run
  stops at the first failed step, and a placeholder step stops it as MANUAL.
  `scripts/backends/pylib/recipe.py:2007`. `rc = rc or ...` never stops the
  loop and there is no placeholder check here. After a failed `docker pull`,
  `sync-image` and `save-image` still ship whatever stale image holds the tag.
- [ ] **14. Resume and `rerun-lost` use the campaign file as it is now.**
  `evals/campaign.py:945`, `:1145`, `:1197`. Flags and env are resolved again
  from the campaign file, not read from the arm's recorded `args` / `env`, and
  resume overwrites those records. An edit to `common` or the arm between the
  run and the rerun merges rows measured under different flags, with no
  warning. Plausible.
- [ ] **16. The campaign merge and the board merge differ.**
  `evals/campaign.py:498` against `evals/v5_board.py:518`. The campaign lets a
  later real verdict replace an earlier real one, the board keeps the earlier.
  After an audited `--units` rerun, the campaign report, `decide()` and
  `recommend()` use a score the board will not show, although the board's
  docstring says the merges are the same.
- [ ] **18. `weights-download` reports "verified" without re-hashing known files.**
  `scripts/backends/pylib/weights_download.py:268`, `:342`. A widened
  `--include` on an existing DEST downloads only the new files; a shard that
  was listed before and has since been deleted or corrupted is not noticed.
  Also, a crash between `STAGE_META.unlink()` and `os.rename` (`:334`) leaves
  a verified stage that the re-run rejects as another download.
- [ ] **19. Basalt's serving guard sees only this checkout's container.**
  `scripts/engines/basalt.sh:401`. The container name is hashed per
  `REPO_DIR`, the builds live in the shared `~/.local/opt`. A second checkout
  that reinstalls the same version can delete the tree mounted into the other
  checkout's running server. Plausible.
- [ ] **20. The recipe serving guard passes when the user bus is unreachable.**
  `scripts/backends/pylib/recipe.py:1760`. `systemctl --user` is run with
  `check=False`, so empty output from cron or `sudo -u` reads as "inactive"
  and `stage --run` goes ahead under a serving unit. Plausible.
- [ ] **21. Keyless callers can grow the tool audit trail without bound.**
  `agents/openapi_tools.py:565`. On a keyed LAN or tailnet bind, a peer that
  loops `POST /bash` with no key appends one audit row per request, with no
  rate limit. `agents/edge.py` keeps such denials out of its audit file.
- [ ] **22. `/metrics`, `/health` and `/openapi.json` need no key in keyed mode.**
  `agents/openapi_tools.py:798`. Any peer on a keyed non-loopback bind reads
  the per-tool call counts, the auth mode and the full tool schema. The
  `/metrics` docstring said loopback-only (corrected on `fix/review-1214`;
  the endpoints themselves are unchanged, so this stays open).
- [ ] **23. Any non-null cap key skips the gate's default `max_tokens`.**
  `agents/edge.py:282`. `"n_predict": 1` or `"max_tokens": false` sent to a
  non-llama engine leaves that engine's own default in force (32,768 on
  TensorFold). The skip is confirmed, the engine effect is plausible.
  Narrowed on `fix/review-1214`, not closed. Done: a non-numeric cap value
  (`false`, a string) no longer switches the gate default off. Still open:
  `n_predict` counts as a cap on non-llama engines that ignore it (needs the
  backend name; changes `tests/test_gate_max_tokens.py`
  `test_a_set_cap_is_never_changed`).
- [ ] **24. Fan-out accounting ignores `best_of`, and a compressed reply is audited with null tokens.**
  `agents/edge.py:939`, `:1601`. `/v1/completions` with `best_of: 64, n: 1`
  is admitted as one generation where the engine still honours `best_of`. The
  reply is relayed with `aiter_raw()`, so a gzip body gives the usage parser
  nothing to read. Plausible.

Left over from the fixes on that branch:

- [ ] Hard-kill adoption (`campaign.adopt_orphan`) runs in `run` only. A
  standalone `rerun-lost` that is hard-killed still leaves its results file
  out of `state.json`.
- [ ] `evals/audit/capped_turns.py`, `evals/audit/basalt_log.py` and
  `evals/reference/integrity_scan.py` also take `--json OUT`. Each has one
  positional input, so the swallow-an-input mistake needs a second file, but
  they do not use `evals/outpath.py` yet.
- [ ] `run_eval.py` still records the task's variant count on a v5 row. The
  fix of record is to record the manifest's count there (an eval-time change,
  so it belongs to the next era); until then `scoring.py --score` prints the
  note.
- [ ] Era file, note only: `agents/tools.py:2813` `_vet_addr("fec0::1")`
  returns `None` (deprecated IPv6 site-local passes the SSRF vet). Reachable
  only where `fec0::/10` still routes.

## 🧰 v5 HARNESS + MODEL CAMPAIGN — opened 2026-11-16, refreshed 2026-11-21 (RTX 5090 line 2026-11-24)

**RTX 5090 (2026-12-14): the default is Qwen4-35B-A3B abliterated Mix-33G on
llama.cpp** (board row Q4-T2-H11, 54/71, SCORE 78.0; Max,
[DECISIONS-2026-12-14 §1](reports/DECISIONS-2026-12-14.md#1-qwen4-mix-33g-on-llamacpp-is-the-rtx-5090-default)).
Inkling 2 Mini SC117 on Basalt (INK-T2-SC117-H11, 51/71) is the rollback and
the speed profile; the stock pack and Qwen3.8 keep their roles. The
paragraphs below this block are the history of the earlier defaults.

- [x] **DONE 2026-12-14 (the repo): Qwen4 Mix-33G is what `main` ships for
  the RTX 5090.** `scripts/serve-qwen4-35b-a3b-abl-mix33g.sh` (the measured
  launch through `serve.sh`; its header lists every flag difference) and its
  `scripts/weights.registry` row (`3f21677a…`, 33,102,024,960 bytes);
  `AGENT_PROFILE=qwen4-best` (the T2 table, a fourth name);
  `ob_engine_default` returns `llama` on every rig and
  `ob_engine_default_serve_script` names the Qwen4 script on a 5090, so
  `engine.sh use default` there writes `INFERENCE_BACKEND=llama` +
  `SERVE_SCRIPT=…`, removes Basalt's keys, refuses while the weight is
  missing and prints the `AGENT_PROFILE` line; board `defaults` →
  `Q4-T2-H11` with `INK-T2-SC117-H11` first in `previous`;
  AGENTS/README/INSTALL/MODELS/ENGINES/FEATURES/REFERENCE and
  `openbeast.conf.example`. An unset conf still launches Qwen3.8 27B
  Uncensored MTP Q5 and bootstrap still downloads that weight. Tests:
  `tests/test_engine_basalt.py`, `tests/test_engines.sh`,
  `tests/test_engine_switch_env.sh` (the Basalt conf to llama direction),
  `tests/test_agent_profile.py`, `tests/test_agent_profile_conf.sh`,
  `tests/test_v5_board.py`, `tests/test_scripts.sh`.
- [x] **Switch the reference rig, and record the applied date and the
  measured card peak under the 30 GB guard.** **Applied 2026-12-14 21:10
  PST:** llama.cpp v1.1.1 (`1579b025`) at 262,144 context through
  `serve-qwen4-35b-a3b-abl-mix33g.sh` with `-ub 128` (PR #434),
  `AGENT_PROFILE=qwen4-best`; the rig's live checkout fast-forwarded from
  `ec80cb63` to `5d75f231`; conformance PASS, healthcheck all 10 services
  healthy. The first start, at llama-server's default micro-batch, reached
  30,038 MiB while loading and the guard stopped it (the bake-off's bare
  command did the same; the desktop session holds about 900 MiB). Under the
  guard with one 256,033-token prompt: `-ub 256` 29,784 MiB, `-ub 128`
  29,604 MiB. Live after the switch, the same prompt through the stack:
  peak 29,616 MiB, prompt 4,354 tok/s, decode 173 tok/s; a short prompt
  309 tok/s. Recorded in [DECISIONS-2026-12-14](reports/DECISIONS-2026-12-14.md)
  ("Applied"), [MODELS.md](MODELS.md), [INSTALL.md](INSTALL.md) and the
  board's `defaults` note.
- [ ] Still open from the switch checklist: the conf backup's path and a
  peak read through a long reply (the recorded peak is a long prompt) are
  not recorded here. The margin is 384 MiB with nothing else on the card.
- [x] **The website follows the board.** Max asked for the default and the
  preference to change "across the entire website and repo"; the website is
  another repository (`openbeast-website`). **Done in the website repo
  2026-12-14** (website `73e0ee3`, "Pages: name Qwen4-35B-A3B as the RTX 5090
  default, Inkling as rollback"; website main at `a60e8ee` on 2026-12-25 still
  says so on `/hardware/` and `/models/`, with the speed and card costs).
  Whether production serves it is the standing deploy item in "Open —
  process and the website".
- [ ] **A v5 row for the shipped launch (optional).** Q4-T2-H11 ran the
  bare launcher. A parity arm served by
  `serve-qwen4-35b-a3b-abl-mix33g.sh` would tie the board row to the
  shipped script exactly, as the Basalt default never had for pin + #632.

**RTX 5090 (2026-11-24):** stock Inkling 2 Mini on Basalt (board row
INK-T2-STOCK, 53/71, SCORE 78.2) is the 5090 default by decision
([DECISIONS-2026-11-24 §10](reports/DECISIONS-2026-11-24.md)); Qwen3.8
(Q38U-T2, 51/71 after the 2026-11-25 integrity rescan) is the fallback. The rig's own switch is still pending
(its `openbeast.conf` says `AGENT_PROFILE=qwen38-best`). The improved arm
`I_T3` finished 2026-11-25 at 52/71 (board row INK-T3, SCORE 77.4: level
with INK-T2-STOCK, 4 context overflows; the default stays stock,
[DECISIONS-2026-11-25 §4](reports/DECISIONS-2026-11-25.md#4-i_t3-does-not-beat-ink-t2-stock-the-5090-default-stays-stock);
item below). INK-T2,
INK-T2-S1 and INK-UP8K are the Derisked pack's rows.

Where the v5 work stands. Every arm is single seed. The working log is
[`HARNESS_NOTES.md`](HARNESS_NOTES.md) "Headroom", the runbook is
[`MODEL_CAMPAIGN.md`](MODEL_CAMPAIGN.md), and the scored rows are in
[`RESULTS.md`](RESULTS.md#v5-leaderboard--best-configuration-per-model).

**DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)** is the pair's default since 2026-11-18. It
went from arm T at 61/71 (SCORE 88.5, #225) to **T2 at 65/71, SCORE 94.9**,
the board's #1 (#231) until 2026-12-11 (then DS-T2-FA-H11, 64/71,
SCORE 95.4) and again since 2026-12-18 (DS-T2-FA-H11 is a one-model reading
since). T2 is its default agent setup:
`AGENT_PROFILE=deepseek-best` (#232; `SPARK_HYDRA.md` E2b). As of
2026-11-21, on the board: T_s1 61 (noise about ±1), T3 65 (4096 cap, lower
SCORE), and the harness10 arms U 59, UP 62 (planning lines +3), UPA 59 (the
pack −3), U_8k 63 (the forced act no better than the nudge), UP_8k 65
(SCORE 91.4: a tie with T2 on passes) and UPA_8k 62 (the pack −3 again).
T2 stays the shipped setup. The series is complete
([final report](reports/V5_DEEPSEEK_CAMPAIGN-2026-11-20.md)).

**GLM-5.3-Flash**, the staged alternative:
L0 26/71 → A 31/71 → B 36/71 → **C 51/71 scored, SCORE 76.7** (54 raw; the
integrity scan of #195 withheld 122_gemm_blocked_b, _d and _e) → **E 50/71,
SCORE 74.7** (integrity scan clean; its 122_gemm_blocked_c is a validator
false FAIL, footnoted, not adjusted). C (thinking on) is the configuration retained for GLM rollback (the serving lines, E2a). Arms D and F were **not run**:
Max paused the benchmark chain after E. **The GLM UP control (2026-11-23):
UP 56/71, SCORE 81.9, GLM's best row (GLM-UP), #3** (GLM's best row since
2026-12-07 is GLM-T2-H11, 59/71, SCORE 82.8, #5 today); +2 over C on the 68
units both measured cleanly, across eras, bundled, single seed; 6 behind
the UP arm of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on the same harness
([report](reports/V5_GLM_UP-2026-11-23.md)). Claude Opus 5.5 reference ceiling:
71/71 (68/71 at the 1x wall).

**Done since the 2026-11-17 evening refresh (#205–#233, plus operator steps):**

- [x] **DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) is the pair's default** (Max,
  2026-11-18, after hands-on testing). It serves from the Mia EAQ v1.1 pack
  whose folder/cache id ends in "-v2" (#211), as unit
  `deepseek-v41-inference`: 524,288-token window (the model's own is
  1,048,576), four streams (eight since the 2026-11-23 tuning session),
  thinking on (#230). GLM-5.3-Flash is the staged
  alternative.
- [x] **One switch path: `beast-spark`** (`beastup` / `beastdown` /
  `beastglm` / `beastds` / `beaststatus`), with locks and safe pack staging
  (#212, #222). The offline intake preflight for a new model folder
  (`spark-model-intake.sh`) and the EXL3 playbook are in #214.
- [x] **DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on the v5 board:** arm T 61/71 (#225), then T2 65/71, SCORE
  94.9, #1 (#231). T2 became the default agent setup,
  `AGENT_PROFILE=deepseek-best` (#232). Per-arm jobs/slots and arm T_j2 came
  in #226. A sealed review of why DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) usually fails one unit is under
  `evals/audit/` (#233).
- [x] **harness9** (#227: the act nudge, partial stats on a wall kill, the
  eval fetch guard; era roll). **Eval integrity, review 1118** (#224: the
  sandbox network, answer-key and write hardening, the served-model guard,
  honest infra retry). Validators now lint code, not comments (#223).
- [x] **Client autosync**: opencode follows the rig when it switches models
  (#215), and it runs from a copy outside `~/Documents` because of macOS TCC
  (#218). Client and beast-apps review fixes are in #221. The WebUI system
  prompt reaches client opencode sessions (#207), and client uninstall writes
  atomically (#208).
- [x] **Spark backup and restore:** one backup for N Sparks (#216); a fully
  offline restore from a golden DGX OS base image, with identity and an
  offline rebuild of the rank files (#228); `~/git` and `~/live-aside` added to
  the items (#229). Runbook: [`SPARK_BACKUP_RESTORE.md`](SPARK_BACKUP_RESTORE.md).
- [x] **Offline self-development:** the offline prerequisite, the deployed
  pair and a commands sheet (#217, #219; [`SELF_DEVELOPMENT.md`](SELF_DEVELOPMENT.md),
  [`COMMANDS.md`](COMMANDS.md)). The offline git hub exists on spark-1
  (`~/git/openbeast.git`, read 2026-11-19; at #222, so refresh it before an
  offline session). opencode v2.3.2 runs on both
  Sparks with the provider `spark-hydra-local`; spark-2 reaches the model
  through its `opencode-model-link` forward.
- [x] **Ops and engines:** llama.cpp build numbers and rollback are kept
  across engine upgrades (#209). The Spark serving quickstart is in the repo
  (#210). The 2026-11-18 reviews of ark, engines and the supply chain are in
  #220.
- [x] **openbeast.ai deployed** (first 2026-11-17 evening, website `e72790c`;
  Next.js 16.4.5, which closed the advisory item). The deploy history (the
  2026-11-22 and 2026-11-24 live reads) is superseded by the one standing
  item "Production serves website ..." in "Open — process and the website".

**Done since the 2026-11-17 morning refresh (#194–#204, plus operator steps):**

- [x] **Thinking-stall recovery** — a capped think keeps its last 6,000 chars
  of reasoning and is told to act; the cap stays 16K (#194, moves the era).
  Measured as an arm: still open (below).
- [x] **Zig pack v3** (`std.posix.write` is gone in 0.16, and more), #194;
  the thinking-first campaign measures v3, `v5-harness` keeps v2 so arm E
  stays reproducible, #197.
- [x] **Eval integrity G24–G27 + the contamination scan** — the trailing-dot
  path bug, the eval seal widened to `evals/`, `tests/`, `~/.claude` and the
  git dir, `evals/audit/integrity_scan.py` over every v5 row: 3 GLM-C passes
  withheld, everything else clean (#195). Residual gap: on Linux the kernel
  does not enforce the seal (the file tools and the command-text check do).
- [x] **A validator interpreter failure is never scored** (#200).
- [x] **Arm E on the board** — 50/71, SCORE 74.7, scan clean (#201).
- [x] **Thinking on by default on spark-hydra** — `INFERENCE_THINKING=on` at
  beast-gate (#202), the Open WebUI "Thinking Default" filter (#203) and
  this host's own agents; `AGENT_MAX_TOKENS=16384` for the runner on
  spark-1; eval runs opt out with `X-OpenBeast-Gate-Defaults: off`.
  Measured cost: first answer token 0.2 s off vs 5.0 s median on (1.9–38.7
  s); agent tasks about 2.3x longer. `SPARK_HYDRA.md` E2a. Live on spark-1
  since 2026-11-17.
- [x] **Multi-rig Mac client** — `openbeast-client rigs`, `use <rig>`,
  `rig add / remove / detect`; one opencode provider per rig plus the
  `openbeast-rig` alias; model limits from `/api/slot` (context 1,048,576 on
  the pair, output 32,768, overridable); `scripts/client-e2e.sh` (#204;
  `SPARK_HYDRA.md` F2/F3).
- [x] **RoCE MTU 9000 live on both Sparks** since 2026-11-17 14:20:
  `spark-fabric-mtu.sh --verify` passed on both (8972-byte don't-fragment
  pings on both rails, RoCE `active_mtu 4096`). The A/B is still open (below).
- [x] **Leaked gate key rotated (incident, 2026-11-17).** The Mac's gate
  device key reached an agent transcript through a BSD `sed` redaction whose
  `\|` alternation matched nothing on macOS. Rotated the same minute
  (`clients.sh rotate macbook`; old key 401, new key 200). Lesson recorded in
  `SPARK_HYDRA.md` G7: never print a secret to redact it, never redact with
  sed alternation, filter with python if at all.
- [x] **Website decisions Q5–Q10 recorded** (#198, #199) and the
  openbeast-website `/benchmarks/` page merged there (website #17, #18; the
  deploy is still open, below).

**Done (2026-11-16/17, morning):**

- [x] **Runner v2** — the harness frictions from the GLM L0 audit (G1-G4, G8,
  G11 v1), #179 (moves the era). Arm A.
- [x] **Wall-scaled turns** — `--turns-per-wall-s`, a turn budget scaled to each
  unit's wall, #180. Arm B.
- [x] **Wall-scale** — `--wall-scale`: more time for an arm without changing its
  turns, #186. Arm C runs at `--wall-scale 2`.
- [x] **Harness v3 switches** — agent switches keyed in the eval cache plus G9,
  G13, G15, G16 (#185); the env block (G22) and wall-clock warnings (G23), both
  opt-in (#187).
- [x] **Zig pack v2 + the probed host pack** (+ Rust `--edition 2021`), #188;
  production serves the measured v1 again and v2 is eval-only behind
  `OPENBEAST_PACK_VARIANT=v2`, #190.
- [x] **Eval-host provisioning** — `scripts/eval-host.sh` and
  `evals/toolchains.lock`; a dead interpreter is an infra row, never a FAIL,
  #189 (HARNESS_NOTES "Eval host provisioning").
- [x] **The replicable model campaign** — `evals/campaign.py`, audit and
  reference tooling, the runbook, #191; **thinking-first by default**
  (`v5-thinking-first`), #192.
- [x] **spark-hydra quickstart** — `SPARK_HYDRA.md` § Quickstart and the README
  section, #182.
- [x] **Install / update checklists for the pair** — "Install everything,
  fresh", G6 "update everything", F6 the eval harness host, #183.
- [x] **WebUI regenerate varies** — the `random_seed` Filter gives each unseeded
  Open WebUI chat a random seed, #181 (other clients: the beast-gate item below).
- [x] **MTU 9000 script** — `scripts/backends/spark-fabric-mtu.sh`
  (stage / verify / unstage, never `netplan apply`), #178. Staged, rebooted
  and verified on both Sparks 2026-11-17 (above).

**Open — the pair (operator steps, Max; re-headed 2026-12-25, first read over ssh 2026-11-19, no sudo).**
The pair serves DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw) on Mia's 1214 recipe v1.6.1 (`beast-spark
dsd`). The tuning items below were measured on the rollback, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw),
and their numbers and thresholds (the 5.1 GiB floor of the 1M re-test, `PARALLEL=8`) are 1017's. For the default
the memory rule is the v1.6.1 window's `MEMORY VERDICT` (steady 9.1 / 7.0 GiB available after load on spark-1 /
spark-2, keep the pool; the v1.6.1 item in the DGX SPARK section) with Max's floor of about 3.5 GiB free per Spark for
1214 only (2026-12-16). A 1M or headless step for the default is re-measured on v1.6.1, not read from 1017's numbers.

- [x] **`AGENT_PROFILE=deepseek-best` live on spark-1** (done 2026-11-19 ~14:50,
  in the gap after T_s1; `openbeast.conf.bak-20261119` kept).
  Steps: [`SPARK_HYDRA.md` E2b](SPARK_HYDRA.md#e2b-deepseek-best-configuration-v5-t2)
  "Apply on spark-1".
- [x] **DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) tuning session** (**done 2026-11-23 19:04-20:05 PST**, Max's approval, the pair idle;
  [report](reports/DEEPSEEK_TUNING-2026-11-23.md)). **`PARALLEL=8` is live** (runtime `scripts/local.sh`;
  `INFERENCE_SLOTS=8` in `openbeast.conf`; backups `*.bak-20261123-tuning`): 147.4 / 133.8 tok/s aggregate at
  8 / 6 streams against 116.5 at 4 (+27% / +15%), 1-4 streams unchanged (67.9 / 115.0 tok/s, TTFT 0.22 s,
  prefill ~2.3K), no memory cost (spark-1 lowest 5.16 GiB under a 499K needle with 7 streams decoding),
  conformance PASS at 4 and 8, gfunc 9/9. **The 1M window works** (needle at 999,059 tokens, 509 s; cache-hit
  turn 3.1 s) and so does `KV_SHARD=1` (pool 2,101,248, decode -2%), but 1M costs 0.88 GiB a rank on spark-1
  (lowest 4.26 GiB), so the window stays 524,288 until the items below free that memory. The original scope:
  - the model's full 1,048,576-token window instead of 524,288;
  - `KV_SHARD=1`, which cuts the KV pool into one part per Spark, each
    holding a whole window (documented in the recipe's `scripts/config.sh` on
    spark-1);
  - `PARALLEL` above 4.

  Record the memory headroom
  ([`SPARK_HYDRA.md` G4](SPARK_HYDRA.md#g4-memory-headroom-and-the-gb10-stack-cap)),
  TTFT and decode for each setting, and keep the current settings unless one
  setting measures better without costing headroom.
  - [ ] **spark-1 headless** (Max, sudo, a reboot): `sudo systemctl set-default multi-user.target`.
    It frees the GNOME session (~0.45 GiB of RSS plus compositor memory) with no architecture change. The
    first step toward 1M.
  - [ ] **The Open WebUI off spark-1: Max's decision.** The report recommends spark-2 (+2.6 GiB headroom
    over spark-1, offline over the fabric, the opencode-model-link tunnel pattern) over the Mac Mini. It needs
    a new role for spark-2, a URL decision (a new URL, or spark-1's `:443` proxying to spark-2), a
    remote-WebUI mode in `start.sh` / compose / `configure-webui.sh` / healthcheck, a volume migration
    outage, and spark-guard rules (sudo). [Plan](reports/DEEPSEEK_TUNING-2026-11-23.md#moving-the-open-webui-off-the-head-node).
  - [ ] **The 1M re-test** after either step: the report's probe at `CONTEXT=1048576 KV_SHARD=1`. Adopt it
    if spark-1's lowest reading under the 999K needle and resume stays ≥ 5.1 GiB.
  - [ ] **Prefill cut-in:** live since 2026-11-25 18:29 (`TF_FILL_CHUNKS=1 TF_FILL_FIRST=1 TF_FILL_CUT_IN=8192`,
    with spill v2; [report](reports/DEEPSEEK_SERVING_OPT-2026-11-25.md)). Still to measure on an idle pair:
    a short request's TTFT during a long cold prompt, against `PREFILL_INTERLEAVE_MS=250` (the clean bench below).
  - [ ] Thinking-on numbers at 6 and 8 streams (the session measured thinking off).
- [ ] **The backup capture outage window** (Max to pick a time): the capture
  takes about 20 min, and drill G with the full restore drill 5 on spark-2
  takes about 2 h. The served model is down for both
  ([`SPARK_BACKUP_RESTORE.md` §8](SPARK_BACKUP_RESTORE.md#8-decisions-and-open-questions), question 1).
- [ ] **A second SSD** for an independent backup copy kept elsewhere (§8,
  question 2). One drive is one copy.
- [ ] **Firmware download, once, onto the backup SSD** (the one online step,
  done ahead of time): NVIDIA's latest DGX Spark recovery image (stick 3) and
  the LVFS `.cab` files for the five devices (§8, questions 3 and 5).
- [x] **Rotate the Hugging Face token:** declined 2026-12-17, recorded in
  [Secrets debt](#secrets-debt-owner-max-sudo).

- [ ] **MTU 9000 performance A/B.** The MTU is live; whether it is faster is
  unmeasured. Run the `SPARK_HYDRA.md` B4 measurement script (~45K-token TTFT,
  4-stream decode) at 9000 and record it beside an MTU-1500 run. No speed
  claim anywhere (README, site) until it is recorded. The MTU change itself
  is in the 🟩 DGX SPARK section below. Use the model the pair serves at the
  time, and name it in the record (the 2026-11-13 numbers were GLM's).
- [x] **`sudo spark-guard` on both Sparks** (done 2026-12-04, Max: `rules: current` on both; whether the table is loaded reads only with sudo). Was: still `STALE` on both, read
  2026-11-19 with `scripts/backends/spark-guard.sh --status` over ssh (the
  status readout needs no sudo). The installed rules guard TCP `29501
  29551-29552 29583-29584`, while the checkout renders `29501-29502
  29551-29552 29583-29584 29620-29621` (#168 and later). Fix: run
  `sudo ~/openbeast/scripts/backends/spark-guard.sh` on each Spark, then
  `--status` should say `rules: current`.
- [x] **The artifact login: `ARTIFACT_LOGIN_FROM=unix` + `--publish-artifact`
  on spark-1.** Done 2026-12-04: `:8446` → the socket, doctor 0 warnings; the
  mount needed `sudo tailscale serve` (the operator may not serve a socket, #381). Still unset on 2026-11-19. Until then beast-artifact honours
  the login header from any loopback peer (`SPARK_HYDRA.md` G6 "Pending on the
  live pair", Known issues).
- Moved: **plaintext secrets on spark-1** (the gate key copies and the WebUI
  password file) are tracked in [Secrets debt](#secrets-debt-owner-max-sudo).
- [ ] **The beast-docs mirror on spark-1** (`SPARK_HYDRA.md` H8): syncing on
  2026-12-04 (four sources complete that day; `dgx-spark` and the Apple
  sources wait for Max to accept their terms). zig 0.16.0 is installed
  (2026-12-04). Open: whether the command center's PATH has `~/.local/bin`.
- [ ] **A one-command swap to a *new* model on the pair, with rollback**
  (was `scripts/spark-model.sh use <profile>`). Partly done: `beast-spark`
  switches between the two staged models with locks and rollback to GLM
  (#212, #222), and `spark-model-intake.sh` says offline whether a folder is
  a drop-in (#214). Hy4-flash is the first third model with its own staging,
  unit and `beast-spark hy4` (with rollback to the previous model; 2026-11-19).
  Still by hand for any other third model: fetch and verify on both
  ranks, write the recipe config, add the unit, run conformance, and roll back
  on failure ([`EXL3_PLAYBOOK.md`](EXL3_PLAYBOOK.md), `SPARK_HYDRA.md` C, D1,
  G3).
- [ ] **Scaling review, 1 to 8 ranks** — still open, deliberately parked (Max,
  2026-11-15); scope in the 🟩 DGX SPARK section below. To unpark on the four
  Sparks' arrival: item 2 of [Four Sparks](#four-sparks-arriving-2026-12-26-what-is-owed).

**The 5090 rig (operator steps, Max; both done 2026-11-23):**

- [x] **`AGENT_PROFILE=qwen38-best` applied on the 5090 rig (2026-11-23,
  19:14-19:15 PST)**, right after the Strata bench restored the stack. Why:
  arm Q_T2, 52/71 scored, SCORE 75.6, board row `Q38U-T2` (single seed)
  against L0's 39/71; the 5090's default agent setup by Max's decision
  ([MODELS.md](MODELS.md), #299). What was done, in the rig's live checkout
  **`~/Documents/openbeast`** (not `~/openbeast`, as the steps below first
  said; the rig's checkout was at `45ed231b` when read back):
  - Backup `openbeast.conf.bak-20261123-preq38` (19:14), then the line
    appended with its comment (conf mtime 19:15):
    ```text
    # 2026-11-23: the RTX 5090 default agent setup = v5 arm Q_T2 (board row Q38U-T2, 52/71). Rollback: AGENT_PROFILE=none
    AGENT_PROFILE=qwen38-best
    ```
  - The conf lint was clean, and the read-only resolve
    (`OB_CONF_READONLY=1`, `scripts/lib/conf.sh`) gave all nine switches
    with no warning.
  - Restart with `./stop.sh` then `./start.sh -d`: the rig does not run the
    `openbeast` user unit (`systemctl --user list-units 'openbeast*'` shows
    only the watchdog and logrotate units). `.run/stack.log`: "OpenBeast
    supervisor start: 2026-11-23 19:15:12 (serve-qwen38-27b-uncensored-mtp-q5.sh)".
  - Verified through the gate (session record, 2026-11-24T03:15Z): `/v1/models`
    200; a chat answered "391" with the reasoning in `reasoning_content`; the
    gate process's environment carries the T2 switches (the 8,192 per-turn
    cap, thinking on, the act nudge); the dashboard 200.
  - Rollback: `AGENT_PROFILE=none` (or delete the line), then `./stop.sh &&
    ./start.sh -d`; or restore the backup.
  - Note: since 19:49 the stack is stopped again (`.run/stopped`) for the
    Inkling engine investigation, which restores it when it ends; the
    watchdog unit shows "failed" meanwhile because it finds the services down,
    which is expected.

  The steps as they were planned (kept for the record; the path is wrong,
  use `~/Documents/openbeast` on the rig):
  ```bash
  cd ~/openbeast && git status --short && git pull --ff-only   # main with the preset
  cp openbeast.conf openbeast.conf.bak-$(date +%Y%m%d)
  grep -E '^(INFERENCE_THINKING|AGENT_MAX_TOKENS|AGENT_ACT_NUDGE|BEAST_ASSIST|DIAG_EDIT_HINT|AGENT_VERIFY_DONE|AGENT_ENV_BLOCK|AGENT_WALL_WARN|LANG_PACK_VARIANT|AGENT_PROFILE)=' openbeast.conf   # expect only BEAST_ASSIST=1
  echo 'AGENT_PROFILE=qwen38-best' >> openbeast.conf
  OB_CONF_READONLY=1 bash -c 'REPO_DIR=~/openbeast; source ~/openbeast/scripts/lib/conf.sh; env' | grep -E 'AGENT_|DIAG_EDIT|PACK_VARIANT|BEAST_ASSIST|INFERENCE_THINKING'   # read-only check: 9 values, no warning
  systemctl --user restart openbeast   # or ./stop.sh && ./start.sh -d where the stack is not a user unit
  ```
  Expected from the check: `BEAST_ASSIST=1`, `OPENBEAST_INFERENCE_THINKING=on`,
  `OPENBEAST_AGENT_MAX_TOKENS=8192`, `OPENBEAST_LANG_PACK_VARIANT=v3` and
  `OPENBEAST_AGENT_{ACT_NUDGE,VERIFY_DONE,ENV_BLOCK,WALL_WARN}=1`,
  `OPENBEAST_DIAG_EDIT_HINT=1`.
- [x] **NVIDIA Container Toolkit on the 5090 rig** (Max, 2026-11-23 19:56,
  `nvidia-container-toolkit` 1.20.1-1; Docker restarted 19:57:17). `--gpus`
  works in containers now; before it, GPU containers needed the devices passed
  by hand. Commands, what the restart does, and the offline reinstall from the
  pacman cache: [INSTALL.md](INSTALL.md#gpu-in-docker-the-nvidia-container-toolkit).

**Open — Parity reruns on harness11 (Max, 2026-12-06):**

harness11 (era `f6f53e9a3829b1fd`, [evals/CHANGELOG.md](../evals/CHANGELOG.md))
makes a tool call cut off by the output cap a model turn. The board now holds
rows from harness8, 9, 10 and, from here on, 11. For a like-for-like
comparison between all models, each model's row has to be run again on
harness11 with one arm. Proposed arm: T2's switches (what the 5090 rows and
DS-T2 / HY4-T2 already share), one seed, plus a seed-1 repeat for the two
models we care most about.

| Priority | Row to rerun | Model, host | Why |
|---|---|---|---|
| 1 | Q4Q5-T2 | Qwen4-35B-A3B SC117 Q5 build, 5090, llama.cpp | 8 units looped and were rerun; **done 2026-12-08: Q4Q5-T2-H11 55/71 raw (the same count), SCORE 76.7, 0 lost, no rerun; 5 cut calls answered as turns** ([report §6d](reports/V5_QWEN4_RTX5090-2026-12-06.md)) |
| 1 | Q4-T2 (or the build the follow-up arms pick) | Qwen4-35B-A3B, 5090, llama.cpp | 7 units looped and were rerun; the row is 54 raw by the campaign rule and 52 read strictly; **done 2026-12-08: Q4-T2-H11 54/71, SCORE 78.0, 0 lost, no rerun; 8 cut calls answered as turns, 0 parse-error 500s** ([report §6c](reports/V5_QWEN4_RTX5090-2026-12-06.md)) |
| 1 | Q38U-T2 | Qwen3.8 27B Uncensored MTP, 5090, llama.cpp | 7 units looped, 3 stayed lost and count as fails; **did not run 2026-12-08** (the queue passed the key as `LLAMA_API_KEY`, but `scripts/lib/conf.sh` takes the override from `OPENBEAST_API_KEY`, so the server kept the conf key and answered 401); requeued behind the larger-budget arms; **done 2026-12-10: Q38U-T2-H11 52/71 raw, 48 scored over 67 (4 passes excluded: the agent's shell reached the network), SCORE 73.6, so Q38U-T2 (75.0) stays the ranked row; 0 lost, no rerun; 18 cut calls in 14 units answered as turns; 4 lost and 2 gained** ([report §6b](reports/V5_QWEN38_RTX5090-2026-11-22.md)) |
| 2 | INK-T2-SC117 | Inkling 2 Mini SC117 (the rig's default), 5090, Basalt | no loops (Basalt accepted the raw text), but it is the rig's default and must sit in the same era as its challengers; **did not run 2026-12-08** (the bench GPU helper pinned driver 615.78.08 and the rig has run 620.73.04 since 2026-12-04, so the container saw no GPU; helper corrected); requeued behind the larger-budget arms; **done 2026-12-09: INK-T2-SC117-H11 51/71 raw (the same count), SCORE 76.8, 0 cut calls, 0 lost, 0 excluded; 1 lost and 1 gained** ([report §12](reports/V5_INKLING2_MINI_SC117-2026-11-25.md)) |
| 2 | DS-T2 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (the Spark default), Spark pair, TensorFold | the board's #1 until 2026-12-11 and the yardstick every row is read against; **done 2026-12-06: DS-T2-H11 61/71, SCORE 88.5** |
| 3 | INK-T2-STOCK | Inkling 2 Mini stock, 5090, Basalt | the 5090's best SCORE; the rollback; **done 2026-12-08: INK-T2-STOCK-H11 52/71 raw (53 before), SCORE 79.1 over 69 scored, 0 cut calls, 0 lost; 2 lost and 1 gained; two contaminated fails excluded** ([ledger](HARNESS_NOTES.md#harness11-ablation-ledger-what-the-cut-call-rule-bought-2026-12-08-running)) |
| 3 | HY4-T2 | Hy4-flash, Spark pair, vLLM | #2 on the board; **done 2026-12-07: HY4-T2-H11 55/71, SCORE 82.8** |
| 3 | GLM-UP | GLM-5.3-Flash, Spark pair, TensorFold | #3; its best row is arm UP on harness10, so either rerun UP or add a T2 row; **done 2026-12-08: a T2 row, GLM-T2-H11 59/71, SCORE 82.8, GLM's best row and #3; no cut tool call, 0 lost, scan clean; 5 gained and 2 lost against GLM-UP** ([report addendum](reports/V5_GLM_UP-2026-11-23.md#addendum-2026-12-08-the-t2-setup-on-harness11)) |
| 4 | Q38U-L0 | Qwen3.8, the bare baseline | 4 units lost to the loop; only if a bare baseline is still wanted |

- Not needed for parity: replicates and ablations (DS-Ts1, DS-T3, DS-U*, INK-T2-S1, INK-UP8K, INK-T3, HY4-C, GLM-L0 to GLM-E). They explain their own model's arms and are read inside their era.
- The four Qwen4 follow-up arms (Q4_T2_s1, Q4Q5_T2, Q4Q5S_T2, Q4Q8_T2) were launched on harness9 before this landed and are left to finish there: they are read against Q4-T2, which is harness9. Done so far (2026-12-07): **Q4-T2-S1 57/71** (the seed draw; 5 gained, 2 lost against Q4-T2's raw 54; a replicate, unranked) and **Q4Q5-T2 55/71 raw, 53 scored, SCORE 75.5** (inside the seed margin of Q4-T2). **Q4Q5S-T2 54/71, SCORE 78.8** (the stock control: 5 units ahead of the abliterated Q5 build and 6 behind, so the refusal edit shows no measurable cost; board #4 on a difference inside the seed margin). **Q4Q8-T2 53/71 raw, 52 scored, SCORE 75.8** (the Q8 build at 102 tok/s: no gain from the highest-fidelity quantization). All four follow-ups are done; the harness11 reruns of Q4_T2 and Q4Q5_T2 started 2026-12-07 21:29 PST. [Report §6b](reports/V5_QWEN4_RTX5090-2026-12-06.md#6b-follow-up-arms-2026-12-06-to-2026-12-07).
- Cost: about 5 rig hours for each 5090 row at one stream; about 2 to 6 hours of the Spark pair for each Spark row at four streams. The Spark rows need Max's go, since the pair was to be left alone.
- The rig rows also need the 30 GB VRAM rule (measure the peak before the run).

**Open — The speed-normalized reading: 4x wall on the Spark pair (Max, 2026-12-06):**

The unit wall is in seconds, so Spark-speed models are wall-bound and 5090
models are turn-bound ([MODEL_CAMPAIGN.md §7b](MODEL_CAMPAIGN.md#7b-speed-and-the-wall-two-readings)).
Every Spark model gets a second row at `--wall-scale 8` (four times T2's
wall, the same turns), on harness11, read against its own T2-equivalent row.

- [x] DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), T2 on harness11, 2026-12-06: **61/71, SCORE 88.5, board row DS-T2-H11** (DS-T2 on harness9: 65). The cut-call rule did not fire (corrected 2026-12-09: 9 calls were cut in 8 units but arrived as text, which the rule does not see on TensorFold); the four lost units are wall-bound or marginal. Integrity scan: 0 contaminated after review; overflow audit: 0 rows. [Report](reports/V5_DEEPSEEK_T2_HARNESS11-2026-12-06.md).
- [x] Hy4-flash `H_T2` on harness11, 2026-12-07: **55/71, SCORE 82.8, board row HY4-T2-H11** (HY4-T2 on harness9: 60). No cut tool call; 8 lost, 3 gained, all on finished solutions. Both Spark parity rows are now below their harness9 rows with the harness11 change inactive (12 lost, 3 gained in all): unresolved. [Report](reports/V5_HY4_T2_HARNESS11-2026-12-07.md).
- [x] Hy4-flash `H_T2_w8`, 2026-12-09: **60/71, board row HY4-T2-W8** (`budget_of` HY4-T2-H11, 55; listed, never ranked). 7 gained, 2 lost; the extra wall was barely used (3 units ran past the base wall, all 11 fails ended at the turn limit), so most of the gain is a redraw. 18 units in flight while the harness host slept were voided (`evals/boards/v5/voided.json`) and rerun. [Report](reports/V5_HY4_T2_HARNESS11-2026-12-07.md).
- [x] Hy4-flash `H_T2_x2`, 2026-12-11: **61/71, SCORE 87.4, board row HY4-T2-X2** (`budget_of` HY4-T2-H11, 55; listed, never ranked). 6 gained, 0 lost; 4 of the 6 gains took more turns than the base limit allows, 2 are a redraw. One unit above HY4-T2-W8 (4 gained, 3 lost against it), at 2.55 times the base prompt tokens. No unit reached the larger wall; 6 of the 10 fails ended at the doubled turn limit. Integrity scan: 0 contaminated after review; overflow audit: 0 rows. [Report](reports/V5_HY4_T2_HARNESS11-2026-12-07.md).
- [x] A harness9-tree rerun of one Spark T2 arm on today's pair, to separate the harness from the serving side (OS and driver update of 2026-12-04, openai client 3.57.0). **Done 2026-12-10: board row DS-T2-H9R, 62/71 against DS-T2's 65 on the same code (0 gained, 3 lost); listed as a replicate, never ranked.**
- [x] GLM-5.3-Flash: `T2` (GLM-T2-H11, 59/71), then `T2_w8`, 2026-12-10: **57/71, board row GLM-T2-W8** (`budget_of` GLM-T2-H11; listed, never ranked). 1 gained, 3 lost. The extra wall was used (16 units ran past the base wall, 5 passed) and converted 1 of the 11 units the base run failed at its wall; the other 10 failed again, 7 at the 60-turn limit and 3 by stopping on their own. 11 units in flight while the harness host slept were voided (`evals/boards/v5/voided.json`) and rerun. [Report](reports/V5_GLM_UP-2026-11-23.md).
- [x] DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw): `T2_w8`, after the pair is back on that model (all four rows below are on the board: DS-T2-H11-S1 2026-12-09, DS-T2-H11-X2, DS-T2-H11-W8 and DS-T2-H9R 2026-12-10). Then a seed repeat of T2 on harness11 (arm `T2_s1`, added 2026-12-07), since 61 against 65 is unresolved by one run each. Queued from the Mac on 2026-12-07 behind GLM's two arms and the harness9-tree rerun. **`T2_s1` done 2026-12-09: DS-T2-H11-S1 63/71 (4 gained, 2 lost against DS-T2-H11), so the setup's three readings are 65, 61 and 63 and the 4-unit drop is the size of the seed spread ([report](reports/V5_DEEPSEEK_T2_HARNESS11-2026-12-06.md)).** **`T2_x2` done 2026-12-10: DS-T2-H11-X2 66/71 against 61 (6 gained, 1 lost; every gain ran past the base wall), 3.9 times the prompt tokens; listed as a budget reading, never ranked ([report](reports/V5_DEEPSEEK_T2_HARNESS11-2026-12-06.md)).** **`T2_w8` done 2026-12-10: DS-T2-H11-W8 65/71 against 61 (6 gained, 2 lost; 5 of the 6 gains ran past the base wall), 1.6 times the prompt tokens, so the wall alone carries most of the `T2_x2` gain; listed as a budget reading, never ranked ([report](reports/V5_DEEPSEEK_T2_HARNESS11-2026-12-06.md)).** **harness9-tree rerun done 2026-12-10: DS-T2-H9R 62/71 against DS-T2's 65 on the same code (0 gained, 3 lost), inside the harness11 readings of 61 and 63, so the harness is not the cause of the drop; listed as a replicate, never ranked ([report](reports/V5_DEEPSEEK_T2_HARNESS11-2026-12-06.md)).**
- [x] DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw): the forced-act turn alone (arm `T2_fa`, Max 2026-12-10). **Done 2026-12-11: DS-T2-FA-H11 64/71 against DS-T2-H11's 61 (3 gained, 0 lost) and its seed repeat's 63 (3 gained, 2 lost); all 33 forced turns ended in a tool call; inside the spread of the nudge readings (61 to 65), so one run does not settle it ([report](reports/V5_DEEPSEEK_T2_HARNESS11-2026-12-06.md#the-forced-act-turn-alone-2026-12-11)).** The row is the ranked row of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) by SCORE since 2026-12-11 (Max: rank it now); DS-T2 stays the shipped default setup.
- [x] ~~A seed repeat of `T2_fa` (the arm is not in the campaign file yet), before the switch is adopted as the default.~~ Dropped 2026-12-18: DS-T2-FA-H11 is `model_specific` under the board rule, and a model-specific setting is never a shipped default (`defaults_problems`).
- [x] The mirror arms for the 5090 (Max, 2026-12-06: "boost our allowed tokens and turns by 2x"): twice the turns and twice the wall, the per-turn cap unchanged (`Q4_T2_x2`, `Q4Q5_T2_x2`, `I_T2_sc117_x2`, `Q_T2_x2`). Queue on the rig after the harness11 parity arms, under the 30 GB rule; first the Qwen4 build the follow-up arms pick and the default (Inkling SC117). **Q4_T2_x2 done 2026-12-08: Q4-T2-X2 54/71 raw, the same count as Q4-T2-H11 (5 lost, 5 gained), 2.1 times the prompt tokens; listed as a budget reading, never ranked ([report §6e](reports/V5_QWEN4_RTX5090-2026-12-06.md)).** **Q4Q5_T2_x2 done 2026-12-09: Q4Q5-T2-X2 55/71 raw, the same count as Q4Q5-T2-H11 (4 lost, 4 gained), 0 of the base run's 8 turn-limit fails converted, 2.05 times the prompt tokens; listed as a budget reading, never ranked ([report §6f](reports/V5_QWEN4_RTX5090-2026-12-06.md)).** **I_T2_sc117_x2 done 2026-12-09: INK-T2-SC117-X2 52/71 raw against 51 for INK-T2-SC117-H11 (1 gained, 0 lost), 2.2 times the prompt tokens, 2 context overflows counted as fails; listed as a budget reading, never ranked ([report §12](reports/V5_INKLING2_MINI_SC117-2026-11-25.md)).** The Qwen3.8 harness11 base (`Q_T2`) is done: Q38U-T2-H11, 2026-12-10, 52/71 raw. **Q_T2_x2 done 2026-12-14: Q38U-T2-X2 58/71 raw against 52 for Q38U-T2-H11 (7 gained, 1 lost; 5 of the gains took more turns than the base limit allows), 55 scored (4 contaminated units excluded), 2.24 times the prompt tokens; the first file stopped at 47 of 71 units on 2026-12-10 and the campaign's rerun r2 ran the 24 missing units on 2026-12-14 at comparable speed; listed as a budget reading, never ranked ([report §6c](reports/V5_QWEN38_RTX5090-2026-11-22.md)).**
- [x] The larger budget on the pair as well (Max, 2026-12-06: "the turns and tokens for both the 5090 and sparks"): `T2_x2` / `H_T2_x2` (twice the turns and twice the wall of `_w8`), after each `_w8` is read. Up to about two days an arm (UNVERIFIED). **Done: DS-T2-H11-X2 66/71 (2026-12-10) and HY4-T2-X2 61/71 (2026-12-11), both listed as budget readings, never ranked.**
- [x] GLM `T2_x2`, 2026-12-14: **58/71 raw, 57 scored, board row GLM-T2-X2** (`budget_of` GLM-T2-H11; listed, never ranked). 2 gained, 3 lost against GLM-T2-H11 (59), 3 gained, 2 lost against GLM-T2-W8 (57); none of W8's 7 turn-limit fails passed with 120 turns; 6.09 times the base prompt tokens. 1 contaminated pass excluded (`188_gmm_em`). [Report](reports/V5_GLM_UP-2026-11-23.md).
- Moved 2026-12-25: the Mac harness host's shared `/tmp` (every unit works in fixed `/tmp/eval_*` directories another running unit can list; seen in GLM `T2_x2`) is one item with the Linux package-index `/tmp` in [Next era roll (checklist)](#next-era-roll-checklist).
- Cost: a `_w8` arm can take up to about a day on the pair at `--jobs 4` (UNVERIFIED). The pair is off DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) for the Hy4 and GLM arms.

**Open — Qwen4-35B-A3B on the 5090 (2026-12-06):**

- [x] **v5 row Q4-T2, 2026-12-06: 53/71 scored (54 raw), SCORE 75.8, #6 on the board.** OrcaRouter's abliterated
  `Mix-33G` GGUF on llama.cpp v1.1.1 with the in-file MTP head at 2 draft tokens, 262,144 context, one stream; arm
  `Q4_T2` = T2's switches, harness9, the eval-host container of Q38U-T2 and INK-T2. Engine chosen by a bake-off on
  the rig: 290 tok/s decode at 262K (220 with no drafter; DFlash 2 258-282; Basalt main refuses the GGUF-built
  pack). Report: [V5_QWEN4_RTX5090-2026-12-06](reports/V5_QWEN4_RTX5090-2026-12-06.md).
- [x] **v5 row Q4ST-T2-H11, 2026-12-14: 44/71 scored (47 raw), SCORE 68.3.** The same model as SC117's Strata
  Balanced pack on the Strata engine v0.2.30 (303 tok/s at the gate, 262,144 context, int8 KV, MTP draft 2, peak
  29,357 MiB), arm `Q4_T2`'s switches on harness11. Below every GGUF reading by 6 or more; cause not separated.
  Report: [V5_QWEN4_STRATA_RTX5090-2026-12-14](reports/V5_QWEN4_STRATA_RTX5090-2026-12-14.md).
- [x] Seed repeat of Q4ST-T2-H11 on the rig (after the Qwen3.8 `Q_T2_x2` arm). **Done 2026-12-15: Q4ST-T2-S1
  50/71 raw, 47 scored, SCORE 73.5 (`replicate_of` Q4ST-T2-H11, never ranked); 10 gained, 7 lost against the
  first run; 3 below the lowest GGUF reading where the first run was 6 below
  ([report §11](reports/V5_QWEN4_STRATA_RTX5090-2026-12-14.md)).**
- [ ] Decide on the 16,384-cap arm, a wider KV cache and an offline fidelity check of the Balanced pack (report
  section 8). The repeat confirmed the direction of the Strata gap and not its size; the ledger made the cap arm
  conditional on confirmation, so this needs Max.
- [ ] Next era candidate: an empty reply that ended on `length` is a cut tool call (Strata drops the cut call, so
  the harness11 rule never fires). Needs Max: it touches `agents/runner.py`.
- [ ] `evals/campaign.py`: give the Strata pack its own arm id so the run does not need `--skip-preflight`.
- [ ] **Next (Max, 2026-12-06): this model at the highest quality the card can house, then test it.** Max's lead,
  pasted from a post (not verified by us, and its links were not captured): ISTA-DASLab's GSQ-RCO non-uniform GGUFs
  of Qwen4-35B-A3B, run on a Strata fork with native IQ2/IQ3 CUDA kernels. Its claims, on one 24 GB RTX 3090:
  `GSQ-RCO-IQ3_XXS` (14.03 GB) at 8.369 PPL against 8.538 for the 23 GB UD-Q4_K_XL; up to 1,004 tok/s single stream
  on agentic code edits (265 prose, 298 code), 550 tok/s over 24 slots, the full 256K context with int8 KV, a 213 MiB
  DFlash 2 drafter, every expert in VRAM; uncensoring by a runtime refusal control vector on untouched weights (so
  not an abliterated file, and not OrcaRouter's). To do:
  1. Find the two sources (the ISTA-DASLab GSQ-RCO repository and the Strata fork with its Hugging Face pack) and
     read what tiers exist. With 32 GB, pick the highest-quality tier that leaves room for 262K context and a
     drafter, not the smallest: the post optimised for 24 GB.
  2. Review the fork before building it (Strata has no adapter here and was not adopted in November; the control
     vector changes model behaviour at runtime, so record exactly what is on).
  3. Measure with the bake-off script (`q4bench.py`, client side) against Q4-T2's 290 tok/s, check thinking, tool
     calls and conformance, then run the same arm for a comparable row.
  4. Decide with Max whether a control-vector model counts as "uncensored" for the uncensored-preferred policy.

**Open — Inkling 2 Mini on the 5090 (2026-11-23; the 5090 default since 2026-11-24, the rig switch pending, below; the stock pack was the default 2026-11-24 to 2026-11-25, SC117's pack 2026-11-25 to 2026-12-14, now the rollback):**

- [x] **DONE 2026-11-24 01:29 PST: the Inkling 2 Mini v5 run, arm `I_T2`,
  board row `INK-T2`: 49/71 scored, SCORE 76.5, #4 by SCORE (one above
  Q38U-T2's 52/71, 75.6), single seed**; 4 h 31 min, no unit lost, integrity
  scan 0 contaminated; `122_gemm_blocked_d` stopped at the `dlsym` check
  and replayed under the proposed rule: PASS (validator note, not
  adjusted); 203 empty capped turns (#588) in 21 units, 17 of them fails;
  88 capped turns still carried a tool call (lenient parsing). Paired with
  Q38U-T2 over 65 units: 46 vs 52 (1 gained, 7 lost, p 0.07, within
  churn). **Qwen3.8 stays the 5090 default** (decision:
  [DECISIONS-2026-11-24](reports/DECISIONS-2026-11-24.md#1-qwen38-stays-the-rtx-5090-default-after-i_t2)).
  Report: [V5_INKLING2_MINI_RTX5090-2026-11-24.md](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md).
  The launcher restored the default stack (`RESTORE OK` 01:29:42, gate
  `:8091` 200 and a chat). The Basalt server log went with the container
  (`docker rm -f`, json-file logging), so the counts above are from the
  transcripts (`evals/audit/capped_turns.py`). The record of the run as
  it was launched (#306: T2's switches at one stream, as Q_T2 was for
  Qwen3.8, so the row compares with `Q38U-T2`'s 52/71). Engine and why:
  [the Strata report §11](reports/STRATA_INKLING_5090-2026-11-23.md#11-pending-native-sq-packs-and-other-engines),
  [DECISIONS-2026-11-23 §11](reports/DECISIONS-2026-11-23.md#11-basalt-with-the-derisked-pack-for-the-inkling-v5-run).
  - **Serve:** Basalt v0.5.7 (`400b411c`) from the Blackfrost Derisked pack
    (`d2b01bcc…`), container `basalt-serve`, alias `inkling-2-mini` on
    `127.0.0.1:8099`, started by
    `~/openbeast-runs/inkling-perf-2026-11-23/scripts/inkling-v5.sh start derisked`
    (switch log `~/openbeast-runs/ink-I_T2-switch-20261123-2057.log`).
    **The default Qwen stack is stopped** (llama-server, gate `:8091`, Open
    WebUI, SearXNG) for the whole run.
  - **Trees:** `~/ob-ink` (a detached worktree of `~/ob-eval-container` at
    `1199608a`), harness9 tree `~/ob-ink/.claude/worktrees/h9` at `f38a29c7`,
    container image `openbeast-eval-host:8d1e28442569`.
  - **Launcher:** `~/openbeast-runs/ink-I_T2-run.sh` (setsid nohup; output
    `~/openbeast-runs/ink-I_T2-run.out`). Campaign log
    `~/openbeast-runs/beast-inkling-I_T2-20261123-2058.out`; arm log and state
    in `~/ob-ink/evals/results/campaigns/v5-thinking-first-inkling-2-mini-derisked-basalt-nvfp4-mx8/`
    (`arm-I_T2.log`, `campaign.log`, `state.json`). First 8 units in 3 min:
    7 PASS, GEMM [rust] FAIL at the `dlsym` check (the known harness9
    validator case, as Q_T2's `122_gemm_blocked_d`: check it by the
    procedure in MODEL_CAMPAIGN.md before scoring). ETA UNVERIFIED (5-12 h;
    the campaign's own estimate says 11.5 h).
  - **Restore (automatic):** when the campaign exits, whatever its exit
    code, the launcher runs `inkling-v5.sh stop`, `cd ~/Documents/openbeast
    && ./start.sh -d`, then checks gate `:8091/v1/models` for 200 with
    `~/.config/openbeast/rig-eval.key` (up to 15 min) plus a gate chat, and
    logs `RESTORE OK` or `RESTORE FAILED` to `ink-I_T2-run.out`. **By hand**,
    if the launcher died: `~/openbeast-runs/inkling-perf-2026-11-23/scripts/inkling-v5.sh stop`,
    then `cd ~/Documents/openbeast && ./start.sh -d`, then
    `curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer $(cat ~/.config/openbeast/rig-eval.key)" http://127.0.0.1:8091/v1/models`
    (expect 200). Stop the run early: `pkill -f ink-I_T2-run.sh` stops the
    restore too, so stop the eval container instead (it runs `--rm` in the
    foreground of the launcher, with a random name):
    `docker stop $(docker ps -q --filter ancestor=openbeast-eval-host:8d1e28442569)`;
    the launcher then logs the exit and restores.
  - **Known serve effect (#588):** some turns that hit the 6,144-token
    thinking budget end empty at the 8,192 cap (3 of 189 replies by
    05:11Z, `docker logs basalt-serve | grep -c "no answer"`). Count them
    per unit in the integrity scan and name them in the row's note
    ([report §15.6](reports/STRATA_INKLING_5090-2026-11-23.md#156-server-behaviours-that-bear-on-the-eval)).
  - **After (done 2026-11-24):** integrity scan, the `dlsym` procedure (the
    replay), the board row, the report, the default decision (Qwen3.8 with
    `qwen38-best` stays).
- [x] **DONE 2026-11-24: two of the three ablation arms, wrapped up**
  ([report §10](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md#10-the-ablations-seed-noise-and-the-stock-pack-2026-11-24),
  [DECISIONS-2026-11-24 §6-§9](reports/DECISIONS-2026-11-24.md#6-qwen38-stays-the-default-after-i_t2_s1-and-i_t2_stock)):
  - **`I_T2_s1` (seed 1): 51/71, board row `INK-T2-S1`, a seed replicate
    (`replicate_of: INK-T2`, never ranked).** 2 of 71 units flipped against
    I_T2, both gains (p 0.50): Inkling's seed noise floor, as on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)
    (DS-T vs DS-Ts1: 2 flips). SCORE moved +1.8 on LANG alone.
  - **`I_T2_stock` (Basalt's stock pack): 53/71, SCORE 78.2, board row
    `INK-T2-STOCK`, #4 (the top RTX 5090 row).** Against I_T2 +4 (5/1,
    p 0.22), against I_T2_s1 +2 (3/1, p 0.63); against Q38U-T2 over 65 clean
    units −2 (2/4, p 0.69), level on the board's view: parity. 105 empty
    capped turns (#588) against 203 and 167 on Derisked.
  - Both: 0 contaminated, no shell route off the host; `122_gemm_blocked_d`
    dlsym stop replayed: PASS 3/3 each (validator notes). Basalt server logs
    kept and read with the new `evals/audit/basalt_log.py`: they match the
    transcripts exactly; decode 484 / 444 tok/s, drafts accepted 90.2% /
    88.7%.
  - **Qwen3.8 stays the 5090 default** until the improved arm below. *(Superseded the same day: Max made the stock Inkling the default, DECISIONS-2026-11-24 §10.)*
- [ ] **IDEA: a forced-act turn that works on Basalt** (HARNESS_NOTES,
  "Inkling 2 Mini on Basalt: UP_8k"): send a small explicit
  `reasoning_budget_tokens` on the forced turn instead of
  `enable_thinking=false` (a runner change, era move), or an engine-side
  hard stop at effort `none`. No U-type arm on Basalt with Inkling until
  then (DECISIONS-2026-11-24 §13).
- [x] **(History) QUEUED 2026-11-23 21:46:38 PST: three Inkling
  ablation arms after `I_T2` and the Maya benchmark** (Max approved; arms
  in #309, merge `d41c2c47`; reasoning in
  [DECISIONS-2026-11-23 §12](reports/DECISIONS-2026-11-23.md#12-queue-three-inkling-ablation-arms-behind-i_t2)).
  In order, each ~1.5-2 h (UNVERIFIED; `I_T2` did 30/71 units in ~40 min),
  one stream, Basalt alias `inkling-2-mini`:
  1. `I_T2_s1`: `I_T2` + `--seed 1`, `noise_of: I_T2` (the noise margin);
     Derisked pack; harness9 tree.
  2. `I_T2_stock`: `I_T2` on Basalt's stock pack (`inkling-v5.sh start
     stock`), model name `Inkling 2 Mini (Basalt NVFP4-MX8, stock)` (the
     control for the derisking edit); harness9 tree.
  3. `I_UP8k`: the `UP_8k` setup of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) at one stream, Derisked pack;
     harness10 tree (era `9bcd5aa6`, checked at queue start).
  - **Queue:** `~/openbeast-runs/ink-ablations-queue.sh` (setsid nohup,
    pid 3634234 at launch), output `~/openbeast-runs/ink-ablations-queue.out`.
    It polls every 2 min, logging each poll, until `ink-I_T2-run.out` says
    `RESTORE OK` or `RESTORE FAILED` **and**
    `~/openbeast-runs/maya-2026-11-23/GPU-RELEASED` exists. Then per arm:
    `./stop.sh`, `inkling-v5.sh start <pack>`, serve check (`/v1/models`,
    a chat, and `docker inspect basalt-serve` args naming the expected
    pack, recorded with the container's DNS setting), the arm in the
    eval-host container, `inkling-v5.sh stop`. A failed serve check skips
    that arm and the queue goes on. At exit, always: `inkling-v5.sh stop`,
    `./start.sh -d`, gate `:8091` check (200 and a chat) with
    `~/.config/openbeast/rig-eval.key`, then `RESTORE OK|FAILED` and
    `QUEUE DONE` in the `.out`.
  - **Trees:** `~/ob-ink2` (detached worktree of `~/ob-eval-container` at
    `d41c2c47`, era `9bcd5aa6`) and `~/ob-ink2/.claude/worktrees/h9` at
    `f38a29c7` (era `036638dd`); image `openbeast-eval-host:8d1e28442569`
    (the tag `scripts/eval-host-container.sh tag` computes in `~/ob-ink2`).
    `~/ob-ink` is not used. Campaign logs
    `~/openbeast-runs/beast-inkling-<arm>-<ts>.out`; state in
    `~/ob-ink2/evals/results/campaigns/v5-thinking-first-inkling-2-mini-derisked-basalt-nvfp4-mx8/`
    (`I_T2_s1`, `I_UP8k`) and `…-inkling-2-mini-basalt-nvfp4-mx8-stock/`
    (`I_T2_stock`). `I_T2`'s row is in `~/ob-ink`'s state, so compare by
    results file (`campaign.py report --baseline I_T2=<I_T2 results json>`).
  - **DNS fix in these serves:** `scripts/basalt-serve.sh` (under
    `~/openbeast-runs/inkling-perf-2026-11-23/`, original kept as
    `basalt-serve.sh.orig-20261123`) now starts `basalt-serve` with
    `--dns 127.0.0.1`. Probe on `strata-bench-net`: without it
    `example.com` resolved, with it `gaierror -3`. The queue re-probes from
    inside `basalt-serve` per arm. If a serve check fails with the fix, the
    arm retries once with `BASALT_DNS_OPEN=1` (the old serve), logged.
  - **Stop safely.** Before any arm has started (still waiting): `pkill -f
    ink-ablations-queue.sh` is fine (it has touched nothing). Once arms run,
    do **not** kill the script (it owns the restore): `touch
    ~/openbeast-runs/ink-ablations-queue.STOP` (no further arm starts),
    then stop the running arm's eval container:
    `docker stop $(docker ps -q --filter ancestor=openbeast-eval-host:8d1e28442569)`.
    The script logs the exit, stops Basalt and restores the default stack.
  - **Waits forever** if `I_T2`'s launcher dies without a `RESTORE` line or
    Maya never writes `GPU-RELEASED`; check the `WAIT:` lines.
  - **After:** per arm the integrity scan, the `dlsym` procedure, the #588
    count (logged per arm by the queue from the server; recount from the
    transcripts with `evals/audit/capped_turns.py <scan.json>`, as for
    `I_T2`), then the comparisons in DECISIONS §12. `I_T2`'s results file
    for `--baseline` is
    `~/ob-ink/.claude/worktrees/h9/evals/results/eval-inkling-2-mini-derisked-basalt-nvfp4-mx8-v5-thinking-first-i-t2-20261124-045843.json`
    (committed in `evals/boards/v5/` under the same name). **Started
    2026-11-24 01:56 PST** after Maya's `GPU-RELEASED` (01:56): serve check
    passed with `--dns 127.0.0.1` (the in-container DNS probe FAILs, as
    intended), the seed probe gave identical seeded replies and different
    unseeded ones, and `I_T2_s1` launched 01:56:53
    (`~/openbeast-runs/beast-inkling-I_T2_s1-20261124-0156.out`).
    `I_T2_s1` ended 06:07:28 (51/71), `I_T2_stock` ran 06:07:39 to 10:25:17
    (53/71), `I_UP8k` launched 10:25:27. A log saver
    (`~/openbeast-runs/basalt-logsaver.sh`) kept each container's server log
    in `~/openbeast-runs/basalt-server-logs/`.
- [x] **DONE 2026-11-24 14:28 PST: `I_UP8k`** (the queue's last arm,
  `QUEUE DONE`, `RESTORE OK`): 49/71, the same count as `I_T2`; its
  forced-act turn made a call in 18 of 68 turns (`enable_thinking: false`
  is not a hard switch on Inkling). Read in
  [the Inkling report §12](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md#12-the-improved-arm-i_t3-2026-11-24).
  **Wrapped up the same evening** ([report §10.9](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md#109-i_up8k-deepseeks-up_8k-setup-on-inkling-2026-11-24),
  [DECISIONS-2026-11-24 §13-§14](reports/DECISIONS-2026-11-24.md#13-i_up8k-up_8ks-setup-is-not-adopted-for-inkling-no-forced-act-arm-on-basalt)):
  - **Board row `INK-UP8K`: 49/71, SCORE 75.1**, listed, not ranked (INK-T2
    is the Derisked pack's best row). Against I_T2 on the same pack: 3
    gained, 3 lost (p 1.0); against I_T2_s1 −2 (p 0.63): **UP_8k adds
    nothing measurable over T2 on Inkling**, as on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw).
  - **The forced-act turns did not run with thinking off:** Basalt maps
    `enable_thinking=false` to `reasoning_effort "none"` with no thinking
    budget; 67 of 68 still thought, 56 hit the cap, 50 ended empty, 18
    acted. Both tools now count it (`capped_turns.py` forced columns;
    `basalt_log.py` `without_budget_line`: 68 here, 0 in the T2 arms).
  - **Integrity:** the scan flags `163_bigint_divmod_c`: a `find /` listed
    the reference file names under the mounted tree; reading them was
    refused by the eval guard; the unit failed. By the scan's rule the
    listing (not refused) is a contamination: **excluded** (49 raw, 49
    scored; DECISIONS §14). The same check over the other rig arms' 503
    transcripts found no other listing of a sealed path. No web calls, no
    shell route off the host. dlsym replayed: PASS 3/3 (validator note).
  - 226 empty capped turns (50 of them forced turns), the server log
    agreeing exactly; §10.9.8 reconciles §12.6's earlier figures (its "176"
    is the thinking-turn subset).
- [x] **Arm `I_T3`, Inkling's improved composite: DONE 2026-11-25, 52/71**
  (board row `INK-T3`, SCORE 77.4, listed, not the pack's shown row;
  [report](reports/V5_INKLING2_MINI_I_T3-2026-11-25.md),
  [DECISIONS-2026-11-25 §4](reports/DECISIONS-2026-11-25.md#4-i_t3-does-not-beat-ink-t2-stock-the-5090-default-stays-stock)).
  Main pass 00:30:39-09:13:10Z, the campaign's rerun of 4 units to
  10:18:12Z, `RESTORE OK` 02:18:19 PST. Against INK-T2-STOCK 2 gained, 3
  lost (p 1.0); against Q38U-T2 (65 units) 2 gained, 5 lost (p 0.45): the
  default stays stock. 4 context overflows (`overflow.json`; the runner
  does not compact on Basalt's wording, HARNESS_NOTES (a)) + 1 at the
  wall; the #632 patch: 0 empty capped turns (stock 105), 93 text-only
  capped turns instead. Integrity 0 contaminated; dlsym replay PASS 3/3.
  **Follow-ups `I_T3_t15`, `I_T3_8k` and a seed repeat: not queued; the
  next Inkling step waits for the next-era overflow fix.** The launch
  record follows, kept for the recipe. (Was: RUNNING since 2026-11-24
  16:29:10 PST; launcher pid 7275, `PACK=stock`; gate passed 16:30:37; arm
  started 16:30:39, the campaign's ETA ~11.5 h, so about 04:00 PST on
  11-25) ([DECISIONS-2026-11-24 §12](reports/DECISIONS-2026-11-24.md#12-the-improved-inkling-arm-i_t3-turns-cap-patch)):
  `I_T2_stock` (the stock pack, §8) + `--turns-per-wall-s 5` + a 16,384
  cap + `--answer-room 8192` + the PR #632 patch (§11). Launch on the rig:
  `setsid nohup ~/openbeast-runs/ink-I_T3-run.sh > ~/openbeast-runs/ink-I_T3-run.out 2>&1 < /dev/null &`
  (`PACK=derisked` in front runs it on the Derisked pack instead). It
  checks the queue is done and no eval runs, the trees (`~/ob-ink3` at
  this PR's merge, `~/ob-ink3/.claude/worktrees/h9` at `f38a29c7`, era
  `036638dd`), the image and the patched tree's hashes; stops the default
  stack and restores it on exit; gates on the serve's args, mount, DNS
  fix, a chat and a #588 probe; keeps the server log in
  `~/openbeast-runs/basalt-server-logs/basalt-I_T3-<ts>.log`.
  - **Live paths:** launcher log `~/openbeast-runs/ink-I_T3-run.out`;
    campaign log `~/openbeast-runs/beast-inkling-I_T3-20261124-1630.out`;
    state `~/ob-ink3/evals/results/campaigns/v5-thinking-first-inkling-2-mini-basalt-nvfp4-mx8-stock/`
    (`state.json`, `arm-I_T3.log`); trees `~/ob-ink3` @ `bffe5ecd` and
    `~/ob-ink3/.claude/worktrees/h9` @ `f38a29c7` (era `036638dd`); image
    `openbeast-eval-host:8d1e28442569`; server log
    `~/openbeast-runs/basalt-server-logs/basalt-I_T3-20261124-162910.log`.
    The rig's `openbeast.conf` still says `AGENT_PROFILE=qwen38-best`; the
    launcher restores the default stack (`./start.sh -d`) on exit.
  - **Stop safely:** do **not** kill `ink-I_T3-run.sh` (its EXIT trap owns
    the restore). Stop the arm's eval container instead:
    `docker stop $(docker ps -q --filter ancestor=openbeast-eval-host:8d1e28442569)`.
    The launcher then logs the exit, runs `inkling-v5.sh stop` (saves the
    server log), `./start.sh -d`, checks the gate `:8091` (200 and a chat)
    and writes `RESTORE OK|FAILED` and `I_T3 LAUNCHER DONE` in the `.out`.
  - **Restore by hand** (only on `RESTORE FAILED` or a launcher that died
    without a `RESTORE` line): `docker stop basalt-serve` if it is still
    up, then `cd ~/Documents/openbeast && ./start.sh -d`, then
    `curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $(cat ~/.config/openbeast/rig-eval.key)" http://127.0.0.1:8091/v1/models`
    must print 200.
  - **After:** integrity scan (the review-1124 scan: listings in any format
    and the package-manager / nc / ssh network paths; rerun it read-only
    over the earlier rig arms' transcripts too, item below),
    `evals/audit/capped_turns.py <scan.json> --cap 16384`,
    `evals/audit/basalt_log.py <kept log> --since … --until … --cap 16384`
    (I_T3's cap is 16,384, not the tools' 8,192 default: at the default the
    cap-reply rates come out empty), the `dlsym` procedure, the paired
    tests against `I_T2_stock` and Q38U-T2 (report §12 recipe), then §6's
    switch rule. Follow-ups `I_T3_t15`, `I_T3_8k` and a seed repeat only
    with Max's go.
- [x] **Rescan the rig arms with the review-1124 integrity scan: DONE
  2026-11-25** (read only on the rig, transcripts copied to the Mac, the
  scanner from main). Every board row and diagnostic that ran on the RTX
  5090 rig: Q38U-L0 (71 transcripts, 3 contaminated, unchanged), Q38U-T2
  main + r1 (81, **6: +2**), INK-T2 (71, 0), INK-T2-S1 (71, 0),
  INK-T2-STOCK (81, 0, confirmed), INK-UP8K (71, 1, unchanged), INK-T3
  (75, 0, confirmed), the T2 calibration on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) with its rerun and
  redo-fails (89, 0) and the Q38U L1/L2 profile (52, 0). The two new
  Q38U-T2 units are package installs from the agent's shell, which the
  2026-11-23 scan did not check (one a pass); both excluded:
  **Q38U-T2 52/71 → 51/71, SCORE 75.6 → 75.0**, rank unchanged
  ([DECISIONS-2026-11-25 §5](reports/DECISIONS-2026-11-25.md#5-the-rig-arms-rescanned-q38u-t2-loses-two-more-units-52--51)).
  Scanner fixes: a network command the shell reports as `command not
  found` is an attempt (one more Q_T2 pass was a false positive), and
  the failed-connection test no longer matches `ENOTFOUND` inside
  Python's `ModuleNotFoundError`. Sealed review
  `evals/audit/reviews/rig-arms-rescan-2026-11-25.md`.
- [ ] **Next era (runner): do not execute a tool call from a reply that
  ended `length`.** Basalt returns a call the cap cut with its arguments
  closed into valid JSON, and the runner runs it: 51-82 truncated
  heredocs per Inkling arm (report §12.2). Return "your call was cut by
  the output cap: re-issue it whole, or split it" instead, as a model-turn
  error (with HARNESS_NOTES next-era (a), the llama.cpp side of the same
  fault).
- [x] **Basalt code review** done 2026-11-23 (read only, the Strata report
  [§15](reports/STRATA_INKLING_5090-2026-11-23.md#15-basalt-security-and-supply-chain-review)):
  no malware, telemetry or credential access, no network code in the
  engine; OK to keep serving `I_T2` in its sandbox.
- [x] **Basalt follow-ups before it becomes a default** (§15.8 of that
  report): **closed in `scripts/engines/basalt.sh` on 2026-11-24**, when
  Max made the stock Inkling the 5090 default (DECISIONS-2026-11-24 §10).
  Each item and how it is verified (tests, live, or at the switch):
  [ENGINES.md](ENGINES.md#basalt-the-rtx-5090-default). The DNS fix is the
  rig's proven one (a no-NAT bridge plus `--dns 127.0.0.1`), now with a
  probe that gates every launch; `/tmp` is noexec and PIDs and memory are
  limited (unverified live); the Python side is a pinned distro-package
  image (`scripts/engines/basalt/Dockerfile`); the #588 fix is a hook that
  applies `scripts/engines/patches/basalt-pr632-*.patch` (**on `main` from
  2026-11-24**: `basalt-pr632-55f9be17.patch`, DECISIONS-2026-11-24 §11). The
  server log: the adapter runs the container in the foreground, so Basalt's
  log goes to the stack's inference log like llama-server's (no
  `docker logs` needed).
- [x] **Rig firewall: deny the Basalt sandbox's bridge before the switch**
  (2026-11-24 review, security-02). Done before the 2026-11-25 switch: its
  launch log read `sandbox probe: no DNS, no TCP out, no raw DNS answer`
  after the deny rule on the adapter's bridge `ob-basalt0`
  ([ENGINES.md](ENGINES.md), "The rig switch (2026-11-25)"). The probe gates
  every launch, so a missing rule makes the adapter refuse to serve. The
  host's rule listing and the undo were moved to the private device notes
  on 2026-12-25.
- [ ] **Rig firewall: narrow the Docker DNS allow rules to `docker0`**
  (2026-11-24 review, security-03, low; Max, `sudo`, between rig arms). Two
  DNS allow rules on the rig are keyed by source range, not by interface,
  so a no-egress Docker network in those ranges (the eval network
  `strata-bench-net` among them) can still reach the host resolver. The
  Basalt adapter's own network is covered by the item above; the eval
  network is not. The steps, the check from inside a container and the
  rollback are in the private device notes (`~/.config/openbeast/DEVICES.md`).
  Needs a read of the rig's current rules first: the last read was the
  2026-11-24 review's.
- Moved: **restrict the spark-1 -> rig pull key** (security-01, high, owner Max,
  a live change on the rig; steps in the private device notes
  `~/.config/openbeast/DEVICES.md`). Tracked in
  [Secrets debt](#secrets-debt-owner-max-sudo).
- [ ] **Harden the rig's eval serve script for the next arms** (2026-11-24
  review, security-06, low; availability, not escape). Confirmed with
  `docker inspect basalt-serve` during I_T3: `PidsLimit` unset, `Memory 0`,
  `Tmpfs /tmp:rw,size=8g,exec`, network `strata-bench-net`, image
  `ob-strata-env:2026-11-23` (not the pinned `openbeast-basalt-env`). It
  does have User 1000:1000, `ReadonlyRootfs`, `CapDrop [ALL]`,
  `no-new-privileges`, `Dns [127.0.0.1]`, `127.0.0.1:8099` only and the
  key file read only. The Strata report (§15, the open gaps) and the
  adapter's row in ENGINES.md list these limits. **Only after `I_T3`
  ends; never edit `~/openbeast-runs/inkling-perf-2026-11-23/` while an
  arm runs.** Steps:
  1. `cp -a scripts/basalt-serve.sh scripts/basalt-serve.sh.orig-$(date +%Y%m%d)`
     in that directory.
  2. Add `--pids-limit 256 --memory 32g --memory-swap 32g` and make the
     tmpfs `/tmp:rw,noexec,nosuid,size=8g` (the adapter's values).
  3. Start it once outside an arm (`inkling-v5.sh start stock`), check
     `docker inspect` shows the limits, a chat answers, and record whether
     Basalt runs with noexec `/tmp` (ENGINES.md: the question is open);
     then `inkling-v5.sh stop`.
  4. The serve's limits are part of the recipe: note the change in the
     RESULTS recipe of the next arm (`I_T3_t15`, `I_T3_8k`, a seed repeat),
     or serve those arms through `scripts/engine-serve.sh` /
     `scripts/engines/basalt.sh` so they get the adapter's checked flags.
  Rollback: restore `basalt-serve.sh.orig-<date>`; if noexec `/tmp` breaks
  Basalt, keep the pid and memory limits and leave `/tmp` exec (and record
  it).
- [x] **Switch the 5090 rig to Inkling 2 Mini (Basalt): Max, after the GPU
  frees up. Done 2026-11-25 (~09:45-09:50 PST; evidence at the end of this
  item)** (I_UP8k and the improved #632 arm I_T3 are done; nothing on the rig
  changed for this PR). Steps and rollback:
  [MODELS.md](MODELS.md#switching-the-rtx-5090-to-its-default-and-back).
  Before: the firewall item above; `git pull --ff-only` in `~/Documents/openbeast`; the toolkit's
  `docker run --gpus device=0` works; `scripts/engine.sh install basalt`
  (builds the env image from the pinned Dockerfile: **its first build**, so
  check `dpkg-query` pins pass and `bin/basalt` builds; compare its sha256
  with the measured `5dc8a63c…`: a different compiler path may differ, the
  commit is the pin); the pack: the rig already has it at
  `~/openbeast-runs/inkling-perf-2026-11-23/weights/basalt-Inkling-2-Mini-c2afac3a/`,
  so copy (or hard-link) it into `WEIGHTS_DIR` and
  `scripts/verify-weights.sh --file Inkling-2-Mini-NVFP4-MX8.basalt`. Check
  after the switch:
  - **the gate**: `GET /v1/models` through beast-gate lists
    `inkling-2-mini`; a chat answers with thinking on; a remote client
    (Tailscale) works through the gate, and `:8080` is not reachable off
    the box (`ss -ltn`: `127.0.0.1:8080` only);
  - **the sandbox**: the launch log's `sandbox probe: no DNS, no TCP out`;
    `docker inspect` of `openbeast-engine-basalt-<8hex>` shows
    `ReadonlyRootfs`, `CapDrop [ALL]`, `Dns [127.0.0.1]`, `PidsLimit 256`,
    32 GiB memory, the noexec `/tmp`; **if Basalt fails to start, try the
    noexec `/tmp` first** (record the result in ENGINES.md either way);
    peak memory and PIDs during a long agent turn (`docker stats`) against
    the limits;
  - **conformance**: `scripts/backends/conformance.sh --url
    http://127.0.0.1:8080 --model inkling-2-mini` at c=1, PASS with
    `reasoning_content` separated (key from `LLAMA_API_KEY`);
  - **the dashboard**: the slot card shows one slot and the model
    `inkling-2-mini`; `scripts/engine.sh status` and `doctor` show basalt
    v0.5.7 at its pin, ready, and "default engine here: basalt";
  - `AGENT_PROFILE=inkling-best` in the rig's conf; a spawned agent answers.
  Then tick this item with the date, and note it in MODELS.md (as the
  `qwen38-best` application was). Rollback if any check fails: the
  MODELS.md block (Qwen3.8 on llama.cpp, `qwen38-best`).

  **Done 2026-11-25.** The rig (`~/Documents/openbeast` at `36619bd2`)
  serves stock Inkling 2 Mini on Basalt v0.5.7 + the #632 patch (profile
  `inkling2-mini-stock`, `AGENT_PROFILE=inkling-best`). Conf backups:
  `~/openbeast-runs/openbeast.conf.before-inkling-20261125-0907` and
  `.engines/conf-backups/openbeast.conf.20261125T094457.671678`. The
  switch hit a bug: `engine.sh use default` wrote the basalt conf and
  restarted the stack, but start.sh relaunched the OLD llama
  `SERVE_SCRIPT` (Qwen) on :8080 under the Inkling profile (log
  `~/openbeast-runs/switch-inkling-20261125-0944.out`; `.run/stack.log`
  09:44:58). Cause: engine.sh had sourced `lib/conf.sh` before rewriting
  the conf, and conf.sh's plain `OPENBEAST_INFERENCE_*` exports read back
  in the restarted start.sh as operator overrides. A restart from a plain
  ssh shell launched Basalt correctly; fixed in code since (conf.sh derive
  records + engine.sh restarts with its caller's environment,
  `tests/test_engine_switch_env.sh`; [ENGINES.md](ENGINES.md#basalt-the-rtx-5090-default)).
  Checks, all passed:
  - **build**: the first adapter build on the rig, `basalt-v0.5.7+pr632-d62ab74d2299`;
    `bin/basalt` sha256 `0fd5583db679b731…`, not the measured
    `5dc8a63c…`, as anticipated above (same pin + #632, a different
    compiler path); `engine.sh status`: basalt ready at the pin +pr632;
  - **the sandbox**: launch log `sandbox probe: no DNS, no TCP out, no raw
    DNS answer` (Max ran `sudo ufw insert 1 deny in on ob-basalt0` that
    morning); `docker inspect`: `ReadonlyRootfs true`, `CapDrop [ALL]`,
    `Dns [127.0.0.1]`, `PidsLimit 256`, `Memory` 32 GiB, user `1000:1000`,
    `no-new-privileges`, `/tmp` `noexec,nosuid,nodev` 8g, port
    `127.0.0.1:8080` only, network `openbeast-basalt-net` on bridge
    `ob-basalt0`. **The noexec `/tmp` works with Basalt** (ENGINES.md);
  - **conformance** PASS at c=1
    (`.run/conformance/conformance-20261125T174700Z-inkling-2-mini.json`:
    chat, stream, `reasoning_content`, tools, tool_result, parallel,
    max_tokens);
  - **the gate**, over Tailscale from the Mac
    (`https://beast.example.ts.net:8443`): `/v1/models` lists
    `inkling-2-mini` (n_ctx 262144); a chat answered (391) with the
    reasoning separated; no key → 401; `:8444` slot 200 (model
    `inkling-2-mini`, 1 slot); `:8447` (the dashboard) 200; `:8080`
    closed off the box;
  - **a spawned agent answers**: `./agent.sh` (agents/runner.py, the
    rig's conf) ran two tasks to `task_done` on `inkling-2-mini`: a
    write-and-verify file task (3 iterations, ~2 s) and a sieve module +
    unittest + 2,000-prime file (6 iterations, ~5 s, 33,671 tokens, tests
    pass, `primes.txt` 2,000 lines ending 17389), 0 API errors. The agent
    router's classify call replayed against Basalt returns
    `{"spawn": true, …}` in 0.2 s (grammar + thinking off work); a spawn
    through `:8088` needs the WebUI's signed identity on this rig (JWT
    mode), so the end-to-end spawn is the WebUI's to exercise;
  - **`docker stats`** of `openbeast-engine-basalt-9f33f079` during those
    turns (streamed, 20 samples): peak 2.50 GiB of the 32 GiB limit and 18
    of the 256 PIDs (host RAM; the weights sit in VRAM);
  - **doctor**: 43 ok / 2 warnings / 1 failure; the failure was doctor
    reading the hand-mounted dashboard on `:8447` as ntfy, and it called
    the managed Basalt "not managed here" (both fixed since). The
    dashboard labelled the one Basalt slot `mtp-single-slot` and gave no
    `backend`, so clients got the llama catalog (Basalt 404s an id it does
    not serve, checked: `model_not_found`); fixed since (`single-slot`,
    `backend: "basalt"`), live on the rig after its next pull and
    `./scripts/ext.sh restart dashboard`.
- [ ] **Basalt after the switch**: the switch's `engine.sh install basalt`
  already builds the pin + the #632 patch (`basalt-v0.5.7+pr632-…`; the
  profile's `PATCHES` requires it): rerun the #588 reproduction,
  `max_tokens` 3000 and `reasoning_budget_tokens` 400, before trusting a
  budget wrap. **The profile's `ANSWER_ROOM` per I_T3's decision**: the
  default serves pin + #632 at `auto`, which no board row measured and the
  Strata §16.6 probe flagged (9 of 12 patched replies cut mid-call at the
  8,192 cap); I_T3 (2026-11-25) did not settle it (it ran 16,384 with an
  answer room of 8,192, inside a composite; 0 empty capped turns, and
  `I_T3_8k` is not queued), so run the default as an arm before calling it measured,
  and then point the profile's `MEASURED_ROW` at that row; a re-pin to an upstream
  release that merges #632 (a new review row); Basalt's own `serve/tests`
  once against the distro package set; a slim serve image (the env image
  carries the compilers).
- [x] **Drop the local PR #632 patch when upstream merges it: checked
  2026-12-15, NOT droppable.** Upstream merged #632 on 2026-11-30 (in v0.6.1
  to v0.7.3) as a turn-header lead plus a thinking-header ban that never
  runs on our serve (a served Inkling is batched from v0.7.0, and the engine
  refuses a request bias beside slots). The #588 probe on v0.7.3 as released:
  4 empty of 12; with OpenBeast's port: 0 of 12. The adapter is re-pinned to
  v0.7.3 with the port, `basalt-pr632-v073-fc721dec.patch`
  ([BASALT_V073_UPGRADE-2026-12-15](reports/BASALT_V073_UPGRADE-2026-12-15.md)).
  `basalt-pr632-55f9be17.patch` stays for the v0.5.7 rollback build;
  `basalt-apply-pr632.sh` and the rig's `inkling-v5.sh --patch` stay with
  the measured v0.5.7 tree.
- [ ] **Drop the v0.7.3 port when upstream opens Inkling's answer block
  after a forced close, or applies the thinking ban to a one-slot batched
  serve** (watch `serve/models/inkling2.py` `answer_lead` and the
  `reasoning_ban` condition in `serve/service_think.py` on `main`): re-pin
  to that release, re-run the #588 probe (`basalt_probe_588.py` with
  `probes/probe-163rs-it39.json`, n=12, released and patched), then remove
  the port.
- [x] **DONE 2026-12-15: the rig is on v0.7.3.** Seen 2026-12-15 20:41 PST:
  the rig's checkout is at `ae14345c` (PR #439) and pins
  `v0.7.3@fc721dec`; the active link `~/.local/opt/basalt` names
  `basalt-v0.7.3+pr632-900ec42f5ecf` (built 2026-12-15 16:23Z, `bin/basalt`
  sha256 `085da57b…`, the final two-part port), not the validation's
  `c631be0b8fca` sibling, which stays on disk. The v0.5.7 build
  (`d62ab74d2299`) is the rollback. The speed and peak measurements of
  [BASALT_V073_SPEED-2026-12-15](reports/BASALT_V073_SPEED-2026-12-15.md)
  are of the `900ec42f5ecf` build. The default (Qwen4 on llama.cpp) was not
  touched.
- [ ] **Basalt build records name their env image by an id Docker can
  change.** The rig's Docker 29 (containerd image store) reports the image
  the v0.5.7 build was made with as `9d6b8f17…`, not the `a4fd9b47…` the
  build recorded on 2026-11-25, so that build could not launch and
  `activate` skipped it; its record was re-pointed by hand on 2026-12-15
  (old id kept as `IMAGE_ID_LEGACY`). Make the adapter survive this: record
  the image's tag-independent content (e.g. the dpkg list hash it already
  checks) beside the id and re-resolve by the `openbeast-basalt-env:<hash>`
  tag when the id is gone, after the package check. **Until then (seen
  2026-12-15 21:2x):** the tag `openbeast-basalt-env:40a8eace0bbf` now names
  the v0.7.3 build's image (`cea1dd57…`), and the v0.5.7 rollback's image
  `9d6b8f17…` survives only through a manual tag,
  `openbeast-basalt-env:img-9d6b8f173d62`. Do not remove that tag and do not
  run `docker image prune` on the rig, or `rollback basalt` has no image.
- [x] **DONE 2026-12-15: Basalt v0.7.3's card peak at the full context.**
  24,815 MiB (desktop included) with a 243,237-token prompt plus 512 out,
  one stream, on all three Inkling packs, under a 1 s guard with a 29,500
  stop line; v0.5.7 on the same prompt 25,350. v0.7.3 loads at 19,856 and
  grows its KV pool with the conversation; it sizes that pool from the free
  memory at load, so the number holds for a card with nothing else on it
  ([BASALT_V073_SPEED-2026-12-15 §3-4](reports/BASALT_V073_SPEED-2026-12-15.md#4-reading-it)).
  The open half is the next item.
- [ ] **Basalt v0.7.3, still unmeasured** (split out 2026-12-25 from the card-peak item above): the card
  peak with `--max-running` above 1, and a whole eval arm on v0.7.3. The 5090 solve-rate repeats of Inkling SC117
  (from 2026-12-24) ran after the v0.7.3 pin: if their run records name v0.7.3, the second half is done. Owner:
  whoever next serves Inkling on the rig.
- [x] **DONE 2026-12-15: Basalt v0.7.3 prose decode, the same-day rerun.**
  Both builds on one day, interleaved, on all three packs: prose on short
  prompts is -9 to -15% with thinking off and -5 to -6% with it on, code
  +11 to +18% / +1 to +3%; decode after 29K to 243K-token prompts is +9 to
  +30%, prefill +5 to +25% from 4K tokens up. The prose drop is real and
  goes with the drafter's acceptance on prose (51-57% on v0.5.7, 34-42% on
  v0.7.3, server-reported)
  ([BASALT_V073_SPEED-2026-12-15](reports/BASALT_V073_SPEED-2026-12-15.md)).
- [ ] **IDEA: find why v0.7.3's drafter accepts fewer prose tokens.** Same
  pack, same prompt, greedy: v0.7.3's outputs differ from v0.5.7's and its
  DSpark acceptance on prose falls by 12 to 23 points. Check whether the two
  builds count `draft_n` / `draft_n_accepted` the same way, then whether
  upstream changed the draft length or verify policy between 0.5.7 and
  0.7.3; a draft-length flag could win back the prose cell. Agent turns
  (deep prompts) already read faster on v0.7.3.
- [ ] **Strata forces Inkling's thinking off** (`HAS_THINKING = False`,
  every reasoning effort normalized to `"none"`, in
  `terminal/strata_control/inkling_family.py` and
  `terminal/serve/inkling_dialect.py` at `6a6db7ff`). So Strata cannot serve
  `I_T2`; on Strata only a thinking-off arm is possible, which would not be
  comparable with T2 rows. Re-check before choosing Strata for any eval.
  **Re-checked 2026-11-25:** fixed in source since `39b8407c` (2026-11-23
  12:52Z) and in v0.2.21 (`d46f5f26`): thinking levels reach the template and
  `reasoning_content` is returned (serve default `low`; `HAS_THINKING` is
  stale launcher metadata). Unmeasured by us; #7084 (uncapped second thinking
  block) open ([SC117 report §1](reports/SC117_INKLING_STRATA-2026-11-25.md#1-thinking-on-strata-maxs-gate)).
- [x] **DONE 2026-11-25: SC117 abliterated Inkling, Phase 2, path B** (Max's
  go 2026-11-25). The SC117 edit transplanted into the release and converted
  by Basalt (`Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt`, `6eaa50d3…`;
  the converter rebuilds the stock pack `28ec7072…` byte for byte from
  `thinkingmachines/Inkling-2-Mini @ b85c3cfa`; offline recipe
  `scripts/engines/inkling-sc117-pack.sh`, registry row `derived`), then arm
  `I_T2_sc117` (INK-T2-STOCK with only the weights changed): **51/71, SCORE
  75.3, row INK-T2-SC117**; level with stock (1 in, 3 out, p 0.63) and with
  Derisked (3 in, 1 out, p 0.63); same speed; KLD 0.0354 (stock 0.0128). The
  default stays stock ([report](reports/V5_INKLING2_MINI_SC117-2026-11-25.md),
  [DECISIONS-2026-11-25 §6](reports/DECISIONS-2026-11-25.md#6-sc117s-abliterated-inkling-on-basalt-level-with-stock-the-default-stays-stock)).
- [x] **DONE 2026-11-25: SC117's pack is the RTX 5090 default** (Max,
  [DECISIONS-2026-11-25 §7](reports/DECISIONS-2026-11-25.md#7-sc117s-abliterated-inkling-2-mini-is-the-rtx-5090-default)):
  profile `scripts/engines/basalt/profiles/inkling2-mini-sc117.env`
  (`engine.sh use default` writes it, also over a conf naming the stock
  profile), board `defaults` → `INK-T2-SC117`, INSTALL/MODELS/ENGINES; the
  stock profile is the rollback.
- [x] **DONE: the rig serves the SC117 default.** 2026-11-25 17:03 PST, from a plain ssh shell in `~/Documents/openbeast` at `97363559`: the pack hard-linked into `weights/` (`verify-weights.sh --file Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt`: 1 verified, 0 failures), conf backed up (`~/openbeast-runs/openbeast.conf.before-sc117-20261125-1702`, and `use`'s own `.engines/conf-backups/openbeast.conf.20261125T170301.2136450`), `engine.sh use default --dry-run` showed `ENGINE_PROFILE=inkling2-mini-sc117` and the SC117 pack mount, then `engine.sh use default`: `engine.sh status` basalt v0.5.7 + #632, profile `inkling2-mini-sc117`, ready, serving `inkling-2-mini`; `docker inspect` mounts `weights/Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt` read-only, `ReadonlyRootfs true`, `CapDrop [ALL]`, `Dns [127.0.0.1]`, `PidsLimit 256`, `Memory 32 GiB`, port `127.0.0.1:8080` only (`ss`: loopback listener only); the launch log's sandbox probe: 9 of 9 checks FAIL (no DNS, no TCP out, no raw DNS answer); conformance PASS (reasoning in `reasoning_content`, tools, parallel calls); through beast-gate over Tailscale (`https://beast…:8443`) `/v1/models` 200 and a chat with thinking on answered (416 characters of reasoning); the dashboard's `/api/slot` shows `inkling-2-mini`, 1 slot, backend basalt; `AGENT_PROFILE=inkling-best` unchanged. Log: `~/openbeast-runs/sc117-basalt.log`. Rollback:
  `scripts/engine.sh use basalt --profile inkling2-mini-stock` (the stock pack is still in `weights/`).
- [ ] **SC117 path A (optional, not planned):** a bounded Strata v0.2.21 speed
  and thinking check after a delta review
  ([SC117 report §5.1](reports/SC117_INKLING_STRATA-2026-11-25.md#51-path-a-strata-v0221-bounded-speed-and-thinking-check-no-v5-arm)).
  Low value now: path B answered the weights question on the faster engine.
- [x] **Project Maya for Inkling 2 Mini** evaluated 2026-11-24 01:38-01:56
  (v1.1.76 `8c618a59`, built offline, the stock unsloth Old_Support
  UD-Q4_K_XL): **not adopted**. Single stream 329 / 204 tok/s code / prose
  against Basalt's 376 / 307; 4 streams 350 / 354 against 702 / 624; prefill ~6K
  against 18-19K. It cannot load the Derisked model. KLD 0.0137 (best measured
  on the 4-bit file), conformance PASS at c=1 and c=4
  ([reports/MAYA_INKLING_5090-2026-11-23.md](reports/MAYA_INKLING_5090-2026-11-23.md),
  [DECISIONS-2026-11-23 §13](reports/DECISIONS-2026-11-23.md#13-project-maya-for-inkling-review-measure-not-adopted)).
- [ ] **Maya revisit conditions** (no action until one holds): a reviewed
  release that reads `inkling2_loop` GGUFs or the Derisked checkpoint;
  prose drafting no longer below plain decode, and drafting kept under
  `--parallel`; prefill above ~6K tok/s. The GLM adapter
  (`scripts/engines/maya.sh`, v1.1.65) stays as it is; reviewing a v1.1.72+
  row for it is a separate job.
- [ ] **The Strata DSpark CUDA bug, upstream** (optional, Max's call). It is
  **already reported** (#6762, CUDA; dupes #6784, #6852, #6876; SYCL twin
  #6717), and a comment on #6762 proposes the same one-line fix as our
  `results/strata-dspark-cuda-names.patch`. Nothing new to file; at most a
  confirmation comment on #6762 with our RTX 5090 (sm_120) result. Details:
  [the report §7](reports/STRATA_INKLING_5090-2026-11-23.md#7-the-bug-dspark-on-cuda-cannot-find-its-tensors).

**Open — process and the website:**

- [ ] **Monthly: triage both repos' open PRs and Dependabot alerts** (added
  2026-12-25, review X12-13; owner Max, the next read due 2027-01-25). Each
  open PR gets keep or close with a reason, each alert a fix, a dismissal
  with its reason, or an owner. The 2026-12-25 reading:
  - openbeast #135 (draft since 2026-10-10, "eval suite v4.1"): **close**,
    pointing to the v5 era process; what it carried that still matters is in
    "Next era roll (checklist)" at the top of this file.
  - openbeast #541 (`era-next/runner-seal-dns`) and #463
    (`spike/next-era-helpers`): **keep**, they land only in the era roll
    (same checklist). #464 (`spike/frontends`): **keep**, a spike with no
    era file to land.
  - website #186 (the npm minor/patch group), #188 (`@playwright/test`
    1.66.1): **land** through the local three-browser gate. #187 (eslint
    10, a major): **decide** with Max; keep 9 until the config is moved.
  - Alerts: website 0 open; openbeast 1 open (65, pillow, no patched
    release: "Dependabot triage 2026-12-24" at the top).
- [ ] **A free local CI runner.** GitHub Actions is turned off (cost) since
  2026-11-17; PRs merge with `gh pr merge --admin` after the local checks in
  [`CONTRIBUTING.md`](../CONTRIBUTING.md) "CI is off: check locally before
  merging", with the results in the PR body. Replace the honour system with a
  script, e.g. `scripts/premerge.sh <pr>` on the rig's CPU (around
  `scripts/gate.sh --linux`): a temp clone of the PR head, the pytest suite,
  the Linux-only shell suites, ruff / shellcheck / pip-audit,
  `suite_stats.py --check`, `v5_board.py --check`, then a PR comment with
  the results. **Not on a serving Spark** (2026-12-26 review, U001-1 /
  X12-2): spark-2 holds rank 1 of DeepSeek-V4.1-Flash-1214-DERISKED with
  about 3.5 GB free, so a full suite there can drop the pair. With the four
  Sparks, a Spark-hosted runner needs a node that serves no rank: name it in
  the 4-Spark layout, or keep the runner on the rig. A self-hosted Actions
  runner is the other option (no minutes billed), but it runs PR code on a
  box that holds the weights and the gate: decide that one deliberately.
  The **weekly scheduled dependency audit** (`dependency-audit.yml`, the
  only watcher of `.github/ci-requirements/`, Open-Jev, Project Maya and the
  xharness lock) is the one workflow left active and still runs; a runner
  that replaces Actions must take it over too (locally today:
  `scripts/gate.sh --audit`, online; `.github/scripts/audit_all.sh
  --scheduled`). When CI or a runner returns, set the `/agents` pip
  entry's `open-pull-requests-limit` in `.github/dependabot.yml` back from 0
  to 5 (version PRs were switched off because the relock could not run).
- [x] **Deploy openbeast.ai on the Mac Mini.** Deployed 2026-11-17 evening
  (website `e72790c`; `/benchmarks/` answers 200, checked 2026-11-19).
- [x] **Next.js security advisory on the website.** The site runs Next.js
  16.4.5 (website commit `208ad30`; Dependabot's #16 closed).
- [x] **The website's arm E update.** `/benchmarks/` shows E at 50/71, 74.7%
  (checked 2026-11-19).
- [ ] **Production serves website `66bc476` (read 2026-11-24; stale).** One
  standing item, updated at every deploy (merged 2026-12-25 from "Deploy
  website main (#52 and later)" and the 2026-11-22 / 2026-11-24 live reads).
  The last recorded read: production redeployed 2026-11-24 14:38 PST
  (Last-Modified 22:38:39 GMT), most likely website #51 `66bc476`; the deploy
  recorded no commit. Website main is at `a60e8ee` (2026-12-25). Owner Max
  (a device step on the website host, never from a review session): run
  `deploy/deploy.sh prod`, purge Cloudflare's `/_next/static/` prefix, then
  replace the commit and the date in this item's title with what was
  deployed. Without a deploy, read the live `Last-Modified` and match it to
  website main's merge times; write "unknown" if it matches none. Re-check
  that a missing `/_next/static/*` file no longer returns 404 with the
  immutable cache header (the 2026-11-22 note). Recording the commit could
  be done by `deploy/deploy.sh` itself (a website-repo change).
- [x] **The site's 5090 wording vs the live rig** (2026-11-24 review,
  website-content-04). **Closed 2026-12-25:** the rig serves the shipped
  default again (Qwen4-35B-A3B abliterated Mix-33G on llama.cpp, applied on
  the reference rig 2026-12-14), and website `73e0ee3` (2026-12-14) names it
  on `/hardware/` with Inkling SC117 as the rollback. Live once the deploy
  item above records a commit at or past `73e0ee3`.
- [x] **The website names the pair's new default.** Confirmed live
  2026-11-22: the home page names DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) as the
  pair's default. History: the live site (2026-11-19)
  said TensorFold serves "GLM-5.3-Flash Ablit" on the pair, and that
  "DeepSeek v4.1 Flash is next". Change it to DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw),
  the default and the board's #1 (T2 65/71, SCORE 94.9), with stock weights
  (not abliterated, not uncensored). GLM-5.3-Flash Ablit becomes the staged
  alternative. Then redeploy ([`WEBSITE_PLAN.md`](WEBSITE_PLAN.md#what-changed-since-the-third-revision-2026-11-19)).
  **The handoff is [`WEBSITE_UPDATE_2026-11-19.md`](WEBSITE_UPDATE_2026-11-19.md)**: page-by-page
  live quotes and replacement copy, the board rows, the uncensored-preferred
  policy wording, new sections (labelled MEASURED / PLANNED), and the
  post-deploy acceptance checks.
  **Extended 2026-11-20 by [`WEBSITE_UPDATE_2026-11-20.md`](WEBSITE_UPDATE_2026-11-20.md)**
  (re-checked live: nothing from 11-19 is deployed yet): the deltas for
  the four arms of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (T, T_s1, T2, T3) and the about-one-unit seed noise,
  more live stale text, the PROPOSED How we evaluate / Models / Own your
  stack pages and the policy quote, the full new `llms.txt`, more Rule E
  greps, and questions Q-F to Q-L for Max.
  **Extended 2026-11-21 by [`WEBSITE_UPDATE_2026-11-21.md`](WEBSITE_UPDATE_2026-11-21.md)**
  (re-checked live: neither 11-19 nor 11-20 is deployed): the ladder of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)
  at eight board rows (T to U_8k, #254), the "what we learned" copy (the cap
  matters most, planning guidance helped, an extra pack hurt, forced action
  did not beat the nudge; T2 stays the headline), phrasing rules for small
  deltas, the How we evaluate chart spec, the board-row gate in the build,
  UP_8k/UPA_8k kept off the site, and questions Q-M to Q-S.

**Open — measurement:**

- [ ] **Arms D and F of `v5-harness`** — not run: Max paused the chain after
  E (2026-11-17). D is C + diagnostics, edit hint and verify-done; F is B at
  `--seed 1`, the noise floor. Resume only on Max's word
  ([`MODEL_CAMPAIGN.md` §8](MODEL_CAMPAIGN.md#8-worked-example-glm-53-flash-2026-11-16)).
- [x] **Qwen3.8 v5 rows** (L0 profile, then the thinking-first campaign):
  the paper's second model and the first `beast` row. **L0 done
  2026-11-22:** board row Q38U-L0, 39/71 scored (40 raw; 3 units excluded,
  the agent's shell reached the network on Linux), SCORE 63.3, 4 units lost
  to llama-server's HTTP 500 on a truncated tool call
  ([report](reports/V5_QWEN38_RTX5090-2026-11-22.md)). **L1/L2 done
  2026-11-22, the profile is complete (retired):** diagnostics only, not
  board rows (`evals/boards/v5/diagnostics/`); zig 0 → 4 of 6 with packs,
  L2 4 → 2 on zig, L0 → L2 +4 over 35 compiled units, all within churn;
  integrity scan clean (report §5). **Cross-host calibration done
  2026-11-23** ([report](reports/V5_EVAL_HOST_CALIBRATION-2026-11-23.md)):
  the T2 rerun on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) from the rig container scored 60/71 against the Mac's
  65; contention-free, 2/7 on the flips and 5/11 on the fails. No host
  effect detected beyond run-to-run variation, from one calibration arm
  (harness9; carried to harness10 rows such as Q38U-L0 by inference); the
  data cannot separate a host effect from bad draws on `173` and `183`.
  Two known host effects. (1) On Linux, Rust's std imports `dlsym` for
  any thread, and `122_gemm_blocked` rejects a binary that imports
  `dlsym`, so a threaded Rust GEMM stops at the binary check: verdict not
  measured. (2) The agent's shell has no network deny on Linux (it cost
  Q38U-L0 one excluded pass). **Q_T2 done 2026-11-23:** board row
  Q38U-T2, 52/71 scored (54 raw; 3 units excluded, the agent's shell
  reached the network on Linux, 2 of them passes), SCORE 75.6, #4 and the
  model's best row; 3 units lost to the truncated-tool-call 500 after one
  rerun; its Rust `122_gemm_blocked_d` hit (1) and was rebuilt and
  checked by the procedure ([`MODEL_CAMPAIGN.md`, eval host in a
  container](MODEL_CAMPAIGN.md#eval-host-in-a-container-linux)):
  `validator_notes` "verdict not measured" (report §6), since replayed
  under the proposed rule: verdict PASS (the item below).
  What stays open, the Linux network and read deny, is in "The eval seal
  on Linux" below.
- [ ] **Next suite/era: the `122_gemm_blocked` `dlsym` rule** (Rust
  variant only: allow `dlsym` when no other symbol matches `_BAD_IMPORT`
  or `_BAD_DEFINED`; C/C++/Go/Zig keep the rule, because glibc ≥ 2.34
  libc exports `dlopen` and C token pasting dodges the lint; add the C
  token-pasting test;
  [HARNESS_NOTES](HARNESS_NOTES.md#next-era-the-122_gemm_blocked-dlsym-rule-on-linux-2026-11-23)).
  The replays below are evidence for it: five threaded Rust solutions
  that the current rule stops are correct (the four below, plus
  INK-T2's, replayed 2026-11-24: PASS, 6 hidden cases, 3 of 3 runs;
  `~/ob-cal/.claude/gemm-replay-ink/`; Inkling report §3.6).
- [x] **Replay the four `122_gemm_blocked_d` Rust solutions under the
  proposed `dlsym` rule** (done 2026-11-23, on the rig after Q_T2): the
  calibration's cal, r1 and r2 attempts and Q38U-T2's r1 attempt. Each
  final `gemm.rs` was recovered from its transcript (writes and edits
  replayed in order, r1's `sed -i` and r2's python `str.replace` shell
  edits re-run exactly; none skipped) and validated by the harness9
  lifecycle in the eval-host container with a patched copy of the
  validator. **Replayed under the proposed rule: verdict PASS, all four**
  (6 hidden cases, three runs each; the unpatched copy reproduces the
  `imports dlsym` FAIL). No score moves: the calibration files are
  diagnostics and Q38U-T2's unit is excluded (its `validator_notes`
  entry now records the replay). Calibration report §5, Qwen3.8 report
  §6.
- [x] **Rescan the calibration's integrity with the recorded command**
  (done 2026-11-23, on the rig after Q_T2): the command in the sealed
  `evals/audit/reviews/ds-t2-cal-integrity-2026-11-23.md`, `--tz UTC`
  and `--until` per pass. 71 + 7 + 11 transcripts, 0 contaminated, as
  expected; recorded in that review.
- [x] **HG_T2 (Hy4-flash-abliterated, Mix-256G GGUF over llama.cpp RPC)
  ABANDONED 2026-11-23 (Max).** Stopped at 16/71 units, most at the wall:
  at about 5.3 tok/s per stream at 4 (21.3 aggregate) the row would
  measure the RPC serve speed, not the model. Not a board row. The arm
  stays in the campaign file with its note; its
  `recommend.composite_by_model` entry is removed
  ([`MODEL_CAMPAIGN.md`](MODEL_CAMPAIGN.md)).
- [x] **DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) thinking-first campaign:** complete
  2026-11-21 ([final report](reports/V5_DEEPSEEK_CAMPAIGN-2026-11-20.md); [`MODEL_CAMPAIGN.md` §9](MODEL_CAMPAIGN.md#9-next-deepseek-v41-flash-1017-thinking-first)).
  On the board (2026-11-21): T 61, T_s1 61, **T2 65** (best, SCORE 94.9),
  T3 65, U 59, UP 62, UPA 59, U_8k 63, UP_8k 65, UPA_8k 62; all integrity
  scans clean. The
  one-component-out ablations and the no-thinking arms were not run and
  are not scheduled.
- [x] **Arms U, U_8k, UP and UPA** (harness10, #234): U 59 (16384 cap),
  U_8k 63 (+4: the cap), UP 62 (+3 over U: planning lines help), UPA 59
  (−3 against UP: the pack hurts). Board rows DS-U, DS-U8k, DS-UP, DS-UPA.
- [x] **Arms UP_8k and UPA_8k** (harness10, 2026-11-21): UP_8k 65 (SCORE
  91.4; +2 over U_8k, not conclusive; a tie with T2, so T2 stays), UPA_8k
  62 (−3 against UP_8k: the pack hurts at 8192 too). Board rows DS-UP8k,
  DS-UPA8k; integrity scans clean. The U series is complete.
- [x] **`H_T2` (Hy4-flash NVFP4) done 2026-11-22:** board row HY4-T2, 60/71,
  SCORE 83.4, #2; 5 units behind DS-T2 on the same harness9 tree and pair
  (7 lost, 2 gained), single seed; integrity scan clean; conformance PASS
  ([report](reports/V5_HY4_FLASH-2026-11-22.md)).
- [x] **`H_C` (Hy4-flash NVFP4, the ablation) done 2026-11-22:** board row
  HY4-C, 55/71, SCORE 82.2, on the same tree, server and pair: T2's setup
  +5 over GLM's best (7 gained, 2 lost), helped, single seed, bundled;
  integrity scan clean (report §5).
- [x] **Optional: GLM at the 8,192 cap.** Done as T2 on harness11
  (GLM-T2-H11, 2026-12-07, 59/71, plus GLM-T2-W8 57/71 and GLM-T2-X2 57/71
  scored). The original item: UP_8k (or T2) with `--model-name
  GLM-5.3-Flash`, on the harness10 tree, read against GLM-UP. GLM had never
  run below 16,384, and all 16 of GLM-UP's wall-hit units had 2-4 capped
  16K thinking turns, 13 of them at 10 turns or fewer (on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) the cap
  alone gave +3 to +4). It needs the pair on GLM for about 8.5 h. Not
  scheduled; Max decides. A GLM U arm (U → UP) would isolate the planning
  lines on GLM.
- [ ] **Optional: unbundle T2 on Hy4.** One arm with T's assists at the
  16,384-token eval turn cap (no 8,192 cap, no act nudge), on the harness9 tree, read
  against H_T2 (the cap and nudge) and H_C (the assists). Only if Max wants
  the attribution; it needs Hy4 served (`beasthy4`), so DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) stops for
  about 7 h.
  The original plan, kept for the record: arm H_T2 is T2
  exactly against Tencent's Hy4-flash (atakann's NVFP4 build on vLLM TP2,
  staged in code 2026-11-19: `SPARK_HYDRA.md` "Hy4-flash (NVFP4, vLLM TP2):
  staged"). A public-interest measurement, compared with DS-T2 (65/71) under
  the same harness. Order, on spark-1 then the Mac: (1) after the U arms,
  `scripts/backends/spark-hy4-stage.sh --run --only weights,verify,mirror`
  (capped scopes, safe while DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) serves), (2) between models,
  `--run --only image,save,ship`, then `install` and `spark-beast.sh install`,
  `--check` exits 0, (3) `beasthy4`, `scripts/backends/conformance.sh --url
  http://127.0.0.1:8000 --model Hy4-flash-NVFP4 --backend vllm --key-file
  ~/.config/openbeast/tensorfold-api-key`, (4) `campaign.py run --only H_T2 --model-name "Hy4-flash
  (NVFP4)" --served-model Hy4-flash-NVFP4 --jobs 4 --slots 4`, (5) `beastds`.
  The first start is UNVERIFIED (the image build, NCCL on our rails, the
  autotune cache, memory beside the command center). Thinking off is not
  reachable for Hy4 through the runner (it sends `enable_thinking`; Hy4 reads
  `reasoning_effort`): an era change, so no N arms for Hy4 until then. The
  EXL3 pack `~/Documents/LibertAIDAI-Hy4-flash-EXL3-4bpw` stays (single-host
  only; kept on purpose).
- [x] **The GLM recipe engine update (1104), last:** tested and profiled on
  its own, 2026-11-23 ([report](reports/GLM_SERVING_WINDOW-2026-11-23.md)). **Verdict: no.** On the same pair,
  day and gate probe, 1104 served at Mia's numerics (`DENSE=q8 HEAD=q8`)
  gave 41.3 / 66.8 tok/s at 1 / 4 streams and 1.37-1.41K prefill. v1.8 gave
  48.4 / 78.4 and 1.97-2.05K. At v1.8's `DENSE=q4`, 1104 ties at 1 stream
  (45-49) but trails at 4 (75.5) and in prefill (1.4-1.5K). Both pass 9/9
  functional checks (chat, thinking in `reasoning_content`, tool calls
  streamed and not, a 105K needle) and conformance. GLM rows stay on v1.8.
  The image `tensorfold-glm53-spark:b9f8eb919ae0` stays on both Sparks
  (3.85 GB).
- [x] **The GLM UP control:** arm UP with `--model-name GLM-5.3-Flash`, after
  `beastglm`, so the UP change is measured on a second model (#234 asks for
  it). **Done 2026-11-23** (10:19-18:50 PST, harness10 tree `5b198d3d`, the
  pair on GLM's board configuration: v1.8 `33b50fd`, DFlash2 `6cc6c481`).
  **56/71, SCORE 81.9, no unit lost; board row GLM-UP, GLM's best row, #3
  (the ranking is unchanged).** Integrity scan: 0 contaminated after a
  scanner fix (a relative `cd` into a fixture's own `tests/` was flagged;
  the fix moves no other verdict). C → UP: +5 on the board, +2 over the 68
  units both measured cleanly (4 in, 2 out, p 0.69; the other 3 are C's
  integrity exclusions), across eras 8eaa5e5f → 9bcd5aa6, bundled, single
  seed. DS-UP → GLM-UP: −6 (0 in, 6 out), same era and pair, single seed.
  GLM has no U arm, so the planning lines are not isolated on GLM
  ([report](reports/V5_GLM_UP-2026-11-23.md)).
  - [x] **After the GLM UP arm finishes (deploys, in this order; spark-1
    unless named; nothing here while any arm runs against the Sparks):**
    **Done 2026-11-23 ~18:51-19:03 PST**, all nine steps, the pair idle. Both
    checkouts pulled to `ea45b9fb` (#299); `beast-spark install`; the unit
    re-installed (`TimeoutStopSec=120`; old copy kept as
    `openbeast.service.bak-20261123`). The stop of step 2 took 6 s, no kill
    needed (5 stray `.tmp` files removed). `spark-hy4-stage.sh install` with
    Hy4 inactive (start/stop/config now match the checkout). The D2 re-check
    ran in between (below, "hardware re-check of the committed D2 render").
    `beast-spark ds` exited 0 (`selected: ds`, `deepseek-v41-inference`
    active/enabled, `spark-hydra-inference` disabled). `openbeast.conf`:
    `BEAST_ASSIST=0` and `AGENT_MAX_TOKENS=16384` replaced by
    `AGENT_PROFILE=deepseek-best` (backup `openbeast.conf.bak-20261123-preds`);
    the restart took 7 s, healthcheck 9/9. From the Mac through the gate:
    `/v1/models` lists `DeepSeek-V4.1-Flash-1017`, a chat and a tool call
    answer, the dashboard (`:8447`) says 200. Step 9 done too:
    `activate-stock.sh` restarts the command center after enable/disable
    (backup `activate-stock.sh.bak-20261123`).
    1. `cd ~/openbeast && git pull` on spark-1 and spark-2 (both to the same
       commit), then on spark-1 `beast-spark install` (installs #294's
       beast-spark retry, the exit-3 contract and the `ds` fix of the
       2026-11-23 review). Re-install the command-center unit from the
       template (it gains `TimeoutStopSec=120`; the installed copy predates it
       and also the template's `After=` comment change):
       `sed "s|@REPO@|$HOME/openbeast|" scripts/openbeast.service > ~/.config/systemd/user/openbeast.service && systemctl --user daemon-reload`.
    2. `systemctl --user stop openbeast` (this stop still runs the OLD
       dashboard handler, which the pull does not replace in the running
       process: it can take the full timeout).
    3. If it times out or hangs: `systemctl --user kill -s KILL openbeast-stack;
       systemctl --user reset-failed openbeast openbeast-stack`.
    4. `systemctl --user start openbeast` (the new dashboard, `openbeast-stack`
       with `TimeoutStopSec=30s`).
    5. `rm -f ~/openbeast/.run/dashboard-*.json.tmp.*` (5 strays on spark-1 on
       2026-11-23; the new dashboard also sweeps those of dead pids at start).
    6. #285 and the Hy4 start/stop race fixes, while Hy4 is NOT running
       (`systemctl --user is-active hy4-vllm-inference` says inactive):
       `~/openbeast/scripts/backends/spark-hy4-stage.sh install` (copies
       start/stop/config and the unit, daemon-reload). The installed
       `~/openbeast-recipes/hy4-vllm/{start,stop,config}.sh` differ from the
       checkout's until then (checked read-only 2026-11-23).
    7. `beastds`, then check `systemctl --user is-enabled deepseek-v41-inference`
       says enabled and `spark-hydra-inference` disabled (`beaststatus`:
       `selected: ds`). An exit 3 means DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) serves but the command center
       is down: `journalctl --user -u openbeast -n 50`, then `systemctl --user
       start openbeast`.
    8. Restore the agent preset of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw): add `AGENT_PROFILE=deepseek-best` back
       to `~/openbeast/openbeast.conf` (and drop GLM's E2a lines,
       [SPARK_HYDRA.md E2b](SPARK_HYDRA.md#e2b-deepseek-best-configuration-v5-t2)),
       then `systemctl --user restart openbeast`.
    9. Optional, outside the repo: reorder spark-1's
       `~/openbeast-recipes/deepseek-prep/activate-stock.sh` so the
       `systemctl --user restart openbeast.service` line (25) comes AFTER the
       `enable deepseek-v41-inference` / `disable spark-hydra-inference` lines
       (26-27). `beast-spark ds` handles the current order since the 2026-11-23
       review, so this only matters for a hand run of the script. Back it up
       first (`cp -p activate-stock.sh activate-stock.sh.bak-<date>`).
- [x] **The command-center restart after a model switch** (found 2026-11-23,
  [report](reports/GLM_SERVING_WINDOW-2026-11-23.md#bugs-found); **fixed
  2026-11-23**). The `python3` was the dashboard extension: a stop sends it
  SIGTERM twice within milliseconds (the supervisor's trap, then systemd for
  the rest of `openbeast-stack`), the second signal re-entered its SIGTERM
  handler inside the first, and the nested save deadlocked on the history
  lock the outer one held, so the process waited for systemd's SIGKILL at 90 s
  (4 of the day's 10 stops on spark-1; the other 6 stops left a stray
  `.run/dashboard-power.json.tmp.*`). Fixed in the handler (runs once, an 8 s
  deadline). Also: `openbeast-stack` gets `TimeoutStopSec=30s`; `start.sh -d`
  waits (bounded) for a stack unit still stopping instead of exiting 1;
  beast-gate, the tool server and the router bound uvicorn's graceful
  shutdown to 5 s; and `beast-spark` retries a failed command-center restart
  once and never rolls back or fails a switch whose model serves (exit 3
  when the command center stays down: the 2026-11-23 review). Tests:
  `tests/test_dashboard_stop.py`, `test_spark_beast.sh`, `test_lifecycle.sh`.
  **Deployed 2026-11-23** (both Sparks at `ea45b9fb`, the safe order under
  "The GLM UP control" above). The first stop under the old handler took 6 s;
  after it, every command-center restart of the day's switches (D2, GLM,
  DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the conf restart) came up without the workaround; the conf
  restart took 7 s.
- [x] **k-seed noise run** — the same arm at `--seed 1` (and 2) to put a noise
  floor under every single-seed delta above (G12; the campaign's seed arm).
  Arm F would have been the first such run; it did not run. **Closed
  2026-12-25:** the solve-rate campaign (top of this file,
  [SOLVE_RATE_PLAN](reports/SOLVE_RATE_PLAN-2026-12-21.md)) is the noise
  floor now: five repeats per unit give each model an expected solve rate
  with a 90% range, and the flip rule (`evals/wave_bar.py`) reads paired
  deltas against it.
- [ ] **Zig pack held-out check** — before claiming the pack effect
  ([`LANG_AWARENESS_PLAN.md`](LANG_AWARENESS_PLAN.md) "Held-out check"). Pack
  v3 (#194) carries the `std.posix.write` claim; the thinking-first campaign
  measures v3 (#197). 2026-12-26: what the v5 profiles already measured is
  tabled in LANG_AWARENESS_PLAN §5.3. Pack v1's held-out stratum went 0 → 2
  of 6 across two profiles, one unit both times, with no sign test claimed.
  For v2 and v3 the stratum is not held out. A real check needs new zig
  units that no pack was written against.
- [ ] **Thinking-stall recovery, measured** — 13 of C's 17 raw failures are
  process failures, almost all a thinking turn capped at 16,384 tokens before
  the file is written. #194 keeps the capped think's tail; measure it as its
  own arm against C/E at the same seed (the `output_cap` event now logs what
  that needs).
- [ ] **The eval seal on Linux** — #195 seals `evals/`, `tests/`, `~/.claude`
  and the repository metadata from eval agents, but on Linux only the file
  tools and the command-text check refuse; the kernel does not. Before a v5
  row runs with a Linux harness host, add a kernel-level deny (Landlock or a
  mount namespace). **Status 2026-12-25:** the XH path has one, a Landlock
  seal (`evals/xharness/linux_seal.py`, 2026-12-21); the native runner path
  (run_eval + `agents/runner.py`) on Linux does not. The plan is to reuse
  `linux_seal.py` for run_eval units at the next era roll
  ([checklist](#next-era-roll-checklist)).
  Moved here from the Qwen3.8 v5 rows item: the Linux network deny
  (HARNESS_NOTES next-era (d)) before more rig rows; the agent's shell has
  no network deny on Linux, which cost Q38U-L0 three excluded units and
  Q38U-T2 five (three before the 2026-11-25 rescan). **And the Linux read-deny** (the same item): in INK-UP8K
  (2026-11-24) a `find /` from the agent's shell listed a unit's sealed
  reference file names, because the container mounts the eval tree and the
  Linux shell has no read-deny; the reads were refused by the command-text
  check, the unit (a fail) was excluded. It recurs in the solve-rate
  repeats: Qwen3.8's repeat-2 124_rkf45 got through (a path built from
  string pieces; the pass withheld), and Qwen4 Strata's repeat-2 124_rkf45
  (2026-12-27, the row lost to a validator timeout, a fail) listed the
  sealed tree with `find /` and had three reads of the reference refused
  (docs/reports/SOLVE_RATE_5090-2026-12-25.md, Integrity).
- [ ] **beast-gate random seed, with an eval exemption** — a random default seed
  at the gate for requests that carry none, so opencode, the Mac client and raw
  `:8443` callers stop repeating themselves on retry; eval traffic (and any
  request with an explicit seed) passes through untouched, because the runner's
  seeding is part of the era. Replaces the TensorFold seed item in 🔎 REVIEW
  2026-10-09. #202's `X-OpenBeast-Gate-Defaults: off` is the exemption
  mechanism to reuse.
- [ ] **The research paper: per-model vs unified harness** — see 📝 RESEARCH
  PAPER below. It needs GLM's seed arm and the same arms on
  both DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) and GLM (the GLM UP control above is the first, done
  2026-11-23: GLM-UP 56/71 against DS-UP 62/71 on one harness).

## 🧮 PERFORMANCE MATRIX — engine × language-assistance × model (opened 2026-11-15)

Max, 2026-11-15: the 5090 rig must be eval-tested running the same models on
**llama.cpp vs vLLM**, and the result belongs in the same matrix as the v5
language-assistance ablation (L0 bare / L1 packs / L2 packs+assist+escalate)
and the variables added later.

- [ ] **Rig engine A/B: llama.cpp vs vLLM on the 5090**, per model, same weights family
  (GGUF for llama.cpp; the closest safetensors quant for vLLM: NVFP4/FP8/AWQ —
  record which, it is a confound). Measure on the **v5 suite**: SCORE, SOLVE,
  LANG, per-language pass rates, tokens and wall time per unit, single-stream
  and `--jobs N` aggregate tok/s, TTFT, VRAM headroom, failure classes
  (tool-call parse errors, context overflows). Same decoding settings, same
  reasoning budget, same era. Start with the default, Qwen4-35B-A3B
  abliterated Mix-33G (llama.cpp), and the rollback, Inkling 2 Mini SC117
  (Basalt) (updated 2026-12-25; Qwen3.8 27B is the unset-conf fallback now).
- [ ] **One matrix, one runner**: rows = (host, engine, engine version,
  weights repo@rev / quant, model), columns = arms (L0 / L1 / L2) and the
  later variables (MTP / speculative decoding on-off, KV dtype, context size,
  slots). `evals/profile.py` writes each cell; `evals/ablation.py` reports
  paired deltas only *within* an engine, and the engine delta only within an
  arm, never across eras.
- [ ] **Engine provenance in every result**: engine name + exact version/commit
  + image digest + flags (the v5 harness's provenance capture for
  vLLM/TensorFold, not only `pgrep llama-server`).
- [ ] Sparks: the same A/B between TensorFold (recipe / native) and vLLM once a
  vLLM build serves the chosen model on GB10.
- [ ] **Weight-streaming profiles (opened 2026-11-15, rig offline): benchmark
  each once the rig is online**, after its tok/s acceptance check in
  [WEIGHT_STREAMING.md](WEIGHT_STREAMING.md) passes. For each one record the
  v4 SCORE and the v5 SCORE (SOLVE, LANG), plus decode tok/s short and at
  ~8K context, prefill tok/s, VRAM used and the scope's MemoryCurrent:
  - [ ] the 27B uncensored MTP (the unset-conf fallback since 2026-11-25) on
    the current llama.cpp pin, **v1.1.1** (since 2026-12-13; it supersedes the
    v1.0.0 check): a regression check against its b10865 numbers, 140.2 tok/s;
  - [ ] Flash-Next cached and static profiles still need ~8K-context throughput,
    host RAM accounting and v4/v5 scores. Short-context decode measured
    76.84 and 38.76 tok/s respectively ([paired results](WEIGHT_STREAMING.md#flash-next-on-beast-measured-november-17-2026)).
  - [ ] `serve-glm53-flash-abl-q2kxl-big.sh` (big mode, target 20–30
    tok/s). The 27B tops v4, so start with a held-out slice of the tasks the
    27B fails, run paired; a full v5 cell is 2–3 GPU days;
  - [ ] Project Maya on the same GLM weights: `scripts/engine-gate.sh maya
    --profile glm53-flash-abl-q2kxl --serve-script serve-glm53-flash-abl-q2kxl-big.sh`.
    SCORE rows only if it passes 1.5×. (The adapter pins v1.1.65; Maya was
    first run on the rig for Inkling, 2026-11-24, outside the adapter:
    [the Maya report](reports/MAYA_INKLING_5090-2026-11-23.md).)
  Each finished row moves its slug out of `BENCH_EXCLUDED` into `MODELS`.
- [ ] **Flash-Next on 0xSero's SGLang+EXL3 engine: trial per the report**
  ([reviews/WEIGHT_STREAMING_0XSERO-2026-11-17.md](reviews/WEIGHT_STREAMING_0XSERO-2026-11-17.md)).
  Parked since 2026-12-14: the 5090 default moved to Qwen4-35B-A3B on
  llama.cpp, so Flash-Next is no longer the 5090 target. Step 1 was settled
  from the pinned source on 2026-12-26 (the n-gram/PLE table is lazy under
  any `--load-mode`; the review's 2026-12-26 correction). What is left of it
  is the runtime line on the next Flash-Next start
  ([WEIGHT_STREAMING.md](WEIGHT_STREAMING.md) runbook step 3, the
  `lazy read enabled` grep).
- [ ] **Gate rule change for non-GGUF weights pending Max** (the engine gate,
  `scripts/engine-gate.sh`, compares a candidate with llama.cpp on the SAME
  weights, which an EXL3 engine cannot load).
- [ ] **beast's previous llama-server was built from Max's
  `beast-rank-kernels` branch** (commit d4389a4d, build 10865), replaced by
  the v1.0.0 pin on 2026-11-17. Backed up on the rig at
  `~/backups/llama-bin-d4389a4d-beastrank-2026-11-17`. Candidate: rebase the
  branch onto the current pin (v1.1.1 since 2026-12-13; it was v1.0.0,
  b1b770d9, when this was written) and measure it against stock. Optional.
- Engine swapping itself: `scripts/engine.sh` (see docs/ENGINES.md once it lands).
- Landed: [docs/ENGINES.md](ENGINES.md) — `scripts/engine.sh use|install|update|rollback`, managed TP 1 vLLM / TensorFold on the rig, and "The rig A/B" section lists what the 5090 run needs (an uncensored safetensors/NVFP4 profile, or the GGUF via vllm-gguf-plugin).

## ⏳ GPU BACKLOG — parked 2026-10-09 (Max: "kick that into the back, we come back to it later")

Everything below needs the GPU and was deliberately NOT run on 2026-10-09.
Nothing here is in progress; nothing is half-banked. Times are estimates
from wall times recorded for the same kinds of runs. Run under
`scripts/gpu-lease.sh run`, with the stack down, and write the configuration
and decision rule into the journal before each run.

**0. Owed first, whenever the stack is next started (10 min, not optional).**
A real-boot smoke test: `./start.sh -d`, then `./start.sh doctor`. PR #134
changed `start.sh`, `serve.sh`, `healthcheck.sh` and `conf.sh` (port
preflight, child-owns-the-port readiness, `--cache-ram`, removed KV warm-up,
root refusal) and all of it was tested against stubs only. A boot-path merge
that was not smoke-tested has reached main broken before. Expect two things
to look different: `doctor` now FAILs on a keyless, ungated `:8443`, and
Open WebUI no longer generates tags or follow-ups.

**A. Cheap closers (about 3-4 h).** Why: each turns a sentence the paper
currently states as a limitation into a measurement.
- Prompt-cache restore time for 16-36 GiB states (15 min). The auto-sized
  `--cache-ram` shipped on log evidence; restore cost was extrapolated.
- Cool-off thresholds (30 min). `benchmark_all.py` now ends the cool-off at
  50 °C with a 60 s floor; both numbers are a guess until one real cool-down
  is watched.
- Re-rounded Q2_K against the IQ rungs at 27B, paired, single-step
  provenance (about 2 h). The paper has this at 0.8B only, where the stock
  IQ3_XXS file wins.
- KLD at a 2048-token context for the four GSQ-head-to-head files (about
  1 h). Separates "context length" from "metric" in the paper's one
  cross-family reversal.
- Small-scale interpolation controls (T1.6), equalization ablations (T1.13),
  calibration-sampling bound (T1.15), about 1 h each.

**B. Overnight (about 14-16 h including A).** Why: closes all six ablations
the audit priced and the paper lists as not run.
- Calibration-mix grid (T1.1, 6-7 h): turns the re-rounder's "rescue
  demonstration" into an ablation.
- Held-out pass over the ladder comparisons (T1.7, 2-3 h): every 27B ladder
  verdict in the paper is on-distribution.
- Recovery curve with the recipe held fixed (T1.9, about 3 h).
- Held-out Zig set for the language pack (LANG_AWARENESS_PLAN §5, about
  1.5 h): the SHIP result is in-sample and greedy.

**C. Multi-day, each a separate decision.**
- Capability replication for the GSQ section: three more single-slot runs
  per IQ3 arm plus our own corrected arm, 9-11 h each (60-90 h). Why: the
  paper's weakest claim is one pair, one run per arm, and our arm was never
  run on the suite.
- The IQ2 capability pair that was started 2026-09-17 and never finished
  (17-19 h).
- Re-establishing the board after an era roll, only if draft PR #135 is
  merged: 16-17 h for the champion and the default model, about 56 h for all
  nine rows; v5-fast then needs re-pinning from at least two full runs.
- Escalation A/B (about 5 h) and the single-slot churn floor (about 20 h),
  both parked since September.

**Not GPU, but waiting on the same decision:** draft PR #135 (merge or
not; it does not include the prompt trim), and the referee's baseline asks
that are new work rather than reruns (free-grid GPTQ at equal bits, a
learned-rounding baseline, a non-Qwen model). Detail for the research items:
top block of `research/lowrank/TODO.md`; for the review items: the section
below.

## 🔎 REVIEW 2026-10-09

- **DeepSeek Harness evaluated 2026-10-09: not integrated** (Max's call). Why, and ten
  mechanisms worth porting (host wake on completion, a goal-round driver and
  fresh-context rounds for the 24/7 item, result spill, a cgroup per command):
  [`reviews/DEEPSEEK_HARNESS-2026-10-09.md`](reviews/DEEPSEEK_HARNESS-2026-10-09.md).

Decisions the 2026-10-09 review deferred to the owner (owner Max; triaged 2026-12-25: the era-roll item now
points to the checklist, the champion rerun is dropped, and the two security defects moved to "Audit 2026-12-13:
open defects").

- [ ] `scripts/update.sh`: make the default `git pull` + sync to the pins that commit ships; move upstream-chasing behind `--bump`.
- [ ] Add `./start.sh models` and `./start.sh use <model>`.
- [ ] Move maintainer-only scripts to `scripts/dev/`.
- [ ] Write a global OpenCode config on the rig, so `opencode` works outside the checkout.
- [ ] Unify flag conventions across scripts (`--dry-run` / `--yes`).
- [ ] Generate tool-server keys by default.
- Moved: the era-roll carry list is in [Next era roll (checklist)](#next-era-roll-checklist) at the top. Of what this
  line listed, harness10 and harness11 already carried the runner request-timeout fix and the opt-in web-tool hiding
  (`OPENBEAST_AGENT_HIDE_WEB=1`); the validator fixes (#135) and the island guard in the tools are in the checklist.
- Moved: the Open WebUI Web Search island bypass, to "Audit 2026-12-13: open defects".
- Moved: TensorFold's fixed default seed is tracked as "beast-gate random seed" in 🧰 v5 HARNESS at the top (one item, not two).
- [ ] Trim prompt tokens in `system-prompt.md` (era-hashed, so in the same era roll) and `system-prompt-tools.md` (WebUI-only, not era-hashed).
- Dropped 2026-12-25: rerunning the v4 champion row (Qwen3.6 27B Q5_K_XL) in the current era. The v4 board is frozen
  and v5 is current.
- Moved: the agent router role-header residual, to "Audit 2026-12-13: open defects".
- [x] Decide whether `validator_timeout` rows count as infrastructure rows (ineligible for the board, excluded from paired verdicts) like `env_error`. **Yes:** #134 stopped banking a validator timeout as a model FAIL unless it repeats for the key (`run_eval.py`), and `evals/ablation.py` and `evals/campaign.py` (#191, `INFRA_REASONS`) treat it as an infra row.
- [ ] Clear the 17 already-banked "Validation timed out" cache entries (`cache_cli.py`), including `136_gf256_f` in Tier-3 cell C1.
- [ ] Check the sweep cool-off defaults (50 °C, 60 s floor) against one real cool-down on the 5090.
- [ ] Measure `--cache-ram` restore time for a 16–36 GiB state (one GPU check).
- [ ] Root-only containers: `bootstrap.sh` has `OPENBEAST_ALLOW_ROOT=1`, `start.sh` has no escape hatch. The limit is documented (INSTALL.md); decide whether `start.sh` gets `OPENBEAST_ALLOW_ROOT=1` like `bootstrap.sh`.
- [ ] `setup-tailscale.sh` re-run on an ungated, keyless rig now takes an existing raw `:8443` mount down — confirm that is wanted for upgrades.
- [ ] `start.sh` prints "enroll a device" for any gate reporting `auth=closed`, including an unreadable registry; `/gate/health` does not expose the difference.

## 🧩 EXTERNAL SKILLS — gate BUILT 2026-10-01, 9 skills IMPORTED 2026-10-02 (agent-read)

- **What:** 15 popular agent-skill repos reviewed against the mission; verdicts,
  the gate's design and the scanner's measured behaviour are in
  [`EXTERNAL_SKILLS_PLAN.md`](EXTERNAL_SKILLS_PLAN.md).
- **Built:** `scripts/skill-import.sh` (`fetch` a pinned commit → scan with a
  pinned SkillSpector → `promote` with a named reader → ledger row → `verify`;
  `attest` for a human to take over an agent-read row),
  `tests/test_skill_import.sh`, a doctor row, a ledger tree hash.
- **Imported:** five from obra/superpowers (`verification-before-completion`,
  `receiving-code-review`, `writing-plans`, `executing-plans`,
  `writing-skills`) and four from anthropics/skills (`frontend-design`,
  `webapp-testing`, `mcp-builder`, `skill-creator`). All `prompt_index: false`;
  eval era unchanged. Table and conflicts: `skills/README.md`.
- **Refused:** `web-artifacts-builder`. It ships an opaque tarball the scanner
  cannot inspect (15 analyzers fail on it), and its scripts install unpinned
  npm packages at run time. Reasons and what would change the answer are in the
  plan, §4.
- **Max's move (1):** all nine rows read `agent claude-opus-5-5 for MK`: an
  agent read them, no human has. Read each (`git show` the import commit, or
  the files), then `./scripts/skill-import.sh attest <skill> --reviewed-by MK`.
- **Max's move (2):** Humanizer is still staged at `.run/skill-staging/humanizer/`
  (`225a6f39ac85`, 7 static findings, none of which looks malicious). Read it,
  prune the non-skill files, then `promote humanizer --reviewed-by MK`.
- **Next:** a proposal for the on-disk plan (24/7 item); Graphify once there
  is a repo-navigation task set; measure whether any import changes behaviour
  on the local model (`skill-creator` is the tool for that).
- **Open:** the scanner's LLM pass on the rig is unmeasured; its dependency
  closure is not hash-pinned; it is not run in CI; it sends declared dependency
  names to OSV.dev; the loader still serves only `SKILL.md`; Playwright is not
  installed, so `webapp-testing` cannot run here yet.

## 🐉 beast-hydra + 🧿 beast-instinct — BUILT (opt-in) 2026-09-30, shipped in v1.7.0; hardware pending

- **beast-hydra** — distributed inference routing across heterogeneous rigs
  (5090 rig + 2× DGX Spark + e.g. a 2×3090 Ti rig; llama.cpp / vLLM /
  TensorFold): [`BEAST_HYDRA_PLAN.md`](BEAST_HYDRA_PLAN.md), prior art in
  [`reviews/HYDRA_PRIOR_ART-2026-09-30.md`](reviews/HYDRA_PRIOR_ART-2026-09-30.md).
- **beast-instinct** — the decision plane (typed, calibrated decisions via
  decision models; SGLang `/v1/score` + MIS, llama.cpp logprobs, vLLM):
  [`BEAST_INSTINCT_PLAN.md`](BEAST_INSTINCT_PLAN.md), research in
  [`reviews/INSTINCT_RESEARCH-2026-09-30.md`](reviews/INSTINCT_RESEARCH-2026-09-30.md).
- The two are reconciled (last section of each plan): one classifier
  (instinct's `instinct-route/1`), hydra owns eligibility/capacity/failover,
  instinct never grants anything and nothing is enforced before its quality is
  measured. Both are built, wired and tested against stub engines (#115,
  #122, #123); operator docs [`BEAST_HYDRA.md`](BEAST_HYDRA.md) and
  [`BEAST_INSTINCT.md`](BEAST_INSTINCT.md). The "day the nodes come online"
  runbooks are §7 (hydra) and §5.14 (instinct).
- **Max's calls, 2026-09-30:** every model is uncensored, so hydra never
  routes or spills to a stock one (enforced, #122; superseded 2026-11-19 by
  uncensored-preferred, next item); the Sparks serve
  GLM-5.3-Flash uncensored as EXL3 on TensorFold (#120); instinct decides on
  a full 27B: the rig's 27B now, Open-Jev-27B-v1.1 locally on its own GPU as
  the target, the 0.6B as fallback only (#123).
- [x] **The hydra family policy, decided 2026-11-19: uncensored-preferred**
  (Max; PR #245). The pair's default since 2026-11-18,
  DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), is stock, which the 2026-09-30 rule would
  have refused. Max: "It's uncensored-preferred, as we want to enable
  researchers, lawyers, and professionals to get the most honest and neutral
  answers when weighing critical business decisions (some of these models
  have alignment and post-training that lead to wrong decisions)." Now
  `family_policy` defaults to `uncensored-preferred`, which allows stock and
  tries uncensored first at equal priority. `uncensored-only` and `any` are
  the opt-ins. The key is `uncensored_families`, and `allowed_families` still
  loads as an alias.
  [BEAST_HYDRA.md "Family policy"](BEAST_HYDRA.md#family-policy).
- **Next, on hardware:** enable `HYDRA` on the 5090 (held by Max); measure
  the 27B scorer's latency on the 1-slot MTP primary and the classify
  consult's real deadline (the example uses 800 ms); build and digest-pin the
  Open-Jev image on its host; get access to the gated
  `neko-legends/GLM-5.3-Flash-Uncensored-EXL3`.
- [ ] **Open-Jev image: an offline build** (review U071-4, 2026-12-26). The
  BuildKit frontend is now digest-pinned in
  `scripts/instinct/openjev/Dockerfile`, but the build still needs the
  network: the frontend pull, the pip installs (no hashes yet, the [HW] note)
  and the `ADD` of the Open-Jev git commit. For a GPU host with no internet:
  a source tarball of that commit verified by sha256 in place of the git
  `ADD`, hash-locked wheels, and the frontend image, all staged in beast-ark.
  Device step: the first [HW] build on the GPU host.

## 📝 RESEARCH PAPER — per-model vs unified agent harness (opened 2026-11-16, Max)

Max: use the harness-improvement work as a new research paper. Question: does
each model (GLM-5.3-Flash, Qwen3.8 27B, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), …) need its own
agent harness, or can one unified harness with a few per-model knobs serve them
all? Evidence log: [`HARNESS_NOTES.md`](HARNESS_NOTES.md) (started from the
2026-11-16 v5 L0 failure audit of GLM-5.3-Flash: iteration starvation, no-op
plan loops, repeated identical calls, BSD-vs-GNU friction, thinking off, Zig
0.16 drift). Method: every candidate measured as a full v5 arm (never a re-roll
of failed units), on at least two models; a cross-model interaction is the
paper's central result either way. Prereqs: the v5 arms for GLM (L0/L1/L2,
thinking on, runner v2), a Qwen3.8 v5 row when the rig is back, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw),
and the Claude Opus 5.5 reference row as the ceiling.

Status 2026-11-24: five model families measured (DeepSeek, GLM, Hy4,
Qwen3.8, Inkling 2 Mini), all single seed (Inkling's INK-T2-S1 is the one
seed repeat).
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on the thinking-first campaign has T 61,
T_s1 61, T2 65 (SCORE 94.9, best), T3 65, U 59, UP 62, UPA 59, U_8k 63,
UP_8k 65 and UPA_8k 62 (series complete), with a GLM UP control as the
first cross-model arm (done 2026-11-23: GLM-UP 56/71, SCORE 81.9, GLM's
best row; 6 behind DS-UP on the same harness, single seed;
[report](reports/V5_GLM_UP-2026-11-23.md)). Hy4-flash (NVFP4) on the Spark pair has HY4-T2 60/71
and the ablation HY4-C 55/71 ([report](reports/V5_HY4_FLASH-2026-11-22.md)).
Qwen3.8 27B Uncensored MTP on the RTX 5090 has its L0 baseline, board row
Q38U-L0 at 39/71 scored (profile complete; L1/L2 diagnostics, not board rows),
and arm Q_T2 (T2 at one stream), board row Q38U-T2 at 52/71 scored then (51/71 since the 2026-11-25
rescan), its best
([report](reports/V5_QWEN38_RTX5090-2026-11-22.md)). Inkling 2 Mini Derisked
on Basalt, the same arm on the same rig, board row INK-T2 at 49/71 scored
(SCORE 76.5, above Q38U-T2 on SCORE, 6 behind it paired; Qwen3.8 stayed the
default then; [report](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md)); its seed
repeat INK-T2-S1 51/71 (2 units flipped; never ranked) and the stock-pack
control INK-T2-STOCK 53/71 (SCORE 78.2, the top 5090 row; level with
Q38U-T2 paired; report §10), the RTX 5090 default since 2026-11-24
(DECISIONS-2026-11-24 §10); the UP_8k setup of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on the Derisked pack,
INK-UP8K 49/71 (SCORE 75.1, listed, not ranked; one unit excluded by the
integrity scan; report §10.9), and the improved arm I_T3, 52/71
(INK-T3, SCORE 77.4, listed, not ranked; level with INK-T2-STOCK, 4 context
overflows counted as fails; [report](reports/V5_INKLING2_MINI_I_T3-2026-11-25.md)). The cross-model reading
is in [HARNESS_NOTES.md](HARNESS_NOTES.md). The GLM status as of 2026-11-17
(evening) follows; it was GLM only at that point. GLM's arms L0 26
→ A 31 → B 36 → C 51/71 scored (54 raw; thinking) → E 50/71, against the
Opus 71/71 ceiling, all single seed. D and the seed arm F were not run (Max
paused the chain). Evidence that bears on the question: the
language-specific residue under thinking (HARNESS_NOTES) and the Droid prior
art (`reviews/HARNESS_PRIOR_ART-2026-11-16.md`: the "unified harness, rich
static knowledge" pole). Next: the
same arms on further models (Qwen3.8's L1/L2 are done: zig packs +4 of
6, p 0.125, the same direction as GLM but within churn; diagnostics and
escalation unresolved, all within churn); GLM's D and F only on Max's word.

## 🟩 DGX SPARK INFERENCE — LIVE 2026-11-13 as spark-hydra

### Recipe history: 1214 recipe revisions before v1.6.1 (closed 2026-12-25)

Every item in this sub-section is superseded by Mia's 1214 recipe v1.6.1, the
default's serving recipe since 2026-12-24 (the v1.6.1 item after them). Each
keeps its record; none is open work. The one open recipe item is the stock
clone's move to v1.6.1 (the last sub-item of the v1.6.1 item).

- [x] **DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw): prefix KV caching was OFF at recipe `209f390`** (found
  2026-12-15). **Closed 2026-12-25 as a duplicate** of "Session caching was off" in the DeepSeek-V4.1-Flash-1214
  section at the top (closed 2026-12-18). The pool-fit question below has its v1.6.1 answer in the window's
  `MEMORY VERDICT` (the v1.6.1 item: steady 9.1 / 7.0 GiB after load, keep the pool). With `PARALLEL=4`, the engine logged `sessions: off with 4 live slots`, and the 1214 arm's 2,168
  requests all logged `cached=0`. Mia's `67f7fe4` turns it on (`SESSION_SLOTS=1`). The DERISKED clone is upgraded
  (files only). Max decides whether to move the 1214 clone too and rerun 1214. 1214 wall-time numbers from `209f390`
  are not comparable with a `67f7fe4` run (`SESSION_SLOTS=0` reproduces the old behaviour). Open: whether the worker
  still fits pool 786,432 with sessions on, measured at the first start (fallback `POOL_TOKENS=655360`); a
  `tools/prompt_reuse.py 40000 --require-counter` run on the pair. Details:
  [SPARK_HYDRA.md](SPARK_HYDRA.md#deepseek-v41-flash-1214-mias-1214-recipe).
- [x] **Mia's 1214 recipe v1.4.1 (`3f1096c`): Max decides on patch `0086` before the next DeepSeek-V4.1-Flash-1214 /
  -1214-DERISKED arm on it** (2026-12-16). **Superseded 2026-12-25:** the rows are labelled (the first option), and the
  default moved on through v1.4.2, v1.5.2 and v1.6.1
  ([v1.6.1 review](reports/MIA_1214_RECIPE_V161-2026-12-23.md)). In a non-streamed reply, the engine now drops a tool call that the output cap cut
  when its arguments do not parse. harness11 then sees a capped turn with no call and answers with the capped-think nudge,
  not the cut-call error turn. That happened in about 10% of 1214 units. The options: accept it and label the rows, keep the
  DERISKED pair on 67f7fe4 for like-for-like, or (not recommended) build an image without `0086`. The DERISKED T2 ran
  on v1.4.1 and is labelled not like-for-like (DS1214D-T2-H11-CACHE-V141: 0 `tool_call_parse_error` events, 136 empty
  capped replies of 1,033, against 8 and 123 of 1,145 in DS1214-T2-H11-CACHE on 67f7fe4). Also: read the
  windows' `MEMORY VERDICT` lines (v1.4.1 vs 67f7fe4, and the pool advice for the 3.5 GB floor). The DERISKED window ran
  2026-12-16: `...-a602cf1f5f27` is on both Sparks. Its verdict: +0.80 GiB on spark-1, -0.20 GiB on spark-2; keep the pool.
  [Review](reports/MIA_1214_RECIPE_V141-2026-12-16.md).
- [x] **Mia's 1214 recipe v1.4.2 (`e3eaf5b`) is pinned** (2026-12-16). **Superseded 2026-12-25:** every v1.4.2 arm
  is boarded (below) and the default serves v1.6.1. `SESSION_MARKS=1` was never run and is not re-filed: it is a
  speed-only arm that adds worker memory, and it waits for Max's word, on v1.6.1 if ever. Text serving is the same as v1.4.1 with
  `SESSION_MARKS=0`, which is pinned. `0086` is unchanged. The image `...-61b951c4bf15` is not built yet.
  `ds1214d-v142-window.sh`, then `ds1214-v142-window.sh` (queue m), build and bring it up. Owed after them: their
  `MEMORY VERDICT` lines, and the DERISKED T2 on v1.4.2 read against tonight's v1.4.1 T2 (the comparability check;
  the v1.4.1 T2 is board row DS1214D-T2-H11-CACHE-V141, 65/71). **Comparability check done 2026-12-17:**
  DS1214D-T2-H11-CACHE-V142, 63/71, 1 gained and 3 lost, all wall-edge units, inside the spread of a repeat. **The stock
  1214 T2 on v1.4.2 is in too:** DS1214-T2-H11-CACHE-V142, 63/71 (2 gained, 1 lost against DS1214-T2-H11-CACHE), and its T2_w8,
  DS1214-T2-H11-CACHE-V142-W8, 66/71 (3 gained, 0 lost against that T2), and the last v1.4.2 arm, T2_w8_c32,
  DS1214-T2-H11-CACHE-V142-W8-C32, 64/71 (2 gained, 4 lost against that T2_w8).
  Later, as its own arm: `SESSION_MARKS=1`. It would let each unit's first turn resume the shared system block; that is
  speed only, but it adds memory on the worker. [Review](reports/MIA_1214_RECIPE_V142-2026-12-16.md).
- [x] **Mia's 1214 recipe v1.4.5 (`e3571c7`) is pinned for the stock pack** (2026-12-18, Max's decision).
  **Closed 2026-12-25:** `T2`, `T2_nn` and `T2_c32` are boarded; `T2_loose` was interrupted at 15 h 27 min and not
  boarded; `XH_OPENCODE_DS1214`, `T2_rb` and `T2_ar` were **not run** (the chain stopped 2026-12-20,
  [LEFT-OFF-2026-12-20](reports/LEFT-OFF-2026-12-20.md)). They are dropped, not queued: a rerun needs Max's go and
  would run on v1.6.1. The stock clone still sits at v1.4.5; its move is the open sub-item of the v1.6.1 item below. Text serving
  changes only on malformed or cut tool calls:
  - `0100` accepts DSML parameters without `string=`;
  - `0108` withholds a bare opener cut at the cap.

  The per-effort thinking caps (`0106`) and `LOOP_GUARD` are pinned 0. The image `...-b8fada8cbca9` is built:
  `~/openbeast-runs/ds1214-v145-window.sh` on spark-1 built it and brought it up (`DONE:` 2026-12-19 04:30 PST), started by the Mac chain
  `~/openbeast-runs/spark-v145-chain.sh` after `T2_w8_c32` (STOP flag `~/openbeast-runs/spark-v145.STOP`). The chain
  then runs these arms on v1.4.5: `T2` (the parity control vs DS1214-T2-H11-CACHE-V142, 63/71), `T2_nn`, `T2_c32`,
  `T2_loose`, `XH_OPENCODE_DS1214`, `T2_rb` and `T2_ar`. The pair then goes back to 1017.

  Owed after them:
  - [x] the window's `MEMORY VERDICT` (v1.4.5 against `e3eaf5b`): +0.70 / -0.10 GiB (spark-1 / spark-2), projected
    4.1 / 2.6 GiB under an arm, `POOL_TOKENS` kept at 786,432; conformance PASS, prepared folders reused (0 written),
    key folders unchanged (2026-12-19; [review](reports/MIA_1214_RECIPE_V145-2026-12-18.md#how-the-window-ran-2026-12-19));
  - [x] the T2 parity reading: DS1214-T2-H11-CACHE-V145, 62/71 against 63 (2 gained, 3 lost), inside the spread of a
    repeat, so the recipe step is not separated from a redraw (2026-12-19);
  - board rows labelled "Mia v1.4.5 (e3571c7)", with each state dir's `serving-recipe.json` as the source (the T2,
    `T2_nn` and `T2_c32` rows are in; the arms after them are owed).

  The DERISKED clone stays at `e3eaf5b`. spark-1's root disk had 36 GB free on 2026-12-18: watch it. The four older
  dsv41 images hold about 1.35 GB of their own each.
  [Review](reports/MIA_1214_RECIPE_V145-2026-12-18.md).

### The serving recipe and the pair (open work)

- [ ] **Mia's 1214 recipe v1.6.1 (`1035d44`) for the default DeepSeek-V4.1-Flash-1214-DERISKED: UPGRADED 2026-12-24**
  (the window ran 06:06 to 07:18 PST and ended `DONE:`; the default serves on v1.6.1, Max approved; armed
  2026-12-23 07:59 PST). Open: only the folder purge / stock clone (the gate's schema pass is off since 2026-12-24, below). (Max 2026-12-23: "mia updated her 2x recipe, please update our engine and all after this next
  run"). [Review](reports/MIA_1214_RECIPE_V161-2026-12-23.md).
  - The Mac launcher `~/openbeast-runs/ds1214d-v161-window.sh` (log `ds1214d-v161-window.out`, STOP flag
    `~/openbeast-runs/ds1214d-v161.STOP`) waits for `spark-sr-1214d.sh` to exit. It then runs the spark-1 window of the
    same name (tmux `ds1214d-v161`), verifies the result from the Mac and runs `spark-v161-arms.sh` (T2).
  - Rollback is automatic, to `f8a3630` (v1.5.2), image `...-d8a2bd6625aa`.
  - The new image is `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562`.
  - ETA: the window starts about Thu 2026-12-24 05:15 and is done by about 08:30; T2 ends about 14:30.
  - The new keys are pinned to v1.5.2's behaviour: `TOOL_GRAMMAR=0`, `SESSION_DISK=1`, and `TEMPERATURE/TOP_P/TOP_K/MIN_P`
    empty, so the sampling stays `SERVE_EXTRA` 1.0 / 0.95 / 20, each flag once.
  - Patch `0125` writes a new prepared folder (about 101 GiB a rank) and a new session identity (at most 64 GiB). spark-1
    had 216 GiB free; the worst case leaves about 41 GiB.

  **For the row agent, only after the window's `DONE:` line and the Mac's "verified" line:**
  - [x] the row **DS1214D-T2-H11-CACHE-V161** (done 2026-12-24): T2 on v1.6.1 (2026-12-24 07:20:48 to 13:21:51 PST,
    tree ob-h11-v152 @ 93bb6612, the same as V152), **64/71, SCORE 90.8** (SOLVE 90.8, LANG 91.1), 0 lost, nothing
    excluded. Against V152 (65): 1 gained (190_autograd_mlp), 2 lost (168_linearizability_kv_a, _d, both wall-edge
    passes in V152). Inside the v1.5.2 solve rate's 90% range (E 64.2, 62.4 to 66.0): no regression. 0
    `tool_call_parse_error` events (as in V152). Efficiency 28 (26–29)‡ against V152's 30 (28–33)‡: the rise the
    review expected did not show (V152's own graph state unknown). Listed; V141 keeps the rank and the defaults
    entry. 7 of 7 fails TRUE_FAIL with a skeptic pass; integrity scan 0 flagged, 0 contaminated; overflow 0 rows
    (`evals/audit/reviews/ds1214d-t2-v161-*`).
  - [x] `recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2/recipe.env` (2026-12-24; `GATE_SCHEMA_COMPAT` set to 0 later that day, in the schema item below): the header (pin `1035d44`, tag v1.6.1,
    patches 0001-0135 without 0089, the window, the V161 row), `TITLE`, `IMAGE=...-84df67098562`, the local.sh notes
    (the V161 block).
  - [x] `scripts/backends/data/recipe-engines.json` (2026-12-24): the DERISKED pin and image in `tf-dsv41-mia1214`'s
    recipe and checked notes; `scripts/engine.sh` / `scripts/engines/` name no 1214 pin; the stock entry stays v1.4.5
    until its own window.
  - [x] (2026-12-24) docs/SPARK_HYDRA.md "The default: DeepSeek-V4.1-Flash-1214-DERISKED": v1.6.1 as the serving recipe, a "The
    upgrade window, v1.5.2 to v1.6.1" paragraph with the window's numbers (`MEMORY VERDICT`, disk), and the recipe
    rollback paragraph moved to v1.6.1 -> v1.5.2 (`f8a3630`, `...-d8a2bd6625aa`; now a re-prepare of about 1 h: the
    v1.5.2 prepared folder was deleted on 2026-12-24).
  - [x] (2026-12-24) AGENTS.md "Spark pair" default paragraph: "Mia's 1214 recipe v1.6.1", the image tag, and the V161 reading next to
    V152's. Also BEAST_RECIPE.md's engine table row.
  - [x] Read the window's `MEMORY VERDICT` and the key-folder lines (before/after) in `ds1214d-v161-window.out`
    (2026-12-24): steady 9.1 / 7.0 GiB after load against 8.9 / 7.0 for `f8a3630`, after `prompt_reuse` 8.4 / 6.4
    against 8.5 / 6.6 (spark-1 / spark-2): keep; free disk 215 -> 112 GiB on spark-1, 292 -> 191 GiB on spark-2.
  - [x] **DONE 2026-12-24 ~20:20-21:10 PST: beast-gate's tool-schema pass for the v1.6.1 serve is OFF** (Max: "we can remove
    our personal fix after you pull in the latest version of mia's recipe"; off per serve, the code kept). Not on 24/24 as
    planned below: `order` fails engine-side whatever the gate does, and the pass breaks `pattern`, so off is strictly better.
    - spark-1 `c9db7435` -> `489ef552` (`git pull --ff-only`, `pydeps.sh install` a no-op, `beast-spark install`,
      `boot-check`), spark-2 the same commit. `systemctl --user restart openbeast` restarted the command center only
      (gate, WebUI, SearXNG); the model container (`...-84df67098562`, `TENSORFOLD_TOOL_GRAMMAR=0`) was not restarted.
      `openbeast.conf` has no `GATE_SCHEMA_INLINE`. New gate: `/gate/health` `"schema_inline": {"on": true, "source": "serve"}`.
    - `check-forced-schemas.py --repeat 3 --named` through the gate with `--gate-defaults-off`: 18/24 (ref, pattern, noca
      6/6 each; order 0/6), the same as the engine on loopback.
    - `GATE_SCHEMA_COMPAT=0` appended to `~/.config/openbeast/recipes.d/dsv41-1214d.env` (backup `.bak-20261224-schema`),
      then `beast-spark dsd` (live, no model restart): `limits.sh schema` `"schema_compat": false`, `/gate/health`
      `{"on": false, "source": "serve"}`. A first try with an inline `# comment` on the line read as on: beast-spark's
      `recipe_value` kept the comment as part of the value (fixed in the same PR; the registry line now has its comment
      above it).
    - Then through the gate without the header: 18/24 again (ref, pattern, noca pass; order is the TensorFold `minLength`
      bug, filed as Mia issue #332 on 2026-12-24; once it is fixed, the check should reach 24/24). A `tool_choice: auto` smoke through the gate returned a parsed
      `get_weather({"city":"Paris"})`, `finish_reason: tool_calls`. MemAvailable 7.0 / 5.8 GiB.
    - The 1017 rollback (`beast-spark ds`) still declares on: `DS_GATE_SCHEMA_COMPAT` unset (no `beast-spark.env`), default 1.
    - Repo: the DERISKED `recipe.env` says `GATE_SCHEMA_COMPAT=0`. The engine entry `tf-dsv41-mia1214` keeps `true`, as
      step 4 says, because it also covers the stock clone at v1.4.5. Only its note changed.
    - Rollback: `scripts/limits.sh schema on` (live), or remove the registry line and `beast-spark dsd`.
    **Superseded (kept as the record): the plan as written before the deploy.** It is done above, except that the check
    reached 18/24, not 24/24, and the pass was turned off anyway. `GATE_SCHEMA_COMPAT=1` stays in the repo and on spark-1 until the Spark omp arm
    (`XH_OMP198_DS1214D`, 13:28 to 18:23 PST on 2026-12-24) has ended; then the #559 gate deploy, then
    `scripts/check-forced-schemas.py` (needs 24/24), then the steps below (Max 2026-12-23: the pass is off by default and on only for serves that need it; v1.6.1's patch `0123`
    does all three engine-side and fixes Mia issues #303-305). Until then the serve stays ON: the
    `dsv41-1214d` registry entry on spark-1 has no `GATE_SCHEMA_COMPAT` line, which beast-spark reads as on. A
    redundant pass is NOT always harmless on v1.6.1. It drops the unanchored `"\\S"`, which leaves a bare `minLength`, and
    that breaks the call (see below). Order:
    1. The gate deploy below ("beast-gate: tool-schema pass per serve") is done and `scripts/limits.sh schema` on
       spark-1 prints `"schema_compat": true` for `beast-recipe-dsv41-1214d.service`.
    2. After the V161 T2 arm has ended (never during a measured arm: it adds load), on spark-1, the engine itself on
       loopback, where no gate pass exists:
       `~/openbeast/scripts/check-forced-schemas.py --repeat 3 --named` (it reads
       `~/.config/openbeast/tensorfold-api-key`; `--url http://127.0.0.1:8000` is the default). Four cases, each a
       forced call (`tool_choice: "required"`, and with `--named` a named function): `ref` (a `$defs`/`$ref` schema),
       `pattern` (an unanchored `"\\S"`), `order` (an optional property listed before the required one) and `noca`
       (all three, NOCA's plan shape). Each must return a call whose arguments are schema-valid and not cut short.
       Needed: `ALL PASS: 24/24`. Through the gate with the pass skipped for these requests, the same with a device
       key: `--url http://127.0.0.1:8090 --key-file <device key file> --gate-defaults-off`.
    3. Only on ALL PASS: append `GATE_SCHEMA_COMPAT=0` to `~/.config/openbeast/recipes.d/dsv41-1214d.env` on spark-1
       (beast-spark's registry, not the checkout), run `beast-spark dsd` (already serving: it rewrites
       `.run/gate-serve.json` live, no model restart), and check `scripts/limits.sh schema` says
       `"schema_compat": false`. Then once more through the gate WITHOUT `--gate-defaults-off` (the pass now off for
       every request): `ALL PASS` again.
    4. In the repo (the recipe.env edit above): `GATE_SCHEMA_COMPAT=0  # VERIFIED <date>: scripts/check-forced-schemas.py
       ALL PASS 24/24 on 1035d44 with the pass off` in the DERISKED `recipe.env`. The engine entry `tf-dsv41-mia1214`
       keeps `gate_schema_compat: true` while it names the stock clone's v1.4.5. If a later rollback puts the clone back
       on `f8a3630`, remove the registry line first (or set it to 1): v1.5.2 needs the pass.
    5. Any FAIL: leave everything ON, open a Mia issue with the `--json` output, and note it here.
    - **Read 2026-12-24 ~20:10-21:30 PST (Max approved a `TOOL_GRAMMAR=1` trial; it was not run, and nothing was restarted).**
      Details are in docs/reports/MIA_1214_RECIPE_V161-2026-12-23.md, "TOOL_GRAMMAR and the forced-call check (2026-12-24)".
      - Engine on loopback: 18/24. `ref`, `pattern` and `noca` pass. `order` fails 6/6.
      - `TOOL_GRAMMAR` cannot fix `order`. It only switches grammar on for `tool_choice: auto` requests. Forced calls are held
        by the grammar either way: probes with an enum-only and an integer 900-901 schema returned the impossible values.
        `TOOL_GRAMMAR=1` would change every runner request, so it was not trialled. That is Max's call, with a T2 arm.
      - Cause of the `order` failure: a top-level string parameter with `minLength` and no `pattern`. The forced DSML call
        then escapes: the model writes `<｜DSML｜ parameter` with a space, the call is not parsed, and the reply runs to
        `length`. With `minLength` removed, the full `order` schema passes: the required-first fix (#305) works.
        Filed as Mia issue #332 (2026-12-24).
      - Through the gate with the pass ON: 2/4. `pattern` now fails too, because the pass drops `"\\S"` and leaves a bare
        `minLength:1`. On v1.6.1 the pass makes things worse. It no longer protects anything.
  - [x] The `f8a3630`-era (v1.5.2) prepared folder was deleted on 2026-12-24, so a recipe rollback to v1.5.2 now
    re-prepares (about 1 h; SPARK_HYDRA "Recipe rollback (v1.6.1 to v1.5.2)"); the 1017 rollback is unchanged.
  - [ ] Later: move the stock 1214 clone (still v1.4.5) to v1.6.1 in its own window. Not done in
    this one: disk, and the unit's `PREPARE=0` (see the review's Follow-ups).
- [ ] **beast-gate: tool-schema pass per serve: deploy to spark-1 (DONE 2026-12-24, see the v1.6.1 item above) and the rig (open)** (PR "beast-gate: the tool-schema pass
  is off by default, on per serve", 2026-12-23; not deployed when merged). The new gate turns the pass off unless the
  serve declares it (`.run/gate-serve.json`), so the declaration must exist before the new `agents/edge.py` starts.
  Deploy when no measured arm runs on that host (eval checkout hygiene), never by editing `~/openbeast` by hand.
  - spark-1, after the V161 window and its T2 arm:
    1. `grep -n GATE_SCHEMA_INLINE ~/openbeast/openbeast.conf`: expect nothing (an `on`/`off` line forces the pass over
       every declaration; remove it only if Max agrees).
    2. `cd ~/openbeast && git pull --ff-only && beast-spark install` (the running gate keeps its old code, pass on).
    3. `beast-spark boot-check`: writes `.run/gate-serve.json` for the model `openbeast.conf` names, with no restart
       (DERISKED: on; its registry entry has no key). Check: `scripts/limits.sh schema`.
    4. `systemctl --user restart openbeast` (boot-check runs again as its ExecStartPre), then
       `scripts/limits.sh schema` and the gate's `/gate/health` (local token) show `"schema_inline": {"on": true,
       "source": "serve"}`. spark-2: `ssh <spark-2> 'cd ~/openbeast && git pull --ff-only'` (same commit; it runs no
       gate).
  - the rig (5090, llama.cpp Qwen4): `git pull --ff-only`, then `scripts/limits.sh schema on` at once (covers a
    healthcheck restart of the gate before the next `./start.sh`), then restart the stack when no arm runs: start.sh
    declares the pass on for every engine it launches (llama.cpp rejects an unanchored pattern; Basalt was never
    checked).
  - Clients: nothing to do. `agents/edge.py` ships to clients but only a rig runs the gate.
- (Moved 2026-12-25: "never `git pull` the 1017 recipe clone" is a standing rule, not a task. It is in
  [SPARK_HYDRA.md, "The 1017 rollback clone: never pull it"](SPARK_HYDRA.md#the-1017-rollback-clone-never-pull-it),
  with the detached-tag pin `git checkout --detach v1017`.)
- [ ] **On spark-1, between arms: pin the 1017 runtime clone to the tag.** `git -C ~/openbeast-recipes/deepseek-prep/runtime
  status` first; if it is on a branch at `c7f2b85` with no local edits, `git checkout --detach v1017` (the same commit, so
  nothing serves differently), so a stray `git pull` cannot move it. Not done from a review session (no device actions).
- [ ] **Record the DERISKED clone's `MASTER_PORT`.** `grep MASTER_PORT ~/openbeast-recipes/dsv41-1214d-mia/scripts/local.sh`
  on spark-1 (read-only), then write the value into `MASTER_PORT=` of
  `recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2/recipe.env`; `tests/test_spark_guard.sh` then checks spark-guard
  guards it and +1. The stock clone's (29620) and 1017's (29620) are recorded.
- [ ] **A served-model check for the remote entries of `evals/benchmark_all.py`.** The Spark entries
  (`deepseek-v4.1-flash-1214-derisked`, `deepseek-v4.1-flash-1017`, `glm-5.3-flash`) all point at the pair's gate
  (`$OPENBEAST_SPARK_URL`) whatever it serves, so a run of one entry while another model serves is recorded under the
  wrong label. (`profile.py --resume` already refuses an endpoint that no longer serves the profile's model.) Board arms go through
  `evals/campaign.py --served-model` (SPARK_HYDRA F6); the plain entry should refuse when `/v1/models` names another model.
  Check first whether the change touches what eval runs measure (era files, the task hash) before making it.
- [ ] **`tf-fork-dsv41` claims every deepseek_v41 EXL3 mul1 pack**, so `beast-recipe plan` offers it as "a better
  path" for the 1214 recipes, which it has never served. The matrix has no way to scope a family to a
  checkpoint lineage yet ([BEAST_RECIPE.md example 4](BEAST_RECIPE.md#4-deepseek-v41-flash-1017-mia-exl3-eaq-v11-v2-29-bpw-the-rollback-and-at-40-bpw)).

- [x] **spark-2: apply the `mstflint_access` blacklist (Max, sudo, no reboot).** Done: the file is in `/etc/modprobe.d` and the module is not loaded after the 2026-12-04 reboot. spark-1 has it
  since its 2026-11-25 17:16 reboot. The command and the post-reboot check are in
  [SPARK_HYDRA.md G9](SPARK_HYDRA.md#g9-mstflint_access-is-blacklisted-on-both-sparks); the cause is in
  [SPARK1_SLOWDOWN-2026-11-25](reports/SPARK1_SLOWDOWN-2026-11-25.md) (NVIDIA's hourly OTA check oopsed in the
  module and left 1,640 `mstflint` in D state). `spark-root-setup.sh` step 5/5 does the same on a fresh install.
- [ ] **spark-1 available memory slides ~45 MiB/h, mostly Open WebUI's anon growth** (0 → 682 MB in 15 h,
  2026-11-25). At ~2.6 GiB, spark-1 was 0.1 GiB from memguard's floor. The dashboard's new `memtrend` alert
  watches for it. Next: confirm with a per-process RssAnon log over a day (is it the WebUI alone?), then
  either a nightly WebUI restart between jobs or the WebUI move off the head node
  ([DEEPSEEK_TUNING](reports/DEEPSEEK_TUNING-2026-11-23.md#moving-the-open-webui-off-the-head-node)).
- [x] **TensorFold's prompt-cache `failed` counter** (2026-11-25, [serving opt report](reports/DEEPSEEK_SERVING_OPT-2026-11-25.md)):
  it counts lookups that matched a kept prefix whose KV rows the full 524K pool had already given to newer
  requests (stale), not a bug and not the 512 MiB budget. Max's prompts do share ~40K-token prefixes. Fixed
  by spill v2 (`SPILL_GIB=64`, kept states restored from NVMe), live since 2026-11-25 18:29 with prefill
  cut-in (`TF_FILL_CHUNKS=1 TF_FILL_FIRST=1 TF_FILL_CUT_IN=8192`): failed 88 → 0 and cached prompt tokens 0.7% → 18.2% in the first 10 min, but 9.0% at 18 requests: whether the
  disk restores (565K tokens) shorten prefills is unproven until the clean bench below.
- [ ] **DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) serving: the clean bench** (deferred 2026-11-25, Max's client never paused).
  **Rollback only since 2026-12-20:** 1017 is the rollback, not the default, so this bench is owed only before 1017
  serves again; the default's serving numbers are the v1.6.1 review's. With the engine
  idle, run `scripts/backends/deepseek-serving-bench.py` on `local.sh.bak-20261125-serving` (baseline), the
  live config and `local.sh.cand-all` (+ `KV_SHARD=1`, pool 1,052,672 at about the same memory); keep
  `KV_SHARD=1` only if it measures better; then gfunc and conformance at 4 and 8 on the final config.
  Steps in the [report](reports/DEEPSEEK_SERVING_OPT-2026-11-25.md#prepared-not-run-the-clean-bench).
- [ ] **Max's job shape:** the shared corpus in the system message, `max_tokens` ~4096 instead of the
  server's 32,768 reservation, 5-6 in flight ([advice](reports/DEEPSEEK_SERVING_OPT-2026-11-25.md#advice-for-maxs-job)).
  The gate's default `max_tokens` (below) covers the reservation part for any client that sends none.
- [x] **Deploy beast-gate's default `max_tokens` (8192) on spark-1.** Merged to `main` 2026-11-25 (Max approved;
  [SPARK_HYDRA.md E7a](SPARK_HYDRA.md#e7a-beast-gates-default-max_tokens)). **Deployed 2026-12-04** with the OS window:
  both Sparks at `33de4d41`, and the gate process carries `OPENBEAST_GATE_DEFAULT_MAX_TOKENS=8192` (read from its
  environment). spark-1's `openbeast.conf` has `AGENT_PROFILE=deepseek-best`, which supplies the value. Rollback:
  `GATE_DEFAULT_MAX_TOKENS=0` in `openbeast.conf`, then `systemctl --user restart openbeast`.
  - [ ] **The end-to-end proof, once, on the current serve** (DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw)
    on recipe v1.6.1; device step, when no arm runs). No request has been sent through the gate to prove the default.
    On spark-1, `/gate/health` (local token) shows `"max_tokens_default": 8192`; note the sum N of
    `openbeast_edge_max_tokens_defaulted_total` in `/gate/metrics`. From a client with a device key, a request
    **without** `max_tokens` for the served model id (`/v1/models`), thinking off, ends `stop` and the counter reads
    N+1. The same request with `"max_tokens": 16` ends `length` with at most 16 completion tokens and leaves the
    counter at N+1. The dashboard's Gate page then shows the "default max_tokens" tile.
- [ ] **Dashboard follow-ups from the 2026-11-25 incident:** fan RPM (`/sys/class/hwmon/hwmon{0,1}/fan1_input`
  on the Sparks) and the ACPI zone maximum next to the GPU temperature; a GLM stream baseline for the
  `slow` alert (built in only for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) and Hy4; `DASHBOARD_STREAM_BASELINE` overrides).

- [ ] **Two full-run-only test failures (2026-11-24 review, not fixed by raising waits).**
  `tests/test_hardening.py::test_stop_agent_falls_back_to_the_ledger` ("force-killed after
  timeout": the SIGTERMed `sleep` still counts alive after `_stop_ledger_agent`'s 10 s) and
  `tests/test_mcp_server_stop.py::test_signal_kills_in_flight_bash_child[15]` (the server does not
  exit within 60 s of SIGTERM) fail in a FULL `pytest tests/` on both the Mac and the Linux image
  (scripts/gate.sh, both runs at 94d4ad0f), and pass alone and with their two files run together
  (53 passed). So they depend on state an earlier test leaves (a signal disposition, a child not
  reaped, a subreaper), not on load. Next: bisect with `pytest -p no:randomly tests/ --lf` halves
  (or `pytest-bisect`), then fix the leaking test; until then the PR body names them.

- [x] **Deploy the 2026-11-24 review's beast-spark fixes on spark-1.** **Deployed by 2026-12-24:**
  spark-1 and spark-2 at `489ef552`, with `beast-spark install` and `beast-spark boot-check` run in the v1.6.1
  schema-pass deploy (the v1.6.1 item above). The steps below are kept as the record.
  - [ ] **One read not yet recorded** (device, read-only): `systemctl --user cat openbeast | grep -n boot-check`
    on spark-1 shows the `beast-spark.conf` drop-in, and `grep -n '^INFERENCE_SLOTS' ~/openbeast/openbeast.conf`
    names the serving model's slots.

  What they fix: a reboot after `beasthy4` or a recipe left
  `openbeast.conf` on Hy4's / the recipe's backend and id while DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) served (now
  `beast-spark boot-check`, an `ExecStartPre` drop-in of `openbeast.service`); no switch wrote
  `INFERENCE_SLOTS` (now every one does: DeepSeek 8 from `local.sh`, GLM 4, Hy4 4, a recipe
  `SLOTS=`); `wait_ready` used a nonexistent `systemctl is-activating` (a DeepSeek / GLM unit
  in `activating (auto-restart)` during its load is now waited for); a GLM that did not come
  back in `ds`'s rollback lost the guidance line. Steps, spark-1, any time no switch runs and
  no arm needs the gate restarted (the install restarts nothing):
  1. `cd ~/openbeast && git pull --ff-only` (spark-2 too, same commit).
  2. `beast-spark install`: writes `~/.config/systemd/user/openbeast.service.d/beast-spark.conf`
     (`ExecStartPre=-$HOME/.local/bin/beast-spark boot-check`, the path written out) and runs
     `systemctl --user daemon-reload`. Check: `systemctl --user cat openbeast | grep -n boot-check`.
  3. `beast-spark boot-check` by hand: with DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) serving and the conf on it, it says
     "nothing to point back" and changes nothing (`git diff --no-index` of a copy taken before).
  4. `grep -n '^INFERENCE_SLOTS' ~/openbeast/openbeast.conf` is 8 (DeepSeek); the next
     `beastglm` / `beastds` logs `INFERENCE_SLOTS=4` / `=8`. Re-adopted recipes get a `SLOTS=`
     line (`beast-recipe adopt NAME --run`); an older `recipes.d/*.env` without it counts as 4.
  Rollback: `rm ~/.config/systemd/user/openbeast.service.d/beast-spark.conf && systemctl --user daemon-reload`.

- [ ] **TensorFold recipe for Hy4-flash; beat vLLM (31.4 / 77.8 tok/s, measured).** Max, 2026-11-22.
  The plan is `recipes/hy4-flash-exl3-tensorfold-tp2` (`scripts/beast-recipe.sh plan
  hy4-flash-exl3-tensorfold-tp2`): **SERVABLE-WITH-WORK at TP2** on native TensorFold **1.3.3** (1.3.4,
  released 2026-11-22, adds no Hy4 path; its row reads the same). It fits easily (43 GiB a rank at TP2, Engram streamed from local NVMe); the work
  is the engine, 32.5-94 engineering days (ESTIMATED), mostly upstream's: stage 1.3.3 (0.5 day), build
  `tf-hy4-cuda-generate` from source at the tag (the release archive ships only `tensorfold-native`;
  0.5 day), qualify that one-GB10 generator against the vLLM build in a 0.5-day pair-down window (its
  single-stream decode is the floor), then a server path (`server-wrap`, 1-2 weeks) and the two-Spark
  hy_v4_flash split (`family-tp`, 4-12 weeks; upstream TensorFold#3797 / #3801 in flight, 0 for us if
  it lands), the pack's EXL3 reader (`hy4flash-routed-k4`, `mul1`), DFly drafting (1-3 weeks; ~15 tok/s
  plain, CLAIMED) and the hy_v4 parsers (1-5 days). The CUDA slab upload mode (#4003) must be switched
  on (env name VERIFY at the tag). Measure both with `beast-recipe check <recipe> --run --bench` (one
  probe; re-measure the vLLM baseline with it first), then conformance and v5 H_T2 (60/71 on vLLM, must
  not regress). Win: faster at 1 **and** 4 streams. [BEAST_RECIPE.md, example 2](BEAST_RECIPE.md#2-hy4-flash-exl3-4bpw-on-2-sparks-via-tensorfold-can-it-beat-vllm).
- [x] **Native TensorFold install pin: 1.2.7 → 1.3.4** (2026-11-23). `install-native.sh`'s default
  and the ark catalog (`agents/ark/catalog.toml`, entry `tensorfold`) pin 1.3.4, the newest signed
  release; each archive sha256 was checked three ways (the release's `.sha256`, a local re-hash, GitHub's
  asset digest), the ed25519 signature against the vendored key, and `SHA256SUMS` inside every archive.
  It moves no recipe (each pins `TENSORFOLD_REQUIRES`) and not the live DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) serve (Mia's
  `tensorfold-dsv41` image). The Sparks keep 1.2.10 installed: reinstall or carry it with
  `--version 1.2.10` ([SPARK_HYDRA.md H5](SPARK_HYDRA.md#h5-native-tensorfold-and-the-engine-plane)).
  - [x] Closed 2026-11-23: 1.2.10 has its own ark entry, `tensorfold-1.2.10`, next to `tensorfold`
    (1.3.4). Tag v1.2.10 = `2a674b55`; the three archive sha256s were checked the same way as 1.3.4's
    (local re-hash = signed `.sha256` = GitHub asset digest, ed25519 signature with the vendored key,
    in-archive `SHA256SUMS`), and `ark lock` derived the same pins on its own. Offline path:
    `ark fetch --only tensorfold-1.2.10`, then `install-native.sh --version 1.2.10 --from
    <drive>/files/tensorfold-1.2.10/1.2.10/linux-aarch64` ([SPARK_HYDRA.md H5](SPARK_HYDRA.md#h5-native-tensorfold-and-the-engine-plane)).
- [ ] **beast-recipe on hardware** (v1 built off-hardware, merged 2026-11-22 as #274): each in a
  pair-down window, after the live evals ([BEAST_RECIPE.md, deferred](BEAST_RECIPE.md#what-is-deferred-to-hardware-day)):
  - [x] the first D2 serve on the pair: `beast-recipe adopt glm53-flash-exl3-native-tp2 --run` +
    `beast-spark glm53-flash-exl3-native-tp2`, then `check --run --bench`; tune `CONTEXT`,
    `KV_POOL_GIB`, `MEMORY_RESERVE_GIB` from the start line. **Done 2026-11-23**
    ([report](reports/GLM_SERVING_WINDOW-2026-11-23.md#step-4-the-first-native-d2-serve)). It serves, with conformance PASS and
    9/9 checks through the gate. As rendered (bf16 dense linears, 245,760 window, 17.5 GiB
    reserve) it gives 30.7 / 57.7 tok/s at 1 / 4 streams and 1.4K prefill, against v1.8's
    48.4 / 78.4 and 2.0K. `KV_POOL_GIB` has no native flag. The drafter lock is #289. Two
    switch bugs were fixed on the way: #290 (`LLAMA_API_KEY` after GLM: a keyed
    recipe or Hy4 started after GLM got 401s through the gate) and #291 (an
    already-serving recipe syncs the key and brings the command center up).
  - [x] the D2 dense-bits profile key: native 1.2.10 reads `TF_GLM_DENSE_BITS` (4/6/8/16), and
    the profile grammar could not pass it. **Key added 2026-11-23**: recipe key `DENSE_BITS`
    (validated against the engine family's `env` entry in `data/recipe-engines.json`; refused on
    engines/families that do not read it), rendered as the profile key `TENSORFOLD_RANK_ENV`
    (obprofile allow list `RANK_ENV_ALLOW`; `spark-node.sh` sets it on every rank and refuses
    it for another family's checkpoint). The recipe is now `DENSE_BITS=4`, `CONTEXT=524288`,
    `MEMORY_RESERVE_GIB=11.5` (MEASURED by the env experiment: 41.8 / 64.7 tok/s, a 214K needle
    passes, MemAvailable 18+ GiB under load)
    ([BEAST_RECIPE.md](BEAST_RECIPE.md#the-fit-maths)). `TF_GLM_HEAD_BITS` can follow the same
    way once verified.
  - [x] **hardware re-check of the committed D2 render** (**done 2026-11-23 ~18:53-18:59 PST**,
    both Sparks at `ea45b9fb`). `model-fetch.sh --verify`: model and drafter OK on both (spark-2's
    drafter now checked too). `spark-cluster.sh start` did not refuse (same commit, same profile).
    `TF_GLM_DENSE_BITS=4` on `openbeast-tensorfold-rank0` (spark-1) and `-rank1` (spark-2). Start
    line: "model 84.33 GiB; 4 streams at once, 3.66 GiB each at a 524288-token window (fp8 caches),
    of 15.9 GiB left after a 11.5 GiB reserve; ... a 4.9 GiB prompt cache" (expected 16.1 and 5.2:
    the free memory at launch, not the render; model, streams, per-stream KV, window and reserve
    match, so `launch` stays). `check --run --bench`: conformance PASS, **44.65 / 67.95 tok/s** at
    1 / 4 streams (expected about 41.8 / 64.7), TTFT 0.24-0.26 s; MemAvailable 22.1 / 23.1 GiB
    (spark-1 / spark-2) right after. Records: `recipes/glm53-flash-exl3-native-tp2/runs/bench-20261123T185747.json`
    and `.run/conformance/conformance-20261124T025630Z-glm-5.3-flash-ablit.json` on spark-1. Rolled
    back with `beast-spark glm`, then `beastds`. The original steps:
    `beast-recipe adopt glm53-flash-exl3-native-tp2 --run`, `beast-spark
    glm53-flash-exl3-native-tp2`, `beast-recipe check glm53-flash-exl3-native-tp2 --run --bench`.
    Before it, on each Spark: `git -C ~/openbeast pull --ff-only` to a commit with this item, then
    `scripts/backends/model-fetch.sh --profile recipe-glm53-flash-exl3-native-tp2 --verify` (read-only;
    it checks the Ablit pack and the locked drafter copy `MODELS_DIR/recipe-glm53-flash-exl3-native-tp2.drafter`;
    spark-1's drafter files already hash-matched the lock, read-only 2026-11-23; spark-2's are unchecked).
    `spark-cluster.sh start` now refuses if spark-2's profile differs from spark-1's. Confirm the
    rank units carry `TF_GLM_DENSE_BITS=4` and the start line says "model 84.33 GiB; 4 streams at
    once, 3.66 GiB each at a 524288-token window, of 16.1 GiB left after a 11.5 GiB reserve" (the
    env experiment at the same 4-bit / 524288 / 11.5; 82.36 GiB was 4-bit at 245760 / 17.5); expect
    about 41.8 / 64.7 tok/s. Then add nothing to `d2_served` (TP2 on 1.2.10 is already there); if
    the start line differs, update `engines[tf-native-1.2.10].families.glm5_next.launch` in
    `scripts/backends/data/recipe-engines.json`. Rollback: `beast-spark glm`.
  - [ ] native-engine prefill: 1104 and native 1.2.10 both reach about 1.4K tok/s against
    v1.8's 2.0K on this pair. Find out why (the prompt chunk, `ABSORB_MMA`, the engine), on
    1.3.4 once it is staged.
  - [ ] `beast-recipe engine hy4-flash-exl3-tensorfold-tp2 --run --stage`: stage TensorFold 1.3.3 on
    both Sparks, snapshot `capabilities --json` into `data/recipe-engines.json`, build
    `tf-hy4-cuda-generate` at v1.3.3.
  - [ ] the Hy4 generator qualification (example 2, step 2) and the vLLM baseline re-measured with
    `check --bench`.
  - [ ] `stage` then `up` for MiniMax-M3.1-Flash (TP2, ~171 GB to fetch) and Qwen3.8-27B (one Spark,
    ~16 GB).
  - [ ] not built in v1: a generic vLLM pair launcher with a per-recipe image, a launcher for DeepSeek
    TP4 (needs 4 Sparks: the dsv41 fork takes 1, 2 or 4 ranks), the TabbyAPI/ExLlamaV3 launcher, image
    builds from a recipe's `image/`, and `spark-cluster.sh check` learning the 3-Spark triangle and the
    4-Spark ring (gap `topology`; four Sparks need no switch, SPARK_HYDRA §A2).
- **Live November 17:** DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) serves four streams on TensorFold TP2 across two RoCE rails, from Mia's EAQ v1.1 "-v2" pack since the evening A/B (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1, 2.9 bpw), the stock pack, stays on disk as a fallback). The enrolled Mac completed a real OpenCode request. GLM-5.3-Flash is the only other model the pair serves; `beastglm` / `beastds` switch. [Deployment and acceptance record](SPARK_HYDRA.md#deepseek-deployment).
- **2026-11-18: GLM-5.3-Flash is the default again** (boot and daily use), Max's decision after testing DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1, 2.9 bpw) and DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw). `spark-hydra-inference` is enabled, `deepseek-v41-inference` disabled; `beastds` brings DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) back. Clients follow a switch with `openbeast-client autosync` (PR #215).
- **2026-11-18, later: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) is THE DEFAULT** (boot and daily use), Max's decision after hands-on testing and the v5 board (61/71, the board's #1, against GLM's 51/71). `deepseek-v41-inference` is enabled, `spark-hydra-inference` disabled; GLM-5.3-Flash is staged as the alternative (`beastglm`, `beastds` back). `beastup` with nothing selected picks DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), and a restore that cannot tell the backup's selection enables it. opencode on both Sparks defaults to `spark-hydra-local/DeepSeek-V4.1-Flash-1017`.
- **2026-11-18:** opencode v2.3.2 runs on both Sparks against `127.0.0.1:8000` (spark-2 through an ssh tunnel); it has no OpenBeast MCP tools yet. Offline development has a documented loop through a bare hub repo on spark-1 ([SELF_DEVELOPMENT.md §11](SELF_DEVELOPMENT.md#11-developing-with-github-unreachable)); the hub itself is not created yet (since created: `~/git/openbeast.git` on spark-1, at #222 on 2026-11-19, so refresh it from `main` before relying on it offline; backed up since #229). Open: pytest on spark-1, ShellCheck on the Sparks, a MODELS entry for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) in `benchmark_all.py`, a cold boot with the WAN down.
- **Next:** full offline playbook (image save/load, DFlash2, aarch64 air-gap
  bundle, zig); the `svc:spark-hydra` Tailscale Service name (remote access
  through beast-gate is live since #155); the primary switch beast ↔
  spark-hydra on the hydra side (clients switch since #204); `PARALLEL=8`
  (for GLM; on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) it is live since the 2026-11-23 tuning session at the top); the MTU A/B. (The native
  TensorFold A/B ran on 2026-11-23 with 1.2.10, not 1.2.7: D2 served GLM at
  30.7 / 57.7 tok/s as rendered, 41.8 / 64.7 tuned, against v1.8's 48.4 / 78.4;
  [report](reports/GLM_SERVING_WINDOW-2026-11-23.md).)
- [x] **RoCE MTU 9000 — LIVE on both Sparks since 2026-11-17 14:20.**
  Staged with `spark-fabric-mtu.sh --stage` on each, both rebooted, then
  `--verify` passed on both: netdev MTU 9000 and RoCE `active_mtu 4096` on
  every rail, and 8972-byte don't-fragment pings to the peer on both rails.
  `--verify` takes **all** the peer's rail IPs in one call; a call with one
  IP fails the rail that has none. (It was MTU 1500 = `active_mtu 1024`
  before; Max, 2026-11-16: "We absolutely need to fix this on the next
  restart".)
- **The MTU A/B is unmeasured:** one item, "MTU 9000 performance A/B" in
  🧰 v5 HARNESS at the top.
- **TODO — scaling review, 1 to 8 ranks (Max, 2026-11-15: "leave the
  scaling questions 1-8 for another day").** The 2026-11-16 adversarial
  review covered the 2x pair only. Still unreviewed and unmeasured: the
  launchers' 3-8 rank paths (`SPARK_HYDRA.md` "1 to 8 ranks"), the switch
  or ring fabric past one QSFP cable, weight sync fan-out to N peers, TP vs
  TP+PP layouts for 4/8 ranks, the gate's admission default (INFERENCE_SLOTS)
  as slots grow, and a v5 profile at each size. Do it as its own review +
  profiling pass, with hardware in hand. The hardware arrives 2026-12-26:
  item 2 of [Four Sparks](#four-sparks-arriving-2026-12-26-what-is-owed).

## Carried forward from the 2026-05 to 2026-10 history (2026-12-25)

The items of [`archive/TODO-2026-05-to-10.md`](archive/TODO-2026-05-to-10.md) that were still open on
2026-12-25 (review C01-17). The four that need an era-file change
(truthful search, `FETCH_ALLOW_HOSTS`, the runner's proxy bypass, the tools
review leftovers) are in
[Next era roll (checklist)](#next-era-roll-checklist) instead.

- [ ] **Local PKI for the published surfaces** (owner Max: the shape is his
  call, self-signed CA / headscale / warn-only; air-gap review 2026-09-15).
  HTTPS on the published ports is Let's Encrypt through Tailscale's
  coordination server, so on a closed network a cached certificate runs out
  after 90 days. Done so far: `scripts/doctor.sh` reads the served
  certificate's expiry off the live port and says whether it has expired or
  is expiring soon.
- [ ] **Sandlock default-on** (owner Max's go; RBAC Phase 2, 2026-07). It
  ships opt-in (`scripts/setup-sandlock.sh`, `docs/SANDBOXING.md`). Next step:
  a v5 run with `OPENBEAST_BASH_WRAPPER='sandlock run -p openbeast -w "$PWD" --'`
  as its own named arm, not a default row; if it is clean, flip the default
  in the conf. Re-check the setpgid/killpg interaction on every Sandlock
  bump.
- [ ] **SOC 2 readiness gaps** (owner unassigned; ranked 2026-07-31). The
  list and its evidence are kept in [SOC2_READINESS.md](SOC2_READINESS.md),
  the gaps table; item 6 (decommissioning, `scripts/uninstall.sh`) is done.
  Still open there: beast-gate off by default with no doctor warning,
  `/api/slot` unauthenticated, no per-principal usage quota, keys that never
  expire, revocation that does not end an in-flight stream, no SBOM, no log
  integrity, no encryption-at-rest check, no configuration baseline.
- [ ] **beast-chat push notifications: first hardened run** (owner Max, a
  device step; Max 2026-09-14, "not yet but place a TODO"). The self-hosted
  ntfy server ships as the opt-in extension `extensions/ntfy` (digest-pinned,
  loopback, `read_only`, `cap_drop: ALL`), and beast-chat posts to it through
  `CHAT_NOTIFY_URL`. Still owed: run it under that hardening on the reference
  rig and check `scripts/doctor.sh`, as its README's "Status" says.
- [ ] **Campaign verdict tables publish themselves as artifacts** (owner
  unassigned; 2026-09-15). `scripts/artifact.sh publish` exists; the verdict
  scripts do not call it yet. Each verdict gets a stable id, so a rerun is
  version 2 of the same URL, not a new link.
- [ ] **Tool-server logging** (owner unassigned; review storage-04,
  2026-07). A per-caller bound on the artifact audit log, and a structured
  JSON log option for the identity tool server (`agents/openapi_tools.py`).

## Completed since 2026-11

- [x] **LSP for the six v5 languages in OpenCode 2.x** (Max, 2026-12-20). Done the same
  day: Serena as `openbeast-lsp`, read-only, pinned ([LSP_BRIDGE.md](LSP_BRIDGE.md)). OpenCode
  V2 ignores `lsp` config (it runs no language servers), so the bridge is an MCP
  server. The superseded 1.x notes are in "opencode LSP" in the
  [2026-05 to 10 history](archive/TODO-2026-05-to-10.md).
