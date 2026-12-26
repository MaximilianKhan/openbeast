# beast-hydra: operating the inference router

beast-hydra (`agents/hydra.py`) is an opt-in, OpenAI-compatible router on
`127.0.0.1:8095`. It sits in front of one or more inference engines (the
rig's llama-server, TensorFold or vLLM on a DGX Spark, anything
OpenAI-compatible on the tailnet; `engine = llama | vllm | tensorfold |
openai`) and routes each request on its `model` field. This page covers
running it. The design, the reasoning behind it and the hardware beliefs
still to verify are in [`BEAST_HYDRA_PLAN.md`](BEAST_HYDRA_PLAN.md).

## Status

- Built and tested against fake engines (`tests/test_hydra_*.py`,
  `tests/test_hydra_sim.sh`) and against the rig's own llama-server.
- Not yet run against a DGX Spark or the 3090 Ti rig. The plan marks those
  beliefs **VERIFY**. The Spark pair (spark-hydra) does not run it: its
  command center talks to the TensorFold engine on `127.0.0.1:8000`
  directly, and nothing listens on `:8095` there (checked 2026-11-19).
- **Off by default.** With `HYDRA` unset or false, the stack is
  byte-identical to one without hydra (`tests/test_hydra_instinct_wiring.sh`).
- **The rig's default changed on 2026-12-14** to Qwen4-35B-A3B abliterated
  (OrcaRouter's Mix-33G GGUF, llama.cpp). `hydra.toml.example` carries it as
  `qwen4-abl-mix33g@rig`, reached by name through the route `beast:qwen4`. The
  rig serves one model at a time, so while it serves Qwen4 the example's
  `qwen38-unc-q5@rig` is MISMATCH: `beast` (anchored on the 27B family) then
  answers from the Ti only, and so does `classify`, which never takes the
  ~3B-active MoE. With no Ti, both have no routable target on the reference
  rig. Whether `beast` should follow the rig's default (dropping its Ti
  spill, which serves the 27B) is Max's decision; the example keeps the
  2026-09-30 rule, "`beast` is one model, whichever box answers".
