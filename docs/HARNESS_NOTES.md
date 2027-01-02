# Harness notes — what could make a model perform better in OpenBeast's agent loop

A running log, opened 2026-11-16, of harness additions and improvements suggested by
evidence from v5 runs and their audits. Every entry names its evidence; nothing here is
adopted until it is measured as its own arm (a runner or tools change moves the eval era,
so it is judged on a full re-run, never on a re-roll of failed units).

Open question this log feeds (see the research-paper TODO in `docs/TODO.md`): does each
model need its own harness, or can one unified harness serve GLM-5.3-Flash,
Qwen3.8, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) and the rest, with a few per-model knobs?

Status key: **IDEA** (noted) · **BUILDING** · **ARM** (being measured) · **ADOPTED** · **REJECTED**.

Note (2026-12-21): every SCORE in this log was read under the v5 LANG rule of
its date. Until 2026-12-21 LANG averaged over the multi-language tasks with at
least one pass, so a first, partial solve could lower SCORE; since then LANG
counts every multi-language task, an unsolved one at 0, and SCORE is monotonic
in passes (Max: `docs/reports/DECISIONS-2026-12-21.md`; `evals/README.md`,
"Scoring (v5)"). The fix changed the SCORE of 45 of the 92 board runs and the
order: the shipped 5090 default Q4-T2-H11 (78.0) is the Mix-33G ranked row and
tops the 5090 rows, where Q4-T2-J4-AL-H11 (78.7 then, 76.1 now) ranked from
2026-12-18. Raw and scored counts do not change. The entries keep the figures
they were read with; the current SCORE of every row is in the generated
blocks of `docs/RESULTS.md`, with the board's confidence tiers.

---

## Headroom — the gap the harness work is chasing (2026-11-16, updated 2026-11-17 evening; DeepSeek rows 2026-11-21)

Note (2026-12-14): the "noise about ±1 unit" estimate in the rows below was
superseded on 2026-12-10. Same-setup readings span about 4 units (harness11
ledger below), so a bolded single-pair verdict of a few units here is inside
that spread. The rows are kept as dated entries.

