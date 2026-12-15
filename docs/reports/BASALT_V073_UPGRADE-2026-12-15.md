# Basalt v0.5.7 to v0.7.3 on the RTX 5090, with the #588 fix ported (2026-12-15)

> Owner-approved task (Max, 2026-12-15): upgrade the rig's Basalt to the
> latest upstream release, validate it, and leave the rig serving its
> default. Basalt is the RTX 5090's rollback and speed profile
> (`scripts/engine.sh use basalt --profile inkling2-mini-sc117`, board row
> `INK-T2-SC117-H11`); the default is Qwen4-35B-A3B Mix-33G on llama.cpp
> ([DECISIONS-2026-12-14](DECISIONS-2026-12-14.md)). Times are PST.
> Raw files on the rig: `~/openbeast-runs/basalt-up-20261215-074334/`.

## 1. Result

- **Pin:** `ENGINE_PIN_BASALT=v0.7.3@fc721dec25adfb0ea7fb1dcbc2bd05c6508599af`
  (the latest release, 2026-12-11; upstream `main` has moved on, no newer
  release). Build `~/.local/opt/basalt-v0.7.3+pr632-c631be0b8fca`,
  `bin/basalt` sha256 `c4410ab67ea47ac7…`, compiled offline in the same env
  image as before (Dockerfile sha256 `40a8eace…`, nvcc 13.0.88).
- **#588:** upstream merged PR #632, but in a form that does not act on our
  serve (section 2). OpenBeast ports its own fix:
  `scripts/engines/patches/basalt-pr632-v073-fc721dec.patch`, one server
  line plus upstream's tests brought to it, body sha256 `964036ba…`. On the request that reproduces #588, v0.7.3 as
  released gave **4 empty replies of 12**; with the port, **0 of 12**.
- **Serve:** conformance PASS at c=1 and c=4, the think/tools probe as
  expected, a short chat, the 16K needle found. Card peak **20,916 MiB**
  (desktop included) over this validation, against 24,336 over the row's
  whole eval arm (section 4).
- **Speed:** prefill is level or up to 3% faster. Decode is mixed: code is
  up 13% with thinking off and level with thinking on; prose is down 8 to
  16% (section 4).
- **Rollback:** the v0.5.7 + 55f9be17 build stays on disk and is what
  `engine.sh rollback basalt` relinks (section 6).
- **The rig serves its default again:** Qwen4-35B-A3B Mix-33G on llama.cpp, verified through the gate at 07:53:57 (section 7).

## 2. What PR #632 became upstream, and why we still patch

