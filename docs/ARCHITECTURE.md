# Architecture & project layout

[All guides](README.md) · [Service diagram](../HANDBOOK.md#architecture) · [Project structure](#project-structure) · [Security policy](../SECURITY.md)

Two diagrams, two different jobs. **§1 is the trust model** — which machine
does what, and what is allowed to cross between them. **§2 is the service
map** — what actually runs inside the rig, and where identity is enforced.
Read §1 to understand the product; read §2 to understand the implementation.
**§3 describes the November 2026 deployment** including the four machines, which process
runs where, and the paths and ports that connect them.

## 1. The trust model — local tools and remote inference

OpenBeast runs as one **command center** (the rig) and, optionally, any number
of **clients**. **Tools execute where the client runs.** OpenCode uses
the full local MCP server. [Oh My Pi](OMP.md) uses native project tools
and a private MCP service for retrieval. Its session relay forwards
inference to one enrolled model. Clients also query rig status and may
send searches to the rig’s SearXNG service.

> **This diagram's job:** show what crosses the machine boundary and what
> never does. Ports are annotations, not the structure.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 340, "curve": "basis", "nodeSpacing": 45, "rankSpacing": 55}}}%%
flowchart LR
    subgraph TAILNET["🔒 YOUR TAILNET — WireGuard · device-authenticated · never funneled to the public internet"]

        subgraph CLIENT["💻 CLIENT — any Mac / Linux laptop &nbsp;(optional, purely additive)"]
            omp["⌨️ <b>Oh My Pi</b><br/>native project tools + private MCP"]
            omp --> relay["Local session relay"]
            cagent["⌨️ <b>OpenCode</b> · <b>openbeast-client</b><br/>the agent loop runs HERE"]
            ctools["⚙️ <b>19 tools</b> — bash · files · grep · spawn<br/>they act on THIS laptop's disk"]
            cagent --> ctools
        end

        subgraph OTHER["📱 ANY OTHER TAILNET DEVICE — browser only"]
            phone["📱 <b>Phone · tablet · work laptop</b><br/>no OpenBeast install needed"]
        end

        subgraph RIG["🖥️ RIG — the command center &nbsp;(full stack, always on)"]
            gate["🛡️ <b>beast-gate</b> &nbsp;<i>(opt-in)</i><br/>per-device keys · route allowlist · audit"]
            brain["🧠 <b>llama.cpp + GPU</b><br/>every token is generated HERE"]
            cc["🌐 Open WebUI · 🔑 tool server<br/>🔎 SearXNG · 📊 beast-watch<br/><i>all bound to 127.0.0.1</i>"]
            console["📱 <b>beast-chat</b> + ⌨️ <b>beast-den</b> &nbsp;<i>(opt-in)</i><br/>agent sessions · persistent terminals<br/>reads: tailnet login · terminals + writes: device key"]
            gate --> brain
        end
    end

    relay ==>|"one enrolled model · :8443"| gate
    omp -.->|"rig search :8889"| cc
    ctools ==>|"<b>INFERENCE ONLY</b> — prompts up, tokens down<br/>tool output can enter prompts &nbsp;·&nbsp; :8443"| gate
    ctools -.->|"gate OFF = the default:<br/>straight to llama-server"| brain
    cagent -.->|"rig status :8444<br/>web search :8889"| cc
    phone ==>|"browser chat · :443"| cc
    phone -.->|"console + terminals · :8445"| console

    classDef client fill:#e0f2fe,stroke:#0284c7,stroke-width:2px,color:#0c2733;
    classDef rig fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#0b2417;
    classDef sec fill:#fef3c7,stroke:#d97706,stroke-width:2px,stroke-dasharray:5 3,color:#3a2503;
    class omp,relay,cagent,ctools,phone client;
    class brain,cc rig;
    class gate,console sec;
    style TAILNET fill:#fafaf9,stroke:#dc2626,stroke-width:3px,color:#7f1d1d;
    style CLIENT fill:#f0f9ff,stroke:#0284c7,stroke-width:2px,stroke-dasharray:6 4;
    style RIG fill:#f0fdf4,stroke:#16a34a,stroke-width:2px;
    style OTHER fill:#f8fafc,stroke:#64748b,stroke-width:2px,stroke-dasharray:6 4;
    linkStyle 2 stroke:#0284c7,stroke-width:4px;