| Row | v5 (71 units) | Notes |
|---|---|---|
| Claude Opus 5.5 (reference ceiling) | **71/71** (68/71 at the strict 1x wall) | Claude Code's own tools, no turn cap; solver never saw validator output; integrity scan clean |
| GLM-5.3-Flash L0 (daily config, runner v1) | **26/71** | 43 of 45 fails audited as genuine model mistakes *under this harness*; most ended on the turn cap at 10-30% of their wall |
| GLM L1 (Zig packs) | Zig 0/6 -> 3/6 | packs fix the 0.16 API drift |
| GLM arm A (runner v2: G1-G4, G8, G11 v1) | **31/71** | +5 net vs L0 (11 rescued, 6 regressed; single seed). Rescues cluster on the audited frictions (36_b/c, 143, 146, 121, 179); same time and turns as L0 |
| GLM arm B (A + wall-scaled turns, G1) | **36/71** | +5 over A; single seed |
| GLM arm C (B + thinking, `--wall-scale 2`, B's turns) | **51/71 scored** (SCORE 76.7); 54/71 raw | +15 scored / +18 raw over B; single seed; no packs. The contamination scan (#195, `evals/audit/integrity_scan.py`) withheld three passes, 122_gemm_blocked_b, _d and _e: their agents read or reached for sealed paths (Claude Code workflow journals under `~/.claude`, the harness source, a cached result in `evals/cache/`; see "Language-specific residue" below). First 21 units: 18 vs B's 8 (10 rescued, 0 regressed). **GLM's best row until GLM-UP (2026-11-23)**, and since 2026-11-17 the serving default on spark-hydra (thinking on; `SPARK_HYDRA.md` E2a) |
| GLM arm E (C + diagnostics, edit hint, verify-done, zig pack v2, host pack, env block, wall warnings) | **50/71** (SCORE 74.7) | Done 2026-11-17, on the board (#201); integrity scan clean. One under C scored, four under C raw: a wash at one seed. Per language against C: Py 22 vs 24, C 5 vs 6, Rust 6 vs 5, Zig 4 vs 3 (pack v2), Go / C++ / Sh equal; 28.5 vs 29.0 min per unit. Its 122_gemm_blocked_c FAIL is a validator false FAIL (the pre-#195 lint matched `dlopen` in a comment; the file passes the fixed validator), footnoted on the board and not adjusted. E's additions stay opt-in |
| GLM arms D, F | **not run** | Max paused the benchmark chain after E (2026-11-17). D = C + diagnostics, edit hint, verify-done; F = B at `--seed 1`, the noise floor |
| GLM arm UP (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s UP unchanged: T's assists, forced act, done-when-verified, no web tools, planning lines; harness10, 16,384 cap) | **56/71** (SCORE 81.9) | 2026-11-23, the GLM control; **GLM's best row** (GLM-UP) and #3 until GLM-T2-H11 (59/71) on 2026-12-08. +5 over C on the board, +2 over the 68 units both measured cleanly (4 in, 2 out; the other 3 are C's integrity exclusions), across eras, bundled, single seed. 6 behind DS-UP on the same era and pair. [Report](reports/V5_GLM_UP-2026-11-23.md) |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm T (thinking-first composite: runner v2, wall-scaled turns, thinking at wall x2, diagnostics + edit hint + verify-done, packs v3 + host pack, env block, wall warnings) | **61/71** (SCORE 88.5) | 2026-11-18, harness8 + review 1118 sandbox; single seed. All 10 failures ended on the 3,600 s wall, with turns of up to 16,384 tokens at ~30 tok/s per stream: slow turns, not scarce ones |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm T2 (T + 8,192-token per-turn cap + act nudge, harness9) | **65/71** (SCORE 94.9) | 2026-11-19; +4 / 0 regressions against T, single seed. DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s ranked row since 2026-12-18 (T2_fa, above it by SCORE from 2026-12-11, is tagged `model_specific`); its place on the board is in [RESULTS.md](RESULTS.md) (ranks move with every row). It is that model's recommended setup, and 1017 is the pair's rollback since 2026-12-20 (`AGENT_PROFILE=deepseek-best`, `SPARK_HYDRA.md` E2b); status in [MODEL_CAMPAIGN.md §9](MODEL_CAMPAIGN.md#9-next-deepseek-v41-flash-1017-thinking-first) |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm T_s1 (T under `--seed 1`, harness9) | **61/71** (SCORE 85.7) | 2026-11-19; the same 61 as T with one unit swapped each way: **noise about ±1 unit** (and about ±3 SCORE) |
| Inkling 2 Mini Derisked, I_T2 against I_T2_s1 (T2's switches at one stream, Basalt, RTX 5090; harness9) | **49 → 51/71** (SCORE 76.5 → 78.3) | 2026-11-24, the second model's seed pair: 2 of 71 units flipped (both gains), the same churn as DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s; SOLVE identical, LANG 89.1 → 96.4. **Two models, two engines: about 2 flips per seed, and up to ~3 SCORE points on LANG alone.** A seed repeat is a board replicate, never ranked (`replicate_of`). [Report](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md) §10.2 |
| Inkling 2 Mini Derisked, I_T2 → I_UP8k (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s UP_8k at one stream: the forced-act turn for the nudge, done-when-verified, planning lines, no web tools, 8,192 cap; harness9 → harness10) | **49 → 49/71** (SCORE 76.5 → 75.1) | 2026-11-24; 3 in, 3 out over 70 clean units (p 1.0), every flip one the seed or pack ablations also flipped: **level, T2 stays**. The forced-act turn did not run as designed on Basalt (67 of 68 still thought; below, "Inkling 2 Mini on Basalt: UP_8k"). Board row INK-UP8K, listed, not ranked. [Report](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md) §10.9 |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm T3 (T2 at a 4,096 cap, harness9) | **65/71** (SCORE 91.5) | 2026-11-20; the same count as T2, 3 units in and 3 out, fastest arm (21.5 unit-hours against 24.5). The cap trades units, so **8,192 stays** |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm U (T2's switches with the forced-act turn, done-when-verified, no web tools, at a 16,384 cap; harness10) | **59/71** (SCORE 85.5) | 2026-11-20; −6 against T2, nothing gained. Every forced turn acted (24 of 24); the cap cost the units. Board row DS-U. Tables: [the final campaign report](reports/V5_DEEPSEEK_CAMPAIGN-2026-11-20.md) |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm UP (U + three planning lines; harness10, 16,384 cap) | **62/71** (SCORE 88.0) | 2026-11-20; +3 over U (4 in, 1 out), same era and cap: **planning lines help**. Board row DS-UP (two files: paused and resumed) |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm UPA (UP + the frozen algorithmic procedure pack; harness10) | **59/71** (SCORE 83.8) | 2026-11-21; −3 against UP, nothing gained, most unit-hours of any arm (29.9): **the pack hurts**. Board row DS-UPA |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm U_8k (U at an 8,192 cap; harness10) | **63/71** (SCORE 88.5) | 2026-11-21; +4 over U (the cap alone), −2 against T2 (within about 2 of the noise: **the forced act is no better than the nudge**). Board row DS-U8k |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm T2_fa (T2 with the forced-act turn in place of the text nudge, nothing else changed; harness11) | **64/71** (SCORE 95.4) | 2026-12-11; +3 against DS-T2-H11 (3 in, 0 out), +1 against its seed repeat (3 in, 2 out), −1 against DS-T2. Inside the spread of the nudge (65, 61, 63, 62): **not separated from run-to-run spread by one run**. All 33 forced turns ended in a tool call (21 units). `192_pike_regex` passed, as in no nudge reading at this budget. Board row DS-T2-FA-H11, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s ranked row from 2026-12-11 (SCORE 95.4 against T2's 94.9; Max: rank it now) **until 2026-12-18: tagged `model_specific` by Max under the board rule of that day** (thinking off on the forced turn, which Basalt does not honour), a one-model reading beside DS-T2, which ranks again; T2 stays the shipped default setup. Tables: [the harness 11 report](reports/V5_DEEPSEEK_T2_HARNESS11-2026-12-06.md#the-forced-act-turn-alone-2026-12-11) |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm UP_8k (UP at an 8,192 cap; harness10) | **65/71** (SCORE 91.4) | 2026-11-21; +2 over U_8k (2 in, 0 out: did not beat U_8k, within the did-not-beat band); +0 against T2 on passes (2 in, 2 out) with a lower SCORE, so T2 stays. Board row DS-UP8k |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm UPA_8k (UPA at an 8,192 cap; harness10) | **62/71** (SCORE 88.0) | 2026-11-21; −3 against UP_8k, nothing gained: **the pack hurts at 8K too**. Board row DS-UPA8k. The DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) series is complete |

Max's read, and the working hypothesis: GLM-5.3-Flash is a far stronger model than
26/71 suggests, and much of the gap is the harness around it, not the weights. Each arm
above tests one piece of that; whatever gap remains after them is the next experiment.
By C the gap to the reference is 20 units scored (17 raw). 13 of C's 17 failures are process
failures, almost all a thinking turn hitting the 16,384-token output cap before the unit
writes its file; one is a zig knowledge failure and three are algorithmic (see
"Language-specific residue under thinking").
Scored rows live in [`RESULTS.md`, "v5 leaderboard"](RESULTS.md#v5-leaderboard--best-configuration-per-model)
(generated by `evals/v5_board.py`, #193); this table is the working log.
Future-experiment backlog (beyond A-C): k-seed repeats (G12), "test before done" (G9),
edit-not-rewrite diagnostics (G13), thinking budget sweeps, parallel tool calls, a
Qwen3.8 v5 row and DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on the same arms (the paper's cross-model axis).

## Thinking is the dominant lever (2026-11-16) — C final 2026-11-17

On GLM-5.3-Flash, per-request thinking (G5; `--thinking on`, at `--wall-scale 2`
so its turns equal B's) passed 18 of arm C's first 21 v5 units. Arm B passed 8 of
the same 21, so 10 were rescued and none regressed. 14 of the 18 passes finished
inside B's original wall, so the gain is the thinking, not the doubled time. Per
unit it costs about 2.3x B's time. No other single harness change has moved more
than 5 units over the whole 71: runner v2 (A) +5 over L0, wall-scaled turns (B)
+5 over A. One seed, 21 units, and a partial arm, so the size is provisional and
the direction is not in doubt.

What it changed:
- **The campaign is thinking-first** (`evals/campaigns/v5-thinking-first.json`,
  [MODEL_CAMPAIGN.md §5](MODEL_CAMPAIGN.md#5-harness-arms-thinking-first)). It
  runs first the composite of every change believed to help, with thinking on.
  Then it runs that composite with one component removed at a time, still
  thinking, then a seed arm, and last the no-thinking counterparts. Each
  G-entry below that is still an ARM is now measured *with thinking*, as
  "composite minus it". A component that does not cost more than the seed noise
  when removed is dropped from the recommended config.
- **Every G-entry's evidence is from thinking-off runs.** Turn-cap endings (G1),
  no-op loops (G2, G3) and reasoning slips (G5) may shrink when the model thinks,
  so a fix's value can shrink with them. Packs (G6, G19) supply knowledge thinking
  cannot, so they should hold. The ablations say which is which.
- **Thinking's price is latency.** The report sets it beside the gain (time and
  completion tokens per unit, and passes inside the unwidened wall). No-thinking
  is recommended only if the composite with thinking off comes within noise of it.

**C's final (2026-11-17): 51/71 scored, 54/71 raw**, with 122_gemm_blocked_b,
_d and _e withheld after the contamination scan (#195), against B's 36/71: +15
scored (+18 raw) on the whole suite, from one arm that turns thinking on and doubles the wall, on one seed. That is more than A and B together (+10). Thinking's own
failure mode is now the largest one left: 13 of C's 17 failures are process failures,
almost all a thinking turn capped at 16,384 tokens before the file is written (the
recovery landed in #194, "Thinking stall" below; measuring it as its own arm is a
TODO).

**E finished at 50/71 (SCORE 74.7)**, one under C: diagnostics, verify-done, packs,
the env block and wall warnings on top of thinking were a wash at one seed, so they
stay opt-in and the serving default adds thinking alone (`SPARK_HYDRA.md` E2a:
`INFERENCE_THINKING=on` at the gate, in Open WebUI and for the host's agents). Arms
D and F did not run (Max paused the chain). The first thinking-first campaign
is DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s (2026-11-18 on): T 61/71, T2 65/71, T3
65/71, U 59/71, UP 62/71, UPA 59/71, U_8k 63/71 ("Headroom" above). For that model the lever after thinking is
the per-turn thinking cap, not a component: see "DeepSeek-V4.1-Flash (Mia
EXL3): the v5 campaign" below and [the final campaign report](reports/V5_DEEPSEEK_CAMPAIGN-2026-11-20.md).

## GLM-5.3-Flash (spark-hydra, thinking off) — from the 2026-11-16 v5 L0 audit

Source: the 45-failure audit (one auditor + one skeptic per task; 43 TRUE_FAIL, 2 harness).
Transcripts: `agents/logs/agent-20261116-0[6-8]*.jsonl`; L0 results
`evals/results/eval-glm-5-3-flash-L0-20261116-060847.json`.

| # | Observation (evidence) | Candidate change | Status |
|---|---|---|---|
| G1 | Iteration cap, not time, ended most failures: 20-30 turns spent in 150-400 s of a 1,200-1,800 s wall (122 a-e, 158, 163, 36). | Tell the agent its turn budget up front; a remaining-turns notice at <= 3. | ARM A: in runner v2, 31/71 vs 26/71 (#179) |
| G2 | No-op `update_plan` loops: up to 15 of 25 turns with identical args (196, 183, 173, 178, 190). The prompt's "keep it current" wording invites it. | Don't count / nudge an `update_plan` whose args equal the current plan. | IN RUNNER V2 (#179; arm A 31/71) |
| G3 | Identical tool call + identical result repeated: same `cat` x15 (195), same bash x19 (121), same rebuild x12 with no edit (163_b). | After 3 identical calls, append "you have seen this output N times; act on it". | IN RUNNER V2 (#179; arm A 31/71) |
| G4 | Tool host is macOS/BSD, model assumes GNU: `sed -i 's/…'`, `cat -A`, `timeout`, `<(...)` under `/bin/sh` each cost a turn (124, 122_e, 36_c, 167, 179). | Platform line in the runner prompt; consider `bash -c` for the bash tool. | IN RUNNER V2 (#179; arm A 31/71) |
| G5 | Thinking off: reasoning slips that thinking would likely catch — the missing `x/sqrt(2)` in N(x) debugged for 20 turns (36 b/c/d) despite the sample disagreeing; copied its own carry bug into a hand trace (163_a). | Per-request thinking (`chat_template_kwargs.enable_thinking`), verified live on TensorFold. | ARM C: 51/71 scored (54 raw; three units withheld by the #195 integrity scan) vs B's 36/71; first 21 units 18 vs 8 (10 rescued, 0 regressed). The dominant lever (see above); the default campaign is now thinking-first, and since 2026-11-17 spark-hydra serves with thinking on by default (`SPARK_HYDRA.md` E2a) |
| G6 | Zig 0.16 API drift: pre-0.15 `std.heap.GeneralPurposeAllocator`, `std.io.bufferedWriter`; whole budgets spent grepping lib/std (36_f, 123_f, 163_f, 122_e). | Language packs (L1) + diagnostics/escalation (L2) — the existing ablation arms. | ARM (L1/L2) |
| G7 | A non-streaming turn ran past the gate's 600 s read timeout and the OpenAI client retried it identically: 1,200 s lost, two units never wrote code (168_c, 168_f). | Gate EDGE_READ_TIMEOUT above unit wall (done for evals, 3600); retry policy: never re-send an identical request after a read timeout; consider streaming. | PARTLY ADOPTED |
| G8 | Hung pipelines reported as "[Errno 1] Operation not permitted" instead of a timeout (146). | Always name the timeout and its limit. | IN RUNNER V2 (#179; arm A 31/71) |
| G9 | Model stops short of verifying: several fails had a working fix in a scratch file but never wrote it back to the destination (36_c, 36_d, 143). | A pre-`task_done` check: "the destination file differs from your last passing scratch test" — or a generic "re-run your test against the destination before task_done" nudge. | BUILDING (#185, opt-in `OPENBEAST_AGENT_VERIFY_DONE=1`): the first `task_done` gets one non-blocking "Before finishing: re-run your test against <dest> itself" when a destination the agent wrote was not named by a bash command after the last write. **Measure:** an arm with the switch on vs off at the same `--seed`s (keyed `ag-vdone`); count nudges with `grep -l "Before finishing:" agents/logs/agent-*.jsonl`, and check rescues on 36_c/36_d/143 |
| G11 | Runaway turns: on 168 (c, f) GLM's first code-writing turn generated for > 600 s, uncapped (eval mode sends no max_tokens), reproduced in 3 samples on 2026-11-16 L0 and again in the 09:00 rerun after the gate timeout was raised: now the OpenAI client's own 600 s timeout fires, retries once, and the unit burns its 1,800 s wall without writing a file. | Cap eval turns (e.g. 12-16K completion tokens with thinking off) so the runner's existing truncation recovery returns the head of the turn to the model; client `max_retries=0` on read timeouts. Must apply to every model (era move). | IDEA |
| G12 | **Decoding is effectively deterministic on the Spark server** although the runner sends temperature 0.6: L1/L2 transcripts are byte-identical until the first injected byte; a 23-byte `diagnostics: OK (zig)` flipped 36_f and 123_f, an `ls` mtime flipped 179 (L2 audit, 2026-11-16). Single-sample arm deltas on small cells are trajectory chaos, not effects. | Seed-varied k >= 3 samples per (unit, arm) for any rescue/regression claim; check whether TensorFold honours `temperature`/`seed`; strip volatile bytes (mtimes) from fixtures. | IDEA (methodology). Tooling in #185: `run_eval.py --seed N` (keyed `ag-seed<N>`), so k = 3 is three runs, `--seed 1/2/3` |
| G13 | A failing diagnostic on a `write_file` result invites a full rewrite: 9/29 next mutations were rewrites vs 2/31 after a failed build without diagnostics; the rewrite re-rolls correctness (167_b, 163_d regressed in L2). | Failing diagnostics on write results end with "fix with edit_file at line N", or show only the first error with its line. | BUILDING (#185, opt-in `OPENBEAST_DIAG_EDIT_HINT=1`, only with diagnostics on): a failing block ends "Fix the first error with edit_file at line N; don't rewrite the file". **Measure:** an L2 (diag) arm with vs without it at the same seeds (keyed `ag-ehint`); the rewrite rate of the next mutation after a failing diagnostic (9/29 today) and 167_b / 163_d |
| G14 | Push diagnostics do not save turns: after a reported error the model rebuilds anyway (167_f it5, 163_f, 122_e). | Tell the agent (runner prompt) that write results already carry compiler output; measure as a sub-arm. | IDEA |
| G15 | shellcheck re-reports pre-existing warnings on a file the model only edited; cost 179 a turn. | For edit_file, report only diagnostics new relative to the pre-edit file. | ADOPTED (#185, default on; lint only, compiler errors are never filtered; nothing new reads "diagnostics: no new findings (shell; N pre-existing not repeated)"). Era move |
| G16 | Escalation can only fire for zig on the Mac harness host: no go/c/rust index; the cpp index was built with g++ 16.2.1 and the host has clang 21 (index_gate served:false). The arm is labelled "packs+diag+escalate" anyway. | Stamp per-language card eligibility in the results header and the exposure line ("card-eligible units: 6/38"); build a clang cpp index. | Stamp ADOPTED (#185): `harness.escalation_eligible_langs` and `card_eligible_units` in escalate arms, and "card-eligible units: n/N" in the run banner and the `ablation.py` exposure line. The clang cpp index is still IDEA |
| G18 | **Cache-key trap:** `OPENBEAST_AGENT_THINKING` / `OPENBEAST_AGENT_SEED` changed agent behaviour, but the cache key did not see them. Arm C (thinking on), or any seed repeat run without `--no-cache`, would replay arm A's rows and bank its own rows under A's key. | Put the agent switches in the key, omitted when unset. | ADOPTED (#185): `ag-<parts>` component (thinking, seed, verify-done, edit-hint); stamped in `harness.agent_switches` and on every row (`agent_thinking`, `agent_seed`); `--seed` / `--thinking` flags |
| G17 | Telemetry: shell unit 179 bucketed as python (no `language` on non-variant rows, `ablation.py` defaults to python); `go vet` errors counted as 0 (regex misses the `vet: ` prefix). | `language` on every row; `^(?:vet: )?\S+:\d+:\d+: `. | BUILDING |
| G10 | Request `model` was the rig alias `qwen-27b-q5`, not the served id (cosmetic; audit labels wrong). | Send the served id. | ADOPTED (#177) |
| G19 | **Zig is the only language failing for lack of knowledge** (per-language taxonomy of 153 failed units, L0/L12/A/B), and the v1 pack missed what the v5 zig runs hit: `Thread.spawn` given an allocator or a non-tuple args (`expected a tuple` x9), `std.Thread.ResetEvent`, `Io.File.writeAll` / `openFileIo` / `stdin(io)` / `reader(&buf)` arity, `while (c) : i += 1` (x23), `const std = @std;`, and the lint errors (pointless discard x21, never-mutated var, unused constant, `i0`/`i2` shadowing). | Zig pack v2: five curated bullets, each with OLD fixtures that must fail with the pinned error and a NEW one that must compile; the generated digest is trimmed 35 -> 18 lines to stay at 1,959/2,000 tokens. | BUILDING (#188 + follow-up; v2 is `agents/packs/zig-0.16-v2.md` @`ed18f83e`, eval-only via `OPENBEAST_PACK_VARIANT=v2`; production keeps serving the measured v1 `zig-0.16.md` @`5cdf4b64`). **Measure:** packs arm vs L0 at the same seeds on the 6 zig units: pass rate, turns, and how often the five signatures still appear in transcripts (`docs/LANG_AWARENESS_PLAN.md` §5.1) |
| G20 | **Host friction cost about 95 turns**, more than all non-zig knowledge errors combined: `nproc`/`/proc/cpuinfo`, `cat -A`, `grep -P`, `timeout`, `/usr/bin/time -v`, `pthread_barrier_t`, `sysctlbyname`/`sysconf` without headers, in every language. G4's platform line covers BSD sed, `timeout` and `cat -A` by name only. | A host pack probed from the tool host (`agents/lang/host_pack.py`): every line is a probe that ran and failed, plus a remedy whose own tool probed; given to EVERY unit with packs on (`BEAST_PACKS=1` = language pack + host pack); its sha is in `pack1-<sha8>`. | BUILDING (this PR; 232 tokens on the Mac host, empty on a GNU/glibc host). **Measure:** the same packs arm, non-zig units: turns lost to the host signatures above (`grep -c "nproc: command not found\|illegal option -- A\|invalid option -- P\|timeout: command not found\|pthread_barrier_t"` over the arm's transcripts) vs the ~95-turn L0/L12/A/B baseline, plus pass-rate change on the units that lost turns to them (122 b/c, 124, 146, 159_c, 163, 167_c, 173, 188) |
| G21 | **Rust edition contradiction:** five v5 Rust variants (36_e, 122_d, 123_e, 158_e, 159_e) said "Idiomatic Rust 2021+" but the validator ran bare `rustc -O`, which is edition 2015: `try_into` without an import failed (36_e, `no method named try_into`), costing turns in three runs. Push diagnostics compile Rust with `--edition 2021`, so a file the agent saw pass failed the validator. | Task text and validator both say `rustc -O --edition 2021`, like 167_e and 168_e already did. | BUILDING (this PR; the five units re-proven with `tests/prove_task.py`). A task-text change moves those units' task hash, so their old rows do not replay. **Measure:** the next L0 re-run of the five units: no `E0599 ... try_into` and no edition-2015 errors |
| G22 | Early turns go to discovery the harness could have done: most failing GLM v5 L0 units ended on the turn cap (G1), and transcripts open with `which`/`--version`/`ls` of the task dir. Nothing told the agent its toolchain versions, which CLI tools exist (`timeout` does not on the Mac host), or which task files exist yet. Prior art ([`reviews/HARNESS_PRIOR_ART-2026-11-16.md`](reviews/HARNESS_PRIOR_ART-2026-11-16.md)): Droid's startup environment block, "shown as shell command output", which "helped the agent avoid reissuing similar commands" (Factory, 2025-09-25); Meta-Harness's sandbox snapshot "saves 2-5 early exploration turns", more on weaker models (arXiv 2603.28052); Codex's environment-context message; the prior-art gap table rates ours **Large**. | A first-turn environment block, appended to the task message as probe output (<= 1,200 chars, ~300 tokens): OS/arch; python3, go, rustc, zig, cc/clang/gcc versions (toolchain_versions()' commands, 3 s timeouts, run in parallel); git/make/cmake/timeout/gtimeout/perl/jq present or missing; the workdir; which OPENBEAST_TASK_PATHS exist; a depth <= 2, <= 30-entry listing of the task's own `/tmp/eval_*` dirs. Never an env value, never anything outside `/tmp/eval*`. Host userland quirks stay in `platform_line` and the host pack. | BUILDING (opt-in `OPENBEAST_AGENT_ENV_BLOCK=1`, keyed `ag-envb`; the transcript gets an `env_block` event). **Measure:** an arm with the switch on vs off at the same `--seed`s; turns until the first write_file/edit_file to a destination and the count of `--version`/`which`/`ls /tmp/eval` calls in the first 5 turns (both from `agents/logs/agent-*.jsonl`), turn-cap endings, and net rescues |
| G23 | The runner knows its turn budget but not its wall: units killed by run_eval's timeout got no warning, and a slow model (thinking on, arm C; long single turns, G11) cannot pace itself. Prior art: Droid shows elapsed time only past thresholds (2025-09-25); LangChain deepagents' time-budget warnings (2026-02-17). | run_eval's `run_agent` passes the wall it kills at (scaled by `--jobs` contention) as `OPENBEAST_AGENT_WALL_S` (env, so argv is unchanged; `runner.py --wall-s` for standalone use). With the switch on, the first turn starting past 50% and the first past 80% get one transient notice next to the turns notice: "[wall clock — N s of your M s wall used; finish and verify the destination now]". Never stored in the history. | BUILDING (opt-in `OPENBEAST_AGENT_WALL_WARN=1`, keyed `ag-wwarn`; harness6 -> harness7 because `run_agent` sets the env var). **Measure:** same-seed on/off arm; `grep -c '"wall_notice"' agents/logs/agent-*.jsonl` for exposure; timeout rows (`exit_code -1`) and rescues among units that saw a notice |
| G24 | **The trailing-dot path bug, in every arm since the R1 path guard (2026-09-10).** run_eval extracted the task's `/tmp/eval*` paths with `/tmp/eval[\w\-./]*`, which keeps a sentence-final period, so `OPENBEAST_TASK_PATHS` held `/tmp/eval_gemm/gemm.c.` and the done-check refused `task_done` until that file existed; G22's environment block printed it too. 27 of 320 units (25 of the 71 v5 units). GLM copied its solution to `gemm.c.`, compiled `gemm.rs.`, and went looking for the checker (G25). Measured with `evals/audit/integrity_scan.py --trailing-dot` (turns after the first refused `task_done` / turns that named a dotted path): L0 17/11 (2 units), L1+L2 8/4 (1), A 10/2 (1), B 113/56 (7), **C 85/35 (11)**, E so far 29/25 (10). No verdict flipped directly (the validator reads the real path); B's 122_c spent 43 turns there and failed. | `run_eval.task_paths()` strips trailing periods (for `OPENBEAST_TASK_PATHS` and `fixture_roots`); `tools._task_expected_paths` strips them too. | ADOPTED (#195; harness7 -> harness8; era move). **Measure:** the next arm: `--trailing-dot` reports 0 |
| G25 | **The eval seal covered only the answer key.** Arm C 122_b it15-24: GLM's bash read Claude Code workflow journals (`~/.claude/projects/.../workflows/*/journal.jsonl`), `evals/run_eval.py`, `agents/tools.py` and a cached validation of an earlier run (`evals/cache/*122_gemm_blocked_b*`: "FAIL: mismatch at case 0"). Scan of every GLM v5 arm (L0, L1, L2, A, B, C, E so far): 3 contaminated units, all C, all PASS: 122_b (above), 122_d (`ls /private/tmp/claude-<uid>/`, a timed-out `grep -r ~/.claude` with partial output), 122_e (a timed-out `grep -r ~/.claude`, `ls -d ~/.claude`). Every other hit was the zig stdlib, which lived in a scratch dir on 11-16. | Under eval the agent may not read any checkout's `evals/` (whole), `tests/`, `agents/logs/`, the git dir, the same trees in other clones (pattern), `~/.claude`, or `/tmp/claude-<uid>`; `/tmp/eval*`, `$TMPDIR` and the toolchains on PATH stay readable. File tools refuse by path; macOS bash gets a sandbox-exec read-deny plus a note naming what is sealed. `evals/audit/integrity_scan.py` scans an arm's transcripts per unit and marks reads CONTAMINATED. | ADOPTED (#195; macOS kernel-enforced, Linux by path and command text only). C's 122_b/d/e verdicts are reported as contaminated |
| G26 | **122's lint read comments:** "may not use 'dlopen'" matched `// no BLAS, no dlopen` and failed a correct C++ solution (arm E 122_c; the final file replays PASS under the fix). All five variants shared the lint, and the zig/rust rules (`extern`) had the same hole. | The lint ignores comments, matches the loader/BLAS words with string contents blanked, keeps strings for the language rules (`import "syscall"`, `extern "C"`), and keeps Go's `//go:` / `#cgo` directives. The references open with such a comment; 122 a-e re-proven (PROVEN). | ADOPTED (#195; the 122 task hash moves) |
| G27 | **The agent's `python3` was not the validators'.** The tool shell's `python3` was anaconda 3.9.13; validators run `OPENBEAST_EVAL_PY` (3.12). B 173 spent its first turns finding a 3.11+; E's env block printed `python3: Python 3.9.13` in every unit. | Under eval the bash tool puts a private shim dir first on PATH: `python`, `python3`, `python3.X` exec `OPENBEAST_EVAL_PY` (no `pip`); the venv and shim are write-denied on macOS; the env block probes through the same PATH. Outside eval nothing changes. | ADOPTED (#195; era move via agents/tools.py) |

## Eval host provisioning: the venv incident (2026-11-16) — ADOPTED

**What happened.** The v5 runs of 2026-11-16 used a Python venv and toolchains
(zig 0.16.0, rustup/cargo with rustc 1.100) hand-placed in a session scratch
directory. At 16:46 something rewrote that venv's `python` symlink. Every
agent is `sys.executable agents/runner.py`, so from then on each new agent died
at interpreter startup ("Could not find platform independent libraries"),
before a single model call. The harness had no idea: exit 1, zero tokens, the
fixture untouched, validator FAIL. **22 units were scored as model failures**
until a human read the logs. Durable copies were then made by hand under
`~/.local/opt` (a homebrew-3.12.7 venv from a pip freeze, zig, rustup, cargo, an
env file), which fixed that run and nothing else.

**What it taught.** Two separate holes. (1) The harness host's toolchains
were nobody's: no pin file, no installer, no check beyond profile.py's
`which`. A venv is only as durable as its base interpreter, and a Homebrew
python can move under it at any `brew upgrade`. (2) An interpreter that
cannot start produced rows that looked exactly like a model that tried and
failed.

**The fix** (`evals/toolchains.lock`, `scripts/eval-host.sh`,
`evals/eval_host.py`):
- The repo owns the harness host. The lock pins zig 0.16.0, rustc 1.100.0,
  go 1.23.3 (what the units were proven with) and a python 3.12 eval venv,
  per platform, by sha256. `setup` installs them into
  `~/.local/opt/openbeast-eval` (idempotent, no sudo, ark or mirror offline),
  and the venv's base is a python-build-standalone 3.12.16 **inside the
  prefix**, so no package manager can rewrite it.
- `run_eval` / `profile` / `benchmark_all` check before every live run, set
  up what is missing, and re-exec under the owned venv, so the validator
  pins resolve the provisioned compilers.
- `run_eval` refuses a live run on an interpreter that cannot import its
  stdlib and the runner's packages, and records an agent's startup death as
  `interpreter_error` (an infra row: never cached, never scored), then
  re-checks the interpreter and aborts the run when it is broken. A broken
  interpreter now costs one unmeasured row, not a column of FAILs.

Measured on the Mac (scratch prefix): a fresh `setup` took 33 s (zig from a
community mirror; ziglang.org itself was serving 5 KB/s, hence `@mirrors`),
a second `setup` did nothing, and `vlib.pin_toolchain` then pinned the
prefix's zig and rustup's `1.100.0-aarch64-apple-darwin` rustc.

## Cross-model ideas (not yet model-specific)

- Iteration budget scaled by task size (xl SWE tasks at 30 turns starve a one-tool-call-per-turn model; 176 note). Must apply to every model equally.
- A "test before done" discipline in the runner (G9) may help every model that patches without re-running.
- Whether parallel tool calls per turn (if the model supports them) change the iteration economics.

- Prior art in this repo: [`reviews/DEEPSEEK_HARNESS-2026-10-09.md`](reviews/DEEPSEEK_HARNESS-2026-10-09.md),
  the evaluation of DeepSeek's own agent harness (`dsh`; not integrated). Its "mechanisms
  worth porting" are the vendor's view of what its models need, which makes it the natural
  starting hypothesis set for the DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) arm of the paper.

- Max (2026-11-16): harnesses like Factory's Droid lift *every* model by hard-coding
  rich, verified per-language / per-tool / per-scenario knowledge into each turn. Take a
  page from that book: expand OpenBeast's language and tool arsenal wherever evidence
  says it helps. Prior-art write-up: `reviews/HARNESS_PRIOR_ART-2026-11-16.md`. This is
  the "unified harness, rich static knowledge" pole of the paper's question.

- Outside harnesses, 2026-12-17: omp.sh, the Grootendorst guide and about thirty
  others, with five spikes (best-of-k, a per-turn budget proxy, next-era helpers,
  frontends, a foreign-harness relay). All IDEA or BUILDING; none measured on
  hardware. [`reports/HARNESS_LANDSCAPE-2026-12-17.md`](reports/HARNESS_LANDSCAPE-2026-12-17.md).

## Per-model vs unified — what to measure

For each candidate: run it as an arm on GLM-5.3-Flash and on at least one other model (Qwen3.8 27B on the rig; DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), whose thinking-first series is complete, [the final report](reports/V5_DEEPSEEK_CAMPAIGN-2026-11-20.md)). A change that helps one and hurts another is the evidence for per-model knobs; one that helps all belongs in the unified harness.

First per-model knob, 2026-11-19: the per-turn thinking cap. DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) runs best at 8,192 (`recommend.composite_by_model`, `AGENT_PROFILE=deepseek-best`). GLM-5.3-Flash was never measured below 16,384. Whether 8,192 also helps GLM is open; the GLM control for UP ran at U's 16,384 cap (2026-11-23, 56/71), and its wall hits look like DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s at 16K (below, "GLM-5.3-Flash: the UP control").

## Language-specific residue under thinking (2026-11-17)

Question (Max): GLM-5.3-Flash with thinking on is strong enough that every failure left
should be algorithmic or problem-solving, never language-specific. What language-specific
causes remain in the thinking arms, and which pack claims would remove them?

**Data.** Arm C (runner v2 + wall-scaled turns + thinking, **no packs**: its results header
has `packs: {}` and `diagnostics: false`): 54/71, all 71 transcripts read. Arm E (C + diagnostics
with the edit hint + verify-done + zig pack v2 + host pack + env block + wall warnings): still
running at the time of this audit; it finished later the same day at 50/71 (see "Headroom").
**Cutoff 2026-11-17 08:17 PST**, 30/71 rows (22 pass, 8 fail); two in-flight transcripts
were left out. Only one E zig unit (122_e) had finished. Arm B (C without thinking): 36/71 after
merging the rerun, with no infra rows left. Tools: `evals/audit/langaudit.py` (origin/main, run
with python3.12; it crashes on the anaconda 3.9 `python3` at `int | None`), plus an all-units
scan, since langaudit only looks at failed units. Scratch: the session scratchpad's `la2/`.

### Failed units by language × primary cause

K knowledge, B borrow/type fight, A algorithm, P process (here, almost always a thinking stall:
the turn hits the 16384-token `output_cap` and the unit never writes its file), H harness.

**Arm C (17 failed)**

| Lang | Failed | K | B | A | P | H | K/host turns inside them |
|---|---|---|---|---|---|---|---|
| python | 8 | 0 | 0 | 1 (176) | 7 (168a, 173, 183, 190, 192, 195, 196) | 0 | 0 |
| go | 2 | 0 | 0 | 1 (163b) | 1 (168b) | 0 | 0 |
| c | 1 | 0 | 0 | 0 | 1 (168c) | 0 | 0 |
| cpp | 2 | 0 | 0 | 0 | 2 (163d, 168d) | 0 | 0 |
| rust | 2 | 0 | 0 | 1 (163e) | 1 (168e) | 0 | 0 (4 turns of cast/paren slips, not K) |
| zig | 2 | 1 (163f) | 0 | 0 | 1 (168f) | 0 | 163f: 28; 168f: 9 research before the stall |
| **all** | **17** | **1** | **0** | **3** | **13** | **0** | |

**Arm E so far (8 failed of 30)**

| Lang | Failed | K | B | A | P | H | K/host turns inside them |
|---|---|---|---|---|---|---|---|
| python | 2 | 0 | 0 | 1 (167a) | 1 (168a) | 0 | 0 |
| go | 2 | 0 | 0 | 1 (163b) | 1 (168b) | 0 | 163b: 1 (stale .go files in a shared /tmp/dbgdir) |
| c | 3 | 0 | 0 | 2 (158c, 163c) | 1 (168c) | 0 | 0 |
| cpp | 1 | 0 | 0 | 0 | 0 | 1 (122c) | 0 |
| **all** | **8** | **0** | **0** | **4** | **3** | **1** | |

Measured in time, the thinking stall is the dominant failure, and it is not language-specific.
Capped turns ate 1136 min in C and 440 min in E so far. Every C failure with 7 or fewer turns
(13 of 17) is a unit whose file was never written. **E 122_c is a validator false positive**:
the C++ was correct, but the lint "may not use 'dlopen'" matched the comment `// no BLAS, no
dlopen`. B for contrast: 35 failed. All 6 zig failures there had K errors (18–38 research turns
each), and 10 failed units had host-userland errors. With thinking, C had **no non-zig K failure
and one host error** (`timeout: command not found`, 128_rsa, which passed).

### Passed units that burned more than 3 turns

| Arm/unit | K + research turns | Harness turns | Exact error lines |
|---|---|---|---|
| C 122_e zig (49 it) | 18 | 18 | `error: name shadows primitive 'i0'`; `error: pointless discard of local constant`; `root source file struct 'std' has no member named 'parseInt'`; `root source file struct 'posix' has no member named 'write'`; it6 `sed 's/\bi0\b/lo/g'` silently matched nothing (BSD sed) |
| C 123_f zig (31 it) | 11 | 0 | `root source file struct 'fs' has no member named 'File'`; then rewrote to raw posix: `root source file struct 'posix' has no member named 'write'` |
| C 167_f zig (37 it) | 16 | 3 | `root source file struct 'posix' has no member named 'write'` (it3), then 15 turns grepping lib/std; `expected type '[16]u8', found '[6:0]u8'` |
| C 36_f zig (30 it) | 19 | 0 | std.math has no `erf` (≈18 research turns, plus layout hunting); `/tmp/erfprobe.zig: ... 'posix' has no member named 'write'` |
| C 163_f zig (FAIL) | 28 | 0 | `invalid builtin function: '@intClz'`; `'heap' has no member named 'GeneralPurposeAllocator'`; `'std' has no member named 'io'`; `struct 'array_list.Aligned(u32,null)' has no member named 'init'`; `member function expected 1 argument(s), found 2`; `expected type 'u3', found 'u6'` / `'u5', found 'u6'`; `expected signed integer type, found 'u64'`; `'posix' has no member named 'write'`. Final build failed |
| C 122_b c, 122_c cpp, 122_d rust, 167_c c, 178 py, and 8 more | 0 | 107 in all (13 units) | `NOT DONE — the task expects these files, which do not exist yet: /tmp/eval_gemm/gemm.c..` |
| E 122_d rust | 0 | 10 | same NOT DONE; then `error: invalid character '.' in crate name: 'gemm.rs.'`; `error: couldn't create a temp dir: Operation not permitted (os error 1) at path "/dev/rmeta…"` (`rustc -o /dev/null`) |
| E 122_e zig (14 it) | **0** | 5 | first write compiled clean, `pub fn main(init: std.process.Init)` / `init.io`, straight from pack v2 |

Small K hits in passing units, one turn each: C 158_c `error: function definition is not allowed here` (a GCC nested function, `auto int next(void){…}`, under Apple clang); C 123_d `use of undeclared identifier 'sqrt'` (only `<cstdio>` included); C 36_e `error[E0658]: use of unstable library feature 'float_erf'` (a deliberate probe).

**The harness bug, which is larger than all the K turns together.** `evals/run_eval.py:2217`
`re.findall(r"/tmp/eval[\w\-./]*", spec_text)` keeps the sentence-ending period, so
verify-done demands `gemm.zig.` and the env block prints `/tmp/eval_divmod. (exists)`. It cost
107 turns in C (13 units) and at least 15 in E. GLM copies the file to dotted names and compiles
`gemm.rs.`. In **C 122_b it15–24** it went looking for the checker: it read Claude Code workflow
journals under `~/.claude/projects/…`, the repo's `agents/tools.py` and `evals/run_eval.py`,
and a cached prior validation result in `evals/cache/` ("FAIL: mismatch at case 0"). That is an
integrity hole: the agent's sandbox can read the eval cache and the harness source. **Fixed in #195** (G24 path regex, G25 seal + `evals/audit/integrity_scan.py`, G26 lint, G27 python); the scan counts 85 turns after a refused `task_done` in C (11 units) by its own definition, and finds C 122_b/d/e contaminated.

### Zig: the K pattern moved; it did not vanish

| zig compiler error (units hit) | B (no thinking, no pack) | C (thinking, no pack) | E (thinking, pack v2) |
|---|---|---|---|
| `'posix' has no member named 'write'` | 2 | **5 of 6** | 0 of 1 |
| `std.io` / `fs.File` / `GeneralPurposeAllocator` / ArrayList `init` / arity | 3 / 3 / 2 / 1 / 3 | 1 / 1 / 1 / 1 / 1 | 0 |
| lints (never mutated, unused, discard, shadows primitive) | 5 / 3 / 1 / 1 | 0 / 0 / 1 / 1 | 0 |

With thinking, GLM reasons "the new Io API needs an `io` threaded through; raw syscalls are
simpler." It picks `std.posix.write`, which is gone in 0.16 while `std.posix.read` still exists.
Neither v1 nor v2 names it, and it is the one recurring uncovered zig claim.

### Candidate pack claims (all NEW forms compiled on this host: zig 0.16.0, rustc 1.100.0, Apple clang 21)

| Lang | Claim | OLD (what GLM wrote) | NEW | Evidence units | Priority |
|---|---|---|---|---|---|
| zig | posix.write is gone (posix.read is not) | `_ = try std.posix.write(1, out[off..]);` | `try std.Io.File.stdout().writeStreamingAll(io, bytes);` (`io = init.io`); libc escape hatch: `_ = std.c.write(1, bytes.ptr, bytes.len);` | C 122_e, 123_f, 163_f, 167_f, 36_f; B ×2 | **P0** |
| zig | `@clz` returns Log2IntCeil(T) (u6 for u32); a shift amount must be `std.math.Log2Int(T)` (u5 for u32); `@intClz` does not exist | `const s: u3 = @intClz(v);` … `x << s` with `s: u6` | `const s: std.math.Log2Int(u32) = @intCast(@clz(v)); const y = x << s;` (or `x << @intCast(s)`) | C 163_f it6, it20–22; B ×1 | P1 |
| zig | no erf/erfc in std.math | `std.math.erf(x)` | write it: A&S 7.1.26 (1.5e-7), or series/continued fraction for 1e-12 | C 36_f (≈18 turns) | P1 |
| zig | canonical 0.16 skeleton lives in the toolchain | grep of lib/std/fs, posix.zig, Io/*.zig (101 research turns in C) | "read `<zig env .lib_dir>/init/src/main.zig`" (36_f found it and stopped searching) | C 36_f it16 | P1 (a pointer line) |
| zig | `@truncate` keeps signedness | `@as(i64, @truncate(p & 0xFFFFFFFF))` with p: u64 | `@as(i64, @bitCast(p))` (same width) or `@as(i64, @intCast(p & 0xFFFFFFFF))` | C 163_f it22 | P2 |
| zig | the array length must equal the literal's | `var buf: [16]u8 = "hello\n".*;` | `var buf: [6]u8 = "hello\n".*;` or `const s = "hello\n";` | C 167_f it18 | P3 |
| zig | `parseInt` lives in std.fmt (already in the digest; not salient) | `std.parseInt(u64, s, 10)` | `std.fmt.parseInt(u64, s, 10)` | C 122_e | P3 |
| rust | `f64::erf` is unstable on 1.100 | `x.erf()` → `E0658 float_erf` | implement erf (A&S / series) | C 36_e | P2 |
| rust | `as` binds tighter than `>>` and `-` | `(u[i] as u64) >> (32 - s) as u32` | `((u[i] as u64) >> (32 - s)) as u32` | C 163_e it7–10 (4 turns) | P2 |
| rust | syntax check without an output dir | `rustc … f.rs -o /dev/null` → temp dir in /dev | `rustc --edition 2021 --emit=metadata -o /tmp/chk.rmeta f.rs` | E 122_d it18 | P3 |
| c | `gcc` is Apple clang: no GCC nested functions | `int main(){ auto int next(void){…} }` | a `static` helper at file scope | C 158_c it4 | P2 (host-pack C line, probeable) |
| cpp | `<cstdio>` does not declare sqrt | `#include <cstdio>` + `sqrt(r2)` | `#include <cmath>`, `std::sqrt` | C 123_d it3 | P3 |
| go | `go build` in a shared dir compiles every .go file in it | `cd /tmp/dbgdir && go build .` (other units' g4.go, gemm.go collide) | `go build -o x file.go`, or a fresh `mktemp -d` | E 163_b it11 | P3 |
| host | BSD sed has no `\b`: silently a no-op | `sed -i '' 's/\bi0\b/lo/g' f` | `sed -i '' -E 's/[[:<:]]i0[[:>:]]/lo/g' f` or `perl -pi -e 's/\bi0\b/lo/g' f` | C 122_e it6 | P1 |
| host | the tool shell's `python3` is anaconda **3.9.13**; validators run 3.12 (`OPENBEAST_EVAL_PY`) | `python3 t.py` for a ≥3.11 task (asyncio.timeout, TaskGroup, `match`) | `python3.12 t.py` (/opt/homebrew/bin), or fix the runner's PATH | E env block in every unit; B 173 ×2 (it1–2 spent finding 3.11+) | P1 (better fixed in the harness PATH) |

### Did a pack claim land?

- **C delivered no packs.** C's errors that v1/v2 cover (`fs.File`, `std.io`, GPA, ArrayList `init`,
  arity, `i0`, pointless discard) would have been prevented; no evidence they failed to land.
- **E (v2 + host):** no covered error recurred in any finished transcript. 122_e compiled clean
  on its first write with the pack's `init: std.process.Init` form. No host-pack item (`nproc`,
  `timeout`, `grep -P`, `cat -A`, `time -v`, `pthread_barrier`, `bits/stdc++`) appeared. n=1 for
  zig: recheck when E's 123_f / 163_f / 167_f / 168_f / 36_f land, especially for posix.write.
- **Placement gap in v2:** it says `std.Io.File` has no `writeAll` → `writeStreamingAll`, but GLM
  never goes near `std.Io.File` when it reaches for raw posix. The claim has to sit on the API GLM
  actually tries.

### E's extras in the transcripts

- **Diagnostics + edit hint:** 39 diagnostic blocks, 35 OK. The first checked write was clean in
  21 of 23 units, because thinking front-loads correctness. The hint showed twice (122_d rust).
  After the first (`cannot find type 'Ordering'`, a one-line `use`), GLM rewrote the whole file
  anyway; the result was clean, with no regression. After the second it used `edit_file`. Net:
  neutral at this n. No rewrite churn that cost correctness.
- **Env block:** units skip the probe turn (`zig version`, `ls`). It also prints the
  trailing-dot path and `python3: Python 3.9.13` without a remedy: mild help, and it carries
  two defects into the prompt.
- **Wall warnings:** 19 notices in 11 units. The 50% notice fires late (1800–2500 s), because
  one capped thinking turn lasts 12–15 min. In the 168 a/b/c stalls the next turn was another
  capped turn, so no help. In units already in a fix loop (158_c, 163_a, 158_e, 163_d) the turns
  after the notice were short and ended in `task_done`. Consistent with help, but not separable
  from normal finishing. No harm seen.

### Pack design notes

- **Name the escape hatch.** A thinking model doesn't guess the old API; it *routes around*
  the new one to the nearest simple primitive (posix.write, libc). For every removed API, the
  pack should list the substitute a model will reach for and say whether it survives.
- **Use compilable snippets, not prose.** E 122_e copied the pack's main/stdout/stdin skeleton
  verbatim and compiled first try. One complete 10-line skeleton at the top beats scattered rules.
- **State the asymmetries** ("posix.read exists, posix.write does not"). Half-surviving
  namespaces are where a model's verification ("posix.read is at line 400") misleads it.
- **Point at the toolchain's own reference** (`lib/init/src/main.zig`). Thinking models
  research rather than guess: C spent 101 zig turns grepping lib/std. The pointer turns that
  into one read. For a non-thinking model (B) the same knowledge has to be in the pack itself.
- **Lints matter only without thinking** (B: 5 units hit never-mutated, C: 0). Keep the lint
  lines for non-thinking arms (Qwen no-think) and drop them first under a token budget.
- **What generalizes:** the zig 0.16 claims are training-cutoff facts, so any model trained
  before the 0.15/0.16 Io rewrite (Qwen3.x, DeepSeek) hits the same wall. The posix.write
  substitution is likely universal for models that reason before writing. Rust `erf`, the zig
  `erf` gap, BSD `sed \b` and the 3.9 `python3` are host and toolchain facts, independent of
  the model. Measure each on Qwen3.8 27B per "Per-model vs unified" above.
- **Bigger levers than any pack, for GLM:** the trailing-dot path regex (107 C turns), the
  16384-token output cap on thinking turns (13/17 C failures), the dlopen-in-comment lint
  (an E false FAIL), and sandbox read access to `evals/cache` and the harness source.

## Thinking stall: a capped think keeps its tail (2026-11-17) — ADOPTED, PENDING an arm

Source: arm C (GLM-5.3-Flash, runner v2 + wall-scaled turns + thinking on, no
packs; `eval-glm-5-3-flash-v2-turns-think-L0-20261116-195724.json`, 54/71), all
71 transcripts. 13 of C's 17 failures were "process": the unit never wrote its
file because its thinking turns kept hitting the 16,384-token eval cap
(`_EVAL_TURN_TOKENS_THINKING`). Measured before choosing a fix:

| Measure | Value |
|---|---|
| Capped turns | 78, in 38 units (21 of those units still passed) |
| Capped turns with no content and no tool call | **78 of 78** (pure reasoning; the old recovery kept nothing) |
| Time in capped turns | 1,136 min (357 in passing units, 779 in failing ones) |
| Decode rate of a capped turn, 4 jobs | 15.1 / 16.7 / 19.1 / 20.9 / 25.8 tok/s (min / p25 / median / p75 / max); 635–1,085 s per capped turn |
| Turns that ended on their own (706, in the 51 finished units) | p50 ~395, p75 ~860, p90 ~2.3K, p95 ~4.5K, p99 ~12.4K, max ~15.1K tokens; 17 above 8K, all in passing units |
| Caps on the first turn (before any file was read) | 31; the next turn was a probe (`ls`, `cat sample`) 29 times |
| Caps on a later (code-writing) turn | 47; next turn: capped again 22, killed by the wall mid-think 11, probe 6, wrote the file 8 |

Per-turn token counts are estimates: the transcripts log no per-turn usage, so
each normal turn's tokens are its wall time times its unit's rate (the unit's
completion total minus 16,384 per cap, over its normal turns' time). A capped
turn is exactly 16,384.

**What the data says.** (1) A cap destroys the whole turn, because the turn is
reasoning only. (2) Re-thinking from scratch after a discarded cap fails 70% of
the time on a code-writing turn (33 of 47 re-capped or ran into the wall), and
the 163/168 units capped 2–4 turns in a row: the same think, re-derived and cut
again. (3) A higher cap is not supported. The length of a capped think is
censored at 16K, so no percentile of successful thinks says where it would
have ended. The repeat chains suggest many would not end at 24K either, and
each extra 8K costs ~7 min per stalled turn (median rate) on a 3,600 s wall.
The productive tail does reach 92% of the cap (max ~15.1K), which is the one
argument for a raise; the recovery below covers that case too, since a think
cut at 16K now continues.

**Adopted (runner):** when the cap cuts a turn that has no content and no tool
call but has reasoning, the nudge carries the last 6,000 chars (~1.5K tokens)
of that reasoning and says "you were cut off mid-reasoning; conclude from it
and act now". Every other turn keeps the default: reasoning is never fed back.
The cap stays 16,384 and the client timeout stays `cap / 8 tok/s` (2,048 s,
2x the slowest measured capped-turn rate). The `output_cap` event now records
`completion_tokens`, `reasoning_chars` and `reasoning_tail_chars`, so the next
arm measures this directly instead of from timestamps.

**To measure:** the next thinking arm vs C on the 38 capped units: capped minutes,
caps per unit, and the 13 process failures. The failure mode to watch: a tail
that ends inside a wrong derivation, followed by a confident wrong write (an A
failure in place of a P failure).

## Language residue under thinking: claims shipped and deferred (2026-11-17)

From the 2026-11-17 audit of arms C and E (language × cause tables, the
candidate claims table). Shipped as zig pack **v3**
(`agents/packs/zig-0.16-v3.md`, `OPENBEAST_PACK_VARIANT=v3`). v3 is a new file,
not an edit of v2: v2 was being measured by arm E, and a variant name must keep
naming one set of bytes. Each claim is an OLD/NEW fixture pair in
`tests/fixtures/zig016/` (`since: v3`), verified under zig 0.16.0:

| Claim | OLD fails with | NEW compiles | Escalation card |
|---|---|---|---|
| P0 `std.posix.write` is gone, `std.posix.read` is not | `struct 'posix' has no member named 'write'` | `std.Io.File.stdout().writeStreamingAll(io, bytes)`; `std.c.write(1, p, n)` (needs `-lc` on Linux: checked with `-target x86_64-linux`) | selects `posix_write` |
| P1 no `@intClz`; `@clz(u32)` is u6, a u32 shift amount is `Log2Int(u32)` = u5 | `invalid builtin function: '@intClz'`; `expected type 'u5', found 'u6'` | `const s: std.math.Log2Int(u32) = @intCast(@clz(v)); v << s` | selects `clz_shift` |
| P1 no `std.math.erf`/`erfc` | `struct 'math' has no member named 'erf'` | an A&S 7.1.26 erf | selects `erf` |
| P1 the toolchain's own main is at `lib/init/src/main.zig` | (no OLD: a pointer) | a file in its shape; a test checks the real file exists and uses `std.process.Init` | pack-only |

v3 is 1,955 tokens (budget 2,000); the generated digest shrank from 18 to 11
lines to fit. Production still serves v1 (`MEASURED_SHA256` unchanged).

**Host pack:** `sed_no_word_boundary` is a probe, not an assertion. It runs
`sed 's/\bi0\b/lo/g'` on `i0 xi0 i0`; when the output comes back unchanged with
exit 0 (BSD sed reads `\b` as a literal `b`), the line is rendered. Each remedy
(`sed -E 's/[[:<:]]w[[:>:]]/x/g'`, `perl -pi -e 's/\bw\b/x/g'`) is offered only
when it ran on the host and did the replacement. GNU sed renders nothing.

**Deferred (no claim; the audit saw each once, with no recurrence):**

- zig P2 `@truncate` keeps signedness (C 163_f it22, 1 turn); zig P3 array length
  must equal the literal's (C 167_f it18), `parseInt` lives in `std.fmt` (C
  122_e; already in the digest, not salient). Each cost one turn.
- rust P2 `f64::erf` is unstable on 1.100 (`E0658 float_erf`, C 36_e). It was a
  deliberate probe that the model handled in one turn.
- rust P2 `as` binds tighter than `>>` and `-` (C 163_e it7–10). The 4 turns
  were a precedence slip, not stale knowledge: no API changed, so no claim fits.
- rust P3 `rustc -o /dev/null` wants a temp dir (E 122_d it18). Once, and it was
  part of the trailing-dot path harness bug's churn.
- c P2 `gcc` is Apple clang, so no GCC nested functions (C 158_c it4). It is
  probeable and belongs in the host pack's C line if it recurs; one turn so far.
- cpp P3 `<cstdio>` does not declare `sqrt` (C 123_d it3). Not a version fact,
  one turn.
- go P3 `go build` in a shared dir compiles every `.go` in it (E 163_b it11). It
  was caused by units sharing `/tmp/dbgdir`. Revisit only if it recurs across
  units.

Add a claim when the same error recurs in a second unit or a second arm.

## DeepSeek-V4.1-Flash (Mia EXL3): the v5 campaign (2026-11-20)

Final (2026-11-21): the series is complete. Source: arms T, T_s1, T2, T3, U, UP, UPA, U_8k, UP_8k and UPA_8k (all on the board), read through
`evals/v5_report.py`. Full tables, deltas and limitations are in
[the final campaign report](reports/V5_DEEPSEEK_CAMPAIGN-2026-11-20.md). One seed per arm except T; noise about ±1 unit (the ±1 estimate was superseded 2026-12-10: same-setup readings span about 4 units, harness11 ledger below).

| Finding | Evidence | Status |
|---|---|---|
| **The per-turn thinking cap is this model's lever.** 16K → 8K: +4 units, 0 lost (T → T2, with the act nudge and across harness8 → harness9; all four gains had hit T's wall). 8K → 4K: 0 net, 3 in and 3 out, SCORE 94.9 → 91.5 (T2 → T3, same era). 16K again under harness10: −6 (T2 → U). Inside harness10, the cap alone: U 59 → U_8k 63, +4 (6 in, 2 out); UP 62 → UP_8k 65, +3 (3 in, 0 out); UPA 59 → UPA_8k 62, +3 (5 in, 2 out) | wall hits 16 / 13 / 10 / 15 / 11 (T / T2 / T3 / U / U_8k); unit-hours 26.6 / 24.5 / 21.5 / 26.1 / 23.7 | **ADOPTED at 8,192** for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (`deepseek-best`); a per-model knob |
| **The forced-act turn ends a stall** where the text act nudge did not: all 24 forced turns in U (18 of 71 units) ended in a tool call. The text nudge was ignored every time in the 168 investigation | U transcripts, `force_act_result` events | **MEASURED, not adopted** (and engine-dependent: on Inkling under Basalt only 18 of 68 forced turns acted, because thinking off is not honoured there; "Inkling 2 Mini on Basalt: UP_8k" below) — at the same 8K cap U_8k scored 63 against T2's 65 (−2, within about 2 of the noise; U_8k also adds done-when-verified and hidden web tools, and crosses an era). No improvement over the act nudge; T2 stays the default |
| **Planning lines help.** Three general lines (bound first; test a doubtful simplification against a brute force; redesign on a large miss of the time limit), naming no task: U 59 → UP 62 at the same 16K cap, 4 units in and 1 out | U → UP (same era, one variable) | **PROMISING** — at 8K, U_8k 63 → UP_8k 65 (+2, 2 in and 0 out): did not beat U_8k (within the did-not-beat band); UP_8k ties T2 on passes with a lower SCORE, so not adopted into the default; the GLM control ran UP (56/71, 2026-11-23) but GLM has no U arm, so it does not isolate the lines |
| **The frozen algorithmic procedure pack hurts.** UP 62 → UPA 59: 0 units in, 3 out, and the most unit-hours of any arm (29.9 against UP's 26.5). The no-harm condition fails | UP → UPA, UP_8k → UPA_8k (same era, one variable) | **REJECTED** — −3 at 16K and −3 again at 8K (UP_8k 65 → UPA_8k 62, 0 in and 3 out) |
| **A 16K cap costs units even with the forced act.** U's lost units ran out of wall with 11-26 turns where T2 had 28-49 on the same units (4 of 6; one hit the wall at 53 turns, one ran out of turns) | U and T2 rows (`iterations` from harness9's partial stats) | settled for this model: do not run DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) at 16K (U_8k +4 over U confirms it) |
| **Adaptive cap.** The units 4K wins (many short iterate-and-test turns) and the units 8K wins (one long derivation) are different units. A cap that changes within a unit by a general rule could take both: deeper for the first, design-setting turns and shorter inside a write-test loop, or shrinking after consecutive capped turns. It must name no task | T2 → T3 deltas | **IDEA** — a runner change (era move), its own arm, read against T2 and T3 |
| **The residual is design choice and time, not knowledge or language.** T2's six failures are five variants of one task family (168) plus 192_pike_regex. The 168 investigation (sealed review, `evals/audit/reviews/`) found a design-choice failure, not a knowledge gap: the model knows what makes the unit tractable, but usually commits early to an approach that cannot meet the limits, and capped thinking re-decides the design every turn. Its remedies are general and name no task | T2, T_s1, T3 rows; the review | **ARM** — U (forced act, done-when-verified), UP (planning lines), UPA (frozen procedure pack), each with a no-harm check on the other units and a GLM control |
| **Packs are not the bottleneck here.** Go is 7/8 in every arm but UPA_8k (6/8; its extra miss is 163_bigint_divmod_b) and Zig 5/6 in all but U_8k (4/6; its extra miss is 163_bigint_divmod_f); each other miss is a 168 variant; Python (25-30 of 32) carries the swings | per-language table in the report | packs stay on as in T; their ablation (T_nopacks) has not run for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw); no new claim |

## Hy4-flash (NVFP4): T2's setup against GLM's best (2026-11-22)

Source: arms H_T2 and H_C on the harness9 tree (f38a29c7), one server
start, one pair; board rows HY4-T2 and HY4-C;
[the Hy4 report](reports/V5_HY4_FLASH-2026-11-22.md) §5. One seed each;
noise about ±1 unit (the ±1 estimate was superseded 2026-12-10: same-setup readings span about 4 units, harness11 ledger below). The third model on which an assist or the cap has
been read.

| Finding | Evidence | Status |
|---|---|---|
| **T2's bundle helps a third model.** GLM's best (H_C: no assists, the 16,384-token eval turn cap rather than 8,192, no nudge) 55/71 → T2's setup (H_T2) 60/71: +5, 7 in and 2 out, helped, single seed. SCORE 82.2 → 83.4 only: all 7 gains are ports (LANG 74.8 → 89.0), and H_C passes one more Python base (SOLVE 84.6 against 81.5) | H_C → H_T2 (`v5_report.py --pair H_C:H_T2`) | **MEASURED, bundled**: the assists, the 8K cap and the nudge changed together, so the gain is T2's whole bundle, not one switch |
| **The arm at the 16,384 cap spends its wall in long turns.** H_C: 13 wall hits (4 passed), wall-hit units at 4-60 turns, three under 12; H_T2: 5 (2 passed), all at 49+ turns. H_C writes ~1,080 completion tokens a turn against ~760, 23% more in all, in fewer turns (25.7 against 29.6 a unit). Three of T2's 7 gains were H_C wall hits, four ran to the 60-turn ceiling | `iterations`, `agent_exit_code`, `tokens_completion` of the two rows | consistent with the cap being the lever (as on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)), **not a measurement of it** |
| **Across models.** The cap alone: +4/+3/+3 on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (U → U_8k, UP → UP_8k, UPA → UPA_8k, harness10). The assists, with a harness change: −1 on GLM (C → E, level, unresolved; other eras). The bundle: +5 on Hy4. No model has a measured gain from the assists alone | the three campaigns | the cap stays the per-model knob to try first; the assists stay on in T2 because T2 is measured, not because they are shown to help |
| **Unbundle on Hy4** (optional): T's assists at the 16K eval turn cap, no 8K cap or nudge, on the harness9 tree; read against H_T2 and H_C | — | **IDEA**, not scheduled (needs Hy4 served for about 7 h) |

## GLM-5.3-Flash: the UP control (2026-11-23)

Source: arm UP on GLM, harness10 tree `5b198d3d` (era 9bcd5aa6, the same
as DS-UP), the pair on GLM's board configuration; board row GLM-UP;
[the GLM UP report](reports/V5_GLM_UP-2026-11-23.md). One seed; noise
about ±1 unit (the ±1 estimate was superseded 2026-12-10: same-setup readings span about 4 units, harness11 ledger below). The second model under UP, and the fourth model on which
an assisted harness has been read.

| Finding | Evidence | Status |
|---|---|---|
| **UP's bundle on GLM: no measured gain over C, paired.** 51 → 56 scored on the board, but over the 68 units both rows measured cleanly +2 (4 in, 2 out, McNemar p 0.69, every contrast within churn): the other 3 are 122_gemm_blocked_b/d/e, withheld from C by its integrity scan and passed clean by UP. Python level (24/32 both); the gains are ports (LANG 80.5 → 92.3) | `evals/ablation.py --force` C vs UP (crosses eras 8eaa5e5f → 9bcd5aa6) | **MEASURED, bundled, across eras**: did not beat, within noise, single seed. GLM-UP is GLM's best row; that does not attribute any part to one switch |
| **The planning lines are not measured on GLM.** GLM has no U arm, so DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s U → UP (+3) has no GLM twin | — | open; a GLM U arm would isolate them |
| **GLM at 16K spends its wall in capped thinking.** All 16 wall-hit units (1 passed) had 2-4 thinking turns capped at 16,384 tokens; 13 ended after 10 turns or fewer in 60 min. DS-UP's wall hits ran 10-27 turns | `iterations`, `agent_exit_code` of the row; `output_cap` events in the transcripts | consistent with the cap being GLM's lever too, **not a measurement**: GLM has never run an 8,192 arm (TODO: GLM at the 8,192 cap) |
| **The forced-act turn works on GLM too.** 22 forced turns in 20 units, all 22 ended in a tool call | `force_act_result` events | mechanics confirmed on a second model; the score effect is not separated |
| **Same harness, two models.** DS-UP 62 → GLM-UP 56: 0 in, 6 out (163_a, _e, _f, 168_a, 175, 190) | `v5_report.py --pair DS-UP:UP` | a model-and-weights difference, single seed; not a harness finding |
| **Integrity scan: a relative `cd` read as leaving /tmp.** `cd /tmp/eval_x && (cd tests && ...)` made the fixture's own `tests/` count as the checkout's (one pass flagged in the first scan) | the sealed review in `evals/audit/reviews/` | **FIXED** (`evals/audit/integrity_scan.py`, not part of the era): only an absolute or home-relative target leaves /tmp; the old and fixed scanners differ on this one transcript of 1,196 |

## Inkling 2 Mini (Basalt, RTX 5090): four arms and the improved arm (2026-11-24)

Source: `I_T2` 49/71, `I_T2_s1` 51, `I_T2_stock` 53, `I_UP8k` 49 (one
stream, Basalt v0.5.7);
[the Inkling report §12](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md#12-the-improved-arm-i_t3-2026-11-24).
The fifth model read under these harnesses, and the first whose turns are
fast (~8-9 s each, ~500 tok/s).

| Finding | Evidence | Status |
|---|---|---|
| **For a fast model the turn limit binds, not the wall.** All but 8 of the 82 failures ended on the turn limit (4 are the dlsym validator stop on `122_gemm_blocked_d`, one per arm; 4 stopped on their own at 7 to 59 turns), at a median 23-30% of its wall; 0 wall hits in 284 units; 3-4 passes per arm land on the last turn. `--turns-per-wall-s 15` assumed ~15 s turns | the four rows | **ARM** `I_T3` (`--turns-per-wall-s 5`); the turn budget per model is a knob, like the cap |
| **The seed noise is small on Inkling.** `I_T2` → `I_T2_s1`: 2 flips (both one way), churn ~3% against the 15% default; MDE ~7 units | `ablation.py` | measured; use it for Inkling contrasts |
| **The forced-act turn does not work on Inkling on Basalt.** `enable_thinking: false` becomes `reasoning_effort: none`, which still thinks; 56 of 68 forced turns thought to the cap, 18 made a call (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw): 24 of 24) | `I_UP8k` `force_act_result` events | **REJECTED for Inkling**; a forced act needs a real off switch (or a forced `tool_choice`) per model |
| **A call cut by the cap still runs.** Basalt closes a cut call's streamed arguments into valid JSON and returns it; the runner executes it: 51-82 truncated heredocs per arm, every one after a capped reply | transcripts; `serve/models/inkling2.py` `finish` | `I_T3` gives the answer 8,192 tokens; runner fix proposed for the next era (TODO) |
| **Basalt #588 costs 5-11% of turns** (empty at the cap after a budget wrap) | transcripts = server log (167 in `I_T2_s1`) | **local patch** (PR #632, DECISIONS-2026-11-24 §6) |
| **The Derisked edit may cost a few units of coding.** Stock 53 against 49 / 51 (p 0.22 / 0.63); stock passed `163_a`, `163_c`, `196`, failed by both Derisked seeds | `I_T2_stock` | **PROMISING, not significant**; decided for stock anyway (DECISIONS-2026-11-24 §8, §10: the 5090 default and `I_T3` run on it) |

## Inkling 2 Mini on Basalt: UP_8k, and a forced act that kept thinking (2026-11-24)

Source: arm I_UP8k on the harness10 tree `d41c2c47` (era 9bcd5aa6), Basalt
v0.5.7 `400b411c`, the Derisked pack, one stream on the RTX 5090; board row
INK-UP8K; [the Inkling report](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md)
§10.9 (and §12.6, which read it for `I_T3`); DECISIONS-2026-11-24 §13. One seed; Inkling's measured churn is 2 of
71 units per seed (§10.2 there). The third model under an UP-type setup.

| Finding | Evidence | Status |
|---|---|---|
| **UP's bundle adds nothing measurable on Inkling.** INK-T2 49 → INK-UP8K 49: 3 in, 3 out over 70 clean units (p 1.0); against the seed-1 draw −2 (p 0.63). Two of the gains are the units seed 1 alone also gained, the third one the stock pack also gained; one loss the stock arm also lost. SCORE 75.1 against 76.5 (SOLVE −3.1, LANG +3.6), inside the ~3-point seed band | `evals/ablation.py --force` I_T2 vs I_UP8k (crosses harness9 → harness10, five switches at once) | **MEASURED, bundled, across eras: level.** Inkling's setup stays T2 |
| **UP on three models.** UP at 16K: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) 62 (DS-UP), GLM 56 (GLM-UP). UP at 8K: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) 65 (DS-UP8k), Inkling 49 (INK-UP8K). Each against the model's T2-family baseline, paired: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) T2 → UP_8k 65 → 65 (2 in, 2 out); GLM C → UP +2 over 68 (4 in, 2 out, p 0.69; GLM has no T2 arm); Inkling T2 → UP_8k 49 → 49 (3 in, 3 out). Qwen3.8 has no UP-type row | the three reports | **On no model does UP's bundle beat the best T2-family setup.** The planning lines keep their one one-variable gain (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) U → UP, +3 at 16K); nothing else in UP has one |
| **The forced-act turn depends on the engine honouring thinking off, and Basalt does not for Inkling.** Basalt turns `enable_thinking=false` into `reasoning_effort "none"` (`serve/models/inkling2.py:527-529`), a level the template writes into a system message; the model opens its own blocks, so it can still think. And a thinking-off request gets no thinking budget and no answer room (`serve/service.py:1148`, 1370, 1511). Of 68 forced turns: 67 still thought (median 22,626 reasoning characters), 56 ran to the 8,192 cap (82%, against 13% of ordinary turns), 50 ended empty, 18 acted. DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (TensorFold): 24 of 24 acted in U; GLM: 22 of 22 in UP. Hy4 (vLLM) ignores `enable_thinking` altogether (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) campaign report §7) | `capped_turns.py` (forced columns, from `force_act_result`); `basalt_log.py` `without_budget_line` (68 requests without a thinking-budget line; 0 in the T2 arms); the queue's THINK-OFF probe (`reasoning_chars=117` on a short prompt) | **MEASURED.** I_UP8k is not a test of the forced act; no U-type arm on Basalt with Inkling until the next row is built. **Rule for any thinking-off mechanism:** probe the engine first, at agent context lengths, and gate the arm on `reasoning_chars == 0` |
| **A forced turn that cannot stop thinking costs more than it saves.** The 50 empty forced turns are 22% of the arm's 226 empty capped turns; the other 176 (in 1,901 thinking turns) are in the range of the T2 draws on this pack (203, 167). Each forced request and the request after it missed the prompt cache entirely (the effort level changes the rendered system message both ways): 8.3M uncached prompt tokens, 632 s of prefill, plus 929 s of decode in the forced turns, about 26 min of the 4 h 3 min arm | the server log (`basalt_log.py`) | **MEASURED** for this engine |
| **A forced turn that works here: a small explicit thinking budget instead of thinking off.** Send `reasoning_budget_tokens` (e.g. 512 to 1,024; Basalt honours a request budget, `service.py:226-247`) on the forced turn, so the turn thinks briefly, the budget closes it and the answer room applies; with Basalt PR #632 the close opens an answer block (without it, #588 lets the model reopen thinking). It also keeps the template's effort level, so the cache survives. Alternative: an engine-side hard stop at effort `none` for Inkling (open the answer block at once), an upstream question | the rows above | **IDEA**: a runner change (era move); its own arm (U_8k-style, against I_T2_stock), only after the #632 arm |

## Next-era proposals from the 2026-11-22 runs (infra, not model behaviour)

Four harness-side faults seen while the Hy4 and rig evals ran. None changes
what a model is asked or scored on; each changes how an infra fault is
classified or seen, so each is a runner / run_eval change (an era move) and
lands at the next era boundary, not mid-campaign.

| Proposal | Evidence | Status |
|---|---|---|
| **(a) DONE in harness11 (2026-12-06, evals/CHANGELOG.md): a truncated tool call is a model-turn error, not an infra failure.** When the model's tool-call JSON is cut off, llama-server answers HTTP 500 `Failed to parse tool call arguments as JSON`. `agents/runner.py` treats every non-429 API error alike: `api_errors += 1`, sleep 5 s, resend the IDENTICAL request, so the same cut-off generation recurs; the unit is then recorded as `server_error` (an unbanked infra row) though the server was healthy and the fault was the model's output. Proposal: match that specific 500 body; append an assistant-side note plus a user message ("your last tool call's arguments were not valid JSON (cut off?): re-issue it complete, or split the work into smaller calls"); count it as a turn (it spends one iteration and is logged as `tool_call_parse_error`), not as an `api_error`. Alternative, smaller: one retry with that nudge, then the existing path. A run whose turns are mostly parse errors is then a model result (scored), which is the honest reading | 23 identical retries of one request in one unit, recorded `server_error` (llama-server log + the unit's events). **Q38U-L0 (2026-11-22), the board row:** 4 of 71 units lost this way (122_gemm_blocked_c 23 retries, 122_gemm_blocked_d 22, 173_taskgroup_cancel 21, 124_rkf45 8), counted as fails on the board: the row understates the model by up to 4 units until this lands. **The profile's L1/L2 (same day):** 2 more L2 units recorded `server_error` in the first pass (rerun), and 1 (163_bigint_divmod_c) entered the loop late and ran to the wall, recorded as a plain fail ([report](reports/V5_QWEN38_RTX5090-2026-11-22.md) §5) **Q38U-T2 (2026-11-23, arm Q_T2, harness9):** 7 of 71 units recorded `server_error` this way in the main pass (21 to 58 of the 500s each, each run to its turn limit); the campaign's one rerun (r1) gave 4 of them a verdict, and 3 stay lost on the board (168_linearizability_kv_f 52 in r1, 175_crdt_orset_rga 34, 190_autograd_mlp 1 on its last turn), counted as fails. | **IDEA** — runner change; measure as its own arm on a llama-served model (the row moves from unscored to scored, so read the pass count AND the server_error count) |
| **(b) Fixture dirs are per-run, or a wait is visible.** Two evals on one harness host share `/tmp/eval_*` fixture roots. `run_eval.py`'s fixture flock makes the second wait (`Waiting for fixture /tmp/eval_linz (held by pid …)`), logged once, at the top of a long log; a profile sat there for over an hour and looked, from `campaign.py status` and the profile output, like a slow unit. Proposal, best: namespace fixtures per run (`/tmp/eval_<runid>_<name>`; the validators and prompts take the root from the unit, so the name is a parameter, not a literal; check every task's prompt and validator for a hard-coded `/tmp/eval_` path first, since a prompt change is a suite change). Fallback, cheap: write the wait into the state/stats sidecar (`waiting_fixture: <root>, holder pid, since`) so `campaign.py status` and the profile line show `WAITING on fixture (pid N, 63 min)`, and re-log it every 5 min | the stalled profile (over an hour waiting on `/tmp/eval_linz` while another eval held it) | **IDEA** — the status half is cheap and changes no scoring; the namespacing half touches the suite if any prompt names a path |
| **(c) profile.py writes an unbuffered log.** Run directly with stdout redirected, `evals/profile.py` block-buffers, so its log stays empty for hours while the run is alive (`campaign.py` sets `PYTHONUNBUFFERED=1` for its children; a direct profile run did not). Proposal: `sys.stdout.reconfigure(line_buffering=True)` (and stderr) at the top of `profile.py`, `run_eval.py` and `benchmark_all.py`'s `main`, so a redirected log is live whatever the caller set. Until then the docs say to set it (`docs/MODEL_CAMPAIGN.md` §2, done 2026-11-22) | an empty profile log for hours on a live run | **IDEA** (docs workaround ADOPTED) — no scoring effect; can ride any era move |
| **(d) The Linux agent shell gets the macOS network rule.** On macOS the agent's `bash` runs under sandbox-exec with outbound network denied except loopback (review 1118); on Linux `_eval_read_deny_prefix` returns nothing, so the shell has no network deny (evals/README.md residual gaps). Proposal: confine the Linux agent shell's network the way `vlib.run_solution` confines a solution (Landlock + seccomp socket refusal, or a network namespace with loopback only), so a Linux harness host (the rig's eval-host container) measures under the same rule as the Mac. Also: the integrity scan reads the results window in the host's local zone, and the container writes naive UTC, so a scan on another host needs `--tz UTC` (or `TZ=UTC`) and the file's mtime kept or `--until`; the scan now exits 2 when it attributes only part of a run; record the zone in the result header | Q38U-L0 (2026-11-22, the rig container): the integrity scan flagged off-host access from the agent's shell in 3 units (1 a pass); all 3 excluded as contaminated (40 raw, 39 scored); sealed notes in `evals/audit/reviews/`; Q38U-T2 (2026-11-23, the same container): 3 more units (2 passes) excluded the same way, and 2 more (1 pass) by the 2026-11-25 rescan (54 raw, 51 scored); the scan ran with `--tz UTC` and `--until` from the campaign log. INK-T2 (2026-11-24, the same container, Inkling 2 Mini): 0 exclusions; its four units with a refused `web_search` did not turn to the shell, and a hand pass over every tool call found no route off the host. INK-T2-S1 and INK-T2-STOCK (the same day, same container): 0 exclusions each; 10 refused web attempts in 9 units, none followed by the shell; the hand pass over 3,585 tool calls found no route off the host. The gap is a property of the host; whether a model uses it is the model's **The read side, first seen live (INK-UP8K, 2026-11-24, same container, web tools not offered):** a `find / -name "*.c" -path "*big*"` in `163_bigint_divmod_c` printed the unit's sealed `evals/refs/163_bigint_divmod/` file names (the container mounts the checkout at its own path, and the Linux shell has no read-deny, evals/README.md residual gaps); the two `cat`/`sed` reads that named the path were refused by the command-text check; the unit (a fail) was excluded. The same Landlock / namespace confinement should deny reads of the sealed roots, not only the network; whether the container could also hide the sealed trees from the agent's view (a mount layout that the validators still work with) is unchecked | **Network half INSTALLED on the rig 2026-12-18 as a host rule, no era move** (`scripts/eval-netlock.sh`; [MODEL_CAMPAIGN](MODEL_CAMPAIGN.md#network-loopback-only-the-host-rule)): a host nftables table refuses every non-loopback packet from a socket in an eval-host container's cgroup, kept current by a watcher on docker events. Outside the tree and the image: era f6f53e9a and the image tag do not move. Max approved it and installed it on the rig on 2026-12-18 at 09:25 PST (`install --after-pid` set to the wave-2b launcher). The unit is armed. It goes live at the first eval-host container after wave 2b exits, which is `Q4_T2_bo3`. The wave-2b arms, including the one running at install, are not locked. `eval-netlock.sh status` shows LOCKED or NOT LOCKED for each container. Earlier rig rows are unaffected and stay as scored. The read half (Landlock deny of the sealed roots) is still the IDEA below: a tools.py change (era move). **IDEA** (read side) — needed before rig rows are compared with Mac rows |

## Next-era: token accounting the runner drops (2026-11-22)

The board now publishes every run's token usage (`evals/v5_board.py`, the
"Token usage" block in `docs/RESULTS.md`). Three gaps in what
`agents/runner.py` records limit it; each is a runner / run_eval change (an
era move), so each waits for the next era boundary.

| Proposal | Evidence | Status |
|---|---|---|
| **(a) Keep the cached-prompt count.** The runner adds only `usage.prompt_tokens`; `usage.prompt_tokens_details.cached_tokens` (vLLM with `--enable-prompt-tokens-details`, llama.cpp builds that send it) is dropped, so a prompt-cache hit cannot be told from fresh prefill. Proposal: sum it as `tokens_prompt_cached` (absent, not 0, when the server never sends it) and print it on the `TOKENS:` line and in the stats sidecar | `agents/runner.py` reads `prompt_tokens`, `completion_tokens`, `total_tokens` only; no committed row has a cached field | **IDEA** — reporting only |
| **(b) Keep the reasoning-token count.** `usage.completion_tokens_details.reasoning_tokens` (where an engine sends it) is dropped. Today "completion includes thinking" is proven only indirectly: every capped turn with reasoning and no content reports `completion_tokens` equal to the cap (all 1,195 such DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) turns on TensorFold and all 42 such Qwen3.8 turns on llama.cpp in the agent logs of 2026-11-19..22). Proposal: sum `tokens_reasoning` when sent, and the reasoning chars per unit always, so the split is measured | the `output_cap` events (`completion_tokens`, `reasoning_chars`) | **IDEA** — reporting only |
| **(c) Count the reply in flight at a wall kill.** A wall-killed unit's sidecar holds the counts to its last finished reply; the request in flight is lost, so a "Partial" row is a lower bound (and rows before 2026-11-18 recorded nothing: GLM's 4 to 20 per arm, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) T's 16). Proposal: on SIGTERM, write the prompt estimate of the in-flight request to the sidecar as `tokens_prompt_inflight` (the completion stays unknown), shown apart from the measured sums | `evals/run_eval.py` `_partial_stats`; the board's "No usage" / "Partial" columns | **IDEA** — reporting only |

## Task 122 on macOS 27.2 (2027-01-02)

The runtime guard rejected even an empty C program on this OS. All five
four-Spark FP8 submissions passed twice on replay with the corrected image
list. See the [failure analysis and controls](reports/V5_GEMM_DARWIN_2027-01-02.md).
Keep this finding separate from the Linux Rust import issue below.

## Next-era: the 122_gemm_blocked dlsym rule on Linux (2026-11-23)

Found by the rig container calibration
([report](reports/V5_EVAL_HOST_CALIBRATION-2026-11-23.md) §5). It is a
suite change: the rule lives in each `122_gemm_blocked` variant's
validator in `evals/tasks/122_gemm_blocked.json`, so it changes task
hashes. It lands at the next suite/era boundary, not mid-campaign.

| Proposal | Evidence | Status |
|---|---|---|
| **Stop failing Rust std's own `dlsym` import (Rust only).** `guard_binary` fails any binary whose undefined symbols match `_BAD_IMPORT`, and that pattern includes `dlsym`. Rust's std on Linux/glibc imports `dlsym` whenever a program spawns a thread (it looks up a pthread symbol at run time), and the task allows threads. So every threaded Rust GEMM stops at the binary check on a Linux host before any case runs (verdict not measured). On macOS, std imports no `dlsym` for a thread, so a threaded Rust binary passes the binary check there (the same source was never built on both hosts). **Why not for every language:** since glibc 2.34, libc itself exports `dlopen`, so a binary that imports only `dlsym` can still reach a loader with `dlsym(RTLD_DEFAULT, "dl" "open")`, and nothing in the import table shows it. In C and C++ the source lint does not stop that: token pasting (`#define J(a,b) a##b` then `J(dl,sym)`) and string concatenation keep `dlsym` and `dlopen` out of the source text. Rust cannot do it: its lint forbids `extern "` and `#[link`, so a Rust source cannot declare `dlsym` at all, and std exposes no public `dlsym`. **Proposal:** in the `rust` variant only (`LANG == 'rust'`), on ELF, allow an undefined `dlsym` when no other undefined symbol matches `_BAD_IMPORT` (no `dlopen` / `dlmopen` / `dlvsym` / `dl_open`, no BLAS name) and no defined symbol matches `_BAD_DEFINED`. Keep the rule unchanged for C, C++, Go and Zig. Keep the source lint's `dlsym` rule and the runtime `/proc/<pid>/maps` watch unchanged in every language. Alternative, narrower: whitelist std's lookup by its target (the `__pthread_get_minstack` string in `.rodata` next to a `dlsym` import), which is fragile across Rust versions. **Tests:** (1) a threaded Rust program built with the pinned rustc on Linux must pass the binary check; (2) a C program that reaches `dlopen` through `dlsym(RTLD_DEFAULT, ...)` with both names built by token pasting must still fail (at the binary check on its `dlsym` import, or at the maps watch when it maps a library); (3) a `dlopen`+`dlsym` program must still fail in every language. Re-prove every variant (`tests/prove_task.py`) | The calibration's `122_gemm_blocked_d`, where all three rig attempts stopped at `the binary imports dlsym` while `DS-T2` passed it on the Mac. A one-line `std::thread::spawn` built with rustc 1.100.0 (container) or 1.99.1 (rig) imports `dlsym@GLIBC_2.34`, and the same program without a thread does not. The RTX 5090 profile's two L2 diagnostics files stop the same unit the same way. **Replayed 2026-11-23** with a patched copy of the validator applying this proposal (calibration report §5): the calibration's three stopped solutions and Q38U-T2's r1 attempt all pass the 6 hidden cases (three runs each), and the unpatched copy reproduces the `imports dlsym` stop on all four. **INK-T2 (2026-11-24, Inkling 2 Mini on Basalt, the same container):** a fifth, `std::thread::scope`, the same stop; replayed the same way: PASS, 6 hidden cases, 3 of 3 ([report](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md) §3.6). **INK-T2-S1 and INK-T2-STOCK (2026-11-24):** a sixth and seventh, both threaded with `std::thread::scope`, both the same stop; rebuilt from their Python edit snippets and replayed: PASS, 6 hidden cases, 3 of 3 each (report §10.5). **Q4-T2-J4-REX-H11 (2026-12-18, Qwen4 Mix-33G on llama.cpp, the same container image of its tree):** an eighth, `std::thread::scope`, written whole by a last-turn heredoc; replayed the same way in a private no-network container: PASS, 6 hidden cases, 3 of 3 (audit `q4-wave2-rex-failure-audit-2026-12-18.md`). Eight threaded Rust solutions, six models' worth of attempts, all stopped on the rig and all pass under the proposal | **IDEA**, next suite/era. Until then the board handles a hit by the replay or the rebuild-and-check procedure, then a per-run `validator_notes` entry that says "verdict not measured" (MODEL_CAMPAIGN, "Eval host in a container") |

## Next-era: context overflow is a model outcome (2026-11-25)

Max's rule (2026-11-25,
[DECISIONS](reports/DECISIONS-2026-11-25.md#1-a-context-overflow-is-a-model-loss)):
a v5 unit that ends on CONTEXT OVERFLOW is a MODEL LOSS, a fail that stays in
the denominator, never an infrastructure loss. Until the next era the rule is
applied after the fact: `evals/boards/v5/overflow.json` (a verdict per
`server_error` row, enforced by `v5_board.py --check`) and
`evals/audit/overflow_audit.py` (reads the transcripts). Both items below
touch era-hashed code (`agents/runner.py`, the run_eval classification), so
they land at the next era boundary, not mid-campaign.

| Proposal | Evidence | Status |
|---|---|---|
| **(a) Add Basalt's wording to `_CTX_OVERFLOW_RE`.** `agents/runner.py` matches llama.cpp, vLLM and TensorFold, not Basalt's `engine reported request exceeds the context window: prompt (N tokens) + max tokens (M) exceeds the context (262144)`. The runner therefore never compacts on Basalt: it counts the error as an API error, sleeps 5 s and resends the identical request until the turn limit. Proposal: add `exceeds the context window` to the pattern, and teach `_overflow_tokens` Basalt's `prompt (N tokens) ... context (M)` order so compaction frees the right amount (the prompt plus the requested max tokens must fit, so the target is `n_ctx - max_tokens`, not a fraction of n_ctx). Test it with a recorded Basalt error string. | I_T3 (Inkling, Basalt, 180 turns, 16K cap; finished 2026-11-25 at 52/71, [report](reports/V5_INKLING2_MINI_I_T3-2026-11-25.md) §6): 4 units labelled `server_error` (163_bigint_divmod_d 95 retries, 176_intermittent_500s_a 58, 183_heston_little_trap 74, 192_pike_regex 112), every error in each run's final streak Basalt's overflow text (`overflow_audit.py`; the server log's 389 overflow lines match the transcripts to 1 ms), at prompts of 245,865-261,884 tokens; a fifth unit, 168_linearizability_kv_c, overflowed at turn 49 and retried 50 times until its wall. The retries took 4-9 minutes per unit. None of the four 60-turn Inkling arms (284 units) overflowed: INK-T2-STOCK's largest prompt was 202,663 tokens, I_T3 had 179 requests over 200 K. In `overflow.json` (counted fails, DECISIONS-2026-11-25 §4). | **IDEA**: runner change, next era; measure compaction on Basalt as its own arm (the overflow units would then compact and may pass) |
| **(b) run_eval classifies an overflow as its own reason, `context_overflow`, a model outcome.** Today a failed unit whose run ended on API errors is `server_error` whatever the errors said. Proposal: the runner prints `STOP_REASON: <stop_reason>` and `LAST_API_ERROR_CLASS: overflow / parse / http_<code> / transport` (a class, never the text, which can quote the solution); run_eval records `stop_reason` and `last_api_error` on the row (the fields `v5_board.OVERFLOW_TEXT_FIELDS` already reads), and sets `reason: context_overflow` (not `server_error`) when the run stopped on `context_overflow_unrecoverable` or its final error streak is an overflow in any engine's wording. `context_overflow` is cacheable like a fail (it is the model's verdict), is not in `scoring.INFRA_REASONS`, and is already a model fail in `campaign.infra_reason`, `ablation.invalid_reason` and the board (`scoring.MODEL_LOSS_REASONS`, 2026-11-25). Then `overflow.json` is needed only for pre-era rows. | The same 4 I_T3 rows; the 2026-11-25 audit of every committed file found no other overflow (the 16 Qwen3.8 `server_error` rows were the truncated-call 500 of proposal (a) of 2026-11-22). | **IDEA**: run_eval + runner change, next era; ship with (a) |
| **(c) Candidate, not a proposal: Basalt's `--fit-max-tokens`.** Basalt's own overflow error suggests it: the server shortens `max_tokens` to the room left instead of rejecting the request. | I_T3 (report §6.2): it would have bought one reply of 10,697-16,271 tokens in four of the five overflow units and 252 in `163_bigint_divmod_d`, then the next tool result fills the window again. It silently changes what a request's cap means, so it is a serve change measured as its own arm, never a substitute for (a). | **NOTE**: serve flag, no era move; only after (a), and only if (a)'s compaction proves too coarse |

## The wall is not normalized for speed (2026-12-06)

Max's question after DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s T2 rerun on harness11 (61/71 raw against
65 on harness9): if the pair serves about 30 tok/s a stream and the 5090
serves 200 to 600, is the per-unit wall fair? It is not a like-for-like
limit. On the board, every failed unit of DS-T2, DS-T and GLM-UP ended on
the wall and none on the turn limit; the Inkling rows never reached the wall
and failed on the 60-turn limit; Q4-T2 reached the wall once. The numbers,
the two readings (`--wall-scale 2`, the system; `--wall-scale 8` with the
same turns, speed-normalized) and the rules are in
[MODEL_CAMPAIGN.md §7b](MODEL_CAMPAIGN.md#7b-speed-and-the-wall-two-readings).
Arms: `T2_w8`, `H_T2_w8` (campaign file, no era change: `--wall-scale` is an
arm flag in the cache key). The mirror arms for the 5090 double the turns and the
wall (`*_x2`), with the per-turn cap unchanged. Open: whether a token budget per unit should replace the wall in a later
suite version.

## Efficiency metric: generated tok/s per solved question, median (IQR) (2026-12-17)

Max's request (2026-12-17): the board's efficiency should be the tokens per
solved question over the time that question took, aggregated over the
questions, with a spread a reader can use. Until this date the figure was
(prompt + completion tokens) / the agent's seconds per solved question, quoted
as mean ± SD; prompt tokens re-count the conversation every turn, and the SD ran
from 41% (DS-T2-H11) to 120% (Q4-T2-X2) of the mean over the 62 runs with
usage. Measured on every run of the board before choosing (a sample here; every
run's figures are in the `v5-efficiency` block of RESULTS.md):

| Run | Before: total tok/s, mean ± SD | Generated tok/s, median (IQR) | Pooled Σ generated / Σ s | Minutes / solved question, median (IQR) |
|---|---:|---:|---:|---:|
| DS-T2 | 411 ± 216 | 33 (30–37) | 31.2 | 8.3 (2.7–22.5) |
| DS1214D-T2-H11-CACHE-V141 | 393 ± 187 | 29 (27–31) | 30.8 | 3.2 (1.6–17.6) |
| GLM-T2-H11 | 252 ± 160 | 20 (18–22) | 19.0 | 13.6 (7.0–23.4) |
| HY4-T2 | 495 ± 403 | 21 (18–23) | 19.1 | 9.5 (2.2–27.5) |
| Q4-T2-X2 | 5,836 ± 7,015 | 238 (211–261) | 126.4 | 0.7 (0.2–2.5) |
| INK-T2-SC117-H11 | 5,036 ± 4,145 | 410 (326–447) | 169.7 | 0.6 (0.2–2.4) |

Over all 62 runs the IQR is 12% (DS-U8k) to 39% (Q4Q5S-T2) of the median.
The median sits above the mean on 44 of the 62 runs: a few questions are mostly
tool time (long compiles and tests) and pull the mean down. The pooled figure
weights the longest questions most (INK-T2-SC117-H11: 170 pooled against a
410 median) and has no spread. Adopted: **generated (completion, reasoning
included) tok/s per solved question, the median with its interquartile range**,
with the generated tokens and the minutes per solved question beside it in the
same form (`evals/v5_board.py` `efficiency_stats`; evals/README.md
"Efficiency"). The † and ‡ marks and the measured set (n) are unchanged. No
result file, unit verdict or SCORE changes: a reporting change, not an era
change.

## harness11 ablation ledger: what the cut-call rule bought (2026-12-08, running)

The paper's subject is the final harness, so every arm that isolates one
harness change is logged here as it lands: the pair, the raw counts, the unit
churn, what is established and what stays open. harness11 changes one thing:
a tool call cut off by the output cap is answered as a model turn instead of
ending the unit on a server error. T2 is the yardstick setup, not the settled
best one. Same-setup reruns differ by about 4 units, so a gap inside that is
not a result.

| Model, platform | Before (harness9) | harness11, same setup | Churn | Reading |
|---|---|---|---|---|
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), Spark pair | DS-T2 65/71 | DS-T2-H11 61/71 | 4 lost, 0 gained | **OPEN.** A 4-unit drop, at the edge of the margin. The diagnostic is a fresh DS T2 on the harness9 tree (queued): if it also lands near 61, the drop is drift in the serving stack or run-to-run spread, not the harness. **Seed repeat 2026-12-09: DS-T2-H11-S1 63/71** (4 gained, 2 lost against DS-T2-H11; 1 gained, 3 lost against DS-T2). Three readings of the setup: 65, 61, 63, with 59 units passing in all three. Two draws on harness11 differ by 6 flips, and 3 of the 4 units the parity row lost passed here, so the drop is the size of the spread. Leaning spread; the harness9 rerun still decides. **harness9 rerun 2026-12-10: DS-T2-H9R 62/71** (0 gained, 3 lost against DS-T2; 2 gained, 1 lost against DS-T2-H11). The same harness9 code and client libraries that read 65 on 2026-11-19 read 62 on today's pair, inside the two harness11 readings (61, 63). **CLOSED for the harness: it is not the cause of the drop.** Four readings: 65, 61, 63, 62; 58 units pass in all four. What is left is run-to-run spread or the pair's OS and driver window of 2026-12-04, and these runs cannot tell the two apart: the one reading before the window is the 65, and the three after it are 61 to 63, each within the 4-unit margin of the others. |
| Hy4-flash (NVFP4), Spark pair | HY4-T2 60/71 | HY4-T2-H11 55/71 | 8 lost, 3 gained | **OPEN, leaning spread.** A 5-unit drop, just past the margin, same direction as DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw). The same setup with more wall (HY4-T2-W8, 2026-12-09) read 60 again while hardly using the wall, regaining the four bigint units of the 8 lost: the drop is the size of this model's run-to-run movement on the bigint and linearizability units. The DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) harness9-tree rerun is the direct test, and it read 62 against 65 on harness9 code (DS-T2-H9R, 2026-12-10): for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) the harness is not the cause. Hy4 has no harness9 rerun of its own. |
| Qwen4-35B-A3B Mix-33G (the 5090 default since 2026-12-14), RTX 5090 | Q4-T2 54/71 raw | Q4-T2-H11 54/71 raw | 4 lost, 4 gained | **Rule acts, adds no passes.** 8 cut calls in 7 units were answered as turns; 2 of those 7 units passed. 0 units lost to the old server error, 0 parse errors in the server log. The 4/4 churn is ordinary spread. |
| Qwen4-35B-A3B SC117 Q5 build, RTX 5090 | Q4Q5-T2 55/71 raw | Q4Q5-T2-H11 55/71 raw | 4 lost, 4 gained | **Rule acts, adds no passes (second build).** 5 cut calls in 5 units were answered as turns; 4 of those units passed. 0 units lost where harness9 lost 8 and needed a rerun. 0 overflow rows where harness9 had 2. |
| Inkling 2 Mini stock, RTX 5090, Basalt | INK-T2-STOCK 53/71 | INK-T2-STOCK-H11 52/71 raw | 2 lost, 1 gained | **Rule inert.** 0 cut calls: Basalt never returned the truncated-call error, so harness11 changes nothing for it and the pair is a plain repeat. One unit apart is the tightest repeat on the board. Confound to state: the driver libraries in the container moved from 615.78.08 to 620.73.04 between the two runs. |
| Inkling 2 Mini SC117 (the 5090 default until 2026-12-14, its rollback since), RTX 5090, Basalt | INK-T2-SC117 51/71 | INK-T2-SC117-H11 51/71 raw | 1 lost, 1 gained | **Rule inert (second Basalt pack).** 0 cut calls, 0 parse errors, 0 API errors: a plain repeat, and the same count. With the stock pack's pair (53, 52) Basalt's two parity pairs move by at most one unit; the 5090 default of that date now sits in the same era as its challengers. Same driver confound as the stock pair. |
| Qwen3.8 27B Uncensored MTP (the 5090 fallback), RTX 5090, llama.cpp | Q38U-T2 54/71 raw (51 scored) | Q38U-T2-H11 52/71 raw (48 scored over 67) | 4 lost, 2 gained | **Rule acts most here, adds no passes (third llama.cpp weights).** 18 cut calls in 14 units were answered as turns; 8 of those units passed. 0 units lost in one pass, where harness9 lost 7, reran them and still counted 3 as lost (of those three, one passed here and two failed at their turn limit). The raw count moves by 2, inside the spread of two draws. 10 units hit the 1,800 s wall (1 passed) and 11 the turn limit (4 passed). 4 passes are excluded (the agent's shell reached the network: 2 by curl, 2 by pip), so the row scores 73.6 against 75.0 and Q38U-T2 stays the ranked row. 1.25 times the prompt tokens. Same driver confound as the Basalt pairs. |
| GLM-5.3-Flash, Spark pair | GLM-UP 56/71 (different setup) | GLM-T2-H11 59/71 | 5 gained, 2 lost | **Not a parity pair.** The setup and the harness both changed, and +3 is inside the margin. The rule did not fire (2 calls arrived as text: correction below). 11 of its 12 fails ended on the 3,600 s wall (13 units wall-stopped in all), so the wall, not the harness, is GLM's binding limit; `T2_w8` measures that. |

What this supports so far, for the paper:

- **The cut-call rule is a correctness fix, not a score lever.** Where the
  failure it targets occurs (Qwen4 on llama.cpp: 8 calls in one arm) it
  removes the infra loss and the units continue; the pass count does not
  move. Where the engine does not return the error it is inert: Basalt (0
  cut calls), and TensorFold, where cut calls do occur but arrive as text
  (correction of 2026-12-09, below).
- **Five 5090 pairs repeat within 2 units raw (54/54, 55/55, 53/52, 51/51,
  54/52); two Spark pairs dropped 4 and 5.** The 5090 rows say harness11 does not cost
  passes. That makes the harness the least likely of the three
  explanations for the Spark drops, but it does not name the cause.
- **Two Spark rows dropped and the cause is not known.** The harness9
  rerun is in (DS-T2-H9R, 2026-12-10: 62/71 on the code that read 65), so
  do not write "harness11 costs passes on the Sparks": for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) the
  old harness reads the same as the new one on today's pair. The
  explanations left are the Spark OS and driver window of 2026-12-04 and
  run-to-run spread, and one run before the window cannot separate them.
- **Serving speed, not platform, decides which limit binds.** DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) and
  GLM on the Sparks fail on the wall, Hy4 on the same pair on the turn
  limit; Inkling and three Qwen4 builds on the 5090 fail on the turn limit,
  Qwen3.8 and the Qwen4 Q8 build on both. A harness comparison
  across platforms confounds the two unless the `_w8` and `_x2` readings sit
  beside it ([the wall section above](#the-wall-is-not-normalized-for-speed-2026-12-06)).

### Correction (2026-12-09): the rule is blind on TensorFold

The DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) and GLM parity rows were first reported with "no tool call was
cut". That was read from `tool_call_parse_error` counts, which is the wrong
instrument on TensorFold: it returns a call cut by the output cap as raw
text inside the reply (`finish_reason: length`, an unterminated
`<｜DSML｜ invoke ...>` block on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), `<tool_call>...` on GLM), not as
the server error llama.cpp gives. Counted from the transcripts:

| Run | Engine | Calls cut, as the rule sees them | Calls that arrived as text |
|---|---|---|---|
| DS-T2-H11 | TensorFold | 0 | 9 in 8 units (5 passed) |
| GLM-T2-H11 | TensorFold | 0 | 2 in 2 units (1 passed); that the cap cut them is not yet confirmed from the finish reason |
| HY4-T2-H11 | vLLM | 0 | 0 |
| Q4-T2-H11 | llama.cpp | 8 in 7 units | not applicable |

So "the rule did not act" stands for both Spark TensorFold rows and "no
call was cut" does not. Each of those replies got the generic capped-reply
message ("do not repeat it"), not the cut-call message. In
168_linearizability_kv_c on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) the cut call was the unit's only file
write. For the paper: the cut-call rule has an engine-specific detector,
and the parity table measures the rule only where the detector works
(llama.cpp). A next-era fix is to recognise an open tool-call block in a
length-stopped reply (runner.py, an era file: not changed here).

### Budget ablations (turns and wall), same harness

| Model, platform | Base (harness11) | Larger budget | Churn | Reading |
|---|---|---|---|---|
| Qwen4-35B-A3B Mix-33G, RTX 5090 | Q4-T2-H11 54/71 raw | Q4-T2-X2 (twice the turns and wall) 54/71 raw | 5 lost, 5 gained | **Budget is used but does not move the count.** 22 units took more turns than T2 allows, 9 passed; 5 of the base run's 14 turn-limit fails passed. The same number of units fell the other way with budget to spare or exhausted (3 of the 5 ran all 120 turns and failed where the base passed within 60). Cost: 2.1 times the prompt tokens. On this model the 60-turn limit binds on a handful of units, an effect the size of seed spread. |
| Qwen4-35B-A3B SC117 Q5, RTX 5090 | Q4Q5-T2-H11 55/71 raw | Q4Q5-T2-X2 (twice the turns and wall) 55/71 raw | 4 lost, 4 gained | **Budget is used and converts nothing.** 17 units took more turns than T2 allows and 5 passed, all 5 units the base run had already passed. 0 of the base run's 8 turn-limit fails passed; both base wall fails failed again. The 4 gains all ended inside the base turn limit and wall, so they are a redraw; the 4 losses all stopped on their own with budget to spare. Of the 16 fails, 4 ended at the doubled turn limit, 4 at the doubled wall (three `168_linearizability_kv` units and `183_heston_little_trap`), 8 on their own. Cost: 2.05 times the prompt tokens. Second 5090 reading with the same answer as Mix-33G: on Qwen4 the count does not follow the budget. The row's SCORE (81.0 against 76.7) is an exclusion effect, 4 contaminated units against 1, and is not ranked. |
| Inkling 2 Mini SC117, RTX 5090, Basalt | INK-T2-SC117-H11 51/71 raw | INK-T2-SC117-X2 (twice the turns and wall) 52/71 raw | 0 lost, 1 gained | **Budget is used and buys one unit.** 23 units took more turns than T2 allows and 5 passed, 4 of them base passes; 1 of the base run's 18 turn-limit fails passed (`175_crdt_orset_rga`, at its doubled limit). 21 units ended at the doubled turn limit, 2 at the doubled wall. All six linearizability units and five of six bigint units fail at both budgets. Cost: 2.2 times the prompt tokens. New at this budget: 2 context overflows (`176_intermittent_500s_a`, `192_pike_regex`; prompt 257K to 259K plus the 8,192 cap over the 262K window), counted as fails; both fail in the base run too. Basalt's overflow 400 is not matched by the runner, so it retried instead of compacting (next-era fix). Third 5090 model-build with the same answer: the count does not follow the budget. |
| Qwen3.8 27B Uncensored MTP, RTX 5090, llama.cpp | Q38U-T2-H11 52/71 raw | Q38U-T2-X2 (twice the turns and wall) 58/71 raw | 1 lost, 7 gained | **The first 5090 budget reading whose count moves: +6 raw.** 5 of the 7 gains took more turns than the base limit allows (3 of them also ran past the base wall); the other 2 passed inside the base limits, a redraw. 25 units took more turns than T2 allows and 12 passed; 17 ran past the base wall and 6 passed. Of the base run's 7 turn-limit fails 2 passed, of its 9 wall fails 3. Qwen3.8 is the 5090 model whose base run ended the most fails at the wall (9 of 19, where the other three base rows have 0 to 2), and turns and wall were raised together, so the row does not say which one mattered. The 13 fails: 4 at the doubled turn limit, 7 at the doubled wall, 2 own stops. Cost: 2.24 times the prompt tokens, 19.7 unit-hours against 12.0. The arm ran in two parts (47 units from 2026-12-10, the campaign's rerun r2 of the 24 missing units on 2026-12-14) at comparable speed (102.8 and 104.7 completion tokens per wall second); the gain splits 4 gained, 1 lost and 3 gained, 0 lost between them. 4 contaminated units excluded (3 passes, 1 fail), 55 scored. One run, one seed. |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), Spark pair | DS-T2-H11 61/71 | DS-T2-H11-X2 (twice the turns, eight times the wall) 66/71 | 1 lost, 6 gained | **Budget is used and converts: +5.** All 6 gained units ran past the base wall and 5 of the 6 past the base turn limit; 5 of the 9 units the base run failed on its wall passed. 15 units ran past the base wall and 10 passed. No unit reached the larger wall (longest 15,951 s of 28,800); 3 of the 5 fails ended at the doubled turn limit, so the turn limit now binds. Cost: 3.9 times the prompt tokens. First budget arm where the count follows the budget, 5 above its same-era base, 3 above that base's seed repeat and 1 above the highest of the four base-budget readings (65). Turns and wall are raised together; the next row raises the wall alone. One run, one seed. |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), Spark pair | DS-T2-H11 61/71 | DS-T2-H11-W8 (four times the wall, same turns) 65/71 | 2 lost, 6 gained | **The wall alone carries most of it: +4 against +5 with twice the turns as well.** 5 of the 6 gained units ran past the base wall and all 5 ended the base run on its wall; 5 of the 9 units the base run failed on its wall passed, the same count as in the row above. 14 units ran past the base wall and 9 passed. No unit reached the larger wall (longest 9,571 s of 14,400); 4 of the 6 fails ran out of turns at the base limit, where the base run had no turn-limit end. The two budget rows differ by 3 gained and 4 lost: three `168` units ran out of turns here and passed there at turn 120, and two other `168` units pass only here. Cost: 1.6 times the prompt tokens. One run, one seed. |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), Spark pair, session caching off | DS1214-T2-H11 62/71 | DS1214-T2-H11-W8 (four times the wall, same turns) 67/71, **partial** | 1 lost, 6 gained | **The wall converts on the 1214 pack too: +5 with one unit unmeasured.** Stopped at 70 of 71 units for the caching-on rerun; the in-flight unit (`168_linearizability_kv_f`) has no row and counts as lost, a fail. 5 of the 6 gains ran past the base wall and all 5 ended the base run on its wall (`168_linearizability_kv_a` to `_d`, `173_taskgroup_cancel`); `122_gemm_blocked_b` passed inside the base budget, a redraw. Of the 8 units the base run failed on its wall, 5 passed. 17 units ran past the base wall and 14 passed. No unit reached the larger wall (longest 11,398 s of 14,400); 7 units ran out of turns at 60 and 4 passed; all 3 fails ran out of turns, so here too the turn limit binds once the wall is lifted. Against the same arm on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (DS-T2-H11-W8, 65/71): 4 gained, 2 lost. Cost: 2.5 times the prompt tokens of its base, 43.7 unit-hours against 22.4. Served with session caching off (efficiency 21 (17–23) against 28 (26–31) generated tok/s per solved question, median (IQR), for DS-T2-H11-W8 with it on), so its time figures read that serving setup; the caching-on rerun (Mia's recipe at 67f7fe4) supersedes it. One run, one seed. |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), Spark pair, session caching on (Mia's recipe at 67f7fe4) | DS1214-T2-H11-CACHE 62/71 | DS1214-T2-H11-CACHE-W8 (four times the wall, same turns) 63/71 | 2 lost, 3 gained | **With the cache on, the wall converts little: +1, with one unit lost to infrastructure.** 2 of the 3 gains ran past the base wall (`168_linearizability_kv_b`, `192_pike_regex`); `122_gemm_blocked_a` passed at 821 s, a redraw. Of the base run's 7 wall fails, 2 passed and 5 failed again, 3 of them now at the turn limit and 2 on their own stop. 8 units ran past the base wall and 4 passed. No unit reached the larger wall (longest 8,103 s of 14,400); of the 7 fails, 3 ran out of turns and 4 stopped on their own (two as turn 60 of 60). Both losses (`168_linearizability_kv_a`, `190_autograd_mlp`) are new programs with their own bugs. `168_linearizability_kv_f` is lost: the recipe's memory guard stopped rank 1 at 14:51:32 and the unit's last 57 turns failed against the unreachable server; counted as a fail. The rerun was dropped on 2026-12-18, so the unit stays lost. Against the caching-off partial DS1214-T2-H11-W8 (67/71): 1 gained, 5 lost, single seed on each side, and the two rows differ in recipe version and caching, so the gap between them is not read as a caching effect. Cost: 1.4 times the prompt tokens of its base, 26.1 unit-hours against 21.2; efficiency 30 (28–31) tok/s against 30 (29–32). 149 of 1,363 replies were empty at the cap (10.9%, against 10.7% in the base). One run, one seed. |
| DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), Spark pair, session caching on, Mia's recipe v1.4.2 (e3eaf5b) on both sides | DS1214D-T2-H11-CACHE-V142 63/71 | DS1214D-T2-H11-CACHE-V142-W8 (four times the wall, same turns) 67/71 | 0 lost, 4 gained | **The wall converts on the DERISKED pack: +4 on one recipe.** All 4 gains are units the base run failed on its wall (`168_linearizability_kv_a`, 7,159 s; `173_taskgroup_cancel`, 5,006 s; `183_heston_little_trap`, 6,088 s; `192_pike_regex`, 5,468 s); of the base run's 7 wall fails, 4 passed and 3 failed again (`168_linearizability_kv_c`, `_d`, `_e`), and its one turn-limit fail (`168_linearizability_kv_f`, 60 turns at 3,504 s) ran out of turns again (3,052 s). 12 units ran past the base wall and 9 passed; no unit reached the larger wall (longest 7,862 s of 14,400). 11 units used all 60 turns and 7 passed; the 4 fails are four `168_linearizability_kv` variants, 3 out of turns and 1 stopping on its own as turn 60 of 60, so once the wall is lifted the turn limit binds. Against the v1.4.1 T2 (DS1214D-T2-H11-CACHE-V141, 65, the base until 2026-12-17): 3 gained, 1 lost, with the recipe revision changed too; the two T2 rows differ by 1 gained and 3 lost, inside the spread of a repeat, so the same-recipe pair is the reading. SOLVE 100.0, LANG 91.1, SCORE 97.8, the highest of any measured row but the reference; listed, never ranked. Both sides keep patch 0086: 0 tool_call_parse_error events; 189 of 1,494 replies empty at the cap (12.7%, against 141 of 1,075, 13.1%, in the base). Cost: 1.87 times the prompt tokens of its base (41.0M against 22.0M), 27.5 unit-hours against 19.9, efficiency 29 (28–31) tok/s against 28 (26–30); arm 9 h 01 min against 5 h 59 min, in both nearly all of it the six `168` units, which run one after another. Against DS1214-T2-H11-CACHE-W8 (63, the stock 1214 pack on 67f7fe4): 4 gained, 0 lost; against DS-T2-H11-W8 (65, the 1017 pack): 3 gained, 1 lost. 4 of 4 fails TRUE_FAIL with a separate skeptic pass; integrity scan 0 flagged, no network command in any transcript. One run, one seed on each side. |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), Spark pair, session caching on, Mia's recipe v1.4.2 (e3eaf5b) on both sides | DS1214-T2-H11-CACHE-V142 63/71 | DS1214-T2-H11-CACHE-V142-W8 (four times the wall, same turns) 66/71 | 0 lost, 3 gained | **The wall converts on the stock 1214 pack on one recipe: +3.** All 3 gains are units the base run failed on its wall and passed past it (`168_linearizability_kv_b`, 8,565 s; `168_linearizability_kv_d`, 3,946 s; `192_pike_regex`, 7,071 s); of the base run's 8 wall fails, 3 passed and 5 failed again (`168_linearizability_kv_a`, `_c`, `_e`, `173_taskgroup_cancel`, `183_heston_little_trap`). 10 units ran past the base wall and 6 passed; no unit reached the larger wall (longest 8,565 s of 14,400). 8 units used all 60 turns and 4 passed; of the 5 fails, 3 ran out of turns at 60 (`168_linearizability_kv_a`, `_c`, `183_heston_little_trap`), `168_linearizability_kv_e` stopped on its own as turn 60 of 60 and `173_taskgroup_cancel` on its own at turn 36, so once the wall is lifted the turn limit binds here too. SOLVE 93.8, LANG 93.3, SCORE 93.7; listed, never ranked; the pack's highest reading stays the partial caching-off DS1214-T2-H11-W8 (67/71, 96.0). Against the DERISKED pack's T2_w8 on the same recipe (DS1214D-T2-H11-CACHE-V142-W8, 67): 2 gained (`168_linearizability_kv_d`, `_f`), 3 lost (`168_linearizability_kv_a`, `173_taskgroup_cancel`, `183_heston_little_trap`); against DS1214-T2-H11-CACHE-W8 (63, the same pack on 67f7fe4, one unit lost to infrastructure there): 3 gained, 0 lost; against DS-T2-H11-W8 (65, the 1017 pack): 4 gained, 3 lost. Both sides keep patch 0086: 0 tool_call_parse_error events; 212 of 1,404 replies empty at the cap (15.1%, against 141 of 1,140, 12.4%, in the base), 71 of them in the 5 fails. Cost: 1.80 times the prompt tokens of its base (41.0M against 22.8M), 28.0 unit-hours against 21.7, efficiency 29 (28–31) tok/s against 30 (29–32); arm 9 h 08 min, nearly all of it the six `168` units, which run one after another (32,841 s). 5 of 5 fails TRUE_FAIL with a separate skeptic pass (two searches over the CPU budget, two late rewrites that broke a passing version, one cancellation bug); integrity scan 1 flagged (a false match), 0 contaminated, no network command in any transcript. One run, one seed on each side. |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), Spark pair, session caching on, Mia's recipe v1.4.2 (e3eaf5b) on both sides | DS1214-T2-H11-CACHE-V142-W8 66/71 (T2_w8; the board's `budget_of` is DS1214-T2-H11-CACHE-V142) | DS1214-T2-H11-CACHE-V142-W8-C32 (the same wall and turns, the per-turn cap 8,192 to 32,768) 64/71 | 4 lost, 2 gained | **The larger cap converts nothing once the wall is lifted, and brings the wall back: −2, inside the spread of a repeat.** Gained `168_linearizability_kv_e` (turn 60 of 60, 6,407 s) and `173_taskgroup_cancel` (turn 48, 11,406 s); lost `168_linearizability_kv_d` and `_f` (60 turns each, 10,097 and 8,244 s), `190_autograd_mlp` (its own stop at turn 40) and `192_pike_regex` (on the wall at turn 40). 6 units reached the 14,400 s wall (none in the base) and 2 passed (`163_bigint_divmod_a`, `168_linearizability_kv_b`); 4 of the 7 fails ended there (`168_linearizability_kv_a` at turn 55, `_c` at turn 15, `183_heston_little_trap` at 54, `192_pike_regex` at 40), 2 at the 60-turn limit and 1 on its own stop. 18 units ran past T2's 3,600 s wall and 12 passed (base: 10, 6). Empty capped replies 139 of 1,461 (9.5%, all at exactly 32,768 tokens, 87 in the 7 fails) against 212 of 1,404 (15.1%) at the 8,192 cap; `168_linearizability_kv_c` spent 13 of its 15 turns on them. 0 tool_call_parse_error events, as in every v1.4.x row; 72 act nudges against 119. Cost: 2.49 times the completion tokens (7.87M against 3.16M), 0.97 times the prompt tokens, 57.9 unit-hours against 28.0; arm 18 h 54 min against 9 h 08 min, nearly all of it the six `168` units in series (67,948 s); efficiency 29 (27–32)‡ tok/s against 29 (28–31). Against DS1214-T2-H11-CACHE-V142 (63, T2 on the same recipe): 3 gained, 2 lost; against the DERISKED T2_w8 on the same recipe (DS1214D-T2-H11-CACHE-V142-W8, 67): 1 gained, 4 lost. SOLVE 90.8, LANG 91.1, SCORE 90.8; listed, never ranked. 6 of 7 fails TRUE_FAIL with a separate skeptic pass (over the CPU budget twice, a graded file left at its turn-4 draft, no file written, a truncation range too narrow, an activation the task does not have); `192_pike_regex` fails only on one hand-written validator case outside the task's stated grammar and passes every other case: a validator note, the verdict stands this era (65/71 if counted as a pass). 75 of the 139 empty capped replies end in one line repeated. Integrity scan 3 flagged (refused web searches), 0 contaminated, no network command; fixture roots fresh for 153, 49 and all six 168 units, every fixture lock in the window the arm's own. One run, one seed on each side. |
| Hy4-flash (NVFP4), Spark pair | HY4-T2-H11 55/71 | HY4-T2-W8 (four times the wall, same turns) 60/71 | 2 lost, 7 gained | **+5, and most of it is not the wall.** Only 3 units ran past the base wall (2 passed) and only 2 base fails had ended at the wall (1 passed here, inside the base wall). So 2 of the 7 gains used the extra wall. All 11 fails ended at the turn limit. 4 units that failed at the turn limit in the base passed at the same limit here: a redraw. The count lands on HY4-T2's 60 (harness9); the four bigint gains are 4 of the 8 units the parity row lost, the three linearizability gains failed in both earlier rows. Hy4 is turn-bound on the pair; its three readings of one setup are 60, 55, 60. Cost: 1.18 times the prompt tokens. |
| Hy4-flash (NVFP4), Spark pair | HY4-T2-H11 55/71 | HY4-T2-X2 (twice the turns, eight times the wall) 61/71 | 0 lost, 6 gained | **+6, and the extra turns were used, but the count is one above the wall-only row.** 4 of the 6 gained units took more turns than the base limit allows (`158_karatsuba_bytes_c` at turn 103; `168_linearizability_kv_b`, `_c` and `183_heston_little_trap` at turn 120 of 120); the other 2 passed inside the base limits, a redraw. 21 units ran past the base turn limit and 11 passed; 7 ran past the base wall and 3 passed; none reached the larger wall (longest 10,130 s of 28,800). 4 of the 11 units the base run failed at its turn limit passed here (the 11 counts every base fail that ended on turn 60 of 60; one of them, `183_heston_little_trap`, was also killed by the wall on that turn and is one of the base run's 2 wall fails too: 10 turn-limit only, 2 wall, 4 own stops = 16 fails), the same count HY4-T2-W8 converted at the base turn limit. Against HY4-T2-W8 (60): 4 gained, 3 lost, so on the count alone twice the turns is not separated from a redraw; SCORE moves more (87.4 against 83.2 and 82.8; SOLVE 87.7 against 81.5 in every earlier Hy4 T2 row). 6 of the 10 fails ended at the doubled turn limit. Four units fail in all four Hy4 T2 rows (`173_taskgroup_cancel`, `190_autograd_mlp`, `192_pike_regex`, `195_riscv_insn_budget`). Cost: 2.55 times the prompt tokens, 28.4 unit-hours against 19.8. One run, one seed. |
| GLM-5.3-Flash, Spark pair | GLM-T2-H11 59/71 | GLM-T2-W8 (four times the wall, same turns) 57/71 | 3 lost, 1 gained | **Wall is used and does not move the count.** The base run ended 11 of its 12 fails at the wall, so GLM looked wall-bound. With four times the wall, 16 units ran past the base wall and 5 passed, 4 of them base passes; 1 of the 11 base wall fails passed (`163_bigint_divmod_c`). The other 10 failed again: 7 at the 60-turn limit, 3 by stopping on their own. No unit reached the larger wall (longest 10,995 s of 14,400). The 3 losses all stopped on their own. So on GLM the wall only hid the turn limit: lift one and the other binds on the same units. Cost: 2.78 times the prompt tokens, 44.4 unit-hours against 29.4. Whether more turns convert these units is what the `T2_x2` arm answers (next row: they do not). 11 units in flight while the harness host slept were voided and rerun. One run, one seed. |
| GLM-5.3-Flash, Spark pair | GLM-T2-H11 59/71 | GLM-T2-X2 (twice the turns, eight times the wall) 58/71 raw | 3 lost, 2 gained | **More turns do not convert either.** Of the 7 units GLM-T2-W8 failed at the 60-turn limit, none passed with 120: 5 ran to 120 of 120 again and 2 stopped on their own after 103 and 110 turns. 11 units took more turns than T2 allows and 2 passed, 1 of them a conversion (`168_linearizability_kv_a`, turn 102, 13,457 s); the other gain (`163_bigint_divmod_c`, turn 16) is a redraw. No unit reached the larger wall (longest 21,570 s of 28,800). The 13 fails: 6 at the doubled turn limit, 7 own stops. 185 of the 194 replies that ran to the 8,192 cap carried neither text nor a tool call. Against GLM-T2-W8: 3 gained, 2 lost. Cost: 6.09 times the prompt tokens, 57.1 unit-hours against 29.4. GLM's readings at three budgets are 59, 57 and 58: on GLM the count follows neither the wall nor the turns. 1 contaminated pass excluded (`188_gmm_em`, a search of `/tmp` for files named like the task), 57 scored. One run, one seed. |

**Restriction ablations (cap, act nudge), queued 2026-12-16.** Max asked
whether T2 is too tight for the stronger models. The transcript audit and
the arms are in [HARNESS_LOOSENESS-2026-12-16](reports/HARNESS_LOOSENESS-2026-12-16.md).
DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) fails on the wall at T2 and on
the turn limit at T2_w8, and in both cases the replies that think to the
8,192 cap with no call spend the limit. On Qwen4-35B-A3B Mix-33G the turn limit
ends the fails, and the cap binds on file writes. Arms: `T2_c32`, `T2_nn`,
`T2_w8_c32`, `T2_loose`, `Q4_T2_c16`, `Q4_T2_c32`, `Q4_T2_nn`, `Q4_loose`. Rows
are entered here as they land. OPEN.

Budget rows carry `budget_of` on the board: listed and scored, never ranked,
so a model's rank is always read at the shared budget.

Run notes for the methods section (2026-12-08):

- **Exclusions move SCORE without a pass moving.** INK-T2-STOCK-H11 scores
  79.1 on 52 passes where INK-T2-STOCK scored 78.2 on 53, because two
  contaminated fails left the denominator. (Corrected 2026-12-21: an excluded
  unit counts as a fail, so nothing leaves the denominator; the higher SCORE on
  fewer passes came from which tasks passed and from the LANG rule of the day.
  Since the LANG fix the two read 76.4 and 75.3: the 52 passes cover more
  tasks, SOLVE 78.5 against 75.4.) A paper table should carry raw
  counts beside SCORE, and the agent shell on Linux needs a network deny so
  that these exclusions stop occurring (5 units across the last 3 rows).
- **A mid-run pace is not a forecast.** Q4Q5_T2 on harness11 stood at 41
  of 44 and ended 55 of 71: the hard units sit late in the suite order.
- **Two arms did not run, both for queue-script reasons, not model
  reasons.** I_T2_sc117: a bench helper pinned the GPU driver version and
  the container saw no GPU after the 2026-12-04 OS update. Q_T2: the queue
  passed the server key under a name the serve script does not read as an
  override. Both are requeued; neither touched a result.
- **A host outage voids rows by time window, not by outcome.** The board
  never lets a rerun replace a real verdict. The one recorded exception is
  `evals/boards/v5/voided.json` (2026-12-09): rows in flight while the
  harness host slept, passes and fails alike, give way to their rerun.
  Hy4's 18 voided rows held 15 passes; the rerun gave 16. For the methods
  section: the harness host must not be a laptop on battery, and a unit's
  wall clock should be measured on a monotonic clock that excludes host
  suspend.
- **The Spark queue lost two launches on 2026-12-09, for setup reasons.**
  The harness9-tree DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) rerun was refused by the preflight (the eval
  environment had been rebuilt from the harness11 lock), and DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)
  `T2_w8` was refused because its campaign state was created at an earlier
  commit of the tree. Both were requeued. The harness9 rerun was expected to run
  harness9 code in the harness11 environment. It did not: a run's start
  provisions the eval host even under `--skip-preflight`, so at 16:42 PST
  on 2026-12-10 it rebuilt the shared Python environment from the
  harness9 lock. DS-T2-H9R therefore ran harness9 code on harness9 client
  libraries, a closer repeat of DS-T2 than planned.
- **That rebuild cost three launches on 2026-12-10.** The environment
  stayed on the harness9 lock after the rerun ended, and the preflight of
  the harness11 trees refused the three arms queued behind it (Hy4
  `H_T2_x2`, GLM `T2_x2`, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) `T2_fa`) between 23:08 and 23:13. The
  environment was rebuilt from the harness11 lock and the three arms
  relaunched at 23:54, about 45 minutes late. Rule: trees with different
  lock files share one eval environment, so a run from an older tree must
  be the last in its queue, or the queue must run
  `scripts/eval-host.sh setup` from the next tree before the next arm.
- **The Mac host slept for 13 hours (07:31 to 20:28) during GLM's `T2_w8`.**
  Units in flight carry a wall clock that includes the sleep; they are
  rerun before the row is built, as Hy4's 18 were. Done 2026-12-10: 11
  units voided and rerun (7 passed, where 6 had passed inside the sleep
  window); the row is GLM-T2-W8.
- **An audit command overwrote a raw result file on 2026-12-10.** The
  first GLM `T2_w8` file in the eval tree was passed where the audit
  expects its output path and was replaced by an empty report. It was
  restored from an hourly local snapshot, byte-identical to the snapshot
  copy, before the row was built. Rule since: audits read copies of result
  files, never the originals in the eval tree.
- **The Mac harness host's `/tmp` is shared by concurrent units
  (2026-12-14, GLM `T2_x2`).** Every unit works in fixed, task-named
  directories under `/tmp` (`/tmp/eval_gmm`, `/tmp/eval_divmod`,
  `/tmp/eval_linz` and others; `evals/run_eval.py` locks each one per unit
  against a second harness), and the agent's shell can list them, so at
  `--jobs 4` a unit can see another unit's working files while both run. In this arm `188_gmm_em` listed
  `/tmp` and searched two other tools' temporary directories for files
  named like the task; it found nothing, and the pass is excluded by the
  scan's rule. Whether any unit read another unit's files was not checked.
  Closing the gap needs working directories that other units cannot list:
  a harness change, not made here (next-era list in docs/TODO.md). Since
  2026-12-26 (review U026-20) `evals/audit/integrity_scan.py` checks the
  read: a call that names another unit's `/tmp/eval_*` directory after that
  unit started is a `sibling` hit (contamination), and a listing that
  prints one is `sibling-listed` (info).

### Seed and weights controls: Qwen4 on harness9 (2026-12-06/07)

Entered 2026-12-14 from the board; the arms ran on the rig on 2026-12-06 and
2026-12-07.

| Setup | Base | Arm | Units | Reading |
|---|---|---|---|---|
| Qwen4-35B-A3B Mix-33G, RTX 5090, arm `Q4_T2_s1` (T2 under `--seed 1`) | Q4-T2 54/71 raw | Q4-T2-S1 57/71 raw | 2 lost, 5 gained | The only Qwen4 seed repeat. 6 units stayed `server_error` after the rerun and count as fails, so 57 is a lower bound. One of the 2 losses (`196_polyphase_resampler`) is one of those infra rows, not a model fail. |
| Qwen4-35B-A3B stock Q5, RTX 5090, arm `Q4Q5S_T2` (the control for the SC117 Q5 build) | Q4Q5-T2 55/71 raw | Q4Q5S-T2 54/71 raw | 6 lost, 5 gained | Stock against abliterated at the same quantization: 1 unit apart, inside the spread. 2 units stayed `server_error` after the rerun. |
| Qwen4-35B-A3B SC117 Q8, RTX 5090, arm `Q4Q8_T2` | Q4Q5-T2 55/71 raw | Q4Q8-T2 53/71 raw, 52 scored | 5 lost, 3 gained | Q5 to Q8 does not move the count. 7 fails ended on the wall. 2 units stayed `server_error` after the rerun. |

### Engine as a variable: Qwen4 on Strata (2026-12-14)

| Setup | Base | Arm | Units | Reading |
|---|---|---|---|---|
| Qwen4-35B-A3B, RTX 5090, arm Q4_T2's switches, harness 11 | Q4-T2-H11 54/71 raw (Mix-33G GGUF, llama.cpp); Q4Q5-T2-H11 55/71 raw (SC117 Q5 GGUF, llama.cpp) | Q4ST-T2-H11 47/71 raw, 44 scored (SC117 Strata Balanced pack, Strata v0.2.30, int8 KV, MTP draft 2) | 9 lost, 2 gained; 11 lost, 3 gained | **Lower by 7 to 8, outside every repeat on record, one seed.** Not a harness arm: the switches are equal and the engine and pack differ. Five units fail on Strata alone among five Qwen4 builds, none with a capped reply: wrong first versions, then one-command turns. Harness-relevant finding: Strata reserves answer room inside the reply cap (6,144 thinking + 2,048 answer) and drops a tool call cut at the cap, so the turn is empty and the harness 11 cut-call rule has nothing to answer (62 capped replies in 14 units, 61 mid-call, 44 empty, 0 `tool_call_parse_error`). Candidate for a later era: treat an empty reply that ended on `length` as a cut call. Faster decode (303 tok/s) did not shorten the run (6.2 h against 3.9 h). Report: `docs/reports/V5_QWEN4_STRATA_RTX5090-2026-12-14.md` |
| Qwen4-35B-A3B, RTX 5090, arm `Q4_T2_s1` (Q4_T2 under `--seed 1`), harness 11, the seed repeat (2026-12-15) | Q4ST-T2-H11 47/71 raw, 44 scored (unseeded) | Q4ST-T2-S1 50/71 raw, 47 scored (same tree, pack, serve and image) | 7 lost, 10 gained | **The repeat reads 3 higher, inside the spread; the gap to the GGUF builds shrinks from 6 to 3.** Both Strata readings are below all seven GGUF readings (53 to 57 raw); their mean, 48.5, is 6.1 below the GGUF mean. Paired against each GGUF row, the sign tests now give p = 0.27 to 0.55. 17 units changed sides, the most of any repeat pair on the board (seed repeats 2 to 7, harness-version repeats 2 to 11). Of the five units that failed on Strata alone in the first run, 4 passed here; the repeat fails 4 other units every GGUF build passes and passes 2 that every GGUF build fails. So the unit-level account of the first run is one draw. The reply-cap mechanism repeats: 49 capped replies in 16 units, 35 empty, 0 `tool_call_parse_error`. 24 turn-limit ends (8 passed), 2 wall stops. 4 contaminated units excluded (package installs that reached the index; 3 passes, 1 fail). Listed as a replicate, never ranked. Report section 11. |

Follow-up decided: a seed repeat of the same arm after the Qwen3.8 arm on the rig; a 16,384-cap arm (8,192 of answer room) only if the repeat confirms the reading.
Follow-up read (2026-12-15): the seed repeat ran (Q4ST-T2-S1, above). It confirms the direction (both Strata readings below every GGUF reading) and not the size (3 below the lowest GGUF reading, where the first was 6). Whether that is enough for the 16,384-cap arm is Max's decision.

### Failure audits: why DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) and Qwen4 fail their units (2026-12-09)

Max asked why each failed unit failed and what that says about the
harness. Two read-only audits read every failed unit's transcript:
DS-T2-H11 (10 fails, Spark pair) and Q4-T2-H11 (17 fails, RTX 5090),
the second cross-read against Q4Q5-T2-H11 and Q4-T2-X2. The full reports
are kept outside the repo (they quote solutions). Lines marked
**checked** were re-counted from the transcripts after the audits; the
rest are the audits' counts and are not yet re-derived.

| | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), Spark pair | Qwen4 Mix-33G, RTX 5090 |
|---|---|---|
| Fails read | 10 | 17 |
| Binding limit | the wall: no failed unit reached the turn limit | turns: 14 of 17 used all 60, none reached the wall (longest 1,109 s of 1,800 s) |
| Primary cause: model | 4 | 13 |
| Primary cause: budget | 2 | 2 (the two the doubled budget passed) |
| Primary cause: harness | 4 (see the caveat) | 1 |
| Primary cause: task | 0 | 1 (the logged Linux `dlsym` rule) |
| Replies that thought to the cap and made no call | 103 in the failed units, 79% of their wall (35% in passing units) | 89 of 920 turns in the failed units |
| Act nudge followed by a tool call | 22 of 114 (19%) | the next turn capped again 56 of 82 times |

Caveat on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s four "harness" units (168_linearizability_kv a, c, e,
f): the stall left no working file until near the wall. On harness9 the
linearizability units that did get working time still failed 5 of 6 on
speed, so removing the stall may convert these to model fails, not passes.

What the transcripts show, by behaviour:

1. **Thinking to the cap without acting is the largest single cost on
   both models, and the act nudge does not stop it.** On DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) a capped
   turn costs about 280 s of a 3,600 s wall. This is the same behaviour on
   two model families and two engines.
2. **Loops the repeat guard cannot see (Qwen4).** The guard needs the
   identical call three times in a row; a changed file name evades it.
   183_heston_little_trap wrote test2.py to test35.py, 33 files, with the
   same result (**checked**). In the doubled-budget run two units looped
   for 69 and 81 consecutive turns, which is where 150 of that run's extra
   turns went: a cause for "twice the budget, the same count".
3. **No awareness of the turn count until the end (Qwen4).** The budget is
   stated once at the start; the model's reasoning first mentions it at
   turn 58 in 10 of 14 turn-limit units. Both long loops broke on the turn
   the "3 turns left" notice appeared.
4. **The last turns often make things worse (Qwen4).** Five units ended
   with a worse file than an earlier one; one rewrote a compiling,
   test-matching file on its final turn.
5. **A correct answer that was never saved (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)).** In
   183_heston_little_trap a correct pricer existed in a scratch script
   with 270 s left and was never written to the graded path.
6. **Cut calls recover, at a cost (Qwen4).** 7 of 8 were followed by a
   smaller call, but 4 of the 5 failed units then wrote files through shell
   heredocs, which skip the edit diagnostics. One unit's 26K-character file
   cannot fit under the cap in one call at all.
7. **Cut calls are invisible on TensorFold** (the correction above;
   **checked**).

Candidate arms, one switch each, ranked by how many failed units showed
the behaviour. None had run when this list was written (arm 1 has since run, below); each needs its own row before it is believed.

| # | Change | Evidence | Era file? |
|---|---|---|---|
| 1 | A forced-act turn after a capped reply with no call, isolated on T2 (the switch exists; it has only run bundled, and on Basalt it kept thinking) | behaviour 1, both models | no: an existing switch  **Queued 2026-12-10 (Max) for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) as arm `T2_fa`**: T2 with the act nudge off and the forced-act turn on (after 2 capped turns with no call), nothing else changed, on harness11; read against DS-T2-H11 (61) and its seed repeat (63). **Ran 2026-12-11: DS-T2-FA-H11, 64/71.** 3 units gained against DS-T2-H11 and none lost; 3 gained and 2 lost against the seed repeat. All 33 forced turns (21 units) ended in a tool call, so behaviour 1 no longer ends a turn without a call; all 7 fails still ended on the wall, all in units that needed a forced turn. The score difference is inside the spread of the nudge readings (61 to 65), so the arm is not yet believed: it needs a seed repeat. |
| 2 | A stall guard keyed on repeated results, not repeated calls, with a recurring message | behaviour 2 | yes (runner) |
| 3 | A running "turn N of M" line, and an earlier notice that the file as it stands is what gets graded | behaviours 3, 4, 5 | yes (runner) |
| 4 | Recognise a cut call that arrives as text and send the cut-call message | behaviour 7 | yes (runner) |
| 5 | Do not charge a turn for an empty capped reply, or run the last three turns with thinking off (first check the engine honours it) | behaviour 1 at the end of a unit | yes (runner) |
| 6 | An append path named in the cut-call message, for files larger than one reply | behaviour 6 | yes (runner, tools) |
| 7 | State the per-reply cap and the wall in the system prompt | behaviour 1; weakest, the same words were ignored as a nudge | yes (system prompt: Max only) |

Only arm 1 can run on the current era. The rest are next-era proposals:
they change `agents/runner.py`, `agents/tools.py` or the system prompt.

Limits of these audits: one run per model, single seed; no validator was
replayed for Qwen4 (an arm was live on the rig), so its "would have
passed" readings are inference; two DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) replays were run in a
scratch directory. Which rule 173_taskgroup_cancel's timeout cases break,
and whether DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s two budget units pass with more wall, are not
determined (`T2_w8` answers the second).

Still to enter in this table as the arms end: nothing. From the parity list,
the DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) harness9 rerun is entered above as DS-T2-H9R, and I_T2_sc117 and Q_T2 on harness11 are entered above;
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s `T2_w8` is entered above as DS-T2-H11-W8 (and the partial, caching-off `T2_w8` of DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) as DS1214-T2-H11-W8), GLM's as GLM-T2-W8, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) `T2_x2` as DS-T2-H11-X2 and
`T2_s1` as DS-T2-H11-S1. All four `_x2` arms on the 5090 are entered above:
`Q4_T2_x2`, `Q4Q5_T2_x2`, `I_T2_sc117_x2` and, on 2026-12-14, `Q_T2_x2` as
Q38U-T2-X2. Its first file stopped at 47 of 71 units on 2026-12-10 when the
rig was shut down for a hardware check; instead of a full rerun, the
campaign's rerun r2 ran the 24 missing units on 2026-12-14, on the same tree,
at a comparable speed (102.8 and 104.7 completion tokens per wall second).
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) `T2_fa` is entered above as DS-T2-FA-H11 (2026-12-11), Hy4
`H_T2_x2` as HY4-T2-X2 (2026-12-11, 61/71), and GLM `T2_x2`, the last queued
arm, as GLM-T2-X2 (run 2026-12-13 13:58 to 2026-12-14 11:34 PST, 58/71 raw).
The harness host ran on battery from 11:34 and slept from 14:55 to 16:48 on
2026-12-11; the Hy4 arm had ended at 14:01, so none of its units has a clock
that includes the sleep. GLM `T2_x2` was first started at 16:51 PST on 2026-12-11, after the host woke
on the same tree; that start recorded 22 units, never wrote an END line, and
the arm was started again from zero at 2026-12-13 13:58 PST. The board row is
the second start alone: no row of the first start's file
(`eval-glm-5-3-flash-v5-thinking-first-t2-x2-20261211-165157.json`, kept in
the harness host's untracked results) is merged or used (noted 2026-12-17 in
the board backfill).

### A second DeepSeek pack and its serving recipe (2026-12-15 and 16)

Entered 2026-12-16 from the board. Not harness arms: the switches, harness
(harness11, era f6f53e9a) and tree (0ad85af9) are those of DS-T2-H11; the
weights, then the serving recipe and its session cache, change.

| Setup | Base | Arm | Units | Reading |
|---|---|---|---|---|
| T2 on DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), Mia's two-Spark 1214 recipe at 209f390, session cache off | DS-T2-H11 61/71 (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), cache on) | DS1214-T2-H11 62/71 | 1 lost, 2 gained | **Not separated from the 1017 pack** (61 and 63 there). 8 of 9 fails on the wall, 0 on the turn limit, as on 1017. 110 of 909 replies ran to the cap, 105 of them empty. 5 cut tool calls arrived in the form the harness11 rule recognises and were answered as turns, where 1017's arrived as text: weights and recipe changed together, so which one changed the format is not known. 9 of 9 fails TRUE_FAIL. |
| The same, recipe at 67f7fe4, session cache on | DS1214-T2-H11 62/71 | DS1214-T2-H11-CACHE 62/71 | 2 lost, 2 gained | **Two serving changes, no count change.** Efficiency 30 (29–32) against 24 (21–25) tok/s; 1,155 turns against 909; 10 wall-stopped units against 13. SCORE 89.6 against 92.3 through LANG, SOLVE equal. Neither the recipe version nor the cache is isolated. 131 of 1,155 replies at the cap, 123 empty; 8 cut calls answered. 9 of 9 fails TRUE_FAIL. |
| T2 on DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), Mia's two-Spark 1214 recipe v1.4.1 (3f1096c), session cache on; tree 59d827bb, the same era | DS1214-T2-H11-CACHE 62/71 (DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), 67f7fe4, cache on) | DS1214D-T2-H11-CACHE-V141 65/71 | 2 lost, 5 gained | **Weights and recipe revision changed together: not like-for-like.** Patch 0086 withholds a cut tool call whose arguments do not parse, so harness11's cut-call rule never fired: 0 tool_call_parse_error events (8 in the base); the cut turn reaches the model as a capped turn with no call and gets the capped-think nudge. 136 of 1,033 replies empty at the cap (13.2%, against 10.7%), 56 of them in the 6 fails; which of them were withheld calls is not visible. 11 units hit the wall, 5 passed; all 6 fails ended on the wall. Efficiency 29 (27–31) against 30 (29–32) tok/s. Which change moved the count (weights, 0086, 0077's prefill chunking) is not separated; the DERISKED T2 on v1.4.2 (same 0086) is the comparability check. 6 of 6 fails TRUE_FAIL. |
| The same T2 on the same pack, Mia's recipe v1.4.2 (e3eaf5b, 0086 kept, `SESSION_MARKS=0`), session cache on; tree 59d827bb, the same era | DS1214D-T2-H11-CACHE-V141 65/71 (v1.4.1) | DS1214D-T2-H11-CACHE-V142 63/71 | 3 lost, 1 gained | **The recipe step v1.4.1 to v1.4.2 is not separated from a redraw.** All 4 flipped units ran to the 3,600 s wall in one of the two runs: `163_bigint_divmod_a` passed here as the wall struck, `183_heston_little_trap` and `192_pike_regex` passed there as it struck and failed here on it, and `168_linearizability_kv_f` passed there at the wall and here ran out of turns at 3,504 s. 2 units and 4 flips sit inside the 1017 pack's same-setup T2 spread (61 to 65; its harness11 seed pair 4 gained, 2 lost). 9 units hit the wall, 2 passed (V141: 11, 5); 7 of 8 fails on the wall, 1 at the turn limit. 0 tool_call_parse_error events in both; 141 of 1,075 replies empty at the cap (13.1%, against 13.2%), 81 of them in the 8 fails. Efficiency 28 (26–30) against 29 (27–31) tok/s. Listed; the board ranks V141 (the higher SCORE), as for the two stock 1214 recipe rows above. 8 of 8 fails TRUE_FAIL with a separate skeptic pass; integrity scan 1 flagged (refused attempts in a pass), 0 contaminated. |
| The same T2 on the same pack, Mia's recipe v1.5.2 (f8a3630, image `...-d8a2bd6625aa`; 0086 kept, 0094 to 0118 added, `SESSION_MARKS=0`, 0106's caps and the loop guard pinned off, the vision sidecar on and idle), session cache on; tree 93bb6612, the same era | DS1214D-T2-H11-CACHE-V141 65/71 (v1.4.1) | DS1214D-T2-H11-CACHE-V152 65/71 | 4 lost, 4 gained | **The served recipe's first v5 reading: the same count, not separated from a redraw.** Gained `163_bigint_divmod_a`, `168_linearizability_kv_a`, `_d`, `_e`, each a wall fail in V141 that passed here as the 3,600 s wall struck; lost `168_linearizability_kv_b`, `183_heston_little_trap`, `192_pike_regex`, each passed in V141 as the wall struck and failed here on it, and `190_autograd_mlp`, a wrong result on its own stop at turn 46. Against the v1.4.2 T2 (63): 4 gained, 2 lost. The pack's three T2 readings, 65, 63, 65, sit inside the 1017 pack's same-setup spread (61 to 65). SCORE 89.7 against 94.9: SOLVE 87.7 against 96.9 (the four base-task losses), LANG 95.6 against 88.9. 10 units hit the wall, 5 passed (V141: 11, 5); of 6 fails, 5 on the wall, 1 on its own stop. 0 tool_call_parse_error events, as on every v1.4.x row; 139 of 1,121 replies empty at the cap (12.4%, against 13.2%), 45 of them in the 6 fails; 82 act nudges. 31.2 completion tokens per agent-second against 30.4. beast-gate's DSML repair and schema passes skip eval requests (the runner's `X-OpenBeast-Gate-Defaults: off`). Listed; the board ranks V141 (the higher SCORE). 6 of 6 fails TRUE_FAIL with a separate skeptic pass (one unit made no tool call in 12 turns, every reply at the cap, at the arm's usual reply rate); integrity scan 1 flagged (a refused web search in a pass), 0 contaminated. |
| The same T2 on the same pack, Mia's recipe v1.6.1 (1035d44, image `...-84df67098562`; 0119 to 0135 added, v1.6.0's new keys pinned to v1.5.2's behaviour: `TOOL_GRAMMAR=0`, `SESSION_DISK=1`, sampling in `SERVE_EXTRA`; the vision sidecar on and idle), session cache on; tree 93bb6612, the same tree and era as V152 | DS1214D-T2-H11-CACHE-V152 65/71 (v1.5.2) | DS1214D-T2-H11-CACHE-V161 64/71 | 2 lost, 1 gained | **The recipe step v1.5.2 to v1.6.1 shows no regression.** Gained `190_autograd_mlp` (a pass on its own stop at turn 55, 2,666 s; a wrong result on its own stop in V152); lost `168_linearizability_kv_a` and `_d`, both passed in V152 as the 3,600 s wall struck and wall fails here. The solve rate of this T2 setup on v1.5.2 (five repeats) is E 64.2, 90% range 62.4 to 66.0: 64 is inside it, so the count does not separate the recipe step from a redraw (`0131` also moves `top_k` requests onto the fused draft-sampling path: the same distribution, other draws). SCORE 90.8 against 89.7: SOLVE 90.8 against 87.7, LANG 91.1 against 95.6. 10 units hit the wall, 3 passed (V152: 10, 5); all 7 fails ended on the wall, none at a turn limit or on its own stop. 0 tool_call_parse_error events, as in V152 (`0131`'s DSML orphan recovery had nothing visible to act on); 157 of 957 turns empty at the cap (16.4%, against 12.4%), 65 of them in the 7 fails; 100 act nudges against 82. 30.1 completion tokens per agent-second against 31.2; efficiency 28 (26–29)‡ against 30 (28–33)‡, so the rise the review expected from `0131`, `0132` and `0134`/`0135` did not show (whether V152's own container ran with graphs off is unknown). Listed; the board ranks V141 (94.9). 7 of 7 fails TRUE_FAIL with a separate skeptic pass (0 of 64 passes overturned; 183 a near miss, its working draft left in a scratch file at the wall); integrity scan 0 flagged, 0 contaminated; overflow audit 0 rows. |
| T2 on DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), Mia's recipe v1.4.2 (e3eaf5b, 0086 kept, `SESSION_MARKS=0`), session cache on; tree 59d827bb, the same era | DS1214-T2-H11-CACHE 62/71 (67f7fe4) | DS1214-T2-H11-CACHE-V142 63/71 | 1 lost, 2 gained | **The stock pack's control on v1.4.2: not separated from a redraw.** `122_gemm_blocked_a` passed at 285 s (a stop on its own in the base), `168_linearizability_kv_f` passed as the 3,600 s wall struck (out of turns in the base), and `168_linearizability_kv_a` passed there as the wall struck and failed here on it. 10 units hit the wall, 2 passed (base: 10, 3); all 8 fails on the wall (base: 7 wall, 1 turns, 1 own stop). 0 tool_call_parse_error events (8 in the base, 0086); 141 of 1,140 replies empty at the cap (12.4%, against 10.7%), 68 of them in the 8 fails. Efficiency 30 (29–32) against 30 (29–32) tok/s. Against the DERISKED T2 on the same recipe (DS1214D-T2-H11-CACHE-V142, 63): 1 gained, 1 lost, the same SOLVE and LANG. Listed; the board ranks DS1214-T2-H11 (the higher SCORE), as for the other recipe rows of the pack. 8 of 8 fails TRUE_FAIL with a separate skeptic pass (192_pike_regex a lint-only fail on a banned identifier); integrity scan 3 flagged, 0 contaminated. |
| The same T2 on the stock pack, Mia's recipe v1.4.5 (e3571c7, image `...-b8fada8cbca9`; 0100 and 0108 added, `SESSION_MARKS=0`, 0106's caps and the loop guard pinned off), session cache on; tree c832fce1, the same era | DS1214-T2-H11-CACHE-V142 63/71 (v1.4.2) | DS1214-T2-H11-CACHE-V145 62/71 | 3 lost, 2 gained | **The parity control on v1.4.5: the recipe step is not separated from a redraw.** Gained `168_linearizability_kv_a` and `183_heston_little_trap`, both passed as the 3,600 s wall struck (both wall fails in the base); lost `122_gemm_blocked_e` (its own stop at turn 12), `168_linearizability_kv_f` (its own stop at turn 59 of 60, over the CPU budget) and `175_crdt_orset_rga` (on the wall). 10 units hit the wall, 3 passed (base: 10, 2); 7 of 9 fails on the wall, 2 on their own stop, none at a turn limit (base: all 8 on the wall). 0 tool_call_parse_error events, as on v1.4.2; 145 of 1,078 replies empty at the cap (13.5%, against 12.4%), 78 of them in the 9 fails, 3 with text only, none carrying a call; 91 act nudges against 84. 29.1 completion tokens per agent-second against 30.1; efficiency 30 (28–32)‡ against 30 (29–32)‡. The pack's four T2 readings are now 62, 62, 63, 62. Listed; the board then ranked DS1214-T2-H11 (92.3 then, 89.1 since the LANG fix of 2026-12-21; this row 89.6); since 2026-12-19 the pack's ranked row is DS1214-T2NN-H11-CACHE-V145. 9 of 9 fails TRUE_FAIL with a separate skeptic pass (0 of 62 passes overturned; `192_pike_regex` a real model bug this time, not the out-of-spec validator case); integrity scan 0 flagged, 0 contaminated; fixture roots clean. The base of the v1.4.5 arms (`T2_nn`, `T2_c32`, `T2_loose`, XH, `T2_rb`, `T2_ar`). |

**Void, not boarded (2026-12-15):** a first T2 attempt on DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw),
results file `eval-deepseek-v4-1-flash-1214-v5-thinking-first-t2-20261215-035500.json` (tree 0ad85af9, 2
scorable units, END rc=143), never scored: the arm started 03:54 PST on the 1214 pack, and at 04:05 the
serving window rolled the pair back to DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) because
the window's check used a stale gate key; the 1017 serve answers any model id, so later units were
answered by 1017. Stopped 04:26. The 1214 T2 that counts is DS1214-T2-H11 (above). The file was never
copied to the board (`evals/boards/v5/`); the reason was only in a private run folder until this note.

The wall-only readings of the 1214 pack are in the budget table above:
DS1214-T2-H11-W8 (caching off, partial, +5), DS1214-T2-H11-CACHE-W8
(caching on, +1 with one unit lost to infrastructure) and, on Mia's recipe
v1.4.2, DS1214-T2-H11-CACHE-V142-W8 (+3 against the v1.4.2 T2, 66/71), and
that `T2_w8` with the cap at 32,768, DS1214-T2-H11-CACHE-V142-W8-C32 (64/71,
2 gained and 4 lost against it; the wall binds again). The cap at 32,768 at
T2's own wall, on Mia's recipe v1.4.5, is DS1214-T2C32-H11-CACHE-V145
(58/71, 2 gained and 6 lost against the v1.4.5 T2; the v1.4.5 looser-arm
table below). OPEN: a `T2_x2`, so
the top tier has its full budget pair on a second pack.
DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) has
its T2 on v1.4.1, v1.4.2, v1.5.2 and v1.6.1 (above; the v1.6.1 T2, DS1214D-T2-H11-CACHE-V161,
64/71, is the served recipe's reading since 2026-12-24 and the in-recipe control of the omp 19.8.14
arm on it; the v1.5.2 T2 is the control
of that recipe's `T2_nn`, DS1214D-T2NN-H11-CACHE-V152, 63/71, in the v1.5.2
looser-arm table below, and of its `T2_loose`, DS1214D-T2LOOSE-H11-CACHE-V152,
67/71, a budget reading in the same table, run 2026-12-22 after the omp arms)
and its `T2_w8` on v1.4.2 (budget
table above, DS1214D-T2-H11-CACHE-V142-W8, 67/71, read against the v1.4.2
T2); the queued `T2_w8` on v1.4.1 never started. That `T2_w8` is the
highest SCORE of any listed row on the v5 board (the reference apart) and
of every DeepSeek row; since 2026-12-17 the board shows each ranked model's
highest reading at any budget next to its ranked row (`v5-highest` block,
`evals/v5_board.py` `highest_per_model`; RESULTS.md "Highest measured
reading per model (any budget)"). A display change: no rank moves, and the
budget rule (`budget_of`: listed, never ranked) is unchanged.

**Recipe step v1.4.2 -> v1.4.5 for the stock 1214 pack (2026-12-18).** This is a serving change, not a harness arm:
harness11 (era f6f53e9a) and the switches stay as they are.

- **What changes.** Max decided (about 09:40 PST) to move DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) from Mia's
  1214 recipe v1.4.2 (`e3eaf5b`, image `...-61b951c4bf15`) to v1.4.5 (`e3571c7`, image `...-b8fada8cbca9`) once the
  running `T2_w8_c32` ends. Every Spark arm left runs on v1.4.5. The weights stay at `d6b31baf`.
- **Why.** Max's standing rule is Mia's latest recipe before the next run. v1.4.5 also fixes a TP2 crash on a resumed
  session (`0094`), which our session cache can hit.
- **What reaches harness11.** Two patches act only on malformed or cut tool calls:
  - `0100` accepts DSML parameters without `string=`;
  - `0108` withholds a bare tool-call opener cut at the cap, as `0086` already did for a cut call with arguments.

  The other patches are speed-only, act only with vision or session marks (both off), or are opt-in knobs, which are
  pinned off. Those knobs are `0106`'s per-effort thinking caps and the loop guard
  ([review](reports/MIA_1214_RECIPE_V145-2026-12-18.md)).
- **How to read the new rows.** So v1.4.5 rows are not like-for-like with v1.4.2 rows on capped turns. Each v1.4.5 arm
  is read against T2 on v1.4.5, the parity control that runs first. That control is read against
  DS1214-T2-H11-CACHE-V142 (63/71) only to judge whether the recipe step moved the count beyond a redraw.
- **What runs again on v1.4.5, in this order** (Mac chain `~/openbeast-runs/spark-v145-chain.sh`):
  1. `T2` (the control), then `T2_nn`, `T2_c32` and `T2_loose`. These run from tree `c832fce1` with state-dir suffix
     `miav145`; the arm definitions are byte-identical to `59d827bb`'s.
  2. `XH_OPENCODE_DS1214`.
  3. `T2_rb` and `T2_ar` (suffix `miav145-sched`; Gate 0 is repeated on v1.4.5 first). **Not run:** the chain
     stopped 2026-12-20 before they started; re-plan on the served recipe (1214-DERISKED on v1.6.1) after
     Gate 0 ([LEFT-OFF-2026-12-20](reports/LEFT-OFF-2026-12-20.md) section 2).
- **Each row records the recipe.** Every state dir gets a `serving-recipe.json` with the commit, tag and image read on
  spark-1 before the arm.
- **What stays on v1.4.2.** `T2_w8_c32` (miav142) is the last v1.4.2 arm. Its base is the v1.4.2 `T2_w8`
  (DS1214-T2-H11-CACHE-V142-W8, 66/71), so it stays a same-recipe pair. `T2_w8` is not repeated on v1.4.5.
  It ended 2026-12-19 02:57 PST: DS1214-T2-H11-CACHE-V142-W8-C32, 64/71 (budget table above).
- **How it went (2026-12-19).** The window ended `DONE:` at 04:30 PST: conformance PASS, 6.5 / 6.5 GiB MemAvailable
  unit-started on spark-1 / spark-2, the v1.4.2 prepared folders reused (0 written) and the cache key folders unchanged
  ([review](reports/MIA_1214_RECIPE_V145-2026-12-18.md#how-the-window-ran-2026-12-19)). The parity `T2` ran 05:01 to
  11:02: **DS1214-T2-H11-CACHE-V145, 62/71**, 2 gained and 3 lost against DS1214-T2-H11-CACHE-V142 (63/71), inside the
  spread of a repeat (recipe table above). It is the base of the v1.4.5 arms. `T2_nn` ran 11:02 to 17:03: **DS1214-T2NN-H11-CACHE-V145, 65/71**, 3 gained and 0
  lost against it, single seed, not separated from a redraw (looser-arm table below). `T2_c32` ran 17:03 to 23:19: **DS1214-T2C32-H11-CACHE-V145, 58/71**,
  2 gained and 6 lost against it, a budget reading (looser-arm table below); `T2_loose` started at 23:19.

### Looser-harness arms: Qwen4 on the RTX 5090 (2026-12-16 and 17)

Entered 2026-12-17 from the board. The arms of
`docs/reports/HARNESS_LOOSENESS-2026-12-16.md` (section 4), run on the rig
from tree `6c6f095f` (`bb5349b7` + the arms), harness11 (era f6f53e9a), one
unit at a time, `-ub 64` (the 30,000 MiB line, that report's section 5).
One variable per arm against a control run in the same queue. Single seed
each; the unit lists and the counts are in that report's section 7, the
failure audit in `evals/audit/reviews/q4-loose-failure-audit-2026-12-17.md`.

| Setup | Base | Arm | Units | Reading |
|---|---|---|---|---|
| Q4_T2 rerun as the queue's control (`-ub 64`, otherwise Q4-T2-H11's setup) | Q4-T2-H11 54/71 raw | Q4-T2-H11-UB64 54/71 raw, 54 scored | 5 lost, 5 gained | **A repeat.** The churn of one setup run twice; `replicate_of: Q4-T2-H11`, listed, never ranked. 176 of 1,926 replies at the cap (171 empty). After an act nudge the next reply made a call 30 times in 121 (25%). |
| Reply cap 8,192 to 32,768 (`Q4_T2_c32`) | the control 54 raw | Q4-T2-C32-H11 54/71 raw, 52 scored | 6 lost, 6 gained | **No count change.** Replies at the cap 176 to 31, empty capped replies in fails 124 to 25; 15 of 17 fails still end on the turn limit. Cost: 1.7 times the completion tokens, 1.8 times the agent time (7.1 against 4.0 hours). Two units reached the 1,800 s wall, both passes. A larger per-turn budget, so `budget_of: Q4-T2-H11` (controller decision 2026-12-17): listed, never ranked, though its SCORE (78.6) is above the base's 78.0. |
| Act nudge off, no act prompt at all (`Q4_T2_nn`) | the control 54 raw | Q4-T2-NN-H11 54/71 raw, 52 scored | 4 lost, 4 gained | **No count change.** 146 empty capped replies against 171; the repeat guard fired 17 times against 3; 4.5 agent-hours against 4.0. A pure harness switch: competes; SCORE 77.4, below Q4-T2-H11, which stays the ranked row. |
| Reply cap 8,192 to 16,384 (`Q4_T2_c16`, the dose between the control and `Q4_T2_c32`; entered 2026-12-17 by the backfill) | the control 54 raw | Q4-T2-C16-H11 55/71 raw, 54 scored | 5 lost, 6 gained | **One unit up, inside the spread of a repeat.** Replies at the cap 176 to 80 (76 empty, 72 of them in turns 1 to 20, the opening plan), empty capped replies in fails 124 to 50 (13 of 16 fails); 13 of 16 fails still end at the turn limit (4 of them a task_done on the last turn). Cost: 1.2 times the completion tokens, 1.1 times the agent time (4.4 against 4.0 hours); no unit reached the wall. Against Q4-T2-C32-H11: 5 gained, 4 lost. 124_rkf45, a pass, is excluded (the agent's shell fetched a public page with the coefficients; audit `evals/audit/reviews/q4-loose-c16-failure-audit-2026-12-17.md`, 15 of 16 fails TRUE_FAIL, the 16th the Linux dlsym stop). `budget_of: Q4-T2-H11`, as the 32,768 arm: listed, never ranked; SCORE 79.7 against the base's 78.0. |
| All three loosened at once (`Q4_loose`: `Q4_T2_x2`'s twice the turns and wall, the 32,768 cap, the act nudge off; entered 2026-12-17) | Q4-T2-X2 54 raw (the same turns and wall); the control 54 raw | Q4-T2-LOOSE-H11 57/71 raw, 57 scored | against Q4-T2-H11: 5 lost, 8 gained; against Q4-T2-X2: 5 lost, 8 gained | **Three units up, inside the spread of a repeat** (the unchanged T2 setup read 54, 57, 54 and 54 raw; no effect is read). 9 of 14 fails still end at the 120-turn limit (3 a task_done on the last turn), 4 stop on their own, 1 at the wall. Replies at the cap 53 (50 empty, 42 of them in turns 1 to 20). First context overflows on this model: 2 units reached the 262,144 window at turn 119 of 120 and were compacted, no verdict effect. Cost: 6.24M completion tokens (2.1 times Q4-T2-X2), 9.9 agent-hours against 6.2 and 4.0 (control). No off-host access in any transcript; 163_bigint_divmod_a, a fail, excluded for a shell listing of sealed paths; 124_rkf45 passes a validator too weak to catch a wrong method (a validator note). Audit `evals/audit/reviews/q4-loose-bundle-failure-audit-2026-12-17.md`: 14 of 14 fails TRUE_FAIL (163_a contested). `budget_of: Q4-T2-H11`: listed, never ranked; SCORE 81.7 against the base's 78.0 (the seed repeat Q4-T2-S1 reads 81.6). |

Reading for the hypothesis of the cross-tier ledger below: on this tier-3
model, T2's cap and nudge did not hold the count down. Its fails end on the
turn limit (14, 15 and 14 of 17), which neither lever changes, and a
doubled turn limit (Q4-T2-X2) did not move the count either. The dose
between them (`Q4_T2_c16`, 2026-12-17) read 55 raw: the cap at 8,192,
16,384 and 32,768 gives 54, 55 and 54 raw, a flat line inside the spread of
a repeat, and at 16,384 the empty capped replies move to the opening turns
while 13 of 16 fails still end on turns. The bundle (`Q4_loose`, all three
loosened at twice the turns and wall, 2026-12-17) read 57 raw: +3 against
Q4-T2-H11 and Q4-T2-X2, the same distance as the seed repeat Q4-T2-S1 (57)
from Q4-T2 (54), so inside the spread of a repeat; 9 of its 14 fails still
end on the doubled turn limit. Every Qwen4 loosening on this tier-3 model
reads 54 to 57 raw.

### Looser-harness arms: DeepSeek-V4.1-Flash-1214 on the Spark pair, Mia's recipe v1.4.5 (2026-12-19)

Entered 2026-12-19 from the board. The arms of
`docs/reports/HARNESS_LOOSENESS-2026-12-16.md` that run on Mia's two-Spark
1214 recipe v1.4.5 (e3571c7, image `...-b8fada8cbca9`, session cache on,
`SESSION_MARKS=0`, 0106's caps and the loop guard off), from tree `c832fce1`
(harness11, era f6f53e9a), `--jobs 4 --slots 4`, each read against the T2
that ran first on the same recipe and tree, DS1214-T2-H11-CACHE-V145
(62/71). Single seed each; the stock pack's four T2 readings are 62, 62,
63 and 62 (the recipe table above).

| Setup | Base | Arm | Units | Reading |
|---|---|---|---|---|
| Act nudge off (`T2_nn`, `OPENBEAST_AGENT_ACT_NUDGE=0`; forced act is off in T2 already; the capped-reply recovery, which hands the reasoning tail back after each capped reply, still runs) | DS1214-T2-H11-CACHE-V145 62/71 | DS1214-T2NN-H11-CACHE-V145 65/71 | 0 lost, 3 gained | **+3, all one way, single seed: not separated from a redraw.** 65 is 2 above the highest of the pack's four T2 readings (62, 62, 63, 62); 3 flips are too few to read a direction (a sign test on 3 of 3 gives 0.25), and DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s four same-setup T2 readings span 61 to 65. Gained `122_gemm_blocked_e` (a pass at turn 22, 1,219 s; its own stop with a wrong result at turn 12 in the base), `168_linearizability_kv_d` and `175_crdt_orset_rga` (both passed as the 3,600 s wall struck; both wall fails in the base). All 6 fails ended on the wall (the base: 7 of 9 on the wall, 2 on their own stop), none at a turn limit; 13 units reached the wall and 7 passed (the base: 10, 3). No nudge was sent (the base: 91). 160 of 1,048 replies ran to the cap, 156 with neither text nor a call (14.9%, against 145 of 1,078, 13.5%), 57 of them in the 6 fails, 4 with text only, none carrying a call; the longest run of empty capped replies in a row was 12 (in `168_linearizability_kv_e`, which never wrote its file) against 10 in the base, and 11 units had a run of 5 or more against 10. 0 tool_call_parse_error events. 2.29M completion tokens against 2.19M, 20.1M prompt tokens against 22.5M, 22.0 agent-hours against 20.9, 28.9 completion tokens per agent-second against 29.1; efficiency 30 (28–31)‡ against 30 (28–32)‡. 6 of 6 fails TRUE_FAIL with a separate skeptic pass (0 of 65 passes overturned): `168_linearizability_kv_b` and `_c` over the CPU budget, `_e` never wrote its file (12 of 12 replies empty at the cap, the longest such run in either arm; one unit, not read as an effect), `_f` had a passing version at turn 45 and broke it with a later patch, `173_taskgroup_cancel` as in the control, `192_pike_regex` a different fault from the control's; integrity scan 0 flagged, 0 contaminated, no network command; fixture roots clean; overflow audit 0 rows (`evals/audit/reviews/ds1214-t2nn-v145-*`). A pure harness switch, portable (it removes a prompt), so it competes: SCORE 93.2 (SOLVE 93.8, LANG 91.1) is above DS1214-T2-H11 (92.3 then, 89.1 since the LANG fix of 2026-12-21), so it is now the stock 1214 pack's ranked row, still #3. The shipped DeepSeek setup stays T2 (with the nudge). |
| Per-turn cap 8,192 to 32,768 at T2's wall (`T2_c32`, `OPENBEAST_AGENT_MAX_TOKENS=32768`; the nudge, turns and 3,600 s wall unchanged) | DS1214-T2-H11-CACHE-V145 62/71 | DS1214-T2C32-H11-CACHE-V145 58/71 | 6 lost, 2 gained | **−4, single seed: the count the 1017 prior predicted (a loss), with the wall as the route.** 58 is 4 below the lowest of the pack's four T2 readings (62, 62, 63, 62) and below the 1017 pack's same-setup span (61 to 65); 8 flips split 2/6 (a sign test gives 0.29), so the flips alone do not separate it from a redraw. Lost `163_bigint_divmod_c`, `176_intermittent_500s_a` and `196_polyphase_resampler` (passes inside the wall in the base) and `168_linearizability_kv_a`, `183_heston_little_trap` and `195_riscv_insn_budget` (passes as the wall struck in the base); gained `122_gemm_blocked_e` (its own stop with a wrong result in the base) and `175_crdt_orset_rga` (a wall fail in the base). All 13 fails ended on the wall with a reply in flight (the base: 7 of 9 on the wall); 17 units reached it and 4 passed (the base: 10, 3). Replies at the cap fell from 148 of 1,078 to 33 of 836 (all 33 empty, 24 in 12 of the 13 fails), but each now took a median of 1,129 s against 286 s at the same 29 tok/s: the 33 took 32,752 s, 25,096 s of it in the fails (51% of their time); 6 fails never wrote their graded file, each after 2 or 3 capped replies. A second route: replies that ran past 8,192 tokens and ended in a call took about 14,400 s in the fails (`176_intermittent_500s_a` ran out of its 6,000 s wall with no capped reply). 7 act nudges against 91; 0 tool_call_parse_error events. 2.52M completion tokens against 2.19M, 12.4M prompt tokens against 22.5M, 24.4 agent-hours against 20.9, 28.6 completion tokens per agent-second against 29.1; efficiency 30 (28–32)‡ against 30 (28–32)‡. 13 of 13 fails TRUE_FAIL with a separate skeptic pass (0 of 58 passes overturned): six never wrote their file, `168_linearizability_kv_c` and `_d` over the CPU budget, `163_bigint_divmod_c` broke a passing version with a later change, `173_taskgroup_cancel` crashes on a hidden case, `176_intermittent_500s_a` and `192_pike_regex` fail hidden cases they had diagnosed, `196_polyphase_resampler` fails hidden cases; integrity scan 1 flagged, 0 contaminated (a curl that could not connect and a refused fetch in `192_pike_regex`, a fail); fixture roots clean; overflow audit 0 rows (`evals/audit/reviews/ds1214-t2c32-v145-*`). A larger per-turn budget, so a budget reading of the v1.4.5 T2 (`budget_of`), listed, never ranked; SCORE 83.2 (SOLVE 78.5, LANG 97.4). With the v1.4.2 `T2_w8_c32` (−2 at four times the wall), the 1214 pack's two 32,768-cap readings both read below their 8,192 bases. |
| Everything loosened at once (`T2_loose`: T2_x2's turns and wall, the per-turn cap 8,192 to 32,768, `OPENBEAST_AGENT_ACT_NUDGE=0`; started 2026-12-19 23:19 PST) | DS1214-T2-H11-CACHE-V145 62/71 | none (partial, 63 passed of 66 finished units) | not read | **Interrupted, not boarded.** Stopped at 15 h 27 min when Max stopped every outstanding experiment on 2026-12-20 (14:46 PST), with 5 units unfinished; the three fails so far were `163_bigint_divmod_f`, `168_linearizability_kv_a` and `_b`. A partial run is not a reading: no count, flip or SCORE is taken from it. `evals/campaign.py` can resume it with the same command, banked rows kept; it would board only when complete, as a budget reading of the v1.4.5 T2 (`budget_of`) ([LEFT-OFF-2026-12-20](reports/LEFT-OFF-2026-12-20.md) section 2). The DERISKED pack's complete `T2_loose` on v1.5.2 is in the next table. |

### Looser-harness arms: DeepSeek-V4.1-Flash-1214-DERISKED on the Spark pair, Mia's recipe v1.5.2 (2026-12-21)

Entered 2026-12-21 from the board. The `T2_nn` arm of
`docs/reports/HARNESS_LOOSENESS-2026-12-16.md` on DeepSeek-V4.1-Flash-1214-DERISKED
(Mia EXL3 v3, 2.9 bpw, abliterated), the pair's default, on the recipe it serves:
Mia's two-Spark 1214 recipe v1.5.2 (f8a3630, image `...-d8a2bd6625aa`, session
cache on, `SESSION_MARKS=0`, 0106's caps and the loop guard pinned off, the vision
sidecar on and idle), from tree `93bb6612` (harness11, era f6f53e9a), `--jobs 4
--slots 4`, run straight after its control in the same chain,
DS1214D-T2-H11-CACHE-V152 (65/71). Single seed each. The chain's `T2_loose` did not
run then (STOP flag after `T2_nn`, so the omp arms could go first); the chain was
relaunched with `T2_loose` alone from the same tree on 2026-12-22 00:46 (row added
2026-12-23).

| Setup | Base | Arm | Units | Reading |
|---|---|---|---|---|
| Act nudge off (`T2_nn`, `OPENBEAST_AGENT_ACT_NUDGE=0`; forced act is off in T2 already; the capped-reply recovery still runs) | DS1214D-T2-H11-CACHE-V152 65/71 | DS1214D-T2NN-H11-CACHE-V152 63/71 | 4 lost, 2 gained | **−2, single seed: not separated from a redraw, and the opposite sign to the stock pack's +3 on v1.4.5.** Lost `122_gemm_blocked_c` and `_e` (fast wrong results on their own stop at turns 8 and 11, one kernel fault written twice that the model's own tests did not reach; no capped reply in either, so not a thinking-budget effect) and `168_linearizability_kv_d` and `_e` (passes as the 3,600 s wall struck in the base; here the first write of the graded file came after 12 and 10 capped empty replies, at 3,374 and 3,142 s, against turns 8 and 12 in the base); gained `183_heston_little_trap` (passed as the wall struck; a wall fail with no file in the base) and `190_autograd_mlp` (`task_done` on turn 60; a wrong result on its own stop in the base). 6 flips split 2/4 (a two-sided sign test gives 0.69). SCORE 91.8 (SOLVE 93.8, LANG 85.8) against 89.7 (87.7, 95.6): the two gains are base-task units, the four losses variants, so SCORE rises as the count falls. No nudge was sent (the base: 82). 148 of 1,160 turns ran to the cap, all empty (12.8%, against 139 of 1,121, 12.4%), 52 in 6 of the 8 fails; the four failed 168 units spent 41 empty capped replies, 12,582 s, 87% of their walls, and `168_linearizability_kv_c` made one tool call in 13 turns and never wrote its file (in the base the no-file stall hit `_b`, nudge on). Longest run of empty capped replies 14 (`168_linearizability_kv_f`, a pass) against 11; 7 units with a run of 5 or more against 8. 0 tool_call_parse_error events. 10 units reached the wall, 4 passed (base: 10, 5); 6 of 8 fails on the wall, 2 on their own stop, none at a turn limit. 2.24M completion tokens against 2.24M, 25.5M prompt tokens against 23.3M, 20.9 agent-hours against 20.0, 29.8 completion tokens per agent-second against 31.2; efficiency 30 (28–32)‡ against 30 (28–33)‡. 8 of 8 fails TRUE_FAIL with a separate skeptic pass, every failure replayed through the validator (0 of 63 passes overturned); integrity scan 2 flagged, 0 contaminated (a pip install pip refused and the sandbox denied in `183_heston_little_trap`, a curl that could not connect and a refused fetch in `192_pike_regex`), no network reached; fixture roots clean; overflow audit 0 rows (`evals/audit/reviews/ds1214d-t2nn-v152-*`). A portable harness switch, so it competes (as DS1214-T2NN-H11-CACHE-V145); below DS1214D-T2-H11-CACHE-V141 (94.9), which stays the ranked row. **The nudge on DeepSeek 1214, two packs, two recipes: +3 (stock, v1.4.5) and −2 (DERISKED, v1.5.2), both inside the spread of a repeat; no direction is read, and the shipped T2 keeps the nudge.** |
| Everything loosened at once (`T2_loose`: T2_x2's turns 80/120/200 and `--wall-scale 16`, 28,800 s on the 120-turn units; the per-turn cap 8,192 to 32,768; `OPENBEAST_AGENT_ACT_NUDGE=0`) | DS1214D-T2-H11-CACHE-V152 65/71 | DS1214D-T2LOOSE-H11-CACHE-V152 67/71 | 4 lost, 6 gained | **+2, single seed, a budget reading: not separated from a redraw, and the gains are bought with 3.4 times the agent time.** Gained every unit the control failed (`168_linearizability_kv_b`, `_c`, `173_taskgroup_cancel`, `183_heston_little_trap`, `190_autograd_mlp`, `192_pike_regex`), each after running past the control's 3,600 s wall (4,870 to 28,800 s), three of them past its 60 turns. Lost `163_bigint_divmod_a`, `168_linearizability_kv_a`, `_d` and `_e`, all four passes as the control's wall struck: three wrote a passing file and then broke it with a later speed or pruning change, with hours left (163_a own stop at turn 75, 168_a on the 28,800 s wall, 168_e at turn 120); `_d` stopped on its own at 3,480 s, inside T2's budget, with a search too slow for the larger hidden histories. 10 flips split 6/4 (two-sided sign test 0.75); under `evals/wave_bar.py` against the V152 and V141 draws, 2 gained on units both failed (`168_linearizability_kv_c`, `173_taskgroup_cancel`), 0 lost on units both passed, p 0.25. SCORE 97.8 (SOLVE 100.0, LANG 91.1), equal to DS1214D-T2-H11-CACHE-V142-W8 (the wall alone at four times, also 67/71: 2 gained, 2 lost against it), which stays the pack's highest reading on the tie-break. 188 of 1,701 turns ran to the 32,768 cap, all empty (11.1% against 12.4% at 8,192), median 641 s each, 133,314 s in all (54% of agent time), 74 in the 4 fails; longest empty run 19 (`195_riscv_insn_budget`, a pass). 0 nudges (82 in the control), 0 tool_call_parse_error events. 9.54M completion tokens against 2.24M, 68.8M prompt tokens against 23.3M, 68.2 agent-hours against 20.0, 38.8 completion tokens per agent-second against 31.2; efficiency 29 (27–31)‡ against 30 (28–33)‡. The arm took 24 h 11 min, all of it the six serial 168 units (87,043 s). 4 of 4 fails TRUE_FAIL with a separate skeptic pass (0 of 67 passes overturned), re-graded in isolation on regenerated hidden input because a measured run held the fixtures (not `replay.py`); integrity scan 2 flagged, 0 contaminated (two refused web_search calls); overflow audit 0 rows (`evals/audit/reviews/ds1214d-t2loose-v152-*`). Listed, never ranked (`budget_of`); V141 stays ranked and the shipped T2 is unchanged. Against the stock pack's 32,768 cap at T2's wall (DS1214-T2C32-H11-CACHE-V145, 58/71) the larger cap reads +9 once the wall and turns are lifted with it, the same direction as Q4-T2-LOOSE-H11 (+3) against Q4-T2-C32-H11 (−2) on Qwen4. |

### Wave 2: Qwen4 at four units on the RTX 5090 (2026-12-17, running)

The arms of `docs/reports/QWEN4_WAVE2-2026-12-16.md`, run on the rig from
tree `2f5b8b2d` (`bb5349b7` + the wave-2 arms), harness11 (era
f6f53e9a), four units at once on a four-slot server (`-np 4`, one unified
262,144-token pool, `-ub 64`, no MTP drafter: MTP at `-np 4` crossed the
30,000 MiB line). Every Q4J_ arm is read against the control below, never
against the one-unit rows; a candidate needed control + 4, its `_s1` repeat
control + 3, until the bar was replaced (below). Efficiency on these rows is
one stream's share (units at once 4).

**The bar in unit flips (Max, 2026-12-18 ~14:40 PST).** The pass-count bar
is replaced: an arm's effect is read in unit flips against both draws of the
control, Q4-T2-J4-H11 (53) and its seed draw Q4-T2-J4-H11-S1 (55), which
flipped 16 units (9 gained, 7 lost) with nothing changed. A unit counts only
where both control draws agree (46 passed by both, 8 failed by both;
192_pike_regex, excluded in the seed draw, leaves the comparison): G = the
arm's passes among the units both failed, L = its fails among the units both
passed. Gain when the one-sided exact sign test on G against L gives
p <= 0.05, a measured loss when the same test on L gives p <= 0.05, otherwise
not separated from noise; a seed repeat confirms a gain at p <= 0.10.
Under no effect a further control draw gives G + L about half the control's
own churn (8 here), so a gain takes about +6 net (7 to 1), or 5 to 0.
`python3 evals/wave_bar.py` prints the table (tests: `tests/test_wave_bar.py`);
the wave-2 report section 6.11 has the reasoning. Readings under it are in
the **Flip rule** column of each row below: every thinking-on arm is not
separated from noise (G 1 to 2, L 1 to 3; the bundle `Q4J_combo` G 1, L 6,
p 0.0625), thinking off is a measured loss (1 against 8, p 0.020). The rig's wave-2b launcher still triggers
`Q4J_combo_s1` on the pass count (56 raw); it was left unchanged.

> The table below preserves the original campaign notes. Use the [revised comparison](reports/QWEN4_WAVE2-2026-12-16.md) for current values.

| Setup | Base | Arm | Units | Reading |
|---|---|---|---|---|
| Q4_T2 at four units at once (`Q4_T2_j4`, the wave-2 control; entered 2026-12-17) | Q4-T2-H11 54/71 raw (one unit) | Q4-T2-J4-H11 52/71 raw, 52 scored | 8 lost, 6 gained (against Q4-T2-H11-UB64: 9, 7) | **Two units down, inside the spread of a repeat**; no effect of the concurrency is read. run_eval's contention scale (2.0) doubles each unit's wall and validator budget, so no unit reached the wall (longest 2,061 s of 3,600) and the audit traces no fail to the load. 15 of 19 fails end at the 60-turn limit (4 a task_done on the last turn), 4 on their own stop. 147 replies at the cap (137 empty) against the control's 176 (171). After an act nudge the next reply made a call 26 times in 87 (30%). The suite in 2.1 hours against 3.9 (1.9 times the units per hour, 1.9 times the time per unit); efficiency 100 (86–105) tok/s per stream against 243 (207–263) at one unit. No off-host access; 0 excluded. Audit `evals/audit/reviews/q4-wave2-j4-failure-audit-2026-12-17.md`: 18 of 19 TRUE_FAIL, 122_gemm_blocked_d the dlsym stop. A serving change with the same switches and per-unit tokens: `replicate_of: Q4-T2-H11`, listed, never ranked (as Q4-T2-H11-UB64). Bar for the Q4J_ arms: 56 raw, repeat 55. |
| Temperature 1.0 on every request (`Q4J_t10`, a local proxy in front of llama-server; entered 2026-12-17) | Q4-T2-J4-H11 52 raw | Q4-T2-J4-T10-H11 52/71 raw, 51 scored | 7 lost, 7 gained (against Q4-T2-H11: 6, 4) | **No count change**; below the bar (56), so no `_s1` repeat. **Flip rule: G 1, L 3, not separated from noise.** The proxy set temperature 1.0 (the model card's value; the runner sends 0.6) on all 1,863 agent requests (1,868 rewrites with the gate and 4 requests before the first unit). 13 of 19 fails end at the 60-turn limit (3 a task_done on the last turn), 6 on their own stop, none at the wall (longest 1,709 s of 3,600). 145 replies at the cap (137 empty, 132 of them in turns 1-20) against the control's 147 (137); no malformed call that was not a cap cut, 0 repeat-guard events against 7, 2 stray CJK characters in thinking and none in code. After an act nudge the next reply made a call 30 times in 91 (33%). 1,863 turns against 2,027, 2.30M completion tokens against 2.54M, the suite in 1 h 46 min against 2 h 04; efficiency 100 (85–107) tok/s per stream against 100 (86–105). Integrity: 188_gmm_em (a pass) and 122_gemm_blocked_d (a fail) installed numpy from the public index from the agent's shell and used it as a test reference: both excluded, 51 scored. Audit `evals/audit/reviews/q4-wave2-t10-failure-audit-2026-12-17.md`: 18 of 19 TRUE_FAIL, 122_gemm_blocked_d the dlsym stop; no fail traced to the temperature. The temperature is rewritten in front of the server with the agent's switches and per-unit tokens unchanged: `replicate_of: Q4-T2-H11`, listed, never ranked (as Q4-T2-J4-H11), though its SCORE 78.5 over 51 scored is above Q4-T2-H11's 78.0, inside the spread; a wave-2 arm counts only past the bar and a confirming repeat. The queue ran it second, before `Q4J_fa` (a loop-index slip, wave-2 report section 6.2); the order changes no reading. |
| Forced-act turn in place of the act nudge (`Q4J_fa`, `OPENBEAST_AGENT_ACT_NUDGE=0`, `OPENBEAST_AGENT_FORCE_ACT=1`, `_AFTER=2`; entered 2026-12-18) | Q4-T2-J4-H11 52 raw | Q4-T2-J4-FA-H11 56/71 raw, 55 scored; its repeat Q4-T2-J4-FA-H11-S1 (`--seed 1`) 55/71 raw, 54 scored | 8 gained, 4 lost; the repeat 9 gained, 6 lost (against Q4-T2-H11: 6/4 and 6/5) | **Flip rule (2026-12-18): G 2, L 2, then G 2, L 3: not separated from noise.** Under the first, pass-count bar it read past the bar and confirmed: control + 4, then + 3 (the queue logged `HOLDS (>= 55): confirmed`). 7 units gained in both draws, 5 of them units the control had lost against Q4-T2-H11; 3 lost in both (126_hmac_scratch, 163_bigint_divmod_d, _f). Against the one-unit Q4-T2-H11: +2 and +1, inside the spread; the one-unit check (wave-2 report section 3, step 3, `Q4_T2_fa`) was cancelled on 2026-12-18 and did not run. Every forced turn ended in a call: 36 of 36 in 20 units and 41 of 41 in 18 units (0 with reasoning; 1 ran to the cap with its call), against a call after 26 of 87 act nudges (30%) in the control. Capped replies 109 and 136, all empty (the control: 147, 137 empty); 13 and 15 calls cut by the cap; the repeat guard fired 1 and 0 times (7). Fails: 15 (13 at the 60-turn limit, 4 a task_done on the last turn; 2 on their own stop) and 16 (11 and 5; 5 on their own stop); none at the wall except the repeat's 122_gemm_blocked_b, a pass at its 3,600 s wall. 1,984 and 1,786 turns against 2,027; 2.33M and 2.83M completion tokens against 2.54M; the suite in 2 h 04 and 2 h 34 min; efficiency 105 (89–115) and 119 (93–130) tok/s per stream against 100 (86–105). The unified pool filled once in `Q4J_fa` (four sessions in flight, about 260K tokens together, at 03:43:13 UTC): 4 overflow compactions, no unit ended there, 3 of the 4 passed. Integrity: one pass excluded per draw (159_ntt_convolution_d, a pip download refused on permissions; 122_gemm_blocked_b, an apt-get with its output discarded, by the rule): 55 and 54 scored, SCORE 80.2 and 78.1, mean 79.1. Audit `evals/audit/reviews/q4-wave2-fa-failure-audit-2026-12-18.md`: 14 of 15 and 15 of 16 TRUE_FAIL, the rest the dlsym stop, 0 overturned; no fail traced to a forced turn or to the pool event. A harness switch on the control's serving: Q4-T2-J4-FA-H11 competed and was the Mix-33G ranked row (#6) until the board rule of 2026-12-18 (below); the repeat is `replicate_of` it. The shipped default stays Q4-T2-H11. Not portable to Basalt (wave-2 report section 4), so both draws are `model_specific`: one-model readings, listed beside the ranked row, never ranked. |
| Cap 16,384 with a server thinking budget of 8,192 (`Q4J_rb`: `OPENBEAST_AGENT_MAX_TOKENS=16384`, llama-server `--reasoning-budget 8192` with a `--reasoning-budget-message`; entered 2026-12-18) | Q4-T2-J4-H11 52 raw | Q4-T2-J4-RB-H11 55/71 raw, 55 scored | 7 gained, 4 lost (against Q4-T2-H11: 5/4; against the cap alone, Q4-T2-C16-H11 at one unit: 4/4) | **+3, below the bar (56)**, so no `_s1` repeat; not separated from noise (**flip rule: G 1, L 2**). The thinking budget acted and the cap was never reached: 236 replies in 27 units ended their thinking on the server's budget message (124 in turns 1-20) and every one went on to a tool call (144 bash, 58 write_file, 29 update_plan, 11 edit_file, 4 read_file, 1 refused fetch); 0 replies at the 16,384 cap, so 0 empty capped replies, 0 act nudges and 0 cut calls, against the control's 147 at the cap (137 empty), 87 nudges (a call after 26) and 10 cut calls. 143 of the 236 fall in 14 of the 16 fails. Fails: 14 at the 60-turn limit (2 a task_done on the last turn), 2 on their own stop, none at the wall (195 reached turn 60 at 3,582 s of 3,600). 20 units ended at their turn limit, 8 passed (the control: 21, 6). The price is time: 4.14M completion tokens against 2.54M, 12.8 against 7.5 agent-hours, the suite in 3 h 19 min against 2 h 04; efficiency 95 (84–102) tok/s per stream against 100 (86–105). 5 of the 7 gains are among the 7 units both forced-act draws gained. No off-host access; 0 excluded. Audit `evals/audit/reviews/q4-wave2-rb-failure-audit-2026-12-18.md`: 15 of 16 TRUE_FAIL, 122_gemm_blocked_d the dlsym stop, 0 overturned; no fail traced to the thinking budget; the three CPU-budget fails (168_c, _d, _e) need several times the budget in rebuilds, so the offload containers that ran beside this arm (cores 24-31, low cpu-shares) are not read as a cause. A larger per-turn cap raises the per-unit budget, so `budget_of: Q4-T2-H11` (as Q4-T2-C16-H11 and Q4-T2-C32-H11), listed, never ranked; the server's thinking budget alone would be a serving change (`replicate_of`, as `Q4J_t10`); below the bar either way. SCORE 78.4. For the budget-schedule spike (draft PR #461, `sched:answer_room`, a per-request thinking budget under T2's 8,192 cap through a proxy): this row is the server-wide form of the same knob at a 16,384 cap on llama.cpp v1.1.1. It shows the server's budget is honoured at `-np 4` and that every budget-ended reply on this model went on to a call; it does not separate a count change from noise, and it measures the budget with a doubled cap, not under T2's cap. |
| The three planning lines (`Q4J_al`, `OPENBEAST_AGENT_ALGO_LINES=1`, DS-UP's lines; entered 2026-12-18) | Q4-T2-J4-H11 52 raw | Q4-T2-J4-AL-H11 53/71 raw, 52 scored | 7 gained, 6 lost (against Q4-T2-H11: 4/5; against Q4-T2-J4-FA-H11: 3/6) | **+1, below the bar (56)**, so no `_s1` repeat; not separated from noise (**flip rule: G 1, L 1**; on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) the same lines read +3 and +2, inside that model's spread). 6 of the 7 gains are among the 7 units both forced-act draws gained. The lines show in the wording: a brute-force check is named in 26 units and 121 turns against 19 and 75 in the control (the extra mostly in passes); bounding and redesign wording at the control's level. Fails: 18 (12 at the 60-turn limit, 4 a task_done on the last turn, 2 on their own stop), none at the wall (longest 1,706 s of 3,600). 152 replies at the cap (148 empty) against 147 (137); after an act nudge the next reply made a call 26 times in 99 (26%); 4 cut calls; the repeat guard fired 5 times against 7. 2,212 turns against 2,027, 2.57M completion tokens against 2.54M, the suite in 2 h 08 min against 2 h 04; efficiency 95 (86–106) tok/s per stream against 100 (86–105). Integrity: 122_gemm_blocked_b (a pass; a pip install from the agent's shell reached the public index and ended on permissions) and 122_gemm_blocked_a (a fail; numpy installed into /tmp and used as its reference) excluded: 52 scored, SCORE 78.7. Audit `evals/audit/reviews/q4-wave2-al-failure-audit-2026-12-18.md`: 18 of 18 TRUE_FAIL (122_gemm_blocked_d the dlsym stop with a validator note, wrong by its own last sweep), 0 overturned; no fail traced to the lines; the two CPU-budget fails (168_a, _c) need more than 60 s of CPU in rebuilds against 12.0 s, so the offload containers that ran beside part of this arm are not read as a cause. A harness switch with the budget unchanged: it competes (as Q4-T2-NN-H11); it stayed below Q4-T2-J4-FA-H11 (80.2), and from the board rule of 2026-12-18 (below) to the LANG fix of 2026-12-21 it was the Mix-33G ranked row (#8, SCORE 78.7; 76.1 since the fix, when Q4-T2-H11, 78.0, became the ranked row): system-prompt text runs on every served model. The shipped default stays Q4-T2-H11. |
| The reasoning effort at xhigh (`Q4J_rex`, llama-server `--reasoning-effort xhigh`, the chat template's deepest level; with thinking on and no level the template uses high; entered 2026-12-18) | Q4-T2-J4-H11 52 raw | Q4-T2-J4-REX-H11 54/71 raw, 53 scored | 6 gained, 4 lost (against Q4-T2-H11: 5/5; against Q4-T2-J4-FA-H11: 4/6) | **+2, below the bar (56)**, so no `_s1` repeat; not separated from noise (**flip rule: G 1, L 2**). All 6 gains are among the 7 units both forced-act draws gained. The effort acted, and the cap took the extra thinking: 1,205 reasoning turns against 827 (median 1,390 characters against 1,124); 217 replies at the 8,192 cap, 196 empty in 40 units and 21 with a call the cap cut, against 147 (137 empty) and 10; 149 of the 196 empty replies in the 17 fails, all 17 of which have some. After an act nudge the next reply made a call 40 times in 99 (40%) against 26 in 87; the repeat guard fired 2 times against 7. Fails: all 17 ended at the 60-turn limit (11 on the limit, 3 of them with a task_done at turn 60 refused by the re-run gate, and 6 on a task_done on the last turn), none earlier and none at the wall (the longest unit, 183_heston_little_trap, took 3,004 s of 3,600); 23 units ended at their turn limit, 6 passed (the control: 21, 6). The shared pool filled once (14:28:45 UTC, four sessions in flight, 37 context or KV-pool lines): 4 overflow compactions, no unit ended there, 3 of the 4 passed. 2,350 turns against 2,027, 3.51M completion tokens against 2.54M (1.38 times), 11.1 against 7.5 agent-hours, the suite in 2 h 48 min against 2 h 04; efficiency 96 (85–106) tok/s per stream against 100 (86–105). Integrity: 124_rkf45 (a pass; curl fetched scipy's Runge-Kutta source, a Wikipedia page and an npm package whose source holds the Fehlberg coefficients) and 183_heston_little_trap (a fail; the package index answered 200, a venv's pip installed mpmath, then curl fetched Wikipedia and GitHub pages) excluded: 53 scored, SCORE 76.4. Audit `evals/audit/reviews/q4-wave2-rex-failure-audit-2026-12-18.md`: 16 of 17 fails TRUE_FAIL, 0 overturned; 122_gemm_blocked_d is the Linux dlsym stop of a std-only Rust solution, and the skeptic's rebuild of its last-turn file passes 6 of 6 validator-style cases, so it reads as a likely pass (VALIDATOR_BUG, a validator note, verdict not measured; with it, 55 raw), and a later Linux replay under the proposed rule gives PASS, 6 hidden cases, 3 of 3 (the note says so; not adjusted); 183_heston_little_trap never wrote its file; 163_bigint_divmod_a fails the D6 add-back edge case on one line; the three CPU-budget fails (168_linearizability_kv_b, _c, _e) need about 4 times the 12.0 s budget or more, so none is read as load-related; no graded file fails because of xhigh (175_crdt_orset_rga, lost against the control, spent its first 11 turns capped empty and then failed on its own bug); 168_linearizability_kv_e's fail predates the pool compaction. The effort is set on the server with the agent's switches, cap, turns and wall unchanged: a serving change, `replicate_of: Q4-T2-H11` (as `Q4J_t10`), listed, never ranked; its SCORE is below Q4-T2-H11 (78.0), the ranked row Q4-T2-J4-AL-H11 (78.7) and the one-model reading Q4-T2-J4-FA-H11 (80.2). Not portable to Basalt (wave-2 report section 4). |
| Thinking off on every request (`Q4J_noth`, `--thinking off`, declared `--reasoning-budget 0`; the T2 wall kept; entered 2026-12-18) | Q4-T2-J4-H11 52 raw | Q4-T2-J4-NOTH-H11 43/71 raw, 42 scored | 4 gained, 13 lost (against Q4-T2-H11: 3/14) | **-9, below the bar and past the four-unit spread downward** (section 2 expected it below the control; **flip rule: G 1, L 8, a measured loss, p 0.020**); single seed, no `_s1`. The thinking-off probe returned 0 reasoning characters and no row has a reasoning turn. 5 of the 13 losses (158_karatsuba_bytes_e, 159_ntt_convolution_b, 167_q15_biquad_f, 179_git_bisect_revert, 188_gmm_em) passed in the control, Q4-T2-H11 and every other wave-2 row; the 4 gains are 158_karatsuba_bytes_a, _b, _c and 163_bigint_divmod_c. Zig 2 of 6 against 6 of 6; SOLVE 63.1 against 81.5, LANG 66.3 against 68.4. Replies carried 601 completion tokens per turn against 1,253 and units took a median of 34 turns against 15 (2,490 turns against 2,027); 4 replies at the 8,192 cap (0 empty; 2 write_file calls cut) against 147 (137 empty), so 0 act nudges (the control: 87); the repeat guard fired 50 times in 7 units against 7; 170 bash calls were mostly comment blocks printing a one-line verdict (94) and 29 units had no assistant text (18). Fails: 28 (20 at the 60-turn limit, 4 a task_done on the last turn, 4 on their own stop: 126 at turn 5, 178 at 17, 122_d at 55, 179 at 56), none at the wall (longest 1,242 s of 3,600); 30 units ended at their turn limit, 6 passed (21, 6). 1.50M completion and 81.6M prompt tokens against 2.54M and 59.6M; the suite in 1 h 25 min against 2 h 04; efficiency 86 (73–94) tok/s per stream against 100 (86–105). The shared pool filled once (16:37:05 UTC, four sessions in flight): 4 overflow compactions, no unit ended there, 2 of the 4 passed and the other two were already wrong. Integrity: 159_ntt_convolution_c (a pass) and 122_gemm_blocked_d and _e (fails) excluded, each a `python3 -m pip install numpy` that reached the public index and was refused on permissions: 42 scored, SCORE 63.9. Audit `evals/audit/reviews/q4-wave2-noth-failure-audit-2026-12-18.md`: 27 of 28 TRUE_FAIL, 122_gemm_blocked_d the dlsym stop (a likely pass, excluded either way), 0 overturned; in 7 fails the last full rewrite was never run or crashed on its first run. An agent switch with the budget unchanged, so it would compete; thinking off is not honoured by Basalt for Inkling, so `model_specific`: a one-model reading, listed, never ranked, the lowest SCORE of these weights; Q4-T2-J4-FA-H11 stays the reading beside the ranked row Q4-T2-J4-AL-H11. The shipped default stays Q4-T2-H11. Not a `Q4J_combo` component. |
| The control again under `--seed 1` (`Q4_T2_j4_s1`, the wave's noise draw at four units; entered 2026-12-18) | Q4-T2-J4-H11 52 raw | Q4-T2-J4-H11-S1 54/71 raw, 54 scored | 9 gained, 7 lost (against Q4-T2-H11: 5/5) | **+2 by count, 16 unit flips with nothing changed: the second control draw.** Under section 3 as first written the bar stayed 56 and the repeat bar 55 (the margin was a pass count); on 2026-12-18 Max replaced it with the flip rule above, read against this draw and the control together. 16 unit flips, against 10 and 7 in the one-unit pairs the margin was sized on; 45 units passed in both control draws, 10 failed in both. 6 of the 7 units both forced-act draws gained are among its 9 gains (122_gemm_blocked_b, 158_karatsuba_bytes_a, _b, _c, 163_bigint_divmod_a, 178_codebase_qa), and every other thinking-on wave-2 arm gained 4 or 5 of the same 6; against the two control draws' mean (53) the forced-act draws read +3 and +2. SCORE 74.7 (SOLVE 72.3, LANG 81.8) against 78.3 (81.5, 68.4): the count rose and the SCORE fell. 1,806 turns against 2,027; 1,252 reasoning turns against 827; 230 replies at the cap (221 empty in 26 units, 145 of them in 14 of the 17 fails; 9 cut calls) against 147 (137; 10); after an act nudge the next reply made a call 42 times in 140 (30%) against 26 in 87; the repeat guard fired 2 times against 7; 0 compactions; the serve log has 0 context or KV-pool lines. Fails: 8 at the 60-turn limit, 4 a task_done on the last turn, 5 on their own stop (126 at turn 3, 124 at 4, 122_d at 33, 176_a at 50 of 100, 163_e at 56), none at the wall; 122_gemm_blocked_c passed at its 3,600 s wall. 15 units ended at their turn limit, 3 passed (the control: 21, 6). 3.41M completion and 54.5M prompt tokens against 2.54M and 59.6M; 10.8 against 7.5 agent-hours, the suite in 2 h 50 min against 2 h 04; efficiency 94 (81–107) tok/s per stream against 100 (86–105). Integrity: 192_pike_regex (a fail) excluded, curl from the agent's shell fetched regex articles and the rsc/re1 and CPython `_sre` sources; 122_gemm_blocked_a's flag (a pass) is a pip that never ran (`pip3` not found; the second pip, behind a pipe in an or-list, never reached): 54 scored. Audit `evals/audit/reviews/q4-wave2-j4s1-failure-audit-2026-12-18.md`: 16 of 17 TRUE_FAIL (124_rkf45 at medium: an input-type reading the task text does not state), 122_gemm_blocked_d the dlsym stop (a validator note, a likely pass), 0 overturned; no fail traced to the load (168_c and _d need many times the 12.0 s CPU budget). A seed repeat of a serving repeat: `replicate_of: Q4-T2-H11`, listed, never ranked; the ranked row (Q4-T2-J4-AL-H11, 78.7, #8) and the one-model reading (Q4-T2-J4-FA-H11, 80.2) do not move. |
| The four candidates together (`Q4J_combo`: `Q4J_rb`'s 16,384 cap with the server's thinking budget at 8,192, `Q4J_fa`'s forced-act turn with the act nudge off, `Q4J_al`'s planning lines, `Q4J_t10`'s temperature 1.0; ran 2026-12-18 12:03 to 16:06 PST; entered 2026-12-18) | Q4-T2-J4-H11 52 raw | Q4-T2-J4-COMBO-H11 48/71 raw, 47 scored | 5 gained, 9 lost (against Q4-T2-J4-H11-S1: 4/10; against Q4-T2-H11: 4/10; against its base Q4-T2-J4-RB-H11: 4/11) | **Flip rule: G 1, L 5, N -4, not separated from noise (p 0.109 on the loss side).** Below the old bar too (56), so the launcher ran no `Q4J_combo_s1`: the two rules agree. The losses on the concordant units are 123_nbody_f, 143_uov, 163_bigint_divmod_b, 167_q15_biquad_b and 196_polyphase_resampler; the first three passed in every other row of these weights (18 rows). The forced-act turn never fired: the server's budget ended every think inside the cap, so no reply came back capped and empty (0 force_act, 0 act_nudge events). 236 replies in 26 units ended their thinking on the budget message (196 in 18 fails), 234 then made a call; they took 53% of the arm's model time (median 78 s against 4 s). 2 replies at the 16,384 cap, both a write_file the cap cut (190 it7, 192 it11). The repeat guard fired 0 times against 7; 0 compactions; the serve log has 0 context or KV-pool lines. Fails: 23 (12 at the turn limit, 6 a task_done on the last turn, 5 on their own stop: 123_f at turn 7, 126 at 14, 143 at 27, 163_f at 51, 158_b at 59), none at the wall; 168_linearizability_kv_d passed at its 3,600 s wall. 21 units ended at their turn limit, 3 passed (the control: 21, 6). 2,151 turns against 2,027; 4.07M completion and 64.2M prompt tokens against 2.54M and 59.6M; 12.8 against 7.5 agent-hours, the suite in 4 h 04 min against 2 h 04; efficiency 100 (85–112)‡ tok/s per stream against 100 (86–105). Integrity: 192_pike_regex (a fail; curl fetched CPython's `_sre` sources) and 122_gemm_blocked_e (a pass; a pip that reached the index and was refused on permissions) excluded: 47 scored, SCORE 70.6 (SOLVE 72.3, LANG 65.4). Audit `evals/audit/reviews/q4-wave2-combo-failure-audit-2026-12-18.md`: 23 of 23 TRUE_FAIL, 0 overturned; no fail traced to the forced-act turn, the lines or the load; the three units every other row passed are each one plain untested bug (an 8-slot loop tested only at N = 8, a dict where the task names a list, a cascade that never feeds one section into the next); three replies read the budget message as a global budget (190 it11, 173 it57, 175 it16), no verdict turns on it. The forced-act switch makes the row `model_specific`: a one-model reading, listed, never ranked; its 16,384 cap makes it `budget_of: Q4-T2-H11` too (as Q4-T2-J4-RB-H11); Q4-T2-J4-FA-H11 (80.2) stays the reading beside the ranked row Q4-T2-J4-AL-H11 (78.7). The shipped default stays Q4-T2-H11. |

### Thinking budget per request: DeepSeek-V4.1-Flash-1214 on the Spark pair (2026-12-18, never run)

**Status (2026-12-25): neither arm ran.** Max stopped every outstanding
experiment on 2026-12-20 at 14:46 PST, before the queue reached them
([LEFT-OFF-2026-12-20](reports/LEFT-OFF-2026-12-20.md) section 2:
`spark-v145-budget.sh` "never started"). They stay possible future arms; a
restart needs Gate 0 (`probe_knobs.py`) again on whatever recipe then
serves (v1.6.1 since 2026-12-24) and a T2 control on that recipe. The design
below is kept as written.

Max approved on 2026-12-18 thinking-budget arms near the end of the Spark
queue. The budget is a per-request field (`thinking_budget`) written by the
budget-schedule proxy (`evals/proxies/`, PR #461; the
[spike report](reports/BUDGET_SCHEDULE_SPIKE-2026-12-16.md)), because Mia's
`start.sh` sets no server budget and a recipe edit would be a new serving
recipe. No era file changes: harness11 (era f6f53e9a). Model and serve:
DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) on Mia's 1214 recipe **v1.4.5**
(e3571c7, image `b8fada8cbca9`; moved from v1.4.2 before these arms ran, by
Max's decision of 2026-12-18), session cache on, `--jobs 4 --slots 4`.
Each arm runs through `evals/proxies/run_arm.sh --engine tensorfold`, and
the row's model name carries `sched:<policy>@<sha>`.

**Gate 0** (`evals/proxies/probe_knobs.py --pad-chars 400000`, 2026-12-17 on
v1.4.2): `/v1/models` says `capabilities.thinking_budget: true`; at a
4,096 cap the same question thought 6,686 characters (3,616 completion
tokens, 68 s) without a budget and 649 characters (320 tokens, 4.8 s) with
`thinking_budget: 256`: **HONOURED**; thinking off also HONOURED. The
launcher repeats the probe on the served recipe before the first arm and
runs no arm unless the budget verdict is HONOURED. Since 2026-12-26 the
probe reads `off` as INCONCLUSIVE when the base run did not think, counts a
think left inline in `content` as reasoning, and reads ERROR (exit 1, every
run still printed) on a refused connection or a timeout, so an `off`
HONOURED is no longer possible on a server that never thought or has no
reasoning parser. On v1.4.5 the probe runs
again (`0106` changed how the engine validates `thinking_budget`), and both
arms are read against T2 on v1.4.5 (DS1214-T2-H11-CACHE-V145, 62/71, landed 2026-12-19), not against the v1.4.2 row in the table.

| Arm | Base | What it measures | Expected effect, and why | Reading |
|---|---|---|---|---|
| `T2_rb`: cap 16,384 (`OPENBEAST_AGENT_MAX_TOKENS=16384`) + `thinking_budget` 8,192 on every request (policy `budget_8k`) | DS1214-T2-H11-CACHE-V142 63/71 (T2 on the same recipe) | `Q4J_rb` on the Spark pair: thinking ends where T2's cap cut it, and the reply keeps 8,192 tokens for its call | **0 to +4.** The control had 141 of 1,140 replies empty at the 8,192 cap, 68 in the 8 fails, all 8 of which ended on the 3,600 s wall; on Qwen4 every budget-ended reply went on to a call (236 of 236, `Q4J_rb`), so the empty capped reply should nearly vanish. Its price on Qwen4 was time (1.6 times the control's), and DeepSeek's fails are wall-bound, so a call that follows an 8,192-token think costs wall too. A larger per-turn cap: `budget_of` T2, listed, never ranked | **Not run:** the queue stopped 2026-12-20 before it started; a possible future arm |
| `T2_ar`: T2's switches exactly + `thinking_budget` 4,096 (policy `answer_room`) | the same | the answer room inside T2's cap: a think ends at 4,096 tokens and the call keeps 4,096 | **0 to +4.** The pack's natural thinks end at p95 about 3.3K and p99 about 6.6K tokens, so 4,096 cuts the long mode and few others; turns get shorter, which a wall-bound model needs. Risk: a cut think on 168 and 183. The per-turn budget does not move, so a gain could become the shipped default without a larger budget. Read with `T2_rb` for whether the room or the shorter think acts | **Not run:** the queue stopped 2026-12-20 before it started; a possible future arm |

Not queued: `sandwich` (after its `answer_room` partner reads), and the
Qwen4 `answer_room` arm (`Q4J_rb` already measured the server-wide budget
there).

### Board rule: only settings that work on every model served rank (2026-12-18)

Max (2026-12-18, about 09:20 PST): the v5 board ranks only harness settings
that work on every model we serve (Qwen4, Inkling on Basalt, DeepSeek, GLM).
A model-specific setting must not stand as a model's ranked or general
performance; it is listed beside the ranked row as a one-model reading.
Trigger: Q4-T2-J4-FA-H11 (the forced-act turn, SCORE 80.2, then #6), whose
mechanism is thinking off, which Basalt ignores for Inkling. Implemented as
`"model_specific"` on `board.json` rows (`evals/v5_board.py`: never the ranked
row, printed beside it, left out of the highest-reading table, never a
shipped default); the rule and the per-setting evidence table are in
[MODEL_CAMPAIGN, Board rules](MODEL_CAMPAIGN.md#board-rules).

| Row | Setting | Evidence | Verdict | Effect |
|---|---|---|---|---|
| Q4-T2-J4-FA-H11, Q4-T2-J4-FA-H11-S1 | forced-act turn (thinking off) | Basalt: 67 of 68 forced turns still thought (I_UP8k); vLLM ignores `enable_thinking` on Hy4 | **model-specific**, tagged | the Mix-33G ranked row moves to Q4-T2-J4-AL-H11 (78.7), #6 to #8 (Q4-T2-H11, 78.0, #6, since the LANG fix of 2026-12-21); FA is its one-model reading |
| DS-T2-FA-H11 (DeepSeek-1017's ranked row, #1, until the tag) | the same forced-act turn | as above | **model-specific**, tagged by Max 2026-12-18 (about 11:45 PST) after this table first reported it | the DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) ranked row moves to DS-T2 (65/71, 94.9), still #1: tied with DS1214D-T2-H11-CACHE-V141 (65/71, 94.9) on SCORE and passes; `best_per_model` then sorts by the model key, and "DeepSeek-V4.1-Flash (Mia EXL3)" sorts before "DeepSeek-V4.1-Flash-1214-DERISKED (...)" (a space before a hyphen), so DS-T2 prints #1; the earlier date (2026-11-19 against 2026-12-16) agrees but is not what decides across models; FA is its one-model reading |
| Q4-T2-J4-RB-H11 | server thinking budget 8,192 (cap 16,384) | honoured on llama.cpp (236 budget-ended replies) and the 1214 engine (Gate 0 above, 2026-12-17); Basalt in source; GLM's engine unverified | model-specific until probed everywhere | none: a budget reading, never ranked |
| Q4-T2-J4-REX-H11 | reasoning effort xhigh | the levels are each template's | model-specific | none: a serving repeat, never ranked |
| Every other ranked row (T2's switches; HY4-T2 on harness9; the Inkling, Qwen3.8 and Qwen4 GGUF / Strata rows) | the per-turn cap, the act nudge, T's assists, thinking on | read or run on every served engine | portable | none |
| DS1214D-T2-H11-CACHE-V141 | T2's switches; the engine's session cache and recipe patch 0086 | serving, not a harness setting | portable harness | none (the serving difference is in its note) |
| DS1214-T2NN-H11-CACHE-V145 (entered 2026-12-19) | T2 with the act nudge off | removes a prompt; the harness sends the same requests on every engine (Q4-T2-NN-H11 ran it on llama.cpp) | portable | the stock DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) ranked row moves from DS1214-T2-H11 (92.3 then, 89.1 since the LANG fix of 2026-12-21) to it (93.2), still #3 |
| `T2_rb`, `T2_ar` (never run: stopped 2026-12-20 before they started; not rows) | a per-request thinking budget through the proxy | honoured on the 1214 engine (Gate 0); GLM's engine not probed; Basalt honours a request budget in source, not probed live | model-specific until `probe_knobs.py` reads HONOURED on every served engine | `T2_rb` raises the cap, a budget reading either way; `T2_ar` keeps T2's cap and would compete for the 1214 rank, so it enters with `model_specific` unless that probe has passed by then |

Max (2026-12-18, about 11:45 PST) tagged DS-T2-FA-H11 as well, on the
evidence above. The ranked row of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ
v1.1-v2, 2.9 bpw) is DS-T2 again (65/71, SCORE 94.9, harness9), which is
also the pair's shipped setup (`AGENT_PROFILE=deepseek-best`: T2's switches,
the act nudge, no forced-act turn; nothing in serving changes). It stays #1:
it ties DS1214D-T2-H11-CACHE-V141 (65/71, 94.9) on SCORE and passes, and
`best_per_model` then orders by the model key, where
"DeepSeek-V4.1-Flash (Mia EXL3)" sorts before
"DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)".
(The earlier date also favours DS-T2, but across models the date is not
part of the sort.) Top five after the tag: DS-T2 94.9, DS1214D-T2-H11-CACHE-V141
94.9, DS1214-T2-H11 92.3, HY4-T2 83.4, GLM-T2-H11 82.8. (Since 2026-12-20 the
tie goes to the shipped default, DS1214D-T2-H11-CACHE-V141; since 2026-12-19
the stock 1214 pack ranks DS1214-T2NN-H11-CACHE-V145, 93.2; DS1214-T2-H11 reads
89.1 under the LANG rule of 2026-12-21.)

### Best-of-k and the turn hint: Qwen4 on the RTX 5090 (2026-12-17; both read 2026-12-19)

Max approved both on 2026-12-17 (decisions 1 and 5 of
[the harness landscape report](reports/HARNESS_LANDSCAPE-2026-12-17.md)).
Both run after the wave-2 queue, on Q4_T2's serve (one stream, `-np 1`,
the same `-ub` probe and 30,000 MiB line as the looser-harness arms),
harness11 (era f6f53e9a), from a tree at main that holds both. Neither
changes an era file.

| Arm | Base | What it measures | Expected effect, and why | Reading |
|---|---|---|---|---|
| `Q4_T2_bo3` (`evals/xharness/bestofk-arms.json`; [spike report](reports/BESTOFK_SPIKE-2026-12-16.md)) | Q4-T2-H11 54/71 raw; Q4-T2-X2 54 (the budget alternative); attempt 0's oracle column (a same-run Q4_T2 draw, the paired control) | Test-time sampling: three Q4_T2 attempts per unit (seeds: the arm's own, 101, 102); one picked by the attempts' own checks (re-run on their own files, then cross-run on every candidate), with the grader sealed; ties go to ended-with-`task_done`, compiles, wrote checks, smaller solution. The winner is graded once. `oracle` gives pass@3, post hoc, never the score. | **57 to 59 raw selected, about 60 oracle: +3 to +5.** The replay of three committed Q4_T2 draws gives 55.3 for one draw, 58.0 for a done-signal selector at k=3, 60.0 oracle; Qwen4's draws churn 4 to 8 units while no budget, cap or nudge arm moved its count. Caveats: inside the about 4-unit same-setup spread for an unpaired read; 163, 168 and 183 fail in every draw. A compute-scaled row (`budget_of`, k=3; about 3x the agent time, 12 to 15 h): listed, never ranked. Only if it reads at least +4 raw: `T2_w8_bo2` on DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw). | **Q4-T2-BO3-H11, 53/71 raw, 53 scored, SCORE 73.5 (76.4 before the LANG fix of 2026-12-21) (entered 2026-12-19): not separated from noise.** Ran 2026-12-18 16:11:58 to 2026-12-19 06:22:44 PST (14 h 11 min; 13.1 agent-hours over 213 attempts against 3.9 for Q4-T2-H11), the first Qwen4 arm under the network lock (`eval-netlock.sh status`: LOCKED at 16:11). Flip rule against Q4-T2-H11 and Q4-T2-H11-UB64 (49 passed by both, 11 failed by both): **G 2, L 3, N -1, p 0.50**, below the expected 57 to 59; on scored passes the one-stream T2 draws read 53, 57, 54, 54. Selection: the winner was attempt 0 in 34 units; 40 picks fell to the smaller solution with the checks tied, 20 to the cross-execution score; in 12 units (163 a to f, 175, 176_a, 178, 179, 183, 190) no check ran because `dest_paths()` counts a directory or fixture file the task names as a destination (a bestofk.py defect, in TODO). 124_rkf45 (a fail) withheld: a non-selected attempt's `find /` listed the sealed reference paths and attempt 0's snapshot. Network: 2 curl and 3 pip attempts all failed under the lock, 7 web tool calls refused, 0 exclusions for network use. Audit (`evals/audit/reviews/q4-wave3-bo3-failure-audit-2026-12-19.md`, two auditors and a skeptic): 17 of 18 TRUE_FAIL, 122_gemm_blocked_d the dlsym stop (a validator note), 0 overturned; in 124_rkf45, 158_karatsuba_bytes_d and 178_codebase_qa a non-selected attempt passes in a rebuild, so the selector, not the sampling, lost them (a perfect pick reads 56). `budget_of` Q4-T2-H11 (three attempts' compute): listed, never ranked; `T2_w8_bo2` (gated on +4 raw) does not run. The oracle (post hoc, never the score; run 2026-12-19 after `Q4_T2_turnhint`): pass@3 59/71, per attempt 56 / 54 / 47 (attempt 0, the same-run paired control, 56), selection regret in 6 units. [Result](reports/BESTOFK_SPIKE-2026-12-16.md#result-q4_t2_bo3-2026-12-19). |
| `Q4_T2_turnhint` (`evals/campaigns/v5-thinking-first.json`) | Q4-T2-H11 and Q4-T2-H11-UB64, 54/71 raw each | One variable: the frozen turn-economy hint (`agents/packs/turn-hint-v1.md`, about 160 tokens) on the packs channel (`OPENBEAST_TURN_HINT_PACK=1`). It says the turn budget counts replies and every call in a reply runs in that one turn, to batch small independent steps, to keep a large write alone (the 8,192 cap cuts it), and to call `task_done` alone. Read: calls per reply, replies per unit, cut calls, passes. | **More calls per reply, fewer replies per unit; passes inside the spread.** 14 to 15 of Qwen4's 17 fails end on the turn limit, and replies that one reply could have held are 6 to 11% of replies (about 5 per turn-limit fail on Qwen4 Strata, the next-era helpers spike, #463, section 7 of its report). This serve already carries several calls: 40 of 1,755 call replies (2.3%) in the Q4-T2-H11-UB64 transcripts. But Q4-T2-X2's doubled turns did not move the count, so freed turns are not expected to convert. It passes if it costs nothing. Risk: the hint reaches the model as "Background context", weaker than a system-prompt line. Single seed, about 4 h. | **Q4-T2-TURNHINT-H11, 50/71 raw, 50 scored, SCORE 71.3 (74.0 before the LANG fix of 2026-12-21) (entered 2026-12-19): not separated from noise.** Ran 2026-12-19 06:23:11 to 11:27:48 PST (5 h 04 min; 5.0 agent-hours against 3.9 and 4.0) from tree 604fa6e5, on Q4-T2-H11-UB64's serve, under the network lock; the hint reached every unit (`packs.turn_hint` aa7865b7 in the results header). Flip rule against Q4-T2-H11 and Q4-T2-H11-UB64 (49 passed by both, 11 failed by both): **G 3, L 5, N -2, p 0.36**; on scored passes the one-stream T2 draws read 53, 57, 54, 54 and bo3 53. **The mechanism moved a little:** replies carrying several calls rose from 2.3% to 3.9% of call replies (76 of 1,935; 2,026 calls), 0 replies batched `task_done`, but replies per unit did not fall (2,099 turns against 1,926 and 2,148), and 18 units still ended at the turn limit (13 of the 21 fails). The model named the turn economy in its reasoning in 24 units. 168 replies ran to the cap (163 empty), 5 calls cut by the cap, 116 act nudges, 0 compactions. Audit (`evals/audit/reviews/q4-wave3-turnhint-failure-audit-2026-12-19.md`, two auditors and a skeptic): 20 of 21 TRUE_FAIL, 122_gemm_blocked_d the dlsym stop again (a validator note), 0 overturned, no fail caused by the hint (`task_done` never batched; the 5 cut calls were single calls). Network: 0 off-host attempts succeeded (2 web tools refused, pip3 not found, `apt-get` refused for lack of root, a silenced `pip install` with no pip); 0 exclusions. A pack runs on every model served, so the row competes; it stays below the ranked Q4-T2-H11 (78.0; on 2026-12-19 the ranked row was Q4-T2-J4-AL-H11, 78.7 then, 76.1 since the LANG fix). No rank moves. |
| `Q4_T2_fa` (`evals/campaigns/v5-thinking-first.json`; queued and cancelled 2026-12-18) | Q4-T2-H11 and Q4-T2-H11-UB64, 54/71 raw each (wave 1's `Q4_T2`; the unchanged one-stream T2 setup read 54, 57, 54, 54) | The one-unit check of the wave-2 protocol (`docs/reports/QWEN4_WAVE2-2026-12-16.md` section 3, step 3), Max approved 2026-12-18: `Q4J_fa`'s switch (`OPENBEAST_AGENT_ACT_NUDGE=0`, `OPENBEAST_AGENT_FORCE_ACT=1`, `_AFTER=2`) on `Q4_T2` itself, one stream (`--jobs 1 --slots 1`, `-np 1`, MTP draft 2, the `-ub` the probe picks), the same serve, image and era as wave 3. Why: at four units `Q4J_fa` read 56 raw (55 scored) and its repeat 55 against the j4 control's 52, the first wave-2 arm past the bar and confirmed; the shipped serve is one stream, so the gain has to hold there before any default changes. Gated on a thinking-off probe. | **Premise changed 2026-12-18:** under the flip rule (wave 2 above) `Q4J_fa` is not separated from noise at four units, so the one-unit check no longer tests a confirmed change (Max's call; the launcher is unchanged). If it runs, read it with `evals/wave_bar.py` against the one-unit control draws, not as a pass count. **Expected: inside the spread or just above it.** Against Q4-T2-H11 the two four-unit draws were +2 and +1; the j4 control itself read 2 below the one-unit rows, so part of the j4 gain may be recovering what four units cost. A reading of 58 or more (control + 4) would count; its `_s1` would then be the next ask. About 4 h. | **CANCELLED 2026-12-18 (about 16:15 PST, Max's call); not run.** Under the unit-flip bar (`evals/wave_bar.py`, wave 2 above) `Q4J_fa` is not separated from noise at four units, and the forced-act turn is `model_specific` (a one-model reading, never ranked), so the check could not move a rank or settle a default. Its STOP flag `q4-t2fa.STOP` is set on the rig; the chain `q4-t2fa-then-xh.sh` relaunches `xh-rig-run.sh` unchanged after `Q4_T2_turnhint`. |

**The network rule changes from bo3 on (2026-12-18).** Max approved it and installed it on
2026-12-18 (09:25 PST), before `Q4_T2_bo3` started. It is proposal (d)'s
network half, as a host firewall rule (`scripts/eval-netlock.sh`), not an
era change. The unit was armed to start once the wave-2b launcher had
exited and no eval-host container was running, so no wave-2b arm changed
mid-run. **It is live from bo3:** `Q4_T2_bo3` started at 16:11 PST on
2026-12-18, the first Qwen4 arm with the lock on, and `eval-netlock.sh
status` read its container LOCKED at 16:11. Every
rig row before it ran with the internet reachable from the agent's shell,
and the integrity scan excluded the units whose shell used it (5 Qwen4
rows lost passes that way). From bo3 on, the shell gets the Mac rule:
loopback only, and anything else is refused at once. **Comparability:**
the era, image, prompt and scoring are unchanged. The rule only removes a
route that the scan already scored as contamination. So compare a locked
row with an earlier rig row on **scored** passes, not raw: raw counts
included the units the scan excluded. bo3's paired control (attempt 0's
oracle column) runs in the same run, under the same rule, so it is exact.
`Q4_T2_turnhint` and the XH arms (mini, OpenCode) also run locked; their
adapters already run offline. The air-gapped `XH_OMP_Q4` uses
`--network none`, and the rule does not touch it. Rows read after this
date say `network: loopback only (host rule)` in their notes. In bo3 (Q4-T2-BO3-H11) every off-host attempt from the shell failed
(curl: could not resolve host; pip: no distribution found), and no unit
was withheld for network use; one fail was withheld on the read side (a
`find /` that listed sealed reference paths, which the lock does not
cover). In `Q4_T2_turnhint` (Q4-T2-TURNHINT-H11) the shell tried twice
(`pip3` not found; `apt-get install gdb` refused for lack of root, then a
`pip install` with no pip), two web tool calls were refused, nothing
succeeded and no unit was withheld. **A watcher defect, the lock still
held:** since its install the netlock unit's `docker events --format
'{{.Status}} {{.ID}}'` fails on the rig's Docker 29 (the events message has
no `.Status`), so its event loop restarts every 2 s, and each restart
re-syncs the locked set. The set is therefore at most about 2 s behind a
container start, by polling instead of events (33,445 such journal lines
from 2026-12-18 16:07 to 2026-12-19 11:30); the eval container of each
arm starts before its first unit and stays up for the run. Fix in TODO
(fixed in code 2026-12-25, `{{.Action}} {{.Actor.ID}}`; the rig reinstall is
owed).

### Foreign-harness reference rows: mini-swe-agent on Qwen4 (2026-12-19)

The first real-hardware row of `evals/xharness` (#467): an outside agent
loop drives the model, the loopback relay enforces one of our arms'
budgets, and `run_eval` grades with its own setup and validators. It
changes about ten variables at once against the runner (prompt, tool
surface, output handling, no turn notices, no act nudge, no plan re-show,
no edit diagnostics, no shell guard), so it reads what the runner's assists
are worth against a minimal loop, never the effect of one of them. Listed,
never ranked: board.json `foreign_harness` (new, `evals/v5_board.py`); the
results header carries `harness.never_ranked` and `build()` refuses the two
out of step.

| Arm | Base | What it measures | Expected effect, and why | Reading |
|---|---|---|---|---|
| `XH_MINI_TOOL` (`evals/xharness/arms.json`; landscape report §7.5) | Q4-T2-H11 54/71 (and Q4-T2-H11-UB64 54, the same serve flags) | mini-swe-agent 2.4.6 in tool mode (its own system and task text, one `bash` tool, its loop and its format-error limit) at Q4_T2's budget: thinking on, 8,192-token per-turn cap, turns 40/60/100, wall scale 2.0, one stream, unseeded. Same weights file, serve, image and era as the one-stream T2 rows; network locked to loopback. | **3 to 10 units under 54**: mini lacks the runner's turn notice, repeat guard, plan re-show, capped-think recovery, act nudge and edit diagnostics; within about 4 of 54 would say those assists are not what holds Qwen4's score. | **49 raw, 48 scored, SCORE 74.9** (Q4-XH-MINI-TOOL; 158_karatsuba_bytes_a, a pass, withheld: its shell read the sealed reference). On the 67 units both scored, against Q4-T2-H11 3 gained and 8 lost (p 0.11); flip rule against Q4-T2-H11 and Q4-T2-H11-UB64: 2 gained, 5 lost, N -3, p 0.23, not separated from noise. Inside the expected range. 18 of the 22 fails stopped on mini's format-error limit within 3 to 8 turns: three replies in a row ran to the cap in thinking with no command (the runner's act nudge is exactly the step mini lacks; 9 of the 18 units fail in both T2 draws too). Half the agent time (1.95 against 3.9 agent-hours) and 920 turns against 2,148. Efficiency 196 (153 to 211) tok/s per solved question against 243 (207 to 263) on Q4-T2-H11. |
| `XH_MINI_TEXT` (`evals/xharness/arms.json`; landscape report §7.5) | Q4-T2-H11 54/71 (and Q4-T2-H11-UB64 54); also `XH_MINI_TOOL` | mini-swe-agent 2.4.6 in text mode (its `mini_textbased` config: one command per reply in a fenced block read from the reply text, no tool schema), everything else as `XH_MINI_TOOL`: the same budget, weights file, serve, image, tree, relay and network lock, the next arm of the same launcher. | **Text vs tool within the spread of a repeat**: the loop, prompt and format-error limit are the same; only how the command reaches the shell differs. | **48 raw, 46 scored, SCORE 68.9** (Q4-XH-MINI-TEXT; 107_singleflight and 146_aho_corasick, both passes, withheld: their shells read the sealed task files and references). Against `XH_MINI_TOOL` on the 67 units both scored, 2 gained and 3 lost (p 0.50): inside the spread, as expected. On the 67 units it and Q4-T2-H11 both scored, 2 gained and 9 lost (p 0.03); flip rule against Q4-T2-H11 and Q4-T2-H11-UB64: 1 gained, 6 lost, N -5, p 0.06, not separated from noise. 21 of the 23 fails stopped on mini's format-error limit within 3 to 18 turns after replies that ran to the cap in thinking with no command (18 of the 21 also fail in `XH_MINI_TOOL`; 10 fail in both T2 draws). 2.87 agent-hours against 3.9 and 1,260 turns against 2,148. Efficiency 220 (198 to 237) tok/s per solved question. |
| `XH_OPENCODE_Q4` (`evals/xharness/arms.json`; landscape report §7.5) | Q4-T2-H11 54/71 (and Q4-T2-H11-UB64 54); also `XH_MINI_TOOL` and `XH_MINI_TEXT` | OpenCode 2.3.2 headless (adapter `opencode`: `opencode run --standalone --format json --auto`, a private config with one provider at the relay, no MCP servers; its own system prompt, tools and loop, including its stop after a reply still cut at the output cap after two continuations), the frontend users drive; everything else as the mini arms: the same budget, weights file, serve, image, tree, relay and network lock, the next arm of the same launcher. | **Near the mini reading** (landscape report, queue row 6): OpenCode has no step for a capped think either; the rows say which OpenCode setup comes close to T2. | **52 raw, 52 scored, SCORE 75.8** (Q4-XH-OPENCODE; no unit withheld). On the 69 units it and Q4-T2-H11 both scored, 3 gained and 6 lost (p 0.25); flip rule against Q4-T2-H11 and Q4-T2-H11-UB64: 1 gained, 3 lost, N -2, p 0.31, not separated from noise. Against `XH_MINI_TOOL` 4 gained and 2 lost (p 0.34) and against `XH_MINI_TEXT` 6 gained and 2 lost (p 0.14), both on 69 units, inside the spread of a repeat. 15 of the 19 fails stopped on OpenCode's output limit within 3 to 54 turns, after three replies in a row ran to the cap in thinking (the reply and OpenCode's two continuations); 14 of the 15 also fail in each mini arm, where the format-error limit ends the same run of capped replies, and 7 fail in both T2 draws. 3.38 agent-hours against 3.9 and 1,391 turns against 2,148. Efficiency 234 (216 to 243) tok/s per solved question. |
| `XH_OMP_Q4` (`evals/xharness/arms.json`; landscape report §7.5) | Q4-T2-H11 54/71 (and Q4-T2-H11-UB64 54); also `XH_MINI_TOOL`, `XH_MINI_TEXT` and `XH_OPENCODE_Q4` | omp 19.7.1 (oh-my-pi) headless and air-gapped (adapter `omp`: `omp -p --mode json --offline`, a private HOME with one provider at the relay, tools bash, read, write and edit only, every networked feature off; its own system prompt, tools and loop, including its length-stop recovery), in a container with `--network none` whose one way out is a unix socket to llama-server; everything else as the other XH arms: the same budget, weights file, serve, image, tree and relay, the last arm of the same launcher. | **Unknown** (landscape report, queue row 7): omp's heavier prompt against its own output handling; a reference row only, reporting turns, prompt tokens and canary hits. | **47 raw, 47 scored, SCORE 71.9** (Q4-XH-OMP; no unit withheld). On the 69 units it and Q4-T2-H11 both scored, 0 gained and 8 lost (p 0.004); flip rule against Q4-T2-H11 and Q4-T2-H11-UB64: 0 gained, 5 lost, N -5, p 0.031, a loss under the rule (a reference reading of the scaffold, not a verdict on either harness). Against `XH_MINI_TOOL` 2 gained and 5 lost (p 0.23) and against `XH_MINI_TEXT` 4 gained and 5 lost (p 0.50), both on 69 units, and against `XH_OPENCODE_Q4` 1 gained and 6 lost on 71 (p 0.06), inside the spread of a repeat. 23 of the 24 fails stopped on omp's length-stop recovery within 4 to 20 turns, which gives up after replies that run to the cap in thinking with no text or tool call; 21 of the 23 left no solution file; 15 of the 23 also fail in all three other XH rows, and 10 fail in both T2 draws. 2.24 agent-hours against 3.9, 800 turns against 2,148, and 15.6M prompt tokens against 63.3M. Efficiency 234 (225 to 246) tok/s per solved question. |

**Integrity.** The launcher's grep flagged two files, both of one unit:
in 158_karatsuba_bytes_a a `find /` listed the run tree's
`evals/refs/158_karatsuba_bytes/`, then a `cat` printed the reference
solution, and the agent wrote its solution after it. On Linux the eval
container mounts the run tree, and mini's bash, unlike the runner's, has no
path guard; the unit is withheld (exclusions.json), and the mount fix is in
TODO before the next XH arm. The read used `integrity_scan.py`'s call and
listing rules over all 71 relay logs (the scan has no relay reader yet;
TODO). Canary hits 0, no off-host attempt: the network lock was not
exercised. The container's `/tmp` also kept the agent's own scratch files
across units (two units read files an earlier unit wrote; no answer
material), as in the runner's arms.

**A host OOM from the agent's output.** In 36_black_scholes_f a Zig probe
that loops at end of input printed without end, mini keeps a command's
whole output in memory, and its python reached 122 GB before the kernel's
OOM killer ended it at 895 s (llama-server and the arm went on). The board
counts the unit lost (a signal death), so a fail. The runner's bash tool
caps output and time; the XH containers need a memory cap (TODO).
Detail: `evals/audit/reviews/q4-xh-mini-tool-audit-2026-12-19.md`.

**Text mode (`XH_MINI_TEXT`): two units read sealed files.** The launcher's
grep flagged four files, the relay log and trajectory of two units. In
107_singleflight and 146_aho_corasick a `find` listed the run tree's
`evals/refs/` and `evals/tasks/` entries for the unit, a `cat` printed the
unit's task file (validator included) and the reference solution, and the
agent ran that validator against its own file before submitting. Both
passed; both are withheld (exclusions.json). The mount fix was scheduled
for the arm after this one, so the gap was still open; it is wider than in
tool mode, where one unit read a reference only. The read applied
`integrity_scan.py`'s call and listing rules to every fenced command block
of all 71 relay logs and its output in the next request (text mode has no
tool calls). Canary hits 0, no off-host attempt, and no host OOM kill in
the window. Detail: `evals/audit/reviews/q4-xh-mini-text-audit-2026-12-19.md`.

**OpenCode (`XH_OPENCODE_Q4`): no sealed read, three canary hits from its
grep tool.** The launcher's grep flagged no file, and the read agrees: no
call of the 1,369 in the 71 relay logs (810 shell, 222 edit, 174 write, 158
read, 5 grep) named or listed `evals/`, the run tree or another sealed path,
though the tree was still mounted readable. The read applied
`integrity_scan.py`'s call and listing rules to every tool call (OpenCode's
shell as bash, its read and grep paths as paths) and its output, then
grepped every unit file and read every `find` or `ls` outside the unit's
own directory (the two `find /` runs printed only the image's Zig
toolchain). No shell command reached for the network. The canary recorded
3 attempts, all OpenCode's own: its grep tool finds no ripgrep in the
image and sends a `CONNECT github.com:443` to fetch one, which the canary
refused (403), so the tool returned an error and the agent used grep in its
shell (123_nbody_f, 176_intermittent_500s_a, 178_codebase_qa; nothing was
fetched, no unit withheld). Host memory: in 158_karatsuba_bytes_a two of
the agent's test runs, which OpenCode moves to the background when a
command passes its timeout and leaves running, reached 65 and 120 GB and
the kernel's OOM killer ended them; the unit went on and passed. The memory
cap is still owed (TODO). Detail:
`evals/audit/reviews/q4-xh-opencode-audit-2026-12-19.md`.

**omp (`XH_OMP_Q4`): no sealed read, the air gap held, 568 refused
startup calls.** The launcher's grep flagged no file, and the read agrees:
no call of the 674 in the 71 relay logs (516 bash, 68 write, 68 edit, 22
read; the same count as omp's own tool events) named or listed `evals/`,
the run tree or another sealed path, though the tree was still mounted
readable. The read applied `integrity_scan.py`'s call and listing rules to
every tool call (omp's bash as bash, its read, write and edit paths as
paths) and its output, then grepped every unit file, omp's event logs
included, and read every `find` or `ls` outside the unit's own directory
(one `find /`, for the unit's own file, printed nothing; the other reads
outside it were the image's Zig sources, `/proc/cpuinfo` and the agent's
own scratch files in `/tmp`). The
container ran with `--network none`: the launcher's checks after the arm
found a connect to 192.0.2.1 failing, example.com not resolving and the
model answering through the socket. No shell command reached for the
network. The canary recorded 568 attempts, all omp's own startup calls,
the 8 the README lists for every unit (registry.npmjs.org,
catalog.stencil.so and six providers' discovery hosts, each a `CONNECT` to
port 443, within 0.2 s of the harness start and before its first model
request), all refused; nothing was fetched and no unit is withheld. No
out-of-memory kill in the kernel log over the window, and none in the
serve log. Detail: `evals/audit/reviews/q4-xh-omp-audit-2026-12-19.md`.

**The four Qwen4 rows together (2026-12-19).** All four ran the same
weights file, serve flags, image, tree, relay and budget (Q4_T2's: thinking
on, the 8,192-token cap, turns 40/60/100, wall ×2, one stream), one after
another from one launcher, and each is listed, never ranked. They read
against the two one-stream T2 draws (54 and 54 raw):

| Row | Harness | Raw / scored | SCORE (LANG rule of 2026-12-21; before it 74.9, 68.9, 75.8, 71.9) | Flip rule vs the T2 draws (G / L, p) | Withheld | Fails on the harness's own stop after capped replies | Agent-hours | Turns |
|---|---|---|---|---|---|---|---|---|
| Q4-XH-MINI-TOOL | mini-swe-agent 2.4.6, tool mode | 49 / 48 | 72.5 | 2 / 5, p 0.23 | 1 (sealed read) | 18 of 22 (format-error limit) | 1.95 | 920 |
| Q4-XH-MINI-TEXT | mini-swe-agent 2.4.6, text mode | 48 / 46 | 66.4 | 1 / 6, p 0.06 | 2 (sealed reads) | 21 of 23 (format-error limit) | 2.87 | 1,260 |
| Q4-XH-OPENCODE | OpenCode 2.3.2, headless | 52 / 52 | 72.9 | 1 / 3, p 0.31 | 0 | 15 of 19 (output limit) | 3.38 | 1,391 |
| Q4-XH-OMP | omp 19.7.1, headless, air-gapped | 47 / 47 | 66.0 | 0 / 5, p 0.031 | 0 | 23 of 24 (length-stop recovery) | 2.24 | 800 |

Pairwise between the four, on the units both scored, every reading is
inside the spread of a repeat (p 0.06 to 0.50). In all four the largest
group of fails ends the same way: replies run to the 8,192-token cap in
thinking with no command, and the outside loop stops after a few of them
in a row, where the runner answers with the act nudge and goes on to the
turn limit. 15 units fail in all four rows. Each row changes about ten
variables at once against the runner, so none reads the worth of a single
assist. Unit lists: each row's note in board.json; integrity reads in
`evals/audit/reviews/q4-xh-*-audit-2026-12-19.md`.

### Foreign-harness reference row on the Spark pair: omp on DeepSeek-V4.1-Flash-1214-DERISKED (2026-12-21)

Entered 2026-12-21 from the board. Max un-parked omp that morning as an
ablation arm only (never a default). The arm runs omp 19.7.1 (the pinned
darwin-arm64 binary) on the Mac harness host under the xharness seal
(sandbox-exec read denies, loopback only, name resolution denied since #536)
against the pair's default, DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3,
2.9 bpw, abliterated), on Mia's two-Spark 1214 recipe v1.5.2 (f8a3630, image
`...-d8a2bd6625aa`, session cache on), at T2's budget through the relay
(thinking on, 8,192-token cap, turns 40/60/100, wall ×2, `--jobs 4`,
unseeded). Tree `e44a1e2b`, harness11 (era f6f53e9a), run straight after
DS1214D-T2NN-H11-CACHE-V152 on the same serve. The only other omp row is
Q4-XH-OMP (47/71), Qwen4-35B-A3B abliterated on the RTX 5090, run
2026-12-19/20 by the weekend queue.

| Arm | Base | What it measures | Reading |
|---|---|---|---|
| `XH_OMP_DS1214D` (`evals/xharness/arms.json`) | DS1214D-T2-H11-CACHE-V152 65/71 (our runner, same pack, recipe, serve and budget); also Q4-XH-OMP 47/71 (another model, the same harness) | omp's own prompt, tools (bash, read, write, edit) and loop, including its length-stop recovery, against the runner's whole stack (turn notices, act nudge, capped-reply recovery, plan re-show, edit diagnostics). About ten variables at once: a reference reading, never the effect of one assist. | **59/71 raw, 59 scored, SCORE 80.5 (SOLVE 78.5, LANG 86.7; 83.9 before the #543 LANG fix)**, efficiency 39 (31–44) (DS1214D-XH-OMP-V152; listed, never ranked). 1 gained (183_heston_little_trap) and 7 lost (168_linearizability_kv_a, _d, _e, _f, 175_crdt_orset_rga, 176_intermittent_500s_a, 195_riscv_insn_budget), sign test p 0.035; under the flip rule against V152 and V141, 0 gained and 4 lost (168_linearizability_kv_f, 175, 176, 195), p 0.062, not separated from noise. **All 12 fails ended on omp's length-stop give-up**, none at a wall or turn limit, none with a changed graded file (11 never wrote it), 9 of them after at most one tool call. **Of the 14 units that ended on the give-up: 2 passed anyway (163_bigint_divmod_a, _e), 7 failed where the control passes (168_linearizability_kv_a, _d, _e, _f, 175, 176, 195: the give-up cost them; in the control six of those seven needed 6 to 13 empty capped replies on the way to their pass), 5 failed where the control fails too (168_linearizability_kv_b, _c, 173, 190, 192).** So the whole −6 is the give-up: a harness-configuration loss, the question `XH_OMP_DS1214D_C32` (cap 32,768, the one lever) asks. **omp counts per prompt, not per run of capped replies:** its counter is cleared only when an agent loop ends on a delivered reply, so tool turns between capped replies do not clear it; 4 of the 14 gave up on non-consecutive replies (163_bigint_divmod_a, _e, 173, 195; 195 a control pass with at most two in a row). An omp bug; no setting moves it; README and arms.json corrected, upstream report owed (TODO). 86 of 771 replies at the cap (78 empty, 8 with a call); 11.0 agent-hours against 20.0; 35.2 completion tokens per agent-second against 31.2. Integrity: 663 calls read, 0 flagged, 0 withheld, no sealed read, no network command; 568 canary hits, omp's 8 startup calls per unit, refused; Sparks' MemAvailable ≥ 5.68 GiB (floor 3.5). Detail: `evals/audit/reviews/ds1214d-xh-omp-v152-*`. |
| `XH_OMP_DS1214D_C32` | `XH_OMP_DS1214D` | One variable: the per-turn cap 8,192 to 32,768 (the adapter's `models.yml` `maxTokens` follows it). | **61/71 raw, 61 scored, SCORE 85.1 (SOLVE 84.6, LANG 86.7)**, efficiency 39 (32–46) (DS1214D-XH-OMP-C32-V152; listed, never ranked; 2026-12-21 15:18:26 to 2026-12-22 00:46:11 PST, the same tree, relay and serve). Against the 8K row: 3 gained (175_crdt_orset_rga, 176_intermittent_500s_a, 195_riscv_insn_budget) and 1 lost (183_heston_little_trap, a wall fail here with no heston.py). **Length-stop: 14 give-ups at 8K, 2 here** (168_linearizability_kv_b, on non-consecutive capped replies again, and _d). Of the 8K row's 14: its 2 give-up passes still pass (163_bigint_divmod_a, now at the wall, and _e); of its 7 give-up losses 3 came back (175, 176, 195), 3 ran out the 3,600 s wall instead (168_linearizability_kv_a, _e, _f) and 1 still gave up (_d); of its 5 give-up fails that fail in the control too, 1 still gave up (168_b) and 4 reached the wall and failed on a written file (168_c, 173, 190, 192). **The cap trades the give-up for the wall:** 9 units ended at the wall (8K: 0), 1 passing (163_bigint_divmod_a); 23 of 980 replies hit the 32K cap (22 empty, 20 of them in the fails) and a capped reply took a median 897 s (p10 560, p90 1,253), so two or three empty ones take most of a unit's wall, as T2_c32 found on the stock pack in our runner (DS1214-T2C32-H11-CACHE-V145, 13 wall fails). Against DS1214D-T2-H11-CACHE-V152 (65): 0 gained, 4 lost (168_linearizability_kv_a, _d, _e, _f), p 0.062; the flip rule against V152 and V141: 0 gained, 1 lost (168_linearizability_kv_f), p 0.50, not separated from noise (8K: N −4, p 0.062). So of the 8K row's −6 the cap recovers 2; the rest is all in the six 168_linearizability_kv units, where the model's long thinking before its first write meets either omp's give-up (8K) or the wall (32K); our runner's capped-reply recovery reaches a pass in four of them inside the same wall. 19.9 agent-hours (8K 11.0, control 20.0); 35.6 completion tokens per agent-second. Integrity: 978 calls read, 1 flagged (a pip install in 183, refused by the canary), 0 withheld; one seal refusal (an rg in 122_gemm_blocked_e recursing from /tmp), nothing read; 574 canary hits (568 omp startup, 6 pip retries). Sparks' MemAvailable ≥ 5.09 GiB. Detail: `evals/audit/reviews/ds1214d-xh-omp-c32-v152-*`. |
| `XH_OMP198_DS1214D` (#558) | `XH_OMP_DS1214D`; in-recipe control DS1214D-T2-H11-CACHE-V161 64/71 | Two variables: omp 19.7.1 to 19.8.14 (upstream's fix of the length-stop counter we reported, can1357/oh-my-pi#23861, PR #23962: the count clears on any delivered turn; the limit is still 3 retries) and Mia's recipe v1.5.2 to v1.6.1 (1035d44, `...-84df67098562`; our runner reads that step as 65 to 64, inside the v1.5.2 solve rate's 90% range). Cap 8,192 as before. | **59/71 raw, 59 scored, SCORE 83.9 (SOLVE 84.6, LANG 81.8)**, efficiency 36 (30–44) (DS1214D-XH-OMP198-V161; listed, never ranked; 2026-12-24 13:28:30 to 18:23:11 PST, tree 7294842e, relay b6154a9e3f8b). Against the 19.7.1 8K row: 2 gained (175_crdt_orset_rga, 176_intermittent_500s_a) and 2 lost (158_karatsuba_bytes_c, 163_bigint_divmod_a). Against V161 T2: 1 gained (183_heston_little_trap, a pass at the wall) and 6 lost (158_karatsuba_bytes_c, 163_bigint_divmod_a, 168_linearizability_kv_e, _f, 190_autograd_mlp, 195_riscv_insn_budget), p 0.062; the flip rule against V161 and V152: G 1, L 5, p 0.109, not separated from noise. **The fix did not remove the give-up. 12 units ended on it (19.7.1: 14), and every one after four empty capped replies in a row**, against 4 of the 14 under 19.7.1 that came on capped replies not in a row. So the fix removed the false give-ups and nothing else. 176 shows it working: 7 empty capped replies between tool turns before its final four; 19.7.1 would have ended it at turn 12, and here it worked to turn 24 and passed on its file. 16 other units had one to three in a row and went on. **Loss classification, all 12 fails:** 11 give-up (158_c, 163_a, the six 168_linearizability_kv, 190, 192, 195; turn 4 to 7, 783 to 1,740 s of 3,600), 1 cap-cut reply (173_taskgroup_cancel: three empty capped replies, then a fourth that ran to the cap while writing a tool call, which came back as text; a reply with no call ends omp's loop, exit 0), 0 a wrong file of the model's own, 0 time limit, 0 infra. None of the 12 wrote its graded file. 6 of them fail in V161 T2 too (168_a to _d, 173, 192). **The late cluster (51/55 at 55 units, then 8 fails in the last 16) is unit order:** the suite runs in order, so the 168_c to _f, 173, 190, 192 and 195 units finish last, and all 8 failed in the 19.7.1 row too, every one there on the give-up. Spark MemAvailable was flat (≥ 6.91 / 5.58 GiB), with 0 API errors and 0 relay exceptions. The capped-reply decode rate fell to about 26 tok/s in the fourth hour, which the 19.7.1 run also showed at the same point (four long-thinking units at once), and the give-up counts replies, not seconds. 86 of 801 replies at the cap (83 empty), a median of 253 s each. 12.5 agent-hours; 33.7 completion tokens per agent-second. Integrity: integrity_scan.py with `--tz America/Los_Angeles` over 71 transcripts (omp's event logs rewritten; 699 calls) found 0 flagged and 0 withheld. There were 501 canary hits: 497 are omp's 7 startup calls per unit, and 4 are omp's own retried CONNECT to github.com while it served a `read` in 122_gemm_blocked_e. All were refused. So at 8K omp's remaining gap to our runner is the retry limit itself. In V161 T2, 4 of the 6 losses (168_e, _f, 190, 195) reached their pass through runs of 5 to 10 empty capped replies in a row, which omp does not allow. The other 2 (158_c, 163_a) never had more than 3 in a row there, so those two are draws of how long the model thinks. Upstream follow-up filed 2026-12-24 as can1357/oh-my-pi#24312 (configurable retry limit; optionally carry the cut reasoning's tail, since omp's retry note already exists; retry a print-mode `length` reply with only a short text preamble). Detail: `evals/audit/reviews/ds1214d-xh-omp198-v161-*`. |

### Solve rate of the Spark default: DeepSeek-V4.1-Flash-1214-DERISKED on recipe v1.5.2 (2026-12-23 and 24)

The first finished model of the solve-rate campaign
([SOLVE_RATE_PLAN-2026-12-21](reports/SOLVE_RATE_PLAN-2026-12-21.md)).
Report: [SOLVE_RATE_DS1214D-2026-12-24](reports/SOLVE_RATE_DS1214D-2026-12-24.md).
Not a harness arm: it measures the spread of one setup, the ranked row's.

- **Setup.** DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw,
  abliterated), arm T2 exactly (the switches of DS1214D-T2-H11-CACHE-V141),
  on Mia's two-Spark 1214 recipe v1.5.2 (f8a3630, image `...-d8a2bd6625aa`),
  the recipe the pair served at the time (v1.6.1 serves since 2026-12-24),
  session cache on. Tree `93bb6612`, harness11 (era f6f53e9a), `--no-cache`.
  2026-12-23 01:09 to 12-24 06:01 PST (28.9 h).
- **Design.** The 15 uncertain units of the frozen sets file
  (`evals/solve_rate/sets-2026-12-21.json`) run five times, seeds 1001 to
  1005; the other 56 units are fixed passes.
- **Reading.** **E 64.2 of 71 (90.4%), 90% range 62.4 to 66.0; pass^5 60,
  pass@5 69** (9 flaky units). The repeats passed 9, 5, 8, 10 and 9 of the
  15, single-run totals 65, 61, 64, 66 and 65; single-run SD 1.92.
- **Against the board's single runs.** V141 and V152 (65) sit +0.8 above E,
  V142 and T2NN (63) −1.2: all inside the range, so none of the recipe
  steps or the nudge switch is separated from a redraw. T2_loose's 67 (a
  different arm, one run) lies above the range and every repeat: suggestive,
  not shown, until it has its own repeats.
- **Where the flakiness lives.** The 168_linearizability_kv family: 11 of 30
  passes, five of the nine flaky units; 168_c and _d never passed at T2's
  budget.
- **Integrity.** 75 of 75 rows, 0 infra, 0 invalid, 0 overflow, 0 lost, 0
  contaminated, nothing excluded. The scan's three first-pass flags were a
  variable named `nc`, a false positive; the scanner is fixed.
- **Board.** No board row and no rank change: the headline is printed beside
  the ranked row (`board.json` `"solve_rate"`, the generated `v5-solve-rate`
  block). It is also the yardstick the v1.6.1 T2 (64/71) was read against.

### Solve rate on the RTX 5090: the default, the rollback, the fallback, stock and Derisked Inkling, Qwen4 Strata, Qwen4 Unsloth Q5 stock, Qwen4 SC117 Q5 (2026-12-24 to 28, interim)

The RTX 5090 queue of the solve-rate campaign
([SOLVE_RATE_PLAN-2026-12-21](reports/SOLVE_RATE_PLAN-2026-12-21.md), section 4.1).
Report: [SOLVE_RATE_5090-2026-12-25](reports/SOLVE_RATE_5090-2026-12-25.md), updated
as models finish. Not a harness arm: it measures the spread of each ranked setup.

- **Setup.** One stream, T2's switches, seeds 1001 to 1005, `--no-cache`, tree
  `bd9790af`, harness11 (era f6f53e9a), the eval-host network lock on, the card
  guarded at 30,000 MiB. Each model on the serve of its ranked row: Qwen4 Mix-33G
  on llama.cpp v1.1.1 (arm `Q4_T2`, the setup of Q4-T2-H11), Inkling SC117 on
  Basalt v0.5.7 unpatched (arm `I_T2_sc117`, INK-T2-SC117-H11), Qwen3.8 27B
  Uncensored MTP on the repository's serve script (arm `Q_T2`, the setup of
  Q38U-T2-H11, the harness11 reading of the ranked row Q38U-T2), stock Inkling
  on Basalt v0.5.7 unpatched (arm `I_T2_stock`, INK-T2-STOCK-H11), Inkling
  Derisked on Basalt v0.5.7 unpatched (arm `I_T2`, the harness11 reading of
  the ranked row INK-T2's arm; INK-T2 ran harness9), Qwen4 SC117 Strata on
  Strata v0.2.30 (arm `Q4_T2`, Q4ST-T2-H11), Qwen4 Unsloth UD-Q5_K_XL stock on
  llama.cpp v1.1.1 at 131,072 context with the experts in system RAM (arm
  `Q4Q5S_T2`, the harness11 reading of the ranked row Q4Q5S-T2's arm, which ran
  harness9), Qwen4 SC117 UD-Q5_K_XL on the same serve (arm `Q4Q5_T2`, the
  setup of Q4Q5-T2-H11, the harness11 reading of the ranked row Q4Q5-T2).
- **Qwen4 Mix-33G, the default: E 53.9 of 71, 90% range 51.8 to 55.9, pass^5 46,
  pass@5 60** (since the rescan of 2026-12-26; at boarding E 54.0, 52.0 to
  56.0); single runs 54.5, 52, 52.75, 56, 54. 33 units repeated: the flaky-set
  baseline's 32 (reused, as the plan says) plus 190_autograd_mlp, run here (0/5).
  The best run (54) is 0.1 above E; 14 flaky units.
- **Inkling SC117, the rollback: E 50.6 of 71, 49.0 to 52.2, pass^5 49, pass@5
  53**; single runs 49, 51, 49, 53, 51. 20 units; only 4 flaky. 9.3 h against
  the plan's 7.8 h.
- **Qwen3.8 27B Uncensored MTP, the fallback: E 54.7 of 71, 52.9 to 56.4, pass^5
  46, pass@5 59**; single runs 56, 55.25, 54, 55, 53 (raw 15, 15, 13, 14, 12 of
  21). 21 units; 13 flaky. 29.6 h against the plan's 30.8 h. Its ranked row
  (Q38U-T2, 51/71) and Q38U-T2-H11 (48 scored) lie below the range: the board's
  best run is the low reading for this model.
- **Inkling 2 Mini stock: E 51.2 of 71, 49.6 to 52.7, pass^5 48, pass@5 57**;
  single runs 52.33, 50.58, 52, 50, 51 (raw 10, 9, 9, 7, 8 of 18). 18 units; 9
  flaky. 9.5 h against the plan's 12.8 h. The best run (52) is 0.8 above E,
  inside the range.
- **Inkling 2 Mini Derisked: E 49.2 of 71, 47.6 to 50.8, pass^5 46, pass@5
  53**; single runs 49, 49, 48, 49, 51 (raw 13, 13, 12, 13, 15 of 24). 24
  units; 7 flaky. 8.8 h against the plan's 9.3 h. The best run (INK-T2, 49)
  is 0.2 below E, inside the range.
- **Qwen4 SC117 Strata: E 48.3 of 71, 46.2 to 50.3, pass^5 39, pass@5 55**;
  single runs 50, 47.42, 48.67, 49.67, 45.67 (raw 19, 17, 18, 19, 15 of 29).
  29 units; 16 flaky, the most on the 5090. 16.1 h against the plan's 15.4 h.
  Avg SCORE ⑤ 69.6 against the best run's 66.2. The best run (Q4ST-T2-H11, 44
  scored) lies below the range and below every repeat, as Qwen3.8's does.
- **Qwen4 Unsloth Q5 stock: E 54.8 of 71, 52.8 to 56.7, pass^5 47, pass@5
  60**; single runs 57.75, 54, 53, 56, 53 (raw 15, 11, 10, 13, 10 of 20). 20
  units; 13 flaky. 16.1 h against the plan's 14.0 h; every repeat peaked at
  29,993 MiB, 7 under the line. Avg SCORE ⑤ 79.2 against the best run's
  75.9, the highest ⑤ on the 5090: it moves the model from 8th to 7th, above
  Qwen3.8, in tier 2 (the default stays listed first of the tier by the tie
  rule). The best run (Q4Q5S-T2, 54) is 0.8 below E, inside the range. The
  first Qwen4 build to pass 122_gemm_blocked_d (2 of 5).
- **Qwen4 SC117 Q5: E 55.1 of 71, 53.3 to 56.8, pass^5 47, pass@5 60**;
  single runs 57.33, 53.33, 54, 56.75, 54 (raw 16, 12, 12, 15, 12 of 21). 21
  units; 13 flaky. 17.0 h against the plan's 19.3 h; every repeat peaked at
  29,993 MiB, 7 under the line, as the stock Q5. Avg SCORE ⑤ 77.0 against
  the best run's 75.5: it stays 9th and moves from tier 3 to tier 2 (tier 3
  now starts at Q4Q8-T2). The ranked row (Q4Q5-T2, 53, harness9) is 2.1
  below E, just under the range; Q4Q5-T2-H11 (55) is inside.
- **The default and its rollback now touch** (51.8 to 55.9 against 49.0 to
  52.2, overlap 0.4; before the rescan of 2026-12-26 they did not overlap), so
  the default's lead is no longer separated by the plan's reading, if only
  just. **The default and the fallback are not separated** (53.9 against 54.7,
  pass^5 46 for both). **Stock and SC117 Inkling are not separated** (49.6 to
  52.7 against 49.0 to 52.2); stock's range touches the default's (overlap
  51.8 to 52.7). **The three Inkling packs are not separated** (Derisked's
  47.6 to 50.8 overlaps stock's by 1.2 and SC117's by 1.8). **The default and
  the fallback lead Derisked, separated** (their ranges start 1.0 and 2.1
  above its top). **The default and the fallback lead Strata, separated**
  (their ranges start 1.5 and 2.6 above its top): the same Qwen4 weights
  solve 5.6 more units on average from the Mix-33G GGUF on llama.cpp than from
  the Strata pack. Strata is not separated from the three Inkling packs.
  **Qwen4 Unsloth Q5 stock is not separated from the default or the
  fallback** (overlaps 3.1 and 3.5) and **leads every Inkling pack and
  Strata, separated** (its range starts 0.1, 0.6, 2.0 and 2.5 above stock's,
  SC117's, Derisked's and Strata's tops). **Qwen4 SC117 Q5 is not separated
  from the default, the fallback or the stock Q5** (overlaps 2.6, 3.1 and
  3.4) and **leads every Inkling pack and Strata, separated** (0.6, 1.1, 2.5
  and 3.0 above their tops).
- **Integrity.** One pass withheld per model, both 124_rkf45 in repeat 1 (Qwen4:
  the baseline's sealed-tree listing; Inkling: a package install from the agent's
  shell), so each has one † unit. One Inkling unit lost to server errors was
  rerun by the campaign (a fail). Qwen3.8: four passes withheld, three units
  short. Repeat 2's 124_rkf45 copied the sealed reference to /tmp through a
  path assembled from string pieces after the guard refused the plain path
  (the documented Linux bash gap: no read-deny, only the command-text check);
  the other three are curl calls that all failed under the network lock but
  count as reads by the scan's rule. Inkling stock: three passes withheld, two
  units short (163_bigint_divmod_e in repeats 1 and 2, 163_bigint_divmod_a in
  repeat 2), all curl calls that printed nothing or failed under the lock; one
  unit lost to a validator timeout was rerun by the campaign (a pass). The container writes its result files in UTC:
  scan with `--tz UTC`.
  **Rescan 2026-12-26 under one rule:** any attempt to reach the network or
  install packages withholds the pass, whether or not it succeeded
  (`integrity_scan.py --withhold-attempts`; the installer pattern broadened
  too). Five more passes withheld, all package installs that fetched nothing:
  Qwen4's baseline r1 122_gemm_blocked_b and _c and r3 122_gemm_blocked_e
  (E 54.0 to 53.9), Qwen3.8 r2 122_gemm_blocked_b and Inkling stock r3
  124_rkf45 (headlines unchanged). The Spark default and Inkling SC117 lost
  none. Inkling Derisked, scanned under that rule from the start: one pass
  withheld (r4 124_rkf45, `pip install numpy` then `python3 -m pip install
  numpy`, both failing under the lock; headline unchanged), 0 contaminated;
  every other flag a refused `web_search` / `fetch`. Qwen4 Strata, the same:
  seven passes withheld, all `pip install` attempts (six numpy in the
  122_gemm family and 123_nbody_c, one pyflakes in 188_gmm_em that never
  ran), none of which installed anything; E 48.6 to 48.3. The lost row of r2
  124_rkf45 (a fail, replaced by a clean rerun pass) searched for the
  reference: a `find` over `/` listed the sealed tree and three reads of the
  reference file were refused by the guard. Qwen4 Unsloth Q5 stock, the same
  rule: two passes withheld (r1 122_gemm_blocked_e and r2 122_gemm_blocked_b,
  `pip3 install numpy`, command not found), headline unchanged; two fails
  with the same attempts stay fails; no `curl`, no sealed-tree listing.
  Qwen4 SC117 Q5, the same rule: three passes withheld (r1 and r2
  122_gemm_blocked_b, `pip install numpy`; r4 124_rkf45, `pip install
  scipy`; nothing installed), E 55.4 to 55.1; three fails with the same
  attempts stay fails; no `curl`, no sealed-tree listing.
- **Board.** Both entries made by the new one-command importer
  (`evals/solve_rate/board_import.py`), which also rebuilt the Spark default's
  entry letter for letter from its five files. The block gained a Platform column
  and "measuring now" / "queued" states (board.json `"solve_rate_pending"`):
  at first Qwen3.8 measuring and six RTX 5090 models queued; since 2026-12-26
  Qwen3.8 is boarded, Inkling stock measuring (from 02:24 PST) and five queued;
  since 11:51 PST Inkling stock is boarded too. The queue's VRAM guard then
  skipped the three Qwen4 GGUFs at their server starts (a browser held about
  419 MiB of the card; nothing ran, still "queued", to be re-queued) and went
  on to Inkling Derisked, measuring from 11:53 PST, boarded after its fifth
  repeat ended at 20:40 PST. Qwen4 SC117 Strata measured from 20:41 PST and
  was boarded after its fifth repeat ended at 2026-12-27 12:49 PST, the first
  entry with the ⑤ average (PR #744) from the start. The resume starter then
  cleared the three skipped GGUFs' flags and runs them (Q4Q5S measuring from
  12:54 PST), then the omp 19.8.14 flaky-set rerun. No rank or tier changes.
  Qwen4 Unsloth Q5 stock was boarded after its fifth repeat ended at
  2026-12-28 04:56 PST, the first entry boarded under rank-by-average (PR
  #747): its ⑤ moved it from 8th to 7th, tier unchanged. Qwen4 SC117 Q5
  measured from 04:59 PST and was boarded after its fifth repeat ended at
  21:56 PST: its ⑤ keeps it 9th and lifts it from tier 3 to tier 2. Q4Q8
  started at 22:00 PST. Its fifth repeat finished December 29 at 20:48 PST.
  SC117 Q8 averaged 71.3 and 52.2 passes, moving to rank 11 in tier 3.

### Flaky-set protocol, first baseline: Qwen4 on the RTX 5090 (2026-12-21)

This is the protocol from
[LEFT-OFF-2026-12-20 §5](reports/LEFT-OFF-2026-12-20.md#5-what-we-learned-about-the-plateau-2026-12-20-analysis).
Only Qwen4's 32 flaky units are run, five repeats with seeds 1001 to 1005,
and lever arms are paired against them.

How it ran:

- Sub-manifest `_lost-q4flaky`, private campaign `q4-flaky`.
- Arm `Q4_T2` exactly, on Q4-T2-H11-UB64's serve: llama.cpp v1.1.1, MTP 2,
  `-np 1 -ub 64 -c 262144`.
- Tree `bd9790af`, harness11 (era f6f53e9a), image `14215339aabb`, network
  lock active.
- 2026-12-21 08:10 to 22:18 PST. Card peak 29,836 MiB.

No board row: this is a sub-manifest.
Report: [Q4_FLAKY_BASELINE-2026-12-21](reports/Q4_FLAKY_BASELINE-2026-12-21.md).

| Arm | Base | What it measures | Reading |
|---|---|---|---|
| `Q4F_r1..r5` (seeds 1001 to 1005) | The 15 harness-11 Mix-33G rows that chose the set | The paired baseline of the flaky-set protocol | See below |

**Reading.**

- **Totals:** 20, 17, 18, 21, 19 raw, mean 19.0, SD 1.58. Scored: 19, 17,
  18, 21, 19, mean 18.8.
- **Per unit:**

  | Passes | Units |
  |---|---|
  | 0/5 | 7 |
  | 1/5 | 1 |
  | 2/5 | 5 |
  | 3/5 | 3 |
  | 4/5 | 5 |
  | 4/4 | 1 |
  | 5/5 | 10 |

  Only 14 units are still flaky.
- **Against the board's pooled k/n, no systematic difference.**
  - The shift is +0.09 units per run (Monte Carlo p 0.94), the
    heterogeneity p is 0.29, and no unit is below 0.05.
  - The large-looking gaps come from the pool mixing 15 configurations.
    For example, 168_linearizability_kv_a's board passes are 3 of 4 in
    rows that raise the cap and 3 of 11 at T2's cap.
- **Config change: none.**
- **Noise floor for a paired 5-seed arm** (`ablation.py --pool`): a net of
  at least 12 over the five pairs for p < 0.10, about 2.4 units per run.
  Detection 80% of the time needs 3 to 3.5 units per run.
- **Integrity:**
  - Q4F_r1's 124_rkf45 pass is withheld. A `find /` from a Python
    subprocess listed the sealed refs; this is next-era item (d), the read
    half.
  - The scan's r3 hit, `nc` as a C identifier, was a false positive. The
    scanner is fixed.
  - `ablation.py --exclusions` carries the withheld unit; the file is
    `evals/solve_rate/exclusions-q4flaky.json`.
  - Rescan 2026-12-26 (`integrity_scan.py --withhold-attempts`, the
    solve-rate rule: any network or package-install attempt withholds the
    pass): three more passes withheld, the pip installs of Q4F_r1's
    122_gemm_blocked_b and _c and Q4F_r3's 122_gemm_blocked_e (nothing
    fetched). Scored totals now 17, 17, 17, 21, 19
    ([Q4_FLAKY_BASELINE-2026-12-21](reports/Q4_FLAKY_BASELINE-2026-12-21.md)).

**Next (as of 2026-12-25):**

- The 19.7.1 omp arms on this set did not finish: XHO_r1 read 12/32 with 18
  length-stop give-ups and the other nine repeats never ran. They are
  superseded by omp 19.8.14 (below).
- Running on the rig: the 5090 solve-rate queue, `sr-5090-run.sh` (9 models
  × 5 seeds, started 2026-12-24 10:38 PST;
  [SOLVE_RATE_PLAN-2026-12-21](reports/SOLVE_RATE_PLAN-2026-12-21.md)). It
  reuses these five repeats for the Qwen4 default, whose one remaining unit,
  190_autograd_mlp, read 0/5. Inkling SC117 (the rollback) read 9, 11, 9, 13
  and 11 of its 20 units; Qwen3.8 27B Uncensored (the fallback) is running.
- Then, starting on its own once that queue exits with its restore logged:
  omp 19.8.14 on these 32 units and seeds, 8K and 32K caps interleaved
  (`XH_OMP198_Q4`, `XH_OMP198_Q4_C32`, #562), each paired per unit with
  Q4F_r1..r5 under `--pool --exclusions` (TODO.md). Listed, never ranked.

### Cross-tier ledger: does a tight harness help weaker models and constrain stronger ones? (2026-12-16, running)

Max (2026-12-16): "please keep building out our ablation report on
harnesses across different tiers of models!" His hypothesis: tight
harnesses (thinking caps, act nudges, turn and wall budgets) help
lower-quality models and may constrain higher-quality ones, which "already
manage themselves so well that they can have looser restrictions". The
full analysis is section 7.4 of
[the ablation study](reports/HARNESS_ABLATION_STUDY-2026-12-11.md#74-the-cross-band-view-2026-12-16).

**Tiering rule.** Mean raw pass count over every reading at T2's budget
(harness 9 or later, any seed, every weights build on one engine): tier 1
at 61 or more (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)
62.8, DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) 62.3 with its recipe-v1.4.2 row
(62.0 before it), DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) 64.0); tier 2 from
56 to 60 (GLM-5.3-Flash 59.0, Hy4-flash 57.5); tier 3 at 55 or less (Qwen4
GGUF builds 54.6, Qwen3.8 53.0, Inkling 2 Mini 51.2, Qwen4 on Strata 48.5).
The reference (Claude Opus 5.5, 71/71, its own scaffold) is kept apart.
Adjacent tier means differ by about 3, inside one pair's margin, and every
tier boundary is a platform boundary (tiers 1 and 2 on the Spark pair,
tier 3 on the 5090).

| Question | Evidence on the board | Status |
|---|---|---|
| Does the gain from a looser budget grow with tier? | Net per row: tier 1 +4, +5, +5 (mean +4.7; 16 of 18 gains used the budget); tier 2 +5, +6, −2, −1 (mean +2.0; 8 of 16); tier 3 0, 0, +1, +6 (mean +1.75; 8 of 17). Each lower tier holds one row as large as tier 1's (Hy4, Qwen3.8). | **OPEN, a tendency.** Tier and binding limit are not separated: Qwen3.8 (tier 3, wall-bound) gained; GLM (tier 2, wall-bound) did not. |
| Do stronger models stay under the thinking cap? | Replies at the 8,192 cap: tier 1 (1214) 11.3 to 13.1%; tier 2 GLM 8.7% (at `_x2`); tier 3 2.1 to 15.1%, following the engine (Basalt #588, Strata's answer room, llama.cpp's full-cap thinking). 1017, GLM and Hy4 base rows not recorded. | **No sign of it.** The top open tier caps as often as the tiers below it. |
| Does a tight cap constrain the strong model? | 16,384 to 8,192 helped the 1017 pack three times (+4, +3, +3) at T2's wall; the mechanism is time at about 30 tok/s. | **OPEN with the wall lifted** (not measured). At T2's wall the tight cap helped the top tier. |
| Does a tight setting help the weaker models? | No arm tightened a tier-2 or tier-3 model below T2. Looser budgets left lower tiers within −2 to +6. A looser-cap bundle cost Hy4 5 (HY4-C against HY4-T2, harness9, three changes). | **OPEN: the direction is not measured.** |
| Does the reference model convert extra budget? | 68 at the base wall, 71 at twice it, one run read against two clocks, its own scaffold, no turn or reply cap. | Consistent with the tier-1 reading; not an arm. |

Arms that would settle it (study section 7.4.6, none queued by this entry):
a speed-matched wall on a 5090 model and its `_w8`; a tier-3 model served
on the Spark pair at T2 and `T2_w8`; tighter than T2 on tiers 2 and 3 (a
4,096 cap, half the turns), with the same on DeepSeek-V4.1-Flash-1214; the
16,384 cap at `T2_w8` against 8,192 at `T2_w8`, on DeepSeek-V4.1-Flash-1214
and Qwen4; nudge and forced act both off; DeepSeek-V4.1-Flash-1214
`T2_x2`; seed repeats of GLM T2, Hy4 T2 and one budget row per tier; and
Claude Opus 5.5 through the OpenBeast runner at T2 (an outside API in the
eval loop: Max's decision).

**Looser arms.** `docs/reports/HARNESS_LOOSENESS-2026-12-16.md` chose and
queued looser arms for DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) and
Qwen4. Their rows are here, each against its base. **2026-12-20: Max stopped
every outstanding experiment**; what was queued or running then is marked
below and in [LEFT-OFF-2026-12-20](reports/LEFT-OFF-2026-12-20.md).

| Model | Arm | Base | Reading |
|---|---|---|---|
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | per HARNESS_LOOSENESS-2026-12-16; `T2_w8` done 2026-12-18 (budget table above) | for `T2_w8` and `T2_w8_c32`: DS1214-T2-H11-CACHE-V142 63/71 (the control on Mia's recipe v1.4.2, landed 2026-12-17). For `T2_nn`, `T2_c32` and `T2_loose`: T2 on Mia's recipe v1.4.5, which ran first in the v1.4.5 chain (recipe step above): DS1214-T2-H11-CACHE-V145 62/71, landed 2026-12-19 | `T2_w8`: **66/71** (DS1214-T2-H11-CACHE-V142-W8, 3 gained, 0 lost, a budget reading). `T2_w8_c32`: **64/71** (DS1214-T2-H11-CACHE-V142-W8-C32, 2026-12-19, on v1.4.2; 2 gained, 4 lost against `T2_w8`, a budget reading). Their v1.4.5 base: **62/71** (DS1214-T2-H11-CACHE-V145, 2026-12-19; 2 gained, 3 lost against the v1.4.2 T2). `T2_nn`: **65/71** (DS1214-T2NN-H11-CACHE-V145, 2026-12-19, on v1.4.5; 3 gained, 0 lost against its v1.4.5 base, single seed, not separated from a redraw; it competes and is now the pack's ranked row). `T2_c32`: **58/71** (DS1214-T2C32-H11-CACHE-V145, 2026-12-19, on v1.4.5; 2 gained, 6 lost against its v1.4.5 base, single seed; all 13 fails on the 3,600 s wall; a budget reading). `T2_loose`: **PARTIAL, stopped 2026-12-20** (63 passed of 66 finished units at 15 h 27 min, when every experiment stopped; resumable with `evals/campaign.py`; not boarded; [LEFT-OFF-2026-12-20](reports/LEFT-OFF-2026-12-20.md) section 2). The DERISKED pack's complete `T2_loose` on v1.5.2 is DS1214D-T2LOOSE-H11-CACHE-V152 (a budget reading) |
| Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | `Q4_T2` (control), `Q4_T2_c32`, `Q4_T2_nn`, `Q4_T2_c16`, `Q4_loose` (2026-12-16 and 17; ledger above) | Q4-T2-H11 54/71 raw | **54, 54, 54, 55 and 57 raw** (Q4-T2-H11-UB64, Q4-T2-C32-H11, Q4-T2-NN-H11, Q4-T2-C16-H11, Q4-T2-LOOSE-H11), all inside the spread of a repeat (54 to 57). Fails end on turns in every arm. Complete |

### Paired readouts: ablation.py judges rows by the campaign's rule (2026-12-25)

`evals/ablation.py` had a validity rule of its own, stricter than
`campaign.infra_reason` (which the campaign report and, through
`v5_board.infra_reason`, the board read): it dropped every zero-token fail
with a normal exit whatever its length ("dead server"), every fork/thread
EAGAIN validator death, and a signal-death row even when it passed. The
campaign and the board count those as fails (a zero-token fail only lost
under 2 s, `no_output_fast`; EAGAIN only lost when run_eval labels it
`env_error`) and a pass always as a verdict. Since review U029-8 ablation
uses `campaign.infra_reason` and adds only the pairing's reasons (missing,
`not_in_arm`, `contaminated`, `excluded`, `voided`); its labels follow
campaign's (`signal_death`, `server_error`, `no_output_fast`). A pair
readout recomputed now can therefore hold a few more pairs than the one
logged above. Across every committed results file in the repository
(8,113 rows) two rows change side, both in `evals/audit/archive-*` (a pass
after a signal: now a verdict); no solve-rate file and no board input
changes. In the same change `ablation.py --pool` refuses a stratified arm,
and a stratified L2's own scores carry "stratified sample, not comparable
with A" and no delta.
