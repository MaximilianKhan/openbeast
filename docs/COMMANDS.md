# Commands cheat sheet

[All guides](README.md) · [Client](#1-mac-client) · [Four Sparks](#four-spark-profiles) · [Status and logs](#2-spark-1-status-and-logs-read-only) · [Tests](#8-tests-and-lint) · [Recovery](#14-emergency-recovery)

The commands people and agents run when working on OpenBeast, grouped by
where they run. Every command here was taken from a script's `--help`, its
source, or a runbook that was checked against the source (first on
2026-11-18; the serving sections re-checked on 2026-12-25 against
`scripts/backends/spark-beast.sh` and [SPARK_HYDRA.md](SPARK_HYDRA.md)). When
a command changes state on a live box, the line says so. When a flag is not
listed here, run the script's `--help`; it is kept current.

The machines, by name (details in [SPARK_HYDRA.md §0](SPARK_HYDRA.md#0-the-pair-at-a-glance)):

| Name | What it is | Repo checkout |
|---|---|---|
| **Mac** | Max's MacBook, a client (`openbeast-client`, opencode) and the dev box with GitHub access | `~/Documents/projects/openbeast.nosync` (any clone works) |
| **spark-1** | DGX Spark, head of the pair: rank 0, the command center, beast-gate | `~/openbeast` is the **live command center**: read it, never edit it |
| **spark-2** | DGX Spark, worker: rank 1 of the serving model, no other OpenBeast service | `~/openbeast` (reference copy); not a test box while it serves ([§8](#8-tests-and-lint)) |
| **beast** | the RTX 5090 llama.cpp rig (offline on the tailnet on 2026-11-18) | `~/Documents/openbeast` (the path BEAST_ISLAND.md's aliases use; not re-checked) |

Conventions used below:

- `ssh spark-1 '…'` from the Mac. **Quote the remote command**: unquoted, the
  Mac's shell expands `~`, `$VAR` and globs before ssh sends them.
- From spark-1, `ssh spark-2` reaches the worker over the fabric
  (10.100.216.2, the NVIDIA Sync alias). From spark-2, spark-1 is
  `10.100.216.1`.
- `PY=~/.local/opt/openbeast-gate/venv/bin/python` on the Mac (the gate venv:
  `scripts/gate.sh --setup` makes it; the eval python is `$OPENBEAST_EVAL_PY`
  after `eval "$(./scripts/eval-host.sh env)"`). On spark-2 the
  test venv is `~/obvenv` (pytest 9.0.3, Python 3.12.3). **spark-1 has no
  pytest** (checked 2026-11-18).
- **Live box rule.** On spark-1 and spark-2, outside a scratch clone, run only
  read-only probes unless the task is an operation and Max asked for it. Every
  line marked **CHANGES STATE** stops or restarts something people may be using.

Contents:
[1. Mac client](#1-mac-client) ·
[2. spark-1: status and logs](#2-spark-1-status-and-logs-read-only) ·
[3. spark-1: start, stop, switch](#3-spark-1-start-stop-switch-changes-state) ·
[4. spark-1: DeepSeek packs](#4-spark-1-deepseek-packs) ·
[5. spark-1: the command center](#5-spark-1-the-command-center) ·
[6. spark-2](#6-spark-2) ·
[7. The local model as a developer](#7-the-local-model-as-a-developer) ·
[8. Tests and lint](#8-tests-and-lint) ·
[9. Git and PRs, online](#9-git-and-prs-online) ·
[10. Git, offline](#10-git-offline) ·
[11. Evals and campaigns](#11-evals-and-campaigns) ·
[12. Benches](#12-benches) ·
[13. Docs, mirrors and offline material](#13-docs-mirrors-and-offline-material) ·
[14. Emergency recovery](#14-emergency-recovery)

---

## Four-Spark profiles

Use `beast-spark-profile status` to check the ring. Preview with `beast-spark-profile balanced`. [Installation](MIA4.md#serving-profiles) · [restart precautions and measurements](SPARK_PROFILES.md)

## 1. Mac client

On a [configured v2 controller](BEAST_OPERATOR_V2.md#daily-use-with-codex),
run `bop on` and approve, then launch `codex`. Use `bop status` to inspect
live work, history and paired trials. Use `bop status --once` for a snapshot,
[`bop plan` and `bop compare`](BEAST_OPERATOR_V2.md#measure-delegation) to measure delegation,
and `bop off` to cancel operator work across the broker.
[Install the shortcut for your shell](BEAST_OPERATOR_V2.md#install-the-bop-shortcut).

The [legacy v1 text client](BEAST_OPERATOR.md) is a separate controller
client. After configuring its private allowlist, check available streams
with `BEAST_OPERATOR=true ./scripts/beast-operator.sh capacity`.
Use `run` for a JSON array on stdin or `mcp` for a persistent stdio session.
In v2, [submit --rolling and assess](BEAST_OPERATOR_V2.md#rolling-queues-and-individual-review)
let you queue up to 16 independent briefs and review individual answers.

Client mode is installed by `scripts/setup-client.sh`; the CLI is
`~/.local/bin/openbeast-client` (a symlink to `scripts/client.sh`).
Details: [SPARK_HYDRA.md §F2](SPARK_HYDRA.md#f2-client-mode-one-or-several-rigs), [BEAST_SLOT.md](BEAST_SLOT.md).

```bash
openbeast-client status                  # client doctor: env, venv, tailnet, rig endpoints, beast-slot view, opencode wiring
openbeast-client rigs                    # every registered rig, reachability and health; * = active
openbeast-client use spark-hydra         # switch opencode, tools and search to the Spark pair (refuses a down rig)
openbeast-client use beast               # switch to the 5090 rig
openbeast-client limits                  # per rig: context window, the reply cap opencode sends per model call, what a capless request gets
openbeast-client output-limit 16k        # set that reply cap for the active rig (or: output-limit N <rig>; 'default' = 32,768); restart opencode
openbeast-client refresh-config          # re-sync the opencode model catalog only
openbeast-client version                 # which release + commit this client runs (offline); status warns when the rig's differs
openbeast-client update --no-pull        # refresh deps + catalog after updating the checkout yourself (offline: from a bundle)
openbeast-client relocate                # move a client that still runs from its clone to its own copy,
                                         #   ~/.openbeast-client/repo (update does it by itself; needed by hand only
                                         #   when the clone has uncommitted changes). New installs start on the copy
openbeast-client agent "<task>"          # a CLI agent HERE against the rig's model (files and shell act on the Mac)
openbeast-client search up|down          # the local SearXNG container
openbeast-client autosync install        # every 30 s (launchd on macOS, a systemd user timer on Linux) re-sync
openbeast-client autosync status         #   opencode.json when the active rig switches models, so the model name and
openbeast-client autosync run            #   context window follow; `run` = one check now. setup-client.sh installs it
openbeast-client autosync uninstall      #   by default (OPENBEAST_AUTOSYNC=0 skips it, #215); since #218 it runs from a
                                         #   copy in ~/.openbeast-client/autosync (macOS TCC). Log: ~/.openbeast-client/autosync.log
scripts/client-e2e.sh                    # end-to-end check of client mode against the active rig (step d switches rigs and back)
```

```bash
cd <project> && opencode                 # pick an openbeast-rig/<model> (the active rig) or openbeast-<rig>/<model>
curl -fsS https://spark-1.example.ts.net:8444/api/slot | python3 -m json.tool | head -30   # what the pair serves
```

[Oh My Pi](OMP.md) on an enrolled client

```bash
openbeast-client omp install
openbeast-client omp doctor
openbeast-client omp enable-metrics      # also initialize standalone OMP display settings
openbeast-client omp -p 'Reply with ready.'
openbeast-client omp --read-only
openbeast-client omp --vision             # SearXNG, OpenBeast MCP, project tools and images
openbeast-client omp --no-web             # omit web search and fetch
openbeast-client omp --agents 2           # optional native helpers if three streams are free
openbeast-client omp --minimal            # original four tools
openbeast-client omp --rig <name>
openbeast-client omp --continue
openbeast-client omp --yolo               # --auto-approve, one trusted session only
```

beast-noca from the Mac: NVIDIA NOCA, a computer-use agent, driving an isolated
VM on our models ([BEAST_NOCA.md](BEAST_NOCA.md)). Changing commands are dry
runs without `--run`:

```bash
openbeast-client noca key --api-key-stdin                   # once: the mac-noca gate key (clients.sh enroll mac-noca on the rig)
openbeast-client noca install --run                         # once: pinned NOCA CLI, cosign, multipass
openbeast-client noca doctor                                # what is missing; whether the model accepts screenshots
openbeast-client noca up --run                              # Docker, gateway, router → gate, VM, sandbox, link, probe
openbeast-client noca run "Describe the desktop. Change nothing."   # waits; exit 3 = the agent asks you something
openbeast-client noca down --run
```

beast-chat and beast-den from the Mac ([BEAST_DEN.md §11](BEAST_DEN.md#11-the-client-cli)).
The rig must run beast-chat (and, for `den`, `BEAST_DEN=true`, off by
default). Each area uses its own 0600 key file, never the inference key:

```bash
openbeast-client rig add spark-hydra --chat-key-stdin       # once: a chat-scoped device key (paste it, then Enter)
openbeast-client rig add spark-hydra --den-key-stdin        # once: a den-read (or den) key
openbeast-client rig add spark-hydra --ssh spark-1          # once: an ssh alias from ~/.ssh/config, for den attach
openbeast-client chat ls                                    # sessions on the active rig (--rig R for another)
openbeast-client chat show <session-id>
openbeast-client chat continue <session-id> "now add a test"   # a follow-up turn for a FINISHED agent: dry run, then
                                                            #   asks; --yes starts the shown plan, --dry-run never starts
openbeast-client den ls --all                               # den terminals on every registered rig (metadata only)
openbeast-client den attach <tid> -r                        # ssh -t to the rig's scripts/den.sh attach; -r observes only
openbeast-client rig add spark-hydra --chat-url http://127.0.0.1:18445   # WAN down: after an ssh -L to the
                                                            #   rig's beast-chat TCP port (BEAST_DEN.md §13); 'none' = back
```

After the pair switches models (`beastdsd` / `beastds` / `beastglm`), a client without
autosync keeps showing the old model until `openbeast-client use spark-hydra`
or `refresh-config` runs.

Raw API through beast-gate (the device key lives in a 0600 file; it is never
put on argv by the scripts, and the `$(cat …)` here keeps it out of history):

```bash
curl -s https://spark-1.example.ts.net:8443/v1/chat/completions \
  -H "Authorization: Bearer $(cat ~/.config/openbeast/spark-hydra-gate.key)" \
  -H 'Content-Type: application/json' \
  -d '{"model": "DeepSeek-V4.1-Flash-1214-DERISKED", "messages": [{"role": "user", "content": "hello"}]}'   # the default; DeepSeek-V4.1-Flash-1017 after beastds, GLM-5.3-Flash-EXL3 after beastglm
```

Per request, `"chat_template_kwargs": {"enable_thinking": false}` turns
thinking off; the gate's default is on (`INFERENCE_THINKING=on`).

---

## 2. spark-1: status and logs (read-only)

```bash
~/openbeast/scripts/healthcheck.sh                      # expect "All 10 services healthy" + the unified-memory line
~/openbeast/start.sh status                             # what is running (pids)
~/openbeast/scripts/doctor.sh                           # config / security / supply-chain / health fix-list
python3 ~/openbeast/agents/island.py status             # online or islanded, and why
~/.local/bin/beast-spark status                         # FIRST: the selection, every inference unit, the id :8000 serves
systemctl --user is-active beast-recipe-dsv41-1214d deepseek-v41-inference spark-hydra-inference openbeast
systemctl --user is-enabled deepseek-v41-inference spark-hydra-inference   # "enabled" = 1017 or GLM selected for boot
ls -l ~/.config/systemd/user/default.target.wants/ | grep beast-recipe     # the default's boot selection: a link (a recipe unit has no [Install], so is-enabled does not apply)
systemctl --user list-unit-files --no-pager | grep -E 'openbeast|deepseek|spark|hydra'
curl -fsS --max-time 3 http://127.0.0.1:8000/health    # backend readiness (no key needed for /health)
curl -s -H "Authorization: Bearer $(cat ~/.config/openbeast/tensorfold-api-key)" http://127.0.0.1:8000/v1/models
docker ps --format '{{.Names}} {{.Image}} {{.Status}}'  # dsv41-1214d-mul1-tf (the default), dsv41-1017-exl3-tf (1017, after beastds) or glm53-flash-tf (GLM), open-webui, searxng
tailscale serve status                                  # what is published on the tailnet (:443, :8443-:8447, :8889)
ss -ltn | grep -E ':(3000|3001|3002|3003|3004|8000|8090|8443|8888) '
free -m | sed -n 2p                                     # unified memory: watch "available"
```

[beast-watch](BEAST_WATCH.md) from a phone or desktop on the permitted tailnet.
For a four-Spark ring, open `#/nodes` for aligned GPU histories, or tap a
numbered hop on `#/` to inspect its two paths. [Ask beast-watch](BEAST_WATCH.md#ask-beast-watch)
is optional and requires a private socket and a dedicated inference key.

For the paired installation, open
`https://spark-1.example.ts.net:8447` (spark-1 and spark-2). The home
page is the verdict, model, tok/s, requests, KV, latency, one power figure,
gate, services, alerts and a tile per node; each opens a page:
`#/serving`, `#/nodes/spark-2`, `#/power` (GPU rail per Spark, the pair's
total, 1 min-24 h averages, trend, chart), `#/gate`, `#/services`,
`#/tools`, `#/events`, `#/history` (deep links work, e.g.
`https://spark-1.example.ts.net:8447/#/nodes/spark-2`).
The rig's is `https://beast.example.ts.net:8447` (its power: board +
CPU package). Its JSON:

```bash
curl -s http://127.0.0.1:3002/api/cluster | python3 -m json.tool   # head and peers, plus ring.edges and ring.inventory when configured
curl -s http://127.0.0.1:3002/api/status  | python3 -m json.tool   # serving, gate, services, events
curl -s http://127.0.0.1:3002/api/cluster | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["power"]["cluster"], indent=1))'   # watts now, window averages, trend
curl -s 'http://127.0.0.1:3002/api/power?window=1h' | python3 -m json.tool | head   # the chart series (15m, 1h, 6h, 24h)
curl -s 'http://127.0.0.1:3002/api/serving?window=1h' | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["detail"], indent=1))'   # TTFT / e2e percentiles, spec-decode acceptance, prefix cache
curl -s 'http://127.0.0.1:3002/api/node/spark-2?window=6h' | python3 -m json.tool | head   # one node's history (404: not a configured node)
curl -s http://127.0.0.1:3002/api/alerts | python3 -m json.tool    # active alerts + every DASHBOARD_ALERT_* threshold in force
curl -s 'http://127.0.0.1:3002/api/events?kind=alert&limit=20' | python3 -m json.tool   # the persisted event log
curl -s http://127.0.0.1:3002/api/daily | python3 -m json.tool | head -40   # last 24 h, daily rollups, model swaps
curl -s 'http://127.0.0.1:3002/api/history?metric=serve:tok_s,gate:rpm&window=24h' | python3 -m json.tool | head   # any stored series (no metric: the catalogue)
curl -s http://127.0.0.1:3002/api/slot                             # the beast-slot contract clients read
nvidia-smi --query-gpu=power.draw,power.draw.instant,power.draw.average,enforced.power.limit --format=csv   # the raw GPU power the page reads
# Power history: .run/dashboard-power.json (5 s slots for 1 h, 1 min for 24 h). Cost line: DASHBOARD_KWH_PRICE=0.30 in openbeast.conf
# Metric history: .run/dashboard-history.json (5 s / 1 h, 1 min / 24 h, 15 min / 7 d). Events, swaps, daily rollups: .run/dashboard-log.json
# Alert thresholds: DASHBOARD_ALERT_GPU_TEMP_C=85, ..._MEM_FLOOR_GIB, ..._STALL_S=300, DASHBOARD_ALERTS_OFF=disk (openbeast.conf; extensions/README.md)
~/openbeast/scripts/ext.sh restart dashboard   # CHANGES STATE, but only the dashboard: safe during evals
```

`beaststatus` (= `~/.local/bin/beast-spark status`, installed on spark-1
since 2026-11-17) shows the selected model and pack, the three units, what
`:8000` serves, and the DeepSeek pack `beastds` would select, in one go.

Logs. Follow the unit `beaststatus` reports as serving; today that is the
default's recipe unit `beast-recipe-dsv41-1214d`:

```bash
journalctl --user -fu beast-recipe-dsv41-1214d          # the default (DERISKED): rank 0 + the recipe's start.sh (Ctrl-C exits)
journalctl --user -fu deepseek-v41-inference            # the same for DeepSeek-V4.1-Flash-1017, after beastds
journalctl --user -fu spark-hydra-inference             # the same for GLM, after beastglm
docker logs -f dsv41-1214d-mul1-tf                      # the default's rank 0 container (1017: dsv41-1017-exl3-tf; GLM: glm53-flash-tf)
ssh spark-2 'docker logs -f dsv41-1214d-mul1-tf'        # rank 1 container (quote it; the same names as rank 0)
tail -f ~/openbeast/.run/stack.log                      # the command center's supervisor
journalctl --user -u openbeast --since today
tail -20 ~/openbeast/.run/supervisor-heal.log           # what the supervisor restarted by itself
```

Firewall and fabric (read-only modes):

```bash
sudo ~/openbeast/scripts/backends/spark-guard.sh --status       # nftables table; without sudo it prints "loaded: unknown"
~/openbeast/scripts/backends/spark-fabric-mtu.sh --status       # MTU per fabric port (9000 since 2026-11-17)
~/openbeast/scripts/setup-tailscale.sh --status                 # read-only mount table
```

OS updates on a Spark ([SPARK_HYDRA.md §G10](SPARK_HYDRA.md#g10-os-updates-spark-os-update)); never a bare `sudo apt upgrade` over ssh:

```bash
~/openbeast/scripts/backends/spark-os-update.sh plan            # read-only: what would change, by class; is the GPU in use
~/openbeast/scripts/backends/spark-os-update.sh verify          # read-only: driver, docker, tailscale, holds after an update or reboot
~/openbeast/scripts/backends/spark-os-update.sh status          # read-only: the last run and its log
sudo ~/openbeast/scripts/backends/spark-os-update.sh apply --tier quiet   # CHANGES STATE: the packages safe beside a running model
sudo ~/openbeast/scripts/backends/spark-os-update.sh apply --tier full    # CHANGES STATE: everything; refuses while the GPU is in use
sudo ~/openbeast/scripts/backends/spark-os-update.sh reboot               # CHANGES STATE: refuses while the GPU is in use
```

Never print secrets. To show configuration, filter:
`grep -vE 'KEY|TOKEN|PASS|SECRET' ~/openbeast/openbeast.conf`.

---

## 3. spark-1: start, stop, switch (CHANGES STATE)

The pair serves one model at a time. Three can be **selected** (started at boot):
**DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)**, **the default since
2026-12-20** (Max): the adopted recipe `dsv41-1214d` (unit `beast-recipe-dsv41-1214d`, model id
`DeepSeek-V4.1-Flash-1214-DERISKED`, Mia's 1214 recipe v1.6.1 (since 2026-12-24) in `~/openbeast-recipes/dsv41-1214d-mia`,
524,288-token window, four streams, session cache on, thinking on; measured on recipe v1.6.1 at 64/71
under T2 (DS1214D-T2-H11-CACHE-V161, 2026-12-24), on v1.5.2 at 65/71 (DS1214D-T2-H11-CACHE-V152), on v1.4.1 at 65/71 (the ranked row) and on v1.4.2 at
63/71 under T2 and 67/71 at four times the wall);
**DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)**, **the rollback** (unit
`deepseek-v41-inference`, model id `DeepSeek-V4.1-Flash-1017`, 524,288-token window, eight streams;
the default 2026-11-18 to 2026-12-20; 65/71 with `AGENT_PROFILE=deepseek-best`, its ranked row DS-T2,
SCORE 94.9); and **GLM-5.3-Flash** (unit `spark-hydra-inference`, model id `GLM-5.3-Flash-EXL3`,
1,048,576-token window, the staged alternative). Both DeepSeek variants use
`AGENT_PROFILE=deepseek-best` (§5). `beastup` with nothing selected picks the default
(DeepSeek-V4.1-Flash-1214-DERISKED; 1017 on a Spark where the recipe `dsv41-1214d` is not adopted).
"Selected" means the unit that starts at boot: DeepSeek-1017's or GLM's when enabled, the DERISKED
recipe's when `~/.config/systemd/user/default.target.wants/` links it (a recipe unit has no
`[Install]` section; `beastdsd` makes the link, `beastds` / `beastglm` remove it). Finish or warn
about in-flight requests first: a switch or restart drops every generation in progress.

**beast-spark is the one switch path.** Its aliases are in spark-1's
`~/.bashrc` and need an interactive shell:

```bash
beastup        # beast-spark up:   stop the non-selected models if they run, start the selected one, wait until
               #                   /v1/models lists ITS id, then the command center
beastdown      # beast-spark down: stop the command center and every inference unit (boot selection kept)
beastdsd       # beast-spark dsd:  THE DEFAULT: serve DeepSeek-V4.1-Flash-1214-DERISKED (the recipe dsv41-1214d;
               #                   the model that served comes back on failure), then make it the boot selection
               #                   (its unit linked into default.target.wants; 1017's and GLM's units disabled)
beastds        # beast-spark ds:   THE ROLLBACK: DeepSeek-V4.1-Flash-1017 (stop GLM or the DERISKED recipe, select
               #                   the -v2 pack unless ~/.config/openbeast/beast-spark.env says otherwise, activate
               #                   (canary + conformance), enable it for boot, drop the DERISKED boot link);
               #                   GLM or DERISKED comes back on failure
beastglm       # beast-spark glm:  switch to GLM-5.3-Flash, the alternative (and select it for boot)
beasthy4       # beast-spark hy4:  serve Hy4-flash (NVFP4, vLLM TP2) for now; never the boot selection.
               #                   Stops DeepSeek/GLM, waits for Hy4-flash-NVFP4, sets INFERENCE_BACKEND=vllm + INFERENCE_MODEL;
               #                   the previous model comes back on failure. beastup / beastdsd / beastds go back
beaststatus    # beast-spark status
```

**Hy4-flash (NVFP4, vLLM TP2), staged** (on spark-1, from `~/openbeast`;
`docs/SPARK_HYDRA.md` "Hy4-flash (NVFP4, vLLM TP2): measured"). Everything
defaults to a dry run; the EXL3 pack `~/Documents/LibertAIDAI-Hy4-flash-EXL3-4bpw`
is kept and never touched:

```bash
scripts/backends/spark-hy4-stage.sh                                   # the plan + what is staged (writes nothing)
scripts/backends/spark-hy4-stage.sh --run --only weights,verify,mirror   # capped scopes: safe while DeepSeek serves
scripts/backends/spark-hy4-stage.sh --run --only image,save,ship      # docker steps: between models (or --while-serving)
scripts/backends/spark-hy4-stage.sh install                           # runtime + unit, daemon-reload, nothing enabled
scripts/backends/spark-hy4-stage.sh --check                           # exit 0 when both Sparks are staged
scripts/backends/hy4-vllm/start.sh --print                            # both docker commands, starts nothing
# offline: --weights-from DIR (a drive's copy), --image-from ~/Documents/hy4-vllm-image/<tag>.tar
```

**A beast-recipe recipe** (on spark-1, from `~/openbeast`; [BEAST_RECIPE.md](BEAST_RECIPE.md)).
Planning is offline and safe anywhere; `adopt --run` installs a unit with no
`[Install]` section (it enables and starts nothing) and the registry entry, so
it is safe on a live pair; the switch is `beast-spark`, like `beasthy4`:

```bash
scripts/beast-recipe.sh list                          # every recipe and its verdict
scripts/beast-recipe.sh plan <recipe>                 # the verdict, the gaps and every command end to end
scripts/beast-recipe.sh adopt <recipe> --run          # SERVABLE-NOW only: the unit (enables nothing) + ~/.config/openbeast/recipes.d/<recipe>.env
beast-spark <recipe>                                  # the switch: stops the model that serves, starts the recipe, waits for its id,
                                                      #   INFERENCE_BACKEND/INFERENCE_MODEL in openbeast.conf; the previous model comes back on failure
scripts/beast-recipe.sh check <recipe> --run --bench  # conformance + decode tok/s at 1 and 4 streams
scripts/beast-recipe.sh rollback --run                # beast-spark <the previous selection>; beastds / beastglm also stop a recipe
```

From a non-interactive shell (ssh one-liner, a script, an agent), call
`~/.local/bin/beast-spark <verb>` directly; aliases are not expanded there.
Two switches never overlap: `beast-spark` and `spark-deepseek-pack.sh` share
the lock `${XDG_RUNTIME_DIR:-/tmp}/spark-model.lock`, and the second one is
refused.

Install or update it on spark-1 from a checkout (offline too: from the hub
clone): `~/openbeast/scripts/backends/spark-beast.sh install` copies
`beast-spark` to `~/.local/bin`, the two pack tools to
`~/openbeast-recipes/deepseek-prep/`, links `~/.local/bin/beast-recipe` to the checkout's
`scripts/beast-recipe.sh`, writes openbeast.service's boot-check drop-in, and appends the seven
aliases (`beastup`, `beastdown`, `beastglm`, `beastds`, `beastdsd`, `beasthy4`, `beaststatus`; an
older block gets the missing `beasthy4` / `beastdsd`) to `~/.bashrc` once. `beast-spark aliases`
prints the alias lines.

The underlying commands, for reference only
([OPENBEAST-SERVING.md](OPENBEAST-SERVING.md)). Restarting the selected model:
run `beaststatus` first and use the unit it reports. Prefer `beastup`, which
stops whatever else runs and waits until `/v1/models` lists the selected id.

```bash
~/.local/bin/beast-spark status                         # which unit is selected and serving
systemctl --user restart beast-recipe-dsv41-1214d       # the default (DERISKED), both ranks (rank 1 is started over ssh by the recipe)
systemctl --user stop beast-recipe-dsv41-1214d
systemctl --user start beast-recipe-dsv41-1214d
# after beastds (1017), the same verbs on deepseek-v41-inference; after beastglm, on spark-hydra-inference
```

The switch helpers are beast-spark's **internals**:
`~/openbeast-recipes/deepseek-prep/rollback/restore-glm.sh` (DeepSeek -> GLM)
and `~/openbeast-recipes/deepseek-prep/activate-stock.sh` (starts DeepSeek on
whatever pack `local.sh` selects, verifies it, enables it and disables GLM). **activate-stock.sh never
stops GLM**: never run it while GLM is active. If beast-spark is missing, the
hand form of `beastds` is
`systemctl --user stop spark-hydra-inference && bash ~/openbeast-recipes/deepseek-prep/activate-stock.sh`.

After any switch, on each client: `openbeast-client use spark-hydra` (or
let autosync follow within 30 s).

**Never** `docker stop` a rank container, or run the recipe's `stop.sh` or
`~/openbeast/stop.sh` by hand while the matching unit is enabled: systemd
restarts behind you (`Restart=on-failure`, after 60 s for DeepSeek, 30 s for
GLM).

---

## 4. spark-1: DeepSeek packs

These are the pack tool of **DeepSeek-V4.1-Flash-1017, the rollback** (unit
`deepseek-v41-inference`); the default, DeepSeek-V4.1-Flash-1214-DERISKED, serves
through its recipe `dsv41-1214d` and has no packs here. They work **only while
1017 is selected and serving: run `beastds` first** (and `beastdsd` after, to
go back to the default). A pack swap is not a
model switch: while GLM's `spark-hydra-inference` is active, `use` refuses
and says so (`--stop-glm` stops GLM explicitly for one swap; the boot
selection and the command center then still point at GLM until `beastds`).
`spark-deepseek-pack.sh` is installed in `~/openbeast-recipes/deepseek-prep/`
(by `spark-beast.sh install`, from `scripts/backends/`). [SPARK_HYDRA.md "DeepSeek packs"](SPARK_HYDRA.md#deepseek-packs-spark-deepseek-pack).

```bash
beastds                                                             # CHANGES STATE: DeepSeek first (skips the work if it already serves)
cd ~/openbeast-recipes/deepseek-prep
./spark-deepseek-pack.sh list                                       # serving pack, staged packs, previous (read-only)
./spark-deepseek-pack.sh use ~/Documents/<pack-folder> --dry-run    # checks + plan, changes nothing (fine while GLM serves)
./spark-deepseek-pack.sh use ~/Documents/<pack-folder> --bench      # CHANGES STATE: swap, verify, A/B bench
./spark-deepseek-pack.sh use ~/Documents/<pack-folder> --id ORG/NAME   # name the HF-cache ID yourself
./spark-deepseek-pack.sh use stock                                  # CHANGES STATE: back to Mia EAQ v1 @ 45ee5d0f
```

`beastds` re-selects its configured pack every time (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the `-v2` pack, unless configured otherwise). To keep a pack you adopted with `use` across a GLM round trip, name
it in `~/.config/openbeast/beast-spark.env` (parsed, never sourced):

```bash
DS_PACK=~/Documents/<pack-folder>
DS_ID=ORG/NAME                      # the cache ID `./spark-deepseek-pack.sh list` shows for it
```

The verification steps it runs, which you can also run by hand (read-only):

```bash
python3 ~/openbeast-recipes/deepseek-prep/verify-chat.py http://127.0.0.1:8000 ~/.config/openbeast/tensorfold-api-key   # expects 391
MODEL=$(curl -s -H "Authorization: Bearer $(cat ~/.config/openbeast/tensorfold-api-key)" http://127.0.0.1:8000/v1/models \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"][0]["id"])')   # the served id (DeepSeek-V4.1-Flash-1017 after beastds)
cd ~/openbeast && scripts/backends/conformance.sh --url http://127.0.0.1:8000 --model "$MODEL" \
  --backend tensorfold --key-file ~/.config/openbeast/tensorfold-api-key --out /tmp/conf-$(date +%H%M)
# last line: "VERDICT: PASS"
```

To install updated helpers from a checkout on spark-1:
`~/openbeast/scripts/backends/spark-beast.sh install` (beast-spark and both
pack tools). From the Mac, the same files by hand:
`scp scripts/backends/spark-deepseek-pack.sh scripts/backends/spark-deepseek-prepare-local.sh spark-1:openbeast-recipes/deepseek-prep/`
and `scp scripts/backends/spark-beast.sh spark-1:.local/bin/beast-spark`.

---

## 5. spark-1: the command center

```bash
systemctl --user restart openbeast                      # CHANGES STATE: WebUI, tools, gate, chat, artifact; drops gate streams
~/openbeast/scripts/healthcheck.sh --restart            # CHANGES STATE: restart only what is DOWN (the watchdog does this every 5 min)
cd ~/openbeast && ./scripts/limits.sh                   # reply and reasoning limits in effect, and where each comes from (docs/LIMITS.md)
cd ~/openbeast && ./scripts/limits.sh reply 32k         # the cap for requests that send none; live, no restart ('default' = back to the conf, 'off' = none)
cd ~/openbeast && ./scripts/limits.sh thinking off      # the gate's thinking default: on | off | none | default
cd ~/openbeast && ./scripts/limits.sh device <id> 16k   # one device's own cap (0 = never capped, default = the gate's)
cd ~/openbeast && ./scripts/limits.sh schema            # the serve's declaration for beast-gate's tool-schema pass (on|off|clear by hand; the switch rewrites it)
cd ~/openbeast && ./scripts/check-forced-schemas.py     # forced tool calls against the engine (loopback :8000), no gate pass: all must pass before a serve declares GATE_SCHEMA_COMPAT=0
cd ~/openbeast && ./scripts/clients.sh list             # enrolled devices (no keys shown)
cd ~/openbeast && ./scripts/clients.sh enroll <id> --label "text"   # prints a new key ONCE: write it straight to a 0600 file on the device
cd ~/openbeast && ./scripts/clients.sh revoke <id>      # hot-reloaded by the gate, no restart
cd ~/openbeast && ./scripts/clients.sh rotate <id>      # new key for the same device
~/openbeast/scripts/job.sh list                         # beast-chat tracked jobs
cd ~/openbeast && ./scripts/den.sh ls                   # beast-den terminals (BEAST_DEN=true only; off by default; docs/BEAST_DEN.md)
cd ~/openbeast && ./scripts/den.sh new shell --cwd ~/ob-work --dry-run   # the plan and its sha256; then --confirm <sha256>
cd ~/openbeast && ./scripts/den.sh attach -r <tid>      # observe a terminal: no input, never resizes (prefix, d = detach)
cd ~/openbeast && ./scripts/den.sh kill <tid>           # end a terminal and release its scrollback
cd ~/openbeast && ./scripts/clients.sh enroll <id> --scope den-read --expires 90   # a key that may read den terminals, for 90 days
cd ~/openbeast && ./scripts/clients.sh scope <id> add den --expires 90             # write access to den terminals (operator code execution)
cd ~/openbeast && ./scripts/clients.sh enroll <id> --class phone --scope chat      # D6 classes: laptop = den, phone = den expiring (90 days max), server = den-read only
cd ~/openbeast && ./scripts/clients.sh class <id> laptop|phone|server|none         # set or clear a device's class (only adds its grant)
cd ~/openbeast && ./scripts/clients.sh enroll den-rig --label "rig den agents"     # a den-* gate device: in-flight cap 1, 30/min (Continue's gate target, D9)
cd ~/openbeast && ./scripts/den-spark.sh status                                    # M4: thresholds from memguard's floor, MemAvailable, which controls are on
cd ~/openbeast && ./scripts/den-spark.sh budget --low <GiB> --drift <GiB>          # DEN_MEM_MAX from a measured low (works with the den off)
cd ~/openbeast && ./scripts/den-spark.sh pin <tid>                                 # the shedder and drains never touch a pinned terminal
cd ~/openbeast && ./scripts/den-spark.sh drain --reason test --dry-run             # what a model switch's drain would end
cd ~/openbeast && ./scripts/den-spark.sh units --install ~/.config/systemd/user    # writes the den's user units; never enables or starts them
cd ~/openbeast && ./scripts/den.sh opencode status                                 # M5: OpenCode's service behind the den gate (DEN_OPENCODE=true)
cd ~/openbeast && python3 agents/eval_lock.py                                      # is an eval arm holding the den back (live, stale, none)
cd ~/openbeast && ./scripts/den/install-deps.sh tmux --from <ark-drive>            # D10: build tmux 3.8 offline from the ark into ~/.local (dry: plan)
cd ~/openbeast && ./scripts/den/herdr.sh check                                     # only for DEN_BACKEND=herdr: the pin, the den's core, your own herdr configs
cd ~/openbeast && python3 scripts/tailnet/policy-check.py <policy.hujson>          # D5: check a tailnet policy offline (doctor runs it with TAILNET_POLICY_FILE)
sudo ~/openbeast/scripts/den/setup-isolated.sh                                     # mode S (optional; D2 chose mode O): a DRY RUN; --run installs
~/openbeast/scripts/artifact.sh --help                  # beast-artifact CLI
~/openbeast/scripts/artifact.sh search <words>          # full-text search over every published page (title, tags, page text)
~/openbeast/scripts/artifact.sh reindex                 # CHANGES STATE: reconcile the search index with the store (--full rebuilds it)
```

**The best agent setup for both DeepSeek variants, `deepseek-best` (v5 T2: 65/71 on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), 65/71 on DeepSeek-V4.1-Flash-1214-DERISKED's ranked row), as the daily setup**
([SPARK_HYDRA.md E2b](SPARK_HYDRA.md#e2b-deepseek-best-configuration-v5-t2)).
CHANGES STATE; only in a gap between eval arms:

```bash
cd ~/openbeast && cp openbeast.conf openbeast.conf.bak-$(date +%Y%m%d)
sed -i -e '/^AGENT_MAX_TOKENS=16384$/d' -e '/^BEAST_ASSIST=0$/d' openbeast.conf   # explicit lines beat the profile
echo 'AGENT_PROFILE=deepseek-best' >> openbeast.conf
systemctl --user restart openbeast                      # the tool server and beast-chat read it at start
OB_CONF_READONLY=1 bash -c 'REPO_DIR=~/openbeast; source ~/openbeast/scripts/lib/conf.sh; env' | grep -E 'AGENT_|DIAG_EDIT|PACK_VARIANT|BEAST_ASSIST|INFERENCE_THINKING'   # read-only check
```

One key overrides one switch (`AGENT_ACT_NUDGE=0`, `AGENT_MAX_TOKENS=4096`,
...); `AGENT_PROFILE=none` or deleting the line turns the profile off. Which
switches act on daily agents and which only in evals: openbeast.conf.example,
`AGENT_PROFILE`.

Updating the command center to a newer commit is
[SPARK_HYDRA.md §G6](SPARK_HYDRA.md#g6-updating). Short form, at a quiet
moment: `cd ~/openbeast && git status --short` (must show nothing you would
lose), `git pull --ff-only`, then `systemctl --user restart openbeast`.
Offline, pull from the local hub instead of GitHub ([§10](#10-git-offline)).

---

## 6. spark-2

spark-2 runs rank 1 only. Its `~/openbeast` is not a live command center,
but keep it on the same commit as spark-1 (`spark-cluster.sh check` enforces
"the same repo on every node").

```bash
ssh spark-2 'docker ps --format "{{.Names}} {{.Status}}"'    # from spark-1: rank 1 container
ssh spark-2 'free -m | sed -n 2p; df -h / | tail -1'
ssh spark-2 'cd ~/openbeast && git log --oneline -1 && git status --short'
```

spark-2 is **not** a test box while it serves: rank 1 of DeepSeek-V4.1-Flash-1214-DERISKED
runs with about 3.5 GB free, and a full test run there can push it under its
memory floor and take the pair down. Linux-only suites run with
`scripts/gate.sh --linux` on the Mac or the rig ([§8](#8-tests-and-lint)).

---

## 7. The local model as a developer

Full guide: [SELF_DEVELOPMENT.md](SELF_DEVELOPMENT.md). Always work in a
scratch clone, never in `~/openbeast` on spark-1.

```bash
# headless agent on spark-1: the LIVE checkout's agent.sh (it sources the live conf
# and its key), all file and shell work in the clone given by -w
cd ~/openbeast && ./agent.sh -w ~/ob-work --max-iter 40 \
  --log-file ~/agent-logs/$(date +%Y%m%d-%H%M)-topic.jsonl "<task>"
# hand it skills as context (the runner has no skill() tool)
cat skills/codebase-onboarding/SKILL.md skills/git-discipline/SKILL.md > /tmp/ctx.md
cd ~/openbeast && ./agent.sh -w ~/ob-work --context-file /tmp/ctx.md --max-iter 40 "<task>"
```

opencode v2.3.2 on either Spark (since 2026-11-18; provider
`spark-hydra-local` at `127.0.0.1:8000`, default model `DeepSeek-V4.1-Flash-1214-DERISKED` (since 2026-12-20), `DeepSeek-V4.1-Flash-1017` (the rollback) and GLM also listed; no OpenBeast
MCP tools yet). Details: [SELF_DEVELOPMENT.md "opencode on the Sparks"](SELF_DEVELOPMENT.md#opencode-on-the-sparks).

```bash
cd ~/ob-<topic> && opencode                                   # interactive, in a clone
~/.local/bin/opencode run "What is 17 times 23? Reply with only the number."   # smoke test: 391 (full path: an ssh one-liner's PATH may lack ~/.local/bin)
opencode --version                                            # v2.3.2
systemctl --user status opencode-model-link --no-pager        # on spark-2: the ssh tunnel to spark-1's :8000
cat ~/Documents/opencode/INSTALL.md                           # offline reinstall from the kept tarball
```

---

## 8. Tests and lint

CI is off (since 2026-11-17). The author runs the checks before merging
([CONTRIBUTING.md "CI is off"](../CONTRIBUTING.md#ci-is-off-check-locally-before-merging)).
Which suites cover which files: [SELF_DEVELOPMENT.md §3.3](SELF_DEVELOPMENT.md#33-file-area-to-tests).

On the Mac:

```bash
PY=~/.local/opt/openbeast-gate/venv/bin/python    # scripts/gate.sh --setup makes it
$PY -m pytest tests/ -q                                  # the whole Python suite (live-network tests off unless OPENBEAST_SKIP_NETWORK_TESTS=0: tests/conftest.py)
$PY -m pytest -q tests/test_beast_docs.py tests/test_platform_docs_tool.py   # the beast-docs product tests (the mirror and its tool)
$PY -m pytest -q tests/test_suite_stats.py tests/test_beast_slot_ports_doc.py tests/test_v5_board.py tests/test_tutorials_index.py tests/test_docs_anchors.py   # doc-pinning tests (test_docs_anchors.py: every #section link under docs/)
$PY evals/suite_stats.py --check                         # docs cite the generated eval counts (exit 1 on drift)
$PY evals/v5_board.py --check                            # README / RESULTS v5 board blocks are current (incl. v5-efficiency, median (IQR))
shellcheck -S error scripts/<file>.sh                    # ShellCheck at CI's severity
ruff check agents evals tests scripts extensions --select E9,F
bash tests/test_<area>.sh                                # portable shell suites (some are GNU-only: run those with gate.sh --linux, below)
grep -oE 'test_[a-z0-9_]+\.sh' tests/run_tests.sh | sort -u     # every shell suite a full run covers (test_lifecycle.sh and test_uninstall.sh run inside test_scripts.sh, which also runs test_review1027_launcher.sh; test_smoke.sh needs a live stack and is not run)
```

The Linux-only suites (GNU userland), in the Linux test image, on the Mac or
on the rig's CPU:

```bash
scripts/gate.sh --linux                                  # the head commit in a fresh worktree, tests/run_tests.sh in docker (--network none)
```

**Not on a serving Spark.** spark-2 holds rank 1 of the default model with
about 3.5 GB free; the full suite (6,000+ pytest tests, about 50 shell
suites) there can push the rank under its memory floor and drop the pair.
Use a Spark only with its inference units stopped, and fenced as
[CONTRIBUTING.md "For maintainers"](../CONTRIBUTING.md#for-maintainers)
shows (a MemAvailable check, then `systemd-run --user --scope -p
MemoryMax=8G -p CPUQuota=200%`). On a Spark, `source ~/obvenv/bin/activate`
first: `run_tests.sh` and the shell suites call `python3`, and the system
`python3` there has no pytest.
Under `nice -n 19` beside a busy host, the instinct tests' latency bounds
scale with the load average per CPU (1x to 3x, `tests/_instinct_helpers.py`
`time_bound`), always staying under the stall each test injects;
`OB_TEST_TIME_SCALE=3` forces the factor when the load average lags.
ShellCheck is **not installed** on either Spark (checked 2026-11-18): lint on
the Mac, or stage a shellcheck binary for the Sparks.

The era check before committing ([SELF_DEVELOPMENT.md §4](SELF_DEVELOPMENT.md#4-the-eval-era-rule)):

```bash
scripts/eval-era.sh --files
git diff --name-only main... | grep -E '^(system-prompt(-tools)?\.md|agents/(runner|tools)\.py|evals/(SUITE_VERSION|HARNESS_VERSION|vlib\.py))$' \
  && echo "ERA FILE TOUCHED — stop and ask Max"
```

---

## 9. Git and PRs, online

From the Mac (spark-1 has no `gh` and no GitHub credentials, checked
2026-11-18).

```bash
git fetch origin && git switch -c docs/<topic> origin/main     # branch first; never commit to main
git add <paths> && git diff --cached                            # stage deliberately, read the diff
git commit                                                      # imperative subject <= 72 chars, body says WHY
git push -u origin docs/<topic>
gh pr create --base main --title "<subject>" --body-file /tmp/pr.md   # body: what changed, the local test results
gh pr view <N> --json state,mergeable
gh pr merge <N> --merge --admin                                 # only after the local checks pass (CI is off)
```

Worktrees for parallel sessions:
`git worktree add -b <branch> .claude/worktrees/<name> origin/main`, and
`git worktree remove .claude/worktrees/<name>` when done. Never use a bare
`git stash`: the stash is shared between worktrees and sessions.

---

## 10. Git, offline

When GitHub is unreachable, the Sparks and the Mac exchange branches through
a bare repository on spark-1, `~/git/openbeast.git` (the "hub"), and an
offline trunk branch, `offline/main`. **The hub exists** (created
2026-11-18; on 2026-11-19 its `main` and `offline/main` were at #222, behind
GitHub: refresh it while GitHub is reachable with
`git -C ~/git/openbeast.git fetch origin main:main`). The full procedure, including the
one-time setup for a rebuilt spark-1 and the sync back to GitHub, is
[SELF_DEVELOPMENT.md §11](SELF_DEVELOPMENT.md#11-developing-with-github-unreachable).

```bash
# a work clone (spark-1; from spark-2 use 10.100.216.1:git/openbeast.git; from the Mac spark-1:git/openbeast.git)
git clone ~/git/openbeast.git ~/ob-work && cd ~/ob-work
git config user.name "spark-1 local model" && git config user.email "<address Max chose>"
git switch -c fix/<topic> origin/offline/main
# ... edit, test, commit ...
git push origin fix/<topic>                                     # share the branch through the hub
git switch offline/main && git pull --ff-only && git merge --no-ff fix/<topic> && git push origin offline/main
```

Carry work by drive instead of the network:

```bash
git bundle create /media/usb/ob-$(date +%Y%m%d).bundle offline/main fix/<topic>   # on the source
git -C ~/ob-work bundle verify /media/usb/ob-<date>.bundle                         # on the target (needs a repo)
git -C ~/ob-work fetch /media/usb/ob-<date>.bundle 'refs/heads/*:refs/remotes/usb/*'
```

---

## 11. Evals and campaigns

Runbooks: [evals/README.md](../evals/README.md), [MODEL_CAMPAIGN.md](MODEL_CAMPAIGN.md),
[SELF_DEVELOPMENT.md §10](SELF_DEVELOPMENT.md#10-the-v5-eval-suite-offline-running-it-and-authoring-for-it).
Evals measure: never start one against the pair while Max is using it, and
take the GPU lease on the rig (`scripts/gpu-lease.sh status`).

```bash
. ~/.config/openbeast/eval-env.sh                         # PATH, toolchains, OPENBEAST_EVAL_PY (written by eval-host.sh env)
./scripts/eval-host.sh check                              # the harness host's toolchains vs evals/toolchains.lock
./scripts/eval-host-container.sh build                    # Linux: the harness host as an image (pinned toolchains root-owned)
./scripts/eval-host-container.sh check                    # eval-host.sh check + the integrity probe, inside it
./scripts/eval-host-container.sh run -- python3 evals/profile.py ...   # any harness command, from this checkout
./scripts/eval-host-container.sh save FILE.tar.gz         # offline: the image + .sha256 (load FILE on the offline box)
./scripts/eval-netlock.sh probe                           # Linux rig: is an eval-host container loopback-only? (no root)
./scripts/eval-netlock.sh status                          # the network lock's unit, last sync, each container LOCKED / NOT
sudo NETLOCK_MODEL_PORTS=8091 ./scripts/eval-netlock.sh install --after-pid PID   # lock eval-host containers to loopback minus the stack's services (host nftables), once PID exits
python3 scripts/lib/stack_ports.py list                   # the stack's loopback ports the lock and the integrity scan refuse
sudo ./scripts/eval-netlock.sh revert                     # remove the lock (MODEL_CAMPAIGN "Network: loopback only")
python3 evals/run_eval.py --list                          # every task file
python3 evals/run_eval.py --base-url http://127.0.0.1:8000/v1 --tasks 163,190 --no-cache   # a smoke run, no board
python3 evals/profile.py --model-name "<Model>" --base-url https://spark-1.example.ts.net:8443/v1 \
    --api-key-env SPARK_KEY --slots 4 --jobs 4 --budget-h 4 --plan-only           # the plan, nothing run
python3 evals/campaign.py run --campaign v5-thinking-first --model-name "<Model>" \
    --base-url https://spark-1.example.ts.net:8443/v1 --api-key-env OPENBEAST_SPARK_API_KEY \
    --jobs 4 --slots 4 --dry-run                                                   # every arm's command and ETA
python3 evals/campaign.py status --campaign v5-thinking-first --model-name "<Model>"   # arm table
python3 evals/v5_board.py --check                         # the v5 board of record (--write regenerates)
python3 evals/scoring.py --show                           # the frozen v4 / v3.5 leaderboard
python3 evals/scoring.py --rebuild                        # rescore every v4-era results/eval-*.json
python3 tests/prove_task.py --unit <id>_<slug>            # model-free proof of one eval unit
python3 tests/prove_task.py --suite v5 --json /tmp/proof.json   # the whole suite (~1 h)
scripts/eval-era.sh                                       # the current era hash
```

A DeepSeek-V4.1-Flash campaign (`--model-name "DeepSeek-V4.1-Flash"`, or any
name whose slug starts with it) runs arm **T2 first**: it is that model's
composite (`recommend.composite_by_model`, 65/71, measured on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)), and `report` builds the
recommended daily config from it ([MODEL_CAMPAIGN.md §5b](MODEL_CAMPAIGN.md#5b-the-arms)).

`benchmark_all.py` has MODELS entries for both platform defaults (2026-12-25):
`deepseek-v4.1-flash-1214-derisked` (DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3,
2.9 bpw), the Spark default), `deepseek-v4.1-flash-1017` (DeepSeek-V4.1-Flash-1017
(Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback; its name stays `DeepSeek-V4.1-Flash`,
the campaign's) and `qwen4-35b-a3b-abl-mix33g` (the RTX 5090 default), beside
`glm-5.3-flash`. `profile.py --model <slug>` and `campaign.py --model <slug>` fill
the name, URL, slots and key variable from them (`profile.py` also takes a declared
reasoning budget, GLM's "0" only; campaign arms declare their own); the DeepSeek entries declare none, because their 8192-token per-turn cap is
applied by the harness (`OPENBEAST_AGENT_MAX_TOKENS`), so a profile states it. The Spark
entries read the gate's URL from `$OPENBEAST_SPARK_URL` and the key from
`$OPENBEAST_SPARK_API_KEY` (unset: refused with the variable's name; an explicit
`--base-url` wins). None of them joins a bare `benchmark_all.py` sweep: `--list`
marks them, and `benchmark_all.py --models <slug>` runs one. One gate serves one
model at a time, so use the entry of the model the pair serves (`beaststatus`).

```bash
export OPENBEAST_SPARK_URL=https://<gate host>:8443/v1   # the pair's beast-gate
python3 evals/benchmark_all.py --list                       # 24 entries, 20 in a bare sweep
# DeepSeek's 8192-token per-turn cap is the harness's: set it and declare it
OPENBEAST_AGENT_MAX_TOKENS=8192 python3 evals/profile.py --model deepseek-v4.1-flash-1214-derisked \
    --reasoning-budget 8192 --budget-h 4 --jobs 4
```

---

## 12. Benches

**`tools/bench.py`** is the DeepSeek recipe's own benchmark, in
`~/openbeast-recipes/deepseek-prep/runtime/tools/` on spark-1 (it is not in
this repo). Stdlib only. It reads the key from `API_KEY` or `API_KEY_FILE`.

```bash
cd ~/openbeast-recipes/deepseek-prep/runtime
python3 -I tools/bench.py --help
MODEL=DeepSeek-V4.1-Flash-1214-DERISKED                       # the served id: what beaststatus prints after "serving on" (1017 after beastds)
API_KEY_FILE=~/.config/openbeast/tensorfold-api-key python3 -I tools/bench.py \
  --url http://127.0.0.1:8000 --model "$MODEL" --suite decode,multi --streams 1,2,4 --reps 2 \
  --label "<what>" --out runs/<name>.json                     # loads the pair: not while Max is working
python3 -I tools/bench.py --compare runs/packs/45ee5d0f.json runs/packs/04c13f12.json   # no server needed
```

Suites: `prefill`, `decode`, `multi`, `needle` (default all four). Thinking is
off unless `--thinking`. `--salt <s>` repeats the same prompts; the default
salt is random so the prefix cache is not read.

In this repo:

```bash
python3 scripts/tokps.py measure --help                       # decode / prefill tok/s of an endpoint (subcommands: measure, check, gate)
scripts/backends/conformance.sh --url <URL> --model <id> --backend tensorfold --key-file <F> [--concurrency 4] [--heavy]
```

---

## 13. Docs, mirrors and offline material

```bash
scripts/docs.sh sources [--json]                          # beast-docs: the 26 sources that can be mirrored (BEAST_DOCS.md §3.1)
scripts/docs.sh sync <name> [--max-pages N] [--accept-terms]   # online only; exit 1 = nothing mirrored, 3 = offline, 6 = outage (re-run resumes)
scripts/docs.sh status                                    # which sources are mirrored here
scripts/docs.sh search --source <name> "<query>"          # search the offline mirror
scripts/docs.sh read <ref>                                # read one page
scripts/docs.sh pack <out.tar>  /  scripts/docs.sh unpack --sha256 <hex> <tarball>
scripts/beast-refresh.sh tick                             # observe once per Pacific date
scripts/beast-refresh.sh status                           # last attempt and last good inventory
scripts/beast-refresh.sh launchd                          # print the midnight LaunchAgent plist
scripts/ark.sh list                                       # beast-ark catalog
scripts/ark.sh verify <drive-dir> --quick                 # an ark drive, presence check
scripts/ark.sh prune <drive-dir> --dry-run                # superseded files ark.lock no longer lists (drop --dry-run to remove)
scripts/ark.sh restore <name> --from <drive-dir> --prefix ~/ob-work/opt --bin ~/ob-work/bin
scripts/apps.sh list [--json]                             # beast-apps: every capability and its status here (BEAST_APPS.md)
scripts/apps.sh find <words> [--json]                     # which capability covers a request
scripts/apps.sh check <capability> [--server S] [--json]  # offline; exit 0 READY, 3 MISSING, 4 UNSUPPORTED
scripts/apps.sh enable <capability>  /  disable <capability|server|key>  /  refresh [server…]   # enable / disable CHANGE the opencode config; refresh compares the pins with the registry
scripts/pydeps.sh verify                                  # the Python lock is sane and current (offline)
scripts/pydeps.sh install --from <wheelhouse>             # hash-pinned install with no index
scripts/bundle.sh verify <dir>                            # an offline bundle, re-hashed
scripts/weights-download.sh <hf-url> [dest]               # any model -> ~/Documents/weights/ORG/REPO, verified (any machine; WEIGHTS_DOWNLOAD.md)
scripts/weights-download.sh <hf-url> --dry-run            # files, sizes, target folder; writes nothing
scripts/weights-download.sh --verify <dir>                # re-hash a downloaded or copied model folder (offline)
scripts/beast-recipe.sh init <hf-url|org/repo@sha|dir> --sparks 2  # a model -> recipes/<name>/recipe.env + the plan (BEAST_RECIPE.md)
scripts/beast-recipe.sh plan <recipe> [--sparks 1,2,3,4]   # fit, engine, verdict, gaps + effort, every command end to end (offline)
scripts/beast-recipe.sh list                              # every recipe and its verdict
scripts/beast-recipe.sh engine|stage|up|check|adopt <recipe>   # print what would run; --run acts (on a Spark)
beast-spark <recipe>                                      # serve an adopted recipe (beast-recipe adopt <recipe> --run first); beast-recipe rollback --run goes back
python3 scripts/generate-skill-index.py --check           # exit 1 if the skill menu in system-prompt-tools.md is stale
```

Generated content: the eval counts (`evals/suite_stats.py --markdown`,
checked by `--check`), the v5 board blocks in README and RESULTS
(`evals/v5_board.py`, checked by `--check`), and the skill menu between the
`SKILL_INDEX` markers in `system-prompt-tools.md`
(`scripts/generate-skill-index.py`). Run that last one **without** `--check`
only with Max's agreement: it rewrites `system-prompt-tools.md`, which is
never changed without him. Only a bare run (no arguments) rewrites it:
`--help` prints usage and an unknown argument exits 2 without writing.
Everything else is hand-written; update it in the same change as the
code.

---

### beast-diffusion on the 5090 (experiment; CHANGES STATE: it takes the whole card)

Run on the rig with the LLM stack stopped. Guide: [BEAST_DIFFUSION.md](BEAST_DIFFUSION.md).
On our rig it runs from the copy in `~/beast-video/app` (`cd` there first), not from the
main checkout: [BEAST_DIFFUSION_RUNBOOK.md](BEAST_DIFFUSION_RUNBOOK.md) is the start-to-finish runbook.

```bash
scripts/video.sh install                                  # once: engine, PyTorch, the service venv, hash-checked (needs internet)
scripts/video.sh stage DIR                                # connected box: fill DIR for an offline install
scripts/video.sh install --wheelhouse DIR                 # the rig, no network: install from that folder
BEAST_VIDEO_BIND=tailnet scripts/video.sh up              # start the engine and the page; prints the address
scripts/video.sh status                                   # what runs, where, how many clips are stored
scripts/video.sh logs                                     # the engine and service logs
scripts/video.sh publish                                  # only for a loopback service: tailnet HTTPS (tailscale serve, sudo); unpublish removes it
scripts/video.sh page                                     # the page alone (no GPU): results stay viewable while an LLM holds the card
BEAST_VIDEO_BIND=tailnet scripts/video.sh autostart on    # once: the page starts now and at every login (a systemd user unit); autostart off | status
scripts/video.sh engine-down                              # free the card and keep the page, then ./start.sh -d
scripts/video.sh down                                     # stop both (the page too) and free the card
```

It does not start by itself after a reboot: run `up` again. Clips are in
`/mnt/9100s4tb/beast-video/data/jobs/<id>/clip.mp4`, pictures in `…/<id>/image.png`.
Video, Image, Sequence and Enhance are tabs of the one page; they share the
one service and the one queue. `scripts/diffusion.sh` is the same script under
the product's name. The
weights each needs, and where they go, are in the guide.

## 14. Emergency recovery

Read [SPARK_HYDRA.md §G8](SPARK_HYDRA.md#g8-when-x-fails-troubleshooting) first.
Each of these is a state change: say what you are doing before you do it.

| Situation | Commands (spark-1 unless noted) |
|---|---|
| The model does not answer, `/health` fails | first `~/.local/bin/beast-spark status`: it names the selected unit and what `:8000` serves. Then, on that unit (today the default's `beast-recipe-dsv41-1214d`; `deepseek-v41-inference` only after `beastds`, `spark-hydra-inference` only after `beastglm`): `systemctl --user status <unit> --no-pager`; `journalctl --user -u <unit> -n 100 --no-pager`; then `~/.local/bin/beast-spark up` (stops what should not run, starts the selection, waits for its id) or `systemctl --user restart <unit>` (both ranks; never one rank) |
| The unit hit its start limit | `systemctl --user reset-failed <unit> && systemctl --user start <unit>` (`deepseek-v41-inference`, 1017's unit, allows 3 starts in 30 min) |
| Answers mid-stream stop, `/health` still ok | restart the unit (a stalled collective; restart all ranks) |
| A service in `healthcheck.sh` is DOWN | `~/openbeast/scripts/healthcheck.sh --restart`; if that fails, `systemctl --user restart openbeast` |
| WebUI / SearXNG DOWN after a reboot, "docker daemon not ready" | the user manager started before the docker group applied: reboot once; `systemd-run --user --wait --pipe docker info` proves it |
| A pack swap failed (1017 only) | the script rolls back by itself; read `runtime/runs/packs/` and `journalctl --user -u deepseek-v41-inference`; `./spark-deepseek-pack.sh list` shows what serves |
| The selected model will not come back at all | switch to another one: `beastds` (DeepSeek-V4.1-Flash-1017, the rollback) while DERISKED is broken, `beastdsd` while 1017 or GLM is, `beastglm` while both DeepSeek variants are; then `openbeast-client use spark-hydra` on clients. Tell Max: DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) is his chosen default (2026-12-20) |
| The box freezes or ssh hangs | unified memory exhausted (GB10 freezes rather than OOMs): power-cycle; afterwards check the `Unified memory` line and what was added |
| Tailnet down, LAN up | ssh by LAN IP (`ssh -o HostName=192.0.2.153 spark-1` from the Mac; 192.0.2.153 is a documentation value, the real LAN address is in the private `~/.config/openbeast/DEVICES.md`); reach the gate through an ssh tunnel ([TAILSCALE_OFFLINE.md](TAILSCALE_OFFLINE.md)) |
| The internet is down | nothing to do: the island watcher islands the stack after 90 s ([BEAST_ISLAND.md](BEAST_ISLAND.md#on-the-spark-pair)); work continues locally |
| A live-checkout edit went wrong on spark-1 | `cd ~/openbeast && git status --short && git diff`; restore the file with `git checkout -- <file>` only after saving anything Max may want (`git diff > ~/live-diff-$(date +%s).patch`) |
| The fabric hangs after a reboot (MTU mismatch) | `scripts/backends/spark-fabric-mtu.sh --status` on both Sparks; [SPARK_HYDRA.md §B4](SPARK_HYDRA.md#b4-fabric-mtu-9000-spark-fabric-mtu) |
