# Serve the prepared models on the Spark pair

Run server commands on the head Spark as the account that owns OpenBeast. The head coordinates both GPUs. The copy of this note on the worker is for reference. No internet or 5090 is required for local generation once the runtime is staged. Both Sparks, their local files, and the inter-Spark network must be available.

The pair serves one model at a time. Three can be selected for boot:

| Model | Switch | Unit | Streams |
|---|---|---|---|
| **DeepSeek-V4.1-Flash-1214-DERISKED** (Mia EXL3 v3, 2.9 bpw, abliterated), **the default since 2026-12-20**, on Mia's 1214 recipe v1.6.1 (`1035d44`, since 2026-12-24) | `beast-spark dsd` (`beastdsd`) | `beast-recipe-dsv41-1214d` (the adopted recipe `dsv41-1214d`; containers `dsv41-1214d-mul1-tf`) | 4 |
| **DeepSeek-V4.1-Flash-1017** (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), **the rollback** (the default 2026-11-18 to 2026-12-20) | `beast-spark ds` (`beastds`) | `deepseek-v41-inference` (containers `dsv41-1017-exl3-tf`) | 8 |
| **GLM-5.3-Flash**, the staged alternative | `beast-spark glm` (`beastglm`) | `spark-hydra-inference` (containers `glm53-flash-tf`) | 4 |

Both DeepSeek variants serve a 524,288-token context per conversation (the model's own window is 1,048,576) with thinking on by default (`INFERENCE_THINKING=on`), and both use the agent preset `AGENT_PROFILE=deepseek-best`, described in `~/openbeast/docs/SPARK_HYDRA.md` section E2b. Hy4-flash (NVFP4, vLLM TP2) can also serve for a while (`beasthy4`), but is never the boot selection. Which model is current is recorded in `~/openbeast/evals/boards/v5/board.json` ("defaults"); `beast-spark status` shows what this pair actually selects and serves.

## Shortcuts

On the head, in an interactive shell:

```sh
beaststatus   # FIRST: the selection, every inference unit, the id :8000 serves, the 1017 pack
beastup       # start the selected model (the others stopped first; nothing selected: the default,
              #   dsd when its recipe is adopted on this Spark, else ds), then the command center
beastdown     # stop the command center and every inference unit (boot selection kept)
beastdsd      # THE DEFAULT: switch to DeepSeek-V4.1-Flash-1214-DERISKED and select it for boot
beastds       # THE ROLLBACK: switch to DeepSeek-V4.1-Flash-1017 and select it for boot
beastglm      # switch to GLM-5.3-Flash, the staged alternative, and select it for boot
beasthy4      # serve Hy4-flash (NVFP4, vLLM TP2) for now; the boot selection stays as it is
```

These wrap `~/.local/bin/beast-spark`, **the** switch path; it calls the helpers described below, which are its internals. Two switches never run at once (a shared lock). From a non-interactive shell, call `~/.local/bin/beast-spark up|down|dsd|ds|glm|hy4|status`. To install it (and the pack tools and these seven aliases) on a rebuilt head: `~/openbeast/scripts/backends/spark-beast.sh install`.

## Check what is running

```sh
~/.local/bin/beast-spark status
systemctl --user is-active beast-recipe-dsv41-1214d.service deepseek-v41-inference.service spark-hydra-inference.service openbeast.service
python3 ~/openbeast/agents/island.py status
curl -fsS --max-time 3 http://127.0.0.1:8000/health
```

`beast-spark status` is the authoritative view. It prints `selected: dsv41-1214d  (recipe: DeepSeek-V4.1-Flash-1214-DERISKED, started at boot)` for the default, marks the recipe unit `[boot selection]`, and ends with the id that `:8000` serves. A recipe unit has no `[Install]` section, so `systemctl is-enabled` does not apply to it: it is selected for boot by a link in `~/.config/systemd/user/default.target.wants/`, which `beastdsd` makes and `beastds` / `beastglm` remove. The 1017 and GLM units are selected the ordinary way (`is-enabled` says `enabled`). One inference unit normally owns both GPUs. OpenBeast is the separate command center. The health endpoint checks backend readiness. For an end-to-end check, refresh the selected rig on your client and send a short prompt through the usual authenticated endpoint.

## Start or stop the currently selected model

Prefer `beastup`: it stops whatever should not run, starts the selection, and waits until `/v1/models` lists its id. By hand, use the unit `beast-spark status` names. For the default:

```sh
systemctl --user start beast-recipe-dsv41-1214d.service
journalctl --user -fu beast-recipe-dsv41-1214d.service
```

Ctrl-C exits the log viewer. To stop serving, run `systemctl --user stop beast-recipe-dsv41-1214d.service`. After `beastds`, substitute `deepseek-v41-inference.service`; after `beastglm`, `spark-hydra-inference.service`. A manual stop leaves the boot selection in place. Starting a unit alone is for the already configured model.

## Switch models

Finish active requests first. Switching releases both GPUs and interrupts inference while the next model loads. A prepared DeepSeek-V4.1-Flash-1017 launch took about 40 seconds on the running pair; service checks and client refresh add time.

```sh
beastdsd      # -> the default: starts the recipe unit, waits for DeepSeek-V4.1-Flash-1214-DERISKED, links it for boot
beastds       # -> the rollback: stops GLM or the recipe, re-selects the -v2 pack, activate-stock.sh, waits for DeepSeek-V4.1-Flash-1017
beastglm      # -> GLM (the alternative): rollback/restore-glm.sh, then waits for GLM-5.3-Flash-EXL3
```

Each switch brings back the model that served before when it fails. The helpers set the managed service and matching command-center configuration. The 1017 helper, `activate-stock.sh`, checks the prepared runtime, starts DeepSeek-V4.1-Flash-1017, runs a chat and conformance checks, and sets the boot selection on success. **It never stops GLM**: `beastds` stops GLM before calling it, and you must never run it while GLM is active. Without beast-spark, the hand forms are `bash ~/openbeast-recipes/deepseek-prep/rollback/restore-glm.sh` (to GLM) and `systemctl --user stop spark-hydra-inference.service && bash ~/openbeast-recipes/deepseek-prep/activate-stock.sh` (to 1017). After any switch, run `openbeast-client use spark-hydra` on an enrolled OpenBeast client with that rig name. Confirm the model shown in your client and send a short prompt.

**One DeepSeek-V4.1-Flash-1017 pack for another** (for example the stock pack, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1, 2.9 bpw), and DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), Mia's EAQ v1.1 pack and 1017's pack since 2026-11-17). Packs belong to the rollback only; the default serves through its recipe. **Only while 1017 is selected and serving: run `beastds` first** (the tool refuses while GLM is active; `--stop-glm` stops GLM explicitly), and `beastdsd` afterwards to return to the default:

```sh
beastds
cd ~/openbeast-recipes/deepseek-prep
./spark-deepseek-pack.sh list
./spark-deepseek-pack.sh use ~/Documents/<pack-folder> --bench   # or: use stock
```

`beastds` re-selects the Mia EXL3 `-v2` pack on every switch to 1017. To keep another pack, name it in `~/.config/openbeast/beast-spark.env` (`DS_PACK=~/Documents/<pack-folder>` and `DS_ID=ORG/NAME`, the ID `list` shows).

It mirrors the folder to the worker, prepares both ranks, restarts, runs the chat and conformance checks, and rolls back by itself on failure. Details are in `~/openbeast/docs/SPARK_HYDRA.md`, "DeepSeek packs".

## Configuration on the head

| Path | Purpose |
|---|---|
| `~/openbeast/openbeast.conf` | Live command-center settings, including backend, advertised model, slots, thinking default and island policy. May contain credentials. |
| `~/openbeast/openbeast.conf.example` and `~/openbeast/scripts/lib/conf.sh` | Example settings and default-loading logic. |
| `~/openbeast-recipes/dsv41-1214d-mia/scripts/local.sh` | The default's launch overrides (untracked, in the clone of Mia's 1214 recipe). |
| `~/.config/openbeast/recipes.d/dsv41-1214d.env` and `~/.config/openbeast/dsv41-1214d-serve.env` | The default's registry entry (served id, backend, slots) and its sampling flags. |
| `~/openbeast-recipes/deepseek-prep/runtime/scripts/local.sh` | DeepSeek-V4.1-Flash-1017 launch overrides. Recipe defaults are in the adjacent config.sh. The `spark-deepseek-pack` block selects the pack; edit it only through that script (previous copy: `local.sh.prev`). |
| `~/openbeast-recipes/glm53/scripts/local.sh` | GLM launch overrides. |
| `~/.config/systemd/user/` | Installed user units that run the recipes. Use systemctl --user cat UNIT to inspect a unit. |

## During a WAN outage

In the default auto mode, the watcher islands the stack after 90 seconds of failed internet probes. A staged model can continue generating locally; internet-backed tools become unavailable. If tailnet access fails, use the documented native LAN SSH tunnel to the authenticated gate. See `~/openbeast/skills/tailscale/references/guide.md` and `~/openbeast/docs/BEAST_ISLAND.md`. Keep model files, rank caches and Docker images on disk for subsequent launches. A full power-off restart of both Sparks with WAN disconnected is still an unverified recovery scenario for every model's deployment (the default, DeepSeek-V4.1-Flash-1214-DERISKED, first). To rebuild a Spark from the backup drive, see `~/openbeast/docs/SPARK_BACKUP_RESTORE.md`.
