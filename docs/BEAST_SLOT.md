# beast-slot — client/server OpenBeast

[All guides](README.md) · [Access and trust](#what-beast-slot-access-grants) · [Server](#server-side-the-rig) · [Client](#client-side-any-maclinux-device) · [Terminal guide](OMP.md)

**Status: SHIPPED 2026-07-30.** Supersedes [MAC_CLIENT_PLAN.md](MAC_CLIENT_PLAN.md)
(the thin-client prototype) with a first-class client/server architecture.

## The concept

The rig stays the fully-armed **command center** — every service it runs today
(llama.cpp, identity tool server, Open WebUI, SearXNG, extensions) keeps
running, unchanged. **beast-slot** is what the rig additionally publishes to
your tailnet: its intelligence as a consumable surface.

[Oh My Pi](OMP.md) reads this same slot for model capacity and occupancy.
Its session relay requires an enrolled HTTPS gate. Use
`openbeast-client omp doctor` to check the active rig without generating
a completion.

```
COMMAND CENTER (rig)                             CLIENT (any Mac/Linux device)
llama-server :8080                               OpenCode + mcp_server.py (stdio)
                                                 OMP + private session relay
     ▲                                                  │
     │  EDGE_GATE=true                                  │
beast-gate :8090 ◀──── tailscale :8443 ◀────────────────┘  inference only
     ▲   per-device keys · path allowlist
     │   rate caps · inference audit
     └── (EDGE_GATE=false: :8443 maps straight at llama-server —
          its WHOLE route table, see "What beast-slot access grants";
          published only behind LLAMA_API_KEY or an explicit
          --i-accept-open-inference)

dashboard   :3002 ◀──── tailscale :8444 ◀───── client.sh status   (discovery)
SearXNG     :8888 ◀──── tailscale :8889 ◀───── web_search          (default)
                        (or --local-search: client runs its own SearXNG)
beast-chat  :3003 ◀──── tailscale :8445 ◀───── a phone's browser   (opt-in console)
beast-artifact :3004 ◀─ tailscale :8446 ◀───── a phone's browser   (opt-in pages)

tools execute on the CLIENT — bash/read/write/edit act on the client's files
inference happens on the RIG — only chat/completion calls cross the tailnet
```

The load-bearing fact: **tools execute where the process runs, not where the
model runs.** The machine boundary is one OpenAI-compatible HTTP call. A
spawned agent on the laptop edits laptop files while thinking on the rig's
GPU.

**Data flow, stated plainly:** file contents the agent reads on the client are
sent to the rig as model context — the model must see data to reason about it.
Both machines are on your tailnet, so the promise is **"nothing leaves your
tailnet"**, not "nothing leaves this machine". Never expose any of this with
`tailscale funnel` — the tailnet is the security perimeter.

## What beast-slot access grants

**Inference, not filesystem.** Tools are executed by frontends (the client's own
MCP process), never by llama-server, so a tailnet device that reaches `:8443`
cannot touch the rig's files or tools — those sit behind the separate `:3001`
identity server, which is never published. See docs/RBAC_PLAN.md.

**But `:8443` is NOT "chat-only".** `tailscale serve --https=8443 →
127.0.0.1:8080` mounts `/`, publishing llama-server's *entire* route table to
every tailnet device. Verified on the reference rig: `/health`, `/props`,
`/slots`, `/v1/models`, and `GET /lora-adapters` all answer 200. Notably
reachable:

| Route | Risk |
|---|---|
| `GET /slots`, `/props` | Other sessions' metadata: context size, token counts, sampling params. Prompt *text* stays redacted unless `LLAMA_SERVER_SLOTS_DEBUG` is set — never set it on a published rig |
| `GET /metrics` | llama-server's Prometheus counters (we pass `--metrics` so the slot contract can report real queue depth). Aggregate only — no prompts — but it is a new surface on the raw path |
| `POST /lora-adapters` | Global model mutation — affects every user of the rig |
| `GET/DELETE /v1/stream/:conv_id` | Sessions are keyed only by a caller-chosen `X-Conversation-Id`; knowing an id lets you read or cancel that generation. Enumeration is blocked (`/v1/streams/lookup` only answers for ids you supply), guessing is not |
| `/infill`, `/embeddings`, `/rerank`, `/tokenize` | Extra compute surface beyond chat |

Gated on our config and safe as shipped: `POST /slots/:id` needs
`--slot-save-path` (never passed) and `POST /props` needs `--props` (off).

On a personal tailnet where you own every device, this is acceptable — it is
the same trust boundary as the chat endpoint itself. On a tailnet with users
or devices you do not own, a bearer key (below) gates all of it behind one
shared secret but does **not** shrink the surface. The fix is
**[beast-gate](#beast-gate--the-identity-aware-inference-edge)** — shipped,
opt-in, and documented below: it allowlists the OpenAI routes and gives each
device its own revocable key.

**`id_slot` is hostile input.** llama-server accepts a client-chosen `id_slot`
on completion requests. It is unauthenticated, wraps modulo the slot count
(so an out-of-range value silently lands on someone else's slot), and a client
that always pins the same slot jumps the deferred queue ahead of unpinned
callers. Harmless at `-np 1`; strip it at the proxy before serving multiple
tenants.

## Server side (the rig)

```bash
./scripts/setup-tailscale.sh                     # :443 WebUI, :8443 inference (see below)
./scripts/setup-tailscale.sh --publish-searxng   # + :8889 search for clients
./scripts/ext.sh enable dashboard                # slot API lives in the dashboard
                                                 # (must precede --publish-slot; see below)
./scripts/setup-tailscale.sh --publish-slot      # + :8444 discovery API
./scripts/setup-tailscale.sh --publish-chat      # + :8445 beast-chat console   (BEAST_CHAT=true)
./scripts/setup-tailscale.sh --publish-artifact  # + :8446 beast-artifact pages (BEAST_ARTIFACT=true)
```

Every published port, what it maps to, and the flag that adds it (each has
an `--unpublish-*` twin that reads no config, keyed by the published port):

| Tailnet port | Maps to | Flag | Who may reach it |
|---|---|---|---|
| `:443` | Open WebUI `:3000` | `setup-tailscale.sh`, but only when the RUNNING WebUI enforces login (and its default admin was rotated), or with `--i-accept-open-webui` (`ALLOW_OPEN_WEBUI=true`); otherwise the script takes `:443` down (and when tailscaled refuses that, it reports `:443` STILL PUBLISHED with the `sudo tailscale serve --https=443 off` to run, and exits non-zero) | any tailnet device; WebUI login on top |
| `:8443` | beast-gate `:8090` when `EDGE_GATE=true`; else the engine at `INFERENCE_URL` (llama-server `:8080` by default; TensorFold / vLLM `:8000`) behind `LLAMA_API_KEY`; else nothing, unless `--i-accept-open-inference`. An `INFERENCE_URL` on another machine is published only through the gate | (with `setup-tailscale.sh`, when one of those three holds) | an enrolled device key behind the gate; or whoever holds the shared key; or, acknowledged open, any tailnet device |
| `:8444/api/slot` | dashboard `:3002`, that one path only | `--publish-slot` | any tailnet device (read-only JSON) |
| `:8445` | beast-chat `:3003` (`CHAT_PORT`), or `unix:$CHAT_SOCKET` when `CHAT_LOGIN_FROM=unix` | `--publish-chat` | reads: a tailnet login on `CHAT_OPERATORS`; writes: a device key with the `chat` scope |
| `:8446` | beast-artifact `:3004` (`ARTIFACT_PORT`), or `unix:$ARTIFACT_SOCKET` when `ARTIFACT_LOGIN_FROM=unix` | `--publish-artifact` | reads: a tailnet login on `ARTIFACT_OPERATORS` (falls back to `CHAT_OPERATORS`); publishing never leaves loopback; lifecycle writes (pin, tags, visibility, rollback, delete) also accept a device key with the `artifact` scope |
| `:8447` (`NTFY_TS_PORT`) | ntfy extension `:3005` (`NTFY_PORT`) | `--publish-ntfy` | whatever `NTFY_DEFAULT_ACCESS` says: open to the tailnet by default |
| `:8447` (spark-1, the rig) | the whole dashboard `:3002` (page, `/api/status`, `/api/cluster`, the v3 detail routes) | by hand: `tailscale serve --bg --https=8447 http://127.0.0.1:3002` ([below](#the-status-dashboard-8447)); a host running ntfy publishes it on `NTFY_TS_PORT` (e.g. `:8448`) instead | reachable tailnet devices can read metrics. [Ask](BEAST_WATCH.md#ask-beast-watch) needs a separate socket mount and operator identity |
| `:8889` | SearXNG `:8888` | `--publish-searxng` | any tailnet device, unauthenticated |
| `:8448` (`BEAST_VIDEO_TS_PORT`, the 5090 rig) | beast-diffusion's page `:3010` (`BEAST_VIDEO_PORT`) | not `setup-tailscale.sh`: `scripts/video.sh publish` (`unpublish` takes it down; `scripts/uninstall.sh` does too) — [BEAST_DIFFUSION.md](BEAST_DIFFUSION.md) | any tailnet device, no accounts: submit, delete and download jobs |

`:8445` and `:8446` are the two surfaces that are *not* inference-shaped and
deliberately not behind beast-gate; each enforces its own read/write rule
in-process ([`BEAST_CHAT.md`](BEAST_CHAT.md), [`BEAST_ARTIFACT.md`](BEAST_ARTIFACT.md)).
The identity tool server (`:3001`), the agent router (`:8088`) and
llama-server's own port are never published.

**`:8443` is not published keyless by accident.** `setup-tailscale.sh`
mounts it in exactly one of three states, checked in this order:

1. `EDGE_GATE=true` → at beast-gate (per-device keys, the recommended one).
2. `LLAMA_API_KEY` set → at the engine, behind that one shared key.
3. `--i-accept-open-inference` → at the engine with **no** key. The flag is
   recorded as `ALLOW_OPEN_INFERENCE=true` in `openbeast.conf`, so later
   re-runs keep publishing; delete the line to take it back.

With none of the three it prints the choices, leaves `:8443` unpublished
and **takes down a raw `:8443` mount an earlier run left** — so re-running
the script on an older keyless rig unpublishes inference until you pick one.
`scripts/doctor.sh` matches: a keyless raw `:8443` is a FAIL, and a WARN
once `ALLOW_OPEN_INFERENCE=true` acknowledges it. Before 2026-10-09 the
script published raw llama-server to the whole tailnet with no question.

A raw mount (2 or 3) points where beast-gate's upstream does: the engine at
`INFERENCE_URL`, so a TensorFold or vLLM box gets `:8443 → :8000`, not a
502 from a fixed `:8080`. When `INFERENCE_URL` names another machine the
script refuses the raw mount (and takes down an old one) and points at
`EDGE_GATE=true` instead: a raw `tailscale serve` of a remote engine would
put no identity at all in front of it.

`tailscale serve --bg` mounts persist, so a raw `:8443` made behind
`LLAMA_API_KEY` outlives that key. `scripts/serve.sh` therefore asks
`tailscale serve status` before it starts a **keyless** llama-server: if
`:8443` still proxies straight to its port, it refuses (exit 3, like a
keyless network bind) unless `ALLOW_OPEN_INFERENCE=true`. Fix it by setting
the key again, by `EDGE_GATE=true` plus a re-run of `setup-tailscale.sh`
(which repoints `:8443` at the gate), or with
`sudo tailscale serve --https=8443 off`. Only a real answer refuses: a box
without tailscale, or a tailscaled that does not answer within 3 s, starts
as before, and `doctor.sh` still FAILs the keyless mount once it answers.

**Gate drift.** The mount and `EDGE_GATE` can disagree: on the rig (2026-11-22)
`:8443` still proxied to llama-server `:8080` while `openbeast.conf` said
`EDGE_GATE=true`, so every enrolled device key reached llama-server and got its
401. `doctor.sh` reads `tailscale serve status` (no root) and FAILs either way:
`EDGE_GATE=true` with `:8443` not at the gate port (`EDGE_PORT`, default 8090),
with the exact fix `tailscale serve --bg --https=8443 http://127.0.0.1:<EDGE_PORT>`;
and `:8443` at the gate port with `EDGE_GATE` off (the gate is not started:
502). The re-point needs root or tailscaled's operator: once,
`sudo tailscale set --operator=$USER`. `setup-tailscale.sh` prints that same
hint whenever a `tailscale serve` call is refused.
Offline this needs nothing: `tailscale serve status` reads local state.

**Order matters.** The slot API is served by the dashboard *extension*, and
`EXTENSIONS` is empty by default. Publishing before enabling it (and
restarting) leaves `:8444` proxying to a port nothing is listening on, so
clients get **502**, not a clean "not published" — `setup-tailscale.sh`
warns but does not block. `openbeast-client status` treats a missing slot
API as informational, so a client will look healthy while silently flying
blind about what the rig is serving. Its `!` line does say which failure
it saw: a 502 means the dashboard is not running, a 404 means the path is
not published, a 503 (retried once) means the dashboard is busy, and no
answer within the probe timeout (5 s, or 2 s once `/health` was silent) is
reported as such, with the timeout it used. On a rig whose `backend` is not
llama, it also flags an opencode default that is not the id the rig
serves. `refresh-config` pins the id `/api/slot` reports whenever
`/v1/models` cannot be read.

### The status dashboard (`:8447`)

[beast-watch](BEAST_WATCH.md), the `dashboard` extension that serves
`/api/slot`, also serves a read-only status page. Its optional
[Ask panel](BEAST_WATCH.md#ask-beast-watch) requires the private socket
mount instead of the TCP example here. spark-1 and the rig publish it whole,
tailnet-only, on `:8447`:

```bash
tailscale serve --bg --https=8447 http://127.0.0.1:3002   # once; persists
# then, from any tailnet device:
#   https://spark-1.example.ts.net:8447   (the Spark pair: spark-1 + spark-2)
#   https://beast.example.ts.net:8447     (the RTX 5090 rig, one node)
```

(`--publish-ntfy` also uses `:8447` by default; on a host that keeps the
dashboard there it refuses, and `NTFY_TS_PORT=8448` in `openbeast.conf`
publishes ntfy on another port instead:
[extensions/ntfy/README.md § Port clash](../extensions/ntfy/README.md#port-clash-spark-1-and-the-rig-keep-the-dashboard-on-8447).)

The home page leads with the overall verdict (with the reason when
something is wrong), the served model, engine and unit uptime, tokens/s,
requests running and waiting, KV cache, latency, one power figure (the
cluster's watts now and the 1 h average), gate activity, services up and
active alerts, then a tile per node and a card per area. Each opens a detail
page (hash routes, deep-linkable): `#/serving` (latency percentiles,
speculative decoding, tokens per hour and day, history charts),
`#/nodes/<name>` (every metric with history: GPU, memory, temperature,
power, clocks and throttle reasons, CPU, RAM, disk, fabric per port),
`#/power` (the full power view below), `#/gate`, `#/services`, `#/tools`,
`#/events` (the persisted timeline and the alert rules) and `#/history`
(the last 24 h, daily rollups, what served when). Alerts (node unreachable,
model down or stalled, GPU hot, memory near the memguard floor, throttling,
disk low, gate error spike, KV full, a service down) have documented
`DASHBOARD_ALERT_*` thresholds: `extensions/README.md`. Its monitoring routes, all
read-only and Host-pinned like the page: `GET /api/status` (v1 keys
unchanged, plus `serving`, `gate`, `service_list`, `events`, `alerts`,
`health`, `summary`), `GET /api/cluster` (with `power`),
`GET /api/power?window=`, `GET /api/serving?window=`,
`GET /api/node/<name>?window=`, `GET /api/history?metric=&window=`,
`GET /api/events`, `GET /api/alerts` and `GET /api/daily`. None of them
changes `/api/slot`, which stays byte-identical.

What the power figures cover, plainly: on a **DGX Spark** it is the **GPU
rail only**. GB10 exposes no module or system power (nvidia-smi module
power and the power limits read N/A; no hwmon, RAPL or powercap power
sensor), so the box's real draw is higher and needs a wall meter to see. On
the **RTX 5090 rig** it is the card's board power plus the CPU package (the
Ryzen's `PPT`), labelled `GPU + CPU package`: still not the wall.
Averages come from NVML's GPU energy counter where the driver has one, are
time-weighted, and show their coverage: a gap is never counted as zero.
History survives a dashboard restart (`.run/dashboard-power.json`). An
optional `DASHBOARD_KWH_PRICE` adds a cost line. Detail and the sensor
caveats: [`extensions/README.md`](../extensions/README.md).

Peers come from `DASHBOARD_PEERS` (openbeast.conf, ssh targets), or, unset,
from `scripts/backends/cluster.env` `CLUSTER_NODES`, so spark-1 shows
spark-2 with no setting and the rig shows itself alone. A background thread
reads each peer every 5 s with one fixed read-only script over `ssh -o
BatchMode=yes -o ConnectTimeout=3`, capped at 6 s; no request can trigger
or shape it, and a silent peer reads **unreachable**. The page is
self-contained (vendored Geist fonts, no CDN; a strict CSP), works offline,
answers only GET (405 otherwise); its only controls pick the chart window.
Restart it alone, for example after a pull, with `./scripts/ext.sh restart
dashboard`: nothing else restarts, and it says "Restarted" only once the
new process answers `/api/slot`. Detail: [`extensions/README.md`](../extensions/README.md).

### The `/api/slot` discovery contract (version 3)

`GET https://<rig>:8444/api/slot` — read-only JSON. `--publish-slot` mounts
*only* this path (`tailscale serve --set-path`), so `:8444` exposes nothing
else. The full dashboard (page, `/api/status`) is reachable tailnet-wide only
where `:8447` is mounted by hand (spark-1 and the rig today; see the port
table). If that path-scoped mount fails, the script
exits with an error and mounts nothing wider. The whole dashboard is mounted
on `:8444` in only one case: a tailscale build whose `serve --help` has no
`--set-path` at all. The script prints a NOTE when it does that. Re-running
`--publish-slot` on a tailscale that has `--set-path` resets `:8444` first
(`serve --https=8444 off`), so a whole-dashboard `/` handler an older run or
build left is removed rather than kept beside `/api/slot` — tailscale keeps
one handler per path. `scripts/doctor.sh` WARNs while `:8444` still carries
a `/` handler. The answer is gathered at most once every
1.5 s and shared by every caller in that window, so it can be up to 1.5 s
old; do not poll faster than that. The dashboard serves at most 16
connections at once and answers **503** with `Retry-After: 1` beyond that —
retry, it is not an outage. A connection must deliver its whole request
line and headers within 5 s or it is cut, so slow senders cannot hold those
16. All upstream probes for one answer run at once, under a 3 s overall
deadline. A probe still out at the deadline counts as down or `null`, so a
hung model server shows up as `healthy: false` instead of a timeout.
`/api/slot` itself is deliberately not `Host`-pinned, so a client may dial
it by any name. The dashboard page and its other routes (`/api/status`,
`/api/cluster`, the detail routes) are: like beast-chat and beast-artifact,
they refuse (400) any `Host` that is not loopback, this machine's name, a
`*.ts.net` name or an IP address. That is the DNS-rebinding guard in
`agents/hostpolicy.py`, and `DASHBOARD_ALLOWED_HOSTS` (also read as
`OPENBEAST_DASHBOARD_ALLOWED_HOSTS`) adds names. The `/api/slot` body:

```json
{
  "beast_slot": 3,
  "min_client": 1,
  "release": {"version": "2.0.0", "commit": "8ee95cd5a1b2"},
  "healthy": true,
  "model": {"id": "heretic-v2-27b-mtp-q5", "ctx": 262144},
  "slots": {"total": 1, "busy": 0},
  "capacity": {
    "ctx_shared": true,
    "ctx_total": 262144,
    "queue_deferred": 0,
    "serving_profile": "mtp-single-slot"
  },
  "services": {"model": true, "tools": true, "webui": true, "search": true},
  "auth": "open"
}
```

`services` may carry more keys than these four; a client should ignore the
ones it does not know. With `INSTINCT=true` the dashboard adds
`"instinct": true|false` (beast-instinct's `/health` on `:8094`); the key is
absent when instinct is off. With `BEAST_DEN=true` it adds `"den": true|false`
by the same rule: `true` when beast-chat, which carries the den's routes, is
on and its `/api/den/health` (asked with beast-chat's locality token, from
the same host) answers 200 with `"enabled": true`; `false` for a beast-chat
started before the den was switched on; absent when the den is off. It is
only a bool, never a terminal count or id, because this document is
unauthenticated. beast-den adds no port and no tailnet mount: its routes
ride beast-chat's `:8445` ([BEAST_DEN.md](BEAST_DEN.md)).

**`auth` tells a client what it will actually need to present**, and has four
values. Treat any *unknown* value as "authentication required, kind
unspecified" rather than switching exhaustively — the set can grow:

| value | meaning |
|---|---|
| `open` | no credential required (personal tailnet, gate off, no key) |
| `key` | one shared `LLAMA_API_KEY` gates the endpoint |
| `device` | beast-gate is on: you need your own enrolled device key |
| `anon` | beast-gate is on, `EDGE_ALLOW_ANON=true` and **`.run/clients.json` has never been written**, so every caller is served as a single `anon` device — the gate is up, per-device identity is **not** in force. The moment a registry exists the gate ignores `ALLOW_ANON` for good (keyless callers get 401 — even after `clients.sh remove` empties it) and this reads `device` |

`device` and `anon` were added alongside beast-gate. This is an additive
change to an existing field's value set, not a rename, so `min_client` stays
1 — but a client that hard-codes `== "open"` to mean "no auth needed" was
already wrong and will now be wrong more often.

**v2 and v3 are purely additive** — every v1 field keeps its name and
meaning, so v1 clients keep working and `min_client` stays 1. v3 added one
field, `release` (below). Bump `min_client` only when a
field is removed or its meaning changes. A client should compare its own
understood version against `beast_slot` (newer rig → unknown fields ignored,
still safe) and against `min_client` (rig demands newer → update the client);
`openbeast-client status` does exactly this and warns without failing.

- **`release`** (v3) is which OpenBeast release the rig's checkout is:
  `version` is the root `VERSION` file (the release the checkout was cut
  from or moves toward; each release PR bumps it), `commit` the 12-hex short
  `HEAD` commit. Either is `null` when it cannot be read (no `VERSION`, no
  git); a v2 rig has no `release` at all. It is read once every 5 minutes,
  not per request, so it trails a pull by up to that long (the stack
  restarts after one anyway). It says nothing else about the box: no path,
  branch or remote. `openbeast-client status` warns when the rig's
  `version` differs from the client's own; the same two values on a box come
  from `./start.sh --version`, the "Release" row of `scripts/doctor.sh` and
  `openbeast-client version` (all from `scripts/lib/release.sh`).
- `model.id` is the **real loaded model** (from `/v1/models`, falling back to
  `/props`) — llama-server ignores the model name clients request, so this is
  how a client knows what it's actually talking to.
- `slots` is **data, not an assumption**. Today's MTP default serves `-np 1`:
  one slot, concurrent requests (your WebUI turn + a remote client's turn)
  queue FIFO. Switching between conversations is cheaper than it sounds — the
  server saves the displaced conversation's KV state into a global RAM prompt
  cache (sized by `serve.sh` to 35% of host RAM, at most 48 GiB:
  `PROMPT_CACHE_RAM_MB`; 0 = llama-server's own 8 GiB default) and restores
  it later, so a handoff costs a RAM copy,
  not a full reprocess. A multi-slot profile answers the **same shape** with
  bigger numbers and `serving_profile: "batched-multi-slot"`; clients must not
  hard-code 1.
- **`capacity` answers "how much can this rig actually take", which
  `slots.total` × `model.ctx` does not.** Under `--kv-unified` (our default)
  every slot advertises the *full* context while all slots draw on ONE pool,
  so a 6-slot rig publishing `ctx: 358400` has 358400 tokens **shared**, not
  6×. `ctx_shared` tells you which arithmetic applies and `ctx_total` does it
  for you; both are `null` when the launch path can't be read — never a guess.
  Note the sharp edge `capacity` describes but cannot fix: when the unified
  pool runs dry, llama-server purges the *lowest-numbered* idle slot's cache,
  deterministically. For real per-tenant isolation serve
  `--no-kv-unified -np N -c (N × per-tenant)` and accept the lower efficiency.
- `slots.busy` counts only *in-flight* generations, so it is a liveness
  signal; `capacity.queue_deferred` is the load signal (llama-server's
  `requests_deferred`). It is `null` unless the server runs with `--metrics`,
  which `serve.sh` now passes by default.
- On `--no-slots`, `busy` is `null` but `ctx` still resolves from `/props`.
- Never contains prompt text, sampling params, or key material.
- **`admission`** (additive, only while beast-gate is on — a gate-off answer
  is unchanged): `{"per_device_inflight": N, "per_device_rate_per_min": R}`,
  the gate's default per-device limits. `slots.total` is what the server can
  run at once; `per_device_inflight` is how many of those ONE device is
  admitted (`EDGE_MAX_INFLIGHT`, else `INFERENCE_SLOTS`, else 2). Size a
  client's parallel agents to the smaller of the two; past it the gate answers
  429 with `Retry-After`. A device enrolled with its own `--rate` has that
  rate instead of R.
  While the gate has a default reply cap, the block also carries
  `"max_tokens_default": N`: the `max_tokens` the gate gives a generation
  request that names none (`GATE_DEFAULT_MAX_TOKENS`,
  [SPARK_HYDRA.md E7a](SPARK_HYDRA.md#e7a-beast-gates-default-max_tokens)).
  Absent means off, or a rig older than the field. It is the gate-wide
  value: a device whose registry row sets its own `max_tokens_default` gets
  that instead, and the slot does not say so. `openbeast-client limits`
  prints it next to the cap opencode sends.
- How the answer is gathered: every upstream probe of one document runs at
  once, bounded by a 3 s deadline; a probe still out then reads as no answer
  (`healthy: false`, `null`), never as a hang. `/api/slot` and the dashboard's
  own `/api/status` ask many of the same upstreams: a probe one of them
  already has in flight is **shared** with the other (it waits on the same
  answer), so an open dashboard page can no longer make `/api/slot` report a
  healthy model down. The probes never follow an HTTP redirect — a 3xx reads
  as no answer — and the bearer key (keyed mode, below) is never copied onto
  a redirected request.

**Rigs served by vLLM or TensorFold** (`INFERENCE_BACKEND`, see
[`DGX_SPARK_PLAN.md`](DGX_SPARK_PLAN.md)) answer the same version-3
contract with two additive fields that appear **only** there — a llama rig's
answer is unchanged, so a missing `backend` means `llama`:

| field | vLLM | TensorFold |
|---|---|---|
| `backend` | `"vllm"` | `"tensorfold"` |
| `model.ctx` | `/v1/models` `max_model_len` (the per-request window) | `/health` `context_length` |
| `slots.total` | `INFERENCE_SLOTS` from the rig's conf (its `--max-num-seqs`) — vLLM does not expose it | `INFERENCE_SLOTS` (its `--parallel`), else `/health` `streams.max` |
| `slots.busy` | `vllm:num_requests_running` (summed over engines) | `/health` `requests_running` |
| `capacity.ctx_shared` | `true` — PagedAttention draws every sequence from one block pool | `true` when `/health` has `pool_tokens` — every stream draws on one pool |
| `capacity.ctx_total` | `null` — the pool's size in tokens is not published without guessing | `/health` `pool_tokens` |
| `capacity.queue_deferred` | `vllm:num_requests_waiting` | `null` |
| `capacity.kv_usage` | `vllm:kv_cache_usage_perc`, a 0..1 fraction (fullest engine) | `1 - pool_free_tokens / pool_tokens` (kept prompts count as used) |
| `capacity.serving_profile` | `single-slot` / `batched-multi-slot` / `unknown`, from `slots.total` | same |

A TensorFold `/health` whose `iteration_s` (how long rank 0's current
iteration has run) is past 120 s reads as `healthy: false` and
`services.model: false`: a pair whose other rank is frozen or rebooting
keeps answering `ok: true` while every request hangs.

`mtp-single-slot` stays a llama-only value (vLLM's MTP batches). Unknown
`serving_profile` values should be treated as "unknown", like `auth`.

**Engines behind the llama API** (Basalt, the RTX 5090's rollback and speed
profile, its default engine 2026-11-24 to 2026-12-14; Maya) answer the llama-shaped document (`/health`, `/props`,
`/slots` are probed as llama-server's) plus `backend` with the engine's
name (`"basalt"`), and their one slot is `single-slot`, not
`mtp-single-slot` (that label is llama.cpp's MTP serve scripts'; until
2026-11-25 the rig's Basalt reported it and no `backend`). The `backend`
matters to clients: Basalt 404s a model id it does not serve
(`model_not_found`), unlike llama-server, so `openbeast-client` gives
opencode exactly the served ids for any `backend` other than llama.

## Client side (any Mac/Linux device)

```bash
# on the tailnet, then:
git clone https://github.com/MaximilianKhan/openbeast && cd openbeast
./scripts/setup-client.sh                        # auto-detects the rig ('beast')
```

Either way the client runs from its own copy, `~/.openbeast-client/repo`, not
from the clone: made from the clone's checked-out commit (no network), so the
clone can live anywhere, including `~/Documents` on a Mac, where a background
process (what starts the tool server) is denied access. `--in-place` runs the
clone itself instead, for developing OpenBeast.
Or without a clone: fetch just the script and it makes its own slim checkout.
Flags: `--host <fqdn>` (multiple rigs / non-default name), `--api-key-stdin`
(keyed rig: paste the key, it stays out of `ps`; `--api-key <key>` also works), `--name <rig>` (its
name in the rig registry), `--no-search`, `--local-search` (own SearXNG container via Docker
Desktop/Engine — bridge network, loopback-only port map), `--wheelhouse <dir>`
(install the hash-pinned python deps from a wheelhouse, no index: the offline
install, [BEAST_APPS.md § Offline client](BEAST_APPS.md#offline-client)),
`--uninstall` (with `--purge-logs`, below).

What lands: an isolated venv + slim checkout under `~/.openbeast-client`,
`~/.openbeast-client.env` (0600), non-clobbering `opencode.json` merge (the
full model list + the local MCP tool server as a stdio subprocess — no daemon,
no open port, dies with OpenCode), and a `~/.local/bin/openbeast-client`
symlink — the directory is created if missing, and when it isn't on `PATH`
(the macOS default) the installer prints the exact line to add.

**The soul comes along.** Every opencode session on the client loads the same
system prompt Open WebUI runs with on the rig: `system-prompt.md` (the soul)
and `system-prompt-tools.md` (the tool conventions), copied to
`~/.openbeast-client/prompts/` with a short `opencode-client.md` note (tool
names carry the `openbeast-tools_` prefix in opencode; the WebUI's chat
workspace and `.manifest.jsonl` do not exist here), and listed first in
`opencode.json` `instructions`. Your own `instructions` entries stay as they
are; `--uninstall` removes only ours. Every sync (`use`, `rig add`,
`refresh-config`, `update`) re-copies the files. **opencode 2.0.x accepts but
ignores `instructions`** (measured on 2.0.25; 2.2.0 and 2.3.x load them; the
Sparks run 2.3.2), and
`openbeast-client status` says so: `brew upgrade opencode`, then
`opencode service restart`. Details:
[SPARK_HYDRA.md § F3](SPARK_HYDRA.md#f3-what-the-client-writes-into-opencode).

### Using someone else's rig

A client needs **no GPU and no weights**, so joining a rig you don't own is a
first-class path — a household with one GPU box, a small team, a friend who
offered you a slot. Nothing about the install differs except where you point
it.

**The rig owner does three things, and the first one is not optional.**

**1. Turn on beast-gate before anyone else's device can reach the endpoint.**
`EDGE_GATE` is off by default, and with it off `:8443` is *raw llama-server*
(published only behind `LLAMA_API_KEY`, or keyless after
`--i-accept-open-inference`) — every peer who can use it gets the whole
route table. `POST /lora-adapters` swaps the
model for you and everyone else, `GET /slots` and `/props` leak your session
metadata and on-disk model path, `DELETE /v1/stream/:id` cancels generations,
and a client-chosen `id_slot` jumps the queue ahead of you. See
[What beast-slot access grants](#what-beast-slot-access-grants). A shared
`LLAMA_API_KEY` gates that surface behind **one secret you'd have to rotate
stack-wide to revoke one person** — it doesn't shrink the surface.

```bash
echo "EDGE_GATE=true" >> openbeast.conf
./stop.sh && ./start.sh -d
./scripts/clients.sh enroll their-laptop --label "Sam's MacBook"
#   → prints their key ONCE; send it over a channel you trust
```

**2. Give them access to the rig — and only the rig.** A Tailscale **user
invite** adds them to your tailnet, where the default ACL is allow-all: their
devices reach *every* device you own, on every port — your NAS, your SSH, your
other laptops. Use **node sharing** instead (admin console → *Share this
machine*), which exposes the rig alone. If you must invite a user, write the
restricting ACL first.

**3. Publish the client-facing surfaces.** Order matters — `--publish-slot`
maps to the dashboard extension, which ships disabled, so publishing first
yields a 502:

```bash
./scripts/ext.sh enable dashboard     # /api/slot lives here; off by default
./stop.sh && ./start.sh               # extensions load at start
./scripts/setup-tailscale.sh --publish-slot --publish-searxng   # needs sudo
```

**Verify before you hand out the key.** With no bearer,
`curl https://<rig>:8443/v1/models` must return **401** and
`curl https://<rig>:8443/slots` must return **404** (the gate's allowlist). If
either answers 200, the gate isn't in the path — go back to step 1.

Three more things that surprise owners:

- **`:443` publishes Open WebUI — with your entire chat history — to every
  peer.** `setup-tailscale.sh` sets `WEBUI_AUTH=true` only if the key is
  *absent* from `openbeast.conf`. An explicit `WEBUI_AUTH=false` blocks `:443`
  unless you pass `--i-accept-open-webui`, which is persisted as
  `ALLOW_OPEN_WEBUI=true`; with that line present you are publishing an
  unauthenticated admin panel. One exception, on the safe side: while a
  `:443` mount from an earlier run is still live, `lib/conf.sh` keeps login
  **on** whatever the file says (and warns), so a re-run takes the login-on
  path and re-publishes `:443` with login enforced. The script then prints
  the conf value and the effective one separately. Check with
  `grep -E 'WEBUI_AUTH|ALLOW_OPEN_WEBUI' openbeast.conf` before inviting anyone.
- **`--publish-searxng` is unauthenticated and unmetered, and beast-gate does
  not front it.** Every search a guest runs exits from *your* IP and is
  attributed to you upstream. Skip the flag and have them install with
  `--local-search` if you'd rather not wear that.
- **You can be denied service by your own guest.** One client with a large
  `max_tokens` holds a single-slot rig for as long as it likes; beast-gate
  rate-limits *requests*, not tokens or wall-clock, so `--rate` won't save you.
  Until per-request budgets land ([roadmap](#roadmap-behind-the-same-contract)),
  the controls are social: enroll people you'd lend the machine to, watch
  `.run/inference-audit.jsonl`, and `./scripts/clients.sh revoke <id>` — new
  requests fail at once, and a generation already running is cut off within
  ~5 s (the gate re-checks enrollment, cancels the upstream request and audits
  it `revoked`; a stream that has gone silent is re-checked at its next chunk).

**You do one thing** — point the installer at their machine:

```bash
./scripts/setup-client.sh --host their-rig.their-tailnet.ts.net
```

Add `--api-key-stdin` (then paste the key) if they run [keyed mode](#keyed-mode-optional-off-by-default)
or have enrolled your device through beast-gate; skip `--publish-searxng` on
their side and pass `--local-search` on yours if you'd rather your queries never
touch their SearXNG.

> ### ⚠️ Only join a rig whose owner you trust with a shell on your laptop
>
> This is the honest threat model, and it is stronger than "they see your
> prompts."
>
> The rig owner controls what the model emits, and **the tool-call stream *is*
> model output**. Your agent executes those calls with no approval step
> ([`agents/runner.py`](../agents/runner.py) runs every returned `tool_call`
> and appends the result to the next request), `bash` is unsandboxed unless you
> set `OPENBEAST_BASH_WRAPPER`, and the credential guard in
> [`agents/tools.py`](../agents/tools.py) covers *writes only* — reads of
> `~/.ssh/id_rsa` or your own env file are not blocked. A hostile rig can
> therefore read files and run commands on your machine, and receive the output
> as the next turn's context.
>
> What a rig owner does **not** get is a *direct* route in: the rig never
> initiates a connection, the client's tool process opens no port, and nothing
> on your machine is reachable from the tailnet. The exposure runs entirely
> through the agent loop you are choosing to point at them.
>
> **Nothing prompts you before a tool call runs.** Not `openbeast-client
> agent`, and not OpenCode — its default permission map is `{"*": "allow"}`,
> and our tools arrive as MCP calls, which its native `bash`/`edit` gating
> doesn't cover. You get a console line scrolling past, and that's it.
>
> So the correct mental model is not "hosted inference provider." It is **"I am
> running their code on my laptop."** Point a client at a rig only if you'd
> give that person a shell. If you want it anyway, shrink the blast radius:
>
> - Run the client as a **dedicated user account**, or in a VM/container, with
>   nothing in its `$HOME` you'd mind losing.
> - Force confirmation in `~/.config/opencode/opencode.json` —
>   `{"permission": {"*": "ask"}}` at minimum on opencode 1.x; on 2.x the
>   rules are a list, `"permissions": [{"action": "*", "resource": "*",
>   "effect": "ask"}]` ([BEAST_APPS.md § opencode](BEAST_APPS.md#opencode)) —
>   and actually *read* each `openbeast-tools_bash` call before approving.
> - Enable the kernel sandbox (Linux clients only): `./scripts/setup-sandlock.sh`,
>   then `OPENBEAST_BASH_WRAPPER='sandlock run -p openbeast -w "$PWD" --'` in
>   `~/.openbeast-client.env` **and** in the `environment` block of
>   the `openbeast-tools` MCP entry in `~/.config/opencode/opencode.json`
>   (`mcp.servers["openbeast-tools"]` on opencode 2.x, `mcp["openbeast-tools"]`
>   on 1.x)
>   ([`SANDBOXING.md`](SANDBOXING.md) § On an OpenBeast client).
> - Use `--local-search` or `--no-search`, and don't run the client from a
>   directory holding credentials or a repo you'd mind being uploaded.
> - Watch the tool lines. A rig that answers "summarize this file" with a
>   `bash` call is attacking you — stop, and tell the owner.
>
> Note also that `agents/logs/agent-*.jsonl` accumulates the full prompts and
> file contents of every past run, so one `read_file` returns your whole
> history. It's a target, not just a privacy footnote.

**What they can see in the normal case.** They host the model, so everything
your agent sends as context — including the contents of files it reads on your
laptop — is processed on their hardware, and with beast-gate enabled it is
attributable to your device in their inference audit log.

**What you should expect from them:** slots are shared. With the rig on a
single-slot serving profile your turns queue behind theirs FIFO; llama.cpp has
no per-user fairness, no preemption and no request timeout, so a long
generation ahead of you is simply a wait. It runs both ways — *your* long
generation locks the owner out of their own machine, so don't leave an agent
looping unattended on someone else's rig. See
[Roadmap behind the same contract](#roadmap-behind-the-same-contract).

### The client CLI

**Two scripts, easy to confuse — the distinction matters:**

| script | role | takes |
|---|---|---|
| `scripts/setup-client.sh` | **installs / uninstalls** | flags — `--host`, `--api-key-stdin` / `--api-key`, `--name`, `--no-search` / `--local-search`, `--wheelhouse`, `--uninstall` [`--purge-logs`] |
| `scripts/client.sh` | **operates** | subcommands — `status`, `rigs`, `use`, `rig`, `limits`, `output-limit`, `agent`, `search`, `update`, `refresh-config`, `autosync`, `relocate`, `uninstall` |

Passing a subcommand to the installer (`setup-client.sh status`) prints a
redirect to the right script rather than a bare "unknown option".

```bash
openbeast-client status        # client doctor + live beast-slot view
openbeast-client agent "task"  # CLI agent HERE, thinking on the rig
openbeast-client search up     # local SearXNG lifecycle (--local-search installs)
openbeast-client update        # refresh checkout + pinned deps
openbeast-client rigs          # every registered rig + its /api/slot health; * = active
openbeast-client use <rig>     # switch the active rig
openbeast-client rig add <name> --host <fqdn> --api-key-stdin < <key file>
openbeast-client limits [rig]      # token limits in effect per rig (docs/LIMITS.md)
openbeast-client output-limit <tokens|16k|default> [rig]
openbeast-client relocate          # move an in-place install to ~/.openbeast-client/repo (update does this by itself)
openbeast-client refresh-config    # re-sync the opencode model catalog only
openbeast-client autosync install  # every 30 s: re-sync opencode when the rig switches models
openbeast-client autosync status   # on/off, the job's last exit code, whether its copy matches the checkout
openbeast-client autosync run      # one check now (what the job runs)
openbeast-client autosync uninstall
openbeast-client uninstall
```

**Retired model ids.** When a rig stops serving a model id (a switch on the
Sparks, a new served name), the client keeps that id in opencode's catalog for
30 days (the newest 6 at most) as an alias row: its `id`, which is what
opencode sends, is the model served now, and its name reads `<old id>  [no
longer on <rig>: sends <served id>]`. opencode remembers each session's model
and seeds a new session with the last one's, so dropping the row made every
session, old and new, fail with "Model unavailable … not available in this
session's location" (2026-12-20, DeepSeek-V4.1-Flash-1214 to
1214-DERISKED). Aliases follow later switches, leave when the id is served
again, and are kept per rig in the registry (`retired`).

**tok/s in OpenCode.** OpenCode 2.x shows generation speed only in each
reply's own footer line ("· N tok/s", its `session.tps` setting, on by
default); its sidebar and prompt footer show context and cost, never speed.
Every sync installs the TUI plugin `scripts/opencode/openbeast-tps` into
`~/.openbeast-client/opencode-plugins/openbeast-tps` and lists that directory
in `~/.config/opencode/cli.json` ("plugins", OpenCode's file for TUI-only
plugins; the user's own entries and settings are kept, a cli.json with
comments is left alone). It adds a **Speed** block to the session sidebar
(last turn, session average, time to first token) and the last turn's tok/s
to the prompt footer. The rate is OpenCode's own: generated tokens (output
plus reasoning) over the time from the first token to the end of the stream;
prefill is the separate "to first token (last turn)" line, the first step's
of the latest turn (the wait you saw; a tool-calling turn's later steps have
small cached prefills). Restart opencode to load it
(`opencode service restart`, then reopen the TUI). Off: add
`"-openbeast.tps"` to "plugins" in cli.json. Tests: `tests/test_opencode_tps.py`
(the arithmetic, with node) and `tests/test_client_rigs.py`.

**No language servers in OpenCode 2.x.** OpenCode V2 accepts an `lsp`
block in opencode.json but "does not run language servers, expose LSP tools,
or produce LSP diagnostics" (its V1 migration guide), so the client writes
none. The v5 languages' servers (pyright, gopls, clangd, rust-analyzer, zls)
are installed on the 5090 rig for other tools; reaching them from OpenCode 2.x
needs an MCP bridge (open, docs/TODO.md).

`autosync` runs a copy of `scripts/lib/client_rigs.py` and the files it reads
(`opencode.json`, `system-prompt*.md`) from `~/.openbeast-client/autosync`,
never the checkout (macOS denies a launchd agent `~/Documents`). `update`,
`refresh-config` and `autosync install` refresh that copy; `autosync status`
says when it differs from the checkout. A missing or JSONC opencode.json is
skipped with one log line an hour; the log
(`~/.openbeast-client/autosync.log`) is cut back past 1 MB. A rig key file
that cannot be read leaves the key opencode already has in place (with a
warning), and probes never follow a redirect.

### Several rigs

One client can know several rigs — the `beast` rig and the `spark-hydra`
pair, say — and switch between them. The registry is
`~/.config/openbeast/rigs.json` (0600): per rig its host, URLs, the **path**
of its 0600 key file (never the key), its default model and the last
`/api/slot` answer. One rig is **active**: `~/.openbeast-client.env` and the
`openbeast-tools` MCP entry follow it, so the tools' sub-agents and
`web_search` use it. `openbeast-client use <rig>` probes the target's
`/api/slot` and `/v1/models` first and refuses a rig that is down or rejects
the key, changing nothing (`--force` overrides). OpenCode gets one provider
per keyed rig, `openbeast-<rig>`, plus `openbeast-rig`, an alias of the active
one; each model row carries `limit.context` from that rig's `/api/slot`
`model.ctx` (the per-conversation window, not `capacity.ctx_total`, which is
one KV pool shared by every slot) and `limit.output` 32768 (per rig:
`rig add <rig> --output-limit N`). A single-rig install is migrated on first
run. Exact commands and the end-to-end check `scripts/client-e2e.sh`:
[SPARK_HYDRA.md § F2](SPARK_HYDRA.md#f2-client-mode-one-or-several-rigs).

**If `openbeast-client` isn't a command**, `~/.local/bin` isn't on your `PATH`
— the default on macOS. Either use the full path, which always works:

```bash
~/.openbeast-client/repo/scripts/client.sh status
```

or add the directory (the installer prints this line for your shell):

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zprofile   # zsh (macOS default)
```

`status` checks: env file, venv packages, tailscale up, rig API reachable
(with bearer when keyed), beast-slot discovery, search reachable, opencode
wiring, and whether opencode loads the soul (informational: an opencode that
ignores `instructions` is named with the upgrade, without failing status). RBAC deliberately does not apply to the client path — it's your
device; `OPENBEAST_MCP_TOOLS` is the scoping lever if a shared client ever
needs one.

### Uninstall, and a clean reinstall

```bash
./scripts/setup-client.sh --uninstall              # remove client mode
./scripts/setup-client.sh --host <rig-fqdn>        # reinstall fresh
```

Re-running the installer over an existing install is safe and idempotent, so
a full uninstall→reinstall is only needed when you want a genuinely clean
slate (e.g. a rebuilt venv, or after changing Python).

**What uninstall removes:** `~/.openbeast-client` (venv + any slim checkout),
`~/.openbeast-client.env`, the `~/.local/bin/openbeast-client` symlink, our
entries in `opencode.json` (the `openbeast-*` providers, the `openbeast-tools`
server, a default model still pointing at ours, the soul's `instructions`
entries; any container they leave empty goes too), and the
`--local-search` SearXNG container. Foreign keys in `opencode.json` are
preserved — only entries matching *our* install are touched.

**What it deliberately does NOT remove:**

- **Your git checkout.** It's yours; delete it manually if you want.
- **Agent transcripts** (`agents/logs/agent-*.jsonl`) in a clone the client
  ran from in place (`--in-place`, or an install older than 2026-11-27; a
  client on its own copy keeps them under `~/.openbeast-client`, which goes). These hold full prompts *and* the contents of every file
  an agent read on that machine, so uninstall names the path and leaves them
  rather than deleting data inside your own repo. Add `--purge-logs` to
  delete them.

> **`--purge-logs` refuses to run against a rig checkout** (one with
> `openbeast.conf`, `weights/`, or a live supervisor). A client teardown must
> never destroy a server's agent history — they share a repo layout, and the
> mistake is unrecoverable because `agents/logs/` is gitignored.

## beast-gate — the identity-aware inference edge

Everything above describes the *raw* topology, where `:8443` maps straight to
llama-server. That is fine for a rig only you can reach. The moment more than
one person or device shares it, three facts bite (all verified in the vendored
llama.cpp source):

- **llama-server has no users.** One flat API key, no per-caller attribution,
  no per-caller limits. Every WebUI user, laptop, and spawned agent collapses
  into one anonymous caller.
- **Slot assignment is opportunistic**, by longest-common-prefix then LRU —
  never by identity. And `id_slot` from a client is unauthenticated, wraps
  modulo the slot count onto someone else's slot, and jumps the deferred queue.
- **There is no admission control.** The task queue is an unbounded deque with
  no per-request timeout and no preemption, so one remote agent loop can
  monopolize the rig indefinitely.

`agents/edge.py` is the missing hop — the one place on the inference path
where identity exists. Enable it:

```bash
# rig
echo "EDGE_GATE=true" >> openbeast.conf
./scripts/clients.sh enroll laptop-air --label "MacBook Air"   # prints the key ONCE
./stop.sh && ./start.sh -d
./scripts/setup-tailscale.sh          # repoints :8443 at the gate

# client
./scripts/setup-client.sh --api-key-stdin   # paste the key from enroll; it stays out of ps
```

What each remote request now passes through:

| Control | Behavior |
|---|---|
| **Per-device keys** | Bearer key per device, matched against sha256 in `.run/clients.json`. Hot-reloaded — `clients.sh revoke` blocks the **next** request from that device within seconds, with no llama-server restart (a restart would destroy your KV cache and every live stream). A generation already running is cut off too: the gate re-checks the caller's enrollment every 5 s, both while waiting for the first byte and as stream chunks arrive, cancels the upstream request and audits the row as `revoked`. One limit: a stream that has gone silent after its headers is not re-checked until its next chunk. `clients.sh` warns on enroll, rotate and revoke when `EDGE_GATE` is not `true` (the keys then gate nothing), and `doctor.sh` FAILs "devices enrolled but EDGE_GATE is not true" |
| **Path allowlist** | Only `/health`, `/v1/models`, `/v1/chat/completions`, `/v1/completions`, `/v1/embeddings`. Everything else is **404** — not 403, so a remote caller learns nothing about what exists. `/lora-adapters`, `/slots`, `/props`, `/v1/stream`, `/infill` stop existing for remote callers |
| **Tenancy knobs** | Client `id_slot` stripped unconditionally; re-injected only from the server-side device→slot map. On `/v1/chat/completions`, `/v1/completions` and `/v1/embeddings` a non-empty body that is not a UTF-8 JSON object, or that nests deeper than 64 levels, is refused with **400** and never forwarded — a body the gate cannot parse would otherwise reach llama-server with every tenancy knob intact. A body over **8 MiB** is refused with **413** (`EDGE_MAX_BODY`, bytes; it was 32 MiB) |
| **Inline media only** | An `image_url`, `input_audio` or `input_video` part (llama-server's shapes), or an `audio_url` or `video_url` part (vLLM's), must carry its media inline — a `data:` URI, or the bare base64 OpenAI's audio shape uses. A part that names a URL (`http://…`, `file://…`, anything with a scheme, or a scheme-less value starting `http`) is refused with **400**: with a multimodal model loaded the engine would fetch it from the rig's own loopback (llama-server's media download, vLLM's MediaConnector — the rule covers every engine the gate fronts), which hands a remote device a way to read the rig's local services and LAN. `EDGE_ALLOW_MEDIA_URLS=true` forwards such parts again. The agent router applies the same rule to WebUI and loopback callers (one shared implementation, `agents/mediapolicy.py`), with no opt-out |
| **Session isolation** | `X-Conversation-Id` namespaced per device, so two devices can neither collide on nor cancel each other's stream sessions |
| **Identity headers** | Whatever identity a device types is dropped before the request goes upstream: every header whose name starts `X-OpenWebUI-` (user role, id, name, email, the identity JWT, the chat id) or `Tailscale-`, every `X-OpenBeast-*` header but the request id (the device id, the rig-local token, a device key), and `X-Hydra-Caller`. The gate then sets `X-OpenBeast-Device` to the device it authenticated. The prefixes are the ones beast-hydra strips, from one definition in `agents/hostpolicy.py` |
| **Browser pages** | A keyless request that carries `Origin`, or any `Sec-Fetch-Site` other than `none` (cross-site, same-site, and same-origin: what a DNS-rebinding page on the gate's own port sends), is refused with **403** in every mode. It matters under `EDGE_ALLOW_ANON`, where a keyless caller is otherwise served. A request with a device key is a client, not a page |
| **Admission control** | Token bucket (`EDGE_RATE_LIMIT`, default 120/min) plus an in-flight cap (`EDGE_MAX_INFLIGHT`, default `INFERENCE_SLOTS` when set, else 2; published as `/api/slot` `admission`; one device can be given its own with `clients.sh enroll --max-inflight N` or `clients.sh max-inflight <id> N`) per device → 429 with `Retry-After`. Both count **generations**, not HTTP requests: a `prompt`/`input` array or `n` > 1 makes llama-server run prompts × `n` tasks, so such a request holds (and pays for) that many units, and one that fans out past `EDGE_MAX_INFLIGHT` is refused with 400 — split it, or raise the cap. `GET /v1/models` generates nothing, so it pays one rate token but never holds an in-flight unit (it answers while the device's streams run); `/health` is exempt from both |
| **Audit + metering** | One line per completion in `.run/inference-audit.jsonl`: `request_id`, `device`, `device_uid`, `user_claimed`, model (client-supplied, so recorded only as a string cut to 128 chars — upstream still receives it whole), status, duration, prompt/completion tokens (the gate sets `stream_options.include_usage` so the streaming path meters too; a non-streaming reply too large to buffer is metered from its tail). A request the client abandons is recorded as `outcome: client_disconnect`, not `ok`: while still waiting for the first byte the upstream request is cancelled, the in-flight unit released and the row carries status **499**; mid-body it keeps the upstream's status, and its tokens may be null, since the usage chunk never arrived. A request cut off because its device was revoked is `outcome: revoked` (401 before the first byte). A stream the model server breaks off mid-body is `upstream_error` (502), not blamed on the client. Never content, never key material. Prometheus at `/gate/metrics` (authenticated — see Introspection below). Rotated by `scripts/logrotate-openbeast.conf`. A 429 refusal (`rate_limited`, `max_inflight`) is audited too, up to 20 rows per device and reason per minute; past that the refusals are counted, and the first refusal of the next minute writes one summary row first, `outcome: "<reason>_suppressed"` with `suppressed` (the count) and `window_s`, so a device in a retry loop cannot grow the file without bound. `/gate/metrics` keeps every refusal |
| **Attribution rules** | `device` is the **authenticated** identity. `device_uid` binds the *enrollment*, so a removed-and-re-enrolled `laptop-air` is a distinct device in the trail rather than inheriting its predecessor's history — **join on `device_uid`**, not `device`. `user_claimed` is a client-supplied header and is not proof of anything. `request_id` is echoed to the caller as `X-OpenBeast-Request-Id`, so "what happened to my 11:04 request" is answerable exactly. Unauthenticated rejects are counted in metrics and logged with a key fingerprint, but deliberately not written to the audit file — otherwise any tailnet peer could grow it without bound. For the same reason the log line is throttled: the first 10 per reason per minute, then one "suppressed N more" summary (the exact count stays in `/gate/metrics`) |
| **Introspection** | `/gate/health` and `/gate/metrics` carry the device roster and per-device usage, so the full view needs the rig-local token (`.run/edge-local.token`, 0600, minted per gate start — start.sh/healthcheck/doctor read it). An enrolled device key gets **its own** series from `/gate/metrics` and nothing else (no other device's usage, no `denied_total`), and liveness only from `/gate/health` (no roster size, no upstream URL). Peer address is deliberately NOT used: `tailscale serve` proxies from 127.0.0.1, so every tailnet caller looks local. With no credential `/gate/health` returns liveness only and `/gate/metrics` 404s |

**Fails closed.** With `EDGE_GATE=true` and no devices enrolled, remote callers
get 401 — an empty registry never means "everyone is welcome". `EDGE_ALLOW_ANON=true`
opts out, at the cost of attribution and revocation — but only while
`.run/clients.json` has never been written. Once the file exists the gate
ignores `EDGE_ALLOW_ANON` for good: emptied again by `clients.sh remove`, or
deleted / moved aside later (`.run/clients.enrolled`, written beside it,
remembers), a missing or unknown key is still a 401 — to really start over
as a fresh rig, delete both files. A corrupt or half-written registry
keeps the last good device map rather than opening up; one that cannot be
read at the gate's first load refuses every caller (`registry_unreadable`)
and logs the repair command once.

**Your local command center is untouched.** Open WebUI and the agent router
keep talking to llama-server on loopback exactly as before. Enabling the gate
changes what the *tailnet* sees, not what the rig does.

### Device enrollment

The synopsis is `./scripts/clients.sh --help` (the script's header); today:

```bash
./scripts/clients.sh enroll <id> [--label "…"] [--slot N] [--rate N] [--max-inflight N] [--scope S] [--login L] [--expires DAYS] [--class C]
./scripts/clients.sh list [--json]
./scripts/clients.sh show <id> [--json]
./scripts/clients.sh scope <id> add|remove <name> [--expires DAYS|never]   # beast-chat honours the expiry (docs/BEAST_DEN.md)
./scripts/clients.sh class <id> laptop|phone|server|none   # the den's per-class defaults
./scripts/clients.sh max-tokens <id> N|0|default   # docs/LIMITS.md
./scripts/clients.sh max-inflight <id> N|default    # this device's concurrent generations
./scripts/clients.sh revoke <id>      # lost laptop — effective in seconds
./scripts/clients.sh unrevoke <id>
./scripts/clients.sh rotate <id>      # new key, same device identity
./scripts/clients.sh remove <id> --yes   # hard delete, drops the audit row; refuses without --yes
```

The registry (`.run/clients.json`, mode 0600) stores **only the sha256** of
each key — a key is printed exactly once, at enroll time, and is not
recoverable. Revoked devices stay in the file so the audit trail keeps
resolving their id.

### Per-device slot affinity

`--slot N` at enroll time pins a device to a specific llama-server slot. The
gate injects it server-side (never trusting the client's). Two caveats worth
internalizing before relying on it:

- It only means anything with a **multi-slot serving profile** (`-np > 1`).
  Our MTP default is `-np 1`, where every request lands on slot 0 anyway.
- Under `--kv-unified`, pinning reserves a **slot, not KV**. Slots share one
  pool, and pool exhaustion purges the lowest-numbered idle slot's cache. For
  real isolation serve `--no-kv-unified -np N -c (N × per-tenant)`.

## Keyed mode (optional, off by default)

Tailnet device identity is the default boundary. Enable a bearer the day your
tailnet includes devices or users you don't fully own:

```bash
# rig: set the key and restart
echo "LLAMA_API_KEY=$(openssl rand -hex 32)" >> openbeast.conf && chmod 600 openbeast.conf
./stop.sh && ./start.sh -d
# client: re-run setup with the key
./scripts/setup-client.sh --api-key-stdin    # paste the key; it stays out of ps
```

When `LLAMA_API_KEY` is set, the whole stack presents it: serve.sh hands it
to llama-server through the environment (never argv, where `ps` shows it to
every local user), WebUI (compose), healthcheck, the dashboard's probes, the
router's classify call, the agent runner (`OPENBEAST_API_KEY`/`OPENAI_API_KEY`
env or `--api-key`), the eval harness, and clients installed with
`--api-key`/`--api-key-stdin`. On a keyed rig, local OpenCode connects to the
authenticated llama-server on `127.0.0.1:8080`. Its user-level
`provider.<name>.options.apiKey` reads a key file, for example
`{file:~/.config/openbeast/local-llama.key}`. Keep that file mode 0600 and
update it when `LLAMA_API_KEY` rotates.

A remote device uses its enrolled key at the HTTPS gateway. If that key
works on the gate's own port but gets 401 on HTTPS `:8443`, the mount still
forwards to llama-server: see "Gate drift" above for the check and the fix.

### Keyed-mode verification checklist (run once after enabling)

1. `./scripts/healthcheck.sh` — all rows OK (bearer sent automatically).
2. WebUI chat works (compose passes the key).
3. `./agent.sh "echo hi"` completes (runner env resolution).
4. `openbeast-client status` on the client — rig API reachable.
5. Negative: `curl https://<rig>:8443/v1/models` **without** a bearer → 401.

## Live two-machine verification (the three localities)

The check that proves the architecture. **Quit NordVPN / any full-tunnel VPN
first** — its kill switch severs the tailnet mid-stream while everything else
looks healthy (README § Remote access).

1. **Local tools:** in OpenCode on the client, have the model edit a file —
   confirm the change landed on the **client's** disk.
2. **Search locality:** run a `web_search` — confirm the rig's SearXNG
   answered (or the local container with `--local-search`).
3. **Remote brain:** watch `nvidia-smi` on the rig spike while tokens stream
   to the client.

Then repeat chat + agent + OpenCode with keyed mode (checklist above).

## Roadmap behind the same contract

- **Multi-slot serving profile:** a non-MTP high-`-np` config serves parallel
  clients; `/api/slot` reports the real slot pool. No client change.
- **Fleet router:** shipped in v1.7.0 as beast-hydra (`HYDRA=true`, opt-in,
  tested against simulated fleets and not yet on real hardware) — see
  [`BEAST_HYDRA.md`](BEAST_HYDRA.md).
- **Slot fairness:** per-user concurrency caps when slots are contended
  (docs/TODO.md).
