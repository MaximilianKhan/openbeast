# OpenBeast v2.0.0 — the v5 board 🏁 · new defaults on both platforms · the engine plane ⚙️ · beast-den ⌨️

**Six weeks, 396 pull requests. OpenBeast now measures what it ships on a
new eval suite, picks its defaults from that board, and swaps, pins and
rolls back its engines and models with one command each.**

v1.9.0 brought up the two-DGX-Spark pair. v2.0.0 is everything built on top
of it since. The main changes:

- **The v5 eval suite** is current: 71 scored units over 34 base tasks in six
  languages plus shell. Its board has confidence tiers, an expected solve
  rate, efficiency per solved question, and an integrity scan behind every
  row.
- **The Spark pair's default is DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3
  v3, 2.9 bpw, abliterated)** on Mia's 1214 recipe v1.6.1. It is #1 on the v5
  board at 65/71, SCORE 94.9, measured on recipe v1.4.1; on the served v1.6.1
  the same setup read 64/71, SCORE 90.8, inside the expected solve rate
  measured on v1.5.2 (E 64.2 of 71, 62.4 to 66.0). (Corrected on main on
  2026-12-25: the tagged copy pairs the v1.6.1 recipe with the v1.4.1
  reading.)
- **The RTX 5090's default is Qwen4-35B-A3B abliterated** (OrcaRouter's
  Mix-33G GGUF) on llama.cpp at 262,144 context.
- **One command per job** for engines (`scripts/engine.sh`), Spark serving
  recipes (`scripts/beast-recipe.sh`) and verified weight downloads
  (`scripts/weights-download.sh`).
- **New components:**
  - beast-den: persistent terminals, opt-in;
  - beast-noca: a computer-use agent on our own models;
  - beast-diffusion: clips and pictures on the 5090, an experiment;
  - beast-ark: pinned software for cold storage;
  - beast-docs: offline platform docs;
  - beast-apps: external apps through MCP servers.