```

**Reading it.**

- **The red box is the whole security perimeter.** Nothing in this
  architecture is ever reachable from the public internet: every service binds
  `127.0.0.1`, and the only way in is Tailscale's authenticated WireGuard mesh.
  `tailscale funnel` is deliberately never used, and `setup-tailscale.sh` never
  offers it.
- **Thick arrows show inference.** Prompts go up,
  tokens come down. The client's `bash`, `read_file`, `edit_file` and `grep`
  execute in the client's own process against the client's own disk — the rig
  never runs them and has no path to the client's filesystem.
- **File contents can travel as model context.** Reads and command output
  can enter the next prompt. Treat the rig as a trusted recipient.
  Status and search are separate services. A client can run its own SearXNG
  with `--local-search`. Either search setup can forward queries to outside
  engines, and fetching a public page contacts its host.
- **The client is purely additive.** The rig keeps running its full stack
  unchanged whether zero or ten clients are attached.
- **The beast-gate box is dashed because it is opt-in.** With `EDGE_GATE=false`
  (shipped default) and no `LLAMA_API_KEY`, `setup-tailscale.sh` leaves `:8443`
  unpublished. It maps `:8443` straight at llama-server only behind a shared
  `LLAMA_API_KEY` or with `--i-accept-open-inference`, and then every tailnet
  peer reaches llama-server's *entire* route table — `/slots`, `/props`,
  `POST /lora-adapters`, `/v1/stream/<id>` (the key gates access, not routes).
  `EDGE_GATE=true` routes it through beast-gate instead, which allowlists the
  OpenAI routes and gives each device its own revocable key.
  Full detail: [`BEAST_SLOT.md`](BEAST_SLOT.md).
- **The console box is dashed for the same reason.** beast-chat
  (`BEAST_CHAT`) and beast-den inside it (`BEAST_DEN`) are the one place a
  browser device can *act* on the rig, on `:8445`: steer an agent, start a
  job, type into a persistent terminal. A den write is operator code
  execution, so it needs an enrolled device key with the `den` scope on top
  of a tailnet login; a phone's `den` always expires. Nothing on that path
  crosses to a client: a terminal runs on the host that holds it.
  [`BEAST_DEN.md`](BEAST_DEN.md).
- **The brain can move off the rig.** `INFERENCE_BACKEND=vllm|tensorfold`
  plus `INFERENCE_URL` point the whole command center (WebUI, router, gate,
  spawned agents, `/api/slot`) at an OpenAI-compatible server on other boxes —
  live since v1.9.0 as spark-hydra: two DGX Sparks, tensor-parallel, with
  their own command center on spark-1. Since 2026-12-20 the pair serves DeepSeek-V4.1-Flash-1214-DERISKED
  (Mia EXL3 v3, 2.9 bpw, abliterated) by default, by Max's decision. Since
  2026-12-24 it runs on Mia's 1214 recipe v1.6.1 (`1035d44`); v1.5.2 is the
  recipe rollback. The adopted recipe is `dsv41-1214d` (unit
  `beast-recipe-dsv41-1214d`): four streams, 524,288 tokens per conversation.
  `beast-spark dsd` serves it and makes it the boot selection by linking its
  unit into `default.target.wants`. The one-command rollback is
  DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), `beast-spark ds`:
  eight streams, 524,288 tokens per conversation, the default from 2026-11-18
  to 2026-12-20. GLM-5.3-Flash (1,048,576 tokens) is staged as the
  alternative, one command away through beast-spark (§3). Each model's v5
  rows and their history are on the board, [`RESULTS.md`](RESULTS.md).
  A dedicated user unit on spark-1 manages both ranks. The command center then launches,
  supervises and kills no model server (`INFERENCE_MANAGED=false`);
  everything else in this picture is unchanged. Runbook:
  [`SPARK_HYDRA.md`](SPARK_HYDRA.md); original design notes:
  [`DGX_SPARK_PLAN.md`](DGX_SPARK_PLAN.md).
- **Models bigger than the card stream their experts from RAM.** On the one
  RTX 5090 a MoE model's routed experts can live in host RAM while a VRAM
  cache (llama.cpp v1.0.0 `--moe-cache-mib`) holds the hot ones: Flash-Next
  in the daily 75% memory scope, and opt-in **big mode** (GLM-5.3-Flash),
  whose serve script declares its own 90% scope, on the rig only. While big
  mode runs, hydra's rig deployment reads MISMATCH and `routes.beast` falls
  to the next node, or 503s on a rig-only install. A fourth engine (Project
  Maya) is admitted only after it measures 1.5x llama.cpp on the rig.
  Runbook: [`WEIGHT_STREAMING.md`](WEIGHT_STREAMING.md).

## 2. Inside the command center — two planes

The rig splits cleanly into two planes. The **tool plane** does things — runs
shell commands, reads and writes files, searches the web — and is *never*
published to the tailnet. The **inference plane** generates tokens and is the
only surface that is. Everything else is a frontend or an optional service
hanging off one of the two.

> **This diagram's job:** name the real processes, their ports, and the two
> places where identity is enforced. This is the implementation view; §1 is
> the one to reason about trust with.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 380, "curve": "basis", "nodeSpacing": 45, "rankSpacing": 70}}}%%
flowchart TB
    webui["🌐 <b>Open WebUI</b> · :3000<br/>browser chat · accounts · roles"]
    opencode["⌨️ <b>OpenCode</b><br/>terminal coding agent"]
    agentsh["🔁 <b>agent.sh</b> → <code>runner.py</code><br/>headless autonomous agent"]
    remote["📡 <b>Remote tailnet device</b><br/>(diagram 1) · arrives on :8443"]

    subgraph TOOLPLANE["🔑 TOOL PLANE — runs on the rig, acts on the rig · NEVER published"]
        its["<b>Identity tool server</b> · :3001<br/><code>agents/openapi_tools.py</code><br/>RBAC profile keys · per-user file shards · audit<br/><i>authenticates the HUMAN</i>"]
        mcp["<b>MCP tool surface — 19 tools</b><br/><code>agents/mcp_server.py</code> · stdio, no port<br/>adds skill · start/start_skill/check/tail/list/stop_agent<br/>publish_artifact · list_artifacts · language_reference · platform_docs"]
        core["<b>Tool primitives</b> · <code>agents/tools.py</code><br/>bash · read/write/edit/list/grep<br/>fetch (SSRF-guarded) · web_search<br/><i>+ push-diagnostics on write/edit (opt-in)</i>"]
        its --> mcp --> core
    end

    subgraph INFPLANE["🧠 INFERENCE PLANE — the ONLY surface published to the tailnet"]
        gate["🛡️ <b>beast-gate</b> · :8090 <i>(opt-in)</i><br/><code>agents/edge.py</code><br/>per-device keys · route allowlist<br/>rate + in-flight caps · audit<br/><i>authenticates the DEVICE</i>"]
        llama["<b>llama.cpp server</b> · :8080<br/>OpenAI-compatible · continuous batching<br/>unified KV · MTP speculative decode<br/>context auto-scaled to VRAM · 24 GB floor"]
        hydra["🐉 <b>beast-hydra</b> · :8095 <i>(opt-in)</i><br/><code>agents/hydra.py</code><br/>routes on <code>model</code> · health · failover<br/>before the first byte · strict pins"]
        gate --> llama
        gate -.->|"HYDRA=true"| hydra
        hydra -.-> llama
    end
    instinct["🧿 <b>beast-instinct</b> · :8094 <i>(opt-in)</i><br/><code>agents/instinct/</code><br/>calibrated decisions · shadow until gated<br/><i>never a pool, never behind hydra or the gate</i>"]

    router["🧭 <b>Agent router</b> · :8088<br/><i>(opt-in; OFF by default —<br/>WebUI then calls llama.cpp direct)</i>"]
    searxng["🔎 <b>SearXNG</b> · :8888<br/>private metasearch"]
    dash["📊 <b>beast-watch</b> · :3002 <i>(extension)</i><br/>serves /api/slot"]
    artifact["🎨 <b>beast-artifact</b> · :3004 <i>(opt-in)</i><br/><code>agents/artifact_server.py</code><br/>versioned page store · gallery + viewer<br/>sandboxed opaque-origin render · CSP<br/>owner: the rig or a login · admins<br/><i>publish: loopback-only · manage: + artifact-scoped key</i>"]
    chat["📱 <b>beast-chat</b> · :3003 <i>(opt-in)</i><br/><code>agents/chat_server.py</code> + <code>sessions.py</code><br/>session ledger · SSE reattach by offset<br/>say / pause / stop · export · presets<br/>spawns agents + jobs (own scope under -d)<br/>Continue · beast-den terminals via tmux <i>(BEAST_DEN)</i><br/><i>reads: tailnet identity · writes: device key (chat scope; den scope for terminals)</i>"]
    jobs["🧾 <b>job.sh</b><br/>any long command, registered in the ledger"]
    den["⌨️ <b>beast-den</b> · inside beast-chat <i>(opt-in, BEAST_DEN)</i><br/><code>agents/den.py</code> + <code>den_api.py</code> · no port of its own<br/>persistent terminals: shell · OpenCode · CLI agent · watcher<br/>held by tmux, or a pinned herdr-core<br/><i>read: den-read key · write: den key + lease</i>"]
    ntfy["🔔 <b>ntfy</b> · :3005 <i>(extension)</i><br/>push server · tailnet :8447<br/><i>title + state + link only</i>"]

    subgraph LANG["📚 BEAST-LANG — <code>agents/lang/</code> · the installed toolchain is ground truth"]
        corpus["📖 <b>L0 corpus</b><br/><code>lang-library.sh acquire</code>"]
        intro["🔬 <b>L1 introspection</b><br/>what the compiler HAS"]
        verify["✅ <b>verifier</b><br/>old fails · new compiles"]
        escal["🎯 <b>escalation index</b><br/>diagnostic → confirmed card"]
        corpus --> verify
        intro --> verify
        verify --> escal
    end

    webui -->|"tool calls +<br/>identity headers"| its
    opencode -->|"MCP over stdio"| mcp
    agentsh -->|"imports the<br/>primitives directly"| core
    remote ==> gate

    webui -->|"chat completions"| router
    router -->|"no spawn intent →<br/>pass through"| llama
    router -.->|"HYDRA=true"| hydra
    hydra -.->|"instinct-route/1"| instinct
    router -.->|"ROUTER_INSTINCT"| instinct
    router -.->|"spawn intent →<br/>start_agent"| its

    core -->|"web_search"| searxng
    core -.->|"spawned agents<br/>think on the GPU"| llama
    dash -.->|"health · slots · queue"| llama
    mcp -.->|"publish_artifact"| artifact
    mcp -.->|"language_reference"| verify
    core -.->|"beast-assist error<br/>(opt-in escalation)"| escal
    chat -->|"--session-id --steer"| agentsh
    chat --> jobs
    chat -.->|"/api/den/*"| den
    chat -.->|"export"| artifact
    chat -.->|"session ended"| ntfy

    classDef fe fill:#e0f2fe,stroke:#0284c7,stroke-width:2px,color:#0c2733;
    classDef tool fill:#ede9fe,stroke:#7c3aed,stroke-width:2px,color:#2a1150;
    classDef inf fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#0b2417;
    classDef sec fill:#fef3c7,stroke:#d97706,stroke-width:2px,color:#3a2503;
    classDef optin fill:#fef3c7,stroke:#d97706,stroke-width:2px,stroke-dasharray:5 3,color:#3a2503;
    classDef aux fill:#f1f5f9,stroke:#64748b,stroke-width:2px,color:#0f172a;
    class webui,opencode,agentsh,remote fe;
    class mcp,core tool;
    class its sec;
    class llama inf;
    class gate,router,artifact,chat,hydra,instinct,den optin;
    class searxng,dash,jobs,ntfy aux;
    classDef lang fill:#fff7ed,stroke:#ea580c,stroke-width:2px,color:#431407;
    class corpus,intro,verify,escal lang;
    style LANG fill:#fffbeb,stroke:#ea580c,stroke-width:2px,color:#431407;
    style TOOLPLANE fill:#faf5ff,stroke:#7c3aed,stroke-width:3px,color:#3b0764;
    style INFPLANE fill:#f0fdf4,stroke:#16a34a,stroke-width:3px,color:#052e16;
```

