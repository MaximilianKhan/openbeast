# Self-development: OpenBeast's own model working on OpenBeast

**State on 2026-11-18, with 2026-11-19 updates; the serving lines re-checked
2026-12-25.** The Spark pair's default model is the one recorded in
`evals/boards/v5/board.json` ("defaults"), never a name kept by hand here; the
id the pair actually serves is the one `beaststatus` (`beast-spark status`)
prints after `serving on`. Since 2026-12-20 (Max) that is
**DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)**
(`DeepSeek-V4.1-Flash-1214-DERISKED`, four streams, 524,288-token window,
thinking on) on TensorFold, through Mia's 1214 recipe v1.6.1 (`1035d44`, since
2026-12-24), switched to with `beastdsd`. Its ranked v5 row is
DS1214D-T2-H11-CACHE-V141 (65/71, SCORE 94.9); on v1.6.1 it read 64/71
(DS1214D-T2-H11-CACHE-V161). The rollback is
**DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)**
(`DeepSeek-V4.1-Flash-1017`, eight streams since 2026-11-23, the default
2026-11-18 to 2026-12-20, ranked row DS-T2, 65/71, SCORE 94.9), switched to
with `beastds`. Both DeepSeek variants use the agent setup of v5 arm T2, one
line in `openbeast.conf`, `AGENT_PROFILE=deepseek-best`
([SPARK_HYDRA.md E2b](SPARK_HYDRA.md#e2b-deepseek-best-configuration-v5-t2)),
live on spark-1 since 2026-11-19. GLM-5.3-Flash (`GLM-5.3-Flash-EXL3`,
1,048,576-token window, four streams) is staged as the alternative
(`beastglm`). Switching is one command, only through beast-spark (`beastdsd` /
`beastds` / `beastglm`,
[SPARK_HYDRA.md](SPARK_HYDRA.md#deepseek-deployment)). OpenCode on the Mac
reaches the pair through beast-gate. Since 2026-11-18, opencode v2.3.2 also
runs on both Sparks against the pair's loopback API, with no OpenBeast MCP
tools yet ([1.2](#opencode-on-the-sparks)). The worked run in
[9](#9-proof-a-real-run-on-spark-1-2026-11-15) was measured with GLM-5.3-Flash
on 2026-11-15. The workflow does not depend on the model; the timings are
GLM's.

**Who this page is for.** The local model on spark-1 (or a person at a Spark)
developing OpenBeast with no help from the internet. Everything it needs is in
this repository and on the Sparks' disks, **once [0](#0-before-going-offline-bring-both-sparks-to-main)
has been done while GitHub was still reachable**: both live checkouts brought
to `main` and the Spark tools installed from it. The commands, grouped by machine,
are in [COMMANDS.md](COMMANDS.md). The map of every doc is
[docs/README.md](README.md). When GitHub is unreachable, branches move through
a bare repository on spark-1 ([11](#11-developing-with-github-unreachable)).

The launch and operations runbook for the pair is
[`SPARK_HYDRA.md`](SPARK_HYDRA.md). This page assumes the pair is up
(`healthcheck.sh`: "All 10 services healthy").

| Section | |
|---|---|
| [0. Before going offline](#0-before-going-offline-bring-both-sparks-to-main) | the prerequisite: both live checkouts on `main`, the Spark tools installed |
| [1. Setup](#1-setup) | a clone, which client, which skills |
| [2. What works with the network off](#2-what-works-with-the-network-off) | tools, refusals, mirrors, docs |
| [3. Tests: which to run for which change](#3-tests-which-to-run-for-which-change) | file area to test map, GNU-only suites, the right python |
| [4. The eval-era rule](#4-the-eval-era-rule) | the hashed files, and why touching them matters |
| [5. Git discipline](#5-git-discipline) | branches, atomic commits, messages |
| [6. Safety](#6-safety) | secrets, overwrites, live boxes, remote quoting |
| [7. How Claude works on this repo](#7-how-claude-works-on-this-repo) | the loop, as copy-pasteable recipes |
| [8. Worked example sessions](#8-worked-example-sessions) | eleven prompts, the commands, what "done" looks like |
| [9. Proof: a real run on spark-1](#9-proof-a-real-run-on-spark-1-2026-11-15) | what happened, and the lessons folded in above |
| [10. The v5 eval suite, offline](#10-the-v5-eval-suite-offline-running-it-and-authoring-for-it) | running a profile, reading a failure, authoring and proving a task |
| [11. Developing with GitHub unreachable](#11-developing-with-github-unreachable) | the hub repo on spark-1, the offline trunk, review and merge, syncing back |

---

## 0. Before going offline: bring both Sparks to main

**Do this while GitHub is reachable.** Everything later on this page assumes
it. The live checkouts (`~/openbeast` on spark-1 and on spark-2) are not
updated by anything automatic, and an offline Spark cannot catch up. On
2026-11-18 both sat at `d3727185` (#203), behind `main`. On 2026-11-19
(checked read-only) both had been brought to `f38a29c7` (#230) with clean
working trees, the Spark tools in 0.4 matched that commit, and the hub in 0.5
existed; `main` had moved on since. How far behind is always one command
away; do not trust a count written in a doc:

```bash
git -C ~/openbeast fetch origin && git -C ~/openbeast log --oneline HEAD..origin/main | wc -l   # 0 = current
```

**0.1 Look at what is local first (read-only).** A pull refuses to run over
local changes, and the live checkouts have some:

```bash
cd ~/openbeast && git status --porcelain
```

On 2026-11-18 (checked read-only) both Sparks printed the same nine lines
(after the 2026-11-19 update both printed nothing, so 0.2 had nothing to do):
four modified tracked files (`agents/docs/sources.toml`,
`docs/BEAST_DOCS.md`, `skills/IN_HOUSE_SKILLS.txt`,
`skills/platform-docs/SKILL.md`) and untracked `docs/PYTHON_OFFLINE.md`,
`docs/TAILSCALE_OFFLINE.md`, `docs/._TAILSCALE_OFFLINE.md`, `skills/tailscale/`
and `skills/._tailscale` (the `._*` files are macOS AppleDouble litter from a
copy). They are early hand copies of what `main` now tracks: all but
`skills/platform-docs/SKILL.md` were byte-identical to `main`'s versions, and
that one is older than `main`'s. If your list differs, stop and read the
diff before going on.

**0.2 Set the local copies aside** (on each Spark; nothing is deleted: the
modified files are kept as a patch, the untracked ones are moved):

```bash
cd ~/openbeast
S=~/live-aside/$(date +%Y%m%d-%H%M); mkdir -p "$S/docs" "$S/skills"
git diff > "$S/tracked-changes.patch"                 # the four modified tracked files, as a patch
git checkout -- agents/docs/sources.toml docs/BEAST_DOCS.md skills/IN_HOUSE_SKILLS.txt skills/platform-docs/SKILL.md
mv docs/PYTHON_OFFLINE.md docs/TAILSCALE_OFFLINE.md docs/._TAILSCALE_OFFLINE.md "$S/docs/"
mv skills/tailscale skills/._tailscale "$S/skills/"
git status --porcelain                                # must print nothing
```

`openbeast.conf` and `.run/` are gitignored, so they are not listed and not
touched. Run the same block before **every** pull or merge into a live
checkout ([11.3](#113-the-loop-edit-test-commit-share-review-merge),
[11.5](#115-resetting-the-trunk-after-the-sync)), with the `checkout --` and
`mv` lines changed to whatever `git status --porcelain` lists that day.

**0.3 Update.** The live checkouts are on `main`, tracking GitHub:

```bash
cd ~/openbeast && git pull --ff-only && git log --oneline -1
```

On spark-1 the command center runs from this checkout, so the new code is
live only after `systemctl --user restart openbeast` (at a quiet moment: it
drops gate streams in flight; the inference unit is not touched). spark-2
runs no OpenBeast services; its checkout is a reference copy, so the pull
is all it needs.

**0.4 Install the Spark tools from the updated checkout** (spark-1 only):

```bash
P=~/openbeast-recipes/deepseek-prep
for f in spark-deepseek-pack.sh spark-deepseek-prepare-local.sh; do
  cp -p "$P/$f" "$P/$f.bak-$(date +%Y%m%d)"           # keep the copy that ran until now
done
~/openbeast/scripts/backends/spark-beast.sh install   # beast-spark to ~/.local/bin, both pack tools to $P, the aliases once
~/.local/bin/beast-spark status                       # selected: dsv41-1214d (the default), and what serves on :8000
```

`spark-beast.sh install` replaces a file only when it differs, and refuses
to run from anywhere but a checkout's `scripts/backends/`.

`beast-spark` (aliases `beastdsd` / `beastds` / `beastglm`) is the only
supported way to switch the pair between DeepSeek-V4.1-Flash-1214-DERISKED (the
default, its recipe `dsv41-1214d`), DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ
v1.1-v2, 2.9 bpw, the rollback) and GLM-5.3-Flash; for 1017 and GLM it calls the
two DeepSeek helpers from `~/openbeast-recipes/deepseek-prep/`, not from the
checkout. On 2026-11-18 spark-1's installed `beast-spark` matched `main`,
while both helpers there were older than `main`'s (shellcheck fixes only).
On 2026-11-19 all three matched spark-1's checkout byte for byte.

**0.5 Build the hub** ([11.2](#112-one-time-setup), "While GitHub is
reachable"), so that branches have somewhere to go when GitHub is not.

## 1. Setup

### 1.1 Work in a clone, never in a live checkout

`~/openbeast` on spark-1 **is the running command center**. `start.sh`, the
units and the watchdog run from it, and its `openbeast.conf` and `.run/` hold
live secrets and state. Never let a model edit it. Give the model a scratch
clone:

```bash
# on spark-1 (or spark-2, which runs only rank 1 of the serving model)
git clone ~/git/openbeast.git ~/ob-work                 # the hub (11); from spark-2: 10.100.216.1:git/openbeast.git
cd ~/ob-work
git config user.name "spark-1 local model"              # spark-1 has no global git identity (checked 2026-11-18)
git config user.email "<the address Max chose for offline commits>"
git switch -c fix/<topic> origin/offline/main           # offline: branch from the offline trunk; online: from main
```

**Do not clone `~/openbeast` when the hub exists.** A clone gets only
committed history, and the live checkout is behind `main` until
[0](#0-before-going-offline-bring-both-sparks-to-main) is done (on 2026-11-18
it sat at `d3727185`, #203; check with
`git -C ~/openbeast log --oneline HEAD..origin/main | wc -l`). Its local
copies of files that `main` has since gained are not in a clone either. A
clone of it would start from old code. Use it only
if there is no hub and no bundle, and say in the branch which commit it
started from.

```bash
# on the Mac
git clone ~/Documents/projects/openbeast ~/ob-work && cd ~/ob-work && git switch -c fix/<topic>
```

A local clone has no `openbeast.conf` (it is gitignored), so it cannot
accidentally start a stack or read keys. Push from the clone to the real remote
when there is network, or bring the branch home with `git bundle` when there is
not ([5](#5-git-discipline)).

### 1.2 Which client

| Client | Where tools run | Model | Best for |
|---|---|---|---|
| **`./agent.sh` on spark-1** (measured) | spark-1, in `-w <clone>` | The active Spark model on `127.0.0.1:8000`, read from the **live** checkout's `openbeast.conf` | unattended tasks with a clear end state; works with the internet off, since only the LAN or tailnet ssh is needed to start it |
| **opencode on the Mac, client mode** (measured as the daily setup) | the Mac, in the clone | The active Spark model through beast-gate `https://spark-1.example.ts.net:8443/v1` with the Mac's device key | interactive work; `skill()`, `language_reference`, `platform_docs` and the other MCP tools are all there |
| **`start_agent` from a WebUI or opencode chat** | where that MCP server runs | the configured `OPENBEAST_AGENT_INFERENCE_URL` | delegating a long sub-task while you keep talking |
| **opencode on spark-1 / spark-2** (verified 2026-11-18) | the Spark, in the clone | the pair's model at `127.0.0.1:8000` (spark-2 through an ssh tunnel to spark-1), provider `spark-hydra-local` | interactive work on the box itself, with the network off. **No OpenBeast MCP tools yet** ([below](#opencode-on-the-sparks)) |

**`agent.sh`: run the live checkout's script, point it at the clone.** The
clone's own `agent.sh` would find no `openbeast.conf` and dial the llama.cpp
default `http://localhost:8080/v1`, where nothing serves on a Spark. The live
`~/openbeast/agent.sh` sources the live conf. That gives it
`OPENBEAST_AGENT_INFERENCE_URL=http://127.0.0.1:8000/v1` and
`OPENBEAST_INFERENCE_MODEL` (the served model, the id `beaststatus` prints: `DeepSeek-V4.1-Flash-1214-DERISKED` with the default since 2026-12-20, `DeepSeek-V4.1-Flash-1017` after `beastds`, `GLM-5.3-Flash-EXL3` after `beastglm`). All file and shell work then
happens in `-w`:

```bash
ssh spark-1.example.ts.net
cd ~/openbeast && ./agent.sh -w ~/ob-work --max-iter 40 \
  --log-file ~/agent-logs/$(date +%Y%m%d-%H%M)-topic.jsonl "<task>"
```

`--log-file` outside both trees keeps the transcript (JSONL: `start`,
`iteration`, `tool_call`, `assistant`, `max_iterations` / done events) out of
`git status`.

A lone UTF-16 surrogate in model output (a `\ud800` JSON escape with no
partner) shows as `?`: the runner prints with `errors="replace"`, and when the
history cannot be encoded for the next request it replaces each surrogate
once, logs a `surrogates_scrubbed` event and retries at once. It does not
count as an API error. The router does the same for the task it classified
and for its own replies (`tests/test_runner_surrogates.py`).

**opencode on the Mac** ([SPARK_HYDRA.md F](SPARK_HYDRA.md#f-the-mac-client)):
run `opencode` in the clone and pick an `openbeast-rig/…` model. The repo's own
`opencode.json` is the 5090 rig's project config (llama.cpp on `:8080`): one
entry per shipped `scripts/serve-*.sh` with that script's `-c` as its context
limit, except the slugs recorded with a reason in `scripts/opencode-excluded.txt`
(`tests/test_scripts.sh` holds both directions). It
left the eval era in 2026-11 (`evals/cache.py`), but do not repoint it in a
commit: per-machine settings belong in the global config
(`~/.config/opencode/opencode.json`, opencode v2), which holds the rig
provider and `mcp.servers.openbeast-tools`.

#### opencode on the Sparks

**State, 2026-11-18 (verified).** opencode **v2.3.2** (linux-arm64, glibc)
is installed on both Sparks at `~/.opencode/bin/opencode`, symlinked from
`~/.local/bin/opencode`. GitHub's `/releases/latest` pointed at v1.19.6 that
day (the 1.x maintenance line); v2.3.2 is the newest release, so pick from
the releases list, not "latest". The release tarball, its `SHA256SUMS` and
`INSTALL.md` are kept in `~/Documents/opencode/` on both Sparks. Offline
reinstall:

```bash
cd ~/Documents/opencode/v2.3.2
grep " opencode-linux-arm64.tar.gz" SHA256SUMS | sha256sum -c -
mkdir -p ~/.opencode/bin ~/.local/bin
tar xzf opencode-linux-arm64.tar.gz -C ~/.opencode/bin
ln -sf ~/.opencode/bin/opencode ~/.local/bin/opencode
opencode --version
```

**The configuration**, `~/.config/opencode/opencode.json` on both Sparks
(spark-1's earlier file, if any, is kept as `opencode.json.bak-20261118`):

| Setting | Value |
|---|---|
| Provider | one, `spark-hydra-local` (`@ai-sdk/openai-compatible`) |
| `baseURL` | `http://127.0.0.1:8000/v1`: TensorFold directly. No gate, tailnet or LAN in the path |
| `apiKey` | `"{file:~/.config/openbeast/tensorfold-api-key}"`: opencode reads the 0600 key file; the key is not in the config |
| Models | `DeepSeek-V4.1-Flash-1214-DERISKED` (context 524288, output 32768; since 2026-12-20); `DeepSeek-V4.1-Flash-1017` (context 524288, output 32768); `GLM-5.3-Flash-EXL3` (context 1048576, output 32768) |
| Default model | `spark-hydra-local/DeepSeek-V4.1-Flash-1214-DERISKED` since 2026-12-20, with DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) the pair's default (`beastdsd`); `spark-hydra-local/DeepSeek-V4.1-Flash-1017` from 2026-11-18 (now the rollback, `beastds`; GLM was the default for part of that day). Pick the id the pair serves: `beaststatus` |
| Other | `autoupdate: false` (never reaches for the network), `share: "disabled"` |

Only the model the pair currently serves answers: which one is the
selected inference unit (`beastdsd` / `beastds` / `beastglm`,
[COMMANDS.md §3](COMMANDS.md#3-spark-1-start-stop-switch-changes-state)).
Picking the other model in opencode gives an error, not a switch.

**spark-2 reaches spark-1's API through a tunnel.** spark-2 runs rank 1 and
has no API of its own. The user unit `opencode-model-link.service` on spark-2
(enabled, linger on, `Restart=always`, `RestartSec=10`) runs

```
/usr/bin/ssh -N -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 \
  -L 127.0.0.1:8000:127.0.0.1:8000 10.100.216.1
```

over the direct ConnectX-7 link, so spark-2's opencode uses
`127.0.0.1:8000` exactly as spark-1's does. A copy of the backend key is at
spark-2's `~/.config/openbeast/tensorfold-api-key` (mode 600). Check it with
`systemctl --user status opencode-model-link` on spark-2. If it is down, the
model is unreachable from spark-2's opencode only; inference itself is
unaffected. Rotating the TensorFold key means updating spark-2's copy too.

**Verified 2026-11-18:** `opencode run "What is 17 times 23? Reply with only
the number."` answered `391` on both Sparks, with `DeepSeek-V4.1-Flash-1017`
while it served and with `GLM-5.3-Flash-EXL3` after the switch. GLM's
v0.6.0 server takes no API key, so the configured key is simply ignored
while GLM serves (an unauthenticated `/v1/models` returned 200 on
2026-11-18); the DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) server requires it.

**Gaps:**

- **No MCP servers.** The configs have no `openbeast-tools` entry, so
  opencode on a Spark has only its own built-in tools: no `skill()`,
  `language_reference`, `platform_docs`, `start_agent` or the island guard
  on web tools. Load skills by reading `skills/<name>/SKILL.md` into the
  session yourself. Adding `mcp.servers.openbeast-tools` (running
  `agents/mcp_server.py` from a clone with a python that has the locked
  deps; spark-2's `~/obvenv` has them, spark-1 has no such venv yet) is open
  work. The layout to copy is the Mac's
  ([SPARK_HYDRA.md F3](SPARK_HYDRA.md#f3-what-the-client-writes-into-opencode)).
- **No soul.** There is no `instructions` entry, so sessions do not load
  `system-prompt.md` / `system-prompt-tools.md`. Point the model at
  `AGENTS.md` and this page at the start of a session (opencode reads an
  `AGENTS.md` in the working directory by itself).
- **Gate bypassed.** Requests go straight to TensorFold, so they are not in
  beast-gate's inference audit and not under its rate or in-flight caps. They
  share the pair's streams (four with the default DeepSeek-V4.1-Flash-1214-DERISKED or with GLM, eight with DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)) with everyone else.

**Use it from a clone**, never from `~/openbeast` on spark-1:

```bash
cd ~/ob-<topic> && opencode                       # interactive
cd ~/ob-<topic> && opencode run "<task>"          # one non-interactive turn
```

### 1.3 Which skills to load

In opencode (or WebUI), the model calls `skill()` for the index and
`skill("<name>")` to load one. The runner behind `agent.sh` has no `skill`
tool (its tools are `bash`, `read_file`, `write_file`, `edit_file`,
`list_files`, `grep`, `web_search`, `fetch`, `update_plan`, `task_done`). So
hand it the skill text as context:

```bash
cd ~/ob-work && cat skills/codebase-onboarding/SKILL.md skills/git-discipline/SKILL.md > /tmp/ctx.md   # one --context-file only
cd ~/openbeast && ./agent.sh -w ~/ob-work --context-file /tmp/ctx.md --max-iter 40 "<task>"   # the live script (1.2)
```

| Skill | Load it when |
|---|---|
| `codebase-onboarding` | the first task of a session in this repo |
| `git-discipline` | any task that ends in a commit |
| `test-driven-development` | a new behaviour, or a bug that needs a regression test |
| `debugging-methodology` | the obvious fix did not work; a flaky or environment-dependent failure |
| `code-review` | reviewing a branch before merge, or after merging parallel branches |
| `beast-lang` | touching `agents/lang/`, packs, claims, or unsure whether a zig 0.16 / C++ / Python API exists |
| `platform-docs` | writing against Apple / Android APIs (backed by `platform_docs` / `scripts/docs.sh`) |
| `app-control` | the task needs Xcode, Gradle/adb, Blender, a printer or ROS (`scripts/apps.sh check <cap>` first) |
| `eval-task-author`, `eval-variant-porter` | adding eval tasks or language variants |
| `verification-before-completion` (imported) | before claiming "done" |

---

## 2. What works with the network off

| Works offline | Notes |
|---|---|
| the model, through every client above | inference is local to the pair |
| `bash`, `read_file`, `write_file`, `edit_file`, `list_files`, `grep`, `update_plan`, `task_done` | all local |
| `skill()` / `skill(name)` | the skills are in the repo |
| `language_reference` | the installed toolchain's verified claims. On a Spark gcc/g++ are installed; spark-1 also has zig 0.16.0 at `~/.local/bin/zig` since 2026-12-04 (call it by full path from a non-interactive ssh session); no rust or go |
| `platform_docs`, `scripts/docs.sh search/read` | only what is mirrored. **spark-1's mirror is partial** (2026-12-04: `tailscale`, `opencode`, `llama-cpp`, `vllm`; check `scripts/docs.sh status`); carry the rest ([SPARK_HYDRA.md H8](SPARK_HYDRA.md#h8-beast-docs-mirror)). The sources to carry for work on OpenBeast itself are the stack's own: `opencode`, `llama-cpp`, `vllm`, `comfyui`, `fastapi`, `open-webui`, `mcp`, `docker`, `hf-hub`, `searxng`, and `dgx-spark` ([BEAST_DOCS.md §3.1](BEAST_DOCS.md#31-sources-are-data--agentsdocssourcestoml)) |
| the docs in the repo | `docs/*.md`, `AGENTS.md`, `skills/*/SKILL.md`, `evals/README.md`, every script's `--help` |
| beast-recipe: `scripts/beast-recipe.sh plan / list / show` and every dry run | they read only the checkout, on the Sparks' system python3. `init` reads a local model folder offline (against the Hub it refuses under `OFFLINE=true`); `stage` verifies a carried copy against the recipe's vendored `SHA256SUMS` ([BEAST_RECIPE.md](BEAST_RECIPE.md#offline)) |
| beast-ark: `scripts/ark.sh list / plan / lint / verify / restore / serve` | the catalog is in the repo. A filled ark drive restores toolchains (go, zig, rust, node, cpython, …), images and source with no network ([BEAST_ARK.md](BEAST_ARK.md) §8 and §13). `fetch`, `lock` and `update` exit 3 offline, which is correct. Never invent a pin: add an entry as `verified = "unverified"` and leave `lock` to a connected session |
| git (local) | commit, branch, diff, log, `git bundle` |
| the hermetic test suites | stubs, no network ([3](#3-tests-which-to-run-for-which-change)) |

| Does not work offline | What the model sees |
|---|---|
| `web_search`, `fetch` through the **MCP** server (opencode, WebUI `:3001`) | the island refusal at once, *"… ISLAND MODE … do not retry"*, once the island watcher has islanded (`ISLAND=auto`, after 90 s) or the stack was started `--offline` |
| `web_search`, `fetch` in **`agent.sh` / `start_agent`** | **no island guard.** `agents/tools.py` is era-hashed, so the guard lives only in `mcp_server.py` (BEAST_ISLAND "Known limits"). `web_search` fails after up to 15 s, and `fetch` after its DNS timeout plus 45 s. Tell the model in the prompt not to use them, and disable them for the process ([9](#9-proof-a-real-run-on-spark-1-2026-11-15)) |
| `pip install` from an index, `npm`, `apt`, `docker pull`, Hub downloads, `git pull` from GitHub | errors. Under `OFFLINE=true` the OpenBeast scripts refuse up front and say what to stage |

**Disabling web tools for one `agent.sh` run** without touching the live stack's
island state. These are process-local environment variables; the live services
never see them:

```bash
cd ~/openbeast && env OPENBEAST_OFFLINE=true \
  SEARXNG_URL=http://127.0.0.1:9 \
  http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 \
  no_proxy=127.0.0.1,localhost NO_PROXY=127.0.0.1,localhost \
  ./agent.sh -w ~/ob-work --max-iter 40 "<task — and say: the network is off, do not call web_search or fetch>"
```

- `SEARXNG_URL` points `web_search` at a closed port.
- `fetch` honours the proxy environment (`_build_fetch_opener`), so it fails
  fast at a closed local proxy.
- `no_proxy` keeps the model's own `127.0.0.1:8000` direct.
- `OPENBEAST_OFFLINE=true` makes `conf.sh` treat the box as offline for install
  steps.

To island the **whole stack** instead (a real network-off test), use
`./start.sh restart --offline` on spark-1. That is a live-service change, so
make it Max's call.

---

## 3. Tests: which to run for which change

### 3.1 The right python

pytest is **not** in `agents/requirements.lock`. On 2026-11-15 neither
spark-1's `/usr/bin/python3` (3.12.3) nor the Mac's default `python3` (an
Anaconda 3.9, too old for `run_eval.py`) had it. Use a test venv with both
hash-pinned closures. This was verified on the Mac with python 3.12, where 95
tests passed:

```bash
python3.12 -m venv ~/.venvs/openbeast-test                        # on a Spark: /usr/bin/python3 -m venv …
~/.venvs/openbeast-test/bin/python -m pip install -q --require-hashes -r agents/requirements.lock
~/.venvs/openbeast-test/bin/python -m pip install -q --require-hashes --no-deps -r .github/ci-requirements/test.txt
source ~/.venvs/openbeast-test/bin/activate                       # shell suites call `python3`: it must be this one
python3 -m pytest tests/test_island.py -q
```

Offline, build the venv while online and keep it, or carry a wheelhouse
([SPARK_HYDRA.md H7](SPARK_HYDRA.md#h7-test-and-language-toolchains),
[PYTHON_OFFLINE.md](PYTHON_OFFLINE.md)).

**What exists today (checked read-only on 2026-11-18):**

| Machine | Python with pytest | ShellCheck |
|---|---|---|
| Mac | `~/.local/opt/openbeast-eval-venv/bin/python` (the old eval venv, then; today the gate venv `~/.local/opt/openbeast-gate/venv`, made by `scripts/gate.sh --setup`, and the eval prefix `~/.local/opt/openbeast-eval`) | `/opt/homebrew/bin/shellcheck` 0.11.0 |
| spark-2 | `~/obvenv/bin/python` (Python 3.12.3, pytest 9.0.3). `source ~/obvenv/bin/activate` before `tests/run_tests.sh` | **none** |
| spark-1 | **none**. `/usr/bin/python3` has no pytest. `~/.venvs/spark-tools` exists but is a torch/numpy venv, not the test closure | **none** |

So on the Sparks, single Python test files run on spark-2 (fenced, as in
3.2; never the full suite while it serves), and ShellCheck runs on the
Mac. To lint on a Spark offline, stage a static `shellcheck` aarch64 binary
(for example on an ark drive, [BEAST_ARK.md](BEAST_ARK.md)) while online.
`tests/test_scripts.sh` covers syntax and path references without it.
`tests/run_tests.sh` refuses to report success without pytest. It points the
tool audit log at a temp file and sets `OPENBEAST_SKIP_NETWORK_TESTS=1`;
`tests/conftest.py` sets the same default, so a bare `python3 -m pytest tests/ -q`
on an offline Spark skips the few live-network tests instead of failing them
(`OPENBEAST_SKIP_NETWORK_TESTS=0` opts in; the example.com pair in
`tests/test_fetch_guards.py` still skips when the name is unreachable).
A test that starts a real `chat_server.py` or `artifact_server.py` process
builds its environment with `conftest.server_env()`: the shell's own
`OPENBEAST_*`, `BEAST_*` and `DEN_*` settings (operators, notify, inference
URLs, den, artifact) never reach it, so a conf sourced into the shell cannot
change a result; only the suite's own keys (probe log, eval lock, tool audit
path) are kept, and the test names everything else. Ports come from
`conftest.free_port()`, with one retry on a fresh port. The browser suites
share one Chrome launch rule (`tests/_cdp_pipe.py` `sandbox_off()`): the
sandbox is off for root, `CI=true`, `GITHUB_ACTIONS=true` or
`OPENBEAST_CHROME_NO_SANDBOX=1`.

What the runner reports (since 2026-12-26):

- Every pytest call carries `-rfEs` (failures, errors and skip reasons listed) and, when `pytest-timeout` is importable,
  `--timeout=300`, so a hung den/chat/server test fails by name instead of
  blocking the run. Without the plugin it prints one `WARN: pytest-timeout is
  not installed` line and runs unbounded. The test venv above has it (it is in
  `.github/ci-requirements/test.txt`); a venv made another way, such as
  spark-2's `~/obvenv`, may not: add it with the same `--require-hashes`
  install.
- Each Python file runs once: the named blocks (hydra/instinct, beast-docs,
  onboarding, `test_tools.py`, `test_apps.py`) run by name and the full run
  `--ignore`s exactly those files.
- A shell suite that printed a `SKIP:` line and passed the rest reads
  `PASSED (partial: <why>)` and is listed again before the final banner; one
  with no non-zero pass count is `NOT RUN`. Browser suites without a Chrome or
  Chromium (`CHROME_BIN`) and the node-run tests without `node` are listed
  under `NOT RUN` too.
- The off-mode byte-identity proof of `tests/test_hydra_instinct_wiring.sh`
  runs against the release pinned in `tests/wiring-baseline.ref` (CI reads the
  same file) when this clone has that tag. Its allowlist names each unrelated
  export or reworded doctor line added since that release; a new one makes
  the suite fail until it is named there. A clone without it prints a NOTE
  and the wiring suite reads partial: `git fetch origin tag v1.6.0` (or carry
  the tag in the bundle you clone from offline).

### 3.2 GNU-only suites run on a Spark

Most shell suites are written for GNU coreutils / Linux. Two now also run on
macOS (`test_engines.sh`, which still needs OpenSSL ≥ 3, and
`test_supply_chain.sh`: see "On macOS" below). On the Mac on 2026-11-15,
`tests/test_skill_import.sh` showed 5 BSD-only failures that do not happen on
spark-1. Run single shell suites on a Spark, in a clone, niced and inside a
memory-capped scope. Both Sparks serve a rank of the default model
(DeepSeek-V4.1-Flash-1214-DERISKED runs with about 3.5 GB free per Spark),
so the full `tests/run_tests.sh` is **never** run on a serving Spark: run
it with `scripts/gate.sh --linux` on the Mac or the rig, or on a Spark whose
inference units are stopped ([CONTRIBUTING.md "For maintainers"](../CONTRIBUTING.md#for-maintainers)).
spark-2 is the better host for a single suite: rank 1 is all it runs.

```bash
ssh spark-2.example.ts.net 'git clone -q -b <branch> <addr>:git/openbeast.git ~/ob-test && cd ~/ob-test && source ~/obvenv/bin/activate && systemd-run --user --scope -p MemoryMax=2G -p CPUQuota=100% nice -n 19 bash tests/test_spark_guard.sh | tail -3'
ssh spark-2.example.ts.net 'rm -rf ~/ob-test'          # clean up
```

Clone the branch under test from the hub ([11](#11-developing-with-github-unreachable)),
or from GitHub when online. spark-2's own `~/openbeast` is as old as
spark-1's, so a clone of it tests old code.

Measured on spark-2 on 2026-11-15, at this branch's head, in a clone: see
[9.3](#93-gnu-suites-on-spark-2).

**On macOS (2026-11-18).** With CI off, Max's Mac is the test box. `tests/test_engines.sh` no longer
needs GNU tools: it edits files with `sed -i.bak` (GNU and BSD both take
it), reads modes with `stat -c` or `stat -f`, and shims what macOS lacks into
its own `$T/bin` (`timeout` as a small perl script, `sha256sum` from `/sbin`
or `shasum -a 256`). It falls back to 127.0.0.1 where another 127/8 address
does not answer (macOS), and `OB_ENGINE_UNAME=Linux` lets it run the Linux
host-class detection there. `scripts/engine.sh use` also lost a bash 3.2
crash: an empty `unsets` array under `set -u`. `tests/test_supply_chain.sh`
failed on macOS because `scripts/land-dependabot.sh` took its lock only where
`flock(1)` exists, so a Mac had no single-instance guard at all; it now takes
the same `flock(2)` lock through perl when `flock(1)` is missing, and the
suite checks that a second run is refused. Verified on the Mac (bash 3.2.57):
test_engines.sh 112 passed, test_supply_chain.sh 31 passed.

**One helper for the rest (2026-12-26).** The same stand-ins now live in one
sourced file, `tests/lib/portable.sh` (bash 3.2 safe): `_to SECS CMD`
(`timeout`, then `gtimeout`, then a perl stand-in), `ob_timeout_shim DIR`
(that stand-in written into a sandbox `bin/` for `env -i` runs), `sedi`
(`sed -i.bak`), `_mode` / `_size` / `_inode` (`stat -c` or `stat -f`),
`_setsid CMD &` (python `os.setsid` where `setsid(1)` is missing) and
`_is_pid`, which keeps an empty or 0 pid away from `kill` (`kill 0` signals
the caller's whole process group). A shell suite that uses GNU-only
tools sources it instead of carrying its own copy. A suite that cannot run on
macOS at all says so before it starts anything, with
`ob_skip_suite_env` from `tests/lib/skip.sh`, and `tests/run_tests.sh` then
reports it NOT RUN rather than failed: `test_backends.sh`,
`test_lifecycle.sh` (127/8 loopback aliases, GNU timeout) and
`test_gpu_ops.sh` (`gpu-lease.sh` needs GNU `date -Is`). `test_tier3_harness.sh`
skips when `flock(1)` is missing. Measured on the Mac (bash 3.2.57) on
2026-12-26: `test_job_sh.sh` 55 passed (it did not even parse under bash 3.2
before: an apostrophe in a heredoc inside `$(...)`), `test_ssd_wear.sh` 45
passed. `test_uninstall.sh` and `test_review1027_launcher.sh` now get through
to the end, but still fail on rig-only scripts (`uninstall.sh` weights
accounting and `prune-2026-09-17.sh` under bash 3.2; `stop.sh` sweeps):
run those on the rig.

### 3.3 File area to tests

Run the narrow suites while iterating, then the full set before committing:
`tests/run_tests.sh` (everything, as CI does) or at least
`bash tests/test_scripts.sh` + `python3 -m pytest tests/ -q --ignore=tests/test_apps.py`.

| You changed | Run |
|---|---|
| any `scripts/*.sh`, `start.sh`, `stop.sh`, `bootstrap.sh` | `tests/test_scripts.sh` (syntax, path references, ShellCheck-level checks; also runs `test_lifecycle.sh`, `test_uninstall.sh`) |
| `start.sh` / `stop.sh` supervision, scopes, watchdog | `tests/test_lifecycle.sh`, `tests/test_health_recovery.py`, `tests/test_proc_hygiene.py` |
| `scripts/fetch-weight.sh`, `scripts/verify-weights.sh`, `scripts/lib/filesum.sh` (portable size + sha256: `stat -c` or `stat -f`, then `wc -c`; `sha256sum`, then `shasum -a 256`) | `tests/test_offline_fixes.sh` (§1 includes a macOS-userland case: a stub `stat` without `-c`, no `sha256sum`), `tests/test_review1027_install.sh`, `tests/test_shell_ops.sh` §9 |
| `scripts/lib/conf.sh`, `openbeast.conf` keys | `tests/test_conf_secrets.sh`, `tests/test_escalate_conf.sh`, `tests/test_shell_ops.sh` |
| `scripts/healthcheck.sh`, `scripts/doctor.sh`, `setup-tailscale.sh` | `tests/test_shell_ops.sh`, `tests/test_operator_scripts.sh`, `tests/test_backends.sh`; for `setup-tailscale.sh` also `tests/test_webui_default_admin.py` (never publish an open or default-password WebUI, or a keyless `:8443`; the hydra rule), `tests/test_publish_slot.sh` (the `:8444` mount), `tests/test_tailscale_hostname.sh`, `tests/test_tailscale_raw_inference.sh` (a raw `:8443` mount), `tests/test_chat_unix_login.sh` (`:8445` and `CHAT_LOGIN_FROM`) |
| `scripts/engine.sh`, `scripts/engines/*`, `scripts/lib/engine.sh`, `engine-serve.sh` | `tests/test_engines.sh` (Linux or macOS, 3.2), `tests/test_lifecycle.sh`, `tests/test_engine_basalt.py` (`scripts/engines/basalt.sh`), `tests/test_engine_switch_env.sh` (the switch restarts the stack on the new conf) |
| `scripts/serve.sh`, `scripts/run.sh`, `scripts/serve-instinct-scorer.sh`, `scripts/measure-vram.sh`, the MTP profilers (`scripts/profile-mtp.sh` and its three wrappers), the `run-*.sh` / `serve-*.sh` twins | `tests/test_llama_serving.sh` (hermetic: stub binaries, no GPU or weights) |
| `scripts/gpu-lease.sh`, `scripts/measure-vram.sh`, the `profile-*-mtp.sh` sweeps, `update.sh`'s llama.cpp and image paths | `tests/test_gpu_ops.sh` |
| `scripts/ssd-wear.sh` | `tests/test_ssd_wear.sh` (a stub smartctl) |
| `scripts/opencode-sessions.sh` | `tests/test_opencode_sessions.sh` (a stub opencode) |
| `scripts/serve-*.sh` flags, `scripts/llama.cpp.ref`, `scripts/lib/memscope.sh`, `scripts/engine-gate.sh`, `scripts/tokps.py`, `scripts/engines/maya*` | `tests/test_weight_streaming.sh` (portable; every serve-script flag against the pinned llama.cpp's option list), `tests/test_tokps.py`, `tests/test_engines.sh` (Maya install/stage/gate), `tests/test_lifecycle.sh` (the big-mode scope through `start.sh -d`). Runbook: [WEIGHT_STREAMING.md](WEIGHT_STREAMING.md) |
| `scripts/backends/spark-cluster.sh`, `tensorfold/spark-node.sh`, `vllm/` | `tests/test_spark_cluster.sh`, `tests/test_backends.sh` |
| `scripts/backends/spark-guard.sh` | `tests/test_spark_guard.sh` |
| `scripts/backends/spark-deepseek-pack.sh` | `tests/test_spark_deepseek_pack.sh` |
| `scripts/backends/spark-backup.sh`, `spark-restore.sh`, `pylib/spark_backup.py`, `data/spark-backup.items` | `tests/test_spark_backup.sh` (the copy steps need GNU rsync >= 3: Linux, or `brew install rsync` on a Mac; without it they are skipped) |
| `scripts/backends/spark-model-intake.sh`, `pylib/model_intake.py`, `data/spark-families.json` | `tests/test_spark_model_intake.sh` (portable; the local-revision parity check needs GNU stat), `tests/test_model_inspect.py` |
| `scripts/backends/spark-beast.sh` | `tests/test_spark_beast.sh` |
| `scripts/beast-recipe.sh`, `scripts/backends/beast-recipe.sh`, `pylib/recipe.py`, `data/recipe-engines.json`, `recipes/*` | `tests/test_beast_recipe.py` (portable, stdlib; the grammar, the fit maths, the verdicts, the golden Hy4 launch, dry runs and `--run` against stubs), `tests/test_spark_beast.sh` (`beast-spark <recipe>`) |
| `scripts/backends/spark-hy4-stage.sh`, `scripts/backends/hy4-vllm/` (config, start, stop, memguard, the unit, the vendored image and Hub lists) | `tests/test_spark_hy4.sh` (portable; stubs for docker, ssh, systemctl, systemd-run, hf, rsync), `tests/test_spark_beast.sh` (`beast-spark hy4`), `tests/test_spark_guard.sh` (its rendezvous port) |
| `scripts/backends/spark-fabric-mtu.sh` (fabric MTU 9000, netplan drop-in) | `tests/test_spark_fabric_mtu.sh` (portable; on Ubuntu it also checks the merge against the real `netplan generate --root-dir`) |
| `scripts/backends/spark-os-update.sh` (DGX OS package updates by tier, the sudoers rule) | `tests/test_spark_os_update.sh` (portable; every system command is a fake, nothing on the host is touched) |
| `spark-root-setup.sh`, `tensorfold/install-native.sh` | `tests/test_spark_supply.sh` |
| `scripts/backends/model-*.sh`, `pylib/`, profiles, locks | `tests/test_model_profiles.py`, `test_model_inspect.py`, `test_model_fetch.py`, `test_conformance.py`, `test_use_model.py` |
| `scripts/weights-download.sh`, `scripts/backends/pylib/weights_download.py` | `tests/test_weights_download.py` (a loopback stub Hub, no network; pytest collects it, `tests/run_tests.sh` does not name it) |
| `scripts/clients.sh`, `agents/edge.py` (beast-gate) | `tests/test_clients.sh`, `tests/test_edge.py`, `tests/test_edge_review*.py`, `tests/test_gate_max_tokens.py`, `tests/test_inference_thinking.py`, `tests/test_mediapolicy.py` (`agents/mediapolicy.py`, shared with the router) |
| `scripts/limits.sh`, `agents/gate_limits.py` (live reply cap and thinking default) | `tests/test_gate_limits.py`, `tests/test_beast_slot.py` |
| `scripts/setup-client.sh`, `scripts/client.sh`, `scripts/lib/client_copy.sh` | `tests/test_setup_client.sh`, `tests/test_client_copy.sh` (the client runs from its own copy) |
| `scripts/bundle.sh`, `pydeps.sh`, `fetch-weight.sh`, locks | `tests/test_offline_fixes.sh`, `tests/test_supply_chain.sh`, `tests/test_bundle_manifest.py`, `tests/test_pydeps_lock.py` |
| `agents/mcp_server.py` | `tests/test_mcp_allowlist.py`, `test_tool_server_startup.py`, `test_island.py`, `test_platform_docs_tool.py`, `test_artifact_mcp_tools.py`, `test_lang_reference_tool.py` |
| `agents/island.py` | `tests/test_island.py` |
| `agents/openapi_tools.py` (the `:3001` identity tool server) | `tests/test_identity_server.py`, `test_identity_jwt.py`, `test_toolserver_host_review1009.py` |
| `agents/tools.py`, `agents/runner.py` (**era-hashed**, [4](#4-the-eval-era-rule)) | `tests/test_tools.py`, `test_runner_*.py`, `test_tool_*.py`, `test_fetch_guards.py`, `test_path_guard.py` |
| `agents/apps/`, `scripts/apps.sh` (beast-apps) | `tests/test_apps.py` (its own step; the full run ignores it) |
| `agents/docs/`, `scripts/docs.sh` (beast-docs) | `tests/test_beast_docs.py`, `tests/test_platform_docs_tool.py` |
| `agents/ark/`, `agents/ark/catalog.toml`, `scripts/ark.sh` (beast-ark) | `tests/test_ark.py` (it lints the real catalog, checks repo-pin parity and runs the fake-server round trips), `tests/test_ark.sh` (CLI exit codes, the bare-box `./ark` wrapper) |
| `agents/video_server.py`, `agents/video/` (the page, the clip, picture and enhancement graphs), `scripts/video.sh` (beast-diffusion) | `tests/test_video.py` (a fake engine: no card, no weights, about a minute). The page is one file, so drive a changed page in a browser as well: [BEAST_DIFFUSION.md](BEAST_DIFFUSION.md) |
| `agents/brand/` (the brand kit: tokens, components, glyph, fonts), `scripts/brand-sync.py`, the look of any served page (`agents/video/page.html`, `agents/chat_ui/console.html`, `extensions/dashboard/static/`, the beast-ark index, the transcript export) | `tests/test_brand.py`, after `scripts/brand-sync.py` when the kit changed; then the page's own tests, and the page in a browser at 1440, 1024, 390 and 320 px in both themes: [BRAND.md](BRAND.md) |
| `agents/lang/`, `agents/packs/`, `lang-*.sh` | `tests/test_lang_*.py`, `test_pack_context.py`, `test_zig_pack.py`, `test_escalation_wiring.py` |
| `agents/chat_server.py`, `sessions.py`, `job.sh` | `tests/test_chat_*.py`, `test_sessions.py`, `test_steering.py`, `test_job_sh.sh`, `test_ops_chat_artifact.sh`; with the den mounted also `tests/test_den_api.py` |
| `agents/chat_continue.py` (Continue's chain digest) and the Continue route in `chat_server.py` | `tests/test_chat_continue.py` |
| `agents/den.py`, `agents/den_status.py`, `scripts/den.sh`, `scripts/den/` (beast-den: the tmux holder, the status parser, the local CLI, `tmux.conf`, `den-exec`) | `tests/test_den_status.py` (pure), `tests/test_den_registry.py`, `tests/test_den_holder_conformance.py` (real tmux >= 3.2; skips loudly without it), `tests/test_den_sh.sh` |
| `agents/den_api.py`, the den part of `agents/chat_ui/console.html`, `agents/chat_ui/vendor/xterm/` | `tests/test_den_api.py` (it re-hashes the vendored files against `VENDOR.lock`), `tests/test_den_console_browser.py` (headless Chromium; skips without one) |
| the den keys in `scripts/lib/conf.sh` and `openbeast.conf.example` (`BEAST_DEN`, `DEN_*`) | `tests/test_den_conf.sh` |
| `scripts/lib/den_report.sh` and the den rows of `doctor.sh`, `healthcheck.sh`, `stop.sh`, `start.sh`'s `DEN_MEM_MAX` reserve | `tests/test_den_ops.sh` (portable; stub curl and tmux), `tests/test_beast_slot.py` (`services.den`) |
| `agents/den_spark.py`, `scripts/den-spark.sh`, `scripts/den/systemd/` (beast-den M4: the Spark memory gates, shedder, scopes, drains, the den's units), the `den-*` in-flight cap in `agents/edge.py` | `tests/test_den_spark.py`, `tests/test_den_m4_gate.py` |
| `agents/chat_continue.py`'s `gate` target (`DEN_CONTINUE_TARGET`, D9) | `tests/test_den_continue_target.py`, `tests/test_chat_continue.py` |
| `agents/den_opencode.py`, `scripts/den/opencode-serve`, `agents/den_push.py` (M5: OpenCode's service behind the den gate; D7: iOS push) | `tests/test_den_opencode.py`, `tests/test_den_push.py`, `tests/test_den_m5.sh` |
| `agents/den_isolated.py`, `scripts/den/setup-isolated.sh`, `scripts/den/isolated/` (mode S) | `tests/test_den_mode_s.py` (sudoers through `visudo -c` where it exists), `tests/test_den_holder_conformance_s.py` (a fake sudo) |
| `agents/den_herdr.py`, `scripts/den/herdr.sh`, `scripts/den/herdr-config.toml` (the optional herdr-core holder) | `tests/test_den_herdr.py`, `tests/test_den_herdr_sh.sh`, `tests/test_den_holder_conformance.py` (a fake herdr-core; the real one with `OPENBEAST_TEST_HERDR_LIVE=1`) |
| `scripts/den/install-deps.sh`, `scripts/den/install_deps.py`, `scripts/den/deps.lock.json` (tmux and xterm.js from the ark) | `tests/test_den_install_deps.py` (a real build is opt-in) |
| `agents/eval_lock.py` and where `evals/profile.py` / `evals/campaign.py` take it (D8) | `tests/test_eval_lock.py`, `tests/test_den_eval_interlock.py` |
| `scripts/tailnet/policy-check.py`, `scripts/tailnet/policy.example.hujson`, `scripts/lib/tailnet_policy.sh` and doctor's tailnet-policy rows (D5) | `tests/test_tailnet_policy.py`, `tests/test_tailnet_policy.sh` |
| the device classes and `max-inflight` of `scripts/clients.sh` (`--class`, `class`) | `tests/test_clients.sh` |
| `docs/BEAST_DEN*.md`, `docs/HERDR_BACKEND.md`, `docs/TAILNET_POLICY.md` | `tests/test_den_docs.py` (the map links every den page; no built milestone is marked unbuilt), `tests/test_docs_anchors.py` |
| `scripts/lib/client_chat.py`, the `chat`/`den` areas of `scripts/client.sh`, the chat and den fields of `client_rigs.py` | `tests/test_client_chat.py` (runs the CLI under `/bin/bash`, a fake beast-chat, a stub ssh) |
| `agents/artifact*.py`, `scripts/artifact.sh` | `tests/test_artifact_*.py`, `tests/test_artifact_cli.sh`; a new artifact env knob goes into `ARTIFACT_ENV_CLEARED` in `tests/_artifact_fixtures.py`, the one list every artifact suite clears |
| `agents/hydra*.py`, `scripts/hydra*.sh` | `tests/test_hydra_*.py`, `test_hydra_*.sh` |
| `agents/instinct/`, `agents/router.py` | `tests/test_instinct_*.py`, `test_router*.py` |
| `agents/weather.py` | `tests/test_weather.py` |
| `extensions/dashboard` (`/api/slot`) | `tests/test_beast_slot.py`, `tests/test_dashboard_*.py` |
| `skills/`, `scripts/skill-import.sh`, `IN_HOUSE_SKILLS.txt` | `tests/test_skill_import.sh` (GNU) |
| `evals/` | `tests/test_scoring.py`, `test_suite_stats.py`, `test_fast_suite.py`, `test_eval_*.py`, `test_cache.py`, `test_benchmark_*.py`, `test_board_honesty.py`, `test_leaderboard_eligibility.py`, `test_v5_*.py`, `test_profile_planner.py`, plus `python3 evals/suite_stats.py --check` and `python3 evals/v5_board.py --check` |
| `evals/xharness/` (the outside-harness arms, best-of-k) | `tests/test_xharness.py`, `tests/test_bestofk.py`, `tests/test_bestofk_e2e.py` |
| `evals/ablation.py` | `tests/test_ablation.py` |
| any committed file (the privacy scan, `evals/privacy_scan.py`: no login, home path, tailnet, address or Spark factory name) | `tests/test_privacy_scan.py`, `tests/test_scripts_privacy.py`, or `python3 evals/privacy_scan.py` |
| `evals/audit/` (the failure audit, overflow and capped-turn readers, Basalt logs) | `tests/test_eval_audit_tools.py`, `tests/test_overflow_audit.py`, `tests/test_capped_turns.py`, `tests/test_basalt_log.py` |
| `evals/solve_rate/` | `tests/test_solve_rate_manifests.py` |
| `evals/proxies/` (budget-schedule) | `tests/test_budget_schedule.py` |
| `scratch/tier3_zig_ab.sh`, `scratch/tier3_verdict.py` (the Tier-3 harness) | `tests/test_tier3_harness.sh`, `tests/test_tier3_*.py` |
| `agents/dsml_heal.py`, `agents/schema_inline.py` | `tests/test_dsml_heal.py`, `tests/test_schema_inline.py` |
| `agents/webui_functions/`, the WebUI wiring in `scripts/lib/conf.sh` and docker-compose | `tests/test_webui_*.py` |
| `scripts/configure-webui.sh` | `tests/test_webui_default_admin.py` (the default admin, background tasks, model rows, grants, web search, installing both filters), `tests/test_webui_model_connection.py`, `tests/test_webui_random_seed.py`, `tests/test_webui_thinking_default.py`, `tests/test_weather.py` |
| `scripts/noca.sh`, `openbeast-client noca` (beast-noca) | `tests/test_noca_sh.py` |
| `.github/workflows/*` or a new named test step | `tests/test_ci_workflow.py` |
| docs (`docs/*.md`, `README.md`, `AGENTS.md`): links, the TUTORIALS index, eval counts, the v5 board blocks (board, runs, tokens, efficiency median (IQR), weights, defaults, and Appendix A of `docs/reports/HARNESS_ABLATION_STUDY-2026-12-11.md`: all generated by `python3 evals/v5_board.py --write`, never hand-edited), the ports table | `tests/test_docs_anchors.py`, `tests/test_tutorials_index.py`, `tests/test_suite_stats.py`, `tests/test_beast_slot_ports_doc.py`, `tests/test_v5_board.py`, `python3 evals/suite_stats.py --check` and `python3 evals/v5_board.py --check` (exit 1 on drift), or `scripts/gate.sh --quick` |
| a live surface (only read-only, only on the live box) | `scripts/healthcheck.sh`, `scripts/backends/conformance.sh --model DeepSeek-V4.1-Flash-1214-DERISKED` (the served id of the default; `DeepSeek-V4.1-Flash-1017` after the rollback `beast-spark ds`, `GLM-5.3-Flash-EXL3` after `beast-spark glm`; `beaststatus` or `/api/slot`'s model id says which serves), `tests/test_smoke.sh` (needs a live stack) |
| `scripts/backends/spark-deepseek-prepare-local.sh` | `tests/test_spark_deepseek_pack.sh` (static: the recipe's WORKER, BatchMode ssh, the offline kit check; the swap steps of `spark-deepseek-pack.sh` there need bash >= 4: Linux, or `brew install bash` on a Mac) |
| `scripts/lib/client_rigs.py`, `scripts/client.sh` (rigs, autosync), `scripts/client-e2e.sh` | `tests/test_client_rigs.py` (autosync install/uninstall with launchctl/systemctl stubbed), `tests/test_client_cli.py`, `tests/test_setup_client.sh` |
| `AGENT_PROFILE` / the daily-agent switches in `scripts/lib/conf.sh` (`AGENT_ACT_NUDGE`, `AGENT_VERIFY_DONE`, `AGENT_ENV_BLOCK`, `AGENT_WALL_WARN`, `DIAG_EDIT_HINT`, `LANG_PACK_VARIANT`), `agents/lang/pack_context.py` variants, `chat_server.AGENT_CHILD_KEEP` | `tests/test_agent_profile_conf.sh` (portable; the real conf.sh in `env -i`, then the real readers), `tests/test_agent_profile.py` (the profile equals campaign arm T2; the v3 pin; variant parity), `tests/test_pack_context.py`, `tests/test_escalate_conf.sh`, `tests/test_conf_secrets.sh` (no key is called unknown) |
| `evals/campaign.py` per-model composite (`recommend.composite_by_model`), an arm's `served_model`, `evals/campaigns/*.json` | `tests/test_campaign.py` (§11: DeepSeek runs T2 first, report starts from T2, T unchanged; §12: H_T2 is T2 exactly for Hy4-flash and refuses another model's server), `tests/test_agent_profile.py` |

---

## 4. The eval-era rule

`evals/cache.py` hashes these files into the **eval era**. Every cached and
reported eval result is keyed by it:

```
system-prompt.md   agents/runner.py   agents/tools.py
evals/SUITE_VERSION   evals/HARNESS_VERSION   evals/vlib.py
```

`evals/HARNESS_VERSION` is a pin, not code: its last line is `<version> <fingerprint>`
(`harness9 cd729e38ca1e3030` on 2026-11-19; read the file for today's), where
the fingerprint is the AST of run_eval's agent-shaping and judging code
(`cache.HARNESS_FUNCTIONS` / `HARNESS_CONSTANTS`: the agent's argv, env and
wall cap, fixture setup, the validator, its bootstrap and private build
cache, the leftover sweep, and the toolchain pins). `tests/test_cache.py` fails when the code
and the pin disagree. `evals/vlib.py` is hashed whole, because run_eval
injects it into every validator.

`./scripts/eval-era.sh` prints the era, `--files` shows each file's hash, and
`--check <hash>` exits 1 if it moved.

- **Why it matters.** Rows measured on either side of a change to any of these
  files are **not comparable**. A one-character edit to `tools.py` invalidates
  every cached result and splits a campaign mid-way
  (BEAST_CAMPAIGN_PLAN §1). This is why the island guard is in
  `mcp_server.py`, and why fixes to the runner's web tools wait for "the next
  deliberate era roll".
- **The rule.** Do not edit any of them without Max. **`system-prompt.md`
  and `system-prompt-tools.md` are never edited without Max, full stop.** If a
  fix needs one of them, stop. Write the change up (the file, the diff, the
  reason), and put it in the branch's notes or in `docs/TODO.md`'s "Next era
  roll (checklist)" (one list of everything that waits for the roll) instead. A
  change to run_eval's fingerprinted functions needs a new `HARNESS_VERSION`
  pin, which is the same decision. A new skill therefore ships with
  `prompt_index: false` in its frontmatter, so the generated skill menu in
  `system-prompt-tools.md` does not change and its staleness test still
  passes ([SKILLS_PLAN.md](SKILLS_PLAN.md), "Adding a new skill"); whether
  regenerating that marked block is an allowed exception is an open question
  for Max.
- **Check before committing:**

  ```bash
  git diff --name-only main... | grep -E '^(system-prompt(-tools)?\.md|agents/(runner|tools)\.py|evals/(SUITE_VERSION|HARNESS_VERSION|vlib\.py))$' \
    && echo "ERA FILE TOUCHED — stop and ask Max"
  ```

- **v5.0 is the current suite** (`evals/SUITE_VERSION` = `v5`, the harness
  version in `evals/HARNESS_VERSION`, the manifest `evals/suites/v5.json`). `SUITE_VERSION` and the
  manifest move only when Max rolls the suite; v5.1 is a backlog of twelve
  families, not something to add units to ([10](#10-the-v5-eval-suite-offline-running-it-and-authoring-for-it)).

---

## 5. Git discipline

The `git-discipline` skill is the long form. In short:

- **Branch first.** `git switch -c fix/<topic>` (or `docs/`, `feat/`). Never
  commit to `main`, `offline/main` or any other shared integration branch
  directly. Integration happens by merge.
- **Atomic commits.** One logical change per commit: the fix, its test and its
  doc line together. Two unrelated fixes are two commits.
- **Stage deliberately.** `git add <paths>`, never `git add .` / `-A`. Read
  `git diff --cached` before every commit.
- **Messages.** The subject is imperative and ≤ 72 chars ("Make X do Y", "docs:
  …", "<component>: …"). The body says **why**: what was wrong, what it broke,
  why this fix is at the root. End it with the attribution line the session
  asks for.
- **Never** amend, rebase or force-push a commit that is already pushed to a
  shared branch. Never `--no-verify`.
- **No network?** Push the branch to the hub on spark-1 and merge it into
  the offline trunk there; the whole loop is
  [11](#11-developing-with-github-unreachable). With no network between
  machines at all, carry it as a bundle:
  `git bundle create /tmp/topic.bundle main..fix/<topic>`, then
  `git fetch /tmp/topic.bundle fix/<topic>:fix/<topic>` on the other side.
- **Identity.** Commits need `user.name` and `user.email`. spark-1 has no
  global git identity, so set them in each clone (1.1).
- **Never share the stash.** Other sessions share it. Use a WIP commit on your
  branch instead of `git stash`.

---

## 6. Safety

- **Never print secrets.** Do not `cat openbeast.conf`, key files,
  `~/.config/openbeast/*`, `.run/*.token` or `clients.json`. To show config,
  print key names or filter: `grep -vE 'KEY|TOKEN|PASS|SECRET' openbeast.conf`.
  Never put a secret on argv (it shows in `ps`); scripts take `--api-key-stdin`
  or a `*_FILE`.
- **No install's own names in a commit.** Committed files write `<user>`,
  `~/`, `<tailnet>` / `example.ts.net`, `100.64.10.x` and `spark-aaaa`, never
  the real login, home path, tailnet, address or Spark factory name.
  `python3 evals/privacy_scan.py` (and `tests/test_privacy_scan.py`, which
  `tests/run_tests.sh` runs) scans every tracked file against the
  documented placeholders, plus this machine's `~/.config/openbeast/DEVICES.md`
  values when it has one; it prints the file and line, never the value. A log
  or tool output pasted into a report is the usual way a name gets in:
  replace the home prefix with `~/` before committing it. A new generic
  placeholder goes into the allow lists in `evals/privacy_scan.py`.
- **Read before overwriting.** `read_file` (or `sed -n`) before `write_file`
  on an existing file. Prefer `edit_file` for changes.
- **Back up configs before editing them**:
  `cp X X.bak-$(date +%Y%m%d%H%M)`. This covers `openbeast.conf`, `local.sh`,
  `opencode.json` and `spark.env`. Keep the backup 0600 if the file is.
- **Dry-run first.** `--dry-run` exists on `engine.sh use/install/update/rollback`,
  `spark-cluster.sh`, `apps.sh enable/disable`; every `beast-recipe.sh` step is a dry run unless `--run`; `--print` on `spark-node.sh`;
  `--render` on `spark-guard.sh`; `--dry-run` on `spark-fabric-mtu.sh`;
  `--preflight` on `bootstrap.sh`;
  `setup-tailscale.sh --status`.
- **Live boxes are read-only.** On spark-1 / spark-2 outside a clone, only
  probes: `healthcheck.sh`, `curl …/health`, `systemctl --user status`,
  `journalctl`, `docker ps`, `git status`, `spark-guard.sh --status`,
  `spark-fabric-mtu.sh --status`. Do not
  restart, stop, `docker` anything, rewrite a unit, or change island state
  unless that is the task and Max said so. The pair has ~10 GiB of headroom on
  spark-1: no big builds there.
- **Quote remote ssh commands.** In `ssh host cat ~/x`, the `~` expands
  **locally**. Write `ssh host 'cat ~/x'`. The same goes for `$VAR`, globs,
  `&&` and pipes meant for the remote side.
- **Scope the task.** Name the files the model may touch, and say "do not
  commit / push" when you will review first.

---

## 7. How Claude works on this repo

These are the habits that make changes land cleanly here, written as recipes
the local model (or you) can paste.

**1. Scout before touching anything.** Read the doc for the component first.
Most components have one (`docs/<NAME>.md`), and scripts have a `--help`
that is kept current.

```bash
git log --oneline -15 -- path/to/area          # what changed recently, and why (read the bodies: git show <sha>)
ls path/to/area; grep -rn "SYMBOL_OR_KEY" scripts agents tests docs | head -30
scripts/<thing>.sh --help 2>&1 | head -40
grep -n "^#" docs/<COMPONENT>.md               # the doc's outline, then read the relevant section
```

**2. Reproduce before fixing.** Get a failing test, or a command that shows the
bug, before changing code. If none exists, write the test first
(`test-driven-development`).

```bash
bash tests/test_<area>.sh 2>&1 | grep -E 'FAIL|Results'
python3 -m pytest tests/test_<area>.py -q -x 2>&1 | tail -20
```

**3. Find the root cause, and make the minimal fix there.** Ask why the wrong
value got there, not only where it shows up. Fix it at the source, in the
fewest lines. Do not weaken a test to make it pass unless the test's
expectation is what went stale (then say so in the commit body).

**4. Run the component's tests, then the wide ones.** The narrow suites from the
[3.3 map](#33-file-area-to-tests) first, then `tests/test_scripts.sh` and the
full pytest run. Shell suites go on a Spark.

**5. Verify on the live box, read-only.** For anything operational, show it on
the real system without changing it:

```bash
ssh spark-1.example.ts.net '~/openbeast/scripts/healthcheck.sh | tail -4'
ssh spark-1.example.ts.net 'cd ~/ob-work && scripts/backends/spark-guard.sh --render | head'   # the CLONE's script, render only
```

**6. Write the commit body as WHY.** For example: "the in-house list gained
platform-docs in 24bc0c1 but the test still counted 16, so the suite failed on
every GNU box".

**7. Update the docs in the same change.** If behaviour, a flag, a count or a
path changed, fix the doc that states it, in the same commit or the next one.
`grep -rn` for the old wording across `docs/`, `README.md`, `AGENTS.md` and
`skills/README.md`. `python3 evals/suite_stats.py --check` covers eval counts.

**8. Check for collisions after merges.** Parallel branches merge into
`main` (or, offline, `offline/main`) often; `feat/spark-scale-1-8` was the
integration branch until #156. After a merge, re-run every suite either side
touched, not just yours. Two green branches can merge into a red one: a count
both bumped, a shared helper both changed. Run `git log --merges -5` and
`git diff HEAD~1 --stat` to see what came in.

**9. Say what you did not verify.** "Tested against stubs; VERIFY ON
HARDWARE." This is a line in the doc and in the report, never silence.

---

## 8. Worked example sessions

Each one gives a prompt to hand the local model (via `agent.sh` or opencode),
the command sequence it should run, and what "done" looks like. Give
`--max-iter 40` for anything with a test loop ([9](#9-proof-a-real-run-on-spark-1-2026-11-15)).

### 8.1 Fix a failing shell test on a Spark

> `tests/test_<x>.sh` fails on this Spark with "<the FAIL line>". The network is
> off; do not use web_search or fetch. Reproduce it, find the root cause, make
> the minimal fix (code or a stale expectation, whichever is actually wrong),
> re-run until 0 failed, then show `git diff`. Touch only the files the fix
> needs. Do not commit. Do not spend iterations on git archaeology unless the
> cause is unclear from the code.

```bash
bash tests/test_<x>.sh 2>&1 | grep -E 'FAIL|Results'     # reproduce
grep -n '<string from the FAIL line>' tests/test_<x>.sh   # find the assertion
read_file …                                               # the code under test
git log --oneline -5 -- <file>                            # only if the "why" is unclear
edit_file …                                               # minimal fix
bash tests/test_<x>.sh 2>&1 | grep -E 'FAIL|Results'     # 0 failed
git diff --stat && git diff
```

**Done:** the suite reports `0 failed`, the diff is limited to the cause, and a
WHY-style summary is printed. [9](#9-proof-a-real-run-on-spark-1-2026-11-15) is
this exact session, run for real.

### 8.2 Add a capability to beast-apps' catalog

> Add a capability `<cap>` to agents/apps/catalog.toml for the MCP server
> `<pkg>` (`source = <its repo>`). Use only what the server's README in
> `<a local copy path>` says. Pin an exact version. Write probes with
> actionable `fix` text, gate tools that execute code or touch hardware with
> `ask_tools`/`risk_patterns`, run `scripts/apps.sh validate` and
> `python3 -m pytest tests/test_apps.py -q`, and update the "Seeded entries"
> table in docs/BEAST_APPS.md. Load the app-control skill first.

```bash
sed -n '/^\[capability.android-build\]/,/^$/p' agents/apps/catalog.toml   # copy the shape of a neighbour
edit_file agents/apps/catalog.toml                                       # [capability.X], [server.Y], [probe.Z]
scripts/apps.sh validate
scripts/apps.sh check <cap>        # on the machine that has the app; MISSING with a usable fix is fine
python3 -m pytest tests/test_apps.py -q
edit_file docs/BEAST_APPS.md       # the seeded-entries row, with the date checked
```

**Done:** `validate` passes, `test_apps.py` is green, `check` prints a status
with a fix that names the exact command, and the doc row exists. Offline:
the version pin must come from a local source (a vendored README, an npm cache
`package.json`). If none is available, the model says so instead of guessing.

### 8.3 Add a beast-docs source

> Add a source `<name>` to agents/docs/sources.toml for `<site>` using the
> `<adapter>` adapter (one `[[source]]` block; the key list is at the top of the
> file). Follow docs/BEAST_DOCS.md §3.1 and §2.3: set `requires_ack = true` if
> the site's terms restrict copying (the first sync then needs --accept-terms).
> Add a golden test
> fixture like the existing ones in tests/fixtures/beast_docs/, run
> `python3 -m pytest tests/test_beast_docs.py tests/test_platform_docs_tool.py -q`,
> and add the source to the table in docs/BEAST_DOCS.md.

```bash
grep -n -A3 '^\[\[source\]\]' agents/docs/sources.toml   # existing sources and their shape
ls tests/fixtures/beast_docs/                   # golden inputs/outputs
edit_file agents/docs/sources.toml
write_file tests/fixtures/beast_docs/<name>/…   # a synthetic page in the site's shape
python3 -m pytest tests/test_beast_docs.py tests/test_platform_docs_tool.py -q
./scripts/docs.sh sources | grep <name>
```

**Done:** both suites are green and `docs.sh sources` lists the source. A real
`sync` waits for the network. When there is one, `docs.sh sync <name>
--max-pages 20` on a connected box, then `pack` → `unpack` on the Spark.

### 8.4 Author a v5 eval task and prove it

> Load the eval-task-author skill. Write evals/tasks/<next id>_<slug>.json
> (category <C>, difficulty <D>) whose validation discriminates <the wrong
> answer a model would give>, with "ref_stem" and "dest" declared. Put the
> reference, two plausible wrong solutions, a leak probe and prove.json in
> evals/refs/<id>_<slug>/. Prove it three times and at --scale 2.0, run the
> eval tests and `python3 evals/suite_stats.py --check`. Do not edit
> evals/SUITE_VERSION or evals/suites/v5.json.

```bash
ls evals/tasks | sort -n | tail -3                       # next free id
write_file evals/tasks/<id>_<slug>.json                   # ref_stem + dest declared
write_file evals/refs/<id>_<slug>/<stem>.py               # the reference
write_file evals/refs/<id>_<slug>/wrong_<bug>.py          # x2 at least, one bug each
write_file evals/refs/<id>_<slug>/prove.json              # {"expect": {"wrong_<bug>.py": "<regex>"}}
python3 tests/prove_task.py --unit <id>_<slug>           # run 3 times
python3 tests/prove_task.py --unit <id>_<slug> --scale 2.0
python3 -m pytest tests/test_prove_task.py tests/test_eval_validator_isolation.py -q
python3 evals/suite_stats.py --check
```

**Done:** `PROVEN` on three runs and at scale 2.0, with every arm shown
(ref, wrongs with their failure classes, empty, leak, slow if timed). The
details, and what the prover cannot check for you, are in
[10.4](#104-authoring-a-v5-task-offline). Coordinate the id with any other
author: re-check `ls evals/tasks` after merging.

### 8.5 Update an engine pin offline

> On this closed Spark, install native TensorFold <V> from the staged folder
> /media/usb/tf (made with `engine.sh stage tensorfold --version <V> --platform
> linux-aarch64`). Dry-run first, then install, then show `engine.sh list` and
> the spark.env change. Do NOT restart any rank; print the exact restart steps
> for Max instead.

```bash
scripts/engine.sh install tensorfold --from /media/usb/tf --dry-run
scripts/engine.sh install tensorfold --from /media/usb/tf      # verifies signature + SHA256SUMS offline
scripts/engine.sh list && scripts/engine.sh history tensorfold
git diff scripts/backends/spark.env 2>/dev/null || grep TENSORFOLD_VERSION scripts/backends/spark.env
tensorfold capabilities --json | head
```

**Done:** the new version is installed and pinned, `history` records it, and
`spark.env` names it. The restart plan reads: every rank, the same build, via
`spark-cluster.sh stop/start` (D2), or no restart at all if the recipe (D1) is
what serves. A failed verify leaves the old pin, and the model reports that
rather than retrying unverified. VERIFY ON HARDWARE: `engine.sh` is on both
live checkouts, but no swap has run there yet.

### 8.6 Diagnose a DOWN service from healthcheck

> `scripts/healthcheck.sh` on spark-1 shows `<service>` DOWN. Diagnose it
> read-only: do not restart anything. Report the cause with evidence (log
> lines), the fix, and the exact command for Max to run.

```bash
~/openbeast/scripts/healthcheck.sh
tail -80 ~/openbeast/.run/stack.log
journalctl --user -u openbeast --since '-30 min' --no-pager | tail -40
docker ps -a --format '{{.Names}} {{.Status}}' | head
systemd-run --user --wait --pipe docker info >/dev/null && echo docker-ok   # the docker-group case
free -m | sed -n 2p; ss -ltn | grep -E ':(3000|3001|8888|8090) '
```

Then the model matches the evidence against the troubleshooting table
([SPARK_HYDRA.md G8](SPARK_HYDRA.md#g8-when-x-fails-troubleshooting)).
**Done:** one cause backed by log lines, one fix, and one command. Usually that
is `./scripts/healthcheck.sh --restart`, or `systemctl --user restart openbeast`
for the command center. Nothing was changed.

### 8.7 Fix a doc/code drift

> docs/<X>.md says `<claim>`. Check it against the code (`--help`, grep). If the
> doc is wrong, fix the doc. If the code is wrong, do not change code: write a
> one-paragraph issue in docs/TODO.md with file:line evidence.

```bash
scripts/<tool>.sh --help 2>&1 | grep -n -- '<flag>'
grep -n '<flag>' scripts/<tool>.sh
grep -rn '<old wording>' docs README.md AGENTS.md skills/README.md
```

**Done:** the doc matches `--help`, every other mention is fixed too, and the
change is one commit.

### 8.8 Add a regression test for a reported bug (TDD)

> Bug: <symptom>. Load test-driven-development. Write the smallest test in
> tests/test_<area>.* that fails on the current code for this reason, show it
> failing, make the fix, show it passing, run the area's other suites.

**Done:** the commit contains the red-then-green test and the fix. The body
explains the root cause.

### 8.9 Review a merged branch for collisions

> Load code-review. `git log --merges -3` on feat/spark-scale-1-8: for the last
> merge, list the files both parents changed (`git diff <p1>...<p2> --stat`),
> run the suites for those areas (docs/SELF_DEVELOPMENT.md §3.3), and report
> failures with the commit that introduced each.

**Done:** a list of suites run with their results, and for each failure, the
introducing commit and the conflicting assumption.

### 8.10 Stage an offline artifact and prove it verifies

> On this online Spark, stage the libnccl2 and tailscale debs for an offline
> Spark into ~/stage/debs and prove them with `spark-root-setup.sh --check-debs`
> (no root). Then stage the beast-docs mirror (`docs.sh pack`) and show the
> sha256 file. Do not install anything.

**Done:** `OK: … holds the pinned .debs` and a `.sha256` next to the tarball.

### 8.11 Restore a toolchain from an ark drive, offline

> The ark drive is mounted at /media/$USER/ARK. Restore zig and go into
> ~/ob-work/opt (not ~/.local), verify the drive first, and show
> `zig version` and `go version`. The network is off.

```bash
/media/$USER/ARK/ark verify /media/$USER/ARK --quick        # fast presence check; drop --quick to re-hash
/media/$USER/ARK/ark restore zig --from /media/$USER/ARK --prefix ~/ob-work/opt --bin ~/ob-work/bin --kinds file
/media/$USER/ARK/ark restore go  --from /media/$USER/ARK --prefix ~/ob-work/opt --bin ~/ob-work/bin --kinds file
~/ob-work/bin/zig version && ~/ob-work/bin/go version
```

**Done:** `RESULT: OK`, then `0.16.0` and `go version go1.27.4 linux/arm64`.
If a file is corrupt, restore refuses with exit 1 and names it. Report it,
and do not work around it ([BEAST_ARK.md](BEAST_ARK.md) §11).

---

## 9. Proof: a real run on spark-1 (2026-11-15)

### 9.1 The task

A real, small defect. `tests/test_skill_import.sh` failed on spark-1 (GNU) with
`FAIL: in-house list: 17 names, problems:`. `skills/IN_HOUSE_SKILLS.txt` had
gained `platform-docs` (commit `24bc0c1`), but the test still expected 16, and
`skills/README.md` still said "Currently shipped (16 skills)".

Setup, exactly as recommended above:

- A scratch clone, `git clone ~/openbeast ~/selfdev-scratch`, at `ecf50a2`.
- The live checkout's `agent.sh` with `-w ~/selfdev-scratch --max-iter 25`.
- `--log-file` outside both trees.
- Web tools disabled for the process only (§2's environment: closed
  `SEARXNG_URL`, closed proxy, `OPENBEAST_OFFLINE=true`). The live stack's
  island state was untouched.

The prompt named the reproduce command, the three places to compare, the
constraint "do not change the list unless a skill directory is missing", the
end state ("0 failed"), and "do not commit, do not touch any other file".

### 9.2 What happened

| | |
|---|---|
| Wall time | **68 s** (1m7.7s) |
| Iterations | 25 of 25: **hit the cap before calling `task_done`** |
| Tool calls | 33: `bash` 26, `edit_file` 4, `read_file` 1, `update_plan` 2; **0 `web_search` / `fetch`** |
| Tokens | prompt 266,957, completion 2,070 (prefix cache hits make the prompt side cheap); 0 compactions, 0 API errors |
| Result | **correct.** 4 edits in 2 files: the test's count `16 → 17` (condition, pass message, comment) and `skills/README.md` "Currently shipped (17 skills)", plus a stale "15 in-house descriptions" line in the same file. `Results: 75 passed, 0 failed`, re-checked independently after the run |

The trajectory:

- **Iterations 1-7:** reproduce, read the test, list the skills, read the
  README. These were efficient.
- **Iterations 8-21:** git archaeology. `git log -S`, and `git show` of the
  app-control and platform-docs commits, to learn when the count last moved.
  This was correct reasoning but unnecessary: the cause was already plain from
  the code.
- **Iteration 22:** `update_plan`.
- **Iteration 23:** all four edits.
- **Iteration 24:** test green.
- **Iteration 25:** `git diff`. The budget ran out before `task_done`.

The scratch clone, the log and the run script were deleted afterwards.

**Not in scope, so not fixed by the run:** `AGENTS.md` also said "16 curated
skills". The prompt's "touch no other file" kept the model from fixing it. A
human (or a follow-up task) fixed it in the same docs change as this page.

### 9.3 GNU suites on spark-2

Run in a scratch clone of this branch, niced, on 2026-11-15:

| Suite | Result | Time |
|---|---|---|
| `test_spark_guard.sh` | 32 passed, 0 failed, 1 skipped | 1 s |
| `test_spark_deepseek_pack.sh` | 4 passed, 0 failed, 1 skipped (pack_rev needs GNU stat; 5 of 5 on a Spark) | 1 s |
| `test_spark_beast.sh` | 9 passed, 0 failed | 1 s |
| `test_spark_cluster.sh` | 31 passed, 0 failed | 4 s |
| `test_spark_supply.sh` | 22 passed, 0 failed | <1 s |
| `test_engines.sh` | 61 passed, 0 failed | 64 s |
| `test_backends.sh` | 190 passed, 0 failed | 127 s |
| `test_skill_import.sh` | 74 passed, **1 failed** (`in-house list: 17 names`, the 9.1 defect; the test's fix is code, not landed here) | 4 s |
| `test_clients.sh` | 96 passed, 0 failed | 5 s |
| `test_conf_secrets.sh` | 45 passed, 0 failed | 9 s |
| `test_shell_ops.sh` | 63 passed, 0 failed | 21 s |
| `test_setup_client.sh` | 15 passed, 0 failed | 1 s |

The whole set takes about 4 minutes niced, with the pair serving throughout.

### 9.4 Lessons (folded into §§1-8)

1. **The model fixes real defects in this repo, fast, with no network.** The
   loop of reproduce, compare, minimal edit, re-run, diff is what it does
   naturally when the prompt names the reproduce command and the end state.
2. **Budget 40 iterations for a test loop, not 25.** Or say "skip git history
   unless the code does not explain it". Most of the budget went to archaeology
   (§8.1's prompt now says this).
3. **Run the live checkout's `agent.sh` with `-w` on the clone.** The clone has
   no `openbeast.conf`, so its own `agent.sh` would dial `:8080` (§1.2).
4. **`agent.sh`'s web tools ignore island mode** (era-hashed `tools.py`). Tell
   the model the network is off, and disable them for the process (§2). With
   both done, it made zero web calls.
5. **Scope by file list, and widen it deliberately.** "Touch no other file" was
   safe but left one stale count in `AGENTS.md`. Name the doc files that state
   the same fact (§7 step 7), or allow "and any doc that states the same count".
6. **Verify independently.** Re-run the test and read the diff yourself. "Max
   iterations reached" is not failure, and "task_done" would not have been proof
   either.
7. **The test map matters.** This suite fails for BSD reasons on the Mac and
   passes on a Spark, so the run had to happen on a Spark to be meaningful
   (§3.2).

---

## 10. The v5 eval suite, offline: running it and authoring for it

This section is for the local model on spark-hydra running
and extending the eval suite with the network off. The suite itself is
described in [`evals/README.md`, v5](../evals/README.md#v5--the-current-suite);
this is the operator's and author's path through it.

### 10.1 What you need on the box, and how to get it there offline

The **harness host** is where `run_eval.py` runs. Tools and validators
execute there, not where the model runs, so the harness host needs every
validator toolchain, while the model can be anywhere `--base-url` reaches.

| Need | Why | Offline source |
|---|---|---|
| python >= 3.11 with the test closure | `run_eval.py`, the prover, pytest | the test venv of [3.1](#31-the-right-python), built while online, or a wheelhouse ([SPARK_HYDRA.md H7](SPARK_HYDRA.md#h7-test-and-language-toolchains)) |
| zig **0.16.0** exactly | the six zig units (163_f, 167_f, 168_f, 36_f, 123_f, 122_e) and the pack's pin; `profile.py` preflight refuses any other version | the release tarball, staged with its sha256 (CI pins the same file) |
| go, rustc, gcc/g++ (or clang) | the compiled units | distro packages staged as debs, or rustup's offline installer |
| git | 179 (bisect), and `validator_seal()` reads `git worktree list` | already on every box |
| `sandbox-exec` (macOS) or Landlock / user namespaces (Linux) | solution confinement; without it a confining validator returns `verdict="sandbox"` and fails the unit, never runs it unconfined | the OS |

On 2026-11-15 the Sparks had gcc/g++ only (no zig, go or rust); spark-1 has
had zig 0.16.0 since 2026-12-04 ([§2](#2-what-works-with-the-network-off) is the
current list). A Spark is fine as the harness host for the units whose
toolchain is there; the rest of the suite needs the toolchains staged first. Check with:

```bash
zig version; go version; rustc --version; cc --version | head -1
python3 evals/profile.py --help    # the preflight lists what it checks
```

### 10.2 Running a profile against the local model

```bash
# the pair's default (DeepSeek-V4.1-Flash-1214-DERISKED), four streams, inside
# four hours; the gate URL from $OPENBEAST_SPARK_URL, the key from
# $OPENBEAST_SPARK_API_KEY; the 8192-token per-turn cap set and declared
# (the entry declares no budget: the harness applies that cap):
OPENBEAST_AGENT_MAX_TOKENS=8192 python3 evals/profile.py --model deepseek-v4.1-flash-1214-derisked \
    --reasoning-budget 8192 --budget-h 4 --jobs 4
# one arm, a few units, no leaderboard (a smoke run):
python3 evals/run_eval.py --base-url http://127.0.0.1:8000/v1 --tasks 163,190 --no-cache
```

`--model deepseek-v4.1-flash-1214-derisked` is a `benchmark_all.py` MODELS slug
(`deepseek-v4.1-flash-1017` is the rollback's, `glm-5.3-flash` GLM's; since
2026-12-25). `--budget-h` has no default. A Spark model's measured runs go through
`evals/campaign.py` ([MODEL_CAMPAIGN.md](MODEL_CAMPAIGN.md)), which names the
served model per arm; a bare profile names it with the entry above, or with
`--model-name "<the id beaststatus prints>"` (today
`DeepSeek-V4.1-Flash-1214-DERISKED`; `DeepSeek-V4.1-Flash-1017` after `beastds`)
`--base-url … --api-key-env <VAR>` and `--slots` set to the served stream
count (4 for the default, 8 for 1017), and only runs against the pair while it
is serving that model. `127.0.0.1:8000` needs the TensorFold key
(`--api-key-env` naming a variable that holds the contents of
`~/.config/openbeast/tensorfold-api-key`). Any profile loads the pair for
hours: it is Max's call, never a side effect of another task.

- A profile runs **L0** (bare) on every unit, measures how fast this server
  really is, then fits **L1** (packs, zig only) and **L2** (packs +
  diagnostics + escalation, compiled and shell units) into what is left of
  the budget, cutting L2 in a fixed order if it must. L0 and L1 are never cut.
- Web tools are **off** under `OPENBEAST_EVAL=1`, so an offline run measures
  the same thing as an online one. Do not set `OPENBEAST_EVAL_WEB=record`
  for a board run.
- Results land in `evals/results/eval-<slug>-<arm>-<ts>.json`. The board takes
  only full-suite L0 rows of one era; `scoring.py --rebuild` rescores.

### 10.3 What the harness does to every unit (so you can read a failure)

In order, per unit:

1. **Fixture check and setup.** `setup` runs in a fresh 0700 cwd with
   `PYTHONSAFEPATH=1`. A `/tmp/eval_*` root owned by another uid, a
   symlink, or world-writable is refused.
2. **The agent.** It runs with `OPENBEAST_EVAL=1` (sealed answer key: no
   reads of `evals/tasks`, `evals/refs`, `evals/suites`, in the kernel on
   macOS; web tools off), a per-agent tag in its environment, and on macOS
   a per-agent tag file that its bash sandbox denies.
3. **The sweep.** When the runner exits (or hits its wall cap), every
   process the agent started is frozen and killed, including daemons that
   double-forked into `setsid`, and the sweep then checks that none
   survived. A unit with survivors is **not validated** and fails with
   `Not validated: the agent left processes running that could not be killed`.
   The result row carries `leftovers_killed`.
4. **Validation.** The script reaches the validator on stdin from an
   unlinked file; the validator runs in an empty private cwd with a scrubbed
   environment and a **private build cache** (zig, Go, cargo, XDG; ccache
   off) that is deleted afterwards. A python validator passes only if it
   ran to its end: a solution that exits the validator's process early with
   status 0 fails with `the validator did not run to its end`.
5. **Cleanup**, and every solution process group the validator recorded is
   SIGKILLed.

Failures you will meet, and what they mean:

| Output | Meaning |
|---|---|
| `solution exited 71` | the macOS sandbox refused to start the solution (fixed for relative argv and env launchers; a new one means the validator runs an image the exec rule does not name) |
| `verdict="sandbox"` / `no confinement` | the host cannot confine (no Landlock, no user namespaces); the unit cannot be judged here |
| `Validation timed out (Ns)` | the harness's own validator timeout (30 s x scale), not the validator's limit: an infrastructure result, retried, never banked on the first strike |
| `Not validated: the agent left processes running ...` | an agent process could not be killed (another uid, D state); look at the listed pids |

### 10.4 Authoring a v5 task offline

Load the `eval-task-author` skill (and `eval-variant-porter` for language
variants). The gate is the prover, which needs no model and no network:

```bash
ls evals/tasks | sort -n | tail -3                       # the next free id
# write evals/tasks/<id>_<slug>.json with "ref_stem" and "dest" declared,
# and evals/refs/<id>_<slug>/: the ref, >= 2 wrong_<name>.<ext>, leak.<ext>,
# slow*.<ext> if the validator has its own time limit (every one runs), and prove.json:
#   {"expect": {"wrong_<name>.<ext>": "<regex for the failure class>"},
#    "slow_expect": "<regex>" (or {"slow_<name>.<ext>": "<regex>"}), "leak_expect": "<regex>",
#    "empty_expect": "<regex>", "timed": true|false}
# other correct solutions that must PASS too: pass_<name>.<ext>
# (the prover reads no other key for them)
python3 tests/prove_task.py --unit <id>_<slug>           # every arm, through run_eval's lifecycle
python3 tests/prove_task.py --unit <id>_<slug> --scale 2.0
python3 -m pytest tests/test_prove_task.py tests/test_task_builders.py \
    tests/test_eval_validator_isolation.py -q
python3 evals/suite_stats.py --check
```

**Done** is `PROVEN` on three separate runs (determinism) and at
`--scale 2.0`: the reference passes 3/3 (5/5 when timed) inside the 15 s
validator budget at scale 1, cold compile included; every wrong solution
fails with its declared failure class (never a compile or import error);
an empty submission fails; no oracle-like file is in the fixture; the leak
probe fails (with its `leak_expect` class when declared: declare one, so
a probe that reads nothing and fails on an empty answer is BAD, not a
pass); every slow solution fails by the validator's own limit. Families
whose solutions are directories, shell scripts run in the fixture, or
whose wrongs sit in `bad/` keep their own `evals/refs/<dir>/prove.py`, and
`prove_task.py` delegates to it (also when the ref sits in a subdir and
the prove.py in the unit's top dir, as 178's `arms/`), then runs its
static lint on the unit. `tests/test_prove_task.py` fails if a prove.py is
reached by nothing. A unit generated by a builder (`build_task.py` or
`build.py` in its refs dir) keeps a read-only `--check`, and
`tests/test_task_builders.py` runs it (168's and 173's, with their
`mk_wrongs.py`, in `tests/test_eval_v5_families_a.py`). Wrong arms that
share the reference's code are derived from it by a generator with one
asserted edit each (`mk_wrongs.py`), never copied by hand: a hand copy
misses the next fix to the reference and then differs in two defects.

Rules that the prover cannot check, and the verifiers found broken:

- Run the solution with `vlib.run_solution` in a **separate process** from
  anything that holds answers. Never import it into the validator: it can
  rebind your checks (U4's verifiers did, on 152 and 153).
- Hold the oracle and the seed **in memory**; write only inputs to disk.
- Build compiled solutions with `vlib.start_build({SRC: source}, BUILD, EXE)`
  (a private copy, the compiler the harness pinned before the agent ran, a
  clean env, a native executable required) and run `b.product`, never a
  binary in the fixture dir; do not set a cache dir of your own (the harness
  gives you a private one).
- Run a Python solution with `confine=[work], read_only=vlib.python_runtime(...)`
  from a private copy: the deny-list form has no read-deny on Linux and
  misses a stray copy of a reference on macOS.
- Scale every fixed limit with `vlib.t()`; start no `python -c SRC` child.
- Zig prompts state the contract only (Zig 0.16, entry point, compile
  command). API tutoring (`&fr.interface`, `init.io`, `takeDelimiter`) is
  banned in v5 and the prover rejects it.

A task is not shipped when it is proven: it ships when an **adversarial
verifier** (a second session that tries to pass every unit without solving
it, and re-tests the previous round's fixes) finds nothing open. That is
what kept 12 families out of v5.0 (`evals/README.md`, "v5.1 backlog"). Do
not add a unit to `evals/suites/v5.json` yourself: changing the manifest
changes what the board measures, and that is Max's call.

### 10.5 Prove a shipped unit after a harness change

Any change to `evals/run_eval.py`'s fingerprinted functions, to
`evals/vlib.py`, or to `agents/tools.py` / `runner.py` moves the era
([4](#4-the-eval-era-rule)). Re-prove the suite before claiming nothing
broke:

```bash
python3 tests/prove_task.py --suite v5 --json /tmp/proof.json      # ~1 h on a loaded Mac
```

Run one family at a time when you parallelise by hand: a family's units
share one `/tmp/eval_*` dir, and two provers of the same family at once
corrupt each other (186's and 190's verifiers both hit this).

---

## 11. Developing with GitHub unreachable

GitHub is the source of truth when it is reachable: branches are pushed
there, reviewed as pull requests, and merged into `main` by Max (CI is off;
[CONTRIBUTING.md](../CONTRIBUTING.md#ci-is-off-check-locally-before-merging)).
When GitHub is unreachable, the same loop runs against a **bare repository
on spark-1**, the *hub*, so the Sparks and the Mac can still share
branches, review each other's work and merge it. When GitHub returns, the
Mac carries the result back as ordinary pull requests.

**Status, 2026-11-19 (checked read-only): the hub exists.** It was created
on 2026-11-18 by the 11.2 "While GitHub is reachable" path: `main` and
`offline/main` both at `5c582c18` (#222), `receive.denyNonFastForwards` and
`receive.denyDeletes` set, `origin` = GitHub, `HEAD` = `main`. Its `main` is
behind GitHub's: run "Keep it fresh" (end of 11.2) while GitHub is reachable,
and move `offline/main` up with it while nothing has been merged into it
(the three lines of [11.5](#115-resetting-the-trunk-after-the-sync): two
checks that must print nothing, then `branch -f offline/main main`).
spark-1 still has no `gh` and no GitHub credentials. 11.2 stays below for a
rebuilt spark-1.

### 11.1 The layout

| Thing | Where | Rule |
|---|---|---|
| The hub | spark-1, `~/git/openbeast.git` (bare: no working tree, nothing runs from it) | Never inside `~/openbeast`, which is the live command center |
| `main` in the hub | a copy of GitHub's `main` | **Only ever fast-forwarded from GitHub.** Nobody commits or merges into it offline |
| `offline/main` in the hub | the **offline trunk**: where reviewed offline work is merged | Created from `main`. Only merges land here, never force-pushes |
| Topic branches | `fix/<topic>`, `docs/<topic>`, `feat/<topic>` in the hub | One logical change each, branched from `offline/main` |
| Work clones | `~/ob-work`, `~/ob-<topic>` on either Spark or the Mac | Disposable. All editing and testing happens here |

Why the trunk is separate from `main`: GitHub's `main` keeps moving while
the Sparks are cut off, and only Max merges into it. If the Sparks merged
into their own `main`, the two would diverge and every sync would need a
history rewrite. With `main` kept as GitHub's copy, catching up is always a
fast-forward, and offline work goes back as pull requests like any other.

How each machine reaches the hub:

| From | Remote URL | Path (verified 2026-11-18) |
|---|---|---|
| spark-1 | `~/git/openbeast.git` | local disk |
| spark-2 | `10.100.216.1:git/openbeast.git` | ssh over the fabric. spark-2 → spark-1 ssh works with the existing keys |
| Mac, at home | `spark-1:git/openbeast.git` | ssh through the NVIDIA Sync alias (`spark-aaaa.local`); after a reboot, if mDNS fails, `ssh://<user>@192.0.2.153/~/git/openbeast.git` |
| Mac, away | `spark-1.example.ts.net:git/openbeast.git` | ssh over the tailnet ([SPARK_HYDRA.md F1](SPARK_HYDRA.md#f1-ssh-from-the-mac)) |

Addresses and names in these URLs: `192.0.2.153` and `*.example.ts.net` are
documentation values (the real LAN address and tailnet name are in the
private `~/.config/openbeast/DEVICES.md`), and `<user>` is the login there.
The `10.100.216.x` / `10.100.217.x` fabric addresses are written out on
purpose: they are the point-to-point ConnectX-7 link addresses NVIDIA Sync
gave the pair and reach nothing beyond the cable. The fabric URLs carry no
user because the login is the same on both Sparks, so ssh's default is right
([SPARK_HYDRA.md, Names and addresses](SPARK_HYDRA.md#names-and-addresses)).

None of these paths needs the internet. The LAN and the fabric are enough;
the tailnet keeps working for existing direct connections
([TAILSCALE_OFFLINE.md](TAILSCALE_OFFLINE.md)).

### 11.2 One-time setup

**While GitHub is reachable** (preferred). The repository is public, so
spark-1 can clone it anonymously:

```bash
# on spark-1
mkdir -p ~/git
git clone --bare https://github.com/MaximilianKhan/openbeast.git ~/git/openbeast.git
git -C ~/git/openbeast.git branch offline/main main
git -C ~/git/openbeast.git config receive.denyNonFastForwards true   # nobody can force-push a shared branch
git -C ~/git/openbeast.git config receive.denyDeletes true           # nor delete one by push
git -C ~/git/openbeast.git log --oneline -1 main                       # the commit GitHub's main had
```

A bare clone records GitHub as `origin` but, unlike a normal clone, keeps no
`origin/main` remote-tracking branch: the hub's own `main` *is* the copy.

**Every other path below ends with the same two lines**, so the hub's
`origin` is GitHub (not the Mac, a bundle file or the live checkout) and
"Keep it fresh" works once GitHub is back:

```bash
git -C ~/git/openbeast.git remote remove origin 2>/dev/null
git -C ~/git/openbeast.git remote add origin https://github.com/MaximilianKhan/openbeast.git
```

**Already offline, and the Mac has a current clone.** Create an empty hub,
then push to it from the Mac:

```bash
ssh spark-1 'git init --bare -b main ~/git/openbeast.git &&
  git -C ~/git/openbeast.git config receive.denyNonFastForwards true &&
  git -C ~/git/openbeast.git config receive.denyDeletes true'
cd ~/Documents/projects/openbeast.nosync
git push spark-1:git/openbeast.git origin/main:refs/heads/main origin/main:refs/heads/offline/main
ssh spark-1 'git -C ~/git/openbeast.git remote remove origin 2>/dev/null;
  git -C ~/git/openbeast.git remote add origin https://github.com/MaximilianKhan/openbeast.git'
```

`-b main` makes the hub's `HEAD` name `main`, so clones of it check out
`main` instead of warning about a missing `master`.

**No network between the machines.** Make a bundle on the Mac
(`git bundle create /Volumes/<drive>/openbeast.bundle --all`), carry it, and
on spark-1 run `git clone --bare /media/<drive>/openbeast.bundle ~/git/openbeast.git`,
then the `branch offline/main` and both `config` lines above, then the two
`remote` lines (the clone made the bundle file the hub's `origin`). The
bundle's `main` is the Mac's local `main`: run `git pull --ff-only` on the
Mac before `git bundle create`, or the hub starts behind.

**Last resort: no current copy anywhere.** `git clone --bare ~/openbeast
~/git/openbeast.git` gives the live checkout's committed history only (behind
`main` unless [0](#0-before-going-offline-bring-both-sparks-to-main) was
done, see 1.1). Then the `branch offline/main` and both `config` lines above,
and the two `remote` lines: without them the hub's `origin` is the live
checkout, and "Keep it fresh" would copy the live checkout, not GitHub.
Record the starting commit in the first branch you make.

**Keep it fresh while online.** Before a planned outage, or daily:

```bash
git -C ~/git/openbeast.git fetch origin main:main     # fast-forward only: it refuses if the hub's main diverged
```

If that refuses, someone committed to the hub's `main`. A bare clone has no
`origin/main` to compare with, so compare with what was just fetched:

```bash
git -C ~/git/openbeast.git fetch origin main && git -C ~/git/openbeast.git log --oneline FETCH_HEAD..main   # the hub-only commits
```

Move those commits to a topic branch
(`git -C ~/git/openbeast.git branch fix/<topic> main`), then put the hub's
`main` back on GitHub's with
`git -C ~/git/openbeast.git update-ref refs/heads/main FETCH_HEAD` (a local
ref update, not a push, so `receive.denyNonFastForwards` does not apply),
and only then fast-forward as usual.

### 11.3 The loop: edit, test, commit, share, review, merge

```bash
# 1. a work clone, a topic branch from the offline trunk
git clone ~/git/openbeast.git ~/ob-<topic> && cd ~/ob-<topic>
git config user.name "spark-1 local model"; git config user.email "<the address Max chose>"
git switch -c fix/<topic> origin/offline/main

# 2. edit and test: the narrow suites first (3.3), then the wide ones (spark-2 for GNU suites, 3.2)
# 3. commit: atomic, subject <= 72 chars, body says why (5)
git add <paths> && git diff --cached && git commit

# 4. share: push the topic branch to the hub
git push -u origin fix/<topic>
```

**Review.** A second session (another agent, or a person) reviews the
branch before it is merged, the way a pull request would be reviewed:

```bash
git fetch origin
git log --oneline origin/offline/main..origin/fix/<topic>       # the commits under review
git diff origin/offline/main...origin/fix/<topic>               # the change (three dots: since the branch point)
git diff --name-only origin/offline/main...origin/fix/<topic> | grep -E '^(system-prompt(-tools)?\.md|agents/(runner|tools)\.py|evals/(SUITE_VERSION|HARNESS_VERSION|vlib\.py))$' \
  && echo "ERA FILE TOUCHED: not mergeable offline, it needs Max"
```

Load the `code-review` skill for the review itself. Write the findings
where they travel with the code: as commits on the branch, or in the merge
commit's message. There is no PR to comment on.

**Merge into the offline trunk.** Test the merge result, not just the branch:

```bash
cd ~/ob-<topic>
git fetch origin
git switch offline/main 2>/dev/null || git switch -c offline/main origin/offline/main
git merge --ff-only origin/offline/main                          # catch up with the hub first
git merge --no-ff origin/fix/<topic> -m "Merge fix/<topic> into offline/main" -m "<why, and the review's verdict>"
# re-run the suites for every area either side touched (7, step 8)
git push origin offline/main
```

If the push is rejected as non-fast-forward, someone merged first. Do
**not** force anything. `git fetch origin && git merge origin/offline/main`,
re-test, push again.

**What may not be merged offline:**

- A change to an era file, or to `system-prompt.md` /
  `system-prompt-tools.md` (4). Keep it on its branch with a note for Max.
- A change whose only verification would be on the live pair (a unit, a
  recipe, the gate). Merge the code if its tests pass, and list the hardware
  check under "VERIFY ON HARDWARE" in the merge message.

**Putting offline work live** (only when Max asks, at a quiet moment). The
live checkout's `main` tracks GitHub and must stay a copy of it. Merging the
offline trunk into it would put offline merge commits on `main` that never
reach GitHub (the topics come back as new pull requests with new merge
commits), and every later `git pull` would then need a merge or fail. So the
live checkout moves to its own local branch, `offline-live`:

```bash
cd ~/openbeast && git status --porcelain              # must print nothing: if it does, set it aside first (0.2)
git fetch ~/git/openbeast.git offline/main
git switch -c offline-live FETCH_HEAD                 # the first time; later rounds, on offline-live: git merge --ff-only FETCH_HEAD
systemctl --user restart openbeast                    # makes the commit live; drops gate streams in flight
```

Keep spark-2 on the same commit (same check first: `git status --porcelain`
there must print nothing):

```bash
ssh spark-2 'cd ~/openbeast && git fetch 10.100.216.1:git/openbeast.git offline/main && git switch -c offline-live FETCH_HEAD'
# later rounds: ... && git merge --ff-only FETCH_HEAD
```

The way back to `main` is in [11.5](#115-resetting-the-trunk-after-the-sync),
after the sync.

### 11.4 Syncing back when GitHub returns

From the Mac, which has `gh` and the credentials:

```bash
cd ~/Documents/projects/openbeast.nosync
git remote add hub spark-1:git/openbeast.git          # once
git fetch origin && git fetch hub
git log --oneline --no-merges origin/main..hub/offline/main   # what the offline period produced
```

**One pull request per topic branch** (preferred: each is reviewed and
merged on its own, as usual):

```bash
git push origin hub/fix/<topic>:refs/heads/fix/<topic>
gh pr create --base main --head fix/<topic> --title "<subject>" --body-file /tmp/pr.md
```

If `main` moved and the PR conflicts, resolve it on a local branch with
`git merge origin/main` (not a rebase: the commits already exist on the hub,
and merging keeps them identical, so 11.5's check stays simple). Then run the
local checks of CONTRIBUTING.md, put the results in the PR body, and leave
the merge to Max.

**Or one pull request for the whole trunk**, when the topics depend on each
other: `git push origin hub/offline/main:refs/heads/offline/sync-$(date +%Y%m%d)`
and a PR from that branch.

### 11.5 Resetting the trunk after the sync

Once the pull requests are merged on GitHub, bring the hub's `main` up to
date and check that nothing on the trunk is missing from it:

```bash
# on spark-1
git -C ~/git/openbeast.git fetch origin main:main
git -C ~/git/openbeast.git log --oneline --no-merges main..offline/main   # must print nothing
git -C ~/git/openbeast.git cherry -v main offline/main | grep '^+'        # also nothing: "+" = not in main in any form
git -C ~/git/openbeast.git branch -f offline/main main                    # start the next offline period from main
git -C ~/git/openbeast.git branch -d fix/<topic>                          # each merged topic branch
```

If either check prints a commit, that work did not reach GitHub. Do not
reset the trunk until it has.

**Then the live checkouts go back to `main`**, if offline work was put live
(11.3). Only after both checks above printed nothing: `offline-live` holds
the offline merge commits, which `main` never gets, so `git branch -D` (not
`-d`) is needed, and it is safe only because the checks proved every topic
commit is on GitHub.

```bash
# on spark-1, then the same on spark-2 (ssh spark-2 '...')
cd ~/openbeast && git status --porcelain              # must print nothing (0.2)
git switch main && git pull --ff-only && git branch -D offline-live
systemctl --user restart openbeast                    # spark-1 only: make it live
```

### 11.6 Without any network between machines

Bundles carry branches on a drive. A bundle is verified against the
receiving repository, so run `verify` inside one:

```bash
# source machine
git bundle create /media/<drive>/ob-$(date +%Y%m%d).bundle offline/main fix/<topic>
# target machine
git -C ~/ob-work bundle verify /media/<drive>/ob-<date>.bundle
git -C ~/ob-work fetch /media/<drive>/ob-<date>.bundle 'refs/heads/*:refs/remotes/usb/*'
git -C ~/ob-work log --oneline usb/offline/main -3
```

To feed a bundle into the hub: fetch it into a work clone as above, then
`git push origin usb/fix/<topic>:refs/heads/fix/<topic>`.

### 11.7 What does not work offline, and what to do instead

| Online habit | Offline |
|---|---|
| `gh pr create`, PR review comments | review in a second session (11.3); findings as commits or in the merge message |
| `gh pr merge --admin` into `main` | merge into `offline/main` on the hub; `main` waits for GitHub |
| `git clone https://github.com/...` of the branch under test | `git clone <addr>:git/openbeast.git` |
| `pip install`, `apt`, `docker pull` | staged wheelhouses, debs, images ([SPARK_HYDRA.md H](SPARK_HYDRA.md#h-fully-offline-operation), [PYTHON_OFFLINE.md](PYTHON_OFFLINE.md)) |
| `web_search`, `fetch`, upstream docs | the repo's docs, `--help`, `scripts/docs.sh` mirrors, `language_reference` (2) |

The git commands in 11.2 to 11.6 were exercised on 2026-11-18 against
throwaway repositories on the Mac (git 2.54): clone from a bare hub, topic
branch, `--no-ff` merge into `offline/main`, a GitHub-side change meanwhile,
pushing the topic branch to a second remote, fast-forwarding the hub's
`main`, and a bundle. A second pass the same day exercised the fixes: the
offline `init --bare -b main` hub with `receive.denyDeletes` (a branch
deletion by push is refused), the `remote remove` / `remote add origin` lines
on the offline, bundle and bare-clone hubs (each then fast-forwards `main`
with `fetch origin main:main`), the `FETCH_HEAD..main` recovery after a
commit on the hub's `main`, two live checkouts moved to `offline-live`
across two offline rounds, the topics merged on the "GitHub" side as new
merge commits, 11.5's checks printing nothing, and both live checkouts back
on `main` with `git pull --ff-only`; and 0.2's set-aside block against a
checkout with modified and untracked files, after which `git pull --ff-only`
went through. The Sparks run git 2.43, which has every command used
here. The hub was created on spark-1 on 2026-11-18 (status at the top
of 11); the ssh URLs in 11.1 were verified as ssh paths, not yet as git
remotes against it.
