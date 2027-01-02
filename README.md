# 🦁 OpenBeast

**Run a private AI workstation on your own hardware.** Serve a model on a Linux
GPU workstation or NVIDIA DGX Sparks. Work from your terminal, browser or
phone. A connected laptop needs no GPU or model download.

[![Release](https://img.shields.io/github/v/release/MaximilianKhan/openbeast)](https://github.com/MaximilianKhan/openbeast/releases/latest)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

[Website](https://openbeast.ai/) · [Handbook](HANDBOOK.md) · [Documentation](docs/README.md) · [Benchmarks](https://openbeast.ai/benchmarks/) · [Commands](docs/COMMANDS.md)

> **New in [v2.2.0](docs/RELEASE_NOTES_v2.2.0.md) · beast-operator**
> Let Codex or Claude Code delegate independent tasks to local models while
> you keep control of the plan and review. Workers share available streams,
> ask questions and request help. Experimental and off by default.
> [Try the simulator](https://openbeast.ai/beast-operator/) · [Set up a controller](docs/BEAST_OPERATOR_V2.md)

<a id="serving-from-dgx-sparks-spark-hydra-"></a><a id="requirements"></a><a id="uninstall"></a>

## Install

Choose the machine you’re using. If you already have a rig, start with the client.

| I have… | Start here |
| --- | --- |
| Two DGX Sparks | [Set up the pair](docs/SPARK_HYDRA.md) and check the network links |
| Four DGX Sparks | [Serve DeepSeek FP8 on a ring](docs/MIA4.md) and [choose a stream profile](docs/SPARK_PROFILES.md) |
| A Linux PC with an NVIDIA GPU | [Check requirements](HANDBOOK.md#requirements) and [install the server](docs/INSTALL.md) |
| A Mac or Linux laptop | [Connect to an existing rig](HANDBOOK.md#-a-client-use-a-rig-from-your-laptop) |
| An existing installation | [Upgrade safely](docs/UPDATING.md) or [uninstall](HANDBOOK.md#uninstall) |

<a id="-the-rig-one-command"></a>

### Start a single-GPU rig

For Linux with Docker and at least 24 GB of NVIDIA VRAM, run the installer
from a fresh checkout. Use the Spark guides above for DGX hardware.

```bash
git clone https://github.com/MaximilianKhan/openbeast
cd openbeast
./bootstrap.sh
```

[Verify the installation](docs/INSTALL.md#6-verify) · [Troubleshoot](docs/INSTALL.md#troubleshooting)

<a id="-a-client-use-a-rig-from-your-laptop"></a><a id="remote-access-tailscale"></a>

### Connect a laptop

First [prepare the rig](docs/INSTALL.md#rig-side-first) and join its Tailscale network.
On the laptop, install Python 3.11 or newer, Git and curl. From a checkout
on that laptop, run the following for a rig named `beast`.

```bash
./scripts/setup-client.sh
openbeast-client status
```

**Use a rig you trust.** The model receives conversation content, which can
include files and tool output. Terminal tools run on your laptop and can
change local files. [Read the trust model](docs/BEAST_SLOT.md#using-someone-elses-rig).

<a id="the-beast-family"></a><a id="beast-assist---the-compiler-joins-the-agent-loop"></a><a id="beast-artifact---a-url-for-anything-the-model-renders"></a><a id="beast-spark-profile--four-spark-serving-capacity"></a><a id="beast-operator--give-local-models-independent-tasks"></a><a id="beast-chat---the-rigs-sessions-from-your-phone"></a><a id="beast-den---terminals-that-outlive-the-viewer"></a><a id="beast-lang---the-offline-language-library"></a><a id="beast-island--the-rig-that-just-lost-the-internet-"></a><a id="beast-campaign---measurement-you-can-trust"></a>

## Using the stack

[Browse all tools and tutorials](HANDBOOK.md#the-beast-family) or pick a task below.

| To… | Open |
| --- | --- |
| Code in a terminal | [Oh My Pi](docs/OMP.md) or [OpenCode](docs/INSTALL.md#opencode-terminal-coding-agent) |
| Chat in a browser or follow a job from your phone | [Open WebUI and clients](HANDBOOK.md#using-the-stack) · [beast-chat](docs/BEAST_CHAT.md) · [Persistent terminals](docs/BEAST_DEN.md) |
| Delegate work and inspect the queue | [beast-operator](docs/BEAST_OPERATOR_V2.md) · [Dashboard shortcut](docs/BEAST_OPERATOR_V2.md#install-the-bop-shortcut) |
| Prepare for offline work | [Air-gap guide](docs/BEAST_ARK.md) · [Offline behavior](docs/BEAST_ISLAND.md) |
| Monitor updates without installing them | [Nightly reports with beast-refresh](docs/BEAST_REFRESH.md) |

<a id="beast-watch---follow-a-request-across-the-cluster"></a>

### See the cluster

[beast-watch](docs/BEAST_WATCH.md) shows active requests, GPU and memory
use, storage and network paths. Select the dashboard image for setup instructions.

[![beast-watch overview showing four GPUs, eight verified network paths and two active requests](docs/images/beast-watch-overview.png)](docs/BEAST_WATCH.md)

<a id="models"></a><a id="evals--benchmarking"></a><a id="v5-leaderboard"></a><a id="v4-leaderboard-the-previous-suite"></a><a id="seed-average"></a>

## Models and benchmarks

| System | Default model |
| --- | --- |
| DGX Spark pair | [DeepSeek-V4.1-Flash-1214-DERISKED](docs/SPARK_HYDRA.md) on TensorFold |
| RTX 5090 | [Qwen4-35B-A3B abliterated, Mix-33G](docs/MODELS.md) on llama.cpp |
| Other supported GPUs | Qwen3.8 27B Uncensored MTP Q5 on llama.cpp |

The 5090 rollback is Inkling 2 Mini on Basalt. Defaults balance speed, context
and quality. [Compare the measured configurations](docs/RESULTS.md) across
71 coding units or [inspect the evaluation method](evals/README.md).

**4× DGX Spark benchmarks and recommended system configurations are coming soon.**
The current Spark scores come from two machines. [Four-Spark serving measurements](docs/SPARK_PROFILES.md)
cover throughput and latency. The [first four-Spark pilot](docs/reports/V5_GEMM_DARWIN_2027-01-02.md)
remains unranked. See the [benchmark audit](docs/reports/V5_REGRADES_2027-01-02.md) for corrected historical scores.

## Architecture

<details>
<summary>Expand the full architecture diagram</summary>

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

</details>

[How the services connect](docs/ARCHITECTURE.md) · [Network access](HANDBOOK.md#remote-access-tailscale) · [Security](SECURITY.md)

<a id="what-ships"></a><a id="air-gap--the-rig-that-never-sees-the-internet-"></a><a id="why-openbeast"></a><a id="what-only-openbeast-does"></a><a id="our-opinion"></a><a id="documentation"></a><a id="releases"></a><a id="credits-standing-on-the-shoulders-of-giants"></a><a id="license"></a>

## Explore further

[Open the full handbook](HANDBOOK.md) for setup details, diagrams and the historical benchmark tables.

[What ships](HANDBOOK.md#what-ships) · [Feature guides](docs/README.md#the-beast-family-one-page-per-feature) · [Why OpenBeast](HANDBOOK.md#why-openbeast) · [Release history](HANDBOOK.md#releases)

[Contribute](CONTRIBUTING.md) · [Roadmap](docs/TODO.md) · [Credits](HANDBOOK.md#credits-standing-on-the-shoulders-of-giants) · [Apache 2.0](LICENSE) · [Third-party notices](NOTICE)