**How to read it.**

- **Three frontends, one tool implementation.** The **browser path** (Open
  WebUI) calls the **identity tool server** (`agents/openapi_tools.py`, which
  replaced the generic MCPO proxy in v1.1): it reads the identity headers Open
  WebUI forwards on every tool call — plain `X-OpenWebUI-User/Chat` or, in
  enterprise mode, a signed JWT — then enforces the per-profile RBAC keys,
  shards each user's files into their own `users/<id>/` workspace, and writes
  an audit trail. The **OpenCode terminal** speaks MCP over stdio to
  `agents/mcp_server.py`. The `:3001` server *imports* that same module rather
  than reimplementing it, so the HTTP and MCP surfaces expose the identical 19
  tools (the `:3001` server adds the WebUI-only `weather`) and cannot drift. `mcp_server.py` in turn delegates its eight file /
  shell / network primitives to `agents/tools.py` and adds `skill`, the six
  agent-orchestration tools, the two beast-artifact publishing tools,
  beast-lang's read-only `language_reference` and beast-docs' `platform_docs` on top. The **headless path** (`agent.sh` →
  `agents/runner.py`) skips both servers and imports the primitives directly.
- **Two identity layers, deliberately separate — and they are the only two.**
  `:3001` (amber, solid) authenticates the *human*: WebUI user → RBAC tier →
  file shard. beast-gate on `:8090` (amber, dashed) authenticates the *device*:
  enrolled key → rate limits → inference audit. Before the gate, the inference
  path had no identity at all — every WebUI user, laptop, and spawned agent
  collapsed into one anonymous caller, because llama-server itself has no
  concept of a user.
