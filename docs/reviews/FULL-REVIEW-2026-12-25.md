# Full review campaign, 2026-12-25 to 2026-12-26: final report

This is the record of one review of every tracked file of this repository and
of the website repository, plus the live site, and of the changes that came out
of it. It is a dated record: read it for why things changed, not for current
state.

In short:

- **Scope:** 3,416 tracked files (3,176 in this repository at `a7a75db1`, 240 in
  the website repository), reviewed in 121 units.
- **Findings:** 1,912 recorded; after adversarial verification, 1,820 stood
  (47 high, 339 medium, 922 low, 512 nit) and 92 were refuted.
- **Change sets:** 201 from the holistic synthesis. 162 were implemented, 14
  wait for the next era roll, 10 need an action on a device, 13 need an owner
  decision, and 2 were declined.
- **Pull requests:** 181 campaign PRs merged (159 here, 22 on the website).
- **Completeness check:** the critic's ledger counted 1,646 findings fixed, 140
  deferred, 24 skipped with a reason, and 21 open. Those 21 went into 12 fix
  sets, and 11 of the 12 are merged.
- **Tests (full suite, rig container):** 39 failed at the baseline and 34 at
  the final checkpoint, while the number of tests run grew from 7,140 to 8,234.
  Every remaining failure is bound to that container; none comes from the
  review.

## Contents

