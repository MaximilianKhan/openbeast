# Metrics audit of the v5 results, repo and website (2026-12-18)

Every model on the v5 board and every model with a website page was checked,
one family at a time, against the board. The audit compared the board's
numbers with every place they are quoted, in this repository and on
openbeast.ai, and fixed each discrepancy at its source. Generated blocks
were regenerated with their generators, never edited by hand.

## Scope and method

- **Source of truth.** `evals/boards/v5/board.json`, scored by
  `evals/v5_board.py` (`--json`), its generated blocks in `README.md` and
  `docs/RESULTS.md`, each row's result files and board note, the ledger in
  `docs/HARNESS_NOTES.md`, and the efficiency metric of PR #471: per solved
  question, generated (completion) tokens over the seconds the question
  took, median (p25–p75), with the generated tokens and the minutes per
  solved question.
- **Board state read.** openbeast `main` at 1b2d7ad8 (70 runs) at the start,
  re-read at 9216da48 after PRs #480 and #481 (72 runs) and at aa3cab0c after
  #483 (73 runs: Q4-T2-J4-RB-H11, 55/71, a budget reading of Q4-T2-H11). #481 added
  Q4-T2-J4-FA-H11 (56 raw, 55 scored, SCORE 80.2), which became the ranked row
  of Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) at #6; INK-T2-STOCK-H11
  moved from #6 to #7 and Q4Q5S-T2 from #7 to #8. Every model was re-checked
  against the new order. The shipped defaults did not change (DS-T2 on the
  Spark pair, Q4-T2-H11 on the RTX 5090).
- **Per model:** every row and arm, its raw and scored passes, SCORE, SOLVE and
  LANG, exclusions, lost units, efficiency median (IQR), generated tokens and
  minutes per solved question, units at once, date and classification
  (ranked, listed, `replicate_of`, `budget_of`), against README.md, AGENTS.md,
  evals/README.md, every `docs/*.md` outside `docs/archive/`, `docs/reports/`,
  `docs/reviews/`, the HARNESS_NOTES ledger, `evals/campaigns/*.json`, and the
  website: every page and data file under `src/`, `public/llms.txt`, the
  social-card script and the e2e assertions.
- **Dated documents.** A dated report, plan or checklist entry that was right
  on its date is not rewritten. Where it presents a since-changed figure as
  current (a "Final" or status header, "stays #1", "the best row"), the
  current row is added beside it with its date.

## Generator fix: `evals/v5_report.py`

The seven campaign reports carry a generated `v5-report` block. A commit of
2026-12-15 renamed the 1017 pack to its exact variant across the docs and
edited that name into the generated blocks by hand, because `v5_report.py`
printed another model's run by its board key ("DeepSeek-V4.1-Flash (Mia
EXL3)"). Every block was also stale: it predated the later arms and the
per-solved-question efficiency table, and the Qwen3.8 report's context row
still read Q38U-T2 52/71 (SCORE 75.6) from before the 2026-11-25 rescan.

Fix: `v5_report.py` prints another model's run by its weights entry's
display name (`v5_board.display_name`), with a test
(`test_context_run_prints_its_weights_display_name`), and all seven blocks
were regenerated with the commands each report names:
V5_DEEPSEEK_CAMPAIGN-2026-11-20, V5_GLM_UP-2026-11-23, V5_HY4_FLASH-2026-11-22,
V5_QWEN38_RTX5090-2026-11-22, V5_INKLING2_MINI_RTX5090-2026-11-24,
V5_INKLING2_MINI_I_T3-2026-11-25, V5_INKLING2_MINI_SC117-2026-11-25.

## Per-model log

Counts are discrepancies fixed (repo / website). "Clean" means every quoted
figure matched the board. Repo fixes landed in openbeast PR #482 (merge 46c77b53); website fixes
in openbeast-website PR #130 (merge 7f6386b6); this log in its own repo PR.

### DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw): 16 rows