- **Dashed borders and dashed arrows mean opt-in.** beast-gate needs
  `EDGE_GATE=true`; the agent router needs `AGENT_ROUTER=true` (off by default,
  in which case Open WebUI calls llama.cpp directly); the dashboard is an
  *extension* and `EXTENSIONS` ships empty, which matters because `:8444`
  publishes the dashboard's `/api/slot` — publish it before enabling the
  extension and clients get a 502 (see [`BEAST_SLOT.md`](BEAST_SLOT.md)).
- **[beast-operator](BEAST_OPERATOR.md)** runs on a trusted controller client.
  Its separate stdio MCP uses local registry aliases, slot discovery and
  device-authenticated inference. Only text leaves the controller for a
  worker. The controller owns tools, validation and changes.
- **[beast-watch](BEAST_WATCH.md)** uses the `dashboard` extension on the
  coordinator. Its samplers read the host and configured peers on timers.
  A browser cannot select an SSH target. The optional Ask panel accepts
  questions for one operator through a private Unix socket behind Tailscale
  Serve. It sends a bounded snapshot to the model via beast-gate with a
  dedicated inference key. It has no tool or terminal access.
- **beast-hydra and beast-instinct change the inference path when on.**
  With `HYDRA=true`, every consumer (WebUI's `MODEL_URL` or the router's
  upstream, beast-gate, spawned agents) is re-pointed at hydra on
  `127.0.0.1:8095`, which routes each request on its `model` field across
  the rig's engine and any tailnet engines in `hydra.toml`. So with hydra on,
  WebUI → llama-server is really WebUI → (router) → hydra → engine.
  `INSTINCT=true` runs beast-instinct on `:8094` (and, with
  `INSTINCT_SCORER=true`, its scorer on `:8082`): hydra and the router may
  ask it for a decision, act only on a gated `enforce` answer, and work
  unchanged when it is down. Both are off by default, and with them off the
  stack is byte-identical to one without them.
  [`BEAST_HYDRA.md`](BEAST_HYDRA.md), [`BEAST_INSTINCT.md`](BEAST_INSTINCT.md).
- **Push-diagnostics (opt-in, experiment-gated).** With
  `OPENBEAST_DIAGNOSTICS=1`, every `write_file`/`edit_file` of a source file
  appends the language's real compiler/checker verdict to the tool result —
  pushed automatically, so it works identically for every model and frontend
  that reaches `tools.py`. Default OFF until its A/B gate passes; design,
  measured checker table, and security spec:
  [`LANG_AWARENESS_PLAN.md`](LANG_AWARENESS_PLAN.md).
- **beast-chat and beast-artifact are frontends with a THIRD identity rule.**
  Both are opt-in (`BEAST_CHAT`, `BEAST_ARTIFACT`), bind loopback, and are
  published separately (`:8445`, `:8446`). Reads need a tailnet identity that
  their operator list allows (an unlisted login gets 404, never 403). Anything
  that *changes* state needs proof of being on the rig (a 0600 locality token
  no browser can read) or an enrolled device key with the right scope: `chat`
  to steer, stop or start a session, `artifact` to manage (never publish) a
  page. Publishing a page is locality-only. Under `./start.sh -d`, sessions
  the console starts run in their own memory-capped systemd scope so
  `./stop.sh` never takes a phone-started job with it; the artifact viewer
  frames every page in an opaque-origin sandbox and serves its supporting
  files under a capability path, because an opaque origin is cross-site even
  to the server that hosts it. The two meet in one place: a console export
  (and anything a session publishes, via `OPENBEAST_SESSION_ID`) links a page
  back to its session. [`BEAST_CHAT.md`](BEAST_CHAT.md), [`BEAST_ARTIFACT.md`](BEAST_ARTIFACT.md).
- **beast-den (opt-in, `BEAST_DEN`, off by default) is a part of beast-chat,
  not a service.** It has no port and no process of its own: its `/api/den/*`
  routes are mounted inside beast-chat and share its socket, auth and 404
  rule. Persistent terminals (a shell, OpenCode, an allowlisted CLI agent, a
  read-only log watcher) are held by a tmux server on its own socket in a
  0700 directory under `.run/den/`, started on demand and never by
  `start.sh`; `stop.sh` never ends them. `DEN_BACKEND=herdr` puts a pinned
  herdr-core behind the same holder seam instead
  ([`HERDR_BACKEND.md`](HERDR_BACKEND.md)). Reading a terminal's content needs
  an identity **and** a device key with `den-read` or `den`; writing needs
  `den`, which `chat` does not imply; device classes (`laptop`, `phone`,
  `server`) set those grants, and a phone's always expires. beast-chat's
  **Continue** gives a finished agent a follow-up turn as a new session on
  the same ledger, on this host or (`DEN_CONTINUE_TARGET=gate`) against
  another host's beast-gate. Every further piece has its own key and is off
  too: the Spark memory controls (`DEN_SPARK`: spawn floor, shedder, scopes,
  drains), OpenCode's own service behind the den gate (`DEN_OPENCODE`,
  [`BEAST_DEN_OPENCODE.md`](BEAST_DEN_OPENCODE.md)), the isolated
  two-account mode S ([`BEAST_DEN_MODE_S.md`](BEAST_DEN_MODE_S.md)) and iOS
  push (`DEN_PUSH_IOS`). While `evals/profile.py` or `evals/campaign.py`
  holds the eval-arm lock (`agents/eval_lock.py`) on the same host, the den
  refuses agent terminals; an arm driven from another machine holds no lock
  there. The tailnet policy it assumes has an offline checker
  ([`TAILNET_POLICY.md`](TAILNET_POLICY.md)).
  [`BEAST_DEN.md`](BEAST_DEN.md).
- **ntfy is an extension, not a service of the stack.** `EXTENSIONS=ntfy`
  runs a digest-pinned ntfy server on `127.0.0.1:3005` (compose fragment,
  read-only root, `cap_drop: ALL`); `setup-tailscale.sh --publish-ntfy`
  mounts it tailnet-only at `:8447` for the phone app. beast-chat is its only
  publisher, and the topic URL — the credential under ntfy's default access
  — reaches the chat server's process and nothing else.
  [`extensions/ntfy/README.md`](../extensions/ntfy/README.md).
