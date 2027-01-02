# Technical Reference

[All guides](README.md) · [Directory layout](#directory-layout) · [Configuration](#configuration-reference-openbeastconf) · [Add a model](#adding-a-new-model)

## Optional controller client

For new installations, use the [v2 broker](BEAST_OPERATOR_V2.md) and its [stop and privacy controls](BEAST_OPERATOR_V2.md#stop-and-privacy).

For the legacy v1 client, `BEAST_OPERATOR=true` enables the separate [beast-operator](BEAST_OPERATOR.md)
entry point. The private client policy `operator.json` selects rigs, exact
model IDs, headroom and budgets. The default is off.

## Directory layout

Kept in **one** place so the two copies can't drift:
**[`docs/ARCHITECTURE.md` § Project structure](ARCHITECTURE.md#project-structure)**
— annotated tree of every script, agent, extension, test, and doc, alongside
the topology diagrams that explain *why* things sit where they do.

The two paths worth knowing before reading anything below:

- **`scripts/lib/weights.sh`** resolves where the GGUFs live (env →
  `openbeast.conf` → `./weights` → `../weights`); the weights directory itself
  is gitignored and relocatable — see
  [INSTALL.md § Where weights live](INSTALL.md#where-weights-live).
- **`scripts/lib/conf.sh`** resolves everything else, and is the authoritative
  list of config keys — the table below mirrors it.

## Configuration reference (`openbeast.conf`)

All stack-wide settings live in `openbeast.conf` (repo root, gitignored —
copy `openbeast.conf.example` to create it). Each key resolves as
**env var → `openbeast.conf` → default** via `scripts/lib/conf.sh`
(weights use their own resolver, `scripts/lib/weights.sh`). `conf.sh` must
be sourced before any `docker compose up` so containers get the real values.
The env form is the `OPENBEAST_`-prefixed name unless the Env override
column says otherwise: `TS_HOSTNAME`, `BEAST_ASSIST`, `BEAST_ESCALATE`,
`AGENT_LOG_RETENTION_DAYS` and `WEBUI_ADMIN_EMAIL` / `WEBUI_ADMIN_PASSWORD`
are read under their bare names, and `DASHBOARD_PORT` and the dashboard's
other configuration keys under either. The ring file path is a separate
service environment variable, `DASHBOARD_RING_CONFIG`. [beast-watch](BEAST_WATCH.md)
reads optional Ask settings from the private file `.run/beast-watch.json`. For every other key a plain `KEY=value` exported in
your shell is not an override.

**The file is linted every time it is read.** `conf.sh` warns — once per
command, never fatally — about a key nothing reads, with the nearest real
key when the spelling is close (`EDGE_GTAE` → "did you mean EDGE_GATE? As
written it is ignored"), about an integer key holding something else, and
about a `SERVE_SCRIPT` that is not in `scripts/`. A non-integer
`REASONING_BUDGET` or `PROMPT_CACHE_RAM_MB` is dropped with the warning
instead of being handed to llama-server. `./start.sh doctor` shows the same
findings as warning rows. "Known" means every key in `openbeast.conf.example`,
so a new key belongs there.

**Reading the config never writes it — for commands that only report.** The
first real start mints `SEARXNG_SECRET` and creates `openbeast.conf` (mode
600). `doctor.sh`, `healthcheck.sh` without `--restart`, `./start.sh status`,
`bootstrap.sh --preflight` and `configure-webui.sh --check-default-admin`
set `OB_CONF_READONLY=1` first (an environment switch for callers, never a
conf key), so none of them creates or changes the file.

| Key | Env override | Default | What it does |
|---|---|---|---|
| `WEIGHTS_DIR` | `OPENBEAST_WEIGHTS_DIR` | `./weights` if present, else `../weights` | Where the `.gguf` model weights live (NVMe / USB / NAS; `~` and relative paths OK) |
| `GPU_BACKEND` | `OPENBEAST_GPU_BACKEND` | `auto` | llama.cpp build backend: `auto` \| `cuda` \| `hip` \| `sycl` \| `cpu`. `auto` maps the detected GPU vendor (NVIDIA→cuda, AMD→hip, Intel→sycl, none→cpu). Only cuda is measured; `bootstrap.sh` persists the resolved value |
| `MEM_LIMIT_PCT` | `OPENBEAST_MEM_LIMIT_PCT` | `75` | Daemon-mode (`./start.sh -d`) memory cap as a percent of physical RAM, recomputed at every launch — a runaway process OOMs the stack's scope, never the box. Swap inside the scope is additionally capped at 8G. On unified memory (GB10) with the model on the same box this percent of MemTotal protects nothing — see `MEM_RESERVE_GB`. **Per profile, never global:** a serve script with an `# openbeast-scope: mem-limit-pct=90 memlock=infinity host-class=rig min-mem-gib=118` header (the big-mode profiles) gets that scope on the rig only, and is refused on any other host class or a smaller box; every other launch keeps this value. An explicit `OPENBEAST_MEM_LIMIT_PCT` for one launch still wins. `scripts/lib/memscope.sh`, [WEIGHT_STREAMING.md](WEIGHT_STREAMING.md) |
| `MEM_RESERVE_GB` | `OPENBEAST_MEM_RESERVE_GB` | `3` | Unified memory only (GB10 head node, `INFERENCE_MANAGED=false`): once the model is up, the supervisor re-sizes the stack's cap to what it holds plus MemAvailable minus this many GiB, and gives beast-chat jobs a share (`OPENBEAST_CHAT_JOB_MEM_PCT`) of the same spare memory; the stack never goes below 2 GiB. doctor / healthcheck warn when MemAvailable drops under it. Ignored on a discrete GPU |
| `SERVE_SCRIPT` | `OPENBEAST_SERVE_SCRIPT` | `serve-qwen38-27b-uncensored-mtp-q5.sh` | Serve script `start.sh` launches when none is given (also used by `healthcheck.sh --restart`) |
| `FAST_BOOT` | `OPENBEAST_FAST_BOOT` | `false` | Serve the tiny Qwen3-0.6B bridge (`serve-bootstrap.sh`) on `:8080` for instant chat, bring the stack up, then hot-swap to `SERVE_SCRIPT` once its weights are warmed |
| `MODEL_ROLLBACK` | `OPENBEAST_MODEL_ROLLBACK` | `true` | If the configured model fails to load (OOM, missing/corrupt weight), revert to the last model that loaded healthy (`.run/last-good-serve-script`) with a loud warning instead of leaving the stack down. "Healthy" means `/health` answered 200 `{"status":"ok"}` — the 503 `Loading model` a server gives while loading does not count, and a load still unfinished after `OPENBEAST_LLAMA_LOAD_GRACE` seconds (default 900) is stopped and counts as failed. `false` hard-fails |
| `INFERENCE_BACKEND` | `OPENBEAST_INFERENCE_BACKEND` | `llama` | Which OpenAI-compatible server the stack talks to: `llama` (llama-server, today's behaviour byte for byte) \| `vllm` \| `tensorfold` \| any engine with an adapter, e.g. `basalt` (the RTX 5090's rollback and speed profile, its default engine 2026-11-24 to 2026-12-14, written by `scripts/engine.sh use basalt`; docs/ENGINES.md). The RTX 5090's default since 2026-12-14 is `llama` with `SERVE_SCRIPT=serve-qwen4-35b-a3b-abl-mix33g.sh`, written by `scripts/engine.sh use default` on a 5090. Picks the readiness rule (`scripts/lib/backend.sh`: llama = 200 `{"status":"ok"}`, a 503 `Loading model` is not ready; vLLM = any 200, its body is empty; TensorFold = 200 `{"ok":true}`) and the `/api/slot` capacity source. Any other value warns and falls back to `llama`. See `docs/DGX_SPARK_PLAN.md` |
| `INFERENCE_URL` | `OPENBEAST_INFERENCE_URL` | `http://<probe host>:8080` | Base URL of that server, without `/v1` (a pasted `/v1` is stripped). Feeds Open WebUI's model connection (`OPENBEAST_MODEL_URL`, unless `AGENT_ROUTER=true`), the router's and beast-gate's upstream, the health probes, and — unless `AGENT_INFERENCE_URL` is set — spawned agents. A key the server demands goes in `LLAMA_API_KEY` |
| `INFERENCE_MANAGED` | `OPENBEAST_INFERENCE_MANAGED` | `true` for a local llama, `false` for vLLM / TensorFold and for a llama `INFERENCE_URL` on another machine | Whether this stack launches, supervises, rolls back and kills the server. For vLLM / TensorFold, `true` is honoured only for one host: `INFERENCE_URL` on this box and an engine adapter with a launcher (`scripts/engine.sh use <engine> --profile NAME`, `docs/ENGINES.md`). `false`: `start.sh` waits up to `OPENBEAST_LLAMA_LOAD_GRACE` s for `INFERENCE_URL` to be ready and brings up everything else either way (a server still down gets a "NOT ready at <INFERENCE_URL>" warning; `-d` reports "inference NOT ready" and exits 0); `healthcheck.sh --restart`, the watchdog and `stop.sh` report on it but never touch it; fast boot, rollback and the weight-registry rows say "not applicable". A remote vLLM / TensorFold is always `false` (`true` warns) |
| `INFERENCE_SLOTS` | `OPENBEAST_INFERENCE_SLOTS` | empty | Concurrency `/api/slot` reports as `slots.total` when the server exposes none (vLLM `--max-num-seqs`, TensorFold `--parallel`). Positive integer; anything else warns and is ignored |
| `INFERENCE_THINKING` | `OPENBEAST_INFERENCE_THINKING` | empty | The serving host's thinking default, `on` / `off`, for a chat request that names none. beast-gate sets `chat_template_kwargs.enable_thinking`; `configure-webui.sh` installs the global WebUI filter `agents/webui_functions/thinking_default.py` (id `thinking_default`) with the value written in; this host's non-eval agents send it. Every `AGENT_PROFILE` (`deepseek-best`, `qwen4-best`, `inkling-best`, `qwen38-best`: all four share the T2 table in `scripts/lib/conf.sh`) sets `on` when the key is unset. A request that names `enable_thinking`, `thinking`, `reasoning`, `reasoning_effort`, `reasoning_budget_tokens` or `thinking_budget` is untouched, and so is any eval request (the runner sends `X-OpenBeast-Gate-Defaults: off` and ignores the key). Empty: nothing injected anywhere, and an installed WebUI filter is switched off. spark-1: `on` (docs/SPARK_HYDRA.md E2a) |
| `AGENT_MAX_TOKENS` | `OPENBEAST_AGENT_MAX_TOKENS` | `REASONING_BUDGET` + 12288 | Per-turn output cap (max_tokens) for this host's own agents (`agents/runner.py`, `start_agent`); `0` = none. Read from the conf only outside eval mode (eval caps are fixed: 8K, 16K thinking). Use it on TensorFold / vLLM hosts, where `REASONING_BUDGET` (a llama.cpp flag) means nothing. Every `AGENT_PROFILE` (`deepseek-best`, `qwen4-best`, `inkling-best`, `qwen38-best`) sets `8192` when the key is unset. An explicit `AGENT_MAX_TOKENS` line in `openbeast.conf` still beats the profile: a Spark conf that kept GLM's `16384` line (arm C's cap, docs/SPARK_HYDRA.md E2a) runs at 16384, so delete that line to get the profile's 8192 (docs/SPARK_HYDRA.md E2b) |
| `AGENT_PROFILE` | `OPENBEAST_AGENT_PROFILE` | empty (none) | A named set of daily-agent switches, one line for a model's recommended setup. `deepseek-best` is the Spark pair's setup: v5 arm T2, first measured on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw; 65/71) and the setup of the default DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw) since 2026-12-20 (board row `DS1214D-T2-H11-CACHE-V141`, 65/71): `INFERENCE_THINKING=on`, `AGENT_MAX_TOKENS=8192`, `AGENT_ACT_NUDGE=1`, `BEAST_ASSIST=1`, `DIAG_EDIT_HINT=1`, `AGENT_VERIFY_DONE=1`, `AGENT_ENV_BLOCK=1`, `AGENT_WALL_WARN=1`, `LANG_PACK_VARIANT=v3`. `qwen4-best` is the same switch table (one shared table in `conf.sh`) for the RTX 5090 default since 2026-12-14, Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp: arm Q4_T2, T2 at one stream, 53/71 (shipped run `Q4-T2-H11`, SCORE 75.7, harness 11, single seed; the first reading `Q4-T2` 54 raw, 53 scored; docs/reports/DECISIONS-2026-12-14.md). `inkling-best` is the same table again for the 5090's rollback and speed profile, Inkling 2 Mini SC117 on Basalt (`INK-T2-SC117-H11`, 52/71, SCORE 74.8, single seed). The stock pack is the earlier rollback (`INK-T2-STOCK-H11`, 53/71, SCORE 77.1, single seed). `qwen38-best` is the same table again for the 5090's fallback (its default setup 2026-11-23 to 11-24), Qwen3.8 27B Uncensored MTP: arm Q_T2, 51/71 scored (SCORE 72.2; board row `Q38U-T2`, 2026-11-23, single seed; L0 39/71) (docs/MODELS.md). These are individual readings. The [rankings](RESULTS.md#v5-leaderboard--best-configuration-per-model) use five-seed estimates where available. Each is only a default: precedence per key is env `OPENBEAST_<KEY>` > the key's own line in `openbeast.conf` > the profile > the built-in default. `none` or unset = no profile; any other value warns (`ob_conf_lint`, listing the valid names) and means none. Read by `scripts/lib/conf.sh`; the tool server and beast-chat pick it up at start, so restart the stack after a change. Which switches act on daily agents and which only inside an eval: `openbeast.conf.example` and docs/SPARK_HYDRA.md E2b. spark-1: `deepseek-best` since 2026-11-19 |
| `AGENT_ACT_NUDGE` / `AGENT_VERIFY_DONE` / `AGENT_ENV_BLOCK` / `AGENT_WALL_WARN` / `DIAG_EDIT_HINT` | `OPENBEAST_<KEY>` | unset (off) unless `AGENT_PROFILE` sets it | The daily-agent switches, booleans (`1`/`0`, `true`/`false`, `on`/`off`), exported as `OPENBEAST_<KEY>=1`/`0` to the tool server, beast-chat and the agents they start; nothing set = nothing exported. Act nudge: a turn that keeps producing no tool call is told its next reply must be one. Env block: toolchain versions and the workdir on the first turn. Edit hint: a failing beast-assist check points at `edit_file`. Verify-done and the wall warning only fire inside an eval (they need the task's expected files and a wall budget). Eval arms set their own values |
| `INFERENCE_MODEL` | `OPENBEAST_INFERENCE_MODEL` | empty | The served model id, for `vllm` / `tensorfold` only (llama-server ignores ids, so it is not exported there): `conf.sh` exports it as `OPENBEAST_INFERENCE_MODEL`, which `agents/runner.py` sends as its default `model` (vLLM 404s any other id unless started with `VLLM_SKIP_MODEL_NAME_VALIDATION=1`). A trailing ` # comment` and one layer of quotes are dropped; the id may contain spaces. Written by `scripts/backends/use-model.sh` after `conformance.sh` passes; `doctor.sh` warns when it is unset or not what the server lists. See `docs/DGX_SPARK_PLAN.md` §14 |
| `ENGINE_PROFILE` | `OPENBEAST_ENGINE_PROFILE` | empty | The model profile (`scripts/backends/models/<name>.env`, `TENSOR_PARALLEL_SIZE=1`) that a **managed** vLLM / TensorFold serves through `scripts/engine-serve.sh`. Written by `scripts/engine.sh use`. See `docs/ENGINES.md` |
| `ENGINE_DEFAULT` | `OPENBEAST_ENGINE_DEFAULT` | by host class: any rig `llama`, DGX Spark `tensorfold` | What `engine.sh use default` picks, and what `list` / `doctor` call the default. On an RTX 5090 rig `use default` also writes `SERVE_SCRIPT=serve-qwen4-35b-a3b-abl-mix33g.sh` (the 5090 default since 2026-12-14; it refuses while that weight is not in `WEIGHTS_DIR`); until 2026-12-14 a 5090's default was `basalt` (profile `inkling2-mini-sc117`), now reached with `engine.sh use basalt --profile inkling2-mini-sc117`. The runtime fallback for an unset `INFERENCE_BACKEND` stays `llama`, and for an unset `SERVE_SCRIPT` `serve-qwen38-27b-uncensored-mtp-q5.sh` |
| `ENGINE_PIN_VLLM` / `ENGINE_PIN_TENSORFOLD` / `ENGINE_PIN_BASALT` | — | empty | `<version>@<immutable ref>` (image index digest / signed-archive sha256 / reviewed 40-hex commit), written by `engine.sh install / update / rollback`. llama.cpp's pin is `scripts/llama.cpp.ref` |
| `ENGINE_BASALT_PATCHES`, `ENGINE_BASALT_GPUS`, `ENGINE_BASALT_PIDS`, `ENGINE_BASALT_MEMORY` | `OPENBEAST_ENGINE_BASALT_*` | `auto`; `device=0`; `256`; `32g` | Basalt (`scripts/engines/basalt.sh`): `auto` applies the `scripts/engines/patches/basalt-pr632-*.patch` reviewed for the commit being installed (v0.7.3: its port of the #588 fix; v0.5.7: `55f9be17`), `none` builds the pin exactly; the GPU for `--gpus`; the container's PID and memory limits (raise only: a value that is not a limit refuses the launch; docs/ENGINES.md ["Basalt, the RTX 5090 rollback and speed profile"](ENGINES.md#basalt-the-rtx-5090-default)) |
| `ENGINE_MODELS_DIR`, `ENGINE_VLLM_IMAGE`, `ENGINE_VLLM_EAGER` | `OPENBEAST_ENGINE_*` | `MODELS_DIR` or `~/openbeast-models`; `vllm/vllm-openai`; `auto` | Where verified checkpoints live; the vLLM repository; `--enforce-eager` (`auto`: on a GB10, for the sparse-MLA families hit by vllm#57156) |
| `ENGINE_GATE_RATIO` | `OPENBEAST_ENGINE_GATE_RATIO` | `1.5` | The engine gate's bar: a gated engine (Maya) must decode at least this many times llama.cpp's tok/s. May be raised, never lowered (below 1.5 reads as 1.5). One value for `engine-gate.sh` (the verdict's `required`), `engine.sh use` and the daemon's launch. See `docs/WEIGHT_STREAMING.md` "The engine gate" |
| `DASHBOARD_PORT` | `OPENBEAST_DASHBOARD_PORT` (or a bare `DASHBOARD_PORT`) | `3002` | Loopback port of [beast-watch](BEAST_WATCH.md), the `dashboard` extension (`/api/slot`); `healthcheck.sh` and `setup-tailscale.sh --publish-slot` follow it |
| `DASHBOARD_PEERS` | `OPENBEAST_DASHBOARD_PEERS` (or the bare name) | `CLUSTER_NODES` if present | SSH targets separated by spaces or commas, or `none` for the local node. [Ring mode](../extensions/dashboard/RING.md) overrides this list. |
| `DASHBOARD_DISK_PATH` | `OPENBEAST_DASHBOARD_DISK_PATH` (or the bare name) | model volume | Path sampled for disk space on each node. Model inventory scans a separate fixed set of folders. |
| `DASHBOARD_KWH_PRICE` / `DASHBOARD_CURRENCY` | `OPENBEAST_DASHBOARD_KWH_PRICE` / `OPENBEAST_DASHBOARD_CURRENCY` (or the bare names) | unset / `$` | The dashboard's optional cost line: a positive price per kWh and the currency it is shown in. Unset = no cost line (`extensions/README.md`) |
| `DASHBOARD_ALERT_<NAME>` | `OPENBEAST_DASHBOARD_ALERT_<NAME>` (or the bare name) | per rule | One dashboard alert threshold per key (`DASHBOARD_ALERT_GPU_TEMP_C=85`, `..._STALL_S=300`, ...); a value out of its range keeps the default. Read at the dashboard's start. Every name and default: `extensions/README.md` |
| `DASHBOARD_ALERTS_OFF` | `OPENBEAST_DASHBOARD_ALERTS_OFF` (or the bare name) | empty | Dashboard alert rules to turn off, by name, comma or space separated (`temp,disk`) |
| `DASHBOARD_STREAM_BASELINE` | `OPENBEAST_DASHBOARD_STREAM_BASELINE` (or the bare name) | built in for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) and Hy4 only; DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw) has none measured yet (no slow-stream alert until this is set) | The model's per-stream decode speed by stream count (`1:68,4:31,8:20`), which the dashboard's slow-stream alert compares against. The built-in curves are matched as a case-insensitive substring of the served model id, first entry wins (`STREAM_BASELINES` in `extensions/dashboard/dashboard.py`): the key `DeepSeek-V4.1-Flash-1017` names that variant exactly, so a 1214 or 1214-DERISKED id never borrows 1017's PARALLEL=8 curve. Set this key on spark-1 to get the alert for the default |
| `EXTENSIONS` | `OPENBEAST_EXTENSIONS` | empty (core only) | Space-separated names of enabled optional services under `extensions/` — `start.sh` merges their compose fragments / launches their processes. Manage with `scripts/ext.sh` |
| `REASONING` | `OPENBEAST_REASONING` | empty (model default) | Global thinking override applied by `serve.sh`: `on` \| `off` \| `auto`. Overrides any per-serve-script default, except in the helpers that export `OB_PIN_REASONING=1` (the fast-boot bridge `serve-bootstrap.sh`, the instinct scorer), which keep their own `--reasoning`; `REASONING_BUDGET` the same |
| `REASONING_BUDGET` | `OPENBEAST_REASONING_BUDGET` | empty (model default) | Cap on thinking tokens before the model is forced to answer (`0` = none, `-1` = unlimited). Tames over-reasoning "MAX" tunes. Also sets the agent runner's per-turn `max_tokens` (`agents/runner.py`): budget + 12,288 content tokens, 20,480 + 12,288 when unset, no cap at all when `-1`. `OPENBEAST_AGENT_MAX_TOKENS=<n>` overrides it (`0` = uncapped). Eval runs ignore it: their cap is fixed at 8K tokens per turn, 16K with thinking on (an explicit `OPENBEAST_AGENT_MAX_TOKENS` still wins) |
| `FILES_DIR` | `OPENBEAST_FILES_DIR` | `~/openbeast-files` | Private workspace for files the **chat** model reads/writes via the direct tools — see below |
| `FILES_SHARDING` | `OPENBEAST_FILES_SHARDING` | `user` | Workspace isolation on the identity tool server: `user` (one shard per WebUI account) \| `chat` (additionally per conversation) \| `off` (shared root). Namespacing, not confinement — absolute paths still escape it |
| `BIND_HOST` | `OPENBEAST_BIND` | `127.0.0.1` | Address the services bind to. Loopback-only by default (remote access comes through Tailscale Serve); `0.0.0.0` restores the legacy LAN-open behavior. Any non-loopback value warns at launch, and names the open shell when the tool server has no `MCPO_*_KEY` — and the tool server then **refuses to start** (so `./start.sh` stops) unless `ALLOW_OPEN_TOOLS=true`. Likewise a keyless llama-server (no `LLAMA_API_KEY`): `serve.sh` refuses a non-loopback bind (exit 3, no rollback) unless `ALLOW_OPEN_INFERENCE=true` |
| `TS_HOSTNAME` | `TS_HOSTNAME` (same name) | `beast` on a rig; a DGX Spark refuses to guess | The tailnet machine name `setup-tailscale.sh` joins as (`https://<name>.<tailnet>.ts.net`). Used only by the first join: a machine already on the tailnet keeps its name, and the script notes the difference but never renames. Lowercase letters, digits and dashes. Read by `setup-tailscale.sh` only. spark-1: `spark-1` |
| `ALLOW_OPEN_TOOLS` | `OPENBEAST_ALLOW_OPEN_TOOLS` | `false` | Acknowledges serving the identity tool server (`:3001`, bash included) with no `MCPO_*_KEY` on a non-loopback `BIND_HOST`. Without it, `agents/openapi_tools.py` refuses to start in that state (exit 2, names the fix). Any key set, or a loopback bind, needs no acknowledgement |
| `LLAMA_API_KEY` | `OPENBEAST_API_KEY` | empty (off) | When set, llama-server requires `Authorization: Bearer <key>` — and the whole stack presents it: WebUI (compose), healthcheck, agent runner + `agent.sh` (env resolution, or `runner.py --api-key`), eval harness, router classify, dashboard probes, beast-slot clients (`setup-client.sh --api-key-stdin`). llama-server receives it through its environment, never argv. Rig-side OpenCode needs the key added to user-level config (see docs/BEAST_SLOT.md). Without a key, a web page in a browser on the rig can still send requests to `127.0.0.1:8080` (it can no longer read the replies: `serve.sh` sets `LLAMA_ARG_CORS_ORIGINS=localhost`), and a DNS-rebinding page can do both — set a key on any rig where a browser runs |
| `WEIGHT_ENFORCE` | `OPENBEAST_WEIGHT_ENFORCE` | `warn` | Check the GGUF about to be served against `scripts/weights.registry`. `warn` logs and starts; `strict` refuses an unlisted or size-mismatched weight; `off` disables. `./start.sh doctor` reports whether `strict` is safe to enable. Size-only per launch — sha256 is `verify-weights.sh --deep` |
| `FETCH_ALLOW_TAILNET` | `OPENBEAST_FETCH_ALLOW_TAILNET` | empty (blocked) | The model's `fetch` tool blocks Tailscale CGNAT targets (100.64.0.0/10) by default — pinned across Python versions. `true` allows fetching from tailnet hosts, except for the guest profile of the identity tool server, which never reaches the tailnet. `web_search` is unaffected |
| `BASH_WRAPPER` | `OPENBEAST_BASH_WRAPPER` | empty (off) | Kernel-level sandbox command wrapped around every model `bash` call (e.g. `sandlock run -p openbeast -w "$PWD" --`). Read per-call by `agents/tools.py`; forwarded only when non-empty. See `docs/SANDBOXING.md` |
| `BEAST_ASSIST` | `BEAST_ASSIST` (same name) | empty (off) | beast-assist: `1` pushes the language's real checker verdict into every `write_file`/`edit_file` result. Read per-call by `agents/tools.py`; forwarded only when non-empty. Eval arms pin it per cell, so a rig-wide enable never leaks into an OFF baseline. See `docs/LANG_AWARENESS_PLAN.md` |
| `BEAST_ESCALATE` | `BEAST_ESCALATE` (same name; `OPENBEAST_ESCALATE` also read) | empty (off) | beast-lang escalation: when the beast-assist checker reports an error whose cause the installed toolchain has confirmed, attach the one-line fix to the same tool result. Does nothing without `BEAST_ASSIST=1` — exactly `1`, since `BEAST_ASSIST` is forwarded verbatim and `true` leaves the checker off (`conf.sh` warns in both cases). Parsed as a boolean (`true`/`yes`/`1`/`on`, first token) and exported as exactly `1`/`0`, which is what `agents/tools.py` reads per-call; forwarded only when set. Eval arms pin it per cell (`run_eval --escalate`). See `docs/BEAST_LANG_PLAN.md` §10 Phase 4 |
| `LANG_PACKS` | `OPENBEAST_LANG_PACKS` | absent = `auto` | beast-lang: which languages get a verified awareness pack — `auto` (every language with an installed toolchain and verified claims or probes), `cpp,zig` (exactly these), `off`. An *explicitly empty* value also means off. Read by `agents/lang/packs.py` directly, not `conf.sh`; a pack is served only when its stamped toolchain version matches the installed one. Inspect with `./scripts/lang-library.sh pack` |
| `LANG_PACK_CONTEXT` | `OPENBEAST_LANG_PACK_CONTEXT` | `auto` | The Tier-3 zig awareness pack for **agents** on zig tasks: `auto` hands `agents/packs/zig-0.16.md` to the runner as `--context-file` (the measured mechanism: net +24, p < 0.0001, in-sample) when the task names zig or, if it names no language, the workdir holds `build.zig`/`*.zig`; `off` disables it. Applies to `start_agent`, `start_skill_agent`, beast-chat agents, `agent.sh` and `client.sh agent` — not Open WebUI chats or opencode. Never under eval (`OPENBEAST_EVAL`), never over an explicit `--context-file`, only the exact measured pack and only when it matches the installed zig; `LANG_PACKS` without zig also disables it. Parsed like the boolean keys (first token; a typo means off). Read by `agents/lang/pack_context.py`; `doctor.sh` shows the row |
| `LANG_PACK_VARIANT` | `OPENBEAST_LANG_PACK_VARIANT` | `v1` | Which zig pack `LANG_PACK_CONTEXT` serves: `v1` (`agents/packs/zig-0.16.md`, the Tier-3 measured pack) or `v3` (`agents/packs/zig-0.16-v3.md`, the pack arm T2 on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) ran with; `AGENT_PROFILE=deepseek-best`, `qwen4-best`, `inkling-best` and `qwen38-best` set it). Only the exact measured bytes of either are served; any other value serves no pack and warns |
| `OFFLINE` | `OPENBEAST_OFFLINE` | `false` | "This box has no route to the internet and never will." An installed rig serves fine offline already; what `OFFLINE=true` changes is that install/update steps which cannot succeed are refused up front instead of stalling and being misdiagnosed. Affects `bootstrap.sh`, `scripts/update.sh`, the compose pull policy and `doctor`'s reporting; scripts test it with `ob_offline`. Only an explicit `true` / `yes` / `1` / `on` (first token; quotes and a trailing `#` comment are stripped) means on. See `docs/INSTALL.md` § Offline |
| `ISLAND` | `OPENBEAST_ISLAND` | `auto` | beast-island, the **runtime** offline mode (power outage, router dark): `auto` islands after `ISLAND_GRACE` seconds without an internet route and rejoins by itself, and a launch with no route boots islanded; `force` islands from launch (`./start.sh -d --offline`); `off` runs no watcher. Islanded, the `web_search`/`fetch` tools refuse at once; everything else is local. `true`/`on`/`yes`/`1` = `force`, `false`/`no`/`0` = `off` (case-insensitive). See `docs/BEAST_ISLAND.md` |
| `ISLAND_GRACE` | `OPENBEAST_ISLAND_GRACE` | `90` | Seconds of failed probes before auto mode islands (whole number; not applied at launch) |
| `ISLAND_PROBES` | `OPENBEAST_ISLAND_PROBES` | `1.1.1.1:443 9.9.9.9:443 8.8.8.8:443 [2606:4700:4700::1111]:443 [2620:fe::fe]:443` | beast-island's TCP probe targets: IP literals with ports (IPv6 bracketed), space-separated; hostnames are rejected (no DNS). Any one answering = online. On a proxy-only network point these at something reachable or set `ISLAND=off` |
| — | `OPENBEAST_ISLAND_INTERVAL` | `15` | beast-island seconds between probes (env only, for testing) |
| `SEARXNG_SECRET` | `OPENBEAST_SEARXNG_SECRET` | auto-generated | SearXNG session-signing key. **You never set this** — `conf.sh` generates a random per-install value on first run and appends it to `openbeast.conf` (mode 600) so daemon mode and every restart reuse it. `docker-compose.yml` hard-requires the export, which is why compose callers must source `conf.sh` first |
| `EDGE_GATE` | `OPENBEAST_EDGE_GATE` | `false` | Run beast-gate (`agents/edge.py`), the identity-aware inference edge, and publish `:8443` at it instead of raw llama-server. Per-device keys, path allowlist, rate limits, inference audit. Local frontends unaffected. See `docs/BEAST_SLOT.md` |
| `EDGE_PORT` | `OPENBEAST_EDGE_PORT` | `8090` | beast-gate listen port (loopback; published via `tailscale serve`) |
| `EDGE_RATE_LIMIT` | `OPENBEAST_EDGE_RATE_LIMIT` | `120` | Requests/minute per device (token bucket). Per-device override: `rate_limit_per_min` in the registry |
| `EDGE_MAX_INFLIGHT` | `OPENBEAST_EDGE_MAX_INFLIGHT` | `INFERENCE_SLOTS` when set, else `2` | Concurrent generations per device. Unset, it follows `INFERENCE_SLOTS` so one device can use every stream the server has (a Spark pair serving 4); `/api/slot` publishes it as `admission.per_device_inflight` |
| `GATE_SCHEMA_INLINE` | `OPENBEAST_GATE_SCHEMA_INLINE` | empty (the serve decides; none declared = off) | Forces beast-gate's tool-schema pass on or off over the serve's declaration. Leave it empty: since 2026-12-23 (Max) the pass is **off by default** and on for each serve that declares `schema_compat: true` in `.run/gate-serve.json` (`agents/gate_limits.py`; written by beast-spark at every switch and in boot-check from the recipe registry's `GATE_SCHEMA_COMPAT` / `DS_`, `GLM_`, `HY4_GATE_SCHEMA_COMPAT` in beast-spark.env, by start.sh for an engine it launches, or by hand with `scripts/limits.sh schema on|off|clear`; re-read per request, no restart). Every serve today declares it on; Mia's 1214 recipe v1.6.1 (patch 0123) will declare it off once `scripts/check-forced-schemas.py` passes (docs/TODO.md). `/gate/health` reports `schema_inline: {on, source: env|serve|default}`. The pass: it inlines local `$ref`s (`#/$defs/…`, `#/definitions/…`) in each tool's `parameters` before forwarding a `/v1/chat/completions` request (`agents/schema_inline.py`). TensorFold before 0123 cannot enforce `tool_choice: "required"` or a named function on a schema with `$ref` (HTTP 400 "the grammar cannot be enforced: Cannot find field $defs"), and Pydantic-based agents (NVIDIA NOCA) always send them. A recursive, dangling or non-local ref, or an inlined schema over 256 KiB, is forwarded as sent. It also drops each string `pattern` not anchored at both ends (`^…$`): TensorFold matches patterns against the whole value, so `"\\S"` allowed one character, and llama.cpp's grammar rejects such a pattern outright. And it moves each object's required properties first: the engine's grammar follows schema order, so an optional property listed before a required one was lost. Eval requests (`X-OpenBeast-Gate-Defaults: off`) are never touched. The env is read at start (restart the gate after a change). Counted in `/gate/metrics` as `openbeast_edge_schemas_inlined_total`. See docs/SPARK_HYDRA.md E7c |
| `GATE_DSML_HEAL` | `OPENBEAST_GATE_DSML_HEAL` | `on` | beast-gate repairs DeepSeek DSML tool calls that leaked into reply text (`agents/dsml_heal.py`): a `/v1/chat/completions` reply to a request that offers tools (and not `tool_choice: none`), streamed or not, whose text holds a complete DSML block naming offered tools (or a name that maps to exactly one offered tool whose schema the arguments fit, e.g. `bash` to `openbeast-tools_bash` or `shell`) gets that block as `tool_calls` and `finish_reason: tool_calls`. Anything else (a call cut by the cap, an unknown tool, prose around the block) passes as sent; a reply without the marker is relayed byte for byte. Eval requests (`X-OpenBeast-Gate-Defaults: off`) are never touched. `off` turns it off. Counted per device in `/gate/metrics` as `openbeast_edge_dsml_healed_total`. Read by the gate at start, so restart it after a change. See docs/SPARK_HYDRA.md, "beast-gate's DSML repair" |
| `GATE_DEFAULT_MAX_TOKENS` | `OPENBEAST_GATE_DEFAULT_MAX_TOKENS` | empty (off); `AGENT_PROFILE=deepseek-best` gives `8192` | beast-gate's `max_tokens` for a `/v1/chat/completions` or `/v1/completions` request that has no numeric `max_tokens`, `max_completion_tokens` or `n_predict` (streaming too; `null`, a bool or a string counts as unset). A request that sets one to a number (`-1` and `0` included) is forwarded untouched, never clamped. Eval requests (`X-OpenBeast-Gate-Defaults: off`) are never touched. `0` or empty = off. A device's registry `max_tokens_default` overrides it (`./scripts/clients.sh max-tokens <id> N\|0\|default`, hot-reloaded). Counted per device in `/gate/metrics` as `openbeast_edge_max_tokens_defaulted_total`. The local `/gate/health` reports `max_tokens_default`. Why: TensorFold reserves each request's reply budget in the shared KV pool, 32,768 when the request names none. Only `deepseek-best` sets it; the RTX 5090 profiles leave it off. Read by the gate at start, so restart it after a change. See docs/SPARK_HYDRA.md E7a |
| `EDGE_MAX_BODY` | `OPENBEAST_EDGE_MAX_BODY` | `8388608` (8 MiB) | Largest request body the gate accepts, in bytes; a larger one is a 413. Raise it only for clients that send large inline media |
| `EDGE_READ_TIMEOUT` | `OPENBEAST_EDGE_READ_TIMEOUT` | `600` | Seconds the gate waits on the model server for each byte; for a non-streaming completion that is the whole generation, so a longer one is a 504. Raise it, or stream |
| `EDGE_CONNECT_TIMEOUT` | `OPENBEAST_EDGE_CONNECT_TIMEOUT` | `10` | Seconds the gate may take to reach the model server before answering 502 |
| `EDGE_ALLOW_MEDIA_URLS` | `OPENBEAST_EDGE_ALLOW_MEDIA_URLS` | `false` | Default: an image/audio/video part must carry a `data:` URI or bare base64, and one that names a URL is a 400 — llama-server would fetch it from inside the rig. `true` forwards such parts. The agent router enforces the same rule (`agents/mediapolicy.py`) with no switch |
| `EDGE_ALLOW_ANON` | `OPENBEAST_EDGE_ALLOW_ANON` | `false` | While **no registry exists** (`.run/clients.json` has never been written), serve every caller as a single `anon` device. Ignored for good once the file exists — even emptied by `clients.sh remove`, even unreadable, even deleted later (`.run/clients.enrolled` remembers; delete both to start over); then a missing/unknown key is 401. Default fails closed — an empty registry refuses remote callers rather than serving them |
| `WEBUI_AUTH` | `OPENBEAST_WEBUI_AUTH` | `false` | Open WebUI login wall. Default off for local single-user installs; `scripts/setup-tailscale.sh` flips it `true` when the WebUI goes tailnet-wide. `false` is ignored (login stays on, with a warning) while the WebUI is reachable beyond this machine — a non-loopback `BIND_HOST`, or a `:443` mount still live — unless `ALLOW_OPEN_WEBUI=true` |
| `ALLOW_OPEN_WEBUI` | `OPENBEAST_ALLOW_OPEN_WEBUI` | `false` | Persisted acknowledgement of running the WebUI with `WEBUI_AUTH` off where more than this machine reaches it: published on the tailnet (`:443`), or on a non-loopback `BIND_HOST`. Written by `scripts/setup-tailscale.sh --i-accept-open-webui`; with it set, re-runs keep publishing and `doctor` WARNs about the open WebUI instead of FAILing. The DNS-rebinding `Host` allowlist still applies (see Open WebUI login & accounts). Delete the line to take it back |
| `WEBUI_ORIGINS` | `OPENBEAST_WEBUI_ORIGINS` | empty | Extra browser origins allowed to call the Open WebUI API (its `CORS_ALLOW_ORIGIN`, which also gates the chat socket), `;`- or `,`-separated. `scripts/lib/conf.sh` always allows `http://localhost:3000`, the `BIND_HOST` address and `https://<tailnet name>`; add a reverse proxy of your own here (while login is off, its host is also added to the WebUI's `Host` allowlist, `ALLOW_OPEN_WEBUI=true` included). `*` restores upstream's allow-every-site default, which lets any web page you open drive an auth-off WebUI as admin |
| `ALLOW_OPEN_INFERENCE` | `OPENBEAST_ALLOW_OPEN_INFERENCE` | `false` | Persisted acknowledgement of publishing llama-server on the tailnet (`:8443`) with no beast-gate and no `LLAMA_API_KEY`. Written by `scripts/setup-tailscale.sh --i-accept-open-inference`. Without it that script leaves `:8443` unpublished on such a rig (and takes an earlier raw mount down) and `doctor` FAILs a keyless `:8443`; with it, re-runs keep publishing and `doctor` WARNs. It is also the acknowledgement `serve.sh` needs to start a keyless llama-server on a non-loopback `BIND_HOST` (or `--host`), which it otherwise refuses (`doctor` FAILs that state). Delete the line to take it back |
| `WEBUI_BACKGROUND_TASKS` | `OPENBEAST_WEBUI_BACKGROUND_TASKS` | `false` | After every answer Open WebUI asks the model for chat tags and follow-up suggestions; on a one-slot rig those generations take the slot from the next turn and evict its cached prompt. Default: `configure-webui.sh` switches both **off** at every start (chat titles stay on). `true` leaves WebUI's own switches (Admin Settings → Interface) alone — set it, restart, then re-enable them there |
| `WEBUI_RANDOM_SEED` | `OPENBEAST_WEBUI_RANDOM_SEED` | `true` | TensorFold (the Spark pair's engine) uses a fixed seed when a request names none, so Open WebUI's Regenerate returned the same answer. Default: `configure-webui.sh` installs the global filter `agents/webui_functions/random_seed.py` (id `random_seed`, active + global) that gives every chat request without a seed a fresh random one; a seed set in the chat's Controls or the model's params still wins. Harmless on llama.cpp (already random per request); evals and other clients never pass through it. `false` switches an installed copy off at the next run |
| `PROMPT_CACHE_RAM_MB` | `OPENBEAST_PROMPT_CACHE_RAM_MB` | *(unset = auto)* | Host RAM llama-server may use to park the state of conversations that are not on a slot (`--cache-ram`, MiB). Unset/`auto`: 35% of this machine's RAM, at most 48 GiB, and nothing passed when that is not above llama-server's own 8192. A launch that keeps weights in host RAM (`--n-cpu-moe`, `--cpu-moe`, an `-ot` that names a CPU buffer such as `exps=CPU`, `-ngl 0`) gets at most what `MEM_LIMIT_PCT` of RAM leaves after those weights and 8 GiB for the rest of the stack. serve.sh counts the whole weight set as host-resident unless the serve script exports `OB_HOST_RESIDENT_MIB` (the MiB it really keeps off the card; the Qwen4 Mix-33G default declares 11000 for its embedding table), in which case that figure is subtracted and the context scaler budgets the rest of the file as on-card weights; the instinct scorer sizes its own (1024 MiB, `INSTINCT_SCORER_CACHE_RAM_MB`). `0`: llama-server's default. `<n>`: exactly n MiB (`-1` = no limit). A serve script's own `--cache-ram` wins; a llama-server build without the flag is launched without it. Applies to every launch through `serve.sh`, evals included |
| `LOGROTATE_AUTOINSTALL` | `OPENBEAST_LOGROTATE_AUTOINSTALL` | `true` | `start.sh` installs `openbeast-logrotate.timer` (daily systemd `--user` timer, no sudo) when it is missing and a user manager is reachable. `false` opts out; never fatal |
| `WATCHDOG_AUTOINSTALL` | `OPENBEAST_WATCHDOG_AUTOINSTALL` | `true` | `./start.sh -d` installs `openbeast-watchdog.timer` (systemd `--user`, `healthcheck.sh --restart` every 5 min) when it is missing and a user manager is reachable — what brings a crashed tool server, beast-gate, beast-chat or beast-artifact back. Each process it relaunches is moved into `openbeast-stack.service` while that unit runs (the memory cap, and a unit stop reaches it). Never touches an unmanaged inference server; idle after `./stop.sh`. `false` opts out; never fatal |
| `AGENT_LOG_RETENTION_DAYS` | `AGENT_LOG_RETENTION_DAYS` | `0` (keep forever) | Opt-in retention for `agents/logs/` transcripts. The daily logrotate timer deletes transcripts untouched for this many days **and** no longer named by any session-ledger record (`sessions.prune_transcripts`); a live session's transcript is never removed. Also sweeps `job.sh` logs in `.run/sessions/` whose record is gone |
| `WEBUI_ADMIN_EMAIL` / `WEBUI_ADMIN_PASSWORD` | (same names) | empty | Lets `configure-webui.sh` authenticate and re-apply tool config once `WEBUI_AUTH` is on. Written automatically (`admin@localhost` + a random password) when it rotates the built-in admin's upstream default password — see "The built-in admin account" below |
| `AGENT_ROUTER` | `OPENBEAST_AGENT_ROUTER` | `false` | Opt-in agent-spawn router: `start.sh` runs `agents/router.py` on `ROUTER_PORT` in front of llama-server, and Open WebUI points at it. The checkout's OpenCode config does not (it is fixed at `localhost:8080`), and evals and spawned agents keep hitting :8080 directly. See `docs/RESEARCH_FINDINGS.md` §8–11 and the multi-user warning in `docs/TOOLS.md` |
| `ROUTER_PORT` | `OPENBEAST_ROUTER_PORT` | `8088` | Port the agent-spawn router listens on when `AGENT_ROUTER=true` |
| `HYDRA` | `OPENBEAST_HYDRA` | `false` | Opt-in beast-hydra: `start.sh` runs `agents/hydra.py` on `127.0.0.1:HYDRA_PORT` in front of the inference fleet and every consumer talks to it — WebUI (`MODEL_URL`, unless `AGENT_ROUTER=true`, whose upstream it becomes), beast-gate, spawned agents (`AGENT_INFERENCE_URL` unless set), with `OPENBEAST_INFERENCE_MODEL` = the route id. `INFERENCE_URL` stays the local engine. An invalid config is fatal to `start.sh`; remote publication requires `EDGE_GATE=true`. With it off, nothing is exported and every derived value is unchanged. See `docs/BEAST_HYDRA_PLAN.md` |
| `HYDRA_PORT` | `OPENBEAST_HYDRA_PORT` | `8095` | hydra's port; always bound on `127.0.0.1` |
| `HYDRA_CONFIG` | `OPENBEAST_HYDRA_CONFIG` | `$REPO_DIR/hydra.toml` | hydra's fleet config (relative = the repo). Absent = the implicit single-node config. Validate with `scripts/hydra.sh check`; schema in `hydra.toml.example`. Its `[hydra] family_policy` is the fleet family policy, one of three values. `uncensored-preferred` (the default, Max 2026-11-19): stock families may serve, and inside one priority group, after every health / breaker / caps / ctx filter and affinity, a family in `uncensored_families` is tried before a stock one (priority still wins). `uncensored-only` (the 2026-09-30 rule, #122): a hard filter on every non-strict request (spill, failover, sticky affinity, rule hops included); a route target outside `uncensored_families` is a config error, a stock deployment is reachable only by its strict id, and `uncensored_families` is required once the routes span more than one family. `any`: families play no part in routing. Strict pins never pass through the policy. The old key `allowed_families` still loads as `uncensored_families` (`check` warns). See `docs/BEAST_HYDRA.md` |
| `HYDRA_DEFAULT_MODEL` | `OPENBEAST_HYDRA_DEFAULT_MODEL` | `beast` | The route id agents send under `HYDRA=true` (`[a-z0-9][a-z0-9._:-]*`; anything else warns and uses `beast`) |
| `HYDRA_READY_GRACE` | `OPENBEAST_HYDRA_READY_GRACE` | `60` | Seconds `start.sh` waits, after the local model is ready, for hydra to route its default route (a timeout warns, it does not stop the stack) |
| `INSTINCT` | `OPENBEAST_INSTINCT` | `false` | Opt-in beast-instinct: `start.sh` runs `scripts/instinct.sh up` (`127.0.0.1:INSTINCT_PORT`). Non-fatal: every consumer fails open without it. Adds `services.instinct` (a bool) to `/api/slot`. See `docs/BEAST_INSTINCT.md` |
| `INSTINCT_PORT` | `OPENBEAST_INSTINCT_PORT` | `8094` | beast-instinct's loopback port |
| `INSTINCT_SCORER` | `OPENBEAST_INSTINCT_SCORER` | `false` | `start.sh` also runs the CPU **fallback** scorer (`scripts/serve-instinct-scorer.sh`: Qwen3-0.6B, `127.0.0.1:8082`, CPU only, pidfile `.run/instinct-scorer.pid`) before the service. Decisions run on the primary 27B (`rig-27b`, which presents `LLAMA_API_KEY` through the service's environment); the 0.6B answers only when the 27B is busy or skipped. Open-Jev-27B, the target model, runs on its own GPU host: `scripts/serve-openjev.sh` (docs/BEAST_INSTINCT.md) |
| `INSTINCT_CONFIG` | `OPENBEAST_INSTINCT_CONFIG` | `agents/instinct/instinct.toml` | Service and engine-binding file (relative = the repo) |
| `ROUTER_INSTINCT` | `OPENBEAST_ROUTER_INSTINCT` | `off` | `off` \| `shadow` \| `enforce`: the agent router's ceiling for `router.spawn_intent`, consulted after the identity gate and before the classify, on hinted turns only (the decision runs on the same primary, replacing the classify). Shadow never changes a turn; enforce can only skip the classify on a confident `inline`. Passed to the router process only, never exported. Unknown values mean `off` |
| `BEAST_ARTIFACT` | `OPENBEAST_BEAST_ARTIFACT` | `false` | Run beast-artifact (`agents/artifact_server.py`), the publish-and-view service for model- or script-authored HTML. Adds the `publish_artifact`/`list_artifacts` tools to the MCP/WebUI surface (not the autonomous runner's registry). See `docs/BEAST_ARTIFACT.md` |
| `ARTIFACT_PORT` | `OPENBEAST_ARTIFACT_PORT` | `3004` | Loopback port the artifact server listens on when `BEAST_ARTIFACT=true`. `setup-tailscale.sh --publish-artifact` mounts `:8446` at it |
| `ARTIFACT_OPERATORS` | `OPENBEAST_ARTIFACT_OPERATORS` | *(empty)* | Comma-separated tailnet logins allowed to READ published pages; falls back to `CHAT_OPERATORS`. An unlisted login gets 404, never 403. **Empty means every identified tailnet login can read** `tailnet` pages, and the rig's own private pages then open for nobody off the rig (`publish` and `doctor` warn) — anonymous callers are refused either way. The first entry is also the default admin (see `ARTIFACT_ADMINS`). Publishing is loopback-only regardless; managing from a phone needs an `artifact`-scoped device key |
| `ARTIFACT_BASE_URL` | `OPENBEAST_ARTIFACT_BASE_URL` | *(unset = detect)* | The public base of every artifact URL. Normally **unset**: `agents/artifact.py` asks `tailscale serve` for the name it publishes `:8446` under and falls back to `http://localhost:<ARTIFACT_PORT>` (the tools then say the link cannot open off the rig). Set it only behind a proxy of your own. Exported only when non-empty, so "unset" still means "detect" |
| `ARTIFACT_ADMINS` | `OPENBEAST_ARTIFACT_ADMINS` | *(unset = the first `ARTIFACT_OPERATORS` login)* | Comma-separated logins that administer beast-artifact from a browser: see, share, pin, tag, roll back, chown and delete **every** page, the rig's own included. Unset, the first operator is the only admin (with more than one operator, every start says so on stderr and in an `admin-default` audit row); with no operators either, only the rig itself administers. A listed admin is an operator too (it need not be on `ARTIFACT_OPERATORS`), and setting this replaces the first-operator default. Read by `agents/artifact.py` from the env or `openbeast.conf` directly. See `docs/BEAST_ARTIFACT.md` § Who administers |
| `ARTIFACT_RETAIN_DAYS` | `OPENBEAST_ARTIFACT_RETAIN_DAYS` | `0` (keep everything) | Opt-in retention: once a day the artifact server deletes every **unpinned** page not updated for this many days, with an audit row and a ledger row each. Pinned pages are never touched. Read from the env or `openbeast.conf` directly |
| `BEAST_CHAT` | `OPENBEAST_BEAST_CHAT` | `false` | Run beast-chat (`agents/chat_server.py`), the tailnet operator console for the rig's own agent and job sessions — list, follow the live transcript, `say`, stop, start. Loopback-bound; `setup-tailscale.sh --publish-chat` maps `:8445` at it. See `docs/BEAST_CHAT.md` |
| `CHAT_PORT` | `OPENBEAST_CHAT_PORT` | `3003` | Loopback port beast-chat listens on when `BEAST_CHAT=true` |
| `CHAT_OPERATORS` | `OPENBEAST_CHAT_OPERATORS` | *(empty)* | The **read** allowlist: comma-separated tailnet logins (the `Tailscale-User-Login` that `tailscale serve` injects). An unlisted login gets 404, never 403. **Left empty the allowlist is not enforced** — every identified login on your tailnet can read every session (the single-operator default; `doctor` warns). **Writes** (say, stop, start an agent) additionally need a chat-scoped device key: `./scripts/clients.sh enroll phone --scope chat`. Also the fallback for `ARTIFACT_OPERATORS` |
| `CHAT_LOGIN_FROM` | `OPENBEAST_CHAT_LOGIN_FROM` | `loopback` | Where beast-chat honours the `Tailscale-User-Login` header. `loopback` trusts any 127.0.0.1 peer, which includes code inside a host-network container (doctor warns). `unix` trusts it only on `CHAT_SOCKET`; `setup-tailscale.sh --publish-chat` then mounts `:8445` at `unix:<socket>`, and TCP loopback needs the locality token or a device key. Anything else warns and means `loopback` |
| `CHAT_SOCKET` | `OPENBEAST_CHAT_SOCKET` | `<repo>/.run/chat.sock` | The 0600 Unix socket beast-chat also listens on when `CHAT_LOGIN_FROM=unix` (ignored otherwise). Its directory must be yours |
| `CHAT_NOTIFY_URL` | `OPENBEAST_CHAT_NOTIFY_URL` | *(empty = no notifications)* | beast-chat push notifications: an ntfy-compatible topic URL (the self-hosted way is the `ntfy` extension, `http://127.0.0.1:3005/<topic>`). With ntfy's default access the topic is the credential, so `conf.sh` does **not** export it: only the chat server's process receives it (`ob_exec_chat_server`), never on an argv, never in `./start.sh -d`'s unit env or a spawned session's env. A hand-started `chat_server.py` therefore sends nothing. Not `http(s)://` = off. See `docs/BEAST_CHAT.md` § Push notifications |
| `CHAT_NOTIFY_ON` | `OPENBEAST_CHAT_NOTIFY_ON` | `failed,lost,done` | Which terminal session states notify (`done`, `failed`, `stopped`, `lost`) |
| `CHAT_NOTIFY_TOKEN_FILE` | `OPENBEAST_CHAT_NOTIFY_TOKEN_FILE` | empty | Path (leading `~/` expanded) to a 0600 file holding a bearer token for the notify URL (ntfy `tk_…`). The token itself never goes in `openbeast.conf`, the environment or argv |
| `CHAT_PUBLIC_URL` | `OPENBEAST_CHAT_PUBLIC_URL` | *(unset = detect)* | The console URL a notification's link opens. Unset: the name `tailscale serve` publishes `:8445` under, else `http://localhost:<CHAT_PORT>`. Exported only when set |
| `CHAT_BASE_URL` | `OPENBEAST_CHAT_BASE_URL` | *(unset = detect)* | The console URL beast-artifact's viewer links *made by session …* to. Unset: `https://<name>:8445` when `tailscale serve` publishes `:8445`, else no link. `off` or `none` disables the link. Read by `agents/artifact_server.py` from the env or `openbeast.conf` directly |
| `BEAST_DEN` | `OPENBEAST_BEAST_DEN` | `false` | beast-den: persistent terminals (tmux, or a pinned herdr-core) and Continue for finished agents, mounted inside beast-chat (needs `BEAST_CHAT=true` for anything beyond the local `scripts/den.sh`); no port of its own. Off: no `/api/den`, `/vendor` or `…/continue` route exists and every script behaves as before. A den write is operator code execution, so it needs a device key with the `den` scope (`den-read` to watch). Off by default, deployed nowhere yet. See `docs/BEAST_DEN.md` |
| `DEN_*` | `OPENBEAST_DEN_*` | off / see the doc | beast-den's own keys, each off or at its safe default: `DEN_WORK_ROOTS`, `DEN_MAX_TERMINALS` (8), `DEN_MEM_MAX`, `DEN_SPAWN_FLOOR_GIB` (4.5), `DEN_HOST_ROLE`, `DEN_NOTIFY_TOPIC`, `DEN_BACKEND` (`tmux` \| `herdr`), `DEN_MODE` (`O` \| `S`), `DEN_SPARK` and its M4 keys, `DEN_CONTINUE_TARGET` (`host` \| `gate`), `DEN_OPENCODE`, `DEN_PUSH_IOS` (`open` \| `instant`). The full table: `docs/BEAST_DEN.md` §4; every key is in `openbeast.conf.example` and linted by `conf.sh` |
| `TAILNET_POLICY_FILE` | `OPENBEAST_TAILNET_POLICY_FILE` | unset | A local copy of the tailnet policy; `doctor` checks it offline with `scripts/tailnet/policy-check.py` and exits 1 on a failed rule. See `docs/TAILNET_POLICY.md` |
| `ARTIFACT_LOGIN_FROM` | `OPENBEAST_ARTIFACT_LOGIN_FROM` | `loopback` | beast-artifact's twin of `CHAT_LOGIN_FROM`: where the `Tailscale-User-Login` header counts. `unix` honours it only on `ARTIFACT_SOCKET`, and `setup-tailscale.sh --publish-artifact` then mounts `:8446` at that socket. Publishing from the box is unchanged (locality token). After a change: `./stop.sh && ./start.sh`, then re-run `--publish-artifact`. Anything else warns and means `loopback` |
| `ARTIFACT_SOCKET` | `OPENBEAST_ARTIFACT_SOCKET` | `<repo>/.run/artifact.sock` | The 0600 Unix socket beast-artifact listens on when `ARTIFACT_LOGIN_FROM=unix` (ignored otherwise); `~` expanded, a relative path anchored to the checkout |
| `NTFY_PORT` | `OPENBEAST_NTFY_PORT` | `3005` | Loopback port of the opt-in `ntfy` extension. `setup-tailscale.sh --publish-ntfy` mounts `:NTFY_TS_PORT` at it |
| `NTFY_TS_PORT` | `OPENBEAST_NTFY_TS_PORT` | `8447` | Tailnet port `setup-tailscale.sh --publish-ntfy` / `--unpublish-ntfy` use, and doctor checks. Set it (e.g. `8448`) on a host whose `:8447` carries the status dashboard (spark-1, the rig); another OpenBeast surface's port is refused (extensions/ntfy/README.md § Port clash) |
| `NTFY_BASE_URL` / `NTFY_UPSTREAM_BASE_URL` | `OPENBEAST_NTFY_BASE_URL` / `OPENBEAST_NTFY_UPSTREAM_BASE_URL` | empty | iOS instant delivery only: the URL the phone subscribes to, and `https://ntfy.sh` as the relay. Setting the upstream sends ntfy.sh a poll request (message id + a hash of the topic URL, not the content) per notification — read `extensions/ntfy/README.md` first; `doctor` warns when it is set under `OFFLINE=true` |
| `NTFY_DEFAULT_ACCESS` | `OPENBEAST_NTFY_DEFAULT_ACCESS` | `read-write` (ntfy's default) | `deny-all` once you have created an ntfy user and token (then set `CHAT_NOTIFY_TOKEN_FILE`) |
| `ROUTER_REQUIRE_IDENTITY` | `OPENBEAST_ROUTER_REQUIRE_IDENTITY` | automatic | The router only spawns for admin turns — the role comes from the plain `X-OpenWebUI-User-Role` header, or, when `IDENTITY_JWT_SECRET` is set, only from the verified `X-OpenWebUI-User-Jwt` (a plain role header is ignored there). A turn with **no** identity fails closed automatically when `WEBUI_AUTH=true` or `IDENTITY_JWT_SECRET` is set; `true` forces fail-closed on any rig. Only a single-user, auth-off rig lets an anonymous turn spawn. See `docs/RBAC_PLAN.md` |
| `MCPO_ADMIN_KEY` | `OPENBEAST_MCPO_ADMIN_KEY` | empty | RBAC Phase 2 profile key for the identity tool server (`:3001`) granting all 20 tools (the 19 MCP tools plus the WebUI-only `weather`). Generate with `scripts/setup-mcpo-keys.sh` — don't hand-write |
| `MCPO_GUEST_KEY` | `OPENBEAST_MCPO_GUEST_KEY` | empty | Same, for the guest profile: `web_search`, `fetch` and `weather` only, everything else 404. **Either** key set turns on keyed enforcement; a missing key disables that profile (fail closed). Both empty = open server on loopback |
| `IDENTITY_JWT_SECRET` | `OPENBEAST_IDENTITY_JWT_SECRET` | empty (header mode) | Shared HS256 secret: Open WebUI mints a signed JWT per tool call and the identity tool server verifies it, killing header forgery. Requests without a token stay anonymous; a present-but-invalid token is 401. Generate with `scripts/setup-mcpo-keys.sh --with-jwt` |
| `AGENT_INFERENCE_URL` | `OPENBEAST_AGENT_INFERENCE_URL` | empty (local) | Distributed agents Phase 1 (opt-in): OpenAI-compatible endpoint a worker box serves — spawned agents (`start_agent`, `agent.sh`) send their *inference* there while still executing files/shell on this machine. Tokens (and the file contents agents read) flow over your tailnet. Empty = local model server. See `docs/DISTRIBUTED_AGENTS_PLAN.md` |
| `AGENT_BASE_URLS` | `OPENBEAST_AGENT_BASE_URLS` | empty | Extra worker origins (comma-separated) an explicit `start_agent(base_url=...)` may name. The model fills `base_url`, so any URL whose origin is not the local server, `AGENT_INFERENCE_URL`, `INFERENCE_URL`, beast-hydra or one listed here is refused |

**`FILES_DIR` / `OPENBEAST_FILES_DIR` — the chat model's private workspace.**
A direct tool call from Open WebUI carries no conversation or user id (the
OpenAPI tool server is stateless), so without an anchor the model picks its
own paths and tends to default to world-readable, reboot-wiped `/tmp`.
`FILES_DIR` (default `~/openbeast-files`, created `0700` by `start.sh`)
anchors all relative-path reads/writes from direct chat tool calls to a
persistent, private directory instead. It applies to the chat surface only —
spawned background agents keep using their own `AGENT_WORKDIR`.

**beast-chat's environment-only knobs.** Beyond the conf keys above,
`agents/chat_server.py` reads a handful of `OPENBEAST_CHAT_*` variables that
have no `openbeast.conf` spelling (defaults in parentheses):
`OPENBEAST_CHAT_BIND` (`127.0.0.1`; set off loopback, `Tailscale-User-Login`
is still honoured only from `127.0.0.1` — the `tailscale serve` path — so
other peers need a chat-scoped device key, and startup warns),
`OPENBEAST_CHAT_ALLOWED_HOSTS` (extra
`Host` values, comma-separated, added to the built-in loopback + hostname +
`*.ts.net` allowlist — the DNS-rebinding guard in `agents/hostpolicy.py`),
`OPENBEAST_CHAT_RUN_DIR` (`.run`), `OPENBEAST_CHAT_RATE_PER_MIN` (60),
`OPENBEAST_CHAT_SSE_MAX_PER_READER` / `OPENBEAST_CHAT_SSE_MAX` (32 / 128 —
open event streams per reader and in total; beyond either the answer is 429
with `Retry-After: 5`),
`OPENBEAST_CHAT_STOP_TERM_S` / `OPENBEAST_CHAT_STOP_KILL_S` (30 / 60 — the
polite-stop and escalation deadlines), `OPENBEAST_CHAT_POLL_MS` (250),
`OPENBEAST_CHAT_HEARTBEAT_S` (15), `OPENBEAST_CHAT_AUTH_RECHECK_S` (the
heartbeat, capped at 5 s — an open stream re-authorizes on this period), and
`OPENBEAST_CHAT_JOB_MEM_PCT` (50; `0` disables) — the memory cap, as a
percent of RAM, on the systemd scope each console-started session runs in
and, as an aggregate, on the `openbeast-chat-jobs.slice` they all share —
*outside* the stack's own scope so `./stop.sh` never takes a phone-started
job with it. That scope exists only under `./start.sh -d` with a reachable
user systemd; a foreground `./start.sh` spawns sessions uncapped, in
`chat_server`'s own cgroup. Also: `OPENBEAST_CHAT_SOCKET` (unset; a path
adds a 0600 Unix listener in a 0700 directory) with
`OPENBEAST_CHAT_LOGIN_FROM` (`loopback`; `unix` makes that socket the only
place a `Tailscale-User-Login` header counts — point `tailscale serve` at
`unix:<path>`), `OPENBEAST_CHAT_AUDIT_MAX_MB` (50; `chat-audit.jsonl`
rotates to `.1` past it), `OPENBEAST_CHAT_AUDIT_DENIALS_PER_MIN` (60
unverified denial rows per peer), `OPENBEAST_CHAT_NOTIFY_PERIOD_S` (5; the
notification diff period), `OPENBEAST_CHAT_SLOT_URL` (the beast-slot URL the
model picker reads; default the dashboard's `/api/slot`) and
`OPENBEAST_CHAT_GPU_LEASE` (`.run/gpu.lease`, for the rig strip). Full
semantics: [`BEAST_CHAT.md`](BEAST_CHAT.md).

**The tool server's and the router's environment-only knobs:** both pin the
`Host` header (the same DNS-rebinding guard, `agents/hostpolicy.py`):
loopback names, this machine's hostname and `*.ts.net` are accepted, and the
tool server also accepts any literal IP. `OPENBEAST_TOOLS_ALLOWED_HOSTS` and
`OPENBEAST_ROUTER_ALLOWED_HOSTS` add names, comma-separated; a bare `*` does
not switch the check off. The router also answers 403 to a cross-site POST
and 400 to a POST body that is not valid JSON or that names a remote media
URL.

**beast-artifact's environment-only knobs:** `OPENBEAST_ARTIFACT_LOCK_TIMEOUT`
(10 s; how long a publish waits for a page's lock),
`OPENBEAST_ARTIFACT_ALLOWED_HOSTS` (extra `Host` values for the DNS-rebinding
guard), and three for the search index
([BEAST_ARTIFACT.md § Search](BEAST_ARTIFACT.md#search)):
`OPENBEAST_ARTIFACT_INDEX=off` (no index: listings walk the store and search
matches titles only), `OPENBEAST_ARTIFACT_INDEX_RECONCILE_S` (5; how often a
process re-checks the store for changes made behind the index) and
`OPENBEAST_ARTIFACT_FTS=off` (search by substring scan even when SQLite has
FTS5). Everything a spawned session inherits from beast-chat includes
`OPENBEAST_SESSION_ID`, which `artifact.sh publish` and `publish_artifact`
stamp on the page as its source session.

### DGX Spark settings (`scripts/backends/`, not `openbeast.conf`)

The Sparks read two other files, both parsed and never sourced
([`DGX_SPARK_PLAN.md`](DGX_SPARK_PLAN.md) §5, §6, §14):

- **`scripts/backends/spark.env`** (from `spark.env.example`) — host and
  network settings only: image tags + digests, `TENSORFOLD_REF`, the
  ConnectX interface/HCA, `SPARK_HEAD_IP` / `SPARK_NODE_IP`, rendezvous and
  serve ports, `SPARK_SERVE_HOST`, the API key file. New with model
  onboarding: `MODELS_DIR` (where `model-fetch.sh` puts verified
  checkpoints, default `~/openbeast-models`), `HF_TOKEN_FILE` (a 0600 file
  with a Hub token for gated repos; never argv), `SPARK_PROFILE` (default for
  `--profile`). The model keys it used to carry (`MODEL`,
  `SERVED_MODEL_NAME`, `MAX_MODEL_LEN`, parsers, `VLLM_EXTRA_ARGS`,
  `TENSORFOLD_CKPT` …) are ignored with a warning.
- **`scripts/backends/models/<name>.env`** — one per model: `BACKEND`,
  `SOURCE`, `REVISION` (full commit SHA), `SERVED_MODEL_NAME`,
  `TENSOR_PARALLEL_SIZE`, `MAX_MODEL_LEN`, `DTYPE`, `QUANTIZATION`,
  `TOOL_CALL_PARSER`, `REASONING_PARSER`, `CHAT_TEMPLATE`,
  `TRUST_REMOTE_CODE` (+ `TRUST_REMOTE_CODE_ACK` = `REVISION`),
  `GPU_MEMORY_UTILIZATION`, `MAX_NUM_SEQS`, `SPECULATIVE_CONFIG`,
  `TENSORFOLD_PARALLEL`, `DRAFTER_SOURCE` / `DRAFTER_REVISION`, `EXTRA_ARGS`
  (allow-listed flags; others need `EXTRA_ARGS_ACK` = `REVISION`),
  `FETCH_INCLUDE` / `FETCH_EXCLUDE`. Each is documented in
  `models/TEMPLATE.env`; an unknown key is an error.

Environment the model tools read (never argv): `HF_ENDPOINT` (a Hub mirror),
`HF_TOKEN` / `HF_TOKEN_FILE`, `OFFLINE` / `OPENBEAST_OFFLINE` /
`HF_HUB_OFFLINE` (refuse the network), `MODELS_DIR`,
`OPENBEAST_PROFILES_DIR` (another profiles directory).

## VRAM estimates (RTX 5090 — 32GB)

**The rule (Max, 2026-12-06):** an LLM serve or run on the 5090 never goes past
30 of 32 GB (30,000 MiB on the card, desktop included). The "2 GB rule" in the
older tables below is the earlier form of the same margin. beast-diffusion jobs
are exempt (2026-12-15).

### Shipped profiles (measured)

| Profile | Engine | Context | Measured peak | Source |
|---------|--------|---------|---------------|--------|
| **Qwen4-35B-A3B abliterated, OrcaRouter Mix-33G** (the 5090 default since 2026-12-14; `serve-qwen4-35b-a3b-abl-mix33g.sh`) | llama.cpp, `-ub 128`, `-np 1` | 262,144 | **29,616 MiB** live through the stack with a 256K prompt (384 MiB under the limit); the same launch measured 29,604 MiB alone, and `-ub 256` 29,784 MiB | `docs/reports/DECISIONS-2026-12-14.md`; the serve script's header |
| **Inkling 2 Mini, SC117 abliterated** (rollback and speed profile; `engine.sh use basalt --profile inkling2-mini-sc117`) | Basalt v0.7.3 | 262,144 | **24,815 MiB** with a 243,237-token prompt, desktop included (v0.5.7: 25,350); v0.7.3 loads at 19,856 MiB and grows its KV pool with the conversation | `docs/reports/BASALT_V073_SPEED-2026-12-15.md` |
| **Qwen3.8 27B Uncensored MTP Q5_K_M** (the fallback for an unset conf; `serve-qwen38-27b-uncensored-mtp-q5.sh`) | llama.cpp | 262,144 (native) | **4.76 GB free** on the card | the serve script's header; `docs/MODELS.md` |

The Qwen4 default's margin holds only with nothing else on the card. Do not
raise `-c`, `-ub`, the draft length or the slot count without re-measuring.

### Historical measurements (May to July 2026 models)

The sections below are dated measurements of models that are no longer a
default; they stay for sizing those serve scripts. All use Q4_0 KV cache
quantization (the default then).

**Important:** llama.cpp allocates KV cache for all layers, not just the attention layers
in the hybrid DeltaNet architecture. Theoretical savings from the hybrid design do not
apply to current llama.cpp KV allocation. All numbers below are based on real-world
measurements.

### Qwen3.6-27B — 64 layers, real-world KV cost: ~18 KB/token

**Q4_K_M (~16GB weights)** (historical measurement — not a shipped config)

| Context | Model | KV Cache | **Total** | Headroom |
|---------|-------|----------|-----------|----------|
| 64K     | 16 GB | 1.1 GB   | **17.1 GB** | 14.9 GB |
| 262K    | 16 GB | 4.5 GB   | **20.5 GB** | 11.5 GB |
| **512K** (default) | 16 GB | 9.0 GB | **25.0 GB** | 7.0 GB |
| 768K    | 16 GB | 13.5 GB  | **29.5 GB** | OOM    |

**Q5_K_XL (~19GB weights) — higher fidelity, tighter fit**

Re-measured 2026-05-05: actual KV cost runs denser than the original 18 KB/token
estimate. The 416K default landed tight against the 2GB rule and was crashing
under sustained OS+KV pressure, so the operational default was dropped to **350K**
on 2026-05-22. v3.5 benchmark accuracy (97.85%) was measured at 416K and stands.

| Context | **Total Used** | Headroom (32GB card) | Status |
|---------|----------------|----------------------|--------|
| **350K** (default, 2026-05-22) | **~29,500 MiB** (est.) | **~3,200 MiB** (est.) | **current default — comfortable headroom, removes crash mode** |
| 408K    | ~30,560 MiB    | ~2,200 MiB           | comparable to other models' margin |
| 416K (prior default, benchmarked at) | **30,711 MiB** | **2,057 MiB** | measured — 9 MiB above 2GB rule (tight); crashes observed under sustained load |

### Gemma 4 31B-it — measured KV cost (non-linear, grows with context)

Different model family from Qwen (no DeltaNet, uses sliding-window attention).
Per-token KV starts close to Qwen 27B but rises with context length —
20 KB/token from 128K→200K, then 25 KB/token from 200K→250K. Measured 2026-05-05.

**Q5_K_XL (~20.4GB weights)**

| Context | **Total Used** | Headroom (32GB card) | Status |
|---------|----------------|----------------------|--------|
| 128K    | **28,680 MiB** | 4,088 MiB            | safe   |
| **192K** (default, 2026-05-08) | **~29,800 MiB** | **~2,800 MiB** | **current default — comfortable headroom under sustained KV pressure** |
| 200K    | **30,155 MiB** | 2,613 MiB            | safe at idle, tight under load |
| 220K    | **30,688 MiB** | 2,080 MiB            | meets 2GB rule on paper; crashed mid-eval 2026-05-08 |
| 250K    | **31,439 MiB** | 1,329 MiB            | below 2GB rule — OOM risk on OS spikes |

**Why default dropped from 220K to 192K (2026-05-08):** During the v3.5 eval
sweep, llama-server died between tasks 10–11 at the 220K default. Headroom
on paper was 2,080 MiB but sustained KV pressure (back-to-back 6-variant
const-time-compare tasks at 4-bit KV quant) appeared to exhaust the
allocator. Dropping to 192K (~13% reduction) cleared the crash; the same
task that took 164s and failed at 220K passed in 70.7s at 192K. Largest
observed eval prompt is ~47K, so 192K is plenty for sequential workloads.
Earlier KV-growth observation still holds: cost per token rises non-linearly
beyond 200K — same cliff that caused Qwen Q5_K_XL OOMs at 512K.

### Qwen3.6-35B-A3B — 40 layers, real-world KV cost: ~6.3 KB/token

| Context | Model | KV Cache | **Total** | Headroom |
|---------|-------|----------|-----------|----------|
| 64K     | 20 GB | 0.4 GB   | **20.4 GB** | 11.6 GB |
| 262K    | 20 GB | 1.6 GB   | **21.6 GB** | 10.4 GB |
| **512K** (default) | 20 GB | 3.1 GB + extra compute | **27.8 GB** (measured) | 4.3 GB |
| 768K    | 20 GB | 4.7 GB   | not measured | — |
| 1M      | 20 GB | 6.3 GB   | not measured | — |

The 64K and 262K totals are the 2026-04-27 per-component arithmetic (weights +
KV), which leaves out the compute and scratch buffers. Only the 512K row was
re-measured, and it came out well above that arithmetic: 768K and 1M would land
above 512K's 27.8 GB, not below it, so they are not shipped (see the note).

> **Note (2026-05-05 re-measurement):** at 512K total VRAM is **27,807 MiB / 4,271 MiB
> headroom** — substantially higher than the 2026-04-27 figure (23.1 GB) due to
> compute/scratch overhead at full context that wasn't captured in the original
> per-component breakdown. The MoE 35B-A3B Uncensored variant measured the same
> day at the same 512K setting reported 27,139 MiB / 4,939 MiB. The 64K-262K rows
> above haven't been re-measured and may also drift; treat them as ceilings.
> The "1M context safe" claim from the original note is no longer accurate at
> default slot counts — would need to drop slots to fit.

### Qwen3.6 **MTP** variants (Multi-Token Prediction, scaffolded 2026-05-22)

Models: `unsloth/Qwen3.6-27B-MTP-GGUF` and `unsloth/Qwen3.6-35B-A3B-MTP-GGUF`.
MTP draft heads are baked into the same GGUF — no sidecar file. Launched
with `--spec-type draft-mtp` plus per-model tuned draft parameters
(benchmarked empirically 2026-07-07 on greedy 640-token code/reasoning
generations; speculative decoding is lossless — the target model verifies
every draft token, so these knobs affect speed only):

| Model | Tuned config | tok/s | Baseline (no spec) | Speedup | Accept |
|-------|--------------|------:|-------------------:|--------:|-------:|
| 27B MTP Q5_K_XL | `n-max 8, p-min 0.0` | 184 | 66.8 | **2.75×** | 55% |
| 35B-A3B MTP Q4_K_M | `n-max 4, p-min 0.0` | 379 | 259 | **1.46×** | 65% |
| Qwopus 27B v2 MTP | `n-max 4, p-min 0.0` | 147 | 68.5 | **2.14×** | 62% |

Tuning findings: probability-gating drafts (`p-min` 0.5–0.9) always measured
slower than drafting unconditionally — MTP heads are nearly free to run, so
rejected drafts cost little. Dense models reward deep drafts (27B optimum
n8); the fast-decoding MoE inverts at n8+ (below baseline — verification
batches cost more than they save). The Qwopus SFT fine-tune has lower draft
acceptance than base Qwen (its output distribution shifted relative to the
MTP heads), so its optimum stays at n4.

**Upstream constraints (llama.cpp as of 2026-05-22, see commit log around
`#22673` and follow-ups through `#23461`):**
- `-np > 1` is not supported with MTP — serve scripts pin `-np 1`. Concurrent
  requests serialize.
- `--mmproj` with MTP was an upstream limit in 2026-05. It was disproven for
  Qwen3.8 on 2026-08-14 (`serve-qwen38-27b-vision-mtp-q5.sh` ships; see
  `docs/MODELS.md`) and is untested on the Qwen3.6-era MTP builds.

**VRAM (measured 2026-07-07 via `scripts/measure-vram.sh`):** both GGUFs are
~0.7–1.4 GB heavier than the non-MTP builds because the MTP head tensors are
loaded into VRAM alongside the main weights, and the MTP draft path allocates
additional scratch buffers. KV is allocated up-front at load, so these peaks
are reachable without sending traffic. Totals include ~1.3 GB of desktop
baseline on the shared card.

Measurements below are at each model's tuned draft config (draft buffers
scale with `n-max`: the 27B's n8 costs ~600 MiB more than n4):

| Variant | Max context (default) | Measured | Notes |
|---------|----------------------|----------|-------|
| 27B MTP Q5_K_XL | **288K** (-c 294912) | 30,063 MiB / 2,544 MiB headroom | At the tuned n-max 8. 320K went TIGHT at n8 (30,959 MiB / 1,648 MiB) — 32K of context traded for the 2.75× decode speed. ~28 KB/token KV. |
| 35B-A3B MTP Q4_K_M | **512K** (-c 524288) | 29,449 MiB / 3,158 MiB headroom | Matches the non-MTP MoE ceiling; light ~12 KB/token KV absorbs the MTP heads. 384K = 27,833 MiB / 4,774 MiB. |
| Qwopus 27B v2 MTP Q5_K_M | **336K** (-c 344064) | 30,027 MiB / 2,580 MiB headroom | 352K = 30,475 MiB / 2,132 MiB — passes the 2 GB rule on paper but matches the uncensored 27B's sustained-load crash zone, so backed off one notch. ~27 KB/token KV. |

### Qwopus3.6-27B-v2 (Jackrong SFT, added 2026-05-22)

Models: `Jackrong/Qwopus3.6-27B-v2-GGUF` (non-MTP) and
`Jackrong/Qwopus3.6-27B-v2-MTP-GGUF` (MTP). Both are SFT fine-tunes of
Qwen3.6-27B trained on Trace Inversion datasets distilled from Claude
Opus 4.6/4.7 reasoning traces — reasoning-quality oriented rather than a
speed or uncensored play.

Architecturally identical to Qwen3.6-27B (64 layers, dense) — non-MTP at
Q5_K_M is 19.2 GB on disk vs 19 GB for our unsloth UD-Q5_K_XL.

**VRAM (measured 2026-07-07):** non-MTP runs **416K** (-c 425984) at
29,980 MiB / 2,627 MiB headroom (350K = 28,460 MiB / 4,147 MiB; 440K would
land right at the 2 GB rule). ~23 KB/token KV. The MTP build's numbers are
in the MTP table above.

**Context caveat:** Jackrong's README cites "32K/128K native context."
The YaRN extension that ships in the unsloth Qwen3.6 GGUFs (extending
the 262K native to ~1M) may or may not be intact in this conversion. The
serve scripts ship at the VRAM ceilings above (416K non-MTP / 336K MTP),
but if outputs degrade past ~128K under real use, back off the context.
Validate by running the same long-context probe against both Qwopus and
the unsloth Qwen3.6-27B build.

### Fable-Fusion 711 (DavidAU, added + MEASURED 2026-07-17)

Model: [`DavidAU/Qwen3.6-27B-Fable-Fusion-711-Uncensored-Heretic-NM-DAU-NEO-MAX-MTP-GGUF`](https://huggingface.co/DavidAU/Qwen3.6-27B-Fable-Fusion-711-Uncensored-Heretic-NM-DAU-NEO-MAX-MTP-GGUF).
Qwen3.6-27B dense (arch qwen35, 64 layers), reasoning ON by default. DavidAU
"NEO" imatrix quants keep the output tensor at full 16-bit precision (claimed
+2–4% accuracy vs plain GGUF); "Heretic" is the uncensoring pass. Native
context **262144** (n_ctx_train); DavidAU documents YaRN (rope_theta 1e7,
factor 4.0, mrope_section [11,11,10]) to extend toward ~1M — we ship the native
ceiling to avoid long-context quality loss.

**Measured on the 5090** (2026-07-17, q4_0 KV, greedy temp 0 / seed 42; VRAM =
total GPU used at the shipped context, card total 32,607 MiB):

| Variant | Weights (disk) | Context (shipped) | Slots | VRAM used / free | Decode tok/s | MTP n-max / acceptance |
|---|---|---|---|---|---|---|
| Q5_K_M | 20.73 GB | 262144 (native) | 6 | 28,253 / 4,354 MiB | 66.2 | — |
| Q5_K_M MTP | 21.18 GB | 262144 (native) | 1 | 29,885 / 2,722 MiB | 108.3 | **n2** / 0.65 (len 2.30) |
| Q6_K | 23.58 GB | 245760 | 4 | 30,144 / 2,463 MiB | 56.7 | — |
| Q6_K MTP | 24.03 GB | 180224 | 1 | 30,116 / 2,491 MiB | 102.6 | **n2** / 0.67 (len 2.33) |

**Context ceilings:** Q5 (both) hold the full native 262144 comfortably. Q6_K
loads at 262144 too, but at only 2,096 MiB free (the sustained-load crash zone
— see the Qwopus note above), so it ships one notch down at 245760 (2,463 free).
Q6_K MTP is the tightest — weights + draft buffers — measured breaching the 2 GB
rule at every step down to 196608 (2,025 free), so it ships at 180224 (2,491
free). Push any of these with `OPENBEAST_CONTEXT=` if you accept a thinner margin.

**MTP draft depth (measured, `scripts/profile-fable-fusion-mtp.sh`):** both MTP
builds peak at **`--spec-draft-n-max 2`**, unlike our unsloth 27B MTP (n8) or
NVFP4 27B (n4) — DavidAU's draft head accepts shallow drafts (0.65–0.67 at n2)
but deep drafts poorly (~0.19 at n10), so the peak is shallow. Full Q5 sweep:
n1 96 / **n2 108** / n4 98 / n6 83 / n8 76 / n10 69 tok/s; Q6: n1 87 / **n2 97** /
n4 96 / n6 85 / n8 72 / n10 67. MTP is a 1.6–1.8× lossless speedup vs the
matching non-MTP quant. **Re-profile per model — never copy n across builds.**

**DavidAU's MTP requirements:** temperature ≤ 1.0 and repetition_penalty = 1.0,
else acceptance and speed degrade; if best acceptance stays below ~50%, use the
non-MTP quant. Recommended samplers (client-side): thinking `temp 1.0 / top_p
0.95 / top_k 20 / min_p 0.0`, coding `temp 0.6`, non-thinking `temp 0.7 / top_p
0.80 / presence 1.5`. Not yet on the eval leaderboard.

### Heretic v2 (llmfan46, added + MEASURED 2026-07-17)

Model: [`llmfan46/Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved-GGUF`](https://huggingface.co/llmfan46/Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved-GGUF).
Qwen3.6-27B (arch qwen35, 64 layers, hybrid Gated DeltaNet + Attention),
reasoning ON. Uncensored via Heretic v1.3.0 + Magnitude-Preserving Orthogonal
Ablation (MPOA): 94% fewer refusals (6/100 vs 92/100). Native context 262144;
YaRN to ~1M. One MTP variant ships (Q5_K_M). The Q6_K twin was measured here
and then pruned on 2026-08-20 (`docs/MODELS.md`): no serve script, registry
pin or catalog row remains. Its numbers are kept below as a record.

**NATIVE MTP PRESERVED** — all 15 original Qwen3.6 MTP heads kept intact (KL
0.0021 from base, not retrained). **Measured on the 5090** (2026-07-17, q4_0 KV,
greedy temp 0 / seed 42; card total 32,607 MiB):

| Variant | Weights (disk) | Context (shipped) | Slots | VRAM used / free | Decode tok/s | MTP n-max / acceptance |
|---|---|---|---|---|---|---|
| Q5_K_M MTP | 19.75 GB | 262144 (native) | 1 | 29,633 / 2,974 MiB | 135.8 | **n8** / 0.39 (len 4.13) |
| Q6_K MTP (pruned 2026-08-20) | 22.80 GB | 212992 | 1 | 30,360 / 2,247 MiB | 139.3 | **n4** / 0.60 (len 3.41) |

**The fastest Qwen3.6-era community MTP builds** (136–139 tok/s vs the NEO models' 103–108).
The native-preserved heads accept drafts much better at depth than DavidAU's
modified NEO head — e.g. Q6 accepts 0.60 at n4 vs the NEO Q6's 0.44. This
**confirmed the native-MTP hypothesis**: the optimum sits deep (base unsloth 27B
MTP peaked n8), not shallow like the NEO builds (n2).

**MTP draft depth (measured, `scripts/profile-heretic-v2-mtp.sh`):** the optimum
differs by quant. Q5 is a flat plateau — n1 109 / n2 134 / n4 135 / n6 120 /
**n8 138** / n10 133 tok/s (n2–n8 within run noise; n8 the top, shipped since Q5
has VRAM to spare). Q6 is a sharp peak — n1 99 / n2 128 / **n4 140** / n6 128 /
n8 124 / n10 119. Re-profile per model.

**Context ceilings:** Q5 (19.75 GB, the lightest MTP build) holds full native
262144 with 2,974 free. Q6 shipped at 212992 — the ladder above breached the
2 GB rule (229376 = 1,781 free, 245760 = 1,315, 262144 = 847). Both beat the NEO
Q6 MTP's 176K ceiling (lighter quants). MTP rules: temperature ≤ 1.0,
repetition_penalty = 1.0; <50% acceptance → non-MTP quant. Samplers as for the
other Qwen3.6 tunes. Not on the eval leaderboard.

## 1. System packages

```bash
sudo pacman -S cuda cmake
```

- `cuda` (13.2.0) — installed to `/opt/cuda/`
- `cmake` (4.3.1)
- `gcc`/`g++` were already present
- NVIDIA driver (`nvidia-utils 595.58.03`) was already present

Note: the omarchy mirror choked on the cuda `.sig` file. Worked after retrying
or pulling from a different mirror.

## 2. Build llama.cpp with CUDA

```bash
git clone https://github.com/ggml-org/llama.cpp.git
cd llama.cpp
export PATH=/opt/cuda/bin:$PATH
cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=120
cmake --build build --config Release -j$(nproc)
```

- `DCMAKE_CUDA_ARCHITECTURES=120` targets RTX 5090 (Blackwell, SM 120)
- Binaries land in `llama.cpp/build/bin/` (`llama-cli`, `llama-server`, etc.)

## 3. Download models

Weights go into the OpenBeast weights directory: `../weights` (a sibling of
the checkout) on a fresh clone, or `weights/` inside the repo if that folder
exists. It is relocatable — set `$OPENBEAST_WEIGHTS_DIR` or
`WEIGHTS_DIR=` in `openbeast.conf` to point at an NVMe/USB/NAS path instead.
See [INSTALL.md § Where weights live](INSTALL.md#where-weights-live).
`scripts/fetch-weight.sh` (the commands below) writes into the resolved
weights directory and verifies size and sha256 against
`scripts/weights.registry`. Both it and `scripts/verify-weights.sh` work on
macOS as well as Linux (sizes and hashes through `scripts/lib/filesum.sh`:
BSD `stat` and `shasum -a 256` where GNU `stat -c` and `sha256sum` are
missing). Offline, it prints the sideload steps: `scripts/weights-download.sh
https://huggingface.co/ORG/REPO --include <file>` on a connected machine, copy
the file in, then `./scripts/verify-weights.sh --file <file>`. For a model
outside the registry, see [WEIGHTS_DOWNLOAD.md](WEIGHTS_DOWNLOAD.md).

Two download paths, both verified:

- **A weight in the registry** (every shipped serve script's): `scripts/fetch-weight.sh <file>`.
  It downloads through the `hf` CLI. Install that CLI in its own environment,
  never into the system Python (`--break-system-packages` bypasses PEP 668 and
  can break distro-managed packages):

  ```bash
  pipx install huggingface-hub
  # or a venv of its own:
  python3 -m venv ~/.venvs/hf && ~/.venvs/hf/bin/pip install huggingface-hub
  export PATH="$HOME/.venvs/hf/bin:$PATH"
  ```

- **Any Hugging Face URL** (a model outside the registry): `scripts/weights-download.sh
  https://huggingface.co/ORG/REPO [DEST]`. Standard library only, no `hf` CLI,
  every file checked against the Hub's hash ([WEIGHTS_DOWNLOAD.md](WEIGHTS_DOWNLOAD.md)).

The current defaults:

```bash
./scripts/fetch-weight.sh Qwen4-35B-A3B-abliterated-Mix-33G.gguf   # RTX 5090 default, 33.1 GB
./scripts/fetch-weight.sh Qwen3.8-27B-Uncensored-Q5_K_M.gguf       # the unset-conf fallback (bootstrap fetches this one)
```

The sections below are the older Qwen3.6 / Gemma weights.

### Qwen3.6-27B (hybrid DeltaNet + attention)

```bash
./scripts/fetch-weight.sh Qwen3.6-27B-UD-Q5_K_XL.gguf
```

- Source: https://huggingface.co/unsloth/Qwen3.6-27B-GGUF
- **Hybrid architecture:** 48 DeltaNet layers + 16 gated attention layers (64 total)
- Native max: 262K, extended via YaRN to ~1M
- Real-world KV cost: **~18 KB/token** (llama.cpp allocates KV for all 64 layers)
- **Q5_K_XL** (~19GB): default **350K** context, ~29.5GB total — higher weight fidelity (reduced from 416K on 2026-05-22 after crashes; v3.5 benchmark numbers were measured at 416K)

### Gemma 4 31B-it (Q5_K_XL — 20.4GB)

```bash
./scripts/fetch-weight.sh gemma-4-31B-it-UD-Q5_K_XL.gguf
```

- Source: https://huggingface.co/unsloth/gemma-4-31B-it-GGUF
- Different family from Qwen — uses sliding-window attention
- KV cost measured 2026-05-05 (non-linear, 20→25 KB/token — see the Gemma
  VRAM table above); default **192K** context (`-c 196608`, set 2026-05-08
  after a sustained-load crash at 220K)

### Qwen3.6-35B-A3B (MoE + hybrid DeltaNet, Q4_K_M — 22GB)

```bash
./scripts/fetch-weight.sh Qwen3.6-35B-A3B-UD-Q4_K_M.gguf
```

- Source: https://huggingface.co/unsloth/Qwen3.6-35B-A3B-GGUF
- **Hybrid architecture:** 30 DeltaNet layers + 10 gated attention layers (40 total)
- **MoE:** 256 experts, 9 active per token (8 routed + 1 shared). 35B total, 3B active — fast inference.
- Native max: 262K, extended via YaRN to ~1M
- Real-world KV cost: **~6.3 KB/token** (measured 2026-04-27, much lower than the 27B)
- Default **512K** context, ~27.8 GB total — re-measured 2026-05-05 (was claimed ~23.1 GB before; compute overhead drove up the total)

## 4. Frontends

### OpenCode (terminal coding agent)

Configured via `opencode.json`. Connects to the llama.cpp server on port 8080.
MCP tools (bash, read/write files, grep) are available via stdio transport —
OpenCode launches the MCP server automatically.

Run `opencode` from the OpenBeast checkout while the server is running. The
config is project-local and its MCP command is the relative path
`agents/mcp_server.py`; nothing on the rig writes a global OpenCode config. To
use it from other projects, copy the `provider` and `mcp` blocks into
`~/.config/opencode/opencode.json` and change the MCP command to the absolute
path of `agents/mcp_server.py`.

**Where sessions live, and clearing them.** opencode stores sessions in one
SQLite database under the XDG base directories on *every* OS: there is no
macOS `~/Library` case, so the rig (Omarchy/Linux) and a Mac client both use
`${XDG_DATA_HOME:-~/.local/share}/opencode/opencode.db` (`OPENCODE_DB`
overrides it; `opencode db path` prints it). Beside it: `snapshot/` (undo
snapshots), `storage/session_diff/`, `tool-output/`, `log/`; prompt history
is `${XDG_STATE_HOME:-~/.local/state}/opencode/prompt-history.jsonl`. Config
(`~/.config/opencode/`) and providers/credentials are separate.

`opencode session list` shows only the current project's top-level sessions;
`./scripts/opencode-sessions.sh` shows them all, per directory. To clear:

```bash
./scripts/opencode-sessions.sh clear                 # dry run
./scripts/opencode-sessions.sh clear --go            # every session on this device
./scripts/opencode-sessions.sh clear --go --dir ~/code/app   # one project
./scripts/opencode-sessions.sh clear --go --history  # + prompt history, diffs, snapshots
```

It refuses while any opencode is running, backs the database up first
(`VACUUM INTO`, mode 600, next to it), deletes through `opencode session
delete` (opencode's own cascade: sub-agent sessions, messages, parts, todos,
events), then reclaims the space (VACUUM + a truncating WAL checkpoint). It
works the same from the rig and from a Mac client checkout (Bash 3.2-safe).
**opencode 1.x only:** opencode 2.x removed `opencode db`, so on 2.x the
script refuses with an error (nothing read or changed) instead of reporting
"no sessions"; there, use `opencode session list` / `opencode session delete
<id>` per project after `opencode service stop`. `--history` is refused when
`OPENCODE_DB` has moved the database out of the data dir, because snapshots
and tool output do not move with it.

### Open WebUI (browser chat interface)

Configured via `docker-compose.yml`. Runs as a Docker container on port 3000.
Connects to the llama.cpp server on port 8080 via `localhost`.

Tools are exposed via the **identity tool server** (`agents/openapi_tools.py`)
on port 3001, which serves the 19 MCP tools plus the WebUI-only `weather` as OpenAPI endpoints that Open WebUI
consumes natively (Open WebUI's native MCP Streamable HTTP support has a known
bug, which is why an OpenAPI surface is used at all). It replaced the generic
MCPO proxy (v1.1, 2026-07-09) because MCPO dropped the identity headers Open
WebUI forwards — our server uses them for per-user file shards, RBAC profile
keys, and an audit trail (`.run/tool-audit.jsonl`).

**Setup:** Automatic — `./start.sh` runs `configure-webui.sh` which registers the
identity tool server and sets native function calling for all detected models.
On a fresh install, the first `./start.sh` handles everything.

- Persistent conversation history (Docker named volume, survives stop/start)
- File upload and RAG
- Web search (configurable)
- Tool use via the identity tool server (bash, file I/O, edit, grep, fetch, agent management)

**Tools in a chat:** `configure-webui.sh` attaches both tool-server
connections to every model row (`meta.toolIds`), so a new conversation has
tools without a per-chat toggle; ask something that needs one ("search the
web for…"). The integrations control in the message input can switch them
off for one conversation. Native function calling + the soul-file system
prompt are also set per model by `configure-webui.sh`; if a model ever
shows up without them (e.g. a brand-new alias), re-run
`./scripts/configure-webui.sh` — it's idempotent.

**Image upload follows the served model.** A row's
`meta.capabilities.vision` (the image button in the message input) is on
only when the model can see: on a llama.cpp rig this stack runs, when the
serve script in use (`.run/serve-script`, else `SERVE_SCRIPT`) passes
`--mmproj`, e.g. `serve-qwen38-27b-vision-q5.sh`; on every other engine
(Basalt, TensorFold, vLLM, a remote server) it is off. The 5090 default, the
llama.cpp fallback and the Spark DeepSeek are all text-only, so none of them
offers image upload. The script corrects rows it wrote when the served model
changes; a value an admin set in Admin → Models stays (the last value the
script wrote is kept in `.openbeast-model-vision.json` beside `webui.db`).

### Open WebUI login & accounts

**Default: no login wall.** `WEBUI_AUTH` defaults to **`false`** — a fresh
local-only install is single-user with zero login friction, and
`configure-webui.sh` can auto-configure tools via the default admin
account. This is the right mode as long as the WebUI is only reachable on
`127.0.0.1` — so a non-loopback `BIND_HOST`, or a `:443` mount left live,
keeps login on regardless (`scripts/lib/conf.sh` warns) unless
`ALLOW_OPEN_WEBUI=true` says otherwise. A browser on the box is the other
way in: Open WebUI's upstream CORS default is every origin, with
credentials, so the stack pins `CORS_ALLOW_ORIGIN` to the WebUI's own
origins (see `WEBUI_ORIGINS`) and another site's script can no longer sign
in to an auth-off WebUI and read the admin token. DNS rebinding needs no
CORS (the rebound page is same-origin), so while login is off the WebUI
also answers only loopback `Host` names, this machine's name, `*.ts.net`
and the hosts of the CORS list (the `BIND_HOST` address(es), the tailnet
name, `WEBUI_ORIGINS`) — the shared `agents/hostpolicy.py` list, enforced
inside the container by `scripts/webui/sitecustomize.py` — and a rebound
page's request is a 400. That holds with `ALLOW_OPEN_WEBUI=true` too: it lets
the network in, not any page the operator opens. Only login on, or
`WEBUI_ORIGINS='*'`, turns the `Host` check off. The hook fails open on
purpose (a broken hook must not brick the chat UI on an image bump), so the
running container is asked instead: `doctor.sh` sends it `Host:
rebind.invalid` and FAILs unless the answer is 400, the `start.sh` banner
warns on the same probe, and `update.sh --images` runs it on the new image
right after the recreate and rolls the open-webui pin back to the previous
digest if the guard is gone. A name the CORS list does
not know (an address reached through `BIND_HOST=0.0.0.0` on a Mac, which has
no `hostname -I`) goes in `WEBUI_ORIGINS`. The tailnet name in the CORS list comes from
`tailscale status`, else the live `serve` mount, else the last name seen
(`.run/webui-tailnet-name`), so a start that races `tailscaled` at boot
keeps the tailnet origin.
The `:443` check races `tailscaled` at boot in the same way. When
`tailscale` gives no answer, the last real answer stands
(`.run/webui-on-443`). A single "no mount" answer right after the last one
said "mounted" is not believed either, because a daemon still coming up can
answer before it re-applies the persisted mount. A second probe 2 s later
(`OB_WEBUI_443_RECHECK_S`) must agree before that "no" is cached and login
may turn off.

**Auth turns on with remote access.** `scripts/setup-tailscale.sh` flips
`WEBUI_AUTH=true` automatically when the WebUI becomes reachable from your
whole tailnet — that's when a per-user login boundary (and the RBAC tiers
in `docs/RBAC_PLAN.md`) starts to matter. It persists `WEBUI_AUTH=true`
*before* publishing the WebUI, and only publishes `:443` once the running
WebUI actually enforces logins — if the stack was already up with auth off
it tells you to restart and re-run instead. If the WebUI is not answering
yet, it asks docker: a booting container is waited for, and an
`open-webui` container created with auth off (or one docker can't be asked
about) keeps `:443` closed until you restart and re-run.

**The built-in admin account.** With auth off, Open WebUI signs every
visitor in as `admin@localhost` and creates that account as **admin** with
its hardcoded password `admin` — so any install that started once with the
default already has it, and new signups land as `pending` (the "first signup
becomes admin" rule only holds for a database with no users at all). Left
alone, that is a known admin password on the tailnet. So whenever the
running WebUI enforces auth, `configure-webui.sh` (every start, and
`setup-tailscale.sh` before it publishes) signs in with the default; if that
works it rotates the password to a random one and saves it in the 0600
`openbeast.conf` as `WEBUI_ADMIN_EMAIL=admin@localhost` /
`WEBUI_ADMIN_PASSWORD` — or as `WEBUI_DEFAULT_ADMIN_PASSWORD` when the conf
already names a different admin, whose password it never touches. If the
rotation fails it prints a `SECURITY WARNING` and `setup-tailscale.sh` does
not publish the WebUI. Put the admin account you use in `openbeast.conf`
(`WEBUI_ADMIN_EMAIL` / `WEBUI_ADMIN_PASSWORD`) so `configure-webui.sh` can
keep re-applying tool config on restarts. You log in once per
device/browser; a session token persists after that. If you change the
password in the UI (Settings → Account), update `openbeast.conf` to match.

**Turning auth back off.** Set `WEBUI_AUTH=false` in `openbeast.conf` (or
`OPENBEAST_WEBUI_AUTH=false` in the environment) before `./start.sh`.
Trade-off on a tailnet-exposed install: anyone holding any device on your
tailnet — including a lost phone — gets the full admin UI. Layered defense
says leave it on there; the cost is one login per device. With it off,
`setup-tailscale.sh` refuses to publish the WebUI unless you pass
`--i-accept-open-webui`, which it records as `ALLOW_OPEN_WEBUI=true` so later
runs keep publishing and `doctor` reports the open `:443` as a warning, not a
failure. While a `:443` mount is still live, `WEBUI_AUTH=false` alone is
ignored (login stays on) — unmount it first (`sudo tailscale serve
--https=443 off`) or set `ALLOW_OPEN_WEBUI=true`. Auth-off WebUI signs in with upstream's built-in
`admin@localhost` / `admin`, so if that password was rotated, set it back
to `admin` (Settings → Account) before turning auth off, or the auth-off
UI cannot sign in.

**Accounts and history — it's real multi-user, not one shared login:**
- Every account has its **own separate chat history**, settings, and
  prompts, stored server-side in the Docker volume.
- **Same account on many devices = same history everywhere** — start a chat
  on the desktop, continue it on your phone. That's the normal
  single-owner setup: one account, all your devices.
- **More people = more accounts**, each with private history. Create them
  in Admin Panel → Users, or let people self-register at the login screen
  (signup is enabled by default; new signups land as role `pending` until
  you approve them in the admin panel — nobody gets in without your nod).
- Roles: `admin` (settings, models, users) vs `user` (chat only) vs
  `pending` (no access yet). Guests get `user`, not `admin`.

### System prompt (soul file)

The system prompt is split into two files:

- **`system-prompt.md`** — The "soul file." Persona, communication style, and
  operating principles. Shared across all frontends. Contains no tool references
  so it works cleanly with any frontend's own tool system.
- **`system-prompt-tools.md`** — Tool-use guidance for our MCP tools (`edit_file`,
  `web_search`, `start_agent`, etc.). Only appended for frontends that use our
  MCP tools directly.

**How it propagates to each frontend:**

| Frontend | Soul | Tool Guidance | Mechanism |
|----------|------|---------------|-----------|
| **Open WebUI** | `system-prompt.md` | `system-prompt-tools.md` | `configure-webui.sh` concatenates both into the model's DB entry |
| **OpenCode** | (not wired; auto-loads `AGENTS.md`) | OpenCode's own built-in schemas | Add `"instructions": ["system-prompt.md"]` to your OpenCode config for the persona |
| **agent.sh / runner.py** | `system-prompt.md` | Inline `_AGENT_INSTRUCTIONS` | Runner builds its own prompt with soul + agent-specific guidance |
| **Interactive chat** | (not injected) | — | Pass manually with `--system-prompt-file system-prompt.md` |

The split exists because OpenCode has its own tool names (`edit` vs `edit_file`,
`view` vs `read_file`) and injects its own tool schemas. Mixing our tool
descriptions into OpenCode's prompt would create confusion and redundancy.

**To edit:** Change `system-prompt.md` (persona) or `system-prompt-tools.md`
(tool guidance) and re-run `./scripts/configure-webui.sh` (or restart the stack
with `./start.sh`). Changes take effect on the next new chat.

### Tool surfaces: MCP server + identity tool server

Two surfaces expose the same 19 tools, in seven groups (the identity tool server adds a twentieth, the WebUI-only `weather`, which needs the caller's identity):

- **Code & files** (5): `read_file`, `write_file`, `edit_file`, `list_files`, `grep`
- **Shell + web** (3): `bash`, `fetch`, `web_search`
- **Long-running agent management** (5): `start_agent`, `check_agent`, `tail_agent`, `list_agents`, `stop_agent`
- **Skills** (2): `skill`, `start_skill_agent`
- **Artifacts** (2): `publish_artifact`, `list_artifacts` — opt-in (`BEAST_ARTIFACT=true`), and on these two surfaces only; see [`docs/BEAST_ARTIFACT.md`](BEAST_ARTIFACT.md)
- **Language reference** (1): `language_reference` — beast-lang's pull surface: what the *installed* toolchain confirmed about a language (the pack, the cards for a compile error, or one topic); never improvises, and on these two surfaces only; see [`docs/BEAST_LANG_PLAN.md`](BEAST_LANG_PLAN.md)
- **Platform docs** (1): `platform_docs` — beast-docs: Apple and Android developer docs, and the docs of the stack's own tools (OpenCode, llama.cpp, vLLM, ComfyUI, MCP, Docker, …), mirrored offline, each answer stamped with its URL and fetch date; admin-only on the identity tool server; see [`docs/BEAST_DOCS.md`](BEAST_DOCS.md)

All of them are custom OpenBeast code — full inventory, provenance, hardening
notes, and RBAC visibility in [`docs/TOOLS.md`](TOOLS.md).

Surfaces:

- **MCP server** (`agents/mcp_server.py`) — stdio MCP, used by OpenCode
  (launched automatically via `opencode.json`) and any MCP-compatible client.
- **Identity tool server** (`agents/openapi_tools.py`) — used by Open WebUI
  (`http://localhost:3001`, started by `./start.sh`). Serves the tools as
  OpenAPI endpoints (works around Open WebUI's broken native MCP Streamable
  HTTP support), reads the `X-OpenWebUI-User-Id`/`-Chat-Id` headers WebUI
  forwards, shards each user's files into `$OPENBEAST_FILES_DIR/users/<id>/`,
  enforces the RBAC profile keys, and writes the audit trail. It imports the
  same 19 tool functions from the MCP server, so the two surfaces can't drift.

#### Long-running agents via MCP

The MCP server can spawn autonomous background agents that iterate independently
using `runner.py`. The model in a chat session can dispatch complex tasks to an
agent, continue the conversation, and check back for results later.

- **`start_agent(task, workdir, max_iter, context, base_url, detach)`** — spawn a
  background agent with optional context briefing, returns an agent ID
  immediately (non-blocking). `base_url` (opt-in, advanced) points the agent's
  inference at a worker box while it executes locally — defaults to the
  configured `AGENT_INFERENCE_URL`, else the local server
- **`check_agent(agent_id)`** — returns status, iteration count, recent tool calls,
  last model reasoning, and the final summary if complete
- **`tail_agent(agent_id, lines)`** — raw JSONL log tail for detailed debugging
- **`list_agents()`** — tabular overview of all tracked agents
- **`stop_agent(agent_id)`** — graceful SIGTERM, escalates to SIGKILL after 10s

Agents are context-aware: they receive a fixed conservative token budget
(~85K, hardcoded in `agents/mcp_server.py` — **not** derived from the live
server, and not a per-slot share; see the unified-KV note under "Parallel
request handling") plus briefing context from the spawning model. Failed agents can be resumed from
their JSONL log with `./agent.sh --resume agents/logs/agent-{id}.jsonl "continue"`.

Agents run as detached processes in their own process group. The MCP server
cleans up any running non-detached agents on shutdown via `atexit`. Agent logs are written to
`agents/logs/agent-{id}.jsonl` — the same JSONL format used by `agent.sh`.

If the MCP server restarts, `check_agent` can still read status from log files
on disk (no live process control, but full history is available).

#### Skills via MCP

Skills are curated expertise packages — markdown files with frontmatter that
encode hard-won lessons for specific kinds of work (code review, security
audit, eval-task authoring, deep counsel, debugging methodology, etc.). They
exist outside the MCP system as files on disk; the MCP exposes them via two
tools:

- **`skill(name="")`** — with no name, returns the index (name + description
  for every skill, repo and global combined; cheap — pay only for the index).
  With a name, returns that skill's full SKILL.md body (frontmatter
  stripped), with fuzzy-match suggestions on a miss. Index calls re-scan the
  directories, so an edited or newly added SKILL.md shows up without
  restarting the MCP server. (Collapsed from the former `list_skills` /
  `load_skill` / `reload_skills` trio — PRODUCTION_ROADMAP §B.)
- **`start_skill_agent(skill, task, ...)`** — spawn a sub-agent with the
  skill activated as authoritative context. The runner inherits the soul
  file + agent instructions + the activated skill body + the user task.
  Returns an agent_id usable with `check_agent`.

**Discovery order:** repo `skills/` first, then `~/.local/share/local-llm-skills/`.
Repo wins on name collision. The index re-scans on every `skill()` call.

**Currently shipped (18 in-house skills, plus 9 imported and off the
always-on menu — `ls skills/*/SKILL.md`):** see `skills/README.md` for both tables.
Tier 1 (universal): codebase-onboarding, spec-extraction, git-discipline,
long-context-synthesis. Tier 2 (situational): test-driven-development,
architecture-proposal, performance-optimization, api-design. Plus
code-review, security-audit, debugging-methodology, deep-counsel,
eval-task-author, eval-variant-porter, app-control, platform-docs,
tailscale, beast-lang (for cloud models working
in this repo — `prompt_index: false` in its frontmatter keeps it out of the
local model's always-on menu in `system-prompt-tools.md`, which every
local-model WebUI turn pays for (not era-hashed since 2026-11); the `skill`
tool still serves it by name).

**Adding a skill:** create `skills/<name>/SKILL.md` with required frontmatter
(`name`, `description`); the next `skill()` call picks it up (the index
re-scans disk). Test via `bash tests/test_scripts.sh` — the validator checks
every SKILL.md parses cleanly. See `docs/SKILLS_PLAN.md` for the full design
rationale and the deferred Phase 5 (auto-routing layer).

**Importing a skill from elsewhere:** only through `./scripts/skill-import.sh`
(`fetch` a pinned commit → read and rewrite the staged copy → `promote
--reviewed-by`), which scans it with a pinned SkillSpector, hash-pins it in
`skills/REMOTE_PROVENANCE.md`, and keeps it off the always-on menu.
`./scripts/skill-import.sh verify` is the hash check doctor runs. An agent
signs an import as an agent (`--agent-read`, `--ordered-by`); `attest` is how a
human takes the row over. Exit codes: 0 pass, 1 could not judge, 3 refused.
See `docs/EXTERNAL_SKILLS_PLAN.md`.

**AGENTS.md** (project root) is the project-wide instructions file
auto-loaded by OpenCode. It contains the task→skill mapping that nudges the
model to invoke `skill(name)` for non-trivial work.

## 5. Run

### Full stack

The llama.cpp default model, what an unset conf serves (the RTX 5090's fallback; the 5090's default is Qwen4-35B-A3B abliterated Mix-33G on llama.cpp since 2026-12-14, `serve-qwen4-35b-a3b-abl-mix33g.sh`, with SC117's abliterated Inkling 2 Mini on Basalt as its rollback and speed profile; docs/MODELS.md), is **Qwen3.8 27B Uncensored MTP Q5_K_M** (JonathanColetti
abliteration, `serve-qwen38-27b-uncensored-mtp-q5.sh`) — chosen for uncensored
behavior and measured speed. Its [v5 five-seed estimate](RESULTS.md#v5-leaderboard--best-configuration-per-model)
is 55.5/71, SCORE 79.1 (`Q38U-T2-H11`). The individual run `Q38U-T2`
scored 51/71, SCORE 72.2 (`AGENT_PROFILE=qwen38-best`, L0 39/71).
On the frozen v4 board its non-MTP twin (same
weight file) scored 97.6 % (#3). It runs 140 tok/s at the full native 262K
context and leaves 4.76 GB of VRAM free, the roomiest default we have shipped.
On the frozen **v4 capability board** (v5 is the current suite; `SCORE = 0.75·problem-solving +
0.25·language-breadth`) the dense Qwen3.6-27B Q5_K_XL leads at **98.7 %**, and
the 35B-A3B MoEs are faster per token — each is one `./start.sh <serve-script>`
away. Full board: `docs/RESULTS.md`.

**Speed falls with context depth.** The 140 tok/s figure is a short-prompt
number. Measured on the default model from the server log:

| Prompt depth | Generation tok/s | Incremental prompt eval tok/s |
|---|---:|---:|
| under 40K | 133 | 2,102 |
| 80K+ | 111 | 1,049 |
| 160K+ | 91 | 670 |
| 200K+ | 84 | 585 |

80% of logged requests (17,886 of 22,399) had prompts of 60K tokens or more,
so long agent sessions run nearer the lower rows. Compacting or starting a new
session earlier trades detail for speed.

Note the MTP trade: the default pins `-np 1` (upstream constraint — speculative
decoding does not support multiple slots), so concurrent requests serialize.
`./start.sh serve-qwen38-27b-uncensored-q5.sh` serves the same weight file with
MTP off and the 6 parallel slots restored, at half the tokens/s.

```bash
./start.sh                                      # default model + MCP tools + Open WebUI + SearXNG
./start.sh serve-qwen-27b-q5.sh                 # use a different model (dense 27B Q5, top accuracy)
./stop.sh                                       # stop everything (server, MCP, Open WebUI, SearXNG)
```

`start.sh` also takes commands as plain words: `./start.sh status` (the same
as `--status`), `stop`, `restart` (`stop.sh`, then a `-d` start), `doctor`
and `help`. Any other word that is not a serve script is refused with exit 2
and the nearest command ("did you mean: ./start.sh status"). `./stop.sh
--help` prints usage and touches nothing; an unknown option to it exits 2.
Arguments after `stop` or `doctor` are passed to that script
(`./start.sh stop --help`). `stop.sh` waits up to `OPENBEAST_STOP_WAIT`
seconds (default 30) for every llama-server it signalled to exit, then
sends SIGKILL. None of `start.sh`, `stop.sh`, `scripts/update.sh` or
`scripts/ext.sh` runs as root.

Before launching anything `start.sh` checks that its ports are free (the
model port, 3001, 3000, 8888, plus the router's and the gate's when they are
on) and that nobody else holds the GPU lease, and names the pid and command
of whatever is in the way.

**A weight that is not on disk is exit 4, not a crash.** `serve.sh` exits 4
with the path and the exact `./scripts/fetch-weight.sh <file>` command, and
`start.sh` does not apply `MODEL_ROLLBACK` at a start — rolling back would
serve a different model than the one you asked for. (Rollback still applies
when a weight vanishes under a running stack and the supervisor relaunches
unattended; the message says so.)

**Host prompt cache.** `serve.sh` passes `--cache-ram` sized to this
machine's RAM (`PROMPT_CACHE_RAM_MB` above; 44034 MiB, about 43 GiB, on the
reference rig, where llama-server's default is 8). With the one-slot default a second
chat or agent takes the slot and the first conversation's state is parked in
this cache; at the old 8 GiB a 100K-token session did not fit, so returning
to it reprocessed the whole prompt. The KV warm-up request `start.sh` used to
send after load is gone: the rendered prompt starts with the reasoning line
and the tools block, so the warmed prefix never matched a real request.

### Web search (SearXNG)

Local web search is provided by SearXNG, running as a Docker container on port 8888.
It's included in `docker-compose.yml` and starts automatically with `./start.sh`.
No API keys needed — SearXNG aggregates results from public search engines.

The `web_search` MCP tool uses SearXNG to search the web and return titles, URLs,
and snippets. Models can also use `fetch` to read full page content from search results.

### Interactive chat (standalone)

`llama-cli` in the terminal, no server. The `run-*.sh` wrappers below are the
ones in `scripts/`; each mirrors its `serve-*.sh` twin's weight and context
(`tests/test_llama_serving.sh` pins `-m` and `-c` of every pair). The RTX 5090
default (Qwen4-35B-A3B abliterated Mix-33G) has one too, with every flag of its
serve script except the server-only ones (`-ub 128`, f16 K and V, the embedding
table on the CPU, MTP 2); stop the stack first, since nothing else may hold the
card while it runs. The unset-conf fallback's weight (Qwen3.8 27B Uncensored)
runs with MTP off. Any GGUF runs with the generic launcher,
`./scripts/run.sh -m "$WEIGHTS_DIR/<file>.gguf" -c <ctx>` (default context 64K,
KV `q4_0` for K and V; `-ctk` alone sets both, `-ctk` and `-ctv` together set
each side; extra flags go to `llama-cli`); size the context against the VRAM
tables above and the 30-of-32 GB rule.

```bash
./scripts/run-qwen4-35b-a3b-abl-mix33g.sh   # Qwen4-35B-A3B abliterated Mix-33G (the 5090 default's model; 262K ctx, MTP 2)
./scripts/run-qwen38-27b-uncensored-q5.sh   # Qwen3.8 27B Uncensored Q5_K_M (the fallback's weight, MTP off; 262K ctx)
./scripts/run-qwen38-27b-q5.sh     # Qwen3.8 27B UD-Q5_K_XL (stock; 262K ctx)
./scripts/run-qwen38-27b-q6.sh     # Qwen3.8 27B Q6_K (stock; 262K ctx)
./scripts/run-qwen-27b-q5.sh       # Qwen 27B Q5_K_XL (350K ctx, ~29.5GB VRAM)
./scripts/run-qwen-35b-a3b.sh      # Qwen 35B-A3B MoE (512K ctx, ~27.8 GB VRAM)
./scripts/run-qwen-27b-mtp-q5.sh   # Qwen 27B MTP Q5_K_XL (288K ctx, single-slot speculative)
./scripts/run-qwen-35b-a3b-mtp.sh  # Qwen 35B-A3B MTP MoE (512K ctx, single-slot speculative)
./scripts/run-qwopus-27b-v2-q5.sh       # Qwopus 27B v2 Q5_K_M (Jackrong SFT, 416K ctx)
./scripts/run-qwopus-27b-v2-mtp-q5.sh   # Qwopus 27B v2 MTP Q5_K_M (single-slot speculative, 336K ctx)
./scripts/run-gemma-4-31b-q5.sh    # Gemma 4 31B-it Q5_K_XL (192K ctx, ~29.8GB VRAM measured)
```

### OpenAI-compatible API server

```bash
./scripts/serve-qwen-27b-q5.sh     # http://localhost:8080/v1/chat/completions
./scripts/serve-qwen-35b-a3b.sh    # http://localhost:8080/v1/chat/completions
./scripts/serve-qwen-27b-mtp-q5.sh   # MTP variant — single-slot, --spec-type draft-mtp
./scripts/serve-qwen-35b-a3b-mtp.sh  # MTP variant — single-slot, --spec-type draft-mtp
./scripts/serve-qwopus-27b-v2-q5.sh       # http://localhost:8080/v1/chat/completions
./scripts/serve-qwopus-27b-v2-mtp-q5.sh   # MTP variant — single-slot, --spec-type draft-mtp
./scripts/serve-gemma-4-31b-q5.sh  # http://localhost:8080/v1/chat/completions
```

### Agent (autonomous long-running tasks)

```bash
./agent.sh "add unit tests for the auth module"
./agent.sh -w ~/projects/myapp "refactor logging to use structured output"
./agent.sh -f tasks/my-task.md                    # read task from file
./agent.sh --max-iter 50 "fix the failing tests"  # limit iterations
```

The agent loops the model with tool use (bash, file I/O, grep) until the task is
done or max iterations are reached. Logs are written to `agents/logs/`.

Agents can also be spawned from within a chat session (Open WebUI or OpenCode)
using the `start_agent` MCP tool — the model dispatches work to a background
agent and checks on it with `check_agent`.

### Custom flags

All model scripts forward extra args to `run.sh`/`serve.sh`, which forward to llama.cpp:

```bash
./scripts/run-qwen-27b-q5.sh -c 524288       # override context length
./scripts/serve-qwen-35b-a3b.sh -p 9090      # override port
./scripts/serve-qwen-27b-q5.sh -np 10        # override parallel slots (default 6)
./scripts/run.sh -m weights/some-model.gguf   # use generic script directly
```

### Parallel request handling

The server runs **6 parallel slots** by default (`-np 6` in `serve.sh`; MTP
serve scripts pin `-np 1`) with **unified KV cache** (`--kv-unified`, passed
unconditionally) and **continuous batching**. This means:

- Up to 6 concurrent requests are processed simultaneously (chat + background agents)
- **There is no per-slot context.** Under `--kv-unified` every slot advertises
  the **full** `-c` value while all slots draw on **one shared KV pool**. So a
  512K server with 6 slots has 512K tokens *total* across all of them — not
  ~85K each, and not 6 × 512K. Do **not** divide, and do not multiply.
- Because the pool is shared, slot count costs **no extra VRAM** — but it also
  buys no extra context, and one deep conversation can consume the whole pool.
- When the pool runs dry, llama-server does not "free idle slots" politely: it
  **purges the lowest-numbered idle slot's cache**, deterministically. That is
  a fixed victim order, not LRU, and it is the sharp edge to know about before
  serving more than one tenant. Real per-tenant isolation means
  `--no-kv-unified -np N -c (N × per-tenant)`, and paying the VRAM for it.

`-np` changes how many requests run at once, not how much context each gets:

```bash
./scripts/serve-qwen-35b-a3b.sh -np 12   # 12 concurrent requests, same 512K shared pool
./scripts/serve-qwen-27b-q5.sh -np 3     # 3 concurrent requests, same pool
```

This arithmetic is exactly why `/api/slot` publishes `capacity.ctx_shared` and
`capacity.ctx_total` instead of leaving clients to guess.
**[`docs/BEAST_SLOT.md`](BEAST_SLOT.md) is canonical** for the capacity model,
slot contract, and the isolation trade-off.

Monitor active slots at `http://localhost:8080/slots` and KV cache usage at
`http://localhost:8080/metrics`.

### Health monitoring

```bash
./scripts/healthcheck.sh              # check all services + GPU VRAM + slot usage
./scripts/healthcheck.sh --restart    # check and auto-restart failed services
```

Always-reported rows: llama.cpp, the identity tool server, Open WebUI,
SearXNG, GPU VRAM utilization, and active slot count. Two more appear only
when configured:

| Row | Appears when | Probe |
|---|---|---|
| **beast-hydra** | `HYDRA=true` | `:$HYDRA_PORT/health` (default 8095): 200 OK; 503 = up but no routable default route (WARN, never restarted — a restart cannot fix it); no answer = DOWN, and `--restart` relaunches `agents/hydra.py` and rewrites `.run/hydra.pid`. Prints a per-deployment table from `/hydra/status` (local token) |
| **beast-instinct** | `INSTINCT=true` | `127.0.0.1:$INSTINCT_PORT/health` (default 8094). `--restart` runs `scripts/instinct.sh up` |
| **beast-gate** | `EDGE_GATE=true` | `:$EDGE_PORT/gate/health` (default 8090) — the inference edge remote clients arrive through. `--restart` relaunches `agents/edge.py` and rewrites `.run/edge.pid` |
| **Dashboard (beast-slot)** | `dashboard` in `EXTENSIONS` | `:${DASHBOARD_PORT:-3002}/api/slot` — the discovery contract. Advisory only; never fails the run. `--restart` relaunches a dead dashboard |
| **beast-artifact** | `BEAST_ARTIFACT=true` | `:$ARTIFACT_PORT/api/artifacts/health` (default 3004). `--restart` relaunches `agents/artifact_server.py` from `.run/artifact.pid` — by recorded PID, never by pattern — and appends its output to `.run/stack.log` |
| **beast-chat console** | `BEAST_CHAT=true` | `:$CHAT_PORT/api/chat/health` (default 3003, on `OPENBEAST_CHAT_BIND` rather than `BIND_HOST`) expecting `"status":"ok"`. `--restart` relaunches `agents/chat_server.py` from `.run/chat.pid` — by recorded PID (identity-checked via `lib/proc.sh`), never by pattern — and appends its output to `.run/stack.log` |
| **beast-den** | `BEAST_DEN=true` | One `INFO beast-den:` line: the registry's live count and whether the den's tmux socket exists; a `WARNING` for a den directory the den would refuse or a tmux server inside the stack's unit. Never restarts the den and never changes the exit code: a restarted tmux cannot bring a program back. See `docs/BEAST_DEN.md` §16 |

For the tool server, beast-gate, beast-chat and beast-artifact, a green health answer is checked against the pidfile: when the
port's listener is not the recorded pid (a sibling worktree's server, an
orphan), the row reads `FOREIGN … answers, but from pid N` and counts as
unhealthy. Nothing is killed — it may be someone else's. `start.sh` applies
the same rule before it spawns: it will not start over a port held by a
process it has no record of, and calls a server ready only when its own pid
holds the listener.

Tailscale is checked too, but only when installed — the stack is fully
functional without it, just localhost-only. With `--restart`, any service
that's down is restarted automatically — with three deliberate exceptions.
A llama-server whose `/health` answers `503 "Loading model"` is reported as
**LOAD**, not down, and left alone (killing a loading model *is* the outage;
past `OPENBEAST_LLAMA_LOAD_GRACE` seconds — default 900, judged by the
recorded pid's age — a server still loading counts as wedged and down). And
while `scripts/gpu-lease.sh status` says `HELD`, the watchdog will not
relaunch the stack's model into a campaign's window. A stack stopped *on
purpose* stays stopped: `./stop.sh` writes `.run/stopped` (the reason is
`OPENBEAST_STOP_REASON`, default `./stop.sh`), `./start.sh` removes it, and
while it exists `--restart` only reports. The supervisor writes it too when
it gives up on a crash-looping model, and the watchdog's own no-supervisor
relaunch is budgeted at 3 per hour (`.run/watchdog-relaunches`) before it
marks the stack stopped. The marker is read again before every restart, so a
`./stop.sh` made while a tick is running is not undone by that same tick. A
start in progress is left alone too. Until its banner, the supervisor keeps
`.run/starting` (its pid), and while that supervisor is alive `--restart` only
reports, because the tool server, router and gate are started after the
model load. Every kill is by the
recorded pid, whose command line must still match (`ob_pid_matches` in
`scripts/lib/proc.sh`), with a repo-anchored pattern only as the fallback —
a pidfile that survived a reboot never SIGTERMs a stranger. A llama-server
that ignores the SIGTERM for `OPENBEAST_LLAMA_TERM_GRACE` seconds (20) gets
SIGKILL. A relaunch counts as restarted only once its own pid holds the port.

When nothing is running, `doctor` says so in one line instead of six red
rows — `Stack is not running (stopped on purpose <time>) — start it:
./start.sh -d`; a supervisor or watchdog that gave up is worded as that, not
"on purpose". It ends with a single `Next:` line naming the one command to
run, and a report-only `healthcheck.sh` ends the same way (`Next:
./scripts/healthcheck.sh --restart`, or the start line). Exit codes are
unchanged. With `AGENT_ROUTER=true` healthcheck also probes the router on
`127.0.0.1:$ROUTER_PORT/health` (any HTTP answer is alive) and `--restart`
relaunches it with the environment `start.sh` gives it.

`./start.sh doctor` adds the posture rows on top: a **failure** when `:8443`
publishes raw llama-server with no key and no `ALLOW_OPEN_INFERENCE=true`,
and when devices are enrolled in `.run/clients.json` while `EDGE_GATE` is
off (their keys gate nothing); for beast-chat, a pass line
with the read policy and running-session count, a **warning** when
`CHAT_OPERATORS` is empty (every tailnet login can read every session), and a
**failure** — not a warning — when `:8445` is published but nothing answers,
because the mount makes it look reachable. The same pair for beast-artifact
(`:8446` published over a dead server fails; `BEAST_ARTIFACT=true` with
`:8446` unpublished warns) and for the ntfy extension (`:8447`, or `NTFY_TS_PORT`); a `:8447`
that proxies to the dashboard's port (`DASHBOARD_PORT`, the status page
mounted there by hand on spark-1 and the rig, [BEAST_SLOT.md](BEAST_SLOT.md#the-status-dashboard-8447))
is checked as the dashboard (`/api/slot`), not as ntfy. It warns
when neither `ARTIFACT_OPERATORS` nor `CHAT_OPERATORS` is set (private pages
then open for nobody from a phone) and when beast-chat binds off loopback. A
*notifications* section reports whether `CHAT_NOTIFY_URL` is set and valid,
whether its endpoint answers (the topic path is never printed), whether
`BEAST_CHAT` — the sender — is off, the token file's mode, and an
`OFFLINE=true` rig with an iOS upstream relay set. Under `OFFLINE=true` it
fails when an enabled extension's pinned image is not on the box, because
`compose up --pull never` would then take WebUI and SearXNG down with it.
For the air-gap path: whether the
hash-pinned lock is current (`pydeps.sh verify`), and under `OFFLINE=true`
whether a *rebuild* would succeed with no network (llama.cpp source, the lock,
and a wheelhouse that covers it).

### Eval harness

**The current suite is v5** (`evals/SUITE_VERSION`; manifest
`evals/suites/v5.json`): 71 scored units over 34 base tasks, drawn from a task
library of 151 base tasks / 320 effective units across three difficulty tiers
and 12 categories. The board is `evals/boards/v5/board.json`, rendered into
`docs/RESULTS.md` and `HANDBOOK.md` by `python3 evals/v5_board.py --write`
(`--check` exits 1 when a block is stale; never edit the blocks by hand).

```bash
python3 evals/profile.py --model <slug> --budget-h 4 --jobs 4   # a v5 profile of one model (docs/MODEL_CAMPAIGN.md §2 sizes the budget)
python3 evals/campaign.py run --model <slug>                     # a model campaign: the chained harness arms (docs/MODEL_CAMPAIGN.md)
python3 evals/benchmark_all.py --models <slug>                   # one model on the current suite
python3 evals/v5_board.py                                        # the v5 board
```

**v5 SCORE** = 0.75 × SOLVE + 0.25 × LANG, difficulty weights 1 / 1.5 / 2.
SOLVE is the weighted share of base tasks solved in at least one language.
LANG is computed over the multi-language bases only (k > 1 ports), and since
2026-12-21 over **every** one of them: a base earns d × (p / k) for p of its k
ports passed, and an unsolved base earns 0, so SCORE never falls when a fail
turns into a pass. Each ranked row also carries a confidence tier. Full rule:
[evals/README.md "Scoring (v5)"](../evals/README.md#scoring-v5). Efficiency
(median generated tok/s per solved question, with its p25–p75) sits beside
every v5 score: evals/README.md "Efficiency".

The rest of this section is the **multi-model sweep and the frozen v4 board**
(`evals/scoring.py`, `evals/leaderboard.json`), kept runnable for history.
Full distribution table, schema and methodology:
[**evals/README.md**](../evals/README.md), start there for anything eval-related.

#### Multi-model benchmark

`evals/benchmark_all.py` runs the full suite against every configured model in
turn. For each: starts the model's serve script, waits for `/health`, runs
the eval, stops the server it started (by its process group — never by name),
scores the run, updates the leaderboard. It refuses to start when `:8080` is
already served by something it didn't start, so stop the stack (`./stop.sh`)
or the other run first; it no longer `pkill`s whatever llama-server it finds.
If a model fails to launch or crashes mid-run, it's skipped and flagged in
the sweep summary. The 10-minute cool-off between models is skipped when the
model never loaded or replayed every unit from cache.

```bash
python3 evals/benchmark_all.py                       # all 21 configured models, full suite
python3 evals/benchmark_all.py --greedy | --packs     # experiment eras (leaderboard-ineligible) — evals/README.md
python3 evals/benchmark_all.py --models gemma-4-31b-q5,qwen-27b-q5
python3 evals/benchmark_all.py --tasks 21,22,23      # subset of tasks
python3 evals/benchmark_all.py --list                # show configured models
```

Total runtime: `benchmark_all.py --list` registers 21 models: 20 of the 29
serve scripts, plus GLM-5.3-Flash on the Spark pair. The eight left out, and
why, are `BENCH_EXCLUDED` in `evals/benchmark_all.py` (the Qwen4 default among
them: it is measured on the v5 board through its campaign arms), and
`serve-bootstrap.sh` is the fast-boot bridge, not a model;
`tests/test_scripts.sh` fails when a serve script is in neither list, and `evals/leaderboard.json` holds 12 rows on the reference
host — 9 on v4, 3 still on legacy v3.5, two of those for models pruned on
2026-08-20 and kept for history; the leaderboard file is the live answer. Individual v4 runs took ~4–8 h
each (see the Wall column in `docs/RESULTS.md`); a full sweep — budget well
over a day. Plan to run overnight. Sweep summaries are saved to
`evals/results/sweep-{ts}.json`. The 2026-05-05/06 sweep on the RTX 5090 took
7h 21m wall-clock (26,489 s) on the prior 144-task suite — see
[RESULTS.md](RESULTS.md).

#### The frozen v4 board (`scoring.py`)

Everything in this subsection is the **v4** board, frozen: the v5 SCORE rule is
above. On v4, ranking is **capability-primary** since scoring v2 (2026-07-10) — the old
accuracy-primary ordering let a weak problem-solver that ported its few
solutions widely outrank a stronger one. Tie-break: problem-solving → hard
pass count → speed. **Tokens** (prompt + completion) and **API-equivalent
cost** (Sonnet 4.6 pricing as a sense-of-scale baseline: $3/M input, $15/M
output) are tracked per task and summed per run, surfaced as separate columns
so you can see how chatty a model is on the way to the same answer.
`scoring.py` still derives a speed/accuracy composite (`compute_composite`)
and still reports v1 `accuracy` as a column, but neither drives the ranking.
See `evals/scoring.py`:

```
problem_solving  = % of base problems solved in ≥1 language (the scarce skill)
language_breadth = % of language ports passed AMONG solved problems
                   (v4 only; v5 counts every multi-language base, unsolved = 0)

SCORE = capability   = 0.75 × problem_solving + 0.25 × language_breadth
                       ← the v4 ranking key

accuracy (v1 column) = 100 × Σ(weight × passed) / Σ(weight)
              weights: easy=1, medium=1.5, hard=2 (per-variant: weight / num_variants)

speed       = 100 × mean(max(0, 1 - elapsed/budget)) over passed tasks
              budgets: easy=30s, medium=90s, hard=300s

tokens      = Σ(prompt + completion) across all task runs
              (parsed from runner stdout; 0 if the server didn't return usage)
```

Rows scored before v2 have no `capability` and fall back to `accuracy` for
sorting, so the mixed board still orders sanely; `scoring.py --rebuild`
rescores everything in `evals/results/` under the current metric.

`scoring.py --by-category` produces a per-model × per-category accuracy table
with subcategory drilldown.

`scoring.py --by-language` produces a per-language accuracy table across the
31 base tasks (v4) that have multi-language variants (Python / Go / C / C++ /
Rust / Zig — 185 total variant entries; one task, `122_gemm_blocked`, has 5
variants without a Python entry since it's perf-flavored). Use this view to
surface cross-language failure modes the Python-only suite cannot.

`scoring.py --compare-hosts` produces a side-by-side comparison of SCORE
across hosts, one suite at a time (the newest on the leaderboard, or
`--suite`). The leaderboard is keyed by `(host_id, model_slug, suite_version)`,
so the same model evaluated on a 5090 vs. a 2×3090 Ti host coexists in the same
`evals/leaderboard.json`, and so do one model's v4 and v3.5 rows. It holds the
v4-era suites only: a v5 result is never written to it, since the v5 board of
record is `evals/v5_board.py` (`evals/boards/v5/board.json`). The `host_id` is auto-derived from `nvidia-smi` (e.g.
`NVIDIA GeForce RTX 5090 ×1` or `NVIDIA GeForce RTX 3090 Ti ×2`).

```bash
python3 evals/scoring.py --show                      # the frozen v4 / v3.5 leaderboard (with tokens column)
python3 evals/scoring.py --rebuild                   # rescore the v4-era files in results/
python3 evals/scoring.py --score evals/results/eval-foo.json
python3 evals/scoring.py --by-language               # per-language drilldown
```

`evals/leaderboard.json` is auto-maintained — one entry per `(host_id, model_slug, suite_version)`,
latest run wins. Result files in `evals/results/` are never deleted, so full
history is available for trend analysis.

### Smoke test (end-to-end)

Requires the full stack running (`./start.sh`):

```bash
./tests/test_smoke.sh
```

Validates: inference-server health, parallel slots, identity-tool-server tool exposure, Open WebUI,
SearXNG, chat completion, native function calling, and direct tool invocation.

It reads `openbeast.conf` read-only through `scripts/lib/conf.sh`, so it fits
whichever engine the conf names: `INFERENCE_URL` and `INFERENCE_MODEL` (else
the first id `/v1/models` lists), with `LLAMA_API_KEY` and `MCPO_ADMIN_KEY`
sent through `scripts/lib/curl_auth.sh` (off argv). The slots step is
llama.cpp's `/slots` and is skipped on Basalt, vLLM and TensorFold. The chat
and tool steps send `enable_thinking: false`, so a reasoning default does not
spend its small budget inside `<think>`. A server that is down is a FAIL line;
the summary always prints. `LLAMA_URL`, `MCPO_URL`, `WEBUI_URL` and
`SEARXNG_URL` override the probe addresses.

## Adding a new model

For the **DGX Spark pair** (TensorFold / vLLM), start with a serving recipe:
`scripts/beast-recipe.sh init https://huggingface.co/ORG/REPO/tree/<sha> --sparks 2`,
then `scripts/beast-recipe.sh plan <name>` for the verdict (can it be served,
on which engine, at how many Sparks) and the apply steps
([`BEAST_RECIPE.md`](BEAST_RECIPE.md)). Once it serves, qualify it with a model
campaign from [`MODEL_CAMPAIGN.md` §0 "Onboard the model"](MODEL_CAMPAIGN.md#0-onboard-the-model)
(L0 profile, failure audit, reference ceiling, the chained harness arms). The
lower-level profile tools (`scripts/backends/model-inspect.sh`, `model-fetch.sh`,
`conformance.sh`, `use-model.sh`; every key in
`scripts/backends/models/TEMPLATE.env`) are what a recipe drives; their history
is in the plan [`DGX_SPARK_PLAN.md` §14](DGX_SPARK_PLAN.md#14-onboarding-a-model-youve-never-seen),
and the operating runbook is [`SPARK_HYDRA.md`](SPARK_HYDRA.md).

For llama-server (GGUF) on a rig:

1. Download the GGUF: `scripts/weights-download.sh https://huggingface.co/ORG/REPO --include '<file glob>'`
   (Hub-hash verified), then move it into the weights directory
2. Pin it in `scripts/weights.registry` (sha256, bytes, local name, HF repo,
   remote name), so `WEIGHT_ENFORCE`, `verify-weights.sh` and `doctor` know it
   and `fetch-weight.sh <file>` can fetch it on another machine
3. Create `serve-<name>.sh` (and, if you want a terminal chat, `run-<name>.sh`)
   that call `serve.sh` / `run.sh` with `-m` and a `-c` measured against the
   30-of-32 GB rule (`scripts/measure-vram.sh`); `chmod +x` them
4. Add the serve script to `MODELS` in `evals/benchmark_all.py`, or to
   `BENCH_EXCLUDED` with the reason
5. Run `bash tests/test_scripts.sh` (it fails on a serve script in neither list)
6. Document it above and in `docs/MODELS.md`
