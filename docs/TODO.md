# TODO

## Solve-rate campaign: the new v5 headline (opened 2026-12-21)

Plan, rule, spec and queue: [`docs/reports/SOLVE_RATE_PLAN-2026-12-21.md`](reports/SOLVE_RATE_PLAN-2026-12-21.md).
Sets: `evals/solve_rate/sets-2026-12-21.json`.

- [ ] **RTX 5090**: `~/openbeast-runs/sr-5090-run.sh` (9 models, 45 repeats,
  ~132 h), RUNNING since 2026-12-24 10:38 PST (log `sr-5090-run.out`, STOP
  flag `sr-5090.STOP`). The omp 19.8.14 flaky-set repeats wait behind it
  (see `XH_OMP198_Q4` below). Boarded so far (report
  [`docs/reports/SOLVE_RATE_5090-2026-12-25.md`](reports/SOLVE_RATE_5090-2026-12-25.md),
  interim): Qwen4 Mix-33G **E 54.0 (52.0 to 56.0), pass^5 46, pass@5 60**;
  Inkling SC117 **E 50.6 (49.0 to 52.2), pass^5 49, pass@5 53**. Qwen3.8 is
  running (board.json `"solve_rate_pending"`: "measuring now"); board it when
  its fifth repeat is in, then each queued model, with
  `evals/solve_rate/board_import.py` (evals/README.md, "Expected solve rate"),
  and move its line out of `"solve_rate_pending"` (the importer does that).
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
   spark-1.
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
  section): `httpx.Client(trust_env=False)` for a loopback base URL only
  (client mode may want its proxy to the rig), with a test that sets
  `HTTP_PROXY` to a dead port. Until the roll the workaround is
  `NO_PROXY=localhost,127.0.0.1`.
- [ ] `web_search` says "unavailable" when the engines did not answer
  (review C05-14; "Truthful search: unavailable is not empty",
  CLOSED-NETWORK section): an empty result with `unresponsive_engines` set
  returns "search unavailable: N of M engines unresponsive", not an empty
  list.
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
- [ ] Trim prompt tokens in `system-prompt.md` (era-hashed; the WebUI-only
  `system-prompt-tools.md` can be trimmed any time).

**run_eval and its fixtures** (the harness fingerprint):

