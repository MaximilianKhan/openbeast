# spark-hydra: the DGX Spark launch runbook

[All guides](README.md) · [Quick start](#quickstart) · [Fresh install](#install-everything-fresh) · [Operations](#g-day-2-operations) · [Four-Spark ring](MIA4.md)

## Current state (2026-12-25)

The one place this page states what the pair serves. Every other section links here
instead of restating it; dated paragraphs further down describe the state on their date.
The values come from `recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2/recipe.env`
(the recipe values, the gate declaration among them) and `beast-spark status` on spark-1
(what serves now). Check both before you act on this table.

| | The default | The rollback | The alternative |
|---|---|---|---|
| Model (served id) | **DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)** (`DeepSeek-V4.1-Flash-1214-DERISKED`) | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (`DeepSeek-V4.1-Flash-1017`) | GLM-5.3-Flash (`GLM-5.3-Flash-EXL3`) |
| Switch to it (spark-1) | `beast-spark dsd` (`beastdsd`) | `beast-spark ds` (`beastds`) | `beast-spark glm` (`beastglm`) |
| Since | 2026-12-20 (Max); recipe v1.6.1 since 2026-12-24 | the default 2026-11-18 to 2026-12-20 | staged since 2026-11-18 |
| Recipe | adopted recipe `dsv41-1214d`: Mia's [1214 recipe](https://github.com/MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks) at tag v1.6.1 (`1035d44`), clone `~/openbeast-recipes/dsv41-1214d-mia` | Mia's 1017 recipe at `c7f2b85` (tag `v1017`), runtime `~/openbeast-recipes/deepseek-prep/runtime`: [never pull it](#the-1017-rollback-clone-never-pull-it) | Mia's GLM recipe v1.8 (`33b50fd`), `~/openbeast-recipes/glm53` ([D1](#d1-the-glm-recipe-the-alternative-deployment)) |
| Image | `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562` | `tensorfold-dsv41:exl3-tp2-8a98ae503d85` | `tensorfold-glm53:v0.6.0` |
| User unit (spark-1) | `beast-recipe-dsv41-1214d` (no `[Install]` section: the boot selection is a link in `~/.config/systemd/user/default.target.wants/`) | `deepseek-v41-inference` (disabled while it is not selected) | `spark-hydra-inference` (disabled while it is not selected) |
| Containers (both Sparks) | `dsv41-1214d-mul1-tf` (and the `dsv41-vision` sidecar on spark-2) | `dsv41-1017-exl3-tf` | `glm53-flash-tf` |
| Streams (`INFERENCE_SLOTS`, the gate's per-device cap) | 4 | 8 | 4 |
| Context a conversation | 524,288 | 524,288 | 1,048,576 |
| Vision | on since 2026-12-20 (for [beast-noca](BEAST_NOCA.md)) | no | no |
| beast-gate's tool-schema pass | off: `GATE_SCHEMA_COMPAT=0` in the recipe file and in spark-1's registry entry, deployed 2026-12-24 ([E7c](#e7c-beast-gate-inlines-ref-in-tool-schemas)) | on: `DS_GATE_SCHEMA_COMPAT` unset in `beast-spark.env` means on | on: `GLM_GATE_SCHEMA_COMPAT` unset means on |
| Agent setup | `AGENT_PROFILE=deepseek-best` (T2, [E2b](#e2b-deepseek-best-configuration-v5-t2)) | the same line | GLM's serving configuration ([E2a](#e2a-recommended-serving-configuration-from-v5)) |

Detail: [The default: DeepSeek-V4.1-Flash-1214-DERISKED](#the-default-deepseek-v41-flash-1214-derisked)
(the boot selection, the switch and the recipe rollback), [DeepSeek packs](#deepseek-packs-spark-deepseek-pack)
(the 1017 rollback's pack swap) and [D1](#d1-the-glm-recipe-the-alternative-deployment) (GLM).
Hy4-flash (NVFP4, vLLM TP2) is staged and serves only on demand (`beasthy4`, 4 streams, never the boot
selection: [Hy4-flash](#hy4-flash-nvfp4-vllm-tp2-measured)). The command center and beast-gate run on spark-1.
**Switch only with `beast-spark`.** Never start an inference unit that is not selected by hand: two models on
the pair's unified memory can freeze a Spark. **Four more Sparks arrive on 2026-12-26**; their topology is not
decided yet ([More Sparks: day one](#more-sparks-day-one)). Older notes at the top of this page, the
deployments and windows from 2026-11-18 to 2026-12-20, are now in [History of this page](#history-of-this-page).

This page takes you from bare boxes to a serving pair, start to finish, and then
covers day-2 operations and fully offline operation. Read it top to bottom the
first time. After that, jump to the section you need, or start at the
[Quickstart](#quickstart). Historical design background is in
[`DGX_SPARK_PLAN.md`](DGX_SPARK_PLAN.md) (§8a: the stack on a Spark; §14:
onboarding a model; §15: why GLM-5.3-Flash); where it and this page differ,
this page is current. Engine choice is in
[`ENGINES.md`](ENGINES.md). For the local model working on OpenBeast itself,
see [`SELF_DEVELOPMENT.md`](SELF_DEVELOPMENT.md).

**How to read the labels.** **Measured** means it ran on our pair and the
result is recorded here. **VERIFY ON HARDWARE** means the code exists and is
tested against stubs, but has never run on a real Spark. Every command on this
page exists in the code on `main` (`feat/spark-scale-1-8`, where it started,
is merged into it). Flags were checked against each script's `--help` on
2026-11-15, and again for the two checklists on 2026-11-16. **Units:** GB is
10^9 bytes (disk, files, copies), GiB is 2^30 bytes (memory: MemTotal, per-rank
weights, KV pools); a 106 GB rank file is 98.8 GiB of memory.

## DeepSeek deployment

### The default: DeepSeek-V4.1-Flash-1214-DERISKED

**Since 2026-12-20 (Max)** the pair's default is **DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9
bpw, abliterated)**, Mia's pack of Blackfrost-Research's refusal-editing weight change of the 1214
checkpoint (pack `Mia-AiLab/DeepSeek-V4.1-Flash-1214-DERISKED-EXL3-v3-2.9bpw` @ `74ebd4e1`, the same
path on both Sparks). It serves through the adopted recipe `dsv41-1214d`:

| Piece | Where (spark-1 unless named) |
|---|---|
| Recipe clone | `~/openbeast-recipes/dsv41-1214d-mia`, Mia's [1214 recipe](https://github.com/MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks) at tag **v1.6.1** (`1035d44`, patches 0001-0135 without 0089) since 2026-12-24, our overrides in its untracked `scripts/local.sh` ([the table below](#deepseek-v41-flash-1214-mias-1214-recipe)) |
| Image | `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562` on both Sparks since 2026-12-24 (v1.5.2's `...-d8a2bd6625aa` kept: the recipe rollback, which now needs a re-prepare, [below](#recipe-rollback-v161-to-v152)) |
| Unit | `~/.config/systemd/user/beast-recipe-dsv41-1214d.service` (`WorkingDirectory` = the clone, `ExecStart ./start.sh $SERVE_EXTRA`, `PREPARE=0`, `Restart=on-failure`); `SERVE_EXTRA` (sampling 1.0 / 0.95 / 20) in `~/.config/openbeast/dsv41-1214d-serve.env` |
| Registry | `~/.config/openbeast/recipes.d/dsv41-1214d.env`: `SERVED=DeepSeek-V4.1-Flash-1214-DERISKED`, `BACKEND=tensorfold`, `SLOTS=4`, `WAIT_S=3600` |
| Serving | 4 streams, 524,288 tokens a conversation, pool 786,432, session (prefix) cache on (`SESSION_SLOTS=1`), thinking on, effort high; containers `dsv41-1214d-mul1-tf` on both Sparks. **Vision on since 2026-12-20** (for [beast-noca](BEAST_NOCA.md)): the `dsv41-vision` sidecar on spark-2 (`VISION_ON_WORKER=1`), weights unloaded after 60 s idle (`VISION_IDLE_UNLOAD_S=60`), at most 8 images a request (`VISION_MAX_IMAGES=8`); rollback `VISION=0` in `local.sh` (backup `local.sh.bak-20261220-novision`) and a restart of the unit |
| Agent setup | `AGENT_PROFILE=deepseek-best` in `~/openbeast/openbeast.conf`: the T2 setup ([E2b](#e2b-deepseek-best-configuration-v5-t2)), the same line as for 1017 |
| Memory | about 3.5 GiB free per Spark is the accepted floor for the 1214 family (Max, 2026-12-16); memguard 2.5 GiB. With vision on (2026-12-20): 9.0 / 8.5 GiB free on spark-1 / spark-2 after boot, spark-2 at 7.0 GiB with the sidecar idle (it keeps about 1 GiB of CUDA runtime), 4.96 GiB at worst under 8 screenshots of 1280x800 in one request |

**Measured.** Its v5 rows were served on recipe v1.4.1, v1.4.2, v1.5.2 and v1.6.1: DS1214D-T2-H11-CACHE-V141 65/71
(ranked), DS1214D-T2-H11-CACHE-V142 63/71 and its four-times-wall reading DS1214D-T2-H11-CACHE-V142-W8
67/71, DS1214D-T2-H11-CACHE-V152 (v1.5.2, 2026-12-21) 65/71, SCORE 89.7, and **on v1.6.1, the served
recipe, DS1214D-T2-H11-CACHE-V161 (2026-12-24): 64/71, SCORE 90.8**: against V152, 1 unit gained and 2
lost. The solve rate of the same T2 setup on v1.5.2 (five repeats, [report](reports/SOLVE_RATE_DS1214D-2026-12-24.md))
is E 64.2 of 71, 90% range 62.4 to 66.0, so 64 sits inside it: the step to v1.6.1 shows no regression.
The board's best run stays V141 (the higher SCORE); since 2026-12-27 the model ranks by its 5-seed average (⑤ 91.5, #1). Served with the vision sidecar on and idle, through the
gate with its eval opt-out ([MODELS.md](MODELS.md), [RESULTS.md](RESULTS.md)). The windows below checked
conformance, the canary, prompt reuse and memory; those rows are the capability readings.

**How the default is recorded.** A recipe unit has no `[Install]` section, so it cannot be enabled.
`beast-spark dsd` makes it the boot selection the way `systemctl --user add-wants default.target`
does: a link `~/.config/systemd/user/default.target.wants/beast-recipe-dsv41-1214d.service` to the unit
file, and `deepseek-v41-inference` and `spark-hydra-inference` disabled, so exactly one inference
unit starts at boot. `beast-spark status` prints `selected: dsv41-1214d (recipe: ..., started at boot)`
and marks the unit `[boot selection]`. `beast-spark ds` and `beast-spark glm` remove the link when they
succeed (their helpers enable their own unit). `DSD_RECIPE=<name>` in `~/.config/openbeast/beast-spark.env`
points `dsd` at another adopted recipe (default `dsv41-1214d`).

**At boot.** The user manager (linger is on) starts the wanted recipe unit and `openbeast.service`.
`beast-spark boot-check` (openbeast's `ExecStartPre`, installed by `beast-spark install`) points
`openbeast.conf` at the selection's served id, backend and slots when it names a model that is not the
selection and does not run (Hy4, another recipe, 1017 or GLM); a conf that already names
`DeepSeek-V4.1-Flash-1214-DERISKED` is left alone while the unit is still loading. The unit retries a
failed start after 60 s (three starts in 30 minutes), like 1017's.

**Commands** (on spark-1; aliases need an interactive shell, otherwise `~/.local/bin/beast-spark <verb>`):

```bash
beastdsd        # beast-spark dsd: serve DeepSeek-V4.1-Flash-1214-DERISKED, then make it the boot selection
                #   (the model that served comes back if it fails before DERISKED serves)
beastds         # beast-spark ds: THE ROLLBACK to DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw):
                #   stops DERISKED, activates 1017 (canary, conformance), enables it for boot, drops the
                #   DERISKED boot link; DERISKED comes back if 1017 fails before it serves
beaststatus     # selected: dsv41-1214d (recipe: DeepSeek-V4.1-Flash-1214-DERISKED, started at boot)
beastup         # after beastdown or a failed boot start: the selection again
```

On clients nothing changes: `openbeast-client` reads the served id from `/api/slot` (autosync follows
within 30 s; else `openbeast-client refresh-config`), and the gate, the device keys and
`AGENT_PROFILE=deepseek-best` stay as they are.

<a id="recipe-rollback-v161-to-v152"></a>**Recipe rollback (v1.6.1 to v1.5.2), by hand, only if v1.6.1 misbehaves.** The unit starts with
`PREPARE=0`, so the prepared folder must match the revision before the unit starts. v1.6.1's patch
`0125` moved every prepared key's folder, and the v1.5.2 prepared folder was deleted on 2026-12-24 for
disk, so this rollback **re-prepares (about 1 h, about 101 GiB a rank written again)**; image
`...-d8a2bd6625aa` is still on both Sparks, so nothing is built or downloaded:

```bash
beastds                                                         # 1017 serves while the clone moves
cd ~/openbeast-recipes/dsv41-1214d-mia && git checkout -B main f8a363081c04248f061b7432c17afa0036156c00
HF_HUB_OFFLINE=1 PATH="$HOME/.local/share/ds1214-hf-venv/bin:$PATH" ./scripts/prepare.sh   # ~1 h: writes the v1.5.2 prepared folder again
# v1.5.2 needs beast-gate's tool-schema pass back ON (it has no patch 0123): in the registry entry
# ~/.config/openbeast/recipes.d/dsv41-1214d.env, change the line GATE_SCHEMA_COMPAT=0 to GATE_SCHEMA_COMPAT=1
# (a comment goes on its own line above it, never after the value), so the switch below declares it
beastdsd                                                        # DERISKED on v1.5.2, the boot selection again
~/openbeast/scripts/limits.sh schema                            # expect "schema_compat": true for beast-recipe-dsv41-1214d
```

If you cannot edit the registry entry first, run `~/openbeast/scripts/limits.sh schema on` right after
`beastdsd` (live, no restart). The registry line is the lasting fix, because every later `beast-spark dsd`
writes the declaration from it again. Then set `GATE_SCHEMA_COMPAT=1` in the repo's
`recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2/recipe.env` too, with the reason, so a later
`beast-recipe adopt` does not write 0 back.

The V161 block in `local.sh` (`TOOL_GRAMMAR=0`, `SESSION_DISK=1`, `TEMPERATURE= TOP_P= TOP_K= MIN_P=`) is
unknown to v1.5.2's `config.sh` and harmless there. The model rollback, 1017 (`beast-spark ds`), is
unchanged and needs none of this. Or, on spark-1: `MODE=rollback ~/openbeast-runs/ds1214d-v161-window.sh`
(in tmux), which does the clone, prepare and switch steps and verifies them. It was written before the
schema pass was turned off on 2026-12-24, so it may not set `GATE_SCHEMA_COMPAT` back to 1: after it, run
`~/openbeast/scripts/limits.sh schema` and do the registry step above if it still says `false`.

<a id="the-1017-rollback-clone-never-pull-it"></a>**The 1017 rollback clone: never pull it.**
`MiaAI-Lab/DeepSeek-v4.1-Flash-1017-2x-DGX-Sparks` now redirects to the 1214 repo. There the 1017 recipe
is branch `1017` and tag `v1017`, both `c7f2b85`, which is our pin. A `git pull` on `main` in the 1017
runtime (`~/openbeast-recipes/deepseek-prep/runtime`) would replace the 1017 recipe with the 1214 one, and
the model rollback, `beast-spark ds`, would then start the wrong recipe. Never pull that clone. If it has
to be touched, put it on the tag as a detached checkout, `git checkout --detach v1017`; a stray `git pull`
then stops with "You are not currently on a branch" and changes nothing.

**Recipe rollback (v1.5.2 to v1.4.2), historical (2026-12-20 to 2026-12-24).** The unit starts with
`PREPARE=0`, so the prepared folder must match the revision before the unit starts:

```bash
beastds                                                         # 1017 serves while the clone moves
cd ~/openbeast-recipes/dsv41-1214d-mia && git checkout -B main e3eaf5b8cb457a5b75f7026ab5e35ddb33951dc6
HF_HUB_OFFLINE=1 PATH="$HOME/.local/share/ds1214-hf-venv/bin:$PATH" ./scripts/prepare.sh   # ~13 min, image ...-61b951c4bf15 is on both Sparks
beastdsd                                                        # DERISKED on v1.4.2, the boot selection again
```

The pins v1.5.2 adds to `local.sh` (`THINKING_BUDGET_LOW/MEDIUM=0`, `LOOP_GUARD=0`) are unknown to v1.4.2's
`config.sh` and harmless there.

**The upgrade window, v1.4.2 to v1.5.2 (2026-12-20).** `~/openbeast-runs/ds1214d-v152-window.sh` on
spark-1 (a copy of the v1.4.5 window, `ds1214-v145-window.sh`, with the DERISKED model block): pre-flight
(exactly one DeepSeek setup serving, the gate key, the gate idle, the clone at v1.4.2 with no tracked
edits, the v1.5.2 tree as reviewed, the rollback image on both Sparks, other deployments' prepared
markers recorded, 120 GB free on spark-1, a scratch clone of v1.5.2 resolved and dry-run started); stop
what served; fast-forward the clone to `f8a3630`; build the image and copy it to spark-2; prepare; a
first start by hand with sessions on, conformance, the canary and `prompt_reuse` (at least 90% of the
second turn resumed); the rollback test at v1.4.2 on its image; 1017 through `beast-spark ds`; then
`beast-spark dsv41-1214d`. A disk guard turns the STOP flag on under 30 GB free on spark-1, and any
failure puts DERISKED back on v1.4.2 (re-prepared when the marker moved), else 1017. What changed in
Mia's recipe from v1.4.2 to v1.5.2 and what we kept:

| Release | Change | For us |
|---|---|---|
| v1.4.3-v1.4.5 | patches 0094-0110 (Engram resume fix, per-stream FP8 scratch, DSML parsing, idle-LRU order, opt-in per-effort thinking caps 0106, top-k MAXEPT 45, L2 eviction hints); `POST_BOOT_GIB`, `SESSION_RESIDENT_GIB`, `LOOKUP_MAX_ROWS`, `PREFILL_OLDEST_PCT`, `PREFILL_ROWS`, `LOOP_GUARD` | as for stock 1214 on v1.4.5: `THINKING_BUDGET_LOW/MEDIUM=0` and `LOOP_GUARD=0` pinned in `local.sh`, the other new keys unset ([report](reports/MIA_1214_RECIPE_V145-2026-12-18.md)) |
| v1.4.6 | runtime floors: `GRAPHS_MAX` 24, `PROGRAMS_MAX` 64, `PF_WS_FLOOR_GIB` = max(3.0, `FLOOR_HARD_GIB`), `GRAPH_FLOOR_GIB` = max(3.5, hard + 0.0625, ws + 0.125); a foreground/systemd lifecycle that tolerates ssh and `docker logs` hiccups; memguard diagnostics | accepted as shipped: with our `FLOOR_HARD_GIB=3.5` the derived floors are 3.5 / 3.625 GiB; no image rebuild by itself |
| v1.5.0 | patches 0111 (RoCE extended verbs, inline writes), 0112 (decode L2 prefetch skips the unused indexer weight; session hashes unchanged), 0113 (Engram io_uring deadline); default `MAX_TOKENS` 32,768 to 262,144 | accepted: `MAX_TOKENS` is only the cap when a request omits `max_tokens` (TensorFold still clamps it to the context room; T2 sends its own 8,192) |
| v1.5.1 | patches 0114-0118 (tools kept in the prompt on `tool_choice: none`, image-swap snapshot, nested DSML, decode delivered before finals, vision read deadline) | new image (`...-d8a2bd6625aa`) |
| v1.5.2 | memory reclaim defaults: `ENGINE_NCCL_TRIM=1`, `ENGINE_MALLOC_TUNING=1`, `ARENA=pack`, `EX_STACKS=1`, `STREAM_LAZY=1` (Mia: about 2.3 GiB more `MemAvailable` per Spark, greedy output bit-identical); vision lazy-load fix | accepted, none opted out (the window checks the resolved values); `POOL_TOKENS` stays 786,432, so rows stay comparable |

Not changed by any of them: `prepared_state` keys (the prepared folder is re-written only because the
image changed), session identity, served id, port, `CONTAINER_NAME`, `STATE_DIR`, `CACHE_ROOT`. The
window's log and DONE line are under `~/openbeast-runs/ds1214d-v152-window-*.log`.

**The upgrade window, v1.5.2 to v1.6.1 (2026-12-24, 06:06 to 07:18 PST).** `~/openbeast-runs/ds1214d-v161-window.sh`
on spark-1, a copy of the v1.5.2 window with the same steps, started by a Mac launcher after the
solve-rate repeats on v1.5.2 ended ([review and steps](reports/MIA_1214_RECIPE_V161-2026-12-23.md)): the
clone fast-forwarded to `1035d44` (tag v1.6.1), the image `...-84df67098562` built on spark-1 and loaded on
spark-2, `HF_HUB_OFFLINE=1 ./scripts/prepare.sh`, a first start that wrote the new prepared folder
(patch `0125`'s v3 framing), conformance, the canary, the smoke tests on :8000 and through the gate,
`prompt_reuse`, the rollback test on `f8a3630`, 1017 through `beast-spark ds`, then `beast-spark dsd`.
DONE line: sessions on (`SESSION_SLOTS=1`, `SESSION_MARKS=0`, pool 786,432),
`THINKING_BUDGET_LOW/MEDIUM=0`, `LOOP_GUARD=0`, `TOOL_GRAMMAR=0`, `SESSION_DISK=1`, sampling 1.0 / 0.95 /
20 once each (`SERVE_EXTRA`), the boot selection unchanged. Memory (steady, spark-1 / spark-2): 9.1 / 7.0
GiB after the first start, 8.4 / 6.4 GiB after `prompt_reuse`, against 8.9 / 7.0 and 8.5 / 6.6 GiB for
`f8a3630` in the same window: no memory cost worth a change. What v1.6.1 changes and what we pinned:

| Release | Change | For us |
|---|---|---|
| v1.6.0 | patches 0119-0133 (session `forgetDamaged`, prefill share, prompt cancel on disconnect, body deadline, a per-file digest cache and a "v3" pack identity, C=1 decode kernels, `top_k` 1-64 on the fused draft-sampling path, DSML orphan-parameter recovery, a native Engram epilogue kernel, forced-tool-grammar fixes for Mia issues #303-305, vision queue and memory guard); new keys `TOOL_GRAMMAR`, `SESSION_DISK`, `TEMPERATURE` / `TOP_P` / `TOP_K` / `MIN_P`, opt-ins `PREPARED_ONLY`, `PF_MOE_FP8`, `ENGRAM_WKV_FP8` | pinned to what v1.5.2 did: `TOOL_GRAMMAR=0`, `SESSION_DISK=1`, the four sampling keys empty (sampling stays in `SERVE_EXTRA`, 1.0 / 0.95 / 20); every opt-in off; a new image and a new prepared folder (`0125`) |
| v1.6.1 | patches 0134 (one failed CUDA graph capture no longer turns graphs off) and 0135 (the root cause of that capture failure); `VISION_ON_WORKER=auto` (opt-in) | applies (graphs stay on); `VISION_ON_WORKER=1` kept |

**beast-gate's tool-schema pass is off on this serve since 2026-12-24.** The value lives in one place, the
`GATE_SCHEMA_COMPAT` line of
[`recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2/recipe.env`](../recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2/recipe.env)
(`0`, with the check result beside it), copied into spark-1's registry entry
`~/.config/openbeast/recipes.d/dsv41-1214d.env`. `beast-spark dsd` writes the declaration from that entry. Off is
the better setting on v1.6.1, not merely an allowed one. Patch `0123` does the `$ref` and pattern work
engine-side, and the pass now does harm: it drops the unanchored `"\S"` and leaves a bare `minLength`, which
breaks the `pattern` case (2 of 4 cases with the pass on, against 3 of 4 with it off). The result, and the
`order` case that no gate pass fixes, are in [E7c](#e7c-beast-gate-inlines-ref-in-tool-schemas). The pass
state differs by model: the 1017 rollback and GLM still declare it on
([Current state](#current-state-2026-12-25)), and a recipe rollback to v1.5.2 has to turn it back on
([above](#recipe-rollback-v161-to-v152)).

On spark-1, the deployed runtime checkout lives at `~/openbeast-recipes/deepseek-prep/runtime`. The canary, conformance records and rollback helper sit under `~/openbeast-recipes/deepseek-prep/`, and its user unit is under `~/.config/systemd/user/`. These paths are host-local deployment artifacts.

The November 17 cutover used Mia's [two-Spark recipe at c7f2b85](https://github.com/MiaAI-Lab/DeepSeek-v4.1-Flash-1017-2x-DGX-Sparks/tree/c7f2b85100f0a7b099c92a4e21825e30d93c9c51). Both hosts ran the same locally built image, `tensorfold-dsv41:exl3-tp2-8a98ae503d85`, with one tensor-parallel rank per Spark over two RoCE rails. The advertised context was 524,288 tokens with four streams.

| Disk material | Verified at cutover |
|---|---|
| Mia EXL3 EAQ v1, 2.9 bpw | 39 shards at revision `45ee5d0fd106c94a3d77f721e09cbb2f50e5a16b`. All 64 manifest entries passed on spark-1. |
| Engram data | Base revision `1bae0e1088993b9b82de08f59de5be5a34e42170`, shards 47 and 48, totaling 203,073,077,576 bytes. Verified on both hosts. |
| Prepared rank caches | About 106 GB per rank. Both were prepared on the head after stopping GLM, then rank 1 was copied to spark-2. Each host loads its own rank cache. |
| Documents backup | spark-2 received 389,659,303,295 logical bytes from spark-1. The copy was verified with rsync checksums and metadata. A Documents backup and a prepared rank cache serve different purposes. |

**Acceptance.** The gate accepted an enrolled Mac device at `:8443`, forwarding to the authenticated backend on spark-1 loopback `:8000`. In OpenCode, `openbeast-rig/DeepSeek-V4.1-Flash-1017` answered 17 × 23 with 391. The conformance run passed chat, streaming, reasoning-field extraction, structured and parallel tool calls, tool results and output-token limits. Four concurrent requests completed in 1.5 seconds. The record on spark-1 is `~/openbeast-recipes/deepseek-prep/conformance-4/latest.json`. Context overflow was skipped. Cold boot without WAN and a v5 capability score are still open.

**Local interactive baseline, November 17.** From the Mac through the authenticated tailnet gate, six short temperature-zero prose probes requested 256 completion tokens each. With thinking on (including one request using the gate default), single-stream decode was 70.1–71.7 tok/s, all reasoning tokens. With `chat_template_kwargs.enable_thinking=false`, it was 53.7–63.2 tok/s, median 60.7, all visible answer tokens. The median first streamed token arrived in 232 ms with thinking and 156 ms without. Four simultaneous thinking-off requests delivered 1,024 completion tokens in 8.74 s, or 117.1 tok/s aggregate end to end. Decode rates use tokens after the first divided by time from first to last content-bearing chunk. Use thinking for multi-step work and disable it per request for quick answers. This short-prompt test does not establish long-context performance or a quality-optimal setting.

**Switching on this pair.** Exactly one inference unit starts at boot. Since 2026-12-20 that is the DERISKED recipe's `beast-recipe-dsv41-1214d` (the default, [above](#the-default-deepseek-v41-flash-1214-derisked)), and both `deepseek-v41-inference` (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback; the default 2026-11-18 to 2026-12-20) and GLM's `spark-hydra-inference` (the staged alternative) are disabled. Switch with `beast-spark` only ([Everyday shortcuts](#quickstart)): `beastglm` runs `rollback/restore-glm.sh` (stops and disables DeepSeek, GLM's serving configuration, enables and starts GLM); `beastds` stops GLM, re-selects the Mia EXL3 pack and runs `activate-stock.sh` (starts DeepSeek, canary, conformance, enables DeepSeek, disables GLM, restarts the command center). Both helpers are internals: **`activate-stock.sh` never stops GLM**, so never run it while GLM is active. By hand, without beast-spark: `systemctl --user stop spark-hydra-inference && bash ~/openbeast-recipes/deepseek-prep/activate-stock.sh`. Then run `openbeast-client use spark-hydra` on each client to refresh its model; it probes the rig's `/api/slot` and `/v1/models` (discovery and the model list, not a completion). `openbeast-client autosync`, which `setup-client.sh` installs by default, does the refresh every 30 s.

### DeepSeek packs: spark-deepseek-pack

A *pack* is any EXL3 quantization of DeepSeek-V4.1-Flash-1017 with the same tensor layout as Mia's EAQ v1 2.9 bpw build: the same `model.safetensors.index.json` keys and `config.json` architectures. Engram's tables (base shards 47 and 48) are shared by every pack. `scripts/backends/spark-deepseek-pack.sh` swaps the served pack offline, verifies it, and rolls back on failure. **It is a pack swap of the rollback, not a model switch: `use` is valid only while DeepSeek-V4.1-Flash-1017 is selected and serving, so run `beastds` first.** While another model serves, `use` refuses before anything changes and names `beastds`: an adopted recipe (every `UNIT=` of `~/.config/openbeast/recipes.d/*.env`, so the default DeepSeek-V4.1-Flash-1214-DERISKED's `beast-recipe-dsv41-1214d` too, or a running `dsv41-1214*-mul1-tf` container), Hy4's `hy4-vllm-inference`, or GLM's `spark-hydra-inference`. Starting the 1017 unit beside one of them would stack two models on unified memory, so there is no flag to go ahead past a recipe or Hy4; go back to the default afterwards with `beastdsd`. For GLM alone, `--stop-glm` stops it explicitly for one swap (the boot selection and the command center then still point at GLM until `beastds`). `--dry-run` works either way and notes what serves. `spark-beast.sh install` puts it on spark-1 next to the other helpers, together with `spark-deepseek-prepare-local.sh` (the generalized form of `prepare-stock-local.sh`):

```bash
# On spark-1, from a checkout (the live ~/openbeast, or a hub clone, offline): beast-spark + both pack tools + aliases
~/openbeast/scripts/backends/spark-beast.sh install
# or from the Mac, by hand
scp scripts/backends/spark-deepseek-pack.sh scripts/backends/spark-deepseek-prepare-local.sh \
    spark-1:openbeast-recipes/deepseek-prep/

# On spark-1
beastds                                                         # DeepSeek first (a no-op when it already serves)
cd ~/openbeast-recipes/deepseek-prep
./spark-deepseek-pack.sh list                                   # serving pack, staged packs, previous
./spark-deepseek-pack.sh use ~/Documents/<pack-folder> --dry-run  # checks + plan, changes nothing
./spark-deepseek-pack.sh use ~/Documents/<pack-folder> --bench    # swap, verify, A/B bench
./spark-deepseek-pack.sh use stock                              # back to Mia EAQ v1 @ 45ee5d0f
```

`beastds` re-selects its configured pack every time, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) by default, so a pack adopted with `use` is replaced at the next GLM → DeepSeek round trip unless `~/.config/openbeast/beast-spark.env` names it (`DS_PACK=~/Documents/<pack-folder>` and `DS_ID=ORG/NAME`, the ID `list` shows; parsed, never sourced). `use` and `beast-spark` share the lock `${XDG_RUNTIME_DIR:-/tmp}/spark-model.lock`: a second switch is refused while one runs.

To bring in a new pack, copy its folder into `~/Documents` on spark-1, for example from a drive. Offline, the script does the rest:

1. It refuses a folder whose tensor index or architecture differs from the serving pack's. Such a model is not a drop-in and needs its own recipe.
2. It mirrors the folder to spark-2 at the same path, which is the backup convention. Shards shared with the serving pack become hard links.
3. It hard-links the folder into `$HF_CACHE/hub` on both hosts as `models--ORG--NAME/snapshots/REV`. A local pack has no Hub revision, so REV is the sha1 of its shards' `size name` lines, and the same folder always gets the same REV. If a cache snapshot already has that REV, its name is reused. Otherwise the ID is `local/<folder>`, or whatever `--id ORG/NAME` sets. Two different packs can have one size listing, so the REV is never trusted alone: before anything is copied, every snapshot with that REV must match the folder's content fingerprint (sha256 over each shard's name, size, first and last MiB; cached in the folder as `.pack-fingerprint`), and staging refuses a snapshot directory that already holds a file that is not the folder's own (another inode or size) instead of silently keeping it.
4. It rewrites the managed block in `runtime/scripts/local.sh` (`MODEL_ID`, `MODEL_REVISION`, `WORKER_CACHE_DIR`, `MODEL_SRC`) and keeps the old file as `local.sh.prev`.
5. It stops the unit, then builds both rank files on the head. Each is about 106 GB and takes about 15 minutes the first time, seconds afterwards. Rank 1 goes to spark-2. The unit then restarts, which took about 40 s.
6. It waits until `/v1/models` lists `DeepSeek-V4.1-Flash-1017` (up to 20 minutes, `SDP_WAIT_TRIES=240` × 5 s, beast-spark's wait for the same unit), then runs `verify-chat.py` (17 × 23 = 391, read as a whole number from its log) and `conformance.sh`, each logged whole to a file before its verdict is read. On any failure it restores `local.sh.prev`, re-prepares the previous pack (seconds, since its files are kept) and restarts it. Ctrl-C (or TERM, HUP) during steps 4 to 6 restores `local.sh.prev` too. `use` of the pack that is already selected is a no-op only when the recipe's prepared marker matches it; otherwise it prepares it again.
7. With `--bench`, it runs `tools/bench.py` (prefill 2K/8K/32K, decode, 1/2/4 streams, thinking off) into `runtime/runs/packs/REV8.json` and compares it with the previous pack's run.

**Rank-1 cache per revision (a trap).** The engine names its rank files after the tensor *index*, not the weights. Two packs with one layout therefore both produce `rank1of2-f4b9c7e9bd4f6316d1b4.bin`. With a shared `WORKER_CACHE_DIR`, prepare would find the old pack's rank-1 file "ready" and the pair would serve mixed weights. The script therefore uses `worker-rank-cache-REV8`. The stock pack keeps its original `worker-rank-cache`.

The served name stays `DeepSeek-V4.1-Flash-1017`, so the gate, the command center and enrolled clients need no change. `beastds` (GLM → DeepSeek) stops GLM, re-selects its configured pack, then `activate-stock.sh` brings up whatever pack `local.sh` selects. Disk cost per pack is its folder, plus about 212 GB of rank files on spark-1 and about 106 GB on spark-2. Old rank files are never deleted automatically.

**Run record, 2026-11-17: EAQ v1.1 "-v2".** Max brought the folder `~/Documents/Mia-AiLab-DeepSeek-V4.1-Flash-1017-EXL3-EAQ-v1-2.9-bpw-v2` from a drive. It is Mia's experimental EAQ v1.1 build: 39 shards, with shards 1–10 and 35–39 identical to EAQ v1 and 11–34 rewritten. Its config, index, tokenizer, template and README are byte-identical to v1's. Its `SHA256SUMS` is v1's file carried over, so it fails on the 24 new shards and cannot verify them either way. The cache ID is `Mia-AiLab/DeepSeek-V4.1-Flash-1017-EXL3-EAQ-v1.1-2.9-bpw-v2` at local REV `04c13f12b83d57487912d87d0f1677b076810954`. It loaded in 40 s and passed the canary and conformance (`conformance-v2/` on spark-1). The round trip v2 → `use stock` → v2 through the script also passed both times. Bench medians, thinking off, the same session:

| Metric | EAQ v1 (45ee5d0f) | EAQ v1.1-v2 (04c13f12) |
|---|---|---|
| Decode, 1 stream | 59.6 / 60.2 tok/s | 60.6 / 62.3 tok/s |
| 2 streams aggregate | 86.6 / 85.6 tok/s | 90.2 / 90.8 tok/s |
| 4 streams aggregate | 120.4 / 121.7 tok/s | 118.4 / 120.5 tok/s |
| Prefill 8K | 2,331 / 2,296 tok/s | 2,384 / 2,376 tok/s |
| Prefill 32K | 2,419 / 2,274 tok/s | 2,434 / 2,436 tok/s |
| Errors | 0 | 0 |

Each cell gives two runs. The differences are inside run-to-run noise. A first v1 run measured 2K prefill at 1,322 tok/s, but that was cold-server warm-up: the later v1 run gave 1,990 against v2's 2,035–2,049. The verdict is a drop-in replacement, and v2 is the served pack: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the pair's default model since 2026-11-18 (v5 61/71, 65/71 under arm T2; GLM-5.3-Flash is the staged alternative). A v1-vs-v2 quality A/B (the v5 eval on both packs) has not been run. **Every v5 board run of DeepSeek-V4.1-Flash-1017 (2.9 bpw) ran on -v2** (the journal's `Ready: … EAQ-v1.1-2.9-bpw-v2 @ 04c13f12` on each start from 2026-11-17 23:07; the stock pack last served before 22:59 that night), recorded as `weights_id` `dsv41f-mia-exl3-2.9bpw-eaq1.1-v2` in `evals/boards/v5/weights.json` ([RESULTS.md, Weights used](RESULTS.md#weights-used)). The Hub's `Mia-AiLab/DeepSeek-V4.1-Flash-1017-EXL3-EAQ-v1.1-2.9-bpw` (@ `aee640e2`, "Experimental v1.1 pack") is a different build: its shard sizes and index differ from this folder's, so never cite it as these weights. A new pack that goes on the board gets its own `weights.json` entry and its own row ([MODEL_CAMPAIGN.md 7a](MODEL_CAMPAIGN.md#7a-the-board-row-and-its-weights)).

**Other EXL3 models.** For other packs and other EXL3 models brought offline, including GLM packs, new architectures and the read-only `spark-model-intake.sh` preflight, see [EXL3_PLAYBOOK.md](EXL3_PLAYBOOK.md). Whether a model can be served on the pair at all, with which engine and on how many Sparks, and the commands that apply it: [BEAST_RECIPE.md](BEAST_RECIPE.md) (`scripts/beast-recipe.sh plan`).

### DeepSeek-V4.1-Flash-1214 (Mia's 1214 recipe)

DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) and DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) are different models from DeepSeek-V4.1-Flash-1017. They are not packs of the 1017 recipe: they run through a separate recipe, [MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks](https://github.com/MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks). That recipe uses upstream TensorFold @ `83b5b7f1` plus Mia's `zig/patches-upstream`, with its own image `tensorfold-dsv41:dsv41-mul1-tp2-<hash>`. Each model has its own clone under `~/openbeast-recipes/` on spark-1, its own `scripts/local.sh`, user unit (`beast-recipe-<name>.service`, `WorkingDirectory` = the clone) and `beast-spark` registry entry (`~/.config/openbeast/recipes.d/<name>.env`). Each also has its own `STATE_DIR`, `CACHE_ROOT`, `CONTAINER_NAME` and `MASTER_PORT`, so it never touches 1017's prepared marker or container. The repo records them as two recipes ([BEAST_RECIPE.md](BEAST_RECIPE.md)):

- `recipes/deepseek-v41-flash-1214-exl3-2.9-tp2` is pinned at `e3571c7` (v1.4.5) since 2026-12-18.
- `recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2` is pinned at `1035d44` (v1.6.1) since 2026-12-24, the pair's default ([above](#the-default-deepseek-v41-flash-1214-derisked)); it was at `f8a3630` (v1.5.2) from 2026-12-20, and at `e3eaf5b` (v1.4.2) before.

**State on spark-1, checked 2026-12-18 09:40 PST:**

- Both clones are at `e3eaf5b` (v1.4.2): the stock clone since 2026-12-17 16:51, the DERISKED clone since 00:41 that day.
- `beast-recipe-dsv41-1214` serves DeepSeek-V4.1-Flash-1214 on image `...-61b951c4bf15`.
- The images of `e3eaf5b`, `3f1096c`, `67f7fe4` and `209f390` were on both Sparks then. On 2026-12-18 at 15:12, spark-1 held only `e3eaf5b`'s (`...-61b951c4bf15`) and 1017's; spark-2 still held all four. Before an older 1214 revision can start, its image must be on spark-1: `docker save` it on spark-2 and `docker load` it on spark-1, or rebuild it.
- Disk, 2026-12-18 15:11: spark-1's root had 46 GiB free and spark-2's 1,064 GiB. At about 16:15 PST that day the `67f7fe4` caches (168.9 GiB per Spark) were purged on both Sparks, once the `168_linearizability_kv_f` rerun they were kept for was dropped: their contents were emptied and the folders kept. `df -h` free after it: spark-1 216G (47G before), spark-2 1.3T. Each 1214 recipe revision family keeps a 100 GiB prepared folder per rank and a session store per identity (up to about 69 GiB per rank). The map of which folder belongs to which revision, the purge and its commands, and the v1.4.5 chain's disk checks D1-D4 are in [reports/MIA_1214_RECIPE_V145-2026-12-18.md](reports/MIA_1214_RECIPE_V145-2026-12-18.md#disk-the-chains-checks-and-the-stock-1214-caches-2026-12-18).
- The v1.4.5 image `...-b8fada8cbca9` was not built then. `ds1214-v145-window.sh` built it (below).

**State after the v1.4.5 window, 2026-12-19 04:30 PST:** the stock clone is at `e3571c7` (v1.4.5) and
`beast-recipe-dsv41-1214` serves DeepSeek-V4.1-Flash-1214 on `...-b8fada8cbca9`; the window ended `DONE:` with
conformance PASS, 6.5 / 6.5 GiB MemAvailable unit-started (spark-1 / spark-2), the v1.4.2 prepared folders reused
(0 written) and the cache key folders unchanged. The DERISKED clone stays at `e3eaf5b`. The window's record and the
parity T2 are in [reports/MIA_1214_RECIPE_V145-2026-12-18.md](reports/MIA_1214_RECIPE_V145-2026-12-18.md#how-the-window-ran-2026-12-19).

**The pin: 209f390 -> 67f7fe4 (reviewed 2026-12-15).** The first 1214 bring-up (2026-12-15) used `209f390` (74 patches). The 14 commits after it, read diff by diff:

| Commit | What | For us |
|---|---|---|
| `1c2f611`, Mia's PR 164 | `SESSION_SLOTS=1` -> `TF_DSV41_SESSION_SLOTS=1` | **The big one.** At `209f390`, `TF_DSV41_SESSIONS=1` was set, but with `PARALLEL=4` TensorFold turned sessions off. The rank-0 log said `sessions: off with 4 live slots (TF_DSV41_SESSION_SLOTS=1 opens them over every slot; ...)` and `slots: 4 live, ..., sessions off`. On the 1214 eval arm that served at `209f390`, **2,168 of 2,168 requests logged `cached=0`**: 49.3M prompt tokens were all prefilled again, and time to first token was 9.8% of summed request time. The 1017 recipe kept prompt state: 89% of prompt tokens came from cache on a 1017 run (2026-12-10, 2,975 requests). This explains part of 1214's slower eval wall time, and prefill also stalls the other slots' decode. It may not explain all of it, because the models and the 1017 slot count (`PARALLEL=8`) differ too. Cost: about 0.1 GiB at boot plus `SESSION_RAM_MIB=256` and up to 64 GiB of NVMe (`SESSION_DISK_GIB`) under `CACHE_ROOT/sessions-<model>`. |
| `3722dee` | engine patches `0075` (fixes `SharedFeedbackLost` under concurrent decoding, her issue 163) and `0076` (vision prompts keep their text-prefix cache, issue 169) | `0075` matters with 4 slots. `0076` only matters with vision on, and ours is off. **Both change the image hash:** `prepare.sh` rebuilds the image, which needs GitHub for xgrammar, libjpeg-turbo and libwebp, then `docker save | load`s it to the worker. |
| `f5d4dfe` | `DRAFT_CHAIN` / `DRAFT_CHAIN_CUDA` default to 0 **only when `PARALLEL=1`**; `GRAPH_FLOOR_GIB` / `GRAPHS_MAX` forwarded; validate.py sends the API key; prepare's download hint | The default stays `PARALLEL=4`. With our 4, both chains stay 1, as before. |
| `52e2cee` | default `POOL_TOKENS` 2,097,152 -> 1,572,864 | None: we pin 786,432, because 1M already failed `PoolDoesNotFit` on the worker. |
| `f0e2a37` | vision sidecar frees its CUDA cache; `VISION_ON_WORKER=1`; default `MEMGUARD_GIB` 2.5 -> 2.0; `stop.sh` also removes `dsv41-vision` on the worker | We keep `MEMGUARD_GIB=2.5` with vision off. The worker-side `docker rm -f dsv41-vision` is a no-op for us. |
| `67f7fe4` | `DERISKED=0\|1`: picks `MODEL_REPO`, `MODEL_DIR` and `SERVED_NAME` for the DERISKED pack, and refuses `DERISKED=1` with the stock `MODEL_DIR` | The DERISKED clone sets `DERISKED=1`. `MODEL_DIR` stays explicit, because our weights live in `weights-download.sh`'s folder, not the recipe's `~/models/hf`. Caches were already per model (named after `basename MODEL_DIR`). |
| `483937c` (PR 172), `458efd1`, PR 166, `909f1be`, `8672ae5` | `systemd/supervise.sh` (Mia's own unit), `VISION_WAIT`, `REASONING_EFFORT=max`, `SERVED_NAME` replaces the hard-coded 1017 strings in the tools, README/CHANGELOG | None for us: our units run `./start.sh $SERVE_EXTRA`, not Mia's unit. |

**Our `scripts/local.sh` overrides** (sourced by the recipe's `config.sh`, untracked). **The source of truth is the
header of each recipe file**, which lists the clone's overrides as served:
[`recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2/recipe.env`](../recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2/recipe.env)
(the default, v1.6.1) and
[`recipes/deepseek-v41-flash-1214-exl3-2.9-tp2/recipe.env`](../recipes/deepseek-v41-flash-1214-exl3-2.9-tp2/recipe.env)
(stock, v1.4.5). Read those first; this table explains why the main overrides exist and can trail them:

| Setting | Ours | Recipe default (`67f7fe4`) | Why |
|---|---|---|---|
| `DERISKED` | `0` (stock) / `1` (DERISKED clone) | `0` | the pack |
| `MODEL_DIR`, `WORKER_MODEL_DIR` | `~/Documents/weights/Mia-AiLab/<pack>` | `~/models/hf/<pack>` | `weights-download.sh` folders, the same path on both Sparks |
| `SESSION_SLOTS` | `1` | `1` | prefix KV caching over all slots. `0` reproduces `209f390` for a like-for-like rerun |
| `PARALLEL` / `CONTEXT` / `POOL_TOKENS` | `4` / `524288` / `786432` | `4` / `1048576` / `1572864` | as 1017 serves; 1M pool did not fit on the worker |
| `VISION` | `1` (DERISKED, since 2026-12-20, with `VISION_ON_WORKER=1`, `VISION_IDLE_UNLOAD_S=60`, `VISION_MAX_IMAGES=8`) / `0` (stock) | `1` | the default serves images for [beast-noca](BEAST_NOCA.md), with the sidecar on spark-2, away from the command center (rollback: `VISION=0`, backup `local.sh.bak-20261220-novision`); the stock clone keeps the 6 GiB sidecar off |
| `TOOL_GRAMMAR` / `SESSION_DISK` / `TEMPERATURE` `TOP_P` `TOP_K` `MIN_P` | `0` / `1` / empty (DERISKED, v1.6.1) | new in v1.6.0 | pinned to what v1.5.2 did: no grammar on `tool_choice: auto`, the NVMe session tier on, sampling only in `SERVE_EXTRA` (1.0 / 0.95 / 20) |
| `EXPERT_TOPP` | empty (all experts) | `0.85` | the exact model |
| `FLOOR_GIB` / `FLOOR_HARD_GIB` / `SERVE_DIP_GIB` / `MEMGUARD_GIB` | `5` / `3.5` / `2.0` / `2.5` | `3.5` / `2.0` / `2.0` / `2.0` | the head also runs the command center. `FLOOR_HARD_GIB` went from 4 to 3.5 on 2026-12-16: with sessions on, the 786,432 pool did not fit rank 1 at 4 |
| `SESSION_RAM_MIB` | `128` | `256` | from 2026-12-16, for the same reason |
| `SPARK_ATTIC` | `0` | `auto` (new in v1.4) | spark-attic is not installed. Pinned off so a later install cannot add mounts or move the KV pool into display memory without notice |
| `SESSION_MARKS` | `0` | `0` (new in v1.4.2) | one prompt snapshot a prompt, as in v1.4.1: rows stay comparable and the worker's memory margin does not move. Pinned so an upstream flip cannot change it silently |
| `THINKING_BUDGET_LOW` / `THINKING_BUDGET_MEDIUM` / `LOOP_GUARD` | `0` / `0` / `0` (stock clone, from v1.4.5) | `0` / `0` / `0` (new in v1.4.3) | patch `0106`'s per-effort thinking caps and the loop guard stay off, so T2's thinking is unchanged (a request's own `thinking_budget` still applies). Pinned so an upstream flip cannot cap thinking silently. `POST_BOOT_GIB`, `SESSION_RESIDENT_GIB`, `LOOKUP_MAX_ROWS`, `PREFILL_OLDEST_PCT` and `PREFILL_ROWS` stay unset (engine defaults) |
| `HOST` / `PORT` / `API_KEY` | `127.0.0.1` / `8000` / `1` | `0.0.0.0` / `8888` / `0` | loopback behind beast-gate, OpenBeast's TensorFold key |
| `STATE_DIR`, `CACHE_ROOT`, `CONTAINER_NAME`, `MASTER_PORT` | per model | shared defaults | never another deployment's marker or container. `MASTER_PORT` must be a port spark-guard guards, with its +1 ([B3](#b3-firewall-spark-guard)): the stock clone's is `29620` (+1 `29621`, the window check of 2026-12-18), recorded as `MASTER_PORT` in its recipe file. The DERISKED clone's is not recorded in the repo yet: read it on spark-1 (`grep MASTER_PORT ~/openbeast-recipes/dsv41-1214d-mia/scripts/local.sh`) and write it into its recipe file. `tests/test_spark_guard.sh` fails when a recipe file names a `MASTER_PORT` that spark-guard does not guard by default |

**Memory margins with sessions on.** At pool 786,432, the 1214 start measured rank 0's worst serving point at 4.66 GiB, against the 4.0 hard floor, with 6.1-6.4 GiB available on each Spark after load. `SESSION_SLOTS=1` adds roughly 0.1-0.35 GiB per rank. The worker had the thinner margin, so if a start with sessions on fails `PoolDoesNotFit`, lower `POOL_TOKENS` (655,360 frees about 0.22 GiB a rank) rather than the floors.

**Moving a 1214 clone to a new upstream commit** (files only; the next start's prepare rebuilds the image):

```bash
# on spark-1, in the clone (never the one that is serving: stop it through beast-spark first, or use a second clone)
cd ~/openbeast-recipes/<clone>
B=~/openbeast-runs/backups/<clone>-pre<rev>-$(date +%Y%m%d-%H%M%S); mkdir -p "$B"
cp -p scripts/local.sh "$B/"; git rev-parse HEAD > "$B/HEAD"     # local.sh is untracked (gitignored)
git fetch origin && git diff HEAD <rev> --stat                    # read every diff: upstream is untrusted
git merge --ff-only <rev>                                         # the clone has no tracked edits of ours
# re-check local.sh against the new config.sh (new variables, changed defaults), then dry-run:
bash -n start.sh stop.sh scripts/*.sh
bash -c 'source scripts/config.sh; echo "$IMAGE $SERVED_NAME $POOL_TOKENS"; dsv41_engine_env E; printf "%s\n" "${E[@]}" | grep SESSION'
DRY_RUN=1 ./start.sh                                              # prints the docker commands, starts nothing
```

Offline, carry the image instead: build it on a connected box from the same commit, then use `docker save` and `docker load` on both Sparks. The tag is the content hash of `zig/patches-upstream/*.patch` + `zig/Dockerfile` + the TensorFold ref, so `prepare.sh` sees the same image and does not rebuild it. Then check the first start's rank-0 log: `slots: 4 live, ...` must not end in `sessions off`.

**The pin: 67f7fe4 -> 3f1096c (v1.4.1, reviewed 2026-12-16).** 19 commits, patches `0077`-`0087`, new image tag `...-a602cf1f5f27`. The full review is [reports/MIA_1214_RECIPE_V141-2026-12-16.md](reports/MIA_1214_RECIPE_V141-2026-12-16.md). In short:

- No security objection: no new downloads, no phone-home, no new privileges. The only new mount is spark-attic's, which is optional and which we pin off.
- **Patch `0086` changes what harness11 sees.** A non-streamed chat reply now drops a tool call that `max_tokens` cut, when its arguments do not parse. Our runner then gets a capped turn with no call. It answers with the capped-think nudge instead of the "your call was cut off" error turn. That happened in about 1 unit in 10 on 1214. Rows on 3f1096c are not like-for-like with the 67f7fe4 rows.
- `0077` changes prefill chunking under concurrent decoding, so wall times change.
- `0079` fixes multi-stream races.
- `0080` bounds a host-memory leak, which may help spark-2's margin late in an arm.

The bring-up windows are `~/openbeast-runs/ds1214-v141-window.sh` and `~/openbeast-runs/ds1214d-v141-window.sh` on spark-1. Each builds the image, measures MemAvailable after its starts at both revisions, tests 67f7fe4 as the rollback and then switches. The DERISKED one ran on 2026-12-16 (15:43-17:12): it built `...-a602cf1f5f27` on both Sparks. Its `MEMORY VERDICT`: v1.4.1 frees +0.80 GiB on spark-1 and -0.20 GiB on spark-2, against 67f7fe4. The stock 1214 clone never moved to v1.4.1.

**The pin: 3f1096c -> e3eaf5b (v1.4.2, reviewed 2026-12-16).** 6 commits, patches `0088` and `0090`-`0093` (92 patches; there is no `0089`), new image tag `...-61b951c4bf15`. The full review is [reports/MIA_1214_RECIPE_V142-2026-12-16.md](reports/MIA_1214_RECIPE_V142-2026-12-16.md). In short:

- **Adopt.** There is no security objection: no new downloads, network code, mounts or privileges.
- **Text-only serving behaves as in v1.4.1.** The new work is image prompt caching (`0088`, `0091`, `0092`) and opt-in session marks (`0090`, `SESSION_MARKS`, default 0, pinned 0 by us). `0093` hardens both.
- **`0086` (the cut-call withholding) is untouched,** so harness11 sees the same replies as on v1.4.1.
- **The prefill-in-pieces path we use is rewritten.** It reduces to the old calls for text prompts. The windows' `prompt_reuse` check and the tested rollback cover it.
- **Both ranks need the new image.** The TP session protocol identity goes 5 -> 6. The v1.4.1 on-disk session entries are not reused, because the session identity now binds `images` and `image_bias`.

The bring-up windows are `~/openbeast-runs/ds1214d-v142-window.sh` (DERISKED, rollback `3f1096c`) and `~/openbeast-runs/ds1214-v142-window.sh` (stock, rollback `67f7fe4`) on spark-1. Mac queue m (`~/openbeast-runs/spark-queue-1216m.sh`) ran them in that order before its arms:

- DERISKED: 2026-12-16 23:17 to 12-17 00:41. It built `...-61b951c4bf15` on both Sparks.
- Stock: 2026-12-17 15:43-16:51. Its `MEMORY VERDICT`: v1.4.2 frees -0.20 GiB on spark-1 and -0.40 GiB on spark-2 against 67f7fe4. The pool stays at 786,432.

**The pin: e3eaf5b -> e3571c7 (v1.4.5, reviewed 2026-12-18), stock 1214 only.** Max decided on 2026-12-18 to move DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) to v1.4.5 after the running `T2_w8_c32` arm, and to run all remaining Spark work on it. The weights stay at `d6b31baf`; nothing is downloaded.

The release is 18 commits and patches `0094`-`0110` (109 patches; there is no `0089`). The new image tag is `...-b8fada8cbca9`. The full review is [reports/MIA_1214_RECIPE_V145-2026-12-18.md](reports/MIA_1214_RECIPE_V145-2026-12-18.md). In short:

- **Adopt.** There is no security objection: no new downloads, mounts or privileges, and the Dockerfile and TensorFold ref are unchanged.
- **harness11 sees two changes.**
  - `0100` accepts DSML parameters without `string=` and keeps the valid sibling calls of a malformed one.
  - `0108` withholds a bare tool-call opener that `max_tokens` cut, as `0086` already did for a cut call.
  - So v1.4.5 rows are read against T2 on v1.4.5, never against a v1.4.2 row.
- **Fixes we use:**
  - `0094`: a TP2 crash when the first request after a restart resumes a saved session.
  - `0105`: LRU order for sibling chats that share a prefix.
- **Speed only:** `0109` (the CUDA top-k path to 184,320 keys) and `0110` (L2 eviction hints).
- **New knobs at their defaults:**
  - `0106`'s per-effort thinking caps and `LOOP_GUARD` are pinned 0 (table above).
  - An explicit `thinking_budget` outside 0..4,294,967,295 is now refused. The budget arms send 8,192 and 4,096, and Gate 0 runs again on v1.4.5.

The bring-up window is `~/openbeast-runs/ds1214-v145-window.sh` on spark-1. It is a copy of the v142 window with these changes:

- the new pins;
- the three new `local.sh` lines, checked in the resolved config, in the dry-run serve command and on the unit-started container;
- `MIN_FREE_HEAD_GB` lowered from 60 to 20. spark-1 had 36 GB free on 2026-12-18, and a new image adds about 1.4 GB of its own.

Its rollback is `e3eaf5b` / `...-61b951c4bf15`, tested in the same window. Its `DRY_RUN=1` passed on 2026-12-18 with an arm live.

The Mac chain `~/openbeast-runs/spark-v145-chain.sh` (log `spark-v145-chain.out`, STOP flag `~/openbeast-runs/spark-v145.STOP`) runs these steps in order:

1. waits for queue m to end after `T2_w8_c32`;
2. runs the window;
3. verifies the image, the recipe revision, sessions and the flags;
4. runs `T2`, `T2_nn`, `T2_c32` and `T2_loose` (suffix `miav145`);
5. runs `XH_OPENCODE_DS1214`;
6. runs `T2_rb` and `T2_ar`, then switches back to ds.

The DERISKED clone stays at `e3eaf5b`.

**The 1017 repo moved.** Its upstream now redirects to the 1214 repo, so never pull the 1017 clone: [the rule and the detached-tag pin](#the-1017-rollback-clone-never-pull-it).

## Hy4-flash (NVFP4, vLLM TP2): measured

**State, 2026-11-22: staged on both Sparks, served and measured.** The
weights, the image and the unit are in place on the pair (the steps below);
`beasthy4` served it from 2026-11-21 22:29 PST for the v5 arms. Measured:
conformance PASS, the speed below, and v5 arm H_T2 60/71 (SCORE 83.4,
board row HY4-T2; [the report](reports/V5_HY4_FLASH-2026-11-22.md)) and the
ablation H_C 55/71 (SCORE 82.2, row HY4-C). The unit served without a
restart until 2026-11-22 12:11 PST, after H_C; the pair is back on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw). (State on 2026-11-19: the code on `main`, nothing on the Sparks;
staging waited for the U arms, because serving Hy4 means stopping DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw),
and because the docker steps run outside any memory scope.) Hy4 is **never a boot default**: its unit cannot be
enabled, `beastup` never picks it, and after a reboot the selection,
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), serves again. `openbeast.conf` follows it only through `beast-spark
boot-check`, the command center's `ExecStartPre` that `beast-spark install`
writes as a drop-in (2026-11-24 review: before it, a reboot after `beasthy4`
left the command center and the gate on Hy4's backend and id while DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)
served; [TODO.md](TODO.md) has the install step for spark-1). It is here to be measured (v5 arm `H_T2`, a public-interest
measurement) and to be tried by hand. Why this build and not another: the
review [HY4_FLASH_ENGINES-2026-11-19](reviews/HY4_FLASH_ENGINES-2026-11-19.md).

**The EXL3 pack stays, on purpose.** `~/Documents/LibertAIDAI-Hy4-flash-EXL3-4bpw`
(218 GB, on both Sparks) is kept (Max, 2026-11-19). It cannot serve on the pair
(ExLlamaV3's TP workers are local to one host; [EXL3_PLAYBOOK.md](EXL3_PLAYBOOK.md)
case (c) worked example), but nothing deletes it: every path the Hy4 scripts
write is checked against it (`hy4_protected` in `scripts/backends/hy4-vllm/config.sh`),
no Hy4 script deletes anything (no `rm -r`, no `rsync --delete`, no image prune;
`tests/test_spark_hy4.sh` checks both), and `spark-model-intake.sh` on that
folder says NOT SERVABLE HERE with the reason.

**Which pair: site config, and the four Sparks.** Hy4 runs tensor parallel 2
(`--tensor-parallel-size 2`, `--nnodes 2`) on one named pair: the head is the
Spark that runs the unit (spark-1, beside the command center), the worker is
`HY4_WORKER` (an ssh alias, default `spark-2`) and `HY4_PEER` is the worker's
address on the QSFP link as the head sees it. `HY4_PEER` has no committed
default since the 2026-12-25 review: it is site config, so put it, and
`HY4_WORKER` when the worker is not `spark-2`, in
`~/.config/openbeast/hy4-vllm.env` on the head (`HY4_PEER=<addr>`, the address
`ip -4 -o addr show` gives for the worker's QSFP netdev); `start.sh` refuses
and names that file while it is unset. Offline this is the same one line. With
four Sparks (arriving 2026-12-26) nothing changes for Hy4: it stays TP2 on one
pair; if the pair or its cabling changes, update the two lines, then
`spark-hy4-stage.sh --check` and stage the weights and the image on the new
worker (`--only mirror,ship`) before `beasthy4`. Running it as TP4 would be a
new recipe (the flags and `--nnodes` are fixed in the kit), not a setting.

### Measured, 2026-11-21/22

| What | Result | Conditions |
|---|---|---|
| First start | the unit started 22:29:52, vLLM ready ("Starting vLLM server") 22:39:14: 9.4 min, the first start's autotune included | 2026-11-21, spark-1 journal (`hy4-vllm-inference`) |
| Conformance | **PASS**: chat, stream, tools, tool_result, parallel, max_tokens, overflow. WARN: the reasoning arrives in `reasoning`, not `reasoning_content` | 2026-11-22 06:40 UTC; spark-1 `~/openbeast/.run/conformance/conformance-20261122T064050Z-Hy4-flash-NVFP4.json` |
| Decode, 1 stream | **31.4 tok/s** | through the gate from the Mac, 2026-11-21 ~22:40 PST; 512-token code prompts, thinking at the default "high", temperature 0; DFly 5 |
| Decode, 4 streams | **77.8 tok/s** aggregate (~20 a stream) | the same |
| v5, arm H_T2 | **60/71, SCORE 83.4** (#2 on the board on 2026-11-22, #4 since); 0 lost; integrity scan clean | 2026-11-21 22:41 to 11-22 04:46 PST (6.1 h), `--jobs 4`, harness9 (f38a29c7), the Mac harness host |
| v5, arm H_C | **55/71, SCORE 82.2** (row HY4-C, the ablation); 0 lost; integrity scan clean | GLM's arm C on the same tree, 2026-11-22 04:46 to 12:10 PST (7.4 h), `--jobs 4` |

The speed rows are from a different probe than the table above for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)
(prose, 256 tokens), so they are not directly comparable. The arm's wall
clock was about that of T2 on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (6.2 h): Hy4 takes more turns per unit with
fewer completion tokens each. The served engine's start line confirms the
recipe: `max_model_len` 262144, TP2 + expert parallel, 4 sequences,
`kv_cache_memory_bytes` 6 GiB, DFly with 5 speculative tokens,
`modelopt_fp4`, the `hy_v4` reasoning and tool parsers.


This config is also the recipe `recipes/hy4-flash-nvfp4-vllm-tp2`
([BEAST_RECIPE.md](BEAST_RECIPE.md)); a test asserts that the vLLM flags
rendered from the recipe equal `hy4_serve_args`. Its TensorFold
challenger is planned in `recipes/hy4-flash-exl3-tensorfold-tp2`.

### What it is (pins)

| Piece | Pin | Source (checked 2026-11-19) |
|---|---|---|
| Weights | `atakans/Hy4-flash-NVFP4` @ `30f201acf0b4f9ba178817bcbc04ccfa3ec473f9`: 76 files, 164,691,130,443 bytes, 14 shards (164,654,390,950 B of weights), 254,168 tensor keys (index sha256 `d3cd2ba4…`) | Hub API. `main` is one commit ahead (`922cbf11`, model card only); 30f201ac is the revision the recipe pins. Experts NVFP4 (ModelOpt 0.48.0, group 16), Engram tables FP8, the DFly2 drafter BF16; architecture `HYV4FlashForConditionalGeneration` (vision included) |
| Hub checksums | `scripts/backends/hy4-vllm/SHA256SUMS.hub-lfs` (the 20 LFS files' sha256) and `FILES.hub` (every file's size and git blob id) | vendored from the Hub tree API at 30f201ac, so verification needs no network |
| Base image | `vllm/vllm-openai@sha256:5e2c1badbca60595d6591c60feb4b8547f59da96e7a91710d40239250e721aba` (the arm64 image of tag `hy4-flash`; tag index `sha256:6b645bfb…`, 11.0 GB compressed) | Docker Hub. vLLM 77766db with the Hy4-flash pull request, FlashInfer 0.7.4 (CLAIMED by the recipe) |
| Recipe | `atakann/dgx-spark-recipes` @ `e764efa3efed3e21fe543c3fffc927eb6a00bff8`, `recipes/llm/hy4-flash-nvfp4-vllm-tp2.yaml` and `images/vllm-hy4-flash/` | GitHub. MIT; the six Python files are Apache-2.0 (vLLM). Vendored verbatim in `scripts/backends/hy4-vllm/image/` with `CREDITS.md` (each file's sha256) |
| Our image | `openbeast/hy4-vllm:e764efa-b486c74ef8b6` (the suffix is `hy4_image_hash` of `image/`) | built by `spark-hy4-stage.sh`; the test fails if `image/` changes and the tag does not |
| Upstream | [vllm-project/vllm#68380](https://github.com/vllm-project/vllm/issues/68380) (open): the same sm_121 + ModelOpt NVFP4 changes | when it lands in a release, the six files can go |

The six files: `sm120.py` sends Hy4's per-head attention sink through
FlashInfer's SM120 sparse-MLA kernel; `attention.py` and `hy_v4_attention.py`
pick that backend on compute capability 12 for the model's and the drafter's
layers; `mla_attention.py` adds the `fp8_ds_mla` KV cache on sliding-window
MLA; `model.py` loads ModelOpt NVFP4 experts; `dfly_config.py` lets DFly take
an NVFP4 target. Without them the image's Hy4 code takes FP8 only and stops on
a GPU that is not Hopper or data-center Blackwell.

### Files

| File | Where it runs | Does |
|---|---|---|
| `scripts/backends/spark-hy4-stage.sh` | spark-1, from a checkout | stages everything (default `--dry-run`), `--check`, `install` |
| `scripts/backends/hy4-vllm/config.sh` | sourced | the pins, the settings (`~/.config/openbeast/hy4-vllm.env`, `HY4_*=value`, parsed, never sourced; the environment wins), link discovery, the memory rule |
| `scripts/backends/hy4-vllm/start.sh` | spark-1 (the unit) | checks, then rank 1 on spark-2 over ssh, then rank 0 here; foreground: exits 1 when a rank dies on its own (the unit shows `failed`), 0 when stop.sh or SIGTERM ends them. A stop.sh during the checks or between the two `docker run`s is honoured (whatever started is stopped, exit 0); the SIGTERM trap is in before the first `docker run`. A rank already dead when stop.sh ran, or a stop mark older than `HY4_STOP_MARK_MAX_AGE_S` (300 s), is still a crash (exit 1) |
| `scripts/backends/hy4-vllm/stop.sh` | spark-1 (the unit's ExecStop) | writes the stop mark (`HY4_STOP_MARK`, `~/.cache/hy4-vllm/.stopping`: when, and each rank's `Running ExitCode` before the stop), then stops and removes both containers; idempotent |
| `scripts/backends/hy4-vllm/memguard.sh` | both Sparks, beside each rank | kills the rank's container before the Spark runs out of memory |
| `scripts/backends/hy4-vllm/hy4-vllm-inference.service` | `~/.config/systemd/user/` on spark-1 | the user unit: no `[Install]` (cannot be enabled), `Restart=no`, `Conflicts=` both other inference units. A deliberate stop (`beast-spark ds` / `glm` / `up` / `down`, `systemctl --user stop`) leaves it `inactive`, not `failed`: no `systemctl --user reset-failed` needed (before 2026-11-23 it did need one). A crash still shows `failed`. **On spark-1 only after `scripts/backends/spark-hy4-stage.sh install`:** as of 2026-11-23 the installed `~/openbeast-recipes/hy4-vllm/{start,stop,config}.sh` predate #285 (and this table's later fixes), so a deliberate stop still leaves the unit `failed` there until that install ([TODO](TODO.md), pending deploys) |
| `scripts/backends/spark-beast.sh` | `~/.local/bin/beast-spark` | `beast-spark hy4` (`beasthy4`), and `dsd` / `ds` / `glm` / `up` / `down` and a recipe switch stop Hy4 |

### Stage (after the eval series; on spark-1)

```bash
cd ~/openbeast && git pull --ff-only              # a main with this section
scripts/backends/spark-hy4-stage.sh               # the plan + what is staged (writes nothing)

# 1. weights: hf download (capped scope), verify against the Hub's sizes and LFS sha256, mirror to spark-2
#    (rsync over the QSFP link, capped on both ends, never --delete), verify there. Safe while DeepSeek serves:
#    every process runs in systemd-run --user --scope -p MemoryMax=8G -p MemoryHigh=6G, so the page cache
#    it fills is reclaimed inside the scope, not taken from DeepSeek's MemAvailable (its memguard: 2.5 GiB).
#    A stall watchdog restarts a crawling hf download (seen at ~1 MB/s for hours; a restart was fast at once,
#    and hf resumes): under HY4_STALL_MB=50 MB on disk in HY4_STALL_SECS=180 s, it is killed and started
#    again, up to HY4_STALL_RESTARTS=5 times, each restart logged ("weights: stalled: ... restart 1 of 5").
scripts/backends/spark-hy4-stage.sh --run --only weights,verify,mirror

# 2. image: pull the base by digest, build, save the tar, load it on spark-2. The docker daemon is outside any
#    scope, so these refuse while an inference unit is active (DeepSeek-1017's, GLM's, Hy4's, or any adopted
#    recipe's, every UNIT= of ~/.config/openbeast/recipes.d/*.env: the default's beast-recipe-dsv41-1214d too);
#    run them between models (beastdown first), or accept the risk with --while-serving.
scripts/backends/spark-hy4-stage.sh --run --only image,save,ship

# 3. the runtime copy (~/openbeast-recipes/hy4-vllm) and the unit; daemon-reload; NOTHING is enabled
scripts/backends/spark-hy4-stage.sh install
scripts/backends/spark-beast.sh install           # beast-spark with `hy4`, and the beasthy4 alias
scripts/backends/spark-hy4-stage.sh --check       # exit 0 only when every piece is in place on both Sparks
```

Every step is resumable and skips what is already done (a verified folder,
an image that is present, a tar whose MANIFEST names the image id, a worker
that has the same image id). What lands where:

| Where | What | Size |
|---|---|---|
| both Sparks, `~/Documents/atakans-Hy4-flash-NVFP4/` | the 76 files, `SHA256SUMS.hub-lfs`, `.hy4-verified` (revision, date, host, the sums' sha256) | 165 GB each |
| spark-1, `~/Documents/hy4-vllm-image/` | `openbeast_hy4-vllm_e764efa-b486c74ef8b6.tar` + `.sha256` + `MANIFEST` (image id, base digest and index, recipe commit) | about the image's size (UNVERIFIED: the base is 11 GB compressed) |
| both Sparks, docker | `vllm/vllm-openai@sha256:5e2c1bad…` (spark-1 only) and `openbeast/hy4-vllm:e764efa-b486c74ef8b6` | |
| both Sparks, `~/.cache/hy4-vllm/b486c74ef8b6/` | the first start's Triton / FlashInfer / vLLM compile and autotune cache (the image's `HOME=/cache`), and `memguard.log` | filled on the first start |
| spark-1 | `~/openbeast-recipes/hy4-vllm/` (start, stop, config, memguard, the Hub lists) and `~/.config/systemd/user/hy4-vllm-inference.service` | |

Disk on 2026-11-19: 2.2 TB free on spark-1, 2.3 TB on spark-2.

**Offline.** Weights from a drive: `--weights-from /media/drive/atakans-Hy4-flash-NVFP4`
(the same verification against the vendored Hub sums). The image from the
saved tar: `--image-from ~/Documents/hy4-vllm-image/<tag>.tar` (checked
against its `.sha256`), then `--only ship`. To carry it to a rebuilt pair,
copy `~/Documents/hy4-vllm-image/` and the weights folder (the Documents
backup carries both). Nothing in `start.sh` reaches beyond the link
(`HF_HUB_OFFLINE=1` in both containers).

### Bring-up

```bash
beasthy4                     # = ~/.local/bin/beast-spark hy4
beaststatus                  # the hy4 row, what :8000 serves; "the selection stays ds"
beastds                      # back to DeepSeek (or beastglm); a reboot serves DeepSeek again, and
                             # openbeast.conf follows it once beast-spark boot-check is installed (beast-spark install)
```

`beast-spark hy4` holds the model-switch lock, stops whichever of
`deepseek-v41-inference` / `spark-hydra-inference` runs (their enablement
stays: DeepSeek stays the boot selection), starts `hy4-vllm-inference`, waits
up to 2,400 s (`SB_HY4_WAIT_S`) until `/v1/models` on `127.0.0.1:8000` lists
`Hy4-flash-NVFP4`, then sets `INFERENCE_BACKEND=vllm` (the command center's
readiness probe for vLLM: its `/health` is an empty 200, TensorFold's body
says ok) and `INFERENCE_MODEL="Hy4-flash-NVFP4"` in `~/openbeast/openbeast.conf`
(`LLAMA_API_KEY` is set from `tensorfold-api-key`, the key the server takes,
when it is empty or different: after GLM, which runs keyless, it is empty) and
restarts the command center. If anything fails before Hy4 serves, its trap
stops Hy4, puts both keys back if they were changed, and starts the model that
served before, waiting for its id. Once Hy4 serves, nothing rolls back: a
command center that does not come up is retried once, then a WARNING and exit
3 ([Everyday shortcuts](#quickstart), "The command center after a switch"). `beastdsd`, `beastds`, `beastglm`, `beastup`,
`beastdown` and a recipe switch stop Hy4 and, while `openbeast.conf` still names Hy4, point it
back at the selected model (`INFERENCE_BACKEND=tensorfold`, its id; `beastup`
then restarts the command center to read it); `activate-stock.sh` and
`restore-glm.sh` rewrite `INFERENCE_MODEL` for their model, as before. `AGENT_PROFILE=deepseek-best` stays in
`openbeast.conf` while Hy4 serves: it is arm T2's switch set, which is also
H_T2's, so the daily agent runs Hy4 the way the arm measures it.

What `start.sh` does, in order (refusing before anything starts):

1. The weights are verified at 30f201ac on both Sparks (`.hy4-verified`), the
   image is present on both, the key file is readable.
2. Nothing listens on `:8000` (`ss`).
3. `HY4_PEER` is set (`hy4-vllm.env`, above; checked first of all, before
   any ssh, so an unreachable worker cannot hide why). The QSFP link on each Spark: the
   netdev and source address of the route to the peer (`ip -4 route get
   <HY4_PEER>` on the head, the same to the head's link address on the worker,
   over ssh), that netdev's RoCE device first, then every other Up RoCE device
   (the second rail). Today: head `enp1s0f0np0`, `rocep1s0f0,roceP2p1s0f0`;
   worker `enp1s0f1np1`, `rocep1s0f1,roceP2p1s0f1` (the worker's cables sit on
   port f1). The worker account's home is asked once over ssh: its cache
   (`/cache`), its copy of memguard.sh and its memguard log live under that
   home, not under the head's path.
4. Memory: each Spark must have `HY4_MIN_AVAIL_GIB` available, `auto` =
   ceil(0.85 x MemTotal) + 2 = **106 GiB** on a 121.7 GiB Spark (what vLLM asks
   for at start with `--gpu-memory-utilization 0.85`, plus 2), waiting up to
   180 s for a just-stopped model's memory to come back.
5. Stale `hy4-vllm` containers removed on both, then rank 1 on spark-2
   (headless), then rank 0 here, each with `--memory 112g` (the recipe's cgroup
   cap), `--shm-size 16g`, `/dev/infiniband`, `IPC_LOCK`, the weights read-only
   at `/model`, the cache at `/cache`.
6. memguard on both Sparks (`HY4_MEMGUARD_GIB` 2.5, hold 4 s, hard floor 1 GiB:
   the DeepSeek recipe's levels), each exits when its container ends. A guard
   that does not start on the worker stops both ranks and fails the start
   (rank 1 unguarded can freeze its Spark); `HY4_MEMGUARD_GIB=0` serves with
   no guard on either.
7. Foreground: rank 0's log goes to the journal; when either rank ends, the
   other is stopped and the unit fails (`Restart=no`: an experimental start is
   not retried in a loop). Rank 0 is looked at every `HY4_POLL_S` (10 s), rank
   1 every `HY4_WORKER_POLL_EVERY`-th poll (9: every 90 s, one ssh each, about
   960 a day instead of 2,900; no ssh ControlMaster); a dead rank 1 also ends
   rank 0 soon after, since its NCCL peer is gone.

The flags, from the recipe (the same on both ranks, plus the rank's own):

```text
vllm serve /model --served-model-name Hy4-flash-NVFP4
  --tensor-parallel-size 2 --enable-expert-parallel --dtype bfloat16
  --max-model-len 262144 --max-num-seqs 4 --max-num-batched-tokens 8192
  --kv-cache-memory-bytes 6G --gpu-memory-utilization 0.85
  --speculative-config {"method":"dfly","num_speculative_tokens":5}      # HY4_SPEC; HY4_SPEC=off without the drafter
  --limit-mm-per-prompt {"image":1,"video":0}
  --reasoning-parser hy_v4 --tool-call-parser hy_v4 --enable-auto-tool-choice
  --nnodes 2 --master-addr 10.100.216.1 --master-port 29501
  rank 1: --node-rank 1 --headless          rank 0: --node-rank 0 --host 127.0.0.1 --port 8000
env (each rank its own link): NCCL_SOCKET_IFNAME / GLOO_SOCKET_IFNAME / TP_SOCKET_IFNAME = the netdev,
  NCCL_IB_HCA = both rails, NCCL_IB_GID_INDEX=3 (as the DeepSeek recipe), NCCL_IB_DISABLE=0,
  NCCL_IGNORE_CPU_AFFINITY=1, VLLM_HOST_IP = the link address, HF_HUB_OFFLINE=1, FLASHINFER_WORKSPACE_BASE=/cache,
  MAX_JOBS=4; rank 0 also VLLM_API_KEY (by name: docker copies it from start.sh's environment, never argv)
```

`scripts/backends/hy4-vllm/start.sh --print` prints both docker commands
with the real links and memory, and starts nothing (safe to run while
DeepSeek serves). The link netdevs run MTU 9000 on both Sparks (read 2026-11-19); RoCE is
unaffected by spark-guard (RDMA bypasses netfilter).

**spark-guard.** No new port. The rendezvous is vLLM's 29501 (+1), which the
guard already keeps on the fabric; vLLM's other sockets bind `VLLM_HOST_IP`,
the link address, which the guard's fabric-address rule covers. Without
`VLLM_HOST_IP` vLLM would pick the default route's address (the LAN), so
`start.sh` always sets it (`tests/test_spark_guard.sh` checks both).

### Memory and fit

| | Per Spark | Status |
|---|---|---|
| Weights | 77.3 GiB of safetensors per rank by our rule (164.65 GB / 2 x 1.008); the recipe reports ~82 GiB resident | computed; CLAIMED |
| KV cache | 6 GiB fixed (`--kv-cache-memory-bytes 6G`): 578k tokens, 262,144 a request | CLAIMED |
| Start needs | 106 GiB available on each Spark (`auto`) | our check |
| Lowest free while serving | 12.8 GiB (one user, the 6G KV cache) | CLAIMED |
| cgroup cap | 112 GiB per container | the recipe's |

Against the 98.8 GiB of weights of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) a rank with ~6 GiB left on the head,
Hy4 is the roomier fit. The command center keeps running beside rank 0 on
spark-1 as it does with DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (UNVERIFIED with Hy4: the recipe's 12.8 GiB
was measured without it). Speeds (CLAIMED, the recipe, one user, thinking
off): 17-38 tok/s decode with DFly 5 (about 15 without), prefill 1,110 tok/s
at 4K and 1,461 at 32K; weights load in 104 s; the first start autotunes for
about 9 minutes (ready 9.7 minutes after the setup), later starts reuse
`~/.cache/hy4-vllm/<image hash>/`.

### Thinking

Hy4's chat template takes `reasoning_effort` (`high`, `max` or `no_think`) in
`chat_template_kwargs` and **ignores `enable_thinking`**. When a request names
no `reasoning_effort`, the template uses `high`, and vLLM's `hy_v4` reasoning
parser defaults to the same `high` (it must agree with the template, or the
whole reply would land in the reasoning field). So:

- thinking ON works with no change: the eval runner's `enable_thinking=true`
  (and the gate's `INFERENCE_THINKING=on` default) reach Hy4 as
  `reasoning_effort` high. That is what arm `H_T2` measures.
- thinking OFF does **not**: `enable_thinking=false` is ignored too, so Hy4
  still thinks. A client that wants it off sends
  `"chat_template_kwargs": {"reasoning_effort": "no_think"}`. The eval runner
  cannot (it names only `enable_thinking`, in `agents/runner.py`, an
  era-hashed file), so the N / N0 arms and the U arms' forced-act turn are not
  Hy4 arms until that changes; a server-side mapping in the template would
  not do it either, because the reasoning parser decides from the request.

### UNVERIFIED until the first real start

**Resolved by the first start and the run (2026-11-21/22):** the image
built and the recipe's flags started on this pair with our two-netdev
layout and both rails; the first start took 9.4 minutes to ready; the
start check passed and memguard did not fire through the H_T2 run (spark-1's `~/.cache/hy4-vllm/memguard.log` holds only its start line, read 2026-11-22, and the container has not restarted); tool
calls and the reasoning split pass conformance (above). Still open: the
autotune cache's reuse on a second start, the tar's size and load time,
and the low point of free memory beside the command center (not recorded).
The list as written before the first start:

- The image builds on spark-1 and the recipe's flags start on this pair, with
  this vLLM build and our two-netdev layout (the recipe ran on its author's
  pair).
- NCCL over both rails with GID index 3 and the worker on port f1 (the
  DeepSeek recipe runs the same NCCL settings, but on TensorFold).
- The first start's autotune time and that the cache under
  `~/.cache/hy4-vllm/` is reused (the image runs as root: the cache files are
  root-owned).
- The 106 GiB start check against what vLLM actually allocates; memguard's
  2.5 GiB floor against vLLM's real low point beside the command center.
- The tar's size, and `docker save | load` time over the link.
- Tool calls and the reasoning split through `hy_v4` with the gate and
  OpenCode: after the first start, `scripts/backends/conformance.sh --url
  http://127.0.0.1:8000 --model Hy4-flash-NVFP4 --backend vllm --key-file
  ~/.config/openbeast/tensorfold-api-key`.
- Whether `VLLM_HOST_IP` and `--master-addr` on the link are all vLLM needs
  for its multi-node sockets in this build.

### Run H_T2

After the U series, with Hy4 serving (`beasthy4`), from the Mac as for DS-T2:

```bash
python3 evals/campaign.py run --campaign v5-thinking-first --only H_T2 \
    --model-name "Hy4-flash (NVFP4)" --served-model Hy4-flash-NVFP4 \
    --base-url https://spark-1.example.ts.net:8443/v1 --api-key-env OPENBEAST_SPARK_API_KEY \
    --jobs 4 --slots 4
```

`H_T2` is arm T2 exactly (same switches, the same declared 8,192 budget),
`optional`, jobs 4 / slots 4, and declares `served_model: Hy4-flash-NVFP4`:
its preflight refuses to run while the server serves anything else (a Hy4
row measured on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) would look valid). Compare its row with DS-T2
(65/71) under the same harness. Then `beastds`. **Ran 2026-11-21 22:41 to
11-22 04:46 (6.1 h; the 8-12 h estimate was high), from the harness9
worktree with `--arm-tree H_T2=<the harness9 checkout>` (the campaign's
`--tree` was a newer checkout, for H_C's definition): 60/71, board row
HY4-T2.** H_C followed in the same `campaign.py run --only H_T2,H_C`.

## Quickstart

Three paths. Every command below is from the runbook body; the linked section
has the detail. All run from the Mac unless marked "on spark-1".

**Everyday shortcuts: beast-spark.** On spark-1, `~/.local/bin/beast-spark` (from `scripts/backends/spark-beast.sh`) and its bash aliases cover the daily operations:

| Alias | Command | Does |
|---|---|---|
| `beastup` | `beast-spark up` | Stops the non-selected model's unit if it runs, starts the selected one, waits until `/v1/models` lists that model's id, then starts the command center |
| `beastdown` | `beast-spark down` | Stops the command center and every inference unit. The boot selection stays as it is |
| `beastdsd` | `beast-spark dsd` | **The default since 2026-12-20:** serves DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) through the adopted recipe `dsv41-1214d` (as `beast-spark <recipe>` does: the model that served comes back on failure), then makes it the boot selection: its unit linked into `~/.config/systemd/user/default.target.wants`, 1017's and GLM's units disabled ([The default](#the-default-deepseek-v41-flash-1214-derisked)) |
| `beastglm` | `beast-spark glm` | Switches to GLM-5.3-Flash, the staged alternative, through `rollback/restore-glm.sh`, waits for `GLM-5.3-Flash-EXL3` |
| `beastds` | `beast-spark ds` | **The rollback:** switches to DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the default 2026-11-18 to 2026-12-20 (or the `DS_PACK` / `DS_ID` in `~/.config/openbeast/beast-spark.env`), and selects it for boot (removing the DERISKED boot link once 1017 serves; DERISKED comes back if 1017 fails first): stops GLM or a recipe, re-selects that pack with `spark-deepseek-pack.sh use … --id …` if another pack is selected, then runs `activate-stock.sh` (canary, conformance, command center, boot selection), and waits for `DeepSeek-V4.1-Flash-1017`. If `activate-stock.sh` fails after its conformance and `openbeast.conf` (at the gate-key sync, the enablement lines or the command-center restart, which spark-1's copy of 2026-11-23 19:02 runs in that order, the restart last) while DeepSeek serves, `beast-spark` enables DeepSeek, disables GLM and restarts the command center itself: the switch stands. If anything fails earlier and GLM was serving when it began, it runs `restore-glm.sh` and waits for GLM |
| `beasthy4` | `beast-spark hy4` | Serves Hy4-flash (NVFP4, vLLM TP2) for now, never as the selection: stops DeepSeek or GLM (their enablement stays), starts `hy4-vllm-inference`, waits for `Hy4-flash-NVFP4`, sets `INFERENCE_BACKEND=vllm` and `INFERENCE_MODEL`, restarts the command center; the model that served before comes back if anything fails before Hy4 serves (after that, a command center that will not start is a warning and exit 3, not a rollback) ([Hy4-flash](#hy4-flash-nvfp4-vllm-tp2-measured)). `beastdsd` / `beastds` / `beastglm` / `beastup` / `beastdown` and a recipe switch stop Hy4 (and point `openbeast.conf` back at the selected model) |
| `beaststatus` | `beast-spark status` | Shows the selected model and pack, the inference units (Hy4's too), and what `:8000` serves |
| (no alias) | `beast-spark <recipe>` | Serves an **adopted beast-recipe recipe** the way `beasthy4` serves Hy4, never as the selection (only `beastdsd` selects a recipe, `dsv41-1214d`): `beast-recipe adopt <recipe> --run` first (SERVABLE-NOW plans only; it installs the recipe's unit, which has no `[Install]` section and so enables and starts nothing, and writes `~/.config/openbeast/recipes.d/<recipe>.env`, parsed, never sourced). The switch checks the installed `tensorfold --version` for a native recipe before it stops anything, stops the model that serves, starts `beast-recipe-<recipe>.service`, waits for its served id, sets `INFERENCE_BACKEND` and `INFERENCE_MODEL`, restarts the command center, and brings the previous model back if anything fails before the recipe serves (after that, a command center that will not start is a warning and exit 3, not a rollback). `beast-recipe rollback --run` returns to the selection before the last switch; `beastds` / `beastglm` / `beastup` / `beastdown` / `beasthy4` also stop a recipe ([BEAST_RECIPE.md](BEAST_RECIPE.md#adopt-recipe---run---force---write-family-and-rollback---run)) |

"Selected" means the inference unit that starts at boot: 1017's or GLM's when enabled, the DERISKED recipe's when `default.target.wants` links it. DeepSeek-V4.1-Flash-1214-DERISKED is the default; `beastup` with nothing selected picks it (`beast-spark dsd`; `beast-spark ds` on a Spark where the recipe `dsv41-1214d` is not adopted). 1017 is the rollback, GLM the alternative. Hy4 and other adopted recipes serve only on demand. The Mia EXL3 pack (its folder and cache id end in `-v2`) supersedes the stock EAQ v1 pack, which stays on disk only as a fallback (`spark-deepseek-pack.sh use stock`, while DeepSeek serves). Switches hold the lock `${XDG_RUNTIME_DIR:-/tmp}/spark-model.lock` (shared with `spark-deepseek-pack.sh`), so a second one is refused while one runs. **Install or update** after a pull, on spark-1, offline too: `~/openbeast/scripts/backends/spark-beast.sh install` copies `beast-spark` to `~/.local/bin`, `spark-deepseek-pack.sh` and `spark-deepseek-prepare-local.sh` to `~/openbeast-recipes/deepseek-prep/`, and appends the alias block to `~/.bashrc` once (a rebuilt spark-1 needs nothing else). Once installed, `beast-spark install` does the same: the installed copy hands over to the checkout's. **Staleness:** every command (but `install`) compares the installed `~/.local/bin/beast-spark` with `~/openbeast/scripts/backends/spark-beast.sh` (one `cmp`; `SB_CHECKOUT` names another checkout) and warns when they differ, with the fix `beast-spark install` (pull the checkout first if it is the older one). The check exists only in installs made from #263 onward; an older install cannot warn about itself, so update it once from the checkout: `bash ~/openbeast/scripts/backends/spark-beast.sh install`. An unknown subcommand is named in an error (an old install once answered `hy4` with the bare usage). `beast-spark aliases` prints the seven lines (`install` adds `beasthy4` and `beastdsd` to an older alias block), under `# beast-spark shortcuts`; they call `"$HOME/.local/bin/beast-spark …"`. From the Mac by hand: `scp scripts/backends/spark-beast.sh spark-1:.local/bin/beast-spark`. After a switch, clients with `openbeast-client autosync` follow within 30 s; otherwise run `openbeast-client refresh-config`.

**The command center after a switch.** Once the new model serves, every switch (re)starts the command center (`openbeast.service`). If that fails, `beast-spark` stops the unit, resets it and the stack's `openbeast-stack` unit, and starts it once more. If that fails too, it prints a WARNING with the command to run and exits **3** (the model serves and the switch stands; the command center, and beast-gate with it, is down): a model that serves is never rolled back or reported as a failed switch (exit 1) because the command center did not come up. `beast-recipe rollback --run` passes the 3 on with a "rollback is PARTIAL" warning. `beastglm` likewise treats a `restore-glm.sh` that fails after GLM is selected and running as a warning, and `beastds` an `activate-stock.sh` that fails after its conformance and `openbeast.conf` with DeepSeek serving: spark-1's `activate-stock.sh` (it lives outside the repo, in `~/openbeast-recipes/deepseek-prep/`; its copy of 2026-11-23 19:02) runs, after `use-model.sh`, `ob_engine_file_set openbeast.conf LLAMA_API_KEY …` (the key sync), `systemctl --user enable deepseek-v41-inference`, `systemctl --user disable spark-hydra-inference` and `systemctl --user restart openbeast.service` **last**, under `set -e` (an older copy restarted the command center before the two enablement lines); when any of those fails with DeepSeek serving, `beast-spark` does the enablement itself and runs the restart through `cc_up`. Exit codes: 0 done, 1 failed (rolled back where that applies), 2 usage, 3 the model serves but the command center is down. Once spark-1 runs #294, no `systemctl --user stop openbeast` is needed before a switch (it was the workaround until 2026-11-23, when the dashboard's SIGTERM handler could hang a stop for 90 s); until then, keep the workaround.

**(a) Everyday, on the deployed pair.** On spark-1 one user unit drives both ranks: the selected model's
([Current state](#current-state-2026-12-25)). For the default, DeepSeek-V4.1-Flash-1214-DERISKED, that is
`beast-recipe-dsv41-1214d`; after `beastds` it is `deepseek-v41-inference` (1017, the rollback), after
`beastglm` `spark-hydra-inference` (GLM). `beaststatus` shows which. Each retries a failed launch after
60 seconds (GLM: 30). The command center has its own user unit, `openbeast`.

```bash
# On spark-1
beaststatus                                                          # "selected: dsv41-1214d (recipe: DeepSeek-V4.1-Flash-1214-DERISKED, ...)"
systemctl --user status beast-recipe-dsv41-1214d openbeast --no-pager   # the default; use the unit beaststatus names
journalctl --user -u beast-recipe-dsv41-1214d --since today
curl -fsS http://127.0.0.1:8000/health

# On the enrolled Mac
openbeast-client use spark-hydra
openbeast-client status
curl -fsS https://spark-1.example.ts.net:8444/api/slot | python3 -m json.tool
```

The model ID should be `DeepSeek-V4.1-Flash-1214-DERISKED` (the default), `DeepSeek-V4.1-Flash-1017` after `beastds`, or `GLM-5.3-Flash-EXL3` after `beastglm`. Some optional capacity and busy fields may be null. Start, stop or restart both ranks through the head unit ([G3](#g3-restarts-only-through-systemctl---user-while-the-unit-is-enabled)).

**(b) Use it from a client.** Everything goes through beast-gate on
`https://spark-1.example.ts.net:8443/v1`, with a per-device key. The model
itself listens on spark-1's loopback only.

1. **Browser (any tailnet device):** Open WebUI at
   `https://spark-1.example.ts.net`, with a WebUI login
   ([E6](#e6-publish-on-the-tailnet-setup-tailscalesh-as-tailscaleds-operator)).
2. **A device key** (on spark-1; [E7](#e7-device-keys-for-beast-gate)). The key
   prints once. Copy it straight into a 0600 file on the device (on the Mac:
   `~/.config/openbeast/spark-hydra-gate.key`), never into a shared log:
   `cd ~/openbeast && ./scripts/clients.sh enroll macbook --label "Max's MacBook"`.
3. **Mac or Linux client mode** ([F2](#f2-client-mode-one-or-several-rigs)). This
   gives OpenCode on the client, with the tools acting on the client's own
   files, and switches between this pair and the `beast` rig:

   ```bash
   ./scripts/setup-client.sh --host spark-1.example.ts.net --name spark-hydra --api-key-stdin < ~/.config/openbeast/spark-hydra-gate.key
   openbeast-client status                     # reads :8444/api/slot; "active rig: spark-hydra"
   openbeast-client rigs                       # every registered rig; use <rig> switches
   cd <any project> && opencode                # pick an 'openbeast-rig' (active) or 'openbeast-<rig>' model
   scripts/client-e2e.sh                       # end-to-end check from the Mac
   ```

   The opencode v2 layout is written correctly; there is no fix-up any more
   ([F3](#f3-what-the-client-writes-into-opencode)).
4. **Raw OpenAI-compatible API** (any tool that takes a base URL and a key).
   Without a key, the gate answers 401:

   ```bash
   KEY="$(cat ~/.config/openbeast/spark-hydra-gate.key)"
   curl -s https://spark-1.example.ts.net:8443/v1/models -H "Authorization: Bearer $KEY"   # the served id
   curl -s https://spark-1.example.ts.net:8443/v1/chat/completions \
     -H "Authorization: Bearer $KEY" \
     -H 'Content-Type: application/json' \
     -d '{"model": "DeepSeek-V4.1-Flash-1214-DERISKED", "messages": [{"role": "user", "content": "hello"}]}'
   # use the id /v1/models listed: DeepSeek-V4.1-Flash-1017 after beastds, GLM-5.3-Flash-EXL3 after beastglm
   ```

   A request that sends no `max_tokens` gets 8192 from the gate
   ([E7a](#e7a-beast-gates-default-max_tokens)). `finish_reason: "length"` means
   the cap cut the reply (reasoning counts toward it). Send your own `max_tokens`
   for longer single replies, or continue with a follow-up request.

**(c) First build from bare boxes (the GLM recipe first, then DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback, on top; the default's recipe last).** Follow
[Install everything, fresh](#install-everything-fresh): 23 ordered steps,
each with its host, the online command, the offline variant and a link to the
detail. Step 23, the default, has not been run on a bare box yet (VERIFY ON
HARDWARE: the first of the four Sparks arriving 2026-12-26 is its first
rehearsal). In outline:

1. [B1](#b1-first-boot) first boot.
2. [B2](#b2-spark-root-setupsh-the-only-root-step-once-per-spark) root setup, on each Spark.
3. [B3](#b3-firewall-spark-guard) spark-guard, and [B4](#b4-fabric-mtu-9000-spark-fabric-mtu) the fabric MTU staged before the one reboot.
4. [C](#c-weights) weights, on both.
5. [D1](#d1-the-glm-recipe-the-alternative-deployment) the recipe and the `spark-hydra-inference` unit.
6. [E1](#e1-bootstrap)–[E7](#e7-device-keys-for-beast-gate) the command center, boot units, WebUI admin, tailnet publishing and device keys.
7. [F](#f-the-mac-client) the Mac client, then the optional toolchains, docs mirror, ark drive and eval harness host.
8. Step 22: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback, from the backup overlay, then `beastds`.
9. Step 23: the default, DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated): its
   pack, Mia's 1214 recipe clone at `1035d44` (v1.6.1) with `local.sh`, the image
   `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562`, the unit `beast-recipe-dsv41-1214d`, its `SERVE_EXTRA`
   file and the registry entry `recipes.d/dsv41-1214d.env` (from the backup overlay, or built online),
   the recipe's `prepare.sh`, then `beastdsd`.

The short form is [Rebuild from scratch](#rebuild-from-scratch-short-form).
With no internet at all, follow [H9](#h9-the-order-for-a-pair-built-entirely-offline)
instead.

**(d) Update a built pair to the latest `main`.** Follow
[G6](#g6-updating): read the diff, back up Open WebUI if its pin moves, pull
on both Sparks, `pydeps.sh install`, restart the command center, then the
per-change steps (spark-guard, MTU, `ARTIFACT_LOGIN_FROM`, the seed filter,
zig, the docs mirror). G6 also lists what is still pending on the live pair.

| Section | What it gets you |
|---|---|
| [Hy4-flash (NVFP4, vLLM TP2): measured](#hy4-flash-nvfp4-vllm-tp2-measured) | the third model, staged and measured (v5 H_T2 60/71): pins, staging, `beasthy4`, memory, thinking, what is unverified, arm H_T2 |
| [Quickstart](#quickstart) | everyday checks and restarts, using the pair from a client, the build order |
| [Install everything, fresh](#install-everything-fresh) | the ordered checklist from bare DGX OS to the full pair, online and offline, per host |
| [0. The pair at a glance](#0-the-pair-at-a-glance) | names, addresses, what runs where |
| [A. What you need](#a-what-you-need) | hardware, cabling for 1 / 2 / 3 / 4 (a cabled ring needs no switch) / 5-8 Sparks, accounts, the offline staging checklist |
| [B. Bare boxes to root setup](#b-bare-boxes-to-root-setup) | `spark-root-setup.sh`, `spark-guard.sh`, checking them from another device, fabric MTU 9000 (`spark-fabric-mtu.sh`) |
| [C. Weights](#c-weights) | fetch or copy, lock, hard-link into the recipe's HF-cache layout, carry to workers |
| [D. Inference](#d-inference) | D1 the GLM recipe (the alternative; DeepSeek's recipe is in [DeepSeek deployment](#deepseek-deployment)), D2 native TensorFold through `spark-node.sh` / `spark-cluster.sh`, D3 the engine plane |
| [E. The command center on spark-1](#e-the-command-center-on-spark-1) | bootstrap, `openbeast.conf`, boot units, WebUI admin, tailnet publishing, device keys |
| [F. The Mac client](#f-the-mac-client) | the "From the Mac" quick reference, `setup-client.sh`, several rigs (`openbeast-client rigs / use`), what opencode gets, `client-e2e.sh`, beast-apps, beast-docs, the eval harness host |
| [G. Day-2 operations](#g-day-2-operations) | health, logs, restarts, memory, watchdog, the "update everything" checklist, keys, troubleshooting, OS updates (`spark-os-update`) |
| [H. Fully offline operation](#h-fully-offline-operation) | island and `OFFLINE=true`, what keeps working, staging every artifact |
| [Reference](#reference) | serving numbers, scaling notes, parity checks, known issues, not done yet |

---

## Install everything, fresh

This checklist builds the GLM deployment first (steps 1-21; GLM-5.3-Flash is now the staged alternative).
Step 22 stages DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback (the default
2026-11-18 to 2026-12-20), on top of it. Step 23 builds the default, DeepSeek-V4.1-Flash-1214-DERISKED
(Mia EXL3 v3, 2.9 bpw, abliterated) on Mia's 1214 recipe v1.6.1, and `beastdsd` makes it the boot
selection ([DeepSeek deployment](#deepseek-deployment)). **Step 23 is unrehearsed on a bare box:** its
pieces were built one by one on the live pair (2026-12-15 to 2026-12-24) and its restore is documented,
but nobody has run it from bare DGX OS. Treat it as VERIFY ON HARDWARE until the first of the four Sparks
arriving 2026-12-26 is built with it, and record what differed here.

One ordered pass from bare DGX OS to the full working pair, including every
optional piece. Each step names the host, the online command, the offline
variant and the section with the detail. Commands run in a shell **on the
host named** (ssh in first, and quote remote commands: [F1](#f1-ssh-from-the-mac)).
Steps marked **sudo** need the admin's password at a terminal on that box
(`ssh -t`). Updating a pair that is already built is the other checklist,
[G6](#g6-updating).

**What DGX OS already brings.** Present on both Sparks on 2026-11-16, and not
installed by OpenBeast: Ubuntu 24.04.5 aarch64, NVIDIA driver 580.178.04
(CUDA 13.0), docker-ce 29.6 with the compose and buildx plugins,
nvidia-container-toolkit 1.20, python3.12 3.12.3 with `python3-venv` and
`pip`, gcc / g++ 13.3, build-essential, cmake, git, jq, rsync, sqlite3,
smartmontools, netplan 1.1.2, nftables, ufw (installed, inactive) and the RDMA
tools (`ibdev2netdev`, `ibv_devinfo`, perftest). OpenBeast adds exactly two
system packages, in step 4: `libnccl2 2.28.9-1+cuda13.0` (held) and
`tailscale 1.104.7`. Everything else lives in the owner's home (`~`): the Python lock
in `~/.local` (pip `--user`, 43 packages, the `hf` CLI among them), native
TensorFold in `~/.local/opt` and `~/.local/bin`, the compose images in Docker,
and the user units in `~/.config/systemd/user`. Not installed on either Spark
that day: zig, go, rust, node, clang, opencode, a beast-docs mirror, a beast-ark
drive (steps 15-18 add them). Since then (checked 2026-11-19): opencode v2.3.2
on both ([What runs where](#what-runs-where)) and a docs mirror with the
`tailscale` source on spark-1; still no zig, go, rust or ark drive.

**0. Offline only: stage everything first** (any connected box, plus one
online Spark for the aarch64 pieces). Fill a drive from the
[A4](#a4-the-artifact-checklist-what-to-stage-for-an-offline-build) list:
the .debs ([H3](#h3-debs-libnccl2-and-tailscale)), `openbeast.bundle`
([H2](#h2-the-repo)), the weights and DFlash2 ([C1](#c1-fetch-online-or-verify-a-local-copy),
[C4](#c4-the-drafter-dflash2)), the recipe as a git bundle plus its image
tarball ([H4](#h4-container-images)), native TensorFold
([H5](#h5-native-tensorfold-and-the-engine-plane)), the command-center bundle
built **on an online Spark** ([H6](#h6-the-command-center-wheels-and-compose-images)),
the test wheels ([H7](#h7-test-and-language-toolchains)), a docs mirror
tarball ([H8](#h8-beast-docs-mirror)) and an ark drive with zig, go and rust
([H8a](#h8a-beast-ark-the-rest-of-the-software-on-a-drive)). Online, skip
this step: each later step fetches its own piece.

**1. Cable, boot, NVIDIA Sync** (both Sparks + the Mac;
[A2](#a2-cabling-and-addressing-for-1-2-3-4-and-5-8-sparks),
[B1](#b1-first-boot)). Create the owner's user (in `sudo` and `docker`; its name is in the private `~/.config/openbeast/DEVICES.md`),
connect the LAN, pair each Spark with NVIDIA Sync so it addresses both fabric
rails, then check on each Spark: `ibdev2netdev` shows the cabled ports `(Up)`
and `ip -4 -o addr show | grep 10.100` shows the rail addresses.

**2. The repo at one commit** (both; [B1](#b1-first-boot) step 3):

```bash
git clone https://github.com/MaximilianKhan/openbeast ~/openbeast && git -C ~/openbeast log --oneline -1   # online, main
git clone /media/usb/openbeast.bundle ~/openbeast && git -C ~/openbeast log --oneline -1                   # offline (H2)
```

The two `log` lines must print the same commit.

**3. The head's ssh key to the worker** (spark-1; [B1](#b1-first-boot) step 4):
`ssh-keygen -t ed25519` if it has none, `ssh-copy-id 10.100.216.2`, then
`ssh 10.100.216.2 true`. No network beyond the cable.

**4. Root setup, guard included, sudo** (each Spark;
[B2](#b2-spark-root-setupsh-the-only-root-step-once-per-spark),
[B3](#b3-firewall-spark-guard)):

```bash
cd ~/openbeast
sudo scripts/backends/spark-root-setup.sh spark-1 --guard                 # on spark-1, online
sudo scripts/backends/spark-root-setup.sh spark-2 --guard                 # on spark-2, online
scripts/backends/spark-root-setup.sh --check-debs ~/debs                  # offline: no root, sha256 vs the pins
sudo scripts/backends/spark-root-setup.sh spark-N --debs ~/debs --guard   # offline (H3)
```

The first run prints a Tailscale login URL. Offline, `tailscale up` cannot
finish until there is a route; the script says so and goes on.

**5. Fabric MTU 9000, staged, sudo** (each Spark;
[B4](#b4-fabric-mtu-9000-spark-fabric-mtu)). Fully local, so the online and
offline commands are the same:

```bash
cd ~/openbeast && sudo scripts/backends/spark-fabric-mtu.sh --stage
```

Staging changes nothing live. Doing it now means the reboot in step 6 also
brings the rails up at 9000, so you reboot once instead of twice. **Measured:**
our pair has run at 9000 since 2026-11-17 (B4, `--verify` passed on both);
its speed gain is not measured yet. To build without it, skip this step;
`--stage` can run on any later day, followed by a reboot of both.

**6. Reboot both, once** (worker first, then head). This is the docker-group
gotcha from [B2](#b2-spark-root-setupsh-the-only-root-step-once-per-spark),
and it activates step 5. Then check on each Spark:

```bash
systemd-run --user --wait --pipe docker info >/dev/null && echo user-manager-sees-docker
dpkg-query -W libnccl2 && loginctl show-user "$USER" -p Linger && tailscale ip -4
sudo ~/openbeast/scripts/backends/spark-guard.sh --status         # "rules: current", unit active
~/openbeast/scripts/backends/spark-fabric-mtu.sh --verify <peer rail-1 IP> <peer rail-2 IP>   # if step 5 ran: VERIFIED (all peer IPs, one call)
```

**7. Weights** (spark-1, then spark-2; [C1](#c1-fetch-online-or-verify-a-local-copy)–[C4](#c4-the-drafter-dflash2)).
On spark-1, online, put the HF token in `~/.config/openbeast/hf-token`
(0600) and run `model-fetch.sh --profile glm53-flash-ablit-exl3-tensorfold`.
Offline, copy the tree from the drive and run the same command with
`--verify`. Then, both ways: the HF-cache hard links (C2), one `rsync -aH`
to spark-2 and `--verify` there (C3), DFlash2 copied and checked with the
blob loop on both (C4). Online, DFlash2 comes from
`hf download incoai/GLM-5.3-Flash-DFlash2 --revision 6cc6c481eee930a5139619ed919f78726371adbc`
(Apache-2.0 since that 2026-11-10 revision; [C4](#c4-the-drafter-dflash2))
(the `hf` CLI is in `~/.local/bin` once step 11 has installed the Python
lock; run step 11's `bootstrap.sh` first if it is missing).

**8. The recipe and its image** (spark-1, image on both;
[D1](#d1-the-glm-recipe-the-alternative-deployment), [H4](#h4-container-images)):

```bash
# on spark-1. Online:
git clone https://github.com/MiaAI-Lab/GLM-5.3-Flash-EXL3-2x-DGX-Sparks-TensorFold.git ~/openbeast-recipes/glm53
git -C ~/openbeast-recipes/glm53 checkout 33b50fd
# offline: git clone /media/usb/glm53-recipe.bundle ~/openbeast-recipes/glm53 (a `git bundle create … --all` of the same repo), then the same checkout
# write ~/openbeast-recipes/glm53/scripts/local.sh exactly as in D1 (untracked; the recipe's config.sh sources it)

# the image, on BOTH Sparks. Online, the prebuilt image prepare.sh would pull, by digest:
IMG=ghcr.io/miaai-lab/glm-5.3-flash-exl3-2x-dgx-sparks-tensorfold@sha256:cbb4b3c66273e2965dd40a7227e7a5243db333fe250113fb3987462ad4f12588
docker pull "$IMG" && docker tag "$IMG" tensorfold-glm53:v0.6.0
# or on spark-1 only, then over the cable: docker save tensorfold-glm53:v0.6.0 | ssh 10.100.216.2 docker load
# offline: docker load -i tensorfold-glm53-v0.6.0.tar on each Spark (H4)
docker image inspect -f '{{.Id}}' tensorfold-glm53:v0.6.0   # sha256:ead0174052ac16b0… on both
```

The recipe's own `scripts/prepare.sh` does the same image pull and can also
fetch weights and copy to the worker; read the recipe's README before running
it. On our pair, OpenBeast staged the weights (step 7) and only the image
came from the recipe. The recipe lives on spark-1 only: `start.sh` runs rank 1
on spark-2 with `docker run` over ssh.

**9. The inference unit** (spark-1; [D1](#d1-the-glm-recipe-the-alternative-deployment)).
The `sed … spark-hydra-inference.service` block in D1, then
`systemctl --user enable --now spark-hydra-inference`. Loading takes 2-6 min.
`curl -s http://127.0.0.1:8000/health` must show `"ok": true`. Online and
offline are the same: the unit runs with `PREPARE=0` and `HF_HUB_OFFLINE=1`.
Then the switch shortcuts, one command from the checkout:
`~/openbeast/scripts/backends/spark-beast.sh install` puts `beast-spark` in
`~/.local/bin`, the two DeepSeek pack tools in
`~/openbeast-recipes/deepseek-prep/` (when the DeepSeek recipe is there; run it
again after staging DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)) and the six `beast*` aliases in `~/.bashrc`
([Everyday shortcuts](#quickstart)).

**10. Native TensorFold, optional** (each Spark; [D2](#d2-native-tensorfold-through-spark-nodesh--spark-clustersh),
[D3](#d3-the-engine-plane-scriptsenginesh)). The challenger engine; the pair
serves without it.

```bash
cd ~/openbeast
scripts/engine.sh install tensorfold --version 1.2.10         # online: download, verify, pin (or install-native.sh --version 1.2.10; the Sparks' release)
scripts/engine.sh install tensorfold --from /media/usb/tf      # offline (H5)
cp scripts/backends/spark.env.example scripts/backends/spark.env    # then edit it per node (D2 table)
cp scripts/backends/cluster.env.example scripts/backends/cluster.env  # spark-1 only: CLUSTER_NODES="local <user>@10.100.216.2"
sudo scripts/backends/spark-guard.sh                           # RE-RUN after writing spark.env: it guards spark.env's master ports
```

The key file `spark.env` names in `TENSORFOLD_API_KEY_FILE` must exist (0600)
on **every** node before a D2 launch. The re-run of the guard matters: both
live Sparks went `STALE` because `spark.env` (with `VLLM_MASTER_PORT=29501`)
was written an hour after the guard ([B3](#b3-firewall-spark-guard)).

**11. The command center** (spark-1; [E1](#e1-bootstrap), [E2](#e2-openbeastconf)).
Write `openbeast.conf` first (0600). The keys spark-1 runs with, secrets
aside:

```bash
cd ~/openbeast && cp openbeast.conf.example openbeast.conf && chmod 600 openbeast.conf
# then set, each on its own line (no trailing comments: the parser keeps them):
#   INFERENCE_BACKEND=tensorfold   INFERENCE_URL=http://127.0.0.1:8000
#   INFERENCE_MODEL=GLM-5.3-Flash-EXL3   INFERENCE_SLOTS=4
#   EDGE_GATE=true   WEBUI_AUTH=true   TS_HOSTNAME=spark-1   EXTENSIONS="dashboard"
#   BEAST_CHAT=true   CHAT_OPERATORS=<you>   CHAT_LOGIN_FROM=unix
#   BEAST_ARTIFACT=true   ARTIFACT_OPERATORS=<you>   ARTIFACT_ADMINS=<you>   ARTIFACT_LOGIN_FROM=unix
#   EDGE_READ_TIMEOUT=3600          (only if an eval harness will run against the pair: F6)
#   LANG_PACKS=off   LANG_PACK_CONTEXT=off   BEAST_ESCALATE=0
#   INFERENCE_THINKING=on   BEAST_ASSIST=0   AGENT_MAX_TOKENS=16384   (GLM's serving configuration, arm C: E2a)
#   (once `beastds` makes DeepSeek the selection: drop those two lines, add AGENT_PROFILE=deepseek-best: E2b)
./bootstrap.sh --preflight      # read-only: what it will do and what it cannot reach
./bootstrap.sh --no-start       # online: the Python lock, the pinned compose images (Open WebUI 0.13.3)
```

Offline: `./scripts/bundle.sh verify` and `install` the Spark-built bundle,
`echo 'OFFLINE=true' >> openbeast.conf`, then `./bootstrap.sh --no-start`
([H6](#h6-the-command-center-wheels-and-compose-images)). Leave
`EDGE_MAX_INFLIGHT` unset: the gate then admits `INFERENCE_SLOTS` (4)
generations per device. `WEBUI_RANDOM_SEED` defaults to on.

**12. Boot units** (spark-1; [E3](#e3-boot-units)): the `sed … openbeast.service`
block, `systemctl --user enable --now openbeast`. The first start installs
the watchdog and logrotate timers and runs `configure-webui.sh`, which wires
the tool servers and installs the random seed filter and, with
`INFERENCE_THINKING` set, the thinking default filter
([G6](#g6-updating), [E2a](#e2a-recommended-serving-configuration-from-v5)). Expect `healthcheck.sh` to say "All 10 services
healthy" once the model has loaded ([E4](#e4-the-healthy-state)).

**13. WebUI admin, then publish** (spark-1; [E5](#e5-webui-auth-and-the-admin-account-before-publishing),
[E6](#e6-publish-on-the-tailnet-setup-tailscalesh-as-tailscaleds-operator)).
Log in over an ssh tunnel, create your admin, then:

```bash
cd ~/openbeast
./scripts/setup-tailscale.sh --publish-slot --publish-chat --publish-artifact --publish-searxng
tailscale serve --bg --https=8447 http://127.0.0.1:3002   # the dashboard; by hand, persists (BEAST_SLOT.md)
./scripts/setup-tailscale.sh --status
```

A host that runs ntfy (`--publish-ntfy`, `:8447` by default) publishes it on
another port with `NTFY_TS_PORT=8448` and keeps the dashboard on `:8447`
([extensions/ntfy/README.md § Port clash](../extensions/ntfy/README.md#port-clash-spark-1-and-the-rig-keep-the-dashboard-on-8447)).

With `ARTIFACT_LOGIN_FROM=unix` and `CHAT_LOGIN_FROM=unix` set before this
run, `:8446` and `:8445` proxy to the 0600 sockets, not to loopback TCP.
`tailscale serve` needs the box joined to the tailnet (step 4), and joining
needs a route to Tailscale's coordination server once.

**14. Device keys** (spark-1; [E7](#e7-device-keys-for-beast-gate)):
`./scripts/clients.sh enroll macbook --label "Max's MacBook"` prints the key
once. Put it straight into `~/.config/openbeast/spark-hydra-gate.key` (0600)
on the Mac. One key per device; the eval harness host gets its own.

**15. The Mac client** (the Mac; [F1](#f1-ssh-from-the-mac)–[F4](#f4-beast-apps-external-apps-through-mcp-servers)):
the ssh config with `HostKeyAlias`, then
`./scripts/setup-client.sh --host spark-1.example.ts.net --name spark-hydra --api-key-stdin < ~/.config/openbeast/spark-hydra-gate.key`,
then `scripts/client-e2e.sh` (F2). Offline client install:
[BEAST_APPS.md](BEAST_APPS.md) § Offline client.

**16. zig 0.16.0 and the other language toolchains, optional** (spark-1, and
the harness host; [H7](#h7-test-and-language-toolchains)). Needed for
`language_reference` on zig and for the zig / go / rust eval variants. From an
ark drive: `ark restore zig`, `ark restore go`, `ark restore rust` (offline
and online alike). Online without a drive: the pinned zig tarball in H7.

**17. beast-docs mirror, optional** (sync on the Mac, unpack on spark-1;
[F5](#f5-beast-docs-platform-docs-mirrored), [H8](#h8-beast-docs-mirror)).
`docs.sh sync` + `pack` on a connected box, `docs.sh unpack` on spark-1. The
unpack is offline.

**18. beast-ark drive, optional** ([H8a](#h8a-beast-ark-the-rest-of-the-software-on-a-drive)).
`./scripts/ark.sh fetch --to <drive> --profile core --platform linux-aarch64`
on a connected box; `DRIVE/ark verify DRIVE` and `DRIVE/ark restore <name>`
on the Spark, offline.

**19. pytest, optional** (any Spark; [H7](#h7-test-and-language-toolchains)).
The hash-pinned venv `~/.venvs/openbeast-test`; offline from a wheelhouse.

**20. The eval harness host, optional** (the Mac or a Linux box;
[F6](#f6-the-eval-harness-host-benchmarking-the-pair)):
`./scripts/eval-host.sh setup` (zig 0.16.0, rustc 1.100.0, go 1.23.3, the
python 3.12 eval venv; `--from` an ark drive offline), gcc / g++ / git from
the OS, its own device key, and `EDGE_READ_TIMEOUT=3600` on spark-1 (step 11).

**21. Prove it** (spark-1 and the Mac; [G1](#g1-health)):

```bash
~/openbeast/scripts/healthcheck.sh          # on spark-1: "All 10 services healthy"
~/openbeast/scripts/doctor.sh               # on spark-1: exit 0 (no FAIL row)
sudo ~/openbeast/scripts/backends/spark-guard.sh --status   # on each Spark: "rules: current"
curl -sk https://spark-1.example.ts.net:8444/api/slot | python3 -m json.tool | head -30   # from the Mac
nc -z -w 3 100.64.10.1 29551 && echo STILL OPEN || echo closed                           # from the Mac: closed
curl -s -o /dev/null -w '%{http_code}\n' https://spark-1.example.ts.net:8443/v1/models    # from the Mac, no key: 401
```

**22. The rollback: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), on top** (spark-1, rank files to spark-2;
[DeepSeek deployment](#deepseek-deployment)). DeepSeek's runtime is not in
this repo: the checkout of Mia's recipe at `c7f2b85` with its `local.sh`
(`~/openbeast-recipes/deepseek-prep/runtime`), the helpers beast-spark calls
(`activate-stock.sh`, `rollback/`, `verify-chat.py`), the unit file
`deepseek-v41-inference.service`, the kernel kit with its `.git`, the image
`tensorfold-dsv41:exl3-tp2-8a98ae503d85` (both Sparks), the Engram base shards
and the pack folders are host-local. They come back, offline, from the backup
overlay ([SPARK_BACKUP_RESTORE.md §3.4](SPARK_BACKUP_RESTORE.md#34-bare-metal-to-serving-the-order),
steps 4, 5 and 7). With them in place:

```bash
~/openbeast/scripts/backends/spark-beast.sh install      # again, now that deepseek-prep exists: the pack tools
beastdown                                                # the rebuild refuses while any inference unit runs
~/openbeast/scripts/backends/spark-restore.sh rebuild    # dry run: the checks; then add --apply (about 35 min, offline)
beastds                                                  # selects the Mia EXL3 pack, activates DeepSeek, sets the boot selection
beaststatus                                              # selected: ds; :8000 serves DeepSeek-V4.1-Flash-1017
```

Then the agent preset ([E2b](#e2b-deepseek-best-configuration-v5-t2)) and, on
each client, `openbeast-client use spark-hydra` (or wait 30 s for autosync).
Building DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) from the Hub instead (no backup) follows Mia's recipe README
online; it has not been done on this pair since the 2026-11-17 cutover.

<a id="step-23-the-default"></a>**23. The default: DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), last**
(spark-1, the image and the worker's share on spark-2; [The default](#the-default-deepseek-v41-flash-1214-derisked),
[the 1214 recipe](#deepseek-v41-flash-1214-mias-1214-recipe)). **UNREHEARSED on a bare box (VERIFY ON
HARDWARE):** every piece below is what the live pair runs, but the sequence has not been run from bare DGX
OS; the first of the four Sparks arriving 2026-12-26 is its rehearsal.

What it needs, all host-local (none of it is generated by this repo): the pack
`Mia-AiLab/DeepSeek-V4.1-Flash-1214-DERISKED-EXL3-v3-2.9bpw` @ `74ebd4e1` at the same path on both Sparks;
Mia's [1214 recipe](https://github.com/MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks) cloned to
`~/openbeast-recipes/dsv41-1214d-mia` at tag v1.6.1 (`1035d44`) with our untracked `scripts/local.sh`; the
image `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562` on both Sparks; the Engram tables
(`deepseek-ai/DeepSeek-V4.1-Flash-1214` @ `1589ebaa`, shards 47 and 48: the recipe file's `AUX`, a second Hub
repo); the hf venv `~/.local/share/ds1214-hf-venv`; the unit `beast-recipe-dsv41-1214d.service`, its
`SERVE_EXTRA` file `~/.config/openbeast/dsv41-1214d-serve.env` and the registry entry
`~/.config/openbeast/recipes.d/dsv41-1214d.env`. The pins are in the header and the `IMAGE` / `REVISION` /
`AUX` lines of
[`recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2/recipe.env`](../recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2/recipe.env);
read them there, not from this step, when they differ.

**`beast-recipe adopt` does not write this recipe's unit or registry entry.** Its `LAUNCHER` is
`mia-unit:beast-recipe-dsv41-1214d` (Mia's own `start.sh`), which beast-recipe does not render:
`scripts/beast-recipe.sh adopt deepseek-v41-flash-1214-derisked-exl3-2.9-tp2` prints `deferred: a new
Mia-recipe unit is not wired (gap: launcher)` and writes nothing, with or without `--run` (its plan says
SERVABLE-WITH-WORK for the same reason). On the live pair both files were written by hand; they come back
from the backup, or are written as below.

*Offline, from the backup overlay* (the usual route). The overlay restored in step 22
([SPARK_BACKUP_RESTORE.md §3.4](SPARK_BACKUP_RESTORE.md#34-bare-metal-to-serving-the-order), steps 4 to 8)
already brought back the clone with `local.sh`, the unit, the serve file, the registry entry, the venv, the
pack and the Engram tables (weights) and every `tensorfold-dsv41:*` image. What is left is the prepare,
which `spark-restore.sh rebuild` prints but does not run:

```bash
docker image inspect -f '{{.Id}}' tensorfold-dsv41:dsv41-mul1-tp2-84df67098562   # on each Spark: present (H4)
beastdown                                         # nothing may serve: the prepare needs the memory
cd ~/openbeast-recipes/dsv41-1214d-mia && git describe --tags   # v1.6.1 (1035d44)
HF_HUB_OFFLINE=1 PATH="$HOME/.local/share/ds1214-hf-venv/bin:$PATH" ./scripts/prepare.sh   # about 1 h; finds the image, builds nothing
beastdsd                                          # serves it, then makes it the boot selection
beaststatus                                       # selected: dsv41-1214d (recipe: DeepSeek-V4.1-Flash-1214-DERISKED, started at boot)
~/openbeast/scripts/limits.sh schema              # "schema_compat": false for beast-recipe-dsv41-1214d (the registry's GATE_SCHEMA_COMPAT=0)
```

Not verified yet: that this `prepare.sh` makes no network call with the image present (drill R2 in
[SPARK_BACKUP_RESTORE.md §5.1](SPARK_BACKUP_RESTORE.md#51-the-drills) settles it). Without a backup, offline,
the image and the Engram tables must be carried in ([H4](#h4-container-images), [H9](#h9-the-order-for-a-pair-built-entirely-offline)).

*Online, without a backup* (needs GitHub for the image build and the Hub for the pack and the Engram tables):

```bash
# on spark-1
W=~/Documents/weights/Mia-AiLab/DeepSeek-V4.1-Flash-1214-DERISKED-EXL3-v3-2.9bpw
~/openbeast/scripts/weights-download.sh \
  https://huggingface.co/Mia-AiLab/DeepSeek-V4.1-Flash-1214-DERISKED-EXL3-v3-2.9bpw/tree/74ebd4e12d3ab35b9ff3e4c9eb0f81baab623049 "$W"
rsync -aH "$W/" spark-2:"$W/"                     # the same path on spark-2 (or let prepare.sh's rsync do it; C3)
python3 -m venv ~/.local/share/ds1214-hf-venv && ~/.local/share/ds1214-hf-venv/bin/pip install huggingface_hub   # the hf CLI prepare.sh runs
git clone https://github.com/MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks ~/openbeast-recipes/dsv41-1214d-mia
cd ~/openbeast-recipes/dsv41-1214d-mia && git checkout -B main 1035d44   # tag v1.6.1; read the diff first: upstream is untrusted
# scripts/local.sh: write it from the recipe file's header (the override list) and the table in "the 1214 recipe";
# MODEL_DIR and WORKER_MODEL_DIR = $W; own STATE_DIR / CACHE_ROOT / CONTAINER_NAME / MASTER_PORT (a port spark-guard guards, B3)
bash -c 'source scripts/config.sh; echo "$IMAGE $SERVED_NAME $POOL_TOKENS"'   # IMAGE must be ...-84df67098562: else local.sh or the commit differs
DRY_RUN=1 ./start.sh                              # prints the docker commands, starts nothing
beastdown                                         # nothing may serve while the image builds and the prepare runs
PATH="$HOME/.local/share/ds1214-hf-venv/bin:$PATH" ./scripts/prepare.sh   # online: builds the missing image (GitHub) and loads it on spark-2; about 1 h or more
ssh spark-2 docker image inspect -f '{{.Id}}' tensorfold-dsv41:dsv41-mul1-tp2-84df67098562   # the same ID as on spark-1 (else: H4)
```

Where the Engram tables land and whether this `prepare.sh` fetches them itself (`config.sh`'s `ENGRAM_ID` /
`ENGRAM_REVISION`) or expects them in the HF cache is VERIFY: on the live pair they were already there from
the stock 1214 bring-up. If the prepare stops on them, fetch shards 47 and 48 at that revision with
`scripts/weights-download.sh` (`.../tree/1589ebaa...` and `--include` for the two shards; never `hf download`,
[WEIGHTS_DOWNLOAD.md](WEIGHTS_DOWNLOAD.md)) and hard-link them into the HF-cache layout the prepare reads
([C2](#c2-hard-link-into-the-hf-cache-layout-the-recipe-reads)).

Then write the three host-local files. The unit is a reconstruction from the settings recorded in
[The default](#the-default-deepseek-v41-flash-1214-derisked) and in [What runs where](#what-runs-where)
(the "Inference" rows: the 1214d unit, and 1017's `Type=simple` / `FOREGROUND=1` / `RestartSec=60s` / three
starts in 30 min, which it copies); compare it with a backup's copy whenever you have one:

```ini
# ~/.config/systemd/user/beast-recipe-dsv41-1214d.service: no [Install] section (beastdsd links it for boot)
[Unit]
Description=DeepSeek-V4.1-Flash-1214-DERISKED (Mia 1214 recipe v1.6.1, TP2)
StartLimitIntervalSec=1800
StartLimitBurst=3

[Service]
Type=simple
WorkingDirectory=%h/openbeast-recipes/dsv41-1214d-mia
Environment=FOREGROUND=1 PREPARE=0
EnvironmentFile=%h/.config/openbeast/dsv41-1214d-serve.env
ExecStart=/bin/bash -lc './start.sh $SERVE_EXTRA'
Restart=on-failure
RestartSec=60s
```

```bash
# ~/.config/openbeast/dsv41-1214d-serve.env (prepare.sh checks that serve --help has these flags)
SERVE_EXTRA="--temperature 1.0 --top-p 0.95 --top-k 20"
```

```bash
# ~/.config/openbeast/recipes.d/dsv41-1214d.env (parsed by beast-spark, never sourced; mode 0600)
UNIT=beast-recipe-dsv41-1214d.service
SERVED=DeepSeek-V4.1-Flash-1214-DERISKED
BACKEND=tensorfold
SLOTS=4
WAIT_S=3600
# off on v1.6.1 (2026-12-24): the comment goes on its own line, never after the value
GATE_SCHEMA_COMPAT=0
```

and finish as offline: `systemctl --user daemon-reload`, `beastdsd`, `beaststatus`, `limits.sh schema`, then
`beast-recipe check deepseek-v41-flash-1214-derisked-exl3-2.9-tp2 --run` (conformance). The first start's
rank-0 log must show `slots: 4 live, ...` not ending in `sessions off`. Write the clone's `MASTER_PORT` into
the recipe file's `MASTER_PORT=` line ([the override table](#deepseek-v41-flash-1214-mias-1214-recipe)).

---

## 0. The pair at a glance

### Names and addresses

| | spark-1 (head) | spark-2 (worker) |
|---|---|---|
| Role | rank 0 + API + command center | rank 1, nothing else |
| Tailnet | `spark-1` 100.64.10.1 (`spark-1.example.ts.net`) | `spark-2` 100.64.10.6 (`spark-2.example.ts.net`) |
| LAN (home) | 192.0.2.153 | 192.0.2.151 |
| ConnectX-7 rail 1 / rail 2 | 10.100.216.1 / 10.100.217.1 | 10.100.216.2 / 10.100.217.2 |
| Hostname / mDNS | `spark-aaaa` / `spark-aaaa.local` | `spark-bbbb` / `spark-bbbb.local` |
| NVIDIA Sync ssh alias | `spark-1` → `spark-aaaa.local` | `spark-2` → `spark-bbbb.local` |

`spark-hydra` names the **pair**, never one box.

How to reach each box:

- **At home:** `ssh spark-1` works through NVIDIA Sync's `.local` alias.
- **Right after a reboot:** mDNS sometimes does not resolve. Use the LAN IP:
  `ssh -o HostName=192.0.2.153 spark-1`. The LAN addresses on this page
  are documentation values (192.0.2.x); the real ones are in the private
  `~/.config/openbeast/DEVICES.md`, never in this repository.
- **Away from home:** `.local` names never resolve. Use the tailnet names; see
  the ssh config in [F](#f1-ssh-from-the-mac).
- **spark-1 to spark-2:** use the fabric address, `ssh 10.100.216.2`.
  Control traffic between the ranks never needs the LAN.

Which values on this page are real: the tailnet addresses (100.64.10.x), the
`*.example.ts.net` names and the LAN addresses (192.0.2.x) are documentation
values; the real ones, and the login, are in the private
`~/.config/openbeast/DEVICES.md`. `<user>` stands for that login, which is the
same on every Spark. The ConnectX-7 rail addresses (10.100.216.x,
10.100.217.x) are written out on purpose: they are the point-to-point link
addresses NVIDIA Sync gave this pair, reach nothing beyond the cable, and are
what the recipes and tests use. An ssh or git URL over the fabric leaves the
user out (`ssh 10.100.216.2`, `10.100.216.1:git/openbeast.git`), because
ssh's default, the local login, is the right one on the other Spark.

### What runs where

**Which model is selected.** DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) is the default since 2026-12-20 ([Current state](#current-state-2026-12-25)); DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback, has the second table, GLM-5.3-Flash, the staged alternative, the third. `beast-spark status` (`beaststatus`) shows the selection. `systemctl --user is-enabled` is not the check for the default: its recipe unit has no `[Install]` section, so it cannot be enabled, and is-enabled does not report the link that selects it. The selection is the link `ls -l ~/.config/systemd/user/default.target.wants/` lists, with `deepseek-v41-inference` and `spark-hydra-inference` both disabled.

**DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), the default since 2026-12-20:**

| Layer | Where | What |
|---|---|---|
| Inference | spark-1, `systemctl --user` unit `beast-recipe-dsv41-1214d` (the boot selection through the `default.target.wants` link) | `WorkingDirectory=~/openbeast-recipes/dsv41-1214d-mia` (Mia's 1214 recipe at v1.6.1, `1035d44`), `ExecStart ./start.sh $SERVE_EXTRA`, `PREPARE=0`, `Restart=on-failure`; rank 1 on spark-2 over ssh, then rank 0 |
| Containers | both | `dsv41-1214d-mul1-tf` from `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562`, one per Spark; the `dsv41-vision` sidecar on spark-2 |
| Registry | spark-1, `~/.config/openbeast/recipes.d/dsv41-1214d.env` | `SERVED=DeepSeek-V4.1-Flash-1214-DERISKED`, `BACKEND=tensorfold`, `SLOTS=4`, `GATE_SCHEMA_COMPAT=0` |
| API | spark-1 | `http://127.0.0.1:8000/v1`, model `DeepSeek-V4.1-Flash-1214-DERISKED`, 4 streams, bearer key in `~/.config/openbeast/tensorfold-api-key` (0600). Loopback only |
| Command center | spark-1, `openbeast` | `INFERENCE_MODEL=DeepSeek-V4.1-Flash-1214-DERISKED`, `INFERENCE_SLOTS=4` (beast-spark writes both at the switch; `beast-spark boot-check` at boot), `AGENT_PROFILE=deepseek-best` |

**DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback (the default 2026-11-18 to 2026-12-20; checked read-only on 2026-11-18, the unit states below are as they were while it was selected):**

| Layer | Where | What |
|---|---|---|
| Inference | spark-1, `systemctl --user` unit `deepseek-v41-inference` (enabled and serving while 1017 is selected; disabled since 2026-12-20) | `Type=simple`, `WorkingDirectory=~/openbeast-recipes/deepseek-prep/runtime`, `FOREGROUND=1 PREPARE=0 ./start.sh`, `Restart=on-failure`, `RestartSec=60s`, at most 3 starts in 30 min. The runtime is Mia's two-Spark recipe at `c7f2b85`. It starts rank 1 on spark-2 over ssh, then rank 0 |
| Containers | both | `dsv41-1017-exl3-tf` from the locally built image `tensorfold-dsv41:exl3-tp2-8a98ae503d85`, one per Spark |
| Pack selection | spark-1, `runtime/scripts/local.sh` (managed block written by `spark-deepseek-pack.sh`; previous copy `local.sh.prev`) | `MODEL_ID=Mia-AiLab/DeepSeek-V4.1-Flash-1017-EXL3-EAQ-v1.1-2.9-bpw-v2`, `MODEL_REVISION=04c13f12…` (local REV), `MODEL_SRC=~/Documents/Mia-AiLab-DeepSeek-V4.1-Flash-1017-EXL3-EAQ-v1-2.9-bpw-v2`, `WORKER_CACHE_DIR=…/worker-rank-cache-04c13f12`, `CONTEXT=524288`, `HOST=127.0.0.1`, `PORT=8000`; outside the managed block, `PARALLEL=8` since 2026-11-23 ([tuning report](reports/DEEPSEEK_TUNING-2026-11-23.md); backup `local.sh.bak-20261123-tuning`) |
| API | spark-1 | `http://127.0.0.1:8000/v1`, model `DeepSeek-V4.1-Flash-1017`, bearer key in `~/.config/openbeast/tensorfold-api-key` (0600). Loopback only |
| HF cache | both | `~/openbeast-models/deepseek-hf` (packs hard-linked in as snapshots; Engram base revision `1bae0e10…`, shards 47 and 48) |
| Pack folders | both | `~/Documents/Mia-AiLab-DeepSeek-V4.1-Flash-1017-EXL3-EAQ-v1-2.9-bpw` (stock EAQ v1, the fallback) and `…-bpw-v2` (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), serving). spark-2's `~/Documents` mirrors spark-1's as a backup |
| Helpers | spark-1, `~/openbeast-recipes/deepseek-prep/` | beast-spark's internals: `activate-stock.sh` (starts and verifies DeepSeek, enables it, disables GLM; it does **not** stop GLM, so `beastds` stops GLM first), `rollback/restore-glm.sh` (DeepSeek → GLM). Also `spark-deepseek-pack.sh`, `spark-deepseek-prepare-local.sh`, `verify-chat.py`, conformance records (`conformance-4/`, `conformance-v2/`) |
| Shortcuts | spark-1, `~/.local/bin/beast-spark` + aliases in `~/.bashrc` | seven aliases: `beastdsd` (the default), `beastds` (the rollback), `beastglm`, `beasthy4`, `beastup`, `beastdown`, `beaststatus`: **the** switch path (from `scripts/backends/spark-beast.sh`; `spark-beast.sh install` puts it and the aliases in place) |
| GLM unit | spark-1, `spark-hydra-inference` (**disabled** since 2026-11-18; enabled only while GLM is selected) | the staged alternative; see the GLM table below |
| Command center | spark-1, `openbeast` (enabled) + transient `openbeast-stack` scope | as in the GLM table. `INFERENCE_MODEL` follows the selection (`restore-glm.sh` and `activate-stock.sh` rewrite it): `DeepSeek-V4.1-Flash-1017` while 1017 is selected (checked 2026-11-18, when it was the default), `GLM-5.3-Flash-EXL3` while GLM serves. `INFERENCE_THINKING=on`, `EDGE_GATE=true` either way; `INFERENCE_SLOTS=8` with DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) since 2026-11-23 (its `PARALLEL=8`), 4 with GLM (every `beast-spark` switch writes it since the 2026-11-24 review; `restore-glm.sh` / `activate-stock.sh` themselves do not) |
| opencode | both, `~/.opencode/bin/opencode` v2.3.2 | provider `spark-hydra-local` at `127.0.0.1:8000`, default model `DeepSeek-V4.1-Flash-1017` (since 2026-11-18), GLM also listed; on spark-2 through the `opencode-model-link` ssh tunnel ([SELF_DEVELOPMENT.md](SELF_DEVELOPMENT.md#opencode-on-the-sparks)) |

**GLM-5.3-Flash, the staged alternative (since 2026-11-18; the first deployment, 2026-11-13 to 2026-11-17, and the default for part of 2026-11-18).** Checked read-only on 2026-11-18 while it served: unit `spark-hydra-inference` (`WorkingDirectory=~/openbeast-recipes/glm53`, `FOREGROUND=1 PREPARE=0`, `Restart=on-failure`, `RestartSec=30`), container `glm53-flash-tf` from image `tensorfold-glm53:v0.6.0` on both Sparks, model id `GLM-5.3-Flash-EXL3` on `127.0.0.1:8000`, which answers without a key (v0.6.0 has no API key; a bearer header is ignored). The rest of the table is as recorded when it was set up.

| Layer | Where | What |
|---|---|---|
| Inference | spark-1, `systemctl --user` unit `spark-hydra-inference` | Runs `~/openbeast-recipes/glm53/start.sh` in the FOREGROUND. This is Mia's recipe v1.8 (`33b50fd`): TensorFold v0.6.0 plus patches, in image `tensorfold-glm53:v0.6.0` (= `ghcr.io/miaai-lab/glm-5.3-flash-exl3-2x-dgx-sparks-tensorfold@sha256:cbb4b3c6…`). It starts rank 1 on spark-2 over ssh. Its settings are in `scripts/local.sh` ([D1](#d1-the-glm-recipe-the-alternative-deployment)) |
| API | spark-1 | `http://127.0.0.1:8000/v1`, model `GLM-5.3-Flash-EXL3`. **Loopback only: v0.6.0 has no API key** |
| Command center | spark-1, `systemctl --user` unit `openbeast` | `~/openbeast`, a git checkout: WebUI :3000, tools :3001, SearXNG :8888, beast-gate :8090, beast-chat, beast-artifact, the dashboard (beast-slot), the island watcher. `openbeast.conf`: [E2](#e2-openbeastconf) |
| Weights | both | `~/openbeast-models/glm53-flash-ablit-exl3` (175.7 GB, 83 shards), hard-linked into `~/.cache/huggingface/hub/models--Mia-AiLab--GLM-5.3-Flash-EXL3-4bpw-TensorFold-Ablit/snapshots/57edefd2…`. Verified against the Hub revision (sha256, 0 mismatches) and locked in `scripts/backends/models/glm53-flash-ablit-exl3-tensorfold.lock` ([C](#c-weights)) |
| Drafter | both | `incoai/GLM-5.3-Flash-DFlash2 @ 6cc6c481` (**Apache-2.0**; re-pinned 2026-11-23 from `bf582e4e`, CC BY-NC-ND, which holds the byte-identical `model.safetensors` and `config.json`: only the README differs). Three copies of the same bytes: the HF cache (`hf download` layout, snapshot symlinks into `blobs/`), which Mia's v1.8 recipe reads and no OpenBeast lock covers; the flat `~/openbeast-models/glm53-dflash2-6cc6c481` (1104, not locked); and `~/openbeast-models/recipe-glm53-flash-exl3-native-tp2.drafter`, which D2 reads and which **is locked** (the `drafter` entry of `scripts/backends/models/recipe-glm53-flash-exl3-native-tp2.lock`, #289; its four files hash-matched the lock on spark-1, read-only 2026-11-23). [C4](#c4-the-drafter-dflash2) checks and carries all three |
| Native TensorFold 1.2.10 | both | `~/.local/bin/tensorfold` → `~/.local/opt/tensorfold-1.2.10-linux-aarch64` (signed release; read 2026-11-22; `install-native.sh`'s default is 1.3.4 since 2026-11-23, so pass `--version 1.2.10` to reinstall this one; the ark carries it as entry `tensorfold-1.2.10`, [H5](#h5-native-tensorfold-and-the-engine-plane)). A challenger engine, **not serving** ([D2](#d2-native-tensorfold-through-spark-nodesh--spark-clustersh)) |
| spark-guard | both | `openbeast-spark-guard.service` (system unit, `active (exited)`): an nftables table that keeps the engines' rendezvous ports on the fabric ([B3](#b3-firewall-spark-guard)) |

**Checkouts, 2026-11-23 (read-only).** Both Sparks are on `5b198d3d` (#292), in step;
the installed `~/.local/bin/beast-spark` on spark-1 matches spark-1's checkout.
`main` is ahead (#293 the `DENSE_BITS` key, #294 the command-center stop fix, and
later fixes): pull both ([G6](#g6-updating) step 4) only in a gap between eval
arms, then `beast-spark install` on spark-1, in the safe order in [TODO](TODO.md)
(pending deploys). spark-1's installed `~/openbeast-recipes/hy4-vllm/` scripts
predate #285 (`spark-hy4-stage.sh install` while Hy4 is not running), and its
installed `openbeast.service` predates the template's `TimeoutStopSec=120`
(systemd's default 90 s applies). (2026-11-22: spark-1 was on `e8e4b2fa` #278,
spark-2 on `ab62b348` #248, and the installed beast-spark predated #263; all
since resolved by the pull to #292.)

**Checkouts, 2026-11-19 (read-only).** Both Sparks are on `f38a29c7` (#230, with DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) as the
default), with clean working trees: the uncommitted copies described below are
gone. `main` is ahead by #231 to #233: the v5 board, an eval report, and #232, the
`deepseek-best` preset in `scripts/lib/conf.sh`, which the pull in
[E2b](#e2b-deepseek-best-configuration-v5-t2) brings. None is needed to serve.

**Checkouts, 2026-11-18.** Both Sparks are on one commit,
`d3727185` (#203, the thinking default), eight merges behind `main`. Both
also hold uncommitted copies of files that #210 later merged into `main`
(`docs/PYTHON_OFFLINE.md`, `docs/TAILSCALE_OFFLINE.md`, `skills/tailscale/`,
edits to `agents/docs/sources.toml`, `docs/BEAST_DOCS.md`,
`skills/IN_HOUSE_SKILLS.txt`, `skills/platform-docs/SKILL.md`), plus macOS
`._*` metadata files. They match `main` except one line of
`skills/platform-docs/SKILL.md`, where `main` points at `skill("tailscale")`.
A `git pull` will refuse to overwrite them: move them aside first
([SELF_DEVELOPMENT.md 11.3](SELF_DEVELOPMENT.md#113-the-loop-edit-test-commit-share-review-merge)).
#204 to #211 changed the Mac client, the docs and the pack helper, so
neither Spark needs them to serve. (On 2026-11-16 evening they
were skewed, spark-1 at `29e5241a` (#181) and spark-2 at `de931dfe` (#176);
on 2026-11-15 spark-1 was at `ecf50a2` and spark-2 at `0988641`.) Keep them
on one commit: the "same repo
on every node" rule is what `spark-cluster.sh check` enforces, and
[G6](#g6-updating) step 4 pulls both. Run this on each Spark, quoting the command
for ssh:
`ssh spark-2.example.ts.net 'cd ~/openbeast && git pull --ff-only'`.
Restarting the command center afterwards (`systemctl --user restart openbeast`)
is what makes a new commit live. Do it at a quiet moment.

---

## A. What you need

### A1. Hardware

| Item | Per Spark | Notes |
|---|---|---|
| NVIDIA DGX Spark (GB10, 128 GB unified memory, aarch64, DGX OS = Ubuntu 24.04) | 1 | the driver is R580 = CUDA 13.0. `nvidia-smi --query-gpu=memory.*` reports `[N/A]`, and that is how `scripts/lib/hardware.sh` classifies the host as `spark` |
| Disk free | ≥ 400 GB on the head, ≥ 250 GB on a worker | the GLM checkpoint is 175.7 GB. The HF-cache hard links cost nothing extra. DFlash2 is 2.3 GB, the recipe image tens of GB, and a carried image tarball the same again while it is staged |
| QSFP / ConnectX-7 cable (200 GbE) | see A2 | the fabric: NCCL over RoCE, the ranks' rendezvous, weight sync |
| Ethernet to the LAN | 1 | first boot, ssh at home, apt. Not needed by the ranks |
| A Mac (or Linux laptop) | — | NVIDIA Sync for first-boot addressing and the ssh alias, plus OpenBeast client mode |
| USB stick / external SSD | — | only for offline staging ([H](#h-fully-offline-operation)). Size it for the weights (≥ 256 GB) if you carry them |

### A2. Cabling and addressing for 1, 2, 3, 4 and 5-8 Sparks

The scripts handle **1 to 8** Sparks, one GPU each, one tensor-parallel rank per
Spark. A profile's `TENSOR_PARALLEL_SIZE` therefore equals the node count.
**Only N = 1 and N = 2 have run on hardware.** Our pair is the N = 2 case.
N ≥ 3 is built and tested against stubs: VERIFY ON HARDWARE.

| Sparks | Fabric | Addressing | Notes |
|---|---|---|---|
| 1 | none | none | `TENSOR_PARALLEL_SIZE=1`, rank 0 only. `spark-guard.sh --no-fabric` makes the engine ports loopback-only |
| 2 | one QSFP cable between the two Sparks | NVIDIA Sync addresses both PCIe "rails" of the port (`10.100.216.0/24` and `10.100.217.0/24` on our pair) | both rails carry the all-gathers when both twins are addressed. **Measured** |
| 3 | a switch, or one fabric subnet that every Spark is on | every node on one subnet | a cabled ring with a subnet per cable cannot rendezvous through `spark-node.sh`, because every rank meets at one `SPARK_HEAD_IP`. `spark-cluster.sh check` flags this. The GLM recipe's `start-tp3.sh` (experimental) does handle a ring: LAN rendezvous plus `NCCL_IB_SUBNET_AWARE_ROUTING=1`. That is the measured 3-Spark path for GLM today. On a guarded Spark, that LAN rendezvous needs `spark-guard.sh --peer <LAN IPv4>` for each other Spark ([B3](#b3-firewall-spark-guard)) |
| 4 | a cabled ring (each Spark cabled to its two neighbours; no switch), or a switch | a subnet per cable in the ring; one subnet with a switch | each Spark has two QSFP ports, so four is the largest switchless layout: GLM 1104's `start-tp4-switchless.sh` ran TP4 on a ring (CLAIMED by its author). Like the triangle, the ring needs a LAN-side rendezvous plus `NCCL_IB_SUBNET_AWARE_ROUTING=1`, and on a guarded Spark `spark-guard.sh --peer` for each other Spark's LAN address ([B3](#b3-firewall-spark-guard)). `spark-cluster.sh check` names a ring as `4-ring detected: valid cabling` (its two diagonals share no subnet by design) and still fails it, because `spark-node.sh`'s one-address rendezvous cannot start it (beast-recipe's `topology` gap). Corrected 2026-11-22 ([OWN_RECIPES_INVESTIGATION](reviews/OWN_RECIPES_INVESTIGATION-2026-11-22.md) §4.5): this row used to say a switch is needed past 3 |
| 5-8 | a RoCE-capable 200 GbE switch | every node on the fabric subnet(s) | no cabled topology reaches past 4 |

**Addressing four or more on a switch: one plan.** Keep the pair's two rail
subnets exactly as NVIDIA Sync gave them (one /24 per rail) and let each one
span every node: the Spark of rank r takes host number r+1 on each rail
(rank 0 the head at .1, rank 1 at .2, then .3, .4 ...). The pair is not
renumbered, and every node reaches the head's `SPARK_HEAD_IP` on its own
subnet, which `spark-node.sh` needs. Both committed examples follow this
plan with documentation placeholders: `scripts/backends/fleet.env.example`
(`NODE_<r>`, both rails) and `scripts/backends/cluster.env.example`
(`CLUSTER_NODES`, the first rail). The real addresses go only in the
private copies (`~/.config/openbeast/fleet.env`, `cluster.env`) and the
private device notes. A switch also needs jumbo frames on every port the
fabric uses before the Sparks go to MTU 9000 ([B4](#b4-fabric-mtu-9000-spark-fabric-mtu)).
A cabled ring keeps a subnet per cable instead, as Sync gives it.

After cabling, check on each Spark that the links are Up and addressed:

```bash
ibdev2netdev                      # each ConnectX netdev and "(Up)"
ip -4 -o addr show | grep 10.100  # the fabric addresses NVIDIA Sync assigned
```

### More Sparks: day one

Four more Sparks arrive on 2026-12-26. Whether they become a second pair or
one cluster of four is Max's decision and is not made yet
([TODO.md, "Four Sparks"](TODO.md#four-sparks-arriving-2026-12-26-what-is-owed)),
so this is a checklist of rules that hold either way, not a rehearsed
procedure: **UNREHEARSED, VERIFY ON HARDWARE**. Host rows (names, addresses,
who is head) are filled in once the topology is chosen; addresses always come
from NVIDIA Sync or the switch netplan, and stay in the private device notes.

**Rule 0: the serving pair is untouched.** spark-1 and spark-2 keep serving
the default (DeepSeek-V4.1-Flash-1214-DERISKED, `beast-spark dsd`) through the
whole bring-up. A new box joins nothing of theirs: not spark-1's
`cluster.env`, not its fleet file, not its gate. Every step below runs on the
new boxes, between eval arms, and none needs the pair down.

**Every new Spark**, in this order (the sections above and below, once per box):

1. First boot and NVIDIA Sync pairing for its fabric addresses
   ([B1](#b1-first-boot)). Its tailnet name is its OpenBeast identity
   (`spark-N`); the factory hostname stays as DGX OS set it.
2. `sudo scripts/backends/spark-root-setup.sh spark-N --guard`
   ([B2](#b2-spark-root-setupsh-the-only-root-step-once-per-spark): libnccl2
   held, linger, ufw for the Up ConnectX links, the `mstflint_access`
   blacklist of [G9](#g9-mstflint_access-is-blacklisted-on-both-sparks), and
   spark-guard, [B3](#b3-firewall-spark-guard)).
3. Fabric MTU 9000 on every rail: `--stage`, one reboot, then `--verify` with
   **every** other Spark's rail addresses in one call
   ([B4](#b4-fabric-mtu-9000-spark-fabric-mtu)). With a switch, set its ports
   to jumbo frames (9216) before that reboot.
4. The OS update tier and the remote grant
   ([G10](#g10-os-updates-spark-os-update), `install-remote`).
5. The tailnet tag `tag:openbeast-spark` before the box joins any group
   ([TAILNET_POLICY.md](TAILNET_POLICY.md) §4). The template's rules are by
   tag, so a tagged box needs no new rule.
6. Into the backup: an identity bundle once it is set up, or, to skip steps
   1 to 4 on an identical unit, the golden image restored with `identity
   --fresh --hostname spark-XXXX --serial <its serial>` (its factory name and
   serial) and then NVIDIA Sync pairing
   ([SPARK_BACKUP_RESTORE.md](SPARK_BACKUP_RESTORE.md#appendix-a-future-more-than-two-sparks)).

**A second pair** (the recommendation for day one: every tool is tested on
pairs). It is a second spark-hydra in every respect: its own head, command
center, gate and tailnet names.

1. One QSFP cable between its two Sparks ([A2](#a2-cabling-and-addressing-for-1-2-3-4-and-5-8-sparks), row 2).
2. A fleet file for that pair: a copy of `scripts/backends/fleet.env.example`
   with its own `FLEET_NAME`, `NODE_0` (its head) and `NODE_1` (its worker)
   and the addresses Sync gave them, kept beside the original, never in
   place of it. `spark-restore.sh --fleet FILE` restores a backup onto the
   pair and rewrites `spark.env`, the head's `cluster.env` and every recipe's
   `WORKER` / `FABRIC_PEER` for the new worker (the "restore pair head" cases
   of `tests/test_spark_backup.sh`; [SPARK_BACKUP_RESTORE.md §4.1](SPARK_BACKUP_RESTORE.md#41-the-fleet-file)).
3. The overrides that name a worker by hand: `SDP_WORKER` for
   `spark-deepseek-pack.sh` (default `spark-2`), `HY4_WORKER` and `HY4_PEER`
   in the head's `~/.config/openbeast/hy4-vllm.env` ([Which pair](#hy4-flash-nvfp4-vllm-tp2-measured)).
4. Its command center: `openbeast.conf` with its own `TS_HOSTNAME`, then
   `setup-tailscale.sh` for its serve names ([E6](#e6-publish-on-the-tailnet-setup-tailscalesh-as-tailscaleds-operator)),
   and its own device keys ([E7](#e7-device-keys-for-beast-gate)): a key
   enrolled on spark-1 does not open the second pair's gate.
5. Weights: from the drive, or over that pair's own fabric
   ([WEIGHTS_DOWNLOAD.md](WEIGHTS_DOWNLOAD.md#on-a-spark)); never by filling
   spark-1's disk.
6. Clients pick a pair by its tailnet name: `openbeast-client rig add <name>
   --host <its tailnet name> …`, then `openbeast-client use <name>`
   ([F2](#f2-client-mode-one-or-several-rigs)). beast-hydra, which could
   route across both pairs (the `[nodes.pairA]`, `[nodes.pairB]` sketch in
   [D2](#d2-native-tensorfold-through-spark-nodesh--spark-clustersh)), has not
   run on hardware; until it is qualified, there is no automatic routing.
7. Evals against it: [MODEL_CAMPAIGN.md §7d](MODEL_CAMPAIGN.md#7d-more-than-two-sparks).

**One cluster of four** comes after the scaling review (TODO item 2) and a
measured TP4 recipe, not on day one: a cabled 4-ring needs the LAN-side
rendezvous of A2 (and `spark-guard.sh --peer` on every guarded Spark), which
`spark-cluster.sh check` recognises but `spark-node.sh` cannot start; the
DeepSeek recipes are TP2 only (the dsv41 fork takes 1, 2 or 4 ranks, never
3); and `spark-model-intake.sh` keeps calling a pack that needs TP4 NOT
SERVABLE HERE until such a recipe is recorded ([EXL3_PLAYBOOK.md §3.1b](EXL3_PLAYBOOK.md#31b-more-than-two-sparks)).

### A3. Accounts and credentials

| What | Why | Where it lives (never in git, never on argv) |
|---|---|---|
| One Linux user (the same login) on every Spark, in `sudo` and `docker` | everything runs as this user; root only for [B](#b-bare-boxes-to-root-setup) | — |
| An ssh key from the Mac, and one from spark-1 to every worker | NVIDIA Sync installs the Mac's key. The head's key is what lets `start.sh` and `spark-cluster.sh` reach the workers over the fabric | `~/.ssh/` |
| Hugging Face account and token | downloading the weights. Only needed once, while the box is online | `~/.config/openbeast/hf-token` (0600). The recipe's `local.sh` reads it from there. `spark.env` names it with `HF_TOKEN_FILE` |
| Tailscale account (the tailnet `example.ts.net`) | remote access, client mode, the published URLs | joined by `spark-root-setup.sh` (`tailscale up`, which prints a login URL on first run) |
| GitHub access to the repo | cloning `openbeast` | — |
| Open WebUI admin | the browser chat | created in [E5](#e5-webui-auth-and-the-admin-account-before-publishing) |
| beast-gate device keys | every client that calls inference | `scripts/clients.sh enroll` prints each key once ([E7](#e7-device-keys-for-beast-gate)) |

### A4. The artifact checklist (what to stage for an offline build)

Everything a Spark needs that does not come over the fabric, where it comes
from, and what checks it when it arrives. Section [H](#h-fully-offline-operation)
has the commands.

| Artifact | Size | Comes from | Checked by | Section |
|---|---|---|---|---|
| `libnccl2 2.28.9-1+cuda13.0` and `tailscale 1.104.7` .debs | ~200 MB | `apt-get download` on an online Spark | sha256 pins in `spark-root-setup.sh` (`--check-debs`) | [H3](#h3-debs-libnccl2-and-tailscale) |
| The OpenBeast repo at one commit | ~100 MB | `git clone` / `git bundle` | the commit id | [H2](#h2-the-repo) |
| GLM-5.3-Flash Ablit EXL3 weights | 175.7 GB | the Hub at `57edefd2…` | `model-fetch.sh --verify` against the committed lock | [C](#c-weights) |
| DFlash2 drafter, HF cache (Mia's v1.8) | 2.3 GB | the Hub at `6cc6c481…` (Apache-2.0) | the blob-hash loop | [C4](#c4-the-drafter-dflash2) |
| DFlash2 drafter, D2's locked copy `MODELS_DIR/recipe-glm53-flash-exl3-native-tp2.drafter` | 2.3 GB (hard links to the cache's bytes) | the HF cache or the USB copy, hard-linked or copied flat (no download) | `model-fetch.sh --profile recipe-glm53-flash-exl3-native-tp2 --verify` against the committed lock (its `drafter` entry, 4 files) | [C4](#c4-the-drafter-dflash2), "D2's locked copy" |
| Recipe image `tensorfold-glm53:v0.6.0` | tens of GB | `prepare.sh`, or `docker pull` from ghcr | image ID `sha256:ead01740…` after `docker load` | [H4](#h4-container-images) |
| The recipe checkout `~/openbeast-recipes/glm53` | small | git (MiaAI-Lab) | commit `33b50fd` | [D1](#d1-the-glm-recipe-the-alternative-deployment) |
| Native TensorFold 1.2.10 installed; 1.3.4 the installer's default; 1.3.3 named by the Hy4 EXL3 recipe; the ark holds all three (optional) | ~55 MB an archive | GitHub release | ed25519 signature + SHA256SUMS (`install-native.sh --stage` / `--from`, always with `--version`); the ark catalog pins each release's three archive sha256s (entries `tensorfold` 1.3.4, `tensorfold-1.2.10` and `tensorfold-1.3.3`) | [H5](#h5-native-tensorfold-and-the-engine-plane) |
| Python wheels for the command center | ~200 MB | `pydeps.sh wheelhouse` or `bundle.sh build` **on a Spark** | `agents/requirements.lock` hashes | [H6](#h6-the-command-center-wheels-and-compose-images) |
| Compose images (open-webui, searxng, extensions) | a few GB | `docker save` on an online Spark | digest pins; `bundle.sh install` rewrites them to the content ID | [H6](#h6-the-command-center-wheels-and-compose-images) |
| pytest (to run the test suites) | small | `.github/ci-requirements/test.txt` | `--require-hashes` | [H7](#h7-test-and-language-toolchains) |
| beast-docs mirror | MBs | `scripts/docs.sh sync` + `pack` | `unpack` re-hashes against `BUNDLE.json` | [H8](#h8-beast-docs-mirror) |
| zig 0.16 aarch64 (optional) | ~50 MB | ziglang.org | sha256 `ea4b09bf…` | [H7](#h7-test-and-language-toolchains) |
| DeepSeek-V4.1-Flash-1017, the rollback (the default's own rows follow): pack folders (`~/Documents/…-2.9-bpw-v2`, the stock `…-2.9-bpw`), the Engram base shards 47 and 48, the kernel kit **with** its `.git`, `~/openbeast-recipes/deepseek-prep` (runtime at `c7f2b85`, helpers), the unit file | about 210 GB per pack (197 GiB, measured for -v2; packs share identical shards by hard link), 203 GB Engram | the backup overlay (host-local; not in this repo) | the backup's manifest (`verify --deep`); the runtime commit and the kit's `.git` by `spark-restore.sh rebuild` | [SPARK_BACKUP_RESTORE.md](SPARK_BACKUP_RESTORE.md), step 22 |
| DeepSeek image `tensorfold-dsv41:exl3-tp2-8a98ae503d85` | 24.9 GB | built locally from Mia's recipe; carried with `docker save` | `rebuild` checks the image is present; the pack scripts check its patch label | [SPARK_BACKUP_RESTORE.md](SPARK_BACKUP_RESTORE.md) §1 |
| The default's pack `Mia-AiLab/DeepSeek-V4.1-Flash-1214-DERISKED-EXL3-v3-2.9bpw` (DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)) | about 213 GB (the recipe file's `WEIGHT_BYTES`, an estimate) | the Hub at `74ebd4e1…` (`weights-download.sh`), or the backup overlay | `weights-download.sh --verify` (the Hub's hashes); the same path on both Sparks | [Step 23](#step-23-the-default) |
| The default's Engram tables `deepseek-ai/DeepSeek-V4.1-Flash-1214` shards 47 and 48 | not measured here (1017's base pair: 203 GB) | the Hub at `1589ebaa…` (a second repo: the recipe file's `AUX`), or the backup overlay | the Hub's hashes; where the prepare reads them: VERIFY | [Step 23](#step-23-the-default) |
| The default's image `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562` | tens of GB (not measured) | built by Mia's 1214 recipe at `1035d44` on a connected box (GitHub); carried with `docker save`, or in the backup (`tensorfold-dsv41:*`) | its tag is the content hash of the patches, the Dockerfile and the TensorFold ref, which `config.sh` recomputes: `prepare.sh` then builds nothing | [H4](#h4-container-images) |
| The default's recipe clone `~/openbeast-recipes/dsv41-1214d-mia` with `scripts/local.sh`, the unit `beast-recipe-dsv41-1214d`, `dsv41-1214d-serve.env`, `recipes.d/dsv41-1214d.env`, the venv `~/.local/share/ds1214-hf-venv` | small | the backup overlay; or a clone of MiaAI-Lab's 1214 repo (a `git bundle` offline) and the files of step 23 | tag v1.6.1 = `1035d44`; `config.sh`'s `IMAGE` resolves to the image above | [Step 23](#step-23-the-default) |

---

## B. Bare boxes to root setup

### B1. First boot

1. Boot each Spark, create the user (the same login on each), and connect the LAN.
2. Pair each Spark with NVIDIA Sync on the Mac. Sync addresses the ConnectX
   rails (it owns `/etc/netplan/99-nvidia-sync-cluster.yaml`; nothing in
   OpenBeast edits it) and installs the ssh alias and key.
3. Clone the repo on **every** Spark, at the **same commit**:

   ```bash
   git clone https://github.com/MaximilianKhan/openbeast ~/openbeast
   cd ~/openbeast && git checkout main   # or whatever commit the cluster runs
   git log --oneline -1                                 # write it down; every node must match
   ```

4. Give the head an ssh key that reaches every worker over the fabric. The
   recipe's `start.sh` and `spark-cluster.sh` use it:

   ```bash
   # on spark-1
   ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ''        # only if it has none
   ssh-copy-id 10.100.216.2
   ssh 10.100.216.2 true && echo fabric-ssh-ok
   ```

### B2. `spark-root-setup.sh`: the only root step (once per Spark)

```bash
cd ~/openbeast
sudo scripts/backends/spark-root-setup.sh spark-1 --guard     # on spark-1 (the head)
sudo scripts/backends/spark-root-setup.sh spark-2 --guard     # on spark-2 (each worker: spark-N)
```

The argument is the **tailnet name** the box joins as. Run it as yourself
through sudo, because it needs `SUDO_USER`. It is safe to re-run: a node
that is already joined keeps its tailnet name and prefs. It does five things
and nothing else:

1. **libnccl2 `2.28.9-1+cuda13.0`**, installed and held. The native TensorFold
   binary dlopens `libnccl.so.2`; without it, `tensorfold capabilities --json`
   shows NCCL `found:false`. The driver is R580 = CUDA 13.0, so this is the
   +cuda13.0 build, not apt's newest +cuda13.5. If the install fails, the
   hold is put back on whatever is installed, so a later `apt upgrade`
   cannot pull the +cuda13.5 build.
2. **`loginctl enable-linger` for you**, so `systemctl --user` services run
   without a login session and survive logout.
3. **Tailscale from its signed apt repo.** The repo key is checked against the
   pinned fingerprint `2596A99EAAB33821893C0A79458CA832957F5868` before apt
   trusts it. Then it runs `tailscale up` with the given name and
   `--operator=$SUDO_USER`, so you can run `tailscale serve` without sudo.
   The first run prints a login URL. On a node that is already joined
   (`BackendState` Running) it runs only `tailscale set --operator`, because
   `tailscale up` with a partial flag set refuses on a node whose prefs were
   changed later. It never renames a joined node: when the joined name
   differs from the argument it says so and prints
   `sudo tailscale set --hostname=<name>`. A failed `up` is reported in
   tailscale's own words.
4. **ufw allow rules** for each ConnectX link that is Up, from that link's own
   private subnet, for the day ufw gets enabled. **ufw is installed but
   disabled on DGX OS**, and this script does not enable it, because its
   default deny would also drop LAN ssh. While ufw is off those rules filter
   nothing, and the script prints a warning that says so. `--guard` then runs
   `spark-guard.sh` ([B3](#b3-firewall-spark-guard)), which is
   what actually closes the engine ports.
5. **The `mstflint_access` blacklist** (since 2026-11-25): it writes
   `/etc/modprobe.d/openbeast-blacklist-mstflint.conf` and unloads the
   module if nothing holds it. NVIDIA's hourly OTA check oopsed in it on
   spark-1 ([G9](#g9-mstflint_access-is-blacklisted-on-both-sparks)).
   Re-running the script on a built pair applies it too.

Other flags:

- `--no-tailscale` skips step 3, for a box with no tailnet to join.
- `--debs DIR` and `--check-debs DIR` are the offline path ([H3](#h3-debs-libnccl2-and-tailscale)).
- `--check-keyring FILE` checks a Tailscale keyring file against the pin, without root.
- `--serve [--port N]` adds a ufw rule for a **keyed** engine on `tailscale0`.
  Leave it off. Inference stays on loopback behind beast-gate. A `--port`
  that is not 1-65535 is refused before anything is installed.

What it never touches: netplan, the MTU, the driver, Docker. The fabric MTU
has its own opt-in root script, `spark-fabric-mtu.sh`
([B4](#b4-fabric-mtu-9000-spark-fabric-mtu)), which adds one netplan drop-in
for the next reboot and still leaves NVIDIA Sync's file alone.

**Expected output.** This is an excerpt assembled from the script's own
messages, not a captured transcript:

```
==> 1/5 libnccl2 2.28.9-1+cuda13.0
already installed                                   # or apt's install log, then the hold
libnccl.so.2 visible to the loader

==> 2/5 linger for max

==> 3/5 Tailscale as 'spark-1'
  Tailscale repo key verified (2596A99EAAB33821893C0A79458CA832957F5868)
tailnet IPv4: 100.64.10.1

==> 4/5 ufw (fabric allow rules) and exposure
  ufw fabric rules on 2 link(s)

  !! ufw is inactive — the ufw rules above are recorded but FILTER NOTHING.
  ...
  !!   sudo …/spark-guard.sh            (or re-run this with --guard)

==> 5/5 mstflint_access blacklist
  wrote /etc/modprobe.d/openbeast-blacklist-mstflint.conf
  unloaded mstflint_access                          # or: not loaded / in use: reboot (G9)

==> spark-guard
== spark-guard installed: /etc/openbeast/spark-guard.nft, openbeast-spark-guard.service (enabled; loads before the network at boot)
  note: ufw is inactive. spark-guard does not need it and does not enable it.
Verify from the Mac: nc -z -w 3 <this Spark's tailnet IP> 29551   # must FAIL while a rank listens

Done on spark-aaaa as tailnet 'spark-1' (100.64.10.1).
```

**Verify:**

```bash
dpkg-query -W libnccl2                          # 2.28.9-1+cuda13.0
apt-mark showhold | grep nccl                   # libnccl2
loginctl show-user "$USER" -p Linger            # Linger=yes
tailscale status | head -3                      # this box, online
tailscale ip -4
```

**The docker group and the user manager (reboot once).** If you were added to
the `docker` group during setup (`sudo usermod -aG docker "$USER"`), the systemd
**user** manager that runs `openbeast` and `spark-hydra-inference` was started
before the group change and cannot reach Docker. The symptoms are WebUI and
SearXNG DOWN, and `.run/stack.log` saying "docker daemon not ready". Logging
out is not enough, because linger keeps the user manager alive. **Reboot once.**
Then check:

```bash
systemd-run --user --wait --pipe docker info >/dev/null && echo user-manager-sees-docker
```

### B3. Firewall: spark-guard

**Why it exists (found 2026-11-15).** ufw is installed but **disabled** on both
Sparks (`/etc/ufw/ufw.conf` has `ENABLED=no`), so nothing was filtered. Rank 0's
TensorFold TCPStore listens on `*:29551` with no authentication, and it answered
`nc -z 100.64.10.1 29551` from the Mac over the tailnet (very likely the LAN
too). Enabling ufw would not have closed the tailnet path, because Tailscale's
own `ts-input` chain accepts `tailscale0` traffic before ufw's rules run. sshd
also accepts passwords on `0.0.0.0:22`.

**What it does.** `scripts/backends/spark-guard.sh` closes the engine ports and
touches nothing else:

- It loads one nftables table of its own, `inet openbeast_guard`, with an input
  hook at priority `filter - 10`. That runs ahead of iptables-nft (ufw, Docker)
  and Tailscale.
- It drops TCP to 29501-29502, 29551-29552, 29583-29584 and 29620-29621 (the
  DeepSeek recipe's `MASTER_PORT`, added 2026-11-18) (plus spark.env's
  master ports, each with its +1, and any `--port N`). Every rendezvous port is
  guarded with its +1, whether it is a default or comes from spark.env, so the
  same port never renders two ways. It also drops TCP to the Spark's own fabric
  addresses, where NCCL's ephemeral bootstrap listeners are. Both drops apply
  **unless** the packet arrives on `lo` or on a ConnectX netdev
  (`ibdev2netdev`).
- With `--peer ADDR` (repeatable, off by default) it also accepts the
  guarded ports from exactly those LAN source addresses, on any interface but
  `tailscale0`, before the drop. That is for a cabled triangle or 4-ring
  (A2), whose launcher rendezvous over the LAN because no single fabric
  address reaches every rank: on each Spark, pass every OTHER Spark's LAN
  IPv4. A tailnet address (100.64.0.0/10), loopback, a subnet or anything
  but a plain unicast IPv4 is refused. The peers are recorded in the rules
  file (`LAN peers:` in its header, `--peer` on its `# args:` line), shown by
  `--status`, and kept by a later re-run without arguments. Before the first
  TP3 / TP4 start, check that the ports the recipe actually uses (its
  `MASTER_PORT`, `NCCL_COMM_ID`) are on the guarded list (`--port N` if not):
  a port off the list is not guarded at all, from anywhere.
- It never flushes the ruleset. Ubuntu's `nftables.service` would flush it,
  wiping Docker's and Tailscale's rules, so that service is not used. Instead
  its own oneshot unit, `openbeast-spark-guard.service`, reloads
  `/etc/openbeast/spark-guard.nft` before `network-pre.target` at boot.

Unaffected: RoCE (RDMA bypasses netfilter), the NCCL bootstrap on the fabric,
ssh, `tailscale serve` (:443, :8443-8447, :8889) and Docker networking.

```bash
# on EACH Spark, from ~/openbeast at a commit that has it
scripts/backends/spark-guard.sh --render          # read the ruleset first (no root)
scripts/backends/spark-guard.sh --ports           # just the guarded TCP ports, one line (no root)
sudo scripts/backends/spark-guard.sh              # load + persist (idempotent); same as --apply
sudo scripts/backends/spark-guard.sh --status     # current or STALE, table, counters, listeners, ssh posture
sudo scripts/backends/spark-guard.sh --remove     # undo: table, unit and rules file gone
#   --port N (repeatable)  --iface IF (repeatable)  --no-fabric (one Spark, no peer: loopback-only)
#   --peer ADDR (repeatable: each other Spark's LAN IPv4, for a ring's LAN rendezvous; never tailscale0)
```

What `--render` printed on spark-1 on 2026-11-16 (before 29620-29621 joined the defaults; today's code adds `29620-29621` to the `tcp dport` set and the `guarded TCP` line, so re-run `sudo scripts/backends/spark-guard.sh` on both Sparks after updating):

```
# fabric: enp1s0f0np0 enp1s0f1np1 enP2p1s0f0np0 enP2p1s0f1np1   fabric IPv4: 10.100.216.1 10.100.217.1   guarded TCP: 29501-29502 29551-29552 29583-29584
# args:
table inet openbeast_guard {
	chain input {
		type filter hook input priority filter - 10; policy accept;
		iifname "lo" accept
		iifname { "enp1s0f0np0", "enp1s0f1np1", "enP2p1s0f0np0", "enP2p1s0f1np1" } accept comment "ConnectX-7 fabric"
		tcp dport { 29501-29502, 29551-29552, 29583-29584 } counter drop comment "engine rendezvous: fabric and loopback only"
		ip daddr { 10.100.216.1, 10.100.217.1 } meta l4proto tcp counter drop comment "fabric addresses (NCCL bootstrap): fabric only"
	}
}
```

`--status` without root still shows the unit and the listeners. It says
`loaded: unknown (listing nftables needs root …)` for the table. It also
re-renders the ruleset from the current code, spark.env and fabric (with the
`--port` / `--iface` / `--no-fabric` inputs the install recorded on its
`# args:` line) and compares it with the installed file: `rules: current`, or
`rules: STALE` with the lines that differ and the command to re-run. On
2026-11-16 both Sparks showed STALE: their files, written 2026-11-15 before
`VLLM_MASTER_PORT=29501` reached spark.env, guard `29501` but not `29502`.
The fix is one `sudo scripts/backends/spark-guard.sh` on each Spark (an
operator step, offline-safe: it reads only local files):

```
== spark-guard on spark-aaaa
rules file: /etc/openbeast/spark-guard.nft
LAN peers: none (the guarded ports are fabric and loopback only)
rules: STALE — the installed file differs from what this checkout renders now (code, spark.env ports or fabric changed). Re-run: sudo scripts/backends/spark-guard.sh
  installed: # fabric: … guarded TCP: 29501 29551-29552 29583-29584
  …
  now:       # fabric: … guarded TCP: 29501-29502 29551-29552 29583-29584
unit: openbeast-spark-guard.service enabled, active
TCP listeners (what each could be reached on):
  0.0.0.0:22
  100.64.10.1%tailscale0:443      … :8443 :8444 :8445 :8446 :8447 :8889   (tailscale serve)
  10.100.216.1:35335 …                                               (NCCL bootstrap, fabric only)
  127.0.0.1:3000 :3001 :3002 :3003 :3004 :8000 :8090 :8888           (the stack, loopback)
```

**Verify from another device** (the Mac, while the pair is serving):

```bash
nc -z -w 3 100.64.10.1 29551 && echo STILL OPEN || echo closed    # must print closed (measured 2026-11-15: closed)
nc -z -w 3 192.0.2.153 29551 && echo STILL OPEN || echo closed    # LAN, from home
nc -z -w 3 100.64.10.1 22 && echo ssh-still-reachable              # ssh must stay open
curl -sk https://spark-1.example.ts.net:8444/api/slot | head -c 80 # tailscale serve still works
```

The pair keeps serving through the load, because the fabric is accepted before
the drops. After a reboot, `systemctl status openbeast-spark-guard` shows
`active (exited)`, and the counters in `sudo … --status` count the drops.
Re-run the guard whenever the fabric addresses change (NVIDIA Sync
re-addressing, a new switch) or a `--peer` Spark's LAN address does, after a
pull that changes the guard, and after editing a master port in spark.env. `--status` says `STALE` when one of those
happened and the guard was not re-run.

**sshd hardening is opt-in and OFF by default.**
`sudo scripts/backends/spark-guard.sh --harden-ssh --yes` writes
`/etc/ssh/sshd_config.d/00-openbeast-guard.conf` (`PasswordAuthentication no`,
`KbdInteractiveAuthentication no`), validates it with `sshd -t`, and reloads
sshd. It refuses unless your account has a key in `authorized_keys`. Both
Sparks of the pair have one: the Mac uses the NVIDIA Sync key, and the head
(spark-1) reaches each worker with its own key. Its warning explains how not
to lock yourself out:

1. Run it from an open ssh session.
2. From the Mac, test a NEW key login before closing that session.
3. From the head, also test `ssh <worker fabric IPv4> true` to each worker.

`--unharden-ssh` undoes it.

### B4. Fabric MTU 9000: spark-fabric-mtu

**Status, 2026-11-17: LIVE on both Sparks since 14:20.** Staged with
`--stage` on each, both rebooted (worker, then head), then `--verify` passed
on both: netdev MTU 9000 and RoCE `active_mtu 4096` on every rail, and
8972-byte don't-fragment pings to the peer over both rails. `--status` on
each Spark (no sudo) reads `MTU(now) 9000`, `active_mtu 4096` on all four
ConnectX netdevs. **The performance A/B is not measured yet** (the plan is
below); until it is, no speed gain is claimed anywhere.

Before 2026-11-17 (Max, 2026-11-16: "We absolutely need to fix this on the
next restart.") the pair ran at netdev MTU 1500 on the ConnectX rails, which
gives RoCE `active_mtu 1024` (seen live on spark-1: `ip -d link` said
`mtu 1500 … maxmtu 9978`, and `ibv_devinfo -d rocep1s0f0` said
`max_mtu 4096 (5)`, `active_mtu 1024 (3)`). The target was netdev MTU 9000,
which gives `active_mtu 4096`.

**Why it matters.** RoCE carries each RDMA message in packets of
`active_mtu` bytes. At 1024, a bulk transfer is 4x as many packets as at
4096, with the per-packet headers, completions and NIC work that go with
them. Two kinds of traffic on this pair are bulk:

- **Prefill all-gathers.** A long prompt (tens of thousands of tokens) moves
  large activation tensors between the two ranks at every layer. This is
  where the TTFT of a big prompt goes, and where a bigger MTU should show.
- **Weight-sync and other bulk copies** over the fabric (C3's carry to the
  worker, any NCCL broadcast of large buffers).

TP-2 decode all-reduces are small (one token's activations) and
latency-bound, so the 4-stream decode tok/s should barely move. That is a
prediction, not a measurement: the A/B below is how we find out.

**What the script does.** `scripts/backends/spark-fabric-mtu.sh` (root, one
Spark per run, like `spark-guard.sh`):

- Finds the fabric netdevs with `ibdev2netdev`: every ConnectX RoCE port, Up
  or Down (the cable uses different ports on the two boxes: spark-1's
  `enp1s0f0np0` / `enP2p1s0f0np0` are Up, spark-2's `enp1s0f1np1` /
  `enP2p1s0f1np1`). It leaves out any netdev that carries a default route and
  any netdev netplan does not already manage, and refuses if none is left.
  The LAN NIC `enP7s7` is not a ConnectX port, so it is never a candidate.
- Writes ONE file, `/etc/netplan/99-zz-openbeast-fabric-mtu.yaml` (0600
  root):

  ```yaml
  network:
    version: 2
    ethernets:
      enp1s0f0np0:
        mtu: 9000
      enp1s0f1np1:
        mtu: 9000
      enP2p1s0f0np0:
        mtu: 9000
      enP2p1s0f1np1:
        mtu: 9000
  ```

  It sorts after NVIDIA Sync's `99-nvidia-sync-cluster.yaml`, and netplan
  merges a later file's keys into the same interface: Sync's addresses stay,
  only `mtu` is added, and Sync's file is never edited.
- Runs `netplan generate` to validate the merged config and write the
  boot-time backend files (on the pair: NetworkManager keyfiles in
  `/run/NetworkManager/system-connections/netplan-<dev>.nmconnection`). It
  then checks that netplan rendered the same interfaces with the same backend
  as before and `mtu=9000` on each. If not, it puts the old state back and
  says so. Checked against the real netplan 1.1.2 (the pair's version) with a
  copy of Sync's layout: the drop-in merges, the address is kept.
- **Never runs `netplan apply`.** `generate` only writes `/run` configs and
  reloads udev rules and systemd units. The live links keep MTU 1500 until
  the reboot, so the two ends of the cable never disagree under a running job.

**Why every Spark must reboot.** If one end of a path is at 9000 and the
other at 1500, every frame over 1500 bytes is dropped on that link. ping and
ssh keep working (small packets), so it looks healthy, while NCCL's bulk
transfers stall or hang the collective. Stage every Spark on the fabric (two
of a pair, all four of a ring or a switched cluster), reboot them all, verify
each.

**A switched fabric: the switch ports first.** A switch port is one more hop
of the path. With the Sparks at 9000 and a port at 1500, the same silent
drop happens, on that port's paths only. Set every switch port the fabric
uses to jumbo frames (9216 on most switches: at least 9000 plus the Ethernet
overhead) before the reboot; `spark-fabric-mtu.sh` never touches a switch.
`--verify`'s don't-fragment 9000-byte ping then goes through the switch, so a
port left at 1500 fails it on the path it carries: give `--verify` every
other Spark's address on each rail. It warns (it does not fail) about a
neighbour in a rail's ARP table whose address was not given.
Until the reboot, a NetworkManager restart or a fabric link flap could bring
the new MTU up early on one box. `--status` shows it (the "MTU(now)" column).
If you see 9000 on one Spark only, reboot the other one too.

**Step 1: stage on each Spark (from the Mac).** `-t` gives sudo a terminal
for the password:

```bash
! ssh -t spark-1.example.ts.net 'cd ~/openbeast && sudo scripts/backends/spark-fabric-mtu.sh --stage'
! ssh -t spark-2.example.ts.net 'cd ~/openbeast && sudo scripts/backends/spark-fabric-mtu.sh --stage'
```

(The leading `!` runs the line in a shell from a Claude Code prompt; drop it
in a plain terminal.) Each checkout must have this script: `git pull` first
if it does not. `--dry-run` (no sudo) prints the file and the actions first.
Expected output ends with:

```
== netplan generate (validates the merged config; the live links are not touched)
   enp1s0f0np0: boot config now mtu 9000 (NetworkManager)
   ...
STAGED on spark-aaaa. Nothing changed on the live links (still MTU 1500).
It takes effect on the NEXT REBOOT, and that reboot must happen on EVERY Spark
```

Check either box any time, no sudo needed for the live columns:

```bash
ssh spark-1.example.ts.net '~/openbeast/scripts/backends/spark-fabric-mtu.sh --status'
#   NETDEV          IBDEV          STATE MTU(now)  active_mtu  boot config   in drop-in
#   enp1s0f0np0     rocep1s0f0     Up    1500      1024        (sudo)        no
```

The boot-config and drop-in columns need sudo to read (the files are 0600);
with sudo they show `9000` / `yes` once staged.

**Step 2: measure A (before), still at MTU 1500.** See the A/B plan below.
Staging does not change the live links, so A can run before or after Step 1.

**Step 3: reboot every Spark.** Stop the command center and inference first
(`beast-spark down`: both units, whichever model is selected), so no collective
is in flight while one box is at 9000 and another at 1500. Then reboot the
workers, then the head:

```bash
ssh spark-1.example.ts.net '~/.local/bin/beast-spark down'
! ssh -t spark-2.example.ts.net 'sudo reboot'
! ssh -t spark-1.example.ts.net 'sudo reboot'
```

Nothing else is needed. The selected inference unit (beast-spark's boot
selection: `beast-recipe-dsv41-1214d`, DeepSeek-V4.1-Flash-1214-DERISKED (Mia
EXL3 v3, 2.9 bpw), by default; `deepseek-v41-inference`,
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), after `beastds`) is
enabled on spark-1, starts by itself at boot, and starts rank 1 on spark-2
over ssh. If spark-2 is not up yet, the unit fails and retries
(`Restart=on-failure`; the 1017 unit every 60 s, GLM's every 30 s). Loading
takes 2-6 min. spark-guard (B3) loads its own table before the network comes
up, as on any boot. Then `scripts/healthcheck.sh` on spark-1 should report
all 10 services healthy (E4).

**Step 4: verify, on each Spark.** `--verify` takes **every other Spark's**
fabric IPv4 on every Up rail (on a pair: the peer's), **all of them in one
call**. Running it once per IP
fails: each run checks every local Up rail, and a rail with no peer IP given
is a FAIL. Read the IPs on the peer, do not copy them from here (Sync can
re-address the rails):

```bash
ssh spark-2.example.ts.net "ip -br addr | grep -E '^enp1|^enP2'"   # the peer's rail addresses
ssh spark-1.example.ts.net '~/openbeast/scripts/backends/spark-fabric-mtu.sh --verify <spark-2 rail-1 IP> <spark-2 rail-2 IP>'
ssh spark-1.example.ts.net "ip -br addr | grep -E '^enp1|^enP2'"
ssh spark-2.example.ts.net '~/openbeast/scripts/backends/spark-fabric-mtu.sh --verify <spark-1 rail-1 IP> <spark-1 rail-2 IP>'
```

No sudo is needed. For each Up rail it checks netdev MTU 9000 and RoCE
`active_mtu 4096` (`ibv_devinfo -d <ibdev>`). For each peer IP, it checks
that the IP routes over a fabric rail, then runs
`ping -M do -s 8972 -c 3 -W 2 -I <rail> <peer>`. That is a 9000-byte frame
with don't-fragment set, which only gets through if both ends are at 9000. A
rail with no peer IP given is a failure, so give one per rail. It prints
`VERIFIED` and exits 0, or names each `FAIL` and exits 1.

**The A/B measurement plan.** Same model, same settings, same prompts, only
the MTU differs. Run on spark-1 against the loopback API (no gate; stdlib
Python, works offline). The script asks `/v1/models` which model serves, so it
measures whatever is selected: record that id with the numbers, and run A and B
on the same one. The DeepSeek engines want the TensorFold key
(`API_KEY=1`); the script reads it from `~/.config/openbeast/tensorfold-api-key`
straight into the request header and never prints it (GLM's v0.6.0 ignores
it). Two numbers:

1. **TTFT on a ~45K-token prompt.** A non-streaming request with
   `max_tokens: 1` takes prefill plus one token, so its wall time is the TTFT.
   Each run gets a fresh nonce at the **start** of the prompt, so no prefix
   cache can serve it. 5 runs; the first one is a warmup, report the median
   of the other 4.
2. **4-stream decode tok/s.** Four concurrent requests with a short prompt
   and `max_tokens: 512`, at temperature 0. Report the aggregate (sum of
   `completion_tokens` / wall time) and the per-stream rate. 3 rounds, median.
   DFlash2's speedup depends on the text, so the prompts must be identical
   between A and B (they are fixed below).

```bash
ssh spark-1.example.ts.net 'python3 - ' <<'PY'
import json, os, statistics, threading, time, urllib.request, uuid
BASE = "http://127.0.0.1:8000/v1"
HDR = {"Content-Type": "application/json"}
KEYF = os.path.expanduser("~/.config/openbeast/tensorfold-api-key")
if os.path.exists(KEYF):                      # the key goes into the header only, never to stdout
    with open(KEYF) as f:
        HDR["Authorization"] = "Bearer " + f.read().strip()
with urllib.request.urlopen(urllib.request.Request(BASE + "/models", headers=HDR), timeout=30) as r:
    MODEL = json.load(r)["data"][0]["id"]
print(f"model: {MODEL}")
URL = BASE + "/chat/completions"
def call(content, max_tokens):
    body = json.dumps({"model": MODEL, "messages": [{"role": "user", "content": content}],
                       "max_tokens": max_tokens, "temperature": 0}).encode()
    req = urllib.request.Request(URL, body, HDR)
    t = time.monotonic()
    with urllib.request.urlopen(req, timeout=900) as r:
        u = json.load(r)["usage"]
    return time.monotonic() - t, u
filler = "".join(f"Record {i}: sensor {i % 97} read {i * 37 % 1009} units at step {i}.\n" for i in range(2500))
ttft = []
for n in range(5):
    dt, u = call(f"[{uuid.uuid4()}]\n{filler}\nReply with one word.", 1)
    print(f"ttft run {n}: {dt:.2f} s, prompt_tokens {u['prompt_tokens']}")
    if n: ttft.append(dt)
print(f"TTFT median (runs 1-4): {statistics.median(ttft):.2f} s")
prompts = [f"Write a detailed Python implementation of {t}, with comments." for t in
           ("a red-black tree", "an LRU cache", "a JSON tokenizer", "Dijkstra's algorithm")]
aggs = []
for rnd in range(3):
    res = [None] * 4
    def run(i): res[i] = call(prompts[i], 512)
    th = [threading.Thread(target=run, args=(i,)) for i in range(4)]
    t = time.monotonic(); [x.start() for x in th]; [x.join() for x in th]; wall = time.monotonic() - t
    toks = sum(u["completion_tokens"] for _, u in res)
    aggs.append(toks / wall)
    print(f"round {rnd}: {toks} tokens in {wall:.1f} s = {toks / wall:.1f} tok/s aggregate, "
          + ", ".join(f"{u['completion_tokens'] / dt:.1f}" for dt, u in res) + " per stream")
print(f"4-stream aggregate median: {statistics.median(aggs):.1f} tok/s")
PY
```

**Status of the A/B, 2026-11-17: not run.** No MTU-1500 "A" was recorded
before the reboot, so the B run at 9000 needs a baseline: either an `--unstage`
window (reboot both into 1500, run A, `--stage` and reboot again) or, weaker,
the 2026-11-13 numbers below, which differ in more than the MTU (the KV pool
size since 2026-11-15). Record which one was used.

Check that `prompt_tokens` is near 45K (2500 filler lines is an estimate of
~18 tokens a line; change `range(2500)` until it is, then keep it the same for A and B).
Record both runs here, under "Serving configuration", with the date and
`active_mtu` (1024 for A, 4096 for B). For reference, the 2026-11-13 numbers
are ~145 / 224 tok/s aggregate (prose / code), TTFT ~160-260 ms on short
prompts. Expect B's TTFT to drop on the long prompt and decode to be about
flat. If B is not better, or worse, keep the numbers anyway and decide
whether to roll back. A failed experiment is still a result.

**Rollback.** Any time, on both Sparks, then reboot both:

```bash
! ssh -t spark-1.example.ts.net 'cd ~/openbeast && sudo scripts/backends/spark-fabric-mtu.sh --unstage'
! ssh -t spark-2.example.ts.net 'cd ~/openbeast && sudo scripts/backends/spark-fabric-mtu.sh --unstage'
```

`--unstage` removes the drop-in and re-runs `netplan generate`. Like
`--stage`, it takes effect at the next reboot, so reboot both. If the fabric
does not come up after the reboot, and you cannot reach a Spark over the
fabric or the tailnet, the LAN still works: `enP7s7` was never touched. Use
`ssh -o HostName=<LAN IP> spark-N` (0. The pair at a glance). Failing that,
use the box's own console (keyboard and monitor). From there:

```bash
sudo rm /etc/netplan/99-zz-openbeast-fabric-mtu.yaml
sudo netplan generate && sudo reboot
```

**Offline.** None of this needs a network beyond the boxes themselves. The
script, netplan, `ibdev2netdev`, `ibv_devinfo` and `ping` are all local. The
verify pings travel the direct QSFP cable, and the A/B runs on loopback. On a
pair with no tailnet, run the same commands over LAN ssh or at the console.

**Tests.** `tests/test_spark_fabric_mtu.sh` (CI's spark shell job and
`tests/run_tests.sh`) runs every mode against fakes of `ibdev2netdev`,
`netplan`, `ip`, `ibv_devinfo` and `ping`, under a scratch
`SPARK_FABRIC_ROOT`. It covers the file's content and perms, that `apply` is
never called, refusing the default-route NIC, the rollbacks, unstage, status
and verify failures. On Ubuntu it also checks the merge with the real `netplan generate
--root-dir`. Test seams: `SPARK_FABRIC_ROOT` (a path prefix, also passed to
netplan as `--root-dir`), `SPARK_FABRIC_NETPLAN_DIR`, `SPARK_FABRIC_NM_DIR`,
`SPARK_FABRIC_NETWORKD_DIR`, and `IBDEV2NETDEV` / `NETPLAN` / `IP` /
`IBV_DEVINFO` / `PING` for the commands.

---

## C. Weights

The recipe and OpenBeast's own launchers read weights in two different places.
Getting this wrong is the most common way to serve unverified bytes, so here is
the model:

- **OpenBeast's copy** is `~/openbeast-models/<profile>`. `model-fetch.sh`
  writes it, verifies it against the Hub's own hashes for one commit, and
  **locks** it: `scripts/backends/models/<profile>.lock` records each file, its
  size and its sha256. The lock is committed.
- **The recipe's copy** is the HF-cache layout,
  `~/.cache/huggingface/hub/models--<org>--<name>/snapshots/<rev>/`. The
  recipe's `snapshot()` reads only that, and it checks `config.json` there on
  every rank.
- **Hard links make them the same bytes.** Then the lock vouches for what the
  recipe serves. A re-download, or an editor save that replaces a file by
  rename, breaks the link silently. Check `stat -c %h` (≥ 2) after anything
  touches the cache.

### C1. Fetch (online) or verify a local copy

Profile: `scripts/backends/models/glm53-flash-ablit-exl3-tensorfold.env`, with
its lock committed next to it.

```bash
cd ~/openbeast
# online, from the Hub: downloads only the pinned REVISION, verifies, renames into place
HF_TOKEN_FILE=~/.config/openbeast/hf-token scripts/backends/model-fetch.sh --profile glm53-flash-ablit-exl3-tensorfold

# a copy that is already on disk (a USB SSD, rsync from another box): re-hash against the committed lock
scripts/backends/model-fetch.sh --profile glm53-flash-ablit-exl3-tensorfold --verify
scripts/backends/model-fetch.sh --profile glm53-flash-ablit-exl3-tensorfold --locate   # what launchers call: fast check, prints the dir
```

Its guarantees:

- Only the profile's `REVISION` (a commit SHA) is ever requested.
- Every file is checked against the Hub's hash for that commit: LFS files by
  sha256, small files by git blob SHA-1.
- Nothing appears under the final name until every file has passed. Downloads
  stage in `MODELS_DIR/.NAME.partial`, and an interrupted run resumes.
- The lock is written on the first fetch and never rewritten. Every later
  fetch or verify must reproduce it exactly.
- Pickles, GGUF and `original/` copies are skipped unless `FETCH_INCLUDE` names
  them.

Exit codes:

- `--verify` and `--locate` exit **3** when there is no lock. Run them in a
  checkout that has the committed lock.

`--verify` (and recording a local lock) hashes 4 files at once
(`MODEL_FETCH_HASH_WORKERS`, `1` = serial). On a GB10 one thread hashes about
1.8 GB/s and four about 5.5 GB/s (measured on spark-2, 2026-11-16), so the
175.7 GB tree takes about half a minute instead of about a minute and a half.
The report is in the lock's order whatever the timing.
- For a local `SOURCE` with no lock, `--verify --trust-first-use` records a
  lock from the bytes on disk. That is "trust on first use": say so in the
  commit.

`--verify` used to fail with "unlocked file .cache/huggingface/…" on a copy
made with `hf download --local-dir`. This is fixed: hidden paths are skipped by
both lock and verify.

### C2. Hard-link into the HF-cache layout the recipe reads

On spark-1:

```bash
REV=57edefd2f5d9b371c8345883304d5af68b52fa24
C=~/.cache/huggingface/hub/models--Mia-AiLab--GLM-5.3-Flash-EXL3-4bpw-TensorFold-Ablit
mkdir -p "$C/refs" "$C/snapshots/$REV"
printf %s "$REV" > "$C/refs/main"
cp -al ~/openbeast-models/glm53-flash-ablit-exl3/. "$C/snapshots/$REV/"   # hard links, no copy
stat -c '%h %i %n' ~/openbeast-models/glm53-flash-ablit-exl3/config.json "$C/snapshots/$REV/config.json"  # same inode, links >= 2
```

### C3. Carry the weights to every worker

There are two ways, and both keep the hard links.

**By hand (what built our pair).** Send both trees in ONE rsync. `-H` only
links files within one transfer, and `--relative` with `/./` keeps the paths
under the remote home:

```bash
rsync -aH --partial --relative ~/./openbeast-models/glm53-flash-ablit-exl3 \
  ~/./.cache/huggingface/hub/models--Mia-AiLab--GLM-5.3-Flash-EXL3-4bpw-TensorFold-Ablit 10.100.216.2:
ssh 10.100.216.2 'cd ~/openbeast && scripts/backends/model-fetch.sh --profile glm53-flash-ablit-exl3-tensorfold --verify'
```

`--verify` on spark-2 needs the lock in spark-2's own checkout. If it is
missing, `--verify` fails rather than recording one. The verify vouches for the
snapshot only while the links hold, so re-run the `stat` line from C2 on each
Spark after anything rewrites the cache.

**With `spark-cluster.sh sync-weights`.** This is the general 1-8 node path. It
needs `scripts/backends/cluster.env` on the head (see
[D2](#d2-native-tensorfold-through-spark-nodesh--spark-clustersh)):

```bash
scripts/backends/spark-cluster.sh sync-weights --profile glm53-flash-ablit-exl3-tensorfold [--dry-run]
```

What it does:

- It refuses unless the head's lock pins every artifact (the model, plus the
  drafter if the profile names one).
- It checks that each worker's profile and lock hash-match the head's. A worker
  that has no lock gets the head's.
- It copies over the fabric, verifies on arrival, and confirms the worker's own
  launcher will find the copy.
- It copies each directory as `SYNC_STREAMS` (default 4, 1..16) parallel
  whole-file rsyncs, the files split by size. One ssh stream is
  cipher-bound on a GB10: measured spark-1 → spark-2 on 2026-11-16, one
  stream did 0.44-0.48 GB/s (about 6 min for the 175.7 GB tree) and four did
  1.73 GB/s together (about 1.6 min). Four leaves the 200 Gb link room for
  the RoCE all-gathers while the pair serves. The hand-made rsync above
  stays one stream on purpose: `-H` keeps hard links only within one
  transfer.

It syncs `~/openbeast-models/<profile>` (OpenBeast's layout). For the recipe,
still make the HF-cache hard links on each worker as in C2. On our pair the
hand-made rsync above did both at once. Untested on our pair, since the pair
has never run `sync-weights`, though spark-1 does have a `cluster.env`
(written 2026-11-15: `CLUSTER_NODES="local <user>@10.100.216.2"`,
`CLUSTER_NAME=spark-hydra`, `CLUSTER_REPO=~/openbeast`). Tested against stubs
in `tests/test_spark_cluster.sh`.

### C4. The drafter, DFlash2

`incoai/GLM-5.3-Flash-DFlash2 @ 6cc6c481eee930a5139619ed919f78726371adbc`
(**Apache-2.0**, the 2026-11-10 "Release under Apache 2.0" commit). Mia's v1.8
recipe reads it from the HF cache, in `hf download` layout, which no OpenBeast
lock covers. Two flat copies sit beside it, hard links to the same bytes:
`~/openbeast-models/glm53-dflash2-6cc6c481` (read by 1104; not locked) and
`~/openbeast-models/recipe-glm53-flash-exl3-native-tp2.drafter` (read by D2;
**locked**, see "D2's locked copy" below). For the cache: copy the whole repo dir; its relative symlinks into `blobs/` survive
`rsync -a`. Then check every blob against its own name. LFS blobs are named by
their sha256, small files by their git blob SHA-1:

```bash
D=.cache/huggingface/hub/models--incoai--GLM-5.3-Flash-DFlash2
rsync -a --partial --relative ~/./$D 10.100.216.2:     # or from a USB copy of the same dir
cd ~/$D/blobs && for b in *; do
  case ${#b} in
    64) [ "$(sha256sum < "$b" | cut -c1-64)" = "$b" ] || echo "BAD $b" ;;
    40) [ "$(git hash-object "$b")" = "$b" ] || echo "BAD $b" ;;
  esac
done; echo checked
readlink ~/$D/snapshots/6cc6c481eee930a5139619ed919f78726371adbc/model.safetensors
# -> ../../blobs/b038e1d9d1e7833fa3880c2c0135ba9b673013f03da1b29fb831931584759dac (2.34 GB)
```

**The re-pin from `bf582e4e` (CC BY-NC-ND) to `6cc6c481` (Apache-2.0),
2026-11-23.** The Hub tree API lists the same git blob ids at both revisions
for `config.json` (`083085aa…`), `.gitattributes`, `assets/dflash2-figure.png`
and `model.safetensors` (LFS `b038e1d9…`); only `README.md` differs (its licence
front matter: `d70cae7d…` → `512ace8d…`, 2,396 bytes). So a cache that holds
`bf582e4e` needs one 2.4 KB file, no weight download. On each Spark (the
README fetched once on a box with the internet, or carried on the drive; check
`git hash-object README.md` = `512ace8d969625bfa81f01acd5629a54718e9d1d`):

```bash
D=~/.cache/huggingface/hub/models--incoai--GLM-5.3-Flash-DFlash2; R=6cc6c481eee930a5139619ed919f78726371adbc
install -m 0644 README-6cc6c481.md $D/blobs/512ace8d969625bfa81f01acd5629a54718e9d1d
mkdir -p $D/snapshots/$R/assets && cd $D/snapshots/$R
ln -sfn ../../blobs/083085aaf95d59bad59c58f1160865683460254e config.json
ln -sfn ../../blobs/e404a01e1f3116ff0744366d088c8fc2ba4ab735 .gitattributes
ln -sfn ../../blobs/b038e1d9d1e7833fa3880c2c0135ba9b673013f03da1b29fb831931584759dac model.safetensors
ln -sfn ../../blobs/512ace8d969625bfa81f01acd5629a54718e9d1d README.md
ln -sfn ../../../blobs/6d8dcc9a9472bddb644c881fe83050b5343d09bf5ffb0912e5598e55fe671e99 assets/dflash2-figure.png
printf %s $R > $D/refs/main      # then the blob loop above
```

Mia's recipes still default to `bf582e4e` (`glm53/scripts/config.sh`,
`glm53-1104/scripts/config.sh`); our `local.sh` overrides it with
`DFLASH2_REVISION` ([D1](#d1-the-glm-recipe-the-alternative-deployment)). Both
snapshots stay in the cache (they share the blobs), so either revision serves
offline. The 1104 recipe and D2 read a flat copy instead:
`~/openbeast-models/glm53-dflash2-6cc6c481` (hard links to the same blobs plus
a `.revision` file), on both Sparks.

That proves the blobs are the bytes their names claim. That the snapshot is the
pinned revision rests on the names above (read off spark-1, 2026-11-15).

**D2's locked copy, offline.** The D2 recipe's profile
(`recipe-glm53-flash-exl3-native-tp2`) names the drafter, so `spark-node.sh`
starts only when `MODELS_DIR/recipe-glm53-flash-exl3-native-tp2.drafter`
matches the `drafter` entry of the committed lock (`README.md`, `config.json`,
`assets/dflash2-figure.png`, `model.safetensors`; sha256 and size each). A
plain `model-fetch.sh --profile …` would download it from the Hub, which
`OFFLINE=1` refuses. So build it from bytes already on the box (the HF cache
above, or a USB copy of the four files) and let `--verify` judge them; it
never downloads:

```bash
R=6cc6c481eee930a5139619ed919f78726371adbc
S=~/.cache/huggingface/hub/models--incoai--GLM-5.3-Flash-DFlash2/snapshots/$R   # or the USB copy's dir
M=~/openbeast-models                                    # this node's MODELS_DIR (spark.env)
D=$M/recipe-glm53-flash-exl3-native-tp2.drafter
mkdir -p "$D/assets"
# Hard links when $S is on the same filesystem (no extra space); -L follows the
# cache's snapshot symlinks to the blobs. From USB, drop -l (a plain copy).
cp -lL "$S/README.md" "$S/config.json" "$S/model.safetensors" "$D/"
cp -lL "$S/assets/dflash2-figure.png" "$D/assets/"
cd ~/openbeast && scripts/backends/model-fetch.sh --profile recipe-glm53-flash-exl3-native-tp2 --verify
# [drafter] OK …/recipe-glm53-flash-exl3-native-tp2.drafter — every file matches the lock
```

`--verify` also checks the model (the Ablit pack, by its `SOURCE`). It exits 3
when a piece is absent and 1 on a mismatch; a file in the folder that the lock
does not list is a mismatch too (hidden files such as `.gitattributes` are
skipped). On a worker, `spark-cluster.sh sync-weights --profile
recipe-glm53-flash-exl3-native-tp2` carries the head's verified copy over the
fabric instead and re-verifies it there ([C3](#c3-carry-the-weights-to-every-worker)).
On our pair both Sparks already hold it (built 2026-11-23 from the cache;
on spark-1 its four files hash-matched the lock, read-only, the same day).

---

## D. Inference

There are three ways to run the engine. **Mia's recipes serve the pair:**
DeepSeek's (the default; [DeepSeek deployment](#deepseek-deployment)) and
D1, GLM's (the alternative). D2 is OpenBeast's own general launcher, the challenger. D3 is the one-command
engine plane for single-host and pin management.

<a id="d1-the-mia-recipe-what-serves-today"></a>

<a id="d1-the-glm-recipe-rollback-deployment"></a>

<a id="d1-the-glm-recipe-the-default-deployment"></a>

### D1. The GLM recipe (the alternative deployment)

The recipe is MiaAI-Lab's GLM-5.3-Flash 2× DGX Spark recipe, v1.8, commit
`33b50fd`, cloned to `~/openbeast-recipes/glm53` on spark-1. Its `start.sh`
starts rank 1 on the worker over ssh, then rank 0 locally. It stays attached to
rank 0's log, and when either rank ends it stops the other. `start-tp3.sh` is
its experimental 3-Spark variant.

**`~/openbeast-recipes/glm53/scripts/local.sh` on spark-1 (2026-11-15, the
live values).** `scripts/config.sh` sources it, and
`scripts/local.sh.example` documents every knob.

```bash
# OpenBeast spark-hydra settings (written 2026-11-13). Sourced by scripts/config.sh.
WORKER=<user>@10.100.216.2        # spark-2 over the ConnectX-7 link (rank 1)
ABLIT=1                        # Mia's abliterated checkpoint @ 57edefd2 (staged locally, not re-downloaded)
DRAFTER=dflash2                # Max 2026-11-13: DFlash2 — 4 streams
DFLASH2_REVISION=6cc6c481eee930a5139619ed919f78726371adbc   # 2026-11-23: the Apache-2.0 release (same weights as the recipe's default bf582e4e, CC BY-NC-ND)
# v0.6.0 has no API key: listen on loopback only. Everything outside reaches it
# through spark-hydra's beast-gate (:8443, per-device keys). 8888 is SearXNG's.
HOST=127.0.0.1
PORT=8000
# The token lives in a 0600 file, never in this file or on argv.
[[ -r "$HOME/.config/openbeast/hf-token" ]] && HF_TOKEN="$(<"$HOME/.config/openbeast/hf-token")"
# 2026-11-15 (adversarial review, ops lens): keep memory headroom for the command
# center beside rank 0 on unified memory. A fixed pool instead of "whatever is free
# at start"; a bigger host reserve; a stalled rank exits so systemd restarts the pair.
KV_POOL_GIB=10
MEMORY_RESERVE_GIB=17.5
export TF_GLM_MULTI_WATCHDOG_EXIT=1
```

What the three memory lines do. These values are live: the running container's
environment shows `TF_GLM_CACHE_GIB=10`, `TENSORFOLD_MEMORY_RESERVE_GIB=17.5`
and `TF_GLM_MULTI_WATCHDOG_EXIT=1`.

- **`KV_POOL_GIB=10`** becomes `TF_GLM_CACHE_GIB`. It caps the KV pool at a
  fixed size instead of "whatever is free at start". Unified memory freezes
  rather than OOMs, so a pool that grows into the command center's share is a
  hang, not an error.
- **`MEMORY_RESERVE_GIB=17.5`** becomes `TENSORFOLD_MEMORY_RESERVE_GIB`. It is
  the host memory TensorFold leaves free at start, for the command center
  beside rank 0. The recipe's default is 14.5 plus extras.
- **`TF_GLM_MULTI_WATCHDOG_EXIT=1`**: a rank whose collective stalls past the
  watchdog (`TF_GLM_MULTI_WATCHDOG_S`, 300 s) exits instead of hanging.
  `start.sh` then stops the other rank, and systemd's `Restart=on-failure`
  restarts the pair.

Even with these values, spark-1 has only about **9.7-9.9 GiB** of MemAvailable
while serving with the full command center up (healthcheck, 2026-11-15).
[G4](#g4-memory-headroom-and-the-gb10-stack-cap) covers what that means.

**First run (online).** `scripts/prepare.sh` is the recipe's own staging
script. It pulls or builds the image, downloads weights and the drafter, and
copies to the worker. Read the recipe's README before running it. On our pair,
the weights were staged by OpenBeast ([C](#c-weights)) and only the image came
from the recipe.

**Install the unit (on spark-1):**

```bash
mkdir -p ~/.config/systemd/user
sed "s|@RECIPE@|$HOME/openbeast-recipes/glm53|" ~/openbeast/scripts/backends/spark-hydra-inference.service \
  > ~/.config/systemd/user/spark-hydra-inference.service
systemctl --user daemon-reload
systemctl --user enable --now spark-hydra-inference
journalctl --user -fu spark-hydra-inference      # loading takes 2-6 min
curl -s http://127.0.0.1:8000/health             # {"ok": true, "backend": "tensorfold", ... "streams": {... "max": 4}}
```

What the unit sets:

- `Environment=FOREGROUND=1 PREPARE=0`. With `PREPARE=0` the unit never reaches
  the Hub, ghcr or the worker's setup at boot. `HF_HUB_OFFLINE=1` is the
  recipe's own default.
- `TimeoutStartSec=infinity`, `Restart=on-failure`, `RestartSec=30`.

Before starting it, two things must be true:

- **Both Sparks are guarded** ([B3](#b3-firewall-spark-guard)).
- **The user manager sees the docker group** (reboot once, [B2](#b2-spark-root-setupsh-the-only-root-step-once-per-spark)).

**Changing a recipe setting:**

1. Back it up: `cp scripts/local.sh scripts/local.sh.bak-$(date +%Y%m%d%H%M)`.
2. Edit `~/openbeast-recipes/glm53/scripts/local.sh`.
3. Restart: `systemctl --user restart spark-hydra-inference`. Loading takes 2-6 min.

**While the unit is enabled, start and stop the pair only through
`systemctl --user`.** Never call the recipe's `start.sh` or `stop.sh` by hand,
and never `docker stop` a rank. systemd would see the exit and restart the pair
behind you (`Restart=on-failure`), or the unit would think the pair is up when
it is not.

### D2. Native TensorFold through `spark-node.sh` / `spark-cluster.sh`

**Recipes on D2.** `scripts/beast-recipe.sh` plans and applies a model on D2
end to end: it renders the profile and a `beast-recipe-<name>.service` user
unit around `spark-cluster.sh start`, and `beast-spark <name>` switches to it.
The first D2 serve on the pair was `recipes/glm53-flash-exl3-native-tp2`, on
2026-11-23 (below; [BEAST_RECIPE.md](BEAST_RECIPE.md)).

OpenBeast's own launcher. It is general (any profile, 1 to 8 ranks), keyed
(`--api-key-file`), and launches only verified local weights. On our pair it is
the **challenger**: native TensorFold 1.2.10 is installed on both Sparks
(`tensorfold --version`, checked 2026-11-22). **D2 served GLM-5.3-Flash on the
pair for the first time on 2026-11-23** (`beast-recipe adopt
glm53-flash-exl3-native-tp2 --run`, then `beast-spark glm53-flash-exl3-native-tp2`):
conformance PASS, 9/9 functional checks through the gate, 30.7 / 57.7 tok/s
at 1 / 4 streams as rendered (bf16 dense linears; 42-45 / 66-70 with
`TF_GLM_DENSE_BITS=4`, set by hand that day), against
the recipe's 48.4 / 78.4. Since #293 the recipe passes it: recipe key
`DENSE_BITS=4`, rendered as `TENSORFOLD_RANK_ENV`, which `spark-node.sh` sets
on every rank, with `CONTEXT=524288` and `MEMORY_RESERVE_GIB=11.5`. That
committed render has not been re-checked on the pair yet
([TODO](TODO.md), "hardware re-check of the committed D2 render"). It stays the challenger
([report](reports/GLM_SERVING_WINDOW-2026-11-23.md#step-4-the-first-native-d2-serve)).

**Install the engine** on every Spark. `install-native.sh` verifies three
things, all required: the `.sha256` names exactly this archive, its ed25519
signature checks against the vendored `release-key.pem`, and every unpacked file
matches `SHA256SUMS`.

```bash
scripts/backends/tensorfold/install-native.sh                     # the pinned default (1.3.4): download + verify + install
scripts/backends/tensorfold/install-native.sh --version 1.2.10    # a specific version (the Sparks' release; the default is 1.3.4)
tensorfold capabilities --json | head                             # NCCL must be found:true (root setup installs it)
```

**Per-node settings: `scripts/backends/spark.env`**, copied from
`spark.env.example` on **each** node and parsed, never sourced. The keys that
matter:

| Key | Meaning |
|---|---|
| `TENSORFOLD_ENGINE` | `native` (default) or `container` (the frozen 0.x engine, which pip-installs from GitHub/PyPI at every start: needs the internet every time). A real container run also needs its dependencies pinned: `TENSORFOLD_IMAGE_PREBUILT=true` (an image that already holds them, pinned by `TENSORFOLD_IMAGE_ID`; nothing installed at start, so it is also the offline route), `TENSORFOLD_PIP_LOCK=FILE` (hash-locked requirements), or the acknowledged `TENSORFOLD_ALLOW_UNPINNED_DEPS=true` |
| `TENSORFOLD_VERSION`, `TENSORFOLD_BIN` | the installed version: rank 0's `tensorfold --version`, the same on every Spark (both Sparks run `1.2.10`, read 2026-11-22; `1.3.4` is `install-native.sh`'s default since 2026-11-23). Empty in `spark.env.example` on purpose: a copied value would refuse the build a new Spark joins; `engine.sh install tensorfold` writes it. `~/.local/bin/tensorfold` |
| `TENSORFOLD_API_KEY_FILE` | 0600 key file; the native engine is keyed |
| `SPARK_IFACE`, `SPARK_IB_HCA` | this node's fabric netdev(s) and RoCE device(s); several rails comma-separated |
| `SPARK_HEAD_IP` | rank 0's fabric address. **The same on every node** (`check` enforces it) |
| `SPARK_NODE_IP` | this node's fabric address |
| `SPARK_SERVE_HOST`, `SPARK_SERVE_PORT` | rank 0's HTTP bind. Keep `127.0.0.1` when the command center is on the head; `SPARK_ALLOW_WILDCARD_BIND=false` refuses the wildcard in any spelling (`0.0.0.0`, `::`, `0`, `::0`, `[::0]` …). A server with no API key (the container engine, or `SPARK_NO_API_KEY=true`) binds loopback only unless `SPARK_ALLOW_KEYLESS_BIND=true` |
| `MODELS_DIR`, `HF_CACHE`, `HF_TOKEN_FILE` | where verified weights live |
| `VLLM_IMAGE`, `VLLM_IMAGE_DIGEST`, `VLLM_IMAGE_ID`, `TENSORFOLD_IMAGE*` | container engines. `*_IMAGE_ID` wins over a digest, which is what makes a `docker load`ed image work offline ([H4](#h4-container-images)) |
| `VLLM_MASTER_PORT`, `TENSORFOLD_MASTER_PORT` | rendezvous ports; spark-guard guards them (each +1) too. It reads them from this file only, never from the environment or another `--env` file, so move a port here and re-run `sudo spark-guard.sh`. With the guard installed, `spark-node.sh` refuses a master port its rules do not cover |

**One rank by hand** (start ranks N-1..1 FIRST, then rank 0):

```bash
scripts/backends/tensorfold/spark-node.sh --profile NAME --rank 1 --master 10.100.216.1 --print   # print the exact command, run nothing
scripts/backends/tensorfold/spark-node.sh --profile NAME --rank 1 --master 10.100.216.1           # on spark-2
scripts/backends/tensorfold/spark-node.sh --profile NAME --rank 0 --master 10.100.216.1           # then on spark-1
scripts/backends/tensorfold/spark-node.sh --profile NAME --rank 0 --stop                          # stop this rank (idempotent)
```

**The whole cluster from the head.** List the nodes in rank order in
`scripts/backends/cluster.env` (copy `cluster.env.example`), for example
`CLUSTER_NODES="local <user>@10.100.216.2"`, `CLUSTER_NAME=spark-hydra`,
`CLUSTER_REPO=~/openbeast`. A leading `~/` is sent as-is and expands on each
node. Then:

```bash
scripts/backends/spark-cluster.sh check                          # every node: aarch64 + GB10, docker, NCCL, same commit, same engine build + spark.env pins, fabric pairing, SPARK_HEAD_IP reach
scripts/backends/spark-cluster.sh sync-weights --profile NAME    # model + drafter over the fabric, verified vs the HEAD's lock
scripts/backends/spark-cluster.sh sync-image IMAGE               # docker save | load where it differs; prints the *_IMAGE_ID pin
scripts/backends/spark-cluster.sh save-image IMAGE FILE          # an image to a file, for a cluster with no registry
scripts/backends/spark-cluster.sh start --profile NAME [--engine tensorfold|vllm]
scripts/backends/spark-cluster.sh status                         # per rank: free memory, openbeast-* and spark-hydra-* user units, containers
scripts/backends/spark-cluster.sh stop [--engine tensorfold|vllm]   # every rank, rank 0 first; both engines by default
#   --cluster FILE   --dry-run (print every command, run nothing)
```

How start and stop behave:

- `start` first checks that every worker's
  `scripts/backends/models/<profile>.env` hash-matches the head's (sha256),
  and refuses before anything starts if one differs or is missing. Each rank
  reads the profile from its own checkout, including per-rank settings such
  as `TENSORFOLD_RANK_ENV` (`TF_GLM_DENSE_BITS`, since #293), so a worker on
  another commit would otherwise serve other numerics than rank 0. The fix is
  to put the nodes on one commit (`check` compares them), or copy the head's
  profile over.
- Then it launches ranks N-1..1 and then 0, each with its own
  `spark-node.sh --rank R`. If a later rank fails, it stops the ranks it
  started.
- `stop` stops rank 0 first, and walks every rank even if one is already down.

**Do not run D2 on the ports D1 is using** while the pair serves: both use
:8000 and the 29551 range.

**Which engine scales how far.** The live answer for one model and a Spark count is
`scripts/beast-recipe.sh plan <recipe> --sparks 1,2,3,4` ([BEAST_RECIPE.md](BEAST_RECIPE.md)), which reads
`scripts/backends/data/recipe-engines.json`. This table is that file's rank lists, copied on 2026-12-25
(its `_updated` stamp still says 2026-11-23, although entries were edited as late as 2026-12-24), and it can
trail the file:

| Engine id (`recipe-engines.json`) | Status there | Ranks per family | On our pair |
|---|---|---|---|
| `tf-dsv41-mia1214` (Mia's 1214 recipe, `tensorfold-dsv41` + patches) | available | `deepseek_v41` 2 | serves the default, DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw), at TP2 on v1.6.1 (`beast-spark dsd`; the entry's own version string still names v1.4.5's image) |
| `tf-fork-dsv41` (Mia's 1017 recipe, the Zig fork + patches) | installed | `deepseek_v41` 2 | serves the rollback, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (`beast-spark ds`) |
| `tf-mia-glm-0.6.0` (Mia's GLM recipe, TensorFold v0.6.0 + patches) | installed | `glm5_next` 2, 3 (`start-tp3.sh`, experimental) | serves GLM, the alternative (`beast-spark glm`) |
| `tf-native-1.2.10` | installed | `glm5_next` 2-8, `minimax_m3_vl` 2, `qwen4_exp` 1-2, `qwen3_5` / `qwen3_5_moe` / `nemotron_h` 1 | the D2 challenger: served GLM through D2 on 2026-11-23 |
| `tf-native-1.3.3`, `tf-native-1.3.4` | available | `glm5_next` 2-8, `deepseek_v41` 1, 2, 4, `minimax_m3_vl` 2, `qwen3_5` / `hy_v4_flash` 1 | not installed on the Sparks |
| `vllm-hy4` (vLLM `77766db` + the Hy4 files) | installed | `hy_v4_flash` 2 | Hy4-flash, on demand (`beast-spark hy4`) |
| `vllm-ngc` | not installed | the model's head count must divide by N (`--nnodes N`, TP = N) | none |
| `exllamav3` | not installed | 1 (its TP workers are local to one host) | none |

The native rows come from each binary's own messages and `capabilities --json`, kept as data.
`spark-node.sh` refuses a size those reject for the release it reads in `TENSORFOLD_VERSION`, and only
warns on another release. The Sparks run 1.2.10 (read 2026-11-22). Before you re-derive a native row,
run `tensorfold --version` and `tensorfold capabilities --json` on a Spark (VERIFY). The unwired Nemotron
placement refuses on every release. Container TensorFold 0.x (`@9cd52ab`, `data/tensorfold.json`: GLM 2,
most families 1-2, `qwen3_5_moe` 1) is not in the matrix; its launcher refuses an excluded size at that
commit and warns at any other.

Whether a model *fits* at N is a memory question. `model-inspect.sh` reports the
smallest N that holds the weights with KV room, judges ranks against the native
TensorFold engine, and lists the container engine's ranks separately.
Onboarding a new model: `DGX_SPARK_PLAN.md` §14 (`model-inspect.sh <repo@sha>
--write-profile NAME`, then `model-fetch.sh --profile NAME`, then
`conformance.sh`).

**Several smaller groups instead of one big one.** For example, 4 Sparks can run
as two independent pairs, each its own hydra node (`[nodes.pairA]`,
`[nodes.pairB]`, both in one route). That trades the long single-request context
of TP 4 for twice the concurrent capacity. beast-hydra has not run on hardware
yet, so until it is qualified a second pair is reached by its own tailnet name;
the day-one steps are [More Sparks: day one](#more-sparks-day-one).

### D3. The engine plane: `scripts/engine.sh`

`engine.sh` is one command to list, swap, install, update, pin and roll back the
engine ([ENGINES.md](ENGINES.md) has the full matrix):

```bash
scripts/engine.sh list                         # what this host can run; installed / pinned / active
scripts/engine.sh status                       # active engine: version, pin, endpoint readiness, model served
scripts/engine.sh update tensorfold            # latest release: download, verify, pin
scripts/engine.sh install tensorfold --version 1.2.10
scripts/engine.sh rollback tensorfold          # previous pin, offline when still on disk
scripts/engine.sh stage tensorfold --version 1.2.10 --platform linux-aarch64 ./carry   # connected box
scripts/engine.sh install tensorfold --from ./carry                                   # closed box
scripts/engine.sh history
scripts/engine.sh use <engine|default> --profile NAME --dry-run   # print the conf change + launch command
```

On a Spark:

- `install`, `update` and `rollback` also rewrite `scripts/backends/spark.env`
  (`TENSORFOLD_VERSION`, `VLLM_IMAGE` / `VLLM_IMAGE_DIGEST` / `VLLM_IMAGE_ID`), so `spark-node.sh`
  launches the pinned build. **Every rank must run the same build**: update
  each Spark, then restart all ranks.
- `engine.sh use` manages only a **single-host, TP 1** engine
  (`INFERENCE_MANAGED=true`). A multi-Spark job stays unmanaged: `start.sh`
  waits for it and never launches it, and you run it with D1 or D2. Record it
  in the conf with `--unmanaged`, which the head needs because rank 0 answers
  on its own loopback, and a loopback URL alone reads as managed:
  `scripts/engine.sh use tensorfold --unmanaged --url http://127.0.0.1:8000 --profile NAME`
  writes `INFERENCE_BACKEND`, `INFERENCE_URL`, `INFERENCE_MANAGED=false` and,
  from the profile, `INFERENCE_MODEL` / `INFERENCE_SLOTS` (offline: it reads
  only local files).
- `engine.sh` does not manage the recipe (D1). The recipe pins its own image tag.

`engine.sh` is on both live checkouts ([0](#what-runs-where)), but
no swap has run there yet; it is tested hermetically (`tests/test_engines.sh`):
VERIFY ON HARDWARE.

---

## E. The command center on spark-1

### E1. Bootstrap

```bash
cd ~/openbeast
cp openbeast.conf.example openbeast.conf 2>/dev/null || touch openbeast.conf
chmod 600 openbeast.conf
# write the keys in E2 first: INFERENCE_BACKEND=tensorfold makes bootstrap skip llama.cpp and the GGUF
./bootstrap.sh --preflight       # what it will do, and what it cannot reach
./bootstrap.sh --no-start        # install deps, compose images, frontends; do not start yet
```

`INFERENCE_MANAGED` is forced false for TensorFold, so `./bootstrap.sh` builds
no llama.cpp and downloads no GGUF (DGX_SPARK_PLAN §8 row 19). All three compose
images are multi-arch at their pinned index digests, so the same
`docker-compose.yml` pulls arm64 on a Spark. The Python lock installs as-is on
aarch64 / python 3.12.3 (43 packages, measured on spark-1).

### E2. `openbeast.conf`

These are the keys in use on spark-1 on 2026-11-15. Secret values are not shown.
**Changed since (read 2026-11-19):** `INFERENCE_MODEL` is
`DeepSeek-V4.1-Flash-1017`, because the switch helpers rewrite it (and
`LLAMA_API_KEY`, DeepSeek's bearer key) on every switch and touch no other
line. `INFERENCE_THINKING=on` and `AGENT_MAX_TOKENS=16384` were added on
2026-11-17 (E2a). `AGENT_PROFILE=deepseek-best` replaces
`AGENT_MAX_TOKENS=16384` and `BEAST_ASSIST=0` once applied (E2b); since a switch
leaves these lines alone, adjust them by hand after `beastglm` or `beastds`.

| Key | Value on spark-1 | Why |
|---|---|---|
| `INFERENCE_BACKEND` | `tensorfold` | the model is the recipe's TensorFold server |
| `INFERENCE_URL` | `http://127.0.0.1:8000` | same box, loopback. Spawned agents follow it (conf.sh exports `OPENBEAST_AGENT_INFERENCE_URL=$INFERENCE_URL/v1`) |
| `INFERENCE_MODEL` | `GLM-5.3-Flash-EXL3` | the served name; exported as `OPENBEAST_INFERENCE_MODEL`, which `agents/runner.py` sends |
| `INFERENCE_SLOTS` | `4` with the default, DeepSeek-V4.1-Flash-1214-DERISKED (its registry `SLOTS=4`), and with GLM; `8` with the 1017 rollback since 2026-11-23 | matches the serving recipe's streams ([Current state](#current-state-2026-12-25): the default 4; GLM 4; DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) `PARALLEL=8` since the [tuning session](reports/DEEPSEEK_TUNING-2026-11-23.md)); every `beast-spark` switch (glm, ds, hy4, a recipe, up's and boot-check's point-back) writes it with the model since the 2026-11-24 review (Hy4 4, a recipe its `SLOTS=`); beast-slot reports it. With `EDGE_MAX_INFLIGHT` unset it is also beast-gate's per-device cap, so one device (the Mac running parallel agents) may hold every stream: the per-device cap equals `INFERENCE_SLOTS` (4 with the default and with GLM, 8 with the 1017 rollback). Before the 2026-11-16 review the gate admitted 2 per device whatever the engine served; the audit showed `max_inflight` 429s with streams idle, each costing an agent turn ~7 s. Live since the 2026-11-16 restart: `/api/slot` reports `admission.per_device_inflight: 4` |
| `EDGE_GATE` | `true` | beast-gate (:8090) is the one inference door (:8443) |
| `EDGE_READ_TIMEOUT` | `3600` | seconds the gate waits for each byte from the model (default 600). A non-streaming completion sends nothing until it is done, so a long eval turn hit the gate's 504 at 600 s. Needed on any pair an eval harness targets ([F6](#f6-the-eval-harness-host-benchmarking-the-pair)) |
| `TS_HOSTNAME` | `spark-1` | the tailnet name `setup-tailscale.sh` joins as. A Spark has no default and the script refuses without it ([E6](#e6-publish-on-the-tailnet-setup-tailscalesh-as-tailscaleds-operator)) |
| `WEBUI_AUTH` | `true` | the WebUI login wall; required before :443 is published |
| `WEBUI_ADMIN_EMAIL`, `WEBUI_ADMIN_PASSWORD` | *(secret)* | the admin `configure-webui.sh` uses to apply tool-server config on restarts |
| `SEARXNG_SECRET` | *(secret)* | SearXNG's secret key |
| `EXTENSIONS` | `"dashboard"` | the dashboard serves beast-slot (`/api/slot`) |
| `BEAST_CHAT` | `true` | the operator console |
| `CHAT_OPERATORS` | `you@example.com` | tailnet logins that may read beast-chat |
| `CHAT_LOGIN_FROM` | `unix` | beast-chat honours the login header only on `.run/chat.sock`; `:8445` proxies to that socket (`setup-tailscale.sh --publish-chat`), so the host-network containers below cannot claim a login ([BEAST_CHAT.md](BEAST_CHAT.md)) |
| `BEAST_ARTIFACT` | `true` | the artifact gallery and `publish_artifact` |
| `ARTIFACT_OPERATORS`, `ARTIFACT_ADMINS` | `you@example.com` | who reads and administers artifacts |
| `ARTIFACT_LOGIN_FROM` | `unix` | since 2026-12-04: beast-artifact honours the login header only on `.run/artifact.sock`; `:8446` proxies to that socket, mounted with sudo ([E6](#e6-publish-on-the-tailnet-setup-tailscalesh-as-tailscaleds-operator), [G6](#g6-updating)) |
| `LANG_PACKS`, `LANG_PACK_CONTEXT` | `off` | language assistance OFF on the pair (below) |
| `BEAST_ASSIST`, `BEAST_ESCALATE` | `0` | ditto |
| `INFERENCE_THINKING` | `on` | thinking on by default for every client that does not choose: beast-gate, the WebUI filter, this host's agents. The v5 thinking arm (C, 51/71 scored vs B's 36/71 with thinking off; GLM's best row since 2026-12-07 is GLM-T2-H11, 59/71). Since 2026-11-17 ([E2a](#e2a-recommended-serving-configuration-from-v5)) |
| `AGENT_MAX_TOKENS` | `16384` | per-turn cap for this host's own agents: arm C's cap. `REASONING_BUDGET` is a llama.cpp flag ([E2a](#e2a-recommended-serving-configuration-from-v5)) |
| `GATE_DEFAULT_MAX_TOKENS` | unset: `AGENT_PROFILE=deepseek-best` gives `8192` (decided 2026-11-25, live on spark-1 since 2026-12-04) | beast-gate's `max_tokens` for a request that names no numeric cap, so TensorFold does not reserve 32,768 reply positions per request in the shared pool ([E7a](#e7a-beast-gates-default-max_tokens)) |

Not set, so the defaults apply:

- `ISLAND` = `auto`.
- `OFFLINE` = `false`.
- `MEM_RESERVE_GB` = `3`. This is the GiB the stack's cap leaves beside the
  model on unified memory ([G4](#g4-memory-headroom-and-the-gb10-stack-cap)).
- `MEM_LIMIT_PCT` = `75`.
- `EDGE_MAX_INFLIGHT` unset, so it follows `INFERENCE_SLOTS`: beast-gate
  admits 4 concurrent generations per device key (8 with DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) since 2026-11-23). The eval harness's agents
  all share one key; `run_eval` reads the cap from the gate (a `n=1024` chat
  request the gate refuses before forwarding anything) and clamps `--jobs`
  to it, so a `--jobs 4` profile from the Mac runs 4 workers. Before review
  1116 the default was 2: half the generations got 429, each burned an agent
  iteration, and failing units became unbanked `server_error`s. Set
  `EDGE_MAX_INFLIGHT` only to hold one device **below** the server's slots
  when other clients share the pair.
- `WEBUI_RANDOM_SEED` = `true`: `configure-webui.sh` installs the random seed
  filter ([G6](#g6-updating)).
- `WATCHDOG_AUTOINSTALL` and `LOGROTATE_AUTOINSTALL` = `true`.
- `BIND_HOST` = `127.0.0.1`.

**Language assistance is OFF on the pair** (Max, 2026-11-15). Packs, the pack
context, beast-assist and escalation were measured for the 27B and help it.
GLM-5.3-Flash needs far less help. `language_reference` stays available as a
tool the model can choose to call. Also not enabled on the pair: `AGENT_ROUTER`,
an intent classifier that exists because the 27B would not call `start_agent`
on its own, and `HYDRA` / `INSTINCT`, whose scorer is the rig's 27B.

### E2a. Recommended serving configuration (from v5)

**Thinking on, by default, for every client.** This is the configuration the
2026-11-16/17 v5 arms found best for GLM-5.3-Flash on this pair, and since
2026-11-17 it is how spark-1 serves:

| Arm (v5, 71 units, one seed) | What changed | Scored |
|---|---|---|
| L0 | baseline, thinking off | 26/71 |
| A | runner v2 | 31/71 |
| B | + wall-scaled turns | 36/71 |
| **C** | **+ thinking on** | **51/71 (54 raw)** |
| E | C + diagnostics, edit hints, verify-done, packs, env block, wall warnings | 50/71 |

C is the best of those arms (GLM's best row since 2026-12-07 is GLM-T2-H11, 59/71, T2 at the 8,192 cap on harness11, a client agent setup, not a serving change). E's additions were a wash and stay opt-in. Runner v2,
thinking-stall recovery (#194), the eval turn caps and the integrity seal
were already on main. The serving default adds one thing: thinking.
Evidence: [RESULTS.md](RESULTS.md), [HARNESS_NOTES.md](HARNESS_NOTES.md),
[MODEL_CAMPAIGN.md](MODEL_CAMPAIGN.md).

**Why a switch is needed at all.** Thinking is a per-request chat-template
switch, `chat_template_kwargs.enable_thinking`. The TensorFold server thinks
only when a request asks. A request that does not say gets thinking OFF. We
do not reconfigure the inference unit. The default lives in the OpenBeast
layer in front of it, keyed by one conf key.

**The knobs** (`openbeast.conf` on spark-1, both appended 2026-11-17):

| Key | spark-1 | Default elsewhere | What it does |
|---|---|---|---|
| `INFERENCE_THINKING` | `on` | unset: nothing injected anywhere | The host's thinking default for a chat request that names none. **beast-gate** (:8443, which serves opencode, the Mac client, phones and every keyed device) sets `chat_template_kwargs.enable_thinking`. The **WebUI "Thinking Default" filter** does the same for Open WebUI chats (WebUI talks to TensorFold on loopback, not through the gate). **This host's own agents** (`agents/runner.py`, `start_agent`) send it. The local `/gate/health` reports `thinking_default` |
| `AGENT_MAX_TOKENS` | `16384` for GLM; for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), unset and `AGENT_PROFILE=deepseek-best` gives 8192 ([E2b](#e2b-deepseek-best-configuration-v5-t2)) | unset: `REASONING_BUDGET` + 12288 (32768) | Per-turn output cap for this host's own agents. It matches arm C's measured cap: ended-on-their-own thinking turns were p50 ~0.4K, p90 ~2.3K, p99 ~12.4K tokens, so 16K leaves room. A turn capped mid-thought keeps its reasoning tail and is told to act (#194). The 32K fallback would double the cost of a runaway: about 14 vs 28 minutes per stalled turn at the ~19 tok/s a stream decodes under 4-way load. `REASONING_BUDGET` is a llama.cpp flag and means nothing to TensorFold, so this key is the cap here |

**What a request can still choose.** Anything explicit wins and is
forwarded untouched:

- `chat_template_kwargs.enable_thinking` (true or false), or `.thinking`;
- a top-level `enable_thinking`, `thinking`, `reasoning`,
  `reasoning_effort`, `reasoning_budget_tokens` or `thinking_budget`.

Only `/v1/chat/completions` is touched, never `/v1/completions` or
`/v1/embeddings`.

**Switching thinking off, for latency:**

- **Per request:** send `"chat_template_kwargs": {"enable_thinking": false}`.
  In opencode, set it in the model's `options` in `opencode.json`. In Open
  WebUI, use the chat's Controls → Custom Parameters, key
  `chat_template_kwargs`, value `{"enable_thinking": false}`. For a
  thinking-off model entry for everyone, put the same key in Admin → Models
  → GLM → Advanced Params; the filter steps aside for it.
- **Per agent:** `OPENBEAST_AGENT_THINKING=off`.
- **For the whole host:** `INFERENCE_THINKING=off` (or delete the line),
  then `systemctl --user restart openbeast`. That restarts the gate and
  re-runs `configure-webui.sh`; it never touches `spark-hydra-inference`.

**Eval runs are unaffected.** Every eval-mode request the runner sends
carries `X-OpenBeast-Gate-Defaults: off`. The gate forwards such a request
exactly as sent and strips the header. The runner also ignores
`INFERENCE_THINKING` in eval mode, so an eval run that names no thinking
mode still gets each server's own default. That is the condition every
baseline was measured under: off on TensorFold, on for llama.cpp's Qwen
templates. Thinking arms set `OPENBEAST_AGENT_THINKING=on` as before. This
moved the eval era only through the `runner.py` hash
([evals/CHANGELOG.md](../evals/CHANGELOG.md)).

**What it costs.** Measured on the pair, 2026-11-17: single stream through
:8443 from the Mac, streaming, three everyday prompts, each run with
thinking off and then on.

| | First token | First answer token | Total | Completion tokens |
|---|---|---|---|---|
| thinking off (median) | 0.21 s | 0.2 s | 1.9 s | 126 |
| thinking on (median) | 0.22 s | 5.0 s | 6.1 s | 395 |
| thinking on, range | 0.20-0.23 s | 1.9-38.7 s | 2.4-41.5 s | 171-3,026 |

The first streamed token arrives just as fast either way, because the
reasoning streams first. WebUI shows it live in a collapsed "Thought for N
seconds" block. What grows is the wait for the answer. A trivial question
thinks for about 2 s. A coding question ("longest palindromic substring")
thought for about 9K characters (3,026 tokens) and answered at 39 s instead
of 3 s. Decode stays about 75 tok/s single-stream.

On agentic work the cost is larger. Arm C averaged 29.0 min per unit
against arm B's 11.7, about 2.3x B's wall time per unit. 14 of C's first 18
passes still finished inside B's original wall. For interactive chat where
latency matters more than the last points of quality, turn thinking off
per request or per client as above.

**Deploy and check** (what was run on 2026-11-17):

```bash
# spark-1
cd ~/openbeast && git pull --ff-only
printf '%s\n' INFERENCE_THINKING=on AGENT_MAX_TOKENS=16384 >> openbeast.conf
systemctl --user restart openbeast     # never spark-hydra-inference
./scripts/configure-webui.sh           # (also run by the restart) installs the Thinking Default filter
curl -s -H "X-OpenBeast-Local: $(cat .run/edge-local.token)" http://127.0.0.1:8090/gate/health
#   ... "thinking_default":"on"
```

From a keyed client: a chat request with no thinking params returns
`reasoning_content`, and one with `enable_thinking: false` returns none.

### E2b. DeepSeek best configuration (v5 T2)

**Max's decision, 2026-11-19:** the v5 arm-T2 configuration is OpenBeast's
default and best setup for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on this pair.

**Status, 2026-11-19 ~14:50: live on spark-1** (out of `openbeast.conf` during the 2026-11-23 GLM window; restored 2026-11-23 ~19:01 PST after `beastds`, backup `openbeast.conf.bak-20261123-preds`, and live again). The "Apply on spark-1" steps
below were run in the gap after arm T_s1: `AGENT_MAX_TOKENS=16384` and
`BEAST_ASSIST=0` removed, `AGENT_PROFILE=deepseek-best` added (backup
`openbeast.conf.bak-20261119`), and only `openbeast` restarted. The model switch does not touch it: after
`beastglm`, remove the `AGENT_PROFILE` line and restore GLM's two lines
(E2a); after `beastds`, the reverse.

| Arm (v5-thinking-first, 71 units, one seed) | What changed | Scored |
|---|---|---|
| T | the best-first composite: thinking on, runner v2, wall-scaled turns, diagnostics + edit hint + verify-done, packs v3 + host pack, env block + wall warnings; 16384-token turn cap | 61/71 |
| **T2** | **T + an 8192-token per-turn cap + the act nudge** | **65/71** |

T2 against T: +4 (168_kv_e, 173, 183, 190), 0 regressions; the gaps between
turns fell from 470-610 s to 280-330 s. Board row DS-T2
(`evals/boards/v5/board.json`), eval era `036638ddd68698ce`.

**T2 stays the recommended config for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (2026-11-21).** No later arm has
beaten it: T_s1 61 (noise about ±1), T3 (4096 cap) 65 with a lower SCORE,
and the harness10 arms U 59, UP 62, UPA 59, U_8k 63 (the forced-act turn
at the same 8192 cap: no better than the act nudge), UP_8k 65 and UPA_8k 62.
**UP_8k (the planning lines at 8192) tied T2 on passes** (65/71, 2 units in
and 2 out) with a lower SCORE (91.4 against 94.9); a tie keeps T2, and a
lead needs 2 or more units. UPA_8k (the pack at 8192) lost 3 against UP_8k.
The series is complete, and this section stands
([MODEL_CAMPAIGN.md](MODEL_CAMPAIGN.md) §5b, §9;
[the final campaign report](reports/V5_DEEPSEEK_CAMPAIGN-2026-11-20.md)).

**One line in `openbeast.conf`:** `AGENT_PROFILE=deepseek-best`. It sets a
default for each key below; a key set on its own line (or in the env) wins
over the profile, so remove any older line that contradicts it.

| Key the profile sets | Daily agents (start_agent, beast-chat, agent.sh) |
|---|---|
| `INFERENCE_THINKING=on` | applies (host-wide: also beast-gate and Open WebUI, E2a) |
| `AGENT_MAX_TOKENS=8192` | applies, with the capped-think recovery |
| `AGENT_ACT_NUDGE=1` | applies: from the 2nd capped no-tool turn in a row, "your next reply must be a tool call" |
| `BEAST_ASSIST=1` | applies: push diagnostics after each write, with the checkers installed on spark-1 (gcc, python, zig 0.16.0 since 2026-12-04; no go or rust there). Read per tool call, so Open WebUI's tool calls get it too |
| `DIAG_EDIT_HINT=1` | applies with `BEAST_ASSIST` (same reach) |
| `AGENT_ENV_BLOCK=1` | applies: toolchain versions and workdir on the first turn |
| `LANG_PACK_VARIANT=v3` | applies only to zig tasks where zig 0.16 is installed and `LANG_PACK_CONTEXT`/`LANG_PACKS` allow a pack: **not on spark-1** (`LANG_PACKS` and `LANG_PACK_CONTEXT` are off; zig 0.16.0 is installed since 2026-12-04, but whether the command center's PATH has `~/.local/bin` is unchecked) |
| `AGENT_VERIFY_DONE=1` | **eval-only in effect**: it checks the task's expected files, which only run_eval names (`OPENBEAST_TASK_PATHS`). Exported, never fires |
| `AGENT_WALL_WARN=1` | **eval-only in effect**: it needs a wall budget (`--wall-s` / `OPENBEAST_AGENT_WALL_S`). A daily agent has none unless its caller passes `--wall-s` |

Not reproducible as a switch: T2's **host pack** (eval-only; it was probed on
the eval's Darwin tool host) and its **wall-scaled turns**
(`--turns-per-wall-s`, an eval knob: a daily agent has no wall, and
start_agent's `max_iter`, default 200, is its budget). Making verify-done or
the wall warning work outside an eval would mean editing `agents/tools.py` or
`agents/runner.py`, which are hashed into the eval era, so they stay as they
are.

**Unchanged:** the serving recipe (the Mia EXL3 pack, `CONTEXT=524288`,
`PARALLEL=4`, `THINKING=1`; nothing in `deepseek-v41-inference` changes; `PARALLEL` is 8 since the
2026-11-23 tuning session, which left the preset alone and the per-stream rate at 4 streams the same), and
**opencode**: it has no capped-think recovery, so the 8192 cap is not applied
to its `limit.output`, which stays 32768.

**Apply on spark-1** (in a gap between eval arms; never while an arm runs):

```bash
# spark-1
cd ~/openbeast && git pull --ff-only
cp openbeast.conf openbeast.conf.bak-$(date +%Y%m%d)
# an explicit line beats the profile: drop the two GLM-era lines that contradict it
sed -i -e '/^AGENT_MAX_TOKENS=16384$/d' -e '/^BEAST_ASSIST=0$/d' openbeast.conf
echo 'AGENT_PROFILE=deepseek-best' >> openbeast.conf
systemctl --user restart openbeast     # the command center only, never deepseek-v41-inference
# check what the stack will export:
OB_CONF_READONLY=1 bash -c 'REPO_DIR=~/openbeast; source scripts/lib/conf.sh; env' \
  | grep -E '^(BEAST_ASSIST|OPENBEAST_(INFERENCE_THINKING|AGENT_(MAX_TOKENS|ACT_NUDGE|VERIFY_DONE|ENV_BLOCK|WALL_WARN)|DIAG_EDIT_HINT|LANG_PACK_VARIANT))='
```

The tool server and beast-chat read these when they start, so the restart is
what applies them. A running agent keeps the settings it started with. To go
back: restore the backup and restart again. Eval runs are unaffected: every
campaign arm sets all of these switches itself, and a plain `run_eval.py`
started from a shell that sourced `conf.sh` records any it inherits in its
cache key (`ag-...`), so nothing changes a measured row silently.

### E3. Boot units

```bash
mkdir -p ~/.config/systemd/user
sed "s|@REPO@|$HOME/openbeast|" scripts/openbeast.service > ~/.config/systemd/user/openbeast.service
systemctl --user daemon-reload
systemctl --user enable --now openbeast
```

- `openbeast.service` is a oneshot with `RemainAfterExit`. It runs
  `start.sh -d`, which runs the stack inside its own memory-capped transient
  scope (`openbeast-stack`).
- The unit does not order against `spark-hydra-inference`. `start.sh` waits up
  to `OPENBEAST_LLAMA_LOAD_GRACE` for `INFERENCE_URL` and brings the rest of the
  stack up either way.
- `start.sh -d` installs and enables `openbeast-watchdog.timer`
  (`healthcheck.sh --restart` every 5 min) and `openbeast-logrotate.timer`
  (daily) when they are missing.

**Which inference unit starts at boot.** Exactly one does: the selection. Since 2026-12-20 that is the
default's recipe unit, `beast-recipe-dsv41-1214d` ([Current state](#current-state-2026-12-25)). It has no
`[Install]` section, so `systemctl --user is-enabled` cannot show it; `beast-spark dsd` selects it with a
link instead, and disables the other two inference units. Check the selection like this:

```bash
beaststatus                                        # selected: dsv41-1214d (recipe: DeepSeek-V4.1-Flash-1214-DERISKED, started at boot)
ls -l ~/.config/systemd/user/default.target.wants/ # a link beast-recipe-dsv41-1214d.service to the unit file
systemctl --user is-enabled deepseek-v41-inference spark-hydra-inference   # disabled, disabled
```

After `beastds` (the 1017 rollback) the link is gone and `deepseek-v41-inference` is `enabled`; after
`beastglm`, `spark-hydra-inference` is. What was enabled on spark-1 on 2026-11-18, with
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) selected (it was the default then;
`systemctl --user list-unit-files | grep -E 'openbeast|deepseek|spark|hydra'`):

```
deepseek-v41-inference.service enabled
openbeast.service              enabled
spark-hydra-inference.service  disabled
openbeast-watchdog.timer       enabled
openbeast-logrotate.timer      enabled
openbeast-stack.service        transient
```

Then reboot once. This is the docker-group gotcha from
[B2](#b2-spark-root-setupsh-the-only-root-step-once-per-spark). After the
reboot, everything comes back by itself:

```bash
beaststatus                                                                                  # the selected unit
systemctl --user status beast-recipe-dsv41-1214d openbeast --no-pager | grep -E 'Active|●'   # the default; else the unit beaststatus names
~/openbeast/scripts/healthcheck.sh        # expect "All 10 services healthy" once the model has loaded
```

### E4. The healthy state

```
Stack health check — 2026-11-15 13:03:38
  OK   TensorFold (tensorfold @ http://127.0.0.1:8000)
  OK   Tool server
  OK   Open WebUI
  OK   Open WebUI model connection (URL + key)
  OK   SearXNG
  OK   beast-gate
  OK   beast-chat console
  OK   beast-artifact
  OK   Dashboard (beast-slot)
  --   Network: online (watching: islands after 90s without a route); internet reachable at last probe
  OK   Tailscale (remote access)

  Unified memory: 9751 MiB available of 124607 MiB (the model's share is in the total)

All 10 services healthy.
```

### E5. WebUI auth and the admin account, before publishing

Do this **before** `setup-tailscale.sh` publishes :443. Publishing an auth-off
WebUI makes every tailnet device an admin, with `bash`.

1. Put `WEBUI_AUTH=true` in `openbeast.conf` and (re)start the stack:
   `systemctl --user restart openbeast`.
2. On the first auth-on start, Open WebUI's built-in `admin@localhost` default
   password (`admin`) is rotated to a random one, saved as
   `WEBUI_ADMIN_EMAIL` / `WEBUI_ADMIN_PASSWORD` in `openbeast.conf` (0600).
   `setup-tailscale.sh` also checks this.
3. Reach the WebUI over an ssh tunnel (it binds loopback):
   `ssh -L 3000:127.0.0.1:3000 spark-1.example.ts.net`, then open
   `http://localhost:3000`. Log in with the rotated credentials and create your
   own admin in Admin Panel → Users. New signups land as `pending`; "first
   signup becomes admin" applies only to a WebUI database that has never had a
   user.
4. If you make your own account the one `configure-webui.sh` uses, put it in
   `WEBUI_ADMIN_EMAIL` / `WEBUI_ADMIN_PASSWORD`. The rotated built-in password
   then moves to `WEBUI_DEFAULT_ADMIN_PASSWORD`.

On spark-1:

- The admin is `you@example.com`. Its initial password was left in
  `~/.config/openbeast/webui-max-password` (0600). Change it in Settings →
  Account, then delete that file (`shred -u`).
- The WebUI database is spark-1's own: accounts and chats from the beast rig do
  not carry over.

**The WebUI's model connection: URL *and* key.** Open WebUI stores its one
OpenAI connection in its own database (`webui.db`, config rows
`openai.api_base_urls` and `openai.api_keys`) the first time it boots, and
from then on it **ignores** the `OPENAI_API_BASE_URL` / `OPENAI_API_KEY` that
docker-compose passes. Compose seeds the key from `LLAMA_API_KEY`, or the
placeholder `not-needed` when the engine is unkeyed. So the key the WebUI
sends upstream is whatever was true at its first boot, unless something
rewrites it. `configure-webui.sh` (run by every start, so by every
`beast*` model switch) rewrites both rows to this host's
`OPENBEAST_MODEL_URL` and `LLAMA_API_KEY` (or `not-needed`). The key goes to
the container on stdin, never argv, and is never printed. Open WebUI 0.13.x
reads these rows from the database on each request, so no restart is needed.

Until 2026-11-25 only the URL was synced. spark-1's WebUI kept `not-needed`
from its first boot under GLM, DeepSeek-V4.1-Flash-1017 (Mia EXL3, 2.9 bpw) has served keyed since 2026-11-17,
and the engine answered every WebUI model fetch with 401. The result was
that you could log in but the model list was **empty**, for every account,
on every network. Every health check stayed green, because the WebUI itself
was up. The watchdog now checks this:

```bash
./scripts/configure-webui.sh --check-connection; echo $?   # 0 right, 1 stale (no models), 3 could not ask
./scripts/configure-webui.sh --sync-connection             # rewrite just the connection (no restart)
./scripts/healthcheck.sh | grep 'model connection'         # "OK   Open WebUI model connection (URL + key)"
```

`healthcheck.sh` prints `DOWN Open WebUI model connection` when the stored
URL or key is not this host's. Under `--restart` (the watchdog, every 5
minutes) it runs `--sync-connection` itself. **Offline:** all of this is
local (a `docker exec` into the running container plus the SQLite file), so
it needs no network and no image pull. To verify by hand without a browser,
sign in as the configured admin and list models; an empty list with the
engine up is this problem:

```bash
# on spark-1; prints model ids only, never the key
python3 - <<'EOF'
import json, os, re, urllib.request
c = {m[1]: m[2].strip().strip('"\'') for m in (re.match(r"\s*([A-Z_]+)=(.*)", l) for l in open(os.path.expanduser("~/openbeast/openbeast.conf"))) if m}
def call(path, body=None, tok=None):
    h = {"Content-Type": "application/json", **({"Authorization": "Bearer " + tok} if tok else {})}
    r = urllib.request.Request("http://127.0.0.1:3000" + path, json.dumps(body).encode() if body else None, h)
    return json.load(urllib.request.urlopen(r, timeout=30))
tok = call("/api/v1/auths/signin", {"email": c["WEBUI_ADMIN_EMAIL"], "password": c["WEBUI_ADMIN_PASSWORD"]})["token"]
print([m["id"] for m in call("/api/models", tok=tok)["data"]])
EOF
```

A model switch (`beastds`, `beastglm`, `beasthy4`) restarts the command
center, whose start runs `configure-webui.sh`. The key therefore follows
the engine: GLM unkeyed gets `not-needed`, and DeepSeek or Hy4 get the engine
key that `beast-spark` writes to `LLAMA_API_KEY`.

### E6. Publish on the tailnet (`setup-tailscale.sh`, as tailscaled's operator)

`spark-root-setup.sh` set `--operator=max`, so a plain TCP mount needs no
sudo on a Spark. A Unix socket mount does: tailscaled answers the operator
`must be root to serve a path or Unix socket`, and once the serve config
holds one socket mount (beast-chat's, or beast-artifact's with
`ARTIFACT_LOGIN_FROM=unix`) it refuses every serve change from the operator,
TCP ones too (seen on spark-1, tailscale 1.106.4, 2026-12-04). The script
then prints the one `sudo tailscale serve …` command to run.

```bash
cd ~/openbeast
grep -q '^TS_HOSTNAME=' openbeast.conf || echo 'TS_HOSTNAME=spark-1' >> openbeast.conf
./scripts/setup-tailscale.sh --publish-slot --publish-chat --publish-artifact --publish-searxng
./scripts/setup-tailscale.sh --status        # read-only: which surface sits on which port
```

`TS_HOSTNAME` (conf key, env overrides) names the box on the tailnet. On a Spark it
has no default: the script refuses to join until it is set, because two Sparks
both defaulting to `beast` would collide. It applies only to the first join; a
Spark already on the tailnet keeps its name, and the script prints a note (never
a rename) when the conf names it differently. Re-running it on a joined Spark is
therefore safe. The script refuses to
publish :443 unless the **running** WebUI enforces auth. It refuses :8443 unless
beast-gate (`EDGE_GATE=true`) or a shared `LLAMA_API_KEY` is in front. The
overrides `--i-accept-open-webui` and `--i-accept-open-inference` exist; do not
use them here. Undo one surface with `--unpublish-<name>`.

The published URLs (live 2026-11-15; the :8447 row added 2026-11-22):

| URL | What | Auth |
|---|---|---|
| `https://spark-1.example.ts.net` | Open WebUI | WebUI login (`WEBUI_AUTH=true`) |
| `https://spark-1.example.ts.net:8443/v1` | inference, **through beast-gate** | per-device key (`scripts/clients.sh`); 401 without one (checked from the Mac 2026-11-15) |
| `https://spark-1.example.ts.net:8444/api/slot` | beast-slot discovery | open, read-only |
| `https://spark-1.example.ts.net:8445` | beast-chat console | tailnet login to read, chat-scoped device key to act |
| `https://spark-1.example.ts.net:8446` | beast-artifact gallery | tailnet login (`ARTIFACT_OPERATORS`) |
| `https://spark-1.example.ts.net:8889` | SearXNG for thin clients | open to the tailnet |
| `https://spark-1.example.ts.net:8447` | [beast-watch](BEAST_WATCH.md) (page, `/api/status`, `/api/cluster`, `/api/power`) | telemetry readable by permitted devices. [Ask](BEAST_WATCH.md#ask-beast-watch) requires an operator login and a separate socket mount. See [BEAST_SLOT.md](BEAST_SLOT.md#the-status-dashboard-8447) |

The model itself still listens on `127.0.0.1:8000` only. `:8443` is the one
inference door, and it always goes through the gate. Public exposure (funnel)
is never offered.

**Not yet:** a stable `svc:spark-hydra` name. That is a Tailscale Service, which
has to be defined in the admin console (and spark-1 tagged) before
`tailscale serve --service=svc:spark-hydra` can advertise it. Until then the
pair is reached by spark-1's name.

### E7. Device keys for beast-gate

```bash
cd ~/openbeast
./scripts/clients.sh enroll macbook --label "Max's MacBook"     # prints the key ONCE; the registry keeps only its SHA-256
./scripts/clients.sh enroll phone --label "phone" --scope chat  # chat scope = may act in beast-chat
./scripts/clients.sh list
./scripts/clients.sh revoke <id>         # a lost device; hot-reloaded, no restart
./scripts/clients.sh rotate <id>         # new key for the same device
```

The registry is `.run/clients.json` (0600, gitignored).

**beast-den on the pair (built, not deployed).** beast-den's persistent
terminals ride beast-chat's `:8445` and use the same registry, with their
own scopes: `den-read` to watch, `den` to type (operator code execution: on
a Spark that is root on the box). Enroll by device class, which sets those
grants: `./scripts/clients.sh enroll <id> --class laptop|phone|server` (a
phone's `den` always expires, a server never holds it). On the Sparks it is
meant to run with `DEN_SPARK=true` (the spawn floor, the shedder, scopes and
drains, `scripts/den-spark.sh`) and `DEN_MAX_AGENT_TERMINALS=1`, spark-2
before spark-1, and only after the security bar in
[BEAST_DEN.md §17](BEAST_DEN.md#17-the-security-bar-before-a-spark). It is on
neither Spark today; turning it on is a beast-chat restart the owner has put
off. While an eval arm started on that Spark holds the lock, the den there
refuses agent terminals; an arm driven from the Mac against the gate holds
no lock on the Sparks
([BEAST_DEN.md §14](BEAST_DEN.md#14-evals-no-contamination)).

Carry each key to its device **without printing it into a shared log**: copy it
straight into a 0600 file on the device. On the Mac it is
`~/.config/openbeast/spark-hydra-gate.key`.

**Known issue:** plaintext copies of the `macbook` and `phone` keys are in
`~/.config/openbeast/gate-keys/` on spark-1 (0600). They defeat the registry's
hash-only design. They are readable by the owner's login, the uid the admin-tier `bash` /
`read_file` tools run as, so a prompt-injected admin chat could read a working
device key. Once each device holds its key, delete the copies:
`shred -u ~/.config/openbeast/gate-keys/*.key`. If one is lost, re-enroll to
recover it.

### E7a. beast-gate's default max_tokens

**Max's decision, 2026-11-25:** beast-gate gives every `/v1/chat/completions`
and `/v1/completions` request that names no reply cap `max_tokens: 8192`.
Status: live on spark-1 since 2026-12-04 (the gate's start line reads
`default max_tokens=8192`).

**Why.** TensorFold on this pair reserves each request's whole reply budget in
the shared 524,288-position KV pool at admission: prompt + `max_tokens` + 18.
A request with no `max_tokens` reserves the server's `--max-tokens`, 32,768.
Max's job sends 47-92K-token prompts with no cap, so four requests held
370-600K positions: concurrency stopped near 4 of the 8 slots (`PARALLEL=8`),
and the pool reclaimed every cached prefix before the next request sharing it
arrived. His replies average 1.1-1.4K tokens. At a ~60K prompt the default cut
each reservation from ~92.8K to ~68.2K positions, so about 7 fit where 5 did.
8192 is the best config's own per-turn cap on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (T2, `AGENT_MAX_TOKENS=8192`,
[E2b](#e2b-deepseek-best-configuration-v5-t2)). Evidence:
[DEEPSEEK_SERVING_OPT-2026-11-25](reports/DEEPSEEK_SERVING_OPT-2026-11-25.md).

**The rule** (`agents/edge.py`, `_apply_max_tokens_default`):

- A body with no numeric `max_tokens`, `max_completion_tokens` or llama.cpp's
  `n_predict` (`null`, a bool or a string counts as unset) gets `max_tokens`
  = the default. Streaming bodies too.
- A body that sets any of them to a number (`-1` and `0` included) is
  forwarded with it as sent: never clamped down, never raised.
- Only the two generation endpoints. `/v1/embeddings` is never touched.
- A request with `X-OpenBeast-Gate-Defaults: off` (every eval request the
  runner sends) gets no default, like the thinking default. Eval rows are
  unaffected.
- A body the gate cannot parse is refused (400) exactly as before; nothing is
  injected into it.
- The thinking default, the `id_slot` strip and `stream_options.include_usage`
  apply as before, in the same rewrite.

**Where the 8192 comes from.** The conf key `GATE_DEFAULT_MAX_TOKENS`
(env `OPENBEAST_GATE_DEFAULT_MAX_TOKENS`), with the usual precedence: env >
its own `openbeast.conf` line > `AGENT_PROFILE`. Only `deepseek-best` supplies
it (8192), and it does so as a serving default tied to the profile *name*,
not to the T2 switch table. `qwen4-best`, `inkling-best` and `qwen38-best` (the RTX 5090
rig) leave it unset, so the rig's gate injects nothing and behaves as before.
The rig serves one stream on llama.cpp or Basalt, whose context is per slot,
so there is no shared pool for a missing cap to crowd. Its agents already send
their own `AGENT_MAX_TOKENS`. `0` or unset turns injection off. spark-1 already has
`AGENT_PROFILE=deepseek-best` ([E2b](#e2b-deepseek-best-configuration-v5-t2)), so
the deploy needs no conf edit. During a GLM window, with the profile line removed,
the default is off. Add `GATE_DEFAULT_MAX_TOKENS=8192` there if GLM needs
it too: GLM's TensorFold reserves the same way.

**Per device.** A device's registry row can carry its own
`max_tokens_default`, which wins over the gate's. It is hot-reloaded and needs
no restart or key rotation:

```bash
cd ~/openbeast
./scripts/clients.sh max-tokens macbook 4096     # this device: 4096 when it names no cap
./scripts/clients.sh max-tokens eval-host 0      # never inject for this device
./scripts/clients.sh max-tokens macbook default  # back to GATE_DEFAULT_MAX_TOKENS
./scripts/clients.sh show macbook                # max_tokens_default: 4096
```

**Observing it.** The counter is
`openbeast_edge_max_tokens_defaulted_total{device=...}` in `/gate/metrics`. It
holds a count per device and nothing of the request. The local `/gate/health`
reports `max_tokens_default` (0 = off), and the gate's start line in
`.run/stack.log` reads `default max_tokens=8192`. The dashboard's Gate page
shows both in the "default max_tokens" tile.

**For clients.** `max_tokens` caps **one model call**, not a conversation
and not an agent's whole task. An agent that works in many calls (read a
file, think, edit, run a test) gets the full cap again on each one, so long
multi-step reasoning is not limited by it; what is limited is how much the
model can think and write before it must stop and hand back one reply. With
thinking on (the default here), the reasoning counts against the cap too. A
reply that hits it ends with `finish_reason: "length"`. That is the signal
the reply was cut, not that it was finished. Continue a long output with a
follow-up request: send the conversation back with the partial reply as the
last assistant message, or ask it to continue. The OpenBeast runner already
does this: a turn capped mid-thought keeps its reasoning tail and is told to
act.

**Who actually gets the 8192.** Only a request that names no cap:

| Client | What it sends | Cap in effect |
|---|---|---|
| opencode through `openbeast-client` | `max_completion_tokens` = the rig's output limit, on every call (measured: opencode 2.3.2 against a local capture server, 2026-12-04) | 32,768 by default; the gate's default never applies |
| the OpenBeast runner on spark-1 | `AGENT_MAX_TOKENS` | 8192 with `deepseek-best` |
| a script or job that sends no cap | nothing | 8192, from the gate |
| any request with `X-OpenBeast-Gate-Defaults: off` | whatever it sends | the engine's 32,768 when it sends none |

TensorFold honours `max_tokens` and `max_completion_tokens` alike (both cut a
reply at 12 tokens when asked, 2026-12-04).

**Changing any of these, live:** [LIMITS.md](LIMITS.md) is the one-page guide
(`scripts/limits.sh reply 32k` on the rig, no restart).

**Raising or lowering it from the client.** No change on the rig is needed:

```bash
openbeast-client limits                    # per rig: window, the cap opencode sends, what a capless request gets
openbeast-client output-limit 16k          # the active rig; or: output-limit 65536 spark-hydra
openbeast-client output-limit default      # back to 32,768
```

`output-limit` rewrites opencode's catalog; restart opencode to pick it up. A
script of your own sends `max_tokens` (or `max_completion_tokens`) in the
request, and the gate never changes a cap that is sent. A bigger cap is not
free on the pair: TensorFold reserves prompt + cap in the shared pool at
admission, so every request with a 32,768 cap holds 24,576 more positions
than one with 8192, whether or not the reply uses them. Lower opencode's cap
when many agents run at once; raise it for one long reply. To change what a
capless request gets for one device, on the rig:
`clients.sh max-tokens <id> N` (`0` = never inject).

**No client dashboard.** A client needs to see three numbers, and `limits`
prints them. Load, slots and the gate's counters are already on the rig's
dashboard, published on the tailnet at `:8447`, which every client can open.
`limits` reads the gate's default from beast-slot
(`admission.max_tokens_default`); a rig started before that field existed
shows "the gate adds none, or the rig predates the field" until its command
center restarts.

---

### E7b. beast-gate's DSML repair

**What goes wrong.** DeepSeek V4.1 writes a tool call as DSML markup,
which TensorFold's parser turns into OpenAI `tool_calls`, but only for a
tool the request offered: a call to any other name is kept as reply text
by design (MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks #67, #296),
printed with a space after each marker (`<｜DSML｜ calls>`,
`<｜DSML｜ invoke name="bash">`). Deep into a long session the model drifts
to tool names it knows from the system prompt rather than the client's
own: on 2026-12-20, at about 175K tokens in an OpenCode session on
DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw), it called `bash`,
which OpenCode 2.3 does not offer (it offers `shell` and the MCP tool
`openbeast-tools_bash`). November sessions on DeepSeek-V4.1-Flash-1017
(Mia EXL3 EAQ v1.1-v2, 2.9 bpw) show the same at 331K-428K tokens
(`write` in plan mode, `openbeast-tools_edit_file`). The client sees no
tool call, runs nothing and ends the turn, and the leaked text in the
history tends to be copied on the next turn.

**What the gate does** (`agents/dsml_heal.py`, on by default since
2026-12-20, Max). For a `/v1/chat/completions` request that offers tools
(and not `tool_choice: none`), the gate reads the reply as it streams. Text
before a DSML marker is relayed at once; from the marker on, the reply is
held until the choice finishes. If the held block parses completely (every
invoke and parameter closed, nothing but whitespace and the
opener/closer around them) and every invoke names a tool the request
offered, or maps to exactly one offered tool whose schema its arguments
fit (`<prefix>_<name>`, an MCP server's prefix, first: `bash` to
`openbeast-tools_bash`; else a known synonym: `bash`/`shell`,
`read_file`/`read`, `write_file`/`write`, `edit_file`/`edit`), it goes out
as a `tool_calls` delta (ids `call_dsml_…`) with
`finish_reason: "tool_calls"`; otherwise the same text goes out unchanged.
Parameter values follow the engine's rule (patch 0100): `string="true"` is
the text as written, otherwise JSON when it parses to a finite value. A
non-streamed reply is held whole (up to 16 MiB) and repaired the same way.
A reply without the marker is relayed byte for byte, and reasoning is
never touched. A call cut by the output cap (`finish_reason: "length"`) is
not a call and stays text, and so is a call to a tool the client withheld
on purpose (`write` in OpenCode's plan mode has no offered match).

**Evals are exempt.** A request with `X-OpenBeast-Gate-Defaults: off`
(what `agents/runner.py` sends on every eval request) is never repaired, so
a measured row sees the engine as it is.

**Turn it off or on:** `GATE_DSML_HEAL=off` (or `on`) in `openbeast.conf`,
or `OPENBEAST_GATE_DSML_HEAL` in the gate's environment, then
`systemctl --user restart openbeast` on spark-1. Repairs are counted per
device in `/gate/metrics` (`openbeast_edge_dsml_healed_total`), and each
one is logged (`dsml repaired N tool call(s)`, no content). A session that
already holds leaked text keeps copying it until compacted or restarted
(`/compact` in OpenCode); the repair stops new leaks reaching the client.

### E7c. beast-gate inlines `$ref` in tool schemas

TensorFold forces a tool call (`tool_choice: "required"` or a named
function) by compiling the tool's JSON schema into a grammar, and that
compiler does not follow `$ref` into `$defs`. On 2026-12-20 every planning
request from NVIDIA NOCA ([BEAST_NOCA.md](BEAST_NOCA.md)) came back HTTP 400:
`the grammar cannot be enforced: Cannot find field $defs in
#/$defs/PlanStep`. Pydantic writes nested models that way, so any
Pydantic-based agent meets it.

The gate (`agents/schema_inline.py`; on per serve, see "Which serves get
it" below) replaces each local ref with the definition it names before forwarding. The
schema means the same. The same request then returned a valid `propose_plan`
call from DeepSeek-V4.1-Flash-1214-DERISKED. Recursive, dangling or non-local
refs and very large results are forwarded as sent; eval requests are never
touched.

The same step drops any string `pattern` that is not anchored at both ends
(`^…$`). TensorFold matches a pattern against the whole value where JSON
Schema searches inside it, so NOCA's `"\\S"` ("has a non-space character")
allowed exactly one character and every free-text field of a forced call
came back one letter long (`"conclusion": "S"`, 2026-12-20). A wrapped
`[\\s\\S]*(?:P)[\\s\\S]*` fixed the length but stopped newlines, so the
pattern is removed instead: the grammar gets looser and the client still
validates the result. Anchored patterns stay (the engine reads them right).

Third, it moves each object's required properties to the front. The
grammar emits properties in schema order: NOCA's plan step lists the
optional `description` before the required `id`, the model writes `id`
first, and `description` could then never follow, so every plan failed
NOCA's validation. Property order has no meaning in JSON Schema. Counted
per device as `openbeast_edge_schemas_inlined_total`.

**Which serves get it (Max, 2026-12-23).** The pass is off by default and on
only for a serve that declares it needs it. Mia's 1214 recipe v1.6.1 (patch
`0123`, Mia issues #303-305) fixes `$ref` and the unanchored pattern in the
engine, so a serve on it needs no pass; every older engine does. v1.6.1 does
**not** fix every forced call. A top-level string with `minLength` and no
`pattern` still escapes the forced DSML call, so the check's `order` case (an
optional property before the required one, with such a string) fails 6 of 6
on the engine, with or without the pass. That is a TensorFold bug, filed as
Mia issue #332 (2026-12-24); with `minLength` removed the same schema passes,
so the required-first fix itself works. With the pass ON, v1.6.1 does worse:
2 of 4 cases. The pass drops the unanchored `"\S"` and leaves a bare
`minLength`, so `pattern` fails too. That is why the default declares 0
([Current state](#current-state-2026-12-25)).

- The declaration is `.run/gate-serve.json` in `~/openbeast` (`schema_compat`
  true or false, the serve's name). The gate re-reads it on every request, the
  way it reads `.run/gate-limits.json`: no restart.
- beast-spark writes it at every switch (beside `INFERENCE_SLOTS`, on the
  already-serving path too) and in `boot-check`. 1017, GLM and Hy4 declare on
  (`DS_GATE_SCHEMA_COMPAT`, `GLM_GATE_SCHEMA_COMPAT`, `HY4_GATE_SCHEMA_COMPAT`
  =0 in `beast-spark.env` turn one off). A recipe declares what its registry
  entry (`~/.config/openbeast/recipes.d/<name>.env`) says in
  `GATE_SCHEMA_COMPAT=0|1`. `beast-recipe adopt` writes that line from the
  recipe's `GATE_SCHEMA_COMPAT`, else from its engine entry's
  `gate_schema_compat` in `recipe-engines.json`, else 0. An entry with no line
  counts as on. `dsv41-1214d`'s entry is hand-written; its line
  `GATE_SCHEMA_COMPAT=0` was added on 2026-12-24, with its comment on the line
  above (a comment after the value once read as on).
- The DERISKED serve on v1.6.1 declares 0 since 2026-12-24, in its recipe file
  ([`recipe.env`](../recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2/recipe.env),
  the `GATE_SCHEMA_COMPAT` line, with the check result) and in spark-1's
  registry entry. The check gave 18 of 24 through the gate with the pass off
  (`ref`, `pattern`, `noca` 6 of 6 each; `order` 0 of 6, the bug above). Every
  other recipe and engine entry in the repo says 1, including the engine entry
  `tf-dsv41-mia1214`, which also covers the stock clone at v1.4.5. A recipe
  rollback of the default to v1.5.2 needs 1 again
  ([Recipe rollback](#recipe-rollback-v161-to-v152)).
- `GATE_SCHEMA_INLINE=on|off` in `openbeast.conf` forces the pass either way
  over any declaration (restart the gate after a change). `scripts/limits.sh
  schema` shows the declaration and `schema on|off|clear` changes it by hand
  until the next switch. `/gate/health` (local token) reports
  `"schema_inline": {"on": ..., "source": "env" | "serve" | "default"}`.
- Eval requests are never touched, whatever the declaration.
- The check, on spark-1 against the engine itself (loopback, no gate):
  `~/openbeast/scripts/check-forced-schemas.py --repeat 3 --named`. It sends
  four forced calls (a `$ref` schema, an unanchored pattern, an optional
  property before the required one, and NOCA's plan shape with all three),
  each as `tool_choice: "required"` and as a named function, and checks each
  answer against the schema and for its bug's symptom (a one-letter value, a
  property that never came). Offline: it needs only the engine. Exit 0 = all
  passed.

## F. The Mac client

For [Oh My Pi](OMP.md), install once with `openbeast-client omp install`.
Run `openbeast-client omp doctor --rig spark-hydra` to inspect the served
model and free streams. Launch `openbeast-client omp --rig spark-hydra`
from your project. This selects the Sparks for one session and leaves
OpenCode’s active rig unchanged.

**From the Mac: quick reference.** Every command here runs on the Mac.

```bash
openbeast-client status                      # green = env, venv, tailnet, the active rig's :8443 + key, /api/slot, search, opencode
openbeast-client rigs                        # all rigs, * = active, state from each rig's :8444/api/slot
openbeast-client use spark-hydra             # point opencode, the tools and web_search at the pair
openbeast-client use beast                   # ... or at the 5090 rig (refused, nothing changed, while it is down)
openbeast-client rig add beast --api-key-stdin < ~/.config/openbeast/beast-gate.key   # beast's device key, once
cd <any project> && opencode                 # model picker: openbeast-rig/… (active) or openbeast-<rig>/…
opencode run -m openbeast-spark-hydra/<served id> "…"   # one-shot, a chosen rig; <served id> as /api/slot reports it
openbeast-client agent "task"                # the OpenBeast CLI agent, tools here, thinking on the active rig
scripts/client-e2e.sh                        # the end-to-end check (F2), PASS/FAIL per line
openbeast-client refresh-config              # also re-copies the soul into opencode's instructions (F3)
brew upgrade opencode && opencode service restart   # opencode >= 2.2.0 loads `instructions`; 2.0.25 ignores them
curl -s https://spark-1.example.ts.net:8444/api/slot | python3 -m json.tool   # raw discovery, no key
```

### F1. ssh from the Mac

NVIDIA Sync writes `Host spark-1` / `Host spark-2` blocks (in
`~/Library/Application Support/NVIDIA/Sync/config/ssh_config`, pulled in by
an `Include` at the top of `~/.ssh/config`) that point the short names at
`spark-aaaa.local` / `spark-bbbb.local`. Those are **mDNS names and resolve
only on the home LAN**. Away from home, `ssh spark-1` fails with "Could not
resolve hostname", even though the tailnet is up. That was half of the
2026-11-24 "can't reach anything away from home" report
([REMOTE_ACCESS-2026-11-25](reports/REMOTE_ACCESS-2026-11-25.md)).

The fix (on Max's Mac since 2026-11-25): point the short names at the
tailnet names **before** the `Include`. ssh keeps the first value it reads
for each option, so `HostName` comes from these blocks, and `User`, `Port`
and `IdentityFile` still come from Sync's blocks. `HostKeyAlias` pins the
host keys already known under the `.local` names:

```
Host spark-1
  HostName spark-1.example.ts.net
  HostKeyAlias spark-aaaa.local
Host spark-2
  HostName spark-2.example.ts.net
  HostKeyAlias spark-bbbb.local

# Back to global scope: an Include inside a Host block applies only to that host.
Host *
Include "/Users/<you>/Library/Application Support/NVIDIA/Sync/config/ssh_config"

Host spark-1.example.ts.net
  HostKeyAlias spark-aaaa.local
  User max
  IdentityFile <the NVIDIA Sync key>
Host spark-2.example.ts.net
  HostKeyAlias spark-bbbb.local
  User max
  IdentityFile <the NVIDIA Sync key>
```

**The `Host *` line matters.** An `Include` is scoped by the `Host` block it
sits in. Placed straight after `Host spark-2 …`, Sync's file applied only to
spark-2, and `ssh spark-1` lost its user and key ("Permission denied
(publickey)"). This happened once while the fix was being written.

Check it with `ssh -G spark-1 | grep -E '^(hostname|user|hostkeyalias) '`
(expect the tailnet name, the owner's login, `spark-aaaa.local`), then
`ssh spark-1 'echo ${SSH_CONNECTION%% *}'`. That should print the Mac's
`100.x` tailnet address on every network. At home, Tailscale uses the direct
LAN path (`tailscale status` shows `direct 192.0.2.x`), so nothing gets
slower. If Tailscale is off at home, use `ssh spark-aaaa.local`. `ssh beast`
already used `beast.example.ts.net`. NVIDIA Sync's own app connections
and port forwards still use its `.local` names; see the report for that
phone- and app-side step.

**Without `HostKeyAlias`**, the first tailnet login asks you to trust a "new"
host whose key is in fact already known under the `.local` name.

**Quote remote commands.** `ssh spark-1 cat ~/.config/openbeast/x` expands `~`
on the **Mac** (`/Users/…`) before ssh sends it. Write
`ssh spark-1 'cat ~/.config/openbeast/x'`. The same goes for `$HOME`, globs and
`&&` chains.

### F2. Client mode: one or several rigs

The Mac talks to **two rigs**: `spark-hydra` (this pair, through spark-1's
gate) and `beast` (the RTX 5090 llama.cpp rig). Client mode installs once;
after that, rigs are added, listed and switched with `openbeast-client`.

**Install** (once, from a checkout on the Mac):

```bash
cd ~/Documents/projects/openbeast          # a checkout on the Mac
./scripts/setup-client.sh --host spark-1.example.ts.net --name spark-hydra \
  --api-key-stdin < ~/.config/openbeast/spark-hydra-gate.key
openbeast-client status                     # green; "active rig: spark-hydra"
```

`--name` is optional: without it the rig is named after the key file that
holds the same key (`spark-hydra-gate.key` → `spark-hydra`), else after the
host's first label. The installer also registers your own tailnet peer named
`beast` (same tailnet, same owner; never another user's), keyless.

**Add a rig's key, list, switch:**

```bash
openbeast-client rig add beast --api-key-stdin < ~/.config/openbeast/beast-gate.key   # key → 0600 file
openbeast-client rig add beast --key-file ~/.config/openbeast/beast-gate.key          # or reference a file in place
openbeast-client rig add lab --host lab.example.ts.net --api-key-stdin < lab.key   # a new rig
openbeast-client rigs                       # every rig: state from its :8444/api/slot, model, slots, key
openbeast-client use beast                  # switch: env + opencode.json, atomically; catalog refreshed
openbeast-client use spark-hydra            # and back
openbeast-client use beast --force          # switch even though beast is down / rejects the key
openbeast-client rig remove lab             # the key file is kept
openbeast-client rig detect                 # register the tailnet's 'beast' if it appeared later
openbeast-client refresh-config             # re-probe every rig, rewrite the catalog
```

`openbeast-client rigs` on the Mac, 2026-11-17 (beast offline, no key yet):

```
    RIG            HOST                           STATE        MODEL                    SLOTS  KEY
    beast          beast.example.ts.net        offline      ?                        -      NONE
  * spark-hydra    spark-1.example.ts.net      healthy      GLM-5.3-Flash-EXL3       0/4    ~/.config/openbeast/spark-hydra-gate.key
```

**What a switch does.** `use <rig>` probes every rig in parallel (`/api/slot`,
public; `/v1/models` with that rig's key). If the target answers nothing, is
down, or rejects the key, it prints why, says `active rig unchanged`, changes
**nothing**, and exits 1. `--force` switches anyway. Otherwise it rewrites,
each by an atomic rename at 0600:

- `~/.openbeast-client.env`: `OPENBEAST_RIG`, the inference, slot and search
  URLs, the key. Lines it does not own (`OPENBEAST_SEARXNG_SECRET`, your own)
  are kept.
- `~/.config/opencode/opencode.json`: the providers, the `openbeast-tools`
  environment, the default model and the soul's `instructions` entries (F3).
  The previous file is kept as `opencode.json.openbeast-prev`.
- `~/.config/openbeast/rigs.json`: the registry, `active` set.

**The registry**, `~/.config/openbeast/rigs.json` (0600, `scripts/lib/client_rigs.py`):
per rig the host, the URLs, the **path** of its 0600 key file (never the
key), the default model (follows what the rig serves, unless pinned with
`rig add <rig> --model <id>`), an optional `output_limit`, and the last
`/api/slot` answer, so an offline rig keeps its catalog. Keys never go on
argv and are never printed. A single-rig install made before this (an env
file, no registry) is migrated on the first `openbeast-client` command.

**Which rig does what.** The **active** rig gets the tool arsenal's own
traffic: `web_search` (its `:8889`) and sub-agents (`start_agent`). In
opencode, any registered rig's model can be picked per session (F3). Tools
always run on the Mac.

What you get, whichever rig is active:

- OpenCode on the Mac, with the full tool arsenal running **locally**: a stdio
  MCP subprocess (`agents/mcp_server.py`) in `~/.openbeast-client/venv`.
  `bash`, `edit_file` and the rest act on the Mac's files.
- Inference from the rig's `:8443/v1` (on the pair: through the gate).
- `web_search` through the rig's `:8889`. The alternatives are
  `--local-search` or `--no-search` (setup), or `rig add <rig> --search local|none`.

File contents the agent reads are sent to the rig as model context. The
promise is "nothing leaves the tailnet", not "nothing leaves the Mac".

**Testing from the Mac.** `scripts/client-e2e.sh` checks the whole path
against the real active rig with a few short requests, one PASS/FAIL line
each, exit status = failures:

```bash
scripts/client-e2e.sh                        # reads the model and slots from the rig's /api/slot
scripts/client-e2e.sh --expect-model DeepSeek-V4.1-Flash-1214-DERISKED --expect-slots 4   # optional: also fail if the rig serves something else
scripts/client-e2e.sh --skip d               # without the switching test
scripts/client-e2e.sh --keep                 # keep the temp project + opencode logs
```

| | checks |
|---|---|
| (a) | `openbeast-client status` green, names the active rig, the model and the slot count |
| (f) | opencode accepts the config: `opencode models` lists `openbeast-rig/<model>` and `openbeast-<rig>/<model>`; opencode's own parse of the row has `limit.context` = `/api/slot` `model.ctx` |
| (b) | `opencode run` in a fresh temp dir: the agent writes a python file with `openbeast-tools_write_file` and runs it with `openbeast-tools_bash`; the file must exist **on the Mac** and print the expected line (tools local, inference on the rig) |
| (c) | `web_search` through the rig's SearXNG (the MCP tool, called directly) |
| (d) | `use <other rig>`: refused with nothing changed when it is offline, `--force` switches and `status` fails gracefully, `use <rig>` comes back green (a real round trip when the other rig is up). opencode.json is backed up first (`opencode.json.bak-e2e-<time>`, 0600) and a trap restores the rig |
| (e) | the `openbeast-tools` MCP server lists its tools |
| (g) | the soul: opencode's own parse of the config lists `~/.openbeast-client/prompts/system-prompt.md` (and the tool guide) in `instructions`, the installed opencode loads that setting (not 2.0.x), and a fresh `opencode run` asked "who do you serve?" answers Max, which only the soul tells it |

**Measured on the Mac, 2026-11-17** (against spark-1, beast offline, thinking
on at the gate): 6 passed, 0 failed. (a) green, `GLM-5.3-Flash-EXL3`, 0/4
busy, 1024K shared. (f) opencode's parsed limit on both providers:
`{"context": 1048576, "output": 32768}`. (b) 53 s: the agent called
`openbeast-tools_write_file` and `openbeast-tools_bash`, the file ran on the
Mac and printed the expected line, with 2 reasoning parts and 2,185 reasoning
tokens. (c) 3 results through `:8889` in 0.8 s. (d) `use beast` refused
("nothing answers"), files unchanged; `--force` switched, `status` exit 1;
`use spark-hydra` green again. (e) 19 tools.

### F3. What the client writes into opencode

The Mac runs **opencode v2.3.2** (checked 2026-11-19; it ran v2.0.25 when
this section was first written). Its global config is
`~/.config/opencode/opencode.json`. Client mode writes only its own entries,
and leaves everything else in the file alone:

```jsonc
{
  "mcp": { "servers": {
    "openbeast-tools": { "type": "local", "codemode": false,
      "command": ["…/.openbeast-client/venv/bin/python3", "…/agents/mcp_server.py"],
      "environment": { "OPENBEAST_AGENT_INFERENCE_URL": "<active rig>/v1", "SEARXNG_URL": "<active rig>:8889", "OPENBEAST_API_KEY": "…" } } } },
  "provider": {
    "openbeast-rig":         { "name": "OpenBeast rig (active: spark-hydra, …)", "options": { "baseURL": "…", "apiKey": "…" }, "models": { … } },
    "openbeast-spark-hydra": { "name": "OpenBeast spark-hydra (spark-1.example.ts.net)", "options": { … },
                               "models": { "<served id>": { "name": "<served id>  [live on spark-hydra]",
                                                       "limit": { "context": 524288, "output": 32768 } } } },
    "openbeast-beast":       { … }                       // once beast has a key
  },
  "model": "openbeast-rig/<served id>",       // the id /api/slot reports: DeepSeek-V4.1-Flash-1214-DERISKED by default
  "small_model": "openbeast-rig/<served id>", // (GLM-5.3-Flash-EXL3 has context 1048576)
  "instructions": [
    "/Users/<you>/.openbeast-client/prompts/system-prompt.md",        // the soul
    "/Users/<you>/.openbeast-client/prompts/system-prompt-tools.md",  // the tool guide
    "/Users/<you>/.openbeast-client/prompts/opencode-client.md",      // client corrections
    "…your own entries, untouched"
  ]
}
```

- **The soul.** Every opencode session loads the same system prompt Open WebUI
  runs with on the rigs: `system-prompt.md` (the soul) and
  `system-prompt-tools.md` (the tool conventions), the two files
  `scripts/configure-webui.sh` concatenates into the WebUI model's prompt.
  They are **copied** to `~/.openbeast-client/prompts/` (a moved or deleted
  checkout cannot break them, and opencode skips a missing instruction file
  without a word) and listed **first** in `instructions`; every entry that
  does not point there is yours and is never touched or reordered. Every sync
  re-copies them (setup, `use`, `rig add/remove`, `refresh-config`, `update`),
  rewriting a file only when its content changed: opencode watches
  instruction files and announces each change to running sessions.
  `--uninstall` removes our entries and the copies. The source files are
  owner-maintained and never edited by the client.
- **Why the tool guide is included, plus a third file.** Most of
  `system-prompt-tools.md` holds on the client: the same `agents/mcp_server.py`
  serves `read_file`, `edit_file`, `bash`, `web_search`, `fetch`,
  `start_agent`, `skill` and the rest here. Two things do not, and
  `opencode-client.md` (written by `scripts/lib/client_rigs.py`, a few lines)
  says so: in opencode the tools are named `openbeast-tools_<tool>`, and the
  "Where files go" paragraph (a private chat workspace with a
  `.manifest.jsonl` index) is Open WebUI's: here relative paths resolve
  against the tool server's working directory, so the note asks for absolute
  paths.
- **opencode version.** `instructions` is in the v2 schema, but **2.0.25
  does not load it**: its instruction plugin reads only `AGENTS.md` files.
  Measured 2026-11-17 against a stub provider that records each request: on
  2.0.25 the system message carries neither file; on 2.2.0 and 2.3.0 it
  carries both, absolute and `~/` paths alike. So on 2.0.x the entries are
  written but inert, and `setup-client.sh`, `openbeast-client status` and
  `client-e2e.sh` (g) say so. The fix is `brew upgrade opencode` (or
  `opencode upgrade`), then `opencode service restart`, which ends the
  running sessions, so pick the moment. No `~/.config/opencode/AGENTS.md` is
  written as a fallback: that file is the user's, and on a current opencode
  it would load the soul twice.

- **One provider per rig**, `openbeast-<rig>`, for every rig with a key (a
  keyless rig gets none until `rig add <rig> --api-key-stdin`: it would only
  401). **`openbeast-rig` is the active rig**, the id every earlier install
  and doc uses; `use` repoints it. Pick per session in the TUI's model
  picker, or `opencode run -m openbeast-beast/<model> …`.
- **Model rows.** A llama.cpp rig (beast) serves any id (llama-server ignores
  it), so it carries the checkout's catalog plus its live row. Any other
  backend (the pair's TensorFold, vLLM, hydra) gets exactly the ids it serves:
  a llama alias there is a 404 or silently the same model.
- **Limits.** opencode's `limit` takes `{context, output}` on the model row
  (both required; the v2 file layout still reads it from `provider.<id>.models`,
  checked with `opencode debug config` on 2026-11-17). `context` is the rig's
  `/api/slot` `model.ctx`: 524,288 on the pair with either DeepSeek (the default DeepSeek-V4.1-Flash-1214-DERISKED or the
  1017 rollback; 1,048,576 while GLM serves), beast's `-c`. That is the window of **one conversation**.
  `capacity.ctx_total` (1,986,560 on the pair under GLM; the server for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)
  reports none, so it is null) is **one** KV pool shared by the 4 slots, not
  4 x the window. `output` is 32768:
  thinking is on by default at the gate and opencode has no reasoning-tail
  recovery, so it gets more headroom than the runner's 16384
  `AGENT_MAX_TOKENS`. Per rig: `openbeast-client output-limit 16384 spark-hydra` (see `openbeast-client limits`)
  (`0` = back to the default).
- **The MCP layout.** Everything MCP lives under `mcp.servers.<name>`:
  opencode v2 does **not** merge a v1 entry (`mcp.<name>` with
  `enabled: true`) with v2 ones, and a mixed file loses the v1 ones.
  `setup-client.sh` writes the v2 shape when `opencode --version` is 2.x or the
  file already has `mcp.servers`, and moves other v1 entries in with it (so no
  hand fix-up after a run any more). `codemode: false` turns off v2's Code Mode
  for our server: the model gets `openbeast-tools_bash`,
  `openbeast-tools_write_file` and the rest as direct tools, which is what the
  evals and the conformance checks measure.
- The provider ids `openbeast-*` and the MCP key `openbeast-tools` are distinct
  from the checkout's own `./opencode.json` (`llama-cpp`, `local-tools`), so
  running `opencode` inside the repo cannot shadow them.
- Permissions in v2 are a list:
  `permissions: [{action: "<server>_<tool>", resource: "*", effect: "ask"}]`.
  The last match wins.

**Reasoning (thinking) output.** Both models stream their thinking as
`reasoning_content` (the conformance run for DeepSeek-V4.1-Flash-1017 (Mia EXL3, 2.9 bpw) checks the field); opencode's `@ai-sdk/openai-compatible` provider turns it
into reasoning parts with no extra config (verified 2026-11-17 against the
pair with thinking on: a reasoning part, then the tool call, then the
answer). The TUI shows it as a collapsible thinking block;
`opencode run --thinking` prints it. opencode sends it back as
`reasoning_content` on the assistant turns of the same session, which GLM's
template expects for interleaved thinking. Nothing to set per model: no
`reasoning`/`interleaved` keys are written, and thinking on or off is the
gate's default (`INFERENCE_THINKING`), not a client setting.

**Two opencode v2 behaviors to know:**

- `opencode run` sends its **first** request before local MCP servers finish
  connecting (about 0.8 s), so a one-step prompt may see only opencode's
  built-in tools; from the second step on, `openbeast-tools_*` are there.
  Prompts that need the arsenal right away should name the tools (as
  `client-e2e.sh` does). Likewise `opencode models` from a directory the
  service has not seen yet can list none of the configured providers on the
  first call, and all of them two seconds later.
- The TUI and `opencode run` (without `--standalone`) go through opencode's
  **background service**. It watches its config dir, so `use` is normally
  picked up; if a running session still shows the old rig, `opencode reload`.
  On 2026-11-17 `opencode mcp list` printed "No MCP servers configured" while
  the log (`~/.local/share/opencode/log/opencode.log`) said
  `mcp connected server=openbeast-tools tools=19`. That message is the
  service's CLI view, not a broken server: `client-e2e.sh` (e) lists the tools
  directly.

`scripts/apps.sh` (F4) writes the same v2 layout for the external-app
servers ([BEAST_APPS.md](BEAST_APPS.md) "opencode").

### F4. beast-apps: external apps through MCP servers

```bash
scripts/apps.sh list                  # every capability, its status here, enabled or not
scripts/apps.sh check ios-build       # probes + the exact fix for anything missing
scripts/apps.sh enable ios-build --dry-run
scripts/apps.sh enable ios-build      # merges into mcp.servers (v2), backs the old file up first
scripts/apps.sh disable ios-build     # removes exactly what enable wrote
```

The Mac on 2026-11-15:

- READY: `ios-build` (enabled, as `mobilebuildmcp`; now `mobile-build-tools`), `android-build`,
  `mobile-ui`, `sim-ros`.
- MISSING: `blender`, `figma`, `3d-print` (off by default: risk).

Offline, `check` and `disable` never touch the network; `enable` stages an
npm server from the local npm cache only, and `refresh` runs what is staged
(npm) or `uvx --offline`. Staging servers for an offline Mac and installing
client mode with no internet: [BEAST_APPS.md](BEAST_APPS.md) § Staging
servers for an offline machine, § Offline client. Skill: `app-control`.

### F5. beast-docs: platform docs, mirrored

```bash
./scripts/docs.sh sources                                   # what can be mirrored
./scripts/docs.sh sync swiftui --max-pages 300 --accept-terms
./scripts/docs.sh search NavigationStack
./scripts/docs.sh status                                    # pages, age, STALE flags
./scripts/docs.sh pack mirror.tar.gz                        # carry it; writes mirror.tar.gz.sha256
```

The store is `~/.openbeast/docs` (or `OPENBEAST_DOCS_DIR`). spark-1 has
**no mirror** yet: every source reads "not mirrored". To give the pair one, sync
on the Mac, `pack`, copy, and `unpack` on spark-1 ([H8](#h8-beast-docs-mirror)).
Models reach it through the `platform_docs` MCP tool or `scripts/docs.sh`.
Skill: `platform-docs`.

### F6. The eval harness host: benchmarking the pair

The v5 benchmark runs **on a harness host** (the Mac is the documented one;
a Linux box works with the caveats in [evals/README.md](../evals/README.md)
"Residual gaps") and sends only chat calls to the pair. The agents' tools,
the validators and every compiler run on the harness host, never on the
Sparks, so the toolchains belong there.

**The repo provisions them.** `evals/toolchains.lock` pins what the host
needs, per platform (darwin-arm64, linux-aarch64, linux-x86_64), with a
sha256 for every file; `scripts/eval-host.sh` checks, installs and exports
them. The versions are the ones the v5 units were proven with
(`tests/prove_task.py`, 2026-11):

| Tool | Pin | Online source | Offline (`--from DIR`) |
|---|---|---|---|
| zig | 0.16.0 | ziglang.org, community mirrors first (`@mirrors`) | ark `files/zig/0.16.0/<platform>/` |
| rust | rustc 1.100.0 | rustup-init 1.29.3, then `--profile minimal --default-toolchain 1.100.0` | ark `files/rust/1.100.0/<platform>/`, the standalone installer |
| go | 1.23.3 | dl.google.com | a `fetch` mirror (the ark carries go 1.27.4, not this pin) |
| python | 3.12.16 + `agents/requirements.lock` | python-build-standalone (the ark catalog's pin), then `pydeps.sh install --require-hashes` | ark `files/cpython-3.12/3.12.16/<platform>/` + `--wheelhouse DIR` |
| gcc / g++ / git | present | **not installed by us**: `xcode-select --install` on a Mac, `sudo apt install build-essential clang git` on Linux | the distro's .debs |
| a device key of its own | | `./scripts/clients.sh enroll eval-host --label "eval harness"` on spark-1 ([E7](#e7-device-keys-for-beast-gate)), into a 0600 file | same |
| the gate's read timeout | | `EDGE_READ_TIMEOUT=3600` in spark-1's `openbeast.conf`, then `systemctl --user restart openbeast` | same |

```bash
./scripts/eval-host.sh check                  # one line per tool: ok / missing / wrong / system / blocked
./scripts/eval-host.sh setup                  # install what is missing or wrong (idempotent; exit 3 = sha256 mismatch)
eval "$(./scripts/eval-host.sh env)"          # PATH, RUSTUP_HOME, CARGO_HOME, OPENBEAST_EVAL_PY
# offline: from an ark drive, or a mirror made on a connected box
./scripts/eval-host.sh fetch --to /Volumes/ARK/eval-host --platform all [--wheels]
./scripts/eval-host.sh setup --from /Volumes/ARK/eval-host --wheelhouse ~/wheels
```

Everything lands in `~/.local/opt/openbeast-eval` (`--prefix` /
`OPENBEAST_EVAL_PREFIX`): `bin/` links, `zig-0.16.0/`, `go-1.23.3/`,
`rustup/` + `cargo/`, `cpython-3.12.16/` and `venv/`. Nothing outside the
prefix is written and nothing runs as root. A tool that is already on PATH
at the pinned version is used as it is (the Mac's Homebrew go1.23.3). The
copy that counts is the one the validators will pin
(`vlib.pin_toolchain`): the first root-owned copy on PATH, else the first.
A root-owned copy of the wrong version (an apt `go` in `/usr/bin`) outranks
the prefix, and `check` says `blocked`: remove it.

**A live run does this itself.** `run_eval.py`, `profile.py` and
`benchmark_all.py` run `check` first and `setup` when it fails, put the
prefix first on PATH before the validator toolchain is pinned, and re-exec
under the eval venv's python (`$OPENBEAST_EVAL_PY`) when started by another
one. `--no-provision` (or `OPENBEAST_EVAL_NO_PROVISION=1`) only reports;
profile.py's preflight still refuses a host that fails the check
(`HOST_TOOLS`: `go`, `gcc`, `g++`, `rustc`, `zig`, `git`; zig must print
exactly `0.16.0`). Two guards then keep a broken interpreter off the
board: a live run refuses to start when its python cannot import the
stdlib and the runner's packages, and an agent that dies within 2 s on an
interpreter-startup error is an `interpreter_error` row (never cached,
never scored), followed by a re-check that aborts the run when the
interpreter is broken. That is the 2026-11-16 failure: a venv in a scratch
dir whose python symlink was rewritten mid-run, 22 units scored as FAILs
([HARNESS_NOTES.md](HARNESS_NOTES.md), "Eval host provisioning").

**Why the read timeout.** The gate waits `EDGE_READ_TIMEOUT` seconds (default
600) for each byte from the model. For a non-streaming completion that is the
whole generation, so a long agent turn ends as a gate 504 that the harness
records as a server error, not as the model's answer. spark-1 runs 3600.

**The in-flight cap.** Every agent of a run shares the one key, and the gate
admits `EDGE_MAX_INFLIGHT` generations per key. Unset, that is
`INFERENCE_SLOTS` (4 with the default DeepSeek-V4.1-Flash-1214-DERISKED and with GLM; 8 with the 1017 rollback, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), since the 2026-11-23 tuning session; [Current state](#current-state-2026-12-25)), so `--jobs 4` runs 4 workers. Keep board arms at `--jobs 4`: above 4 streams each stream decodes slower (~24 tok/s at 6, ~20 at 8, against ~31 at 4), which changes wall-scaled turn budgets. `run_eval`
reads the cap from the gate and clamps `--jobs` to it, and `profile.py`
refuses a profile when 4 concurrent requests would draw a 429.

**Run a board arm** (from a full checkout on the harness host) through `evals/campaign.py`, as every Spark row
on the board ran ([MODEL_CAMPAIGN.md](MODEL_CAMPAIGN.md)). It names the model and declares the served id, and
its preflight refuses to start while the pair serves anything else:

```bash
export OPENBEAST_SPARK_API_KEY="$(cat ~/.config/openbeast/spark-hydra-gate.key)"
./scripts/eval-host.sh setup && eval "$(./scripts/eval-host.sh env)"            # what preflight will check, provisioned
"$OPENBEAST_EVAL_PY" evals/campaign.py run --campaign v5-thinking-first --only T2 \
    --model-name "DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw)" \
    --served-model DeepSeek-V4.1-Flash-1214-DERISKED \
    --base-url https://spark-1.example.ts.net:8443/v1 --api-key-env OPENBEAST_SPARK_API_KEY \
    --jobs 4 --slots 4
```

**Not for board rows: the Spark entries of `evals/benchmark_all.py`** (`deepseek-v4.1-flash-1214-derisked`,
`deepseek-v4.1-flash-1017`, `glm-5.3-flash`, since 2026-12-25). Each reads the gate's URL from
`$OPENBEAST_SPARK_URL` and the key from `$OPENBEAST_SPARK_API_KEY`, and all three point at the same gate,
whatever it serves (`run_eval` reads the served id from `/v1/models`): an entry run while another model serves
is that model's measurement under the entry's label and settings. Use the entry of the model the pair serves
(`beaststatus`), for a profile or a quick smoke; none of them is part of a bare `benchmark_all.py` sweep:

```bash
export OPENBEAST_SPARK_URL=https://<gate host>:8443/v1
OPENBEAST_AGENT_MAX_TOKENS=8192 "$OPENBEAST_EVAL_PY" evals/profile.py --model deepseek-v4.1-flash-1214-derisked \
    --reasoning-budget 8192 --budget-h 4 --jobs 4   # evals/README.md "How to run a 4-hour profile"
```

(`python3 evals/profile.py …` works too: it provisions and re-execs under
the eval venv itself.) A served-model check in the remote entries of
`benchmark_all.py`, refusing when the served id is not the entry's model, is an open follow-up. Never point the harness at toolchains or a venv in a
scratch or temp directory: the harness pins each compiler's install tree
when it starts and refuses a validation when that tree changes, and a venv
dies with its base interpreter. The prefix is durable on purpose.

---

## G. Day-2 operations

### G1. Health

```bash
# on spark-1
~/openbeast/scripts/healthcheck.sh               # expect "All 10 services healthy" + the unified-memory line
curl -s http://127.0.0.1:8000/health             # ok, streams, pool tokens, requests_total
~/openbeast/scripts/doctor.sh                    # 39 ok, 1 warning on 2026-11-15 (SSD wear needs a sudoers rule)
~/openbeast/start.sh --status                    # stack + island state
python3 ~/openbeast/agents/island.py status      # online / island, and why
beaststatus                                      # FIRST: the selected model, its unit and what :8000 serves
systemctl --user status beast-recipe-dsv41-1214d openbeast --no-pager   # the default; else the unit beaststatus names
# from the Mac
curl -fsS https://spark-1.example.ts.net:8444/api/slot | python3 -m json.tool | head -30
openbeast-client status && openbeast-client rigs   # the client's view (F2)
```

### G2. Logs

The unit and container names depend on the selected model (`beaststatus` names it; the table is
[Current state](#current-state-2026-12-25)): the default, DeepSeek-V4.1-Flash-1214-DERISKED, is
`beast-recipe-dsv41-1214d` and `dsv41-1214d-mul1-tf`; the 1017 rollback is `deepseek-v41-inference` and
`dsv41-1017-exl3-tf`; GLM, the alternative, is `spark-hydra-inference` and `glm53-flash-tf`.

```bash
journalctl --user -fu beast-recipe-dsv41-1214d        # rank 0 + start.sh (the default)
docker logs -f dsv41-1214d-mul1-tf                    # rank 0 container (the default)
ssh 10.100.216.2 'docker logs -f dsv41-1214d-mul1-tf' # rank 1 (quote it)
ssh 10.100.216.2 'docker logs -f dsv41-vision'        # the default's vision sidecar
journalctl --user -fu deepseek-v41-inference          # the same, after beastds (1017)
docker logs -f dsv41-1017-exl3-tf
ssh 10.100.216.2 'docker logs -f dsv41-1017-exl3-tf'
journalctl --user -fu spark-hydra-inference           # the same, after beastglm (GLM)
docker logs -f glm53-flash-tf
ssh 10.100.216.2 'docker logs -f glm53-flash-tf'     # rank 1 (GLM; quote it)
tail -f ~/openbeast/.run/stack.log                   # the command center's supervisor
journalctl --user -u openbeast --since today
```

### G3. Restarts: only through `systemctl --user` while the unit is enabled

Restart the unit `beaststatus` names as selected, never another one:

```bash
beaststatus                                          # which unit is selected and serving
systemctl --user restart beast-recipe-dsv41-1214d    # both ranks of the default (deepseek-v41-inference after beastds, spark-hydra-inference after beastglm)
systemctl --user stop beast-recipe-dsv41-1214d       # or beastdown: the command center and every inference unit
systemctl --user restart openbeast                   # the command center (WebUI, tools, gate, …)
./scripts/healthcheck.sh --restart                   # restart only what is DOWN (the watchdog does this every 5 min)
```

**Switch models only with `beast-spark`** (`beastdsd`, `beastds`, `beastglm`, `beasthy4`). Never
`systemctl --user start` an inference unit that is not selected: nothing stops the one that serves, and two
models on the pair's unified memory can freeze a Spark (the default's unit was written by hand, so do not count on a
`Conflicts=` line with the other two units; a unit `beast-recipe adopt` renders has one).

Never `docker stop` a rank container (`dsv41-1214d-mul1-tf`, `dsv41-1017-exl3-tf`, `glm53-flash-tf`), the recipe’s stop script or
`./stop.sh` by hand while the matching unit is enabled. systemd restarts the
pair behind you (`Restart=on-failure`), or the oneshot `openbeast` unit stays
"active" over a stopped stack.

After a mid-stream generation error on several ranks, restart **all** of them:
restart the unit, never one rank.

### G4. Memory headroom and the GB10 stack cap

The following measurements and recipe settings apply to GLM. GB10 memory is **unified**: the model's ~80 GiB per Spark is inside MemTotal
(124,607 MiB). Two caps keep the box from freezing. Unified memory freezes
rather than OOMs.

- **The engine side** ([D1](#d1-the-glm-recipe-the-alternative-deployment)):
  `KV_POOL_GIB=10` fixes the KV pool, and `MEMORY_RESERVE_GIB=17.5` leaves host
  memory for the command center.
- **The stack side** (`start.sh`): `start.sh -d` runs the stack in a
  memory-capped systemd scope. On a unified-memory box running its own model,
  the cap is re-sized once the model is up, to **MemAvailable minus
  `MEM_RESERVE_GB`** (default 3), added on top of what the stack already
  holds. The chat jobs' cap is derived the same way, and comes only out of
  that spare: the stack is never capped below its own current usage. When
  less than the jobs' 1 % of RAM is spare, start.sh prints a "no headroom"
  warning instead of shrinking the stack under what it holds.
  75 % of a MemTotal the model already holds would protect nothing.
  `healthcheck.sh` and `doctor.sh` warn when MemAvailable falls below
  `MEM_RESERVE_GB`.

Watch the `Unified memory: N MiB available` line in `healthcheck.sh`. With the
pair serving at `PARALLEL=4` and the full stack up, it read about **9.7-9.9 GiB**
on 2026-11-15, and spark-2 (rank 1 only) about 11 GiB. Before adding anything to
spark-1 (an extension, a second model, a heavy build), check that line. Do not
try `PARALLEL=8` without raising the reserve. The recipe's notes measured rank
0's lowest free memory at 7.0 GiB for `PARALLEL=8`. (That is GLM. **DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)** sizes no memory per
stream: `PARALLEL=8` read the same as 4 within 0.1 GiB, 5.1-5.8 GiB on spark-1 and 7.7-8.4 on spark-2
under the 2026-11-23 benches and a 499K needle, and serves since then. Its 1M window costs 0.88 GiB a rank;
[tuning report](reports/DEEPSEEK_TUNING-2026-11-23.md#memory).)

### G5. The watchdog and self-healing

- **`openbeast-watchdog.timer`** runs `healthcheck.sh --restart` every 5 min.
  It restarts DOWN compose services. A down managed engine is only reported,
  never restarted. The unmanaged TensorFold pair is systemd's job, not the
  watchdog's.
- **`TF_GLM_MULTI_WATCHDOG_EXIT=1`**: a stalled rank exits, and the unit
  restarts the pair.
- **`healthcheck.sh`** also catches a stalled TensorFold pair that still says
  `ok`, via the `.run/tf-liveness` record.
- **beast-island** (`ISLAND=auto`): if the internet goes away, the web tools
  refuse at once after 90 s, and the stack rejoins by itself.

### G6. Updating

**Update everything, in order.** This moves a built pair to the latest
`main` and brings along every component a recent change added. Commands run
on the host named; **sudo** steps need Max at a terminal on that box. Building
from scratch is the other checklist, [Install everything, fresh](#install-everything-fresh).
On the Sparks, `scripts/update.sh` is **not** the update: it moves upstream
pins (llama.cpp to `master`, images to their moving tags) and rewrites tracked
files, and a bare run dies at its first step on a Spark, which has no
`llama.cpp/` clone. It is a maintainer tool ([UPDATING.md](UPDATING.md)).

**1. Pick a quiet moment.** Restarting the command center restarts
beast-gate, which drops every generation in flight through `:8443`. A
benchmark running from the Mac loses its in-flight units. Check
`slots.busy` first (from the Mac):
`curl -sk https://spark-1.example.ts.net:8444/api/slot | python3 -c 'import json,sys; print(json.load(sys.stdin)["slots"])'`.
Inference itself (the selected unit: `deepseek-v41-inference`, or
`spark-hydra-inference` while GLM is selected) is not restarted by any step
below unless the recipe or the engine changes.

**2. Read what is coming** (spark-1):

```bash
cd ~/openbeast && git fetch && git status -sb             # never pull over local edits
git log --oneline HEAD..origin/main                        # what the pull brings
git diff --stat HEAD origin/main -- docker-compose.yml agents/requirements.lock extensions/ scripts/backends/
```

Read [UPDATING.md](UPDATING.md) "Upgrade notes" for any line the diff
touches. Offline, `git fetch /media/usb/openbeast.bundle main` instead of
`git fetch`, and compare against `FETCH_HEAD` instead of `origin/main`.

**3. Back up Open WebUI when its pin moves** (spark-1). If the diff touches
the `open-webui` line of `docker-compose.yml`, the new image migrates the
database at first start and cannot be downgraded past it (the 0.11.0 → 0.13.3
sweep, [UPDATING.md](UPDATING.md) "Upgrade notes: the 2026-11 dependency
sweep"). Stop the stack through its unit, then copy the volume:

```bash
systemctl --user stop openbeast                    # the command center only; inference keeps running
mkdir -p ~/backups
docker run --rm -v openbeast_open-webui-data:/data:ro -v ~/backups:/backup alpine \
  tar czf /backup/open-webui-data-$(date +%F-%H%M).tgz -C /data .
```

spark-1 did this before the 0.13.3 sweep:
`~/backups/open-webui-data-2026-11-16-0024.tgz`. `alpine:latest` is in
spark-1's image store, so the command also works offline. On a box without
it, any image already present that has `tar` does the same job. The stack
stays down until step 5's start; skip the stop if the pin did not move.

**4. Pull on both, Python deps on the head** (both Sparks):

```bash
cd ~/openbeast && git pull --ff-only && ./scripts/pydeps.sh install     # spark-1
ssh 10.100.216.2 'cd ~/openbeast && git pull --ff-only'              # spark-2: same commit
git -C ~/openbeast log --oneline -1; ssh 10.100.216.2 'git -C ~/openbeast log --oneline -1'   # must match
```

`pydeps.sh install` puts the lock this commit ships into `~/.local`, with
`--require-hashes`, and is a no-op when nothing moved. `start.sh` refuses to
start on a lock it does not match, so this comes before the restart. spark-2
needs no Python layer: it runs no OpenBeast service, but its checkout must
match for `--verify`, `spark-node.sh`, `spark-fabric-mtu.sh` and
`spark-cluster.sh check`. Offline:
`git pull --ff-only /media/usb/openbeast.bundle main` on each, and
`./scripts/pydeps.sh install --from /media/usb/wheels-spark` on spark-1, with
the wheelhouse filled by `pydeps.sh wheelhouse` on an online aarch64 box
([H6](#h6-the-command-center-wheels-and-compose-images)).

**5. Restart the command center** (spark-1):

```bash
systemctl --user restart openbeast       # or "start", after step 3's stop
~/openbeast/scripts/healthcheck.sh       # "All 10 services healthy"
~/openbeast/scripts/doctor.sh
```

`start.sh -d` pulls the image digests the new commit pins (online), restarts
beast-gate, the tool server, beast-chat, beast-artifact and the dashboard,
and runs `configure-webui.sh`, which re-applies the tool servers and installs
or updates the random seed filter. Offline, new images come from a bundle
built on an online Spark at the **same** commit:
`./scripts/bundle.sh verify` + `install` before the restart
([H6](#h6-the-command-center-wheels-and-compose-images)). `bundle.sh install`
rewrites `docker-compose.yml` to content IDs and keeps
`docker-compose.yml.pre-bundle`; `git checkout -- docker-compose.yml` before
the next pull, or that pull conflicts.

**6. The per-change steps.** Each row is a change a recent PR added; do the
ones whose "done when" is not yet true.

| Change | Where | Do | Done when |
|---|---|---|---|
| spark-guard rules (#168, and any change to spark.env ports or the fabric) | each Spark, **sudo** | `scripts/backends/spark-guard.sh --status` (the rules readout works without sudo); if `STALE`, `sudo scripts/backends/spark-guard.sh` ([B3](#b3-firewall-spark-guard)) | `rules: current` on both |
| the gate's in-flight cap follows `INFERENCE_SLOTS` (#168) | spark-1 | nothing beyond step 5, with `EDGE_MAX_INFLIGHT` unset | `/api/slot` `admission.per_device_inflight` is 4 (live since 2026-11-16) |
| `TS_HOSTNAME` (#160) | spark-1 (and any Spark that will run `setup-tailscale.sh`) | `grep -q '^TS_HOSTNAME=' openbeast.conf \|\| echo 'TS_HOSTNAME=spark-1' >> openbeast.conf` ([E6](#e6-publish-on-the-tailnet-setup-tailscalesh-as-tailscaleds-operator)) | the key is set (spark-1: yes) |
| Open WebUI 0.13.3, SearXNG, ntfy (#161) | spark-1 | step 3 before, step 5 does the rest | WebUI healthy, chats still there; `docker exec open-webui sh -c 'grep -m1 version /app/package.json'` says 0.13.3 |
| `ARTIFACT_LOGIN_FROM=unix` (#165) | spark-1 | `echo 'ARTIFACT_LOGIN_FROM=unix' >> openbeast.conf`, `systemctl --user restart openbeast`, then `sudo tailscale serve --bg --https=8446 unix:$HOME/openbeast/.run/artifact.sock` (**sudo**: the operator may not serve a Unix socket, [E6](#e6-publish-on-the-tailnet-setup-tailscalesh-as-tailscaleds-operator)). Do both in one go: between them every tailnet login gets 404 (the pair: done 2026-12-04) | `tailscale serve status` shows `:8446` → `unix:…/.run/artifact.sock` |
| engines hardening (#174) | each Spark | only if native TensorFold is in use: `scripts/engine.sh status`, then `scripts/backends/spark-cluster.sh check` from spark-1 | `check` passes (same commit, same engine pins) |
| fabric MTU 9000 (#178) | each Spark, **sudo**, then a reboot of both | `sudo scripts/backends/spark-fabric-mtu.sh --stage` on both, then the reboot and `--verify` (all peer IPs in one call) in [B4](#b4-fabric-mtu-9000-spark-fabric-mtu) | `--verify` prints `VERIFIED` on both (the pair: done 2026-11-17) |
| thinking on by default (#202, #203) | spark-1 | `printf '%s\n' INFERENCE_THINKING=on AGENT_MAX_TOKENS=16384 >> openbeast.conf`, then step 5 (which re-runs `configure-webui.sh`) ([E2a](#e2a-recommended-serving-configuration-from-v5)) | `/gate/health` says `"thinking_default":"on"`; Admin Panel → Functions → "Thinking Default" on (the pair: done 2026-11-17) |
| multi-rig client (#204) | each Mac / Linux client | step 7; an older single-rig install migrates on the first `openbeast-client` command ([F2](#f2-client-mode-one-or-several-rigs)) | `openbeast-client rigs` lists the rig with `*`; `scripts/client-e2e.sh` all PASS |
| random seed for Regenerate (#181) | spark-1 | step 5 (or `./scripts/configure-webui.sh` alone, no restart) | Admin Panel → Functions → "Random Seed", on and global |
| `EDGE_READ_TIMEOUT` | spark-1, when an eval harness targets the pair | `echo 'EDGE_READ_TIMEOUT=3600' >> openbeast.conf`, `systemctl --user restart openbeast` | set (spark-1: 3600) |
| zig 0.16.0 for `language_reference` | spark-1 (and the harness host) | `ark restore zig` from a drive, or the pinned tarball ([H7](#h7-test-and-language-toolchains)) | `~/.local/bin/zig version` prints 0.16.0 (spark-1: done 2026-12-04) |
| beast-docs mirror | spark-1 | online: `docs.sh sync` on spark-1 itself; offline: sync + pack on the Mac, `docs.sh unpack` on spark-1 ([H8](#h8-beast-docs-mirror)) | `docs.sh status` lists the sources, none `STALE` |
| beast-ark | the drive | `DRIVE/ark verify DRIVE`; a maintainer moves pins with `ark.sh update` online ([BEAST_ARK.md](BEAST_ARK.md) §10) | `verify` passes |

**7. Clients** (each client): `openbeast-client update` (it re-probes every
registered rig and rewrites the catalog, [F3](#f3-what-the-client-writes-into-opencode)),
then `scripts/client-e2e.sh`. Offline: pull the client's repo from a bundle, then
`pydeps.sh install --from` a wheelhouse for the client's platform
([UPDATING.md](UPDATING.md) "Clients update themselves").

**8. The OS** (each Spark, **sudo**, rarely). Not `sudo apt upgrade` over
ssh: it can break the driver under a serving rank and cut its own session.
Use `scripts/backends/spark-os-update.sh`
([G10](#g10-os-updates-spark-os-update)): `plan` any time, `apply --tier
quiet` for security fixes while the pair serves, `apply --tier full` and the
reboots (worker, then head) in a window with inference down. `libnccl2` stays
held. Offline: carry new .debs and pins as in
[H3](#h3-debs-libnccl2-and-tailscale). OpenBeast upgrades the driver only
there, in the full tier, when someone starts it.

**Re-read 2026-11-19 (read-only):** everything below is still pending, with
one change: spark-1 has a docs mirror with the `tailscale` source only
(`docs.sh status`), not the full set. `AGENT_PROFILE=deepseek-best`
([E2b](#e2b-deepseek-best-configuration-v5-t2)) went live on 2026-11-19 ~14:50.

**Pending on the live pair: a snapshot read 2026-12-04 (over ssh, no sudo), not refreshed since.** What the
checklist above still had to do on spark-1 and spark-2 on that date. Some items may be done by now: check
each one on the pair (read-only) before acting on it, and date what you find. The current serving state is
[Current state](#current-state-2026-12-25).

- **The plaintext gate keys** in `~/.config/openbeast/gate-keys/` and
  `~/.config/openbeast/webui-max-password` are still on spark-1
  ([E7](#e7-device-keys-for-beast-gate), [E5](#e5-webui-auth-and-the-admin-account-before-publishing)).
- **The beast-docs mirror** on spark-1 is being filled (2026-12-04:
  `tailscale`, `opencode`, `llama-cpp`, `vllm` complete; the rest syncing;
  the two sources that need their terms accepted are the owner's to start,
  [H8](#h8-beast-docs-mirror)).
- **Whether the command center's own PATH has `~/.local/bin`**, where zig
  now is: not checked (a non-interactive ssh session's PATH does not).
- **The MTU A/B** ([B4](#b4-fabric-mtu-9000-spark-fabric-mtu)): the MTU
  itself is done.
- Optional: `spark-guard.sh --harden-ssh` (password login is on, on both).

Done on 2026-12-03 and 2026-12-04:

- The OS, in a window ([G10](#g10-os-updates-spark-os-update)): driver
  580.196.07, tailscale 1.106.4, both rebooted, `VERIFY: passed` on both.
- Both Sparks pulled to one commit (`33de4d41`, 253 commits from #336), the
  lock installed, the command center restarted: beast-gate's default
  `max_tokens` 8192 (#340) is live. The pull touched no engine, recipe or
  Open WebUI pin, so inference kept running and step 3 was skipped.
- spark-guard refreshed with sudo on both (`rules: current`).
- `ARTIFACT_LOGIN_FROM=unix` on spark-1, `:8446` on the socket; the mount
  needed sudo ([E6](#e6-publish-on-the-tailnet-setup-tailscalesh-as-tailscaleds-operator)).
- zig 0.16.0 on spark-1 (`~/.local/opt/zig-aarch64-linux-0.16.0`, the pinned
  sha256, a test program compiled and ran).
- `mstflint_access` is blacklisted on both and loaded on neither after the
  reboots ([G9](#g9-mstflint_access-is-blacklisted-on-both-sparks)).

The detail behind steps 4 and 6 follows.

**OpenBeast** on every node, the same commit everywhere. The worker runs no
OpenBeast services. Its checkout matters for the lock (`--verify`), for
`spark-node.sh`, `spark-fabric-mtu.sh` and `spark-cluster.sh check`.

**The engine:**

- Native TensorFold: `scripts/engine.sh update tensorfold` (or
  `install-native.sh --version V`) on every Spark, then restart all ranks.
  `spark-cluster.sh check` fails while the ranks disagree on the native
  binary or on any spark.env engine pin (`TENSORFOLD_VERSION`, `_REF`,
  `_IMAGE*`, `VLLM_IMAGE*`), so run it before `start`.
- GLM's recipe: a new recipe version or image means a new `git pull` in
  `~/openbeast-recipes/glm53`, `prepare.sh` (online), the image carried to every
  rank, and `systemctl --user restart spark-hydra-inference` (only while GLM
  is selected). DeepSeek's runtime stays pinned at `c7f2b85`; a new pack goes
  through `spark-deepseek-pack.sh` ([DeepSeek packs](#deepseek-packs-spark-deepseek-pack)),
  and a new recipe or image is a new deployment, recorded like the
  [DeepSeek deployment](#deepseek-deployment).
- Before moving any engine pin, read [ENGINES.md](ENGINES.md) "Research notes".

**A model:** a new profile is `model-inspect.sh` → `model-fetch.sh` (lock) →
`conformance.sh` → serve. The lock of a served model never changes. A new
revision is a new profile.

**Open WebUI's Regenerate on the GLM pair.** TensorFold falls back to a
fixed seed when a request names none: three unseeded requests at temperature
0.6 returned one text, seeds 1/2/3 three texts, seed 1 twice the same text
(probed 2026-11-16). So Regenerate in WebUI, which re-sends the same request
without a seed, returned the same answer. `configure-webui.sh` (run by every
`systemctl --user restart openbeast`) installs the global Open WebUI filter
`agents/webui_functions/random_seed.py`, which adds a random seed to every
WebUI chat request without one. To apply it after a `git pull` without a
restart, run only that script; it touches no inference unit:

```bash
cd ~/openbeast && ./scripts/configure-webui.sh     # idempotent; "Random seed filter … already installed" on a re-run
```

Check it in Admin Panel → Functions ("Random Seed", on, global). A seed set
in a chat's Controls or a model's params still wins, so a pinned seed stays
reproducible. It is WebUI-only: opencode, the Mac client, the eval runner
and anything else on `:8000` / `:8443` still get TensorFold's fixed default
(`seed` in the request is the fix there). `WEBUI_RANDOM_SEED=false` in
`openbeast.conf` switches the filter off at the next run.

### G7. Rotating keys and secrets

| Secret | Rotate with | Notes |
|---|---|---|
| a device key | `./scripts/clients.sh rotate <id>` | hot-reloaded; give the device its new key |
| a lost device | `./scripts/clients.sh revoke <id>` | immediate |
| WebUI admin password | WebUI Settings → Account, then update `WEBUI_ADMIN_PASSWORD` if it is the configured admin | `systemctl --user restart openbeast` so `configure-webui.sh` uses it |
| HF token | replace `~/.config/openbeast/hf-token` (0600) | only used online |
| TensorFold / vLLM API key files | rewrite the 0600 file named in `spark.env`, restart all ranks | the recipe (v0.6.0) has no key |

**A key that was printed.** Rotate at once, then check both sides:

```bash
cd ~/openbeast && ./scripts/clients.sh rotate macbook     # on spark-1: the new key prints once
# on the device: write the new key straight into its 0600 file (on the Mac,
# ~/.config/openbeast/spark-hydra-gate.key), then from the device:
curl -s -o /dev/null -w '%{http_code}\n' https://spark-1.example.ts.net:8443/v1/models \
  -H "Authorization: Bearer $(cat ~/.config/openbeast/spark-hydra-gate.key)"   # 200 with the new key
```

The old key must now get 401 from the same call. `rotate` is hot-reloaded:
no restart of the command center is needed.

**Incident, 2026-11-17.** The Mac's gate key was printed into an agent
transcript: a BSD `sed` redaction that used `\|` alternation matched nothing
on macOS (BSD basic regexes have no `\|`), so the "redacted" output was the
raw key. The key was rotated the same minute with `clients.sh rotate
macbook`; the old key answers 401, the new one 200. Lessons, for anyone
(human or agent) handling secrets on these boxes:

- **Never print a secret to redact it afterwards.** Read keys from their
  0600 files inside the command that uses them (`$(cat …)`, as above,
  `--api-key-stdin <`, `--key-file`), so the value never reaches a terminal
  or a log.
- **Never redact with `sed` alternation.** `\|` is a GNU extension; BSD sed
  (macOS) silently treats it as a literal, matches nothing and passes the
  secret through. GNU and BSD also disagree on `-E`/`-r` and `\b`. If output
  must be filtered, use python (`re.sub`), which behaves the same on every
  box, and test the filter on a dummy value first.
- **Assume an agent transcript is a shared log.** It is kept, exported and
  sometimes published; a key that reached one is a leaked key. Rotate, do
  not argue.

### G8. When X fails: troubleshooting

Every row below was hit on the way to the live pair.

| Symptom | Cause | Fix |
|---|---|---|
| WebUI / SearXNG DOWN; `.run/stack.log`: "docker daemon not ready" | the systemd user manager started before the owner joined the `docker` group | reboot once; `systemd-run --user --wait --pipe docker info` proves it |
| `ssh spark-1` cannot resolve `spark-aaaa.local` | the short name still goes to NVIDIA Sync's mDNS name: mDNS right after a reboot, or away from home | point `spark-1` / `spark-2` at the tailnet names before the Sync `Include` ([F1](#f1-ssh-from-the-mac)); at home, `ssh -o HostName=192.0.2.153 spark-1` also works |
| `ssh spark-1`: "Permission denied (publickey)" right after editing `~/.ssh/config` | the Sync `Include` ended up inside a `Host` block, so it applies only to that host | put `Host *` on the line before the `Include` ([F1](#f1-ssh-from-the-mac)) |
| WebUI login works, but the model picker is **empty** (any device, any network); TensorFold's log shows `GET /v1/models … 401 - key=unauthenticated` at each login | the WebUI's **stored** connection key (its DB, not the env) is not the engine's key: compose's first-boot `not-needed` against a keyed engine | `./scripts/configure-webui.sh --sync-connection`, no restart ([E5](#e5-webui-auth-and-the-admin-account-before-publishing)); the watchdog does it by itself since 2026-11-25 |
| `ssh spark-1.example.ts.net` asks to trust a new host key | no `HostKeyAlias` | add `HostKeyAlias spark-aaaa.local` to that `Host` block |
| `ssh spark-1 cat ~/.config/openbeast/x`: "No such file" | the Mac's shell expanded `~` to `/Users/…` | quote the remote command: `ssh spark-1 'cat ~/.config/openbeast/x'` |
| ranks cannot reach each other | a firewall drops the peer on the fabric (ufw, if someone enables it without the fabric rules) | `spark-root-setup.sh` adds a ufw rule per Up link for that link's subnet; `spark-guard.sh` always accepts the fabric. ufw itself is **disabled** on DGX OS (`/etc/ufw/ufw.conf` `ENABLED=no`) and was never what blocked or protected anything here |
| after a reboot, ping and ssh over the fabric work but the pair hangs loading or mid-prefill | a fabric MTU mismatch: one Spark at 9000 (`spark-fabric-mtu.sh` staged and rebooted), the other still at 1500, so frames over 1500 bytes are dropped | `scripts/backends/spark-fabric-mtu.sh --status` on both; reboot the one still at 1500 (stage it first), or `--unstage` the other and reboot it; `--verify` ([B4](#b4-fabric-mtu-9000-spark-fabric-mtu)) |
| `nc -z <tailnet IP> 29551` succeeds from a laptop | rank 0's TCPStore binds `*:29551`, ufw is off, and Tailscale's `ts-input` accepts tailnet traffic first | `sudo scripts/backends/spark-guard.sh` on each Spark ([B3](#b3-firewall-spark-guard)) |
| `tensorfold capabilities` shows NCCL `found:false` | no libnccl2 | `spark-root-setup.sh` installs 2.28.9+cuda13.0 and holds it |
| `model-fetch --verify`: "unlocked file .cache/huggingface/…" | `hf download --local-dir` metadata | fixed: hidden paths are skipped by both lock and verify |
| `model-fetch --verify` / `--locate` exit 3 | no lock in this checkout | pull the commit with the lock, or `--verify --trust-first-use` for a local SOURCE |
| the recipe serves, but the lock "does not cover" it | the HF-cache snapshot lost its hard links (re-download, rename-save) | re-run the `stat` check (C2); re-link with `cp -al` and re-verify |
| a container engine on an offline worker tries to pull | `*_IMAGE_DIGEST` pin; `docker save/load` drops the RepoDigest | pin `*_IMAGE_ID` instead (`sync-image` prints the line) ([H4](#h4-container-images)) |
| `TENSORFOLD_ENGINE=container` fails offline | it pip-installs TensorFold from GitHub and deps from PyPI at every start | use the native engine (default) or the recipe; or, on a connected box, build an image with TensorFold at `TENSORFOLD_REF` and its locked deps installed, carry it with `spark-cluster.sh sync-image` / `save-image`, pin `TENSORFOLD_IMAGE_ID` and set `TENSORFOLD_IMAGE_PREBUILT=true` |
| box freezes / ssh hangs under load | unified memory exhausted (it freezes rather than OOMs) | keep `KV_POOL_GIB` / `MEMORY_RESERVE_GIB` as in D1; watch `Unified memory` in healthcheck ([G4](#g4-memory-headroom-and-the-gb10-stack-cap)) |
| load average in the hundreds or thousands, hundreds of `mstflint -d 0000:01:00.0 q` in D state (`ps -eo stat,comm \| awk '$1 ~ /^D/' \| sort \| uniq -c`), `journalctl -k -b` shows an oops in `mst_ioctl [mstflint_access]`, `/proc/sys/kernel/tainted` has bit 128 set; the dashboard raises `kernel`, `dstate` and `load` | NVIDIA's hourly OTA check (`dgx-dashboard-admin` → `/opt/nvidia/spark-ota-check/check_ota_status.py` → `mstflint q`, 13 times an hour) hit a kernel oops in `mstflint_access`. The dead ioctl holds the device lock, so every later `mstflint` sleeps in D state (40 an hour, unkillable). They use no CPU and about 180 KB of kernel memory each ([report](reports/SPARK1_SLOWDOWN-2026-11-25.md)) | [G9](#g9-mstflint_access-is-blacklisted-on-both-sparks): blacklist the module (sudo, two lines), then reboot that Spark (only a reboot frees D-state processes; the shutdown can take ~8 min). Run the G9 post-reboot check |
| pair stops answering mid-stream, `/health` still `ok` | a stalled collective | `TF_GLM_MULTI_WATCHDOG_EXIT=1` makes the rank exit so the unit restarts both; healthcheck's liveness check flags it |
| `:443` not published after `setup-tailscale.sh` | the running WebUI still had auth off | `systemctl --user restart openbeast`, then re-run `setup-tailscale.sh` ([E5](#e5-webui-auth-and-the-admin-account-before-publishing)) |
| `:8443` answers 401 | no device key, or a revoked one | `clients.sh list`; give the client its key |
| Regenerate in Open WebUI returns the same answer, word for word | TensorFold uses a fixed seed when the request names none | `./scripts/configure-webui.sh` installs the random seed filter; check Admin Panel → Functions → "Random Seed" is on and global, and `WEBUI_RANDOM_SEED` is not `false` ([G6](#g6-updating)) |
| GLM answers with no reasoning (no "Thought for…" block in WebUI, no `reasoning_content` from :8443) | `INFERENCE_THINKING` unset, the gate not restarted since it was set, the WebUI filter off, or the client sent `enable_thinking: false` / another thinking control | the local `/gate/health` must say `"thinking_default":"on"` (else `systemctl --user restart openbeast`); Admin Panel → Functions → "Thinking Default" on and global (`./scripts/configure-webui.sh`); check the client's own params ([E2a](#e2a-recommended-serving-configuration-from-v5)) |
| opencode on the Mac lost `openbeast-tools` (or another server) | a v1 `mcp.<name>` entry next to v2 `mcp.servers.<name>`: v2 does not merge them | move everything under `mcp.servers`, drop `enabled` ([F3](#f3-what-the-client-writes-into-opencode)); `setup-client.sh` does this itself now |
| `tests/test_scripts.sh` failures on a copy without `.git` (7 seen on spark-2) | some suites need a git checkout | run from a git checkout |
| shell suites fail on the Mac but pass on a Spark | BSD vs GNU tools (most shell suites are GNU-only; `test_skill_import.sh` showed 5 BSD-only failures on 2026-11-15; `test_engines.sh` is portable since 2026-11-18) | run shell suites on a Spark ([SELF_DEVELOPMENT.md](SELF_DEVELOPMENT.md) 3.2, "Tests") |
| `python3 -m pytest` says no module | no pytest for that python (none on spark-1 or the Mac's default python; spark-2 has `~/obvenv`, 2026-11-18) | `source ~/obvenv/bin/activate` on spark-2, the eval venv on the Mac, or build the hash-pinned test venv ([H7](#h7-test-and-language-toolchains)) |
| opencode on spark-2 cannot reach the model | the `opencode-model-link` tunnel is down (spark-1 rebooting, fabric down) | `systemctl --user status opencode-model-link` on spark-2; it retries every 10 s by itself |
| `bootstrap.sh` offline asks for `bundle.sh build` "on a connected box" | the bundle must be built for the **target's** platform | build it on an online Spark (aarch64, same overlay2 store) ([H6](#h6-the-command-center-wheels-and-compose-images)) |
| web tools stall instead of refusing in a spawned agent | `agents/tools.py` (era-hashed) has no island guard; only `mcp_server.py` does | expected (BEAST_ISLAND "Known limits"); web_search is bounded at 15 s, fetch at 45 s |

### G9. `mstflint_access` is blacklisted on both Sparks

Since 2026-11-25, `/etc/modprobe.d/openbeast-blacklist-mstflint.conf`
holds the two lines below. Both Sparks have it: spark-1 verified after its
2026-11-25 17:16 reboot, spark-2 applied and not loaded after the
2026-12-04 reboot. A fresh install adds it to both
(`spark-root-setup.sh` step 5/5).

```
blacklist mstflint_access
install mstflint_access /bin/false
```

Why: the module (from the kernel package `linux-modules-7.0.0-1025-nvidia`,
loaded at boot by `nvidia-mstflint-loader`'s
`/etc/modules-load.d/nvidia-mstflint.conf`) oopsed on spark-1 on 2026-11-24
00:10. NVIDIA's DGX Dashboard admin service runs an OTA check every hour
(at :09 after its start), and that check calls `mstflint -d 0000:01:00.0 q`
13 times. After the oops, each call left one process stuck in D state: 1,640
of them by the next day, with the load average at about 1,642
([report](reports/SPARK1_SLOWDOWN-2026-11-25.md)). Spark-2 runs the same
module and the same check.

What still works: everything OpenBeast does (nothing in the repo uses
`mstflint`), RoCE, mlx5 and NCCL (none depends on the module), and NVIDIA's
OTA check (it skips the ConnectX row when `mstflint` reads nothing). Without
the module, `mstflint` falls back to sysfs config space, and Secure Boot's
lockdown (`integrity`) refuses that at once, so nothing hangs. What does
not work: flashing ConnectX-7 firmware (`nvidia-spark-mlnx-firmware-manager`,
or an OTA that updates the CX-7). Undo the blacklist for that update only.

```sh
# apply (no reboot needed while lsmod shows the module unused; avoid :09-:12 past the hour)
printf "blacklist mstflint_access\ninstall mstflint_access /bin/false\n" | sudo tee /etc/modprobe.d/openbeast-blacklist-mstflint.conf >/dev/null
sudo modprobe -r mstflint_access          # or reboot, if processes are stuck on it (then only a reboot works)
# undo, for a CX-7 firmware update only, then apply again
sudo rm /etc/modprobe.d/openbeast-blacklist-mstflint.conf && sudo modprobe mstflint_access
```

The check after any reboot, on each Spark:

```sh
lsmod | grep -c mstflint_access          # 0
pgrep -c mstflint                        # 0
cat /proc/loadavg                        # single digits
cat /proc/sys/kernel/tainted             # 4096 (O: the out-of-tree nvidia modules); +128 = an oops since boot
grep SUnreclaim /proc/meminfo            # ~1.1-1.3 GB on spark-1 after boot
systemctl is-failed systemd-modules-load # not "failed": the blacklisted module is skipped quietly
sed 's/\x1b\[[0-9;]*m//g' /var/log/dgx-dashboard-admin.log | grep refreshUpdatesCache | tail -2   # starting -> completed within ~2 min
```

The dashboard watches for this: the `kernel` alert (taint bit 128), `dstate`
(processes in D state, naming the most common command), `load` (load above
8 per CPU) and `memtrend` (MemAvailable falling over 6 h).

### G10. OS updates: `spark-os-update`

DGX OS on a Spark is Ubuntu 24.04 plus NVIDIA's repositories, and it updates
through apt. `scripts/backends/spark-os-update.sh` is the one way OpenBeast
applies those updates: one Spark per run, the worker before the head, from
the box or over ssh. Tests: `tests/test_spark_os_update.sh`.

Do not run `sudo apt upgrade` over ssh on a serving Spark. Four things go
wrong, and the script exists to prevent each:

| What a plain upgrade does | What it breaks | What the script does |
|---|---|---|
| replaces the NVIDIA userspace libraries under a loaded kernel module | every **new** GPU process fails with "Driver/library version mismatch" until the reboot: a rank that restarts cannot come back | the driver is only in the `full` tier, which refuses while anything computes on the GPU |
| upgrades tailscale, which restarts `tailscaled` | the ssh session running apt dies, and dpkg is left half configured | `apply` runs as a systemd unit, detached from the session |
| lets `needrestart` restart services, docker among them | every container stops | `NEEDRESTART_SUSPEND=1`: nothing is restarted |
| leaves no record | nothing to roll back to | the package list before and after is kept, and `rollback-plan` prints the downgrade |

It also never removes a package (`--no-remove`; it refuses first if apt
wants to), keeps every changed config file as it is (`--force-confold`),
leaves held packages held (`libnccl2`) and fails the run if a hold moved.

**Classes and tiers.** Every package apt would touch is put in a class:

| Class | What | Tier |
|---|---|---|
| `quiet` | libraries and tools nothing here is built on (OpenSSL, util-linux, Mesa, WebKit, git…) | `quiet` and `full` |
| `driver` | NVIDIA userspace, the prebuilt kernel modules, firmware blobs, NCCL, CUDA | `full` only |
| `kernel` | kernel images, modules, headers, `linux-firmware` | `full` only |
| `container` | docker, containerd, the NVIDIA container toolkit | `full` only |
| `boot` | grub, shim, initramfs tooling, fwupd | `full` only |
| `platform` | NVIDIA's DGX and Spark packages (`dgx-*`, `nvidia-spark-*`, `nv-*`) | `full` only |
| `system` | tailscale, ssh, NetworkManager, systemd, udev, dbus, the RDMA stack, libc, the system Python | `full` only |

- `apply --tier quiet` is for security fixes between windows. It may run
  while the pair serves: a running process keeps the library it loaded, and
  a rank in a container has its own userspace.
  Before it changes anything it asks apt to simulate exactly that package
  list and refuses if apt would touch one package outside the class or
  install a new one. The system Python is not in this tier, because the
  command center and a native TensorFold rank run on it.
- `apply --tier full` is the maintenance window: everything, by
  `dist-upgrade`. It refuses while any process computes on the GPU.
- Neither reboots. `reboot` is its own command and has the same GPU check.

**Commands.** `plan`, `verify`, `status` and `rollback-plan` need no root and
change nothing.

```bash
B=~/openbeast/scripts/backends/spark-os-update.sh
$B plan                       # what would change, by class; whether the quiet tier is clean; GPU in use or not
sudo $B refresh               # apt-get update, nothing else (apt also refreshes its lists daily by itself)
sudo $B apply --tier quiet    # or: --tier full
$B status                     # is a run going, how the last one ended, the end of its log
sudo $B reboot                # refuses while the GPU is in use or an update is running
$B verify                     # after an update or a reboot; exit 1 when a check fails
$B rollback-plan              # the downgrade command for the last run; prints only
```

`plan` on the pair on 2026-12-02 (while it served; nothing was applied):

```
spark-os-update plan: spark-aaaa, kernel 7.0.0-1025-nvidia, driver module 580.178.04

  184 packages would change:
    quiet      133   (apply --tier quiet)
    driver      21   nvidia-driver-580-open libnvidia-extra-580 libnvidia-common-580 nvidia-utils-580 libnvidia-gl-580 libnvidia-fbc1-580 …
    container    4   nvidia-container-toolkit nvidia-container-toolkit-base libnvidia-container-tools libnvidia-container1
    system      26   python3.12-venv libpython3.12t64 python3.12 libpython3.12-stdlib python3.12-minimal libpython3.12-minimal …
  new packages: nvidia-firmware-580-580.196.07
  quiet tier check: apt would touch nothing outside it
  held, never touched: libnccl2

  the GPU is in use (apply --tier full and reboot would refuse now):
    …, 108147 MiB, tensorfold-native
  containers running: dsv41-1017-exl3-tf open-webui searxng
  free on /: 1977 GiB
  firmware: fwupd offers nothing

VERDICT: 184 updates. 133 can go in the quiet tier; the rest need a window with inference down and a reboot
```

What was pending that day: the driver 580.178.04 → 580.196.07, the NVIDIA
container toolkit 1.20.1 → 1.20.2, tailscale 1.104.7 → 1.106.3, systemd, and
about 130 Ubuntu security and bug-fix updates. No new kernel, no firmware,
and no newer DGX OS release package (`dgx-release` 7.6.0 was already the
newest offered). spark-2 showed 181 packages (the same set less three).

**What a run records.** `/var/lib/openbeast-os-update/runs/<time>/`, readable
without root, with `last` pointing at the newest:

| File | What |
|---|---|
| `before.tsv`, `after.tsv` | every package and version, before and after |
| `changes.tsv` | package, old version, new version (`-` for a newly installed one) |
| `holds.before`, `holds.after` | `apt-mark showhold` |
| `meta`, `result` | tier, start, kernel, driver module; apt's exit code, finish, `reboot_needed`, `holds_ok` |
| `apt.log` | apt's whole output |

#### Driving it from another machine, with no password

`apply`, `refresh` and `reboot` need root, and sudo on the Sparks asks for a
password, so an agent over ssh cannot run them. One step, run once on each
Spark by its owner, changes that:

```bash
sudo ~/openbeast/scripts/backends/spark-os-update.sh install-remote
```

It copies the script to `/usr/local/sbin/openbeast-spark-os-update` (owned by
root, so nobody else can change what sudo runs) and writes
`/etc/sudoers.d/openbeast-os-update`, checked by `visudo` first, with four
exact commands and no wildcard:

```
<user> ALL=(root) NOPASSWD: /usr/local/sbin/openbeast-spark-os-update refresh
<user> ALL=(root) NOPASSWD: /usr/local/sbin/openbeast-spark-os-update apply --tier quiet
<user> ALL=(root) NOPASSWD: /usr/local/sbin/openbeast-spark-os-update apply --tier full
<user> ALL=(root) NOPASSWD: /usr/local/sbin/openbeast-spark-os-update reboot
```

What that grants: whoever can ssh in as that user can install the updates the
box's own signed repositories offer, and reboot it, each only when the
script's checks allow. It does not grant a root shell, another apt command, a
downgrade or `install-remote` itself. The script ignores its test seam and
fixes its own `PATH` when it runs as root, so the caller cannot redirect it.
The copy does not follow the repository: after the script changes, run
`install-remote` again. `sudo … uninstall-remote` removes both files.

Then, from the Mac or any tailnet device:

```bash
ssh spark-2 /usr/local/sbin/openbeast-spark-os-update plan
ssh spark-2 sudo -n /usr/local/sbin/openbeast-spark-os-update apply --tier quiet
ssh spark-2 /usr/local/sbin/openbeast-spark-os-update status
```

Without `install-remote`, the owner types the password once per command:
`ssh -t spark-2 'sudo ~/openbeast/scripts/backends/spark-os-update.sh apply --tier quiet'`.
Keep the quotes: without them the local shell expands `~` to the home
directory of the machine you type on, and sudo on the Spark answers
`command not found` (happened from the Mac on 2026-12-03).
The script is one file with no dependency on the rest of the repository, so
on a Spark whose checkout is behind it can be copied over alone.

#### The window: a full update of the pair

`U` below is the script (the installed copy with `sudo -n`, or the checkout with `sudo`).

1. **Read the plan on both** (any time before): `U plan`. Stop if it shows
   `!! apt wants to REMOVE`, a new `kernel` or `boot` class you did not
   expect, or `platform` packages: read what they are first.
2. **Make sure nobody is using the pair.** The same check as
   [G6](#g6-updating) step 1 (`slots.busy`). A job running through the gate
   loses its work when inference stops.
3. **Stop inference, on spark-1:** `~/.local/bin/beast-spark down`. The
   selection stays, so the same model comes back at boot. `U plan` on both
   must now say `nothing computes on the GPU`.
4. **The worker first, as the canary (spark-2):**
   ```bash
   U refresh
   U apply --tier full        # returns at once; the run is a unit
   U status                   # repeat until it shows a result: rc=0, holds_ok=1
   U reboot
   # wait for ssh, then:
   U verify                   # must end "VERIFY: passed"
   ```
   If the session drops in the middle (tailscale was upgraded), log in again
   and run `status`: the run went on without you.
5. **If the worker's `verify` fails, stop.** The head is untouched and still
   on the old driver. `U rollback-plan` on the worker prints the downgrade;
   run it by hand, reboot, `verify`. Then `beast-spark up` on spark-1 brings
   the pair back as it was.
6. **The head (spark-1):** the same five commands. Its reboot starts the
   command center and the selected model by themselves (the units are
   enabled; rank 1 on the worker is started from here over ssh).
7. **Check the pair**, on spark-1 once the model has loaded:
   ```bash
   U verify
   ~/openbeast/scripts/healthcheck.sh
   ~/openbeast/scripts/backends/spark-fabric-mtu.sh --status     # 9000 on the fabric ports, both Sparks
   ~/openbeast/scripts/backends/spark-guard.sh --status          # rules: current
   ```
   and the reboot checks of [G9](#g9-mstflint_access-is-blacklisted-on-both-sparks)
   on each (the blacklist in `/etc/modprobe.d` is a config file, and the
   update keeps config files as they are).

Both Sparks should end on the same driver. For the minutes between steps 4
and 6 they differ; nothing serves then.

#### Rolling back

`rollback-plan` reads the last run's `changes.tsv`, asks apt which of the old
versions a repository still offers, and prints one `apt-get install
--allow-downgrades pkg=version …` line for those, plus the ones that are gone.
It only prints: a downgrade is a decision, so a person runs it, with inference
down, and reboots if the driver or kernel is in it. On 2026-12-02 the old
driver (580.178.04) was still offered by `noble-security`. Ubuntu drops superseded versions from
`noble-updates` over time, so a rollback is surest right after the update.
Past that, the fallback is the golden image and overlay of
[SPARK_BACKUP_RESTORE.md](SPARK_BACKUP_RESTORE.md).

#### What it does not do

- **Firmware** (UEFI, the embedded controller, ConnectX-7). `plan` reports
  what `fwupdmgr` offers. Apply it at the box, with a screen: a failed flash
  is not something to recover over ssh. A ConnectX-7 update also needs the
  [G9](#g9-mstflint_access-is-blacklisted-on-both-sparks) blacklist lifted for
  its duration.
- **A release upgrade** (`do-release-upgrade` to a new Ubuntu). Not unattended.
- **Unattended upgrades.** They are not installed on DGX OS and this does not
  add them: every run is started by someone.
- **tailscale alone, between windows.** tailscale is in the `system` class,
  so only the full tier moves it, and the sudo rule has no command for one
  package. To take a tailscale release while the pair serves, its owner runs
  `ssh -t spark-N 'sudo tailscale update --yes'` on each Spark. That restarts
  tailscaled: every tailnet connection to that Spark drops for a few seconds
  (the ssh session hangs; log in again), and a request in flight through the
  gate on spark-1 can fail. Done that way on 2026-12-03 (1.104.7 → 1.106.4),
  with the model loaded throughout. Both Sparks have tailscale's own
  auto-update on, which arrives on its own schedule.
- **The model, the engine, OpenBeast itself.** Those are [G6](#g6-updating).
- **Offline.** `plan`, `verify`, `status` and `rollback-plan` work with no
  network (the plan is then as old as the package lists, and says so past two
  days). `apply` needs the repositories, or every .deb already in
  `/var/cache/apt/archives`. The two packages OpenBeast itself installs are
  carried as in [H3](#h3-debs-libnccl2-and-tailscale); note that an update
  moves tailscale past the version pinned there, which matters only for a
  reinstall from those .debs.

**The first real window, 2026-12-03 and 2026-12-04.** `install-remote` on
both, then the quiet tier while the pair served (145 packages on spark-2, 147
on spark-1; the model stayed loaded and the container stayed up). The next
day, with inference down: the full tier on spark-2 (52 packages, about four
minutes), reboot, `VERIFY: passed`; then the same on spark-1 (50 packages).
Both ended on driver 580.196.07 with `libnccl2` still held, and spark-1's
boot brought the command center and the selected model back by itself;
`healthcheck.sh` showed all services healthy and a completion answered.

One fault showed up and is fixed: after the driver upgrade `nvidia-smi`
fails with `Driver/library version mismatch` until the reboot, and `reboot`
read that line as a process on the GPU and refused. It now falls back to the
processes holding `/dev/nvidia-uvm` open. A Spark whose root copy predates
that fix needs `install-remote` again.

Not verified: `rollback-plan`'s downgrade command has never been run, and
`uninstall-remote` has run only against fakes.

---

## H. Fully offline operation

### H1. Two switches, and what keeps working

| Switch | Meaning | Effect |
|---|---|---|
| `ISLAND=auto` (default) / `force` (`./start.sh -d --offline`) | runtime: "the internet just went away" | `web_search` / `fetch` (MCP + `:3001`) refuse at once; WebUI in `OFFLINE_MODE`; compose `--pull never` when islanded at launch; healthcheck excuses an offline Tailscale ([BEAST_ISLAND.md](BEAST_ISLAND.md)) |
| `OFFLINE=true` in `openbeast.conf` (env `OPENBEAST_OFFLINE`) | install: "this box never has internet" | `bootstrap.sh`, `update.sh`, `engine.sh update`, `model-fetch.sh`, `apps.sh refresh` refuse the network up front and say what to stage instead |

**What keeps working offline:**

- **Inference** works: the recipe runs with `PREPARE=0` and `HF_HUB_OFFLINE=1`,
  and everything is local.
- **The whole command center** works except the web: WebUI, tools, agents,
  skills, files, beast-chat, beast-artifact, beast-gate, beast-slot.
- **opencode on both Sparks** (v2.3.2, since 2026-11-18) talks to
  `127.0.0.1:8000` directly, spark-2 through its `opencode-model-link` ssh
  tunnel over the fabric. No gate, tailnet or LAN in the path, so it works
  with everything outside the pair down. It has no OpenBeast MCP tools yet
  ([SELF_DEVELOPMENT.md](SELF_DEVELOPMENT.md#opencode-on-the-sparks)).
  opencode on the Mac in client mode (F2) keeps working over the LAN or the
  tailnet.
- **`./agent.sh`** works on spark-1.
- **`language_reference`, `platform_docs`, `scripts/docs.sh search`** work
  against what is mirrored.
- **beast-ark** works: `verify`, `restore` and `serve` an ark drive (H8a,
  [BEAST_ARK.md](BEAST_ARK.md)).
- **The tests** work (hermetic).
- **The tailnet** keeps working wherever the LAN still routes between devices.
  Tailscale needs its coordination server to set up new paths, so existing
  direct connections are the ones that survive.

What does not work: `web_search` (refused), `fetch` (refused), WebUI's built-in
Web Search toggle (empty results), Hub downloads, image pulls, apt, pip from an
index, `git pull` from GitHub.

### H2. The repo

`git bundle` carries the whole history; a plain copy of a checkout works too:

```bash
git -C ~/openbeast bundle create /media/usb/openbeast.bundle --all     # online box
git clone /media/usb/openbeast.bundle ~/openbeast                      # closed box
git -C ~/openbeast log --oneline -1                                     # the commit you expect
```

For **developing** offline (branches, review, merge, and the sync back to
GitHub), the Sparks share a bare hub repository on spark-1,
`~/git/openbeast.git`, with an offline trunk `offline/main`:
[SELF_DEVELOPMENT.md §11](SELF_DEVELOPMENT.md#11-developing-with-github-unreachable).
The hub exists since 2026-11-18; refresh its `main` from GitHub before
relying on it offline (SELF_DEVELOPMENT.md 11.2, "Keep it fresh").

### H3. .debs: libnccl2 and tailscale

On a Spark that can reach apt's repos (apt checks the repo signatures as it
downloads):

```bash
mkdir debs && cd debs && apt-get download libnccl2=2.28.9-1+cuda13.0 tailscale=1.104.7 && cd ..
~/openbeast/scripts/backends/spark-root-setup.sh --check-debs debs        # no root: sha256 vs the pins -> "OK: debs holds the pinned .debs"
sudo ~/openbeast/scripts/backends/spark-root-setup.sh spark-N --debs debs --guard   # on the closed Spark
```

A `.deb` given by path skips apt's signature check. So `--debs` installs only
those exact versions, and only if each matches the sha256 pinned in the script
(`NCCL_DEB_SHA256`, `TS_DEB_SHA256`, taken from the signed repo indexes). A
newer tailscale means bumping `TS_DEB_VERSION` / `TS_DEB_SHA256` there
(`apt-cache show tailscale=<V> | grep SHA256`). A closed box cannot finish
`tailscale up` without a route to the coordination server. The script says so
and continues; re-run it once there is a route.

### H4. Container images

**The recipe image** is `tensorfold-glm53:v0.6.0`, ID
`sha256:ead0174052ac16b07d98fba9b68e7d7101b1e1db5c0ccdbde62f41ccf229c647`. The
recipe checks it by **tag**, so `docker load` satisfies it:

```bash
docker save tensorfold-glm53:v0.6.0 | ssh 10.100.216.2 docker load      # spark-1 -> spark-2 over the fabric
docker save -o tensorfold-glm53-v0.6.0.tar tensorfold-glm53:v0.6.0 && sha256sum tensorfold-glm53-v0.6.0.tar   # to a stick
docker load -i tensorfold-glm53-v0.6.0.tar                                    # on the closed Spark
docker image inspect -f '{{.Id}}' tensorfold-glm53:v0.6.0                     # must print the ID above
```

The ID compares across the Sparks because both use the same classic overlay2
store. `scripts/bundle.sh` explains why it would not compare across store kinds.

<a id="h4-the-defaults-image"></a>**The default's image** (DeepSeek-V4.1-Flash-1214-DERISKED on Mia's 1214
recipe v1.6.1) is `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562`. Building it needs GitHub (xgrammar,
libjpeg-turbo and libwebp: [the 1214 recipe](#deepseek-v41-flash-1214-mias-1214-recipe)), so offline it is
carried in, the same way as the GLM image. The recipe also checks it by **tag**, and
the tag is a content hash (`config.sh`'s `image_hash()` over `zig/patches-upstream/*.patch`, `zig/Dockerfile`
and the TensorFold ref), so a loaded image with that tag is the one `prepare.sh` would have built, and it
builds nothing:

```bash
I=tensorfold-dsv41:dsv41-mul1-tp2-84df67098562
docker save "$I" | ssh spark-2 docker load                                        # spark-1 -> spark-2
docker save -o dsv41-1214d-84df67098562.tar "$I" && sha256sum dsv41-1214d-84df67098562.tar   # on a connected box, to a stick
docker load -i dsv41-1214d-84df67098562.tar                                       # on each closed Spark
docker image inspect -f '{{.Id}}' "$I"                                            # the same ID on both Sparks and the source
cd ~/openbeast-recipes/dsv41-1214d-mia && bash -c 'source scripts/config.sh; echo "$IMAGE"'   # must print $I
```

The backup overlay carries it too (its `tensorfold-dsv41:*` image line, [SPARK_BACKUP_RESTORE.md
§1](SPARK_BACKUP_RESTORE.md#1-what-one-spark-holds)). Keep the recipe rollback's image beside it
(`...-d8a2bd6625aa`, `f8a3630`, v1.5.2). Its ID is not recorded in the repo: record the `sha256sum` of
the tar with the drive. The offline load and prepare are VERIFY ON HARDWARE.

**OpenBeast's container engines** (`spark-node.sh` with vLLM or container
TensorFold): `docker save | docker load` keeps an image's ID but drops its
RepoDigest. A digest pin (`*_IMAGE_DIGEST`) would therefore make an offline
worker try a registry pull. **Pin by ID instead:**

- `VLLM_IMAGE_ID` / `TENSORFOLD_IMAGE_ID` in `spark.env` win over a digest.
- The container runs as `sha256:<id>`; docker never pulls an ID.
- `spark-cluster.sh sync-image IMAGE` prints the exact line to pin.
- `save-image IMAGE FILE` writes the image to a file for a cluster with no
  registry at all.

The container TensorFold engine still needs GitHub and PyPI at every start, so
it is not offline-capable. The native engine is.

### H5. Native TensorFold and the engine plane

On any connected box, the Mac included:

```bash
scripts/backends/tensorfold/install-native.sh --version 1.2.10 --stage tf-1.2.10                       # stages linux-aarch64 by default
scripts/backends/tensorfold/install-native.sh --version 1.2.10 --from tf-1.2.10 --platform linux-aarch64   # on the Spark
# --from computes the archive name from --version: without it, it looks for the
# default release (1.3.4) and refuses a folder staged for another one.
# The ark holds both releases, each as three archives with their signed .sha256 files:
# entry tensorfold (1.3.4, the default) and entry tensorfold-1.2.10 (the Sparks' release,
# pinned by the GLM and MiniMax recipes). From an ark drive, with no network:
#   ./scripts/ark.sh fetch --to /media/usb/ark --only tensorfold-1.2.10      # online, once
#   install-native.sh --version 1.2.10 --platform linux-aarch64 \
#     --from /media/usb/ark/files/tensorfold-1.2.10/1.2.10/linux-aarch64       # on the Spark
#   (1.3.4: --version 1.3.4 --from /media/usb/ark/files/tensorfold/1.3.4/linux-aarch64)
#   (1.3.3, entry tensorfold-1.3.3, the Hy4 EXL3 recipe's: --version 1.3.3
#     --from /media/usb/ark/files/tensorfold-1.3.3/1.3.3/linux-aarch64)
# install-native.sh re-checks the sha256 and the ed25519 signature, then SHA256SUMS inside.
# or through the engine plane, which also pins and records history:
scripts/engine.sh stage tensorfold --version 1.2.10 --platform linux-aarch64 /media/usb/tf
scripts/engine.sh install tensorfold --from /media/usb/tf
```

Both ends verify:

- The `.sha256` must name exactly `tensorfold-<V>-linux-aarch64.tar.gz`.
- Its ed25519 signature is checked against the vendored key. That needs
  OpenSSL ≥ 3 or python3 `cryptography`. On macOS the script finds Homebrew's
  `openssl@3` itself; LibreSSL and OpenSSL 1.1 cannot check ed25519.

Under `OFFLINE=true`, `engine.sh update` without `--from` refuses and says why.

### H6. The command center: wheels and compose images

`./bootstrap.sh` needs PyPI and the compose images. `scripts/bundle.sh build`
packs both, but for the **build host's** platform and image store. A bundle
built on the Mac holds macOS wheels and fails on a Spark. Build it **on a Spark
while it is online** (aarch64, the same overlay2 store) and keep it:

```bash
./scripts/bundle.sh build ~/openbeast-bundle      # on spark-1, online
./scripts/bundle.sh sign  ~/openbeast-bundle --key ~/.ssh/openbeast-bundle   # optional; prints the allowed-signers line
./scripts/bundle.sh verify  ~/openbeast-bundle [--key ~/.config/openbeast/allowed-signers]   # on the closed Spark
./scripts/bundle.sh install ~/openbeast-bundle [--key …]                                     # same commit as the build
echo 'OFFLINE=true' >> ~/openbeast/openbeast.conf
./bootstrap.sh --no-start && ./scripts/doctor.sh  # doctor says "serves offline" vs "can be maintained offline"
```

Off a Spark, only the wheels can be cross-built:

1. Run `./scripts/pydeps.sh wheelhouse wheels-spark` with the manylinux aarch64
   flags it prints. One `--platform manylinux_2_39_aarch64` alone misses cffi.
2. On the Spark, run `./scripts/pydeps.sh install --from wheels-spark`.

The lock never travels with the wheels. `install --from` accepts only the
checkout's committed lock, or one vouched for with `--lock-sha256`.

The compose images still have to come from a Spark-side `docker save`. They are
multi-arch at the pinned digests, so a connected Spark pulls the arm64 ones.
`bundle.sh install` rewrites the compose references to the loaded content IDs
and keeps a `.pre-bundle` copy.

`bootstrap.sh`'s OFFLINE message ("bundle.sh build on a connected box") does
not say the box must be aarch64. That is a known issue below.

### H7. Test and language toolchains

**pytest.** It is not in `agents/requirements.lock`, and neither spark-1's
`python3` (3.12.3) nor the Mac's default `python3` has it. The hash-pinned CI
closure is `.github/ci-requirements/test.txt`. This recipe was verified on the
Mac with python 3.12 on 2026-11-15 (95 tests passed). On a Spark it is the same
commands with `/usr/bin/python3`.

```bash
python3.12 -m venv ~/.venvs/openbeast-test
~/.venvs/openbeast-test/bin/python -m pip install -q --require-hashes -r ~/openbeast/agents/requirements.lock
~/.venvs/openbeast-test/bin/python -m pip install -q --require-hashes --no-deps -r ~/openbeast/.github/ci-requirements/test.txt
# offline: fill a wheelhouse online with the same files, then install with --no-index --find-links DIR
python3 -m pip download --require-hashes --no-deps -r .github/ci-requirements/test.txt -d wheels-test   # VERIFY ON HARDWARE for aarch64
```

**zig 0.16.** Nothing in the stack downloads a zig *compiler*. For
`language_reference` and the zig eval variants on a Spark, install it by hand,
pinned like CI's: `zig-aarch64-linux-0.16.0.tar.xz`, sha256
`ea4b09bfb22ec6f6c6ceac57ab63efb6b46e17ab08d21f69f3a48b38e1534f17` (ziglang.org
index, read 2026-11-13). `lang-library.sh acquire zig` fetches the x86_64
tarball on any host, and that is fine: it is read as a std-source corpus, never
executed. No zig is installed on either Spark today (checked 2026-11-16).
The simplest pinned route, online or offline, is beast-ark
([H8a](#h8a-beast-ark-the-rest-of-the-software-on-a-drive)): its zig 0.16.0
entry carries that same sha256 plus the minisign signature, and
`ark restore zig --from DRIVE` puts it in `~/.local/opt/zig-0.16.0` with a
link in `~/.local/bin`. By hand, online:

```bash
cd /tmp && curl -fL -C - -O https://ziglang.org/download/0.16.0/zig-aarch64-linux-0.16.0.tar.xz   # 51 MB; shows progress, resumes
echo 'ea4b09bfb22ec6f6c6ceac57ab63efb6b46e17ab08d21f69f3a48b38e1534f17  zig-aarch64-linux-0.16.0.tar.xz' | sha256sum -c -
mkdir -p ~/.local/opt ~/.local/bin && tar -xJf zig-aarch64-linux-0.16.0.tar.xz -C ~/.local/opt
ln -sfn ~/.local/opt/zig-aarch64-linux-0.16.0/zig ~/.local/bin/zig && ~/.local/bin/zig version   # 0.16.0
```

Done on spark-1 on 2026-12-04. Two things from that run: ziglang.org served
the tarball at about 50 KB/s (17 minutes), which with curl's `-s` looked like
a hang, so the command above shows progress and resumes; and `~/.local/bin`
is not on the PATH of a non-interactive ssh session there, so call zig by its
full path from one. Not verified: whether the command center's services have
it on theirs.

**Rust, Go, clang.** beast-ark carries them pinned and checked: `go` 1.27.4,
`rust` 1.100.0 (`install = "manual"`: `restore` prints the installer path,
[BEAST_ARK.md](BEAST_ARK.md) §8.2) and `llvm` 23.1.5 (clang, lld). Restore
them from a drive the same way, online or offline. None is installed on
either Spark today: they have gcc / g++ 13.3 only. A Spark needs them only
for `language_reference` on those languages or to run eval validators
locally; the harness host needs them for every run
([F6](#f6-the-eval-harness-host-benchmarking-the-pair)).

**The language library** (`scripts/lang-library.sh acquire | check | list |
verify`) lives outside git. Acquire it online and copy `lang-library.sh where`'s
directory.

### H8. beast-docs mirror

```bash
./scripts/docs.sh sync swiftui --max-pages 300 --accept-terms   # online box
# the stack's own tools: what the local model needs to work on OpenBeast offline (about 75 minutes in all)
for s in opencode llama-cpp vllm comfyui fastapi open-webui mcp docker hf-hub searxng; do ./scripts/docs.sh sync "$s"; echo "== $s rc=$?"; done
./scripts/docs.sh sync dgx-spark --accept-terms                  # NVIDIA's guide: read its terms first (BEAST_DOCS.md §2.5)
./scripts/docs.sh pack mirror.tar.gz                             # writes mirror.tar.gz + mirror.tar.gz.sha256
scp mirror.tar.gz mirror.tar.gz.sha256 spark-1.example.ts.net:
ssh spark-1.example.ts.net 'cd ~/openbeast && ./scripts/docs.sh unpack ~/mirror.tar.gz && ./scripts/docs.sh status'
```

The loop goes on after a failed source and prints each exit code: a sync
resumes where it stopped, so one bad source should cost only itself. (It
used to `|| break`. On 2026-12-04 `comfyui` crashed on a link with a space
in it and the five sources after it never ran; the crash is fixed, see
[BEAST_DOCS.md](BEAST_DOCS.md).)

**On a Spark that is online, skip the tarball**: run the same `sync`
commands in `~/openbeast` on the Spark, detached, since they take over an
hour:

```bash
cd ~/openbeast && nohup bash -c 'for s in opencode llama-cpp vllm comfyui fastapi open-webui mcp docker hf-hub searxng; do ./scripts/docs.sh sync "$s"; echo "== $s rc=$?"; done' > ~/docs-sync.log 2>&1 < /dev/null &
grep '^== ' ~/docs-sync.log; ./scripts/docs.sh status | grep -v 'not mirrored'    # progress; done when each says "ok complete"
```

`pack` and `unpack` are for the Spark with no network.

`unpack` checks the tarball's hash first. It refuses absolute paths, `..`,
links and devices. It stages, requires the member set to equal `BUNDLE.json`,
re-hashes every file, and only then swaps each source in and reindexes. The
tarball hash proves integrity, not authenticity; sign the `.sha256` the way
`bundle.sh sign` does if you need authenticity.

### H8a. beast-ark: the rest of the software, on a drive

H2-H8 carry OpenBeast itself. Building or testing a larger system next to
the pair needs much more software. beast-ark
([BEAST_ARK.md](BEAST_ARK.md)) holds it: 122 open-source packages, each
pinned to a commit, with a sha256 or digest for every file and a build for
linux-aarch64. That includes Kubernetes and k3s with their images,
containerd, Docker, Go, Rust, Zig 0.16, Node, Temurin, Postgres, NATS,
Prometheus and Grafana, headscale, Forgejo, step-ca, Trivy with its DB, and
DevDocs. Fill a drive on any connected box, then restore on the Spark with
no network:

```bash
./scripts/ark.sh fetch --to /Volumes/ARK --profile core --platform linux-aarch64   # ~5.5 GiB + source
# plug the drive into the Spark (or rsync it over the cable)
/media/$USER/ARK/ark verify /media/$USER/ARK                       # re-hash; signatures re-checked
/media/$USER/ARK/ark restore go --from /media/$USER/ARK            # → ~/.local/opt/go-1.27.4, ~/.local/bin/go
/media/$USER/ARK/ark restore k3s --from /media/$USER/ARK           # + the air-gap image bundle (BEAST_ARK §8.4)
/media/$USER/ARK/ark serve /media/$USER/ARK --tailnet              # registry + pip/npm/go mirrors for the other boxes
```

The drive runs its own copy of the tool (`DRIVE/ark`), so it needs no
checkout. The Spark's python 3.12 is enough. On a box with no python, the
wrapper unpacks the CPython archived on the drive after checking it against
`SHA256SUMS`. Verified on spark-2 on 2026-11-15 (Zig 0.16.0 with its
minisign signature, and jq: fetched, verified, restored, run). `fetch`,
`lock` and `update` exit 3 under `OFFLINE=true` or island mode. The
TensorFold and llama.cpp pins in the ark are the repo's own (H5, H6), held
equal by tests.

### H9. The order for a pair built entirely offline

This order has not been run end to end. Every piece is measured on its own, and
the sequence is VERIFY ON HARDWARE.

1. Cable, NVIDIA Sync addressing (A2, B1). The repo from a bundle (H2).
2. `spark-root-setup.sh spark-N --debs debs --guard` on each Spark (H3).
   Optionally `spark-fabric-mtu.sh --stage` (B4, fully local). Reboot once.
3. Weights: copy, `model-fetch --verify`, HF-cache hard links, rsync to workers,
   verify there (C1-C3). DFlash2 plus the blob loop (C4); for D2, its locked
   flat copy from the same bytes and `model-fetch.sh --profile
   recipe-glm53-flash-exl3-native-tp2 --verify` (C4, "D2's locked copy").
4. Recipe checkout, `local.sh` (D1), image via `docker load` with the ID
   checked (H4). Unit installed with `PREPARE=0`.
5. Native TensorFold, optional (H5).
6. The command center from a Spark-built bundle with `OFFLINE=true` (H6),
   `openbeast.conf` (E2), units (E3), reboot.
7. Optional: pytest venv, zig, beast-docs mirror (H7, H8). If native
   TensorFold wrote `spark.env` in step 5, re-run `sudo spark-guard.sh` on
   that Spark (B3).
8. Optional: everything else from a beast-ark drive (H8a). `ark verify`
   first, then `ark restore <name>` per tool, or `ark serve --tailnet` for
   the whole fleet.
9. DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback: its host-local files from the
   backup overlay, the offline rank-file rebuild, then `beastds` (step 22 of
   [Install everything, fresh](#install-everything-fresh)).
10. DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), **the default**
    ([step 23](#step-23-the-default)). From the backup overlay: the 1214 clone at `1035d44` with its
    `local.sh`, the unit `beast-recipe-dsv41-1214d`, `dsv41-1214d-serve.env`, the registry entry
    `recipes.d/dsv41-1214d.env`, the hf venv, the pack and the Engram tables. Without a backup, carry them
    in. That means the pack (`weights-download.sh --verify` after the copy), the Engram shards 47 and 48 of
    the second Hub repo the recipe file's `AUX` names, the clone as a `git bundle`, the step-23 files and
    the image (`docker load`, [H4](#h4-the-defaults-image)). Then the prepare with `HF_HUB_OFFLINE=1`
    (about 1 h), `beastdsd`, `beaststatus` (`selected: dsv41-1214d`). Nothing in this step can be built
    offline: the image needs GitHub, and the pack and the Engram tables need the Hub. Either the backup or
    the carried copies must hold them.

The same order with every command, per host, online and offline side by side:
[Install everything, fresh](#install-everything-fresh).

---

## Reference

### Serving configuration (measured 2026-11-13)

DFlash2, 4 parallel streams, 1M-token window, fp8 KV (pool ~2.2-2.6M tokens at
the time; `KV_POOL_GIB=10` since 2026-11-15), q4 dense, thinking off by default
(Ablit), RoCE all-gathers on both rails at MTU 1500. These numbers predate two
changes of 2026-11-17: thinking on by default for every client (E2a; it
lengthens the wait for the answer, not the decode rate) and MTU 9000 on the
fabric (B4; not re-measured).

| | 1 stream | 4 streams aggregate (each) | TTFT |
|---|---|---|---|
| prose | 43-44 tok/s | 145 tok/s (37) | ~160-250 ms |
| code | 68-70 tok/s | 224 tok/s (57) | ~170-260 ms |

With MTP instead (`DRAFTER=mtp`): 44 / 56 tok/s single, but **one request at a
time**; 4 queued requests wait 16-20 s. DFlash2 wins and is kept. Not yet
tried: `PARALLEL=8`, which needs a larger memory reserve (G4).

### Parity with the beast rig (verified 2026-11-15)

`openbeast.conf` on spark-1 enables what the rig ran in production (E2).

| Check | Result |
|---|---|
| `scripts/backends/conformance.sh --model GLM-5.3-Flash-EXL3 --heavy` | PASS: chat, stream, tools, tool_result, 2 parallel calls, max_tokens |
| `./agent.sh` (create / edit / run a file) | done in 5 iterations, 0 API errors |
| `./agent.sh` on a real repo fix, network tools disabled (SELF_DEVELOPMENT.md "Proof") | correct 2-file fix, test green, in 25 iterations / 68 s; hit the iteration cap before `task_done` |
| a WebUI chat that calls `bash` through the `:3001` tool server | executed server-side, answered `aarch64` / `20` |
| remote: every surface in E6 from off-LAN (phone hotspot) | 200; `:8443` 401 without a key, chat answers with one |
| `./scripts/doctor.sh` | 39 ok, 1 warning (SSD wear needs a sudoers rule) |

### Scaling: 1 to 8 Sparks

Scripts and their headers point here by this name. The content lives in the
linear sections:

- cabling and addressing per node count: [A2](#a2-cabling-and-addressing-for-1-2-3-4-and-5-8-sparks)
- new Sparks, a second pair, the rules for four: [More Sparks: day one](#more-sparks-day-one)
- root setup per node: [B2](#b2-spark-root-setupsh-the-only-root-step-once-per-spark), [B3](#b3-firewall-spark-guard)
- weights to every node: [C3](#c3-carry-the-weights-to-every-worker)
- `cluster.env`, `spark.env`, `spark-cluster.sh`, and which engine scales how far: [D2](#d2-native-tensorfold-through-spark-nodesh--spark-clustersh)
- the offline image pins: [H4](#h4-container-images)

### Offline staging

This is the old name for the staging steps, which the unit file's header still
uses. They are now:

- A, the .debs: [H3](#h3-debs-libnccl2-and-tailscale)
- B, the weights in the HF-cache layout: [C2](#c2-hard-link-into-the-hf-cache-layout-the-recipe-reads), [C3](#c3-carry-the-weights-to-every-worker)
- C, DFlash2: [C4](#c4-the-drafter-dflash2)
- D, the recipe image: [H4](#h4-container-images)
- E, native TensorFold: [H5](#h5-native-tensorfold-and-the-engine-plane)
- F, the command center: [H6](#h6-the-command-center-wheels-and-compose-images)

### Rebuild from scratch (short form)

1. Cable the CX-7 ports; NVIDIA Sync addresses both rails (A2, B1).
2. On each Spark: `sudo ~/openbeast/scripts/backends/spark-root-setup.sh spark-N --guard`
   (B2, B3). Offline: `--debs DIR` (H3). `sudo …/spark-fabric-mtu.sh --stage`
   (B4). Reboot once.
3. Weights on spark-1, `model-fetch.sh --profile glm53-flash-ablit-exl3-tensorfold --verify`,
   hard-link into the HF-cache layout, copy both to spark-2 with `-H` (C). The
   recipe never looks at `~/openbeast-models`.
4. Recipe to `~/openbeast-recipes/glm53`, `scripts/local.sh` as in D1,
   `scripts/prepare.sh` online. Offline: stage the image and DFlash2 (H4, C4)
   and leave `PREPARE=0`, as the unit does. Install the unit, then
   `~/openbeast/scripts/backends/spark-beast.sh install` (beast-spark, the pack
   tools, the aliases).
5. Native TensorFold, optional (D2, H5).
6. `~/openbeast`: `openbeast.conf` (E2), `./bootstrap.sh --no-start`, install
   both units (E3), reboot once, WebUI admin (E5), `setup-tailscale.sh` (E6),
   device keys (E7). Offline: H6.
7. The Mac client (F), then optional zig / docs mirror / ark / harness host.
8. DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the rollback: restore its host-local files from the backup,
   `beastdown`, `spark-restore.sh rebuild --apply`, `beastds` (step 22).
9. DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), the default: the 1214 clone at
   `1035d44` with `local.sh`, the image `...-84df67098562` on both Sparks, the unit, serve file and registry
   entry (from the backup, or written as in step 23), `beastdown`, the recipe's `prepare.sh` (offline with
   `HF_HUB_OFFLINE=1`), `beastdsd`, `beaststatus` (`selected: dsv41-1214d`). [Step 23](#step-23-the-default),
   unrehearsed on a bare box.

The long form: [Install everything, fresh](#install-everything-fresh).

Back up the pair and restore either Spark fully offline, OS included (golden DGX OS image + overlay): [SPARK_BACKUP_RESTORE.md](SPARK_BACKUP_RESTORE.md).

### Known issues and errata (v1.9.0)

These are corrections to `RELEASE_NOTES_v1.9.0.md` and to this page as first
published, from the 2026-11-15 review:

- **ufw was never active.** The release notes and this page said ufw was
  "active by default", and that the root setup's rules were what let the ranks
  talk while keeping the LAN and tailnet out. ufw is installed but disabled on
  both Sparks, so the rules filtered nothing, and the unauthenticated
  rendezvous (29551) was reachable from the tailnet. Fixed by `spark-guard.sh`
  (B3), which runs on both Sparks: `active` on 2026-11-15, and 29551 closed
  from the Mac.
- **sshd accepts passwords** on both Sparks, and the owner's login is in `sudo` and
  `docker`. Hardening is opt-in: `spark-guard.sh --harden-ssh`.
- **Offline images for `spark-node.sh`**: pin `*_IMAGE_ID`, not a digest (H4).
  The container TensorFold engine needs GitHub and PyPI at every start.
- **The served snapshot is not what the lock names.** The recipe serves the
  HF-cache snapshot; the lock covers `~/openbeast-models/...`. They are the
  same bytes only while hard-linked (C2). The HF-cache DFlash2 that Mia's
  recipe reads is outside every lock; D2's flat copy
  (`recipe-glm53-flash-exl3-native-tp2.drafter`) is locked (C4).
- **Plaintext device keys on spark-1** (E7): delete them once the devices hold
  their keys. The same goes for `webui-max-password` once it is changed (E5).
- **The recipe container runs with `--network host`**, as root, from
  third-party alpha code. Anything in it can reach `127.0.0.1:8000` (no key, no
  gate audit) and the loopback-trusting beast-chat / beast-artifact ports
  (`OPENBEAST_CHAT_LOGIN_FROM=loopback` trusts any local TCP peer's
  `Tailscale-User-Login`). **beast-chat: fixed on the pair (2026-11-15)** with
  `CHAT_LOGIN_FROM=unix` (E2), so the header counts only on the 0600 socket
  tailscaled proxies to. beast-artifact has the same switch since review
  2026-11-16 (`ARTIFACT_LOGIN_FROM=unix`, docs/BEAST_ARTIFACT.md "Where the
  login header counts"): **fixed on the pair since 2026-12-04** (E2,
  [G6](#g6-updating)). Still open: the recipe's network mode.
- **`bootstrap.sh` OFFLINE hint** points at `bundle.sh build` "on a connected
  box" without saying it must be an aarch64 Spark (H6).
- ~~**`setup-client.sh` writes the opencode v1 MCP shape**~~ Fixed: it writes
  `mcp.servers.<name>` on opencode v2 and moves other v1 entries in (F3;
  verified on the Mac 2026-11-17).
- **Checkout skew**: on 2026-11-16 evening spark-1 was at `29e5241a` and
  spark-2 at `de931dfe` (0). Fixed by 2026-11-17: both at `d3727185`.
  [G6](#g6-updating) step 4 pulls both. **Recurred 2026-11-22:** spark-1
  `e8e4b2fa`, spark-2 `ab62b348`. Fixed 2026-11-23 (both on `5b198d3d`, #292); both on
  `33de4d41` since 2026-12-04.

From the 2026-11-16 review (fixes in this checkout; the live boxes pick them
up on the operator steps named):

- **Loopback is not isolation on spark-1.** Open WebUI and SearXNG also run
  with `network_mode: host` (`docker-compose.yml`), and SearXNG runs as uid 0
  while it parses untrusted web content. From inside either container,
  `127.0.0.1:8000` answers without a key, gate caps or the inference audit
  (checked read-only: `docker exec searxng wget -qO- http://127.0.0.1:8000/health`
  returns TensorFold's health), and rank 0's unauthenticated TCPStore on
  `*:29551` is reachable on loopback too. The agent `bash` tool has the same
  reach, since Sandlock leaves the network open by default
  ([SANDBOXING.md](SANDBOXING.md)). spark-guard cannot help: it must accept
  `lo` (Open WebUI and the agents reach inference there by design), and an
  nftables `meta skuid` rule would not separate the containers either, because
  Open WebUI, SearXNG and the recipe all run as uid 0. A compromised SearXNG
  could therefore run unaudited generations, starve the streams, or disturb
  the TCPStore during a restart. It cannot read data or escalate. The real
  fixes are still open: serve with native TensorFold (D2) and its
  `--api-key-file`, so loopback reach alone grants nothing on `/v1`, and move
  SearXNG to a bridge network that reaches only what it needs.
- ~~**spark-guard rules are stale on both Sparks**: installed 2026-11-15, they
  guard `29501` but not `29502` or `29620-29621` (the DeepSeek recipe's
  MASTER_PORT) (B3).~~ Fixed 2026-12-04: re-run with sudo on both
  (`sudo scripts/backends/spark-guard.sh`), `--status` says `rules: current`.
- **beast-gate admitted 2 generations per device** while the pair serves 4.
  The gate now defaults to `INFERENCE_SLOTS` (E2). Live on spark-1 since the
  2026-11-16 restart (`/api/slot`: `per_device_inflight: 4`).
- **spark-2's spark.env names a TensorFold key file that is not there**
  (`TENSORFOLD_API_KEY_FILE`; spark-2's `~/.config/openbeast` holds only
  `hf-token`). It matters only for a native TensorFold launch (D2): write the
  0600 key file on spark-2 first.
- ~~**The RoCE fabric runs at `active_mtu 1024`** (netdev MTU 1500).~~
  **Fixed 2026-11-17:** MTU 9000 staged on each Spark, both rebooted, and
  `--verify` passed on both (`active_mtu 4096`, 8972-byte don't-fragment
  pings on both rails). Still open: the performance A/B. Runbook, rollback
  and measurement plan: [B4](#b4-fabric-mtu-9000-spark-fabric-mtu).

### Not done yet

A list kept by hand (items dated where they carry a date); check an item on the pair before relying on it.

- The four Sparks that arrive 2026-12-26: topology, bring-up and every step
  past two Sparks ([More Sparks: day one](#more-sparks-day-one),
  [TODO.md](TODO.md#four-sparks-arriving-2026-12-26-what-is-owed)).
- A full beast-docs mirror on spark-1 (F5; 2026-12-04: `tailscale`, `opencode`, `llama-cpp`, `vllm` complete, the rest syncing). zig for `language_reference` (H7) is done on spark-1 since 2026-12-04 (0.16.0).
- ~~The offline git hub on spark-1~~ Done: `~/git/openbeast.git` exists
  ([SELF_DEVELOPMENT.md §11](SELF_DEVELOPMENT.md#11-developing-with-github-unreachable));
  on 2026-11-19 it was at `5c582c18` (#222), so refresh it from `main` before
  relying on it offline.
- ~~`AGENT_PROFILE=deepseek-best` in spark-1's `openbeast.conf` (E2b)~~ Done
  2026-11-19 ~14:50.
- OpenBeast MCP tools and the soul in opencode on the Sparks; GLM through
  that opencode config is untested.
- pytest on spark-1 and ShellCheck on either Spark (none installed, 2026-11-18).
- A cold boot of both Sparks with the WAN disconnected, for the DeepSeek deployment.
- The fabric MTU A/B (B4): MTU 9000 is live since 2026-11-17; its speed
  effect on prefill and decode is unmeasured.
- A `svc:spark-hydra` Tailscale Service name (an admin-console step), and the
  beast rig's hydra node for the pair (`https://spark-1.example.ts.net:8443`,
  `engine = "openai"`, a gate device key, `slots = 4` (the default's and GLM's streams, safe for every model; the 1017 rollback admits 8), upstream the served id,
  `DeepSeek-V4.1-Flash-1214-DERISKED` by default), once the rig is back on. `hydra.toml.example`'s
  `[nodes.sparks]` is already that shape.
- Switching the primary between `beast` and `spark-hydra` on the hydra
  side. Clients switch since #204 (`openbeast-client use <rig>`, F2).
- A `PARALLEL=8` measurement for GLM (for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw): measured and live since 2026-11-23,
  [report](reports/DEEPSEEK_TUNING-2026-11-23.md)). (Native TensorFold vs the recipe: measured on
  2026-11-23 with 1.2.10, [report](reports/GLM_SERVING_WINDOW-2026-11-23.md).)
- A fully offline rebuild of the pair, end to end (H9).
- `tests/test_scripts.sh` showed 7 failures when run from a non-git copy on
  spark-2 (`test_uninstall.sh` among them). Rerun from a git checkout before
  merging.

## History of this page

These dated notes used to open the page. Each one describes the pair on its own date. Where one names
DeepSeek-V4.1-Flash-1017 "the default", that was true from 2026-11-18 to 2026-12-20. What holds today is
in [Current state](#current-state-2026-12-25).

**2026-12-20, the default moves to DeepSeek-V4.1-Flash-1214-DERISKED (Max).** The pair's default is
now **DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)** on Mia's 1214 recipe
**v1.6.1** (`1035d44`, image `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562`) since 2026-12-24 (Max
approved the upgrade; v1.5.2, `f8a3630`, served it 2026-12-20 to 2026-12-24): `beast-spark dsd`
(`beastdsd`) serves it and makes it the boot selection. **DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ
v1.1-v2, 2.9 bpw)**, the default from 2026-11-18, is the one-command rollback: `beast-spark ds`
(`beastds`). How the default is recorded, what boot does, the switch and rollback commands and the
upgrade windows that moved the recipe from v1.4.2 to v1.5.2 and from v1.5.2 to v1.6.1: [The default: DeepSeek-V4.1-Flash-1214-DERISKED](#the-default-deepseek-v41-flash-1214-derisked).
The paragraphs below that call 1017 "the default" describe 2026-11-18 to 2026-12-20.

**2026-11-23, GLM serving window ([report](reports/GLM_SERVING_WINDOW-2026-11-23.md)).** The pair now serves
**GLM-5.3-Flash** (`beast-spark glm`: Mia's v1.8 recipe, the board's GLM
configuration, with the DFlash2 drafter re-pinned to its Apache-2.0
revision `6cc6c481`, the same bytes) and GLM is the boot selection, so that
the GLM UP control arm runs on the same serving as GLM-C (it ran 2026-11-23:
56/71, GLM's best row until GLM-T2-H11, 59/71, on 2026-12-07, [report](reports/V5_GLM_UP-2026-11-23.md)). `beastds` returns
to DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the default; put `AGENT_PROFILE=deepseek-best` back then
([E2b](#e2b-deepseek-best-configuration-v5-t2)). The window measured three
GLM servings through the gate. The current v1.8 recipe gave 48.4 / 78.4
tok/s at 1 / 4 streams and 2.0K prefill. Mia's 1104 gave 41.3 / 66.8 and
1.4K, so it does not replace v1.8. The first native D2 serve gave 30.7 /
57.7 as rendered, or 42-45 / 66-70 with 4-bit dense, and 1.4K prefill. All
three are functionally clean. The command-center restart that timed out
during the window (the dashboard's SIGTERM handler deadlocked on a second
SIGTERM) is fixed since 2026-11-23 (#294; [TODO](TODO.md), the report's bug 1);
`systemctl --user stop openbeast` before a switch is no longer needed once
spark-1 runs #294 (pending: deployed after the GLM UP arm, in the safe order in
[TODO](TODO.md)).

**2026-11-25, remote access ([report](reports/REMOTE_ACCESS-2026-11-25.md)).** Max, away from home on
2026-11-24 (phone on cellular, 21:12-22:00 PST), could log in to the WebUI but saw no models. Two root
causes, neither a network or tailnet problem: (1) the WebUI's **stored connection key** was still the
`not-needed` that docker-compose seeded at its first boot (2026-11-13, GLM, unkeyed). Open WebUI keeps
the key in its DB and ignores the env afterwards, and `configure-webui.sh` synced only the URL, so since
DeepSeek-V4.1-Flash-1017 (Mia EXL3, 2.9 bpw) began serving with an engine key (2026-11-17) every model fetch the WebUI made was a 401 and it
listed **no models for anyone, at home too**. `configure-webui.sh` now syncs the key with the URL
(`--check-connection` / `--sync-connection`), and the watchdog checks and heals it
([E5](#e5-webui-auth-and-the-admin-account-before-publishing)). (2) `ssh spark-1` / `ssh spark-2` on the
Mac went to NVIDIA Sync's `.local` mDNS names, which resolve only on the home LAN; the short names now go
over the tailnet everywhere ([F1](#f1-ssh-from-the-mac)). beast-gate, `tailscale serve`, MagicDNS, TLS,
spark-guard and the device keys all worked from cellular, with evidence in the report.

**2026-11-25, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) serving optimisation ([report](reports/DEEPSEEK_SERVING_OPT-2026-11-25.md)).** The
prompt cache's `failed` lookups were kept prefixes the full 524,288-position pool had already given away (Max's
long-prompt job, each request reserving prompt + 32,768). **Spill v2 (`SPILL_GIB=64`) and prefill cut-in
(`export TF_FILL_CHUNKS=1 TF_FILL_FIRST=1 TF_FILL_CUT_IN=8192`) are live** in the runtime's `scripts/local.sh`,
after `PARALLEL=8`: stale prefixes are restored from each Spark's NVMe, and a prompt of at most 8,192 new
tokens runs between a long prompt's 2,048-token pieces. On Max's job the failed lookups went from 88 to 0 and
the cached share of prompt tokens from 0.7% to 18.2% in the first 10 minutes, then 9.0% at 18 requests: the gain
is unproven until the clean bench (TODO). Rollback:
`local.sh.bak-20261125-serving`. `KV_SHARD=1` and a clean bench are deferred (TODO). A fresh install adds the
same three lines to `local.sh`; `spark-deepseek-pack.sh use` keeps them (it rewrites only its block).

**2026-11-23, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) tuning session ([report](reports/DEEPSEEK_TUNING-2026-11-23.md)).** It now
serves **8 streams** (`PARALLEL=8` in the runtime's `scripts/local.sh`, `INFERENCE_SLOTS=8` in
`openbeast.conf`) at the same 524,288-token window: 147.4 tok/s aggregate at 8 streams and 133.8 at 6,
against 116.5 at 4 (+27% / +15%), with 1-4 stream decode, TTFT and prefill unchanged and no memory cost.
The full 1,048,576-token window was verified (a needle at 999,059 tokens, a cache-hit turn on it in 3.1 s)
and so was `KV_SHARD=1`, but 1M costs 0.88 GiB a rank on spark-1, the tightest host, so it waits for spark-1
headless and/or the WebUI moving off it (the report's plan). Rollback: `local.sh.bak-20261123-tuning` and
`INFERENCE_SLOTS=4` (the report). Since the 2026-11-24 review every `beast-spark` switch writes
`INFERENCE_SLOTS` with the model (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw): the runtime's `PARALLEL`, 8; GLM 4; Hy4 its `--max-num-seqs`, `HY4_MAX_NUM_SEQS` in `~/.config/openbeast/hy4-vllm.env` (the one knob), else 4; a recipe its
`SLOTS=`, else 4; `DS_SLOTS` / `GLM_SLOTS` / `HY4_SLOTS` in `beast-spark.env` override), so there is
nothing to set by hand after `beastglm` / `beastds`.

**Live deployment, 2026-11-18.** The pair serves **DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)** by default since 2026-11-18 (`DeepSeek-V4.1-Flash-1017`, unit `deepseek-v41-inference`, enabled for boot (GLM's `spark-hydra-inference` was the boot selection during the 2026-11-23 GLM window; `beastds` restored DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) the same evening, ~19:00 PST); 524,288-token window, four streams, eight since the 2026-11-23 tuning session): Max's decision after hands-on testing, with v5 61/71, the board's #1 at the time (65/71 under arm T2 since 2026-11-19, its default agent setup; that row, DS-T2, SCORE 94.9, is the model's ranked row since 2026-12-18; DS-T2-FA-H11 (64/71, SCORE 92.0 (95.4 before the LANG fix of 2026-12-21)), the ranked row from 2026-12-11, is a one-model reading since 2026-12-18 (the forced-act turn needs thinking off, which Basalt does not honour): [E2b](#e2b-deepseek-best-configuration-v5-t2); the preset `AGENT_PROFILE=deepseek-best` is on `main` since #232 and live in spark-1's `openbeast.conf` since 2026-11-19, E2b (out of `openbeast.conf` during the 2026-11-23 GLM window; back since that evening, after `beastds`)). **GLM-5.3-Flash is staged as the alternative** (`GLM-5.3-Flash-EXL3`, unit `spark-hydra-inference`, 1,048,576-token window): `beastglm` switches to it, `beastds` back (it stops GLM, re-selects the Mia EXL3 pack, [DeepSeek packs](#deepseek-packs-spark-deepseek-pack), and runs `activate-stock.sh`). Switch only through `beast-spark` (the `beast*` aliases, [Everyday shortcuts](#quickstart)); `activate-stock.sh` and `restore-glm.sh` are its internals, and `activate-stock.sh` never stops GLM itself. `beastup` with nothing selected picks DeepSeek. The pair serves these two models, one at a time; **Hy4-flash (NVFP4, vLLM TP2) is staged on both Sparks and measured** (`beasthy4`, never a boot default; v5 60/71 under arm H_T2, 5 units behind T2 on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on the same harness, single seed; [Hy4-flash](#hy4-flash-nvfp4-vllm-tp2-measured)). The command center and beast-gate run on spark-1. The DeepSeek sections below record its deployment and describe the serving default; the GLM recipe, tuning measurements and rebuild examples describe the alternative, which the fresh-install checklist still builds first. (History: GLM served 2026-11-13 to 11-17, DeepSeek-V4.1-Flash-1017 (Mia EXL3, 2.9 bpw) from 11-17, GLM again for part of 11-18, then DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) by Max's decision.)

See [the four-Spark FP8 profile](MIA4.md) for the optional switchless deployment and high-detail images.
