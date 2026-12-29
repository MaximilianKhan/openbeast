# OpenBeast extensions

Optional services that attach to the stack **without editing core files**. This
is the sanctioned way to add anything beyond OpenBeast's opinionated core — the
core stays lean; extras are opt-in. (ODS-absorbed; see `docs/TODO.md`.)

## Using extensions

```bash
./scripts/ext.sh list                # available extensions + enabled state
./scripts/ext.sh enable  dashboard   # writes EXTENSIONS= in openbeast.conf
./scripts/ext.sh disable dashboard
./scripts/ext.sh status              # what's enabled + running
./scripts/ext.sh restart dashboard   # restart one process extension alone (nothing else)
```

Enable/disable edits `openbeast.conf` (`EXTENSIONS="a b"`, space-separated) and
takes effect on the next `./start.sh` — a running stack isn't touched until
restart. Empty by default. A name is the extension's directory name under
`extensions/` — letters, digits, `-` and `_`; `ext.sh` refuses anything else
(a trailing `/` from tab completion included).

## Writing an extension

Create `extensions/<name>/` with a `manifest` (required) plus one of the two
kinds:

```
extensions/<name>/
  manifest        # KEY=value metadata (required)
  compose.yaml    # KIND=compose: a docker-compose fragment (merged via -f)
  run.sh          # KIND=process: a script start.sh runs in the background
```

**`manifest`** — simple `KEY=value` lines:

```
NAME=My Extension
DESCRIPTION=One-line summary shown in `ext.sh list`.
KIND=process          # 'compose' or 'process'
```

**`KIND=compose`** — ship a `compose.yaml` fragment. `start.sh`/`stop.sh` merge
it alongside the core `docker-compose.yml` with `-f` when the extension is
enabled, so its services start/stop with the stack (`stop.sh` passes every
fragment on disk to `down`, so one you just disabled still comes down). Follow the core file's
hardening conventions (`network_mode: host` or an explicit port, `cap_drop`,
`no-new-privileges`, digest-pinned images).

**`KIND=process`** — ship an executable `run.sh` that `exec`s its server in the
**foreground** (start.sh backgrounds it, pidfiles it in `.run/ext-<name>.pid`,
logs to `.run/ext-<name>.log`, and reaps it on shutdown). Bind to
`${OPENBEAST_BIND:-127.0.0.1}` — remote access goes through Tailscale, never a
raw bind.

### Publishing an extension path to the tailnet

The `dashboard` slot API established the sanctioned pattern. Follow it:

- **Publish one path, never a bare port.** `tailscale serve --set-path=/api/x`
  mounts exactly that route; `--https=<port> http://127.0.0.1:<port>` mounts `/`
  and hands every tailnet device the whole service — its HTML, its other
  endpoints, and anything you add later. Publish the contract, not the server.
- **Version the contract additively.** Carry a version integer and a
  `min_client` floor in the payload; keep every existing field's name and
  meaning so old clients keep working, and bump the floor only on a removal or
  a semantic change (`docs/BEAST_SLOT.md` § discovery contract is the worked
  example).
- **Read-only.** A published path answers `GET` and mutates nothing.
- **Never emit prompt text, sampling params, or key material** — a published
  path has no authentication beyond tailnet membership. Report *that* auth is
  on, never the secret.

## Shipped extensions

- **`ntfy`** — a self-hosted ntfy push server for beast-chat's opt-in
  notifications. `KIND=compose`, digest-pinned
  `binwiederhier/ntfy:v2.38.0`, bound to `127.0.0.1:${NTFY_PORT:-3005}`,
  read-only root, `cap_drop: ALL`, `no-new-privileges`, message cache and
  auth database in volumes. beast-chat posts to it when a session ends
  (`CHAT_NOTIFY_URL`; title, state and a link, never transcript text).
  `setup-tailscale.sh --publish-ntfy` mounts it tailnet-only at `:8447` for
  the phone app, `--unpublish-ntfy` takes it down. That is a whole-port
  mount, the one exception to the "publish one path" rule
  [above](#publishing-an-extension-path-to-the-tailnet): the phone
  app needs ntfy's own subscribe routes, and the topic (or, locked down, an
  ntfy token) is the access check. Its image is carried by `bundle.sh` and
  bumped by `update.sh --images` like the core images. Setup, lockdown and
  the iOS relay caveat: [`ntfy/README.md`](ntfy/README.md).