- **Known limit: long non-stream turns.** `agents/runner.py` calls the model
  without streaming and raises its client timeout to max(600 s,
  max_tokens / 8 tok/s) so a long turn ends on its token cap. Hydra cuts a
  non-stream attempt at `nonstream_timeout_s` (at most the 580 s
  `pre_commit_budget_s`, which stays under the gate's 600 s read gap), so a
  turn that generates for longer fails with 504 `hydra_timeout`. Such turns
  need streaming (`stream=true`; for the runner that is an era change) or a
  raised gate read timeout with a raised `pre_commit_budget_s` and
  `nonstream_timeout_s`. Such a cut is not charged to the breaker while the
  node took the request and still probes READY ("Timeouts and the breaker"
  below), so long turns cannot black out a healthy node. The plan's F6 has
  the details ([BEAST_HYDRA_PLAN.md §1](BEAST_HYDRA_PLAN.md#1-facts-that-shape-the-design)).
  The runner change (stream when talking to hydra or the gate) is tracked
  for the next era roll: [TODO.md, "Next era roll
  (checklist)"](TODO.md#next-era-roll-checklist), under "The runner and the
  tools".

## What changes when `HYDRA=true`

Every consumer on the rig talks to hydra instead of the engine:

| Consumer | Before | With `HYDRA=true` |
|---|---|---|
| Open WebUI (`MODEL_URL`) | llama-server `:8080` | hydra `:8095` (or the agent router `:8088`, whose upstream becomes hydra) |
| beast-gate (`EDGE_GATE=true`) | llama-server | hydra |
| Spawned agents (`AGENT_INFERENCE_URL`, unless set) | llama-server | hydra, with the route id (`HYDRA_DEFAULT_MODEL`, default `beast`) as the model |

`INFERENCE_URL` still means the engine this rig manages. Evals bypass hydra.
A deployment id, and the `/pin/<deployment>/v1` path, are strict: no rules,
no fallback, and a 503 when that deployment is down.

If WebUI or the gate misbehaves with hydra on, remember the extra hop:
WebUI → (router) → **hydra `:8095`** → engine. `scripts/hydra.sh status`
shows what hydra thinks of every node.

## Configuration

- `openbeast.conf` keys (`HYDRA`, `HYDRA_PORT`, `HYDRA_CONFIG`,
  `HYDRA_DEFAULT_MODEL`, `HYDRA_READY_GRACE`): [`REFERENCE.md`](REFERENCE.md).
- The fleet file: `hydra.toml` (or `HYDRA_CONFIG`). Its schema, with every
  field commented, is [`hydra.toml.example`](../hydra.toml.example). With no
  file, hydra builds an implicit single-node config from `INFERENCE_*`, which
  behaves like the stack without hydra plus provenance headers.
- An invalid config stops `./start.sh`. Validate first with
  `scripts/hydra.sh check`.

### Family policy

**Decision (Max, 2026-11-19): uncensored-preferred.** In Max's words:
"It's uncensored-preferred, as we want to enable researchers, lawyers, and professionals to get the most honest and neutral answers when weighing critical business decisions (some of these models have alignment and post-training that lead to wrong decisions)."

This replaces the 2026-09-30 "uncensored only" rule (#122). That rule
refused to route to any stock model. The Spark pair's default from 2026-11-18 to 2026-12-20,
DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), is a **stock** pack (`ABLIT=0`), so the old
rule would have refused it; its default since 2026-12-20, DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3,
2.9 bpw, abliterated), is in `uncensored_families` in `hydra.toml.example`.

The policy is set in `[hydra]` in `hydra.toml`:

```toml
family_policy       = "uncensored-preferred"   # | "uncensored-only" | "any"
uncensored_families = ["qwen3.8-27b-uncensored", "qwen4-35b-a3b-uncensored", "glm-5.3-flash-uncensored", "deepseek-v4.1-flash-1214-uncensored"]
```

That list is the one `hydra.toml.example` ships (a test keeps the two
identical): every abliterated family the example deploys, the pair's default
DeepSeek-V4.1-Flash-1214-DERISKED included.

| `family_policy` | Effect |
|---|---|
| `uncensored-preferred` (default) | Every family may serve. The preference is a tie-breaker inside one priority group. First, every filter runs: health, breaker, conformance, caps, ctx, drains and rules. Then session or sticky affinity places its cache-warm deployment first. Among the candidates left with free capacity, an uncensored family goes before a stock one, ahead of least load. The same order holds in the engine-queue fallback, the failover tail and the ctx last resort (largest context first; uncensored wins a tie). Priority still wins: a stock target at priority 0 is tried before an uncensored one at priority 1. A down, drained, saturated or incapable uncensored target never blocks a stock one. |
| `uncensored-only` | The 2026-09-30 rule, now opt-in. A hard filter on every non-strict candidate: first choice, spill, sticky affinity, failover, the ctx last resort and after a rule hop. A route target outside `uncensored_families` is a config error. A stock deployment can be reached only by its strict id (a pin), and `check` warns about it. Once the routes span more than one family, `uncensored_families` is required. The proxy re-checks the policy before every failover attempt, so a reload into strict mode stops a stale plan. |
| `any` | Families play no part in routing. |

- `uncensored_families` declares which families are uncensored. A
  deployment's `family` is compared against it. List a family only when its
  weights really are abliterated. **DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) is
  stock**, so `hydra.toml.example` gives it the family
  `deepseek-v4.1-flash`, which is not in the list.
- Under `uncensored-preferred`, with routes that span families and an empty
  list, `check` warns that the preference has nothing to prefer.
- `allowed_families`, the pre-2026-11-19 key, still loads as
  `uncensored_families`, and `check` warns. A config that only ever routed
  those families behaves the same under the new default. Add
  `family_policy = "uncensored-only"` to get the old hard filter back.
- None of the three policies changes a route's `same_family` / `family`
  anchor. `beast` in the example stays on the uncensored 27B family in every
  mode.
- Strict pins (a deployment id, `/pin/<d>/v1`, `X-Hydra-Pin`) never go through
  the policy.
- `/hydra/status` shows `family_policy` and `uncensored_families`. A decision
  trace notes `family_policy uncensored-preferred: uncensored first in group N`
  whenever the preference reordered a group.
- The example's `beast:spark` and `beast:long` routes list three
  deployments on the pair's node at the same priority:
  DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated; the
  default), GLM-5.3-Flash (abliterated) and DeepSeek-V4.1-Flash-1017 (Mia
  EXL3 EAQ v1.1-v2, 2.9 bpw; stock, the rollback). The pair serves one of
  them at a time and the other two are MISMATCH, so the one being served
  answers. If several ever answered, the two uncensored ones would go before
  the stock 1017.

Tests: `tests/test_hydra_core.py`, the "family policy" section.

### More Sparks

Four more Sparks arrive on 2026-12-26, and whether they become a second pair
or one cluster of four is not decided yet
([TODO.md, "Four Sparks"](TODO.md#four-sparks-arriving-2026-12-26-what-is-owed)).
For hydra the rule is the same either way: **one node per serving group**,
because a TP group answers as one engine. A second pair is a second node
(`[nodes.pairA]`, `[nodes.pairB]`, the sketch in
[SPARK_HYDRA.md D2](SPARK_HYDRA.md#d2-native-tensorfold-through-spark-nodesh--spark-clustersh)),
each with its own gate URL and device key, `members` listing that pair's
boxes and its own `exclusive_group`; both can sit in one route. One cluster of
four is one node whose `members` lists all four ranks. `hydra.toml.example`
ends with both as commented options: A adds `[nodes.sparks_b]` (its own
`exclusive_group`), a 1214-DERISKED deployment on it and a
`beast:spark-pairs` route over both pairs with sticky affinity; B is a
`[nodes.sparks]` of four ranks that replaces the pair's. Both are
load-tested uncommented (`test_example_more_sparks_options_load_clean`).
Nothing of this has
run on hardware: until hydra is qualified there, clients reach a second pair
by its own tailnet name
([SPARK_HYDRA.md, "More Sparks: day one"](SPARK_HYDRA.md#more-sparks-day-one)).

### Environment knobs (not in `openbeast.conf`)

| Variable | Default | Effect |
|---|---|---|
| `OPENBEAST_HYDRA_TRUSTED_HOSTS` | empty | Extra `Host` header values hydra answers to, comma-separated. Hydra always accepts loopback names, this machine's hostname and `*.ts.net`, and refuses any other `Host` with a 400 (the DNS-rebinding guard shared with beast-chat, beast-artifact, the router and the tool server, `agents/hostpolicy.py` `PinnedHostMiddleware`, which also matches a bracketed `[::1]`). Add a name here when a client reaches hydra under a name that is none of those. |
| `OPENBEAST_HYDRA_RUN_DIR` | `.run` | Where the pid, the local admin token, the caller token and the audit (when `audit` is under `.run/`, the default) live. The instinct key stays in the repo's `.run`, where beast-instinct writes it. |
| `OPENBEAST_HYDRA_LEASE_CMD` | `scripts/gpu-lease.sh` | The GPU-lease check for a node marked `gpu_lease = true`: while another process holds the lease, hydra drains that node. |

## `scripts/hydra.sh`

| Verb | What it does |
|---|---|
| `check [path] [--json]` | Validate `hydra.toml` (or the implicit config). Exit 1: invalid. Exit 3: valid, but `LLAMA_API_KEY` is empty in front of keyed remote nodes (the open-inbound posture below). `start.sh` runs the plain `agents/hydra.py --check`, where that is only a warning, so it never stops a start |
| `status [--json]` | Nodes, deployments and routes, with health |
| `explain '<json>'` | Dry-run a routing decision for a request body |
| `reload` | Validate and swap the config; a bad file keeps the old one |
| `drain <node>` / `undrain <node>` | Stop or resume new traffic to a node |
| `decisions [n]` | Recent decision traces |
| `metrics` | Prometheus text |
| `tail [-f] [n]` | The audit log, pretty-printed (never prompt text) |
| `add-node <id> --url U --engine E ...` | Probe a node and print the TOML stanza to paste (never edits the file). Every value is written as an escaped TOML string, and a served id from the node that is not a plain model id (`[A-Za-z0-9._:/@+ -]`, at most 200) is left as `SERVED-ID` with a warning: the node is untrusted input |
| `conformance <deployment>` | Check that a deployment behaves as its engine claims |
| `pin-smoke [deployment\|all]` | A one-token and a streaming chat per deployment, through `/pin` |
| `sim` | The simulated fleet (`scripts/hydra-sim.sh`) |

Admin calls present the per-start local token (`.run/hydra-local.token`).
Inference calls present `LLAMA_API_KEY`. With `LLAMA_API_KEY` empty (the
`conf.sh` default) inference is open to every local process, and hydra says
so at start when it holds keys for any node. When some of those nodes are
remote (not loopback), `scripts/hydra.sh check` fails with exit 3: any
local process, another user's included, could use their keys through
hydra. Set `LLAMA_API_KEY` in `openbeast.conf` before such a fleet goes live. Browser pages are refused
either way: a request a browser marks cross-site (`Sec-Fetch-Site:
cross-site`, or an `Origin` whose host is not on hydra's Host allowlist) gets
a 403 `hydra_cross_site` before it reaches a node, and an engine's
`Access-Control-*` headers are not relayed. Requests the router or the gate
vouch for with the caller token are exempt; they do their own browser check.

## Health

`scripts/healthcheck.sh` reads hydra's `/health`: 200 is OK, and 503 means up
but no routable default route (a WARN; a restart cannot fix it, so the
watchdog never restarts it). No answer is DOWN, and `--restart` relaunches
it. `scripts/doctor.sh` prints a per-node, per-deployment and per-route table.

## Timeouts and the breaker

Each node has a first-byte deadline and a circuit breaker
([`hydra.toml.example`](../hydra.toml.example) has the fields). Four rules
are not obvious from the file:

- **The implicit single-node config waits as long as the stack did without
  hydra.** With no `hydra.toml`, the node's first-byte and non-stream
  deadlines are 580 s, because a one-slot engine queues a second request
  behind the first for as long as that takes. An explicit `hydra.toml` keeps
  the defaults unless it sets its own: `ttft_timeout_s` defaults to 120 s,
  and `nonstream_timeout_s` defaults to `pre_commit_budget_s` (580 s unless
  you change it).
- **A request queued behind a busy node does not trip the breaker.** A
  first-byte timeout is not counted as a node failure when the request had
  exactly one candidate and that node was already full (in-flight ≥ its
  `slots`) when the request arrived: that is the engine's queue, not a
  failing node. This applies to **every** config, explicit `hydra.toml`
  included, not only the implicit one. Counting them opened the breaker on a
  rig that was merely busy, and every caller then got 503 for
  `breaker.open_s`. The caller still gets its timeout. The note
  `queued behind a saturated single candidate: not a breaker failure` is in
  that request's **audit row** (`attempts[].why` in the raw JSONL), not in
  the decision trace (`hydra.sh decisions`, which records only the plan) and
  not in `hydra.sh tail`'s summary.
  A timeout on a node with free capacity, or on a route with somewhere else
  to go, counts as before.
- **An engine's own JSON 500 about a request is not, by itself, a node
  failure.** A 500/501 whose body is a JSON `error` object (llama.cpp's
  answer when the chat template refuses the messages) still fails over, but
  it is charged to the breaker only if another deployment then serves the
  same body. When every target refuses it, the caller gets the engine's own
  status and body (audit outcome `upstream_5xx`) and no breaker moves: one
  caller with a malformed body cannot black out the route. A 500 with no
  body, a cut body or a non-JSON body, and any 502/503/504, count at once.
- **A long non-stream turn on a healthy node does not trip the breaker.**
  A non-stream request's "first byte" is the whole answer. When it hits
  `nonstream_timeout_s` on a node that took the whole request and still
  probes READY, the caller gets its 504 (the message says to stream or
  raise the budget) and the audit row's `attempts[].why` says `not a breaker
  failure`. A node that is really stuck stops probing READY, and its next
  deadline hit counts. Streaming first-byte timeouts count as before.
- **A loading engine is a 503, not a 502.** When every attempt that ran got
  llama's `503 Loading model` (the rest skipped), the caller gets 503
  `hydra_unavailable` with `Retry-After: 5`, and the audit outcome is
  `loading`.
- **A HALF_OPEN trial lasts until the first byte, not the whole stream.**
  After `breaker.open_s` one request at a time is let through to test the
  deployment. Once it has its first upstream byte the next caller may become
  a trial too, so a long generation no longer 503s everyone else. The
  breaker still closes only on `success_threshold` completed requests, and
  a trial stream that dies mid-way reopens it.

`python3 agents/hydra.py --print-default-config` prints the implicit config,
580 s deadlines included and `slots` omitted when `INFERENCE_SLOTS` is unset
(the engine then judges a client's `id_slot`). Saved as a `hydra.toml`, that
output becomes an *explicit* config: an omitted `slots` means 1 and
`id_slot` is range-checked against it again.

Hydra never forwards identity headers (`X-OpenWebUI-*`,
`X-OpenBeast-Device`, `Tailscale-*`) to a node; it uses them for routing and
its own audit row only. A browser's own headers (`Cookie`, `Referer`,
`Sec-Fetch-*`) are dropped too: no engine reads them, and a remote node
would get localhost cookies in plain HTTP. `Origin` is dropped for a caller
nobody vouched for; the router and the gate (the caller token) keep it,
because they keep the engine's CORS answer, which llama-server computes
from it.

## beast-instinct

Hydra can ask beast-instinct (`:8094`, `INSTINCT=true`) which task class a
request is, over `instinct-route/1`. It only acts on an answer that is
`act` and `enforce`, and it works unchanged with instinct absent. See
[`BEAST_INSTINCT.md`](BEAST_INSTINCT.md).