Ranked row DS-T2-FA-H11 (64/71, SCORE 95.4, #1); shipped default DS-T2
(65/71, 94.9, listed). Every pass count, SCORE, efficiency, token figure and
gained/lost pair matched (pairs recomputed from the result files).

- **Repo, 12.** README, COMMANDS, ARCHITECTURE, SPARK_HYDRA, OPENBEAST-SERVING,
  SELF_DEVELOPMENT and TODO (two places) still called DS-T (61/71) or DS-T2
  (65/71) "the board's #1". Each now names DS-T2-FA-H11 as the ranked row since
  2026-12-11 and DS-T2 as the shipped setup. V5_DEEPSEEK_CAMPAIGN ("T2 stays
  #1", twice) and V5_DEEPSEEK_T2_HARNESS11 ("the ranked row DS-T2") were given
  the same qualifier. The `T_j2` note in `evals/campaigns/v5-thinking-first.json`
  said 17 wall-killed units, 7 passes and 17.0 unit-hours for DS-T; the result
  file has 16, 6 and 16.0. In the generated report blocks, the pack's name had
  been edited by hand (see the generator fix above).
- **Website, 0.** The copy is templated and guarded; every literal matched.
- **Left as is.** `docs/WEBSITE_PLAN.md` (a plan dated 2026-11-16 to 11-21)
  keeps "the board's #1 at 65/71" as of its date. The HARNESS_NOTES ledger
  dates some arms by their finish day (DS-T2-FA-H11: 2026-12-11; board date
  2026-12-10, the start). This is a convention and was not changed.

### DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw): 5 rows; DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated): 3 rows

Ranked rows: DS1214-T2-H11 (62/71, 92.3, #3) and DS1214D-T2-H11-CACHE-V141
(65/71, 94.9, #2, recipe v1.4.1). Listed: DS1214-T2-H11-CACHE (62),
DS1214-T2-H11-CACHE-V142 (63, recipe v1.4.2) and DS1214D-T2-H11-CACHE-V142
(63, recipe v1.4.2). Budget readings: DS1214-T2-H11-W8 (67, partial),
DS1214-T2-H11-CACHE-W8 (63) and DS1214D-T2-H11-CACHE-V142-W8 (67, 97.8,
`budget_of` V142 since 2026-12-17).

- **Repo, 22.**
  - *Efficiency.* The pooled "completion tokens per agent-second" (21.6, 28.4,
    30.1, 30.2, 30.4, 29.9, 31.5, 20.2 and 29.3) was quoted as the runs' speed.
    It is replaced by efficiency median (IQR) per solved question in:
    - README;
    - RESULTS prose, six places;
    - MODELS;
    - the HARNESS_NOTES ledger, seven places;
    - TODO, two places.

    The two measures disagree in direction on V141 against CACHE: pooled 30.4
    against 28.4, median 29 (27–31) against 30 (29–32). PR #471 gives that as
    its reason for dropping the pooled form.
  - *Host lists.* The Spark-pair host lists in README and RESULTS now include
    the DERISKED pack.
  - *TODO.* V142-W8's `budget_of` is now V142 (repointed 2026-12-17: 4 gained,
    0 lost).
  - *HARNESS_NOTES tiers.* The 1214 tier mean is 62.3 (62, 62, 63), was 62.0;
    the DERISKED mean of 64.0 (65, 63) is added.
  - *Ablation study.* Repeats table, readings, tier table and claims table: the
    1214 readings are now 62, 62, 63 and the DERISKED readings 65, 63. "(62, 62,
    65)", which counted DERISKED's 65 as a stock reading, is corrected (the
    pooled mean stays 63.0). The appendix is regenerated (see below).
  - *HARNESS_LOOSENESS.* "67/70" becomes 67/71 (70 measured, 1 lost). The
    planned control row now records that it ran on recipe v1.4.2.
  - *HARNESS_LANDSCAPE.* The planned arm names its v1.4.2 control row.
- **Website, 18.**
  - *Efficiency.* The same pooled rate on the -1214 readout (a table row and
    four findings), the hardware page and llms.txt (three places) is now each
    run's `medianIqr(efficiency.tps)` from the snapshot. The unused
    `tokPerSecond` facts were removed.
  - *Rows.* "A rerun with the cache on is in progress" (models.ts, hardware,
    benchmarks) now says the rerun and the v1.4.2 run are their own listed rows.
  - *Model counts.* "Four models" on the Spark pair (investors twice,
    investment case) is now five; the investment case gives DERISKED's
    65/71. The metadata of /models and /models/compare and the
    research/harness page ("three local models") now name all five Spark
    models.
  - *llms.txt.* The weights line for DERISKED now names recipe v1.4.2 beside
    v1.4.1.
- **Left as is (status, not metrics; needs an operator's word on the live
  clones).**
  - `docs/SPARK_HYDRA.md` §1214 says both recipes are pinned at 67f7fe4, where
    the recipe files pin e3eaf5b (v1.4.2).
  - `docs/BEAST_RECIPE.md` calls the e3eaf5b image "not built yet", but the
    three V142 rows ran on it.
  - TODO lines in the 2055-2067 range carry two open items the rows have since
    answered.
- **Left as is (analysis, for the study's owner).**
  - HARNESS_NOTES "Net per row: tier 1 +4, +5, +5".
  - The ablation study's tier-gain rows (summary item 6, the lever matrix, the
    tier-gain table) do not yet include DS1214D-T2-H11-CACHE-V142-W8 (+4, 4
    gained, 0 lost against V142). Whether a second 1214 pack enters tier 1's
    mean is a choice of method.

### Hy4-flash (NVFP4): 5 rows

Ranked row HY4-T2 (60/71, 83.4, #4).

- **Repo, 1.** SPARK_HYDRA's 2026-11-22 state table said "#2 on the board";
  it now reads "#2 on 2026-11-22, #4 since".
- **Website, 0.** Every number matched, including the HY4-C and DS-T2 pairs;
  llms.txt has no "H_C".

### GLM-5.3-Flash: 9 rows

Ranked row GLM-T2-H11 (59/71, 82.8, #5).

- **Repo, 11.**
  - *Wrong figure.* HARNESS_NOTES gave GLM-T2-H11's efficiency as 20 (19–22);
    it is 20 (18–22) (p25 18.46).
  - *Best-row claims.* GLM-UP or GLM-C was still called "GLM's best" in:
    - MODEL_CAMPAIGN, two places;
    - SPARK_HYDRA, four places (the status header, the config comment, the
      settings table and E2a);
    - TODO;
    - the V5_GLM_UP header.

    Each now names GLM-T2-H11.
  - *Closed items.* "GLM has never run below 16,384", in an open item of
    MODEL_CAMPAIGN and TODO, is closed: GLM-T2-H11, GLM-T2-W8 and GLM-T2-X2 ran
    at 8,192.
- **Website, 1.** campaigns.ts called GLM's T2 "its only run at 8,192"; its
  two budget readings also ran at 8,192.
- **Left as is.** The ablation study reads GLM-T2-X2 by raw passes (58, −1). It
  scores 57 (188_gmm_em withheld), which would make the tier-2 mean +1.75, not
  +2.0. The study's own convention decides; flagged.

### Qwen4-35B-A3B: 21 rows over five weights

Ranked rows:

- Mix-33G: Q4-T2-J4-FA-H11 (55/71, 80.2, #6) since #481. Before that it was
  Q4-T2-H11 (54/71, 78.0), the shipped default's row.
- Unsloth stock UD-Q5_K_XL: Q4Q5S-T2 (54/71, 78.8, #8).
- SC117 UD-Q5_K_XL: Q4Q5-T2-H11 (55/71, 76.7, #10).
- SC117 UD-Q8_K_XL: Q4Q8-T2 (52/71, 75.8, #12).
- SC117 Strata Balanced: Q4ST-T2-H11 (44/71, 68.3, #14).

- **Repo, 9.**
  - *HARNESS_LOOSENESS.* Q4-T2-S1 was given as 56/71; the board has 57 (56 in
    the main pass, which is the table columns' source; the rerun added 1).
  - *ENGINES.* "The switch to the Qwen4 default is pending" is now applied,
    2026-12-14 21:10 PST.
  - *Rank moves from #481.* README ("its ranked row Q4-T2-H11"), RESULTS ("the
    model's ranked row (#8)") and MODELS (INK-T2-STOCK-H11 "the top RTX 5090
    row") are updated.
  - *Ablation study.* The `Q4_T2_c16` row ("no row yet") is filled in from
    Q4-T2-C16-H11 (55 raw, 54 scored, 6 gained, 5 lost, `budget_of`).
    Appendix A had stopped at Q4-T2-NN-H11 and lacked eight rows; it is
    regenerated.
- **Website, 13.**
  - *llms.txt.*
    - The stock control against the SC117 build was said to show "fewer units
      changing sides than the seed repeat". The net is smaller (1 against 3),
      but more units changed sides (11 against 7).
    - Strata was said to be "eight or more" under every llama.cpp run, twice.
      It is seven: Q4-T2-J4-T10-H11 scored 51.
    - "Qwen4 builds passed 44 to 55 scored (a seed repeat 57)" is now 44 to
      57. The 57 is the loosened budget reading; repeats run 47 to 57.
    - The top RTX 5090 row is now Qwen4's ranked row (55/71, 80.2), not
      Inkling's 79.1.
    - Card peaks were "29.1 to 29.6 GB"; they are 29.1 to 30.0 GB (29,091 to
      29,980 MiB).
    - "No transcript of that run reached off the host" contradicted the two
      withheld units before it; it now says a wider scan found no other
      off-host access.
  - *qwen4-vs-inkling page.* Two sentences said every run was one unit at
    once; the J4 rows ran four.
  - *Repeat labels.* Every repeat was labelled "Seed repeat", including the
    unseeded `-ub 64` repeat and the serving-change J4 rows. The label is now
    "Repeat", with its e2e assertion updated, and the verdict's list of repeat
    counts is worded to match.
  - */models/compare.* The list now includes the loosened run and the RB run,
    and "one change from it" is reworded.
  - *Profile caveat.* "Single seed on harness 11: one run" is corrected (three
    listed repeats).
- **Left as is.**
  - The qwen4-vs-inkling build card shows 30.0 GB for Mix-33G. That is the
    maximum over its runs (the `-ub 64` repeat's 29,980 MiB); the default row's
    own peak is 29,560 MiB. It is correct as a maximum.
  - TODO's dated "done" entries keep their ranks of the day (#6, #4).

### Inkling 2 Mini: stock (3 rows), Derisked (3), SC117 abliterated (3)

Ranked rows: INK-T2-STOCK-H11 (52/71, 79.1, #7 since 2026-12-18, #6
before), INK-T2-SC117-H11 (51/71, 76.8, #9), INK-T2 (49/71, 76.5, #11).

- **Repo, 10.**
  - *Top RTX 5090 row.* README called INK-T2-STOCK the top RTX 5090 row "until
    its harness11 rerun"; Q4Q5S-T2 (78.8) passed it on 2026-12-07. MODELS said
    INK-T2-STOCK-H11 is the top row; Q4-T2-J4-FA-H11 has been since 2026-12-18.
  - *MODELS ranks.* INK-T2 was "#9 on 2026-12-13"; it now adds "#11 on
    2026-12-18, two places above Qwen3.8".
  - *Report headers.* The RTX5090 report ("now #4 and the top RTX 5090 row")
    and the I_T3 report ("the RTX 5090 default", "78.2 stays the best") are
    qualified with dates.
  - *Rollback row.* FEATURES and INSTALL named the rollback's first row,
    INK-T2-SC117 (75.3). board.json's defaults name INK-T2-SC117-H11 (76.8),
    and both now do too.
  - *ENGINES history.* It now notes Q38U-T2's post-rescan count beside its
    52/71.
  - *Campaign json.* The I_T2_sc117_x2 label still said "the 5090 default".
  - *TODO.* The section header said the default was Inkling with the switch
    pending; it is now dated.
- **Website, 3.**
  - "Inkling sits one place above Qwen3.8" is now derived from `boardRank`
    (#11 against #13).
  - llms.txt gave the stock pack #6; it is #7.
  - The comment in results.ts is dated.
- **Left as is.** REFERENCE.md describes `inkling-best` by the arm it was set
  from (INK-T2-STOCK, 53/71). That is correct as provenance.

### Qwen3.8 27B Uncensored MTP: 4 rows

Ranked row Q38U-T2 (51/71 scored, 54 raw, five units excluded, three of them
passes, SCORE 75.0, #13).

- **Repo, 10.**
  - *MODELS, 3.*
    - "Two passes were excluded" is now five units, three of them passes.
    - The heading "⭐ THE DEFAULT" and "Default agent setup since 2026-11-23"
      now say the llama.cpp default and the RTX 5090 fallback (default
      2026-11-23 to 11-24).
    - The rank is #13 today.
  - *Other docs, 4.*
    - README's v4 takeaway called Qwen3.8 Uncensored "the shipped default".
    - MODEL_CAMPAIGN said "+11 over 61 paired units"; it is 59 after the
      rescan.
    - TODO said "three excluded units each" for Q38U-L0 and Q38U-T2; Q38U-T2
      has five.
    - The TODO status block now notes the post-rescan 51/71.
  - *Campaign json, 1.* The Q_T2 label called it "the RTX 5090 default".
  - *Report blocks, 2.* The Qwen3.8 and Inkling report blocks still read 52/71
    (SCORE 75.6) and pairs over 68 units; they were regenerated.
- **Website, 0.**

### Claude Opus 5.5 (reference)

71/71 (68/71 at the 1x wall), SCORE 100.0, unranked, no efficiency figure (no
token usage), 2.8 (0.7–4.6) minutes per solved question. Clean in both
places.

### Models outside the v5 board (v4 era: Qwen3.6 27B and 35B-A3B builds, Qwopus, Qwen3.8 stock; Gemma and Flash-Next not benchmarked)

- **Repo, 5.**
  - README said Qwen3.6-27B "still tops the capability board" and REFERENCE
    said "the current v4 capability board". Both now say the frozen v4 board;
    Qwen3.6 has not run on v5.
  - The v4 tables in README and RESULTS dropped the vestigial "± SD" header
    and "± N/A" cells.
  - The `scoring.py --show` legend called v5's efficiency "mean ± SD".
  - The v4 SCOREs, ranks and pooled figures themselves match
    `evals/leaderboard.json`.
- **Website, 0.** The models.ts cards agree with MODELS.md.
- **Unresolved, flagged.**
  - The /models lineup prints 60 tok/s for Qwen3.6 27B Q5_K_XL (the v4 board's
    decode) where its note says the column is the inventory figure (66.8).
  - README's "12.4k" average completion per unit is shared by both Qwen3.8 v4
    rows, where dividing by 291 units gives 12.5k and 12.3k (the denominator
    is not stated).

## Cross-cutting

- **Old efficiency format.** No run's efficiency is quoted as mean ± SD or as
  a pooled rate anywhere after these fixes, except in two kinds of place, both
  kept on purpose:
  - HARNESS_NOTES' metric-change record (its "Before" column) and the
    website's caveat that dates the change. Both are history.
  - The board notes in `board.json`, which are the measurement record. They
    still carry the pooled rate and are left as written.

  These statements of the metric were updated: COMMANDS, SELF_DEVELOPMENT, the
  `scoring.py` legend and the ablation study §11. `evals/suite_stats.py` still
  said v5 has "111 scored units over 39 base tasks + 7 probes"; it has 71 over
  34 and none (the same in a test docstring).
- **The four-unit RTX 5090 rows.** The website's efficiency caveat
  (`src/lib/efficiency.ts`, the benchmarks page, llms.txt, the site's
  AGENTS.md) said the RTX 5090 ran one unit at once, without the J4 exception
  the repo already states. All four now state it.
- **Website wording rules.**
  - llms.txt contains none of its six banned strings.
  - No "harness" directly followed by a digit is in rendered copy.
  - Three literal "behind its" phrases, none of them comparisons, were
    reworded.
  - Every openbeast link is pinned to a commit or tag.
  - No host or tailnet names, addresses or e-mail addresses appear.
- **Unresolved, for a decision.** The site writes "harness 11" (with a space)
  in about 200 places of visible copy. The site's own tests ban only the
  no-space form, several assert the spaced wording, and the harness page has a
  `#harness-11` section. The audit brief bans "harness" followed by a digit.
  Changing it is a copy-wide policy change, not a metrics fix, so it was not
  made here.

## Verification

- **Repo (PR #482).**
  - `evals/v5_board.py --check` and `evals/suite_stats.py --check` pass.
  - The targeted tests pass, 99 in all (`test_v5_report`,
    `test_leaderboard_eligibility`, `test_suite_stats`, `test_v5_board`,
    `test_scoring`), and `test_docs_anchors` passes too. All ran in the rig
    container.
  - Full suite in the rig container: the 30 failures are the container's
    known environment set (tmux/den, signals and PID namespace, apps, Basalt
    weights dir) plus `test_den_eval_interlock`. That file passes alone, both
    on this branch and on origin/main 9216da48.
- **Website (PR #130).**
  - `scripts/sync-results.mjs --check` against aa3cab0c: 73 runs and 71
    prompts consistent.
  - Three-browser gate on the rig with `--lint --retries 1`, exit 0:
    - chromium and webkit: 1093 passed, 11 skipped;
    - firefox: 535 passed, 6 flaky (the known 45 s hang, each passed on
      retry), 11 skipped.
