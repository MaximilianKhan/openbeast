# Serve the prepared models on the Spark pair

Run server commands on the head Spark as the account that owns OpenBeast. The head coordinates both GPUs. The copy of this note on the worker is for reference. No internet or 5090 is required for local generation once the runtime is staged. Both Sparks, their local files, and the inter-Spark network must be available.

## Shortcuts

On the head, in an interactive shell:

```sh
beaststatus   # selected model and pack, units, what is served
beastup       # start the selected model (the other one stopped first; nothing selected: DeepSeek), then the command center
beastdown     # stop the command center and both models (boot selection kept)
beastds       # switch to DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the default model since 2026-11-18
beastglm      # switch to GLM-5.3-Flash, the staged alternative
```

These wrap `~/.local/bin/beast-spark`, **the** switch path; it calls the helpers described below, which are its internals. Two switches never run at once (a shared lock). From a non-interactive shell, call `~/.local/bin/beast-spark up|down|glm|ds|status`. To install it (and the pack tools and these aliases) on a rebuilt head: `~/openbeast/scripts/backends/spark-beast.sh install`.

## Check what is running

```sh
systemctl --user is-active deepseek-v41-inference.service spark-hydra-inference.service openbeast.service
systemctl --user is-enabled deepseek-v41-inference.service spark-hydra-inference.service
python3 ~/openbeast/agents/island.py status
curl -fsS --max-time 3 http://127.0.0.1:8000/health
```

The first two units are DeepSeek (serving whichever pack `local.sh` selects: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), whose folder and cache id end in "-v2") and GLM respectively. Since 2026-11-18 DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) is the default (enabled for boot; Max's decision after testing, v5 61/71, the board's #1 at the time; 65/71 under arm T2 since 2026-11-19, the shipped setup; that row, DS-T2, SCORE 94.9, is the model's ranked row since 2026-12-18; DS-T2-FA-H11 (64/71, SCORE 92.0 (95.4 before the LANG fix of 2026-12-21)), the ranked row from 2026-12-11, is a one-model reading since 2026-12-18 (the forced-act turn needs thinking off, which Basalt does not honour)) and GLM-5.3-Flash the staged alternative. The DeepSeek unit serves `DeepSeek-V4.1-Flash-1017` with a 524,288-token context per conversation (the model's own window is 1,048,576), four parallel streams, and thinking on by default (`INFERENCE_THINKING=on`). Its agent preset, `AGENT_PROFILE=deepseek-best`, is described in `~/openbeast/docs/SPARK_HYDRA.md` section E2b. Switch only with `beast-spark` (the aliases above). One inference unit normally owns both GPUs. OpenBeast is the separate command center. The health endpoint checks backend readiness. For an end-to-end check, refresh the selected rig on your client and send a short prompt through the usual authenticated endpoint.

## Start or stop the currently selected model

When DeepSeek is selected (the default), use:

```sh
systemctl --user start deepseek-v41-inference.service
journalctl --user -fu deepseek-v41-inference.service
```

Ctrl-C exits the log viewer. To stop serving DeepSeek, run `systemctl --user stop deepseek-v41-inference.service`. When GLM is selected, substitute `spark-hydra-inference.service` in those commands. A manual stop leaves the enabled boot selection in place. Starting a unit alone is for the already configured model.

## Switch models

Finish active requests first. Switching releases both GPUs and interrupts inference while the next model loads. A prepared DeepSeek launch took about 40 seconds on the running pair; service checks and client refresh add time.

```sh
beastglm      # DeepSeek -> GLM (the alternative): rollback/restore-glm.sh, then waits for GLM-5.3-Flash-EXL3
beastds       # GLM -> DeepSeek (the default): stops GLM, re-selects the Mia EXL3 pack, activate-stock.sh, waits for DeepSeek-V4.1-Flash-1017
```

The helpers set the managed service and matching command-center configuration. The DeepSeek helper, `activate-stock.sh`, checks the prepared runtime, starts DeepSeek, runs a chat and conformance checks, and sets the boot selection on success. **It never stops GLM**: `beastds` stops GLM before calling it, and you must never run it while GLM is active. If anything in `beastds` fails while GLM was serving, it runs `restore-glm.sh` and waits for GLM. Without beast-spark, the hand forms are `bash ~/openbeast-recipes/deepseek-prep/rollback/restore-glm.sh` (to GLM) and `systemctl --user stop spark-hydra-inference.service && bash ~/openbeast-recipes/deepseek-prep/activate-stock.sh` (to DeepSeek). After either switch, run `openbeast-client use spark-hydra` on an enrolled OpenBeast client with that rig name. Confirm the model shown in your client and send a short prompt.

**One DeepSeek pack for another** (for example the stock pack, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1, 2.9 bpw), and DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), Mia's EAQ v1.1 pack and the pair's DeepSeek pack since 2026-11-17). The pair serves only DeepSeek and GLM, and the pack is the only part of DeepSeek you swap. **Only while DeepSeek is selected and serving: run `beastds` first** (the tool refuses while GLM is active; `--stop-glm` stops GLM explicitly):

```sh
beastds
cd ~/openbeast-recipes/deepseek-prep
./spark-deepseek-pack.sh list
./spark-deepseek-pack.sh use ~/Documents/<pack-folder> --bench   # or: use stock
```

`beastds` re-selects the Mia EXL3 pack on every GLM → DeepSeek switch. To keep another pack, name it in `~/.config/openbeast/beast-spark.env` (`DS_PACK=~/Documents/<pack-folder>` and `DS_ID=ORG/NAME`, the ID `list` shows).

It mirrors the folder to the worker, prepares both ranks, restarts, runs the chat and conformance checks, and rolls back by itself on failure. Details are in `~/openbeast/docs/SPARK_HYDRA.md`, "DeepSeek packs".

## Configuration on the head

| Path | Purpose |
|---|---|
| `~/openbeast/openbeast.conf` | Live command-center settings, including backend, advertised model, slots, thinking default and island policy. May contain credentials. |
| `~/openbeast/openbeast.conf.example` and `~/openbeast/scripts/lib/conf.sh` | Example settings and default-loading logic. |
| `~/openbeast-recipes/deepseek-prep/runtime/scripts/local.sh` | DeepSeek launch overrides. Recipe defaults are in the adjacent config.sh. The `spark-deepseek-pack` block selects the pack; edit it only through that script (previous copy: `local.sh.prev`). |
| `~/openbeast-recipes/glm53/scripts/local.sh` | GLM launch overrides. |
| `~/.config/systemd/user/` | Installed user units that run the recipes. Use systemctl --user cat UNIT to inspect a unit. |

## During a WAN outage

In the default auto mode, the watcher islands the stack after 90 seconds of failed internet probes. A staged model can continue generating locally; internet-backed tools become unavailable. If tailnet access fails, use the documented native LAN SSH tunnel to the authenticated gate. See `~/openbeast/skills/tailscale/references/guide.md` and `~/openbeast/docs/BEAST_ISLAND.md`. Keep model files, rank caches and Docker images on disk for subsequent launches. A full power-off restart of both Sparks with WAN disconnected is still an unverified recovery scenario for either model's deployment (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the default, first). To rebuild a Spark from the backup drive, see `~/openbeast/docs/SPARK_BACKUP_RESTORE.md`.