- [1. Scope](#1-scope)
- [2. Method](#2-method)
- [3. Numbers](#3-numbers)
- [4. The most important fixes](#4-the-most-important-fixes)
- [5. What was deliberately not done, and why](#5-what-was-deliberately-not-done-and-why)
- [6. Known residuals](#6-known-residuals)
- [7. Follow-ups](#7-follow-ups)

## 1. Scope

- **This repository:** every tracked file at `origin/main` `a7a75db1`, which is
  3,176 files. Later documentation fixes up to `051d45bb` (#576) were taken in
  by rebasing each set on the current main.
- **The website repository:** every tracked file of its snapshot, which is 240
  files.
- **The live site:** crawled as a cross-cutting unit.
- **Readers kept in mind:** contributors, operators, newcomers, the local model
  developing the project offline, and the public reading the website.

## 2. Method

### 2.1 Guard rails

The review machine was also the harness host for running evals, so the
campaign ran under a load guard:

- A monitor sampled the machine every 20 s. It flagged it as hot when CPU idle
  was below 15% twice in a row, when free memory was below 15%, or when free
  swap was below 300 MiB. It also stopped orphaned scratch processes. While the
  flag was up, the next batch was held.
- Before the campaign started, three orphaned processes from an earlier review
  were found and stopped. They had been at 100% CPU for 7.5 days.
- At most eight agents ran at once. Reviewers only read and searched.
- No builds, full pytest runs or browser suites ran on the review machine. All
  of those ran on the rig's CPU, in a capped container. They never used the
  GPU, so the eval running on the 5090 at the same time was not disturbed.

What the monitor recorded:

| Monitor reading, 2026-12-25 08:51 to 2026-12-26 13:14 (5,190 samples) | Value |
|---|---|
| CPU idle, minimum | 7% |
| CPU idle, median | 79% |
| Samples with CPU idle below 15% | 9 |
| Times the hot flag was raised | 2, both on 2026-12-25 between 09:13 and 09:14 |
| Free memory | 86% to 91% |
| Free swap, minimum | 1,236 MiB |
| Load average, peak | 55.36 |

### 2.2 Map

A script split every tracked file into exactly one of 101 file units, of about
9,000 effort-lines each. Data files counted at 5% of their lines and were
reviewed for structure. Of the 101 units, 93 cover this repository and 8 the
website. Twelve cross-cutting units (X01 to X12) were added:

- docs against code
- privacy and secrets
- the security threat model
- four-Spark and forward readiness
- website numbers against the repository
- test health
- the newcomer path
- offline use and resilience
- a crawl of the live site
- public claims and credibility
- architecture and maintainability
- repository hygiene and the release process

These 113 units ran in 15 batches of up to eight. After that, eight completion
units (C01 to C08) covered what needed a whole-file pass, such as the full
`docs/TODO.md` and the generated results tables.

### 2.3 Review and adversarial verification

Each unit had two stages:

1. **Reviewer.** One agent read the unit through every lens: correctness,
   security, privacy, docs accuracy, staleness, consistency, UX and
   accessibility, performance, tests, maintainability, offline use, and how
   forward-facing it is. It recorded a coverage list that accounts for every
   file in the unit.
2. **Verifier.** A second agent tried to refute each finding against the code.
   It confirmed the finding, refuted it, or marked it uncertain, and it could
   change the severity.

### 2.4 Holistic synthesis

All findings that stood were clustered: duplicates, findings that intersect,
findings that complement each other, and findings that conflict. The clusters
became 201 change sets. Sets in one implementation batch edit disjoint files.
Sets were ordered with security and privacy first, then by severity, then by
dependency.

Three kinds of finding were routed to lists instead of being implemented:

- findings in era files (files whose bytes are part of the eval era hash, or
  that change what an eval run measures)
- findings that need an action on a device
- findings that need an owner decision

A critic pass then checked the plan itself. It split two sets so that their
era-file parts went to the era-next list, and it made the steps of three sets
exact.

### 2.5 Batched implementation

The 162 implement sets ran in 21 batches of up to eight. Each set went through
the same steps:

1. An implementer worked in its own worktree.
2. It ran the targeted tests: light ones on the review machine, heavy ones in
   the rig container.
3. It opened a PR.
4. A separate verify agent reviewed the diff adversarially. Problems it found
   went back to the implementer and were fixed before the merge.
5. The PR was merged with `--admin --merge`, because CI is off. Conflicts were
   resolved by rebasing.

### 2.6 Checkpoints

The full suite ran in the rig container four times: at the baseline, after
batch 7, after batch 14, and at the end. Each run was compared with the
baseline by test id.

- A test that newly failed was traced to the change that broke it and fixed in
  its own PR.
- A test that already failed at the baseline was classified as either a code
  fault or a fault of the container.

### 2.7 Completeness critic

After the last batch, a critic re-read every finding against the final main of
both repositories, in 10 groups. It gave each finding one status: fixed,
deferred to one of the plan's lists, skipped with a recorded reason, or open.
It spot-checked 13 of the open findings against the code, and none of them
was dropped.

The open findings became 12 new fix sets, F01 to F12, and two new deferred
items: one era-next and one decision.

## 3. Numbers

These figures were computed by script from the campaign's own records: the
verified findings, the synthesis plan, the implementation results, the four
checkpoint logs, the critic's summary and the monitor log. PR counts come from
`gh pr list --state merged --search "merged:>=2026-12-25"` on both
repositories.

### 3.1 Findings

| | Count |
|---|---|
| Findings recorded by reviewers | 1,912 |
| Confirmed by the verifier | 1,811 |
| Uncertain (kept) | 9 |
| Refuted (dropped) | 92 |
| **Findings that stood** | **1,820** |
| Severities the verifier changed, among the findings that stood | 371 |
| Findings that stood and touch an era file | 33 |
| Findings that stood and need a device action | 94 |

Severity:

| Severity | Reviewer, all 1,912 | After verification, the 1,820 that stood |
|---|---|---|
| high | 76 | 47 |
| medium | 505 | 339 |
| low | 933 | 922 |
| nit | 398 | 512 |

Lens. Reviewers wrote each finding's category as free text, in 292 different
labels among the findings that stood. These were grouped into lenses by keyword, so the split is
approximate.

| Lens | Findings | Of which high |
|---|---|---|
| Docs accuracy, staleness, consistency | 605 | 20 |
| Correctness and robustness | 438 | 11 |
| Tests | 156 | 1 |
| Security | 131 | 10 |
| Forward-facing (the four Sparks, next releases) | 105 | 2 |
| Maintainability and hygiene | 96 | 0 |
| Privacy | 76 | 0 |
| UX, accessibility, newcomer path | 74 | 2 |
| Eval integrity and methodology | 67 | 0 |
| Performance | 39 | 0 |
| Offline use and resilience | 30 | 1 |
| Other | 3 | 0 |

Area, by the path of the file each finding names:

| Area | Findings | Of which high |
|---|---|---|
| `docs/` | 348 | 15 |
| `evals/` | 261 | 6 |
| `tests/` | 235 | 1 |
| `agents/` | 232 | 1 |
| `scripts/` | 203 | 7 |
| website repository | 201 | 14 |
| `research/` | 147 | 0 |
| other paths (`extensions/`, `.github/`, ...) | 59 | 1 |
| root files | 53 | 2 |
| `skills/` | 52 | 0 |
| `scratch/` | 19 | 0 |
| `recipes/` | 10 | 0 |

### 3.2 Change sets

| Disposition | Sets | Highest severity in the set |
|---|---|---|
| Implement | 162 | 17 high, 97 medium, 48 low |
| Era-next (wait for the next era roll) | 14 | 2 high, 9 medium, 3 low |
| Device action | 10 | 2 high, 5 medium, 2 low, 1 nit |
| Owner decision | 13 | 6 medium, 6 low, 1 nit |
| Declined | 2 | 2 nit |
| **Total** | **201** | |

- **By repository:** 176 sets for this repository, 21 for the website, and 4
  for both.
- **Security or privacy:** 18 sets were marked this way. They ran in the first
  batches.
- **Coverage:** every one of the 1,820 findings that stood maps to at least one
  set.

### 3.3 Pull requests

| Merged on or after 2026-12-25 | This repository | Website | Total |
|---|---|---|---|
| Campaign PRs (`review/` branches) | 159 (#577 to #738) | 22 (#170 to #198) | 181 |
| Other PRs in the same window | 16 | 7 | 23 |
| **All merged PRs** | **175** | **29** | **204** |

The 23 other PRs include:

- the v2.0.0 release (#567, #568)
- the solve-rate boards (#592, #665, #739)
- the integrity-scan follow-up described in section 4 (#740)
- dependency bundles
- result syncs on the website, among them #199, which also carries fix set F12

### 3.4 Tests

Full suite, run by `pytest tests/ --timeout=300` in the rig container. "Run"
means passed plus failed; "collected" adds the skips.

| Checkpoint (main) | Failed | Passed | Skipped | Run | Collected |
|---|---|---|---|---|---|
| Baseline, `051d45bb` (#576) | 39 | 7,101 | 148 | 7,140 | 7,288 |
| After batch 7, `2d1d617d` (#618) | 39 | 7,371 | 151 | 7,410 | 7,561 |
| After batch 14, `5d5e3298` (#674) | 36 | 7,757 | 162 | 7,793 | 7,955 |
| Final, `874e669d` (#725) | 34 | 8,200 | 161 | 8,234 | 8,395 |
| Later full run, on the branch of #740 | 29 | 8,299 | 161 | 8,328 | 8,489 |

The suite grew by 1,094 tests run over the campaign. What happened at each
checkpoint:

- **After batch 7:** one new failure, a timing race in a den stream test, fixed
  in #619. One failure from before the baseline was fixed in #620.
- **After batch 14:** four new failures. Three came from a script that ran
  `dirname` with a PATH that held only stubs, fixed in #675. One was a false
  positive of the private-address guard on a pinned package version, fixed in
  #676.
- **Final:** six new failures. Each was traced to the review PR that caused it
  and fixed: a quiet `tailscale serve` off that a change had stopped sending
  (#726), a home-path sample in a test that tripped the privacy scan (#727),
  and a test client stopped by beast-diffusion's new Host pin (#728).
- **Fixed since the baseline:** eleven failures from before the campaign pass at
  the final checkpoint. Five of them are the published-report checks of
  `test_v5_report.py`.

The 28 failures left at the final checkpoint are all bound to the rig
container. They failed in the same way at the baseline, and none has a clear
code fix:

| Cause in the container | Tests |
|---|---|
| No tmux 3.2 or newer (den mode S, den registry) | 12 |
| The container ignores SIGTERM, so child holders time out (eval lock, den eval interlock, MCP server stop, hardening) | 13 |
| No npm registry (apps upgrade) | 1 |
| The rig's real weights directory is visible (Basalt engine) | 1 |
| `/tmp` overlaps the sealed tree (xharness Linux seal) | 1 |

The later run of 29 failures is these 28 plus the validator-isolation exec
test. That test failed at the baseline, passed at the final checkpoint, and
failed again in this run. Its result changes from run to run in that
container.

## 4. The most important fixes

These are the themes of the 47 high-severity findings, plus the late fixes.
Each line names the PRs that carry it. Website PRs are marked "website".

1. **Security-sensitive detail out of public files.** The public TODO described
   an open cross-host trust weakness step by step. It now has one checklist of
   secrets debt, which points at private device notes (#578). Hidden-validator
   detail was taken out of the public docs and scratch results (#577).
2. **The eval seal against the stack's own services.** A measured agent could
   reach the loopback tool server, search and chat services, which are not
   sandboxed. The seal now refuses them (#581). The eval-host container hides
   the stack's secrets and guards its mounts (#579).
3. **Best-of-k grading under parallel units.** The grader seal patched the
   whole process. With `--jobs` above 1, that could break sibling units or
   leave grading disabled. It is now per thread (#590).
4. **The network lock's systemd unit.** Values of more than one word were
   written to the unit unquoted, so systemd kept only the first word. The unit
   now quotes them and follows Docker 29's event format (#583).
5. **Spark backup and restore.** A restore re-enabled the rollback model's unit
   and rebuilt only its recipe, so a restored head Spark booted the rollback,
   not the default. Restore now re-selects the DeepSeek-V4.1-Flash-1214-DERISKED
   recipe (#596).
6. **Pack swaps beside a serving recipe.** The DeepSeek pack swap refused only
   while GLM was serving. With the default recipe up, it would start the
   rollback unit beside it. The swap and the Hy4 staging steps now refuse
   beside any serving recipe unit (#584).
7. **The dashboard's unit detection.** The dashboard missed `beast-recipe-*`
   units, the Spark default among them. It now detects them, along with the
   engine labels and the DERISKED baseline (#587).
8. **Operator pages named the rollback as the default.** The emergency recovery,
   the serving notes, the doc map's offline step, the self-development page and
   the engine docs pointed at the rollback unit and model. They now name the
   default and its unit (#595, #593).
9. **The Spark runbook.** The quickstart, the day-2 commands and every build
   path (fresh install, short rebuild, offline) ended at the rollback. Now they
   build and check the default, and the runbook opens with a current-state
   table (#609, #613).
10. **Four Sparks.** Nothing planned for the two new Sparks. There is now one
    bring-up plan in the TODO, and the runbooks no longer assume a fixed number
    of Sparks (#598).
11. **Contributor test runs on a serving Spark.** The contributor guide sent
    the full test suite to a Spark that serves a rank of the default model. It
    no longer does, and it separates the contributor steps from the
    maintainer steps (#657).
12. **Tests that wrote to the real artifact store.** An `undo()` in the middle
    of a test reverted the sandbox, so the rest of that test published into the
    real store and audit log. The tests are now hermetic (#580).
13. **The website's release state.** The hero, the release record, the
    `llms.txt` file and seven component pages still called v1.9.0 the latest
    release. All of them now reflect v2.0.0, with component guides pinned to its
    commits (website #172, #175).
14. **The website's default and best-result copy.** "Best local result" showed
    an older 66/71 although three runs reached 67/71, and the investor pages
    named the rollback as the Spark default. Both now read from the snapshot
    (website #174, #176).
15. **Methodology disclosure on the website.** The board's ranking rule, its
    network-lock status and its claim scoping are now stated where the numbers
    appear (website #189).

Late fixes, after the last batch:

- **Sets stranded by conflicts, finished:**
  - ablation and campaign: stratified arms, shared row validity, arm liveness
    (#680)
  - beast-diffusion: Host pin, cross-site write refusal, upload caps and a
    `:3010` tailnet policy row (#682)
  - the local merge gate: gate venv, required audit, skips that fail, and a
    committed Linux image (#729)
  - the website's sync scripts (website #196)
  - the size of the website's results snapshot (website #198)
- **Test fixes on the website:** the how-it-works test now reads the
  walkthrough view's pin line from the page (website #194).
- **The critic's fix sets:** F01 to F10 (#730 to #738) and F12 (website #199)
  are merged. Among them:
  - a licence column for every shipped weight, which `fetch-weight.sh` now
    prints before a fetch (#737)
  - every per-model weight in `INSTALL.md` is fetched with `fetch-weight.sh`
    (#733)
  - beast-diffusion refuses an enhancement on an unknown base (#735)
  - the runner's streaming to hydra is on the next-era checklist (#732)
  - the website snapshot no longer carries about 305 KB of free-text run status
    (website #199)
- **The integrity scan (#740).** The scan used to withhold a network command
  from the agent's shell only when it counted that command as a read. Now any
  attempt to reach the network or install a package during a measured unit
  withholds the pass, whether or not it succeeded. The install patterns were
  broadened, and every boarded solve-rate model was rescanned. Five more passes
  were withheld. The RTX 5090 default's expected solve rate moved from E 54.0
  to 53.9 (90% range 51.8 to 55.9). No rank or tier changed. The new rule is
  an opt-in flag of the scan, `--withhold-attempts`.

## 5. What was deliberately not done, and why

**Era-next (14 sets, plus one from the critic).** These change files whose
bytes are part of the eval era hash, such as the runner, the tool registry,
the validator library and the system prompts, or they change what an eval run
measures. Changing them mid-series would make later rows incomparable with
earlier ones. They are recorded for the next era roll, in the TODO's next-era
checklist and in the sealed next-era ledger. They cover:

- runner and tool fixes
- the gate's inference-path transforms
- the best-of-k selection rule
- confinement of builds and solutions on Linux
- validator and task-text corrections for several scored tasks
- isolation between concurrent units
- the regenerated skill menu
- the runner streaming to hydra, added by the critic

Security-sensitive gaps are described in the public docs only at the level of
what is not yet tested.

**Device actions (10 sets).** These need the live hosts or account settings,
and the campaign deployed, restarted and deleted nothing. They cover:

- backing up rollback weights that their publisher has withdrawn
- credential hygiene on the hosts
- re-measuring VRAM and stream baselines on the rig and the Sparks
- repository account settings
- a first run of a hardened container
- host daemon housekeeping
- the Spark pair's slot endpoint for the eval load sampler
- capturing compiler errors with a toolchain the review machine lacks
- two read-only checks of research logs and kernel commits on the rig

**Owner decisions (13 sets, plus one from the critic).** These change what the
public board ranks, rewrite history, change a scoring rule, or depend on facts
only the owner knows. Each has options and a recommendation in the plan. They
cover:

- a held-out or harder stratum before the four-Spark campaign
- HSTS scope
- addresses in git history
- legacy rows on the results page
- CI on or off
- the four-Spark topology
- whether sealed material in a public repository is acceptable
- the infra-loss reclassification rule
- how sigma is estimated for the confidence tiers
- a worked example in the tests
- whether to post or abandon an upstream contribution
- whether to attest the imported skills
- the board's ranking rule
- whether historical scratch archives are in scope

**Declined (2 sets).** Both were cosmetic edits to records that must stay
byte-identical: a pinned language pack, and a dated sealed review.

## 6. Known residuals

- **F11, the social card.** The copy of the engines card says "Four engines",
  but its PNG still renders the old count. Re-rendering it needs Playwright
  with the fonts of the owner's machine, which this pass could not use.
- **Unread weight licences.** In `scripts/weights.registry`, 27 rows record
  their licence as `unread`: 26 pinned weights and one `PENDING` row. No card
  reading is recorded for them in this repository. For each of them, `fetch-weight.sh`
  prints that the licence is not recorded and that the card must be read before
  the weight is served.
- **Failures bound to the rig container.** The 28 failures in
  [section 3.4](#34-tests), and the validator-isolation test whose result
  changes from run to run there. They pass, or skip, outside that container.
- **A timeout in the compare spec under the parallel gate.** The website test
  "every run shows its platform and full recipe" once ran out of its 120 s
  budget when the parallel gate ran while an eval was running on the rig. Run
  alone, it took 6.6 s, and 23.6 s in a full rerun. It is at risk of flaking
  under load.
- **The website deploy is pending.** The full three-browser gate has not been
  run on the website's final main yet. The site is deployed only after that
  gate passes.

## 7. Follow-ups

1. Run the website's full three-browser gate on its final main, then deploy and
   check the live site.
2. Build the new Linux image for the local merge gate once, on a connected box:
   `scripts/gate.sh --build-image`. The image tag hashes the Dockerfile, which
   #729 and #740 changed.
3. Redeploy beast-diffusion's own copy on the rig, so that the guards of #682
   take effect. If it binds the tailnet, apply the `:3010` row to the tailnet
   policy.
4. Keep the branch that the website's research links are pinned to until the
   paper is on main.
5. Re-queue the three RTX 5090 solve-rate runs that the VRAM guard skipped, once
   nothing else holds the card.
6. Render the F11 social card and commit it.
7. Read the cards of the 26 weights whose licence is `unread`, and fill in the
   column.
8. Work through the era-next, device and decision lists in
   [section 5](#5-what-was-deliberately-not-done-and-why) with the owner. The
   era-next list lands at the next era roll.