- **`dashboard`** — [**beast-watch**](../docs/BEAST_WATCH.md), the command
  center's desktop and mobile dashboard. It also serves the beast-slot
  contract. `KIND=process`, stdlib Python, no new dependency.
  Serves on `${OPENBEAST_BIND}:${DASHBOARD_PORT:-3002}` (conf key
  `DASHBOARD_PORT`; healthcheck and `--publish-slot` follow it):

  | Route | What |
  |---|---|
  | `/` | the page (`static/index.html`, `app.css`, `app.js`, the Geist fonts), one page with hash routes (below): polls `/api/status` and `/api/cluster` every 3 s, plus the shown page's own document, and updates values in place |
  | `GET /api/status` | this node's model, serving, gate, services, tool activity, events (v1 keys `gpu`, `model`, `services`, `metrics` unchanged; `gpu` comes from the head sampler, plus an additive `power_w`). v3 adds `alerts` (active, counts), `health` (the overall verdict and its reason), `summary` (the last 24 h), `serving.detail` (latency, speculative decoding, prefix cache) and, per `service_list` row, `since` / `last_change` |
  | `GET /api/cluster` | this node and every peer: GPU, memory, util, temperature, GPU power, SM clock and throttle reasons (NVML), CPU, RAM, model volume, uptime, fabric ports, 15-min history with timestamps; plus `power`, optional [`fleet`](dashboard/FLEET.md) and, on a [four-Spark ring](dashboard/RING.md), `ring.edges` and `ring.inventory` |
  | `GET /api/power?window=` | the power chart's series for `15m`, `1h`, `6h` or `24h` |
  | `GET /api/serving?window=` | the engine's history (tok/s, prompt tok/s, running / waiting, KV or context fill, TTFT / e2e / inter-token / queue percentiles, spec-decode acceptance, prefix-cache hit, requests per slot), tokens per hour (24 h) and per day (14 days), the engine detail |
  | `GET /api/node/<name>?window=` | one configured node: its snapshot, every metric's history, fabric throughput per port, power windows and trend, reachability over 24 h, its active alerts; 404 for any other name |
  | `GET /api/history?metric=a,b&window=` | up to 8 series from the history store (unknown names are listed as `unknown`), with stats; no `metric`: the catalogue |
  | `GET /api/events?kind=&limit=` | the persisted event log (at most 500), newest first; `kind` one of model, swap, node, service, gate, island, alert, dashboard |
  | `GET /api/alerts` | active alerts, the recent raises and clears, and every threshold in force |
  | `GET /api/daily` | the last 24 h (energy, tokens, requests, uptime %, incidents, node reachability, tokens per hour), the daily rollups (90 days kept) and the model-swap history |
  | `POST /api/watch/ask` | [Optional operator chat](../docs/BEAST_WATCH.md#ask-beast-watch), private socket only. Accepts JSON with `question` and `history` (up to three question/answer pairs). Requires the configured login, matching Host and Origin, `Content-Type: application/json` and `X-Beast-Watch: 1`. Streams newline-delimited JSON with the snapshot time and model, text chunks and a completion or error. |
  | **`GET /api/slot`** | the **beast-slot discovery contract** a remote client reads (`docs/BEAST_SLOT.md`); byte-identical to v1, pinned by a golden test |

  `window` is one of `15m`, `1h`, `6h`, `24h`, `7d` (anything else is `1h`;
  `/api/power` has its own four, `15m` to `24h`, anything else `15m`);
  `limit` is clamped to 1-500; an unknown `kind` is all kinds. A query over
  2 KiB or with more than 8 fields reads as no query (`/api/power` included). Nothing from a query
  reaches a node probe. Monitoring reads the samplers’ state.

  **Pages.** The overview starts with the **verdict** (all systems
  nominal / degraded / critical / model down, with the reason), the served
  model, engine (as configured: Basalt and Project Maya by name, though they
  are probed as llama.cpp), inference unit and its uptime (on the Sparks: an
  adopted recipe unit `beast-recipe-*` from the recipe registry
  `~/.config/openbeast/recipes.d/*.env`, read as `beast-spark` reads it and
  never sourced, ahead of the legacy units `deepseek-v41-inference`,
  `hy4-vllm-inference` and `spark-hydra-inference`), then one tile each for
  tokens/s over all streams (with a 15-min sparkline, and the median
  stream's rate and the stream count under it), requests running and waiting, KV
  cache (busiest slot fill on llama.cpp, in-flight context tokens on the four-Spark TensorFold frontend), latency (TTFT p50 on vLLM, decode speed per request on llama.cpp),
  **one** power figure (the cluster's watts now and the 1 h average), gate
  requests/min and errors in 5 min, services up, and active alerts. Below:
  the active alerts, a compact tile per node (memory, GPU util,
  temperature, GPU power, reachable or not), and a card per area. Every
  tile and card opens its page:

  | Route | Page |
  |---|---|
  | `#/` | overview, optional Ask panel and, in ring mode, interactive paths, aggregate readings and weight groups by node |
  | `#/serving` | engine tiles, history charts (generation, prompt, requests, KV / context, TTFT, e2e, inter-token, queue, spec acceptance, prefix cache, requests/min; a chart the engine has no data for is not drawn), tokens per hour and per day, the engine block, acceptance by draft position, finished requests by reason |
  | `#/nodes`, `#/nodes/<name>` | every node's full card, GPU comparisons in ring mode, one node's tiles, every metric's chart (GPU util, memory, temperature, power, SM clock, CPU, RAM, model volume, reachable), fabric throughput per port, its power windows |
  | `#/power` | the whole power view, unchanged (below) |
  | `#/gate` | gate tiles, requests/min and errors / refusals history, refusals by reason (since the gate started and in the last hour; counts only) |
  | `#/services` | every service with its port, state, how long in it and the last change; with `BEAST_DEN=true`, a `beast-den` row with no port of its own ("inside beast-chat"), up when beast-chat's `/api/den/health` answers enabled ([docs/BEAST_DEN.md](../docs/BEAST_DEN.md) §16) |
  | `#/tools` | tool calls and errors, their history, the top tools |
  | `#/events` | active alerts, the timeline (filter by kind, grouped by day), the alert rules in force |
  | `#/history` | the last 24 h, tokens per hour, incidents, the daily rollups, what served when |

  Deep links work (`.../#/nodes/spark-2`), and so do Back and Forward. The
  charts take a 15 min / 1 h / 6 h / 24 h / 7 d window (remembered per page
  in the browser), and answer hover, touch, and the arrow keys when
  focused. A hidden tab polls every 15 s.

  **History store (v3).** Every charted metric goes into one store:
  wall-clock slots in three tiers, 5 s for the last hour, 1 min for 24 h,
  15 min for 7 days, each a fixed ring in typed arrays (at most 128
  metrics: about 10 MB at the cap, ~4 MB on the Spark pair). A slot keeps
  the sum, count, min and max of its readings; a gauge is charted as the
  slot mean, a counter's delta (tokens, requests, gate errors) as the slot
  total. A gap is no reading, never a zero. Recorded: per node GPU util,
  memory, temperature, GPU power, measured power, SM clock, CPU, RAM, disk,
  reachability, and each linked fabric port's tx / rx (5 s); tok/s, prompt
  tok/s, running, waiting, KV %, context fill, TTFT / e2e / inter-token /
  queue percentiles, spec acceptance, prefix-cache hit, model up, tokens,
  requests, gate requests/min, errors and refusals (3 s); tool calls and
  errors (15 s). Persisted to `.run/dashboard-history.json` (mode 600)
  every 2 min and on SIGTERM, through a temp file and a rename; capped at
  12 MB (the 5 s tier is left out first, then nothing is written); a
  corrupt or foreign file is ignored and replaced.

  *Latency.* vLLM exports Prometheus histograms; a percentile is the
  quantile of the bucket delta over the last 5 minutes, interpolated in
  the bucket as Prometheus' `histogram_quantile` does (`life_*`: since the
  engine started). llama.cpp has no latency histograms: the page shows its
  mean decode and prefill speed per request from its time counters
  instead. Speculative decoding (both engines): accepted / drafted tokens,
  the mean accepted length per step, and acceptance by draft position.

  **Alerts (v3).** Evaluated every 5 s from the samplers' latest readings;
  a condition must hold for its hold time to raise, and be gone 10 s to
  clear; raises and clears are events, and a raise counts as an incident
  in the day's rollup. Thresholds: `DASHBOARD_ALERT_<NAME>` in
  openbeast.conf or the environment (also `OPENBEAST_DASHBOARD_ALERT_<NAME>`),
  read at start; a value out of range keeps the default.
  `DASHBOARD_ALERTS_OFF=temp,disk` turns rules off (fabric, peer, engine, stall,
  temp, mem, throttle, disk, gate, kv, service, slow, dstate, load, kernel,
  memtrend).

  **Per-stream vs aggregate tok/s (2026-11-25).** The aggregate is the
  engine's live generation counter over all streams. The per-stream rate is
  the median decoding stream: measured per slot from `/slots` on llama.cpp
  and Basalt; on TensorFold, the aggregate over `/health`'s
  `streams.decoding`, because batched decode advances every decoding stream
  once per round (GLM's recipe reports it; DeepSeek's native engine answers
  only `{"status": "ok"}`, so it gets the vLLM estimate); on vLLM, the aggregate over the running requests (a lower
  bound, since prefilling requests count too); with nothing decoding, the
  finished requests' 5-min decode rate, labelled as such. `/api/status`
  `serving.streams` and `/api/serving` `now.streams` carry
  `{aggregate_tok_s, aggregate_60s_tok_s, per_stream_tok_s,
  per_stream_source, per_stream_min_tok_s, active, decoding, prefilling}`,
  and the history has `serve:per_stream_tok_s` and `serve:streams`.

  | Alert | Level | Fires when | Setting (default) |
  |---|---|---|---|
  | ring path unverified | critical when a hop is down with neither path verified, otherwise warning | a path is down, degraded or unknown in ring mode | 45 s hold, fixed |
  | node unreachable | critical (a peer), warning (this node's probe) | the node probe fails | `PEER_S` (10 s) |
  | model server down | critical | `/health` not ok (a stalled TensorFold pair included) | `ENGINE_DOWN_S` (10 s) |
  | engine stalled | critical | requests running and neither token counter moving | `STALL_S` (300 s; a long prefill moves no counter). TensorFold: its own `pair_busy_ms` (engine busy without progress), since its token counters move only when a request finishes |
  | GPU hot | warning / critical | GPU temperature at or above | `GPU_TEMP_C` (85), `GPU_TEMP_CRIT_C` (92); held 15 s |
  | memory near the memguard floor | warning / critical | MemAvailable under floor + margin / under the floor | `MEM_FLOOR_GIB` (`HY4_MEMGUARD_GIB`, else 2.5), `MEM_MARGIN_GIB` (2.5); held 10 s |
  | GPU throttling | warning | NVML reports a hardware, thermal or power-brake slowdown (the software power cap is shown, not alerted) | `THROTTLE_S` (20 s) |
  | disk low | warning / critical | model volume free under | `DISK_FREE_PCT` (10), `DISK_CRIT_PCT` (3); held 30 s |
  | gate error spike | warning | upstream failures (error, timeout, bad status) in 5 min at least N and at least P % of requests; refusals and client disconnects are not errors | `GATE_ERRORS` (10), `GATE_ERROR_PCT` (20) |
  | gate down | critical | beast-gate on but not answering | `ENGINE_DOWN_S` |
  | KV cache full | warning | KV use at or above P % with requests waiting (TensorFold: pool use from `/health` only; its per-stream ratio is context fill, shown, not alerted) | `KV_PCT` (98), `KV_S` (60 s) |
  | service down | warning | tools, WebUI, search, chat, artifact, instinct or den down (den: up only when its health route answers `enabled: true`) | `SERVICE_S` (30 s) |
  | streams far below baseline | warning | per-stream decode under P % of the model's baseline at that stream count (built in: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) and Hy4, matched by name in the served id; DeepSeek-V4.1-Flash-1214-DERISKED has no measured curve yet, so it gets no alert until one is set; `DASHBOARD_STREAM_BASELINE="1:68,4:31,8:20"` for any model) | `SLOW_STREAM_PCT` (35), `SLOW_STREAM_S` (120 s) |
  | processes in D state | warning / critical | at least N processes in uninterruptible sleep, naming the most common command (unkillable: a reboot clears them) | `DSTATE_N` (20), `DSTATE_CRIT_N` (200), `DSTATE_S` (60 s) |
  | load anomaly | warning | 1-min load above N per CPU | `LOAD_PER_CPU` (8); held 60 s |
  | kernel oops | critical | `/proc/sys/kernel/tainted` bit 128 (D: an oops or BUG since boot) | — |
  | available memory falling | warning | MemAvailable falling faster than N MiB/h (least squares over 6 h, at least 3 h of readings) and reaching the memguard floor within H hours | `MEM_TREND_MIB_H` (25), `MEM_TREND_H` (72); held 60 s |

  **Logs and rollups (v3).** `.run/dashboard-log.json` (every 30 s when
  changed, and on SIGTERM; 2 MB cap) keeps the event log (500 events: a
  model swap, a peer lost or back, a service down or up, an island change,
  alerts raised and cleared), the model-swap history (which unit and model
  served from when to when, 200 rows; a model that is down is not a swap),
  the daily rollups (per local day: measured energy per node, tokens
  generated and prompted, requests, gate requests and errors, model up and
  observed seconds, incidents; 90 days) and each service's state and since
  when. Uptime % is of the time the dashboard observed.

  **Clocks and throttling.** The node probe's NVML read also gives each
  GPU's SM, max-SM and memory clocks and its clock-event reasons (read-only
  NVML getters in the same guarded one-liner): the node page shows them,
  and a slowdown raises the throttling alert.

  **Power.** A *Power* section leads with the measured watts now (the
  cluster total on the Spark pair, "n of m nodes" when one is unreachable),
  the trailing averages over 1 min, 5 min, 15 min, 1 hour and 24 hours (each
  with its low-to-peak range, the energy used in Wh, kWh for 24 h, and how
  much of the window was covered), and a trend arrow: the 5 min average
  against the 15 min one (the hour's until 15 min exist), *steady* within
  ±5 %. Then a row per node (what is measured, each rail, its own averages
  and trend, and on a discrete card the share of the board power limit), and
  a chart with a 15 m / 1 h / 6 h / 24 h selector: a line per node, the
  cluster total, the window averages dashed. Hover, tap, or focus it and use
  the arrow keys for the values at a time.

  *What is measured, in plain words.* Each figure is labelled by its sensor,
  never called "system power" without a system sensor:
  - **DGX Spark (GB10):** `GPU power` is the GPU rail only. GB10 reports no
    module or system power (nvidia-smi module power and every power limit
    read N/A; there is no hwmon, RAPL or powercap power sensor, checked on
    both Sparks 2026-11-22). The whole box draws noticeably more; wall power
    needs an external meter (a smart plug, or a USB-C PD meter on the 240 W
    supply).
  - **RTX 5090 rig:** the card's board power (GPU and VRAM, nvidia-smi,
    with its 600 W limit) **plus** the Ryzen's CPU package power (the
    amdgpu iGPU's `PPT` hwmon channel, readable without root), shown as
    `GPU + CPU package`. That leaves out the motherboard, RAM, drives, fans
    and PSU losses. The APU firmware files whole watts in the driver's mW
    field (an idle 9950X3D reads "24-59 mW"); a reading under 256 "mW" in
    whole-mW steps is read as watts, and the page marks it †.
  - **Any host with an ACPI power meter** (`power_meter` hwmon): that is
    shown as `system power`, and the other rails as its parts.

  *How it is computed.* Every node is sampled every 5 s (peers through the
  same fixed ssh probe, which now also reads `nvidia-smi
  power.draw.instant / .average / enforced.power.limit`, NVML's cumulative
  GPU energy counter through a guarded `python3 -I` one-liner, and every
  readable hwmon power channel by name and label). "Now" is the
  instantaneous GPU reading. Each pair of samples is one interval: for the
  GPU its exact mean power from the **energy counter** (mJ over the node's
  own monotonic clock), so bursty load between samples is counted; else the
  trapezoid of the two 1 s readings; other rails by trapezoid. Intervals
  land in wall-clock slots, 5 s for the last hour and 1 min for 24 h.
  Averages are energy / covered time; a gap (a node unreachable, the
  dashboard down, a sample over 20 s late) is **not covered**, shown as
  coverage below 100 %, never as zero watts; an average with under 10 % of
  its window covered reads *collecting*. The range is the lowest and highest
  ~5 s mean (1 min means for 24 h); the cluster's range uses only slots
  where every node was measured. History survives a restart:
  `.run/dashboard-power.json` (mode 600) is rewritten every 30 s and on
  SIGTERM, through a temp file and a rename, so a crash leaves the previous
  file whole; it is capped at 4 MB (the 5 s tier is dropped first) and a
  corrupt or foreign file is ignored and replaced. JSON: `/api/cluster`
  `power` (now, windows, trend, cost per node and for the cluster) and
  `GET /api/power?window=15m|1h|6h|24h` (the chart series; any other value
  is 15m). The `gpu.power_w` field is nvidia-smi `power.draw` (the GPU's
  ~1 s average), not wall or system power.

  *Cost (optional).* Set `DASHBOARD_KWH_PRICE` (openbeast.conf, or env
  `OPENBEAST_DASHBOARD_KWH_PRICE`; a positive number per kWh) and,
  optionally, `DASHBOARD_CURRENCY` (`$` by default; `EUR`, `£`...). The
  page then shows the cost per day and per month at the 24 h average (the
  1 h or 15 min one until a day is covered) and the last 24 h's measured
  cost. Unset, it is hidden. It prices the measured rails only, so on a
  Spark it is the GPU's share, not the electricity bill.

  **Other machines.** [Fleet setup](dashboard/FLEET.md) uses the private
  `.run/beast-fleet.json` to keep additional hosts and storage outside the
  Spark measurements. A planned host contributes no telemetry.

  **Four-Spark ring.** [Ring configuration](dashboard/RING.md) overrides
  ordinary peer discovery. A background check on each node tests both paths
  to the next member about every 30 seconds. A separate low-priority scan
  collects weight group sizes about every ten minutes. These additional
  probes run only in ring mode.

  **Peers.** The cluster view shows this node plus `DASHBOARD_PEERS` (ssh
  targets, comma or space separated; `none` = this node alone). Unset, it
  reads the pair's own config, `scripts/backends/cluster.env`
  `CLUSTER_NODES` (rank order; `local` is this node), and names a node by
  its `~/.ssh/config` alias (`max@10.100.216.2` -> `spark-2`). A rig without
  that file has no peers. Each peer is read every 5 s by a background thread
  that runs **one fixed, read-only shell script** (`node_script()`:
  nvidia-smi, `/proc`, `df`, `/sys/class/infiniband` counters) as `ssh -o
  BatchMode=yes -o ConnectTimeout=3 <peer> sh -s`, capped at 6 s. No HTTP
  request triggers, schedules or parameterises it; a peer that does not
  answer shows **unreachable** (with its last reading's age), never an error
  page. nvidia-smi and the NVML read run under `timeout -k` inside that cap,
  and a timed-out probe's whole process group is killed, so a wedged driver
  costs the GPU lines and leaves no process behind. `/api/status` takes its
  `gpu` block from the head's sampler, so no request ever runs nvidia-smi. The model volume shown is `DASHBOARD_DISK_PATH`, else `WEIGHTS_DIR`,
  else spark.env `MODELS_DIR`.

  **Access.** Monitoring uses GET. The loopback TCP listener never accepts
  questions. [Ask beast-watch](../docs/BEAST_WATCH.md#ask-beast-watch)
  is opt-in on a private Linux socket. It permits a single configured
  Tailscale operator to spend an available inference stream on questions
  about the readings, with no tools or system controls. Every collector (node probe, serve
  sampler, service watch, alerts) runs on a background timer with fixed
  targets and timeouts; no request triggers or parameterises one. The page
  sends a strict CSP (`default-src 'none'`; script, style, font and connect
  from `'self'` only), loads nothing from outside (fonts vendored in
  `static/`, Geist 1.9.2 under the SIL OFL, `static/GEIST-OFL.txt`), and
  writes every server value as text, never HTML. The gate figures come from
  beast-gate's rig-local introspection (`/gate/health`, `/gate/metrics`
  with `.run/edge-local.token`, as `doctor.sh` reads them).

  `./scripts/setup-tailscale.sh --publish-slot` publishes **only** `/api/slot`
  as `:8444`, via `tailscale serve --set-path`. (On a tailscale build without
  `--set-path` it falls back to mounting the whole dashboard and says so;
  `--unpublish-slot` reverses either.) To see the page from another tailnet
  device, mount the whole dashboard on a port of its own, as spark-1 and the
  rig do on `:8447` (`tailscale serve --bg --https=8447
  http://127.0.0.1:3002`; `--publish-ntfy` uses `:8447` by default, so on such
  a host set `NTFY_TS_PORT=8448` for ntfy, [ntfy/README.md § Port clash](ntfy/README.md#port-clash-spark-1-and-the-rig-keep-the-dashboard-on-8447)). The page and its JSON are
  Host-pinned against DNS rebinding: they answer only to loopback, this
  machine's name, `*.ts.net` names and IP literals (400 otherwise; more names
  via `OPENBEAST_DASHBOARD_ALLOWED_HOSTS`, comma-separated). `/api/slot`
  answers any Host.

  **Restarting it alone** (after a pull, say): `./scripts/ext.sh restart
  dashboard` stops the recorded dashboard process (which saves its power
  history, metric history and log on the way out), waits for it to exit, relaunches `run.sh`, and
  reports success only once `/api/slot` answers (manifest `HEALTH_PATH`,
  within about 10 s). It also starts a stopped dashboard. It touches nothing else (model server, gate, tool server, inference unit),
  so it is safe while an eval runs.

  **Footgun: `EXTENSIONS` is empty by default.** `--publish-slot` publishes the
  tailnet route whether or not anything is listening, so with the dashboard
  disabled `:8444/api/slot` returns **502** (nothing on `:3002`) and
  `openbeast-client status` reports the slot API as unavailable. The script
  preflights `EXTENSIONS` and warns, but does not block. Order matters:

  ```bash
  ./scripts/ext.sh enable dashboard    # writes EXTENSIONS= in openbeast.conf
  ./scripts/ext.sh restart dashboard   # start this extension on a running stack
  ./scripts/setup-tailscale.sh --publish-slot
  ```
