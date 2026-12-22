# Frontends next to OpenCode: Goose, Qwen Code, omp, Aider

**Status: spike (2026-12-16), tested offline only.** OpenCode stays the
supported terminal frontend on a client. This page covers four other terminal
agents that a client can run against the same rig. `scripts/frontends/` sets
each one up: it installs a pinned version, writes its config from beast-slot,
connects it to beast-gate with the device key, and wires it to the OpenBeast
tool server where the frontend speaks MCP. Every test below used a fake rig
(`tests/fakes/fake_agent_engine.py`). None used real hardware or a real model,
so nothing here says how well a model performs in any of these frontends.

## Quick start (on a client that already runs `scripts/setup-client.sh`)

```bash
scripts/frontends/goose.sh install       # pinned 1.63.0, sha256-checked
scripts/frontends/goose.sh configure     # reads the active rig + beast-slot
scripts/frontends/goose.sh verify        # binary, config, device key, tool server
cd ~/some/project && scripts/frontends/goose.sh run
scripts/frontends/goose.sh oneshot "fix the failing test"   # non-interactive
scripts/frontends/goose.sh phone-home    # every outbound call and its switch
```

Replace `goose` with `qwen-code`, `omp` or `aider`. The commands are the same
for all four.

| Command | What it does |
|---|---|
| `install [--from FILE\|DIR]` | Installs the version pinned in `frontends.py` `PINS` into `~/.openbeast-client/frontends/<name>/app` (`OB_FRONTEND_APP` changes it). Goose and omp downloads are checked against pinned sha256s: Goose's come from the GitHub release digests, omp's from its signed build manifest. Qwen Code is checked against npm's sha512 integrity. Aider is installed with `uv tool install aider-chat==0.86.2`, with versions pinned but not hashes. Offline: download the file named by `frontends.py pins <name>` on a connected machine and pass `--from`. Aider takes `--from <wheelhouse dir>`. |
| `configure [flags]` | Asks the rig for beast-slot (`model.id`, `model.ctx`, the gate's `admission.max_tokens_default`) and `/v1/models` (sent with the device key). It then writes an **isolated** config home, `~/.openbeast-client/frontends/<name>/`, and never touches `~/.config/goose`, `~/.qwen`, `~/.omp` or `~/.aider.conf.yml`. Flags: `--base-url/--slot-url/--key-file` to target another rig; `--model/--ctx` to configure with the rig down; `--output-limit`; `--spill` turns on `OPENBEAST_MCP_SPILL` (see [TOOLS.md](TOOLS.md#long-output-spill-opt-in-openbeast_mcp_spill)); `--airgap` / `--no-airgap` (below); `--no-mcp`. |
| `run` / `oneshot` | Starts the frontend from a **scrubbed environment** (below), with the config home's settings and the key from `key.sh`. |
| `verify` | Checks that the binary matches the pin, the config files exist, no config file holds the key, the rig accepts the key on `/v1/models`, and the tool server answers `initialize` + `tools/list` over MCP stdio. |

### What `configure` writes

- `key.sh` prints the device key at run time. It reads `--key-file` first,
  then the active rig's key file from `rigs.json`, then `OPENBEAST_API_KEY`
  from `~/.openbeast-client.env`. **The key is never written into a
  frontend's own config.** `verify` and `tests/test_frontends.py` check this.
  Goose reads it through its custom provider's `auth.command`. Qwen Code and
  omp take it from an env var *name*. Aider gets it as `OPENAI_API_KEY`.
- `mcp-openbeast.sh` starts `agents/mcp_server.py` from the client's copy
  and venv with the rig URL and key, so **tools run on this machine**, as in
  OpenCode. If the closed airgap proxy is set, it drops it, so `fetch` and
  `web_search` keep their own offline handling (beast-island).
- `run-env.sh` holds the frontend's env switches. `frontend.json` records
  what was configured.

### Scrubbed environment

`run` and `oneshot` start the frontend with `env -i` and an allowlist (`HOME
PATH USER SHELL TERM LANG TZ TMPDIR EDITOR XDG_*`…) plus `run-env.sh`. The
reason: omp 19.7 reads over 100 provider credential variables (`HF_TOKEN`,
`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`…) and will send a prompt to the hosted
provider it finds. This happened during the spike. One unsandboxed probe
without `--model` went to Hugging Face Inference Providers with the shell's
`HF_TOKEN`; the provider refused it with a 403. Because of the scrub, no
inherited credential reaches any frontend. The cost is that shell commands
the agent runs do not see your other variables either.
`OB_FRONTEND_KEEP_ENV=1` turns the scrub off.

### `--airgap`

This sets `HTTPS_PROXY`/`HTTP_PROXY` to a closed loopback port (`127.0.0.1:9`),
with `NO_PROXY` = the rig host and loopback. Calls that have no off switch
then fail at once instead of leaving the machine. Shell commands the
frontend runs inherit the proxy. **It is on by default for omp only**
(`--no-airgap` turns it off), because omp still made outbound calls with
every documented switch off (see below). On the other three it is opt-in.

## Phone-home switches, with sources

`scripts/frontends/<name>.sh phone-home` prints the live list
(`frontends.py` `PHONE_HOME`). The **Observed** column comes from one
headless run per frontend with every switch set. In that run all non-loopback
traffic went through a CONNECT-logging proxy. Goose (Rust reqwest), Aider
(Python requests), omp (Bun) and Qwen Code (Node; it installs an undici
`EnvHttpProxyAgent` itself, `packages/core/src/config/config.ts`) all honour
`HTTPS_PROXY`.

| Frontend | Default outbound calls | Turned off by | Observed after the switches |
|---|---|---|---|
| Goose 1.63.0 | PostHog telemetry (opt-in only: `crates/goose/src/posthog.rs`); **models.dev catalog at every start** (`crates/goose/src/model_catalog.rs`, no switch); `goose update` (manual) | `GOOSE_TELEMETRY_ENABLED: false`, `GOOSE_TELEMETRY_OFF=1`, `GOOSE_DISABLE_KEYRING=1` | `CONNECT models.dev:443`. Offline it fails and Goose logs a warning. Use `--airgap` to stop it while online |
| Qwen Code 0.30.0 | **Usage statistics to Alibaba RUM, on by default** (`packages/core/src/telemetry/qwen-logger/qwen-logger.ts`); models.dev refresh; npm update check plus auto-install; feedback dialog | `privacy.usageStatisticsEnabled: false`, `model.catalogRefresh: false`, `QWEN_CODE_MODELS_DEV_REFRESH=off`, `general.enableAutoUpdate: false`, `telemetry.enabled: false`, `ui.enableUserFeedback: false`, `QWEN_CODE_DISABLE_PRECONNECT=1` (docs/users/configuration/settings.md) | none |
| omp 19.7.0 | update check (build.stencil.so); model catalog (catalog.stencil.so); keyless third-party web search/fetch; auto-QA (consent); marketplace check (site `privacy.mdx`) | `startup.checkUpdate: false`, `update.auto: false`, `models.offline: true`, `providers.webKeyless: false`, `providers.fetch: local`, `dev.autoqa: false`, `PI_AUTO_QA=0`, `marketplace.autoUpdate: off`, `disabledProviders` | **8 hosts:** registry.npmjs.org, catalog.stencil.so, coding-intl.dashscope.aliyuncs.com, hyper.charm.land, api.commandcode.ai, api.kilo.ai, api.venice.ai, zenmux.ai. So `--airgap` is the default for omp |
| Aider 0.86.2 | PostHog and Mixpanel analytics (opt-in prompt, `aider/analytics.py`); PyPI version check (`aider/versioncheck.py`); litellm price map from GitHub raw when the model is unknown (`aider/models.py`) | `analytics-disable: true`, `check-update: false`, `show-release-notes: false`, a model-metadata file naming the rig's model, `LITELLM_LOCAL_MODEL_COST_MAP=True` | none |
| OpenCode (reference) | auto-update, models.dev fetch, share | `OPENCODE_DISABLE_AUTOUPDATE=1`, `OPENCODE_DISABLE_MODELS_FETCH=1`, `autoupdate: false`, `share: "disabled"` ([BEAST_DEN_OPENCODE.md](BEAST_DEN_OPENCODE.md), [SELF_DEVELOPMENT.md](SELF_DEVELOPMENT.md)) | not measured here |

## What the offline test showed

`tests/test_frontends.py -k e2e` and the sandboxed script used the same
method. A fake rig enforces a device key. The real frontend binary runs one
non-interactive task under `sandbox-exec`, which denies all outbound network
except loopback. The fake answers with one tool call, then with the tool's
output. The test passes only if the file the tool wrote exists and the tool
result reached the model.

| Frontend | Tool path exercised | Result | Tools offered to the model | Side requests before the task |
|---|---|---|---|---|
| Goose | `openbeast-tools__bash` (our MCP server) | pass | 36: our 19 plus Goose's own platform tools | 1 (no tools: session naming) |
| Qwen Code | `mcp__openbeast-tools__bash` (our MCP server) | pass, **after** `alwaysLoadTools: true`. Without it Qwen Code offers only `tool_search` + `tool_call` and defers every MCP tool behind them | 28: our 19 plus 9 native | 1 (after the task, no tools) |
| omp | native `bash`. **Our MCP server was not loaded in `-p` (headless) mode** (startup trace: no MCP discovery phase), although `verify` shows the server answering | pass on the native tool; MCP **not working headless** | 11 native | 7 thinking probes of 1,024 tokens ("What is 17 times 23?") until `reasoning: true` + `compat.thinkingFormat` were set; 0 after |
| Aider | none: whole-file edit block in the reply | pass (file written by Aider's edit parser) | 0 (Aider uses no tool calls) | 0 |

## Comparison with OpenCode

| | OpenCode 2.3.2 (supported) | Goose 1.63.0 | Qwen Code 0.30.0 | omp 19.7.0 | Aider 0.86.2 |
|---|---|---|---|---|---|
| License / governance | MIT, SST | Apache-2.0, AAIF (foundation) | Apache-2.0, Alibaba (Gemini CLI fork) | MIT, Stencil Labs; very high churn (19 majors in a year) | Apache-2.0; no release since 2025-08 |
| Runtime / install | Go + TS binary | one Rust binary, 183 MB | Node ≥ 22, one bundled file | Bun binary, 305 MB | Python 3.10–3.12, ~100 packages |
| OpenBeast tools (MCP stdio) | yes (`openbeast-tools`, `codemode: false`) | **yes**, tested | **yes**, tested; needs `alwaysLoadTools` | MCP client exists; **headless load failed in this test**; interactive not tested | **no MCP** |
| Native tools | read/edit/write/bash/grep/glob/LSP, sub-agents | platform tools; the `developer` extension (shell, editor) is off in our config | read/edit/write/shell/grep/glob, sub-agents, tool-search bridge | 31 (LSP, DAP, AST edit, eval kernels, sub-agents, checkpoint/rewind) | none: edit formats in text, `/run`, `--test-cmd` |
| Sandboxing | permission prompts; no OS sandbox | approval modes; no OS sandbox | approval modes; Linux bwrap/landlock (`tools.executionSandbox`); macOS seatbelt / Docker (`--sandbox`) | approval modes only; **no OS sandbox** | git is the safety net (every edit can be undone) |
| Offline once configured | yes (switches above) | yes; models.dev fetch fails harmlessly | **yes; no outbound call observed** | **only with `--airgap`** (8 hosts otherwise) | **yes; no outbound call observed** |
| Key handling here | literal key in 0600 `opencode.json` | `auth.command` → `key.sh` (no key on disk in config) | env var name | env var name | env var |
| Fit for our local models | the measured path (OpenCode settings ≈ the eval's best setup, part2 Spike 2) | tool shim and compaction knobs; offers 36 tools, which costs context on a 5090-class model | Qwen-family prompts; the default tool deferral is a trap for small models (`alwaysLoadTools` fixes it) | long system prompt and 11+ tools; a thinking probe on first use; its own docs warn that small local models struggle | no tool calling, so cut tool calls cannot occur; whole-file edits are expensive on long files; architect/editor split (DeepSeek plans, Qwen4 edits) |

## Verdicts

- **Goose: recommended as the first alternative.** It worked end to end on
  the first try with our MCP server, it is one static binary, and it is
  governed by a foundation. Its default telemetry is opt-in, and the key never
  lands in a config file (`auth.command`). The one call it makes that has no
  off switch (models.dev) fails harmlessly offline, and `--airgap` stops it
  while online. Cost: it offers 36 tools. Measure that on the 5090 before
  recommending it for Qwen4.
- **Qwen Code: works, with two config musts.** Usage statistics go to
  Alibaba by default, so `privacy.usageStatisticsEnabled: false` is
  required, and MCP tools need `alwaysLoadTools: true`. Once configured it
  made no outbound calls and its tool path works. It fits the Qwen-family
  models on the 5090. It is a good second option.
- **omp: not recommended as a daily frontend yet.** Its native tools work
  against the gate. But OpenBeast's MCP tools did not load headless. Eight
  outbound hosts remained with every documented switch off. It picks up
  provider credentials from the environment. It has no OS sandbox. Releases
  come every one to two days. If it is used at all, it needs the airgap
  proxy and the scrubbed environment (both are on by default here). Its value
  is as a foreign harness for evals (part1 Spike 1), not as a client
  frontend.
- **Aider: a niche option, offline-clean.** It works and made no outbound
  calls, but it has no MCP and no tool calls, and it has been dormant since
  2025-08. Keep it for git-native pair editing and the architect/editor
  split. Do not use it as a general agent.

## Real-hardware measurement plan (after the current eval runs)

These are not eval arms: frontends are outside the era, and no board row
comes from them. Run on one client against each platform's default:
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on the Spark pair,
and Qwen4-35B-A3B abliterated Mix-33G on the 5090.

1. `verify` for Goose and Qwen Code against both rigs (beast-gate on), then
   three scripted `oneshot` tasks per frontend: a bash tool call, an edit to a
   300-line file, a `grep` + fix. Record turns, prompt tokens per turn (from
   the gate's inference audit) and wall time, next to OpenCode on the same
   three tasks.
2. Expectation, to check: Goose offers 36 tool schemas per request and Qwen
   Code offers 28 (both measured here). OpenCode's count with
   `openbeast-tools` was not counted in this spike, so count it in the same
   run. More schemas mean more prompt tokens per turn, which matters most on
   the 5090 model. This is a measurement, not a score claim.
3. omp, interactive only: does `/mcp list` show `openbeast-tools`? If it
   does, the headless failure is specific to print mode. Report it upstream
   with the startup trace.

## Files

- `scripts/frontends/frontends.py`: pins, phone-home table, config
  generators (stdlib).
- `scripts/frontends/frontend.sh`: install / configure / run / oneshot /
  verify / phone-home. `goose.sh`, `qwen-code.sh`, `omp.sh` and `aider.sh`
  are thin wrappers around it.
- `scripts/frontends/verify.py`: checks the config, the key, the rig and
  the MCP handshake.
- `tests/fakes/fake_agent_engine.py`: the scripted, tool-calling fake rig
  (chat completions + beast-slot + a device key).
- `tests/test_frontends.py`: unit tests, plus an e2e that runs when
  `OB_FRONTEND_E2E_APPS` and `OB_FRONTEND_E2E_PY` are set.