- **beast-lang is a library, not a service.** Nothing in `agents/lang/`
  listens on a port or runs at start. It is consulted from two places: the
  `language_reference` tool (MCP/WebUI surface only, never the runner's
  10-tool registry) answers from claims the installed toolchain verified; and,
  when `BEAST_ESCALATE=1` is set alongside `BEAST_ASSIST=1` (wired, opt-in, its
  A/B not yet run), beast-assist's checker verdict carries the confirmed fix
  for an error whose shape the escalation index knows. Model-drafted claims
  (`lang-synthesize.sh`) reach nothing until the same verifier accepts them.
  Every entry point is a no-raise facade that is silent under `OPENBEAST_EVAL`.
  [`BEAST_LANG_PLAN.md`](BEAST_LANG_PLAN.md).
- **The GPU has one owner at a time.** `scripts/gpu-lease.sh` is an advisory
  lease (pid + start time) that campaigns take before measuring; the watchdog
  and `stop.sh` consult it before touching any llama-server, and
  `scripts/eval-era.sh` names the hash of the six files that define what an
  eval unit sees, so rows are only ever compared within one era.
  [`BEAST_CAMPAIGN_PLAN.md`](BEAST_CAMPAIGN_PLAN.md).
- **Nothing in the tool plane is ever published.** With RBAC Phase 2 keys
  (`scripts/setup-mcpo-keys.sh`), every `:3001` tool call must present a
  profile key — **admin** reaches all 20 (the 19 MCP tools plus the
  WebUI-only `weather`), **guest** reaches `web_search`, `fetch` and
  `weather` only (anything else 404s). `:3001`, `:8088`, `:8888` and `:8080`
  are loopback-only; remote devices arrive exclusively through Tailscale's
  authenticated HTTPS proxy (see [Remote access](REMOTE_ACCESS_PLAN.md)).
