# OpenBeast documentation

[Quick start](../README.md) · [Full handbook](../HANDBOOK.md) · [What changed in v2.2.0](RELEASE_NOTES_v2.2.0.md) · [Commands](COMMANDS.md)

## Start here

| Your goal | First step | Next step |
| --- | --- | --- |
| Try a model on a laptop | [Connect a client](BEAST_SLOT.md#client-side-any-maclinux-device) | [Oh My Pi](OMP.md) or [OpenCode](INSTALL.md#opencode-terminal-coding-agent) |
| Host your first model | [Check the hardware](../HANDBOOK.md#requirements) | [Install](INSTALL.md) and [verify](INSTALL.md#6-verify) |
| Run NVIDIA DGX Sparks | [Set up a pair](SPARK_HYDRA.md#quickstart) or [serve on four](MIA4.md) | [Choose a profile](SPARK_PROFILES.md) and [monitor it](BEAST_WATCH.md) |
| Delegate coding work | [Understand the broker](BEAST_OPERATOR_V2.md) | [Use Codex](BEAST_OPERATOR_V2.md#daily-use-with-codex) and [review results](BEAST_OPERATOR_V2.md#run-and-supervise) |
| Review evaluator compatibility | [macOS runtime](reports/V5_GEMM_DARWIN_2027-01-02.md) | [Linux Rust imports](reports/V5_GEMM_LINUX_RUST_2027-01-02.md) |
| Audit benchmark changes | [Regrades](reports/V5_REGRADES_2027-01-02.md) | [Method checks](reports/V5_METHOD_REVIEW_2027-01-02.md) and [legacy coverage](reports/LEGACY_BOARD_AUDIT_2027-01-02.md) |
| Choose a model | [Compare measured results](RESULTS.md) | [Find weights](MODELS.md) and [check engine support](ENGINES.md) |
| Maintain a machine | [Check status](COMMANDS.md) | [Upgrade](UPDATING.md) or [troubleshoot](INSTALL.md#troubleshooting) |
| Work offline | [Prepare while connected](#before-going-offline-a-prerequisite) | [Understand offline behavior](BEAST_ISLAND.md) |
| Contribute | [Read the architecture](ARCHITECTURE.md) | [Run tests and submit a change](../CONTRIBUTING.md) · [Agent instructions](../AGENTS.md) |

**Browse by topic** · [Operations](#operating) · [Development](#developing) · [Feature guides](#the-beast-family-one-page-per-feature) · [Models and evals](#models-and-evals) · [Design records](#plans-and-design-records) · [Releases and reviews](#releases-and-reviews)

<details>
<summary>More tasks and specialist guides</summary>

| If you want to… | Read |
|---|---|
| know what OpenBeast is and install it on a GPU box | [`../README.md`](../README.md), then [INSTALL.md](INSTALL.md) |
| find the command for a job, on any machine | [COMMANDS.md](COMMANDS.md) |
| understand how the pieces connect | [ARCHITECTURE.md](ARCHITECTURE.md) |
| operate the two DGX Sparks (spark-hydra) | [SPARK_HYDRA.md](SPARK_HYDRA.md) (runbook), [OPENBEAST-SERVING.md](OPENBEAST-SERVING.md) (one-page serving note, also kept in `~/Documents` on the Sparks) |
| check or change four-node serving capacity | [Spark profiles](SPARK_PROFILES.md) · [agent guide](SPARK_PROFILE_AGENT.md) |
| serve DeepSeek 1214 FP8 on four Sparks and tile detailed images | [MIA4.md](MIA4.md) |
| develop OpenBeast with the local model, network off | [SELF_DEVELOPMENT.md](SELF_DEVELOPMENT.md) |
| know what works when the internet is gone | [BEAST_ISLAND.md](BEAST_ISLAND.md) ("On the Spark pair"), [SPARK_HYDRA.md §H](SPARK_HYDRA.md#h-fully-offline-operation) |
| delegate independent work to local inference streams | [beast-operator v2](BEAST_OPERATOR_V2.md) · [v1 text client](BEAST_OPERATOR.md) |
| check GPU health, a slow response or a four-Spark link from a phone | [beast-watch](BEAST_WATCH.md), [ring configuration](../extensions/dashboard/RING.md) |
| use a rig from a laptop | [Oh My Pi](OMP.md), [OpenCode](INSTALL.md#opencode-terminal-coding-agent), [BEAST_SLOT.md](BEAST_SLOT.md), [SPARK_HYDRA.md §F](SPARK_HYDRA.md#f-the-mac-client) |
| keep a terminal or an agent conversation going across devices (off by default) | [BEAST_DEN.md](BEAST_DEN.md), [BEAST_CHAT.md, Continue](BEAST_CHAT.md#continue-a-finished-agent); on herdr: [HERDR_BACKEND.md](HERDR_BACKEND.md) |
| let an agent drive a desktop, browser and terminal on an isolated VM, on our models | [BEAST_NOCA.md](BEAST_NOCA.md) (NVIDIA NOCA through beast-gate: `openbeast-client noca`) |
| change how much the model may think or write in one reply | [LIMITS.md](LIMITS.md) |
| contribute: tests, lint, PRs while CI is off | [`../CONTRIBUTING.md`](../CONTRIBUTING.md), [SELF_DEVELOPMENT.md §3](SELF_DEVELOPMENT.md#3-tests-which-to-run-for-which-change) |

</details>

**Current or historical.** Pages marked *plan* are design records: they say
why something was built, and parts of them describe states that no longer
hold. Where a plan and its operating doc disagree, the operating doc is
current. Anything in [`archive/`](archive/) is historical, including
[`archive/TODO-2026-05-to-10.md`](archive/TODO-2026-05-to-10.md), the older half of
TODO.md: do not cite it as current. Dated "Live
deployment" or "State on" lines at the top of a page say when it was last
checked against the machines.

## Before going offline (a prerequisite)

The offline reading order below works only if the Sparks were brought up to
date **while GitHub was still reachable**. Neither live checkout updates
itself, and both were behind `main` on 2026-11-18 (check on each Spark with
`git -C ~/openbeast fetch origin && git -C ~/openbeast log --oneline HEAD..origin/main | wc -l`).
The steps, with the exact commands, are
[SELF_DEVELOPMENT.md §0](SELF_DEVELOPMENT.md#0-before-going-offline-bring-both-sparks-to-main):

1. On spark-1 and spark-2: set aside the local copies in `~/openbeast` (a
   patch of the modified files, the untracked ones moved), then
   `git pull --ff-only`. A plain pull refuses while they are there.
2. On spark-1: install the Spark tools from the updated checkout with
   `~/openbeast/scripts/backends/spark-beast.sh install`. It copies
   `beast-spark` to `~/.local/bin`, `spark-deepseek-pack.sh` and
   `spark-deepseek-prepare-local.sh` to `~/openbeast-recipes/deepseek-prep/`,
   and adds the seven `beast*` aliases to `~/.bashrc` once.
   `beast-spark dsd|ds|glm` (aliases `beastdsd` / `beastds` / `beastglm`) is
   the only supported switch between the pair's selectable models:
   DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), the
   default since 2026-12-20 (its recipe `dsv41-1214d`), DeepSeek-V4.1-Flash-1017
   (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback, and GLM-5.3-Flash, the
   alternative. `beast-spark hy4` (`beasthy4`) serves Hy4-flash for a while
   without selecting it. `beast-spark status` shows which one is selected.
3. On spark-1: create the git hub
   ([SELF_DEVELOPMENT.md §11.2](SELF_DEVELOPMENT.md#112-one-time-setup)).

## A local model on the Sparks, with no internet: the reading order

<details>
<summary>Read the offline development sequence and model-specific notes</summary>

1. [`../AGENTS.md`](../AGENTS.md): conventions, the skills, the tool surface.
2. [SELF_DEVELOPMENT.md](SELF_DEVELOPMENT.md): the clone, the client, the
   tests per file area, the era rule, git discipline, safety, worked
   sessions, and §11, the offline git loop through the hub on spark-1.
3. [COMMANDS.md](COMMANDS.md): the exact commands, per machine.
4. [ARCHITECTURE.md](ARCHITECTURE.md) §3: which machine runs what.
5. The component's own page from the tables below, and the script's `--help`.
6. When something is broken: [SPARK_HYDRA.md §G8](SPARK_HYDRA.md#g8-when-x-fails-troubleshooting),
   then [COMMANDS.md §14](COMMANDS.md#14-emergency-recovery).

Every document in this list is in the repository. Not everything they tell
you to run is: some of it lives only on the Sparks' disks, and is not
recreated by a clone.

| Only on spark-1 (not in the repository) | What |
|---|---|
| `~/openbeast-recipes/deepseek-prep/activate-stock.sh` | Activates the selected DeepSeek pack (canary, conformance, `openbeast.conf`, unit selection); `beast-spark ds` calls it |
| `~/openbeast-recipes/deepseek-prep/rollback/restore-glm.sh` (with `openbeast.conf.glm`, `glm-config.sha256`) | Back to GLM; `beast-spark glm` calls it |
| `~/openbeast-recipes/deepseek-prep/verify-chat.py` | The DeepSeek chat check |
| `~/openbeast-recipes/dsv41-1214d-mia/` (with its untracked `scripts/local.sh`) | The default's recipe: a clone of Mia's 1214 recipe at v1.6.1 and our overrides ([SPARK_HYDRA.md](SPARK_HYDRA.md#the-default-deepseek-v41-flash-1214-derisked)) |
| `~/.config/systemd/user/beast-recipe-dsv41-1214d.service`, its link in `default.target.wants/` | The default's unit (written by `beast-recipe adopt`; the link is the boot selection) |
| `~/.config/openbeast/recipes.d/dsv41-1214d.env`, `~/.config/openbeast/dsv41-1214d-serve.env` | The default's registry entry (served id, backend, slots) and its sampling flags |
| `~/.config/systemd/user/deepseek-v41-inference.service` | The DeepSeek-V4.1-Flash-1017 unit file (the rollback; GLM's `spark-hydra-inference.service` has a template in `scripts/backends/`) |
| `~/openbeast-recipes/deepseek-prep/runtime/`, `~/openbeast-recipes/glm53/` | The recipe runtimes, including `runtime/tools/bench.py` |
| `~/openbeast/openbeast.conf` | spark-1's command-center settings (`INFERENCE_MODEL`, `INFERENCE_THINKING`, `AGENT_PROFILE`, keys); the repository has only `openbeast.conf.example` |
| weights, rank caches, `~/.config/openbeast/` keys | [SPARK_HYDRA.md §0](SPARK_HYDRA.md#0-the-pair-at-a-glance) lists each with its path |

Their recovery path is a backup:
[SPARK_BACKUP_RESTORE.md](SPARK_BACKUP_RESTORE.md) (what one Spark holds,
backing it up, restoring it after an OS reinstall).

</details>

## Operating

| Doc | What's in it |
|---|---|
| [SPARK_HYDRA.md](SPARK_HYDRA.md) | The DGX Spark pair: the DeepSeek deployment and its packs, a quickstart, bare boxes to a serving pair, the command center, the Mac client, day-2 operations, troubleshooting, fully offline operation |
| [OPENBEAST-SERVING.md](OPENBEAST-SERVING.md) | Short serving note for the pair: check, start, stop, switch models and packs |
| [WEIGHTS_DOWNLOAD.md](WEIGHTS_DOWNLOAD.md) | Downloading any model from a Hugging Face URL, on any machine: `scripts/weights-download.sh URL [DEST]`, default `~/Documents/weights/ORG/REPO`, verified and resumable |
| [EXL3_PLAYBOOK.md](EXL3_PLAYBOOK.md) | Hosting another EXL3 model on the pair, offline: which cases are drag and drop (a DeepSeek pack), which are by hand, which need engine work |
| [BEAST_RECIPE.md](BEAST_RECIPE.md) | beast-recipe: any Hugging Face model + a Spark count to a verdict (SERVABLE-NOW / WITH-WORK / NEEDS-MORE-HARDWARE / BLOCKED), the fit, the engine, the gaps with effort, the recipe, and the apply steps (`scripts/beast-recipe.sh init / plan / engine / stage / up / down / check / adopt / rollback / list / show`); the engine and family matrix |
| [SPARK_BACKUP_RESTORE.md](SPARK_BACKUP_RESTORE.md) | Backing up the Spark pair and restoring it fully offline: the golden DGX OS image, per-node identity, the overlay, the offline rank-file rebuild, the LUKS key policy |
| [COMMANDS.md](COMMANDS.md) | Commands cheat sheet, grouped by machine and task |
| [INSTALL.md](INSTALL.md) | Installing the rig, per-model downloads, the air-gap path, troubleshooting |
| [UPDATING.md](UPDATING.md) | Updating every pulled-in component (`update.sh`; a maintainer tool, not the Spark update) |
| [ENGINES.md](ENGINES.md) | llama.cpp, Basalt, vLLM, TensorFold, Maya through `scripts/engine.sh`: install, pin, swap, roll back, offline |
| [WEIGHT_STREAMING.md](WEIGHT_STREAMING.md) | The 5090 rig: MoE experts streamed from RAM, big mode, the engine gate |
| [HARDWARE_PROFILES.md](HARDWARE_PROFILES.md) | GPU detection and per-tier configs |
| [REMOTE_ACCESS_PLAN.md](REMOTE_ACCESS_PLAN.md) | Tailscale: design, VPN coexistence, verification |
| [TAILSCALE_OFFLINE.md](TAILSCALE_OFFLINE.md) | Pointer to the Tailscale field guide (`skills/tailscale/references/guide.md`): reaching the gate when the tailnet or WAN is down |
| [PYTHON_OFFLINE.md](PYTHON_OFFLINE.md) | Python packages on a Spark: venvs, wheelhouses, offline installs |
| [EGRESS_PRIVACY.md](EGRESS_PRIVACY.md) | Outbound traffic through a Tailscale exit node |
| [SANDBOXING.md](SANDBOXING.md) | The optional kernel sandbox for the bash tool |
| [LLAMACPP_WATCH.md](LLAMACPP_WATCH.md) | Upstream llama.cpp changes to plan for |
| [RUNBOOK-2026-09-08.md](RUNBOOK-2026-09-08.md) | A dated runbook from the v4 sweep (historical) |

## Developing

| Doc | What's in it |
|---|---|
| [SELF_DEVELOPMENT.md](SELF_DEVELOPMENT.md) | The local model developing OpenBeast: clients, offline tools, test map, era rule, git, safety, worked examples, the v5 suite offline, the offline git hub |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Trust model, service map, the deployed machines, project layout |
| [TOOLS.md](TOOLS.md) | Every tool a model can call: inventory, provenance, hardening, RBAC |
| [BRAND.md](BRAND.md) | The look every served page shares: the kit in `agents/brand/` (tokens, mark, glyph, Geist), the pages that embed it, `scripts/brand-sync.py`, the rule for a new page |
| [REFERENCE.md](REFERENCE.md) | Config keys, VRAM tables, per-variant details |
| [HARNESS_NOTES.md](HARNESS_NOTES.md) | Ideas for the agent harness, and what was measured |
| [TODO.md](TODO.md) | Open work, owed items and recent closures; the 2026-05 to 2026-10 history is archived in [archive/TODO-2026-05-to-10.md](archive/TODO-2026-05-to-10.md) |

## The beast family (one page per feature)

| Doc | Feature |
|---|---|
| [TUTORIALS.md](TUTORIALS.md) | One walkthrough per feature |
| [FEATURES.md](FEATURES.md) | Capability breakdown through v1.5 |
| [BEAST_OPERATOR_V2.md](BEAST_OPERATOR_V2.md) | Current experimental broker, permissions, helpers, local tools and the worker console |
| [BEAST_OPERATOR_V2_PLAN.md](BEAST_OPERATOR_V2_PLAN.md) | Design record for the shared broker, nested workers, private mode, controller inbox and isolated Mac builds |
| [BEAST_OPERATOR.md](BEAST_OPERATOR.md) | Legacy standalone v1 client, stream admission, scoped task briefs, cancellation and review |
| [BEAST_WATCH.md](BEAST_WATCH.md) | beast-watch operator guide, mobile access, ring checks, model inventory and private telemetry chat |
| [BEAST_HUB.md](BEAST_HUB.md) | Read-only fleet controller, local incident history and migration |
| [BEAST_SLOT.md](BEAST_SLOT.md) | Client mode, `/api/slot`, beast-gate, device enrollment |
| [LIMITS.md](LIMITS.md) | Reply and reasoning limits: which one applies, `scripts/limits.sh` on the rig and `openbeast-client output-limit` on a client, live, no restart |
| [BEAST_CHAT.md](BEAST_CHAT.md) | beast-chat: the session console, and Continue (a follow-up turn for a finished agent) |
| [BEAST_DEN.md](BEAST_DEN.md) | beast-den (off by default; every milestone M0–M7 and owner decision D1–D11 built off the hosts, deployed nowhere): persistent terminals held by tmux (or, optionally, herdr-core), served inside beast-chat; Continue and its `gate` target; the trust statement, modes O and S, device classes, the device and offline matrices, push, the client CLI (`openbeast-client chat` / `den`), the memory budget and M4's shedder, scopes and drains, the eval interlock, the security bar before a Spark, the owner decisions and what each still owes, drills |
| [HERDR_BACKEND.md](HERDR_BACKEND.md) | beast-den on herdr-core: the optional holder (`DEN_BACKEND=herdr`), the pin, offline install, switching back |
| [BEAST_DEN_MODE_S.md](BEAST_DEN_MODE_S.md) | beast-den mode S (optional): isolated accounts, the root installer, the nftables, sudo and systemd fences, drills |
| [BEAST_DEN_OPENCODE.md](BEAST_DEN_OPENCODE.md) | beast-den M5: OpenCode's own service behind the den gate, its proxy and status; D7, den push to iOS |
| [BEAST_DEN_DEPS.md](BEAST_DEN_DEPS.md) | beast-den's host software (tmux, xterm.js) installed offline from the ark |
| [TAILNET_POLICY.md](TAILNET_POLICY.md) | The Tailscale policy OpenBeast expects: the template, the offline checker, doctor's rows |
| [BEAST_ARTIFACT.md](BEAST_ARTIFACT.md) | beast-artifact: published pages |
| [BEAST_HYDRA.md](BEAST_HYDRA.md) | beast-hydra: routing inference across engines |
| [BEAST_INSTINCT.md](BEAST_INSTINCT.md) | beast-instinct: calibrated routing decisions |
| [BEAST_ISLAND.md](BEAST_ISLAND.md) | beast-island: runtime offline mode |
| [BEAST_DOCS.md](BEAST_DOCS.md) | beast-docs: platform docs mirrored offline |
| [BEAST_APPS.md](BEAST_APPS.md) | beast-apps: external apps through MCP servers |
| [LSP_BRIDGE.md](LSP_BRIDGE.md) | openbeast-lsp: language servers for OpenCode 2.x (which runs none) through a pinned, read-only Serena MCP server: `scripts/lsp-bridge.sh`, the `openbeast-lsp` entry the client sync writes, servers per language |
| [BEAST_NOCA.md](BEAST_NOCA.md) | beast-noca: NVIDIA NOCA (computer-use agent) run from the Mac, its model router pointed at beast-gate with its own device key; `scripts/noca.sh` / `openbeast-client noca`; the vision requirement, security boundaries, pins, offline plan |
| [Oh My Pi](OMP.md) | Connect an interactive OMP terminal to an enrolled rig and review local tool requests |
| [beast-refresh](BEAST_REFRESH.md) | Schedule nightly observation on a Mac or Linux host and inspect changes without installing updates |
| [BEAST_ARK.md](BEAST_ARK.md) | beast-ark: pinned open-source software on a drive |
| [BEAST_DIFFUSION.md](BEAST_DIFFUSION.md) | beast-diffusion (experiment): one service on the 5090, in place of the LLM. Clips with sound, pictures and picture edits, an enhancement pass kept beside the original, a prompt catalog, metrics, settings, the API |
| [BEAST_DIFFUSION_RUNBOOK.md](BEAST_DIFFUSION_RUNBOOK.md) | Operating beast-diffusion on the 5090 rig as we run it: cold start from a powered-off machine with the expected output of each step, the checks, stopping and powering down, updating the copy the rig runs, the memory rule, troubleshooting, a rebuild from nothing |
| [LANG_AWARENESS_PLAN.md](LANG_AWARENESS_PLAN.md) | beast-assist: push-diagnostics and awareness packs (*plan* with results) |
| [BEAST_LANG_PLAN.md](BEAST_LANG_PLAN.md) | beast-lang: the offline language library (*plan* with status) |
| [BEAST_CAMPAIGN_PLAN.md](BEAST_CAMPAIGN_PLAN.md) | beast-campaign: the GPU lease and the eval era (*plan*) |

## Models and evals

**Delegation experiments** measure scheduling and workflow costs separately from model capability.
Read the [first worker trials](reports/OPERATOR-2026-12-29.md), the
[matched comparisons](reports/OPERATOR-2026-12-30.md) or the [run data](reports/OPERATOR-2026-12-30.csv).
The [four-Spark scheduling check](reports/OPERATOR-READINESS-2026-12-30.md) covers two more paired seeds.

| Doc | What's in it |
|---|---|
| [MODELS.md](MODELS.md) | The model lineup with measured VRAM, context and speed |
| [RESULTS.md](RESULTS.md) | Eval leaderboards (v5, v4, v3.5) |
| [MODEL_CAMPAIGN.md](MODEL_CAMPAIGN.md) | A new model on the Sparks or the RTX 5090 rig (the Inkling and Qwen3.8 arms), from onboarding to the final report |
| [reports/README.md](reports/README.md) | The dated-report convention: hand-written figures stay as written, a dated banner says what changed since, the generated `v5-report` blocks are live and checked by `evals/v5_report.py --check`, and a frozen copy goes to a scratch path |
| [`../evals/README.md`](../evals/README.md) | The eval suite: schema, scoring, CLI, the v5 suite |
| [`../evals/audit/README.md`](../evals/audit/README.md) | The failure audit and integrity scan (sealed tree: what a measured agent must not read). Its `reviews/INDEX.md` maps each board row to its sealed reviews, and `NEXT_ERA.md` is the sealed ledger of task, validator and harness changes for the next era roll |
| [RESEARCH_FINDINGS.md](RESEARCH_FINDINGS.md) | MTP, profiling, model comparisons |
| [EVAL_FAST_SUITE_PROPOSAL.md](EVAL_FAST_SUITE_PROPOSAL.md) | The v4 fast suite (*plan*, built) |

<details>
<summary>Browse dated experiments, model comparisons and audit reports</summary>

| Report | What it measured |
| --- | --- |
| [reports/HARNESS_ABLATION_STUDY-2026-12-11.md](reports/HARNESS_ABLATION_STUDY-2026-12-11.md) | The harness ablation study: every arm on the v5 board read as one study. What helps every model, what did not separate from run-to-run spread, the settings that differ between slowly served and fast models, graded claims, threats to validity and the experiments still needed; draft 0.8 (2026-12-17) reads the newest rows by axis (reply cap, wall, act nudge, loose bundles, serving recipe, weights), notes the efficiency metric's redefinition and lists what is queued next |
| [reports/HARNESS_LANDSCAPE-2026-12-17.md](reports/HARNESS_LANDSCAPE-2026-12-17.md) | Outside agent harnesses (omp.sh, the Grootendorst guide, about thirty others): keep the runner as the yardstick; what plugs in today, the five spikes (#461, #462, #467 merged; #463, #464 open, not on main), the hardware plan and the decisions for Max |
| [reports/METRICS_AUDIT-2026-12-18.md](reports/METRICS_AUDIT-2026-12-18.md) | The metrics audit of 2026-12-18: every v5 model, one family at a time, checked against the board in the repo docs and on openbeast.ai; what was wrong, where, and the fix (repo PR #482 and its website PR), plus what was left and why |
| [reports/V5_DEEPSEEK_CAMPAIGN-2026-11-20.md](reports/V5_DEEPSEEK_CAMPAIGN-2026-11-20.md) | The v5 campaign of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), final: ten arms T to UPA_8k, T2 stayed #1 until 2026-12-11 and stays the shipped default; the cap trade-off, integrity (tables from `evals/v5_report.py`) |
| [reports/V5_HY4_FLASH-2026-11-22.md](reports/V5_HY4_FLASH-2026-11-22.md) | Hy4-flash (NVFP4) on the Spark pair, final: H_T2 60/71 and the H_C ablation 55/71 |
| [reports/V5_GLM_UP-2026-11-23.md](reports/V5_GLM_UP-2026-11-23.md) | The GLM UP control: the arm UP of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) run on GLM-5.3-Flash, 56/71 (GLM's best row until the T2 row of 2026-12-08, in its addendum); +2 paired over GLM-C across eras, 6 behind DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) under UP on the same harness; then the budget rows T2_w8 (57/71) and T2_x2 (58/71 raw) |
| [reports/V5_QWEN38_RTX5090-2026-11-22.md](reports/V5_QWEN38_RTX5090-2026-11-22.md) | Qwen3.8 27B Uncensored MTP on the RTX 5090: arm Q_T2 (T2 at one stream) 51/71 scored (52 until the 2026-11-25 integrity rescan), the model's board row; the L0 baseline 39/71 scored; the profile's L1/L2 diagnostics (complete, not board rows); the harness11 row (52/71 raw) and the budget row Q_T2_x2 (58/71 raw) |
| [reports/V5_DEEPSEEK_T2_HARNESS11-2026-12-06.md](reports/V5_DEEPSEEK_T2_HARNESS11-2026-12-06.md) | Arm T2 on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), harness11: DS-T2-H11 61/71 against DS-T2's 65/71 on harness9; then the seed repeat (63/71), the budget rows T2_x2 (66/71) and T2_w8 (65/71), the harness9-tree rerun (62/71) and the forced-act arm T2_fa (64/71, the ranked row from 2026-12-11 to 2026-12-18, a one-model reading since) |
| [reports/V5_HY4_T2_HARNESS11-2026-12-07.md](reports/V5_HY4_T2_HARNESS11-2026-12-07.md) | Hy4-flash's arm H_T2 on harness11: HY4-T2-H11 55/71 against HY4-T2's 60/71 on harness9; then the budget rows H_T2_w8 (60/71) and H_T2_x2 (61/71) |
| [reports/V5_QWEN4_RTX5090-2026-12-06.md](reports/V5_QWEN4_RTX5090-2026-12-06.md) | Qwen4-35B-A3B on the RTX 5090: the engine bake-off, arm Q4_T2 (Q4-T2, 53/71 scored, 54 raw), the follow-up arms (seed 1, the SC117 Q5, stock Q5 and SC117 Q8 builds), the harness11 reruns and the twice-the-budget arms |
| [reports/V5_QWEN4_STRATA_RTX5090-2026-12-14.md](reports/V5_QWEN4_STRATA_RTX5090-2026-12-14.md) | The same Qwen4 on the Strata engine (SC117's Balanced pack): row Q4ST-T2-H11, 47/71 raw and 44 scored against 54 and 55 for the GGUF builds; where the units were lost, the reply-cap behaviour of the engine, which causes are ruled out and which arms would separate the rest; then the seed repeat Q4ST-T2-S1 (50/71 raw, 47 scored, 17 units changed sides) |
| [reports/DECISIONS-2026-12-14.md](reports/DECISIONS-2026-12-14.md) | Decision log for 2026-12-14: Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp at 262,144 context is the RTX 5090 default (Max; row Q4-T2-H11, 54/71, level with the previous default on the suite), Inkling 2 Mini SC117 on Basalt the rollback and speed profile; the evidence table, what it costs (290 against about 420 to 460 tok/s; a 29,560 MiB card peak against the 30 GB rule, soak waived), what changes in the repo, the rollback commands; applied on the reference rig 2026-12-14 21:10 PST, with the live card peak (29,616 MiB at `-ub 128`) |
| [reports/DECISIONS-2026-12-20.md](reports/DECISIONS-2026-12-20.md) | Decision log for 2026-12-20: DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) is the DGX Spark pair default and #1 on the v5 board (Max; row DS1214D-T2-H11-CACHE-V141, 65/71, SCORE 94.9, the same as the previous default DS-T2), DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) the rollback; served on Mia's two-Spark recipe v1.5.2 (its v5 reading, added 2026-12-21, is DS1214D-T2-H11-CACHE-V152, 65/71; v1.6.1 since 2026-12-24, [MIA_1214_RECIPE_V161](reports/MIA_1214_RECIPE_V161-2026-12-23.md), reading DS1214D-T2-H11-CACHE-V161, 64/71); the board rule that an exact tie goes to the shipped default; the rollback |
| [reports/DECISIONS-2026-12-21.md](reports/DECISIONS-2026-12-21.md) | Decision log for 2026-12-21 (Max, five answers on v5 scoring): LANG counts every multi-language task, an unsolved one at 0, so SCORE is monotonic in passes and the order moves (the shipped 5090 default Q4-T2-H11 tops the 5090 rows); confidence tiers beside the ranks; a solve-rate and reliability headline with adaptive repeats queued; ranking stays by each model's best run; one universal benchmark, no retired or harder tasks |
| [reports/BASALT_V073_UPGRADE-2026-12-15.md](reports/BASALT_V073_UPGRADE-2026-12-15.md) | Basalt v0.5.7 to v0.7.3 on the RTX 5090 with OpenBeast's #588 port: what upstream's #632 became, the probe, the validation, rollback |
| [reports/BASALT_V073_SPEED-2026-12-15.md](reports/BASALT_V073_SPEED-2026-12-15.md) | Basalt v0.5.7 against v0.7.3, same day, on all three Inkling 2 Mini packs: prefill, decode (short and to 243K tokens), the card peak at full context, conformance and #588 on the installed build |
| [reports/V5_EVAL_HOST_CALIBRATION-2026-11-23.md](reports/V5_EVAL_HOST_CALIBRATION-2026-11-23.md) | The rig's eval-host container against the Mac harness host: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) T2 rerun 60/71 vs 65/71, no host effect except the Linux-only Rust `dlsym` validator bug on `122_gemm_blocked` (diagnostics, no board row) |
| [reports/GLM_SERVING_WINDOW-2026-11-23.md](reports/GLM_SERVING_WINDOW-2026-11-23.md) | The 2026-11-23 GLM serving window on the pair: the 1104 A/B (v1.8 stays), the DFlash2 re-pin to Apache-2.0 `6cc6c481`, and D2's first native serve (native TensorFold 1.2.10, TP2) with its measured start lines; addendum: what landed since |
| [reports/STRATA_INKLING_5090-2026-11-23.md](reports/STRATA_INKLING_5090-2026-11-23.md) | Strata vs llama.cpp for Inkling 2 Mini on the RTX 5090: the pre-run security review, the pinned source build, the results (Strata 1.43x single-stream, 1.5-2x prefill), the DSpark CUDA bug, where "4,087 tok/s" comes from (a 64-request aggregate); evaluated, not adopted |
| [reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md) | Inkling 2 Mini on Basalt, RTX 5090, arm I_T2: 49/71 scored (SCORE 76.5), 6 behind Q38U-T2 paired; 4.5 h for the arm; the #588 empty capped turns and the lenient parser. §10, the ablations: seed 1 51/71 (2 flips: the noise floor), Basalt's stock pack 53/71 (SCORE 78.2, the top 5090 row at the time, level with Q38U-T2 paired), live decode and draft acceptance from the kept server logs; §10.9, I_UP8k (the UP_8k setup of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), harness10): 49/71, level with I_T2, its forced-act turns kept thinking on Basalt; T2 stays Inkling's setup; §12, the per-unit failure taxonomy of the four arms and the improved arm I_T3 (stock pack, wall-bound turns, a 16,384 cap, the #632 patch; running since 2026-11-24 16:29 PST) |
| [reports/V5_INKLING2_MINI_I_T3-2026-11-25.md](reports/V5_INKLING2_MINI_I_T3-2026-11-25.md) | Inkling 2 Mini's improved arm I_T3 (stock pack + 180 turns + a 16,384 cap + the #632 patch): 52/71 (SCORE 74.7, row INK-T3, listed), level with INK-T2-STOCK; 4 context overflows counted as fails (the runner does not compact on Basalt's wording); #632 removed every empty capped turn; twice the time; the default stays stock |
| [reports/DECISIONS-2026-11-25.md](reports/DECISIONS-2026-11-25.md) | Decision log for 2026-11-25: a context overflow is a model loss (Max), the ledger that enforces it, and I_T3 does not beat INK-T2-STOCK (the default stays stock; its follow-ups not queued), the rig arms rescanned, and §6 SC117's abliterated pack level with stock (the default stays stock; SC117 recommended over Derisked if an abliterated pack is wanted), and §7 Max makes SC117's pack the RTX 5090 default (the uncensored-preferred policy; the stock pack the rollback) |
| [reports/DECISIONS-2026-11-24.md](reports/DECISIONS-2026-11-24.md) | Decision log for 2026-11-24: Qwen3.8 stays the 5090 default after I_T2 and again after its ablations (with the switch rule for the improved arm), then Max makes the stock Inkling 2 Mini on Basalt the 5090 default (§10, superseding that rule; Qwen3.8 the fallback), INK-T2 ranked by SCORE, the website follows the board, seed replicates never rank (`replicate_of`), the stock pack's row and the next arm on it, the dlsym replays, the capped-turn counter and the Basalt log reader; §11 Basalt PR #632 as our local patch, §12 the improved arm I_T3, §13 UP_8k not adopted for Inkling (no forced-act arm on Basalt), §14 a listing of the answer tree counts as contamination |
| [reports/SC117_INKLING_STRATA-2026-11-25.md](reports/SC117_INKLING_STRATA-2026-11-25.md) | SC117's abliterated Inkling 2 Mini Strata packs (SQ-20 the largest): provenance and checksums (byte diff: only 20 BF16 `attn.wo_ud` tensors differ from the official pack), Strata v0.2.21 now returns Inkling thinking (unmeasured), the claims against our numbers, and the Phase 2 plan: the edit transplanted into a Basalt pack, arm `I_T2_sc117` |
| [reports/V5_INKLING2_MINI_SC117-2026-11-25.md](reports/V5_INKLING2_MINI_SC117-2026-11-25.md) | SC117's abliterated Inkling 2 Mini on Basalt (Path B): the stock pack rebuilt byte for byte by Basalt's converter, SC117's 20 `attn.wo_ud` matrices transplanted into the release (pack `6eaa50d3…`, offline recipe), same-day speed (identical) and KLD (0.0354, above Derisked), a refusal sanity probe, and arm I_T2_sc117: 51/71 (SCORE 72.5, row INK-T2-SC117), level with INK-T2-STOCK and Derisked; Max then made it the RTX 5090 default (DECISIONS-2026-11-25 §7) |
| [reports/MAYA_INKLING_5090-2026-11-23.md](reports/MAYA_INKLING_5090-2026-11-23.md) | Project Maya (`maya-ik2`) for Inkling 2 Mini on the RTX 5090: the read-only security review, which of our weights it reads (file:line), the offline build, the `--dns 127.0.0.1` DNS fix, and the measurement against Basalt (not adopted) |
| [reports/DEEPSEEK_TUNING-2026-11-23.md](reports/DEEPSEEK_TUNING-2026-11-23.md) | The tuning session for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on the pair: `PARALLEL=8` in production (147.4 tok/s aggregate at 8 streams against 116.5 at 4; ~20 tok/s per stream at 8 against ~31 at 4), the 1M window verified but deferred (0.88 GiB per rank on spark-1), `KV_SHARD=1`, the WebUI plan, the rollback |
| [reports/DEEPSEEK_SERVING_OPT-2026-11-25.md](reports/DEEPSEEK_SERVING_OPT-2026-11-25.md) | The serving optimisation session for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) of 2026-11-25: the prompt cache's "failed" lookups, spill v2 and prefill cut-in; early evidence from a live job, not a controlled bench |
| [reports/SPARK1_SLOWDOWN-2026-11-25.md](reports/SPARK1_SLOWDOWN-2026-11-25.md) | The spark-1 slowdown of 2026-11-25: a kernel oops in `mstflint_access`, an hourly NVIDIA OTA check and a prefill-bound job |
| [reports/REMOTE_ACCESS-2026-11-25.md](reports/REMOTE_ACCESS-2026-11-25.md) | Remote access, 2026-11-25: why the WebUI logged in and then failed away from home; two root causes, neither the network, the tailnet, TLS or the gate |
| [reports/DECISIONS-2026-11-23.md](reports/DECISIONS-2026-11-23.md) | Decision log for 2026-11-23: each decision with its reason, evidence and the alternatives rejected (calibration, HG_T2, GLM 1104, D2, `qwen38-best`, the review, GLM-UP, the website progressions, Strata, the NVIDIA toolkit, Basalt for Inkling, the ablation queue, Maya, and §14 the DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) tuning: `PARALLEL=8` live, 1M deferred) |
| [reports/MIA_1214_RECIPE_V141-2026-12-16.md](reports/MIA_1214_RECIPE_V141-2026-12-16.md) | Mia's 1214 recipe `67f7fe4` to v1.4.1 (`3f1096c`), reviewed 2026-12-16: the patches, the new image, the upgrade window |
| [reports/MIA_1214_RECIPE_V142-2026-12-16.md](reports/MIA_1214_RECIPE_V142-2026-12-16.md) | Mia's 1214 recipe v1.4.1 to v1.4.2 (`e3eaf5b`), reviewed the same day |
| [reports/MIA_1214_RECIPE_V145-2026-12-18.md](reports/MIA_1214_RECIPE_V145-2026-12-18.md) | Mia's 1214 recipe v1.4.2 to v1.4.5 (`e3571c7`), reviewed 2026-12-18, with Max's upgrade decision |
| [reports/MIA_1214_RECIPE_V161-2026-12-23.md](reports/MIA_1214_RECIPE_V161-2026-12-23.md) | Mia's 1214 recipe v1.5.2 to v1.6.1 (`1035d44`), reviewed 2026-12-23: the recipe the default serves on since 2026-12-24, and its verification arm DS1214D-T2-H11-CACHE-V161 |
| [reports/SOLVE_RATE_PLAN-2026-12-21.md](reports/SOLVE_RATE_PLAN-2026-12-21.md) | The solve-rate campaign's plan (approved 2026-12-21): expected solve rate with a range plus reliability as the v5 headline, measured with adaptive repeats |
| [reports/SOLVE_RATE_DS1214D-2026-12-24.md](reports/SOLVE_RATE_DS1214D-2026-12-24.md) | The solve rate of the Spark default, DeepSeek-V4.1-Flash-1214-DERISKED, on recipe v1.5.2: E 64.2 of 71, 90% range 62.4 to 66.0 |
| [reports/SOLVE_RATE_5090-2026-12-25.md](reports/SOLVE_RATE_5090-2026-12-25.md) | The solve-rate campaign's RTX 5090 queue (interim, updated as each model finishes): five repeats of each model on its ranked row's setup, beside the board, no new rows |
| [reports/Q4_FLAKY_BASELINE-2026-12-21.md](reports/Q4_FLAKY_BASELINE-2026-12-21.md) | Qwen4's flaky-set baseline on the RTX 5090: its 32 flaky units, five repeats of arm `Q4_T2` (a sub-manifest, no board row) |
| [reports/LEFT-OFF-2026-12-20.md](reports/LEFT-OFF-2026-12-20.md) | Where we left off on 2026-12-20, when every experiment stopped and DeepSeek-V4.1-Flash-1214-DERISKED became the Spark default: what ran, what was owed, what was learned |
| [reports/HARNESS_LOOSENESS-2026-12-16.md](reports/HARNESS_LOOSENESS-2026-12-16.md) | Is T2 too tight for the stronger models? Which T2 limit ends each failed unit, and the looser arms chosen to test it |
| [reports/QWEN4_WAVE2-2026-12-16.md](reports/QWEN4_WAVE2-2026-12-16.md) | Qwen4 on the RTX 5090, wave 2: the arms, the improvement protocol, and the port to Inkling 2 Mini |
| [reports/BESTOFK_SPIKE-2026-12-16.md](reports/BESTOFK_SPIKE-2026-12-16.md) | Best-of-k with self-test selection (`evals/xharness/bestofk.py`): the spike and its offline replay estimate |
| [reports/BUDGET_SCHEDULE_SPIKE-2026-12-16.md](reports/BUDGET_SCHEDULE_SPIKE-2026-12-16.md) | budget-schedule: a per-turn thinking and cap schedule through a loopback proxy (spike; Gate 0 on 2026-12-17, the Spark arms `T2_rb` and `T2_ar`) |

</details>

## Plans and design records

<details>
<summary>Browse proposed designs and earlier implementation plans</summary>

[DGX_SPARK_PLAN.md](DGX_SPARK_PLAN.md) (the Spark design; SPARK_HYDRA.md is current) ·
[BEAST_HYDRA_PLAN.md](BEAST_HYDRA_PLAN.md) ·
[BEAST_INSTINCT_PLAN.md](BEAST_INSTINCT_PLAN.md) ·
[BEAST_ARTIFACT_PLAN.md](BEAST_ARTIFACT_PLAN.md) ·
[BEAST_CHAT_PLAN.md](BEAST_CHAT_PLAN.md) ·
[DISTRIBUTED_AGENTS_PLAN.md](DISTRIBUTED_AGENTS_PLAN.md) ·
[RBAC_PLAN.md](RBAC_PLAN.md) ·
[ROUTER_SIDECAR_PLAN.md](ROUTER_SIDECAR_PLAN.md) ·
[SKILLS_PLAN.md](SKILLS_PLAN.md) ·
[EXTERNAL_SKILLS_PLAN.md](EXTERNAL_SKILLS_PLAN.md) ·
[MAC_CLIENT_PLAN.md](MAC_CLIENT_PLAN.md) (superseded by BEAST_SLOT.md) ·
[WEBSITE_PLAN.md](WEBSITE_PLAN.md) (historical, applied: openbeast.ai) ·
[WEBSITE_UPDATE_2026-11-19.md](WEBSITE_UPDATE_2026-11-19.md) (historical, applied: openbeast.ai handoff: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) as the default, v5 board, model policy) ·
[WEBSITE_UPDATE_2026-11-20.md](WEBSITE_UPDATE_2026-11-20.md) (historical, applied: openbeast.ai update and upgrade on top of 11-19: the DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) ladder, seed noise, new-page proposals, llms.txt) ·
[WEBSITE_UPDATE_2026-11-21.md](WEBSITE_UPDATE_2026-11-21.md) (historical, applied: openbeast.ai delta on top of 11-20: the eight-arm DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) ladder, what it taught, phrasing rules, chart spec, board-row gate) ·
[SOC2_READINESS.md](SOC2_READINESS.md) (self-assessment)

</details>

## Releases and reviews

Release notes: [v1.1.0](RELEASE_NOTES_v1.1.0.md) · [v1.2.0](RELEASE_NOTES_v1.2.0.md)
(beast-assist; the GitHub release's text, copied for offline reading; the design
is in [LANG_AWARENESS_PLAN.md](LANG_AWARENESS_PLAN.md) and [BEAST_LANG_PLAN.md](BEAST_LANG_PLAN.md)) ·
[v1.3.0](RELEASE_NOTES_v1.3.0.md) ·
[v1.4.0](RELEASE_NOTES_v1.4.0.md) · [v1.5.0](RELEASE_NOTES_v1.5.0.md) ·
[v1.6.0](RELEASE_NOTES_v1.6.0.md) · [v1.7.0](RELEASE_NOTES_v1.7.0.md) ·
[v1.8.0](RELEASE_NOTES_v1.8.0.md) · [v1.9.0](RELEASE_NOTES_v1.9.0.md) ·
[v2.0.0](RELEASE_NOTES_v2.0.0.md) · [v2.1.0](RELEASE_NOTES_v2.1.0.md) · [v2.2.0](RELEASE_NOTES_v2.2.0.md).
Dated reviews and research notes are in [`reviews/`](reviews/), dated
campaign reports in [`reports/`](reports/); superseded
plans are in [`archive/`](archive/). Both are records: read them for why
something is the way it is, not for current state. `plans/` holds dated
implementation plans (`plans/YYYY-MM-DD-<feature>.md`, written by the
`writing-plans` skill); they are records too, not current state, unless a
section of this map names one as an approved default.

| Dated review or research note (`reviews/`) | What it is |
|---|---|
| [TOOLS_SOTA_REVIEW-2026-09-10.md](reviews/TOOLS_SOTA_REVIEW-2026-09-10.md) | The tool suite against the state of the art: a ranked list of fixes and new tools |
| [BEAST_ASSIST_ROADMAP-2026-09-10.md](reviews/BEAST_ASSIST_ROADMAP-2026-09-10.md) | beast-assist: what could still move the score, and the stopping rule |
| [DISK-PRUNE-PLAN-2026-09-11.md](reviews/DISK-PRUNE-PLAN-2026-09-11.md) | A disk audit of the rig: what could be deleted or offloaded (nothing was deleted) |
| [AIRGAP-REVIEW-2026-09-15.md](reviews/AIRGAP-REVIEW-2026-09-15.md) | Air-gap readiness: features ranked for a closed network |
| [REVIEW-v140-findings-2026-09-15.md](reviews/REVIEW-v140-findings-2026-09-15.md), [REVIEW-v140-TRIAGE-2026-09-15.md](reviews/REVIEW-v140-TRIAGE-2026-09-15.md) | The adversarial review of beast-artifact and beast-chat at v1.4.0, and its triage |
| [HYDRA_PRIOR_ART-2026-09-30.md](reviews/HYDRA_PRIOR_ART-2026-09-30.md) | beast-hydra prior art: how other systems route inference across machines and engines |
| [INSTINCT_RESEARCH-2026-09-30.md](reviews/INSTINCT_RESEARCH-2026-09-30.md) | beast-instinct research: decision models and scoring |
| [DEEPSEEK_HARNESS-2026-10-09.md](reviews/DEEPSEEK_HARNESS-2026-10-09.md) | deepseek-ai's agent harness, evaluated: not integrated, ideas listed |
| [HARNESS_PRIOR_ART-2026-11-16.md](reviews/HARNESS_PRIOR_ART-2026-11-16.md) | How Factory's Droid lifts many models through its harness |
| [TTFT-rig-vs-spark-2026-11-16.md](reviews/TTFT-rig-vs-spark-2026-11-16.md) | Time to first token: the 5090 rig against the Spark pair |
| [WEIGHT_STREAMING_0XSERO-2026-11-17.md](reviews/WEIGHT_STREAMING_0XSERO-2026-11-17.md) | 0xSero's weight streaming, revisited for the 5090: what to trial |
| [HY4_FLASH_ENGINES-2026-11-19.md](reviews/HY4_FLASH_ENGINES-2026-11-19.md) | Hy4-flash on two DGX Sparks: which engines can serve it (read-only research; the two-Spark path was staged the same day) |
| [OWN_RECIPES_INVESTIGATION-2026-11-22.md](reviews/OWN_RECIPES_INVESTIGATION-2026-11-22.md) | Investigation: can OpenBeast build and apply its own EXL3 serving recipes, for the Spark pair and for other Spark counts |
| [HERDR_VS_BEAST_DEN-2026-12-15.md](reviews/HERDR_VS_BEAST_DEN-2026-12-15.md) | Adopt herdr, build our own, or a hybrid on herdr-core: the criteria, the weighted scores (build 6.95, adopt 4.00), the recommendation (beast-den on tmux inside beast-chat), the four conditions for looking at herdr again |
| [REVIEW-artifact-2026-11-29.md](reviews/REVIEW-artifact-2026-11-29.md) | The adversarial review of beast-artifact: nine findings and their fixes, the search index, and timings at 10,000 pages; then a second review of those fixes, with seven more findings and theirs |
| [FULL-REVIEW-2026-12-25.md](reviews/FULL-REVIEW-2026-12-25.md) | The full review campaign of 2026-12-25/26: every tracked file of both repositories and the live site, the method (load guard, adversarial verification, holistic synthesis, batched implementation, checkpoints, completeness critic), the numbers (1,820 findings that stood, 201 change sets, 181 PRs, tests before and after), the main fixes, and what was left for the next era roll, the devices and the owner's decisions |

| Archived (`archive/`, index in [archive/README.md](archive/README.md)) | What it was |
|---|---|
| [EVAL_REVIEW_2026-07-07.md](archive/EVAL_REVIEW_2026-07-07.md) | The double-pass review of the v3.5 eval suite that drove v4 |
| [EVAL_V4_PLAN.md](archive/EVAL_V4_PLAN.md) | The plan that turned v3.5 into v4 |
| [WORK_PLAN.md](archive/WORK_PLAN.md) | The v3 / v3.5 suite build log |
| [WEAK_SPOT_ASSESSMENT.md](archive/WEAK_SPOT_ASSESSMENT.md) | v3-era research: which eval axes to add |
| [MTP_PROFILING_PLAN.md](archive/MTP_PROFILING_PLAN.md) | MTP speed profiling: plan and config ledger |
| [IDENTITY_TOOLS_PLAN.md](archive/IDENTITY_TOOLS_PLAN.md) | The design of the identity-aware tool server |
| [PRODUCTION_ROADMAP.md](archive/PRODUCTION_ROADMAP.md) | The 2026-07-07 production review and roadmap |
| [TOOL_ARSENAL_RESEARCH.md](archive/TOOL_ARSENAL_RESEARCH.md) | Adopt-or-build research for the tool arsenal |
| [TODO-2026-05-to-10.md](archive/TODO-2026-05-to-10.md) | TODO.md's history from 2026-05 to 2026-10 (v3.5 / v4 eras, Spark milestone 1, the v1.6.0 / v1.7.0 cuts, Future Horizon), archived 2026-12-25; its live items were carried forward |

## Outside `docs/`

| Where | What |
|---|---|
| [`../skills/README.md`](../skills/README.md), `skills/<name>/SKILL.md` | The skills, and how to add one |
| [`../extensions/README.md`](../extensions/README.md) | Optional services, including the beast-watch API and alert thresholds |
| [`../CONTRIBUTING.md`](../CONTRIBUTING.md) | Contribution rules, the local checks while CI is off |
| [`../SECURITY.md`](../SECURITY.md) | Reporting vulnerabilities |
| `../system-prompt.md`, `../system-prompt-tools.md` | The model's persona and tool guide. Never edited without Max |
| every script's `--help` | Kept current; the first thing to read before running a script |
