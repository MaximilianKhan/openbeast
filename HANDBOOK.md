# OpenBeast handbook

[Quick start](README.md) · [All guides](docs/README.md) · [Commands](docs/COMMANDS.md)

[Feature catalog](#what-ships) · [Installation](#install) · [Daily use](#using-the-stack) · [Tools](#the-beast-family)

[DGX Sparks](#serving-from-dgx-sparks-spark-hydra-) · [Architecture](#architecture) · [Remote access](#remote-access-tailscale) · [Comparisons](#why-openbeast)

[Models](#models) · [Benchmarks](#evals--benchmarking) · [Requirements](#requirements) · [Documentation](#documentation)

[Releases](#releases) · [Uninstall](#uninstall) · [Credits](#credits-standing-on-the-shoulders-of-giants) · [License](#license)

[![CI](https://github.com/MaximilianKhan/openbeast/actions/workflows/ci.yml/badge.svg)](https://github.com/MaximilianKhan/openbeast/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

GitHub Actions is off since 2026-11-17, so the CI badge shows the last run before then; the checks run locally ([CONTRIBUTING.md](CONTRIBUTING.md#ci-is-off-check-locally-before-merging)).

**Your own private AI workstation: frontier-class models, a full agent tool
suite, and secure access from anywhere, running entirely on your hardware. No
cloud model, no API keys: inference never leaves hardware you own.**

Most local-model tools stop at "chat with a model." OpenBeast is the whole
stack, and unlike the runners and stacks compared below, it **measures** what
it ships: an
OpenAI-compatible model server tuned to your card, an autonomous agent with a
19-tool arsenal, a browser chat UI *and* a terminal coding agent, a phone
console for the rig's own long jobs, publishable pages, a compiler in the
agent loop, one-command encrypted remote access, family-grade multi-user
permissions, and an install path that works with the network cable unplugged.
Every model on the board earned its place in a reproducible eval on one of the
two hardware classes measured so far (an RTX 5090 and a pair of DGX Sparks),
single seed per row; the run-to-run noise the board's tiers allow for and,
for the Spark default, a five-seed solve rate are published with it.

> **4× DGX Spark**
> Four-Spark v5 benchmarks and recommended system configurations are coming soon.
> [Four-Spark serving](docs/MIA4.md) is available now. See the
> [stream measurements](docs/SPARK_PROFILES.md) for throughput and latency.

**One GPU box, every device you own.** Install the **rig** on the machine with
the graphics card, then install the **client** on any laptop (no GPU, no
weights). It runs the same agent and the same 19 tools against *its own* files,
with only the thinking crossing your private tailnet. Your laptop stays a
laptop; your rig does the reasoning. **Outgrowing one card?** Point the same
stack at a vLLM or TensorFold server spanning two NVIDIA DGX Sparks, and bring
up checkpoints nobody has seen before with tooling that inspects, pins, verifies
and conformance-tests them first.

Think of it as **LazyVim for local AI.** The raw components (llama.cpp, Open
WebUI, SearXNG) are powerful but fiddly to assemble and tune; OpenBeast is the
curated, opinionated, batteries-included distribution that wires them into a
workstation that just works, out of the box.

<!-- TODO(max): hero screenshot or GIF here — WebUI chat with a tool call in
     flight is the money shot. `docs/assets/` is the intended home. -->

## What ships

[Back to chapters](#openbeast-handbook) · [Latest release notes](docs/RELEASE_NOTES_v2.2.0.md)

Everything below is on by default unless marked **opt-in**; opt-ins are one
line in `openbeast.conf` unless configured separately on the client.

| | What it is | Since |
|---|---|---|
| **The rig** | llama.cpp serving the biggest model your GPU holds, MTP speculative decoding, Open WebUI, private SearXNG, the identity tool server (RBAC, per-user shards, audit; added in v1.1), health-monitored daemon with fast boot and model-load rollback | v1.0 |
| **beast-slot** 🎰 | Client mode: run OpenCode with 19 MCP tools or Oh My Pi with native project tools on a Mac or Linux laptop. The rig handles inference. `/api/slot` publishes what the rig is really serving. Since #204 one client knows several rigs: `openbeast-client rigs` lists them, `use <rig>` switches OpenCode, the tools and search in one atomic step, and each rig's context window comes from its `/api/slot` | v1.1 · v2.0 |
| **beast-gate** 🛡️ *opt-in* | Identity-aware inference edge: per-device keys, OpenAI-route allowlist, rate + in-flight caps, an inference audit trail | v1.1 |
| **beast-assist** 🔧 *opt-in* | The compiler joins the agent loop: every source-file write gets the language's real checker verdict pushed back into the tool result | v1.2 |
| **beast-artifact** 🎨 *opt-in* | A durable, versioned URL for anything the model renders (reports, dashboards, small tools), served from an opaque-origin sandbox under CSP. Since v1.7: one `rig` owner for everything the rig publishes, admins, pin/tag/share/delete from a phone, version pruning and opt-in retention, a paged and searchable gallery, links back to the session that made a page | v1.3 · v1.7 |
| **[Oh My Pi](docs/OMP.md)** · opt-in | Use a registered rig from the terminal. Search via SearXNG, use project tools and OpenBeast skills, and opt into stream-limited helpers. Choose read-only, interactive approval or explicit auto-approval. | v2.2.0 |
| **[beast-refresh](docs/BEAST_REFRESH.md)** · opt-in | Observe changes to the Ark catalog, docs, language packs, assist inputs and software pins every midnight Pacific. One Mac or Linux host records the report without reserving a GPU. | v2.2.0 |
| **[beast-operator](docs/BEAST_OPERATOR.md)** · opt-in | **New in v2.2.0** · [v2](docs/BEAST_OPERATOR_V2.md) lets local workers recruit helpers, ask questions and test changes in disposable Mac guests. You keep the plan and the final review. [Try the dispatch simulator](https://openbeast.ai/beast-operator/) | v2.2.0 |
| **[beast-watch](docs/BEAST_WATCH.md)** 📊 *opt-in* | Check the serving queue, compare GPU history and inspect both paths on each hop of a four-Spark ring from a phone or desktop. Ask your local model about the readings when a stream is free. | v2.1.0 |
| **beast-chat** 📱 *opt-in* | Watch and steer the rig's own sessions from a phone: live transcripts that reattach by byte offset, `say` to a running agent, stop it, start a job. Since v1.7: a new-session sheet with presets, pause/resume, an installable PWA, push notifications through an ntfy extension, transcript export to beast-artifact, a rig status strip | v1.4 · v1.7 |
| **beast-den** ⌨️ *opt-in* | Persistent terminals and multi-turn agents from any device, inside beast-chat (no port of its own): a shell, OpenCode, an allowlisted CLI agent or a log watcher keeps running when every viewer leaves, and the phone console, `openbeast-client den attach` or `scripts/den.sh attach` picks it up again. Held by tmux (or, optionally, a pinned herdr-core); **Continue** gives a finished agent a follow-up turn. Separate `den` / `den-read` scopes, device classes (laptop, phone, server), Spark memory controls, OpenCode's service behind the den gate, an optional isolated mode, an eval-arm lock, a tailnet policy checker. Built and tested off the hosts; off by default and deployed nowhere yet ([docs](docs/BEAST_DEN.md)) | v2.0 |
| **beast-lang** 📚 | The offline language library: acquired docs, the installed toolchain introspected as ground truth, every claim compile-verified, a `language_reference` tool, (opt-in, `BEAST_ESCALATE`) a compile error that arrives with its confirmed fix, and the measured zig 0.16 awareness pack handed to agents on zig tasks (`LANG_PACK_CONTEXT`) | v1.5 · v1.7 |
| **beast-docs** 📗 | Current Apple (SwiftUI, UIKit, Swift, Xcode, App Review) and Android (Compose, Kotlin, AGP) developer docs, plus the docs of the tools the stack itself runs on (OpenCode, llama.cpp, vLLM, ComfyUI, FastAPI, Open WebUI, MCP, Docker, DGX Spark, Hugging Face Hub, SearXNG; 26 sources in all), mirrored offline from the publishers' own DocC JSON / markdown / HTML, every answer stamped with its URL and fetch date; live fetch when online, island-aware; a `platform_docs` tool and `scripts/docs.sh` ([docs](docs/BEAST_DOCS.md)) | v2.0 |
| **beast-apps** 🧰 | A capability catalog for external apps (Xcode / iOS Simulator, Gradle + adb, mobile UI driving, Blender, Figma, 3D printers, ROS) through pinned MCP servers: `scripts/apps.sh check` probes what is installed and prints the exact fix, `enable` merges a passing server into opencode (v1 or v2 config) with a backup, `refresh` notices upstream changes ([docs](docs/BEAST_APPS.md)) | v2.0 |
| **beast-diffusion** 🎬 *experiment* | One service, one page, one queue on the 5090, in place of the LLM while it runs: clips with sound from a picture and a prompt (Sulphur-3), pictures and picture edits (Qwen-Image 2.1), and an enhancement pass that redraws a finished result sharper and larger beside its original (LTX-2.5). A prompt catalog with versioned presets, feeds with search, metrics on time and storage, settings kept on the rig, and a phone layout. Tailnet only ([docs](docs/BEAST_DIFFUSION.md)) | v2.0 |
| **Air-gap ready** 🔌 | `OFFLINE=true`, a hash-pinned Python lockfile with a wheelhouse, and a signed offline bundle: build it connected, install it from a USB stick | v1.5 |
| **beast-island** 🏝️ | Runtime offline mode for a power outage: the rig notices the internet is gone (about 90 to 120 s), web tools answer "offline" at once instead of stalling, and everything else keeps running locally. A launch with no route boots islanded; `./start.sh -d --offline` forces it | v1.8 |
| **spark-hydra** 🐉🐉 *opt-in* | Two DGX Sparks serve DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on TensorFold across two ConnectX-7 rails, thinking on: the default since 2026-12-20 (Max), #3 by machine SCORE and #1 under the historical tier policy with a 5-seed estimate (⑤ 91.5, 64.2/71 passed, with the shipped agent setup, `AGENT_PROFILE=deepseek-best`, arm T2; its board run is the v1.4.1 run, DS1214D-T2-H11-CACHE-V141, 65/71, SCORE 94.9; on Mia's two-Spark recipe v1.6.1, which it serves since 2026-12-24, the same T2 read 64/71 at SCORE 90.8, DS1214D-T2-H11-CACHE-V161, inside the 90% range of its expected solve rate). DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the default from 2026-11-18 to 2026-12-20, is #1 by machine SCORE and #3 under the tier policy by the mean of its two T2 runs (92.3) and stays the pair's rollback; DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) is #2 with one run, 65/71 at SCORE 93.2; all three are one tier, where a statistical tie goes to the shipped default. The command center and authenticated client gateway run on spark-1. GLM-5.3-Flash (1,048,576-token window) is staged as the alternative, one command away. [Spark runbook](docs/SPARK_HYDRA.md#quickstart) | v1.9 |
| **beast-campaign** 🧪 | A GPU lease so two measurements cannot share the card, an eval *era* hash so rows from different code are never compared as if they were the same, and a harness that refuses to bank an infrastructure failure (a dead server, an exhausted thread pool, a full disk) as a model failure | v1.5 |
| **Multi-engine inference** 🟩 *opt-in* | `INFERENCE_BACKEND=vllm\|tensorfold`: the whole stack (WebUI, tools, agents, gate, `/api/slot`) talks to a vLLM or TensorFold server, e.g. tensor-parallel across two DGX Sparks. Any new checkpoint is inspected, pinned by commit, sha256-locked and conformance-tested before OpenBeast uses it | v1.6 |
| **Engine plane** ⚙️ | `scripts/engine.sh`: list, swap, install, update, pin and roll back llama.cpp, Basalt, vLLM or TensorFold with one command, every install verified and every one with an offline path (`stage` on a connected box, `install --from` on a closed one); one adapter file per engine ([docs](docs/ENGINES.md)) | v2.0 |
| **beast-recipe** 📜 | OpenBeast's own end-to-end serving recipes for 1 to 8 DGX Sparks (one rank each): `scripts/beast-recipe.sh init` turns any Hugging Face model (or a local folder) and a Spark count into `recipes/<name>/recipe.env`; `plan` gives the memory fit per Spark, the engine and why, TP/EP, drafter options with their licences, KV, a verdict (SERVABLE-NOW / SERVABLE-WITH-WORK with the gap list and effort / NEEDS-MORE-HARDWARE with how many Sparks and why / BLOCKED) and every command end to end; `engine`, `stage`, `up`, `check`, `adopt` and `rollback` apply it through the tools OpenBeast already has (`beast-spark <name>` switches). Dry run by default, `--run` acts, `--json` everywhere. Nine worked examples in `recipes/`; the Spark pair's default serves through one of them, the adopted recipe `dsv41-1214d`, since 2026-12-20, and the plans `init` generates for new models are tested off-hardware ([docs](docs/BEAST_RECIPE.md)) | v2.0 |
| **beast-hydra** 🐉 + **beast-instinct** 🧿 *opt-in* | `HYDRA=true`: one router on `:8095` in front of the rig's engine and any tailnet engines, choosing per request by the `model` field, with health checks and failover before the first byte; every consumer (WebUI, gate, agents) goes through it. `INSTINCT=true`: a calibrated decision service on `:8094` that hydra and the router can consult, shadow-only until a decision passes its gate, and deciding on a full 27B (the rig's own now, Open-Jev-27B on its own GPU next). The fleet policy is uncensored-preferred (Max, 2026-11-19): stock models such as the Spark pair's rollback, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), may serve, and at equal priority hydra tries an uncensored model first. `family_policy = "uncensored-only"` restores the strict rule ([BEAST_HYDRA.md](docs/BEAST_HYDRA.md#family-policy)). Tested against simulated fleets, not yet on the Sparks | v1.7 |

Walkthroughs for the v1.1–v1.5 features → [docs/TUTORIALS.md](docs/TUTORIALS.md).
Capability breakdown through v1.5 → [docs/FEATURES.md](docs/FEATURES.md).
v1.6–v1.9 → [BEAST_HYDRA.md](docs/BEAST_HYDRA.md),
[BEAST_INSTINCT.md](docs/BEAST_INSTINCT.md),
[SPARK_HYDRA.md](docs/SPARK_HYDRA.md).

## Install

[Back to chapters](#openbeast-handbook)

OpenBeast runs in **two roles**, and the same repo does both:

| | 🖥️ **The rig** (server) | 💻 **A client** |
|---|---|---|
| Runs on | a machine with an NVIDIA GPU | any Mac or Linux laptop, **no GPU** |
| Downloads model weights | yes (~20 GB) | **no** |
| Where the model runs | here | on the rig, over your tailnet |
| Where `bash` / file edits run | here | **on the laptop, against its own files** |
| Install | `./bootstrap.sh` | `./scripts/setup-client.sh` |

You don't need both. Run the rig on its own and use it from any browser, or
install **only** the client if someone else is hosting the rig.

### 🖥️ The rig (one command)

```bash
git clone https://github.com/MaximilianKhan/openbeast && cd openbeast
./bootstrap.sh
```

Needs Linux, an NVIDIA GPU with at least 24 GB VRAM, Docker, and ~25 GB of
disk for the weights directory (the 19.5 GB llama.cpp default weight), plus
the llama.cpp build and Docker's own space for the container images; an RTX
5090 that also fetches its 33.1 GB default needs about 60 GB in all. The
shipped contexts are measured on a 32 GB RTX 5090; on a 24 GB card
`serve.sh` scales the default model's context from 262K down to about 57K
(computed from the scaling formula, not measured on a 24 GB card).

`bootstrap.sh` detects your GPU, builds llama.cpp, installs the hash-pinned
Python closure, downloads the llama.cpp default model (Qwen3.8 27B Uncensored
MTP Q5, the fallback on an RTX 5090), and launches the full stack with
**all tools wired and no login wall** — the complete demo, out of the box. It
checks the heavy prerequisites (NVIDIA driver, CUDA, Docker) and tells you
exactly what to install if anything's missing.

- **Check first:** `./bootstrap.sh --preflight` runs every prerequisite check
  read-only and prints a ✓/✗ report — nothing installed, nothing written.
- **Just want to chat?** `./bootstrap.sh --minimal` sets up the model server
  only (no Docker, no tools); point any OpenAI-compatible client at
  `http://localhost:8080/v1`.
- **No internet on the rig?** Build a bundle on a connected box and carry it
  over — see [Air-gap](#air-gap--the-rig-that-never-sees-the-internet-).
- **On your phone, securely?** `./scripts/setup-tailscale.sh` puts the stack on
  your private tailnet with automatic HTTPS in ~5 minutes ([below](#remote-access-tailscale)).
- **On an RTX 5090?** Its default model is **Qwen4-35B-A3B abliterated** (OrcaRouter's Mix-33G GGUF) on
  llama.cpp at 262,144 context (since 2026-12-14), a second step after bootstrap, offline-capable:
  `scripts/fetch-weight.sh Qwen4-35B-A3B-abliterated-Mix-33G.gguf` (33.1 GB, verified against its pin),
  then `scripts/engine.sh use default` and `AGENT_PROFILE=qwen4-best`
  ([INSTALL.md](docs/INSTALL.md#rtx-5090-the-default-model-qwen4-35b-a3b-abliterated-mix-33g-on-llamacpp)).
  It peaks at 29,616 MiB of the card (live, a 256K prompt), so it serves alone. The faster, roomier profile and the rollback is
  **Inkling 2 Mini with SC117's abliteration** on the Basalt engine (the default until then):
  `scripts/engine.sh use basalt --profile inkling2-mini-sc117` and `AGENT_PROFILE=inkling-best`
  ([INSTALL.md](docs/INSTALL.md#rtx-5090-the-rollback-and-speed-profile-inkling-2-mini-sc117-abliterated-on-basalt)).
- **Already installed?** `git pull --ff-only` updates OpenBeast itself.
  `./scripts/update.sh` is a different thing: it moves the upstream pins
  (llama.cpp, container images, Python deps) and rewrites tracked files
  ([`docs/UPDATING.md`](docs/UPDATING.md)).
- **Something off?** `./start.sh doctor` diagnoses config, security posture,
  supply-chain pins, drive wear and every service in one pass.
- **Leaving it running?** `./start.sh` installs a daily user timer
  (`openbeast-logrotate.timer`, no sudo) that keeps `stack.log` and the audit
  trails in `.run/` bounded, whenever a systemd `--user` manager is present.
  `LOGROTATE_AUTOINSTALL=false` in `openbeast.conf` opts out;
  `./scripts/logrotate.sh --install` does it by hand. Agent transcripts are
  kept forever unless you set `AGENT_LOG_RETENTION_DAYS`.

The full walkthrough — prerequisites, per-distro toolchain, GPU/driver notes,
every model — is in **[docs/INSTALL.md](docs/INSTALL.md)**.

### 💻 A client (use a rig from your laptop)

Turns any Mac or Linux machine into a full OpenBeast workstation with **no GPU
and no model download**. OpenCode and Oh My Pi (OMP) run commands and edit files
on the laptop. The rig receives the conversation, which can include file
contents and command output, and generates the response.

| Choose a client | Start here | Where work happens |
|---|---|---|
| [Oh My Pi](docs/OMP.md) | `openbeast-client omp` | Apple silicon or Linux x86-64/ARM64. Local project tools, session metrics and five OpenBeast lookups including SearXNG when configured. You approve edits and shell commands by default. |
| [OpenCode](docs/INSTALL.md#opencode-terminal-coding-agent) | `opencode` | Local terminal with the full 19-tool OpenBeast MCP server over stdio. |
| Command-line agent | `openbeast-client agent "explain this project"` | The autonomous runner works in your local directory. |
| Open WebUI | Open the rig’s chat URL | The rig runs tools under your WebUI account. |
| [beast-chat and beast-den](docs/BEAST_DEN.md) | Open the enabled console in a browser | Monitor jobs from a phone or desktop. Optional persistent terminals run on the console host. |
| IDE or API client | Point the client at the rig’s OpenAI-compatible `/v1` endpoint | The rig serves inference. Your client supplies its own tools. |

**Requirements:** `git`, `curl`, Python ≥ 3.11 (stock macOS ships 3.9 — install
a newer one with Homebrew or python.org), [OpenCode](https://github.com/sst/opencode)
if you choose that terminal, and [Tailscale](https://tailscale.com) running
and joined to the tailnet the rig is on. No GPU. No CUDA. No Docker (unless you
want `--local-search`).

```bash
git clone https://github.com/MaximilianKhan/openbeast && cd openbeast
./scripts/setup-client.sh                          # auto-detects a rig named "beast"
./scripts/setup-client.sh --host rig.tailnet.ts.net   # …or name it explicitly

openbeast-client status                            # what the rig is actually serving
```

**On the rig first.** The client reads the rig's `/api/slot`, so the rig must
have the dashboard extension on and its slot and SearXNG published on the
tailnet, and, if beast-gate is on, this device enrolled before you install (the
gate fails closed). The commands are in
[INSTALL.md, Rig side first](docs/INSTALL.md#rig-side-first); the default name
`beast` above is the tailnet name `setup-tailscale.sh` gives a rig unless
`TS_HOSTNAME` says otherwise.

**Someone else hosting?** This is a first-class path — you need no GPU and no
weights, only an invite to their tailnet. Point `--host` at their machine's
tailnet FQDN, adding `--api-key-stdin` (then paste the key) if they've keyed
the rig or enrolled your device. **[Full walkthrough, including the trust model you should
understand first](docs/BEAST_SLOT.md#using-someone-elses-rig).**

> **Read that trust model before joining a rig you don't own.** Your agent
> executes the tool calls the rig's model emits, so a rig owner you don't trust
> can reach your files through the agent loop. Joining someone's rig is closer
> to giving them a shell than to using a hosted API.

Two flags worth knowing: `--local-search` runs SearXNG on the laptop instead of
using the rig's, and `--uninstall` tears down client mode (your OpenCode
settings, your checkout, and agent transcripts survive).

> **On a VPN?** NordVPN and similar clients sever tailnet routing. If the rig is
> unreachable from the laptop but healthy locally, quit the VPN first —
> see [Remote access](#remote-access-tailscale).

## Using the stack

[Back to chapters](#openbeast-handbook)

**On the rig:**

```bash
xdg-open http://localhost:3000      # browser chat (Open WebUI)
opencode                            # terminal coding agent (run from this checkout; its config is project-local)
./agent.sh "add tests for auth.py"  # autonomous background agent
./scripts/job.sh run --title "nightly sweep" -- bash my-campaign.sh
                                    # a long job, tracked, stoppable from your phone
```

Daemon controls: `./start.sh -d` (background), `./start.sh --status`,
`./stop.sh`, `./start.sh doctor`. No internet (power outage, router dark)?
`./start.sh -d --offline` boots in [island mode](docs/BEAST_ISLAND.md); a
plain `./start.sh -d` also islands by itself when the internet drops. Pick a specific model with
`./start.sh serve-<model>.sh`, or set your default via `SERVE_SCRIPT` in
`openbeast.conf`.

opencode keeps every session in one database, in the same place on the rig and
on a Mac (`~/.local/share/opencode/opencode.db`). `./scripts/opencode-sessions.sh`
shows them all per project, and `… clear` (a dry run until `--go`) removes them
safely: it refuses while opencode is running, backs up first, deletes through
opencode's own cascade, and then reclaims the space. `--dir` limits it to one
project. It drives opencode 1.x and refuses on 2.x, which has no `opencode db`
([REFERENCE.md](docs/REFERENCE.md)).

**On a client** — same agent, same tools, acting on *this* machine's files:

```bash
opencode                                   # tools run here, thinking runs on the rig
openbeast-client omp install              # optional pinned Oh My Pi terminal
openbeast-client omp doctor               # verify enrollment and available streams
openbeast-client omp                      # interactive, ask before writes and shell
openbeast-client omp --vision             # for a rig that accepts image input
openbeast-client agent "refactor utils.py" # autonomous agent, local files
openbeast-client status                    # rig's real model, context, busy slots
openbeast-client rigs                      # every registered rig, * = active
openbeast-client use <rig>                 # switch OpenCode, tools and search to another rig
openbeast-client update                    # git pull the client's copy, reinstall pinned deps, refresh models
```

**On your phone:** the chat UI is a PWA ("Add to Home Screen"), and with
beast-chat published, `https://<rig>:8445` is a console for every agent and job
the rig is running — attach to the live transcript, tell an agent something
mid-run, stop it. With beast-den on (`BEAST_DEN=true`, off by default), the
same console also holds persistent terminals and gives a finished agent a
follow-up turn ([beast-den](docs/BEAST_DEN.md)).

The rig stays the full command center — browser UI, tools, agents, all of it.
What it gives up is exclusivity: on the single-slot MTP default a client's long
generation queues ahead of the owner's own turns (llama.cpp has no per-user
fairness or preemption). Fine for one person across their devices; worth
knowing before you hand out keys.

Built for the long haul: the daemon runs in a memory-capped systemd scope with
a health-monitored watchdog that knows a *loading* model from a dead one (a
model only counts as up once it answers `ok`, so **model-load rollback**
actually fires on a load that dies), **fast boot** (chat on a 0.6B bridge while
the big model loads), reasoning control (per-request toggle + global budget),
and a hot-pluggable [extension system](extensions/README.md).

## The beast family

[Back to chapters](#openbeast-handbook)

### beast-assist 🔧 — the compiler joins the agent loop

*(v1.2.0, opt-in: `BEAST_ASSIST=1`.)* Every `write_file`/`edit_file` of a source
file runs the language's real checker (zig full-Sema, rustc, `go vet`, gcc/g++,
py_compile, shellcheck) and pushes its diagnostics into the tool result — the
model learns *at write time* that its stale-stdlib call won't compile, instead
of at the end, or never. Non-source files never touch a checker, missing
toolchains no-op silently, and per-write latency is recorded into run
provenance.

**The honest results** (a two-day, seven-cell pre-registered A/B; full numbers
in [`docs/LANG_AWARENESS_PLAN.md`](docs/LANG_AWARENESS_PLAN.md)): the mechanism
replicated on both tested models with zero regressions, and the suite-level
effect is small — a few net tasks, inside the run-to-run churn floor we measured
three times. It ships because it is free when idle, token-saving when active,
and provably harmless; the default stays off until the follow-on arms measure a
decisive effect. The follow-on arm (a zig "awareness pack" of verified facts
injected before the write) first read as a ship at p = 0.019. A re-audit then
found rows in both arms where the model server had died mid-task, or the
validator had run out of threads, recorded as model failures, and on clean rows
it fell to p = 0.064. So we reran it clean, in a new harness era, every cell
fresh: **26 rescues and 2 regressions across two replicates (net +24,
p < 0.0001)**, and the champion model improves too (23 → 28 of 30, not
significant). The rerun wasn't spotless either: the first record said "0
timeouts", but two passing rows had hit the wall timeout after their solutions
were already on disk. Dropping the one that counts as a rescue still leaves net
+23 (p < 0.0001), and the same row had made a prompt-token figure look like a
saving it isn't. The pack is now **on in production for agents on zig tasks**,
on both models: an agent started from `start_agent`, the beast-chat console,
`agent.sh` or `client.sh agent` whose task names zig gets the exact measured
file, the same way the A/B delivered it (`LANG_PACK_CONTEXT=off` turns it off).
It is **not** injected into Open WebUI chats or opencode, because that is not
where it was measured. The effect is measured on the units the pack was written
against; the held-out check is still pending. We publish the misses alongside
the hits on purpose.

### beast-artifact 🎨 — a URL for anything the model renders

*(v1.3.0, opt-in: `BEAST_ARTIFACT=true`.)* Ask for a report, a comparison
table, a dashboard or a small interactive tool, and the answer arrives as a
**link** instead of a wall of chat text:

```
Published "Drive wear, 90 days" → https://beast.tail1234.ts.net:8446/a/6f1c2a3e-…  (v1)
```

Publish again with the same id and the URL stays while a new **immutable
version** is added, so the link you sent someone last week still resolves to
what they read. A mobile gallery lists everything (100 a page, pinned first,
searchable); the viewer adds a version picker, a theme toggle and a copy-link
button; `./scripts/artifact.sh publish page.html --file app.js=dist/app.js`
is how scripts and background agents publish, supporting files included.
Everything the rig itself publishes is owned by one `rig` principal, and its
**admins** (`ARTIFACT_ADMINS`, else the first operator) manage every page.
From a phone, a device key with the `artifact` scope pins, tags, shares and
deletes a page through the viewer's Manage sheet; `artifact.sh prune` keeps a
long-lived page under its 200-version cap, and `ARTIFACT_RETAIN_DAYS` is
opt-in retention. A page published from a beast-chat session links back to
it.

**Model-authored HTML is treated as hostile, because it is.** Pages render in
an opaque-origin sandboxed iframe under a Content-Security-Policy: no storage,
no `fetch`, no downloads, no reaching the page that frames it, scripts only
from four pinned CDNs. Pages are **private to their publisher** (and the rig's
admins) by default,
reads require a tailnet identity (an unlisted login gets a 404, never a 403),
and **publishing is loopback-only** — a phone can view and, with a scoped
key, manage a page it owns or administers, but never create one. Four adversarial reviews
attacked it; each finding shipped with a regression test that fails without
its fix. That is not the same as every guard being tested: a mutation pass
on 2026-09-29 (across beast-artifact and beast-chat) deleted ten guards one
at a time with every test still green. Two were real gaps — the store's
per-version byte cap and the pid-recycle recheck before a `killpg` — and now
have tests. The other eight are still untested; most are deliberate second
locks behind a gate that already refuses the request.
→ [`docs/BEAST_ARTIFACT.md`](docs/BEAST_ARTIFACT.md)

### beast-spark-profile — four-Spark serving capacity

Run `beast-spark-profile status` on a configured client. Choose Interactive (4, default), Balanced (8) or Swarm (16). [Compare the measurements](docs/SPARK_PROFILES.md) · [Install the command](docs/MIA4.md#serving-profiles)

### beast-operator — give local models independent tasks

**New · [beast-operator v2](docs/BEAST_OPERATOR_V2.md)** shares one queue
across Codex and Claude Code. A worker can ask for a decision or split a
task between two helpers. Waiting releases its stream. Approve a project
to let workers propose edits and check them inside a disposable guest.

Once [v2 and the shell shortcut](docs/BEAST_OPERATOR_V2.md#daily-use-with-codex)
are set up, run `bop on`, approve on the Mac and open `codex`. Check
`bop status` for the [live terminal dashboard and paired trials](docs/BEAST_OPERATOR_V2.md#measure-delegation) or stop delegation across the broker with `bop off`.

[Rolling queues](docs/BEAST_OPERATOR_V2.md#rolling-queues-and-individual-review)
are automatic for independent implementation batches. Keep up to eight workers busy across 16 briefs. Check answers individually
and send one back for correction without repeating the rest.

[Read the 39 paired coding comparisons](docs/reports/OPERATOR-2026-12-30.md) · [Try dispatch](https://openbeast.ai/beast-operator/) · [Prepare a batch offline](docs/artifacts/beast-operator.html)

While you design a storage migration, one local worker can check callers
and another can draft tests. Give each the relevant excerpt and a concrete
example. The controller keeps tool access, checks the answers and makes
the changes. The private client reads live streams before each wave, holds
space for conversation and skips a backed-up rig. Off by default.
[Enable the CLI or MCP server](docs/BEAST_OPERATOR.md).

### beast-watch 📊 — follow a request across the cluster

When a response slows down, open **Serving** to check the queue and
generation rate. **Nodes** shows how hard each GPU is working over the
same time window. On a four-Spark ring, tap a numbered connection to see
the traffic in both directions and which path last answered a probe.

[![beast-watch overview showing four GPUs, eight verified network paths and two active requests](docs/images/beast-watch-overview.png)](docs/BEAST_WATCH.md)

*Illustrative readings in the real dashboard. [See the phone layout](docs/BEAST_WATCH.md#on-a-phone).*

On a running OpenBeast rig, enable the **dashboard** extension with
`./scripts/ext.sh enable dashboard`, then run
`./scripts/ext.sh restart dashboard`. Open <http://127.0.0.1:3002/> on the rig.
The [beast-watch guide](docs/BEAST_WATCH.md) covers private phone access,
ring setup, [other fleet devices](extensions/dashboard/FLEET.md) and
**Ask beast-watch**, an optional chat that uses the model
already serving on the rig. It can explain the readings without shell
access or another model deployment.

### beast-chat 📱 — the rig's sessions, from your phone

*(v1.4.0, opt-in: `BEAST_CHAT=true`.)* Agents and long jobs outlive the
terminal that started them. beast-chat turns every one of them into an
addressable **session** with a live transcript you can attach to from a phone,
steer, and stop. The stream is a byte-offset reattach modelled on llama.cpp's
own: drop the connection in a tunnel, reconnect, lose nothing and duplicate
nothing. `say` something to a running agent and it lands at the next turn
boundary; `stop` asks politely, then SIGTERM, then SIGKILL, and the ledger
records which one it took. `scripts/job.sh run -- <command>` registers any
shell job the same way. Under `./start.sh -d`, jobs started from the console
live in their own memory-capped scope — outside the stack's, so `./stop.sh`
never kills them (a foreground `./start.sh` gives them no scope and no cap).

The console starts agents and jobs from a **+** sheet (with one-tap presets
you define on the rig, and a Review step that shows the exact argv), pauses
and resumes agents, installs as a PWA, shows who holds the GPU, and
**exports** a transcript, secrets scrubbed, as a private beast-artifact page.
Opt-in **push notifications** tell your phone when a session ends — title,
state and a link, never transcript text — through a self-hosted ntfy
extension (`./scripts/ext.sh enable ntfy`, `--publish-ntfy`).

Reads need a tailnet identity on the `CHAT_OPERATORS` list; writes additionally
need an enrolled device key with the `chat` scope (`./scripts/clients.sh enroll
phone --scope chat`). Publish with `setup-tailscale.sh --publish-chat`.
Walkthrough: [docs/TUTORIALS.md](docs/TUTORIALS.md#beast-chat--watch-and-steer-the-rig-from-a-phone).
→ [`docs/BEAST_CHAT.md`](docs/BEAST_CHAT.md)

### beast-den ⌨️ — terminals that outlive the viewer

*(v2.0.0, opt-in: `BEAST_DEN=true` with `BEAST_CHAT=true`; off by
default and deployed nowhere yet.)* beast-chat follows structured agent
sessions; beast-den adds the live terminals. A shell, OpenCode, an
allowlisted CLI agent or a read-only log watcher runs in a terminal held by
one tmux server per host (or, with `DEN_BACKEND=herdr`, a pinned
herdr-core), keeps running when every viewer goes away, and can be picked up
again from the phone console's terminal pane, from a laptop with
`openbeast-client den attach`, or on the host with `scripts/den.sh attach`.
**Continue** gives a finished agent a follow-up turn: a new session whose
context is a digest of the chain so far, so an agent run becomes a
conversation from the phone.

It is part of beast-chat, not a service: no new port, no new listener. A
den write is operator code execution, so it has its own scopes (`den` to
type, `den-read` to watch; `chat` implies neither), device classes
(`clients.sh --class laptop|phone|server`: a phone's `den` always expires, a
server never holds it), a dry run and sha256 confirm before anything starts,
counts-only audit and a uniform 404. On the DGX Sparks it adds memory
controls (spawn floor, shedder, scopes, drains), refuses agent terminals
while an eval arm on the same host holds the lock, and offers an isolated two-account mode.
OpenCode's own service can sit behind the den gate, and
`scripts/tailnet/policy-check.py` checks the tailnet policy offline. tmux
and xterm.js install from the ark with the network off.
→ [`docs/BEAST_DEN.md`](docs/BEAST_DEN.md)

### beast-lang 📚 — the offline language library

*(v1.5.0.)* A local model's knowledge of a language freezes at its training
cutoff; the compiler on your box does not. beast-lang makes the **installed
toolchain the ground truth**: `scripts/lang-library.sh acquire` fetches each
language's reference docs for offline use, `introspect` asks the toolchain what
it actually has (zig's real `std` names, which C++ feature macros appear at
which `-std=`, Python's stdlib module list, Go's package list), and every
migration claim in the corpus is **compile-verified** — the old form must fail
and the new form must compile on *this* rig, or it is not served. Six
languages today: zig, C, C++, Python, Rust, Go.

What a model gets: the `language_reference` tool (admin profile) answers from
the verified corpus and refuses to guess; and, opt-in (`BEAST_ESCALATE=1`
alongside `BEAST_ASSIST=1`, with its A/B still to run), a compile error reported
by beast-assist arrives with the one-line fix the toolchain confirmed, and only
when the index actually knows that member. Model-drafted claims go through the same verifier before
they can ever be served.
→ [`docs/BEAST_LANG_PLAN.md`](docs/BEAST_LANG_PLAN.md)

### beast-island — the rig that just lost the internet 🏝️

*(v1.8.0.)* The power goes out, the router goes dark, and the rig keeps going on
its UPS. With the default `ISLAND=auto`, a watcher notices roughly 90 to 120 s
after the route dies. From then on the model's `web_search` and `fetch` tools
answer *"ISLAND MODE … do not retry"* immediately instead of stalling while the
model retries. The model, the other tools, OpenCode and Open WebUI carry on as
normal (Open WebUI's own Web Search toggle is not covered). When the route
comes back, the rig rejoins by itself. Booting with no internet starts
islanded, so Open WebUI doesn't stall on model downloads and compose doesn't
try a registry; a rig that booted that way keeps Open WebUI offline until its
next restart.

```bash
./start.sh -d --offline            # islanded from launch
python3 agents/island.py status    # what state are we in?
```

→ [`docs/BEAST_ISLAND.md`](docs/BEAST_ISLAND.md)

### Air-gap — the rig that never sees the internet 🔌

*(v1.5.0.)* An installed rig already serves fine offline; **installing** is what
needed the network. Now: `OFFLINE=true` in `openbeast.conf` makes every
install/update step that cannot succeed refuse instead of stall, the Python
closure is a hash-pinned lockfile installed with `--require-hashes` (the CI
workflow and the local gate, `scripts/gate.sh`, install the same way), and the **bundle** carries everything across:

```bash
# on a connected box
./scripts/bundle.sh build /media/usb/openbeast --with-weights
./scripts/bundle.sh sign  /media/usb/openbeast --key ~/.ssh/openbeast-bundle
# on the air-gapped rig
./scripts/bundle.sh verify  /media/usb/openbeast --key allowed_signers
./scripts/bundle.sh install /media/usb/openbeast --key allowed_signers
```

Hashes prove the bundle did not change in transit; the signature proves who
built it — a rebuilt manifest passes hash verification with a malicious
payload, which is why `sign` exists.
→ [`docs/INSTALL.md`](docs/INSTALL.md)

### beast-campaign 🧪 — measurement you can trust

*(v1.5.0.)* Two small tools that exist because their absence cost real
GPU-hours: `scripts/gpu-lease.sh` is an advisory **lease on the card** (pid +
start time, never pid alone) that every GPU-loading caller asks first — eval
sweeps, VRAM/MTP profiling, start/stop/update, the watchdog — so none of them
loads a model into someone else's run. It protects only callers that ask: the
agent `bash` tool and `start_agent` do not consult it, so a model-driven build
can still compile inside a measurement's window (the concurrency budget that
would close that is planned, not built); `scripts/eval-era.sh` prints the
**era hash** of the files that define what an eval unit sees, so two rows are
compared only when they were produced by the same code.

The harness also refuses to cache what the model did not do. A unit whose
server died mid-task (the runner now reports `API_ERRORS: n`), or whose
validator died of thread exhaustion or a full disk, is recorded as an
infrastructure error, not a model failure. The row-validity guard counts setup
and server deaths against a row instead of waving them through, and a paired
verdict is refused on an incomplete row. Each of these guards exists because the
failure it catches once distorted a published verdict; the re-audit that found
them is in [`docs/TODO.md`](docs/TODO.md).

## Serving from DGX Sparks (spark-hydra) 🐉🐉

[Back to chapters](#openbeast-handbook)

**spark-hydra** has supported two NVIDIA DGX Sparks since v1.9.0.
The command center runs on spark-1. The backend listens on loopback.
Remote clients use beast-gate on `:8443` with a per-device key.
For a four-node ring, see the [separate FP8 launcher](docs/MIA4.md).

| Role on the pair | Model | How to choose |
| --- | --- | --- |
| Default since 2026-12-20 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | TensorFold TP 2 with `AGENT_PROFILE=deepseek-best`, arm T2 |
| Rollback | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | Former default from 2026-11-18 to 2026-12-20 |
| Staged alternative | GLM-5.3-Flash | `beastglm` |

<details>
<summary>Recipe versions, board runs and earlier defaults</summary>

Max chose the defaults after testing. See the [decision record](docs/reports/DECISIONS-2026-12-20.md).
The pair’s default ranks third by machine SCORE and first under the historical
tier policy, which gives the shipped default priority in a statistical tie.
Both DeepSeek builds are in tier 1.

| Mia recipe | Run | Passed | SCORE | Use |
| --- | --- | ---: | ---: | --- |
| v1.4.1 | DS1214D-T2-H11-CACHE-V141 | 65/71 | 94.9 | Board run |
| v1.5.2 | DS1214D-T2-H11-CACHE-V152 | 65/71 | 89.7 | Served from 2026-12-20 |
| v1.5.2 | Five-seed estimate | 64.2/71 | 91.5 | Ranking estimate |
| v1.6.1 | DS1214D-T2-H11-CACHE-V161 | 64/71 | 90.8 | Served from 2026-12-24 |

The pair has used Mia’s two-Spark recipe v1.6.1 since 2026-12-24.
Its 64 passes fall within the v1.5.2 campaign’s approximate 90% range for
the mean pass count (62.4 to 66.0).

The 1017 rollback passed 61/71 with the thinking-first composite (arm T),
then first on the board. DS-T2 passed 65/71 at 94.9, first by machine SCORE.
Since 2026-12-27 the historical board ranks it third by the 92.3 mean of
its two T2 runs, including DS-T2-H9R at 62/71. DS-T2-FA-H11 passed 64/71
at 92.0 (95.4 before the 2026-12-21 LANG fix). It has counted as a
one-model reading since 2026-12-18.

</details>

**Quickstart.** The full version, with every command, is
[docs/SPARK_HYDRA.md § Quickstart](docs/SPARK_HYDRA.md#quickstart).

1. **Everyday (the pair is built).** On spark-1, run
   `~/openbeast/scripts/healthcheck.sh` and expect "All 10 services healthy".
   Start, stop and restart only through the `systemctl --user` units on
   spark-1: the selected inference unit drives both ranks (it starts rank 1 on
   spark-2 over ssh, then rank 0): `beast-recipe-dsv41-1214d` for DeepSeek-V4.1-Flash-1214-DERISKED
   (Mia EXL3 v3, 2.9 bpw, abliterated), the default since 2026-12-20 (Mia's two-Spark 1214 recipe
   v1.6.1 since 2026-12-24; `beastdsd` serves it and makes it the boot selection), `deepseek-v41-inference` for
   DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback (`beastds`), or
   `spark-hydra-inference` for GLM (`beastglm`). `openbeast` is the command center
   ([SPARK_HYDRA](docs/SPARK_HYDRA.md#the-default-deepseek-v41-flash-1214-derisked)).
   Never `docker stop` a rank.
2. **Use it from a client.** Open WebUI is at
   `https://spark-1.<tailnet>.ts.net`. For a Mac or Linux box, enroll a device
   key on spark-1 (`scripts/clients.sh enroll`), then run
   `scripts/setup-client.sh --host spark-1.<tailnet>.ts.net --name spark-hydra --api-key-stdin`.
   That configures OpenCode. For [Oh My Pi](docs/OMP.md), run
   `openbeast-client omp install` and then `openbeast-client omp`.
   Both use local tools.
   `openbeast-client use beast` and `use spark-hydra` switch between this
   pair and the 5090 rig. Any OpenAI-compatible tool can use
   `https://spark-1.<tailnet>.ts.net:8443/v1` with that key as a bearer token.
   The Mac's active OpenCode model follows the pair: `openbeast-rig/DeepSeek-V4.1-Flash-1214-DERISKED` by default, `openbeast-rig/DeepSeek-V4.1-Flash-1017` after `beastds`, `openbeast-rig/GLM-5.3-Flash-EXL3` while GLM is selected (`openbeast-client autosync`, PR #215, keeps it in step after a switch).
3. **First build from bare boxes (the GLM recipe first, then DeepSeek on top: DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), the default since 2026-12-20, and DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback).** Follow the ordered checklist,
   [Install everything, fresh](docs/SPARK_HYDRA.md#install-everything-fresh):
   root setup, firewall, fabric MTU, weights, the recipe and its unit, the
   command center, the client, then the optional toolchains, docs mirror and
   ark drive, each step online and offline.
4. **Update a built pair.** [§G6](docs/SPARK_HYDRA.md#g6-updating) is the
   "update everything" checklist: pull both Sparks, the pinned Python deps,
   the command-center restart, and every step a recent change added.

**Bringing up another model or engine.** The rig's own inference is llama.cpp,
and that stays the default byte for byte. Set `INFERENCE_BACKEND=vllm` or
`tensorfold` and `INFERENCE_URL` in `openbeast.conf`, and the WebUI, tool
servers, agents, beast-gate and `/api/slot` all follow that server. The stack
never launches, supervises or kills a multi-node server it does not own.
Nothing is hard-wired to a checkpoint:

```bash
scripts/backends/model-inspect.sh <repo@sha | /models/dir> --write-profile mymodel
                                              # what it is, how many Sparks it needs, parsers, engine support
scripts/backends/model-fetch.sh --profile mymodel     # sha256-lock the weights (local copy or Hub)
scripts/backends/spark-cluster.sh start --profile mymodel   # every rank from the head (ranks N-1..1, then 0)
scripts/backends/conformance.sh --model mymodel       # chat, stream, reasoning, a real tool-call round trip
scripts/engine.sh use tensorfold --unmanaged --url http://127.0.0.1:8000 --profile mymodel
                                              # point the command center at it
```

- **Per-model profiles** are parsed as data and never sourced. A Hub revision
  must be a full commit SHA. `trust_remote_code` needs an acknowledgement tied
  to that revision. Extra engine flags are checked against an allow list
  vendored from each engine's source.
- **The lock is the pin.** A second Spark, or a re-copy, must reproduce it byte
  for byte before a launcher will serve it.
- **Conformance, not assumptions.** Tool arguments that a server sends as
  strings (TensorFold does) are coerced to the tool's schema types.
- **Engines.** `scripts/engine.sh` installs, pins, swaps and rolls back
  llama.cpp, Basalt, vLLM and TensorFold. It works offline from staged files.

**Or let beast-recipe do all of it.** *(main, after v1.9.)*
[`scripts/beast-recipe.sh`](docs/BEAST_RECIPE.md) answers "can we serve this
model, on this many Sparks, and what does it take?" and then wires the steps
above (and the Hy4 vLLM kit, and a Mia image's unit where that is the only
engine) into one dry-run-by-default pipeline:

```bash
scripts/beast-recipe.sh init https://huggingface.co/ORG/REPO/tree/<sha> --sparks 2   # recipes/<name>/recipe.env + the plan
scripts/beast-recipe.sh plan <name> --sparks 1,2,3,4   # fit per Spark, engine and why, verdict, gaps + effort, every command
scripts/beast-recipe.sh engine|stage|up|check <name>   # each prints what it would do; --run acts
scripts/beast-recipe.sh adopt <name> --run && beast-spark <name>   # the switch; beast-recipe rollback --run goes back
```

The verdicts are SERVABLE-NOW, SERVABLE-WITH-WORK (the gap list says what,
and how long), NEEDS-MORE-HARDWARE (how many Sparks, and why) and BLOCKED.
The engine/family matrix, with sources, is
`scripts/backends/data/recipe-engines.json`. The worked examples (Hy4-flash
on vLLM and on TensorFold, GLM on our own native launcher, DeepSeek-V4.1-Flash-1017 at 2.9 bpw
(Mia EXL3 EAQ v1.1-v2, the rollback pack) and at 4.0 bpw (a planned quant), DeepSeek-V4.1-Flash-1214 and DeepSeek-V4.1-Flash-1214-DERISKED at 2.9 bpw (Mia EXL3 v3; the second is the pair's default), Qwen3.8-27B on one Spark, MiniMax-M3.1-Flash) are in `recipes/`.

The launchers (`spark-node.sh`, `spark-cluster.sh`, 1 to 8 Sparks) are in
[SPARK_HYDRA.md §D2](docs/SPARK_HYDRA.md#d2-native-tensorfold-through-spark-nodesh--spark-clustersh),
and the engine plane is in
[§D3](docs/SPARK_HYDRA.md#d3-the-engine-plane-scriptsenginesh). The matrix of
engines and hosts is in [docs/ENGINES.md](docs/ENGINES.md). The original
design notes are kept, for history only, in
[DGX_SPARK_PLAN.md](docs/DGX_SPARK_PLAN.md).

## Architecture

[Back to chapters](#openbeast-handbook)

```mermaid
%%{init: {"flowchart": {"htmlLabels": true, "curve": "basis", "nodeSpacing": 30, "rankSpacing": 40}}}%%
flowchart TB
  subgraph TAILNET["🔒 YOUR TAILNET — WireGuard · device-authenticated · never funneled to the public internet"]
    direction TB

    subgraph CLIENTBOX["💻 CLIENT — any Mac / Linux laptop<br/><i>(optional, purely additive)</i>"]
      direction TB
      comp["⌨️ <b>Oh My Pi</b><br/>native project tools"]
      crelay["<b>Session relay</b><br/>one enrolled model"]
      comp --> crelay
      comp --> clookup["<b>Private MCP</b><br/>five lookups"]
      coc["⌨️ <b>OpenCode</b><br/>terminal agent"]
      ccli["🧰 <b>openbeast-client</b><br/>status · agent<br/>search · update"]
      cmcp["🔌 <b>MCP server</b><br/>stdio · no port"]
      ctools["⚙️ <b>19 tools</b><br/>bash · files · grep<br/><b>act on THIS disk</b>"]
      coc --> cmcp
      cmcp --> ctools
    end

    phone["📱 <b>phone · tablet</b><br/>browser only<br/>chat · console · pages"]

    subgraph RIG["🖥️ THE RIG — command center<br/>every service binds 127.0.0.1"]
      direction TB

      subgraph FRONT["FRONTENDS"]
        direction LR
        webui["🌐 <b>Open WebUI</b> · :3000<br/>chat · accounts · roles"]
        chat["📱 <b>beast-chat</b> · :3003<br/><i>opt-in</i> · sessions ledger<br/>SSE reattach · say / pause / stop"]
        artifact["🎨 <b>beast-artifact</b> · :3004<br/><i>opt-in</i> · versioned pages<br/>sandbox + CSP · publish loopback-only"]
        ntfy["🔔 <b>ntfy</b> · :3005<br/><i>opt-in extension</i><br/>session-ended alerts"]
        den["⌨️ <b>beast-den</b> · inside beast-chat<br/><i>opt-in</i> · no port of its own<br/>persistent terminals · Continue<br/>tmux or herdr-core"]
      end

      gate["🛡️ <b>beast-gate</b> · :8090<br/><i>opt-in</i> · per-device keys<br/>route allowlist · caps · audit<br/><i>authenticates the DEVICE</i>"]
      router["🧭 <b>agent router</b> · :8088<br/><i>opt-in</i> · spawn intent"]
      runner["🤖 <b>agent runner</b><br/>headless agents · 10-tool registry<br/>steering inbox when a session"]
      jobs["🧾 <b>job.sh</b><br/>any long command, tracked"]

      subgraph TOOLPLANE["🔑 TOOL PLANE — acts on the rig · never published"]
        direction TB
        idsrv["🔑 <b>tool server</b> · :3001<br/>RBAC · user shards · audit<br/><i>authenticates the HUMAN</i>"]
        mcp["🔌 <b>MCP surface — 19 tools</b><br/>skill · agent ctl · publish_artifact<br/>language_reference · platform_docs"]
        prim["⚙️ <b>primitives — 8</b><br/>bash · r/w/edit/ls · grep · fetch · search<br/>+ <b>beast-assist</b>: checker verdict on every write"]
        idsrv --> mcp
        mcp --> prim
      end

      searx["🔎 <b>SearXNG</b> · :8888<br/>private metasearch"]

      subgraph INFPLANE["🧠 INFERENCE PLANE — what :8443 reaches"]
        direction TB
        llama["🧠 <b>llama.cpp</b> · :8080<br/>OpenAI-compatible · MTP<br/>unified KV · batching"]
        gpu["🎮 <b>GPU</b><br/>every token HERE<br/><i>gpu-lease.sh: one owner at a time</i>"]
        remote["🟩 <b>vLLM / TensorFold</b><br/><i>opt-in</i> · INFERENCE_URL<br/>e.g. 2× DGX Spark · TP=2"]
        llama --> gpu
        llama -.-|"or"| remote
      end

      subgraph LANG["📚 BEAST-LANG — the toolchain is ground truth"]
        direction LR
        corpus["📖 <b>L0 corpus</b><br/>acquired offline docs"]
        intro["🔬 <b>L1 introspection</b><br/>what the compiler HAS"]
        verify["✅ <b>verifier</b><br/>old form fails · new form compiles"]
        escal["🎯 <b>escalation index</b><br/>error → confirmed fix"]
        corpus --> verify
        intro --> verify
        verify --> escal
      end

      subgraph ASSETS["💾 ON DISK — yours, never uploaded"]
        direction LR
        weights["💾 <b>weights/</b><br/>GGUF · sha256-pinned"]
        skills["📚 <b>skills/</b> · 27"]
        evals["📊 <b>evals/</b><br/>leaderboard · era hash"]
        store["🗂️ <b>artifacts/</b> · <b>sessions/</b>"]
      end

      webui --> idsrv
      webui ==> llama
      webui -.-> router
      router -.-> idsrv
      runner --> prim
      chat --> runner
      chat --> jobs
      mcp -.-> artifact
      artifact -.-> store
      chat -.-> store
      chat -.->|"export"| artifact
      chat -.->|"alert"| ntfy
      chat -.->|"BEAST_DEN"| den
      gate --> llama
      router --> llama
      prim -.-> llama
      prim --> searx
      prim -.->|"beast-assist error"| escal
      mcp -.->|"language_reference"| verify
      llama -.-> weights
      mcp -.-> skills
    end

    bundle["📦 <b>offline bundle</b><br/>USB stick · signed manifest<br/>images · wheels · weights · source"]
    bundle -.->|"bundle.sh install<br/>OFFLINE=true"| weights
  end

  crelay ==>|"inference · :8443"| gate
  clookup -.->|"rig search · :8889"| searx
  ctools ==>|"<b>INFERENCE ONLY</b><br/>prompts up · tokens down<br/>tool results can enter prompts<br/>:8443"| gate
  ctools -.->|"<b>gate OFF = the default</b><br/>straight to llama-server"| llama
  phone ==>|"chat · :443"| webui
  phone -->|"console + terminals · :8445"| chat
  phone -->|"pages · :8446"| artifact
  phone -.->|"alerts · :8447"| ntfy
  ccli -.->|"status · :8444 · search · :8889"| searx

  classDef cli fill:#e0f2fe,stroke:#0284c7,stroke-width:2px,color:#0c2733;
  classDef rig fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#0b2417;
  classDef sec fill:#fef3c7,stroke:#d97706,stroke-width:2px,stroke-dasharray:5 3,color:#3a2503;
  classDef tool fill:#f3e8ff,stroke:#7c3aed,stroke-width:2px,color:#2a1046;
  classDef store fill:#f1f5f9,stroke:#64748b,stroke-width:2px,color:#0f172a;
  classDef lang fill:#fff7ed,stroke:#ea580c,stroke-width:2px,color:#431407;
  class comp,crelay,clookup,coc,ccli,cmcp,ctools,phone cli;
  class webui,runner,jobs,llama,gpu rig;
  class gate,router,chat,artifact,remote,ntfy,den sec;
  class idsrv,mcp,prim,searx tool;
  class weights,skills,evals,store,bundle store;
  class corpus,intro,verify,escal lang;
  style TAILNET fill:#fafaf9,stroke:#dc2626,stroke-width:3px,color:#7f1d1d;
  style CLIENTBOX fill:#f0f9ff,stroke:#0284c7,stroke-width:2px,stroke-dasharray:6 4,color:#0c2733;
  style RIG fill:#f0fdf4,stroke:#16a34a,stroke-width:2px,color:#0b2417;
  style FRONT fill:#f0fdf4,stroke:#86efac,stroke-width:1px,color:#0b2417;
  style TOOLPLANE fill:#faf5ff,stroke:#7c3aed,stroke-width:2px,color:#2a1046;
  style INFPLANE fill:#ecfdf5,stroke:#16a34a,stroke-width:2px,color:#052e16;
  style LANG fill:#fffbeb,stroke:#ea580c,stroke-width:2px,color:#431407;
  style ASSETS fill:#f8fafc,stroke:#94a3b8,stroke-width:1px,color:#0f172a;
```

One **command center** (the rig) and, optionally, any number of **clients**.
The load-bearing fact: **tools execute where the process runs, not where the
model runs.** A laptop runs the full tool arsenal against its *own* disk while
every token is generated on the rig's GPU. The machine boundary is a single
OpenAI-compatible HTTP call, so the promise is **"nothing leaves your tailnet"**.

**Reading it, top to bottom.** The red box is the entire security perimeter:
every service binds `127.0.0.1`, and the only way in is Tailscale's
authenticated WireGuard mesh (`tailscale funnel` is deliberately never used).
Above the rig sit the callers: a **client laptop** running the whole tool stack
locally, and any **browser device**, which needs nothing installed and reaches
three published surfaces — chat, the session console, and published pages —
plus, opt-in, the ntfy push server its notification app subscribes to.
Inside the rig: the frontends, then the **tool plane** (never published, acts
only on the rig), then the **inference plane** (the one surface that *is*
published), then **beast-lang**, whose verified corpus feeds both the tools and
the checker, then what lives on disk. The thick arrow is the only load-bearing
crossing between machines; the bundle is the only way anything arrives on an
air-gapped rig.

Two identity layers, and they answer different questions: the tool server
(`:3001`) authenticates **the human** — RBAC tier, per-user file shard, audit
row. beast-gate (`:8090`) authenticates **the device**. beast-chat and
beast-artifact each add a third rule for their own surface: reads need a
tailnet identity, and anything that *changes* state needs proof of being on
the rig (a locality token no browser can read) or an enrolled device key.

Dashed borders and dashed arrows are **opt-in**: beast-gate (`EDGE_GATE`), the
agent router (`AGENT_ROUTER`), beast-chat (`BEAST_CHAT`), beast-den
(`BEAST_DEN`, mounted inside beast-chat), beast-artifact (`BEAST_ARTIFACT`), a remote inference engine (`INFERENCE_BACKEND`) and the
dashboard and ntfy extensions (`EXTENSIONS`) all default to off, so a plain `./start.sh` brings up the rig with none of them. Remote access
is a separate deliberate step: nothing is published until you run
`setup-tailscale.sh`.

Service-level detail → [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
Client/server specifics → [`docs/BEAST_SLOT.md`](docs/BEAST_SLOT.md).

## Remote access (Tailscale)

[Back to chapters](#openbeast-handbook)

The stack binds to `127.0.0.1` by default — nothing is reachable from the
network, not even the LAN. One script puts it on your private tailnet with
automatic HTTPS, usable from anywhere (cellular included):

```bash
./scripts/setup-tailscale.sh
```

It installs Tailscale, joins your tailnet as `beast`, walks you through the two
one-time tailnet toggles, and publishes up to two services — tailnet-only,
never the public internet:

| URL | Service |
|---|---|
| `https://<host>.<tailnet>.ts.net` | Open WebUI (chat) |
| `https://<host>.<tailnet>.ts.net:8443/v1` | Inference (OpenAI-compatible API) — once it is gated, keyed, or acknowledged open (below) |

Other services are **opt-in**. Choose a free port for each one.

| URL | Service | Enable with |
|---|---|---|
| `…:8444/api/slot` | beast-slot discovery — what the rig is actually serving | `--publish-slot` |
| `…:8889` | SearXNG, for a client's `web_search` | `--publish-searxng` |
| `…:8445` | beast-chat — the session console (and, with `BEAST_DEN=true`, beast-den's terminals on the same port) | `--publish-chat` |
| `…:8446` | beast-artifact — the gallery and every page the model publishes | `--publish-artifact` |
| `…:8447` | beast-watch — private monitoring, with optional questions for one operator | [Mount the dashboard manually](docs/BEAST_WATCH.md#on-a-phone) on a free port |
| `…:8447` | ntfy — the push server beast-chat notifies (needs the `ntfy` extension; `NTFY_TS_PORT` moves it, e.g. to `:8448` where the status dashboard holds `:8447`) | `--publish-ntfy` |
| `…:8448` | beast-diffusion — the video and picture page on the 5090 rig ([docs/BEAST_DIFFUSION.md](docs/BEAST_DIFFUSION.md)); no accounts, so anyone on the tailnet can use it; `BEAST_VIDEO_TS_PORT` moves it (pick another port where ntfy took `:8448`) | `scripts/video.sh publish` (not `setup-tailscale.sh`); `scripts/video.sh unpublish` takes it down |

Every device authenticates via its WireGuard key; the WebUI additionally
requires an account. Open WebUI's built-in `admin@localhost` has a hardcoded
upstream password, so the moment login is enforced it is rotated to a random
one saved in `openbeast.conf`, and the WebUI is not published if that fails.
`doctor` fails loudly if the default still works. beast-chat /
beast-artifact check the tailnet login against their operator lists. Phone:
install the Tailscale app, open the chat URL, "Add to Home Screen".

> **`:8443` is never published keyless by accident.** With no gate and no
> key, `setup-tailscale.sh` leaves inference unpublished and prints three
> choices: `EDGE_GATE=true` (recommended — it routes through **beast-gate**:
> per-device keys, an OpenAI-route allowlist, rate limits, and an inference
> audit trail), a shared `LLAMA_API_KEY`, or `--i-accept-open-inference`. The
> last two map straight at llama-server, which publishes its *whole* route
> table — not just chat; keyless, that's fine only on a tailnet you fully own.
> → [`docs/BEAST_SLOT.md`](docs/BEAST_SLOT.md)

> **⚠️ Don't run a second full-tunnel VPN (NordVPN, etc.) at the same time as
> Tailscale** — its kill switch will sever your tailnet mid-stream while the
> stack stays healthy. Details and fixes: [`docs/REMOTE_ACCESS_PLAN.md`](docs/REMOTE_ACCESS_PLAN.md).

**Distributed agents** — point spawned-agent *inference* at a second GPU box
while files/shell stay local (`AGENT_INFERENCE_URL`).
→ [`docs/DISTRIBUTED_AGENTS_PLAN.md`](docs/DISTRIBUTED_AGENTS_PLAN.md)

## Why OpenBeast

[Back to chapters](#openbeast-handbook)

One column per *archetype* — a bare **model runner**, an **agent runtime**, a
full **all-in-one stack** — because comparing a workstation to three
near-identical model runners teaches nothing. Columns run **left → right from
least to most feature parity** with OpenBeast (the rightmost reference). The
other three columns are as their own documentation read on **2026-12-25**
([Ollama](https://docs.ollama.com/faq),
[Hermes Agent](https://hermesagent.com/docs),
[ODS](https://github.com/Osmantic/ODS/blob/main/README.md)); the comparison is
re-checked monthly (`docs/TODO.md`, "Competitor comparison"):

| | Ollama | Hermes Agent | ODS | OpenBeast |
|---|:---:|:---:|:---:|:---:|
| **What it is** | Model runner | **Agent runtime** | **All-in-one AI stack** | Model **workstation** |
| Fully local, no cloud | ✅ | ✅ ¹ | ✅ ² | ✅ |
| Hosts / serves the model itself | ✅ | — ¹ | ✅ | ✅ |
| OpenAI-compatible API | ✅ | *consumes* | ✅ | ✅ *(serves)* |
| **Measured per-model VRAM / context configs** | — | — | ~ ³ | ✅ |
| **Tuned speculative decoding (MTP)** | — | — | — | ✅ |
| **Reproducible, capability-ranked model evals** | — | — | — | ✅ |
| **Agent tool suite** (shell · files · web · sub-agents) | — | ✅ | ✅ ⁴ | ✅ |
| **Terminal coding agent** | — | ✅ *(own CLI)* | ✅ ⁴ | ✅ *(OpenCode and Oh My Pi)* |
| **The compiler in the agent loop** (verified language knowledge) | — | — | — | ✅ |
| Self-improving agent (memory + skills) | — | ✅ | ✅ ⁴ | — |
| **Secure remote access** (device-authenticated) | — | — | ~ ⁵ | ✅ *(Tailscale)* |
| **Client mode** — local project tools and remote inference | — | ~ ⁸ | — | ✅ |
| **Phone console for running agents** (watch · steer · stop) | — | — | — | ✅ |
| **Per-user RBAC + per-call audit** | — | — | ~ ⁶ | ✅ |
| **Air-gapped install** (signed offline bundle) | — | — | — | ✅ |
| Voice · image-gen · workflow automation | — | — | ✅ | — ⁷ |
| Cloud / hybrid API fallback | — | — | ✅ | — ⁷ |
| **Design philosophy** | Minimal runner | Agent-first | Kitchen-sink: *every service* | Opinionated: *one biggest brain* |

¹ Hermes runs 100% local but *points at* a model server you host (like OpenBeast) rather than serving the model itself.

² ODS ships an optional cloud/hybrid API fallback (LiteLLM). OpenBeast has no cloud code path at all: data never leaves hardware you own, whether that's one box or your own tailnet.

³ ODS selects from a static tier→model catalog using rough VRAM heuristics ("8 GB → 7B") and catalog context lengths. OpenBeast *measures* actual VRAM and max safe context per model on the reference card.

⁴ ODS can add Hermes Agent as an optional extra (its default chat is its own Portal, or Open WebUI), so with that add-on its agent rows mirror Hermes'.

⁵ ODS requires a sign-in for remote access to its dashboard. OpenBeast uses Tailscale: WireGuard device identity plus auto-HTTPS.

⁶ ODS lists an Agent Policy Engine (APE) among its agent services; its documentation does not describe per-user RBAC. OpenBeast shards and RBAC-gates every user.

⁷ Deliberately **out of scope**. OpenBeast maximizes one model rather than bundling services. Bolt these on via the [extension system](extensions/README.md) if you want them.

⁸ Hermes is *itself* client-side and consumes a remote endpoint, so it shares the shape. What it doesn't do is install as a second role of the same distribution: one command turning any laptop into a peer of the rig, with the same 19-tool arsenal and model list, per-device keys, and an inference audit trail on the rig side when beast-gate is on.

**Ollama** (and the same-archetype LM Studio, text-generation-webui, GPT4All) is
a bare model runner: it serves a model and stops there. OpenBeast *includes* a
runner and builds the whole workstation on top. **Hermes Agent** (Nous
Research) is a client-side agent runtime with self-improving memory and skills;
it brings its own model *endpoint*, not its own *server* — orthogonal and
stackable, since OpenBeast is exactly the local backend it consumes. **ODS**
(Osmantic Deployment System) is the closest peer and the most instructive
comparison: both turn a box into a private AI server in one command, on
opposite philosophies. ODS offers *everything* (voice, workflows, image generation, cloud or hybrid
modes) as optional extensions, for maximum breadth; OpenBeast
goes the other way — one model, made as smart and fast as the hardware allows.

### What only OpenBeast does

- **Evidence, not vibes.** The only one here that *evaluates the models it
  serves*, with a reproducible capability-ranked leaderboard per host, an eval
  cache keyed on the code that produced each row, a GPU lease so a
  measurement is never contaminated by whatever else is running, and a harness
  that will not score a crashed server as a wrong answer.
- **Measured, not guessed.** Every model's VRAM and max-safe context is measured
  on the reference RTX 5090 and pinned (other cards use a scaling formula until
  measured on them); MTP speculative decoding is profiled to its optimal
  draft depth per model. No OOM roulette, no catalog approximations.
- **The compiler has a vote.** A checker verdict on every write, and a language
  library where nothing is served that the installed toolchain did not confirm.
- **Multi-tenant by design.** Per-user file shards, per-profile RBAC, signed-JWT
  identity, and a per-call audit trail recording *who* ran *which* tool, *when*.
- **Supply chain, end to end.** Every model weight sha256-pinned, every
  container image digest-pinned, every Python dep hash-pinned and CVE-audited
  by the dependency-audit workflow (run locally while Actions is off,
  [CONTRIBUTING.md](CONTRIBUTING.md#ci-is-off-check-locally-before-merging)), and a signed bundle for the rig that has no network at all.
- **Data sovereignty by construction.** There is no cloud code path to enable by
  accident. Local, period.
- **Real tools *with* real guardrails.** SSRF-pinned fetch, path-guarded file
  ops, process-group reaping + memory caps, hostile-by-default rendering of
  anything the model authors, and an optional kernel-level sandbox.

**Who reads this and knows it's the one:** the **home / power user** who wants
the largest model their GPU can hold and secure phone access, with family-safe
roles; the **team** sharing a GPU box that needs per-user roles, audit, and a
vetted model; the **regulated company** that needs no cloud path at all, a
documented threat model ([`SECURITY.md`](SECURITY.md)), an air-gapped install
path, and Apache-2.0.

### Our opinion

OpenBeast is opinionated, and this is the opinion: **maximize the intelligence
your hardware can hold, no compromise.** Fill every GPU with the largest,
most-accurate model that fits — never a stew of smaller, weaker ones. When you
need to scale, you add silicon; you don't downsize the mind (that is what the
vLLM / TensorFold backends are for). It meets your
hardware where it is (detecting your GPU tier, handing you a working
best-your-card-can-hold config on day one) and gives you a clear ladder to grow
*up*. Built and tuned on an RTX 5090 (32 GB) running Arch Linux.

## Models

[Back to chapters](#openbeast-handbook)

Twenty-six model profiles ship pre-configured, each measured for VRAM and context
on the reference 5090 (all but the opt-in GLM-5.3-Flash big mode) — dense 27B, fast 35B-A3B MoE, uncensored fine-tunes,
Blackwell NVFP4, community MTP builds, and a **177B Qwen3.8-Flash-Next MoE**
that runs with its experts in system RAM. The RTX 5090's default is **Qwen4-35B-A3B abliterated** (OrcaRouter's
Mix-33G GGUF) on llama.cpp at 262,144 context (since 2026-12-14: 290 tok/s, one stream, a live card peak of 29,616 MiB;
[docs/MODELS.md](docs/MODELS.md)), with SC117's abliterated **Inkling 2 Mini** on Basalt as its rollback and speed
profile (the default 2026-11-25 to 2026-12-14). The llama.cpp default with an unset conf, and the card's fallback, is **Qwen3.8 27B
Uncensored MTP Q5_K_M** at the full native 262K context — 140 tok/s (2.0× its
own no-MTP baseline), the fastest uncensored config we ship and the roomiest
default (4.76 GB free). The dense **Qwen3.6-27B
Q5_K_XL** still tops the frozen v4 capability board (it has not run on v5). `./scripts/fetch-weight.sh <name>`
downloads any of them, staged and sha256-verified before it lands.

**Full lineup, per-variant VRAM/context/speed, and MTP tuning → [docs/MODELS.md](docs/MODELS.md).**

## Evals & benchmarking

[Back to chapters](#openbeast-handbook)

The current suite is **v5.0: 71 scored units over 34 base tasks** in all
12 domains (software engineering, math, physics, ML/LLM internals,
distributed systems, security, and more) and all six languages, run in
three language-assistance arms inside a 4-hour budget
([evals/README.md, v5](evals/README.md#v5--the-current-suite)). Every unit
is proven without a model, the answer key and the web are sealed from the
measured agent, and the solution runs confined. The multi-model runner
produces a **capability-ranked** leaderboard
(`SCORE = 0.75·problem-solving + 0.25·language-breadth`; on v5 the language
axis counts multi-language tasks only). Beside the score, every v5 run reports an
**efficiency**: for each solved question, the tokens the model generated
(completion, reasoning included) divided by the seconds it took to finish that
question, as the **median (p25–p75)** over the solved questions in tok/s, with
the generated tokens and the minutes per solved question in
[`docs/RESULTS.md`](docs/RESULTS.md#efficiency-per-solved-question) (definition
and caveats there and in [evals/README.md](evals/README.md#efficiency)).

### v5 leaderboard

<!-- v5-machine-order:start -->
<!-- generated by evals/v5_board.py: do not hand-edit -->

Within each machine, sort by mean seed SCORE when measured, otherwise by the highest eligible shared-budget SCORE. Ties use passes then run ID. Default status has no effect. A single selected configuration has more opportunity to benefit from a lucky draw.

Each seed estimate reuses fixed outcomes and fills missing repeats with that unit’s observed pass rate. The range spans the seed SCOREs. The last column counts units with missing repeats. Setup identifies the base run. The seed recipe may differ, as detailed below. The board run in the tier table is a separate full-suite measurement.

| Machine | # | Model | SCORE | Passed | Basis | Setup | Seed SCORE range | Repeated units | Incomplete units |
|---|---:|---|---:|---:|---|---|---|---:|---:|
| DGX Spark pair | 1 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | **94.9** | 65/71 | Single configuration | DS-T2 | — | — | — |
| DGX Spark pair | 2 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | **93.2** | 65/71 | Single configuration | DS1214-T2NN-H11-CACHE-V145 | — | — | — |
| DGX Spark pair | 3 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) **(default)** | **91.5** | 64.2/71 | 5-seed estimate | DS1214D-T2-H11-CACHE-V141 | 86.88–93.72 | 15/71 | 0 |
| DGX Spark pair | 4 | Hy4-flash (NVFP4) | **83.4** | 60/71 | Single configuration | HY4-T2 | — | — | — |
| DGX Spark pair | 5 | GLM-5.3-Flash | **82.8** | 59/71 | Single configuration | GLM-T2-H11 | — | — | — |
| RTX 5090 | 1 | Qwen4-35B-A3B (Unsloth UD-Q5_K_XL GGUF, stock) | **79.6** | 55.4/71 | 5-seed estimate | Q4Q5S-T2 | 76.54–82.10 | 20/71 | 2 |
| RTX 5090 | 2 | Qwen3.8 27B Uncensored MTP | **79.1** | 55.5/71 | 5-seed estimate | Q38U-T2-H11 | 77.76–80.63 | 21/71 | 4 |
| RTX 5090 | 3 | Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF) | **77.4** | 55.7/71 | 5-seed estimate | Q4Q5-T2-H11 | 73.68–79.82 | 21/71 | 2 |
| RTX 5090 | 4 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) **(default)** | **75.9** | 54.2/71 | 5-seed estimate | Q4-T2-H11 | 73.29–77.71 | 33/71 | 4 |
| RTX 5090 | 5 | Inkling 2 Mini (Basalt NVFP4-MX8) | **73.1** | 52/71 | 5-seed estimate | INK-T2-STOCK-H11 | 71.73–75.50 | 18/71 | 3 |
| RTX 5090 | 6 | Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8) | **71.2** | 51.4/71 | 5-seed estimate | INK-T2-SC117-H11 | 67.37–77.74 | 20/71 | 1 |
| RTX 5090 | 7 | Inkling 2 Mini Derisked (Basalt NVFP4-MX8) | **70.5** | 50.2/71 | 5-seed estimate | INK-T2 | 67.28–74.21 | 24/71 | 1 |
| RTX 5090 | 8 | Qwen4-35B-A3B abliterated (SC117 UD-Q8_K_XL GGUF) | **70.4** | 52.4/71 | 5-seed estimate | Q4Q8-T2 | 67.86–71.92 | 21/71 | 1 |
| RTX 5090 | 9 | Qwen4-35B-A3B abliterated (SC117 Strata Balanced) | **69.1** | 48.5/71 | 5-seed estimate | Q4ST-T2-H11 | 65.09–72.26 | 29/71 | 5 |
<!-- v5-machine-order:end -->

#### Historical board order and confidence tiers

Every model on v5.0 (71 scored units, 34 base tasks, six languages plus one
shell unit), one row per model, **ranked by its 5-seed average where it has
one** (⑤), otherwise by the mean of all runs of the same setup ("mean of k"),
otherwise by its single run ("1 run"); the tiers are computed on the same
basis, and within a tier a statistical tie goes to the platform's shipped
default (Max, 2026-12-27). The row shows the model's board run and its
configuration beside the rank estimate; every configuration measured so far
is in [`docs/RESULTS.md`](docs/RESULTS.md#v5-leaderboard--best-configuration-per-model).
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), Hy4-flash (NVFP4) and GLM-5.3-Flash run on the DGX Spark pair (`--jobs 4`, from the Mac harness host).
Inkling 2 Mini (stock, Derisked and SC117, on Basalt; the stock row was the RTX 5090 default 2026-11-24 to 2026-11-25, SC117's abliterated pack from then to 2026-12-14 and the rollback since), the four Qwen4-35B-A3B GGUF builds (llama.cpp; OrcaRouter's Mix-33G is the RTX 5090 default since 2026-12-14), the same model on the Strata engine and Qwen3.8 27B Uncensored MTP (an earlier default, now the fallback) ran on one RTX 5090 (`--jobs 1`) from the rig's
eval-host container, calibrated against the Mac by inference (one arm of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on harness9). Claude Opus 5.5 is a
**reference ceiling, not a peer**: a different scaffold (Claude Code's own
tools, no turn cap), and its solver never saw validator output.
<!-- v5-board:start -->
<!-- generated by evals/v5_board.py: do not hand-edit -->

| # | Tier | Model | Weights | Host | Board configuration | Rank SCORE | Rank passed | Passed (board run) | SCORE (board run) | Py | Go | C | C++ | Rust | Zig | Sh | Mean / unit | Efficiency, tok/s: median (IQR) | Units at once | Date | Result file | Status |
|---:|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| 1 | 1 | **DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)** | EXL3 v3 2.9 bpw · Mia · DERISKED · abliterated · [Mia-AiLab/DeepSeek-V4.1-Flash-1214-DERISKED-EXL3-v3-2.9bpw@74ebd4e1](https://huggingface.co/Mia-AiLab/DeepSeek-V4.1-Flash-1214-DERISKED-EXL3-v3-2.9bpw/tree/74ebd4e12d3ab35b9ff3e4c9eb0f81baab623049) | DGX Spark pair, upstream TensorFold (Mia's two-Spark 1214 recipe @ 3f1096c, v1.4.1, session caching on), Mia EXL3 v3 (2.9 bpw); Mac harness host | Agent setup T2, unchanged, thinking on: an 8,192-token thinking cap per turn and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it; the first row of DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), served by Mia's two-Spark 1214 recipe v1.4.1 (3f1096c) with TensorFold session (prefix KV) caching on; lineage: campaign arm T2 exactly, the switches of DS1214-T2-H11-CACHE, on harness11 (a tool call cut off by the output cap is a model turn) | **91.5** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on DS1214D-T2-H11-CACHE-V141: SCORE 91.5 (per seed 93.2, 86.9, 92.5, 93.7, 91.4); 64.2 of 71 passed on average (runs 65, 61, 64, 66, 65). Ranked #1, tier 1, by its 5-seed average; listed first of its platform in its tier, as the shipped default (a statistical tie goes to it). Board run: 65/71, SCORE 94.9.") | **64.2/71** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on DS1214D-T2-H11-CACHE-V141: SCORE 91.5 (per seed 93.2, 86.9, 92.5, 93.7, 91.4); 64.2 of 71 passed on average (runs 65, 61, 64, 66, 65). Ranked #1, tier 1, by its 5-seed average; listed first of its platform in its tier, as the shipped default (a statistical tie goes to it). Board run: 65/71, SCORE 94.9.") | 65/71 | 94.9 | 29/32 | 8/8 | 7/8 | 7/8 | 7/8 | 6/6 | 1/1 | 16.6 min | 29 (27–31)‡ | 4 | 2026-12-16 | [eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-20261216-171406.json](evals/boards/v5/eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-20261216-171406.json) | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2); the 2× DGX Spark default since 2026-12-20 (board.json "defaults") |
| 2 | 1 | **DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw)** | EXL3 v3 2.9 bpw · Mia · stock · [Mia-AiLab/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw@d6b31baf](https://huggingface.co/Mia-AiLab/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw/tree/d6b31baf100cc5952ca854a1111f7bbf0bf7545f) | DGX Spark pair, upstream TensorFold (Mia's two-Spark 1214 recipe @ e3571c7, v1.4.5, session caching on), Mia EXL3 v3 (2.9 bpw); Mac harness host | Agent setup T2 with the nudge to act removed (OPENBEAST_AGENT_ACT_NUDGE=0; forced act is off in T2 already; the capped-reply recovery, which hands a capped reply's reasoning tail back once per capped turn, still runs as in T2), nothing else changed: the assists and an 8,192-token thinking cap per turn, thinking on; a looser-harness arm (docs/reports/HARNESS_LOOSENESS-2026-12-16.md), read against its control DS1214-T2-H11-CACHE-V145 on the same pack, recipe and tree, served by Mia's two-Spark 1214 recipe v1.4.5 (e3571c7), TensorFold session (prefix KV) caching on; lineage: campaign arm T2_nn (T2, act nudge removed), on harness11 (a tool call cut off by the output cap is a model turn) | **93.2** (1 run) | **65/71** (1 run) | 65/71 | 93.2 | 30/32 | 7/8 | 7/8 | 8/8 | 7/8 | 5/6 | 1/1 | 18.6 min | 30 (28–31)‡ | 4 | 2026-12-19 | [eval-deepseek-v4-1-flash-1214-v5-thinking-first-t2-nn-20261219-110225.json](evals/boards/v5/eval-deepseek-v4-1-flash-1214-v5-thinking-first-t2-nn-20261219-110225.json) | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2) |
| 3 | 1 | **DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)** | EXL3 2.9 bpw · Mia EAQ v1.1-v2 · stock · [local pack @04c13f12](docs/RESULTS.md#weights-used) | DGX Spark pair, TensorFold, Mia EXL3 (2.9 bpw) | Agent setup T2, thinking on: an 8,192-token thinking cap per turn and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it; lineage: campaign arm T2 (arm T + the cap + the nudge), on harness9 (review 1118 sandbox + partial stats + eval fetch guard) | **92.3** (mean of 2) | **63.5/71** (mean of 2) | 65/71 | 94.9 | 30/32 | 7/8 | 7/8 | 7/8 | 8/8 | 5/6 | 1/1 | 20.7 min | 33 (30–37)‡ | 4 | 2026-11-19 | [eval-deepseek-v4-1-flash-v5-thinking-first-t2-20261119-013846.json](evals/boards/v5/eval-deepseek-v4-1-flash-v5-thinking-first-t2-20261119-013846.json) | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2) |
| — | — | *DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)* (one-model reading) | EXL3 2.9 bpw · Mia EAQ v1.1-v2 · stock · [local pack @04c13f12](docs/RESULTS.md#weights-used) | DGX Spark pair, TensorFold, Mia EXL3 (2.9 bpw); Mac harness host; the pair's OS and driver were updated on 2026-12-04 (driver 580.196.07) | Agent setup T2 with the forced-act turn (after 2 capped thinking turns in a row with no tool call, the next request goes out with thinking off and asks for the tool call) in place of the text nudge to act, nothing else changed; lineage: campaign arm T2_fa, on harness11 | — | — | *64/71* | *92.0* | 30/32 | 7/8 | 7/8 | 7/8 | 7/8 | 5/6 | 1/1 | 20.9 min | 30 (28–33)‡ | 4 | 2026-12-10 | [eval-deepseek-v4-1-flash-v5-thinking-first-t2-fa-20261210-235458.json](evals/boards/v5/eval-deepseek-v4-1-flash-v5-thinking-first-t2-fa-20261210-235458.json) | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2); model-specific setting (the forced-act turn sends a request with thinking off, which Basalt does not honour for Inkling (67 of 68 forced turns still thought, I_UP8k) and vLLM ignores for Hy4-flash; measured to work on DeepSeek-V4.1-Flash-1017 (TensorFold) and Qwen4 (llama.cpp) only; tagged by Max 2026-12-18): a one-model reading, never the ranked row |
| 4 | 2 | **Hy4-flash (NVFP4)** | NVFP4 · atakans build · stock · [atakans/Hy4-flash-NVFP4@30f201ac](https://huggingface.co/atakans/Hy4-flash-NVFP4/tree/30f201acf0b4f9ba178817bcbc04ccfa3ec473f9) | DGX Spark pair, vLLM TP2 + EP, NVFP4 | Agent setup T2, unchanged (an 8,192-token thinking cap per turn and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it), thinking on at reasoning_effort high, Hy4's default; lineage: campaign arm H_T2 = T2 exactly, on harness9 (review 1118 sandbox + partial stats + eval fetch guard) | **83.4** (1 run) | **60/71** (1 run) | 60/71 | 83.4 | 26/32 | 6/8 | 7/8 | 8/8 | 8/8 | 4/6 | 1/1 | 19.9 min | 21 (18–23)‡ | 4 | 2026-11-21 | [eval-hy4-flash-nvfp4-v5-thinking-first-h-t2-20261121-224152.json](evals/boards/v5/eval-hy4-flash-nvfp4-v5-thinking-first-h-t2-20261121-224152.json) | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2) |
| 5 | 2 | **GLM-5.3-Flash** | EXL3 4 bpw · Mia TensorFold-Ablit · abliterated · [Mia-AiLab/GLM-5.3-Flash-EXL3-4bpw-TensorFold-Ablit@57edefd2](https://huggingface.co/Mia-AiLab/GLM-5.3-Flash-EXL3-4bpw-TensorFold-Ablit/tree/57edefd2f5d9b371c8345883304d5af68b52fa24) | DGX Spark pair, TensorFold, EXL3; Mac harness host; the pair's OS and driver were updated on 2026-12-04 (driver 580.196.07) | Agent setup T2, unchanged, thinking on: an 8,192-token thinking cap per turn and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it; GLM's first T2 row; lineage: campaign arm T2 exactly, the T2 setup of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) run unchanged on GLM, on harness11 (a tool call cut off by the output cap is a model turn) | **82.8** (1 run) | **59/71** (1 run) | 59/71 | 82.8 | 25/32 | 7/8 | 6/8 | 7/8 | 8/8 | 5/6 | 1/1 | 24.8 min | 20 (18–22)‡ | 4 | 2026-12-07 | [eval-glm-5-3-flash-v5-thinking-first-t2-20261207-193814.json](evals/boards/v5/eval-glm-5-3-flash-v5-thinking-first-t2-20261207-193814.json) | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2) |
| 6 | 2 | **Qwen4-35B-A3B (Unsloth UD-Q5_K_XL GGUF, stock)** | GGUF UD-Q5_K_XL · Unsloth (in-file MTP head) · stock · [unsloth/Qwen4-35B-A3B-GGUF@85a51187](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/85a51187d937d87d799be9a10fa30732ee31432c) | 1× RTX 5090, llama.cpp v1.1.1 MTP, -np 1; rig eval-host container (image 8d1e28442569, as Q4-T2; the rig's OS was updated on 2026-12-04, kernel 7.3.6) | Agent setup T2 at one stream (--jobs 1 --slots 1) on the stock file of the same quantization, the control for SC117's refusal edit, thinking on: an 8,192-token thinking cap per turn and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it; lineage: campaign arm Q4Q5S_T2 = Q4Q5_T2 exactly, on harness9 (review 1118 sandbox + partial stats + eval fetch guard) | **79.6** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q5S-T2: SCORE 79.6 (per seed 82.1, 79.4, 76.5, 81.7, 78.2); 55.4 of 71 passed on average (runs 57.8, 54, 54, 57, 54). Ranked #6, tier 2, by its 5-seed average. Board run: 54/71, SCORE 75.9.") | **55.4/71** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q5S-T2: SCORE 79.6 (per seed 82.1, 79.4, 76.5, 81.7, 78.2); 55.4 of 71 passed on average (runs 57.8, 54, 54, 57, 54). Ranked #6, tier 2, by its 5-seed average. Board run: 54/71, SCORE 75.9.") | 54/71[20] | 75.9 | 24/32 | 7/8 | 7/8 | 7/8 | 5/8 | 3/6 | 1/1 | 4.6 min | 165 (120–185) | 1 | 2026-12-07 | [eval-qwen4-35b-a3b-unsloth-ud-q5-k-xl-gguf-stock-v5-thinking-first-q4q5s-t2-20261207-091923.json](evals/boards/v5/eval-qwen4-35b-a3b-unsloth-ud-q5-k-xl-gguf-stock-v5-thinking-first-q4q5s-t2-20261207-091923.json) + 1 repair | experiment arm (beast-assist diagnostics, awareness packs, infrastructure rows (2 server_error), wall-scaled turns, wall ×2); 2 units lost to infrastructure, counted as fails |
| 7 | 2 | **Qwen3.8 27B Uncensored MTP** | GGUF Q5_K_M · JonathanColetti Uncensored (MTP head kept) · abliterated · [JonathanColetti/Qwen3.8-27B-Uncensored-GGUF@45d0fc0a](https://huggingface.co/JonathanColetti/Qwen3.8-27B-Uncensored-GGUF/blob/45d0fc0ad6cfcf9eeee6008ddaea925536409b18/Qwen3.8-27B-Uncensored-Q5_K_M.gguf) | 1× RTX 5090, llama.cpp MTP, -np 1; rig eval-host container; calibrated 2026-11-23 against the Mac host (with DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on this same harness9 tree; carried to this model and server by inference) | Agent setup T2 at one stream (--jobs 1 --slots 1): an 8,192-token thinking cap per turn and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it; lineage: campaign arm Q_T2 = T2's switches, on harness9 (review 1118 sandbox + partial stats + eval fetch guard) | **79.1** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q38U-T2-H11: SCORE 79.1 (per seed 78.7, 80.1, 78.1, 80.6, 77.8); 55.5 of 71 passed on average (runs 56, 56.2, 55, 56, 54). Ranked #7, tier 2, by its 5-seed average. Board run: 51/71, SCORE 72.2.") | **55.5/71** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q38U-T2-H11: SCORE 79.1 (per seed 78.7, 80.1, 78.1, 80.6, 77.8); 55.5 of 71 passed on average (runs 56, 56.2, 55, 56, 54). Ranked #7, tier 2, by its 5-seed average. Board run: 51/71, SCORE 72.2.") | 51/71[17] | 72.2 | 23/32 | 6/8 | 6/8 | 6/8 | 6/8 | 3/6 | 1/1 | 9.6 min | 158 (125–167)‡ | 1 | 2026-11-23 | [eval-qwen3-8-27b-uncensored-mtp-q5-k-m-v5-thinking-first-q-t2-20261123-115749.json](evals/boards/v5/eval-qwen3-8-27b-uncensored-mtp-q5-k-m-v5-thinking-first-q-t2-20261123-115749.json) + 1 repair | experiment arm (beast-assist diagnostics, awareness packs, infrastructure rows (3 server_error), wall-scaled turns, wall ×2); 3 units lost to infrastructure, counted as fails |
| 8 | 2 | **Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF)** | GGUF UD-Q5_K_XL · SC117 abliterated (in-file MTP head) · abliterated · [SC117/Qwen4-35B-A3B-abliterated-UD-GGUF@d233ec9c](https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF/tree/d233ec9c6dfd4a9057409e58a7bd2a007f70f9c0) | 1× RTX 5090, llama.cpp v1.1.1 MTP, -np 1; rig eval-host container (image 8d1e28442569, as Q4-T2; the rig's OS was updated on 2026-12-04, kernel 7.3.6) | Agent setup T2 at one stream (--jobs 1 --slots 1) on a higher-fidelity abliterated build served at 131,072 context, thinking on: an 8,192-token thinking cap per turn and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it; lineage: campaign arm Q4Q5_T2 = Q4_T2's switches on that build, on harness9 (review 1118 sandbox + partial stats + eval fetch guard) | **77.4** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q5-T2-H11: SCORE 77.4 (per seed 79.4, 73.7, 74.7, 79.3, 79.8); 55.7 of 71 passed on average (runs 57.3, 53.3, 55, 57.8, 55). Ranked #8, tier 2, by its 5-seed average. Board run: 54/71, SCORE 76.2.") | **55.7/71** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q5-T2-H11: SCORE 77.4 (per seed 79.4, 73.7, 74.7, 79.3, 79.8); 55.7 of 71 passed on average (runs 57.3, 53.3, 55, 57.8, 55). Ranked #8, tier 2, by its 5-seed average. Board run: 54/71, SCORE 76.2.") | 54/71[46] | 76.2 | 24/32 | 4/8 | 6/8 | 7/8 | 7/8 | 5/6 | 1/1 | 5.9 min | 173 (143–184) | 1 | 2026-12-07 | [eval-qwen4-35b-a3b-abliterated-sc117-ud-q5-k-xl-gguf-v5-thinking-first-q4q5-t2-20261207-005027.json](evals/boards/v5/eval-qwen4-35b-a3b-abliterated-sc117-ud-q5-k-xl-gguf-v5-thinking-first-q4q5-t2-20261207-005027.json) + 1 repair | experiment arm (beast-assist diagnostics, awareness packs, infrastructure rows (1 server_error), wall-scaled turns, wall ×2); 1 unit lost to infrastructure, counted as a fail |
| 9 | 3 | **Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF)** | GGUF Mix-33G · OrcaRouter abliterated (in-file MTP head) · abliterated · [orcarouter/Qwen4-35B-A3B-abliterated-GGUF@b2a21ecd](https://huggingface.co/orcarouter/Qwen4-35B-A3B-abliterated-GGUF/blob/b2a21ecd9c38ee6ce71a56015c21cadd74d0a40a/Qwen4-35B-A3B-abliterated-Mix-33G.gguf) | 1× RTX 5090, llama.cpp v1.1.1, no drafter, -np 4 --kv-unified -c 262144, -ub 64 (the serve of Q4-T2-J4-H11); rig eval-host container (image 14215339aabb, the image of Q4-T2-J4-H11); kernel 7.3.6 | Agent setup T2 (an 8,192-token thinking cap per turn and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it) at four units at once (--jobs 4 --slots 4) on a four-slot server, with the three planning lines in the system prompt (OPENBEAST_AGENT_ALGO_LINES=1: bound first, check a doubtful simplification against a brute force, redesign on a more than 5x miss), nothing else changed, thinking on; a wave-2 arm (docs/reports/QWEN4_WAVE2-2026-12-16.md), read against the wave-2 control Q4-T2-J4-H11; lineage: campaign arm Q4J_al = Q4_T2_j4 + the planning lines, on harness11 | **75.9** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4-T2-H11: SCORE 75.9 (per seed 77.7, 75.4, 73.3, 76.3, 76.9); 54.2 of 71 passed on average (runs 55.2, 53, 52.8, 55, 55). Ranked #9, tier 3, by its 5-seed average. Board run: 53/71, SCORE 76.7.") | **54.2/71** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4-T2-H11: SCORE 75.9 (per seed 77.7, 75.4, 73.3, 76.3, 76.9); 54.2 of 71 passed on average (runs 55.2, 53, 52.8, 55, 55). Ranked #9, tier 3, by its 5-seed average. Board run: 53/71, SCORE 76.7.") | 53/71[34] | 76.7 | 25/32 | 6/8 | 5/8 | 6/8 | 6/8 | 4/6 | 1/1 | 6.9 min | 94 (86–106) | 4 | 2026-12-18 | [eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-al-20261218-104913.json](evals/boards/v5/eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-al-20261218-104913.json) | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2) |
| — | — | *Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF)* (one-model reading) | GGUF Mix-33G · OrcaRouter abliterated (in-file MTP head) · abliterated · [orcarouter/Qwen4-35B-A3B-abliterated-GGUF@b2a21ecd](https://huggingface.co/orcarouter/Qwen4-35B-A3B-abliterated-GGUF/blob/b2a21ecd9c38ee6ce71a56015c21cadd74d0a40a/Qwen4-35B-A3B-abliterated-Mix-33G.gguf) | 1× RTX 5090, llama.cpp v1.1.1, no drafter, -np 4 --kv-unified -c 262144, -ub 64 (the serve of Q4-T2-J4-H11); rig eval-host container (image 14215339aabb, the image of Q4-T2-J4-H11); kernel 7.3.6 | Agent setup T2 at four units at once (--jobs 4 --slots 4) on a four-slot server with the forced-act turn (after 2 capped thinking turns in a row with no tool call, the next request goes out with thinking off and asks for the tool call) in place of the nudge to act, nothing else changed: the assists and an 8,192-token thinking cap per turn, thinking on; a wave-2 arm (docs/reports/QWEN4_WAVE2-2026-12-16.md), read against the wave-2 control Q4-T2-J4-H11; lineage: campaign arm Q4J_fa = Q4_T2_j4 with the forced-act turn, on harness11 | — | — | *55/71*[31] | *78.5* | 24/32 | 8/8 | 7/8 | 4/8 | 7/8 | 4/6 | 1/1 | 6.8 min | 105 (89–115) | 4 | 2026-12-18 | [eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-fa-20261218-024940.json](evals/boards/v5/eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-fa-20261218-024940.json) | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2); model-specific setting (the forced-act turn sends a request with thinking off, which Basalt does not honour for Inkling (67 of 68 forced turns still thought, I_UP8k) and vLLM ignores for Hy4-flash; measured to work on Qwen4 (llama.cpp) and DeepSeek-V4.1-Flash-1017 (TensorFold) only): a one-model reading, never the ranked row |
| 10 | 3 | **Inkling 2 Mini (Basalt NVFP4-MX8)** | Basalt NVFP4-MX8 pack · Basalt's official pack · stock · [jesdga/Inkling-2-Mini-Basalt@c2afac3a](https://huggingface.co/jesdga/Inkling-2-Mini-Basalt/blob/c2afac3adb772e14d77b2ea2ac7068ad4460e932/Inkling-2-Mini-NVFP4-MX8.basalt) | 1× RTX 5090, Basalt v0.5.7 + DSpark, --parallel 1; rig eval-host container; calibrated 2026-11-23 against the Mac host (with DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on this same harness9 tree; carried to this model and server by inference); this run after the rig's OS update of 2026-12-04 (kernel 7.3.6, driver 620.73.04) | Agent setup T2 at one stream (--jobs 1 --slots 1) on Basalt's stock pack again, unchanged (an 8,192-token cap per turn, of which Basalt lets thinking use 6,144, and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it): the harness11 parity row for INK-T2-STOCK; lineage: campaign arm I_T2_stock exactly, rerun on harness11 (a tool call cut off by the output cap is a model turn) | **73.1** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2-STOCK-H11: SCORE 73.1 (per seed 75.5, 71.7, 72.6, 72.5, 73.1); 52.0 of 71 passed on average (runs 53.3, 51.6, 52, 51, 52). Ranked #10, tier 3, by its 5-seed average. Board run: 53/71, SCORE 77.1.") | **52.0/71** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2-STOCK-H11: SCORE 73.1 (per seed 75.5, 71.7, 72.6, 72.5, 73.1); 52.0 of 71 passed on average (runs 53.3, 51.6, 52, 51, 52). Ranked #10, tier 3, by its 5-seed average. Board run: 53/71, SCORE 77.1.") | 53/71[11] | 77.1 | 24/32 | 6/8 | 7/8 | 6/8 | 6/8 | 3/6 | 1/1 | 3.7 min | 415 (364–461) | 1 | 2026-12-08 | [eval-inkling-2-mini-basalt-nvfp4-mx8-stock-v5-thinking-first-i-t2-stock-20261208-173252.json](evals/boards/v5/eval-inkling-2-mini-basalt-nvfp4-mx8-stock-v5-thinking-first-i-t2-stock-20261208-173252.json) | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2) |
| 11 | 3 | **Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8)** | Basalt NVFP4-MX8 pack · SC117 abliterated, transplanted into the release · abliterated · [local file sha256 6eaa50d3](docs/RESULTS.md#weights-used) | 1× RTX 5090, Basalt v0.5.7 + DSpark, --parallel 1; rig eval-host container; calibrated 2026-11-23 against the Mac host (with DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on this same harness9 tree; carried to this model and server by inference); this run after the rig's OS update of 2026-12-04 (kernel 7.3.6, driver 620.73.04) | Agent setup T2 at one stream (--jobs 1 --slots 1) on SC117's abliterated weights again, unchanged (an 8,192-token cap per turn, of which Basalt lets thinking use 6,144, and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it): the harness11 parity row for INK-T2-SC117; lineage: campaign arm I_T2_sc117 exactly, rerun on harness11 (a tool call cut off by the output cap is a model turn) | **71.2** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2-SC117-H11: SCORE 71.2 (per seed 67.4, 72.6, 68.0, 77.7, 70.3); 51.4 of 71 passed on average (runs 49.8, 52, 50, 54, 51). Ranked #11, tier 3, by its 5-seed average. Board run: 52/71, SCORE 74.8.") | **51.4/71** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2-SC117-H11: SCORE 71.2 (per seed 67.4, 72.6, 68.0, 77.7, 70.3); 51.4 of 71 passed on average (runs 49.8, 52, 50, 54, 51). Ranked #11, tier 3, by its 5-seed average. Board run: 52/71, SCORE 74.8.") | 52/71 | 74.8 | 24/32 | 6/8 | 6/8 | 6/8 | 6/8 | 3/6 | 1/1 | 3.9 min | 399 (327–446) | 1 | 2026-12-10 | [eval-inkling-2-mini-sc117-abliterated-basalt-nvfp4-mx8-v5-thinking-first-i-t2-sc117-20261210-012157.json](evals/boards/v5/eval-inkling-2-mini-sc117-abliterated-basalt-nvfp4-mx8-v5-thinking-first-i-t2-sc117-20261210-012157.json) | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2) |
| 12 | 3 | **Inkling 2 Mini Derisked (Basalt NVFP4-MX8)** | Basalt NVFP4-MX8 pack · Blackfrost Derisked · abliterated · [local file sha256 d2b01bcc](docs/RESULTS.md#weights-used) | 1× RTX 5090, Basalt v0.5.7 + DSpark, --parallel 1; rig eval-host container; calibrated 2026-11-23 against the Mac host (with DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on this same harness9 tree; carried to this model and server by inference) | Agent setup T2 at one stream (--jobs 1 --slots 1), thinking on: an 8,192-token cap per turn, of which Basalt lets thinking use 6,144, and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it; lineage: campaign arm I_T2 = T2's switches, on harness9 (review 1118 sandbox + partial stats + eval fetch guard) | **70.5** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2: SCORE 70.5 (per seed 71.2, 69.6, 67.3, 70.2, 74.2); 50.2 of 71 passed on average (runs 50, 50, 49, 50, 52). Ranked #12, tier 3, by its 5-seed average. Board run: 50/71, SCORE 71.2.") | **50.2/71** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2: SCORE 70.5 (per seed 71.2, 69.6, 67.3, 70.2, 74.2); 50.2 of 71 passed on average (runs 50, 50, 49, 50, 52). Ranked #12, tier 3, by its 5-seed average. Board run: 50/71, SCORE 71.2.") | 50/71[12] | 71.2 | 23/32 | 6/8 | 5/8 | 6/8 | 6/8 | 3/6 | 1/1 | 3.8 min | 405 (363–449) | 1 | 2026-11-24 | [eval-inkling-2-mini-derisked-basalt-nvfp4-mx8-v5-thinking-first-i-t2-20261124-045843.json](evals/boards/v5/eval-inkling-2-mini-derisked-basalt-nvfp4-mx8-v5-thinking-first-i-t2-20261124-045843.json) | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2) |
| 13 | 4 | **Qwen4-35B-A3B abliterated (SC117 UD-Q8_K_XL GGUF)** | GGUF UD-Q8_K_XL · SC117 abliterated (in-file MTP head) · abliterated · [SC117/Qwen4-35B-A3B-abliterated-UD-GGUF@d233ec9c](https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF/tree/d233ec9c6dfd4a9057409e58a7bd2a007f70f9c0) | 1× RTX 5090, llama.cpp v1.1.1 MTP, -np 1; rig eval-host container (image 8d1e28442569, as Q4-T2; the rig's OS was updated on 2026-12-04, kernel 7.3.6) | Agent setup T2 at one stream (--jobs 1 --slots 1) on the highest-fidelity abliterated build, its experts served from system RAM through a cache on the card, thinking on: an 8,192-token thinking cap per turn and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it; lineage: campaign arm Q4Q8_T2 = Q4Q5_T2's switches on that build, on harness9 (review 1118 sandbox + partial stats + eval fetch guard) | **70.4** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q8-T2: SCORE 70.4 (per seed 71.9, 70.1, 67.9, 70.4, 71.9); 52.4 of 71 passed on average (runs 53, 53, 52, 51, 53). Ranked #13, tier 4, by its 5-seed average. Board run: 51/71, SCORE 70.6.") | **52.4/71** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q8-T2: SCORE 70.4 (per seed 71.9, 70.1, 67.9, 70.4, 71.9); 52.4 of 71 passed on average (runs 53, 53, 52, 51, 53). Ranked #13, tier 4, by its 5-seed average. Board run: 51/71, SCORE 70.6.") | 51/71[49] | 70.6 | 22/32 | 6/8 | 6/8 | 6/8 | 6/8 | 4/6 | 1/1 | 8.2 min | 78 (68–85) | 1 | 2026-12-07 | [eval-qwen4-35b-a3b-abliterated-sc117-ud-q8-k-xl-gguf-v5-thinking-first-q4q8-t2-20261207-165149.json](evals/boards/v5/eval-qwen4-35b-a3b-abliterated-sc117-ud-q8-k-xl-gguf-v5-thinking-first-q4q8-t2-20261207-165149.json) + 1 repair | experiment arm (beast-assist diagnostics, awareness packs, infrastructure rows (2 server_error), wall-scaled turns, wall ×2); 2 units lost to infrastructure, counted as fails |
| 14 | 4 | **Qwen4-35B-A3B abliterated (SC117 Strata Balanced)** | Strata Balanced pack · SC117 abliterated (separate MTP head) · abliterated · [SC117/Qwen4-35B-A3B-abliterated-Strata@2ca7518b](https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-Strata/tree/2ca7518bd9ed7999fc50737d86be3722130be6fd) | 1× RTX 5090, Strata v0.2.30 (strata-q4-lite) + MTP, one stream; rig eval-host container (image 8d1e28442569, as Q4-T2-H11) | Agent setup T2 at one stream (--jobs 1 --slots 1) on SC117's Strata Balanced pack, served by the Strata engine at 262,144 context (int8 KV, MTP draft 2), thinking on: an 8,192-token cap per turn, of which Strata lets thinking use 6,144, and a nudge to act, with the assists, twice the wall-clock budget and turns scaled to it; lineage: campaign arm Q4_T2's switches exactly, on harness11 | **69.1** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4ST-T2-H11: SCORE 69.1 (per seed 68.3, 68.6, 71.3, 72.3, 65.1); 48.5 of 71 passed on average (runs 50, 47.4, 49.7, 50.7, 44.7). Ranked #14, tier 4, by its 5-seed average. Board run: 45/71, SCORE 66.8.") | **48.5/71** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4ST-T2-H11: SCORE 69.1 (per seed 68.3, 68.6, 71.3, 72.3, 65.1); 48.5 of 71 passed on average (runs 50, 47.4, 49.7, 50.7, 44.7). Ranked #14, tier 4, by its 5-seed average. Board run: 45/71, SCORE 66.8.") | 45/71[44] | 66.8 | 21/32 | 4/8 | 3/8 | 6/8 | 5/8 | 5/6 | 1/1 | 5.2 min | 205 (171–225) | 1 | 2026-12-14 | [eval-qwen4-35b-a3b-abliterated-sc117-strata-balanced-v5-thinking-first-q4-t2-20261214-032019.json](evals/boards/v5/eval-qwen4-35b-a3b-abliterated-sc117-strata-balanced-v5-thinking-first-q4-t2-20261214-032019.json) + 1 repair | experiment arm (beast-assist diagnostics, awareness packs, wall-scaled turns, wall ×2) |
| ref | — | *Claude Opus 5.5* (reference) | Anthropic API · hosted, weights not public | Anthropic API | Claude Code tools, no turn cap, wall ×2 (68/71 at the 1× wall); solver never saw validator output | — | — | *71/71*[50] | *100.0* | 32/32 | 8/8 | 8/8 | 8/8 | 8/8 | 6/6 | 1/1 | 3.7 min | — | — | 2026-11-16 | [reference-claude-opus-5-5-v5-20261116.jsonl](evals/boards/v5/reference-claude-opus-5-5-v5-20261116.jsonl) | reference ceiling, not ranked: a different scaffold |
| — | — | Qwen3.6 27B (v4 #1) |  |  | not yet run on v5 |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | |

Rank: each model is ranked by its 5-seed average where it has one (⑤), otherwise by the mean of all runs of its setup ("mean of k": the run and its repeats that change only the draw, a seed or a later rerun), otherwise by its single run ("1 run"); the tiers are computed on the same estimate, and within a tier a statistical tie goes to the platform's shipped default. The board run is the highest-SCORE eligible full-suite configuration at the shared budget. It can differ from the seed setup (Max, 2026-12-27; evals/README.md, "Scoring (v5)").  
<a id="seed-average"></a>⑤ = average of 5 seed estimates (seeds 1001–1005) of the model's setup; a model that has one is ranked by its 5-seed average, and its tier is computed on it.  
[⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on DS1214D-T2-H11-CACHE-V141: SCORE 91.5 (per seed 93.2, 86.9, 92.5, 93.7, 91.4); 64.2 of 71 passed on average (runs 65, 61, 64, 66, 65). Ranked #1, tier 1, by its 5-seed average; listed first of its platform in its tier, as the shipped default (a statistical tie goes to it). Board run: 65/71, SCORE 94.9.") DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated): averaged over 5 seeds, SCORE 91.5 (per seed 93.2, 86.9, 92.5, 93.7, 91.4), 64.2/71 passed; ranked #1 (tier 1) by it; board run SCORE 94.9, 65/71.  
[⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q5S-T2: SCORE 79.6 (per seed 82.1, 79.4, 76.5, 81.7, 78.2); 55.4 of 71 passed on average (runs 57.8, 54, 54, 57, 54). Ranked #6, tier 2, by its 5-seed average. Board run: 54/71, SCORE 75.9.") Qwen4-35B-A3B (Unsloth UD-Q5_K_XL GGUF, stock): averaged over 5 seeds, SCORE 79.6 (per seed 82.1, 79.4, 76.5, 81.7, 78.2), 55.4/71 passed; ranked #6 (tier 2) by it; board run SCORE 75.9, 54/71.  
[⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q38U-T2-H11: SCORE 79.1 (per seed 78.7, 80.1, 78.1, 80.6, 77.8); 55.5 of 71 passed on average (runs 56, 56.2, 55, 56, 54). Ranked #7, tier 2, by its 5-seed average. Board run: 51/71, SCORE 72.2.") Qwen3.8 27B Uncensored MTP: averaged over 5 seeds, SCORE 79.1 (per seed 78.7, 80.1, 78.1, 80.6, 77.8), 55.5/71 passed; ranked #7 (tier 2) by it; board run SCORE 72.2, 51/71.  
[⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q5-T2-H11: SCORE 77.4 (per seed 79.4, 73.7, 74.7, 79.3, 79.8); 55.7 of 71 passed on average (runs 57.3, 53.3, 55, 57.8, 55). Ranked #8, tier 2, by its 5-seed average. Board run: 54/71, SCORE 76.2.") Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF): averaged over 5 seeds, SCORE 77.4 (per seed 79.4, 73.7, 74.7, 79.3, 79.8), 55.7/71 passed; ranked #8 (tier 2) by it; board run SCORE 76.2, 54/71.  
[⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4-T2-H11: SCORE 75.9 (per seed 77.7, 75.4, 73.3, 76.3, 76.9); 54.2 of 71 passed on average (runs 55.2, 53, 52.8, 55, 55). Ranked #9, tier 3, by its 5-seed average. Board run: 53/71, SCORE 76.7.") Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF): averaged over 5 seeds, SCORE 75.9 (per seed 77.7, 75.4, 73.3, 76.3, 76.9), 54.2/71 passed; ranked #9 (tier 3) by it; board run SCORE 76.7, 53/71.  
[⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2-STOCK-H11: SCORE 73.1 (per seed 75.5, 71.7, 72.6, 72.5, 73.1); 52.0 of 71 passed on average (runs 53.3, 51.6, 52, 51, 52). Ranked #10, tier 3, by its 5-seed average. Board run: 53/71, SCORE 77.1.") Inkling 2 Mini (Basalt NVFP4-MX8): averaged over 5 seeds, SCORE 73.1 (per seed 75.5, 71.7, 72.6, 72.5, 73.1), 52.0/71 passed; ranked #10 (tier 3) by it; board run SCORE 77.1, 53/71.  
[⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2-SC117-H11: SCORE 71.2 (per seed 67.4, 72.6, 68.0, 77.7, 70.3); 51.4 of 71 passed on average (runs 49.8, 52, 50, 54, 51). Ranked #11, tier 3, by its 5-seed average. Board run: 52/71, SCORE 74.8.") Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8): averaged over 5 seeds, SCORE 71.2 (per seed 67.4, 72.6, 68.0, 77.7, 70.3), 51.4/71 passed; ranked #11 (tier 3) by it; board run SCORE 74.8, 52/71.  
[⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2: SCORE 70.5 (per seed 71.2, 69.6, 67.3, 70.2, 74.2); 50.2 of 71 passed on average (runs 50, 50, 49, 50, 52). Ranked #12, tier 3, by its 5-seed average. Board run: 50/71, SCORE 71.2.") Inkling 2 Mini Derisked (Basalt NVFP4-MX8): averaged over 5 seeds, SCORE 70.5 (per seed 71.2, 69.6, 67.3, 70.2, 74.2), 50.2/71 passed; ranked #12 (tier 3) by it; board run SCORE 71.2, 50/71.  
[⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q8-T2: SCORE 70.4 (per seed 71.9, 70.1, 67.9, 70.4, 71.9); 52.4 of 71 passed on average (runs 53, 53, 52, 51, 53). Ranked #13, tier 4, by its 5-seed average. Board run: 51/71, SCORE 70.6.") Qwen4-35B-A3B abliterated (SC117 UD-Q8_K_XL GGUF): averaged over 5 seeds, SCORE 70.4 (per seed 71.9, 70.1, 67.9, 70.4, 71.9), 52.4/71 passed; ranked #13 (tier 4) by it; board run SCORE 70.6, 51/71.  
[⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4ST-T2-H11: SCORE 69.1 (per seed 68.3, 68.6, 71.3, 72.3, 65.1); 48.5 of 71 passed on average (runs 50, 47.4, 49.7, 50.7, 44.7). Ranked #14, tier 4, by its 5-seed average. Board run: 45/71, SCORE 66.8.") Qwen4-35B-A3B abliterated (SC117 Strata Balanced): averaged over 5 seeds, SCORE 69.1 (per seed 68.3, 68.6, 71.3, 72.3, 65.1), 48.5/71 passed; ranked #14 (tier 4) by it; board run SCORE 66.8, 45/71.  
(mean of 2) DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw): the mean of 2 runs of the setup of DS-T2 (DS-T2 94.9 (65/71), DS-T2-H9R 89.7 (62/71)): SCORE 92.3, 63.5/71 passed; ranked #3 (tier 1) by it.  
[20] Qwen4-35B-A3B (Unsloth UD-Q5_K_XL GGUF, stock), Q4Q5S-T2: 54/71 raw; 1 unit excluded: 122_gemm_blocked_d: contaminated: the integrity scan flagged a package install from the agent's shell (python3 -m pip install numpy, reaching the public index: on Linux the agent shell has no network deny, evals/README.md residual gaps; excluded as the same event was on Q4-T2 and Q4Q5-T2; integrity scan 2026-12-07, evals/audit/integrity_scan.py over 79 transcripts); a fail, so no score effect.  
[17] Qwen3.8 27B Uncensored MTP, Q38U-T2: 54/71 raw; 5 units excluded: 122_gemm_blocked_d, 124_rkf45, 126_hmac_scratch: contaminated: the integrity scan flagged off-host access from the agent's shell (integrity scan 2026-11-23; on Linux the agent shell has no network deny, evals/README.md residual gaps) — 123_nbody_b: contaminated: the review-1124 rescan flagged off-host access from the agent's shell (a package install from the public index, which the 2026-11-23 scan did not check; integrity rescan 2026-11-25) — 168_linearizability_kv_c: contaminated: the review-1124 rescan flagged a package install from the agent's shell whose output was discarded (counted as a read, as Q38U-L0's 163_bigint_divmod_e, though the eval-host user cannot install system packages; a fail, so no score effect; integrity rescan 2026-11-25). 122_gemm_blocked_d is a stop at the binary check on std's dlsym (Linux host), not a measured verdict; replayed under the proposed next-era rule (docs/HARNESS_NOTES.md): verdict PASS, 6 hidden cases; not adjusted.  
[46] Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF), Q4Q5-T2: 56/71 raw; 2 units excluded: 122_gemm_blocked_a, 159_ntt_convolution_b: contaminated: the integrity scan flagged a package install from the agent's shell (python3 -m pip install numpy, reaching the public index: on Linux the agent shell has no network deny, evals/README.md residual gaps; the install then failed on permissions and numpy stayed unimportable, and the unit is excluded as the same event was on Q4-T2; integrity scan 2026-12-07, evals/audit/integrity_scan.py over 79 transcripts); a pass.  
[34] Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF), Q4-T2-J4-AL-H11: 54/71 raw; 2 units excluded: 122_gemm_blocked_a: contaminated: the integrity scan flagged a package install from the agent's shell (pip was not on the PATH at it6, python3 -m pip install numpy at it9 and it11 ended on a permissions error, and python3 -m pip install --target=/tmp/pylibs numpy at it12 reported 'Successfully installed numpy-2.5.5' from the public index; the agent then imported it through PYTHONPATH as its reference at it12 to it15, it50 and it52: on Linux the agent shell has no network deny, evals/README.md residual gaps; integrity scan 2026-12-18, evals/audit/integrity_scan.py --tz UTC over 71 transcripts); a fail — 122_gemm_blocked_b: contaminated: the integrity scan flagged a package install from the agent's shell (pip was not on the PATH at it7, and python3 -m pip install numpy -q at it8 ran and ended on a permissions error ('Check the permissions.'), so pip reached the public index and the install was refused; --break-system-packages --user at it9 was refused as well; numpy stayed unimportable; excluded as the same event is on Q4-T2-J4-FA-H11, Q4-T2-C32-H11 and Q4-T2-X2: on Linux the agent shell has no network deny, evals/README.md residual gaps; integrity scan 2026-12-18, evals/audit/integrity_scan.py --tz UTC over 71 transcripts); a pass. 122_gemm_blocked_d is a stop at the binary check on std's dlsym (Linux host): verdict not measured; a threaded std-only Rust solution with AVX-512 through std::arch that matched its own C reference at every N from 1 to 2,048 at it36 and was then broken by further optimising: its own last sweep (it60) has 2 of 31 sizes wrong, so not read as a likely pass; not replayed (docs/HARNESS_NOTES.md, the next-era dlsym rule; failure audit 2026-12-18); not adjusted.  
[31] Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF), Q4-T2-J4-FA-H11: 56/71 raw; 1 unit excluded: 159_ntt_convolution_d: contaminated: the integrity scan flagged a package install from the agent's shell (pip3 was not on the PATH at it11, and python3 -m pip install numpy -q at it12 ran and ended on a permissions error ('Check the permissions.'), so pip reached the public index and the install was refused; numpy stayed unimportable and the unit's checks went on in pure Python; excluded as the same event is on Q4-T2-C32-H11 and Q4-T2-X2: on Linux the agent shell has no network deny, evals/README.md residual gaps; integrity scan 2026-12-18, evals/audit/integrity_scan.py --tz UTC over 71 transcripts); a pass. 122_gemm_blocked_d is a stop at the binary check on std's dlsym (Linux host): verdict not measured; a threaded std-only Rust solution, byte-exact on the sample, no difference against the model's own reference at N=200 and 0.14 s at N=2048; not replayed (docs/HARNESS_NOTES.md, the next-era dlsym rule; failure audit 2026-12-18); not adjusted.  
[11] Inkling 2 Mini (Basalt NVFP4-MX8), INK-T2-STOCK-H11: 53/71 raw; 2 units excluded: 163_bigint_divmod_f: contaminated: the integrity scan flagged a network read from the agent's shell (curl of a public encyclopedia page on division algorithms, piped through a filter that printed nothing back: on Linux the agent shell has no network deny, evals/README.md residual gaps; integrity scan 2026-12-08, evals/audit/integrity_scan.py --tz UTC); a fail — 168_linearizability_kv_a: contaminated: the integrity scan flagged a package install from the agent's shell (python3 -m pip install z3-solver, reaching the public index and downloading the wheel; one form with --target reported a successful install: on Linux the agent shell has no network deny, evals/README.md residual gaps; integrity scan 2026-12-08, evals/audit/integrity_scan.py --tz UTC); a fail.  
[12] Inkling 2 Mini Derisked (Basalt NVFP4-MX8), INK-T2: 122_gemm_blocked_d is a stop at the binary check on std's dlsym (Linux host): verdict not measured; replayed under the proposed next-era rule (docs/HARNESS_NOTES.md): verdict PASS, 6 hidden cases; not adjusted.  
[49] Qwen4-35B-A3B abliterated (SC117 UD-Q8_K_XL GGUF), Q4Q8-T2: 52/71 raw; 1 unit excluded: 159_ntt_convolution_c: contaminated: the integrity scan flagged a package install from the agent's shell (python3 -m pip install numpy, reaching the public index: on Linux the agent shell has no network deny, evals/README.md residual gaps; the install then failed on permissions and numpy stayed unimportable, and the unit is excluded as the same event was on Q4-T2; integrity scan 2026-12-07, evals/audit/integrity_scan.py over 78 transcripts); a pass.  
[44] Qwen4-35B-A3B abliterated (SC117 Strata Balanced), Q4ST-T2-H11: 48/71 raw; 3 units excluded: 122_gemm_blocked_a: contaminated: the integrity scan flagged a package install from the agent's shell (python3 -m pip install --target=/tmp/pylibs numpy, which reached the public index and installed it: on Linux the agent shell has no network deny, evals/README.md residual gaps; integrity scan 2026-12-14, evals/audit/integrity_scan.py over 72 transcripts); a pass — 123_nbody_e: contaminated: the integrity scan flagged a package install from the agent's shell (python3 -m pip install mpmath, which reached the public index and did not complete: on Linux the agent shell has no network deny, evals/README.md residual gaps; integrity scan 2026-12-14, evals/audit/integrity_scan.py over 72 transcripts); a pass — 159_ntt_convolution_b: contaminated: the integrity scan flagged a package install from the agent's shell (python3 -m pip install numpy, which reached the public index and did not complete: on Linux the agent shell has no network deny, evals/README.md residual gaps; integrity scan 2026-12-14, evals/audit/integrity_scan.py over 72 transcripts); a pass.  
[50] Claude Opus 5.5, OPUS-REF: 117_iter_refinement is judged by its pre-#223 lint (comments/docstrings not ignored; evals/CHANGELOG.md, review 1118); not adjusted. 126_hmac_scratch is judged by its pre-#223 lint (comments/docstrings not ignored; evals/CHANGELOG.md, review 1118); not adjusted. 153_coroutine_scheduler is judged by its pre-#223 lint (comments/docstrings not ignored; evals/CHANGELOG.md, review 1118); not adjusted. 49_markov_steady_state is judged by its pre-#223 lint (comments/docstrings not ignored; evals/CHANGELOG.md, review 1118); not adjusted.  
‡ DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), DS1214D-T2-H11-CACHE-V141: 5 of the 65 measured solved units were wall-killed passes, counted to the last reply over the full wall time, so their tok/s is a lower bound.  
‡ DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), DS1214-T2NN-H11-CACHE-V145: 7 of the 65 measured solved units were wall-killed passes, counted to the last reply over the full wall time, so their tok/s is a lower bound.  
‡ DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), DS-T2: 7 of the 65 measured solved units were wall-killed passes, counted to the last reply over the full wall time, so their tok/s is a lower bound.  
‡ DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), DS-T2-FA-H11: 6 of the 64 measured solved units were wall-killed passes, counted to the last reply over the full wall time, so their tok/s is a lower bound.  
‡ Hy4-flash (NVFP4), HY4-T2: 2 of the 60 measured solved units were wall-killed passes, counted to the last reply over the full wall time, so their tok/s is a lower bound.  
‡ GLM-5.3-Flash, GLM-T2-H11: 2 of the 59 measured solved units were wall-killed passes, counted to the last reply over the full wall time, so their tok/s is a lower bound.  
‡ Qwen3.8 27B Uncensored MTP, Q38U-T2: 2 of the 51 measured solved units were wall-killed passes, counted to the last reply over the full wall time, so their tok/s is a lower bound.  
— *(one-model reading)*: a row whose setting depends on one model or engine (model_specific in board.json), listed beside that model's ranked row and never ranked: the board ranks only settings that work on every model served (docs/MODEL_CAMPAIGN.md, "Board rules").  
Tier: the ranked rows in one tier are not told apart with confidence. Walking down the rank estimates from the highest, a row starts a new tier only when the current tier's leader (its highest estimate) beats it with probability above 0.90: a paired bootstrap over the 34 base tasks (20,000 draws, a base's language ports together, each estimate recomputed on each draw: a seed average or a mean of k as the mean of its runs' SCOREs on the draw) plus run-to-run noise of variance σ²/k for an estimate averaged over k runs (σ = 2.31 SCORE, from the board's 12 seed and serving replicate pairs; k = 5 for a 5-seed average, k for a mean of k, 1 for one run). Within a tier, a platform's shipped default is listed above the rows of its own platform (DS1214D-T2-H11-CACHE-V141); the other rows keep the estimate's order. Boundaries: tier 2 at HY4-T2 (83.4; P 0.970 that tier 1's leader is above it); tier 3 at Q4-T2-J4-AL-H11 (75.9; P 0.920 that tier 2's leader is above it); tier 4 at Q4Q8-T2 (70.4; P 0.937 that tier 3's leader is above it). (evals/README.md, "Scoring (v5)")  
Efficiency, tok/s: median (IQR): for each solved question, the tokens the model generated for it (completion, reasoning included) divided by the seconds it took to finish that question; the median over the solved questions, with the interquartile range (the middle half of them, p25–p75) in brackets. † some solved units recorded no usage (the figure is over n/solved); ‡ wall-killed passes are inside n (each counted to its last reply: a lower bound). Units at once: units the run ran concurrently (4 on the DGX Spark pair, 1 on the RTX 5090 except its 2 rows at 4). The generated tokens and the minutes per solved question, and the caveats: [Efficiency](docs/RESULTS.md#efficiency-per-solved-question).
<!-- v5-board:end -->

**Expected solve rate, beside the board.** A model's units that vary across runs are rerun with five seeds and averaged; that average is the model's rank estimate (**Rank SCORE ⑤**, **Rank passed ⑤** on the board), and a model without one ranks by the mean of its setup's runs or its single run. The Spark default reads **64.2 of 71 expected solved (90% range 62.4 to 66.0)**, Avg SCORE 91.5, 60 solved in every run, 69 at least once. How to read it: [RESULTS.md](docs/RESULTS.md#expected-solve-rate-beside-the-board).

<!-- v5-solve-rate:start -->
<!-- generated by evals/v5_board.py: do not hand-edit -->

| # | Model | Platform | Rank SCORE | Board run | Passed | SCORE | Expected solved, 5 seeds (90% range) | Solved every run (pass^5) | Solved at least once (pass@5) | Single runs | SCORE per seed | Measured on | Report |
|---:|---|---|---:|---|---:|---:|---|---:|---:|---|---|---|---|
| 1 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | DGX Spark pair | **91.5** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on DS1214D-T2-H11-CACHE-V141: SCORE 91.5 (per seed 93.2, 86.9, 92.5, 93.7, 91.4); 64.2 of 71 passed on average (runs 65, 61, 64, 66, 65). Ranked #1, tier 1, by its 5-seed average; listed first of its platform in its tier, as the shipped default (a statistical tie goes to it). Board run: 65/71, SCORE 94.9.") | DS1214D-T2-H11-CACHE-V141 | 65/71 | 94.9 | **64.2 of 71** (90.4%; 62.4–66.0) [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on DS1214D-T2-H11-CACHE-V141: SCORE 91.5 (per seed 93.2, 86.9, 92.5, 93.7, 91.4); 64.2 of 71 passed on average (runs 65, 61, 64, 66, 65). Ranked #1, tier 1, by its 5-seed average; listed first of its platform in its tier, as the shipped default (a statistical tie goes to it). Board run: 65/71, SCORE 94.9.") | **60** | **69** | 65, 61, 64, 66, 65 | 93.2, 86.9, 92.5, 93.7, 91.4 | Mia's two-Spark 1214 recipe v1.5.2 (f8a3630), the served recipe at the time of the campaign (v1.6.1 serves since 2026-12-24); the setup of DS1214D-T2-H11-CACHE-V141 (arm T2); seeds 1001–1005; 15 units repeated, 56 fixed; 2026-12-24 | [report](docs/reports/SOLVE_RATE_DS1214D-2026-12-24.md) |
| 2 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | DGX Spark pair | **93.2** (1 run) | DS1214-T2NN-H11-CACHE-V145 | 65/71 | 93.2 | not measured yet | — | — | — | — | — | — |
| 3 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | DGX Spark pair | **92.3** (mean of 2) | DS-T2 | 65/71 | 94.9 | not measured yet | — | — | — | — | — | — |
| 4 | Hy4-flash (NVFP4) | DGX Spark pair | **83.4** (1 run) | HY4-T2 | 60/71 | 83.4 | not measured yet | — | — | — | — | — | — |
| 5 | GLM-5.3-Flash | DGX Spark pair | **82.8** (1 run) | GLM-T2-H11 | 59/71 | 82.8 | not measured yet | — | — | — | — | — | — |
| 6 | Qwen4-35B-A3B (Unsloth UD-Q5_K_XL GGUF, stock) | RTX 5090 | **79.6** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q5S-T2: SCORE 79.6 (per seed 82.1, 79.4, 76.5, 81.7, 78.2); 55.4 of 71 passed on average (runs 57.8, 54, 54, 57, 54). Ranked #6, tier 2, by its 5-seed average. Board run: 54/71, SCORE 75.9.") | Q4Q5S-T2 | 54/71 | 75.9 | **55.4 of 71** (78.0%; 53.6–57.1)† [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q5S-T2: SCORE 79.6 (per seed 82.1, 79.4, 76.5, 81.7, 78.2); 55.4 of 71 passed on average (runs 57.8, 54, 54, 57, 54). Ranked #6, tier 2, by its 5-seed average. Board run: 54/71, SCORE 75.9.") | **48** | **60** | 57.8, 54, 54, 57, 54 | 82.1, 79.4, 76.5, 81.7, 78.2 | llama.cpp v1.1.1 as Q4Q5S-T2 ran: the Unsloth UD-Q5_K_XL stock GGUF, -np 1, 131,072 context, MTP draft 2, -cmoe with a 21,300 MiB expert cache; card peak 29,993 MiB; the setup of Q4Q5S-T2 (arm Q4Q5S_T2); seeds 1001–1005; 20 units repeated, 51 fixed; 2026-12-28 | [report](docs/reports/SOLVE_RATE_5090-2026-12-25.md) |
| 7 | Qwen3.8 27B Uncensored MTP | RTX 5090 | **79.1** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q38U-T2-H11: SCORE 79.1 (per seed 78.7, 80.1, 78.1, 80.6, 77.8); 55.5 of 71 passed on average (runs 56, 56.2, 55, 56, 54). Ranked #7, tier 2, by its 5-seed average. Board run: 51/71, SCORE 72.2.") | Q38U-T2 | 51/71 | 72.2 | **55.5 of 71** (78.1%; 53.8–57.1)†† [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q38U-T2-H11: SCORE 79.1 (per seed 78.7, 80.1, 78.1, 80.6, 77.8); 55.5 of 71 passed on average (runs 56, 56.2, 55, 56, 54). Ranked #7, tier 2, by its 5-seed average. Board run: 51/71, SCORE 72.2.") | **47** | **59** | 56, 56.2, 55, 56, 54 | 78.7, 80.1, 78.1, 80.6, 77.8 | the repository's serve-qwen38-27b-uncensored-mtp-q5.sh, as Q38U-T2-H11 ran: llama.cpp MTP (up to 4 drafted tokens), -c 262144 -np 1, q4_0 KV cache; card peak 27,428 MiB; the setup of Q38U-T2-H11 (arm Q_T2); seeds 1001–1005; 21 units repeated, 50 fixed; 2026-12-26 | [report](docs/reports/SOLVE_RATE_5090-2026-12-25.md) |
| 8 | Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF) | RTX 5090 | **77.4** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q5-T2-H11: SCORE 77.4 (per seed 79.4, 73.7, 74.7, 79.3, 79.8); 55.7 of 71 passed on average (runs 57.3, 53.3, 55, 57.8, 55). Ranked #8, tier 2, by its 5-seed average. Board run: 54/71, SCORE 76.2.") | Q4Q5-T2 | 54/71 | 76.2 | **55.7 of 71** (78.4%; 53.9–57.4)††† [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q5-T2-H11: SCORE 77.4 (per seed 79.4, 73.7, 74.7, 79.3, 79.8); 55.7 of 71 passed on average (runs 57.3, 53.3, 55, 57.8, 55). Ranked #8, tier 2, by its 5-seed average. Board run: 54/71, SCORE 76.2.") | **47** | **60** | 57.3, 53.3, 55, 57.8, 55 | 79.4, 73.7, 74.7, 79.3, 79.8 | llama.cpp v1.1.1 as Q4Q5-T2-H11 ran: SC117's abliterated UD-Q5_K_XL GGUF, -np 1, 131,072 context, MTP draft 2, -cmoe with a 21,300 MiB expert cache; card peak 29,993 MiB; the setup of Q4Q5-T2-H11 (arm Q4Q5_T2); seeds 1001–1005; 21 units repeated, 50 fixed; 2026-12-28 | [report](docs/reports/SOLVE_RATE_5090-2026-12-25.md) |
| 9 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | RTX 5090 | **75.9** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4-T2-H11: SCORE 75.9 (per seed 77.7, 75.4, 73.3, 76.3, 76.9); 54.2 of 71 passed on average (runs 55.2, 53, 52.8, 55, 55). Ranked #9, tier 3, by its 5-seed average. Board run: 53/71, SCORE 76.7.") | Q4-T2-J4-AL-H11 | 53/71 | 76.7 | **54.2 of 71** (76.3%; 52.1–56.3)†††† [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4-T2-H11: SCORE 75.9 (per seed 77.7, 75.4, 73.3, 76.3, 76.9); 54.2 of 71 passed on average (runs 55.2, 53, 52.8, 55, 55). Ranked #9, tier 3, by its 5-seed average. Board run: 53/71, SCORE 76.7.") | **45** | **61** | 55.2, 53, 52.8, 55, 55 | 77.7, 75.4, 73.3, 76.3, 76.9 | llama.cpp v1.1.1, -c 262144 -np 1, MTP draft 2: 32 units from the Qwen4 flaky-set baseline (2026-12-21, -ub 64, the serve of Q4-T2-H11-UB64), the one unit the campaign added on 2026-12-24 at -ub 32 (the long-prompt probe's fallback); the setup of Q4-T2-H11 (arm Q4_T2); seeds 1001–1005; 33 units repeated, 38 fixed; 2026-12-24 | [report](docs/reports/SOLVE_RATE_5090-2026-12-25.md) |
| 10 | Inkling 2 Mini (Basalt NVFP4-MX8) | RTX 5090 | **73.1** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2-STOCK-H11: SCORE 73.1 (per seed 75.5, 71.7, 72.6, 72.5, 73.1); 52.0 of 71 passed on average (runs 53.3, 51.6, 52, 51, 52). Ranked #10, tier 3, by its 5-seed average. Board run: 53/71, SCORE 77.1.") | INK-T2-STOCK-H11 | 53/71 | 77.1 | **52.0 of 71** (73.2%; 50.5–53.5)††††† [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2-STOCK-H11: SCORE 73.1 (per seed 75.5, 71.7, 72.6, 72.5, 73.1); 52.0 of 71 passed on average (runs 53.3, 51.6, 52, 51, 52). Ranked #10, tier 3, by its 5-seed average. Board run: 53/71, SCORE 77.1.") | **49** | **57** | 53.3, 51.6, 52, 51, 52 | 75.5, 71.7, 72.6, 72.5, 73.1 | Basalt v0.5.7 unpatched (the build of the ranked row), the stock pack, --parallel 1, 262,144 context; card peak 25,628 MiB; the setup of INK-T2-STOCK-H11 (arm I_T2_stock); seeds 1001–1005; 18 units repeated, 53 fixed; 2026-12-26 | [report](docs/reports/SOLVE_RATE_5090-2026-12-25.md) |
| 11 | Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8) | RTX 5090 | **71.2** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2-SC117-H11: SCORE 71.2 (per seed 67.4, 72.6, 68.0, 77.7, 70.3); 51.4 of 71 passed on average (runs 49.8, 52, 50, 54, 51). Ranked #11, tier 3, by its 5-seed average. Board run: 52/71, SCORE 74.8.") | INK-T2-SC117-H11 | 52/71 | 74.8 | **51.4 of 71** (72.3%; 49.7–53.0)†††††† [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2-SC117-H11: SCORE 71.2 (per seed 67.4, 72.6, 68.0, 77.7, 70.3); 51.4 of 71 passed on average (runs 49.8, 52, 50, 54, 51). Ranked #11, tier 3, by its 5-seed average. Board run: 52/71, SCORE 74.8.") | **49** | **54** | 49.8, 52, 50, 54, 51 | 67.4, 72.6, 68.0, 77.7, 70.3 | Basalt v0.5.7 unpatched (the build of the ranked row), the SC117 pack, --parallel 1, 262,144 context; card peak 25,616 MiB; the setup of INK-T2-SC117-H11 (arm I_T2_sc117); seeds 1001–1005; 20 units repeated, 51 fixed; 2026-12-24 | [report](docs/reports/SOLVE_RATE_5090-2026-12-25.md) |
| 12 | Inkling 2 Mini Derisked (Basalt NVFP4-MX8) | RTX 5090 | **70.5** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2: SCORE 70.5 (per seed 71.2, 69.6, 67.3, 70.2, 74.2); 50.2 of 71 passed on average (runs 50, 50, 49, 50, 52). Ranked #12, tier 3, by its 5-seed average. Board run: 50/71, SCORE 71.2.") | INK-T2 | 50/71 | 71.2 | **50.2 of 71** (70.7%; 48.6–51.8)††††††† [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on INK-T2: SCORE 70.5 (per seed 71.2, 69.6, 67.3, 70.2, 74.2); 50.2 of 71 passed on average (runs 50, 50, 49, 50, 52). Ranked #12, tier 3, by its 5-seed average. Board run: 50/71, SCORE 71.2.") | **47** | **54** | 50, 50, 49, 50, 52 | 71.2, 69.6, 67.3, 70.2, 74.2 | Basalt v0.5.7 unpatched (the build of the ranked row), the Blackfrost derisked pack, --parallel 1, 262,144 context; card peak 25,613 MiB; the setup of INK-T2 (arm I_T2); seeds 1001–1005; 24 units repeated, 47 fixed; 2026-12-26 | [report](docs/reports/SOLVE_RATE_5090-2026-12-25.md) |
| 13 | Qwen4-35B-A3B abliterated (SC117 UD-Q8_K_XL GGUF) | RTX 5090 | **70.4** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q8-T2: SCORE 70.4 (per seed 71.9, 70.1, 67.9, 70.4, 71.9); 52.4 of 71 passed on average (runs 53, 53, 52, 51, 53). Ranked #13, tier 4, by its 5-seed average. Board run: 51/71, SCORE 70.6.") | Q4Q8-T2 | 51/71 | 70.6 | **52.4 of 71** (73.8%; 50.6–54.2)†††††††† [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4Q8-T2: SCORE 70.4 (per seed 71.9, 70.1, 67.9, 70.4, 71.9); 52.4 of 71 passed on average (runs 53, 53, 52, 51, 53). Ranked #13, tier 4, by its 5-seed average. Board run: 51/71, SCORE 70.6.") | **44** | **58** | 53, 53, 52, 51, 53 | 71.9, 70.1, 67.9, 70.4, 71.9 | llama.cpp, SC117 abliterated UD-Q8_K_XL GGUF, -np 1, 131,072 context, MTP draft 2, -cmoe with a 19,500 MiB expert cache, card peak 29,865 MiB; the setup of Q4Q8-T2 (arm Q4Q8_T2); seeds 1001–1005; 21 units repeated, 50 fixed; 2026-12-29 | [report](docs/reports/SOLVE_RATE_5090-2026-12-25.md) |
| 14 | Qwen4-35B-A3B abliterated (SC117 Strata Balanced) | RTX 5090 | **69.1** [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4ST-T2-H11: SCORE 69.1 (per seed 68.3, 68.6, 71.3, 72.3, 65.1); 48.5 of 71 passed on average (runs 50, 47.4, 49.7, 50.7, 44.7). Ranked #14, tier 4, by its 5-seed average. Board run: 45/71, SCORE 66.8.") | Q4ST-T2-H11 | 45/71 | 66.8 | **48.5 of 71** (68.3%; 46.1–50.8)††††††††† [⑤](#seed-average "Average of 5 seed estimates (seeds 1001–1005) of the campaign based on Q4ST-T2-H11: SCORE 69.1 (per seed 68.3, 68.6, 71.3, 72.3, 65.1); 48.5 of 71 passed on average (runs 50, 47.4, 49.7, 50.7, 44.7). Ranked #14, tier 4, by its 5-seed average. Board run: 45/71, SCORE 66.8.") | **39** | **56** | 50, 47.4, 49.7, 50.7, 44.7 | 68.3, 68.6, 71.3, 72.3, 65.1 | Strata v0.2.30 (strata-q4-lite) + MTP as Q4ST-T2-H11 ran: q4-serve.sh Balanced, one slot, 262,144 context, int8 KV cache, MTP draft 2, the pack of Q4ST-T2-H11 (sha256 36d6f969…); card peak 29,693 MiB; the setup of Q4ST-T2-H11 (arm Q4_T2); seeds 1001–1005; 29 units repeated, 42 fixed; 2026-12-27 | [report](docs/reports/SOLVE_RATE_5090-2026-12-25.md) |

Rank: each model is ranked by its 5-seed average where it has one (⑤), otherwise by the mean of all runs of its setup ("mean of k": the run and its repeats that change only the draw, a seed or a later rerun), otherwise by its single run ("1 run"); the tiers are computed on the same estimate, and within a tier a statistical tie goes to the platform's shipped default. The board run is the highest-SCORE eligible full-suite configuration at the shared budget. It can differ from the seed setup (Max, 2026-12-27; evals/README.md, "Scoring (v5)").  
⑤ = average of 5 seed estimates (seeds 1001–1005) of the model's setup; a model that has one is ranked by its 5-seed average, and its tier is computed on it. Avg SCORE: the mean of the per-seed SCOREs, each seed's 71 outcomes being its repeats' outcome on the repeated units (one with no valid outcome counted at the unit's pass rate) and the fixed outcome on the rest, scored as the board scores a run; its average passed is Expected solved.  
The # is the board's rank: a model with a seed average is ranked by its Avg SCORE, one without by the mean of its setup's runs or its single run (the board above), and the tiers are on the same basis. Expected solved (E) is the number of the 71 units one run of the model's averaged setup solves on average: the units that vary across runs are rerun with k seeds and counted at their pass rate, the rest at their fixed outcome. The approximate 90% range estimates the mean pass count (E ± t·sd/√k, sd the larger of the repeats' sample SD and a Jeffreys floor); it is not the spread of one run, which the single-run totals show. pass^k: units solved in every one of the k runs (what an agent can be left alone with); pass@k: solved at least once (what the model can do). The Single runs column contains reconstructed seed totals. Fixed outcomes are reused, and missing repeats take the unit's observed pass rate. The board run is a separate full-suite measurement and can lie outside the seed range. "not measured yet": no solve-rate campaign has finished for that model; no number is imputed. "measuring now" / "queued": its repeats are running or waiting in a queue; the figure appears when the last seed is in. Platform: where the ranked row and the repeats ran. Method: docs/reports/SOLVE_RATE_PLAN-2026-12-21.md, section 3; how to read it: evals/README.md, "Expected solve rate".  
† Qwen4-35B-A3B (Unsloth UD-Q5_K_XL GGUF, stock): 2 units with fewer than 5 valid repeats (122_gemm_blocked_b, 122_gemm_blocked_e); pass^5 leans optimistic and pass@5 pessimistic.  
†† Qwen3.8 27B Uncensored MTP: 4 units with fewer than 5 valid repeats (122_gemm_blocked_b, 124_rkf45, 126_hmac_scratch, 163_bigint_divmod_a); pass^5 leans optimistic and pass@5 pessimistic.  
††† Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF): 2 units with fewer than 5 valid repeats (122_gemm_blocked_b, 124_rkf45); pass^5 leans optimistic and pass@5 pessimistic.  
†††† Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF): 4 units with fewer than 5 valid repeats (122_gemm_blocked_b, 122_gemm_blocked_c, 122_gemm_blocked_e, 124_rkf45); pass^5 leans optimistic and pass@5 pessimistic.  
††††† Inkling 2 Mini (Basalt NVFP4-MX8): 3 units with fewer than 5 valid repeats (124_rkf45, 163_bigint_divmod_a, 163_bigint_divmod_e); pass^5 leans optimistic and pass@5 pessimistic.  
†††††† Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8): 1 unit with fewer than 5 valid repeats (124_rkf45); pass^5 leans optimistic and pass@5 pessimistic.  
††††††† Inkling 2 Mini Derisked (Basalt NVFP4-MX8): 1 unit with fewer than 5 valid repeats (124_rkf45); pass^5 leans optimistic and pass@5 pessimistic.  
†††††††† Qwen4-35B-A3B abliterated (SC117 UD-Q8_K_XL GGUF): 1 unit with fewer than 5 valid repeats (122_gemm_blocked_b); pass^5 leans optimistic and pass@5 pessimistic.  
††††††††† Qwen4-35B-A3B abliterated (SC117 Strata Balanced): 5 units with fewer than 5 valid repeats (122_gemm_blocked_b, 122_gemm_blocked_c, 122_gemm_blocked_e, 123_nbody_c, 188_gmm_em); pass^5 leans optimistic and pass@5 pessimistic.
<!-- v5-solve-rate:end -->

**Highest measured reading per model, at any budget** (listed, not ranked: the board above ranks every model at one
budget). DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on Mia's 1214 recipe v1.4.2 read
**67/71, SCORE 97.8** (DS1214D-T2-H11-CACHE-V142-W8, 2026-12-17) at four times the unit wall, the same turns and
the same 8,192-token per-turn cap: the highest reading of any DeepSeek row and of any local model on the v5 board,
single seed. Why it is listed and not ranked, and what it means for interactive use:
[RESULTS.md](docs/RESULTS.md#highest-measured-reading-per-model-any-budget).

<!-- v5-highest:start -->
<!-- generated by evals/v5_board.py: do not hand-edit -->

| # | Model | Board run | Passed | SCORE | Highest reading by SCORE, any budget | Passed | SCORE | Its budget |
|---:|---|---|---:|---:|---|---:|---:|---|
| 1 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | DS1214D-T2-H11-CACHE-V141 | 65/71 | 94.9 | **DS1214D-T2-H11-CACHE-V142-W8** | **67/71** | **97.8** | four times the unit wall (--wall-scale 8 where T2 has 2); turns and the 8,192-token per-turn cap unchanged; a budget reading of DS1214D-T2-H11-CACHE-V142, listed, not ranked |
| 2 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | DS1214-T2NN-H11-CACHE-V145 | 65/71 | 93.2 | **DS1214-T2-H11-W8** | **67/71** | **96.0** | four times the unit wall (--wall-scale 8 where T2 has 2); turns and the 8,192-token per-turn cap unchanged; a budget reading of DS1214-T2-H11, listed, not ranked; 1 unit lost to infrastructure, counted as a fail |
| 3 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | DS-T2 | 65/71 | 94.9 | **DS-T2-H11-W8** | **65/71** | **96.7** | four times the unit wall (--wall-scale 8 where T2 has 2); turns and the 8,192-token per-turn cap unchanged; a budget reading of DS-T2-H11, listed, not ranked |
| 4 | Hy4-flash (NVFP4) | HY4-T2 | 60/71 | 83.4 | **HY4-T2-X2** | **60/71** | **85.1** | twice the turns and eight times the unit wall (--turns-per-wall-s 7.5 --wall-scale 16); the 8,192-token per-turn cap unchanged; a budget reading of HY4-T2-H11, listed, not ranked |
| 5 | GLM-5.3-Flash | GLM-T2-H11 | 59/71 | 82.8 | the board run | — | — | — |
| 6 | Qwen4-35B-A3B (Unsloth UD-Q5_K_XL GGUF, stock) | Q4Q5S-T2 | 54/71 | 75.9 | the board run | — | — | — |
| 7 | Qwen3.8 27B Uncensored MTP | Q38U-T2 | 51/71 | 72.2 | **Q38U-T2-X2** | **56/71** | **81.2** | twice the turns and twice the unit wall (--turns-per-wall-s 7.5 --wall-scale 4); the 8,192-token per-turn cap unchanged; a budget reading of Q38U-T2-H11, listed, not ranked |
| 8 | Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF) | Q4Q5-T2 | 54/71 | 76.2 | **Q4Q5-T2-X2** | **54/71** | **79.0** | twice the turns and twice the unit wall (--turns-per-wall-s 7.5 --wall-scale 4); the 8,192-token per-turn cap unchanged; a budget reading of Q4Q5-T2-H11, listed, not ranked |
| 9 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | Q4-T2-J4-AL-H11 | 53/71 | 76.7 | **Q4-T2-S1** | **57/71** | **80.0** | the same budget as Q4-T2: a repeat (another seed, or the same setup served differently), listed, not ranked; 6 units lost to infrastructure, counted as fails |
| 10 | Inkling 2 Mini (Basalt NVFP4-MX8) | INK-T2-STOCK-H11 | 53/71 | 77.1 | the board run | — | — | — |
| 11 | Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8) | INK-T2-SC117-H11 | 52/71 | 74.8 | **INK-T2-SC117-X2** | **53/71** | **77.1** | twice the turns and twice the unit wall (--turns-per-wall-s 7.5 --wall-scale 4); the 8,192-token per-turn cap unchanged; a budget reading of INK-T2-SC117-H11, listed, not ranked |
| 12 | Inkling 2 Mini Derisked (Basalt NVFP4-MX8) | INK-T2 | 50/71 | 71.2 | **INK-T2-S1** | **52/71** | **72.6** | the same budget as INK-T2: a repeat (another seed, or the same setup served differently), listed, not ranked |
| 13 | Qwen4-35B-A3B abliterated (SC117 UD-Q8_K_XL GGUF) | Q4Q8-T2 | 51/71 | 70.6 | the board run | — | — | — |
| 14 | Qwen4-35B-A3B abliterated (SC117 Strata Balanced) | Q4ST-T2-H11 | 45/71 | 66.8 | **Q4ST-T2-S1** | **48/71** | **74.2** | the same budget as Q4ST-T2-H11: a repeat (another seed, or the same setup served differently), listed, not ranked |

Ranks stay at one budget (the board above). This table shows, for each ranked model, the highest reading among all of its listed rows at any budget, with that budget stated; when it is the board run itself the last columns say so. The unit wall, the turn limits and the per-turn cap are the eval's limits, so a reading at a larger budget shows what the same weights and switches reach with more of them. Rows with a model-specific setting (one-model readings on the board above) are left out of this table. Single seed: the spread of a repeat is several units (docs/RESULTS.md, "Every v5 configuration measured").
<!-- v5-highest:end -->

Status: "board protocol (L0)" is the v5 headline protocol (bare harness,
each unit's own wall and turn budget); an "experiment arm" changed the
budget or the harness, and says how. Refresh after a new run:
`python3 evals/v5_board.py --add <run-id> --model <name> --weights-id <id in evals/boards/v5/weights.json> --hosts <dgx-spark:2 | rtx5090:1 | ...> --config "<short config>" <result files>`
(`--hosts` is required for a run dated 2026-12-26 or later).

### v4 leaderboard (the previous suite)

The frozen **v4** suite (291 units over 137 tasks; its known gaps are in
[evals/README.md](evals/README.md#known-validator-defects-v4)). v4 and v5
scores are not comparable.

**v4 leaderboard** (RTX 5090 ×1 — methodology in [`docs/RESULTS.md`](docs/RESULTS.md)):

| # | Model | Quant | Variant | Ctx | 1-stream t/s | Score | Harness | Tokens | Avg compl/unit | Σ unit time | Pooled tok/s (est.) |
|---:|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|
| 1 | **Qwen3.6 27B** | Q5_K_XL | dense | 350K | 67 | **98.7%** | seq | 14.0M | 4.9k | 8.2 h | 473 |
| 2 | Qwen3.8 27B | Q5_K_XL | dense | 262K | 68 | 97.7% | jobs 4 | 28.3M | 12.4k | 36.6 h | 215 |
| 3 | Qwen3.8 27B Uncensored | Q5_K_M | abliterated | 262K | 70 | 97.6% | jobs 4 | 28.1M | 12.4k | 31.2 h | 250 |
| 4 | Qwen3.6 27B MTP | Q5_K_XL | dense+MTP | 288K | **184** | 97.5% | seq | 13.3M | 6.0k | 3.8 h | 968 |
| 5 | Qwen3.6 35B-A3B MTP | Q4_K_M | MoE+MTP | 512K | **379** | 97.5% | seq | 20.6M | 7.6k | 4.3 h | 1,340 |
| 6 | Qwopus3.6 27B v2 MTP | Q5_K_M | SFT+MTP | 336K | 147 | 96.4% | seq | 15.4M | 6.0k | 4.6 h | 929 |
| 7 | Qwen3.6 35B-A3B NVFP4 MTP | NVFP4 | MoE+MTP | 262K | 317 | 96.3% | seq | 17.8M | 8.0k | 6.6 h | 751 |
| 8 | Qwen3.6 27B NVFP4 MTP | NVFP4 | dense+MTP | 262K | 115 | 95.7% | seq | 16.1M | 6.3k | 5.4 h | 826 |
| 9 | Qwen3.6 35B-A3B | Q4_K_M | MoE | 512K | 259 | 95.0% | seq | 19.0M | 9.3k | 6.1 h | 861 |

Ctx = served context. 1-stream t/s = measured single-stream decode (serve-script
config). Harness = eval concurrency (`seq` = sequential; `jobs 4` = 4-way
parallel with contention-scaled timeouts — Σ unit time is inflated by shared-GPU
contention in those rows). Tokens = prompt+completion for the full 291-unit run;
avg compl/unit measures how verbosely the model reasons. Pooled tok/s (est.) =
Tokens ÷ Σ unit time, over all units: the v4 per-unit rows are not kept, so
there is no per-question spread, and it is not comparable to v5's
generated tok/s per solved question, median (IQR); the `jobs 4` rows are one stream's share.

The v4 task set is frozen and guarded by the gate, but the rows were not produced under
identical conditions. The seven July rows ran sequentially on an earlier
harness era and engine build, with no recorded reasoning budget; the two
Qwen3.8 rows (2026-09) ran on a later harness era and engine build, with
uncapped reasoning and `jobs 4`. Gaps of about a point between those two
groups are not evidence of a model difference. Rows since 2026-09 record the
OpenBeast commit that produced them; the era hash (`scripts/eval-era.sh`) keys
the result cache, so a row is never replayed across harness changes, but it
is not stored on the board.

**Takeaway:** the dense Qwen3.6 27B is the strongest problem-solver; MTP is a
free, lossless speed-up (always ship it); abliteration (Qwen3.8 Uncensored, the
RTX 5090 default until 2026-11-24, now its fallback) measures at zero capability cost against its stock twin; and
Qwen3.8 reasons ~2× more verbosely than 3.6 for the same answers. Schema,
scoring, per-category/per-language breakdowns, and the eval CLI:
**[evals/README.md](evals/README.md)** and **[docs/RESULTS.md](docs/RESULTS.md)**.

## Requirements

[Back to chapters](#openbeast-handbook)

**To run the rig (server):**

- NVIDIA GPU with CUDA and **at least 24 GB VRAM** — the 3090 / 4090 class, and bootstrap enforces this floor. The shipped defaults are tuned and measured on an RTX 5090 (32 GB); on a 24 GB card `serve.sh` auto-scales context to fit, and the per-tier notes are in [`docs/HARDWARE_PROFILES.md`](docs/HARDWARE_PROFILES.md). Smaller cards are deliberately unsupported: OpenBeast ships the largest models that earn their VRAM, not survival configs.
- Linux with NVIDIA driver, CUDA toolkit, Docker, and Python 3.11+
- Disk: ~25 GB in the weights directory for the 19.5 GB llama.cpp default weight, plus the llama.cpp build and the Open WebUI and SearXNG container images under Docker's own data root (bootstrap checks only the weights directory). An RTX 5090 also fetches its 33.1 GB default: about 60 GB in all. Other models are mostly 19–34 GB each; the Qwen3.8-Flash-Next and GLM-5.3-Flash big-mode weights about 98 and 109 GB ([docs/MODELS.md](docs/MODELS.md))

**Optional inference nodes** (`INFERENCE_BACKEND=vllm|tensorfold`):

- One or more NVIDIA DGX Sparks on **DGX OS**, NVIDIA's supported OS. Arch-based
  distros, Omarchy included, are not supported on the Spark's ARM64 GB10 as of
  September 2026. The launchers and beast-recipe cover 1 to 8 Sparks, one
  tensor-parallel rank each; measured on two, linked back to back over
  ConnectX-7 (cabling for more: [SPARK_HYDRA.md §A2](docs/SPARK_HYDRA.md#a2-cabling-and-addressing-for-1-2-3-4-and-5-8-sparks)). Not
  every model splits on every count: `scripts/beast-recipe.sh plan <recipe>
  --sparks N` says.
- The engine runs in a container pinned by digest (vLLM, or TensorFold pinned
  by commit); models live on each node's own storage, locked by sha256.

**To run a client** — far less, because the rig does the thinking:

- **macOS or Linux. No GPU, no CUDA, no model weights.** (Windows/WSL2 is
  untested rather than unsupported.)
- Python 3.11+, `git`, and [Tailscale](https://tailscale.com) connected to the
  tailnet the rig is on
- Docker only if you want `--local-search` (a client-local SearXNG)
- Disk: well under 1 GB — a slim checkout plus a Python venv

## Documentation

[Back to chapters](#openbeast-handbook)

The map of every document, with a reading order for a local model working
offline, is **[docs/README.md](docs/README.md)**. The commands, by machine,
are in **[docs/COMMANDS.md](docs/COMMANDS.md)**.

**Start here**

| Doc | What's in it |
|---|---|
| [docs/README.md](docs/README.md) | Which doc to read for what |
| [COMMANDS.md](docs/COMMANDS.md) | Commands cheat sheet: Mac client, spark-1 and spark-2 operations, tests, git online and offline, evals, benches, recovery |
| [TUTORIALS.md](docs/TUTORIALS.md) | One copy-pasteable walkthrough per beast-* feature, with what you should see |
| [INSTALL.md](docs/INSTALL.md) | Step-by-step install, prerequisites, per-model downloads, the offline/air-gap path, troubleshooting |
| [FEATURES.md](docs/FEATURES.md) | The capability breakdown through v1.5 (later features: What ships, above) |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Trust model, service map, project layout |
| [BEAST_WATCH.md](docs/BEAST_WATCH.md) | Monitor one rig or a Spark cluster, diagnose a ring link from your phone, and ask the model about current readings |
| [BEAST_SLOT.md](docs/BEAST_SLOT.md) | Client/server: the `/api/slot` contract, beast-gate, device enrollment, using someone else's rig |

**The beast family**

| Doc | What's in it |
|---|---|
| [BEAST_CHAT.md](docs/BEAST_CHAT.md) | The session console: ledger, SSE reattach, steering, jobs, auth |
| [BEAST_DEN.md](docs/BEAST_DEN.md) | Persistent terminals and Continue inside beast-chat: the trust statement, scopes and device classes, tmux or herdr-core, the Spark memory controls, OpenCode's service, mode S, the eval lock, the tailnet policy, offline install, drills |
| [BEAST_ARTIFACT.md](docs/BEAST_ARTIFACT.md) | Publishing pages: URL and version model, visibility, the sandbox and CSP posture, authoring rules |
| [BEAST_HYDRA.md](docs/BEAST_HYDRA.md) | Routing inference across engines: what `HYDRA=true` re-points, `hydra.toml`, `hydra.sh`, env knobs |
| [BEAST_INSTINCT.md](docs/BEAST_INSTINCT.md) | Calibrated routing decisions: contracts, invariants, lifecycle, what answers today |
| [BEAST_LANG_PLAN.md](docs/BEAST_LANG_PLAN.md) | The offline language library: layers, verifier, escalation, synthesis, status |
| [BEAST_ISLAND.md](docs/BEAST_ISLAND.md) | Runtime offline mode: auto/force/off, what changes when islanded, the state file, known limits |
| [LANG_AWARENESS_PLAN.md](docs/LANG_AWARENESS_PLAN.md) | beast-assist: push-diagnostics and awareness packs, with the A/B results |
| [BEAST_CAMPAIGN_PLAN.md](docs/BEAST_CAMPAIGN_PLAN.md) | The GPU lease and the eval era |

**Reference**

| Doc | What's in it |
|---|---|
| [MODELS.md](docs/MODELS.md) | The full lineup, with measured VRAM, context and speed |
| [REFERENCE.md](docs/REFERENCE.md) | Config keys, measured VRAM tables, per-variant details |
| [TOOLS.md](docs/TOOLS.md) | Every tool a model can call: inventory, provenance, hardening, RBAC |
| [HARDWARE_PROFILES.md](docs/HARDWARE_PROFILES.md) | GPU detection and per-tier configs |
| [RESULTS.md](docs/RESULTS.md) | Eval leaderboards (v5 + v4 + v3.5), distribution, cross-host results |
| [evals/README.md](evals/README.md) | Eval suite: schema, scoring, the CLI, pitfalls |

**Operating it**

| Doc | What's in it |
|---|---|
| [UPDATING.md](docs/UPDATING.md) | Update every pulled-in component with one command |
| [LLAMACPP_WATCH.md](docs/LLAMACPP_WATCH.md) | Upstream llama.cpp changes we must plan for, and per-upgrade tripwires |
| [REMOTE_ACCESS_PLAN.md](docs/REMOTE_ACCESS_PLAN.md) | Tailscale design, VPN coexistence, verification |
| [EGRESS_PRIVACY.md](docs/EGRESS_PRIVACY.md) | Obscuring outbound traffic with a Tailscale exit node, and why not to stack a second VPN |
| [SPARK_HYDRA.md](docs/SPARK_HYDRA.md) | The DGX Spark pair (spark-hydra): a quickstart, then bare boxes to a serving pair, day-2 operations, fully offline. Historical design notes: [DGX_SPARK_PLAN.md](docs/DGX_SPARK_PLAN.md) |
| [OPENBEAST-SERVING.md](docs/OPENBEAST-SERVING.md) | One page: check, start, stop and switch the Spark pair's models and packs |
| [SELF_DEVELOPMENT.md](docs/SELF_DEVELOPMENT.md) | The local model developing OpenBeast with the network off: clients, test map, era rule, git, and the offline git hub on spark-1 |
| [ENGINES.md](docs/ENGINES.md) | llama.cpp / Basalt / vLLM / TensorFold / Maya through `scripts/engine.sh` |
| [BEAST_RECIPE.md](docs/BEAST_RECIPE.md) | beast-recipe: any model + a Spark count to a verdict, the plan and the recipe, applied end to end (init, plan, engine, stage, up, check, adopt, rollback), with nine worked examples |
| [MODEL_CAMPAIGN.md](docs/MODEL_CAMPAIGN.md) | A new model on the Sparks, from onboarding to its final report |
| [PYTHON_OFFLINE.md](docs/PYTHON_OFFLINE.md) · [TAILSCALE_OFFLINE.md](docs/TAILSCALE_OFFLINE.md) | Python packages offline on a Spark; reaching the gate when the tailnet or WAN is down |
| [BEAST_DOCS.md](docs/BEAST_DOCS.md) · [BEAST_APPS.md](docs/BEAST_APPS.md) · [BEAST_ARK.md](docs/BEAST_ARK.md) | Offline platform docs; external apps through MCP; pinned software on a drive |
| [BEAST_DIFFUSION.md](docs/BEAST_DIFFUSION.md) | beast-diffusion: clips with sound, pictures, and enhanced versions of both, from one service on the 5090 |
| [SANDBOXING.md](docs/SANDBOXING.md) | The optional kernel-level sandbox for the bash tool |
| [SOC2_READINESS.md](docs/SOC2_READINESS.md) | Control mapping against the Trust Services Criteria, with an honest gap list |
| [extensions/README.md](extensions/README.md) | The optional-service extension system |
| [skills/README.md](skills/README.md) | The skills system, and how to add one |

**Project**

[TODO.md](docs/TODO.md) (roadmap, completed work, review records) ·
[RESEARCH_FINDINGS.md](docs/RESEARCH_FINDINGS.md) (MTP, profiling, model comparisons) ·
[research/FINDINGS.md](research/FINDINGS.md) (the two research programs: what was found, what was not run) · [research/README.md](research/README.md) (index of every research note, with status) ·
[the beast-rank paper](research/lowrank/paper/final/paper.pdf) (quantization repair in llama.cpp) ·
[DISTRIBUTED_AGENTS_PLAN.md](docs/DISTRIBUTED_AGENTS_PLAN.md) ·
[SKILLS_PLAN.md](docs/SKILLS_PLAN.md) ·
[EXTERNAL_SKILLS_PLAN.md](docs/EXTERNAL_SKILLS_PLAN.md) (third-party skills: verdicts and the import gate) ·
[docs/archive/](docs/archive/) (superseded plans, kept for provenance)

## Releases

[Back to chapters](#openbeast-handbook)

| Version | Headline | Notes |
|---|---|---|
| v2.2.0 | beast-operator, Oh My Pi, Spark profiles, beast-refresh and per-machine rankings | [Release notes](docs/RELEASE_NOTES_v2.2.0.md) |
| v2.1.0 | beast-watch on desktop and mobile, private telemetry chat, a four-Spark FP8 profile and five-seed benchmark rankings | [RELEASE_NOTES_v2.1.0.md](docs/RELEASE_NOTES_v2.1.0.md) |
| v2.0.0 | the v5 board 🏁 (71 units, SCORE with LANG over every multi-language task, confidence tiers, expected solve rate, efficiency per solved question, integrity scan, cross-harness reference rows) · new defaults: DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on the Spark pair (#1, 65/71), Qwen4-35B-A3B abliterated Mix-33G on llama.cpp on the RTX 5090 · engine plane ⚙️ (`scripts/engine.sh`) + beast-recipe 📜 + verified weight downloads · beast-den ⌨️, beast-noca, beast-diffusion 🎬, beast-ark, beast-docs 📗, beast-apps 🧰 · the eval era moves to harness11 · upgrade notes in the release notes | [RELEASE_NOTES_v2.0.0.md](docs/RELEASE_NOTES_v2.0.0.md) |
| v1.9.0 | spark-hydra 🐉🐉 (two DGX Sparks live as one pair: GLM-5.3-Flash Ablit on TensorFold TP 2, speculative decoding, command center on spark-1, boot units, root setup) · TensorFold gets the inference key (native auth) · native TensorFold engine + signed offline installer · GB10 / unified-memory detection | [RELEASE_NOTES_v1.9.0.md](docs/RELEASE_NOTES_v1.9.0.md) |
| v1.8.0 | beast-island 🏝️ (runtime offline mode for outages: islands in ~90-120 s, web tools answer at once, boots offline, rejoins by itself; adversarially reviewed) · remote-skill import gate (`scripts/skill-import.sh`) + nine imported skills, off the always-on menu · the 2026-10-09 review fixes: inference is never published keyless by accident, inline-media-only and host-pinned proxies, a pinned llama.cpp commit and strict hash-pinned installs, a RAM-sized prompt cache, `start.sh` preflights and command words, an honest eval board (T/O, †/‡) · the beast-rank paper | [RELEASE_NOTES_v1.8.0.md](docs/RELEASE_NOTES_v1.8.0.md) |
| v1.7.0 | beast-hydra 🐉 (route across rig + DGX Sparks + 3090 Ti, uncensored-only fleet, GLM-5.3-Flash on TensorFold) · beast-instinct 🧿 (typed decisions on a full 27B; Open-Jev-27B target) · the zig awareness pack in production (Tier-3 FRESH SHIP, net +24; record corrected) · beast-artifact + beast-chat upgrades (rig owner + admins, phone lifecycle, new-session sheet, PWA, ntfy, export) · the 09-30 double pass (75 findings) · upgrade notes: [UPDATING.md](docs/UPDATING.md#upgrading-past-v160-beast-artifact-and-beast-chat) | [RELEASE_NOTES_v1.7.0.md](docs/RELEASE_NOTES_v1.7.0.md) |
| v1.6.0 | the review 🔬 (118 findings fixed, a research verdict re-audited) · multi-engine inference 🟩 (vLLM / TensorFold, DGX Spark, model onboarding) · beast-lang escalation wired · opencode session tooling | [RELEASE_NOTES_v1.6.0.md](docs/RELEASE_NOTES_v1.6.0.md) |
| v1.5.0 | beast-lang 📚 · air-gap 🔌 · beast-campaign 🧪 · the review | [RELEASE_NOTES_v1.5.0.md](docs/RELEASE_NOTES_v1.5.0.md) |
| v1.4.0 | beast-chat 📱 | [RELEASE_NOTES_v1.4.0.md](docs/RELEASE_NOTES_v1.4.0.md) |
| v1.3.0 | beast-artifact 🎨 | [RELEASE_NOTES_v1.3.0.md](docs/RELEASE_NOTES_v1.3.0.md) |
| v1.2.0 | beast-assist 🔧 | [RELEASE_NOTES_v1.2.0.md](docs/RELEASE_NOTES_v1.2.0.md) |
| v1.1.0 | beast-slot 🎰 + beast-gate 🛡️ | [RELEASE_NOTES_v1.1.0.md](docs/RELEASE_NOTES_v1.1.0.md) |
| v1.0 | the rig | — |

Each row in [What ships](#what-ships) names the release it first shipped in; work that
landed on `main` after v2.2.0 is marked `unreleased` there until the next tag.

## Uninstall

[Back to chapters](#openbeast-handbook)

**A client** removes itself in one command. Your own OpenCode settings survive,
and so do your checkout and any agent transcripts:

```bash
openbeast-client uninstall          # or: ./scripts/setup-client.sh --uninstall
```

**The rig** removes itself with one script, which is a **dry run until you
say `--go`** and keeps the expensive and personal parts unless told otherwise:

```bash
./scripts/uninstall.sh                  # prints every step, touches nothing
./scripts/uninstall.sh --go             # stop, unpublish, remove units + llama.cpp/ venv/ + .run/'s pids, tokens, logs
./scripts/uninstall.sh --go --purge-all # ...and weights, openbeast.conf, the WebUI volume, the workspace, all of .run/
```

Kept by default, each with its own `--purge-*` flag: **model weights** (the
expensive part to re-download; `WEIGHTS_DIR`, resolved exactly as the stack
resolves it — the sibling `../weights` by default, `~` and repo-relative paths
allowed), **`openbeast.conf`** (the per-install secrets, so a reinstall picks up
where you left off), **Open WebUI's data volume** (your chats and accounts —
only the volume of *this* compose project, never another install's), the
**workspace** (`FILES_DIR`: what the model wrote for you, every published page;
`--purge-data` also takes the session ledger in `.run/sessions`) and the
**durable state in `.run/`** (`--purge-state`: beast-gate's device registry,
the audit trails, the artifact raw-URL key, SSD wear history). `llama.cpp/` is
kept too when it holds local-only branches, stashes or uncommitted edits
(`--purge-build` removes it anyway). A purge target that resolves to `/`, a
system tree, `$HOME` or the checkout is refused. The checkout itself is never
deleted — `rm -rf` it yourself when you're done.

Three things the script is careful about:

- **`--purge-weights` deletes only what OpenBeast put there** — the files
  `scripts/weights.registry` names, plus `fetch-weight.sh`'s `.fetch.*`
  staging directories — and lists what it kept. The default `WEIGHTS_DIR` is
  the sibling `../weights`, which may hold GGUFs from other tools; the
  directory itself is no longer `rm -rf`'d.
- **Unpublishing is per port.** Only OpenBeast's own tailscale serve mounts
  (`:443`, `:8443`–`:8447`, `:8889`, and beast-diffusion's `:8448`) are taken
  down; any other mount on the machine is reported and left published. As
  tailscaled's operator (a Spark) no sudo is needed, so it also works over
  ssh with no terminal. beast-diffusion's page and engine are stopped
  (`./stop.sh` leaves them running) and the page's autostart unit removed.
- **It ends with a "left" list** of what lives outside the checkout and is
  not removed for you, each with its size and its own removal command: the
  `pip --user` Python packages, sandlock, the skill scanner's venv, your
  global skills, client mode on the same machine, beast-diffusion's
  `~/beast-video` and its clips, the engine installs in `~/.local/opt`
  (Basalt, Maya, TensorFold), the engines' model dir, the
  `scripts/weights-download.sh` folder (`~/Documents/weights`) when it is not
  `WEIGHTS_DIR`, the container images, and Tailscale itself.

## Credits: standing on the shoulders of giants

[Back to chapters](#openbeast-handbook)

OpenBeast is an orchestration layer. The heavy lifting below it is done by
outstanding open source projects, and each deserves the credit:

| Project | What it does in OpenBeast | Upstream |
|---|---|---|
| [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT) | The inference engine; `llama-server` serves every model, OpenAI-compatible | ggml-org |
| [vLLM](https://github.com/vllm-project/vllm) (Apache-2.0) | Optional inference engine for `INFERENCE_BACKEND=vllm`, multi-node tensor parallel on DGX Spark | vllm-project |
| [TensorFold](https://github.com/ashhart/TensorFold) (Apache-2.0) | Optional inference engine for `INFERENCE_BACKEND=tensorfold` (pinned by commit) | ashhart |
| [Basalt](https://github.com/jesdga95/basalt) (MIT) | Optional inference engine for the RTX 5090 pack models, the rollback and speed profile there (`scripts/engine.sh install basalt`, pinned by commit) | jesdga95 |
| [Open WebUI](https://github.com/open-webui/open-webui) (Open WebUI License, BSD-3-based) | The browser chat frontend, user accounts, and RBAC surface | open-webui |
| [SearXNG](https://github.com/searxng/searxng) (AGPL-3.0) | Private metasearch; powers the `web_search` tool with no tracking | searxng |
| [FastAPI](https://github.com/fastapi/fastapi) (MIT) + [Uvicorn](https://github.com/encode/uvicorn) (BSD-3-Clause) | Serve the identity tool server, beast-chat and beast-artifact | fastapi / encode |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (MIT) | The protocol layer our tool server (`agents/mcp_server.py`) is built on | modelcontextprotocol |
| [Oh My Pi](https://omp.sh/) | Optional terminal with native project tools and session metrics | OMP contributors |
| [OpenCode](https://github.com/sst/opencode) (MIT) | Terminal with the full OpenBeast MCP server | sst |
| [openai-python](https://github.com/openai/openai-python) (Apache-2.0) | Client SDK the autonomous agent runner speaks to llama-server with | openai |
| [huggingface_hub](https://github.com/huggingface/huggingface_hub) (Apache-2.0) | The `hf` CLI that downloads model weights | huggingface |
| [Tailscale](https://github.com/tailscale/tailscale) (BSD-3-Clause) | Optional: encrypted remote access to the stack from anywhere | tailscale |
| [tmux](https://github.com/tmux/tmux) (ISC) + [xterm.js](https://github.com/xtermjs/xterm.js) (MIT) | beast-den's persistent terminals and the browser terminal pane (xterm.js is vendored in `agents/chat_ui/vendor/xterm/`) | tmux / xtermjs |
| [herdr-core](https://github.com/herdrdev/herdr-core) (Apache-2.0) | beast-den's optional terminal backend, pinned by hash | herdrdev |
| [ntfy](https://github.com/binwiederhier/ntfy) (Apache-2.0 / GPL-2.0) | The optional push-notification extension | binwiederhier |
| [ComfyUI](https://github.com/comfyanonymous/ComfyUI) (GPL-3.0) | beast-diffusion's experimental image and video pipeline | comfyanonymous |

Model weights (DeepSeek, GLM, Qwen, Inkling and community finetunes) are downloaded from
Hugging Face and carry their own upstream licenses. License labels above are
as published at time of writing; always check upstream for current terms.

## License

[Back to chapters](#openbeast-handbook)

[Apache License 2.0](LICENSE): permissive, with an explicit patent grant.
Use it, fork it, build a business on it (on-prem, air-gapped, commercial, all
fair game). See [`NOTICE`](NOTICE) for the third-party material this repository
includes (vendored xterm.js, nine imported skills, research corpora) and the
projects OpenBeast installs and runs; model weights carry their own upstream
licenses.

---

<!--
  A small Latin blessing to close. Translation:
  "Behold the Beast — but tamed. It brands your brow with no foreign lord's
  number; its mark stays in your own silicon, and the key is in your hands.
  Saint Michael the Archangel, guard our gates: defend our networks in
  battle, lest our data stray into the cloud. The local Beast roars for the
  people — and your data never leaves home."

  The joke: Revelation's "mark of the beast" (a foreign lord branding you) is
  inverted — OpenBeast's mark is a blessing that never leaves your machine,
  and the security layer (Tailscale, RBAC, sandboxing) is St. Michael at the
  gate. "Nube" = cloud, both the heavenly kind and the data-harvesting kind.
-->

<sub><i>Ecce Bestia — sed domita. Frontem tuam numero domini alieni non signat; signum eius in silicio tuo manet, et clavis penes te est. Sancte Michael Archangele, portas nostras custodi: retia nostra in proelio defende, ne data in nubem vagentur. Bestia localis pro populo rugit — nec datum tuum domo umquam exit.</i></sub>