- **Inference.** llama.cpp serves an OpenAI-compatible API with MTP
  speculative decoding; `serve.sh` auto-scales context down to the card's VRAM
  (the llama.cpp default and the RTX 5090's fallback, Qwen3.8 27B Uncensored MTP, serves its native 262K
  context on a **single** slot on the 32 GB reference card (and so does the RTX 5090's default since 2026-12-14, Qwen4-35B-A3B abliterated Mix-33G, at 262,144) — its serve script
  pins `-np 1`, as MTP scripts do; a serve script that passes no `-np` gets
  `serve.sh`'s six unified-KV slots), and bootstrap refuses GPUs under the
  24 GB floor.
- **Cold storage for everything else.** beast-ark (`scripts/ark.sh`,
  `agents/ark/`) pins 122 open-source packages for offline work in
  `agents/ark/catalog.toml`: Kubernetes and its images, container runtimes,
  language toolchains, databases, observability, a git forge, a CA, DevDocs.
  Each one has its git commit, a build per platform (rig, Spark, Mac) and a
  sha256 or image digest that `lock` derived from upstream. `fetch` fills
  a drive and checks every file. With no network, `verify` re-checks the
  drive, `restore` unpacks or loads from it, and `serve` publishes it to the
  tailnet as a read-only OCI registry with pip, npm and go mirrors. It is
  separate from `bundle.sh`, which carries OpenBeast's own stack.
  [`BEAST_ARK.md`](BEAST_ARK.md).

## 3. The deployment — four machines (checked 2026-11-18)

```
                        tailnet (WireGuard) + home LAN
   ┌──────────────┐                                        ┌──────────────────┐
   │ Mac (client) │── :8443 beast-gate, :8444 slot ───────▶│ spark-1 (head)   │
   │ opencode,    │── ssh (LAN / tailnet) ────────────────▶│ rank 0, :8000    │
   │ openbeast-   │                                        │ command center   │
   │ client, gh   │── :8443 ──▶ beast (5090 rig)           │ beast-gate :8090 │
   └──────────────┘            llama.cpp, own stack        └────────┬─────────┘
                                                     ConnectX-7 fabric│ 2 rails, MTU 9000
                                                     10.100.216.x /   │ 10.100.217.x
                                                                       ▼
                                                           ┌──────────────────┐
                                                           │ spark-2 (worker) │
                                                           │ rank 1 only      │
                                                           └──────────────────┘
```

| Machine | Runs | Does not run |
|---|---|---|
| **spark-1** (`spark-aaaa`, tailnet `<spark-1-tailnet-addr>`) | Rank 0 and the OpenAI API on `127.0.0.1:8000` (TensorFold: user unit `beast-recipe-dsv41-1214d` for DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), the default since 2026-12-20, Mia's 1214 recipe in `~/openbeast-recipes/dsv41-1214d-mia`; `deepseek-v41-inference` for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback (the default 2026-11-18 to 2026-12-20); or `spark-hydra-inference` for GLM, the alternative). The command center from `~/openbeast` (user unit `openbeast` → transient scope `openbeast-stack`): Open WebUI `:3000`, tool server `:3001`, dashboard `:3002`, beast-chat `:3003` (and `.run/chat.sock`), beast-artifact `:3004`, SearXNG `:8888`, beast-gate `:8090`, the island watcher. `tailscale serve` publishes `:443` → WebUI, `:8443` → gate, `:8444` → `/api/slot`, `:8445` → chat socket, `:8446` → artifact, `:8889` → SearXNG, all tailnet-only. Since that check the status dashboard is also mounted by hand on `:8447` ([BEAST_SLOT.md](BEAST_SLOT.md), The status dashboard). opencode v2.3.2 against `:8000` | llama.cpp (`INFERENCE_MANAGED=false`: the stack never starts or stops the model) |
| **spark-2** (`spark-bbbb`, tailnet `<spark-2-tailnet-addr>`) | Rank 1 (container `dsv41-1214d-mul1-tf` for DeepSeek-V4.1-Flash-1214-DERISKED, `dsv41-1017-exl3-tf` for the DeepSeek-V4.1-Flash-1017 packs, `glm53-flash-tf` for GLM, started over ssh by spark-1's unit). User unit `opencode-model-link`: an ssh tunnel that makes spark-1's `:8000` appear on spark-2's `127.0.0.1:8000`. opencode v2.3.2. The test venv `~/obvenv`, for single suites in a fenced scratch clone; never the full test run while it serves a rank (CONTRIBUTING.md, "For maintainers") | Any OpenBeast service. Its `~/openbeast` is a reference copy |
| **Mac** | Client mode (`~/.openbeast-client`, `openbeast-client`), opencode with the `openbeast-tools` MCP server acting on the Mac's files, `gh` and the GitHub credentials, the eval prefix `~/.local/opt/openbeast-eval` (`./scripts/eval-host.sh setup`; its python `venv/bin/python` is `$OPENBEAST_EVAL_PY`) and the gate venv `~/.local/opt/openbeast-gate/venv` (`scripts/gate.sh --setup`) | Inference |
| **beast** (RTX 5090) | Its own full stack with llama.cpp on `:8080`, its own gate. Since the 2026-11-18 check the status dashboard is also mounted by hand on `:8447` ([BEAST_SLOT.md](BEAST_SLOT.md), The status dashboard) | Anything for the Sparks. Offline on the tailnet on 2026-11-18 |

beast-den runs on none of these machines yet: it is built and tested off
the hosts, and turning it on is a beast-chat restart the owner has put off.
Its plan per host (the MacBook local only, the rig, spark-2 before spark-1,
each with its own registry and keys) is [BEAST_DEN.md §12](BEAST_DEN.md#12-the-device-matrix).

**Where things live on spark-1** (not in this repository; host-local):

| Path | What |
|---|---|
| `~/openbeast` | The live command center checkout, `openbeast.conf`, `.run/` (state, pidfiles, audits, `clients.json`, `island.json`, `stack.log`) |
| `~/openbeast-recipes/deepseek-prep/` | The DeepSeek runtime (Mia's recipe at `c7f2b85` in `runtime/`), pack and activation helpers, rollback to GLM, conformance records |
| `~/openbeast-recipes/glm53/` | The GLM recipe |
| `~/openbeast-models/` | HF caches: `deepseek-hf/` (packs as snapshots, Engram, rank-1 caches), `glm53-flash-ablit-exl3/` |
| `~/Documents/` | Model folders as delivered (packs, GLM, notes), mirrored to spark-2's `~/Documents` as a backup; `opencode/` (the kept opencode release) |
| `~/.config/openbeast/` | 0600 secrets: `tensorfold-api-key`, `gate-keys`, `hf-token`, `webui-max-password` |
| `~/.config/systemd/user/` | The user units |
| `~/.local/bin/` | `beast-spark`, `tensorfold` (native 1.2.10 on the Sparks, not serving), opencode link |

None of this is recreated by a clone. The scripts that exist only here
(`activate-stock.sh`, `rollback/restore-glm.sh`, `verify-chat.py`, the
DeepSeek unit file, the recipe runtimes and their `tools/bench.py`) are listed
in [docs/README.md](README.md#a-local-model-on-the-sparks-with-no-internet-the-reading-order);
their recovery path is [SPARK_BACKUP_RESTORE.md](SPARK_BACKUP_RESTORE.md).

**How a request flows.** From the Mac: opencode → `https://spark-1…:8443/v1`
with a device key → Tailscale serve → beast-gate `:8090` (key check, caps,
audit, thinking default) → TensorFold `:8000` → both ranks over the fabric.
From opencode on a Spark: directly to `:8000` with the TensorFold key (no
gate). From Open WebUI: `:3000` → `:8000`, with tools through `:3001`.

**The gate's in-flight cap is per device, and by default it is the whole
server.** `EDGE_MAX_INFLIGHT` (concurrent generations per device key) defaults
to `INFERENCE_SLOTS` when that is set, else 2 (`default_max_inflight()` in
`agents/edge.py`). spark-1's `INFERENCE_SLOTS` follows the served model:
`beast-spark` writes it on every switch (4 with the
DeepSeek-V4.1-Flash-1214-DERISKED default, its recipe's `SLOTS`; 8 with the
DeepSeek-V4.1-Flash-1017 rollback; 4 with GLM). The conf leaves the cap
unset, so one device can hold all of the pair's streams. A second
device has its own cap, so the gate admits it, and its requests queue at
TensorFold behind the first device's. That is deliberate: a Mac
running four agents or an eval at `--jobs 4` should not get 429s with streams
idle (review 2026-11-16). When several people share the pair, set
`EDGE_MAX_INFLIGHT` below `INFERENCE_SLOTS` in `openbeast.conf`. Requests that
bypass the gate (opencode on a Spark, Open WebUI) are not counted at all.

**What needs the internet.** Nothing on the serving path. Web search,
`fetch`, installs, image pulls and GitHub do. The runbook for an outage is
[BEAST_ISLAND.md "On the Spark pair"](BEAST_ISLAND.md#on-the-spark-pair);
developing while GitHub is unreachable is
[SELF_DEVELOPMENT.md §11](SELF_DEVELOPMENT.md#11-developing-with-github-unreachable).

## Project structure

```
start.sh                     # Launch the full stack (llama.cpp + tool server + Open WebUI + SearXNG + opt-ins)
stop.sh                      # Stop everything (lease-aware: never a campaign's llama-server)
agent.sh                     # Run an autonomous agent
bootstrap.sh                 # git clone → working stack (--preflight, --minimal; OFFLINE-aware)

scripts/                     # Server, ops, and feature CLIs
  serve.sh / run.sh          # Generic launchers (pick model with -m)
  serve-<model>.sh           # Model-specific API servers, one per pre-configured model (`ls scripts/serve-*.sh`)
  serve-bootstrap.sh         # Tiny 0.6B bridge for fast-boot (FAST_BOOT)
  configure-webui.sh         # Auto-configure Open WebUI (tools + system prompt)
  healthcheck.sh             # Watchdog (--restart): knows a LOADING model from a dead one
  doctor.sh                  # Config/security/supply-chain/health diagnosis (./start.sh doctor)
  update.sh                  # Update llama.cpp, images, Python deps (relocks the lockfile)
  fetch-weight.sh            # Download one registry weight, staged + sha256-verified
  weights-download.sh        # Any model from a Hugging Face URL -> ~/Documents/weights/ORG/REPO, verified (docs/WEIGHTS_DOWNLOAD.md)
  verify-weights.sh          # Verify downloaded weights against weights.registry
  weights.registry           # sha256 + size pins for every shipped GGUF
  setup-tailscale.sh         # Publish to the tailnet (--publish-{searxng,slot,chat,artifact,ntfy})
  clients.sh                 # RIG: device enrollment/revocation (beast-gate; chat, artifact, den, den-read scopes; --expires)
  setup-client.sh            # CLIENT: install client mode (macOS/Linux)
  client.sh                  # CLIENT: the openbeast-client CLI (chat ls/show/continue, den ls/attach: lib/client_chat.py)
  artifact.sh                # beast-artifact CLI: publish/list/show/versions/rollback/visibility/
                             #   pin/tag/chown/prune/remove
  publish-verdict.sh         # A campaign verdict or leaderboard → one stable artifact URL
  job.sh                     # beast-chat: run/list/show/stop a tracked long job
  den.sh                     # beast-den (BEAST_DEN=true): new/ls/attach/kill/watch persistent terminals (docs/BEAST_DEN.md)
  den-spark.sh               # beast-den M4 on a Spark: status/budget/gate/boot-gate/shed/drain/pin/units
  den/                       # its tmux.conf and den-exec (the program wrapper: env scrub, no shell); herdr.sh
                             #   (the optional herdr-core backend), install-deps.sh (tmux, xterm.js from the ark),
                             #   opencode-serve (M5), setup-isolated.sh + isolated/ (mode S), systemd/ (the den's units)
  tailnet/                   # policy.example.hujson + policy-check.py: the tailnet policy and its offline checker (docs/TAILNET_POLICY.md)
  lang-library.sh            # beast-lang: acquire/check/list/verify/pack/escalation/where
  docs.sh                    # beast-docs: sources/sync/status/search/read/live/pack/unpack
  ark.sh                     # beast-ark: list/plan/lint/lock/update/fetch/verify/restore/serve (docs/BEAST_ARK.md)
  video.sh                   # beast-diffusion: install/up/down/status/logs for the engine and the one service (docs/BEAST_DIFFUSION.md)
  lang-introspect.sh         # beast-lang: probe the installed toolchains
  lang-synthesize.sh         # beast-lang: model-drafted claims → verifier → staging → promote
  bundle.sh                  # Air-gap: build/sign/verify/install the offline bundle
  pydeps.sh                  # Hash-pinned Python lockfile: lock/verify/wheelhouse/install
  gpu-lease.sh               # Advisory GPU lease: status/acquire/release/run
  eval-era.sh                # The eval era hash and the six files behind it
  land-dependabot.sh         # Rebase → relock → approve → merge, one Dependabot PR at a time
  skill-import.sh            # Remote-skill gate: fetch a pinned commit, scan, promote with a reviewer, verify
  uninstall.sh               # Rig decommissioning (dry run by default; --go; --purge-*)
  logrotate.sh               # Log rotation for .run/ (policy: logrotate-openbeast.conf; --install = daily user timer)
  ext.sh                     # Extension manager (enable/disable/list optional services)
  ssd-wear.sh                # SMART-based drive wear report
  lib/                       # conf.sh (config), hardware.sh, weights.sh, extensions.sh,
                             #   proc.sh (identity-checked signalling), portown.sh (does OUR pid hold the port),
                             #   bundle_manifest.py, pydeps_lock.py, skill_import.py,
                             #   backend.sh (per-backend readiness: llama / vLLM / TensorFold),
                             #   engine.sh (the engine plane; ob_engine_gate_ok), memscope.sh
                             #   (per-profile memory scope: docs/WEIGHT_STREAMING.md),
                             #   pyversions.sh (every pin's installed version in one python3:
                             #   doctor.sh, update.sh --python)
  engines/                   # one adapter per engine: llama / vllm / tensorfold / basalt / maya (opt-in, gated);
                             #   maya/ = its requirements.lock, profiles/, prepare.sh;
                             #   basalt/, patches/ = the Basalt build env and its patches
  engine.sh, engine-gate.sh  # swap / pin / roll back the engine (docs/ENGINES.md); the 1.5x tok/s gate
  beast-recipe.sh            # beast-recipe: any model + a Spark count -> verdict, plan, recipe, applied end to end
                             #   (init/plan/engine/stage/up/check/adopt/rollback/list/show; dry run unless --run;
                             #   docs/BEAST_RECIPE.md); its python is backends/pylib/recipe.py, the engine/family
                             #   matrix backends/data/recipe-engines.json
  tokps.py                   # decode / prefill tok/s of an endpoint, acceptance checks, gate verdicts
  backends/                  # DGX Spark inference (docs/DGX_SPARK_PLAN.md): {vllm,tensorfold}/spark-node.sh
                             #   rank launchers (--profile), spark.env.example (host settings),
                             #   models/<name>.env per-model profiles + TEMPLATE.env, model-inspect.sh,
                             #   model-fetch.sh (pinned + verified + locked), conformance.sh and
                             #   use-model.sh (rig), pylib/ (their python), data/ (vendored engine lists);
                             #   spark-root-setup.sh, spark-guard.sh, spark-fabric-mtu.sh (per-Spark root setup,
                             #   firewall, fabric MTU), spark-os-update.sh (DGX OS package updates by tier),
                             #   spark-cluster.sh (ranks from the head),
                             #   spark-deepseek-pack.sh + spark-deepseek-prepare-local.sh (DeepSeek pack swaps),
                             #   spark-beast.sh (beast-spark: the one model switch), spark-model-intake.sh
                             #   (is a dropped-in model servable?), spark-backup.sh + spark-restore.sh
                             #   (docs/SPARK_BACKUP_RESTORE.md)

agents/                      # Agent framework + servers
  mcp_server.py              # MCP tool surface (19 tools; stdio for OpenCode)
  openapi_tools.py           # Identity tool server on :3001 (RBAC keys, per-user shards, audit)
  tools.py                   # Tool primitives + beast-assist push-diagnostics (+ escalation, opt-in)
  runner.py                  # Autonomous agent loop (10-tool registry; steering inbox as a session)
  router.py                  # Agent-spawn router on :8088 (opt-in)
  edge.py                    # beast-gate on :8090 — identity-aware inference edge (opt-in)
  island.py                  # beast-island — runtime offline mode: probe, watcher, .run/island.json
  hydra.py / hydra_core.py   # beast-hydra on :8095 — routes inference across engines (opt-in)
  instinct/                  # beast-instinct on :8094 — calibrated routing decisions (opt-in)
  chat_server.py             # beast-chat on :3003 — sessions API + the phone console (opt-in)
  chat_continue.py           # Continue's chain digest (a follow-up turn for a finished agent)
  den.py · den_status.py     # beast-den: the tmux holder, registry, recipes; the OSC 7501/9/777/99 status parser
  den_api.py                 # beast-den's routes, mounted inside beast-chat only when BEAST_DEN=true
  den_spark.py · den_opencode.py · den_push.py   # beast-den: Spark memory controls (M4); OpenCode's service (M5); iOS push (D7)
  den_herdr.py · den_isolated.py                 # beast-den: the herdr-core holder; mode S (isolated accounts)
  eval_lock.py               # The eval-arm lock evals/profile.py and campaign.py hold; the den on that host refuses agent terminals under it
  sessions.py                # The session ledger (records, inbox, liveness by pid+start time)
  artifact.py                # beast-artifact store (versions, ownership, visibility)
  artifact_index.py          # Its derived SQLite index: fast listings and full-text search (a cache, rebuildable)
  artifact_server.py         # beast-artifact on :3004 — gallery, viewer, sandboxed raw pages (opt-in)
  hostpolicy.py              # The Host-header allowlist both published servers share
  loginsock.py               # The 0600 login socket + "did this request arrive on it" (chat, artifact)
  mediapolicy.py             # The inline-media rule beast-gate and the router share (no URL fetches)
  noredirect.py              # The urllib opener every push uses: a 3xx fails, never re-sent with the ntfy token
  chat_ui/ · artifact_ui/    # The console and the gallery/viewer (self-contained HTML; chat_ui/vendor/xterm/ pinned by VENDOR.lock)
  brand/                     # The brand kit every served page embeds: tokens.css, brand.css, favicon.svg, fonts/ (docs/BRAND.md; scripts/brand-sync.py)
  lang/                      # beast-lang: drivers, introspect, verify, packs, escalate, reference, synthesize
  docs/                      # beast-docs: sources.toml, DocC/HTML/markdown adapters, sync, search (docs/BEAST_DOCS.md)
  ark/                       # beast-ark: catalog.toml (122 pinned packages), fetch/verify/restore, OCI client + read-only registry, pure-python ed25519 (docs/BEAST_ARK.md)
  video_server.py            # beast-diffusion: the service (jobs, queue, presets, settings, metrics, the page's API)
  video/                     # its page, and the graph builders: workflow.py (clips), image.py (pictures), enhance.py (enhanced versions) (docs/BEAST_DIFFUSION.md)
  requirements.txt / .lock   # Pinned deps and the hash-pinned closure CI installs
  logs/                      # Agent run logs (JSONL) [gitignored]

extensions/                  # Optional hot-pluggable services (see extensions/README.md)
  dashboard/                 # beast-watch (telemetry and beast-slot) on :3002
  ntfy/                      # Self-hosted push server for beast-chat notifications on :3005

searxng/settings.yml         # Custom config: enables JSON format + disables limiter

tests/                       # pytest + standalone shell suites (tests/run_tests.sh runs all)
  test_scripts.sh            # Script behaviour under set -e/pipefail, incl. end-to-end healthcheck
  test_offline_fixes.sh      # bundle/pydeps/fetch-weight with stubbed hf/pip/docker/git
  test_island.py             # beast-island: state machine, real watcher, hostile state files, conf
  test_skill_import.sh       # the remote-skill gate against a stub scanner and a stub git
  test_job_sh.sh · test_artifact_cli.sh · test_clients.sh · test_ssd_wear.sh
  test_chat_*.py · test_sessions.py · test_steering.py · test_artifact_*.py
  test_e2e_chat_artifact.py  # both, end to end, in a phone-sized headless Chromium (skips without one)
  test_ops_chat_artifact.sh  # start/healthcheck/doctor/logrotate/conf.sh behaviour for both
  test_den_*.py · test_den_*.sh · test_chat_continue.py · test_client_chat.py   # beast-den and Continue
  test_eval_lock.py · test_tailnet_policy.py · test_tailnet_policy.sh            # the eval-arm lock; the tailnet policy checker
  test_lang_*.py             # beast-lang: drivers, verifier, escalation, hardening, tool, synthesis
  test_edge.py · test_identity_*.py · test_tools.py · test_diagnostics.py · test_cache.py …

evals/                       # Eval harness — v5 suite (suites/v5.json) over a 151-task / 320-unit library
  README.md                  # Distribution table, schema, scoring (start here)
  run_eval.py                # Single-model runner (--jobs, --suite, --arms; greedy via OPENBEAST_EVAL_GREEDY)
  profile.py                 # A v5 profile of one model inside a wall-clock budget (L0 -> plan -> L1 + L2)
  campaign.py                # Chained harness arms from evals/campaigns/*.json (docs/MODEL_CAMPAIGN.md)
  vlib.py                    # Validator library injected into every validator          [era-hashed]
  benchmark_all.py           # Multi-model sweep orchestration (server start/stop + recovery)
  scoring.py                 # v2 capability metric + per-category & per-language breakdown
  cache.py                   # Durable result cache, keyed on the era hash of the harness code
  suites/ · tasks/ · results/ · leaderboard.json

docs/                        # the documents — the map is docs/README.md; commands: docs/COMMANDS.md
recipes/                     # beast-recipe's recipes: <name>/recipe.env (+ SHA256SUMS, the rendered unit), nine worked examples
skills/                      # 27 skills: 18 in-house + 9 imported (skills/README.md)
system-prompt.md             # Soul file (persona, applied to all frontends)    [era-hashed]
system-prompt-tools.md       # Tool guidance (Open WebUI; also copied into client-mode opencode `instructions`, BEAST_SLOT.md; not era-hashed)
opencode.json                # OpenCode project config (MCP wiring + model list)
docker-compose.yml           # Open WebUI + SearXNG containers (digest-pinned)
openbeast.conf.example       # Config template — copy to openbeast.conf to customize
weights/                     # GGUF model files (relocatable — see MODELS.md) [gitignored]
llama.cpp/                   # Inference engine, built with CUDA [gitignored]
```
