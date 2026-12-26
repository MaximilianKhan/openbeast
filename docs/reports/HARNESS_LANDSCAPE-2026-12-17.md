# Outside agent harnesses: what OpenBeast can use, and where it plugs in (2026-12-17)

Max (2026-12-16, evening) asked whether OpenBeast can use omp.sh, ideas from
Maarten Grootendorst's "A Visual Guide to Agent Harnesses", or any other agent
harness, and asked for a formal analysis with code by morning. This report is
the synthesis. It ties together two research notes (omp and the guide; the
wider landscape) and five spikes, each built offline as a draft PR. No live
hardware was touched: the Spark pair and the RTX 5090 rig were running evals
all night. Every hardware number below is either a board reading already in
[`HARNESS_NOTES.md`](../HARNESS_NOTES.md) or a replay of committed rows and
transcripts; every expected effect of a new arm is **unmeasured** and is
labelled so.

Names used in this report:

| Short name | Model and serve |
|---|---|
| DS-1017 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) |
| DS-1214 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw); recipe revision given where it matters (67f7fe4, v1.4.1 3f1096c, v1.4.2 e3eaf5b) |
| DS-1214-D | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) |
| Qwen4 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp, RTX 5090, the 5090 default |
| Qwen4-Strata | the same Qwen4 on the Strata engine (rows Q4ST-*) |
| T2 | the v5 thinking-first profile: thinking on, an 8,192-token per-reply cap, the act nudge, one turn per 15 s of base wall, `--wall-scale 2`, the assists and packs |

Row ids (Q4-T2-H11, DS1214-T2-H11-CACHE and so on) are the board's. Same-setup
readings on this board differ by up to about 4 units, so any single-seed
reading inside 4 units is "not separated".

---

## 1. Question and scope

**The question.** Can OpenBeast use (a) omp.sh, (b) the ideas in the
Grootendorst guide, or (c) any other open agent harness, either as the eval
runner, as a source of techniques for the runner, or as a frontend next to
OpenCode?

**In scope.**

- omp (oh-my-pi) at v19.7.1 (source read; binary run offline in the
  foreign-harness spike) and v19.7.0 (binary run offline in the frontends spike).
- The guide's taxonomy, mapped component by component onto `agents/runner.py`.
- About thirty other harnesses, frameworks and research scaffolds, checked for
  license, offline operation against an OpenAI-compatible endpoint, tool model,
  context handling and published open-weight results.
- Five spikes with code and offline tests (section 7).

**Out of scope.**

- Any change to an era file (`system-prompt*.md`, `agents/runner.py`,
  `agents/tools.py`, `evals/SUITE_VERSION`, `evals/HARNESS_VERSION`,
  `evals/vlib.py`, or the functions in `cache.HARNESS_FUNCTIONS`). Every spike
  is additive code in new files.
- Hardware runs. Section 8 is the plan; nothing in it is queued.
- Board changes. Any row from this work is listed, never ranked, unless Max
  decides otherwise.

**Method.** Repo facts were read from `origin/main` (`87cec6de`, PR #455, at
research time; the local main checkout was behind and was not touched). Web
facts were fetched 2026-12-16 and carry their URLs in the research notes;
facts from a third-party write-up are marked *(secondary)*. Third-party code
was cloned into an isolated scratch directory and read before anything was
run; anything run was run offline, under a loopback-only `sandbox-exec`
profile, against fake engines.

## 2. Verdict

**Status (2026-12-25).** Five of the rows that section 8 planned on Qwen4
are measured and on the board, listed and never ranked: four
foreign-harness rows, Q4-XH-MINI-TOOL (49 raw), Q4-XH-MINI-TEXT (48),
Q4-XH-OPENCODE (52) and Q4-XH-OMP (47), against Q4-T2-H11 (54), and the
best-of-3 row Q4-T2-BO3-H11 (53).
All read inside the spread under the flip rule except omp, a loss (0 gained,
5 lost, p 0.031). omp also has three rows on DeepSeek-V4.1-Flash-1214-DERISKED
(Mia EXL3 v3, 2.9 bpw): DS1214D-XH-OMP-V152 (59), DS1214D-XH-OMP-C32-V152
(61) and DS1214D-XH-OMP198-V161 (59), all not separated from noise under the
flip rule (HARNESS_NOTES, "Foreign-harness reference row on the Spark pair").
Section 8 has each reading and section 9 each decision's outcome. Verdict 2
stands: as a reference row, omp read below the runner on both platforms.

1. **Keep `agents/runner.py` as the v5 yardstick.** No outside harness ships
   the levers the ledger has measured: the per-reply cap, the capped-think
   tail recovery, the act nudge and forced act, the harness11 cut-call rule,
   wall-tied turns and the integrity seal. Running the suite on a foreign
   harness changes about ten variables at once, so it gives a reference row,
   not an arm.
2. **omp is not the runner and not a daily frontend.** It is MIT, capable and
   works with our local servers, but it has no OS sandbox, made 8 outbound
   connections with every documented switch off, carries 31 tool schemas,
   ships a release every 1 to 2 days, and its headless mode did not load our
   MCP server. It is a strong source of ideas and a candidate reference row,
   run air-gapped.
3. **Borrow, don't adopt.** Four techniques from outside map onto open items
   in our ledger and are built as spikes:
   - best-of-k with self-test selection (Agentless, R2E-Gym, DeepSWE): wraps
     the unchanged runner, no era move;
   - a per-turn thinking-budget schedule (LangChain deepagents' "reasoning
     sandwich", plus omp's output-budget fitting): a loopback proxy, no era
     move;
   - text, cut and withheld tool-call recovery (omp's DSML leak healer) and a
     result-keyed stall detector (OpenHands StuckDetector, Gemini CLI
     LoopDetectionService): next-era modules;
   - output spill with a pointer (Pi, omp): an opt-in wrapper in the MCP
     server for daily use.
4. **Frontends.** Goose is the first alternative to OpenCode; Qwen Code is a
   good second with two required settings. Aider is offline-clean but niche.
   OpenCode stays the default.
5. **Measure the outside harnesses rather than argue about them.** The cheap,
   era-free way already exists (`evals/reference_attempt.py`'s setup and grade
   split, which made the Claude Opus 5.5 reference row). A loopback relay that
   enforces T2's request parameters lets mini-swe-agent, OpenCode and omp each
   produce a reference row on the 71 units. The relay and all four adapters
   pass offline (section 7.5, PR #467). The hardware rows were measured
   after this report: see the status line above and section 8.

## 3. What can be used today

Every item is additive code. None edits an era file.

**Status (2026-12-25): not everything below is on main.** Merged: #461
(budget-schedule proxy), #462 (best-of-k) and #467 (foreign-harness relay);
the turn hint shipped separately through PR #469 (`agents/packs/turn-hint-v1.md`,
switched on by `OPENBEAST_TURN_HINT_PACK=1` in `evals/run_eval.py`). Not
merged, still open: #463 (branch `spike/next-era-helpers`: `agents/harness_next/`,
`evals/audit/next_era_replay.py`, `tests/test_harness_next.py` and its
report) and #464 (branch `spike/frontends`: `scripts/frontends/`,
`docs/FRONTENDS.md`, the MCP output spill and their tests). The rows marked
**not on main** describe code that exists only on those branches; #463 is
tracked in `docs/TODO.md` for the next era roll.