v1.9.0 → v2.0.0: 396 merged pull requests, #143 to #566 (plus #567, which
adds these notes). Eleven of them (#164 to #174) landed through the
integration PR #175.

**Why 2.0.0 and not 1.10.0.**
- The current eval suite changed from v4 to v5.
- The harness marker is new (`evals/HARNESS_VERSION`, harness1 to harness11), and the eval era rolled with it.
- The default model and engine changed on both platforms.
- The llama.cpp pin crossed its v1.0.0 release, which removed serve flags.
- Open WebUI went through schema migrations that cannot be downgraded.
- The client install changed shape.

Each of these changes what an existing install does after it updates.

---

## ⚠️ Read before upgrading

1. **The eval era moved: `b5596c660b5ab819` → `f6f53e9a3829b1fd` (harness11).**
   - The harness fingerprint is `cd729e38ca1e3030` (`evals/HARNESS_VERSION`).
   - Rows from different eras are not comparable. The era lock refuses to
     mix them.
   - The main steps between: runner v2 (#179); harness9, the act nudge and
     the eval fetch guard (#227); harness10, the forced-act turn (#234); and
     harness11 (#394). Since harness11, a tool call cut off by the output
     cap is the model's turn, not an infrastructure error.
   - The v4 board is frozen and stays runnable for history.
2. **Back up Open WebUI before the first start.** It moves from 0.11.0 to
   0.13.3 (#161), and that runs schema migrations that upstream cannot
   downgrade. Back up the data volume first.
   - The steps, what changes in behaviour, and the SearXNG `contact_url`
     requirement: [UPDATING.md](UPDATING.md#upgrade-notes-the-2026-11-dependency-sweep-open-webui-0110--0133).
3. **llama.cpp pin: `d4389a4` → v1.0.0 (#158) → v1.1.1 (#427).**
   - v1.0.0 removed `--defrag-thold`, `--mmap`, `--mlock` and
     `--direct-io`. No script here passes them any more.
   - Its DNS-rebinding guard is answered in `serve.sh`, which allows the
     tailnet origin.
   - A rig still on v1.0.0 moves with
     `scripts/engine.sh install llama --version v1.1.1`.
4. **The RTX 5090 default changed (#433, #434).**
   - To move to it: `scripts/fetch-weight.sh
     Qwen4-35B-A3B-abliterated-Mix-33G.gguf` (33.1 GB), then
     `scripts/engine.sh use default` with `AGENT_PROFILE=qwen4-best`.
   - It runs with `-ub 128` and peaks at 29,616 MiB on the card. The rule
     for this card is to stay under 30 of 32 GB, so nothing else may hold
     the card while it serves.
   - Rollback and speed profile: `scripts/engine.sh use basalt --profile
     inkling2-mini-sc117` with `AGENT_PROFILE=inkling-best`.
   - A rig whose conf names no model still launches Qwen3.8 27B Uncensored
     MTP Q5_K_M, and bootstrap downloads only that weight.
5. **The Spark pair default changed (#516, #518, #564).**
   - `beast-spark dsd` serves DeepSeek-V4.1-Flash-1214-DERISKED and makes it
     the boot selection.
   - `beast-spark ds` rolls back to DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ
     v1.1-v2, 2.9 bpw), the default from 2026-11-18 to 2026-12-20.
   - `beast-spark glm` serves GLM-5.3-Flash.
   - Keep `AGENT_PROFILE=deepseek-best`, the T2 setup.
6. **beast-gate rewrites more requests that state nothing.** Eval requests
   send `X-OpenBeast-Gate-Defaults: off` and are forwarded exactly as sent.
   - **Thinking:** a chat request that names no thinking control gets the
     host default from `INFERENCE_THINKING` (#202).
   - **Reply cap:** a request that names no cap gets
     `GATE_DEFAULT_MAX_TOKENS`, which is 8,192 under `deepseek-best` (#340).
     A request that sets a cap is never changed, and only a numeric
     `max_tokens` counts as one (#435).
   - **Live changes:** `scripts/limits.sh` changes both values without a
     restart ([LIMITS.md](LIMITS.md), #385).
   - **DeepSeek DSML repair:** on requests that offer tools, DSML tool-call
     markup that leaks into the reply text is turned back into `tool_calls`
     (#520, #521).
   - **The tool-schema pass** (#530 to #532) is off by default and on per
     serve, through `.run/gate-serve.json` or `GATE_SCHEMA_INLINE` (#559).
   - **Conversation tag:** the upstream tag is now hashed per enrollment.
     Live conversations get a new tag once, after the gate restarts (#435).
7. **Clients run from a copy.** A client runs from `~/.openbeast-client/repo`,
   not from the clone it was installed from (#345). macOS denies a
   background service access to `~/Documents`.
   - The first run moves a single-rig env file into the rig registry,
     `~/.config/openbeast/rigs.json` (#204).
8. **`TS_HOSTNAME` is an `openbeast.conf` key (#160).**
   - A DGX Spark refuses to join the tailnet until it is set.
   - A machine that is already joined is never renamed.
9. **Unix-socket logins have conf keys.**
   - `CHAT_LOGIN_FROM=unix` (#157) and `ARTIFACT_LOGIN_FROM=unix` (#165).
   - doctor FAILs when a published mount does not match them.
   - A beast-artifact publish must now send `Content-Length`.
   - The search index builds itself on the first start
     ([UPDATING.md](UPDATING.md#upgrading-to-the-beast-artifact-search-index-2026-11-29)).
10. **The leaderboard key gains `suite_version`** (#435). A v5 run no longer
    replaces a model's frozen v4 row.
11. **New opt-in keys, all off by default:** `BEAST_DEN`, `DEN_BACKEND`
    (`tmux` or `herdr`) and `GATE_SCHEMA_INLINE`. With them unset, every
    script and server behaves as before, and tests check that.

---

## Headline

### The v5 eval suite and board 🏁

- **The suite** (#162). 71 scored units over 34 base tasks, in all 12
  categories and all six languages plus one shell unit
  (`evals/suites/v5.json`).
  - It holds 15 new task families that passed adversarial review.
  - Four v4 tasks were upgraded.
  - The remaining v4 tasks were kept as defined and proven again.
  - The task library is now 151 base tasks, 320 units.
- **SCORE** is `0.75·SOLVE + 0.25·LANG`. Since #543, LANG counts every
  multi-language task and an unsolved one counts 0, so turning a fail into a
  pass can never lower a SCORE.
- **Tiers** (#543). Rows in one tier are not told apart with confidence. A
  row starts a new tier only when the tier's leader beats it with
  probability above 0.90. That probability comes from a paired bootstrap
  over the 34 base tasks plus the run-to-run noise measured on replicates.
- **Expected solve rate** (#560, #561). Units that are uncertain are rerun
  five times with fixed seeds, and E is reported with a 90% range beside the
  ranking.
  - The Spark default (on recipe v1.5.2): **E 64.2 of 71 (62.4 to 66.0),
    pass^5 60, pass@5 69.**
  - Every other model reads "not measured yet". Nothing is imputed.
- **Efficiency** (#454, #471). For each solved question: the tokens the
  model generated divided by the seconds the question took. It is quoted as
  the median with the interquartile range, beside every v5 row.
- **Board rules.**
  - A context overflow counts as a model loss (#325).
  - Only harness settings that work on every model we serve are ranked
    (#489). A model-specific setting is shown as a one-model reading.
  - Every row names its exact weights (#268) and publishes its token use
    (#270).
  - The highest reading at any budget is shown apart from the ranked row
    (#480).
- **The board today** ([RESULTS.md](RESULTS.md), generated by
  `evals/v5_board.py`):

| # | Tier | Model | Passed | SCORE |
|---:|---:|---|---:|---:|
| 1 | 1 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), the Spark default | 65/71 | 94.9 |
| 2 | 1 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the Spark rollback | 65/71 | 94.9 |
| 3 | 1 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 65/71 | 93.2 |
| 4 | 2 | Hy4-flash (NVFP4), vLLM TP2 | 60/71 | 83.4 |
| 5 | 2 | GLM-5.3-Flash (Mia EXL3 4 bpw, abliterated) | 59/71 | 82.8 |
| 6 | 2 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF), the RTX 5090 default | 54/71 | 78.0 |
| 7 | 2 | Inkling 2 Mini (Basalt NVFP4-MX8), stock | 52/71 | 76.4 |
| 10 | 3 | Inkling 2 Mini SC117 abliterated (Basalt), the 5090 rollback | 51/71 | 74.1 |
| 12 | 3 | Qwen3.8 27B Uncensored MTP (Q5_K_M), the unset-conf fallback | 51/71 | 72.2 |

  The table above is a subset of the board. The ranked rows are single runs,
  and the DeepSeek rows 1 and 2 tie on count and SCORE; a tie goes to the
  shipped default. The reference ceiling is Claude Opus 5.5 under Claude
  Code: 71/71 at twice the wall time and 68/71 at the normal wall. It is a
  different scaffold, so it is not ranked.

### New defaults on both platforms 🐉🐉 · 🟩

- **The Spark pair: DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw,
  abliterated)** on TensorFold, served by Mia's two-Spark 1214 recipe.
  - **History:** DeepSeek-V4.1-Flash-1017 became the default on 2026-11-18
    (#211, #230, #232) in place of GLM-5.3-Flash. DERISKED replaced it on
    2026-12-20 (#515, #516). The recipe has been v1.6.1 since 2026-12-24
    (#554, #564).
  - **Serving:** 4 streams, 524,288 tokens a conversation, prefix caching
    on, and thinking on. A vision sidecar has been on since 2026-12-20, for
    beast-noca (#526).
  - **On v1.6.1** the same T2 setup read 64/71, SCORE 90.8
    (DS1214D-T2-H11-CACHE-V161). That is inside the 90% range of the solve
    rate, so the recipe step shows no regression.
  - [SPARK_HYDRA.md](SPARK_HYDRA.md#the-default-deepseek-v41-flash-1214-derisked)
- **The RTX 5090: Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF)** on
  llama.cpp v1.1.1 at 262,144 context, since 2026-12-14 (#433).
  - **On v5:** 54/71, SCORE 78.0 (Q4-T2-H11). It is the top 5090 row since
    #543, and the suite does not separate it from the previous default's
    51/71.
  - **What it costs:** about 290 tok/s, against about 420 to 460 for the
    Inkling rollback.
  - **History:** the 5090 default went from Qwen3.8 to Inkling 2 Mini on
    Basalt (#314, stock), then to SC117's abliterated Inkling (#334), then
    to Qwen4. Basalt v0.7.3 is the current pin for the rollback profile
    (#439).
- **Agent setups ship as profiles.** `AGENT_PROFILE=deepseek-best`,
  `qwen4-best`, `inkling-best` and `qwen38-best` each hold the board's T2
  switches for one platform.

### The engine plane ⚙️, beast-recipe 📜 and verified downloads

- **`scripts/engine.sh`** (#156) handles every engine: llama.cpp, Basalt,
  vLLM and TensorFold. Its commands are `list`, `status`, `use`, `install`,
  `update`, `stage`, `rollback` and `history`.
  - One adapter file per engine.
  - Every install is verified, and every one has an offline path (`stage`
    on a connected box, `install --from` on a closed one).
  - The engine matrix: [ENGINES.md](ENGINES.md).
  - Project Maya is opt-in and gated: it must measure 1.5x llama.cpp before
    it is admitted.
- **`scripts/beast-recipe.sh`** (#274, #275, #293) writes OpenBeast's own
  serving recipes for 1 to 8 DGX Sparks.
  - Give it a Hugging Face model and a Spark count. It returns the memory
    fit per Spark, the engine and why, TP/EP, drafters with their licences,
    KV, and a verdict: SERVABLE-NOW, SERVABLE-WITH-WORK, NEEDS-MORE-HARDWARE
    or BLOCKED.
  - The other commands (`stage`, `up`, `check`, `adopt`, `rollback`) apply
    the recipe. Every command is a dry run unless given `--run`.
  - [BEAST_RECIPE.md](BEAST_RECIPE.md)
- **`scripts/weights-download.sh <HF URL>`** (#258) downloads any model to
  `~/Documents/weights/ORG/REPO`.
  - It pins one commit and checks every file against the Hub's hash.
  - Files are staged and the download resumes.
  - It never overwrites a folder.
  - A stall watchdog (#265) and an early-EOF fix keep it moving.
  - [WEIGHTS_DOWNLOAD.md](WEIGHTS_DOWNLOAD.md)
- **Spark clusters of 1 to 8 nodes** (#156). The pair is the N = 2 case of
  one design: one rank per Spark, and rank 0 alone serves HTTP and is
  keyed.
- **Weight streaming on the 5090** (#158). MoE experts stream from system
  RAM through a VRAM cache, with llama.cpp v1.0.0's expert cache and
  Flash-Next, plus an opt-in big mode.
  - Measured on Flash-Next: 76.8 tok/s decode, against 38.8 static (1.98x).
  - [WEIGHT_STREAMING.md](WEIGHT_STREAMING.md)

### New components

- **beast-den ⌨️** (opt-in, off by default; #437, #440, #443, #445).
  Persistent terminals and multi-turn agents inside beast-chat.
  - **What it runs:** a shell, OpenCode, an allowlisted CLI agent or a log
    watcher. Each keeps running when every viewer leaves and is reattached
    from the phone, `openbeast-client den attach` or `scripts/den.sh
    attach`.
  - **Backends:** tmux by default, or an optional pinned herdr-core.
  - **Continue** gives a finished agent a follow-up turn.
  - **Access controls:** separate `den` and `den-read` scopes, device
    classes, and Spark memory controls.
  - **Eval lock:** while a measured run holds the eval-arm lock, the den
    refuses agent terminals on that host.
  - **Tailnet policy:** a policy template and an offline checker.
  - **Status:** built and tested off the hosts, and deployed nowhere yet.
  - Docs: [BEAST_DEN.md](BEAST_DEN.md), [HERDR_BACKEND.md](HERDR_BACKEND.md)
    and [TAILNET_POLICY.md](TAILNET_POLICY.md).
- **beast-noca 🖥️** (#522 to #534). NVIDIA NOCA, an open computer-use agent,
  run from a Mac with every model call going through beast-gate to our own
  models.
  - `scripts/noca.sh`, or `openbeast-client noca`.
  - The release CLI and image are pinned by digest.
  - The gate key never appears on argv or in a config file.
  - doctor checks the setup, including a vision probe.
  - [BEAST_NOCA.md](BEAST_NOCA.md)
- **beast-diffusion 🎬** (experiment; #346 to #377, #388). One service, one
  page and one queue on the 5090, run in place of the LLM.
  - Clips with sound from a picture and a prompt (Sulphur-3).
  - Pictures and picture edits (Qwen-Image 2.1).
  - An enhancement pass that redraws a finished result larger and sharper,
    beside the original (LTX-2.5).
  - Sequences longer than 15 s, Continue, versioned presets, search,
    metrics, and a phone layout.
  - [BEAST_DIFFUSION.md](BEAST_DIFFUSION.md)
- **beast-ark 🗃️** (#159, #166, #220). 122 open-source packages (365
  artifacts) for a cold-storage drive.
  - Each is pinned to a version, tag and commit, with a hash for every file
    and a digest for every image.
  - Commands: `scripts/ark.sh fetch | verify | restore | serve`.
  - [BEAST_ARK.md](BEAST_ARK.md)
- **beast-docs 📗** (#156, #364, #382). Current Apple and Android developer
  docs, plus the docs of the stack's own tools: 26 sources in all.
  - Mirrored offline, with the URL and fetch date on every answer.
  - Available as the new `platform_docs` tool and as `scripts/docs.sh`.
  - [BEAST_DOCS.md](BEAST_DOCS.md)
- **beast-apps 🧰** (#156, #213, #221). A catalog of external apps reached
  through pinned MCP servers: Xcode and the iOS Simulator, Gradle and adb,
  Blender, Figma, 3D printers and ROS.
  - `scripts/apps.sh check` probes what is installed and prints the exact
    fix.
  - `enable` merges a passing server into OpenCode's config.
  - [BEAST_APPS.md](BEAST_APPS.md)

---

## Everything else, by area

### Serving and the Spark pair

- **The model campaign** for each Spark model:
  - DeepSeek-V4.1-Flash-1017: its pack swap (#211), the campaign report
    (#252, #259) and its tuning (#304, #338).
  - The 1214 recipes were pinned and re-pinned as Mia released them, up to
    v1.6.1 (#441, #452, #456, #492, #554, #564).
  - Hy4-flash (NVFP4) on vLLM TP2: `beast-spark hy4` (#248, #285).
  - GLM-5.3-Flash: a serving window and a DFlash2 re-pin to an Apache-2.0
    commit (#287, #289, #292).
- **`beast-spark`, the one switch path.** Shortcuts `beastup`, `beastdown`,
  `beastds`, `beastdsd` and `beastglm` (#212). It also covers key sync, boot
  checks and a staleness warning (#263, #290, #291, #297).
- **Remote access to the pair through the gate**, at parity with the rig
  (#155).
- **The EXL3 playbook and offline intake preflight** (#214).
- **RoCE MTU 9000**, staged for the Spark fabric (#178).
- **The Spark tuning sessions** (#304, #336, #338). The reports are in
  `docs/reports/`.

### Clients and frontends

- **Multi-rig client** (#204).
  - `openbeast-client rigs` lists the rigs; `use <rig>` switches; `rig
    add|remove|detect` manages them.
  - Keys are stored only as 0600 files.
  - OpenCode gets the context and output limits for each rig.
  - Autosync makes OpenCode follow the rig when it switches models (#215,
    #218).
  - A retired model id is kept as an alias to the served model (#519).
  - A venv whose Python was removed is named, with the fix (#517).
- **OpenCode.**
  - tok/s in the sidebar and the prompt footer, through a TUI plugin (#525).
  - Language servers for the six v5 languages through a read-only Serena
    MCP server (`openbeast-lsp`, #528).
  - The WebUI system prompt is loaded in client sessions (#207).
- **Open WebUI** thinks by default (#203), and each unseeded chat gets a
  random seed (#181).
- **A weather tool** that resolves the place near the caller, on the WebUI
  tool server (#156, #163). The MCP surface is 19 tools, with the new
  `platform_docs`.
- **One brand kit** for every page OpenBeast serves (#365, #370).
- **beast-artifact:** hardening, full-text search, and an index that builds
  itself (#368).

### Evaluation, integrity and research tooling

- **`evals/campaign.py`.** A model campaign that can be replayed: chained
  harness arms, with the audit and reference tooling (#191, #192, #226).
  - The runbook: [MODEL_CAMPAIGN.md](MODEL_CAMPAIGN.md).
- **The eval host container.** The v5 harness host on Linux, with pinned,
  root-owned toolchains (#189, #260, #269), calibrated against the Mac host
  (#282).
  - `scripts/eval-netlock.sh` limits the rig's eval containers to loopback
    with a host nftables rule (#490).
- **Integrity.**
  - Review fixes to the sandbox: network, answer key and writes (#195,
    #224).
  - Validators read code, not comments (#223).
  - The served-model guard (#224).
  - An integrity scan of every transcript, with honest infrastructure
    rows (#295, #318, #321, #330).
  - An interpreter failure is never scored (#200).
  - Rule E: v5 prompts and per-unit results are public; solutions,
    validators and sealed notes never are (#323).
- **Budget and looseness arms.**
  - `--turns-per-wall-s` and `--wall-scale` (#180, #186).
  - Speed-normalized wall (`_w8`) and twice-the-budget (`_x2`) arms (#396).
  - Looser-harness arms (#451), the budget schedule (#461), the turn-economy
    hint (#469) and the forced-act arm (#422, #488).
  - The binding-limit audit.
  - Reported as budget readings, not ranks (#409, #480).
- **Cross-harness reference rows** (`evals/xharness/`; #467, #535 to #537,
  #547, #548, #558). A v5 unit runs under an outside agent harness and is
  graded by our own validator.
  - **The seal:** loopback-only, no name resolution, and a canary on every
    outbound attempt.
  - **On Qwen4:** mini-swe-agent read 48 and 46, OpenCode 52, and omp 47,
    against T2's 54.
  - **On the Spark default:** omp read 59 and 61 (at a 32K cap) on v1.5.2,
    and omp 19.8.14 read 59 on v1.6.1, against T2's 65.
  - [HARNESS_LANDSCAPE-2026-12-17.md](reports/HARNESS_LANDSCAPE-2026-12-17.md)
- **Best-of-k** with self-test selection (#462, #503).
- **The wave bar:** an improvement is measured in paired unit flips
  (`evals/wave_bar.py`, #497).
- **The flaky-set protocol** (#546).
- **The harness ablation study** and failure audits (#411, #424, #426,
  #450, #470, #513).
  - [HARNESS_NOTES.md](HARNESS_NOTES.md),
    [HARNESS_ABLATION_STUDY-2026-12-11.md](reports/HARNESS_ABLATION_STUDY-2026-12-11.md).
- **Language packs:** the zig pack v2 and v3 and a probed host pack, with
  the measured pack still the one served (#188, #190, #194, #197).

### Operations

- **Dashboard v2 and v3** (#262, #271, #278, #336).
  - A cluster view with the head and its peers.
  - Serving and gate detail, and accurate power draw.
  - Detail pages, history, alerts and events.
  - `/api/slot` is byte-identical.
- **Spark backup and restore** (#216, #222, #228, #229). One backup restores
  N Sparks, fully offline: a golden DGX OS image, a per-node identity, and
  an offline rebuild.
  - [SPARK_BACKUP_RESTORE.md](SPARK_BACKUP_RESTORE.md)
- **`spark-os-update.sh`** (#378, #380). DGX OS updates by tier, which
  refuse while the GPU computes and can be driven over ssh.
- **doctor** gained a gate drift check (#266). A model switch no longer
  stalls the command center's stop for 90 s (#294).
- **Offline self-development docs** for a local model working on this repo
  (#217). See [SELF_DEVELOPMENT.md](SELF_DEVELOPMENT.md),
  [COMMANDS.md](COMMANDS.md) and the doc map, [README.md](README.md).

### Security, reviews and supply chain

- **Review rounds, each finding re-checked before it was fixed:**
  - 2026-11-16: 12 components (#163 to #175).
  - 2026-11-18: ark, engines, supply chain, clients, Spark ops and eval
    integrity (#220 to #224).
  - 2026-11-22: a double pass (#277, #279).
  - 2026-11-24: Basalt's supply chain and a sandbox probe (#308, #318,
    #319).
  - The 2026-12-13 audit (#428, #431).
  - The deep review: 186 documentation and correctness findings fixed
    (#435).
- **Dependency sweep 2026-11** (#161): Open WebUI 0.13.3, which fixes 37
  advisories against 0.11.0, plus an accelerate CVE, ntfy 2.38.0, SearXNG
  and the Python pins. Later bumps: openai 3.57.0 and fastapi 0.165.0
  (#344).
- **Private identifiers** were replaced with placeholders across the tree
  (#429). Agents read the device guide from a private per-machine file that
  is never committed (#399).
- **The chat and artifact servers:** socket-bound logins and a forged-login
  fix (#165).
- **The hydra family policy** is uncensored-preferred (#245). Stock models
  may serve, and an uncensored model is tried first at equal priority.

### Skills and docs

- **Three new in-house skills:** `tailscale`, `platform-docs` and
  `app-control`. That makes 27 curated skills, 18 in-house and 9 imported.
- **Docs reviews across the tree** (#235 to #242, #428, #435),
  and a metrics audit of the quoted figures (#482, #484).

---

## Known issues and open items

- **beast-den is deployed nowhere.** The live steps on the hosts are listed
  in [TODO.md](TODO.md) ("beast-den: what is owed").
- **beast-recipe was built and tested off the hardware.** Its own recipes
  have not run end to end on the Sparks.
- **beast-hydra and beast-instinct** are still tested only against simulated
  fleets.
- **The solve rate covers only the Spark default so far.** The RTX 5090
  campaign is running, and every other model reads "not measured yet".
- **On Linux, the agent's shell has no network deny inside the harness**
  ([evals/README.md](../evals/README.md), residual gaps). The integrity scan
  flags and excludes contaminated units, and eval-netlock closes the gap
  for the rig's eval containers.
- **On Linux, one Rust unit's binary check (the dlsym check) stops before
  it can run**, so that unit is recorded as "not measured". A replay rule is
  proposed for the next era ([HARNESS_NOTES.md](HARNESS_NOTES.md)).
- **Open defects from the 2026-12-13 audit** are listed in
  [TODO.md](TODO.md). For example, `install-native.sh` replaces a TensorFold
  version directory in place.
- **GitHub Actions is off.** The checks run locally
  ([CONTRIBUTING.md](../CONTRIBUTING.md)).

---

## Every pull request in this release

<details>
<summary>396 merged pull requests, #143 to #566</summary>

- #143 Review 2026-10-27: security, correctness, CI and docs fixes (era unchanged)
- #155 spark-hydra: remote access through the gate, rig parity
- #156 Spark clusters of 1 to 8 nodes, and a weather tool that resolves the place near the caller
- #157 chat: make the unix-socket login a conf key that :8445 follows
- #158 Weight streaming: llama.cpp v1.0.0 MoE cache, Flash-Next, opt-in big mode, gated Maya engine
- #159 beast-ark: pinned open-source software for cold storage
- #160 tailscale: take the machine name from conf, never default a Spark to beast
- #161 Dependency sweep 2026-11: Open WebUI 0.13.3, accelerate CVE, ntfy, SearXNG, Python, CI
- #162 Ship the v5.0 eval suite: 15 accepted families, v4 coverage, two harness holes closed
- #163 review-1116(tools-weather): fix weather, fetch, sandbox, router, beast-lang findings
- #164 review-1116(gate-remote): gate audit/media/sanitize, :8443/:8444 mounts, conf.sh guards
- #165 review-1116(chat-artifact): socket-bound logins, ARTIFACT_LOGIN_FROM=unix, doctor mount checks, perf
- #166 review-1116(ark): harden extraction, restore, serve, OCI, pins and package sets
- #167 review-1116(v5-harness): integrity fixes for vlib, run_eval, profile, prover (era roll to harness6)
- #168 review-1116(spark-pair): fix verified spark-hydra pair findings
- #169 review-1116(apps-client): stage npm servers, harden upgrade, gates, offline client
- #170 review-1116(v5-families-b): toolchain pins, confinement, scaled v4 gates, fixture lock
- #171 review-1116(ops): conf parsing, dashboard probes, WebUI guard check, CI split
- #172 review-1116(docs-mirror): normalize URLs, keep sync queues, fix index and live
- #173 review-1116(v5-families-a): seal 163/167/168/176/179 validators, fix 173/175, fixture lock
- #174 review-1116(engines-streaming): harden staged installs, bind the engine gate, refuse keyless engines
- #175 review-1116: integrate the 1116 review fixes (12 components)
- #176 Wait out a 429 instead of spending an agent iteration on it
- #177 v5: bound solution runs in validators; served model id; reference_attempt.py
- #178 Stage RoCE MTU 9000 on the Spark fabric for the next reboot
- #179 Runner v2: harness frictions from the GLM-5.3-Flash v5 audit (moves the era)
- #180 Add --turns-per-wall-s: a turn budget scaled to each unit's wall
- #181 Give each unseeded Open WebUI chat a random seed
- #182 Add a spark-hydra quickstart and point the README at it
- #183 Add fresh-install and update checklists for the Spark pair
- #184 Add the harness notes, the openbeast.ai plan and the TTFT report
- #185 Key agent switches in the eval cache; add G9, G13, G15, G16
- #186 Add --wall-scale: more time for an arm without changing its turns
- #187 Add opt-in env block (G22) and wall-clock warnings (G23)
- #188 Zig pack v2, a probed host pack, and Rust --edition 2021 (v5 taxonomy)
- #189 Eval harness host provisions its own pinned toolchains; never score a dead interpreter
- #190 Serve the measured zig pack again; v2 behind OPENBEAST_PACK_VARIANT
- #191 Make the model campaign replicable: evals/campaign.py, audit + reference tooling, runbook
- #192 Make the model campaign thinking-first (v5-thinking-first)
- #193 Add the v5 leaderboard: best configuration per model
- #194 Keep a capped think's reasoning tail; zig pack v3 + sed \b probe
- #195 Fix eval-harness integrity defects found in GLM v5 transcripts (G24-G27)
- #196 Refresh notes, TODO and the openbeast.ai plan to the v5 state
- #197 Measure Zig pack v3 in the thinking-first campaign
- #198 Record the owner's website decisions (Q5-Q10) in the site plan
- #199 Record GLM arm C at 51/71 after the integrity scan in the site plan
- #200 Never score a validator interpreter failure; C is 51/71 scored
- #201 Add GLM arm E to the v5 board (50/71, scan clean)
- #202 Default thinking on at beast-gate from INFERENCE_THINKING
- #203 Think by default in Open WebUI; document the v5 serving configuration
- #204 Multi-rig client: rigs / use / rig add, opencode limits, client-e2e.sh
- #205 client-e2e: retry opencode models on a fresh dir; report thinking
- #206 Refresh docs and the openbeast.ai plan to the 2026-11-17 evening state
- #207 Load the WebUI system prompt in client opencode sessions
- #208 Drop the keyed opencode backup and write atomically on client uninstall
- #209 Preserve llama.cpp build numbers and rollback during engine upgrades
- #210 Keep the Spark serving quickstart with the project
- #211 Swap DeepSeek packs on spark-hydra; serve Mia's EAQ v1.1 -v2 by default
- #212 Spark pair shortcuts: beastup / beastdown / beastglm / beastds
- #213 Label the MobileBuildMCP server mobile-build-tools, like openbeast-tools
- #214 EXL3 playbook and offline intake preflight for spark-hydra
- #215 Client autosync: opencode follows the rig when it switches models
- #216 Spark backup and restore: one backup, N Sparks
- #217 Document offline self-development, the deployed pair and a commands sheet
- #218 Client autosync: run from a copy outside ~/Documents (macOS TCC)
- #219 Docs: offline prerequisite, hub/live-checkout git fixes, DeepSeek campaign switch
- #220 Review 2026-11-18: ark, engines, supply-chain fixes (+ suites run on macOS)
- #221 Client + beast-apps review fixes (2026-11-18): gates, keys, autosync
- #222 Spark ops review fixes: one switch path, locks, safe pack staging, backup/restore, docs
- #223 Validators: ban/lint checks read code, not comments or docstrings (review 1118, finding 4) — do not merge tonight
- #224 Eval integrity (review 1118): sandbox network/answer-key/write hardening, served-model guard, honest infra retry
- #225 Board: DeepSeek-V4.1-Flash (Mia EXL3) 61/71 on v5; #223 validator footnote
- #226 Campaign: per-arm jobs/slots + arm T_j2 (T at --jobs 2, era-neutral)
- #227 harness9: act nudge, partial stats on wall kill, eval fetch guard + arm T2 (era roll)
- #228 Spark backup: fully offline restore (golden DGX OS image, identity, offline rebuild) per the owner's 2026-11-18 decisions
- #229 Back up ~/git (offline hub) and ~/live-aside
- #230 DeepSeek-V4.1-Flash (Mia EXL3) is the Spark pair's default; GLM the alternative
- #231 Board: DeepSeek (Mia EXL3) T2 65/71; campaign arm T3 (4096 cap)
- #232 DeepSeek-V4.1-Flash (Mia EXL3): v5 arm T2 as the default and best setup
- #233 Sealed review: why DeepSeek usually fails 168_linearizability_kv
- #234 harness10: forced-act turn, done-when-verified, planning lines, algo pack; arms U, U_8k, UP, UPA (DO NOT MERGE before T3 launches)
- #235 Docs review 1119-A: Spark runbooks match the live DeepSeek default
- #236 Doc review F: skills/ (Spark pair state, stale eval facts)
- #237 Docs review C (1119): campaign state, Spark serving facts, evals/README
- #238 Docs review G: research index + superseded notes, scratch/extensions/.github fixes
- #239 Docs review 1119 (E): TODO to 2026-11-19, website plan on the DeepSeek default, plan status lines
- #240 Docs review 1119-D: beast-* components, tools, sandbox, egress, SOC2
- #241 Docs review B: map, config keys, hub state, T2 65/71, tool counts
- #242 Docs review final pass: cross-file fixes; seal Zig recipe and old eval rows
- #243 Docs: openbeast.ai update handoff, 2026-11-19
- #244 Board: remove a solution-path detail from the DS-T2 note (seal it)
- #245 beast-hydra: family policy is uncensored-preferred (owner, 2026-11-19)
- #246 Board: DeepSeek (Mia EXL3) seed-noise arm T_s1, 61/71
- #247 Review: engines for Hy4-flash on the two Sparks
- #248 Hy4-flash (NVFP4) on vLLM TP2: staging, serving unit, beast-spark hy4, arm H_T2
- #249 Board: DeepSeek (Mia EXL3) arm T3 (4096 cap), 65/71
- #250 Campaign: UP_8k and UPA_8k arms (8192 cap)
- #251 Docs: openbeast.ai update and upgrade handoff, 2026-11-20
- #252 Report: v5 campaign of DeepSeek-V4.1-Flash (Mia EXL3), interim
- #253 Campaign: correct the UP_8k evidence note
- #254 Board + report: DeepSeek-V4.1-Flash (Mia EXL3) v5 arms U, UP, UPA, U_8k
- #255 Board: scope #223 lint notes to pre-#223 runs; preset recorded as live
- #256 Docs: openbeast.ai update handoff, 2026-11-21 (eight-arm DeepSeek ladder)
- #257 Website handoff 11-21: record the owner's decisions
- #258 weights-download.sh: any model from a Hugging Face URL into one known folder, verified
- #259 v5 board: DS-UP8k and DS-UPA8k; DeepSeek campaign report final
- #260 Eval host container: the v5 harness host on Linux with pinned, root-owned toolchains
- #261 Campaign: arm H_C (GLM's best, arm C) for Hy4-flash, after H_T2
- #262 Dashboard v2: cluster view (head + peers), serving/gate detail, openbeast.ai theme
- #263 beast-spark: staleness warning and unknown-subcommand error
- #264 Tests: fix the 5 eval-host tests that failed on a uv python
- #265 Downloads: stall watchdog (Hy4 hf download + stdlib downloader)
- #266 doctor: gate drift check (:8443 vs EDGE_GATE); setup-tailscale operator hint
- #267 Docs: next-era harness proposals from the 2026-11-22 runs; PYTHONUNBUFFERED for profile.py
- #268 Board: name the exact weights behind every v5 result
- #269 Eval host container: run -- python3 uses the eval venv
- #270 Board: publish every v5 run's token usage
- #271 Dashboard: accurate power draw, windowed averages and trend; adversarial-review fixes
- #272 Board: Hy4-flash (NVFP4) H_T2 60/71 and the RTX 5090 default's L0 39/71
- #273 Review: own EXL3 serving recipes on the Sparks (investigation)
- #274 beast-recipe v1: end-to-end serving recipes for the Spark pair
- #275 docs: beast-recipe across the docs (README, FEATURES, ARCHITECTURE, COMMANDS, SPARK_HYDRA, ENGINES, EXL3_PLAYBOOK, MODEL_CAMPAIGN, TODO)
- #276 Board: Hy4-flash (NVFP4) H_C 55/71, the ablation of HY4-T2
- #277 Double-pass review fixes (p1): cap-alone pairs, HY4-C cap, Hy4 KV, integrity window, docs
- #278 Dashboard v3: overview home, detail pages, history, alerts, events
- #279 Double-pass review fixes (p2): scan attribution, TensorFold 1.3.4, docs, worker commit guard
- #280 Q38U profile: L1/L2 diagnostics (not board rows), integrity scan, report §5
- #281 Campaign: arm Q_T2 (T2 for the RTX 5090 default, one stream)
- #282 Calibration: the rig's eval-host container against the Mac (DeepSeek T2)
- #283 Campaign: arm HG_T2 (Hy4-flash-abliterated Mix-256G GGUF)
- #284 Campaign: record HG_T2 as abandoned
- #285 hy4-vllm: a deliberate stop no longer leaves the unit failed
- #286 TensorFold: native install pin and ark catalog 1.2.7 -> 1.3.4
- #287 GLM: re-pin DFlash2 to Apache-2.0 6cc6c481; A2 4-Spark ring needs no switch
- #288 ark: TensorFold 1.2.10 as a second catalog entry (tensorfold-1.2.10)
- #289 recipe glm53-flash-exl3-native-tp2: lock the DFlash2 drafter at 6cc6c481
- #290 beast-spark: keyed recipe/Hy4 after GLM gets LLAMA_API_KEY back (D2 401 through the gate)
- #291 beast-spark: already-serving recipe syncs the key and starts the command center
- #292 Report: GLM serving window 2026-11-23 (1104 A/B, DFlash2 re-pin, first D2 serve)
- #293 beast-recipe: DENSE_BITS per-family engine env key; GLM D2 recipe at 4-bit dense, 524288, 11.5
- #294 Fix the 90 s command-center stop after a model switch (dashboard SIGTERM re-entry deadlock)
- #295 Eval integrity review fixes: calibration claims, dlsym procedure, ablation exclusions, composite_for
- #296 Review fixes: recipe engines, D2 drafter offline path, TensorFold 1.3.3 in the ark
- #297 Spark ops review fixes: beast-spark ds + exit 3, Hy4 start races, dashboard temp files
- #298 Board: the RTX 5090 default's Q_T2 52/71 (SCORE 75.6, #4), its best row; calibration rescan
- #299 AGENT_PROFILE=qwen38-best: arm Q_T2 as the RTX 5090's default agent setup
- #300 Spark ops: deploys after the GLM UP arm, D2 re-check, DeepSeek back
- #301 Board: the GLM UP control, GLM-UP 56/71 (SCORE 81.9, #3), GLM's best row
- #302 Report V5_GLM_UP §5.1: MDE per contrast (all units 9.5)
- #303 Replay the four 122_gemm_blocked_d dlsym stops under the proposed rule: all PASS
- #304 DeepSeek tuning session 2026-11-23: PARALLEL=8 live, 1M verified (deferred), WebUI plan
- #305 Docs: Strata/Inkling on the 5090, the rig's NVIDIA toolkit, qwen38-best applied, decision log 2026-11-23
- #306 Campaign: arm I_T2 (Inkling 2 Mini Derisked on Basalt, T2 at one stream)
- #307 Docs: Inkling I_T2 launched on Basalt; the engine investigation, ENGINES, decision 11, TODO
- #308 Docs: Basalt v0.5.7 security and supply-chain review
- #309 Campaign: Inkling ablation arms I_T2_s1, I_T2_stock, I_UP8k
- #310 Docs: Inkling ablation queue behind I_T2 (TODO, DECISIONS §12)
- #311 Docs: Project Maya for Inkling 2 Mini on the 5090 (not adopted) + the sandbox DNS fix
- #312 Board: Inkling 2 Mini Derisked on Basalt, INK-T2 49/71 (SCORE 76.5, #4); Qwen3.8 stays the 5090 default
- #313 Inkling ablations: I_T2_s1 (seed replicate, never ranked) and I_T2_stock (53/71, #4); Qwen3.8 stays default
- #314 Stock Inkling 2 Mini on Basalt is the RTX 5090 default: hardened Basalt adapter, profile, inkling-best, switch/rollback
- #315 Inkling I_T3: the improved arm (stock + turns + 16K cap + Basalt #632 patch), the ablations read
- #316 Basalt: commit the 5090 default profile .gitignore dropped (#314); one ignore rule for engine profiles; tracked-profiles guard
- #317 Inkling I_UP8k wrap-up: INK-UP8K 49/71, level with T2; the forced-act turns kept thinking on Basalt
- #318 Review 1124 fixes (evals, docs): sealed-detail leaks, wider integrity scan, outside-load recording, I_T3 status
- #319 Review 2026-11-24: Basalt supply chain + sandbox probe, beast-spark slots/boot-check, clean-tree gate
- #320 Docs: TODO items for the 2026-11-24 review's live-host findings
- #321 ablation: treat served_model_changed as an infra row (review 2026-11-24)
- #322 WebUI: sync the stored connection key (empty model list everywhere); remote-access investigation
- #323 Docs: Rule E amended — v5 prompts and per-unit results are public; solutions, validators, sealed notes never; canary
- #324 Docs: remote-access deploy log and verification matrix
- #325 Board: a context overflow is a model loss (the owner's rule, 2026-11-25)
- #326 Board: I_T3 wrap-up, row INK-T3 52/71 (level with INK-T2-STOCK; the default stays stock)
- #327 Basalt default profile: comment reflects I_T3 (no setting change)
- #328 Docs: SC117 abliterated Inkling 2 Mini (Strata) review and Phase 2 plan
- #329 Fix engine.sh use restarting the old engine; doctor/dashboard on Basalt; record the rig switch
- #330 Rescan the RTX 5090 rig arms with the review-1124 integrity scanner (Q38U-T2 52 -> 51)
- #331 Campaign: arm I_T2_sc117 (SC117's abliterated Inkling 2 Mini on Basalt) + the reproducible transplant pack
- #332 Docs: board-view pairing of INK-T2-STOCK vs Q38U-T2 after the rig rescan
- #333 Board: I_T2_sc117 wrap-up, row INK-T2-SC117 51/71 (SC117's abliterated Inkling on Basalt; level with stock, the default stays stock)
- #334 RTX 5090 default: SC117's abliterated Inkling 2 Mini (owner, DECISIONS-2026-11-25 §7); the stock pack the rollback
- #335 Docs: the reference rig serves the SC117 default (switch evidence)
- #336 Dashboard: per-stream vs aggregate tok/s, incident alerts; head-Spark slowdown report; mstflint_access blacklist
- #337 Docs: per-stream tok/s source on DeepSeek's native engine
- #338 DeepSeek serving: stale prompt-cache prefixes fixed with spill v2; prefill cut-in live
- #339 DeepSeek serving report: 18-request update (cache gain unproven)
- #340 beast-gate: default max_tokens (8192 on the Spark pair) for requests that name none
- #341 Fix three pre-existing main failures (profile rows, ruff, run_tests parity)
- #344 Bump openai to 3.57.0 and fastapi to 0.165.0, with the lock
- #345 Client mode: always run from a copy under ~/.openbeast-client
- #346 beast-video: image to video on the 5090 with Sulphur-3 (experiment)
- #347 beast-video: give the service the engine's real folders
- #348 Docs: beast-video commands in COMMANDS.md
- #349 beast-image: pictures as a second mode of the video service
- #350 beast-image: edit or animate a finished picture in one click
- #351 beast-video: paged feeds, prompt search and a preset catalog
- #352 beast-video: link jobs to a preset only for its own prompt; move results
- #353 beast-video: phone layout, top pager, back to top
- #354 beast-video: storage in the header and a metrics page
- #355 beast-video: a settings page, kept on the rig; 30 results a page
- #356 beast-video: content page, title links home, phone pass
- #357 beast-video: fix squeezed card details on a phone
- #358 beast-video: fixes from the second adversarial review
- #359 beast-video: enhance a finished clip or picture, kept beside the original
- #360 beast-video: tune enhancements, enhance your own picture, a page per result
- #361 beast-video: one Enhanced tab and a menu of versions
- #362 beast-video: three-place nav, back keeps its place, rig readout, preset length
- #363 docs: bring counts, defaults and the beast-video guide up to main
- #364 beast-docs: repair four sources, add the stack's own eleven
- #365 One brand kit for every page OpenBeast serves
- #366 beast-video: sequences (clips chained past 15 s) and a preset's enhancement prompt
- #367 beast-video: enhance a sequence part by part, then join
- #368 beast-artifact: hardening, full-text search, and two reviews' fixes
- #369 docs: record what the reference rig's docs mirror holds
- #370 beast-artifact: the brand kit on the gallery and the page viewer
- #371 beast-diffusion: Continue a finished video, smooth switching, one name
- #372 beast-diffusion: a sequence's prompts one per clip; card rows share a height
- #373 Carry enhanced detail across a sequence's seams
- #374 Show time left on waiting jobs, and add favorites
- #375 Fix four faults on the phone page
- #376 beast-diffusion: Save is the preset panel's main action, always in reach
- #377 Docs: the beast-diffusion runbook for the 5090 rig
- #378 Sparks: spark-os-update, DGX OS updates by tier, drivable over ssh
- #380 spark-os-update: reboot through the post-upgrade driver mismatch
- #381 setup-tailscale: a socket mount needs root, say so
- #382 beast-docs: a URL with a space no longer ends the sync
- #383 Docs and tests: follow-ups from the 2026-12 Spark window
- #384 Client: see and set the reply cap; slot publishes the gate default
- #385 limits.sh: change the reply cap and thinking default live
- #386 CI workflow: list the Spark OS update suite
- #388 beast-diffusion: the page runs without the engine and starts by itself
- #389 Runbook: the rig after the 2026-12-04 system update
- #390 Campaign: arm Q4_T2 (OrcaRouter abliterated Qwen4-35B-A3B on the 5090)
- #391 v5 board: Q4-T2 (OrcaRouter abliterated Qwen4-35B-A3B on the 5090), 53/71, SCORE 75.8
- #392 Campaign: Qwen4 follow-up arms (seed, Q5, stock control, Q8)
- #393 Campaign: Q5 and Q8 arm notes match what is served under the 30 GB rule
- #394 harness11: a tool call cut off by the output cap is a model turn (era roll)
- #395 Docs: the harness11 era is f6f53e9a3829b1fd
- #396 Add speed-normalized and larger-budget arms for both platforms
- #397 v5 board: DS-T2-H11, DeepSeek's T2 on harness11, 61/71
- #398 Give DS-T2-H11 its own arm label so reports still read T2 from DS-T2
- #399 Point agents at the private per-machine device guide
- #400 v5 board: HY4-T2-H11, Hy4-flash H_T2 on harness11, 55/71
- #401 v5 board: Qwen4 seed draw (57/71) and SC117 Q5 (53 scored)
- #402 Campaign: arm T2_s1, the seed repeat of T2
- #403 v5 board: Qwen4 stock Q5 control, 54/71 (SCORE 78.8)
- #404 v5 board: Qwen4 SC117 Q8 build, 52 scored (SCORE 75.8)
- #405 Board: Q4-T2-H11, Qwen4 Mix-33G on harness11 (54/71, SCORE 78.0)
- #406 Board: GLM-T2-H11, GLM-5.3-Flash on DeepSeek's T2 setup (59/71, SCORE 82.8)
- #407 Docs: harness11 ablation ledger in HARNESS_NOTES
- #408 Board: harness11 parity rows Q4Q5-T2-H11 and INK-T2-STOCK-H11
- #409 Board: budget readings (budget_of) and Q4-T2-X2
- #410 Board: HY4-T2-W8 (60/71) and a ledger for host-voided rows
- #411 Docs: failure audits of DeepSeek and Qwen4; correct "no call was cut"
- #412 Board: Q4Q5-T2-X2, the Q5 build at twice the turns and wall
- #413 Board: DS-T2-H11-S1, the seed repeat of DeepSeek T2 on harness11
- #414 Board: Inkling SC117 on harness11 and at twice the budget
- #418 Board: DeepSeek T2 at twice the turns and eight times the wall (DS-T2-H11-X2, 66/71)
- #419 Board: GLM-T2-W8, GLM's T2 at four times the wall (57/71 against 59)
- #420 Board: Q38U-T2-H11, harness 11 parity row for Qwen3.8 on the 5090
- #421 Board: DS-T2-H11-W8, DeepSeek T2 at four times the wall (65/71)
- #422 Board hygiene and the forced-act arm (owner, 2026-12-10)
- #423 Board: DS-T2-H9R, the harness9 code rerun (62/71)
- #424 Board: DS-T2-FA-H11 (64/71), DeepSeek's ranked row; the ablation study draft
- #425 Board: HY4-T2-X2 (Hy4 at twice the turns): 61/71, a budget reading
- #426 Docs: ablation study draft 0.3 (budget, unit by unit)
- #427 Move the llama.cpp pin to v1.1.1
- #428 Docs audit 2026-12-13: study figures, ranked-row prose, counts
- #429 Replace private host names and addresses with placeholders
- #430 Bring three stale test pins up to the board
- #431 Fix ten eval-tooling and engine-script defects from the audit
- #432 Board: Q4ST-T2-H11, Qwen4 on the Strata engine, with the investigation
- #433 Make Qwen4 Mix-33G on llama.cpp the RTX 5090 default
- #434 Serve the Qwen4 default with -ub 128 to stay under 30 GB
- #435 Fix 186 documentation and correctness findings from the deep review
- #436 Add GLM-T2-X2 and Q38U-T2-X2; record the RTX 5090 switch as applied
- #437 beast-den: persistent live terminals and Continue, inside beast-chat (off by default)
- #438 Board: Q4ST-T2-S1, the seed repeat of Qwen4 on Strata (50/71 raw)
- #439 Basalt v0.7.3 on the RTX 5090: port the #588 fix, validated live
- #440 beast-den: the full build (M4-M6), an optional herdr backend, tailnet policy, D5-D11
- #441 DeepSeek-V4.1-Flash-1214 recipes pinned at Mia's 67f7fe4; prefix caching was off at 209f390
- #442 Basalt adapter: fixes from the review of #439
- #443 beast-den: fixes from the adversarial review of #440
- #444 Basalt v0.5.7 vs v0.7.3 speed and full-context peak on the RTX 5090
- #445 Docs: show beast-den everywhere its siblings appear
- #446 Board: DS1214-T2-H11 (DeepSeek-V4.1-Flash-1214, 62/71) and exact DeepSeek variant names
- #447 Board: DS1214-T2-H11-W8, the partial caching-off T2_w8 of DeepSeek-V4.1-Flash-1214 (67/71)
- #448 Board: DS1214-T2-H11-CACHE, the caching-on 1214 T2 rerun (62/71)
- #449 Recipe: mark Mia's 1214 recipe image @67f7fe4 as installed on both Sparks
- #450 Ablation study 0.7: DeepSeek 1214 rows and a cross-tier view
- #451 Looser-harness arms (cap, act nudge, all-loose) for 1214 and Qwen4, with the binding-limit audit
- #452 DeepSeek-V4.1-Flash-1214 recipes pinned at Mia's 3f1096c (v1.4.1)
- #453 Campaign: Qwen4 wave-2 arms on the RTX 5090, improvement protocol, Inkling port arms
- #454 Efficiency (estimated): mean ± SD per solved question on every board
- #455 Board: DS1214-T2-H11-CACHE-W8, the caching-on T2_w8 of DeepSeek-V4.1-Flash-1214 (63/71)
- #456 DeepSeek-V4.1-Flash-1214 recipes pinned at Mia's e3eaf5b (v1.4.2)
- #460 Board: DS1214D-T2-H11-CACHE-V141, DeepSeek-V4.1-Flash-1214-DERISKED T2 (65/71)
- #461 budget-schedule: a per-turn thinking/cap proxy, and the T2_rb / T2_ar arms
- #462 Spike: best-of-k with self-test selection around the unchanged runner
- #465 Board: Qwen4 looser-harness arms (control, 32K cap, nudge off), 54/71 raw each
- #466 Board: drop a '/' from Q4-T2-H11-UB64's note (it split the runs table)
- #467 Spike: foreign-harness reference rows (mini-swe-agent, OpenCode, omp)
- #468 Docs: harness landscape report (omp, the guide, outside harnesses, five spikes)
- #469 Add the turn-economy hint pack and the Q4_T2_turnhint arm
- #470 Ablation study 0.8: the rows since 0.7, by axis, and the queue
- #471 Board: efficiency as generated tok/s per solved question, median (IQR)
- #472 Board: Q4-T2-C16-H11 (Qwen4 16,384-token cap, 55/71 raw), audit, backfill checklist
- #473 Board: DS1214D-T2-H11-CACHE-V142-W8, DERISKED T2_w8 on recipe v1.4.2 (67/71)
- #474 Board: DS1214D-T2-H11-CACHE-V142, DERISKED T2 on recipe v1.4.2 (63/71)
- #475 Board: Q4-T2-LOOSE-H11 (Qwen4 all-loose bundle, 57/71 raw), audit
- #476 Board: Q4-T2-J4-H11 (Qwen4 wave-2 control, four units at once, 52/71), audit
- #477 Board: Q4-T2-J4-T10-H11 (Qwen4 wave 2 at temperature 1.0, 52 raw, 51 scored), audit
- #478 Board: list Q4-T2-J4-T10-H11 as a serving repeat (follow-up to #477)
- #479 Board: DS1214-T2-H11-CACHE-V142, stock 1214 T2 on recipe v1.4.2 (63/71)
- #480 Board: surface each model's highest reading at any budget
- #481 Board: Q4-T2-J4-FA-H11 and its repeat (Qwen4 forced act at four units, 56 and 55 raw), audit
- #482 Metrics audit 2026-12-18, part 1: repo docs, report blocks, efficiency figures
- #483 Board: Q4-T2-J4-RB-H11 (Qwen4 cap 16,384 + server thinking budget 8,192, 55 raw)
- #484 Docs: the metrics audit log of 2026-12-18
- #485 Board: Q4-T2-J4-AL-H11 (Qwen4 four units + the three planning lines, 53 raw)
- #486 Board: DS1214-T2-H11-CACHE-V142-W8, stock 1214 T2_w8 on recipe v1.4.2 (66/71)
- #487 Board: Q4-T2-J4-REX-H11 (Qwen4 four units, reasoning effort xhigh, 54 raw)
- #488 Add arm Q4_T2_fa: the forced-act turn on Qwen4 at one stream
- #489 Board: rank only settings that work on every model served
- #490 eval-netlock: loopback-only network for the rig's eval-host containers (host rule, no era move)
- #491 Board: Q4-T2-J4-NOTH-H11 (Qwen4 four units, thinking off, 43 raw)
- #492 Pin stock DeepSeek-V4.1-Flash-1214 recipe at Mia's e3571c7 (v1.4.5)
- #493 Board: REX 122_gemm_blocked_d replayed on Linux, verdict PASS
- #494 Board: tag DS-T2-FA-H11 model_specific; DS-T2 ranks #1 again
- #495 Shellcheck evals/proxies; register schedule_policy in the budget-arm test
- #496 Board: Q4-T2-J4-H11-S1 (Qwen4 four-unit control, seed repeat, 54 raw)
- #497 Wave-2 bar in unit flips: evals/wave_bar.py and the re-read arms
- #498 Docs: map the 1214 cache folders, keep the 67f7fe4 caches, D1-D4
- #499 Wave-2 report: Q4J_combo under the flip rule
- #500 Board: Q4-T2-J4-COMBO-H11 (Qwen4 wave-2 candidates together, 48 raw)
- #501 Record the late 2026-12-18 calls: kv_f dropped, caches purged, fa cancelled
- #502 Board: DS1214-T2-H11-CACHE-V142-W8-C32, stock 1214 T2_w8_c32 on recipe v1.4.2 (64/71)
- #503 Board: Q4-T2-BO3-H11, Qwen4 best-of-3 on T2 at one stream (53/71)
- #504 Board: DS1214-T2-H11-CACHE-V145, stock 1214 T2 on recipe v1.4.5 (62/71)
- #505 Board: Q4-T2-TURNHINT-H11, Qwen4 T2 with the turn-economy hint (50/71)
- #506 Board: Q4-XH-MINI-TOOL, the first foreign-harness reference row (48/71)
- #507 Docs: drop the sealed 168 design from the C32 row's wording
- #508 Board: Q4-XH-MINI-TEXT, the second foreign-harness reference row (46/71)
- #509 Board: DS1214-T2NN-H11-CACHE-V145, 1214 T2 without the act nudge (65/71)
- #510 Board: Q4-XH-OPENCODE, the third foreign-harness reference row (52/71)
- #511 Board: Q4-XH-OMP, the fourth foreign-harness reference row (47/71)
- #512 Board: DS1214-T2C32-H11-CACHE-V145, stock 1214 T2_c32 on recipe v1.4.5 (58/71)
- #513 Wave-3 audit: the first auditor finished; add its late root causes
- #514 Docs: where we left off on 2026-12-20
- #515 Board: 1214-DERISKED is the Spark pair default and #1
- #516 Spark pair default: DeepSeek-V4.1-Flash-1214-DERISKED (beast-spark dsd), 1017 the rollback
- #517 Client: name a venv whose Python was removed, and print the fix
- #518 LEFT-OFF 2026-12-20: DERISKED serves on Mia recipe v1.5.2, boot default set
- #519 Client: keep a retired model id as an alias to the served model
- #520 beast-gate: repair DeepSeek DSML tool calls that leak into reply text
- #521 beast-gate DSML repair: map an unoffered tool name to the tool it means
- #522 beast-noca: run NVIDIA NOCA from the Mac on our models via beast-gate
- #523 beast-noca doctor: do not stop when lsof finds nothing on :8090
- #524 beast-noca install: the CLI first, brew steps last and never fatal
- #525 OpenCode: tok/s in the sidebar and prompt footer via a TUI plugin
- #526 Spark pair: vision on for DERISKED (beast-noca), measured against the floor
- #527 local-tools: start the checkout's tool server with a Python that has mcp
- #528 openbeast-lsp: language servers for OpenCode 2.x through a read-only Serena
- #529 beast-noca: prefer Colima; doctor refuses a Docker engine too old for OpenShell
- #530 beast-gate: inline local $refs in tool schemas (TensorFold cannot force them)
- #531 beast-gate schema pass: drop string patterns not anchored at both ends
- #532 beast-gate schema pass: required properties first (the grammar keeps schema order)
- #533 Board: DS1214D-T2-H11-CACHE-V152, DERISKED T2 on recipe v1.5.2 (65/71)
- #534 beast-noca run: a pause with no open question is not "waiting for you"
- #535 xharness: omp reference arms on the Spark default (T2 cap and 32K)
- #536 xharness seal: deny name resolution, keep loopback by IP
- #537 xharness: seal the harness on Linux, cap the rig XH container
- #538 Board: DS1214D-T2NN-H11-CACHE-V152, DERISKED T2_nn on v1.5.2 (63/71)
- #539 TODO: T2_loose on v1.5.2 is queued behind the omp arms
- #540 Board: DS1214D-XH-OMP-V152, omp on the Spark default (59/71)
- #542 TODO: runner DNS seal fix approved for the era roll
- #543 v5 board: LANG over every multi-language task, new order, confidence tiers
- #544 Solve-rate campaign plan: uncertain sets, headline spec, queue
- #546 Qwen4 flaky-set baseline: report, noise floor, scan fixes
- #547 Keep relay handler alive on a late settle after unit teardown
- #548 xharness relay: serialize stats writes (the real cause of #547's crash)
- #549 Board: DS1214D-XH-OMP-C32-V152, omp at a 32K cap on the Spark default (61/71)
- #550 Reword a C32 integrity line the website leak guard matched
- #551 Docs: omp 8K row SCORE is 80.5 under the #543 LANG rule
- #552 Solve-rate: zero the coverage floor in written sub-manifests
- #553 Board: DS1214D-T2LOOSE-H11-CACHE-V152, DERISKED T2_loose on v1.5.2 (67/71)
- #554 Review Mia's 1214 recipe v1.6.1; queue the DERISKED upgrade
- #558 xharness: pin omp 19.8.14 (length-stop fix), add XH_OMP198_DS1214D
- #559 beast-gate: the tool-schema pass is off by default, on per serve
- #560 Solve rate of the Spark default (1214-DERISKED): E 64.2 of 71
- #561 Board: expected solve rate beside the v5 ranking
- #562 Add Qwen4 omp 19.8.14 arms for the flaky-set rerun
- #563 Board: DS1214D-T2-H11-CACHE-V161, DERISKED T2 on recipe v1.6.1 (64/71)
- #564 Spark default: DERISKED serves on Mia's 1214 recipe v1.6.1
- #565 Board: DS1214D-XH-OMP198-V161, omp 19.8.14 on the Spark default (59/71)
- #566 Docs: record the filed omp length-stop follow-up (omp issue 24312)

</details>