- [ ] Per-unit `/tmp`: every unit gets its own fixture root that other
  units cannot list (HARNESS_NOTES next-era (b); seen in GLM `T2_x2` on the
  Mac and in the Linux package-index item), and the sandbox's package index
  is blocked for the eval user ("Next era, the eval sandbox's package
  index", DeepSeek-V4.1-Flash-1214 section). Merged here 2026-12-25 from the
  two `/tmp` items.
- [ ] A v5 row records the manifest's variant count, not the task's
  (Audit 2026-12-13 section).
- [ ] `profile.py` writes an unbuffered log (HARNESS_NOTES next-era (c)).

**Suite changes** (task hashes; a suite version bump if any lands):

- [ ] 122's task text says "a single file"; the 122 `dlsym` rule for Rust
  only (HARNESS_NOTES "Next-era: the 122_gemm_blocked dlsym rule on Linux");
  192_pike_regex's out-of-grammar case; 124_rkf45's weak validator (each its
  own "Next era" item in the DeepSeek-V4.1-Flash-1214 section).

**The roll itself, in this order** (the order from review X04-10):

1. [ ] Merge in order: the DNS seal, overflow (a) and (b), fixture
   namespacing, the validator fixes, the Linux network deny; then the rest
   above that Max puts in.
2. [ ] Bump `evals/HARNESS_VERSION` to harness12 with the new fingerprint
   (the file's header says how); `tests/test_cache.py` must pass against
   it. Bump `evals/SUITE_VERSION` only if a suite change lands. Write the
   `evals/CHANGELOG.md` entry.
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
  restore logged. Same container, air gap, Linux seal, VRAM guard (30,000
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
- [ ] **XH_MINI_TOOL and XH_MINI_TEXT failure audits.** The fail ends are
  tabulated from the relay logs and grader lines; the auditor and skeptic
  pass with rebuilds (tool: 122_gemm_blocked_e, 123_nbody_d; text:
  158_karatsuba_bytes_a, 122_gemm_blocked_d) is not done.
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
  script, e.g. `scripts/premerge.sh <pr>` on spark-2: a temp clone of the PR
  head, the pytest suite, the Linux-only shell suites, ruff / shellcheck /
  pip-audit, `suite_stats.py --check`, `v5_board.py --check`, then a PR
  comment with the results. A self-hosted Actions runner on spark-2 is the
  other option (no minutes billed), but it runs PR code on a box that holds
  the weights and the gate: decide that one deliberately.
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
  measures v3 (#197).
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
  check, the unit (a fail) was excluded.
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
  Step 1, free: check whether llama.cpp v1.0.0 lazy-loads the n-gram table
  ([WEIGHT_STREAMING.md](WEIGHT_STREAMING.md) runbook step 3).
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
- [ ] **A served-model check for the remote entries of `evals/benchmark_all.py`.** The `glm-5.3-flash` entry points at the
  pair's gate whatever it serves, so a run with DeepSeek serving is recorded under a GLM label. Board arms go through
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

### History: milestone 1 (built 2026-09-29)

- **What:** the stack stays on the rig and points at vLLM or TensorFold
  running tensor-parallel across two DGX Sparks. Plan, security, coupling
  inventory and the day-of runbook: [`DGX_SPARK_PLAN.md`](DGX_SPARK_PLAN.md).
- **Done (branch `feat/spark-backends`):** `INFERENCE_BACKEND/URL/MANAGED/SLOTS`
  conf keys; per-backend readiness (`scripts/lib/backend.sh`); unmanaged
  start/supervise/healthcheck/stop/doctor paths; `/api/slot` vLLM/TensorFold
  branch; vLLM/TensorFold overflow detection in the runner; rank launchers
  `scripts/backends/{vllm,tensorfold}/spark-node.sh`. Default llama path
  unchanged.
- **Next, on hardware:** the runbook's acceptance checklist (§9 E) and the
  verify-on-hardware list (§12).
- **Max's call (§11), 2026-09-30:** the Sparks serve **GLM-5.3-Flash
  uncensored** (orcarouter's, as EXL3) on TensorFold TP=2; profile
  `scripts/backends/models/glm53-flash-unc-exl3-tensorfold.env` (#120).
  Where the command center lives is still open.
- **M2:** eval provenance for a remote backend (new era), `opencode.json` /
  raw `:8443` / `run_eval.py` still say `:8080`, HF `repo@revision` pinning,
  GB10 detection + aarch64 lock for an on-Spark stack.

## 🏷 v1.7.0 CUT 2026-09-30

Everything since v1.6.0 (#111 – #125): beast-hydra (router, health, failover,
the uncensored-only family policy, GLM-5.3-Flash on the Sparks); beast-instinct
(the decision plane, deciding on a full 27B, the Open-Jev-27B engine); the zig
awareness pack in production (#117, on the Tier-3 FRESH SHIP, record corrected
in #119); the beast-chat/artifact review and upgrades (#113, #121); the 09-30
double pass (75 findings); the resumable Tier-3 harness (#111, #125). Notes:
[`RELEASE_NOTES_v1.7.0.md`](RELEASE_NOTES_v1.7.0.md). The eval era is
**unchanged** at `b5596c660b5ab819`, so v1.6.0 and v1.7.0 rows pair.

## 🏷 v1.6.0 CUT 2026-09-29

Everything since v1.5.0 (#94 – #109): the full review (118 findings), the
Tier-3 re-audit, multi-engine inference (vLLM / TensorFold, DGX Spark, model
onboarding), beast-lang escalation (#103), opencode-sessions.sh, and the
README. Notes: [`RELEASE_NOTES_v1.6.0.md`](RELEASE_NOTES_v1.6.0.md). Eval era
`b5596c660b5ab819`: never pair across it.

## 🔬 FULL REVIEW 2026-09-29

- **What:** an adversarial review of the whole repo found **118 findings**,
  and verification refuted none of them (many were downgraded). The report
  (`docs/reviews/FULL-REVIEW-2026-09-29.md`) is local to the rig and **not
  committed**: it has exploit-level detail for items still open, and this
  repo is public (see Max call 7).
- **Fixes landed** on `fix/review-2026-09-29` in two rounds, one branch per
  area; code fixes carry regression tests (docs and data-only fixes do
  not). The per-item not-fixed reasons are
  in the round reports.
- **Tier-3 re-audit** (`scratch/tier3-verdict-reaudit-2026-09-29.txt`): *"The
  pre-registered SHIP (net +13, p = 0.0192) does NOT hold on clean rows.
  Dropping the rows the model did not produce leaves net +10 (b = 17, c = 7),
  exact McNemar p = 0.0639. That is NO-SHIP under Clause 1 (p < 0.05). The
  verdict is UNRESOLVED, not refuted."* The call rides on one unit
  (62_crt_f: keeping it gives +11, p = 0.043). The champion guard's
  "negative" was mostly EAGAIN artifact: clean, it is 4 vs 1 on 14 units,
  which is uninformative. Greedy churn is about 30%, not about 0. The
  estimate is in-sample. **Do not wire the pack per model on the 09-17
  verdict.**
- **Decisions (Max, 2026-09-29):**
  1. **E13 `heretic27b-Q2K-rr2.gguf` — DELETED** (storage-06). Byte-identical
     to the referenced `rr.gguf` (cmp) and misnamed; `rr.gguf` stays.
  2. **Same-uid conf read (identity-rbac-2) — DEFERRED, documented.**
     `/proc/$PPID/environ` is closed, but admin-tier `bash` can still read
     `openbeast.conf` (and so the JWT secret). Landlock is allow-list only,
     so it cannot carve one file out of an otherwise free shell; Sandlock
     default-on changes eval behaviour (needs a GPU measurement first) and a
     separate uid needs sudo/system setup. See [`RBAC_PLAN.md`](RBAC_PLAN.md).
  3. **GPU reruns — Tier-3 DONE 2026-09-30 (SHIP, see NEXT).** Originally
     "not yet"; run overnight 09-29→09-30 on Max's go. Remaining, when wanted,
     in the new era: Tier-3 FRESH (`FRESH=1 bash scratch/tier3_zig_ab.sh`,
     ~7 GPU-h, +1.5 h optional held-out zig set); single-slot greedy floor
     (`bash scratch/greedy_floor.sh --single-slot`, ~20 GPU-h). *(Superseded
     2026-09-30: the FRESH rerun read SHIP and the pack is in production,
     #117. The held-out set and the floor stay parked on Max's call.)*
  4. **llama.cpp rebuild — DONE differently.** `update.sh --llama` refuses
     under a foreign GPU lease, and now reflink-snapshots `build/bin` and
     rolls it back when a rebuild fails, so a half-built lib/binary mix can
     never be served. A second full build tree was rejected (doubles compile
     time for the same guarantee).
  5. **Aborted-stream token metering — KEPT AS IS.** Aborts are audited as
     `outcome=client_disconnect` with tokens null; an invented count would be
     worse than none.
  6. **`agents/logs/` retention — DONE, opt-in.** `AGENT_LOG_RETENTION_DAYS`
     (default 0 = forever): the daily logrotate timer removes transcripts past
     the cutoff that no ledger record still names.
  7. **The review report stays local** (`docs/reviews/FULL-REVIEW-2026-09-29.md`,
     untracked): most items are now fixed, but it carries exploit-level detail
     and this repo is public.
  8. **Max's own, unchanged:** `scratch/prune-2026-09-17.sh --go --sudo` and
     the docsync GLM-5.3 exclude — leave them.

## 📱 beast-chat + 🎨 beast-artifact — BOTH SHIPPED 2026-09-15

- **beast-artifact** shipped in **v1.3.0** (PR #61). Docs:
  [`BEAST_ARTIFACT.md`](BEAST_ARTIFACT.md), notes:
  [`RELEASE_NOTES_v1.3.0.md`](RELEASE_NOTES_v1.3.0.md).
- **beast-chat** shipped in **v1.4.0** (PR #62). Docs:
  [`BEAST_CHAT.md`](BEAST_CHAT.md), notes:
  [`RELEASE_NOTES_v1.4.0.md`](RELEASE_NOTES_v1.4.0.md). It was held as a draft
  PR until a campaign boundary because it changes `agents/runner.py`, one of
  the six files `evals/cache.py` hashes; merged 2026-09-15 with the GPU queue
  idle, so every row after it is one era. **Eval cache era is now
  `3b7c2adb8da7968d`** — rows measured before f7e81a5 must not be paired with
  rows measured after it.
- **STILL OPEN, narrowed 2026-12-25 — beast-chat push notifications** (Max
  2026-09-14: "not yet but place a TODO"). The alerts themselves ship:
  `OPENBEAST_CHAT_NOTIFY_URL` posts to any ntfy-compatible topic
  (`agents/chat_server.py`, docs/BEAST_CHAT.md). What is still missing is a
  bundled, self-hosted ntfy container on the tailnet that the stack starts,
  so no outside push service is needed. Plan Phase 5.
- **STILL OPEN — campaign verdict tables auto-publish as artifacts.** The CLI
  landed with v1.3.0 (`./scripts/artifact.sh publish`), so the verdict scripts
  can now publish their own tables with a stable id per verdict (a rerun
  becomes version 2 of the same URL instead of a new link). Not wired yet.

## ⏭ NEXT — decided 2026-09-17 night, RE-AUDITED 2026-09-29, SETTLED 2026-09-30

**Tier-3 verdict (FRESH rerun, 2026-09-30): SHIP — decisively.** Six clean
cells in the new era (`b5596c660b5ab819`, every cell `--no-cache`,
0 infrastructure rows). Treated model Qwen3.8-27B-Uncensored: pairs 14/0 and
12/2 → **pooled 26 rescues / 2 regressions, net +24, exact McNemar p < 0.0001**;
7 units rescued in both replicates. Tokens-to-fix down 4,681 (p = 0.064).
**Champion guard: CLEAN** — Qwen3.6-27B C0 23/30 → C1 28/30
(7/2, net +5, p = 0.18: no regression, not a significant gain). The per-model
gating rationale is gone: nothing measured says the pack hurts either model.
**Corrected 2026-09-30 (review A-campaign-1): NOT "0 timeouts".** Two rows hit
the 2400 s wall timeout (exit -1, tokens recorded as 0) and PASSED on files
already on disk before a 20-minute request hang (cause unverified):
P1a `65_miller_rabin_f` (a rescue) and C1 `27_brainfuck_interpreter_f`.
Dropping the rescue gives net +23, p = 5.6e-6, so **SHIP stands**. The zero-token
row had biased R2's prompt figure: −5,189/unit is really **−2,163** (median
+23,399, a per-unit total, not the pack's per-request overhead). The
pre-registered R4 parroting review is now done: no parroting, only idiom
adoption. `tier3_verdict.py` now keeps timeouts out of every token statistic,
lists them, and warns on cross-commit/engine pairs. Record:
[`scratch/tier3-verdict-fresh-20260930.txt`](../scratch/tier3-verdict-fresh-20260930.txt),
manifest `scratch/tier3_cells-fresh-20260929.txt`. Clause 2: last arm on this
suite. **Still in-sample** (the pack was written against these units' failures;
the held-out check in `LANG_AWARENESS_PLAN.md` §5 is unrun; read it with
`tier3_verdict.py --heldout`, never pooled into R1). **✅ WIRED INTO
PRODUCTION 2026-09-30 on Max's go, both models:** agents on zig tasks get the
exact measured pack as `--context-file` (`agents/lang/pack_context.py`,
`LANG_PACK_CONTEXT=auto|off`); not Open WebUI chats or opencode.

**Superseded — the 09-29 re-audit of the contaminated 09-17 run (kept for the record):**
*Tier-3 verdict: UNRESOLVED. The 09-17 "SHIP" does not survive clean rows.*
As registered it read net +13 (20/7, p = 0.019). Eleven treated-model rows
were banked while llama-server was dead ("Connection error." for the rest of
the unit, exit 0). Seven of those are P0a rows replayed from the 09-15 cache.
Dropping them leaves **net +10 (17/7), p = 0.064, NO-SHIP** under the
pre-registered rule. Direction and iterations-to-fix (−3.2, p = 0.008) hold.
The ship/no-ship line rides on one row: keeping 62_crt_f, which lost only 2
iterations, gives +11, p = 0.043. The effect is also **in-sample**: the pack
was written against failures on these same 30 zig units, and there is no
held-out set yet (`LANG_AWARENESS_PLAN.md` §5 has the proposed design).
**Champion guard: the "negative direction" was mostly an artifact.** 10 of
the 30 C1 rows died on fork/thread EAGAIN, the uid-wide RLIMIT_NPROC cap.
Clean, it reads 4 rescues vs 1 regression on 14 units: uninformative, not
negative. The per-model gating below had no real measurement behind it.
Record: `scratch/tier3-verdict-reaudit-2026-09-29.txt` (+ the journal). The
74 contaminated cache entries (all eras) were moved to
`evals/cache-quarantine-2026-09-29/`; `MANIFEST.txt` there lists each file
and why.

**Greedy is not near-zero churn here.** At `--jobs 4` against the `-np 6`
server, the same-config Tier-3 replicates flipped ~30% of zig units. Size
any future arm on that, or measure single-slot
(`scratch/greedy_floor.sh --single-slot`, ~20 h).

**beast-assist and beast-lang both stay — they are not redundant.** Assist is
the reactive sensor (compiler verdict after a write; small measured effect,
zero regressions). The pack is proactive (facts before the write) and is the
leading arm, though not a proven one. Escalation (#90) is the bridge and
needs both. The one genuine overlap is assist's hand-curated
`_ZIG_FIX_HINTS` table in `agents/tools.py`, which the generated escalation
index supersedes. Retire it after #90's A/B.

In order, each on Max's go:

1. **Land the two contamination fixes**: the RLIMIT_NPROC cap
   (tools-mcp-security-1) and connection errors not banked as model
   verdicts (eval-harness-1). Both roll the eval era.
2. **Rerun Tier-3 fresh in the new era**: `FRESH=1 bash
   scratch/tier3_zig_ab.sh`, all six cells `--no-cache`, ~7 GPU-h. Add
   the held-out zig set as `EXTRA_UNITS` if it is authored by then
   (+~1.5 h). Patching the 29 contaminated unit-runs into the 09-17 cells
   would mix eras, so don't.
3. ✅ **DONE 2026-09-30** — the rerun shipped and the pack is wired into
   production for agents on zig tasks, both models (`LANG_PACK_CONTEXT`,
   `agents/lang/pack_context.py`; no per-model gate — nothing measured says it
   hurts either). Original plan: wire the pack into production, gated per
   model, via the `LANG_PACKS` allow list. Decide the champion from its own
   clean cells, not from the 09-17 guard. `start.sh` / `configure-webui.sh`
   wiring touches no era-hashed file; live-check it on `beastup`.
4. **Greedy floor**: not needed for the default regime (the Tier-3
   replicates measured it: ~30%). Run `greedy_floor.sh --single-slot` only
   if single-slot low churn is worth ~20 GPU-h, and **with the stack
   DOWN**: it refuses (exit 3) when anything already serves :8080, and
   aborts unless its own server reports `total_slots == 1`. Both runs are
   now `--no-cache`. The IQ2 pair (stage F, `master4`) is still pending.
   The row guard now flags harness deaths, EAGAIN, API-error fails matched
   in the agent logs, live zero-token fails with a normal exit (the shape
   of a unit run against a dead server), and every run_eval infra reason
   (`setup_failed`, `server_unhealthy`, `skipped_cache_miss`, `low_disk`,
   `server_error`, `env_error`) or nonzero per-row `api_errors` count.
   `e32_cap_verdict.py` refuses a p-value when a row is incomplete and
   exits 1 on a refused verdict or an INVALID row.
5. **Merge draft #90** at that boundary, run the P4 zig mini-A/B
   (`BEAST_LANG_PLAN.md` §10), then retire `_ZIG_FIX_HINTS` if the index
   wins.
6. Max's own: `scratch/prune-2026-09-17.sh --go --sudo`.

## 🧭 FABLE REVIEW 2026-09-17 — what a fresh read found after the 152-agent pass

Max's order: review beast-chat, beast-artifact and everything else merged on
2026-09-15 for anything that could cost an OpenBeast user uptime; fix it; then
a light adversarial pass over the fixes. Method that mattered: **run the thing
the way a user does** (a real browser, a real SIGTERM, a real systemd unit) —
the two worst artifact bugs were invisible to every header-level test.

**Would have bitten a user (all fixed, each with a test that fails on the old code):**
- **beast-artifact: no supporting file ever loaded in a browser.** `--file
  app.js/style.css/chart.png` — all blocked (CSP had no `'self'`; the
  sandboxed page's opaque origin makes its own files cross-site, which
  `CORP: same-origin` refuses). Fixed with a capability path
  (`/raw/<id>/v/<n>/~<hmac>/`); verified in headless Chromium.
- **beast-artifact: every URL the model handed out was dead** —
  `https://<OS hostname>:8446`, while the tailnet name (and the certificate) is
  a different, independently chosen name. Now detected from `tailscale serve`.
- **Watchdog could shoot a loading model.** `healthcheck.sh --restart` read
  llama-server's `503 Loading model` as DOWN and killed it — by the BARE name
  `llama-server`, which also reaps campaigns. `start.sh` then tears the whole
  stack down. Now: loading ≠ down, recorded-pid/path-anchored kills only, and
  both the watchdog and `stop.sh` respect a held GPU lease.
- **`fetch-weight.sh` could destroy a weight you already had**: a renamed
  remote was downloaded over the same-named local file of ANOTHER registry row
  (the MTP / non-MTP pairs collide), then moved away. Now staged.
- **Stale pidfiles killed strangers** (`stop.sh`, the watchdog): `.run/`
  survives a reboot, pids do not. Identity-checked now (`scripts/lib/proc.sh`).
- **beast-chat ignored SIGTERM while a phone was attached**; a second start
  clobbered the live server's token; console-started jobs lived in the stack's
  systemd unit (died on any `./stop.sh`, shared llama-server's memory cap);
  `job.sh stop` printed "stopped" over a ledger that said `lost`;
  `sessions.prune()` had no caller.
- **Every `/agents` Dependabot PR was permanently red** (the lock is not
  regenerated) and a merged bump made bootstrap install the OLD versions under
  a green check. `dependabot-relock.yml` + a stale-lock gate in bootstrap. #85
  and #86 need `@dependabot rebase` once this lands — deliberately NOT merged
  mid-campaign (openai is the eval client).
- Also: bootstrap fell back to unpinned on a genuine HASH MISMATCH;
  `bundle.sh --key ""` downgraded to unsigned; bundle installs skipped
  truncated weights and died silently on `--no-source` bundles;
  `OFFLINE="true" # comment` failed open; `gpu-lease.sh run` swallowed SIGTERM.
- **beast-lang** (not on a live path yet, fixed before it is wired): the
  escalation matcher attached the WRONG card to common errors under a
  "confirmed" header; compile timeouts orphaned `cc1plus`; the Go driver's
  "offline" flag enabled network resolution and mutated `os.environ`;
  `acquire` exited 0 with every download failed.

**The adversarial pass over the fixes (5 reviewers, default-to-refuted) earned
its keep — it caught regressions in the fixes themselves:** my
`gpu-lease.sh` unlock (`exec 9>&- 2>/dev/null`, no command) sent the whole
campaign's stderr to /dev/null for good, and backgrounding the command made
Ctrl-C stop the wrapper while the campaign ran on; `stop.sh`'s new lease guard
stranded the stack's own recorded llama-server; "Loading model" had no time
bound; console jobs that left the stack's unit also left its memory cap (now
capped per scope, `OPENBEAST_CHAT_JOB_MEM_PCT`); a job stopped after a server
restart was filed `lost`; the automatic prune deleted `job.sh` logs; the
tailscale regex took a proxy TARGET for the mount; `BIND_HOST=*` turned Host
pinning off; `bundle.sh` matched services by line index against a stale
backup. In beast-lang round 2: the matcher still gave 9/9 wrong cards on real
zig diagnostics, `import unittest.__main__` EXECUTED code in the verifier, and
a `use … as` alias walked around the Rust include/env refusals. The capability
path itself held up in real Chromium against both a hostile page and a
malicious artifact. Several of my own new tests leaked `sleep 300` orphans,
read the real GPU, or self-matched `pkill -f` — fixed, and the lessons are in
memory.

**Era:** none of the six eval-hashed files moved — still `3b7c2adb8da7968d`,
asserted by `scratch/campaign_master3.sh` before it spends a GPU-minute.

**Left open on purpose:** `healthcheck.sh`'s core probes still assume
`localhost` for llama/tool-server under a non-loopback `BIND_HOST`
(pre-existing); bootstrap step 4 still downloads the DEFAULT weight straight
into `WEIGHTS_DIR` (safe while its remote name equals its local name).

## 🔍 REVIEW FINDINGS — TRIAGED 2026-09-15 (Max: "address tonight, ASAP")

The v1.4.0 review's lower-severity tail, put through a second pass: 13
agents, one per file, each judging every claim for its file against the real
code, default-to-refuted, told up front that 7 of the first 14 verified
findings had been refuted.

**55 judged → 32 REAL · 17 REFUTED · 6 already fixed earlier today.**
**12 of the REAL ones carry a suggested fix the adjudicator REJECTED**, in
several cases because it would have failed OPEN. Full text, with each
adjudicator's reasoning and the corrected minimal fix:
`docs/reviews/REVIEW-v140-TRIAGE-2026-09-15.md`.

**STATUS 2026-09-15 night: 31 of 32 CLOSED.** The only one left is [42], and
it is left on purpose — see below. Landed as three PRs, every fix
mutation-checked (revert it individually, a *named* test must fail):

| PR | what |
|---|---|
| #64 | the first 7, plus [2] [10] [16] [24] [34] [36] [41] |
| #75 | the artifact tail: [4] [5] [6] [11] [12] [14] [15] [18] [20] [21] [23] [26] [28] [29] [30] [32] |
| #76 | the chat tail: [17] [35] [43] [46] [48] [50] [51] [54] |

Two things the review did not ask for but the work surfaced, both fixed:

* **the ruff CI job globbed `agents/*.py`** — the top level only, so every
  package under it had never been linted: `agents/lang/` (all of beast-lang),
  `agents/packs/`, `evals/scripts/`, `scripts/lib/`. Four unused imports had
  accumulated there unseen. Now recursive.
* **`start.sh`'s chat branch had [17]'s defect too.** The review named the
  artifact branch. Fixing one of two identical holes is not fixing it.

And one near-miss worth remembering: `evals/scripts/patch_zig_tasks.py` has no
`--help`, so *probing* it ran it, and it rewrites all 13 eval task fixtures
unconditionally — six measurement inputs dirtied mid-campaign. Reverted
immediately, era verified unmoved at `3b7c2adb8da7968d`, nothing measured
against them. It now defaults to a dry run and needs `--apply`.

### medium — 6

- [x] `agents/chat_server.py` [34] — POST /api/chat/sessions/{id}/send accepts a message for a `job` session, writes it to .run/sessions/<id>/inbox.jsonl (creating the inbox), and answers 200 "queued — lands at the next turn" — but only agents/runner.py:705 ever reads an inbox, so the message is silently discarded. The console's composer is enabled for…
- [x] `agents/chat_server.py` [41] — Duplicate of index 34: POST /send has no `kind` gate, so a message to a job session is appended to an inbox no process reads and acknowledged as "queued — lands at the next turn"; the console composer is enabled for jobs as well.
- [ ] **`agents/chat_server.py` [42] — LEFT OPEN ON PURPOSE, needs Max's call.** The adjudicator's analysis is in the triage doc; every candidate fix is a design decision (who supervises an API-spawned job — a systemd user unit per job, a single supervisor process, or job.sh's own supervisor reused), not a patch. Nothing here is a one-liner, and picking wrong costs more than waiting. Original finding: Jobs started through POST /api/chat/sessions have no on-box supervisor — only chat_server's own reaper thread — so a restart of chat_server (routine: healthcheck.sh --restart, driven every 5 min by openbeast-watchdog.timer) permanently orphans them: a clean exit is later filed `lost`, and a /stop already in its SIGT…
- [x] `agents/artifact_server.py` [2] — On a rig with no operator allowlist, `resolve_principal`'s header-only branch (line 816-817) accepts the documented constant "local" as a viewer identity, so any caller that can reach loopback and set headers reads every private artifact owned by the rig. Not reachable from the tailnet (the proxy sets these headers)…
- [x] `docs/BEAST_CHAT.md` [35] ⚠ **finder's fix is wrong** — docs/BEAST_CHAT.md:47-51 wrongly lists the MCP `start_agent` tool among the entry points that are NOT ledger sessions. `start_agent` always passes `--session-id <agent_id>`, and `--session-id` implies `--steer` (runner.py:567, 952), so every agent the local model spawns through the tool server IS a ledger session, o…
- [x] `scripts/doctor.sh` [36] — doctor.sh's beast-chat row probes /api/chat/health unauthenticated, so the server's ungated branch returns only {"status":"ok"}; the reads/running greps always yield empty and the row prints 'reads=?, ? running session(s)' on every rig. The no-operator-allowlist warning at doctor.sh:280 is therefore unreachable, and…

### low — 19

- [x] `agents/artifact_server.py` [4] — api_patch's response block (lines 1209-1212) indexes raw `meta["id"]` and passes it to `artifact_url` outside the ArtifactError guard, so a meta.json missing or mistyping `id` turns an already-committed PATCH into a 500. Same defect as claim 15 — one fix closes both. The `meta is None` variant is a genuine but very …
- [x] `agents/artifact_server.py` [10] ⚠ **finder's fix is wrong** — The unvalidated value only matters where it becomes an OWNER (line 813 → ContextVar → default_owner()), not where it is an allowlist member. Fix the owner derivation, not `_operators()`: filtering `_operators()` itself is harmful, because a config whose entries are all invalid would collapse the list to [] and flip …
- [x] `agents/artifact_server.py` [12] ⚠ **finder's fix is wrong** — The "no network / cannot call home" guarantee in the docs and in the model's tool description overstates the policy: navigation-based exfiltration is not closed by CSP or by the sandbox. Do NOT take the finder's fix of removing allow-popups: it does not close the hole (self-navigation from a directly-opened /raw pag…
- [x] `agents/artifact_server.py` [14] — Confirmed. artifact.py:747 only repairs `versions` when it is not a list (`if not isinstance(meta.get("versions"), list): meta["versions"] = []`) — a list CONTAINING junk entries is preserved verbatim, and `_read_meta` returns any JSON object unchecked. So a republish into such a record commits (version dir written,…
- [x] `agents/artifact_server.py` [15] — Duplicate of claim 4: one guard + `_meta_id()` at the api_patch response block fixes both. Adding PATCH/DELETE to the CORRUPTIONS route sweep is a reasonable test addition, but DELETE itself is clean — api_delete returns the caller's own `artifact_id`, never meta's.
- [x] `agents/artifact_server.py` [16] ⚠ **finder's fix is wrong** — Real, and one fix at the server's owner derivation closes claims 10, 16 and 24. Reject BOTH halves of this claim's suggested fix: (1) filtering `_operators()` can empty the list and silently flip the server out of allowlist mode into unchecked-identity mode (line 811 `if operators:`) — a fail-open; (2) making `set_o…
- [x] `agents/artifact_server.py` [24] ⚠ **finder's fix is wrong** — Duplicate of claims 10 and 16 — one edit at the owner derivation fixes all three. Do not filter `_operators()` itself: an all-invalid allowlist would then be indistinguishable from no allowlist and the read gate would fail open.
- [x] `agents/artifact.py` [5] — Two published paths where one is a `/`-prefix of the other (`"a"` + `"a/b"`) make os.makedirs raise FileExistsError out of publish(), which api_publish does not catch — the caller gets a 500 instead of the documented ArtifactError/400. The leftover empty `<root>/<id>` directory is a general consequence of any failur…
- [x] `agents/artifact.py` [6] — `os.makedirs(..., mode=0o700)` applies the mode only to the leaf, so `<root>/<id>`, `vN/files` and intermediate `files/` subdirectories are created 0777 & ~umask (0755 typically) — the "0700 all the way down" claim in the header and docs is false. It is defense-in-depth only on a shipped rig: `<root>` is 0700 when t…
- [x] `agents/artifact.py` [32] — remove() lets _read_meta's ArtifactError escape, so an artifact whose meta.json will not parse cannot be deleted through any API (400), while every read path already treats it as absent — the record becomes invisible, unservable and unremovable except by rm -rf in the store. Note _write_meta's atomic rewrite makes a…
- [x] `docs/BEAST_ARTIFACT.md` [20] — docs/BEAST_ARTIFACT.md:356 (Verification) prints a CSP check that can never succeed: the curl sends no locality token and no `Tailscale-User-Login`, so the gate middleware refuses it as `anonymous` with a flat 404 that carries no `Content-Security-Policy`. The grep silently finds nothing on a perfectly healthy serve…
- [x] `agents/sessions.py` [48] ⚠ **finder's fix is wrong** — append_op (agents/sessions.py:622) neither checks os.write's return value nor propagates its failure: on a full disk a /send op is dropped while the API answers {'queued': true, 'detail': 'queued — lands at the next turn'}, and in the short-write case the newline-less remnant also swallows the NEXT op, because read_…
- [x] `agents/sessions.py` [54] — The pid-identity proof compares only pid + starttime-in-ticks-since-boot, and no boot identity is recorded, so across a reboot the comparison is meaningless in principle — the documented reboot guarantee (docs/BEAST_CHAT.md:418) is unbacked. In practice a collision needs pid AND the same 10 ms tick offset from boot,…
- [x] `docs/BEAST_CHAT.md` [50] ⚠ **finder's fix is wrong** — docs/BEAST_CHAT.md overstates the auth gate in three places: line 80 ('Health is the one route an unidentified caller may have'), lines 261-262 ('refused on every route — 404 ... /api/chat/health is the single exception'), and the troubleshooting heading at 448-451 ('404 on every route, including the console page ..…
- [x] `agents/chat_ui/console.html` [46] ⚠ **finder's fix is wrong** — The `lost` handler (console.html:665) resets the view but not the resume bookkeeping. Because `lost` frames deliberately carry no `id:`, `m.lastEventId` is still the pre-reset offset, and the monotonic guard at console.html:652 then rejects every id from the replayed-from-zero transcript, freezing `S.offset` and `lo…
- [x] `agents/chat_ui/console.html` [51] ⚠ **finder's fix is wrong** — `EventSource` cannot carry `X-OpenBeast-Device-Key`, so in any deployment where the browser's only credential is a saved device key — a loopback browser on the rig (the case console.html:410-413 explicitly contemplates), or a tailnet login excluded by `CHAT_OPERATORS` — the session list and detail load over fetch wh…
- [x] `agents/mcp_server.py` [28] — list_artifacts lacks the _artifact_enabled() guard that publish_artifact was given, so on a rig where BEAST_ARTIFACT is off but the store still holds pages from an earlier enabled era, the tool hands the model titles and :8446 URLs for a viewer that is not running — the model then answers with a link that connection…
- [x] `start.sh` [17] ⚠ **finder's fix is wrong** — In the orphaned-stack state only (supervisor SIGKILLed, so its EXIT trap never reaped the children), a fresh ./start.sh passes the supervisor guard and overwrites .run/artifact.pid at line 606 with a child that cannot bind :3004, then deletes the pidfile at line 626 — erasing the still-live server's recorded pid. st…
- [x] `tests/test_artifact_server.py` [11] — tests/test_artifact_server.py:189 asserts the shell CSP equals the very constant that produced the header, so the shell/gallery policy's CONTENT is unpinned — unlike the /raw/ policy, which the same file duplicates as EXPECTED_RAW_CSP precisely so it cannot agree with itself. The assertion is not vacuous (it still p…

### trivial — 7

- [x] `agents/chat_server.py` [43] ⚠ **finder's fix is wrong** — For jobs spawned by this server, a death by an unsolicited signal (OOM kill, outside kill -9) is filed `stopped` rather than `failed`/`lost`, which conflicts with the documented meaning of `stopped` and with job.sh's own mapping of the same event to `failed`. The record's summary ("killed by SIGKILL" vs the escalati…
- [x] `agents/artifact.py` [18] ⚠ **finder's fix is wrong** — remove() takes the per-id lock before checking that the artifact exists, so a DELETE of a nonexistent id permanently adds a `_ID_LOCKS` entry and creates a zero-byte `.locks/<id>.lock`. Unbounded in principle, but reachable only by the locality-token (local shell) principal — housekeeping, not an attack surface; the…
- [x] `agents/artifact.py` [23] — _SEG_RE's `$` admits a single trailing newline per segment, so a published path may carry one raw \n (`dir\n/app.js`), defeating the "no control characters" comment at line 117. Consequence is operator-facing confusion only: the id, the JSONL log and the audit row are all JSON-escaped, so nothing is injected or corr…
- [x] `agents/artifact.py` [26] — read_file() strips surrounding whitespace before its index.html comparison while raw_file's own test strips only slashes, so `/raw/<id>/v/<n>/%20index.html` returns the stored page unwrapped (no doctype/viewport, quirks mode). Read authorization and CSP are unaffected; the theme-parameter loss the finder attributes …
- [x] `docs/BEAST_ARTIFACT.md` [21] — docs/BEAST_ARTIFACT.md:125 documents `artifact.sh list [--limit N]`; no such flag exists (scripts/artifact.sh:539-543 accepts only `--json` and dies with exit 2 on anything else). Secondary and non-defective: because `list` sends no limit, it shows the 25 newest (api_list's default) where the gallery shows up to 200.
- [x] `docs/BEAST_ARTIFACT.md` [29] — docs/BEAST_ARTIFACT.md:159-160 documents a `files=""` argument that `publish_artifact` does not have (agents/mcp_server.py:1418-1420); supporting files are CLI-only (`--file published=source`). Line 125 additionally documents `list [--limit N]`, which scripts/artifact.sh rejects with exit 2. Both mislead a human rea…
- [x] `docs/BEAST_ARTIFACT.md` [30] — docs/BEAST_ARTIFACT.md:375 names the lock timeout `ARTIFACT_LOCK_TIMEOUT`, a name no code reads. The real control is the environment variable `OPENBEAST_ARTIFACT_LOCK_TIMEOUT` (agents/artifact.py:159), default 10s, and it is NOT an openbeast.conf key — conf.sh greps specific keys and never maps this one, so it must …

## 🔌 CLOSED-NETWORK / AIR-GAP READINESS — reviewed 2026-09-15

Max: "We may have situations where we are only allowed to run openbeast in a
closed network." 40-agent repo-wide review (8 subsystem scouts + 32 skeptical
feature rankers): **114 breaks — 14 fail-to-boot, 60 feature-broken, 36
degraded** — and 12 features kept of 32 ranked. Full text, with per-finding
failure modes and each ranker's reasoning:
`docs/reviews/AIRGAP-REVIEW-2026-09-15.md`.

**The verdict in one line: an already-installed rig SERVES fine offline. What
is broken is installing, updating, rebuilding, and telling the truth about it.**

### Two bugs that bite ON the network too — BOTH FIXED 2026-09-15

- [x] **llama.cpp pinning: REJECTED by Max** — *"No, I don't want to pin
      llama.cpp. I always want to use the latest."* Legitimate: this repo has
      repeatedly needed a fresh llama.cpp for a new model architecture, and the
      pin would fight that every time. **But it makes provenance the only
      thing preserving reproducibility, and provenance was broken.** The
      version parser knew one upstream format (`version: 8893 (6217b4958)`)
      and llama.cpp now prints `version: 0.4.0-dev (build 10865, commit
      d4389a4dd)`, so `build` and `commit` were absent from **every row** —
      silently, because the parse failure was a quiet `if m:`. What rows *did*
      carry is `source_head`, the source TREE's HEAD, which is **not** what the
      binary was built from: on this rig the tree is `8e126574` while the
      running binary is build 10865 / `d4389a4dd`. So the field naming what
      produced a measurement was empty and the populated one named something
      else. Fixed: both formats parse, an unknown third is recorded as
      `version_raw` + `version_parse: UNRECOGNISED` instead of vanishing, and
      the parse is now a pure `parse_engine_version()` with tests
      (`tests/test_engine_provenance.py`). No pin.
- [x] **`scripts/serve-bootstrap.sh:15` needed a weight nothing acquires.**
      Verified: the file is registry-pinned (`weights.registry:30`),
      conf-exposed, documented — and no code path downloaded it, so
      `FAST_BOOT=true` on a fresh install died at `start.sh` with *"bootstrap
      model failed to load"*, a message pointing at llama-server rather than at
      a file nobody fetched. It could never bite this rig (the 0.6B has been on
      disk since 2026-07-08), which is exactly why it survived. Fixed two ways:
      **fast boot now DEGRADES** to a normal boot with a message naming the
      fix — an optimisation must never fail a boot — and **`scripts/fetch-weight.sh`
      now exists** so any of the ~20 registry weights can be fetched by name,
      verified against its pin, with a corrupt download deleted rather than
      left on disk, and a clear sideload procedure when there is no route.
      Both paths covered in `tests/test_scripts.sh`.

### The four top-tier features

- [x] **`OFFLINE=true` conf key + egress kill switch** (airgap 9) — DONE
      2026-09-15. Nothing could be told "there is no internet". **History:**
      `update.sh`'s half is fixed — it keeps git's stderr, bounds the wait with
      `http.lowSpeedLimit/Time` (a multi-minute hang becomes ~15 s), and tells
      *"cannot reach the remote"* apart from *"your worktree is dirty"* instead
      of swallowing the first error, burning a second connect timeout, and
      blaming local changes. **Also done 2026-09-15: the `pip -U` guard** — the one
      true hard blocker. bootstrap now checks satisfaction locally via
      `importlib.metadata` (zero network), skips the install entirely when
      every pin is present, and on failure prints the pre-staged-wheelhouse
      recipe. Upgrades were not lost: `update.sh --python` already owns them,
      which is the right place — bootstrap's job is to make the box work.
      **DONE 2026-09-15 — the conf key now exists and ties it together.**
      `OFFLINE` (env `OPENBEAST_OFFLINE`), resolved in `scripts/lib/conf.sh`
      with the `ob_offline` predicate so there is one answer to "are we
      offline" in one place. Presence-not-truthiness, per the LANG_PACKS
      precedent: only `true|yes|1|on` count, so a typo cannot silently enable
      a mode that refuses installs.
      * `bootstrap.sh` — skips the reachability probe (proved by a stub curl
        that records every call: **zero** probe invocations offline, and the
        same test asserts the probe DOES run when the key is off, or it would
        prove nothing); refuses each of the four fetches BY NAME with the
        recipe to stage it; installs python from a wheelhouse
        (`./wheels`, `./wheelhouse`, `$OPENBEAST_WHEELHOUSE`) via the
        hash-verified `pydeps.sh install --from`.
      * `update.sh` — rebuilds llama.cpp as checked out instead of pulling
        (which is the useful work offline); `--check` reports the local rev
        rather than burning a connect timeout to print "? commits behind";
        skips the pip and registry-digest stages, both of which are index
        queries, and says what IS reinstallable offline.
      * `start.sh` — `docker compose up --pull never`, plus the digest trap
        spelled out in the failure message.
      * `doctor.sh` — reports the mode (it changes what other rows MEAN: a
        cert-expiry warning is not actionable on a box that can never reach
        the coordination server) and checks offline SELF-SUFFICIENCY, which is
        the difference between "serves offline" (every installed rig does) and
        "can be maintained offline".
      * **`-DLLAMA_USE_PREBUILT_UI=OFF` — resolved without needing a
        decision.** It is applied *only* when `OFFLINE=true`, where that fetch
        cannot succeed by construction (~11 min stall, then failure). The
        default build is untouched and still follows upstream, which is what
        Max asked for. A test asserts the flag is gated and not unconditional.
      Also corrected the framing: a box **told** it is offline is not a box
      whose network is "unreachable", and reporting the second to an operator
      who configured the first reads as a fault report about their own
      decision. The two summaries are now distinct, and the unreachable one
      points at this key.
- [x] **Offline bundle — build connected, install from USB** — DONE
      2026-09-15. `scripts/bundle.sh build|show|verify|install`. All four
      fetches covered: llama.cpp source (`git archive`, so the commit is
      recorded and `build/` is excluded), the hash-pinned wheel closure, the
      container images, and optionally the weight.
      **The digest trap is SOLVED, not worked around.** `docker save`/`load`
      does not carry a registry manifest digest — a loaded image has no
      RepoDigest at all — so a digest-pinned compose reference can never be
      satisfied from a tarball. But an image's **ID is itself a content
      digest**, it DOES survive save/load, and `docker compose` accepts
      `image: sha256:<id>` and resolves it locally with no pull. All three
      measured on this box, not assumed: built a `FROM scratch` probe image,
      recorded its ID, `docker rmi`, `docker load`, and the ID resolved; and a
      compose file referencing an ID validated and created a container with
      `--pull never`. So install loads, verifies the loaded image against the
      recorded ID, and rewrites the reference to that ID — keeping content
      addressing, involving no registry, and leaving
      `docker-compose.yml.pre-bundle` so the rewrite is reversible when the
      box gets a network back.
      **Nothing is trusted because it arrived.** MANIFEST.json records every
      file's sha256; `verify` re-hashes before anything is used and also
      reports files that are present but UNRECORDED (what a tampered or
      half-rebuilt bundle looks like); `install` refuses on any mismatch.
      Tested against four states: clean, one flipped byte, an extra file, a
      deleted file.
      **Two scope decisions, made rather than parked:** weights are opt-in
      (`--with-weights`), because a 20 GB copy is a different operation from a
      60 MB one and most transfers rebuild a box that already has its weight —
      and the manifest RECORDS that they were skipped rather than letting a
      reader discover it at install time; and install cross-checks the
      bundle's lock against this checkout's, refusing a bundle built from a
      different commit, because every individual hash would still verify and
      the wrong closure would land silently. Supersedes the
      existing "Air-gapped bundle (M/L)" line below, which is the getting-bits-
      IN half and is unusable until the OFFLINE key exists.
- [x] **`openbeast-bundle` — a signed offline install/update artifact** — DONE
      2026-09-15. `bundle.sh sign|verify --key`, detached `ssh-keygen -Y`
      signatures over MANIFEST.json.
      **Why it is a separate thing from the hashes:** hashes are integrity, a
      signature is authenticity. Demonstrated by carrying out the attack —
      swap a wheel for `MALICIOUS PAYLOAD`, rebuild the manifest around it,
      and hash verification reports **45/45 files verified, 0 problems**. Only
      `--key` catches it.
      `ssh-keygen -Y` because it uses keys an operator already has, needs no
      CA, and the allowed-signers file is the format ssh and git already use.
      **No key material in the repo** — the operator supplies both halves, and
      a test asserts none is ever committed. Signatures are namespaced
      (`openbeast-bundle`), so an unrelated ssh signature cannot be replayed
      as a bundle signature.
      Six states tested: good signature; no `--key` (integrity only, said out
      loud); `--key` + tampered manifest (refused); `--key` + unknown signer
      (refused, "No principal matched"); `--key` + unsigned bundle (refused —
      asking for authenticity makes a missing signature a failure, not a
      shrug); and the signature being present without breaking the
      unrecorded-file scan.
      **Which components have a SECOND line of defence, measured not assumed:**
      wheels and weights have two, because `agents/requirements.lock` and
      `scripts/weights.registry` live in the REPO and an attacker rewriting
      the manifest cannot rewrite them — the swapped wheel was caught a second
      time by pydeps, "is in no lock entry". images and source have one: the
      recorded image ID and the llama.cpp commit are both manifest-resident,
      so the signature is what protects them. That is the argument for the
      signature, not an argument against it for the others.
- [ ] **Local PKI for the published surfaces** (airgap 8, feasibility 6).
      **First step done 2026-09-15:** `doctor.sh` now reads the served
      certificate's expiry off the LIVE port (openssl, no root needed, and it
      checks what a client actually gets), and distinguishes already-expired
      from expiring-soon with the reason — renewal goes through tailscale's
      coordination server, so on a closed network a cached cert simply runs
      out. Currently 80 days on this rig. ⚠ THE PKI SHAPE IS MAX'S CALL
      (self-signed CA / headscale / warn-only).
      HTTPS on 443/8443/8444/8445/8446 is Let's Encrypt via Tailscale's
      coordination server: a cached cert just **expires** (90 days, renewal
      impossible offline) and nothing notices — zero occurrences of
      `tailscale cert` and no expiry check in `doctor.sh`. First step is cheap:
      an expiry check in the doctor.

### The cheap, high-value ones

- [ ] **Truthful search: unavailable is not empty** (hours).
      `agents/tools.py:1553` collapses "the network is gone" into "the web has
      nothing" — and SearXNG already hands us `unresponsive_engines` and
      `number_of_results` in the same response, which we throw away. A silent
      empty answer the agent treats as fact is the worst failure mode in the
      whole review.
- [x] **`bootstrap.sh --preflight` lies. FIXED 2026-09-15.** Eleven probes,
      not one touched the network (`curl` was checked for *presence* and never
      used), so it printed *"Environment looks ready"* on a machine that dies
      ~2 s later at the git clone. Now probes github/pypi/huggingface with
      bounded timeouts, names which are unreachable AND what that costs, and
      the verdict says *"Local environment is ready, but the network is not
      reachable"* instead of claiming readiness. A warning, not a failure — an
      already-provisioned box rebuilds and serves offline just fine.
- [ ] **`FETCH_ALLOW_HOSTS`** (hours) — an exact `host:port` allowlist so the
      model's `fetch` can reach a closed-network doc mirror on 10.x or a
      `kiwix-serve` on loopback. Today `agents/tools.py:1324-1330` refuses every
      private address and the only escape hatch is the tailnet CGNAT range.
      Put the check in the single choke point `_resolve_vetted`, not both
      callers.
- [x] **Hash-pinned lockfile + wheelhouse** — DONE 2026-09-15, PR pending.
      `agents/requirements.lock` pins the whole **43-package** closure by
      sha256 (`requirements.txt` pins 6 direct versions and no content), and
      `scripts/pydeps.sh` owns it: `lock` regenerates, `verify` is the offline
      check, `check` re-resolves to catch staleness, `wheelhouse` fills a
      directory with hash-verified artifacts, `audit` re-verifies one that
      travelled, `install --from` installs with `--require-hashes --no-index`.
      `docs/SOC2_READINESS.md` CC9.2 claimed this already — it was
      **aspirational**, and now is not; the doc says so.
      Measured, not asserted:
      * the closed-network path works end to end — 43 packages installed into
        a clean venv from a local directory, with `PIP_INDEX_URL` pointed at a
        dead port to prove no index was contacted, and all four servers
        (`chat_server`, `artifact_server`, `sessions`, `artifact`) import
        against it.
      * cross-platform, which is why the lock lists **every file** of each
        release rather than one box's wheel: linux x86_64 on python 3.12 AND
        3.14 ✓, macOS arm64 ✓. macOS **x86_64** cannot be covered by wheels
        alone (`cffi 2.1.1` publishes none) — pip must build it from the sdist
        the lock also pins, which needs a compiler. Stated in the script
        header so nobody debugs it twice.
      * tampering is caught at both ends: one flipped byte in a wheel, or one
        extra file, and `audit` names it and `install` refuses.
      Bootstrap installs from the lock and, since 2026-10-09, STOPS when the
      closure cannot be satisfied on that python (or the lock is stale or
      missing). `OPENBEAST_PIP_STRICT=0` is the opt-out that falls back,
      loudly, to `requirements.txt`; a hash mismatch is fatal either way.
      (Originally the fallback was the default and `=1` made it fatal.)
- [ ] **`agents/runner.py:560` routes loopback through the proxy.** No
      `http_client=httpx.Client(trust_env=False)`, so an exported `HTTP_PROXY`
      — the most common closed-network configuration — sends the agent's own
      `http://localhost:8080/v1` calls into a dead proxy and every turn fails
      at the transport layer. **`runner.py` is cache-era-hashed: this one waits
      for the Tier-3 A/B's five remaining cells.**

## 🛟 Long GPU work must survive a desktop-layer failure (2026-09-15)

Learned expensively. Waybar leaked to 32.1 GB, segfaulted in
`libwayland-client`, and `systemd-coredump` allocated another 31.8 GB dumping
it. The screen went black 19 hours into a paired capability campaign. The
campaign itself was fine — it was headless under `nohup` and the kernel kept
logging normally for 12 more minutes — but from the seat it looked dead, the
box was power-cycled, and the queue died with it. Upstream:
[Alexays/Waybar#5186](https://github.com/Alexays/Waybar/issues/5186) (the leak,
with our measurements) and [omarchy#11986](https://github.com/omacom/omarchy/issues/11986)
(no bound, no restart, no recovery path).

Rules that follow, now applied to every campaign script:

1. **A black screen is not a dead machine.** Check from another device on the
   tailnet (`ssh`, or beast-chat on a phone — this is exactly what v1.4.0 is
   for) before touching the power button. `omarchy restart waybar` from a TTY
   or over ssh brings the desktop back without disturbing the GPU.
2. **Campaign logs never live in `/tmp`.** They go to
   `scratch/logs/campaign/`. The power-off erased both capability rows' serve
   logs, which made the CUDA-error axis of a 19-hour measurement unauditable
   after the fact — the row survived only because the chain log had banked the
   counts at row exit.
3. **A row stamps its own validity at row exit**, not at verdict time
   (`scratch/row_validity.py`), while the serve log still exists and an
   operator can still act on it.
4. **Register long jobs with `./scripts/job.sh run`** so they are watchable and
   stoppable from a phone, with a process group that a stop actually reaches.

## 🛠️ TOOLS SOTA REVIEW (docs/reviews/TOOLS_SOTA_REVIEW-2026-09-10.md) — Top-10 status

Shipped: #1-#5, #7 (PR #52 hardening bundle); #6 schema teaching, #8 runner
context compaction, #9 edit_file teach-on-failure + post-edit window, #10
`update_plan` (harness agentics bundle, 2026-09-11 — new harness era, cache
hash bumps by design; `read_file` offset is now 1-based). Still open from
the review's per-tool sections, in rough impact order: task_done `status`
enum (success/partial/blocked) + the dangling tool_call_id on mid-batch
return; web_search HTTPError-vs-"not running" misdiagnosis; write_file
create-vs-clobber report + atomic write; edit_file encoding symmetry
(surrogateescape) and a batched `edits` form; list_files default ignore set
+ directories + relative paths; fetch link preservation / `save_to` /
happy-eyeballs; bash timeout clamp; diagnostics footer honesty and the
rustc-in-Cargo false errors. New-tool candidates (repo map, python_exec,
run_tests, background exec, LSP pair, MCP client) each need a v5-suite
eval win before joining the registry (tool-selection accuracy at 27B
degrades with registry size).

## 🌙 24/7 BESPOKE LONG-HORIZON JOBS — Max intent 2026-09-09, NOT YET ORIENTED
Standing goal: let the default Qwen manage projects end-to-end (spawn
subagents, run continuously). No design exists yet. Ground truth already
banked for it (docs/MODELS.md, "the cap and long-horizon work"): the 20480
reasoning budget is per-request and does not constrain horizon; the
per-request `reasoning_budget_tokens` API field (verified in b10865) is the
designed-for hook — an orchestrator can grant deeper thinking per hard call
or per subagent. Orientation session needed before any build: job runner
shape (systemd? beast-slot lane?), context/memory strategy across days,
guardrails (wall/token ceilings per job), observability.

## 🧹 SERVING/RESEARCH SEPARATION — audit 2026-09-08 (Max's ask), fix post-sweep

Audit found the research campaign entangled with the serving path:

1. **Closed 2026-11-17: the serving build is the stock v1.0.0 pin (now
   v1.1.1); beast-rank kernels are off the serving path.** As found:
   **The LIVE serving build carries the beast-rank CUDA kernels**
   (fingerprint strings verified in `build/bin/libggml-cuda.so.0`), the
   llama.cpp tree sits on the `beast-rank-kernels` branch, and FOUR
   research build dirs live beside it (build-alloc/-gradgram/-moegram/
   -rebase). The 2026-08-14 gate ("prove the kernels don't perturb
   inference") was never closed by measurement — every eval row since
   08-04, including Phase A′, ran on this build. Mitigations that hold
   today: the kernels are LoRA-TQ paths, dormant with no TQ adapter
   loaded, and all leaderboard rows share the build (internally
   comparable). **FIX (closes the gate BY CONSTRUCTION, bundled with
   the already-owed ≥b10829 GDN rebase):** post-sweep, build a clean
   upstream b10865 into the serving path with zero research patches;
   research kernels move to a dedicated `build-research/`; serve.sh
   never points at a patched build again. One era bump, three problems
   solved (GDN fix + kernel purity + MoE-MTP speedup #27621).
2. **Unpinned weights in `weights/`**: research artifacts
   (Qwen3.5-0.8B BF16/Q4 pair, restored heretic BF16) plus two legacy
   strays (`glm-4-9b-chat-Q8_0`, `SocratTeachLLM-Q8_0` — Max to
   disposition). Research artifacts move under `weights/research-staging/`
   (already holds the GSQ/T1.17 downloads) so doctor/verify-weights see
   only registry-pinned serving weights at top level.
3. NOT strays (checked): the NVFP4 serve scripts (deliberate KEEP),
   `/tmp/eval_*` (live sweep fixtures), `research/lowrank/` data in the
   main tree (git-ignored by design; documented in memory).

## 🧠 LANGUAGE AWARENESS — designed + adversarially reviewed 2026-09-08, A/B QUEUED (Max-triggered)

Push compiler diagnostics into every `write_file`/`edit_file` result
(Tier 1) + version-pinned stdlib awareness packs (Tier 3); the LSP
sidecar tier was DELETED by review. Full design, measured checker table,
security hardening spec, era policy, and the 4-agent review log:
**[`LANG_AWARENESS_PLAN.md`](LANG_AWARENESS_PLAN.md)**.

Evidence base: the entire 3.6→3.8 capability gap is zig stdlib drift
(paired McNemar 13–0, p<0.001; other 5 languages a dead tie 3–4) and the
model solves every one of those problems in other languages — staleness,
not missing knowledge.

Queue (strictly after the Phase A′ results work):
1. **Step 0, ungated, needs Max's sudo**: `sudo pacman -S --needed gopls
   rust-analyzer pyright` + `npm i -g bash-language-server` + zls from a
   zig-0.16-matched release (NOT pacman — it ships 0.15.1). Lights up
   opencode's client-side LSP; biggest user-visible win in the plan.
2. Tier 1 build (~half day: checker table §3.2 with the MEASURED
   commands — `zig build-exe -fno-emit-bin`, not ast-check —, §3.3
   hardening, §3.4 cache key, §6.3 --rebuild fix, fixture tests).
3. ~~A/B~~ **RUN 2026-09-09/10, two B-replicates + verdict SEALED:**
   zig net +6 combined, p=0.345 — direction unanimous (every assist-ON
   cell out-passed its OFF twin), harm excluded, magnitude within the
   measured ±5–11 within-era churn floor. NO default-ON; shipped as
   default-OFF opt-in **beast-assist** (`BEAST_ASSIST=1`, PR #50, with
   per-write latency telemetry). Champion pair replicate in flight
   (L7: feedback-scales-with-skill). Discoveries banked: true churn
   floor; reasoning-cap may deserve marathon-unlock credit
   (cap-confound hypothesis). Full record: research langaware journal.
   **NEXT ZIG ARM: Tier 3 awareness packs (§5)** — attacks staleness
   proactively; own era bump + mini-A/B per plan.
4. **Per-project toolchain version resolution (gap banked 2026-09-09,
   Max's ask)**: the checker table runs the PATH toolchain (mise zig
   0.16.0), which is correct-by-construction for evals and rig agents —
   the same binary judges the output — but an external project pinned to
   a different zig (e.g. `build.zig.zon` `minimum_zig_version`) would
   receive mismatched diagnostics. Before any client-facing or 24/7
   bespoke-job use on foreign repos (see 🌙 above): resolve the
   project's pinned version (build.zig.zon → mise install/use per
   checker invocation; analogous pins for rust-toolchain.toml / go.mod
   toolchain lines), fold the resolved version into the diag cache-era
   fingerprint (already per-version), and fixture-test the mismatch
   path. Until then the checker's honest scope is "the rig's installed
   toolchains." **Go + C/C++ specifics (added 2026-09-09, Max's ask —
   we test all three, 31 variants each):** (a) C/C++ have an EDITION
   axis distinct from compiler version — one g++ serves c++11/14/17/
   20/23/26 — and the checker HARDCODES `-std=c11`/`-std=c++17` today
   (correct: it mirrors the eval validators' flags; wrong for any
   foreign project on another edition — concepts/ranges under c++17
   `-fsyntax-only` are false errors). Resolution order for projects:
   compile_commands.json (gold source — exact `-std=` AND include
   paths per file; `-I{dir}` alone is not enough on real trees) →
   CMakeLists `CMAKE_CXX_STANDARD` → Makefile flags → rig default.
   (b) Go: read go.mod `go`/`toolchain` directives, but resolution
   MUST honor the checker's `GOTOOLCHAIN=local` security posture (the
   network/toolchain-download channel is deliberately closed) — pinned
   versions come from mise-installed toolchains only, never fetched by
   the checker; absent locally → rig default + a version-mismatch note
   in the diagnostic, not a download.
5. **Doc-site escalation (Tier 1.5 — banked 2026-09-09, Max's ask;
   NOT yet noted or implemented anywhere)**: the model has `fetch` +
   `web_search` + `grep` but nothing aims them — and §4's measured
   finding is that models don't call optional tools unprompted, so the
   trigger must live in the harness. Design: when a pushed diagnostic
   repeats for the same file (2nd consecutive failure, or the same
   unknown-symbol error twice), append one steering line to the
   diagnostic result: "unknown symbol — grep the installed stdlib
   source at <path> (version-correct, offline, FIRST choice) or fetch
   <version-pinned docs URL>". Needs a per-language registry of
   VERSIONED doc URLs (zig: ziglang.org/documentation/<ver>/ + /std/;
   rust: doc.rust-lang.org/<ver>/std/; go: pkg.go.dev + go.dev/doc/
   go1.<minor> release notes, pinned per toolchain; C/C++:
   cppreference.com is EDITION-tagged rather than URL-versioned —
   the steering line must name the resolved edition, e.g. "this
   project is C++17 — check feature availability tags ('since
   C++20') on cppreference", so the model reads the tags instead of
   assuming the newest standard). Zero new tools; the
   escalation changes agent context → own cache era + at least a
   mini-A/B before default-on (same §6.2 discipline as Tier 1).
6. **Language-pack abstraction (banked 2026-09-09, Max's directive:
   the whole process must be drop-in for ANY language — rust, odin,
   whatever comes)**: today the per-language knowledge is scattered —
   `_diag_checker`'s if-chain in agents/tools.py, the §3.2 measured
   command table, fixture tests, the zls version-lock note, Tier 3
   generators. Promote it to ONE declarative registry per language:
   {extensions; checker command + measured fallback (the zig
   build-exe-vs-ast-check lesson generalizes: every entry needs a
   measured "does it catch stale-stdlib code?" answer, not an assumed
   one); version command (feeds the diag cache-era fingerprint);
   stale-fails + clean-passes fixture pair; stdlib source path;
   versioned docs URL template (item 5); awareness-pack generator
   (Tier 3); project-pin resolver (item 4); **dialect/edition axis
   (added 2026-09-09): a first-class field SEPARATE from toolchain
   version — {dialect resolver, dialect → checker-flag mapping,
   dialect-tagged docs pointer} — forced by C++ (one g++, many
   `-std=` editions) and defaulting to a single dialect for languages
   without the axis}**. Adding odin = writing one entry + its
   fixtures; tools.py, the fingerprint, fixtures, doc escalation, and
   Tier 3 all read the same registry. The fixture pair is the
   admission gate: no language enters the table without a measured
   checker — and for edition-axis languages the pair is per-edition
   where behavior differs (a c++20-only construct must fail the
   c++17-configured checker and pass the c++20 one).

## 🧭 ROUTER CLASSIFY SIDECAR — staged 2026-08-21, experiment-gated (Max)

Move the agent-router's pre-flight classify off the primary model onto a
CPU-resident `Qwen3.5-0.8B-UD-Q4_K_XL` sidecar (loopback :8081,
`CUDA_VISIBLE_DEVICES=` + `-ngl 0`, ~1.5 GB RAM, zero VRAM). Kills the
measured 2.7–30 s hint-turn penalty from the classify occupying the MTP
default's single slot. Full design, sidecar config sketch, validation gate,
and the applied security+performance adversarial reviews:
**[`ROUTER_SIDECAR_PLAN.md`](ROUTER_SIDECAR_PLAN.md)**.

Adversarial reviews found 3 HIGHs — all folded into the plan; the ones that
change the build: the sidecar MUST route through `serve.sh` (key + pin
enforcement; a direct llama-server exec ships a keyless unpinned listener),
the 0.8B weight is NOT yet registry-pinned (rollout step 0), :8081 needs a
pre-bind check (port-squat = classifier substitution → admin-keyed MCPO
spawn), and the 0.8B's `qwen35` hybrid arch gets NO prompt-cache reuse
(full re-prefill every classify) — so `Qwen3-0.6B-Q8_0` (classic
transformer, already pinned) is a co-candidate, not a fallback.

Order of work when Max green-lights the experiment:
0. Pin `Qwen3.5-0.8B-UD-Q4_K_XL` (+ BF16 sibling) in weights.registry.
1. Router env split + sidecar-path caps (`max_tokens 160`,
   `task.maxLength 600`, p99×3 timeout) — inert alone.
2. `serve-router-classify.sh` **through serve.sh** + start.sh pre-bind
   check/pidfile + stop.sh teardown + doctor.sh port check.
3. **Validation gate** (plan §6) on BOTH small models: 16/16 positives AND
   zero false-positive spawns (adversarial negatives + truncation-path
   repeats), latency/placement matrix, both-directions interference,
   thinking-suppression assert. No gate pass → no wiring.

Rollback is env-unset. Chosen over BF16 (3× bandwidth for nothing — quant ≠
fine-tune, same weights) and over a GPU sidecar (wrong resource: VRAM
headroom is the thing we optimize).

## 🔤 opencode LSP — the gap is missing BINARIES, not missing config (2026-08-19)

> **Superseded 2026-12-20.** OpenCode 2.x runs no language servers and ignores
> `lsp` config; the six v5 languages get LSP through Serena as `openbeast-lsp`
> ([LSP_BRIDGE.md](LSP_BRIDGE.md)). This section is kept as the 1.x record.

Investigated because `opencode.json` has no `lsp` block. **It does not need
one.** opencode 1.18.18 ships built-in LSP server definitions for every
language we care about — verified by probing the binary directly (`zls`,
`clangd`, `pyright`/`pyright-langserver`, `gopls`, `rust-analyzer`,
`bash-language-server`, `typescript-language-server`, plus the protocol
machinery: `textDocument/didOpen`, `textDocument/publishDiagnostics`,
`initializationOptions`, 342 `lsp` references).

What is missing is the **servers themselves**. On the rig only `clangd` is on
PATH, and `~/.cache/opencode/bin/` is empty, so nothing has been auto-fetched:

| Language | Server | On rig | Notes |
|---|---|---|---|
| C / C++ | `clangd` | ✅ | the only one that works today |
| Python | `pyright` | ❌ | 130 `.py` files in this repo |
| **Bash** | `bash-language-server` | ❌ | **99 `.sh` files — the product IS shell** |
| **Zig** | `zls` | ❌ | **most discriminating eval language (29/31 units)** |
| Go | `gopls` | ❌ | 2nd most discriminating (14/31) |
| Rust | `rust-analyzer` | ❌ | least discriminating (5/31) |

Install (Arch) — **superseded by `LANG_AWARENESS_PLAN.md` §8 step 0**, which
found (adversarial review, 2026-09-08) that **pacman's zls is 0.15.1 and zls
is version-locked to the zig minor** — the rig runs zig 0.16.0, so zls must
come from a matching release, not pacman:
```bash
sudo pacman -S --needed gopls rust-analyzer pyright
npm i -g bash-language-server        # not in the repos
# zls: download the zig-0.16-matched release (NOT pacman — ships 0.15.1)
```

Priority order on the evidence: **bash** first (the repo is 99 shell files and
`shellcheck -S error` is a CI gate, so diagnostics in-editor pay for
themselves), then **zig** and **go** (the two languages where models actually
separate, per docs/EVAL_FAST_SUITE_PROPOSAL.md), then python. Rust is last.

Only add an explicit `lsp` block to `opencode.json` if a server needs
non-default flags or a pinned path — the built-ins resolve from PATH. Not done
yet: installing system packages is Max's call, and an `lsp` block naming
binaries that do not exist is worse than no block.

⚠️ Correction worth recording: an earlier pass concluded opencode had "36
pyright references" and full built-in Python support. That was a false positive
— the pattern was matching inside **copy·right·**. Word-boundary matching gave
1 real `clangd` hit; the true picture above came from probing the binary
directly. Grep for server names without `\b` and every file with a licence
header looks like a Python LSP.

## 🏁 Phase A′ COMPLETE 2026-09-08 — corrected rows FINAL (see RUNBOOK)

Uncapped rerun + artifact patch-up done: stock **97.68** (#2), uncensored
**97.63** (#3), solve tied 98.19 — abliteration zero-cost CONFIRMED under
fair conditions. New finding: the old REASONING_BUDGET=4096 rows scored
~0.75 HIGHER — unbounded thinking bought nothing and lost wall-budget
marathons (152_chase_lev_deque + karatsuba family = honest fails, twice).
Consider re-adding a budget as scoring/latency insurance — ✋ Max.
v5-fast re-pinned on the A′ rows (imputation identity holds, 9 models).

## 🏁 Benchmark the new default — Qwen3.8 27B Uncensored ✅ ANSWERED 2026-08-21

`serve-qwen38-27b-uncensored-mtp-q5.sh` became the shipped default on
2026-08-19 on speed and headroom evidence only. **Phase A closed the gap:
the non-MTP twin scored 98.38 (#3 on v4), statistically identical to stock
Qwen3.8 (98.44) — abliteration cost ≈ zero, default vindicated.** The MTP
row itself is still unbenchmarked (Phase B, optional; 3.6 precedent says
capability ties the twin), so doctor may still note the exact shipped
config's missing row. History of the plan:

```bash
python3 evals/benchmark_all.py --models qwen38-27b-uncensored-q5,qwen38-27b-uncensored-mtp-q5 --jobs 4
```

`--jobs` landed 2026-08-20 (step 1 of `docs/EVAL_FAST_SUITE_PROPOSAL.md`):
run_eval clamps it to each server's `/props total_slots`, so the MTP configs
(`-np 1`) fall back to sequential automatically while the non-MTP configs
(6 slots) get the ~4× win. The projected parallel multiplier is still
unmeasured — this run is the measurement.

### The campaign plan (2026-08-20) — phases, commands, ETAs

Wall-clock estimates scale the measured baselines (full v4 non-MTP 27B =
5.58 h at 66.8 tok/s; full v4 MTP 27B = 3.83 h at 184 tok/s; ~80% of
wall-clock is decode) by each config's measured tok/s, at the proposal's
conservative 70% parallel efficiency. Treat them as ±25% until Phase A
measures the real multiplier.

**Phase A′ — RERUN REQUIRED, ready to launch (Max-triggered, ~10–14 h GPU).**
Discovered 2026-08-21: the Phase A Qwen3.8 rows ran under a gitignored local
`REASONING_BUDGET=4096` (openbeast.conf) while the Qwen3.6 champion ran
uncapped — an unfair fight AND a non-shipped config (the shipped default has
no budget). The conf line is now removed (history + rollback note kept in the
conf), and server flags are stamped into results provenance so this class of
silent asymmetry can't recur. To rerun (cache for both slugs must be cleared
first or the capped answers replay — server-side flags are invisible to the
cache key; clearing was done 2026-08-21, listed here for reruns elsewhere):
```bash
python3 evals/cache_cli.py clear --model qwen3-8-27b-q5-k-xl
python3 evals/cache_cli.py clear --model qwen3-8-27b-uncensored-q5-k-m
OPENBEAST_REASONING_BUDGET=-1 python3 evals/benchmark_all.py --models qwen38-27b-uncensored-q5,qwen38-27b-q5 --jobs 4
```
(`-1` = explicit unlimited ≡ the champion's flagless default.) New rows
supersede the capped ones; capped results files stay archived. Until the
rerun lands, treat the board's #2/#3 rows as lower bounds for Qwen3.8.

**Phase A — ✅ DONE 2026-08-21 (superseded by A′ above — rows were capped).**
Both non-MTP rows on full v4 at `--jobs 4`:
- **Abliteration cost ≈ ZERO**: uncensored 98.38 (259/291) vs stock 98.44
  (261/291), identical 99.1 solve — the default is vindicated.
- **Qwen3.6-27B keeps the crown** (98.7, 271/291). The whole generational
  gap is **zig ports** (champ 11 zig fails, stock 22, uncensored 24;
  non-zig fails 9/8/8 — Qwen3.8 is equal-or-better outside zig).
- **Qwen3.8 is ~2× more verbose** (26.6M/25.7M tokens vs champ's 14.0M),
  which doubled the projected wall-clock. Measured multiplier: ~3.9×
  slot-concurrency, **~2.2× true wall-clock** vs single-stream sequential
  (contention halves per-stream decode); uncensored's fully-live 291 units
  took 5.8 h instead of ~13 h sequential.
- Timeout-scale patch (PR #23) verified: 0 timeouts in the stock run, 1 in
  uncensored (`27_brainfuck_interpreter_c`, uncached — a lone cleanup
  candidate; the 3.6 champ's own run also had exactly 1 timeout).

**Phase B — MTP leaderboard rows (optional, ~9–10 h GPU, sequential):**
```bash
python3 evals/benchmark_all.py --models qwen38-27b-uncensored-mtp-q5,qwen38-27b-mtp-q5
```
~4.5–5 h per row (MTP forces `-np 1`; 140/124 tok/s). Qwen3.6 measured
MTP as a statistical capability tie with its non-MTP twin, so expected
information is low — run only if Phase A surprises or the leaderboard
should show the exact shipped config.

**Phase C — pin `v5-fast`: ✅ BUILT 2026-09-08 (overnight session).**
`evals/suites/v5-fast.json` (86 discriminating + 20 tripwires, generated
from the 7 pre-Qwen3.8 reference runs, tainted rows excluded) +
`make_fast_suite.py` + `--suite` on run_eval/benchmark_all. The τ
re-verification MATTERED: on the full capability metric suite F only
scored τ = +0.810 (proposal's +1.000 was on weighted pass rate — §7's
caveat was real), so the shipped design scores by IMPUTATION (measured
106 + assumed 185 saturated) which equals full-291 capability exactly
for in-family models; tripwire failures flag the rest. Remaining: re-pin
with the Phase A′ rows as references once they land (deliberate
`--generate` act; the drift check reminds you).

**Phase D — second prune gate: TRIGGERED, Max's call pending (2026-08-21).**
Qwen3.8-Uncensored scored 98.38 ≥ the 97.5 gate:
- **Heretic v2 Q5 (19 GB): prune case now complete** — the uncensored
  fallback role is obsolete (abliteration measured at zero cost on 3.8).
- **Qwen3.6-27B MTP (19 GB): judgment call** — 97.5 capability < the
  default's 98.4, but still the fleet's 184 tok/s throughput king.
- **Qwen3.8 Q6_K (22 GB): lean prune** — the Q5_K_XL twin now has a 98.4
  row; Q6's marginal-quality question is answerable later if ever needed.
- **Qwen3.6-27B champion (19 GB): STAYS** — not dethroned (98.7 > 98.4);
  it remains the accuracy crown and the ranking anchor.
- NVFP4 pair: KEEP (Max, 2026-08-20) — measured +22% batched `-np 8` fleet
  niche; upstream #25730 may flip single-stream. Revisit on fleet news.

Worth pairing with the stock `qwen38-27b-q5` / `qwen38-27b-mtp-q5` rows (also
unbenchmarked) — that gives a clean abliterated-vs-stock delta on the same base
model and same suite, which is the actual question. Until then the honest claim
is "fastest thing we ship," not "best."

### Context beyond 262K — measured 2026-08-19, verdict: DON'T ship it

262144 is the model's **native ceiling** (`qwen35.context_length`). Going past
it needs YaRN rope scaling. Probed every rung on the 32 GB card (`-ctk/-ctv
q4_0`, `--kv-unified`; 2,048 MiB free is the known sustained-load crash zone
that forced Gemma 4 31B down from 220K):

| Config | Context | VRAM used | Free | Loads? |
|---|---|---|---|---|
| MTP n4, native | 262,144 | 27,765 MiB | **4,842** | ✅ shipped |
| MTP n4, YaRN 1.25× | 327,680 | 29,575 MiB | 3,032 | ✅ |
| MTP n4, YaRN 1.5× | 393,216 | 31,361 MiB | 1,246 | ⚠️ deep in crash zone |
| MTP n4, YaRN 2× | 524,288 | — | — | ❌ OOM at load |
| non-MTP `-np 6`, YaRN 1.5× | 393,216 | 29,259 MiB | 3,348 | ✅ |
| non-MTP `-np 6`, YaRN 2× | 524,288 | — | — | ❌ OOM at load |
| non-MTP `-np 1`, YaRN 2× | 524,288 | 31,453 MiB | 1,154 | ⚠️ deep in crash zone |

**Why not ship the 1.25× rung** even though it fits: YaRN rescales rope for
*all* positions, not just the extended tail, and Qwen's own guidance is to
enable it only when the long window is actually needed. The probe only proved
each config *answers correctly on a short prompt* — that rules out "broken,"
not "degraded." Shipping it would trade a proven 4.8 GB safety margin and
known-good short-context quality for +25% context that nobody has validated,
on the model every fresh install now serves. Not a good trade by default.

If a specific job genuinely needs >262K, the safest extended config is
**non-MTP `-np 6` at 393,216 / YaRN 1.5×** (3,348 MiB free, keeps the 6 slots),
at half the tokens/s. Validate before trusting it: needle-in-haystack at depth
*plus* a short-context regression check against the native config.

⚠️ **KV cost discrepancy found while probing.** `docs/MODELS.md` and the
Qwen3.8 serve-script headers claim **~18 KB/token** at q4_0 for this
architecture. Measured on this model from the context deltas above:
**~24 KB/token** non-MTP, **~28 KB/token** with MTP n4 (the draft context
scales with `-c` too). The 18 figure is inherited from the 2026-08-14 stock
Qwen3.8 work and was never re-derived. Either it was estimated rather than
measured, or something changed — worth re-measuring the stock rows before
trusting any context headroom math built on it.

Follow-ups, cheap:
- Vision. The `-vision-` pair exists for stock Qwen3.8 and works with `--mmproj`
  (proven 2026-08-14, MTP included). The uncensored repo ships its own
  `Qwen3.8-27B-Uncensored-vision-f16.gguf`, untested and unpinned — a
  `serve-qwen38-27b-uncensored-vision-mtp-q5.sh` is a ~20-minute job once that
  projector is downloaded and hashed.
- Q6_K. The repo ships one (~22.9 GB). Given this Q5 leaves 4.76 GB free, a Q6
  MTP config would likely hold 262K too — the first time a Q6 in this lineup
  wouldn't have to give up context.

## 🕵️ EMPTY RESPONSES — partially fixed, root cause NOT yet confirmed (2026-08-14)

Max reports: the model "thinks for 0.5s or 10s, then quits and never gives a
response." Investigated at length. **A real empty-response mode was found and
reproduced, but it is probably not the one Max is hitting.** Recording
everything so the next session doesn't re-walk it.

### Applied

`REASONING_BUDGET=4096` in `openbeast.conf` → `--reasoning-budget 4096` on
llama-server (verified on the process command line). It works: on a
long-reasoning prompt, thinking capped at ~3,635 and ~2,365 tokens and content
was returned both times. Worth keeping regardless — completion length on this
rig has p50 238 / p90 2,655 / **p99 72,180** tokens, so the tail was
pathological and is now bounded.

### Reproduced, but does not match Max's path

Small `max_tokens` → generation is cut off MID-REASONING → `finish_reason:
length`, `reasoning_content` populated, **`content` empty**. Confirmed on
:8080 and :8088, streaming and not.

**The reasoning budget does NOT fix this**, and the first attempt to claim it
did was wrong: with `max_tokens=200` the request hits its own wall long before
a 4096-token budget engages. A budget only helps when it is *below* the
client's cap.

But **Open WebUI sends no token caps at all** — checked every row of
`model.params` in `webui.db`; not one sets `max_tokens`/`num_predict`. So this
mode cannot be what Max sees in the browser. It would bite a client that does
set a small cap.

### Ruled out, with evidence

- **Agent router / pre-flight classify.** Fires only on hint words
  (`background`, `agents`, `in parallel`, …); ~1,850 calls in the log. Fails
  safe by design, and **zero agents have ever been spawned**
  (`agents/logs/` empty), so the spawn-intercept path has never run. Tested 4
  hint-triggering prompts through :8088 — all returned full content. It *does*
  cost real latency (17.8s / 45.2s vs 15.1s no-hint) because it occupies the
  single MTP slot first, and it is the likely source of the sub-second
  "thinking" Max sees.
- **Stuck slot / queue.** `requests_deferred: 0`; a `requests_processing: 1`
  that looked stuck was a live request — GPU went 93% → 1% when it finished.
- **Tool server.** 401 without key, 200 with admin and guest, `openapi.json`
  200.
- **Denied tool calls.** The `denied` rows in `.run/tool-audit.jsonl` are the
  pytest RBAC suite (all at one timestamp, `args_bytes: 2` = `{}`, cycling
  401/403/404), not real turns.

### Top remaining hypothesis

Tool calls return **`finish_reason: tool_calls` with `content: 0`** — correct
OpenAI protocol, and verified working at the model level (it emitted
`web_search({"query":...})` and `read_file({"path":...})` correctly). But if
the frontend's tool round-trip fails or never loops back, that renders as
exactly the reported symptom, and it would be intermittent because only some
turns trigger a tool. WebUI has `function_calling: native` set on these models.

**To confirm, capture a failing turn.** Next time it happens, note the wall
time and check: (a) `.run/stack.log` for that turn's `print_timing` line and
predicted-token count, (b) `.run/tool-audit.jsonl` for a tool invocation at the
same second. A turn that logs a completion but no audit row, on a
tool-shaped prompt, confirms it.

## 🔬 GATE THE EVAL SWEEP — prove the research kernels don't perturb inference (2026-08-14)

> **Closed 2026-11-17.** The serving build became the stock llama.cpp v1.0.0
> pin that day (now v1.1.1, since 2026-12-13); the beast-rank kernels are off
> the serving path. The one open candidate is the optional rebase of the
> beast-rank branch onto the pin, in the PERFORMANCE MATRIX section. Kept as
> the record.

**The live `build/` has carried the beast-rank CUDA kernels since 2026-08-04
12:03.** Confirmed by fingerprinting string literals the patch introduces:
`GGML_CUDA_DISABLE_LORA_TQ` and `GGML_CUDA_LORA_TQ_MIN_ROWS` are present in
`build/bin/libggml-cuda.so.0` (and in `build-rebase/`), while
`LLAMA_GRADMATRIX_DIR` is present ONLY in `build-rebase/`. So the *kernel* work
has been serving production for 10 days; the *gradmatrix instrumentation* never
was, and `llama-gradmatrix` was never built into `build/` at all (the tool was
authored at 13:18, after the 12:03 build).

The existing leaderboard is unaffected — every entry ran 2026-05-08 →
2026-07-11, all before that build. **But the Qwen3.8 sweep would be the first
scored run on patched kernels**, and would be compared against a board measured
on stock code. Settle this first.

1. ✅ **Static check — DONE 2026-08-15. Every modified path is gated; the
   serving path looks untouched.** Read on the `beast-rank-kernels` branch:

   | File | Gate | With no adapter loaded |
   |------|------|------------------------|
   | `ggml-cuda/mmvq.cu` | `has_lora` is a **template parameter**; host dispatch sets it true only when `fusion.lora_b != nullptr` | falls through to `mul_mat_vec_q<type, ncols, false, small_k>` — every LoRA block removed by `if constexpr` at compile time |
   | `ggml-cuda/quantize.cu` | same `template <bool has_lora>` pattern | normal call site launches `quantize_q8_1<false>` with null LoRA pointers |
   | `ggml-cuda/ggml-cuda.cu` | graph-fusion pass that pattern-matches a 5-op subgraph (`MUL_MAT ×3, SCALE, ADD`) — the LoRA shape | that subgraph does not exist without an adapter, so the fusion never fires |
   | `llama-graph.cpp` | `getenv("LLAMA_GRADMATRIX_DIR")` | unset in normal serving → normal path; the added null-guards are no-ops when buffers exist |
   | `ggml-alloc.c` | `galloc->defer_frees` | false → calls `ggml_dyn_tallocr_free_bytes` exactly as upstream |
   | `ggml.c` | `ggml_gradmatrix_cut_op` | backward-pass only; never reached during inference |

   The only residue on the non-LoRA path is a **1-float `__shared__` array**
   (`lora_row_sum[has_lora ? rows_per_cuda_block : 1]`) that is never written or
   read, plus `GGML_UNUSED_VARS` no-ops. Neither can change numerics; the 4
   bytes of shared memory could in principle nudge occupancy, which is a *speed*
   effect, not a correctness one.

   **This downgrades the perplexity run from an investigation to a
   confirmation** — still worth doing before the first scored sweep, but the
   prior is now strongly "no drift."
2. **The real gate (~1 h, GPU).** Build **stock upstream at `b10434`** — no
   patch — and compare against `build-rebase/` (same commit + patch). Use
   `b10434`, NOT the live `build/`: comparing against b10254+patch would
   confound the patch with 180 upstream commits.
3. **Measure perplexity, not tok/s.** Speed is too noisy to reveal a numerical
   change; PPL is a float over thousands of matmuls and hammers the modified
   `mul_mat_vec_q`. Run `llama-perplexity` on a fixed corpus through both
   binaries. **Bit-identical PPL ⇒ the non-LoRA path is untouched.** Any drift,
   even 4th decimal, means the patch changes normal inference. Add a greedy
   temperature-0 generation diffed byte-for-byte as a second check.
4. Cover **Heretic v2 Q5** (the default) and **Qwen3.8 Q6** so both quant types
   that hit `mmvq` are exercised.

If PPL drifts, the sweep must run on a stock build, and the kernels become a
research-only tree rather than the serving default.

## 🔌 opencode.json DRIFTS FROM THE RIG — client model table (2026-08-14)

`/api/slot` is **correct and live** — it reported `Heretic v2 27B MTP Q5 / ctx
262144` within seconds of the default swap, with `ctx_total` and
`serving_profile` right. Nothing to fix there.

The problem is that **nothing consumes it for configuration.**
`scripts/setup-client.sh` copies the model table out of the checkout's
`opencode.json` into `~/.config/opencode/opencode.json` at *setup time*, and
reads `/api/slot` only informationally ("tells you what the rig has loaded").
So every remote client runs on a static snapshot that never re-syncs.

Concrete gaps right now:

1. **Qwen3.8 is entirely absent** — 0 entries. 23 serve scripts ship, only 15
   are in the client table; the 8 missing are the 6 Qwen3.8 configs (added
   today, my omission) and the 2 NVFP4 ones (pre-existing). Remote OpenCode
   clients cannot select any of them.
2. **`heretic-v2-27b-mtp-q6` still says `context: 212992`** — accurate for that
   script, but any client still pointed at the old default under-uses the rig
   by 49K tokens.
3. **Stale label:** `qwen-27b-uncensored-q5` is still named
   "Qwen3.6-27B Uncensored Q5_K_P (default)". It is not the default.
4. The current default's entry (`heretic-v2-27b-mtp-q5: 262144`) **is correct**
   — but by the table happening to be right, not by any mechanism.

Fix in two steps: (a) add the missing 8 entries and correct the label —
mechanical; (b) decide whether the table should be *generated* from the serve
scripts (there is already a test asserting every serve script is registry-
pinned; an analogous one could assert every serve script has an opencode
entry), or whether the client should read `ctx` from `/api/slot` at runtime and
stop duplicating it. (b) is the real fix; (a) stops the bleeding.

## ✅ DONE 2026-09-08 — BENCHMARK Qwen3.8-27B (staged 2026-08-14)

*Done: the Q5_K_XL and Uncensored Q5_K_M rows are on the v4 board (#2 and #3,
2026-09-07/08). The MTP and Q6 rows remain unbenchmarked. Text below is the
original plan.*

Four configs are integrated, VRAM/speed-measured, and registered in
`evals/benchmark_all.py` with **deliberately empty leaderboard entries**.
Weights are pinned in `scripts/weights.registry`. Full profile + architecture
notes: [`MODELS.md`](MODELS.md#qwen38-27b-qwen--unsloth--added-2026-08-14-benchmarked-2026-08-21).

Run the sweep (~3 h at ~45 min/model):

```bash
python evals/benchmark_all.py --models qwen38-27b-q5,qwen38-27b-mtp-q5,qwen38-27b-q6,qwen38-27b-mtp-q6
```

Open questions the sweep should settle:

1. **`--reasoning-preserve`.** llama-server reports this model's chat template
   supports it and Qwen defaults `preserve_thinking` *on*; our scripts leave it
   off to match the rest of the lineup. This is the highest-value A/B — Qwen's
   own headline numbers are multi-turn agentic benchmarks, exactly where
   retained reasoning context would matter. Measure both ways before picking a
   default.
2. **Does it displace the default?** Qwen claims SWE-bench Pro 61.7 /
   OSWorld-Verified 84.3 vs Opus 4.6 Max's 53.4 / 72.7 (vendor-reported, on
   benchmarks our suite does not run). Our v4 board is the arbiter.
3. **Q5 vs Q6 accuracy-per-byte.** Q6 costs 2.7 GB and ~9% decode for whatever
   fidelity it buys; the equal-byte findings from the beast-rank campaign make
   this the interesting rung.
4. ✅ **Vision — DONE 2026-08-14.** `mmproj-F16.gguf` downloaded, pinned, and
   verified reading a synthetic test image; two vision serve scripts shipped.
   Loads under the existing `PROJECTOR_TYPE_QWEN3VL` graph, no llama.cpp change.
   Details in [`MODELS.md`](MODELS.md). Two follow-ups left: **video** input is
   untested (the chat template renders `<|video_pad|>`), and the vision configs
   are not in `benchmark_all.py` (our eval suite is text-only — adding vision
   tasks is its own project).

## 🔁 RETEST — is the MTP + `--mmproj` ban actually lifted? (2026-08-14)

Every MTP serve script we ship asserts "`--mmproj` is not yet supported with
MTP", inherited from a 2026-05-22 upstream limitation. On 2026-08-14 that was
**disproven for arch `qwen35`**: no such guard exists in the current llama.cpp
source, and Qwen3.8 + `--mmproj` + `--spec-type draft-mtp` ran correctly with
the draft path live at 64.6% acceptance.

The Qwen3.6-era scripts (`serve-qwen-27b-mtp-q5.sh`, the Fable-Fusion and
Heretic v2 MTP scripts, etc.) still carry the old claim in their headers and
were **not** retested. If it is lifted for them too, several models gain vision
they are currently documented as not having. Cheap to settle: load one Qwen3.6
MTP script with a matching `mmproj` and send an image. Fix the headers either
way — right now they state as fact something we know is false for at least one
architecture.

## ✅ DEFAULT MODEL SWAP — DONE 2026-08-14

Applied: `openbeast.conf` now sets `SERVE_SCRIPT=serve-heretic-v2-27b-mtp-q5.sh`.
Stack restarted and verified serving `Heretic v2 27B MTP Q5` at `n_ctx 262144`,
29,282 MiB used / 3,325 MiB free, all three services healthy.

**"Maximum context" was measured, not assumed.** 262,144 is both the GGUF's
declared ceiling and the practical VRAM limit for this config:

| Context | VRAM at load | Free | Verdict |
|---------|--------------|------|---------|
| **262,144** | 29,282 MiB | **3,325 MiB** | shipped — 3,307 MiB free even under load |
| 294,912 | 30,214 MiB | 2,393 MiB | **rejected** — climbs to 30,717 MiB under load, leaving 1,890 MiB, below the Gemma crash point |
| 327,680 | 31,146 MiB | 1,461 MiB | rejected outright |

288K also measured **no faster** (87.3 vs 89.0 tok/s), so it bought 1.4 GB of
risk for nothing. Going beyond 262,144 safely would need rope extension *and*
freeing VRAM — see the note in `MODELS.md` about Qwen3.6-class scripts running
past their declared `context_length`. Not attempted; unvalidated on this
fine-tune.

Original analysis retained below.

## 🎛️ DEFAULT MODEL SWAP — Heretic v2 Q6 -> Q5 (Max, 2026-08-14)

Max's call: the current default (`serve-heretic-v2-27b-mtp-q6.sh`, `-c 212992`
= 208K) is excellent but its context is too small for his typical use. Swap the
default to the **Q5_K_M** sibling, conditional on the context gain being more
than marginal.

**Condition met — the gain is real, and Q5 is already maxed out:**

| | Context | VRAM used / free | Decode |
|---|---|---|---|
| Q6_K (current default) | 208K (`-c 212992`) | 30.4 GB / 2.25 GB | ~139 tok/s (n4) |
| **Q5_K_M (proposed)** | **256K (`-c 262144`)** | 29.6 GB / 2.97 GB | ~136 tok/s (n8) |

**+49,152 tokens (+23%)**, and it also buys ~0.7 GB more headroom for ~2% less
decode. Note "push the context as far as we can take it" is already satisfied:
262144 is Qwen3.6's **native ceiling**, and `serve-heretic-v2-27b-mtp-q5.sh`
already ships exactly there — going higher needs YaRN rope scaling, which is
untested on this fine-tune and risks silent quality loss past ~128K. So this is
a one-line config change, not a script change:

```
# openbeast.conf line 26
SERVE_SCRIPT=serve-heretic-v2-27b-mtp-q5.sh
```

Not applied yet — `openbeast.conf` is gitignored local config and the running
stack would need a restart to pick it up. Also update the "default is …"
sentences in `README.md`, `docs/MODELS.md`, and `docs/FEATURES.md`, which still
name Qwen3.6-27B Uncensored Q5_K_P and are already stale against the current Q6
default.

## ✅ DONE 2026-09-08 — MIGRATE agents/ TO mcp 2.0 (deferred 2026-08-14)

*Done in d611521 (#34): `agents/mcp_server.py` uses `MCPServer`; the pin is
`mcp==2.2.0`. Text below is the original note.*

`mcp 2.0.0` removes the `FastMCP` class that `agents/mcp_server.py:65` is built
on (it is `MCPServer` in `mcp.server.mcpserver` now). `update.sh --python`
installed it on 2026-08-14 and the next `./start.sh` died on
`ModuleNotFoundError`, taking the stack down.

Held at `mcp==1.28.1`, and `update.sh` now refuses to bump past it (the import
gate added in `4bc72e6` rolls back and exits 1). **That is a hold, not a fix** —
we are pinned to a superseded major version and will drift further.

Same story for `openai` 2.46.0 → 3.0.0, which the same run tried to install.
Both migrations are gated behind the import check, so neither can land silently;
they need doing deliberately:

1. Port `agents/mcp_server.py` from `FastMCP` to the 2.0 `MCPServer` API —
   note `agents/openapi_tools.py` imports it and re-uses the decorated
   callables, so both surfaces move together (that shared-import design is what
   keeps them from drifting — don't break it).
2. Check the `openai` 3.0 client surface used by `agents/runner.py` and the
   evals.
3. Re-run `./scripts/update.sh --python`; it rewrites the pins only once
   `import mcp_server, openapi_tools` succeeds against the new versions.

## ⬆️ PROMOTE THE REBASED llama.cpp BUILD — staged 2026-08-14

> **Closed 2026-11-17**, superseded by the stock v1.0.0 pin (now v1.1.1); see
> "GATE THE EVAL SWEEP" above. Kept as the record.

The beast-rank research kernels were uncommitted in the llama.cpp working tree
and blocking `git pull` (14 modified files + `tools/gradmatrix/`, 1,367 lines,
never saved anywhere — `llama.cpp/` is gitignored, so no OpenBeast commit ever
captured them). Now saved twice: local branch `beast-rank-kernels` and a patch
vendored at [`research/lowrank/kernels/`](../research/lowrank/kernels/).

**Rebased b10254 → b10434 (180 commits) and it works.** 3 files / 4 hunks
conflicted, all resolved; every CUDA kernel auto-merged. Builds clean.
Qwen3.8 + MTP n4 measures 121.8 tok/s vs 123.7 pre-rebase with identical draft
counts — noise, no #25489 regression. Full detail in that README.

**Still to do before the new build goes live:**

1. **tok/s check on the DEFAULT model.** Only Qwen3.8 (`qwen35`) was measured.
   The default is Heretic v2 27B MTP Q6 (`qwen3.6`), and #25489 targets MTP —
   measure it against the ~139 tok/s baseline in [`MODELS.md`](MODELS.md).
2. **Promote the build.** The rebased tree is in `llama.cpp/build-rebase/`;
   `serve.sh` still points at `llama.cpp/build/` (2026-08-04). Swap only after
   step 1 passes. Keep the old `build/` until the new one has served a real
   session — rollback pin is b10066 (`86a9c79f8`) per `LLAMACPP_WATCH.md`.
3. **Re-verify the research kernels themselves.** The rebase proved the *serving*
   path is unchanged; it did NOT re-measure the +79% 0.6B kernel trilogy or the
   gradmatrix extraction. Re-run those before trusting the rebased tree for new
   campaign work.
4. **`git checkout master` in llama.cpp is now safe** — it is clean, and the
   research work is on `beast-rank-kernels`. Future upstream pulls should be
   `git pull` on master, then `git rebase master beast-rank-kernels`.

## 🔭 UPSTREAM WATCH — llama.cpp (recon 2026-08-03)

Full brief: [`LLAMACPP_WATCH.md`](LLAMACPP_WATCH.md). Short version: default
port 8080→9931 is announced upstream (we pass `--port` everywhere — docs-only
change when it lands, recommendation is to keep 8080); llama-server is heading
toward daemon/router mode (re-evaluate the deferred beast-slot fleet router
against it before building ours); an OPEN 15-20% MTP throughput regression
(#25489) makes a tok/s baseline check mandatory after every rebuild. Rollback
pin recorded there: b10066 (`86a9c79f8`).

## 🧪 EXPERIMENT — serve with vLLM instead of llama.cpp (Max, 2026-08-04)

> 2026-09-29: the integration half of this (item d) is now built for the DGX
> Spark plan — see the section at the top and [`DGX_SPARK_PLAN.md`](DGX_SPARK_PLAN.md).

Evaluate vLLM as the serving engine for our weights. Motivation: vLLM
has shipped TurboQuant KV-cache quantization (fused Triton backend,
extended to hybrid-attention Qwen3.5-class models via PR #39931) while
llama.cpp has only an open feature request (#20977); its issue traffic
shows active Qwen3.6-27B + NVFP4 + Blackwell usage — exactly our
territory. Test matrix: (a) serve the production 27B (and the beast-rank
corrected artifacts — vLLM's GGUF support is partial; may need HF/
safetensors weights + separate LoRA loading for our corrections.
Post-E27 scope note (2026-08-04, research/lowrank coherence-audit
P3.8): at ≥2.5 bpw the equal-byte winners are PURE-QUANT GGUFs
(mixed-TYPE control, byte-compatible re-rounded files) — no LoRA
needed, which simplifies this matrix; adapter plumbing only matters
for the sub-2.5-bpw lane);
(b) single-stream tok/s + VRAM vs our llama.cpp numbers (llama.cpp wins
today on MTP speculative decoding — check vLLM's spec-decode support
for this model family); (c) multi-client throughput (vLLM's home turf —
relevant to beast-slot); (d) integration cost: OpenAI-compat surface,
beast-gate/identity-server compatibility, streaming, the /api/slot
contract. Outcome: a measured recommendation, not a migration — the
stack stays llama.cpp unless vLLM wins on our actual workload.
Recon addendum (2026-08-11): vLLM v0.27 ships QuTLASS FP4 + a fused
one-graph AR speculator, and FlashInfer v0.6.16+ has SM120 (RTX
5090-class) NVFP4 dense GEMM + fused FP4 MoE — desktop-Blackwell FP4
is no longer second-class outside llama.cpp, which strengthens the
case for running this experiment and gives the beast-rank NVFP4 work
a second serving substrate. Details:
research/lowrank/prior-art/recon-2026-08-11.md (CONTEXT section).

## 🔌 ODS ABSORPTION — decided 2026-07-17 (Max)

Reviewed [Osmantic/ODS](https://github.com/Osmantic/ODS) (a kitchen-sink
one-command local-AI installer) for features worth absorbing. ODS and OpenBeast
are opposite philosophies — ODS bundles everything; OpenBeast maximizes the one
biggest brain, opinionated, nothing leaves the machine. Max approved absorbing
these FIVE (build them the OpenBeast way; each stays on-ethos):

1. ✅ **Bootstrap fast-first-chat (SHIPPED 2026-07-17, 2450d78).** Opt-in
   FAST_BOOT: serve-bootstrap.sh runs Qwen3-0.6B on :8080 for instant chat, the
   model-agnostic stack comes up, then start.sh warms the real weights and
   hot-swaps behind :8080. Default off. Verified end-to-end.
2. ✅ **Model load-failure rollback (SHIPPED 2026-07-17, 2450d78).**
   launch_and_wait() records last-good (.run/last-good-serve-script) and reverts
   on OOM/missing-weight at initial boot, fast-boot swap, and supervisor
   relaunch. On by default (MODEL_ROLLBACK). Verified with a broken serve script.
3. ✅ **Extension architecture (SHIPPED 2026-07-17, 940fa28).** extensions/<name>/
   with manifest + compose.yaml (KIND=compose) or run.sh (KIND=process);
   scripts/ext.sh enable/disable/list; start.sh/stop.sh merge fragments + launch/
   reap process extensions. EXTENSIONS conf key. Verified via the dashboard.
4. **Hardware auto-tiering (multi-vendor)** (M) — extend `lib/hardware.sh` beyond
   the CUDA reference: AMD Strix Halo (unified memory), Apple Silicon (Metal),
   Intel Arc (SYCL) tier detection + config. Overlaps the existing "CI build
   matrix" + "macOS/Metal" items — mine ODS's tier logic when tackling those.
   ⏳ REMAINING — the one ODS-absorbed item not yet built (needs the non-CUDA
   hardware / CI matrix to validate against).
5. ✅ **Status dashboard (SHIPPED 2026-07-17, 93f6463).** extensions/dashboard/ —
   stdlib-Python read-only GPU/model/services page + /api/status on :3002 (the
   first extension). Enable: ./scripts/ext.sh enable dashboard.

Also shipped alongside: **per-model reasoning config** (646bc32) — serve.sh
REASONING / REASONING_BUDGET; the DavidAU NEO scripts default to
--reasoning-budget 4096 to tame the 25k-token over-reasoning runaways.

REJECTED from ODS (against the grain — noted so we don't relitigate): voice I/O
(Whisper/Kokoro), LiteLLM cloud/hybrid fallback (violates "nothing leaves your
machine"), n8n workflow automation, ComfyUI/image generation, Perplexica, the
Qdrant RAG pipeline (WebUI's built-in RAG suffices), PII-scrub proxy, and the
magic-link remote proxy (Tailscale is stronger).

## 🎯 NEXT CAMPAIGNS — ranked (2026-07-09 full-repo audit: docs, code, security, deployability)

What the four-front audit surfaced that is NOT yet done, ranked by
impact-to-effort for the "comprehensive, configurable, deployable" mandate.
Quick wins from the same audit already shipped (compose cap_drop/NNP,
secrets off the systemd unit env, BIND_HOST=0.0.0.0 warning, .kube/.docker
write guard, pinned pip deps + update.sh pin-bump path, Ubuntu CUDA paths,
disk-space healthcheck guard, scripts/openbeast.service boot unit).
PR-quality CI (ShellCheck+Ruff+pip-audit), dependabot, CODEOWNERS,
SECURITY.md, CODE_OF_CONDUCT.md, and a VRAM-headroom healthcheck warning
shipped 2026-07-09.
Also shipped 2026-07-09: PR-quality CI (ShellCheck + Ruff + pip-audit),
dependabot, CODEOWNERS, SECURITY.md, CODE_OF_CONDUCT.md, and a
VRAM-headroom (<2 GB) healthcheck warning that names the graphics
processes eating the free space.

1. ✅ **Identity tool server (DONE 2026-07-09).** agents/openapi_tools.py
   replaced mcpo for the WebUI connection: per-user workspace sharding
   (FILES_SHARDING=user default, per-chat optional), both RBAC keys
   enforced in one process (admin=all, guest=web-only-404-elsewhere),
   per-call audit trail (.run/tool-audit.jsonl, digests not contents).
   Live-verified; tests/test_identity_server.py (10). mcp_server.py stays
   for OpenCode/MCP. mcpo dropped from requirements (fastapi+uvicorn in).
2. ✅ **Hardware profiles Phase 2 (DONE 2026-07-09).** serve.sh auto-scales
   -c to the detected card's KV budget (ob_scale_context); reference cards
   unchanged, sub-32GB scaled down, weights-don't-fit → smaller-quant warn.
   The sub-32GB OOM blocker is closed. REMAINING refinements: Intel Arc VRAM
   detection (S), community measured per-card profiles, multi-GPU
   --tensor-split (L).
3. **CI build matrix** — GitHub Actions job building llama.cpp cuda/hip/
   sycl/cpu so the AMD/Intel paths stop being faith-based. (`pip-audit` is
   ✅ DONE — pr-quality.yml; caught 4 PyJWT CVEs on day one → 2.12.1→2.13.0.)
4. ✅ **Weight checksum verification (DONE 2026-07-17).** `scripts/weights.registry`
   sha256+size-pins every shipped GGUF (17 models); bootstrap verifies the
   default after download; `scripts/verify-weights.sh` (--deep / --file) checks
   any download; doctor runs the quick size check; test_scripts §12 blocks an
   unpinned serve-script weight. Remaining upgrade: model REGISTRY enforcement —
   serve.sh refusing an unlisted/mismatched weight unless overridden (see Model
   governance below), + the eval quality gate.
5. **macOS/Metal + Docker Desktop** (M) — Darwin branch in bootstrap
   (system_profiler GPU detect, Metal build flags); compose bridge-network
   variant (host networking doesn't exist on Docker Desktop). WSL2: likely
   works, needs a documented test pass.
   *(Distinct from client mode below — this ports the SERVER to Mac; that runs
   NO model on the Mac.)*
5b. ✅ **OpenBeast client mode (DONE 2026-07-17) → EXTENDED to beast-slot
   (2026-07-30).** [`docs/BEAST_SLOT.md`](BEAST_SLOT.md) — first-class
   client/server: generalized `scripts/setup-client.sh` (macOS+Linux,
   `--api-key`, `--local-search` bridge compose), `scripts/client.sh` CLI,
   `/api/slot` discovery contract published via
   `setup-tailscale.sh --publish-slot` (:8444), LLAMA_API_KEY loop closed
   stack-wide, macOS prlimit blocker fixed, fetch CGNAT policy pinned.
   Re-verified under an isolated HOME against the live stack (install →
   status → uninstall w/ foreign-key survival); test_scripts §13 (rewritten)
   + §15, tests/test_beast_slot.py. Remaining: the live two-machine
   three-localities run from the actual laptop (checklist now in
   BEAST_SLOT.md, incl. keyed variant). Multi-slot serving profile + fleet
   router are designed-for-deferred BEHIND the /api/slot contract — clients
   need no change when they land.
6. ✅ **fetch() DNS-rebinding pin (DONE 2026-07-09)** — _resolve_vetted +
   _PinnedHTTP(S)Connection dial the vetted IP; TLS keeps real-host SNI/cert.
   Proven: zero connect-time re-resolution; connect-flip to loopback refused.
7. ✅ **read_file hazard mounts (DONE 2026-07-09)** — refuses /proc,/sys,
   /dev (post-realpath, so symlinks too) + bounds the read regardless of
   stat'd size.
8. ✅ **Docker image digest pinning (DONE 2026-07-09)** — open-webui +
   searxng pinned by @sha256; update.sh --images bumps the digests.
9. **WebUI volume backup** (S) — log rotation ✅ DONE (logrotate-openbeast
   .conf); REMAINING: automate `docker volume` backup for chat data (folds
   into the enterprise Backup/restore CLI).
9b. ✅ **SSD/NVMe wear tracking (DONE 2026-07-30).** `scripts/ssd-wear.sh`
   (report / `--json` / `--snapshot` / `--doctor`) + a doctor row. Reads SMART
   READ-ONLY via `smartctl -j -a`, resolves the drives actually backing the
   weights and repo mounts, and tracks GB-written/day + projected days to 100%
   wear from a bounded history in `.run/ssd-wear.json` (0600).
   Design notes worth keeping:
   - **Device discovery walks `lsblk --inverse`, not string-munging.** This box
     is LUKS — `df` returns `/dev/mapper/root`, and the obvious
     strip-the-partition-suffix approach yields `/dev/mapper/roo`. Encrypted
     and LVM layouts are the common case, so name-munging is the fallback only.
   - **1 NVMe data unit = 512,000 bytes** (not 512) — the classic error.
   - `percentage_used` is a whole integer that barely moves, so a pure delta
     projection reports nothing for months; a lifetime-average endurance
     fallback fills the gap and both methods are labeled in the output.
   - History prunes from the MIDDLE and keeps the oldest point as a permanent
     anchor, so frequent doctor runs don't collapse the measurement window;
     snapshots coalesce to one per 5 min.
   - smartctl's exit status is a BITMASK (8 = failing drive) with valid JSON,
     so the script never gates on it — it parses and lets the data speak.
   - Serials are never printed or persisted, only `sha256(serial)[:12]` to keep
     history attached across device renumbering.
   Advisory by design: always exits 0, degrades to one warn row when smartctl
   is absent or unprivileged. **It warns rather than staying silent when it
   cannot read** — a green row for health nobody measured is the worst
   outcome this tool could produce.
   REMAINING (needs root, Max): add the sudoers line the script prints, then
   `sudo ./scripts/ssd-wear.sh` for the first real datapoint. Until then the
   doctor row is a warning, and this rig's actual wear is UNKNOWN.

10. **mTLS / cert-based auth: assessed, deferred** — Tailscale already
    provides identity + encrypted transport equivalent to mTLS for the
    home-lab threat model. Revisit only if OpenBeast ever fronts a network
    Tailscale doesn't own end-to-end.

Also enforced 2026-07-09: **the 11 GB VRAM floor** (Max's call) —
bootstrap hard-fails on detected GPUs under the 1080 Ti / 2080 Ti class
(`ob_vram_floor_check`, `OPENBEAST_FORCE_VRAM=1` escape hatch, tiers in
docs/HARDWARE_PROFILES.md).

## 🏢 ENTERPRISE HORIZON — brainstorm 2026-07-09 (Max: "real enterprise-grade possibility")

Everything below turns OpenBeast from a hardened home rig into something a
small org could run with a straight face. Grouped by pillar, each item
S/M/L effort. The identity tool server (shipped) is the foundation — it is
the choke point where identity, quotas, audit, and metering all attach.

### Identity & access
- ✅ **Signed identity (DONE 2026-07-09).** `setup-mcpo-keys.sh --with-jwt`
  generates IDENTITY_JWT_SECRET; docker-compose hands it to WebUI
  (FORWARD_USER_INFO_HEADER_JWT_SECRET) which then mints an HS256 JWT per
  tool call; openapi_tools.py verifies (sub drives sharding, plain headers
  ignored, forged/expired → 401, absent → anonymous). Live-verified;
  tests/test_identity_jwt.py. PyJWT pinned.
- **SSO / OIDC recipe (M).** Open WebUI supports OAuth (Google / Entra /
  Keycloak / Authentik). Document + script the wiring so org logins map to
  WebUI roles → our RBAC tiers. Zero code on our side, pure recipe.
- **Scoped, expiring tool keys (M).** setup-mcpo-keys.sh v2: per-user keys
  with TTL + tool-scope, revocation list the server hot-reloads. Replaces
  the two static profile keys when >2 trust tiers exist.
- **mTLS (deferred, above)** — becomes relevant here only off-tailnet.

### Auditability & compliance
- **Tamper-evident audit v2 (M).** Hash-chain the tool-audit entries
  (each row carries prev-row hash) + logrotate policy + retention knob.
  Today's audit is append-only JSONL; chaining makes deletion detectable.
  NOTE 2026-07-30: there are now TWO audit streams — tool calls
  (`.run/tool-audit.jsonl`) and inference (`.run/inference-audit.jsonl`,
  from beast-gate). Chain both, and add the new one to
  `scripts/logrotate-openbeast.conf`.
- ✅ **SECURITY.md + threat model + disclosure policy (DONE 2026-07-09).**
  Private-disclosure policy, scoped attack surfaces, brief threat model.
- **SBOM + scanning in CI (S/M).** ✅ pip-audit DONE (pr-quality.yml).
  REMAINING: syft SBOM artifact per release; trivy image scan. Pairs with
  the digest-pinning item.
- **Data governance (M).** Per-user workspace export + delete (the shards
  make this trivial now); FILES_RETENTION_DAYS GC; document what data
  lives where (WebUI volume, shards, audit, eval results).

### Reliability & operations
- ✅ **/metrics (SHIPPED 2026-07-09, phase 1).** Prometheus text endpoint
  on openapi_tools: per-tool call counts by profile/outcome + cumulative
  latency (no user labels — cardinality/privacy; per-user detail is the
  audit log). REMAINING: llama-server metrics scrape config + Grafana
  dashboard JSON.
- ◐ **Rotation (policy 2026-07-09; installer 2026-09-29; NOT on by default):** scripts/logrotate-openbeast.conf
  covers stack.log / tool-audit.jsonl / sweep logs (weekly or 50M, 8 kept).
  2026-09-29: it was never INSTALLED anywhere and missed chat-audit,
  artifact-audit and ext-*.log — now covered, and `scripts/logrotate.sh
  --install` sets up a daily systemd --user timer (no sudo; built-in size
  rotation where logrotate is absent); README + INSTALL §6 tell the user to
  run it. The install half is **done**: `start.sh` runs
  `ensure_logrotate_timer` (opt out `LOGROTATE_AUTOINSTALL=false`), and the
  agents/logs/ retention is done, opt-in (`AGENT_LOG_RETENTION_DAYS`, the
  review list item 6). STILL OPEN (review storage-04): a per-caller bound on
  artifact-audit, and a structured JSON log option for the tool server.
- **Backup/restore CLI (M).** scripts/backup.sh: WebUI volume + conf +
  workspaces + leaderboard → one tarball; restore path TESTED (an
  untested backup is a wish, not a backup).
- ✅ **Watchdog timer (DONE 2026-07-09):** scripts/openbeast-watchdog
  .timer/.service — healthcheck --restart every 5 min; install steps in
  the timer's header.
- **HA / fleet (L, "Mark of the Beast").** Active-passive on two boxes
  over tailnet (weights rsync + conf sync + WebUI volume replication),
  then the clustered-nodes idea. Distributed agents Phase 1 already
  points spawned-agent inference at a worker box.

### Multi-tenancy & fairness
- ✅ **beast-gate — identity-aware inference edge (DONE 2026-07-30).**
  `agents/edge.py` + `scripts/clients.sh`. The inference path had NO identity
  (`:8443` → llama-server, which has zero tenancy primitives), so every
  device collapsed into one anonymous caller with the run of the whole route
  table. The gate adds per-device keys (hot-reloaded → revoke without
  restarting llama-server), a path allowlist (404 for `/lora-adapters`,
  `/slots`, `/v1/stream`, …), client `id_slot` stripping + server-side
  affinity injection, per-device conversation-id namespacing, token bucket +
  in-flight cap, and an inference audit with token usage + `/gate/metrics`.
  Opt-in (`EDGE_GATE`), fails closed. docs/BEAST_SLOT.md.
- **Per-user rate limits + disk quotas (M).** ⏳ PARTIAL: per-DEVICE rate
  limits + in-flight caps shipped in beast-gate. REMAINING: per-user (not
  per-device) limits in openapi_tools, and du-based shard quotas.
- **Usage metering (M).** ⏳ PARTIAL: per-device prompt/completion tokens now
  recorded per completion (`.run/inference-audit.jsonl`) and exported at
  `/gate/metrics`. REMAINING: roll-up reporting (monthly per-user/per-device
  usage report) and joining gate rows to WebUI user identity.
- ✅ **Slot fairness — downgraded from L and largely DONE.** The assumption
  that this needed a scheduler was wrong: llama-server already honors a
  client `id_slot` and prefers slot-matching deferred tasks. beast-gate does
  the affinity server-side (`--slot N` at enroll). REMAINING: measure it
  under a real multi-slot profile, and note that under `--kv-unified` pinning
  reserves a slot, not KV (pool exhaustion purges the lowest-numbered idle
  slot's cache — serve `--no-kv-unified` for hard isolation).

### Deployment & fleet provisioning
- ✅ **`openbeast doctor` (DONE 2026-07-09).** ./start.sh doctor —
  validates conf/secret hygiene, file modes, pinned-dep drift, digest pins,
  GPU floor + headroom, docker, and per-service health with fix hints
  (exit 1 on FAIL). scripts/doctor.sh.
- ✅ **Air-gapped bundle (M/L) — DONE 2026-09-15:** `scripts/bundle.sh`
  (weights + images + wheels + repo tarball with checksums), and since then
  beast-ark for the open-source packages ([BEAST_ARK.md](BEAST_ARK.md)).
- **Signed releases (M).** cosign-signed tags + CHANGELOG discipline +
  stable/edge channels once public.
- **Ansible/Terraform recipe (M).** Fleet-provision N boxes from bare
  metal to healthy stack; builds on bootstrap's idempotency.

### Model governance
- ✅ **Model registry + verification (DONE 2026-07-30).** `scripts/weights.registry`
  pins sha256 + bytes for every shipped GGUF; `serve.sh` now checks the weight
  it is about to load and honors `WEIGHT_ENFORCE` (`warn` default / `strict`
  refuses / `off`). Default is warn ON PURPOSE — a hard refusal on the critical
  start path would brick an upgrade whose weights predate a re-pin; `doctor`
  reports when `strict` is safe to enable. Size-only per launch (a 20 GB sha256
  every start costs minutes); `verify-weights.sh --deep` is the hash check.
  test_scripts asserts the default AND that every shipped serve script targets
  a pinned weight.
- ✅ **Eval quality gate (DONE 2026-07-30).** `doctor` resolves the default
  serve script's alias, slugifies it the way `scoring.py` does, and WARNS when
  it has no leaderboard row on this host — promotion by evidence, surfaced
  where an operator already looks instead of inventing a new workflow. It is a
  warning, not a refusal: the operator may knowingly run an unevaluated model
  (and today does — the 6 community models added 2026-07-17, including the
  current default, have never been benchmarked here).

## ✅ DONE 2026-07-31 — FAST_BOOT re-creates the WebUI toolless-model bug

*Done in 6e20630: `start.sh` calls `reconfigure_webui_for_model` after the
fast-boot swap and after a rollback, and `configure-webui.sh` deactivates
rows for models no longer served. Read from the code on 2026-10-09; not
re-verified on a live stack. Text below is the original report.*

`e85536d` fixed WebUI tool calls by making `configure-webui.sh` create the
served model's WebUI row (with `meta.toolIds`). **That fix is defeated by
`FAST_BOOT`, and by model-load rollback.**

`start.sh:545` backgrounds `configure-webui.sh`, which polls `/v1/models` for
up to 30s. Under `FAST_BOOT=true` the stack is serving `serve-bootstrap.sh`
(alias `OpenBeast Bootstrap (loading full model…)`) at that moment and only
hot-swaps to the real model afterwards. So the config run wins the race and
writes a permanent WebUI model row for the **bridge**; the real model never
gets one → no `toolIds` → **no tools attached to any chat**. Identical symptom
to the bug just fixed, and it repeats every fast boot.

Same defect on two other paths: model-load rollback (`start.sh:319-331`)
switches to a different serve script with a different alias long after
`configure-webui.sh` exited, and the supervisor's relaunch loop can too.

FAST_BOOT is opt-in but advertised in `docs/FEATURES.md` and the README.

**Fix:** re-run the model-config pass after the fast-boot swap and after any
rollback, and have `configure-webui.sh` deactivate rows for models no longer
served (they accumulate — 11 active rows on the dev rig, 10 of them dead, and
llama.cpp ignores the `model` field so selecting one silently answers with the
loaded model under the wrong name and context).

## ✅ DONE 2026-07-31 — LAUNCH GAP: bootstrap.sh has no client-mode off-ramp

*Done in 6e20630: `bootstrap.sh` has the wrong-machine off-ramp (macOS exits 2
with the `setup-client.sh` command). Text below is the original report.*

The README now invites macOS and GPU-less users ("macOS or Linux. No GPU"), but
`bootstrap.sh` has **zero** `Darwin`/`uname -s` branches and never mentions
`scripts/setup-client.sh`. A Mac user running the headline `./bootstrap.sh`
hard-fails on a missing C toolchain with a Linux package hint. A GPU-less Linux
user fares worse: no VRAM floor rejection fires, so it builds llama.cpp and
downloads ~20 GB of weights for a CPU-only install.

**Fix:** detect macOS or no-GPU early and offer the one-line client install.

## 🐛 KNOWN ISSUE — GPU RC watchdog aborts llama-server (Xid 8) (2026-07-31)

**Corrected 2026-07-31.** An earlier version of this entry blamed the NVIDIA
*display* watchdog and recommended moving the desktop to the iGPU. **That was
wrong** — the kernel log names a different, display-independent mechanism, and
going headless would not have prevented the crash.

llama-server took SIGABRT (exit 134). Userspace signature:

```
CUDA error: the launch timed out and was terminated
ggml-cuda.cu:2485  cudaStreamSynchronize(cuda_ctx->stream())
  → common_speculative_impl_draft_mtp::process
```

The kernel log, same second, same pid:

```
NVRM: krcWatchdog_IMPL: RC watchdog: GPU is probably locked!  Notify Timeout Seconds: 7
NVRM: Xid (PCI:0000:01:00): 8, pid=463898, name=llama-server, channel 0x00000007
```

**Mechanism.** This is the driver's **Robust Channel watchdog**, which pings
its own GPFIFO channel on a timer and RC-resets the offending channel if the
ping goes unserviced for `RmWatchDogTimeOut` (default 7s) → Xid 8 →
`cudaErrorLaunchTimeout` surfaces at the next `cudaStreamSynchronize`. It is
armed by RM default on a stock `nvidia-open` install, on every GPU, headless or
not. Verified on this rig: `KERNEL_EXEC_TIMEOUT=1`, `RegistryDwords: ""`, and
**zero** "another client's request" lines in the boot log — no display client
ever pinned it. Under Wayland there is no X server on the GPU, so the
`Interactive` xorg.conf knob the display-watchdog folklore rests on does not
exist in this stack. Xid 8 is classified HW/driver/user-app — explicitly *not*
thermal, bus, or FB corruption, matching clean telemetry (zero ECC, zero
retired pages, no thermal/power brake).

**What actually correlates.** The crashing task decoded **99,574 tokens in one
unbroken 10.5-minute generation** — 7.3× the next-longest in the log's history,
and 8.7% of every token this rig has ever produced. Rate: **1 abort in 2,323
tasks / ~1.14M tokens / 14 days.** A healthy driver should have time-sliced the
watchdog's probe channel regardless, so the runaway generation is the
**trigger**, not a sufficient cause — it exposed a preemption/GSP hiccup.
Corroborated upstream: `open-gpu-kernel-modules#1063` and `#1080` (RTX 5090,
Xid 8, open module only), `llama.cpp#22060` (identical signature, closed
without root cause).

**Why the MTP frame appears — and the earlier explanation was backwards.** MTP
is *faster* per token, so it holds the GPU *less*. `common/speculative.cpp:1405`
calls `llama_get_embeddings_nextn(ctx_tgt)` — the **target** 27B context,
synchronized before any draft work. It's a sync barrier where deferred async
errors surface, which is positive evidence the hung kernel was in the main
model's forward pass. Still not a tool-calling bug.

**Recovery** is ~7.6s (5s supervisor sleep + 2.55s model load), not the ~3s
previously claimed. One turn is lost.

### To do, highest leverage first

1. **`NVreg_RegistryDwords="RmWatchDogTimeOut=60"`** in `/etc/modprobe.d/` —
   the source-verified knob (default 7s, max 60s), then regenerate initramfs
   and reboot. Targets the actual mechanism, keeps a real hang detector, costs
   no capability. `RmRcWatchdog=0` disables it entirely (last resort). Note
   `RmDisableRcWatchdog` does not exist, and `nvidia-smi -c EXCLUSIVE_PROCESS`
   / persistence mode have **no** effect on this watchdog.
2. **DECIDED 2026-07-31 (Max): do NOT cap generation length.** A reviewer
   proposed adding `-n`/`--n-predict` to `serve.sh` because the crash
   correlated with a 99,574-token unbounded decode. Rejected, for three
   reasons. It isn't enforceable — `-n` is only a *default* applied when the
   request omits `n_predict` (`server-context.cpp:388-398`), so any client
   sending `max_tokens` overrides it; it would constrain our own WebUI turns
   while leaving the real surface open. The rate (1 abort / 2,323 tasks /
   ~1.14M tokens / 14 days, self-healing in ~8s) does not justify losing the
   capability. And the defect is upstream in `nvidia-open`, not here.
   Unbounded generation is deliberate — it's the "no compromise" ethos, and a
   27B model reasoning for 100K tokens is a feature. Revisit only if the rate
   climbs materially or a multi-tenant profile makes one client's runaway
   everyone's problem — and then bound it per-device at beast-gate, where
   identity exists, not globally at the serve layer.
3. **A/B test MTP off** — `llama.cpp#23268`/`#23210` report speculative-decode
   timeouts on Qwen3.6-27B + MTP. Cheap hypothesis test.
4. **`doctor`: do NOT warn on `display_active: Enabled`.** It fires on
   essentially every single-GPU desktop — our whole audience — most users can't
   act on it, and it points at the wrong cause. Warning fatigue for no signal.
   Add a **forensic** check instead: count `NVRM: Xid` in `journalctl -k -b` and
   `exited unexpectedly` in `.run/stack.log`; silent when clean, degrades to a
   silent pass when the journal is unreadable.
5. **Troubleshooting entry** in `docs/INSTALL.md` keyed on the `launch timed
   out` string, pointing at `journalctl -k -b | grep NVRM` to confirm Xid 8.
6. **Supervisor gaps.** On restart-budget exhaustion `cleanup` kills the
   processes but never the Docker containers, leaving a WebUI up with no model
   behind it. And `agents/router.py:250-252` streams the body outside its
   `try/except`, so an upstream death mid-stream just truncates the SSE with no
   error object — the `Server disconnected` message we quoted actually comes
   from a *later* request landing in the outage window, not the killed turn.

**Doc conflict to reconcile:** `scripts/healthcheck.sh:240,247`,
`docs/MODELS.md`, and `docs/REFERENCE.md` assert a "sustained-load crash zone"
near 2,080–2,132 MiB free. This crash happened at 2,247 MiB free. The repo now
carries two competing folk explanations for llama-server dying under load,
neither with a verified mechanism.

## 🌐 EGRESS PRIVACY — tabled 2026-07-31 (Max: design only, do not implement)

User-requested feature: route OpenBeast's outbound traffic through a commercial
VPN. Shipped so far is only the *documentation* of the supported baseline (a
Tailscale exit node) in [EGRESS_PRIVACY.md](EGRESS_PRIVACY.md). The three
commercial-VPN options below are DESIGNED, NOT BUILT, and none is tested.

- **Option 1 — Mullvad via Tailscale.** No code. Account configuration plus
  `tailscale up --exit-node=`. Recommended default: one WireGuard stack, exit
  selection governed by tailnet ACLs. Nothing to do here but document a walked
  example once someone runs it.
- **Option 2 — VPN sidecar for SearXNG only.** The contained option, and the
  one that matches the actual privacy ask (search queries leak intent; model
  downloads do not). Requires moving SearXNG off `network_mode: host` to bridge
  networking, remapping its port to loopback, and rewiring `SEARXNG_URL` in
  `agents/tools.py` plus the healthcheck probe. Medium effort, blast radius
  limited to search.
- **Option 3 — commercial VPN upstream of a self-hosted exit node.** Correct
  topology, highest risk. Needs the provider's Linux CLI, a tailnet allowlist,
  and explicit FORWARD/MASQUERADE rules, since these clients permit only
  host-originated traffic. **Must not run on the rig**: it would make the
  inference server depend on a client that auto-restarts and resets firewall
  rules, which is the documented VPN collision relocated to the machine
  everything else depends on. Put the exit node on a VPS.

Prerequisite for any of it: none of these can be verified on the current dev rig
(no NordVPN CLI installed, no exit node configured). Whoever builds this needs a
test bed with the provider CLI present.

## 🏛️ SOC 2 READINESS GAPS (2026-07-31)

Full mapping and evidence in [SOC2_READINESS.md](SOC2_READINESS.md). These are
the gaps a security reviewer at a regulated customer will find, ranked by how
early they will find them.

1. **beast-gate is off by default** (`EDGE_GATE=false`), so a default install
   has no per-device identity, no admission control and **no inference audit
   trail at all**. Nothing warns the operator. Ship a documented hardening
   profile plus a `doctor` warning when remote surfaces are published with the
   gate off. (CC6.1, CC7.2 — small)
2. **`/api/slot` is unauthenticated.** Live-verified: HTTP 200 with no
   credentials, returning model, capacity and service topology. A revoked
   device still reads it. Reuse the gate's token check. (CC6.1 — small)
3. **No usage accountability per principal.** beast-gate rate-limits requests
   but not tokens or wall-clock, so one device can consume unbounded compute and
   starve others. No quota, no usage report. `clients.sh usage` over
   `.run/inference-audit.jsonl` is the cheap first half. (CC6.1, A1.1 — medium)
4. **Enrollment is out-of-band; keys never expire.** No request-and-approve
   flow, no expiry, no rotation schedule. (CC6.2/6.3 — medium)
5. **Revocation does not terminate an in-flight stream.** (CC6.2 — small)
6. ~~**No decommissioning path.**~~ **DONE 2026-09-17:** `scripts/uninstall.sh`
   (dry run by default; `--go`; `--purge-weights/-data/-conf/-all`). Secure
   disposal of the *disk* is still the operator's (no shred). (CC6.5)
7. **No SBOM.** Everything is pinned and inventoried but nothing emits
   CycloneDX/SPDX. (CC9.2 — small)
8. **No log-integrity guarantees.** Audit logs are plain append-only JSONL on
   local disk: no signing, no tamper evidence, no SIEM forwarding. An assessor
   will ask whether an admin could edit them. (CC7.2/7.3 — medium)
9. **No encryption at rest.** Prompts, transcripts and audit logs sit in
   plaintext. FDE is assumed but never checked. (Confidentiality — small to
   check)
10. **No configuration baseline or drift detection.** `doctor` checks health and
    consistency, not conformance to a documented secure baseline. (CC7.1 —
    medium)

## ⚠️ SECURITY

- ✅ **Router IS identity-aware (DONE 2026-07-08).** WebUI forwards
  `X-OpenWebUI-User-Role` (`ENABLE_FORWARD_USER_INFO_HEADERS=true`); the
  router only runs its spawn path for `admin` turns, guests pass through
  untouched. `OPENBEAST_ROUTER_REQUIRE_IDENTITY=true` fails closed when the
  header is absent. Live-verified. The RBAC-bypass gap is closed.
- ✅ **Guest `fetch` SSRF-guarded (DONE 2026-07-08)** — http/https only,
  loopback/private/link-local refused, redirects re-validated per hop.
- **Remaining RBAC Phase 2 hardening:**
  - **Sandlock → default-on.** Shipped opt-in this session (`setup-sandlock.sh`,
    profile, `docs/SANDBOXING.md`). Next concrete step: run the eval suite with
    `OPENBEAST_BASH_WRAPPER='sandlock run -p openbeast -w "$PWD" --'` set; if
    green, flip default-on in `conf.sh`. Re-verify the setpgid/killpg
    interaction on every sandlock version bump.
  - ✅ **Per-profile tool-server keys (DONE 2026-07-09, opt-in).** Enable
    with `scripts/setup-mcpo-keys.sh` → the identity tool server (:3001,
    agents/openapi_tools.py) checks a Bearer key per call: admin key = all
    15 tools, guest key = web_search+fetch only (denied tools 404). Guest
    can't reach admin tools even bypassing the WebUI layer. Verified
    401/403/404/200 live; tests `tests/test_identity_server.py`. (First
    shipped that morning as TWO keyed mcpo instances — superseded the same
    day by the single identity server; the `OPENBEAST_MCP_TOOLS`
    registration allowlist lives on in mcp_server.py,
    tests/test_mcp_allowlist.py. History: docs/RBAC_PLAN.md Phase 2.)

## ✅ DONE (v1.1) — per-user/per-chat file isolation (investigated 2026-07-09)

*Done: the identity tool server (`agents/openapi_tools.py`) and
`FILES_SHARDING` shipped in v1.1. Text below is the original investigation.*

**Investigation DONE — see docs/archive/IDENTITY_TOOLS_PLAN.md.** WebUI forwards
X-OpenWebUI-User-* AND chat_id headers to tool servers; mcpo (0.0.20) drops
them at the MCP boundary (verified in source: meta built, never passed).
Manifest (option 3) SHIPPED 2026-07-09 (`_manifest_log` in agents/tools.py,
tests/test_manifest.py, system-prompt note). Remaining: Option B — own thin
FastAPI tool server for the WebUI connection (~200 lines), which unlocks
per-user + per-chat sharding and simplifies the Phase 2 two-instance setup.

<details><summary>Original context (pre-investigation)</summary>


**Context / what shipped now (2026-07-08):** the chat model's direct file tools
(`write_file`/`read_file`/`edit_file`/`list_files`/`bash`/`grep`) used to have
NO working-directory binding — the model picked its own path and defaulted to a
world-readable, reboot-wiped `/tmp` (e.g. it dropped a report at
`/tmp/weimar_conditions_2026.md`). The quick fix (shipped): `_base_dir()` in
`agents/tools.py` anchors relative paths to `OPENBEAST_FILES_DIR`
(default `~/openbeast-files`, created `0700` by start.sh), and a system-prompt
line tells the model to use relative paths, never `/tmp`. Spawned agents keep
their own `AGENT_WORKDIR`.

**What's still missing:** all direct-tool writes share ONE flat namespace. There
is no per-conversation isolation and no index — conversation A can read/overwrite
conversation B's files, and the model only "knows" a file exists if its name is
already in context. The structural reason: the OpenAPI tool call from WebUI →
MCPO → mcp_server is **stateless** — it carries only the model-generated
arguments, no chat id, no user id. So the tool is blind to which conversation
(or which RBAC user) it serves.

**Options (pick one when we tackle this):**
1. **Per-user workspace (pragmatic, pairs with RBAC).** Shard `OPENBEAST_FILES_DIR`
   by the authenticated WebUI user. Needs the user identity to reach the tool
   call — investigate whether Open WebUI forwards user context (header / injected
   arg) to an external OpenAPI tool server. If it does, `_base_dir()` appends the
   user id. Good enough for the multi-user / tailnet case; closes the cross-user
   read hole the guard doesn't cover.
2. **Per-conversation subdir (full isolation).** Requires WebUI to inject
   `chat_id` into the tool call. Check whether native function-calling metadata
   (`__metadata__` / `__chat_id__`) is available to external tool servers or only
   to WebUI's internal Python tools — likely the latter, which is why this is the
   hard path.
3. **Session index + retention.** Regardless of sharding, add a lightweight
   manifest (what was written, when, by which turn/user) + a retention/GC policy
   so the workspace doesn't grow unbounded. Lets a future turn answer "what files
   have I made?" instead of relying on names being in context.

Recommended: (1) + (3). Ship per-user isolation with a manifest; leave true
per-conversation scoping (2) until we confirm WebUI can pass a chat id.

</details>

## ✅ DONE 2026-07-10 — BENCHMARK QUEUE: NVFP4 MTP models

*Done: both rows are on the v4 board (#7 and #8). Text below is the original
queue entry.*

Two Blackwell-native NVFP4+MTP GGUFs (neko-legends conversions of unsloth's
NVFP4 checkpoints) downloaded, profiled for throughput, and deployed this
session. **Both need a full v4 accuracy run** — registered in
`evals/benchmark_all.py` MODELS, awaiting GPU-hours (Max-triggered).

- `qwen-27b-nvfp4-mtp` — `serve-qwen-27b-nvfp4-mtp.sh` (n=4, c=262144). ✅ registered.
- `qwen-35b-a3b-nvfp4-mtp` — `serve-qwen-35b-a3b-nvfp4-mtp.sh`. Registered after profiling.

**WHY these need benchmarking (the whole point):** head-to-head speed profiling
proved NVFP4 **loses** to our K-quant MTP siblings at `-np 1` single-stream
decode — it's memory-bandwidth-bound and the FP8→Q8_0 attention makes the file
larger (27B: NVFP4 23.2 GB @ ~115 tok/s vs Q5_K_XL 20.4 GB @ ~141). The ONLY
axis where NVFP4 could justify itself is **accuracy-per-bit** (QAT 4-bit FFNs
may preserve quality better than K-quantization). The v4 suite is how we find
out. If NVFP4 27B matches/beats the Q5_K_XL leaderboard row, it earns a slot
despite the speed cost; if not, it's a dead end for our single-user use case.

Run (GPU free, stack down — the harness manages its own llama-server):
```bash
systemd-run --user --scope --unit=openbeast-sweep -p MemoryMax=92G -p MemorySwapMax=8G \
  -- python3 evals/benchmark_all.py --models qwen-27b-nvfp4-mtp,qwen-35b-a3b-nvfp4-mtp
```
~3-4 h/model on the 5090. Compare the resulting rows against `qwen-27b-mtp-q5`
and `qwen-35b-a3b-mtp` (`python3 evals/scoring.py --show`). Promotion-by-evidence
per the eval-quality-gate principle.

## ⏳ LATER (Max, 2026-07-08) — rerun the v3.5-pinned models on v4 (only Gemma remains)

*Status 2026-10-09: Qwen 27B Q5_K_XL and Qwen 35B-A3B MoE have v4 rows. The
two HauhauCS uncensored models were pruned on 2026-08-20 and their slugs no
longer exist; their v3.5 rows are kept for history. Only Gemma 4 31B-it is
still v3.5-only.*

    systemd-run --user --scope --unit=openbeast-sweep -p MemoryMax=92G \
      -p MemorySwapMax=8G -- python3 evals/benchmark_all.py \
      --models gemma-4-31b-q5
The new v4 row will replace the v3.5 one for that slug (leaderboard keyed by
host+slug). Not urgent; Max-triggered.

## ✅ POST-SWEEP STEP 1 — leaderboard provenance (DONE 2026-07-08)

The eval engine (llama.cpp build/commit/source_head/compiler) and GPU are
logged per row, but the **eval SUITE VERSION is not** — and v3.5 + v4 rows
now coexist in `evals/leaderboard.json` with nothing distinguishing them.
The 3 MTP rows we just generated ran on v4 but say nothing about it. Fix +
backfill before anything else touches the leaderboard.

Do (safe to edit `run_eval.py` mid-sweep — Python won't reload it; but DO
the backfill only after the sweep has fully finished writing):
1. `evals/run_eval.py`: add a `capture_suite_version()` that reads
   `evals/SUITE_VERSION` (currently `v4`), and a `capture_runtime_info()`
   returning `{python: sys.version.split()[0], openai: <pkg ver>,
   mcp: <pkg ver>, platform: ...}` (each best-effort, empty on failure —
   same pattern as `capture_inference_engine_info`). Fold both into the
   results dict so `scoring.py` persists them per entry.
2. `evals/scoring.py`: carry `suite_version` + `runtime` through into the
   leaderboard entry (like it already does `inference_engine`). Show
   `suite_version` in the printed leaderboard header/rows so v3.5 vs v4 is
   visible at a glance.
3. Optional: capture the served GGUF sha256 (or size+mtime if hashing 20GB
   is too slow) so a weight is identifiable beyond its alias.
4. **Backfill** the 3 existing v4 rows (qwen-27b-mtp-q5-k-xl,
   qwen-35b-a3b-mtp-moe-q4-k-m, qwopus-27b-v2-mtp-q5-k-m) with
   `suite_version: "v4"` — they demonstrably ran on v4. Leave the older
   v3.5 rows tagged `v3.5` (or `unknown` → then labeled v3.5, since the
   suite marker didn't exist when they ran).
5. Verify `scoring.py --rebuild` still works and the header shows versions.

Then proceed to profiling (step 2, below).

## ✅ POST-SWEEP STEP 3 — verified 2026-07-08: skills FIRE, start_agent does NOT

**Result (tests/verify_agent_spawn.py, Qwen 27B MTP):** skills 2/2 ✅ (index
injection validated), controls 2/2 ✅, but start_agent 0/5 → 1/5 even with an
aggressive tool description — the 27B will NOT reliably delegate to background
agents by judgment alone (strong "just start coding" prior). Details in
docs/RESEARCH_FINDINGS §8. Applied: aggressive start_agent docstring
(mcp_server.py, 0→1 lift) + directive prompt guidance (system-prompt-tools.md).
Per Max's gate, we do NOT profile other models' spawn behavior until fixed.

## ✅ BLOCKER FIX — pre-flight intent router (DONE 2026-07-08)

Built and shipped as `agents/router.py` (Starlette+httpx proxy on :8088):
keyword prefilter → grammar-constrained classify (`enable_thinking=false`,
json_schema `{spawn,task,workdir}`, 16/16 in validation) → spawns via MCPO
`start_agent` on a hit, transparent passthrough otherwise. Wired into the stack
(`AGENT_ROUTER=true` in conf.sh, WebUI points at :8088), double-passed for
correctness + speed (router adds ~1ms/normal turn, ~0ms streaming; no KV thrash
on the -np 1 slot). This REPLACES the model-judgment approach — start_agent no
longer depends on the weak local model choosing to call it. Documented in
docs/RESEARCH_FINDINGS §8-11. **Unblocks** the distributed-agents feature and
the multi-node orchestrator investigation below.

<details><summary>original blocker writeup (kept for context)</summary>

start_agent won't fire via model judgment (STEP 3). Robust fix = don't rely on
judgment; DETECT the spawn intent and FORCE the call:
- A cheap pre-flight classifier (heuristic on the user turn: "spawn/launch/kick
  off/in the background/while we keep talking/don't block", OR a tiny model
  call) that, on a detected spawn-request, sets `tool_choice` to FORCE
  start_agent (or invokes runner.py directly and returns the agent ID).
- Same conclusion SKILLS_PLAN reached (Phase-5 auto-router): meta-tools on weak
  local models need routing, not hope. Reuse that design.
- Gates the whole distributed-agents feature (docs/DISTRIBUTED_AGENTS_PLAN.md)
  and the multi-node vision. Re-run tests/verify_agent_spawn.py to measure the
  fix; target >=4/5. THEN proceed to profile other models.

UNVERIFIED to date: whether a local model (in WebUI/OpenCode via MCPO)
reliably (a) calls `start_agent` to spawn a background agent when it should,
and (b) fires skills now that the skill index is injected into
`system-prompt-tools.md`. Neither the eval sweep nor any recent change tested
this — `runner.py` deliberately lacks `start_agent` (no recursive spawn), so
evals don't exercise it. This is the PREREQUISITE GATE for the multi-node
orchestrator/worker architecture below — no point building that topology if
the primary model won't reliably kick off agents.

Test (needs GPU free + stack up): bring up `./start.sh -d`, give the default
27B a prompt that should trigger a background agent ("spawn an agent to
refactor X while we keep talking"), watch whether it calls `start_agent` and
the agent actually runs (check `agents/logs/`, `check_agent`). Repeat for a
skill-triggering prompt. Record hit-rate; if ~0%, the fix is prompt/routing
work (see docs/SKILLS_PLAN.md pruning + PRODUCTION_ROADMAP §B).
</details>

 - ✅ DONE 2026-07-08: OpenBeast's ethos stated in the README ("Our opinion"
   under Why OpenBeast) — maximize intelligence per hardware, no compromise;
   entry point to win + upgrade ladder up, never downsize.

 - **FEATURE (planned, opt-in, don't lose it): configurable main->worker
   agent split.** Let users run agents that EXECUTE on their main box (local
   files) while INFERENCE is served by a separate worker box. Off by default
   (avg user is single-box), but ~1/3 of users want it — a great way to get
   real work done. Full design, config UX (`AGENT_INFERENCE_URL`), the
   ~10-line `start_agent` base_url change, phased plan, and caveats:
   **docs/DISTRIBUTED_AGENTS_PLAN.md**. Phase 1 is ~half a day. Gated on
   STEP 3 (orchestrator must reliably spawn).

## 🔭 INVESTIGATION — multi-node orchestrator + parallel worker fleet

Max's architecture (2026-07-08), = the parked "Mark of the Beast" direction:
- **Primary/orchestrator = MTP** (single-stream, latency-optimized). It's the
  model you talk to and that spawns agents; inherently one session, so MTP's
  `-np 1` serialization limit doesn't hurt — you just get the 2.75x decode.
- **Worker fleet = non-MTP, high `-np`** on separate hardware (e.g. a
  2x3090Ti box) for aggregate parallel throughput across many concurrent
  agents. MTP CANNOT parallelize (upstream `-np 1` pin), so workers must be
  plain batched serving.

**GOVERNING PRINCIPLE (Max, 2026-07-08): maximize intelligence per hardware,
NO compromise.** Fill every GPU with the LARGEST/most-accurate model that
fits — never a stew of smaller models. Quality of work is the objective;
parallelism is secondary and must NEVER be bought by shrinking the model.
This RETRACTS the earlier "14B worker" and "27B+7B single-box" ideas.

Assessment: the CORE split is correct. Open measurements/decisions before
building (Hardware-Profiles Phase 2 territory):
1. **Workers run the SAME large model as the orchestrator — do NOT shrink.**
   (Retracts the earlier right-size-down suggestion.) Parallelism comes from
   HARDWARE (more VRAM / cards / NVLink tensor-split), never from a smaller,
   lower-quality worker model. Scaling ladder, all uncompromised: (1) single
   large MTP model, sequential agents; (2) + 2x3090Ti NVLink box running the
   SAME-class large model tensor-split across 48GB, non-MTP high-np, for
   parallel agents; (3) more large-model nodes.
2. **Tensor-split vs 2 instances** on the 3090Ti box — **the box HAS NVLink**
   (Max, 2026-07-08), so tensor-split is now a STRONG option (NVLink ~112GB/s
   vs PCIe), not the fallback it'd be on consumer boards. Two paths:
   (a) tensor-split one model across both cards → 48GB unified pool for a
   BIGGER worker model and/or a large shared KV supporting many slots; NVLink
   makes the cross-GPU tax small. (b) one llama-server PER card + load
   balancer → simplest max-parallelism when the worker model fits in 24GB.
   With NVLink, lean (a) if you want >24GB models or a big unified `-np` pool;
   (b) if workers are small and you want dead-simple horizontal slots. Measure
   both.
3. **np/KV envelope** — `-np 10` is feasible but KV-per-slot constrains
   per-slot context on 24GB (or the 48GB NVLink pool); measure
   model×quant×slots×context (extend scripts/measure-vram.sh).
4. **Router/transport** — orchestrator's `start_agent` must target the worker
   endpoint(s); wants a tailnet-native least-loaded router. The RBAC +
   remote-access layer already generalizes to a fleet.
Depends on STEP 3 passing first (does the orchestrator reliably spawn?).

### Single-machine option — MTP model shared by sequential agents (YES, possible)
Max's Q (2026-07-08): can ONE MTP model on ONE machine pause → spawn agents
that run one-at-a-time cycling through the same MTP model? **Yes, mechanically
straightforward:**
- One MTP `llama-server` at `-np 1` = one KV slot. Orchestrator + every spawned
  agent (`runner.py`) hit the SAME `:8080`. With one slot, requests SERIALIZE
  (FIFO) — they time-share the single MTP-accelerated slot. Each generation is
  MTP-fast (2.75x); the fleet runs sequentially. No second machine needed.
- COST: with `-np 1` there's one KV cache. Alternating between the
  orchestrator's conversation and an agent's conversation evicts/reprocesses
  the incoming context (prompt-processing cost on every switch), since the slot
  holds one sequence's KV at a time. Mitigate by running agents STRICTLY
  sequentially (spawn → await → next), so only one conversation is live at a
  time and you pay the swap once per handoff, not per interleave.
- Trade vs the two-box design: single MTP box = simplest, each agent FAST, but
  agents are SEQUENTIAL (no parallelism) + per-switch context reload. Two-box =
  parallel agents but workers are non-MTP. Choose by workload: few sequential
  agents that each should be fast → single MTP box; many independent agents →
  parallel worker fleet.
- ~~Heterogeneous single-box variant (27B-MTP + small 7B worker pool)~~
  **RETRACTED** per the no-compromise principle: mixing in a small
  lower-quality worker model sacrifices output quality. If one 32GB card can't
  hold a second LARGE model, keep it single-model (sequential agents) and add
  hardware for parallelism instead.

### Requirements & limitations for agents to work (the checklist)
Load-bearing conditions that must ALL hold, or the agent architecture fails:
- **R-spawn:** the orchestrator model must RELIABLY call `start_agent` when
  appropriate (UNVERIFIED — STEP 3 gates this). If hit-rate ~0%, no topology
  matters; fix prompt/routing first.
- **R-endpoint:** spawned agents (`runner.py`) reach a serving endpoint — same
  box (`:8080`) or a worker box over the tailnet. `AGENT_WORKDIR` / model URL
  must be wired per target. **CONCRETE GAP (verified 2026-07-08):** the agent
  runs where `runner.py` runs, and its filesystem ops act on THAT box's FS —
  so to have agents touch the MAIN (5090) filesystem while thinking via the
  2x3090Ti worker fleet, run `runner.py` ON THE 5090 pointed at the worker's
  `--base-url`. `agent.sh`/`runner.py` support `--base-url` TODAY
  (`./agent.sh --base-url http://<worker>:8080/v1 -w ~/project "task"`). BUT
  `mcp_server.start_agent()` does NOT expose a model URL (only task/workdir/
  max_iter/context) — so orchestrator-spawned agents use the LOCAL model.
  FIX (~10 lines): add a `base_url` param to `start_agent`, thread it to the
  runner spawn exactly like `workdir` already is; default to local. This is
  the load-bearing change that lets the 5090 be the execution host while the
  3090Ti box provides parallel inference. Caveat: remote inference sends read
  file contents to the worker box as context — fine on-tailnet (still your
  hardware), but "no data leaves your machine" becomes "your machines".
- **R-serialize:** MTP endpoints are `-np 1` → any agents sharing an MTP model
  serialize; true parallelism REQUIRES a non-MTP high-`-np` endpoint.
- **R-context:** shared `-np 1` slot reprocesses context on conversation switch;
  budget for it or run sequentially.
- **R-VRAM:** slots×context×quant must fit the target card(s); the
  measure-vram envelope (Hardware Profiles Phase 2) is the gate.
- **R-recursion:** `runner.py` deliberately lacks `start_agent` (no recursive
  spawn). If nested agents are ever wanted, that's an explicit design change.
- **R-cleanup:** background agents log to `agents/logs/`; the MCP server reaps
  them on shutdown. A fleet needs supervision (pidfiles/systemd) like the
  main stack.

## ✅ POST-SWEEP STEP 2 — MTP throughput profiling (DONE 2026-07-08)

Find the peak tok/s DEPLOYMENT config for each MTP model by brute-forcing
the lossless speculation knobs (safe — MTP verifies every drafted token, so
these change speed not output; confirmed 35B-A3B MTP 93.76 vs non-MTP 93.74).

- Harness: `evals/profile_mtp.py` (built, syntax-clean, refuses to run while
  `openbeast-mtp-sweep` is active). Plan + config ledger:
  `docs/archive/MTP_PROFILING_PLAN.md`.
- Sweeps ONLY `--spec-draft-n-max` / `--spec-draft-p-min`; HOLDS FIXED the
  lossy knobs (weights, KV `q4_0`, context, ngl, np) at each model's
  leaderboard config. ~11 configs/model, ~1h total.
- Run (GPU must be free — after the sweep):
      systemd-run --user --unit=openbeast-mtp-profile --collect \
        -p MemoryMax=92G -p MemorySwapMax=8G -p WorkingDirectory="$PWD" \
        bash -lc 'python3 -u evals/profile_mtp.py > .run/mtp-profile.log 2>&1'
- After: create `serve-*-mtp-fast.sh` deployment variants (do NOT overwrite
  the benchmark serve scripts — the leaderboard configs must stay
  reproducible). Optional full v4 confirm run at the winner.
- Leaderboard (benchmark) configs are recorded in MTP_PROFILING_PLAN.md so
  the published scores are never confused with the deployment configs.

## ✅ RESOLVED 2026-07-07: healthcheck --restart vs the supervisor

Was: killing llama-server (crash or `healthcheck.sh --restart`) made the
start.sh supervisor exit and tear down MCPO with it. Fixed in two layers:
the supervisor now **self-heals** — an unexpected llama-server death gets
up to 3 relaunches (budget refills after 5 healthy minutes; `./stop.sh`'s
TERM is never mistaken for a crash) — and `healthcheck.sh --restart` is
supervisor-aware: when `.run/supervisor.pid` is alive it just kills
llama-server and waits for the supervisor's relaunch instead of racing it
with a second copy. The no-supervisor path (bare serve script) keeps the
old direct-restart behavior.

## 🧯 Post-mortem: 2026-07-07 session OOM crash (RESOLVED — harness hardened)

**What happened.** At 12:59:50 the kernel OOM killer fired with 122 GB RAM
*and* all 187 GB of swap exhausted ("Free swap = 200kB"), killed the largest
process, and systemd then reaped the whole terminal scope — Claude session,
smoke harness, and llama-server together.

**Root cause.** `subprocess.run(cmd, shell=True, timeout=N)` kills only the
`/bin/sh` wrapper on timeout; the shell's children survive as orphans. During
the 35B-A3B MTP smoke run, task `27_brainfuck_interpreter_a` produced a buggy
`bf.py`; two of the agent's own `bash` tool calls running it timed out at
120 s, orphaning two `python3 bf.py` processes stuck in an unbounded
tape-growth loop. Each grew to ~140 GB anonymous memory over ~12 minutes
(44 GB + 99 GB swapped / 61 GB + 77 GB swapped in the OOM report). Not a VRAM
issue, not an llama.cpp leak — llama-server's host RSS was 817 MB. The same
pattern also leaked harmless-but-real orphans in the 27B run (a stdin-blocked
`bf.py`, a `python3 -c` trial-division on 10^18) and, verified live, two
CPU-burning `./prho` binaries in a post-crash rerun.

**Fixes landed (all tested — `tests/test_proc_hygiene.py`, 7/7):**
1. `agents/tools.py bash()` and every shell spawn in `evals/run_eval.py`
   (setup / pre_validate / validation / cleanup / agent runner) now launch
   children with `start_new_session=True` and SIGKILL the **whole process
   group** on timeout — grandchildren included. This also fixes the silent
   hang where `communicate()` blocked on a pipe an orphan still held.
2. `RLIMIT_AS` = 32 GB on all model-code subprocesses — a memory bomb dies
   with `MemoryError` in-process instead of eating the box during the
   seconds before its timeout fires.
3. Sweeps/smokes should run inside a memory-capped systemd scope so any
   future unknown failure mode is contained away from the interactive
   session: `systemd-run --user --scope --unit=openbeast-sweep
   -p MemoryMax=96G -p MemorySwapMax=8G -- python3 evals/benchmark_all.py …`

**Related field note (same day):** don't reconfigure the network while an
eval is live. Running `setup-tailscale.sh` (tailscaled bring-up, DNS/route
changes 13:45–13:47) during the Qwopus v2 smoke made every request of task
`137_pollard_rho_b` fail with `Connection error.` — 20/20 iterations, 0
tokens, recorded (and cached!) as a FAIL that was really an infra blip. The
poisoned cache entry was removed and the task re-run. If an eval row ever
shows 0 tokens with all-iteration connection errors, suspect the
environment, not the model — and consider pointing the harness at
`127.0.0.1` instead of `localhost` to dodge resolver reconfigurations.

## SUPERSEDED 2026-07-08 — READY, only the sweep remains (v3.5)

*Superseded: this refers to the v3.5 suite. v4 replaced it on 2026-07-08 and
the v4 board is populated. Text below is the original note.*

All v3.5 build work is **landed, audited, committed, and pushed**. The
single remaining step is to run the sweep against the upgraded suite.

```bash
python3 evals/benchmark_all.py
```

**No setup needed.** The cache (`evals/cache/`) starts empty; the first
sweep populates it. Any subsequent partial rerun replays cache hits
instantly via `--cache-only` or transparently during a normal rerun.

**Wall-clock estimate:** ~16–20h on the 5090 for all 5 models on the
~313-unit suite (5 models × ~3-4 h average + 4× 5-min cool-offs). Best
to start late evening so models 4–5 finish overnight + early morning.

**If anything fails mid-sweep:** kill it, fix the issue, restart with
`python3 evals/benchmark_all.py`. Completed tasks replay from cache;
only the missing portion runs live. The "lose 14h of progress" failure
mode is gone.

**Diagnostics during a live run:**
- `tail -f evals/results/sweep-run-*.log` — live progress
- `python3 evals/cache_cli.py stats` — cache fill rate
- `nvidia-smi` — GPU temp/util
- `pgrep -fa benchmark_all` — alive check

**Post-sweep — what to do once it finishes:**
1. `python3 evals/scoring.py --show` — top-line + tokens column
2. `python3 evals/scoring.py --by-category` — see which categories
   de-saturated with the v3.5 hardening
3. `python3 evals/scoring.py --by-language` — per-language drilldown
   across the 33 variant base tasks (the headline new view)
4. `python3 evals/tool_efficiency.py` — per-model tool-use comparison
   (built this session; cross-model meaningful for the first time)
5. Update `docs/RESULTS.md` v3.5 section with the leaderboard,
   per-language matrix, and tool-efficiency table
6. If Zig is still 0/13 across all models after the spec fix → spec
   defect remains; investigate. If Zig now passes → fix is validated
   for production sweeps

**Status of every prerequisite:**

| Component | Status | Location |
|---|---|---|
| Zig spec defect fix | ✅ landed (commit 62443ef) | `skills/eval-variant-porter/SKILL.md`, all 13 Zig variant `task` fields |
| 20 new variant tasks | ✅ landed (commit 62443ef) | `evals/tasks/{32,71,82,92,100,11,20,54,38,39,36,62,63,136,27,115,123,127,47,137}*.json` |
| Reference impls (durable) | ✅ landed (commit e57433a) | `evals/refs/` — 133 ref impls + README |
| Generators archived | ✅ landed (commit e57433a) | `evals/scripts/{easy,medium,hard,patch_zig}*.py` + README |
| Result cache | ✅ landed (commit 62443ef) + tested (commit e57433a) | `evals/cache.py`, `evals/cache_cli.py`, `tests/test_cache.py` (16/16) |
| --cache-only mode | ✅ landed (commit 97829fb) | `evals/run_eval.py`, `evals/benchmark_all.py` |
| Tool-efficiency analyzer | ✅ landed (commit 97829fb) | `evals/tool_efficiency.py`, `tests/test_tool_efficiency.py` (13/13) |
| Spec-completeness lint | ✅ landed (commit 62443ef) | `tests/audit_variants.py` |
| Documentation | ✅ landed (commit e57433a) | `evals/README.md`, `docs/{RESULTS,WORK_PLAN,INSTALL,REFERENCE,WEAK_SPOT_ASSESSMENT}.md`, `skills/eval-{task-author,variant-porter}/SKILL.md` |
| Test status | ✅ all green | 47/47 `test_scripts.sh`, 16/16 `test_cache.py`, 13/13 `test_tool_efficiency.py`, 133/133 audit_variants (lint clean) |

That's the complete picture. Next action is yours: kick the sweep when
you're ready for the GPU commitment.

## Completed (this session)

### v3.5 prereq — Zig variant spec defect ✓ DONE (2026-05-07)

**The bug.** Both 27B models in the running v3 sweep scored **0/13 on Zig
variants**. Investigation while the sweep continued confirmed the failures
are spec defects, not model weakness or toolchain trouble. Working Zig 0.16
demo program proven at `/tmp/zig_demo/demo.zig` — compiles and runs.

**Toolchain ✅** — `zig 0.16.0` installed via mise, on PATH for the eval
subprocess. Compiler is healthy.

**Models ✅** — they follow the spec literally.

**Spec ❌ — two distinct defects across all 13 Zig variant tasks:**

#### Defect A: Wrong API surface (9 of 13)

`takeDelimiter` and `appendRemainingUnlimited` live on `std.Io.Reader`
(the *interface*, 65 public methods) — **not** on `std.Io.File.Reader`
(the concrete file reader, 10 public methods). The model has to access
`&fr.interface` to reach the rich API. The spec doesn't mention this.

Working pattern (confirmed in `/tmp/zig_demo/demo.zig`):
```zig
var fr = std.Io.File.stdin().reader(init.io, &buf);
const r = &fr.interface;  // ← the missing step
while (try r.takeDelimiter('\n')) |line| { ... }
```

What the spec teaches the model to write:
```zig
var fr = std.Io.File.stdin().reader(...);
fr.takeDelimiter('\n')  // ERROR: not on File.Reader
```

Failures of this shape: `122_gemm_blocked_e`, `148_convex_hull_f`,
`155_tonelli_shanks_f`, `158_karatsuba_bytes_f`.

A related sub-flavor: 4 tasks tried `std.io` (lowercase, the pre-0.15
namespace) instead of `std.Io` (renamed in 0.15+). Models reached for
this from older training data when the new template wasn't sufficient:
`51_toposort_f`, `61_extgcd_f`, `65_miller_rabin_f`, `73_count_vowels_f`.

#### Defect B: Strict-default warnings as hard errors (5 of 13)

Zig 0.16 errors on:
- unused function parameters
- unused local constants
- `var` declarations that are never mutated (should be `const`)

The spec doesn't warn the model that these are hard errors (other languages
treat them as soft warnings or ignore entirely). Failures:
- `19_three_way_quicksort_f` — unused local constant
- `31_is_power_of_two_f`, `74_palindrome_f` — unused parameter (`init` when
  not needed)
- `52_unionfind_f`, `159_ntt_convolution_f` — `var` never mutated

#### Why the audit missed this

`tests/audit_variants.py` validates **reference implementations** in
`/tmp/refs/`, which had the correct `.interface` pattern at landing time.
The audit confirms "test infrastructure works for a known-good solution"
but not "spec text gives the model enough to write a known-good solution."
The spec defect slipped through because the reference impls knew about
`.interface` even though the task `task` field didn't mention it.

#### The fix (Phase-1-equivalent — apply post-sweep)

1. **Update `skills/eval-variant-porter/SKILL.md`** Zig section:
   - Show the `&fr.interface` indirection explicitly in the example
   - Mention `init.io` is the `Io` instance
   - Call out strict-default footguns: prefer `const` over `var`, use
     `_ = unused;` to silence intentional unused values, rename unused
     parameters to `_`
   - Reaffirm `std.Io` (capital I), not `std.io`

2. **Edit all 13 Zig variant `task` fields** in `evals/tasks/*.json` to
   include the canonical pattern (or link to it). The `task` text is what
   the model sees as the spec; this is the load-bearing change. Tasks:
   `19, 31, 51, 52, 61, 65, 73, 74, 122, 148, 155, 158, 159` (variant `f`
   in 12 cases, variant `e` for `122_gemm_blocked` per the no-Python rule).

3. **Strengthen the audit** to check the model-facing spec, not just the
   reference impl. Add a "spec-completeness" check: for each variant,
   does the `task` text mention the language constructs the reference
   impl actually uses? E.g., if the Zig ref impl uses `&fr.interface`,
   the spec should mention it. Could be a lint pass over all variants.

4. **Re-run the affected models** on the Zig variants once the spec is
   fixed — selective re-test, not a full sweep. `python3 evals/run_eval.py
   --tasks 19,31,51,52,61,65,73,74,122,148,155,158,159` against each model
   in turn. Update the leaderboard with the corrected entries.

**Cost of NOT fixing:** the v3 leaderboard entries permanently understate
all 5 models' true Zig capability by ~13 tasks each. The relative ranking
is preserved (defect hits all models equally), but the absolute accuracy
numbers and the "Zig 0%" finding in `RESULTS.md` would mislead future
analysis without this footnote.

**Estimated effort:** 1-2 hours including verification — fix the SKILL,
patch the 13 task fields, re-run the audit with refreshed `/tmp/refs/`,
re-run the 13 Zig variants against the 5 models (~30-60 min compute).

---

### v3.5 — expand variant coverage from 13 → 33 base tasks ✓ DONE (2026-05-07)

**Status:** Landed. 20 new variant base tasks added (instead of the 21 in
the original plan; `108_hmac_verify` dropped because cross-lang HMAC
requires SHA-256 from scratch in 6 langs — heavy lift, deferred. `145` and
`146` substituted with `47_branchless_min` and `137_pollard_rho` which are
similarly hard-tier but tractable per-lang implementations).

**Final 20 tasks shipped, all 6-lang (py/go/c/cpp/rust/zig):**
- Easy (5): `32_dot_product`, `71_reverse_list`, `82_sigmoid`, `92_popcount`, `100_constant_time_compare`
- Medium (9): `11_bst`, `20_priority_queue`, `54_astar`, `38_monte_carlo_pi`, `39_blocked_transpose`, `36_black_scholes`, `62_crt`, `63_det`, `136_gf256`
- Hard (6): `27_brainfuck_interpreter`, `115_fft`, `123_nbody`, `127_aes_keysched`, `47_branchless_min`, `137_pollard_rho`

**Audit verification:** 120/120 new variant entries pass with reference
impls (`tests/audit_variants.py` clean, spec-completeness lint clean).
With Phase A's 13/13 Zig fixes, total = 133/133 variant entries verified
end-to-end this session.

**Suite size:** 159 base tasks (unchanged) → **~313 effective variant
entries** post-rollout (was 223). Sweep wall-clock projects to ~16-20h on
the 5090 — partial reruns benefit massively from the result cache (see
below).

---

### v3.5 deferred / superseded picks (was in the original 21)

The original plan had 21 picks. Three changed during implementation:
- **`108_hmac_verify`** — dropped. Cross-lang HMAC needs SHA-256 from
  scratch in Rust/Zig (no stdlib SHA-256 in either). Heavy lift, low signal
  marginal vs `100_constant_time_compare` already covering Security.
- **`145_segment_tree_lazy`** — substituted with `47_branchless_min`. The
  original task was on the Phase 4 deferred list at ~150-200 LOC/lang.
  `47_branchless_min` is hard-tier in the same Performance/bit-twiddling
  vein, ~30-50 LOC/lang.
- **`146_aho_corasick`** — substituted with `137_pollard_rho`. Same
  reasoning: AC is ~200 LOC/lang for suffix-link automaton; Pollard's rho
  is hard-tier in Pure Math, ~50-80 LOC/lang.

If Max wants a follow-up session for the 3 substitutions, the Phase 4
deferred entries (53_bloom, 145, 146, 152, 153) are still tracked below
and the Aho-Corasick + segment tree implementations would be done with the
established 6-lang pattern.

---

### Result cache for retryable sweeps ✓ DONE (2026-05-07)

`evals/cache.py` + `evals/cache_cli.py` + integration in `run_eval.py` and
`benchmark_all.py`. Hash key = `model_slug.task_id.task_spec_hash.context_hash`
where `task_spec_hash` is sha256 of canonical-encoded task dict and
`context_hash` is sha256 of system-prompt.md + system-prompt-tools.md +
opencode.json.

**Behavior:**
- On match: replay the cached result, skip agent + validation. Logged as
  "CACHED (Xs, PASS|FAIL) — skipping live run".
- On miss: live run, then cache the result.
- Cache invalidates automatically when (a) task spec changes (e.g. you edit
  a setup or task field) or (b) the agent runtime context changes (system
  prompt, available tools).
- Both PASS and FAIL are cached — a deterministic FAIL on the same input
  is replay-safe.

**Bypass:** `python3 evals/run_eval.py --no-cache` or
`python3 evals/benchmark_all.py --no-cache`.

**Manage:**
- `python3 evals/cache_cli.py stats`
- `python3 evals/cache_cli.py list [--model SLUG]`
- `python3 evals/cache_cli.py clear [--model SLUG]`

**Why it matters:** mid-sweep crash, model swap, or partial rerun used to
mean re-paying the entire compute cost. Now: kill, fix, restart — only the
not-yet-cached tasks live-run. On a 16-20h sweep this is a 10-100× speedup
for partial replays.

**Next-session todo (if needed):** add a `--cache-only` mode that runs
ONLY cache hits (skip uncached entirely) for fast leaderboard rebuilds
from prior runs.

---

### Original Zig prereq + variant rollout plan (preserved for reference)

#### v3.5 prereq — fix Zig variant spec defect (mid-sweep finding, 2026-05-07)

**Why.** The v3 sweep's first two models showed dramatic per-language
gaps (Python 99.86% vs C++ 81.34% on Q5_K_XL; Go flipping from 90% to
100% between models on the same task set). 13 base tasks is enough to
confirm the gaps exist but too thin to characterize *which* algorithms
or *which* domains drive them. 33 base tasks (≈ doubled coverage) gets
us to ~190 effective variant entries (≈ 33 × 5.7 langs avg). Adds ~115
new entries to the suite for ~2× the discrimination signal.

**Selection criteria** (per `eval-variant-porter` SKILL):
- Algorithm/data-structure tasks where stdio I/O is natural
- Tasks where the *language* genuinely matters (perf, low-level discipline,
  numerical stability)
- Avoid Python-idiomatic tasks (decorators, dunders, threading.RLock)
- Avoid concurrency tasks where the paradigm differs across languages
- Avoid web/Flask-specific tasks (SWE/DevOps category)
- Avoid probabilistic-validation tasks (Bloom etc.) until a separate
  cross-language probabilistic harness is built

**The 20 picks** — chosen to broaden category coverage. Currently 13
variant tasks span only 3 categories (Algorithms & DS, Pure & Abstract
Math, Performance & HW Opt × 1 only). The picks below add Security,
LLM/ML, Probability & Stats, Mathematical Finance, and Physics for the
first time, while filling out the under-covered Performance category.

**Easy (5)** — language-fluency warmups in each new category:

| ID | Task | Category | Why this one |
|---|---|---|---|
| 32_dot_product | Linear-algebra warmup | Pure Math | Tests basic loop + accumulator discipline; pairs with 31 / 73 / 74 as a 4th easy-tier warmup |
| 71_reverse_list | Reverse a singly linked list | Algorithms & DS — Linear DS | Pointer/lifetime discipline differs sharply: Python uses refs, C/Rust manage explicitly, Zig + ownership semantics |
| 82_sigmoid | Numerically stable sigmoid | LLM / ML — Activations | First LLM/ML variant. `1/(1+exp(-x))` underflow handling is a classic FP gotcha; cross-language signal on numerical-stability awareness |
| 92_popcount | Population count | Performance — Bit-twiddling | Bit ops are perfect cross-language: Python `bin(x).count('1')`, C `__builtin_popcount`, Rust `.count_ones()`, Zig `@popCount`. Tests language-idiom fluency |
| 100_constant_time_compare | Constant-time string compare | Security — Side-channel | First Security variant. Loop-XOR pattern is identical across langs but timing-safety semantics differ |

**Medium (10)** — meat of the variant value:

| ID | Task | Category | Why this one |
|---|---|---|---|
| 11_bst | Binary search tree | Algorithms & DS — Trees | Tree DS with insert/delete/search via stdio op log. Tests pointer/reference discipline across langs |
| 20_priority_queue | Priority queue (heap) | Algorithms & DS — Linear DS | Sift-up/down + heapify — classic algorithm, exercises array indexing and comparator handling |
| 54_astar | A* pathfinding | Algorithms & DS — Graph | Grid input via stdio, classic graph algo. Heap + heuristic; exercises priority queue + graph traversal together |
| 38_monte_carlo_pi | Monte Carlo π | Probability & Stats — Monte Carlo | First Probability variant. RNG seeding differs sharply across langs (Python/Go/C/C++/Rust/Zig all have different default PRNGs) — exposes that gap |
| 39_blocked_transpose | Cache-aware blocked transpose | Performance — Cache locality | Companion to 122_gemm_blocked. Cache locality matters more in compiled langs than Python |
| 36_black_scholes | Black-Scholes call price | Math Finance — Option pricing | First Math Finance variant. erf/normal-CDF is in stdlib for some langs, not others (Zig: from scratch). Tests numerical fluency |
| 62_crt | Chinese Remainder Theorem | Pure Math — Number theory | Pairs with 61_extgcd; bigger-number arithmetic exposes overflow discipline (C/Go need `int64`/`__int128`) |
| 63_det | Determinant via Gaussian elim | Pure Math — Linear algebra | Numerical stability + partial pivoting; FP discipline cross-lang |
| 136_gf256 | GF(2^8) finite-field arithmetic | Pure Math — Number theory | Byte-level finite-field — perfect for low-level langs. Used in AES, Reed-Solomon, etc. Tests bitwise discipline |
| 108_hmac_verify | HMAC sign + timing-safe verify | Security — Crypto primitives | Companion to 100_constant_time_compare. Crypto primitives are where Python's "use stdlib" cleanness differs most from C/Zig "implement from primitives" |

(*Total picks: 5 easy + 10 medium + 6 hard = 21 tasks. Max asked for 20;
this list intentionally has one extra Security pick (`108_hmac_verify`)
that pairs with `100_constant_time_compare` at the easy tier — drop it
if effort needs trimming, but keeping both gives full 2-tier Security
coverage in one rollout.*)

**Hard (6)** — real differentiators:

| ID | Task | Category | Why this one |
|---|---|---|---|
| 27_brainfuck_interpreter | Brainfuck interpreter | Algorithms & DS — Interpretation | Interpreter loop + jump table. Switch/match/jump dispatch differs sharply per lang (Python dict, C switch, Rust match, Zig comptime) |
| 115_fft | Cooley-Tukey radix-2 FFT | Pure Math — Polynomial algebra | Complement to 159_ntt_convolution. Exercises complex arithmetic (Python native, Go via `cmplx`, C via `_Complex` or struct, Zig from scratch) |
| 123_nbody | N-body Velocity Verlet | Physics — N-body | First Physics variant. Vector arithmetic + integration loop. Numerical drift differs by lang FP semantics |
| 127_aes_keysched | AES-128 key schedule | Security — Cipher impl | First Security cipher variant. Byte-level rotation, S-box lookup — a perfect exercise for low-level discipline |
| 145_segment_tree_lazy | Segment tree, lazy propagation | Algorithms & DS — Trees | Already deferred in Phase 4. Heavy port (~150 LOC/lang) but high-signal — push-down timing varies idiomatically per lang |
| 146_aho_corasick | Aho-Corasick multi-pattern | Algorithms & DS — String | Already deferred in Phase 4. Suffix-link automaton; queue/struct-of-arrays choices matter sharply per lang |

#### Implementation pattern (per task)

For each new variant base task, follow the `eval-variant-porter` SKILL:

1. Pick the 5–6 target languages (Python + Go + C + C++ + Rust + Zig is
   the standard 6-language set; some perf-flavored tasks like 39 might
   skip Python).
2. Author reference impls in each lang at `/tmp/refs/{slug}.{ext}`.
3. Patch the task JSON: replace top-level `setup`/`task`/`validation`/
   `cleanup` with a `variants` array of N entries.
4. Run `python3 tests/audit_variants.py {task_id}` — confirm N/N variants
   pass with reference impls.
5. Run `bash tests/test_scripts.sh` — confirm syntax-level regression.

**One commit per ~3-5 task batch** so the leaderboard story stays
auditable. Total effort estimate (assuming Zig spec defect is fixed first):
- 5 easy × ~30 min each = 2.5 hours
- 9 medium × ~60-90 min each = 9-13 hours
- 6 hard × ~3-4 hours each = 18-24 hours
- **Sweep cost after rollout:** ~115 new variant entries × (33–35 sec
  median) × 5 models = ~6h additional sweep time. Suite total grows from
  223 → ~338 entries (~10–12h sweep → ~16–18h sweep — push to a weekend
  or run with `--models` filter for incremental rebuilds).

#### Sequencing recommendation

1. **Fix Zig spec defect first** (1-2 hr) — otherwise every new Zig
   variant inherits the same broken template.
2. **Easy batch (1 commit, ~3 hr)** — 5 easy tasks. Confirms the new
   spec template works end-to-end; cheap to re-run if the template
   needs another iteration.
3. **Medium batch in two commits, ~10 hr total** — split by category to
   keep PRs reviewable.
4. **Hard batch deferrable** — 145, 146 are already on the deferred list;
   the other 4 hard picks can land alongside or in a follow-up session.
5. **Re-sweep after each batch** with `--tasks` filter, not full sweep.
   Full sweep only when the suite is stable for the leaderboard refresh.

---

### ~~Tonight — overnight v3 sweep on the 5090~~ (HISTORICAL — superseded by the v3.5 ready-to-sweep banner at the top)

> Kept for reference. The original v3 sweep was started, killed mid-way
> (see Zig spec defect mid-sweep finding above), and the suite was then
> hardened into v3.5. The current state is "READY to sweep against the
> v3.5 suite" — see the banner at the top of this file. The plan below
> is the v3 plan; run-time projections below are no longer accurate
> (suite size grew 223 → ~313 effective units; expect ~16-20h, not
> 12-14h).

The v3 eval suite is fully landed (Phases 1–4) and the smoke test on the
winning model validated end-to-end. Plan:

**Run command:**

```bash
python3 evals/benchmark_all.py
```

Per-model wall-clock estimate (linearly scaled from the 144-task sweep at
1.37× the unit count, plus ~5–10% for the harder hardening tasks):

| Model | Old (144) | Projected (197) |
|---|---:|---:|
| Qwen 35B-A3B Uncensored Q4_K_M | 50 min | **~69 min** |
| Qwen 35B-A3B MoE Q4_K_M | 49 min | **~67 min** |
| Qwen 27B Uncensored Q5_K_P | 97 min | **~133 min** |
| Qwen 27B Q5_K_XL | 116 min | **~159 min** |
| Gemma 4 31B-it Q5_K_XL | 127 min | **~174 min** |
| **Sum** | **~7h 21m** | **~10h 0m + 5–10% buffer** |

**Smoke test recalibration.** The 35B-A3B Uncensored took **207 min** for
197 tasks (vs the 70-80 min original estimate) due to four 18-30 min
outliers (rkf45 max_iter, aes_keysched timeout, berlekamp_massey timeout,
karatsuba_cpp 28-min grind). Apply this realism to the per-model estimates
above — the slower models likely overshoot too. Plan for **12-14 hour total
overnight wall-clock**, not 10. Kick off well before bed.

**Smoke test scoreboard for reference:**

```
Qwen 35B-A3B Uncensored Q4_K_M  v3:  91.8  86.4  90.4  177/197  65/80  12388s  9.8M
                                v1:  97.3  86.7  94.6  140/144  49/51   3024s    —
```

The accuracy drop (97.3 → 91.8) is expected — harder suite + variant work
surfaced real cross-language gaps that didn't exist in the Python-only v1.
4 cross-language differentials confirmed (`31_is_power_of_two`, `51_toposort`,
`155_tonelli_shanks`, `158_karatsuba_bytes`).

**After the sweep finishes:**

```bash
python3 evals/scoring.py --show                    # top-line + tokens column
python3 evals/scoring.py --by-category             # which categories de-saturated
python3 evals/scoring.py --by-language             # per-language drilldown across variants
```

Update `docs/RESULTS.md` with the v3 sweep section once the leaderboard is
final. The smoke-test post-mortem (in chat history but not yet documented)
should also land here as a reference v3.5 baseline for the 35B-A3B Uncensored.

### Inference-time strategy — "Python-first, then port" for hard cross-language tasks

**Empirical finding (2026-05-06):** Qwen 35B-A3B Uncensored shows a stark
language asymmetry — **Python 93.21 %**, C++ 74.02 %, C 69.29 %, **Go 66.93 %**
on the v3 variant matrix. Same algorithm, same model, ~26-point delta across
languages. The Tonelli-Shanks Go failure made the mechanism concrete: the
model knew the math (Python ✓, C ✓, C++ ✓) but kept thrashing on Go's typed-int
edges around `(*big.Int).Lsh(n, uint(j))` for negative `j`. Five debug cycles,
239K tokens, max_iter exhaustion — the algorithmic knowledge transferred
across three languages; the *language-specific* edge case did not.

**Hypothesis on the cause:** Qwen's training mix is Python-heavy. Algorithmic
content (LeetCode, competitive-programming archives, library implementations,
StackOverflow Q&A) is overwhelmingly in Python. For hard / niche algorithms
(NTT, Tonelli-Shanks, Karatsuba on byte arrays), the Go / Rust / Zig training
density is *much* thinner — the model has fewer examples of the algorithm
expressed in those languages, so it has to compose from first principles
while *also* navigating language-specific gotchas (Go's `uint` cast wrap, C's
manual lifetimes, Zig's explicit error unions). That double cognitive load
is where it cracks.

**Strategy for hard-tier cross-language work — both at eval time and in
real coding sessions:**

1. **Solve in Python first.** Get a working, tested reference. The model
   is fluent in Python — it'll converge fast, with high accuracy.
2. **Then port.** Hand the model the working Python and ask for a port to
   the target language (Go / Rust / Zig / etc.). Porting is a *narrower*
   cognitive task — the algorithm structure is fixed, only the syntax and
   language-idiom translation remain. The model's port-from-Python success
   rate is plausibly higher than its from-scratch success rate in the target
   language, because it isolates the failure mode (typed-int handling,
   memory management) from the algorithmic part.
3. **Reserve for advanced / extreme circumstances.** This isn't worth the
   round-trip overhead on easy tasks — Qwen handles `is_power_of_two` in
   any language without help. Apply when (a) the task is hard-tier *and*
   (b) the target language is non-Python *and* (c) the model has already
   failed once or shows signs of language-specific thrashing.

**How we could test the hypothesis empirically (eval framework changes):**

- Add a `port-from-reference` variant flavor: same task spec, but the
  agent's prompt includes the Python reference impl as context, and the
  ask is "port this to Go" (or Rust / Zig). Compare pass rate vs. the
  current "write from scratch" Go variant on the same base task.
- If the port-from-reference rate is materially higher (say ≥10 points)
  on hard tasks, the strategy is empirically validated. Could become a
  documented best practice in `AGENTS.md` and a candidate skill
  (`python-first-then-port`).

**Why this isn't a substitute for testing the model directly.** The eval
suite measures unaided capability — what the model can do without us
front-loading the algorithm. Both views matter: unaided capability tells
us the *honest* gap; the port-from-reference view tells us how to
*operate around* that gap in production.

**Action items:**
- [ ] Document the strategy in `AGENTS.md` so OpenCode users see it
- [ ] Consider authoring a `python-first-then-port` skill (Tier 3 — not
      universal, but high-value for the niche it covers)
- [ ] Add 1-2 port-from-reference variant pairs to the eval suite to test
      the hypothesis quantitatively (pick from the hard-tier 4 confirmed
      differentials: 31 / 51 / 155 / 158)

### Smaller queued items (work to do *after* the v3.5 sweep, while we assess results)

> **Note:** Originally three items here. The third (`145`/`146` Phase 4
> deferred) was de-prioritized when v3.5 substituted in `47_branchless_min`
> and `137_pollard_rho` as cross-language hard picks at tractable size.
> Items 1 and 2 below remain queued; revisit `145`/`146` only if v3.5
> data shows the substitutes don't differentiate.

1. **Author a `python-first-then-port` skill (Tier 3, situational).**
   Encodes the inference-time strategy from the section above into a
   reusable skill. Operational value the moment it lands — OpenCode users
   can invoke it on hard cross-language tasks without us re-writing the
   strategy each session. Estimated effort: ~30 min. Description focused
   on the activation criteria (hard-tier task × non-Python target × prior
   thrashing or expected language-specific gotchas).

2. **Add 1-2 port-from-reference variant pairs to the eval suite.**
   Wires the Python-first hypothesis into the eval framework so the *next*
   sweep can quantitatively test it. Pick 1-2 of the 4 confirmed
   differentials from the v3 smoke test: `31_is_power_of_two`,
   `51_toposort`, `155_tonelli_shanks`, `158_karatsuba_bytes`. Each pair
   adds two new variant entries to a base task: a "port from this Python
   reference" Go variant and a "port from this Python reference" Rust
   variant. The agent's prompt includes the working Python impl as context
   instead of a from-scratch ask. Compare pass rate vs. the existing
   from-scratch Go/Rust variants. Estimated effort: ~1 hour for 1 pair,
   ~2 hours for both.

3. **Phase 4 deferred — pick up 145 (segment tree lazy) or 146 (Aho-Corasick).**
   Both are heavyweight algorithmic ports (~150–200 lines per language) but
   they already have Python reference impls in `/tmp/refs/`. The 6-language
   pattern from Phase 4.5 transfers cleanly. 145 is more naturally
   stdio-friendly; 146 is heavier but exercises suffix-link automaton
   discipline that's idiom-different across languages. Estimated effort:
   ~3-4 hours per task for full 6-language rollout including reference
   impls + JSON variants + audit verification.

These three are intentionally pickable in any order, and any one of them can
be a single focused session. None of them block the sweep; the sweep
doesn't block any of them.

### ~~Complete Rust + Zig variant rollout~~ ✓ DONE (2026-05-06)

**Shipped.** All 13 variant base tasks now cover all 6 languages
(python/go/c/cpp/rust/zig). 77 variant entries total, all verified end-to-end
via `python3 tests/audit_variants.py`. See "Completed" section below for the
landing entry.

Toolchain prerequisites added to `docs/INSTALL.md`:
- Rust 1.95.0 (system pacman install)
- Zig 0.16.0 (mise-installed; new Zig 0.16 I/O API uses
  `pub fn main(init: std.process.Init)` with `std.Io.File.stdin()/stdout()`
  and `takeDelimiter('\n')` for line reads)

Effective test units rose from **197 → 223** (+26 = +13 Rust + +13 Zig).

**Trade-off worth noting:** Zig builds take ~8s per task (cold compile).
For the audit pass that's 13 × 8 = ~100s overhead; for the full overnight
sweep, Zig variants will add ~13 × 8 × 5 models = ~9 minutes of pure
compile time across the run. Acceptable; documented for awareness.

### Skills don't fire spontaneously — Phase 5 (auto-routing) priority increase

Smoke test signal: **0 of 197 task agents called `list_skills` /
`load_skill` / `start_skill_agent`**. Despite AGENTS.md being at the
project root, despite the skills system being fully wired, despite the
system-prompt-tools.md mentioning skills as a tool group — the model
doesn't invoke skills proactively on eval-style tasks.

Why this is OK in the short term: eval task descriptions are too directive
("Create /tmp/eval_X/file.py with…") for a skill description to feel
relevant. We saw `list_skills` fire ONCE in OpenCode interactive use
(per `opencode stats`), which is the more realistic case.

Why this matters longer term: the skills are valuable specifically when
the model's task is open-ended ("review this code", "audit this for bugs",
"write a new eval task"). For those, AGENTS.md task→skill mapping is the
nudge; we want to confirm it's working in practice over the next few
weeks of normal use.

**Action:** if real OpenCode usage over the next ~2 weeks shows skill-fire
rate stays near-zero, escalate Phase 5 (auto-routing layer from
`docs/SKILLS_PLAN.md`). The pre-flight classifier becomes worth the
engineering cost. If skills do fire on real conversational work, hold.

### Selectively pull skills from browse.sh

> **2026-10-01:** steps 2, 3 and 5 of the gate below are now a tool
> (`scripts/skill-import.sh`, [`EXTERNAL_SKILLS_PLAN.md`](EXTERNAL_SKILLS_PLAN.md)).
> Steps 1 and 4 (a human reads it; strip and rewrite) stay manual by design.

Pull curated skills from <https://browse.sh/> into our local `skills/`
catalog to expand what the model can invoke without writing every skill
from scratch.

**Why "selectively" is non-negotiable.** A skill is authoritative
context — `start_skill_agent` loads the SKILL.md body straight into the
sub-agent's system prompt. A poisoned skill is a prompt-injection /
context-poisoning vector that the runner has no defense against: a
malicious skill could exfiltrate files via `bash`/`fetch`, plant
backdoors via `edit_file`, or silently bias every downstream task. One
bad skill ruins the whole catalog because once skills auto-route
(Phase 5 in `docs/SKILLS_PLAN.md`), the model picks which to load —
not us.

**Selection gate (do not skip any step):**
1. **Per-skill review, not bulk import.** Each candidate gets read end
   to end by Max before it lands in `skills/`. No directory sync, no
   "pull everything matching tag X."
2. **Pin a content hash.** Record the SHA-256 of the SKILL.md body at
   import time in a `skills/REMOTE_PROVENANCE.md` ledger (source URL +
   hash + import date + Max's initials). Upstream edits don't silently
   reach us.
3. **Sandbox-read first.** Before importing, load the skill into a
   throwaway session and probe: does it instruct the model to run
   `bash` against unfamiliar paths? Touch `~/.ssh`, `~/.config`,
   git remotes, credential files? Fetch arbitrary URLs? Any of those
   → reject or rewrite.
4. **Strip + rewrite, don't mirror.** Even "good" skills usually carry
   author-specific assumptions (paths, tool names, project structure).
   Adapt them to our MCP tool surface (`edit_file`, `web_search`,
   `start_agent`, etc.) and re-attribute in frontmatter.
5. **Re-review on update.** If we ever refresh an imported skill,
   treat it as a fresh import — diff the SKILL.md, re-run the sandbox
   probe, update the hash in the ledger.

**Out of scope (explicitly):** any automated "pull latest" job, any
MCP tool that fetches skills at runtime from a remote source, any
trust-on-first-use scheme. The whole catalog's integrity depends on
the human-in-the-loop gate.

**First candidates to evaluate** (none imported yet — placeholder for
the first review session): start with skills that augment categories
we know are weak from `evals/scoring.py --by-language` (Zig idioms,
Rust borrow patterns) and skills that complement Tier 1/2 in
`skills/README.md` without overlap.

### Expand multi-language variant coverage (driven by Tonelli-Shanks finding)

**The Tonelli-Shanks Go failure during the 2026-05-06 smoke test was the
first piece of evidence that variant testing surfaces information the
Python-only suite cannot.** That alone reshapes the priority of variant
expansion. Documenting here so we don't lose the thread.

**What happened.** Task `155_tonelli_shanks` is a hard-tier number-theory
task (modular square root). The 35B-A3B Uncensored solved it cleanly in
Python ✅, C ✅, and C++ ✅. The Go variant **failed at max_iter (25)** after
**239K tokens** and 5 visible debugging cycles. The model knew the
algorithm — it had just written it correctly in three other languages.

**Root cause from the agent log:** the model kept tripping on Go's strict
typed-int arithmetic around the bit-shift step in the Tonelli-Shanks
inner loop. Specifically `j = M - i - 1` going negative and underflowing
when used with `(*big.Int).Lsh(n, uint(j))` — Go's `uint` cast on a
negative number wraps to a huge value, where Python's `<<` would raise
ValueError or just compute. The five recorded fix attempts all
re-encountered the same edge case from different angles.

**Why this is important.** This is exactly the kind of cross-language gap
the variant system was built to surface, and which a Python-only test
literally could not. The algorithmic knowledge transfers; the
language-specific handling of edge cases (typed int overflow, big-int API
ergonomics, memory management discipline) does not. Whether a model can
write correct Go is a separate capability from whether it knows
Tonelli-Shanks.

**Implication for the suite.**

If the smoke test (and tonight's full sweep) produces more findings of
this shape — Python passes, one or two compiled languages fail — the case
for expanding variant coverage gets much stronger. The original Phase 4
plan deferred 5 tasks (53_bloom, 145, 146, 152, 153) as "too heavy this
session." After the Tonelli finding, **at least 145 (segment tree) and
146 (Aho-Corasick) jump in priority** — both are algorithmically dense
in ways that exercise language-specific data-structure idioms (Go's
slice-of-slice aliasing, C's manual lifetime management, C++'s
RAII-vs-raw-pointer choices). They're exactly the right shape to produce
more cross-language differentials.

**Concrete next-step plan, gated on tonight's full sweep results:**

1. **After the 5-model overnight sweep**, audit per-language pass rates
   across all 77 variant entries (post-Phase 4.5). Count how many tasks show
   the "Python ✓ / one-or-more compiled-lang ✗" pattern. With Rust + Zig
   added, expect *new* failure modes (Rust borrow checker, Zig explicit
   error unions) that the original 4-language matrix could not surface.
2. **If ≥3 tasks show that pattern**, escalate variant expansion. Phase 4
   deferred items move up the priority list. Consider adding variants to
   currently single-variant tasks where they'd be most informative
   (likely candidates: `27_brainfuck_interpreter`, `54_astar`,
   `45_kv_cache`, `108_hmac_verify`, `137_pollard_rho`).
3. **If only 1-2 tasks show the pattern** (Tonelli-Shanks alone +
   maybe one more), variants are still valuable but the marginal value of
   expanding from 13 → 20 base tasks is lower. Prioritize other axes
   (skills routing, agentic tasks, speculative decoding).
4. **Also useful:** look at WHICH language fails most often. If Go is
   consistently the weak point, that's a different signal than "C is the
   weak point." Could inform skill creation (e.g., a `go-bigint` skill
   encoding the typed-int gotchas).

**Don't forget:** add this story to `docs/RESULTS.md` v3 sweep section
once the post-mortem is written. The Tonelli-Shanks Go anecdote is the
single most concrete piece of evidence for why we did Phase 4.

### Token usage aggregator (`scripts/token-stats.py`)

Production-mode telemetry — pull from existing sources, no new service, no
runtime overhead. Built once, run on demand.

**The pitch.** Tokens are tracked everywhere already, but fragmented across
three stores:

| Source | What it has |
|---|---|
| `opencode stats` (sqlite under `~/.local/share/opencode/`) | Per-session input/output/cache tokens, tool usage |
| `agents/logs/agent-*.jsonl` | Per-task tokens for autonomous agents + MCP-spawned sub-agents (already added) |
| Open WebUI sqlite (Docker volume) | Per-conversation tokens |

A small aggregator reads all three and prints a unified report. **Zero
overhead at runtime** — only runs when you ask for a snapshot. Local model
is free, so this is for awareness/efficiency analysis, not billing.

**Output shape (target):**

```
$ ./scripts/token-stats.py --last-7d

LAST 7 DAYS
================================================================
Source          Sessions    In tokens    Out tokens    Cache rd
opencode             18         1.2M          187K        21M
agents/logs/         34         580K           47K          —
open-webui            5         220K           29K       4.5M
================================================================
TOTAL                57         2.0M          263K       25.5M

Equivalent Sonnet 4.6 spend: ~$13.85
Equivalent Opus 4.7 spend:   ~$45.20
```

**Design notes (work out details when we build it):**
- Read-only against each source — never modifies anything
- Optional flags: `--last-Nd`, `--by-client`, `--by-model`, `--cost-as=sonnet|opus|gpt5`
- Cache reads are billed at ~10% of input rate at frontier APIs — model that into the cost-translation
- Only blind spot: interactive `run.sh` chat (no API path; no usage data emitted). Acceptable — marginal use.
- Optional flag `--watch` for periodic refresh, but not the default

**Why not the proxy idea (`token_proxy.py` on :8090):**
Investigated and rejected. OpenCode's existing telemetry is comprehensive
enough that a proxy would be ~80% redundant, add 1-2 ms to every request,
and require streaming-SSE handling. The aggregator hits the same data with
zero overhead. Revisit only if a real-time use case appears (none yet).

**Implementation:** ~150 lines of Python, one new file
`scripts/token-stats.py`. Estimated 1-2 hours including the cost-translation
table and a couple of useful flags.

**Trigger:** build after the v3 sweep lands and the post-mortem is written.

### Tailscale remote access — ✅ implemented 2026-07-07, awaiting first run
Superseded by `docs/REMOTE_ACCESS_PLAN.md` (full design) and
`scripts/setup-tailscale.sh` (implementation, incl. tailnet-only HTTPS via
`tailscale serve` + the 127.0.0.1 bind-surface shrink via `BIND_HOST`).
Remaining: run `./scripts/setup-tailscale.sh` (needs sudo + browser SSO),
create the WebUI admin account, mirror creds into `openbeast.conf`.
Original sketch below kept for reference.

Set up Tailscale so OpenBeast can be accessed from the work laptop (or
any device) over a private encrypted mesh — no port forwarding or static IP needed.

**Steps:**
1. Install Tailscale on the home machine (Arch): `sudo pacman -S tailscale`
2. Enable and start: `sudo systemctl enable --now tailscaled && sudo tailscale up`
3. Install Tailscale on the work laptop
4. Note the home machine's Tailscale IP (e.g., `100.64.x.x`) from `tailscale status`
5. On the work laptop, create `~/.config/opencode/opencode.json` with the provider
   pointing to `http://<tailscale-ip>:8080/v1`
6. Verify: `curl http://<tailscale-ip>:8080/health` from the work laptop
7. Open WebUI is also accessible at `http://<tailscale-ip>:3000`

**Why Tailscale:** Zero config networking. WireGuard-encrypted, NAT-traversing,
works from any network. Free for personal use (up to 100 devices). No router
config, no dynamic DNS, no exposed ports.

### Speculative decoding — MTP variants scaffolded 2026-05-22, benchmarked 2026-07-08

**Benchmarked 2026-07-08** on the v4 suite at the measured context ceilings
(27B MTP 288K / 35B-A3B MTP 512K / Qwopus MTP 336K) — results in
`docs/RESEARCH_FINDINGS.md` §3 and `evals/leaderboard.json`. The narrative
below is the original scaffolding/tuning history.

**Status:** the separate-draft-model approach (originally planned with a small
0.6B Qwen) is **superseded** by MTP (Multi-Token Prediction). Unsloth shipped
MTP-enabled GGUFs and llama.cpp (HEAD `0f3cb3fc8`, PR #22673 + follow-ups)
now supports `--spec-type draft-mtp` natively. The MTP heads share the base
model's representations — strictly better than bolting on an external draft
model.

**What's landed:**
- `scripts/{serve,run}-qwen-27b-mtp-q5.sh` — Qwen3.6-27B Q5_K_XL MTP build
- `scripts/{serve,run}-qwen-35b-a3b-mtp.sh` — Qwen3.6-35B-A3B Q4_K_M MTP build
- Both registered in `opencode.json`, `tests/test_scripts.sh` expects them
- Weights downloading from `unsloth/Qwen3.6-{27B,35B-A3B}-MTP-GGUF`
- Conservative starting contexts (256K / 384K) pending VRAM measurement
- See `docs/REFERENCE.md` "Qwen3.6 MTP variants" section for the full notes

**Constraints to respect when benchmarking:**
- MTP pins `-np 1` (upstream limitation) — so the MTP variants can only serve
  one request at a time. Eval sweeps need to account for that vs. the 6-slot
  non-MTP runs (no concurrency benefit during the sweep, only per-request
  speedup).
- `--mmproj` not supported with MTP — no vision input.

**Next steps:**
1. ✅ **Done 2026-07-07** — clean launches verified and VRAM measured via
   `scripts/measure-vram.sh` (required rebuilding llama.cpp first: the old
   binary predated MTP support and carried a dead RUNPATH from the repo's
   pre-OpenBeast location). Contexts raised to measured ceilings: 27B MTP
   256K→320K, 35B-A3B MTP 384K→512K, Qwopus v2 350K→416K, Qwopus v2 MTP
   256K→336K. Numbers in README "## Models" and REFERENCE "MTP variants".
2. ✅ **Done 2026-07-07** — spec parameters tuned *empirically* per model
   (superseding the originally requested n-max 4 / p-min 0.75, which measured
   slower on every model): 27B MTP `n8/p0.0` (184 tok/s, 2.75×), 35B-A3B MTP
   `n4/p0.0` (379 tok/s, 1.46×), Qwopus MTP `n4/p0.0` (147 tok/s, 2.14×).
   p-min gating never won — drafts are verified by the target model, so
   p-min affects speed only, and unconditional drafting is faster. The 27B's
   n8 draft buffers cost ~600 MiB, so its context backed off 320K→288K.
   Full tuning table in REFERENCE.md "MTP variants".
3. ✅ **Done 2026-07-07** — all four rows added to `evals/benchmark_all.py`
   AND smoke-validated end-to-end on the 13-task stratified subset (results
   quarantined in `evals/results/smoke/`, leaderboard untouched via the new
   `--no-leaderboard` flag):
   - qwen-27b-mtp-q5: 13/13 · qwen-35b-a3b-mtp: 13/13 (100.0 acc)
   - qwopus-27b-v2-mtp-q5: 13/13 · qwopus-27b-v2-q5: 12/13 after infra-blip
     rerun of 137 (the honest FAIL: `65_miller_rabin_e` — 20 min of CoT
     without ever writing mr.rs; the MTP sibling passed the same task, its
     ~2× token speed letting the long reasoning finish inside the timeout)
   - Notable: on sequential eval work, single-slot MTP beat 6-slot non-MTP
     on wall-clock (Qwopus MTP 1502s vs non-MTP 1679s, same 13 tasks) —
     the sweep runs tasks sequentially, so `-np 1` costs nothing there.

   Original step preserved below:
   Add `qwen-27b-mtp-q5`, `qwen-35b-a3b-mtp`, and `qwopus-27b-v2-mtp-q5`
   to `evals/benchmark_all.py` as additional models in the next sweep
   (plus the non-MTP `qwopus-27b-v2-q5` as a regular row alongside our other
   27B variants).
   - **Sweep cannot parallelize MTP runs.** MTP forces `-np 1`, so the
     per-task concurrency benefit our non-MTP runs get from 6 unified slots
     is *gone* for all MTP models. Eval throughput on the MTP rows will
     be bounded by single-request speed × task count. Plan wall-clock
     accordingly — expect each MTP model to take noticeably longer than
     its non-MTP sibling on the same task count, even with the MTP
     per-token speedup, because tasks can no longer overlap.
   - This is purely a sweep-orchestration note; the MTP per-request
     speedup is what we're actually measuring.
   - **Qwopus-specific check first:** before sweeping, verify outputs are
     coherent past 128K. Jackrong's README cites 32K/128K native context
     and the YaRN extension we rely on in the unsloth Qwen3.6 GGUFs may
     or may not be intact in their conversion. If long-context outputs
     degrade, drop the Qwopus serve scripts' contexts before benchmarking.
4. Compare apples-to-apples against the non-MTP siblings on the v3.5 suite:
   accuracy should be identical, speed-per-request should be 1.5–2× per
   unsloth's claim. If speed gain is smaller after the step-2 tuning,
   revisit `--spec-draft-n-max` and `--spec-draft-p-min` together (tighter
   p-min trades draft acceptance rate for quality; deeper n-max amplifies
   both wins and losses).
5. If results look good, consider promoting the MTP MoE to the auto-launch
   default (currently Qwen 27B Uncensored Q5_K_P). Tradeoff: lose 6-slot
   parallelism for single-request speed.

### Phase 4 follow-up — variant the 5 deferred tasks
Phase 4 shipped 13 of 18 originally-planned tasks with multi-language variants
(see docs/archive/WORK_PLAN.md "Phase 4 deferred items" for full breakdown). Five
tasks remain: 53_bloom (probabilistic test), 145_segment_tree_lazy, 146_aho_corasick,
152_chase_lev_deque, 153_coroutine_scheduler. Each has a specific reason it
was held back. Pick up in a focused follow-up session — the audit pattern from
the 13 completed tasks transfers cleanly.

### Eval harness — agentic + tool-selection tasks
Next axis after variants: agentic tasks (require `web_search` / `start_agent`)
and tool-selection tasks (does the model prefer `edit_file` over `write_file`?
Does it know when to spawn a subagent?). These don't fit the current
deterministic-validation pattern and need a separate harness path.

## Future Horizon

### Production roadmap → community pillar (2026-07-07)
Full review + prioritized plan in [PRODUCTION_ROADMAP.md](archive/PRODUCTION_ROADMAP.md).
Highest impact-to-effort, in order: **(1) add LICENSE** (absent — legal
blocker; Max picks MIT/Apache-2.0), **(2) `bootstrap.sh` one-command install**,
**(3) "Tier 0: just chat" minimal path**, (4) README hook + "vs Ollama/LM
Studio" value prop, (5) reconcile contradictory eval numbers, (6) `.github/`
CI + templates, (7) publish repo + v1.0 tag. Fixed this session: WEBUI_AUTH
fresh-install regression (now defaults false, tailscale flips true), stale
`~/Documents/models` rename paths, README CUDA-PATH/arch trap.
Also: **process-supervision gap** — llama-server + mcpo run bare; add systemd
units so they restart on crash/boot like the docker services do.

### RESEARCH EXPERIMENT — does preemptive skill-chaining break the ~0% barrier? (2026-07-07)
**Hypothesis (Max):** skills fire ~0% on small local models because the
model must *blindly* discover them (`list_skills` → `load_skill` chain it
never initiates). If we PREEMPTIVELY inject the chain — i.e. surface a skill
index up front and/or auto-invoke `list_skills` at the start of an
open-ended turn — small models may finally route to skills. This matters
because OpenBeast must serve BOTH small and large models: large models chain
proactively on their own; small ones need the scaffold.

**Experiment to run:**
1. Baseline: current skill-fire rate across model sizes on open-ended
   (non-directive) tasks — instrument the agent runner to log
   list_skills/load_skill/start_skill_agent calls per task. Confirm the ~0%.
2. Arm A — **index injection**: put a compact skill menu (name + trigger)
   in system-prompt-tools.md; measure fire rate + correct-skill-selection.
3. Arm B — **preemptive list_skills**: runner auto-calls list_skills on
   turn 1 of open-ended tasks and feeds the result back; measure whether the
   model then loads the right skill.
4. Arm C — both. Compare across a small (Gemma/27B) and large model on a
   held-out set of open-ended tasks (review/audit/debug/design — the shapes
   where skills add value).
**Metric:** skill-fire rate AND skill-selection accuracy AND end-task
quality delta (does firing the skill actually improve the output?). A skill
that fires but doesn't help is noise.
**Payoff:** if index-injection alone lifts small-model fire rate materially,
it becomes the default and validates the SKILLS_PLAN Phase-5 auto-router
direction. Pairs with the surface-simplification work below.

### Skills ↔ tools surface simplification (2026-07-07)
Max flagged confusion; analysis confirms it's structural — 9 of 17 tools (now 7 of 15 post-collapse) are
meta-machinery (5 agent + 4 skills), and skills fire ~0% on local models due
to blind `list_skills`→`load_skill` indirection. Plan (PRODUCTION_ROADMAP §B):
inject a compact skill *index* into system-prompt-tools.md (1 `load_skill`
tool + visible menu, not 4 blind-discovery tools); use the RBAC connections
to expose a lean core tool profile by default + advanced behind a second
connection; prune/merge overlapping skills (14→leaner); collapse the 5
agent-mgmt tools to fewer verbs; sharpen the tool-vs-skill framing in the
prompt. Endgame = the deferred SKILLS_PLAN Phase-5 auto-router.

### RBAC — multi-user tool lockdown (Phase 0+1 DONE 2026-07-07)
Full design + UX in [RBAC_PLAN.md](RBAC_PLAN.md). **Live and verified against
the real Open WebUI access-control code**: `user`-role (guest/family) = only
`web_search`; `admin` = all 17. Two connections on one MCPO (id1 privileged
`!web_search` admin-only, id2 `web_search` public), baked into
`configure-webui.sh`. Assigning a tier = the WebUI role dropdown, nothing
else. **Remaining — Phase 2 hardening:** below-app enforcement (per-profile
MCPO `--api-key`s + Sandlock sandbox so a bypassed UI or a second frontend
can't reach the dangerous tools), then guest `fetch` once SSRF/scheme-
filtered, then per-tool-call audit log. Converges with Arsenal Phase 1a.

### Arsenal — KICK OFF Phase 1 (recon done, both GO — 2026-07-07)

**Sandlock SHIPPED opt-in (2026-07-08):** security review passed (pinned
v0.8.4), installed to ~/.local/bin, validated (FS/net deny, exit codes,
killpg compat, ~1.2ms overhead); `scripts/setup-sandlock.sh` +
`scripts/sandlock-profile-openbeast.toml` + `docs/SANDBOXING.md`; conf key
BASH_WRAPPER forwards to the bash tool. **Next: run the eval suite with
OPENBEAST_BASH_WRAPPER set (profile `openbeast`); if green, flip to
default-on in conf.sh. Until then: opt-in only.** Re-verify the
setpgid/killpg interaction on every sandlock version bump (child leaves the
wrapper's group; teardown still catches it today — see docs/SANDBOXING.md).

Recon prototypes built and verified on this box (see
[TOOL_ARSENAL_RESEARCH.md](archive/TOOL_ARSENAL_RESEARCH.md) "Prototype recon"):
**Sandlock** GO (builds, 8/8 isolation tests held on Landlock ABI 8) and
**ChunkHound** GO (working local index, CPU embeddings, zero VRAM). Phase 1
implementation, ~1 week:
1. **File-tool path allowlist** in `agents/tools.py` (realpath under
   workdir/`/tmp/eval_*`, never `~/.ssh`/`~/.config`/credentials) — the
   real credential-exfil fix, Sandlock-independent, do FIRST. Also the
   in-process gap Sandlock can't cover.
2. **Sandlock wrap of `bash()`** (argv via `sandlock run … -- /bin/bash
   -c`), composed under `run_reaped` (Landlock/seccomp = what; RLIMIT_AS +
   killpg = how much/how long). Pin commit `5c9bafe9`, vendor source, keep
   MITM/OCI features off.
3. **guest/admin Sandlock TOML profiles** — the RBAC Phase 2 enforcement layer.
4. **ChunkHound**: CPU llama.cpp embedding sidecar on :8081 (nomic-embed,
   ≥2048 ctx) wired into start.sh/stop.sh; `.chunkhound.json` with local
   base_url (never leak to api.openai.com); reindex script; opencode.json
   stdio entry; tight-output tool guidance (pin page_size + max_response_tokens).
   OPS RULE: never `pkill -f llama-server` (kills prod) — target by PID.

### Arsenal expansion — original research verdicts (2026-07-07)
Deep-research verdicts in [TOOL_ARSENAL_RESEARCH.md](archive/TOOL_ARSENAL_RESEARCH.md)
(9 findings, 25 claims 3-vote-verified). Headlines: ADOPT ChunkHound
(semantic code search, MIT, llama.cpp embeddings) + Sandlock (unprivileged
Landlock/seccomp sandboxing — composes with our rlimit layer); wrap
Playwright CLI as a *skill* (the 68-tool Playwright MCP server is
token-hostile to Qwen-class models); BUILD our own memory tool
(sqlite-vec/LanceDB + llama.cpp embeddings — Mem0/Letta default to cloud
and assume frontier models) and canned-query SQLite tool. Phase 1 ≈ 1 week.

### Multi-model routing
Run two models simultaneously on different ports (e.g., 35B-A3B on :8080 for fast
agent work, 27B Q5 on :8081 for deep reasoning). Build a lightweight router that
picks the right model based on task type or explicit preference.

### RAG pipeline for local codebases
Embed local codebases into a vector store and give agents semantic search beyond
grep. Use llama.cpp's embedding endpoint with ChromaDB/LanceDB for local vector
storage. New MCP tool: `semantic_search(query, codebase_path)`.

---

## Completed

- [x] Debug Open WebUI MCP connection — MCPO proxy, native function calling
- [x] Verify OpenCode MCP stdio transport
- [x] Test agent.sh end-to-end (3 iterations)
- [x] Validate 35B-A3B KV cache (~6.3 KB/token measured)
- [x] Open WebUI persistence confirmed
- [x] Git init + version control
- [x] Long-running agent management via MCP (start/check/tail/list/stop)
- [x] Claude Code-caliber tool suite (edit_file, fetch, web_search)
- [x] 6-slot parallel serving with unified KV cache
- [x] Script refactor (scripts/ directory, 3 root entry points)
- [x] Test suite (79 tests — structure + tools + MCP)
- [x] Fixed grep repr() quoting bug (shlex.quote)
- [x] Context-aware agent spawning with context briefing
- [x] Local web search via SearXNG
- [x] Agent log tailing (tail_agent)
- [x] Model-aware context budgeting (~85K per slot)
- [x] Agent resumption from JSONL logs
- [x] System prompt split (soul file + tools addendum)
- [x] OpenCode global config for models from any directory
- [x] Eval harness — 10 tasks, 10/10 pass rate
- [x] Smoke test (end-to-end stack validation)
- [x] Health monitor with auto-restart
- [x] Default model documented (27B Uncensored Q5_K_P)
- [x] Gemma 4 31B-it integrated as 5th model (220K context, validated)
- [x] Context lengths re-tuned to measured VRAM ceilings (Qwen + Gemma)
- [x] SearXNG fixed: granian port collision + JSON format gate
- [x] Eval harness expanded: 10 → 30 → 50 → 70 → 128 → 133 → 144 tasks (40 easy / 53 medium / 51 hard)
- [x] Model-tagged eval results with GPU snapshot via nvidia-smi
- [x] Multi-model benchmark runner (`evals/benchmark_all.py`)
- [x] Accuracy-primary leaderboard with composite (0.75×accuracy + 0.25×speed) shown
- [x] 12-category taxonomy with subcategory drilldown (`scoring.py --by-category`)
- [x] All 144 tasks verified end-to-end against canonical solutions
- [x] 4 task bugs fixed (23 SQLi tripwire, 27 BF typo, 33 daily-compounding ref, 36 BS ref)
- [x] Qwen 35B-A3B Uncensored Q4_K_M added as 5th active model
- [x] Removed redundant Qwen 27B Q4_K_M (Q5 variant supersedes)
- [x] VRAM measurements re-calibrated (35B-A3B: 23.1 → 27.8 GB at 512K)
- [x] Multi-host leaderboard schema (host_id keying, `--compare-hosts`, `--host` filter)
- [x] Full 144-task × 5-model sweep on RTX 5090 (7h 21m, all 5 succeeded — see RESULTS.md)
- [x] Post-sweep post-mortem: identified 4 spec/harness defects (42 numpy lint, 85 type ambiguity, 121 return contract, 17 fixture corruption)
- [x] Phase 1 — 4 spec/harness fixes landed; `pre_validate` field added to harness for opt-in fixture re-assertion
- [x] Phase 2 — 15 hardening tasks added (145–159) across the three saturated categories; suite is now 40 easy / 53 medium / 66 hard = 159 total
- [x] Cheat-resistance perf gates added to 150 + 152 (catches list.pop(0) impls)
- [x] Phase 3 — multi-language variant architecture in `run_eval.py` + `scoring.py` + result schema; backward-compat regression bit-identical
- [x] Token tracking through runner → eval → scoring → leaderboard (separate column, not part of rank)
- [x] `evals/README.md` with full distribution table, schema, scoring, and pitfall-lessons-learned section
- [x] Phase 4 (initial) — 51 variant entries across 13 tasks (Python / Go / C / C++); reference impls verified end-to-end. 5 base tasks deferred (see "Up Next"). [Superseded by Phase 4.5: Rust + Zig added across all 13 → 77 entries — see entry below.]
- [x] Default model swap to Qwen 35B-A3B Uncensored Q4_K_M (top of leaderboard); start.sh, healthcheck.sh, opencode.json reordering, README/INSTALL/REFERENCE all updated
- [x] Docs reorganized: INSTALL/REFERENCE/RESULTS/WORK_PLAN/TODO moved to `docs/`; README and system-prompt files stay at base
- [x] RESULTS.md eval distribution section (categories × difficulty + subcategory drilldown + variant matrix)
- [x] **Skills system landed** — Phases 1-4 complete. `list_skills` / `load_skill` / `start_skill_agent` / `reload_skills` MCP tools; 6 starter skills (code-review, security-audit, debugging-methodology, deep-counsel, eval-task-author, eval-variant-porter); repo + global discovery with repo-wins-on-collision; `scripts/install-skills.sh` for global symlinks. Phase 5 (auto-routing layer) deferred. See [docs/SKILLS_PLAN.md](SKILLS_PLAN.md).
- [x] **8 more skills authored** (Tier 1 + Tier 2 from frontier-model behaviors) — `codebase-onboarding`, `spec-extraction`, `git-discipline`, `long-context-synthesis` (Tier 1, universal); `test-driven-development`, `architecture-proposal`, `performance-optimization`, `api-design` (Tier 2, situational). Total: 14 skills.
- [x] **AGENTS.md at project root** — auto-loaded by OpenCode; nudges the model toward skills with a task→skill mapping. Pairs with the MCP tools to make skills first-class for any OpenCode session in this repo.
- [x] **Rust + Zig variant rollout complete** (2026-05-06) — all 13 variant base tasks now cover 6 languages (python/go/c/cpp/rust/zig); 77 variant entries audited end-to-end with reference impls. Zig 0.16.0 installed via mise; Rust 1.95.0 from pacman. Effective test units: 197 → 223. The cross-language matrix can now surface failure modes specific to ownership/borrow-checking (Rust) and explicit error unions / compile-time checks (Zig). Audit script persisted at `tests/audit_variants.py`.

- [x] **LSP for the six v5 languages in OpenCode 2.x** (Max, 2026-12-20). Done the same
  day: Serena as `openbeast-lsp`, read-only, pinned ([LSP_BRIDGE.md](LSP_BRIDGE.md)). OpenCode
  V2 ignores `lsp` config (it runs no language servers), so the bridge is an MCP
  server. The superseded 1.x notes are in "opencode LSP" above.