| Item | Plugs in at | Era move | PR and tests | Next step | Hardware hours |
|---|---|---|---|---|---|
| Best-of-k with self-test cross-execution | wraps `run_eval.run_agent` → the unchanged runner; selection sees a sealed task, the grader runs once on the winner | none; compute-scaled row (`budget_of`, `k`), listed, never ranked | #462; `tests/test_bestofk.py` + `tests/test_bestofk_e2e.py` 43 passed (41 passed, 1 skipped without openai); 211 neighbouring tests passed unchanged | arm `Q4_T2_bo3` on the 5090 after the current Qwen4 queue | 12–15 (unverified) |
| Budget-schedule proxy (`answer_room`, `sandwich`) | loopback proxy between runner and engine; the arm's `--base-url` points at it | none in the era hash, but recorded in the row as a harness change | #461; `tests/test_budget_schedule.py` 59 passed (57 passed, 2 skipped without openai); about +2.0 ms per turn | Gate 0: `probe_knobs.py` on each engine, then `T2 + sched:answer_room` on DS-1214 | ~6 Spark per arm; ~4 5090 |
| Text, cut and withheld tool-call recovery (**not on main**: #463) | `agents/harness_next/textcall.py`; nothing imports it this era | yes, next era; a parity row, not a score arm | #463; `tests/test_harness_next.py` 34 passed; 86 with three neighbouring suites; replay over 17 arms, 1,206 units, 28,117 replies | fold into the next era roll | ~6 Spark + ~6 5090 (parity rows) |
| Result-keyed stall detector (**not on main**: #463) | `agents/harness_next/stall.py` | yes, next era | #463 (same tests) | replay the rig-only Qwen4 GGUF transcripts first, read-only; arm on tier 2 and 3 only | ~4 5090, then ~6 Spark (Hy4) |
| Turn hint ("several calls in one reply cost one turn") (**merged through PR #469**, not #463: `agents/packs/turn-hint-v1.md`, `OPENBEAST_TURN_HINT_PACK=1`) | the packs channel (`--context-file`) | no era move; moves `pack1-<sha8>`; needs a small non-era switch in `run_eval.packs_flag` | #463 as written; shipped by #469; a fingerprint test shows an edit in `packs_flag` leaves `harness_fingerprint` unchanged and the same edit in `run_agent` changes it | Max's call on the switch | ~4 5090 (optional) |
| Goose and Qwen Code frontends (**not on main**: #464) | `scripts/frontends/<name>.sh`; beast-gate device key read at run time; our MCP server over stdio | none | #464; 386 passed, 10 skipped, 0 failed (includes `tests/test_frontends.py` 20 with 4 real-binary end-to-end runs) | add Goose as a beast-den `cli` recipe | none for eval; a token count on one client |
| MCP output spill (**not on main**: #464) | `agents/mcp_server.py` wrappers, opt-in `OPENBEAST_MCP_SPILL=1`; client-facing | none (`mcp_server.py` is not in `CONTEXT_FILES`); byte-identical when off | #464; `tests/test_mcp_spill.py` 13 passed | count prompt tokens per turn with the flag off and on, then turn it on for daily sessions | none for eval |
| Foreign-harness relay (mini-swe-agent, OpenCode, omp as reference rows) | `evals/xharness/drive.py`: `run_eval`'s setup and grading + a loopback relay that enforces cap, thinking, turns, wall and seed, holds the key and logs every turn; the harness runs under the runner's seal with a canary for outbound attempts | none; rows carry `reference_row` and `never_ranked`, listed, never ranked | #467; `tests/test_xharness.py` 16 passed, 4 skipped without the harnesses; 20 passed, 0 failed with them; all four adapters PASS a v5 unit on the scripted engine | write the integrity-scan bridge; queue the five arms of `arms.json` after the looseness arms | ~4 per Qwen4 arm on the 5090 (four arms); one Spark-pair slot for the DeepSeek arm (~6, part-2 estimate) |

## 4. omp in detail

### 4.1 Facts

| Item | Finding |
|---|---|
| What it is | A terminal coding-agent harness: TUI, headless (`-p`, `--mode json`), RPC, an in-process SDK on Bun, and ACP for editors |
| Lineage | A fork of Pi (`badlogic/pi-mono`), the minimal harness the guide covers. Built by Stencil Labs |
| License | MIT |
| Stack | TypeScript on Bun ≥ 1.4, plus about 80k lines of Rust loaded as N-API natives (edit engine, shell and PTY, search, VFS, copy-on-write isolation) |
| Activity | Repo created 2025-12-31; about 49.5k commits and about 1,290 contributors; 41.3k stars, 4.9k forks, 1,866 open issues; v19.5.1 (12-11) to v19.7.1 (12-17): 19 major versions in under a year |
| Local backends | First-class. Probes llama.cpp at `127.0.0.1:8080`, then `:9931`; any OpenAI Chat Completions server through `models.yml` (`api: openai-completions`); reads the served context size from llama.cpp and vLLM; separate models per role (default, smol, slow, plan, task, commit, advisor, judge, memory) |
| Our models | Catalog rules for DeepSeek V4.1 Flash, including a DSML tool-call leak healer that turns `<｜DSML｜ invoke…>` text into structured calls and nudges at most twice. DeepSeek and GLM 5.3 Flash are routed from its hashline edit format back to plain `replace` |
| Tools | 31 native tools (read, edit in six modes, write, AST edit, grep, glob, find, bash, persistent `eval` kernels, LSP, DAP, web search, GitHub, `task` sub-agents, todo, checkpoint and rewind, memory, and more); MCP client; extensions, plugins, skills |
| Loop | ReAct, always streamed. Hard deadline abort, pause gate, replay of an unpaired tool-call tail, Harmony and DSML leak recovery, soft `tool_choice` escalation, speculative tool execution, and output-budget fitting (shrinks `max_tokens` to the room left, with a 10% tokenizer margin plus 16 tokens per message) |
| Context | Its most developed part: auto-compaction (LLM summary with a file ledger; handoff; a model-free "shake" that spills old tool results to `local://N.log`; snapcompact, which renders history to images for vision models), pruning of useless and superseded results, output spilling |
| Memory | Optional and off by default; the "mnemopi" backend runs tiny local models on CPU |
| Sub-agents | `task` (parallel, fresh context, own role), advisor (a second model reviews each step), prewalk (a strong model plans and hands off to a cheaper one), goal mode |
| Sandbox | **None at OS level.** Its docs: approvals are "a confirmation boundary, not an operating-system sandbox"; `yolo` is the default approval mode |
| Phone-home | No usage analytics by its docs. On by default: an update check, a model-catalog fetch, and keyless third-party web search and fetch. `--offline` keeps only auxiliary model calls local and "is not a network firewall". An air-gap config is documented |
| Own eval tooling | `packages/metaharness`: Harbor runs, an edit benchmark and compaction evals in one experiment store |

### 4.2 What we measured (offline, PR #464)

omp 19.7.0 ran one headless tool-calling task against a scripted fake rig
(device key enforced) under a loopback-only `sandbox-exec` profile, with a
CONNECT-logging proxy recording outbound calls.

- The task passed with omp's native `bash` tool.
- **Our MCP server did not load in `-p` mode.** Not root-caused: its startup
  trace shows no MCP discovery phase. Whether this is specific to print mode
  needs `/mcp list` in an interactive session.
- **8 outbound connections with every documented switch off:** the npm
  registry, its own model catalog, and six hosted providers' model lists. The
  frontend wrapper therefore runs omp behind a closed loopback proxy by
  default (`--airgap`).
- **7 thinking-probe requests of 1,024 tokens each** before the task.
  Declaring `reasoning` and `compat` on the model removed them.
- **It picks up provider credentials from the environment.** One unsandboxed
  probe used the shell's Hugging Face token (section 10).

### 4.3 Why it is not the runner

1. **No OS sandbox.** Our G25 seal (read deny on the sealed trees, write deny
   on harness and toolchains, outbound network deny except loopback) would have
   to wrap it from outside, which the reference-row path does anyway.
2. **Churn.** An era needs a pinned version; at one release every 1 to 2 days a
   pin is stale within a week, and every upgrade is a new harness.
3. **Phone-home defaults** that the documented switches do not fully close
   (section 4.2).
4. **A different contract.** Its system prompt plus 31 tool schemas is much
   heavier than our 10 tools, and its own docs warn that "small local models
   often struggle with omp's tools and long instructions". Swapping it in
   would change prompt, tools, loop, compaction and edit format together.

None of this says how omp scores on our units. That is measured, not argued:
an air-gapped omp reference row (`XH_OMP_Q4`, PR #467) was in the hardware
plan, and it has since been measured: Q4-XH-OMP, 47 raw against Q4-T2-H11's
54, a loss under the flip rule (section 8, item 7).

### 4.4 What we borrow

| omp idea | Where it went | Status |
|---|---|---|
| DSML / text tool-call healing | `agents/harness_next/textcall.py` (#463): complete, cut and withheld calls; algorithm ported, not code | next era, parity row |
| Output spill with a pointer | MCP spill (#464), opt-in | ready for daily use after a token count |
| Output-budget fitting | `--fit-context N\|auto` in the schedule proxy (#461) | built; arm optional |
| Per-model catalog rules | an engine-quirk table for the next-era runner (DSML text calls, Basalt thinking-off, Strata answer room, withheld calls) | proposal, folded into the textcall work |
| Useless-result elision | candidate for the next-era compaction proposal | idea |
| Prewalk (strong model plans, fast model implements) | cross-platform prewalk through the relay: DS-1214 plans, Qwen4 implements | idea, after the foreign-harness rows |
| Checkpoint and rewind | `agents/harness_next/overwrite.py` (#463): a notice, no auto-restore | no arm yet |

Not borrowed: hashline and other edit formats (omp itself routes our Spark
models to `replace`), snapcompact (needs vision; omp falls back to text for
DeepSeek), agent-written memory (breaks unit independence), speculative
execution (saves wall only, not where units are lost).

## 5. The guide's taxonomy mapped onto our runner

The guide compares TinyAgent v0.1.1, Pi v1.2.0, OpenCode v2.0.29, Hermes
(0e427d7) and OpenClaw v2026.10.3 under the frame "agent = model + harness".
Its comparison numbers are in images only and are not reproduced here. It has
no section on verification, stall and loop handling, budgets or per-model
adaptation, which is where our ledger's measured gains and losses sit; those
rows are added at the end, marked "(not in the guide)".

| Guide component | OpenBeast today | Outside idea | Fate |
|---|---|---|---|
| Model | stateless; the harness never changes it | — | same |
| Loop | non-streaming ReAct; one reply = one turn; wall-tied turns; turns notice at ≤3; wall notices at 50 and 80% | Pi steering vs follow-up; omp streaming, deadline abort, speculative execution | no: saves wall only; study §7.1 already holds the loop core that matters |
| Tools | 10 runner tools, 19 MCP tools | Pi's 4; omp's 31; Hermes 50+ | no: more schemas cost context and no failure audit points at a missing tool |
| Tool-output handling | bash keeps 50K head and tail inline; no spill | Pi and omp spill to a file, then grep | daily use: MCP spill (#464); eval: low value (overflows are rare) |
| Compaction | oldest-first stubbing on overflow or at 70% → 50%; Basalt's overflow wording unmatched | omp summary, handoff, shake, output fitting; OpenHands condenser; Goose tool-call cutoff | partial: output fitting (#461) and useless-result elision into the next-era compaction proposal |
| Session storage | JSONL transcript per run | Pi JSONL tree; OpenCode SQLite behind a server | no: eval units are one-shot; OpenCode covers daily use |
| Memory | human-edited `AGENTS.md`, skills | Hermes `MEMORY.md`/`USER.md`; OpenClaw flush, dreaming, hybrid search; omp mnemopi | no for evals: memory would leak across units and break the seal |
| Skills | `skill()` / `skill(name)` progressive disclosure, `start_skill_agent` | Hermes progressive disclosure and skill learning | parity; skill learning is a policy question, not a harness gap |
| Self-improvement | weaknesses mined by hand (the audits) | Hermes skill learning; Self-Harness; GEPA | optional GEPA addendum spike on non-v5 library units, not built |
| Planning | `update_plan` with no-op guard, plan re-shown each turn; planning lines +3 on DeepSeek (study §4.5) | OpenCode Plan/Build; omp plan mode and prewalk | later: cross-platform prewalk through the relay |
| Code execution as orchestration | several calls in one reply already cost one turn; nothing tells the model | CodeAct, smolagents CodeAgent | turn hint via packs (#463); Max's call |
| Sub-agents | MCP `start_agent` / `start_skill_agent`; none inside eval units | OpenCode read-only explorer; Hermes parallel workers; omp `task` | no for v5: small single-directory units |
| Steering | operator steering, never in evals | Pi steer vs follow-up | no |
| Guardrails | sandbox-exec seal (G25) on macOS, path checks on Linux | omp approvals only; Hermes 7 sandbox backends | no: ours is the stricter boundary; any foreign run is wrapped in it |
| Proactivity | queues and launchers are scripts | OpenClaw heartbeat, cron | out of scope for a coding harness |
| Interfaces | OpenCode, Open WebUI, MCP `:3001`, beast-slot, beast-gate | omp TUI, RPC, ACP; OpenCode server; chat gateways | Goose and Qwen Code next to OpenCode (#464) |
| Stall and loops (not in the guide) | capped-think tail, act nudge or forced act, identical-call ×3 guard | omp TTSR stream rules; OpenHands StuckDetector; Gemini LoopDetectionService | next era: result-keyed stall detector (#463); per-turn budget (#461) |
| Cut tool calls (not in the guide) | harness11 rule sees llama.cpp's HTTP 500 only; blind on TensorFold text calls | omp DSML healer | next era: textcall recovery (#463) |
| Test-time sampling (not in the guide) | none | Agentless, R2E-Gym, DeepSWE, SWE-Search | build: best-of-k (#462) |
| Per-model adaptation (not in the guide) | per-model cap, `AGENT_PROFILE` presets | omp catalog rules; deepagents harness profiles; Codex `ModelInfo` | adopted in spirit; engine-quirk table next era |
| Verification (not in the guide) | R1 path guard, verify-done nudge (G9), seal | omp goal mode, advisor; ForgeCode mandatory reviewer | no new spike; verify-done was "not separated" (study §6) |

## 6. Landscape: every harness looked at

"Local offline" means it works against a generic OpenAI-compatible endpoint
with no internet, after the listed settings.

### 6.1 Terminal and IDE coding agents

| Harness | License | Version read | Local offline | Fate |
|---|---|---|---|---|
| omp (oh-my-pi) | MIT | v19.7.1 source and binary, v19.7.0 binary | yes after the air-gap config, but 8 outbound hosts remained (§4.2) | **not the runner, not a daily frontend; ideas source; air-gapped reference row** |
| OpenCode | MIT | we run v2.3.2; upstream v2.5.1 | yes; `"update":"disable"` and `OPENCODE_DISABLE_MODELS_FETCH` (a models fetch may run before the flag is read, upstream #18492) | **stays the default frontend; reference row** |
| Goose | Apache-2.0, Linux Foundation AAIF | 1.63.0 | yes; telemetry opt-in; one call to models.dev with no switch, harmless offline | **frontend #1 next to OpenCode** |
| Qwen Code | Apache-2.0 *(unverified)* | 0.30.0 run, 0.30.5 latest | yes after `privacy.usageStatisticsEnabled:false` (on by default) | **frontend #2**; set `alwaysLoadTools:true` or MCP tools hide behind tool_search |
| Aider | not re-checked | 0.86.2 | yes; offline-clean in the proxy test | niche: no MCP, no tool calls; dormant since 2025-08 |
| Codex CLI | Apache-2.0 *(unverified)* | rust-v0.178.0 | Responses API only since about 2026-02 *(secondary)*; TensorFold does not serve it | no, without a shim |
| Gemini CLI | Apache-2.0 | v0.74.0 | no: Google protocol only | no; its LoopDetectionService read for ideas |
| Cline | Apache-2.0 *(unverified)* | cli-v3.0.77 | yes; telemetry on by default | no |
| Roo Code | Apache-2.0 | archived 2026-05-15 | — | no: abandoned |
| Kilo Code / Kilo CLI | Apache-2.0 | v7.9.0 | the CLI is an OpenCode fork; local provider unconfirmed | no: redundant with OpenCode |
| Continue (`cn`) | Apache-2.0 | `cn` alpha | yes | no: low momentum |
| Crush | FSL-1.1-MIT, not OSI | v1.0.0 | yes, with metrics and auto-update off | no: source-available |
| pi (pi-mono) | MIT | push 2026-12-17 | yes | optional; the guide's minimal harness and omp's parent |
| Hermes Agent | MIT | v1.0.6 | yes | optional; general-purpose with memory |
| Mistral Vibe | Apache-2.0 | v3.2.4 | yes, `enable_telemetry=false` | no: tuned for Devstral |
| Kimi CLI | MIT | archived; successor logs in to the vendor | unverified | no |
| Trae Agent | MIT | last push 2026-02-05 | yes | no: stale |
| ForgeCode | not confirmed | active | yes | ideas only (mandatory reviewer before submit) |
| Factory Droid, Amp, Cursor CLI, Warp | closed | — | — | no; read for ideas earlier (`reviews/HARNESS_PRIOR_ART-2026-11-16.md`) |
| TinyAgent, OpenClaw | — | as in the guide | — | the guide's examples; ideas only |

### 6.2 Research and benchmark scaffolds

| Harness | License | Version | Fate |
|---|---|---|---|
| mini-swe-agent | MIT | v2.4.6 | **reference row**: the public minimal bash loop, tool and text modes |
| SWE-agent | MIT | v1.1.0 | no: superseded by mini; built around SWE-bench repos |
| OpenHands SDK | MIT | SDK v1.72.0 | ideas: StuckDetector (five patterns), summarizing condenser |
| Terminus 2 (Harbor) | Apache-2.0 | Harbor v0.28.0 | ideas: text protocol, summarize-then-question handoff; Harbor wants Docker tasks |
| Moatless / SWE-Search | MIT / Apache-2.0 | unmaintained | idea only: MCTS (+23% relative, its paper) |
| AutoCodeRover | source-available, not OSI | v1.1.0 (2024) | no |
| Agentless | MIT | last push 2024-12 | idea: sample, then select by generated tests (→ best-of-k) |
| Self-Harness | license not stated | arXiv v3, 2026-08 | idea: automated weakness mining; not built |

### 6.3 Frameworks (a harness would have to be built on top)

| Framework | License | Fate |
|---|---|---|
| LangGraph + deepagents | MIT | idea: the "reasoning sandwich" (→ budget schedule, #461); per-model harness profiles |
| smolagents | Apache-2.0 | no: code-as-action adds nothing for write-and-run units |
| DSPy | MIT | optional: a GEPA-optimized prompt addendum on non-v5 library units, not built |
| Agno | Apache-2.0 | no; telemetry on by default |
| OpenAI Agents SDK | MIT | no; tracing to the vendor on by default; compaction needs the Responses API |
| Claude Agent SDK / Claude Code | SDK MIT; CLI not open source | optional frontend on the 5090 through llama.cpp `/v1/messages`; check the terms before a recipe |
| Pydantic AI | MIT | no: nothing we lack |
| Letta (MemGPT) | Apache-2.0 | no: built for cross-session memory |

### 6.4 What the outside evidence says

- Across about 168 SWE-bench Verified runs where the two can be separated, the
  model explains 81–91% of the variance and the scaffold 5–14% (arXiv
  2611.41619; abstract not re-read).
- The same model differs across harnesses on Terminal-Bench 2: GPT-5 from 33.9
  (mini-swe-agent) to 49.6 (Codex CLI); the survey calls this observational.
- Sampling plus a verifier is the strongest documented test-time lever for open
  models on SWE tasks: R2E-Gym 34.4 → 51 with hybrid verifiers; DeepSWE 42.2 →
  58.8 with best-of-16; EntroPO with Qwen3-Coder-30B-A3B 52.2 → 60.4 with 2+
  attempts.
- A clean single-protocol comparison needs about 28 runs on Terminal-Bench and
  20 on Verified (arXiv 2612.00693), which agrees with our ledger: one run does
  not resolve less than about 4 units.

## 7. The spikes

All five follow the same rules: their own worktree from `origin/main`, no era
file, offline tests against `tests/fakes/fake_engine.py` or a scripted server,
a draft PR, nothing deployed.

### 7.1 Budget schedule: a per-turn thinking and cap proxy (PR #461)

**Verdict.** Build-ready offline; every arm is gated on a hardware probe.

**What it is.** `evals/proxies/schedule_proxy.py`, a stateless loopback
OpenAI-compatible proxy between the unchanged runner and the engine. A pure
policy (`schedule_policy.py`) reads the request (turn index from the assistant
messages, the last tool results, the runner's capped-think, act and forced-act
nudges, the turns and wall notices) and sets the thinking budget, thinking
switch, effort, `max_tokens` fitting or temperature. Policies: `passthrough`
(the control), `answer_room` (thinking budget 4,096 at T2's 8,192 cap),
`sandwich` (6,144 on plan, fail and verify turns, 1,024 on mechanical and stall
turns, 4,096 otherwise), `sandwich_off`. Options: `--fit-context N|auto`
(omp's output-budget fitting), `--temperature`, a one-retry refusal fallback.

**Evidence.**

- Engine support, from pinned source: llama.cpp v1.1.1 reads
  `reasoning_budget_tokens`; TensorFold native @ 83b5b7f (Mia 1214 v1.4.2's
  `TF_REF`) reads `thinking_budget`. A budget leaves the rendered prompt
  unchanged, so the prefix cache survives, unlike the forced act or an effort
  switch.
- Unknown: whether TensorFold's DeepSeek-V4.1 engine advertises budget
  support. Without it, the engine answers 400 to a positive budget. Gate 0
  decides.
- Invariants, tested: `messages` and `tools` never edited; `max_tokens` never
  raised; the runner's forced-act thinking-off never undone; the budget always
  leaves room under the cap; fields an engine does not read are never sent.
- The real `agents/runner.py` ran 6 turns through the proxy with the expected
  6144/4096/4096/6144/6144/6144 schedule (turns 4–6 carry the runner's own
  turns notice).
- Latency: a decision about 1.0 ms; about +2.0 ms end to end on loopback.

**Tests.** `tests/test_budget_schedule.py`: **59 passed** with openai; **57
passed, 2 skipped** without it. Covers byte-identical passthrough, SSE chunk by
chunk, 429 with Retry-After, 500, 400, 401, 502 with the upstream down, 16
concurrent requests, the probe verdicts and the `run_arm.sh` wrapper. A fixture
regenerates the runner's nudge strings and fails on a rewording.

**Report in the PR.** `docs/reports/BUDGET_SCHEDULE_SPIKE-2026-12-16.md`.

### 7.2 Best-of-k with self-test selection (PR #462)

**Verdict.** Build it and run it. It wraps the unchanged runner with no era
move, and the grader seal is enforced in code.

**What it is.** `evals/xharness/bestofk.py`. Each unit gets k attempts through
`run_eval.run_agent` → `agents/runner.py`; only `OPENBEAST_AGENT_SEED` varies
(attempt 0 keeps the arm's seed, the others 101, 102). Each attempt starts from
a fresh fixture and is snapshotted. Selection: the bash checks each attempt ran
that passed and built, ran or tested something are read from its transcript,
re-validated on their own attempt, then cross-executed on every candidate under
the agent's own sandbox. Score = how many other attempts' suites a candidate
passes; tie-breaks: ended with `task_done`, destination compiles, wrote checks,
smaller diff, attempt order. The winner is restored and graded once by
`run_eval`'s own `process()`. The seal is enforced in four places: selection
sees a `SealedTask` (reading a grader key raises), `run_validation` raises
during selection, the ledger row is sha256-sealed before grading, `--no-cache`
is forced. The oracle is a separate, post-hoc subcommand and is never the
score. The arm `Q4_T2_bo3` lives in its own `evals/xharness/bestofk-arms.json`.

**Evidence: replay on committed board rows** (`bestofk_replay.py`; repeat
draws of one setup, unbiased pass@k for the oracle, selectors using only
grader-free row fields, averaged over every k-subset). Qwen4, draws Q4-T2 /
Q4-T2-S1 / Q4-T2-H11 (54 / 57 / 54 raw):

| k | Oracle pass@k | Random (= mean draw) | Ended with `task_done` |
|---|---|---|---|
| 2 | 58.7 | 55.3 | 57.0 |
| 3 | 60.0 | 55.3 | 58.0 |

Draws that ended with `task_done` passed 152 of 161; draws that did not passed
13 of 46. At k=2: Qwen4-Strata 48.5 random, 53.0 done signal, 57.0 oracle;
the Q5 build 55.0, 57.0, 59.0. The self-test selector itself cannot be
replayed (board rows carry no files or transcripts), and the three draws span
harness9 and harness11.

**Tests.** `tests/test_bestofk.py` + `tests/test_bestofk_e2e.py`: **43 passed**
with openai; **41 passed, 1 skipped** without it. Neighbouring suites
(test_cache, test_campaign, test_ci_workflow, test_eval_t2,
test_eval_fixture_roots): **211 passed**, unchanged. The end-to-end test runs
the real runner against a seed-keyed scripted engine (wrong code with a weak
test; correct code with a strong test; nothing): attempt 2 is picked by
cross-execution, the grader is called 0 times during selection and once after,
the oracle grades F/T/F, the ledger is byte-equal afterwards, and on macOS the
sandbox blocks a quote-split read of the task tree. ruff clean.

**Report in the PR.** `docs/reports/BESTOFK_SPIKE-2026-12-16.md`.

### 7.3 Next-era helpers and a transcript replay (PR #463)

*Status 2026-12-25: #463 is open and not on main (branch
`spike/next-era-helpers`); only the turn hint shipped, through PR #469.*

**Verdict, per helper.**

| Helper | Verdict |
|---|---|
| (a) result-keyed stall detector | arm on tier 2 and 3 only (`T2_stall` on Qwen4, then Hy4); near-silent on DeepSeek |
| (b) text, cut and withheld tool calls | adopt next era as a correctness fix: a parity row, not a score arm |
| (c) draft reuse from a capped think | not alone; fold into a forced-act variant after `T2_fa`'s seed repeat |
| (d) overwrite guard (last self-verified file) | no arm yet; replay on Q4-T2-H11 on the rig first |
| (e) turn hint | no standalone arm; can ship with no era change through the packs channel, given a small non-era `run_eval.packs_flag` switch |

**Evidence.** `evals/audit/next_era_replay.py` fed 17 harness11 arms, 1,206
units and 28,117 replies (DS-1017; DS-1214; DS-1214-D on recipe v1.4.1;
GLM-5.3-Flash; Hy4-flash NVFP4; Qwen4-Strata) to the helpers, read from
copies; every pass count matched the board.

- (a) Fires in 20 of 27 Hy4 turn-limit fails and 7 of 18 Qwen4-Strata ones.
  Early fires in passing units: DeepSeek 3%, GLM 2%, Hy4 12%, Qwen4-Strata 11%.
  11 of 14 hand-read fires were real repetitions, including renamed-file loops
  (`/tmp/t4.py`..`t8.py` in DS-T2-FA-H11 `183_heston_little_trap`;
  `karat_asan5..9` and `dbg7..9.cpp` on Qwen4-Strata). The OpenHands and
  Gemini detectors and our own repeat guard are action-keyed and miss these.
- (b) DS-1017's DSML text calls cut at the cap: 9, 9, 11, 16 and 9 per arm (39
  `write_file`, 15 `bash`), the ledger's 9-in-8 exactly. Withheld calls (patch
  0086): an inference rule finds 40 of 45 hidden cut calls on 67f7fe4 rows and
  flags 0.9% of genuine think-only replies (20 of 2,142 across non-withholding
  arms); 11 flagged on the v1.4.1 row. Strata: all 44 empty capped replies are
  cut answers (the ledger's 44). GLM: 4 text calls to a nonexistent tool
  `edit`.
- (c) 1,420 of 2,318 empty capped replies hold a draft; 915 start before the
  6,000-char tail the runner already returns; 309 are reused (≥50% of lines) by
  the next destination write. DS-T2-H11: five units, 7,768 s between draft and
  write.
- (d) 54 warnings across 17 arms, mostly in passing units; 4 failed units where
  the warned file never passed again.
- (e) One reply = one iteration in `runner.py`, all its calls inside it (a test
  pins it). Multi-call replies already occur: 0.6% (Hy4 on vLLM) to 6.7%
  (Qwen3.8 on llama.cpp). Batchable adjacent pairs: about 6–11% of replies,
  about 5 per Qwen4-Strata turn-limit fail.

**Tests.** `tests/test_harness_next.py`: **34 passed**. With
`test_capped_turns.py`, `test_cache.py` and `test_runner_task_done.py`: **86
passed**. `ruff --select E9,F` clean.

**Report in the PR.** `docs/reports/NEXT_ERA_HELPERS-2026-12-17.md`.

### 7.4 Frontends next to OpenCode, and MCP output spill (PR #464)

*Status 2026-12-25: #464 is open and not on main (branch
`spike/frontends`); none of the files below exists on main.*

**Verdict.**

- **Goose 1.63.0: the first alternative to OpenCode.** Worked first try with
  our MCP server; one binary; foundation-governed; telemetry opt-in; the key
  comes from `auth.command`. One call (models.dev) has no off switch and fails
  harmlessly offline.
- **Qwen Code 0.30.0: a good second, with two required settings.** It sends
  usage statistics unless `privacy.usageStatisticsEnabled:false`, and hides MCP
  tools behind tool_search/tool_call unless `alwaysLoadTools:true`. Once
  configured, no outbound calls were observed.
- **omp 19.7.0: not for daily use** (section 4.2).
- **Aider 0.86.2: niche, offline-clean.** No MCP, no tool calls; dormant since
  2025-08.
- **MCP spill:** opt-in `OPENBEAST_MCP_SPILL=1`, off by default and
  byte-identical when off. Results from bash, grep, fetch and list_files over
  8,000 chars are saved to `<workspace>/.openbeast/spill/` (directory 0700,
  files 0600, newest 50 kept); the model gets head, tail and a relative
  `read_file`/`grep` pointer. Client-facing (it ships to every client), era
  untouched.

**Evidence.** `scripts/frontends/<name>.sh install | configure | run | oneshot
| verify | phone-home`, pinned and hash-checked versions, isolated configs
built from beast-slot, the device key read at run time and never written to a
config. Each frontend ran one headless tool-calling task against a scripted
fake rig (device key enforced, beast-slot served) under a loopback-only
`sandbox-exec`; all four passed. Outbound calls through a CONNECT-logging
proxy: Goose models.dev; Qwen Code none; Aider none; omp 8 hosts. Tool schemas
per request, measured offline: Goose 36, Qwen Code 28 (OpenCode's count with
our tools not yet counted).

**Tests.** **386 passed, 10 skipped, 0 failed**: `tests/test_frontends.py` 20
(4 real-binary end-to-end), `tests/test_mcp_spill.py` 13, plus test_tools,
test_identity_server, test_island, test_hardening, test_cache,
test_skill_loader, test_artifact_mcp_tools, test_mcp_server_stop and
test_transcript_perms. shellcheck clean. The PR adds `docs/FRONTENDS.md`.

### 7.5 Foreign harnesses on the 71 units: relay plus mini-swe-agent, OpenCode and omp adapters (PR #467)

**Verdict.** The plumbing works. All four adapters reach PASS offline on a v5
unit against a scripted engine. The relay enforces the cap, the thinking
switch, turns and wall, and holds the key; the harness runs under the
runner's own seal with an allowlisted environment. Ready for the
real-hardware arms after the live queues. omp is usable only as an
air-gapped reference row.

**Question.** What does our runner buy over the public minimal bash loop
(mini-swe-agent) and over the frontend users drive (OpenCode), at the same
model, cap, turns, wall and seal? Does a text action protocol cost or save
units where cut tool calls misbehave? How does omp, air-gapped, read on the
same terms?

**What it is** (`evals/xharness/`, `tests/fakes/scripted_engine.py`; no era
file touched). The setup, validation and cleanup are `run_eval`'s own,
imported read-only.

- **Relay** (`relay.py`, loopback, stdlib). Forces the arm's `max_tokens`
  cap, `enable_thinking`, seed and served model whatever the harness sends.
  Counts replies as turns and refuses turn `max_iter + 1` with HTTP 400;
  refuses requests past the wall; adds the real key upstream (the harness
  only holds a dummy key); logs every turn in one format for every harness.
- **Seal** (`seal.py`). The runner's own sandbox-exec profile wraps the whole
  harness process: loopback-only network, write denies on the harness install
  directory. The environment is an allowlist with a private HOME, so no
  `*KEY*` or `*TOKEN*` variable reaches the harness.
- **Canary** (`canary.py`). The harness's proxy variables point at a
  loopback recorder, so every outbound attempt is named in the row
  (`xharness.canary_hits`) and refused.
- **Adapters.** `mini_tool` and `mini_text` (mini-swe-agent 2.4.6),
  `opencode` (2.3.2, the deployed build), `omp` (19.7.1, signed release).
  Versions and hashes in `pins.json`; the five planned arms in `arms.json`.
- **Rows.** Every results header carries `reference_row: true` and
  `never_ranked: true`, and `--model-name` must contain `xh`.

**Evidence.** Each adapter ran alone on the scripted engine under a 300 s
timeout:

| Adapter | Unit | Result | Turns | End | Outbound attempts caught |
|---|---|---|---|---|---|
| mini_tool | 36_black_scholes_a | PASS | 4/40 | exit | 0 |
| mini_text | 36_black_scholes_b | PASS | 3/40 | exit | 0 |
| OpenCode 2.3.2 | 36_black_scholes_b | PASS | 3/40 | exit | 0 |
| omp 19.7.1 | 36_black_scholes_a | PASS | 4/40 | exit | 8, all refused |

omp 19.7.1 made 8 startup attempts with every documented switch off:
`registry.npmjs.org`, `catalog.stencil.so` (a hard-coded model-catalog URL
with no setting) and six built-in providers' discovery hosts. The seal and
the canary refused all 8 and the run went on. This matches the frontends
spike's count on omp 19.7.0 (section 4.2). DNS lookups are not visible to
the check (macOS resolves outside the seal). On Linux there is no seal, so
omp may run there only on a host with no network.

**Tests.** `tests/test_xharness.py`: **16 passed, 4 skipped** without the
harnesses installed (the 4 skipped are the end-to-end tests); **20 passed, 0
failed** with all four installed (`01_create_file` end to end through every
adapter). `ruff --select E9,F` clean.

**Unfinished.**

- `install.py` was not written; install is by hand (`evals/xharness/README.md`,
  Install).
- `to_results.py` and the integrity-scan bridge were not written. `drive.py`
  already writes a run_eval-shaped results JSON; the integrity-scan bridge is
  still owed.
- The per-harness end-to-end tests cover a clean pass only. The turn limit,
  the wall kill and the leftover-process sweep are tested at the relay level,
  not through each real harness.
- The mini "+ours" variants (the task prefixed with the runner's platform and
  budget lines and packs) were not built, so the planned arms are "bare".
- Compaction and sub-agent turns count as relay turns. That is stricter than
  our runner, and the rows must say so.

Comparability rule: these rows are listed, never ranked, as the Claude Opus
5.5 reference row is.

## 8. Hardware measurement plan, in order

Nothing below is queued. Each item waits for the current Spark and rig queues.
Every "expected" entry is **unmeasured**. Hours are the spikes' estimates.

| # | Arm | Model and serve | Read against | Expected (unmeasured) | Hours |
|---|---|---|---|---|---|
| 1 | `Q4_T2_bo3` (best-of-3, #462) | Qwen4, RTX 5090, one stream, k=3, seeds arm/101/102 | Q4-T2-H11 (54 raw); Q4-T2-X2 (54 at about 1.6x the agent time); attempt 0's oracle as a same-run paired control | 57–59 raw selected, about 60 oracle; the units that fail in every draw (163, 168, 183) give no headroom. **Measured 2026-12-19: Q4-T2-BO3-H11, 53 raw, 53 scored; flip rule 2 gained / 3 lost against Q4-T2-H11 and Q4-T2-H11-UB64, not separated from noise; oracle (post hoc) pass@3 59, attempt 0 56** ([result](BESTOFK_SPIKE-2026-12-16.md#result-q4_t2_bo3-2026-12-19)) | 12–15 (unverified); took 14.2 |
| 2 | Gate 0: `probe_knobs.py --pad-chars 400000` on each engine, then one `passthrough` unit | DS-1214, Mia recipe v1.4.2 (e3eaf5b), Spark pair; llama.cpp v1.1.1 on the 5090 | the probe verdict; passthrough equals the control | decides whether the DeepSeek-V4.1 engine honours `thinking_budget` | <1 |
| 3 | `T2 + sched:answer_room` (#461) | DS-1214, v1.4.2, Spark pair, `--jobs 4` | the v1.4.x T2 control; DS1214-T2-H11-CACHE (62/71), and on v1.4.2 DS1214-T2-H11-CACHE-V142 (63/71, added after this report: 141 of 1,140 replies empty at the cap) | empty capped replies (123 of 1,145, 45% of agent time) fall toward 0; passes +0 to +4, inside the 4-unit spread unless it reaches +5 | ~6 |
| 4 | `T2 + sched:sandwich` (#461) | same | answer_room | within ±2 of answer_room | ~6 |
| 5 | `XH_MINI_TOOL`, `XH_MINI_TEXT` (#467; "bare": the "+ours" variants are not built) | Qwen4, RTX 5090, one stream, T2's budget (cap 8,192, thinking on, T2 turns and wall ×2, `--no-cache`) | Q4-T2-H11 (54/71); text mode also against `XH_MINI_TOOL` | tool mode about 3–10 units under 54 (mini lacks the turns notice, repeat guard, plan re-show, capped-think recovery, act nudge and edit diagnostics); within about 4 of 54 would mean the runner's assists are not what holds Qwen4's score; text vs tool within spread. **Measured 2026-12-19 (tool): Q4-XH-MINI-TOOL, 49 raw, 48 scored; flip rule 2 gained / 5 lost against Q4-T2-H11 and Q4-T2-H11-UB64, not separated from noise; 18 of 22 fails on mini's format-error stop. Text, the same day: Q4-XH-MINI-TEXT, 48 raw, 46 scored; against the tool mode 2 gained / 3 lost (within spread); flip rule 1 gained / 6 lost, not separated from noise; 21 of 23 fails on the same stop** ([HARNESS_NOTES](../HARNESS_NOTES.md#foreign-harness-reference-rows-mini-swe-agent-on-qwen4-2026-12-19)) | ~4 each |
| 6 | `XH_OPENCODE_DS1214`, `XH_OPENCODE_Q4` (#467) | OpenCode 2.3.2; DS-1214 on TensorFold, Spark pair; Qwen4 on the 5090; T2's budget | DS1214-T2-H11-CACHE (62/71); Q4-T2-H11 (54/71) | DeepSeek's binding limit is the capped think, which OpenCode does not handle (part 2 estimated 5–12 below T2); Qwen4 near the mini reading; the rows tell users which OpenCode settings come close to T2. **Measured 2026-12-20 (Qwen4): Q4-XH-OPENCODE, 52 raw, 52 scored; flip rule 1 gained / 3 lost against Q4-T2-H11 and Q4-T2-H11-UB64, not separated from noise; against the mini tool and text rows 4 / 2 and 6 / 2 (within spread); 15 of 19 fails on OpenCode's stop after three replies in a row ran to the cap. The DS-1214 arm has no row yet** ([HARNESS_NOTES](../HARNESS_NOTES.md#foreign-harness-reference-rows-mini-swe-agent-on-qwen4-2026-12-19)) | one Spark-pair slot (~6, part-2 estimate) + ~4 |
| 7 | `XH_OMP_Q4` (#467), air-gapped (macOS seal; on Linux only on a host with no network) | omp 19.7.1; Qwen4 on the 5090; T2's budget | Q4-T2-H11 (54/71) | unknown: the heavier prompt and 31 tools against the DSML healer and output fitting; report turns, prompt tokens, canary hits; reference row only. A DS-1214 omp arm is not defined in `arms.json`. **Measured 2026-12-20 (air-gapped on Linux: container `--network none`, one unix socket to the model; omp ran with bash, read, write and edit only): Q4-XH-OMP, 47 raw, 47 scored; flip rule 0 gained / 5 lost against Q4-T2-H11 and Q4-T2-H11-UB64 (p 0.031, a loss under the rule); against the mini tool, mini text and OpenCode rows 2 / 5, 4 / 5 and 1 / 6 (within spread); 800 turns against 2,148, 15.6M prompt tokens against 63.3M; 568 canary hits, all omp's 8 startup calls per unit; 23 of 24 fails on omp's length-stop recovery after capped replies** ([HARNESS_NOTES](../HARNESS_NOTES.md#foreign-harness-reference-rows-mini-swe-agent-on-qwen4-2026-12-19)) | ~4; took 2.3 |
| 8 | `Q4_T2 + sched:answer_room` (#461) | Qwen4, llama.cpp v1.1.1, RTX 5090 | the `Q4_T2` rerun control; `Q4J_rb` | level (±2): Qwen4's fails end on turns (14 of 17) and only 9.8% of those turns are empty capped replies; tests that the budget costs nothing | ~4 |
| 9 | Frontend token count (#464; not an eval arm, no board row) | DS-1017 on the Sparks and Qwen4 on the 5090, one client | OpenCode in the same run | prompt tokens per turn track the tool-schema count (Goose 36, Qwen Code 28); spill lowers prompt tokens on log-heavy turns; no score claim | a few |
| 10 | Next era: textcall parity rows (#463 b) | DS-1214 on v1.4.2 at T2; Qwen4-Strata at T2 | the v1.4.x T2 control; Q4ST-T2-H11 | cut-call messages sent where the engine hid the call (about 11 and 44 per arm); passes inside the spread | ~6 Spark + ~6 5090 |
| 11 | Next era: `T2_stall` (#463 a), after a read-only replay of Q4-T2-H11 and Q4-T2-X2 transcripts on the rig | Qwen4 T2, then Hy4 T2 | the `Q4_T2` control; HY4-T2-H11 | fewer turns in loops; passes 0 to +2 (Qwen4 did not convert extra turns: Q4-T2-X2 = Q4-T2-H11) | ~4 + ~6 |
| 12 | Optional: `Q4_T2_batch` (turn-hint pack, #463 e), if Max allows the `packs_flag` switch | Qwen4 T2 | `Q4_T2` | fewer turns per unit, passes inside the spread; it passes if it costs nothing. **Measured 2026-12-19 as `Q4_T2_turnhint`: Q4-T2-TURNHINT-H11, 50 raw, 50 scored; flip rule 3 gained / 5 lost against Q4-T2-H11 and Q4-T2-H11-UB64, not separated from noise; turns per unit not fewer (2,099 against 1,926 and 2,148)** | ~4; took 5.1 |
| 13 | Conditional: `T2_w8_bo2` | DS-1214, Spark pair, k=2 | DS-1214 `T2_w8` | only if item 1 reads at least +4 raw | about 50 (unverified) |
| 14 | Conditional: cross-platform prewalk (DS-1214 plans, Qwen4 implements) through the relay | both platforms | Q4-T2-H11 (54); DS1214 T2 (62) | speculative; a composite row, never ranked; watch the sealed-path rule and KV contention | not estimated |

## 9. Decisions for Max

1. **Queue `Q4_T2_bo3`** on the 5090 after the current Qwen4 wave? It is a
   compute-scaled row (`budget_of: Q4-T2`, `k: 3`), listed, never ranked.
   *Outcome: ran 2026-12-19, Q4-T2-BO3-H11, 53 raw (section 8, item 1).*
2. **Run Gate 0** on both engines, and if DS-1214's engine honours the budget,
   queue `T2 + sched:answer_room` on recipe v1.4.2? The row records the proxy
   as a harness change. *Outcome: Gate 0 ran 2026-12-17 on v1.4.2,
   HONOURED (HARNESS_NOTES, "Thinking budget per request"); the budget arms
   never ran (stopped 2026-12-20) and need Gate 0 again on the serving
   recipe, now v1.6.1.*
3. **Foreign-harness reference rows (#467):** when to queue the five arms of
   `evals/xharness/arms.json` (four Qwen4 arms at about 4 h each on the 5090,
   one DS-1214 OpenCode arm on the Spark pair)? And should relay-counted
   compaction and sub-agent turns stand? They make these rows stricter than
   the runner. *Outcome: the four Qwen4 arms ran 2026-12-19 and 2026-12-20
   (section 8, items 5 to 7); the DS-1214 OpenCode arm has no row; omp ran
   on DeepSeek-V4.1-Flash-1214-DERISKED instead (status line, section 2).*
4. **Next era:** take the textcall recovery (#463 b) into the next era roll as
   a correctness fix with a parity row, and the stall detector (#463 a) as a
   tier-2/3 arm after the rig replay? *Outcome: open; #463 is unmerged and
   tracked in `docs/TODO.md` for the era roll.*
5. **Turn hint:** allow the small non-era `run_eval.packs_flag` switch so the
   hint can ship as a pack (it moves `pack1-<sha8>`, not the era)?
   *Outcome: shipped through PR #469; measured 2026-12-19 as
   Q4-T2-TURNHINT-H11, 50 raw (section 8, item 12).*
6. **Frontends:** add Goose as a beast-den `cli` recipe; keep Qwen Code as a
   documented second; keep omp out of daily use. *Outcome: open; the
   launchers are in unmerged #464, so main has no Goose recipe.*
7. **MCP spill:** turn on `OPENBEAST_MCP_SPILL` for daily sessions after the
   token count (item 9 of section 8)? *Outcome: open, and it depends on
   unmerged code: the spill exists only in #464 (`spike/frontends`).*
8. **The Hugging Face token** that one omp probe presented (section 10):
   rotate it? It was refused (403); rotation is optional.

## 10. Risks

- **The omp credential incident.** During the frontends spike, one unsandboxed
  omp probe run without `--model` sent its two-word prompt ("mcp list") to
  Hugging Face Inference Providers using the shell's `HF_TOKEN`, and got a 403.
  The prompt was the probe's two words, not task or repo content. omp picks up provider credentials from the
  environment. Fix in the unmerged spike #464 (branch `spike/frontends`):
  `scripts/frontends/frontend.sh` starts every frontend under `env -i` plus
  an allowlist (`OB_FRONTEND_KEEP_ENV=1` opts out), a test pins it, and omp
  additionally runs behind a closed loopback proxy by default (`--airgap`).
  **Not on main (2026-12-25):** main has no frontend launcher, so nothing on
  main scrubs the environment of an outside frontend; never start one from a
  shell that holds `HF_TOKEN` or provider keys. The eval path is covered on
  main: `evals/xharness/drive.py` passes only its `ENV_KEEP` allowlist.
- **omp churn.** Releases every 1 to 2 days; the frontend pins and the findings
  are specific to 19.7.0 (frontends spike), 19.7.1 (foreign-harness spike) and
  the v19.7.1 source. Its headless MCP
  failure is not root-caused.
- **Foreign-harness containment (#467).** The canary cannot see DNS lookups
  (macOS resolves outside the seal) or a client that ignores proxy variables;
  the seal still blocks the connection itself. On Linux there is no seal, so
  omp runs there only on a host with no network. The integrity-scan bridge for
  relay transcripts is still owed, and the turn limit, wall kill and leftover
  sweep are tested at the relay level only, not through each real harness.
- **Foreign rows change about ten variables at once** (prompt, tools, loop,
  compaction, edit format). They are reference rows, never arms, and must not
  be read as a ranking of harnesses.
- **Best-of-k cost and side effects.** k triples agent wall; one unit's
  attempts run back to back (fixed fixture paths). Selection replays checks
  outside the unit's wall; `/tmp` state outside the fixture roots is not
  restored; snapshots need pruning. `campaign.py` does not track these arms.
  The replay mixes harness9 and harness11 draws.
- **Proxy coupling.** The schedule reads the runner's nudge wording; a fixture
  test fails on a rewording. Fitting uses a character estimate, not the
  tokenizer. If the DeepSeek-V4.1 engine lacks budget support, the fallback
  keeps an arm alive but such an arm measures nothing. A cut think can hurt
  the hardest units.
- **Next-era helpers.** No validator was replayed, so every conversion is a
  reading. The withheld-call rule is a text heuristic tuned on DeepSeek's
  phrasing; re-score it on the first v1.4.2 row (v1.4.2 may expose
  `complete_tool_calls`, a direct signal). Stall messages are untested on a
  model, and a wrong stop can cost a converging unit (the early-fire rates in
  7.3). Transcripts keep 2,000 chars per result. The Qwen4 GGUF transcripts
  that motivated (a) and (d) are on the rig and not in this replay.
- **Spill.** grep over the workspace can match old spill files; the exclude
  list lives in the era-locked `tools.py`, so this is documented, not changed.
- **Aider** is pinned by version only, not by hash.
- **Nothing was run against a real model.** Every spike shows plumbing and
  replays; how any model does is for section 8.
- **Privacy and offline rules.** Every frontend and foreign run must keep the
  loopback-only seal and the scrubbed environment; Qwen Code's usage
  statistics and OpenCode's models fetch default on.

## 11. Sources

**Research notes (not committed; summarized here).**

- Part 1, omp and the guide: omp cloned at `e79d8af5` (tag v19.7.1), read only;
  install script read and not run.
- Part 2, the landscape: about thirty harnesses, frameworks and scaffolds,
  fetched 2026-12-16 with per-fact URLs.

**Spike PRs.** Status 2026-12-25: #461, #462 and #467 are merged; the turn
hint landed through PR #469; #463 and #464 are still open and **not on
main**.

- #461 `spike/budget-schedule`: `evals/proxies/`, `tests/test_budget_schedule.py`,
  `docs/reports/BUDGET_SCHEDULE_SPIKE-2026-12-16.md`.
- #462 `spike/bestofk`: `evals/xharness/bestofk*.py`, `tests/test_bestofk*.py`,
  `docs/reports/BESTOFK_SPIKE-2026-12-16.md`.
- #463 `spike/next-era-helpers` (open, not on main): `agents/harness_next/`,
  `evals/audit/next_era_replay.py`, `tests/test_harness_next.py`,
  `docs/reports/NEXT_ERA_HELPERS-2026-12-17.md`.
- #464 `spike/frontends` (open, not on main): `scripts/frontends/`, `agents/mcp_server.py` (spill),
  `tests/test_frontends.py`, `tests/test_mcp_spill.py`, `docs/FRONTENDS.md`.
- #467 `spike/foreign-harness`: `evals/xharness/` (`relay.py`, `drive.py`,
  `seal.py`, `canary.py`, `adapters/` for mini, OpenCode and omp, `arms.json`,
  `pins.json`, `README.md`), `tests/fakes/scripted_engine.py`,
  `tests/test_xharness.py`.

**Repo documents.**

- [`HARNESS_NOTES.md`](../HARNESS_NOTES.md): the harness11 ledger, the
  correction that the cut-call rule is blind on TensorFold, the failure audits,
  the looser-harness arms and the cross-tier ledger.
- [`HARNESS_LOOSENESS-2026-12-16.md`](HARNESS_LOOSENESS-2026-12-16.md): where
  T2's limits bind on DS-1214 and Qwen4 (empty capped replies 45–48% of agent
  time; act-nudge success about 30%).
- [`HARNESS_ABLATION_STUDY-2026-12-11.md`](HARNESS_ABLATION_STUDY-2026-12-11.md):
  §4.5 planning lines, §6 verify-done, §7 the loop core and the cross-tier
  view.
- [`reviews/HARNESS_PRIOR_ART-2026-11-16.md`](../reviews/HARNESS_PRIOR_ART-2026-11-16.md)
  and [`reviews/DEEPSEEK_HARNESS-2026-10-09.md`](../reviews/DEEPSEEK_HARNESS-2026-10-09.md):
  earlier harness reviews.

**Outside sources.**

- omp: https://omp.sh/ (docs: headless, custom-models, context, approvals,
  privacy, subagents); repository `can1357/oh-my-pi`.
- Maarten Grootendorst, "A Visual Guide to Agent Harnesses":
  https://newsletter.maartengrootendorst.com/p/a-visual-guide-to-agent-harnesses
  (read 2026-12-16).
- mini-swe-agent: https://mini-swe-agent.com/ ; SWE-bench leaderboards data:
  https://github.com/SWE-bench/swe-bench.github.io
- OpenCode: https://opencode.ai/docs/ ; Goose: https://goose-docs.ai/ ;
  Qwen Code: https://qwenlm.github.io/qwen-code-docs/
- OpenHands StuckDetector: https://docs.openhands.dev/sdk/guides/agent-stuck-detector
- Papers: ReAct (arXiv 2210.03629), CodeAct (2402.01030), SWE-Search
  (2410.20285), GEPA (2507.19457), Self-Harness (2606.09498), scaffold
  variance (2611.41619), leaderboard hygiene (2612.00693).
