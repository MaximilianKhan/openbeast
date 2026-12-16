# Basalt v0.5.7 against v0.7.3 on the RTX 5090: speed and card peak, same day (2026-12-15)

> Owner-approved task (Max, 2026-12-15): measure how much faster the
> Basalt v0.7.3 upgrade ([PR #439](BASALT_V073_UPGRADE-2026-12-15.md))
> makes every 5090 model we have tested that Basalt can serve, against
> v0.5.7, and document it. The live default (Qwen4-35B-A3B Mix-33G on
> llama.cpp) was taken down for the bench and restored after it (section 6).
> Times are PST, from the rig's clock. Raw files on the rig:
> `~/openbeast-runs/basalt-speed-20261215/` (the bench) and
> `~/openbeast-runs/basalt-check-20261215/` (conformance and the #588 probe).

## 1. Result

- **Prefill is faster at every length, and the gain grows with the prompt:**
  +1 to +2% at 1K tokens, +5 to +9% at 4K to 29K, +15 to +16% at 117K, and
  **+24 to +25% at 243K tokens** (6,440 to 8,030 tok/s). The three packs
  agree to within one point.
- **Decode depends on what is generated and how deep the context is:**
  - short prompt, thinking off: **code +11 to +18%, prose -9 to -15%**;
  - short prompt, thinking on: code +1 to +3%, prose -5 to -6%;
  - after a 29K-token prompt: +9 to +23%; after a **243K-token prompt:
    +22 to +30%** (about 212 to about 270 tok/s).
- **The prose drop is real, not day-to-day noise.** It was first seen
  across two days in the upgrade report (-8 to -16%); here both builds
  ran on one day, one after the other, with the same prompts, and it
  repeats on all three packs. The drafter's server-reported acceptance on
  prose falls from 51 to 57% on v0.5.7 to 34 to 42% on v0.7.3 (section 4).
- **The card peak is lower on v0.7.3**, including at full context: **24,815
  MiB** with a 243,237-token prompt (desktop included), against 25,350 on
  v0.5.7. v0.7.3 loads at 19,856 MiB and grows its KV pool with the
  conversation; v0.5.7 holds about 25,220 from load. Nothing passed the
  29,500 MiB stop line in any Basalt phase.
- **The installed build passes:** the active v0.7.3 build
  (`basalt-v0.7.3+pr632-900ec42f5ecf`, `bin/basalt` sha256 `085da57b…`)
  passed conformance at c=1 and c=4, and the #588 probe gave **0 empty
  replies of 12** (section 5).
- **llama.cpp rows are not affected.** Basalt serves only Basalt packs.
  The 5090's default (Qwen4-35B-A3B Mix-33G) and every other llama.cpp row
  run on llama.cpp, so the upgrade changes none of their numbers. The one
  non-Inkling Basalt pack on the rig (Qwen4-35B-A3B Mix-33G built from the
  GGUF) does not load on Basalt ([Qwen4 report §2](V5_QWEN4_RTX5090-2026-12-06.md#why-not-basalt):
  no `hc_fp8` section), so it was not measured.
- **The rig serves its default again:** Qwen4-35B-A3B Mix-33G on llama.cpp,
  verified through the gate at 21:19:31; llama-server holds 28,640 MiB, the
  card 29,950 MiB at rest (section 6).

## 2. What was measured

Every Basalt pack a v5 board row ran on the RTX 5090. Each is Inkling 2
Mini as a Basalt NVFP4-MX8 pack:

| Pack | File | sha256 | Board rows |
|---|---|---|---|
| Stock (Basalt's official pack) | `Inkling-2-Mini-NVFP4-MX8.basalt` | `28ec7072…` | INK-T2-STOCK, INK-T2-STOCK-H11, INK-T3 |
| SC117 abliterated (the rollback and speed profile) | `Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt` | `6eaa50d3…` | INK-T2-SC117, INK-T2-SC117-H11 |
| Blackfrost Derisked | `Inkling-2-Mini-Derisked-NVFP4-MX8.basalt` | `d2b01bcc…` | INK-T2, INK-T2-S1, INK-UP8K |

Two builds, both already on the rig:

| | v0.5.7 (the rollback) | v0.7.3 (the pin, installed) |
|---|---|---|
| Build | `~/.local/opt/basalt-v0.5.7+pr632-d62ab74d2299` | `~/.local/opt/basalt-v0.7.3+pr632-900ec42f5ecf` |
| Commit | `400b411c` + `basalt-pr632-55f9be17.patch` | `fc721dec` + `basalt-pr632-v073-fc721dec.patch` |
| `bin/basalt` sha256 | `0fd5583d…` | `085da57b…` |
| Env image | `sha256:9d6b8f17…` (Dockerfile `40a8eace…`) | `sha256:cea1dd57…` (Dockerfile `40a8eace…`) |
| Slots flag | `--parallel 1` | `--max-running 1` |

The v0.7.3 build measured is the one the active link names, not the
`c631be0b8fca` sibling the upgrade validation used (that one stays on disk;
the two differ only in the port's test lines, section 2 of the upgrade
report). The #588 patches do not act on any request here (replies of 512
tokens, far below the thinking budget).

**Serve.** Each of the six configurations was launched by the adapter
(`scripts/engine-serve.sh`, `scripts/engines/basalt.sh`) from a scratch clone
of origin/main `69f93d6a` on the rig (`~/ob-basalt-speed`, with a copy of the
rig's conf), so the sandbox, image and flags are the shipped ones:

```
basalt serve --model /models/<pack> --alias inkling-2-mini --host 0.0.0.0 --port 8080
  --parallel 1 (v0.5.7) | --max-running 1 (v0.7.3)
  --max-context 262144 --kv fp8 --answer-room auto --api-key-file /run/basalt.key
```

The build was chosen without touching `~/.local/opt/basalt`:
`OB_ENGINE_BASALT_OPT` named a scratch folder whose `basalt` link pointed at
the build, and the clone's `ENGINE_PIN_BASALT` was set to that build's commit
(the launch refuses a build that is not the pin). The packs were hard links
in a scratch `WEIGHTS_DIR`. The Derisked pack has no shipped profile, so the
clone had a scratch profile (the stock profile with `PACK` and
`MEASURED_ROW=INK-T2`) and a scratch registry row for its sha256; neither
is committed.

**Order:** stock v0.5.7, stock v0.7.3, SC117 v0.7.3, SC117 v0.5.7, Derisked
v0.5.7, Derisked v0.7.3 (20:45 to 21:15), so neither build always ran
first.

**The instrument** is `scripts/engines/basalt_bench.py`, checked in with
this report: the `bench.py` of `~/openbeast-runs/inkling-perf-2026-11-23/`
(sha256 `261fabe2…`) that produced every earlier Basalt speed number,
unchanged except for one added mode, `longdecode`. Per configuration, one
stream, greedy (temperature 0):

| Phase | Command | Repeats |
|---|---|---|
| Decode, thinking off | `decode --prompts prompts.json --runs 5 --max-tokens 512 --warmup --extra '{"reasoning_effort":"none"}'`: 3 code and 3 prose prompts (`prompts.json` sha256 `6b1a35de…`) | 5 per prompt, after one warm-up; the median of 15 per cell |
| Decode, thinking on | the same with `--extra '{}'` (the template's default effort) | the same |
| Prefill | `prefill --sizes 1024 4096 16384 32768 131072 --runs 5 --cpt 2.83`; `max_tokens` 1, a unique first line per request so no prompt cache can serve it; prefill = prompt tokens / time to the first token | 5 per size, median |
| Decode at depth | `longdecode --sizes 1024 32768 --runs 3 --max-tokens 512`, thinking off: a long document, then "write a long, detailed, section-by-section summary" | 3 per size, median |
| Near-full context | `longdecode --sizes 270000 --runs 3`: 243,237 prompt tokens, 93% of the 262,144 context, plus 512 out | 3, median |

The long text (`longtext.txt`, sha256 `60e22b42…`, 240,797 characters of
OpenBeast's own documentation) is repeated to reach the size. Decode tok/s
is (completion tokens - 1) / (time of the last streamed token - time of the
first), from the client, so prefill is not mixed in. Every request returned
512 tokens.

**The card** was polled with `nvidia-smi` every 1 s for the whole run, the
peak kept per phase; a Basalt container would have been killed above
29,500 MiB (none was), and during the restore the live stack would have been
stopped above 30,000 MiB.

## 3. The numbers

Medians, tok/s. Change = v0.7.3 / v0.5.7 - 1.

### Inkling 2 Mini, stock pack

| | v0.5.7 | v0.7.3 | Change |
|---|---:|---:|---:|
| Decode, short prompt, thinking off: code | 397.4 | 439.7 | +11% |
| Decode, short prompt, thinking off: prose | 324.2 | 294.3 | -9% |
| Decode, short prompt, thinking on: code | 450.1 | 452.6 | +1% |
| Decode, short prompt, thinking on: prose | 326.4 | 308.1 | -6% |
| Decode after a 1,021-token prompt | 379.2 | 377.7 | 0% |
| Decode after a 29,223-token prompt | 405.2 | 500.0 | +23% |
| Decode after a 243,237-token prompt | 211.4 | 269.9 | +28% |
| Prefill, 1,006 tokens | 11,966 | 12,210 | +2% |
| Prefill, 4,141 tokens | 17,158 | 18,156 | +6% |
| Prefill, 15,027 tokens | 18,429 | 19,344 | +5% |
| Prefill, 29,208 tokens | 16,773 | 18,071 | +8% |
| Prefill, 116,601 tokens | 11,491 | 13,272 | +15% |
| Prefill, 243,237 tokens | 6,445 | 8,018 | +24% |

### Inkling 2 Mini SC117 abliterated (the rollback and speed profile)

| | v0.5.7 | v0.7.3 | Change |
|---|---:|---:|---:|
| Decode, short prompt, thinking off: code | 396.7 | 469.3 | +18% |
| Decode, short prompt, thinking off: prose | 331.1 | 287.3 | -13% |
| Decode, short prompt, thinking on: code | 438.5 | 446.9 | +2% |
| Decode, short prompt, thinking on: prose | 323.7 | 307.4 | -5% |
| Decode after a 1,021-token prompt | 403.4 | 424.7 | +5% |
| Decode after a 29,223-token prompt | 364.0 | 415.0 | +14% |
| Decode after a 243,237-token prompt | 217.5 | 265.3 | +22% |
| Prefill, 1,006 tokens | 12,030 | 12,123 | +1% |
| Prefill, 4,141 tokens | 17,073 | 18,194 | +7% |
| Prefill, 15,027 tokens | 18,415 | 19,414 | +5% |
| Prefill, 29,208 tokens | 16,750 | 18,181 | +9% |
| Prefill, 116,601 tokens | 11,479 | 13,285 | +16% |
| Prefill, 243,237 tokens | 6,439 | 8,033 | +25% |

### Inkling 2 Mini Derisked

| | v0.5.7 | v0.7.3 | Change |
|---|---:|---:|---:|
| Decode, short prompt, thinking off: code | 384.1 | 434.4 | +13% |
| Decode, short prompt, thinking off: prose | 341.2 | 288.6 | -15% |
| Decode, short prompt, thinking on: code | 436.5 | 448.0 | +3% |
| Decode, short prompt, thinking on: prose | 333.8 | 315.8 | -5% |
| Decode after a 1,021-token prompt | 388.0 | 420.9 | +8% |
| Decode after a 29,223-token prompt | 391.4 | 427.3 | +9% |
| Decode after a 243,237-token prompt | 212.3 | 276.3 | +30% |
| Prefill, 1,006 tokens | 12,032 | 12,254 | +2% |
| Prefill, 4,141 tokens | 17,201 | 18,084 | +5% |
| Prefill, 15,027 tokens | 18,425 | 19,352 | +5% |
| Prefill, 29,208 tokens | 16,747 | 18,083 | +8% |
| Prefill, 116,601 tokens | 11,481 | 13,291 | +16% |
| Prefill, 243,237 tokens | 6,437 | 8,027 | +25% |

### Card peak (MiB, the whole card, desktop ~1,300 MiB included)

| Phase | v0.5.7 (stock / SC117 / Derisked) | v0.7.3 (stock / SC117 / Derisked) |
|---|---|---|
| Loaded, idle | 25,220 / 25,220 / 25,220 | 19,856 / 19,856 / 19,856 |
| Decode, short prompts | 25,260 / 25,276 / 25,260 | 20,062 / 20,051 / 20,062 |
| Prefill up to 117K | 25,283 / 25,298 / 25,285 | 22,308 / 22,292 / 22,308 |
| 243,237-token prompt + 512 out | **25,348 / 25,350 / 25,350** | **24,815 / 24,815 / 24,815** |

The card held 1,302 MiB with no model loaded (the desktop).

## 4. Reading it

**Prefill.** v0.7.3 is level at 1K and pulls ahead as the prompt grows:
+5 to +9% between 4K and 29K, +15% at 117K, +25% at 243K. At 243K the
prompt takes 30.3 s on v0.7.3 against 37.7 s on v0.5.7. All three packs
read within one point of each other, as expected: they differ only in
weights' values, not in shapes.

**Decode, and why prose went down.** The speed of one stream on Basalt is
set mostly by the drafter (DSpark): how many drafted tokens the model
accepts. Greedy outputs differ between the builds (none of the 18 first
samples is identical across builds: the numerics changed), and the
server-reported draft acceptance moved with them:

| Accepted / drafted (server timings, all runs) | v0.5.7 code | v0.5.7 prose | v0.7.3 code | v0.7.3 prose |
|---|---:|---:|---:|---:|
| Stock, thinking off | 66.2% | 53.8% | 61.8% | 39.2% |
| SC117, thinking off | 68.7% | 56.9% | 66.6% | 34.1% |
| Derisked, thinking off | 62.8% | 57.0% | 61.5% | 38.0% |
| Stock / SC117 / Derisked, thinking on | 78.8 / 75.9 / 77.0% | 50.6 / 50.6 / 50.5% | 64.8 / 64.0 / 61.1% | 38.9 / 39.3 / 42.4% |

Code still gains because v0.7.3's verify step is faster; prose loses
because far fewer drafted tokens survive. Whether the drafter's lower
acceptance on prose is v0.7.3's drafting policy or its numerics was not
isolated here (the timing fields are read as each build reports them; we
did not check that both count them the same way).

**Decode at depth** is where v0.7.3 gains most: +9 to +23% after 29K tokens
and +22 to +30% after 243K. Agent turns (the eval rows' prompts had a
median of 21.7K to 39.6K tokens) sit in that range, so for agent work the
upgrade reads as faster, not slower, despite the short-prompt prose cell.

**Against the earlier readings.** On the same instrument, the SC117 pack on
v0.5.7 read 418.7 / 344.0 (code / prose, thinking off) on 2026-11-25 and
396.7 / 331.1 today: 4 to 5% of day-to-day drift. v0.7.3 read 473.2 /
288.7 at the upgrade validation this morning (the `c631be0b8fca` build) and
469.3 / 287.3 tonight (`900ec42f5ecf`). So the earlier "8 to 16% slower
prose" was not an artefact of two days; the same-day figure is -9 to -15%
with thinking off and -5 to -6% with it on.

**Card.** v0.5.7 reserves its KV at load (25,220 MiB with the desktop) and
barely moves. v0.7.3 loads at 19,856 and grows: 22,308 after the 117K
prefill and 24,815 at 243K. That is the full-context peak the TODO owed:
under v0.5.7's own, and 4,685 MiB under the 29,500 stop line. It is one
stream; `--max-running` above 1 was not measured. Note that v0.7.3 sizes
its pool from the free memory at load (`src/models/inkling2/model.cpp`), so
a card that holds something else at load would see a different pool; the
rule that nothing else holds the card while a model serves still applies.

## 5. Conformance and the #588 probe on the installed build

The upgrade report validated the `c631be0b8fca` build. On the installed
`900ec42f5ecf` (21:17 to 21:19, SC117 profile, the same launch):

| Check | Result |
|---|---|
| `scripts/backends/conformance.sh` c=1 / c=4 | PASS / PASS (tools, tool result, parallel calls, `max_tokens`, 4/4 concurrent in 0.7 s) |
| `basalt_probe_588.py` with `probes/probe-163rs-it39.json`, n=12, `max_tokens` 8192 | **0 empty of 12**; 10 tool calls, 2 text only, 2 ended at `length` (each with content) |
| Card peak over the check | 20,930 MiB |

## 6. The default, restored

The run's exit trap restored the live stack each time, from the rig's live
checkout, untouched by git (`~/Documents/openbeast` at `ae14345c`):

```bash
cd ~/Documents/openbeast && scripts/engine.sh use default --dry-run && ./start.sh -d
```

| Step | Bench run | Check run |
|---|---|---|
| `./stop.sh` (before) | 20:45:16, rc 0 | 21:17:20, rc 0 |
| `engine.sh use default --dry-run` | rc 0 (the conf already names the default) | rc 0 |
| `./start.sh -d` | 21:15:05, rc 0 | 21:19:30, rc 0 |
| beast-gate `/v1/models` | 200, `qwen4-35b-a3b-abliterated-mix-33g` | 200, the same |
| A chat through the gate ("Reply with the word ready.") | `ready` | `ready` |
| `engine.sh status` | llama (llama.cpp), endpoint ready, serving `qwen4-35b-a3b-abliterated-mix-33g`; `AGENT_PROFILE=qwen4-best`, `SERVE_SCRIPT=serve-qwen4-35b-a3b-abl-mix33g.sh` | the same |
| `openbeast.conf` against the backup taken at the start | byte-identical | byte-identical |
| Watchdog timer / `.run/stopped` | active / absent | active / absent |
| Card two minutes after | 29,951 MiB (llama-server 28,640); settle peak 29,967 | 29,950 MiB (llama-server 28,640); settle peak 29,966 |

The default at rest sits at 29,950 to 29,967 MiB of the 30,000 rule, as it
did before this work (29,950 at 20:45:12, the first sample). The watcher
logged that first sample as above the bench's 29,500 Basalt line
(`vram-alarm.log`, phase S0, before `stop.sh`); no Basalt container
existed then, so the kill it sent did nothing, and no line was crossed
after.

`~/.local/opt/basalt` was never relinked (it names the v0.7.3 build, as
before). The rollback's env image is reachable only through a manual tag,
`openbeast-basalt-env:img-9d6b8f173d62` on the rig: do not remove it and do
not run `docker image prune` on the rig until the adapter re-resolves image
ids ([TODO](../TODO.md)).

## 7. Caveats

- One stream only (`--max-running 1` / `--parallel 1`, the profile's
  setting). Multi-stream throughput was not measured.
- One run of the whole matrix. Within a cell the 15 decode runs spread
  widely by prompt (e.g. SC117 v0.7.3 code: 424 / 469 / 556 per prompt);
  the decode medians are of 15 (short prompts) or 3 (depth) requests. The
  prefill cells are tight (the same prompt length on the same weights).
- Decode tok/s is measured from the client side and includes streaming
  overhead; both builds pay the same.
- Decode at depth uses one prompt (a summary of the long text) per size;
  its speed depends on what the model writes, which differs between builds.
- The Derisked pack ran under a scratch profile; the stock and SC117 packs
  under their shipped profiles.
- llama.cpp rows (the 5090 default, the fallback and the GGUF lineup) were
  not run: Basalt does not serve them and this upgrade does not touch them.