OpenBeast's patch `basalt-pr632-55f9be17.patch` (PR #632 at its head
`55f9be17`, reviewed in
[Strata report §16](STRATA_INKLING_5090-2026-11-23.md#16-openbeasts-local-patch-for-upstream-588-pr-632))
closes a thinking block that hit its budget and then opens the **answer**
block (`<|message_model|><|content_text|>`), so the model cannot open a
second thinking block and end empty at the output cap (upstream #588).

Upstream merged #632 on 2026-11-30 (merge `e081d7f4`, final head
`d3616a05`; in every release from v0.6.1, so in v0.7.3). The merged form
differs:

| | 55f9be17 (ours, v0.5.7) | merged (v0.6.1 to v0.7.3) |
|---|---|---|
| After a forced close | `answer_lead = HEADER + TEXT` | `answer_lead = HEADER` (the model turn opens; the model picks text or a call) |
| A second thinking block | impossible: the answer block is open | prevented by `reasoning_ban = THINK`: a `logit_bias` of -100 on `<|content_thinking|>` for the rest of the request |

The ban only runs when the engine is not batched (`serve/service.py`:
`... and not getattr(self.engine, "batch", 0)`), and from v0.7.0 a served
Inkling is always batched:

- `src/program/cli/arguments.cpp` resolves `o.batch` with
  `resolve_batch_slots`, whose own test says *"unset, served, pooled: one
  slot"*; Inkling's adapter makes slots from the KV pool
  (`pooled_slots` returns `o.kv_pool`, on by default), and `--no-kv-pool`
  needs `--max-running 2` or more. So a one-stream Inkling serve has
  `batch = 1`.
- The engine refuses a request `logit_bias` beside slots on a model without
  per-slot bias (`src/program/serve/request_parse.cpp`: *"continuous
  batching is not supported"*); only `qwen4exp` has `slot_logit_bias`.

So on v0.7.3 our serve gets only `answer_lead = HEADER`, and after it the
model can write `<|content_thinking|>` again: the #588 path. The probe
(section 3) shows it does.

**The port** (`basalt-pr632-v073-fc721dec.patch`, body sha256
`964036ba…`): in the server, one line. Inkling's `answer_lead` becomes
`HEADER + TEXT` again (55f9be17's fix). `service.py` in v0.7.3 already
sends `answer_lead` at both forced closes (the model ended while thinking,
and the budget wrap) and counts it in the wrap-up's cost; the ban stays
where upstream put it. The other twelve lines are upstream's own tests:
five of them script a fake engine that recognises the wrap by the prompt
ending in the old lead (`END + HEADER`) and then writes `TEXT` itself, so
with the new lead the fixture fell through to a branch that replays its
canned thought, and the parser (correctly) reported that as content. They
now recognise `END + HEADER + TEXT` and write the answer; the marker test
expects the new lead.

**Upstream's serve suite**, every module of `serve/tests` (117) run one by
one in the serving env image (`--network none`, read-only, unprivileged,
`/tmp` noexec), on v0.7.3 as released and on v0.7.3 + the port: **113 of
117 OK on both, the same 4 modules failing the same tests on both**, each
for the sandbox or the pinned image, not the port: `test_documents` (no
`pypdf` in the image; it serves no PDF), `test_fatal_recovery` and
`test_metrics` (they exec a helper from `/tmp`, mounted noexec here), and
one `test_config` check. With the two-line first version of the port, 5
fixture tests failed as described above; the build validated live in
sections 3 and 4 carried that version, and its `serve/` tree outside
`serve/tests` is byte-identical to the final port's (`diff -r`).

**Drop the port** when upstream opens the answer block itself, or applies
the ban to a one-slot batched Inkling serve, and we re-pin past it.

## 3. The #588 probe on v0.7.3, with and without the port

`scripts/engines/basalt_probe_588.py` with
`scripts/engines/probes/probe-163rs-it39.json`, the one rebuilt request
that reproduced #588 in 2026-11 (I_T2's `163_bigint_divmod_e`, turn 39, 88K
characters of history): 12 sends each, non-streamed, temperature 0.6,
`max_tokens` 8192, `--answer-room auto` (6,144 thinking tokens). The same
SC117 pack and serve args, one after the other on the same build: the
port, then the same tree with the port reversed (a scratch copy, served by
the adapter's own hardened launch under a `PATCHES=none` profile, for this
evidence only).

| Build | Empty (#588) | Tool call | Text only | Ended at `length` |
|---|---:|---:|---:|---:|
| v0.7.3 as released | **4 / 12** | 6 | 2 | 6 (4 of them empty) |
| v0.7.3 + port | **0 / 12** | 9 | 3 | 3 (each with content) |

In 2026-11 on v0.5.7 the same request gave 5 empty of 16 unpatched and 0 of
16 with 55f9be17 (Strata report §16.6). Together: the released v0.7.3 still goes
empty on this request about as often as v0.5.7 did (4 of 12 against 5 of
16), and the answer-block lead removes it on both versions (0 of 28). The
server logs agree: the released serve logged 1 "no answer" for the probe;
the patched serve's 2 were conformance's deliberate `max_tokens` 16 check
(`tg=16 end=length`), none from the probe.

## 4. Validation of the serve (v0.7.3 + port)

Served by `scripts/engine-serve.sh` from a clone of this branch on the rig
(`~/ob-basalt-up`, with a copy of the rig's conf) through the adapter, with
the live default stopped first (`./stop.sh`, 07:47:40; never two GPU jobs).
The launch line, read with `docker inspect`:

```
/opt/basalt/bin/basalt serve --model /models/Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt
  --alias inkling-2-mini --host 0.0.0.0 --port 8080 --max-running 1 --max-context 262144
  --kv fp8 --answer-room auto --api-key-file /run/basalt.key
```

The sandbox probe passed (no DNS, no TCP out, no raw DNS answer: the
launch does not start the server otherwise); the server reported loaded
26 s after the launch.

| Check | Result |
|---|---|
| `scripts/backends/conformance.sh` c=1 / c=4 | PASS / PASS (tools, tool result, parallel calls, `max_tokens`, 4/4 concurrent) |
| think/tools probe (`probe_think_tools.py`) | as expected: `reasoning_content` separated, tool calls with thinking on, off and unset, streamed and not |
| Short chat ("In one sentence, what is a hash map?") | `stop`, 181 tokens (136 reasoning), a correct one-sentence answer |
| 16K needle (15,042 prompt tokens) | found (`cobalt-heron-4471`) |
| Card peak, the whole serve (1 s polling) | **20,916 MiB** (desktop ~920 MiB included), prompts up to ~30K tokens; the row `INK-T2-SC117-H11` peaked at 24,336 over a whole eval arm (prompts to the 262,144 context). From v0.6.0 the KV comes from a pool that grows with the conversation, so the full-context peak of v0.7.3 is not measured here |

**Speed**, `bench.py` from `inkling-perf-2026-11-23` with the settings of
the SC117 row's same-day bench (3 code and 3 prose prompts, greedy, 512
tokens, one warm-up, 5 runs each, the median of 15 per cell, one stream;
prefill at 4,141 / 15,027 / 29,208 tokens). The old column is
`~/openbeast-runs/sc117-2026-11-25/results/B/` (v0.5.7, unpatched: the
patch does not act on a 512-token reply).

| | v0.5.7, 2026-11-25 | v0.7.3 + port, 2026-12-15 | Change |
|---|---:|---:|---:|
| Decode, thinking `none`, code / prose (tok/s) | 418.7 / 344.0 | 473.2 / 288.7 | +13% / -16% |
| Decode, thinking `high`, code / prose | 457.0 / 337.1 | 452.4 / 309.6 | -1% / -8% |
| Prefill 4K / 16K / 32K (tok/s) | 17,928 / 19,179 / 17,513 | 18,165 / 19,253 / 17,982 | +1% / 0% / +3% |

Per-prompt medians spread widely (v0.7.3, thinking none: code 427 / 473 /
559, prose 289 / 282 / 322), and the 2026-11-25 note already saw one pack
spread 326 to 539 tok/s. One run each, on two different days: the prose
drop is a reading to check, not a settled regression. It does not change
the profile's role (about 290 to 470 tok/s at one stream, against the
default's 290).

## 5. What changed in the repository

- `scripts/engines/basalt.sh`: v0.7.3 is a reviewed row and the last one
  (`install basalt` with no `--version` builds it). The port is a reviewed
  patch row for `fc721dec`. `_eng_basalt_patches <commit>` applies only the
  patches written for the commit being built, so the v0.5.7 patch and its
  port sit side by side, and a reinstall of v0.5.7 still gets 55f9be17. The
  launch passes the profile's `PARALLEL` as `--max-running` from v0.7.0
  (0.7.0 removed `--batch`, `--slots` and `parallel`, #1286; v0.7.3 has no
  `--parallel`) and as `--parallel` before.
- Profiles `inkling2-mini-sc117` and `inkling2-mini-stock`: `PATCHES` lists
  both files. The launch requires the build to carry exactly the ones
  reviewed for its commit, and refuses a build whose commit has none of
  them, so a profile that asks for the #588 fix never serves without it.
- `agents/ark/catalog.toml`: beast-ark's `basalt` entry follows the pin
  (v0.7.3).
- Tests: `tests/test_engine_basalt.py` (the v0.7.3 row and `latest`, the
  port's hash and scope (one server line, the rest under `serve/tests/`), per-commit patch selection, `--max-running` on a
  v0.7.3 build and `--parallel` on v0.5.7, the refusals);
  `tests/test_ark.py` reads the pin from the table's last row.

The review of 0.6.0 to 0.7.3 for this serve, from upstream's changelogs and
source: no flag we pass is removed except `--parallel`; the `.basalt`
format stays version 2 (the SC117 pack loads unchanged); the Python server
imports nothing outside the env image's pinned distro packages (`pypdf` is
imported only for a PDF upload, and absent it says so); CUDA 13.0 is still
the floor (`CMakeLists.txt`), so the env image does not change; `/health`
keeps the shape `eng_basalt_ready` reads.

## 6. Rollback, and an image id that had stopped resolving

The v0.5.7 build `~/.local/opt/basalt-v0.5.7+pr632-d62ab74d2299` stays on
disk; the rig's history records its install with `patch=pr632-d62ab74d2299`.

```bash
scripts/engine.sh rollback basalt --dry-run    # v0.7.3@fc721dec -> v0.5.7@400b411c
scripts/engine.sh rollback basalt              # relinks ~/.local/opt/basalt to the v0.5.7 + 55f9be17 build; offline
```

The profile serves either build (`PATCHES` names both fixes). On a
checkout that still pins v0.5.7, the live launch refuses the v0.7.3 build
(the pin check), so until this branch is on the rig's checkout the active
link is set back to v0.5.7 (section 7).

**Found and fixed on the rig:** the v0.5.7 build's record named its env
image `sha256:a4fd9b47…`, the id Docker reported on 2026-11-25. After the
rig's Docker moved to the containerd image store (Docker 29.10.1), the same
image (tag `openbeast-basalt-env:40a8eace0bbf`, created 2026-11-25 09:26)
is `sha256:9d6b8f17…`, and the old id no longer resolves: `docker run
sha256:a4fd9b47…` fails with "No such image". So the rollback profile could
not have launched from that build, and `activate` would have skipped it as
"image gone". The record now names `9d6b8f17…` (the old id kept as
`IMAGE_ID_LEGACY`, the old file in the run folder). A note in
[TODO.md](../TODO.md) covers making the adapter survive the next such move.

## 7. The default, restored

The validation runner's exit trap did the restore, the live checkout
untouched by git (`~/Documents/openbeast` at `5d75f231`, no pull):

| Step | Result |
|---|---|
| `scripts/engine.sh use default --dry-run`, then `use default` | rc 0, rc 0 (the conf already named the default: no change) |
| `./start.sh -d` | rc 0, 07:53:57 |
| beast-gate `/v1/models` | 200, `qwen4-35b-a3b-abliterated-mix-33g` |
| A chat through the gate ("Reply with the word ready.") | `ready`, from `qwen4-35b-a3b-abliterated-mix-33g` |
| `scripts/engine.sh status` | llama (llama.cpp), endpoint ready, serving `qwen4-35b-a3b-abliterated-mix-33g` |
| `AGENT_PROFILE` / `SERVE_SCRIPT` | `qwen4-best` / `serve-qwen4-35b-a3b-abl-mix33g.sh`, as before |
| `openbeast.conf` against the 07:43 backup | byte-identical |
| Watchdog timer | active before the work and after the restore (`./stop.sh` writes `.run/stopped`, so the timer left the stack down meanwhile; `start.sh` cleared it) |
| Card, the default's load and two minutes after | peak **29,950 MiB**, at the limit and not over it (steady 29,934 before the work and after) |

The card limit (never past 30,000 MiB, a server stopped above 29,950) was
watched by a 1 s poll for the whole run: peaks 20,916 (v0.7.3 + port),
20,914 (released), 29,730 and 29,950 (the default's load and settle), and
no alarm. The default sits 16 MiB under the stop line at rest with the
desktop's ~920 MiB; that is the default's own margin, measured before this
work as well.

After the restore, the active Basalt link was returned to the v0.5.7 build
with the engine's own rollback, from the clone:
`scripts/engine.sh rollback basalt` (07:56:12, "relinked
basalt-v0.5.7+pr632-d62ab74d2299"), because the rig's checkout still pins
v0.5.7 and its adapter passes `--parallel`. A dry run of
`scripts/engine.sh use basalt --profile inkling2-mini-sc117` in the live
checkout then printed a valid launch. The v0.7.3 build stays on disk; once
this change is on the rig's checkout, `scripts/engine.sh install basalt`
puts it in place ([TODO.md](../TODO.md)).
