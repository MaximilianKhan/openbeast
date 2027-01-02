# Models

[All guides](README.md) · [5090 defaults](#switching-the-rtx-5090-to-its-default-and-back) · [Weight locations](#where-model-weights-live) · [Licenses](#licences-of-the-shipped-weights) · [Download](WEIGHTS_DOWNLOAD.md)

OpenBeast ships **26 pre-configured model profiles** for the single-GPU rig
(one `scripts/serve-*.sh` each; not counted: the 0.6B fast-boot bridge
`serve-bootstrap.sh` and beast-instinct's `serve-instinct-scorer.sh` and
`serve-openjev.sh`), every one VRAM/context-measured on the RTX 5090
reference card except the opt-in GLM-5.3-Flash big mode (unmeasured, below). Swap any of them in with one argument to
`start.sh` (e.g. `./start.sh serve-qwen-27b-q5.sh`) or set your `beastup`
default via `SERVE_SCRIPT` in `openbeast.conf`. Capability rankings (where a
model has been benchmarked) are in the [eval leaderboard](RESULTS.md) and
[`evals/README.md`](../evals/README.md).

**The RTX 5090's default since 2026-12-14 is Qwen4-35B-A3B abliterated,
OrcaRouter's Mix-33G GGUF, on llama.cpp at 262,144 context** (Max's decision,
[DECISIONS-2026-12-14 §1](reports/DECISIONS-2026-12-14.md#1-qwen4-mix-33g-on-llamacpp-is-the-rtx-5090-default)):
llama.cpp v1.1.1 (`1579b025`, the repo's pin) through
`scripts/serve-qwen4-35b-a3b-abl-mix33g.sh`
(`Qwen4-35B-A3B-abliterated-Mix-33G.gguf`, sha256 `3f21677a…8811`, 33.1 GB,
`orcarouter/Qwen4-35B-A3B-abliterated-GGUF` @ `b2a21ecd`; `-c 262144 -np 1`,
the in-file MTP head at 2 draft tokens, f16 KV, the n-gram table left on
disk), agent setup `AGENT_PROFILE=qwen4-best`: the serve flags and agent
setup of `Q4-T2-H11`, **53/71, SCORE 75.7** on 2026-12-08 (harness 11,
one seed, two failed units withheld). The [five-seed estimate](RESULTS.md#v5-leaderboard--best-configuration-per-model)
is **54.2/71, SCORE 75.9**, fourth on this machine. The highest eligible
individual run `Q4-T2-J4-AL-H11` scored 53/71, SCORE 76.7 with four
concurrent evaluation units and additional planning instructions.
The shipped setup passed one more unit than the previous default on
harness 11 (`INK-T2-SC117-H11`, 52/71, SCORE 74.8), within the typical
spread of repeat runs. SC117 Q5 ranks third on this machine with a
five-seed SCORE of 77.4. Max chose Mix-33G for speed and context.
Compared with SC117 Q5 it decodes faster (290 against 201 tok/s) and
serves twice the context (262,144 against 131,072 tokens). Both builds
meet the preference for abliterated weights. The tradeoff is
about a third slower per token than Inkling (290 tok/s against about 420 to
460 at one stream), and a card peak of **29,616 MiB live (a 256,033-token
prompt through the stack, `-ub 128`) against the rule for this card, never
past 30 of 32 GB**: 384 MiB of margin. The eval arm read 29,560 MiB, which
missed the load spike: at llama-server's default micro-batch the launch
reached 30,038 MiB while loading and a guard stopped it, so the script
ships `-ub 128`. A soak under the guard was proposed and Max waived it;
nothing else may hold the card while this model serves. **Not exactly that row's launch:** the
row ran a bare `llama-server` command, and the serve script adds what
`serve.sh` adds to every launch (`--kv-unified`, `--metrics`, a host-RAM
prompt cache, its own host, port and key handling); the script's header
lists each difference, and its card peak was read at the switch (above). The
SC117 Strata pack of the same model on the Strata engine read lower
(`Q4ST-T2-H11`, 47 raw; its seed repeat `Q4ST-T2-S1` 50 raw) and is not the default
([report](reports/V5_QWEN4_STRATA_RTX5090-2026-12-14.md)). The model's own
section is [below](#qwen4-35b-a3b-abliterated-orcarouter-mix-33g-the-rtx-5090-default-since-2026-12-14);
how to switch and roll back: [below](#switching-the-rtx-5090-to-its-default-and-back);
a fresh install: [INSTALL.md](INSTALL.md#rtx-5090-the-default-model-qwen4-35b-a3b-abliterated-mix-33g-on-llamacpp).
**Applied on the reference rig** 2026-12-14 21:10 PST: llama.cpp v1.1.1
(`1579b025`) at 262,144 context through `serve-qwen4-35b-a3b-abl-mix33g.sh`
with `-ub 128` (PR #434), `AGENT_PROFILE=qwen4-best`, the live checkout
fast-forwarded from `ec80cb63` to `5d75f231`; conformance PASS, healthcheck
all 10 services healthy. Live, one 256,033-token prompt: peak 29,616 MiB,
prompt 4,354 tok/s, decode 173 tok/s; a short prompt decoded at 309 tok/s
([DECISIONS-2026-12-14, Applied](reports/DECISIONS-2026-12-14.md#1-qwen4-mix-33g-on-llamacpp-is-the-rtx-5090-default)).

**The RTX 5090's rollback and speed profile is Inkling 2 Mini with SC117's
abliteration, on Basalt**, its default from 2026-11-25 to 2026-12-14 (Max's decision,
[DECISIONS-2026-11-25 §7](reports/DECISIONS-2026-11-25.md#7-sc117s-abliterated-inkling-2-mini-is-the-rtx-5090-default)):
Basalt v0.7.3 (`fc721dec`, with OpenBeast's #588 patch; from 2026-12-15, v0.5.7 `400b411c` before it and its rollback:
[the upgrade report](reports/BASALT_V073_UPGRADE-2026-12-15.md)) through `scripts/engines/basalt.sh`, profile
`inkling2-mini-sc117` (`Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt`,
sha256 `6eaa50d3…9b`, built offline by `scripts/engines/inkling-sc117-pack.sh`
from the release @ `b85c3cfa` and SC117's pack @ `ae324ac3`; it differs from
the stock pack only in the 20 attention-output matrices SC117 edited;
one stream (`--max-running 1` on v0.7.3; `--parallel 1` on v0.5.7, where the row
was measured) `--max-context 262144 --kv fp8`, DSpark at the pack default,
answer room auto), agent setup `AGENT_PROFILE=inkling-best`: the serve args
and agent setup of `INK-T2-SC117`, **52/71 scored, SCORE 73.1** on
2026-11-25 (one seed, no lost or excluded units). The harness 11 rerun
`INK-T2-SC117-H11` scored 52/71, SCORE 74.8. The five-seed estimate
is 51.4/71, SCORE 71.2. Against the stock pack on the original arm
(`INK-T2-STOCK`, 54/71, SCORE 76.0) it gained 1 and lost 3, p 0.63,
within noise, at the same speed. Max's reason: the uncensored-preferred
policy (professionals such as legal firms and medical practices served
unaligned, neutral answers; quoted in the decision). **Not exactly that
row:** a build through the adapter is the pin plus the PR #632 patch
(DECISIONS-2026-11-24 §11, profile key `PATCHES`), and `INK-T2-SC117` ran
the unpatched pin (as `INK-T2-STOCK` did); no board row has measured pin +
#632 at answer room auto on either pack ([TODO.md](TODO.md) "Basalt after
the switch"). **Before it, 2026-11-24 to 2026-11-25:** the stock pack
(profile `inkling2-mini-stock`, `jesdga/Inkling-2-Mini-Basalt` @ `c2afac3a`,
`28ec7072…1b99`; [DECISIONS-2026-11-24 §10](reports/DECISIONS-2026-11-24.md#10-stock-inkling-2-mini-on-basalt-is-the-rtx-5090-default)),
now the rollback before it; Qwen3.8 on llama.cpp the fallback. How to switch and
roll back: [below](#switching-the-rtx-5090-to-its-default-and-back); a
fresh install (the pack build): [INSTALL.md](INSTALL.md#rtx-5090-the-rollback-and-speed-profile-inkling-2-mini-sc117-abliterated-on-basalt).
**Applied on the reference rig** 2026-11-25 17:03 PST, from a plain ssh shell in `~/Documents/openbeast` at `97363559`: the pack hard-linked into `weights/` (`verify-weights.sh --file Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt`: 1 verified, 0 failures), conf backed up (`~/openbeast-runs/openbeast.conf.before-sc117-20261125-1702`, and `use`'s own `.engines/conf-backups/openbeast.conf.20261125T170301.2136450`), `engine.sh use default --dry-run` showed `ENGINE_PROFILE=inkling2-mini-sc117` and the SC117 pack mount, then `engine.sh use default`: `engine.sh status` basalt v0.5.7 + #632, profile `inkling2-mini-sc117`, ready, serving `inkling-2-mini`; `docker inspect` mounts `weights/Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt` read-only, `ReadonlyRootfs true`, `CapDrop [ALL]`, `Dns [127.0.0.1]`, `PidsLimit 256`, `Memory 32 GiB`, port `127.0.0.1:8080` only (`ss`: loopback listener only); the launch log's sandbox probe: 9 of 9 checks FAIL (no DNS, no TCP out, no raw DNS answer); conformance PASS (reasoning in `reasoning_content`, tools, parallel calls); through beast-gate over Tailscale (`https://beast…:8443`) `/v1/models` 200 and a chat with thinking on answered (416 characters of reasoning); the dashboard's `/api/slot` shows `inkling-2-mini`, 1 slot, backend basalt; `AGENT_PROFILE=inkling-best` unchanged. Log: `~/openbeast-runs/sc117-basalt.log`.
The source of truth for "the rig's default" is `evals/boards/v5/board.json`
`"defaults"` ([RESULTS.md](RESULTS.md#shipped-default-per-platform)).

**The llama.cpp default, and the RTX 5090's fallback, is Qwen3.8 27B
Uncensored MTP Q5_K_M** at the full native 262K context: what an unset
`openbeast.conf` serves, what `bootstrap.sh` downloads, the default on every
other rig GPU, and the last rollback path of the 5090 (changed 2026-08-19 from Heretic v2 27B MTP Q5_K_M, which it beats on
speed *and* headroom — see the Qwen3.8-27B-Uncensored section below); the dense
**Qwen3.6-27B Q5_K_XL** tops the v4 capability board (the rig lineup), and the **35B-A3B MoE**
variants trade a little accuracy for 30–50% more speed per token. The DGX
Spark pair serves its own models (below); its default since 2026-12-20,
DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated),
has a five-seed estimate of 64.2/71, SCORE 91.5. A separate unranked
run passed 67/71 with four times the wall-clock allowance. The rollback
is DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw).

**Qwen3.8's v5 result** (5090 default until 2026-11-24). The [five-seed
estimate](RESULTS.md#v5-leaderboard--best-configuration-per-model) based on
`Q38U-T2-H11` is 55.5/71, SCORE 79.1. The earlier `Q38U-T2` run
(2026-11-23, harness 9) scored 51/71 (54 raw), SCORE 72.2 with the
one-stream T2 setup described below. Three units were lost to llama-server's HTTP 500 on
a truncated tool call and count as fails; five units, three of them passes, are
excluded by the integrity scans (2026-11-23 and the 2026-11-25 rescan: the agent's
shell reached the network; on Linux it has no network deny). The bare L0 profile (2026-11-22, harness10) scored 39/71
(SCORE 58.4). Both were driven from the rig's eval-host container,
calibrated against the Mac on 2026-11-23 by inference. Report:
[V5_QWEN38_RTX5090-2026-11-22.md](reports/V5_QWEN38_RTX5090-2026-11-22.md).

**Qwen3.8's agent setup is `AGENT_PROFILE=qwen38-best`
(2026-11-23, Max; the 5090's default setup until 2026-11-24, now its fallback's).** One line in `openbeast.conf`. It sets exactly arm
Q_T2's switches for this host's own agents (the tool server's
`start_agent`, beast-chat, `agent.sh`): `INFERENCE_THINKING=on`,
`AGENT_MAX_TOKENS=8192`, `AGENT_ACT_NUDGE=1`, `BEAST_ASSIST=1`,
`DIAG_EDIT_HINT=1`, `AGENT_VERIFY_DONE=1`, `AGENT_ENV_BLOCK=1`,
`AGENT_WALL_WARN=1`, `LANG_PACK_VARIANT=v3`. Why: Q_T2 is the model's
best measured individual row, 51/71 scored (SCORE 72.2, `Q38U-T2`) against
39/71 (SCORE 58.4) for the bare L0 baseline, +12 gained / 1 lost on the 59
units with a verdict in both (p 0.003). Caveats: single seed; the pair
crosses a harness era (L0 harness10, Q_T2 harness9) and changes every
switch at once, so the gain is not attributed to one switch (the doubled
wall and wall-scaled turns, which have no daily equivalent, are the first
suspect); the rig's eval-host container is calibrated against the Mac by
inference. These are the same switches as the Spark pair's
`deepseek-best` (Q_T2 is T2 at one stream), so both names share one table
in `scripts/lib/conf.sh`. What changes on the rig: agents get thinking on
(also the host-wide default for Open WebUI chats and beast-gate requests
that name none), an 8,192-token per-turn cap in place of
`REASONING_BUDGET` + 12288 (32,768), the act nudge, push diagnostics with
the edit hint, the first-turn environment block, and the v3 zig pack on zig
tasks where zig 0.16 is installed. Verify-done and the wall warnings only
fire inside an eval. The serve script and its flags (`--reasoning-budget
20480`, MTP, 262K) do not change, and neither does opencode. Precedence,
per key: env `OPENBEAST_<KEY>` > that key's own line in `openbeast.conf` >
the profile > the built-in default; the rig's `BEAST_ASSIST=1` line sets
the same value and does not conflict. **Applied on the rig 2026-11-23
(19:15 PST)** in `~/Documents/openbeast/openbeast.conf`, verified through
the gate; what was done and the rollback: [TODO.md](TODO.md) "`AGENT_PROFILE=qwen38-best`
applied on the 5090 rig".

**Historical campaign decisions, November 2026.** The following reports
describe deployment choices at the time. The [current board](RESULTS.md#v5-leaderboard--best-configuration-per-model)
includes validator corrections.

**Inkling 2 Mini (evaluated 2026-11-23/24; the stock pack was the 5090
default 2026-11-24 to 2026-11-25, SC117's pack from then to 2026-12-14).** The first v5 run served Blackfrost's Derisked
weights (a refusal-direction edit) converted to a Basalt NVFP4-MX8 pack;
the default from 2026-11-24 to 2026-11-25 was Basalt's stock pack, served by `scripts/engines/basalt.sh`
([ENGINES.md](ENGINES.md#basalt-the-rtx-5090-default)). **Its v5 result
(2026-11-24):** arm I_T2, the Q_T2 setup of the default at the time (Qwen3.8) on the same rig, tree
and container, 50/71 scored, SCORE 71.2 (`INK-T2`, single seed).
The five-seed estimate is 50.2/71, SCORE 70.5.
Over the 63 units both rows measured cleanly (65 before the
2026-11-25 integrity rescan) Qwen3.8
passed 51 and Inkling 45 (1 gained, 7 lost, p 0.07, within churn), so
**Qwen3.8 stayed the default on that reading**. Inkling ran the arm in 4.5 h against ~13.5
for Q_T2 (median unit 47 s against 254 s; about 520 tok/s end to end on
full 8,192-token replies against 142). Caveats: 203 turns ended empty at
the cap (Basalt #588), and Basalt's tool-call parsing is more lenient than
llama.cpp's. Report:
[V5_INKLING2_MINI_RTX5090-2026-11-24.md](reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md);
engines measured for it (Strata, llama.cpp, vLLM, Basalt):
[reports/STRATA_INKLING_5090-2026-11-23.md](reports/STRATA_INKLING_5090-2026-11-23.md).
**Ablations (2026-11-24, report §10):** on **Basalt's stock pack** (no
behavioural edit, `jesdga/Inkling-2-Mini-Basalt` @ `c2afac3a`) the same arm
passed **54/71 (SCORE 76.0, row INK-T2-STOCK)**. Its harness 11 rerun
on 2026-12-08 passed 53/71 (SCORE 77.1, `INK-T2-STOCK-H11`).
The rerun covered more tasks despite passing one fewer unit
(SOLVE 78.5 against 75.4). The first run was +4
and +2 against the two Derisked draws and level with the default (−2 over
63 clean units, p 0.69), single seed, with about half the empty capped
turns (105). A seed repeat of the Derisked arm (INK-T2-S1, 52/71) flipped 2
units, so every gap here is within noise. The wrap-up kept Qwen3.8 as the
default pending an improved arm (stock + Basalt PR #632) and a seed repeat
(DECISIONS-2026-11-24 §6); **Max overrode that rule the same day and made
the stock Inkling the default** (§10 there: level with Qwen3.8, about 3×
faster, no unit lost). The third arm, I_UP8k (the UP_8k setup of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), on
the Derisked pack, harness10), passed 50/71, level with I_T2 (3 units each
way), and its forced-act turns kept thinking on Basalt (`enable_thinking=false`
is only a reasoning-effort hint there, with no thinking budget), so T2's
`inkling-best` stays the setup (report §10.9). The improved arm `I_T3`
(report §12; none of UP_8k's switches) passed 53/71 on 2026-11-25 (row
`INK-T3`, SCORE 75.3): level with `INK-T2-STOCK`, at twice the time, with
four context overflows; `inkling-best` and the stock default stayed in place
([report](reports/V5_INKLING2_MINI_I_T3-2026-11-25.md)). **SC117's
abliterated edit** (`SC117/Inkling-2-Mini-abliterated-Strata` @ `ae324ac3`:
a rank-1 refusal-direction projection on the attention output of layers
4-23) was transplanted into the release and converted by Basalt (pack
`Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt`, `6eaa50d3…`, rebuilt
offline by `scripts/engines/inkling-sc117-pack.sh`; it differs from the
stock pack only in those 20 matrices) and ran INK-T2-STOCK's arm exactly:
52/71 (row `INK-T2-SC117`, SCORE 73.1), level with stock (−2, p 0.63) and
with Derisked (+2, p 0.63) at the same speed, KLD 0.0354 against stock's
0.0128 ([report](reports/V5_INKLING2_MINI_SC117-2026-11-25.md),
[DECISIONS-2026-11-25 §6](reports/DECISIONS-2026-11-25.md#6-sc117s-abliterated-inkling-on-basalt-level-with-stock-the-default-stays-stock)).
**Max made it the RTX 5090 default the same day** (§7 there: the
uncensored-preferred policy; the stock pack the rollback). **Applied on the
rig 2026-11-25 (~09:45-09:50 PST)** in `~/Documents/openbeast/openbeast.conf`
(`engine.sh use default` + `AGENT_PROFILE=inkling-best`; Basalt v0.5.7 +
#632, profile `inkling2-mini-stock`), verified through the gate over
Tailscale (conformance PASS, the sandbox and container limits, a spawned
agent answering); Qwen3.8 on llama.cpp with `qwen38-best` is the rollback
below. What was checked and the conf backups: [TODO.md](TODO.md) "Switch
the 5090 rig to Inkling 2 Mini (Basalt)".

## Licences of the shipped weights

**OpenBeast's Apache-2.0 licence covers OpenBeast's own code, not the model
weights it serves.** Each weight carries its publisher's licence, and some
publishers add an acceptable-use policy on top of it; those terms govern the
weights. Read them on the card before you serve a model, above all for a
business, legal or medical deployment. This table is a summary, not legal
advice.

What each card states, read from the Hub on 2026-12-25 (the card metadata,
`cardData.license`, and its README; the same reading as the website's Models
page). The link is the card at the revision this repo pins, or the base card
where the pack itself has no public card:

| Weights (role) | Licence | Stated by | Acceptable-use policy | Card at the pinned revision |
|---|---|---|---|---|
| Qwen4-35B-A3B abliterated, Mix-33G GGUF (RTX 5090 default) | Apache-2.0 | OrcaRouter's GGUF card and Qwen's Qwen4-35B-A3B card | none | [`orcarouter/Qwen4-35B-A3B-abliterated-GGUF` @ `b2a21ecd`](https://huggingface.co/orcarouter/Qwen4-35B-A3B-abliterated-GGUF/tree/b2a21ecd9c38ee6ce71a56015c21cadd74d0a40a) |
| Inkling 2 Mini SC117 abliterated, Basalt NVFP4-MX8 (RTX 5090 rollback and speed profile) | Apache-2.0 | SC117's card and Thinking Machines' release card | [Thinking Machines' Model Acceptable Use Policy](https://thinkingmachines.ai/model-acceptable-use-policy/) (on the release card) | [`SC117/Inkling-2-Mini-abliterated-Strata` @ `ae324ac3`](https://huggingface.co/SC117/Inkling-2-Mini-abliterated-Strata/tree/ae324ac3676b97a3f67b475ffc2534c7521ff7c4) |
| Inkling 2 Mini stock, Basalt NVFP4-MX8 (the earlier rollback) | Apache-2.0 | the Basalt pack card and Thinking Machines' release card | [Thinking Machines' Model Acceptable Use Policy](https://thinkingmachines.ai/model-acceptable-use-policy/) | [`thinkingmachines/Inkling-2-Mini` @ `b85c3cfa`](https://huggingface.co/thinkingmachines/Inkling-2-Mini/tree/b85c3cfa615fc413cc9af3379f491b963f3b586a) |
| Qwen3.8 27B Uncensored (MTP) Q5_K_M (the llama.cpp fallback) | Apache-2.0 | JonathanColetti's GGUF card and Qwen's Qwen3.8-27B card | none stated | [`JonathanColetti/Qwen3.8-27B-Uncensored-GGUF` @ `45d0fc0a`](https://huggingface.co/JonathanColetti/Qwen3.8-27B-Uncensored-GGUF/tree/45d0fc0ad6cfcf9eeee6008ddaea925536409b18) |
| DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) (Spark default) | MIT | Mia's pack card, Blackfrost-Research's DERISKED FP8 card and DeepSeek's -1214 base card | none stated | [`Mia-AiLab/DeepSeek-V4.1-Flash-1214-DERISKED-EXL3-v3-2.9bpw` @ `74ebd4e1`](https://huggingface.co/Mia-AiLab/DeepSeek-V4.1-Flash-1214-DERISKED-EXL3-v3-2.9bpw/tree/74ebd4e12d3ab35b9ff3e4c9eb0f81baab623049) |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (Spark rollback) | MIT | DeepSeek's -1017 base card; the -v2 pack is a local rebuild of Mia's EAQ v1 pack, whose card stated MIT when its recipe was written and was not public on the Hub when re-read | none stated | [`deepseek-ai/DeepSeek-V4.1-Flash-1017` @ `1bae0e10`](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1017/tree/1bae0e1088993b9b82de08f59de5be5a34e42170) |
| GLM-5.3-Flash (Mia EXL3 4 bpw, abliterated) (Spark alternative) | MIT | Mia's abliterated pack card and Z.ai's GLM-5.3-Flash card | none stated | [`Mia-AiLab/GLM-5.3-Flash-EXL3-4bpw-TensorFold-Ablit` @ `57edefd2`](https://huggingface.co/Mia-AiLab/GLM-5.3-Flash-EXL3-4bpw-TensorFold-Ablit/tree/57edefd2f5d9b371c8345883304d5af68b52fa24) |

The same facts are the sixth column of `scripts/weights.registry`, and
`scripts/fetch-weight.sh` prints that column before it fetches a weight. A row
whose cards no one here has read says `unread`: every other GGUF in the
registry today (the older Qwen3.6 / Qwen3.8 / Gemma / community builds, the
Flash-Next GGUF and the GLM big-mode GGUF). Read that card before serving it,
and record the reading in the registry and in this table. The Spark packs are
not registry rows (the Spark tooling fetches them,
[SPARK_HYDRA.md](SPARK_HYDRA.md)), so this table is their record.

## Switching the RTX 5090 to its default, and back

The switch is the conf keys `engine.sh use` writes plus one
`AGENT_PROFILE` line; nothing else changes (the gate, the router, WebUI and
agents follow `INFERENCE_URL` and `INFERENCE_MODEL`). Every `use` first
copies `openbeast.conf` to `.engines/conf-backups/` (0600).

| | Command | Agent setup |
|---|---|---|
| **The default** (since 2026-12-14): Qwen4-35B-A3B abliterated Mix-33G, llama.cpp | `scripts/engine.sh use default` | `AGENT_PROFILE=qwen4-best` |
| **Rollback / speed profile:** Inkling 2 Mini SC117, Basalt | `scripts/engine.sh use basalt --profile inkling2-mini-sc117` | `AGENT_PROFILE=inkling-best` |
| Rollback before it: Inkling 2 Mini stock, Basalt | `scripts/engine.sh use basalt --profile inkling2-mini-stock` | `AGENT_PROFILE=inkling-best` |
| Fallback: Qwen3.8 27B Uncensored MTP Q5, llama.cpp | `scripts/engine.sh use llama --serve-script serve-qwen38-27b-uncensored-mtp-q5.sh` | `AGENT_PROFILE=qwen38-best` |

**Prerequisites for the default, once:** the weight in `WEIGHTS_DIR`
(`scripts/fetch-weight.sh Qwen4-35B-A3B-abliterated-Mix-33G.gguf`, 33.1 GB;
offline: [INSTALL.md](INSTALL.md#rtx-5090-the-default-model-qwen4-35b-a3b-abliterated-mix-33g-on-llamacpp))
and `scripts/verify-weights.sh --file Qwen4-35B-A3B-abliterated-Mix-33G.gguf`
(sha256, ~1 min per 20 GB); llama.cpp built at the repo's pin
(`scripts/engine.sh status`: v1.1.1, `1579b025`); nothing else may hold the
GPU (an eval arm, a bench, ComfyUI): the live launch peaks at 29,616 MiB
with a 256K prompt, 384 MiB under the 30 GB rule, with the desktop session
holding about 900 MiB of it.

**Switch to Qwen4-35B-A3B abliterated Mix-33G (llama.cpp), the default:**

```bash
cd ~/Documents/openbeast                       # the rig's main checkout, on main (git pull --ff-only)
sed -i 's/^AGENT_PROFILE=.*/AGENT_PROFILE=qwen4-best/' openbeast.conf
                                               # was inkling-best: the same switch table, the name
                                               # records which measured row the rig runs
scripts/engine.sh use default --dry-run       # read the conf diff
scripts/engine.sh use default                  # on a 5090: stops the stack (and the Basalt container),
                                               #   writes INFERENCE_BACKEND=llama and
                                               #   SERVE_SCRIPT=serve-qwen4-35b-a3b-abl-mix33g.sh,
                                               #   removes INFERENCE_URL / INFERENCE_MANAGED /
                                               #   INFERENCE_MODEL / INFERENCE_SLOTS / ENGINE_PROFILE,
                                               #   then starts it (the tool server reads AGENT_PROFILE then)
```

`use default` refuses, changing nothing, while the weight is not in
`WEIGHTS_DIR` (`--force` overrides): the restart would otherwise bring the
stack back with no model, and `start.sh` does not substitute another. It
writes `SERVE_SCRIPT` over whatever serve script an older conf names; `use
llama` keeps the conf's. It never edits `AGENT_PROFILE`: when the conf names
another profile it prints the line to set.

**Check before trusting it:** `scripts/engine.sh status` (llama, the pin,
ready, launcher `scripts/serve-qwen4-35b-a3b-abl-mix33g.sh`);
`.run/stack.log` (the supervisor line names that script, and llama-server
reports `n_ctx_slot = 262144`); `GET /v1/models` lists
`qwen4-35b-a3b-abliterated-mix-33g`; a chat answers with reasoning in
`reasoning_content` and a tool call returns; through beast-gate the same;
the dashboard's slot card shows one slot; **and the card:**
`nvidia-smi --query-gpu=memory.used --format=csv` after a long reply and
after a long prompt must stay under 30,000 MiB (this script's launch,
measured at the switch on 2026-12-14 with a 256,033-token prompt: 29,616;
the eval arm read 29,560 and missed the load spike). Record the peak.

The 2026-11-25 restart bug (the restart inside `engine.sh use` relaunched
the OLD engine from inherited environment) is fixed in `lib/conf.sh` and
`engine.sh`, and `tests/test_engine_switch_env.sh` covers this direction
too (Basalt conf to llama). If `.run/stack.log` still shows the old engine
after a switch, `./stop.sh && ./start.sh -d` from a plain shell.

**Roll back to Inkling 2 Mini SC117 (Basalt), the previous default and the
speed profile, offline and immediate while the pack and the Basalt build
are on disk:**

```bash
cd ~/Documents/openbeast
sed -i 's/^AGENT_PROFILE=.*/AGENT_PROFILE=inkling-best/' openbeast.conf
scripts/verify-weights.sh --file Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt
scripts/engine.sh use basalt --profile inkling2-mini-sc117 --dry-run   # read the conf diff and the docker command
scripts/engine.sh use basalt --profile inkling2-mini-sc117              # stops llama-server, writes
                                               #   INFERENCE_BACKEND=basalt INFERENCE_URL=http://127.0.0.1:8080
                                               #   INFERENCE_MANAGED=true ENGINE_PROFILE=inkling2-mini-sc117
                                               #   INFERENCE_MODEL="inkling-2-mini" INFERENCE_SLOTS=1,
                                               #   then starts the stack on the Basalt container
```

Prerequisites on a box that never ran it: the NVIDIA Container Toolkit
(`docker run --gpus` works), `scripts/engine.sh install basalt` (or `install
basalt --from DIR` offline), and the pack built by
`scripts/engines/inkling-sc117-pack.sh` into `WEIGHTS_DIR`
([INSTALL.md](INSTALL.md#rtx-5090-the-rollback-and-speed-profile-inkling-2-mini-sc117-abliterated-on-basalt)).

The Basalt launch refuses, and the stack stays down with the reason in the log,
when the sandbox probe resolves a name or reaches out, the network has NAT,
the pack is not at its pinned size, the GPU is not sm_120, or the build is
not the pin. **Check before trusting it:** `scripts/engine.sh status` (basalt
v0.5.7, the pin, ready, model `inkling-2-mini`); the launch log's `sandbox
probe: no DNS, no TCP out`; `docker inspect openbeast-engine-basalt-<8hex>`
(`ReadonlyRootfs true`, `CapDrop [ALL]`, `Dns [127.0.0.1]`, `PidsLimit 256`,
`Memory 34359738368`, port `127.0.0.1:8080` only); conformance at c=1
`scripts/backends/conformance.sh --url http://127.0.0.1:8080 --model inkling-2-mini`
(PASS, `reasoning_content` separated); through beast-gate, `GET /v1/models`
lists `inkling-2-mini` and a chat answers; the dashboard's slot card shows
one slot; `docker logs` of the container shows `api-key=on` when
`LLAMA_API_KEY` is set.

`use basalt` with no `--profile` keeps the profile the conf names
(`inkling2-mini-stock` on a rig switched on 2026-11-24) and picks
`inkling2-mini-sc117` when the conf names none; `--profile` always wins.
(From 2026-11-24 to 2026-12-14 `use default` on a 5090 selected Basalt.)

**Roll back to the stock pack (the 2026-11-24 default), offline and
immediate once the pack is on disk:**

```bash
cd ~/Documents/openbeast
scripts/verify-weights.sh --file Inkling-2-Mini-NVFP4-MX8.basalt   # or scripts/fetch-weight.sh it first
scripts/engine.sh use basalt --profile inkling2-mini-stock          # AGENT_PROFILE=inkling-best
```

**Roll back to Qwen3.8 (llama.cpp), offline and immediate:**

```bash
cd ~/Documents/openbeast
sed -i 's/^AGENT_PROFILE=.*/AGENT_PROFILE=qwen38-best/' openbeast.conf
scripts/engine.sh use llama --serve-script serve-qwen38-27b-uncensored-mtp-q5.sh
                                               # stops a Basalt container if one runs, removes INFERENCE_URL /
                                               # INFERENCE_MANAGED / INFERENCE_MODEL / INFERENCE_SLOTS /
                                               # ENGINE_PROFILE, sets INFERENCE_BACKEND=llama and
                                               # SERVE_SCRIPT, starts the stack on llama-server
```

or restore the backup `use` took (`.engines/conf-backups/`, newest before
the switch) and restart. The Qwen4 weight, the Basalt build, its image and
the packs stay on disk, so switching again is one of the blocks above. A
Basalt problem (not a model one) can also roll the engine alone back to an
earlier build: `scripts/engine.sh rollback basalt`.

## Qwen4-35B-A3B abliterated (OrcaRouter) Mix-33G: the RTX 5090 default since 2026-12-14

| Model | Quant | Context | Card peak (32 GB card) | Decode (1 stream) | Script |
|---|---|---|---|---|---|
| Qwen4-35B-A3B abliterated (OrcaRouter) | Mix-33G, MTP draft 2 | **262,144** | **29,616 MiB** live with a 256K prompt and `-ub 128` (384 MiB under the 30 GB rule; 29,560 sampled over the v5 arm) | **290 tok/s** (bake-off; 173 to 186 at a 256K context, 309 on a short prompt, live) | `serve-qwen4-35b-a3b-abl-mix33g.sh` |

- **Weights.** `orcarouter/Qwen4-35B-A3B-abliterated-GGUF` @ `b2a21ecd`,
  one file, `Qwen4-35B-A3B-abliterated-Mix-33G.gguf`, 33,102,024,960 bytes,
  sha256 `3f21677a16d5177a5901701cd7f86680972b84541fdc41d906e1d90dd3538811`
  (pinned in `scripts/weights.registry`; the Hub's LFS sha256 is the same
  value). Architecture `qwen4exp`: 40 trunk blocks plus the nextn MTP head
  in the file, 256 experts, top-8. OrcaRouter projected the refusal subspace
  out of the BF16 and quantized per tensor (Mix-33G: experts IQ4_XS / Q4_K /
  Q5_K, the n-gram table and token embedding IQ4_NL, dense projections Q8_0,
  head Q6_K). Get it: `scripts/fetch-weight.sh Qwen4-35B-A3B-abliterated-Mix-33G.gguf`.
- **Launch.** The model card's command, as measured: `-ngl 99 -c 262144
  --jinja --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU`
  (the 11.5 GB n-gram table is left on disk and read by row; about 21.6 GB
  of weights go on the card), `--temp 1.0 --top-p 0.95 --top-k 20 --min-p
  0.0`, `--spec-type draft-mtp --spec-draft-n-max 2`, `-np 1`, f16 KV. The
  serve script names `-ctk f16` because `serve.sh` defaults to q4_0, which
  is not measured for this model. It passes no `--reasoning-budget` (the
  measured launch had none; `REASONING_BUDGET` in the conf still applies),
  the one Qwen-family script that does not.
- **Speed** (bake-off on the rig, 2026-12-05, llama.cpp v1.1.1): 290 tok/s
  decode at 262,144 context with MTP 2 (220 with no drafter; MTP 3 and 4
  were slower, 267 and 257); by kind, conversation 263, prose 273, code 295,
  structured output 329; a 208K-token prompt read at 7,700 tok/s.
- **Regraded v5 results.** The shipped one-stream run `Q4-T2-H11`
  scored 53/71, SCORE 75.7. The [machine ranking](RESULTS.md#v5-leaderboard--best-configuration-per-model)
  uses the five-seed estimate, 54.2/71 and SCORE 75.9. The board run
  `Q4-T2-J4-AL-H11` scored 53/71, SCORE 76.7.

<details>
<summary>Historical campaign notes from December 2026, before validator replay</summary>

These notes preserve the original measurements and interpretations.
For corrected scores, exclusions and ranks use the [current results](RESULTS.md).

- **v5.** `Q4-T2` (2026-12-06, harness 9): 54 raw, 53 scored, SCORE 75.8.
  `Q4-T2-S1` (seed 1): 57/71, SCORE 81.6. `Q4-T2-H11` (2026-12-08, harness
  11, the row the default names): 54/71, SCORE 78.0, in one pass with no
  unit lost. `Q4-T2-X2` (twice the turns and wall): 54 raw, the budget did
  not move the count. The looser-harness arms (2026-12-16 and 17, `-ub 64`):
  the control `Q4-T2-H11-UB64` (a repeat, listed) 54 raw; the 32,768-token
  cap `Q4-T2-C32-H11` 54 raw, 52 scored, SCORE 78.6 (a budget reading of
  `Q4-T2-H11`, listed, never ranked); the act nudge off `Q4-T2-NN-H11` 54
  raw, 52 scored, SCORE 74.7 (competes, below `Q4-T2-H11`). Neither lever moved the count; the fails end on the turn
  limit ([HARNESS_LOOSENESS-2026-12-16](reports/HARNESS_LOOSENESS-2026-12-16.md) §7).
  The cap at 16,384 `Q4-T2-C16-H11` (2026-12-17): 55 raw, 54 scored, SCORE
  79.7 (a budget reading of `Q4-T2-H11`, listed, never ranked; §8). The
  bundle `Q4-T2-LOOSE-H11` (2026-12-17: twice the turns and wall, the
  32,768 cap, no act nudge): 57 raw, 57 scored, SCORE 81.7, +3 inside the
  spread of a repeat (a budget reading of `Q4-T2-H11`, listed, never ranked; §9).
  Four units at once (`Q4-T2-J4-H11`, 2026-12-17, the wave-2 control:
  `-np 4`, one unified 262,144-token pool, no MTP drafter): 52 raw, 52
  scored, SCORE 78.3, -2 inside the spread of a repeat, the suite in 2.1
  hours against 3.9 (a serving repeat of `Q4-T2-H11`, listed, never ranked;
  [QWEN4_WAVE2-2026-12-16](reports/QWEN4_WAVE2-2026-12-16.md) §6).
  The same at temperature 1.0, the model card's value (`Q4-T2-J4-T10-H11`,
  2026-12-18, a proxy rewrote every request's 0.6): 52 raw, 51 scored
  (two numpy installs from the agent's shell excluded), SCORE 75.8, 7
  units gained and 7 lost against the control, no count change (a serving
  repeat of `Q4-T2-H11`, listed, never ranked; §6.4 of the wave-2 report).
  The forced-act turn in place of the act nudge at four units
  (`Q4-T2-J4-FA-H11`, 2026-12-18): 56 raw, 55 scored, SCORE 80.2, 8 units
  gained and 4 lost against the control; its seed repeat
  `Q4-T2-J4-FA-H11-S1` 55 raw, 54 scored, SCORE 78.1 (one pass per draw
  excluded for a package install from the agent's shell). Control + 4, then
  + 3: the wave's first bar, a pass count, and its confirming repeat. Under
  the flip rule that replaced that bar on 2026-12-18 (Max; read against both
  draws of the control, `evals/wave_bar.py`, §6.11 of the wave-2 report)
  the draws gained 2 and lost 2, then 2 and 3, on the units both control
  draws agree on: not separated from noise. The forced-act turn needs the
  engine to honour thinking off, so both draws are one-model readings,
  listed, never ranked; against the one-unit `Q4-T2-H11` the draws read +2
  and +1 (§6.5 of the wave-2 report).
  The cap at 16,384 with a server thinking budget of 8,192 at four units
  (`Q4-T2-J4-RB-H11`, 2026-12-18): 55 raw, 55 scored, SCORE 78.4, 7 units
  gained and 4 lost against the control, below the wave's first bar (no
  repeat); under the flip rule 1 gained and 2 lost, not separated from
  noise. Every reply whose thinking the server ended went on to a call (236 of
  236) and none reached the cap, at 1.6 times the completion tokens; a
  budget reading of `Q4-T2-H11`, listed, never ranked (§6.6 of the
  wave-2 report).
  The three planning lines at four units (`Q4-T2-J4-AL-H11`, 2026-12-18):
  53 raw, 52 scored (a pass excluded for a pip install from the agent's
  shell), SCORE 76.1, 7 units gained and 6 lost against the control,
  below the wave's first bar (no repeat); under the flip rule 1 gained and
  1 lost, not separated from noise; a harness switch, so it competes for
  the ranked row, and it was the ranked row of these weights (#8) until the LANG fix of 2026-12-21 (Q4-T2-H11 since) (§6.7 of
  the wave-2 report).
  The chat template's deepest reasoning effort at four units
  (`Q4-T2-J4-REX-H11`, llama-server `--reasoning-effort xhigh`,
  2026-12-18): 54 raw, 53 scored (a pass excluded for fetching the
  coefficients it needed from the web from the agent's shell), SCORE 73.5,
  6 units gained and 4 lost against the control, below the wave's first bar
  (no repeat; under the flip rule 1 gained and 2 lost), with 217 replies at the cap against 147; a serving change,
  listed, never ranked (§6.8 of the wave-2 report).
  Thinking off on every request at four units (`Q4-T2-J4-NOTH-H11`,
  `--thinking off`, 2026-12-18): 43 raw, 42 scored (a pass excluded for a
  pip install from the agent's shell), SCORE 61.7, 4 units gained and 13
  lost against the control (under the flip rule 1 gained and 8 lost on the
  units both control draws agree on, a measured loss); thinking off is not honoured by Basalt for
  Inkling, so the row is a one-model reading, listed, never ranked (§6.9
  of the wave-2 report).
  The control again under `--seed 1` (`Q4-T2-J4-H11-S1`, 2026-12-18, the
  wave's noise draw at four units): 54 raw, 54 scored (a fail excluded for
  curl from the agent's shell), SCORE 74.7, 9 units gained and 7 lost
  against the control with nothing changed: on 2026-12-18 Max replaced the
  wave's pass-count bar (56, its repeat 55) with the flip rule read against
  both control draws; a seed repeat, listed, never ranked (§6.10 of the wave-2 report).
  The four wave-2 candidates together at four units (`Q4-T2-J4-COMBO-H11`,
  2026-12-18: the 16,384 cap with the server's thinking budget at 8,192,
  the forced-act turn, the planning lines and temperature 1.0): 48 raw, 47
  scored (a pass excluded for a pip install from the agent's shell), SCORE
  70.6, 5 units gained and 9 lost against the control (under the flip rule
  1 gained and 5 lost, not separated from noise); the forced-act turn makes
  it a one-model reading and the 16,384 cap a budget reading, listed, never
  ranked (§6.12 of the wave-2 report).
  Best-of-3 on T2 at one stream (`Q4-T2-BO3-H11`, 2026-12-19: three Q4_T2
  attempts per unit, one picked by the attempts' own checks): 53 raw, 53
  scored, SCORE 73.5, at 3.3 times the agent time; the first Qwen4 row with
  the eval network locked to loopback, so earlier rows are read on scored
  passes (Q4-T2-H11 54, Q4-T2-H11-UB64 54). Under the flip rule against
  those two, 2 gained and 3 lost, not separated from noise; a budget
  reading (`budget_of` Q4-T2-H11), listed, never ranked
  ([BESTOFK_SPIKE](reports/BESTOFK_SPIKE-2026-12-16.md#result-q4_t2_bo3-2026-12-19)).
  T2 at one stream with the turn-economy hint pack (`Q4-T2-TURNHINT-H11`,
  2026-12-19: about 160 tokens saying the turn limit counts replies, not
  calls): 50 raw, 50 scored, SCORE 71.3, the second row under the network
  lock. Under the flip rule against Q4-T2-H11 and Q4-T2-H11-UB64, 3 gained
  and 5 lost, not separated from noise; replies with several calls rose
  from 2.3% to 3.9% and replies per unit did not fall (2,099 against 1,926
  and 2,148). A pack runs on every model served, so the row competes and
  stays below the ranked row; no rank moves.
  The first foreign-harness reference row (`Q4-XH-MINI-TOOL`, 2026-12-19:
  mini-swe-agent 2.4.6 in tool mode at Q4_T2's budget through the
  `evals/xharness` relay): 49 raw, 48 scored, SCORE 72.5; against
  Q4-T2-H11 and Q4-T2-H11-UB64 under the flip rule 2 gained and 5 lost,
  not separated from noise; 18 of 22 fails stopped on mini's format-error
  limit after three capped replies. Another scaffold: listed, never ranked.
  The same scaffold in text mode (`Q4-XH-MINI-TEXT`, 2026-12-19): 48 raw,
  46 scored (two passes withheld for sealed reads), SCORE 66.4; against
  `Q4-XH-MINI-TOOL` 2 gained and 3 lost, inside the spread; under the flip
  rule 1 gained and 6 lost, not separated from noise; 21 of 23 fails on
  the same format-error limit. Listed, never ranked.
  OpenCode 2.3.2 headless at the same budget (`Q4-XH-OPENCODE`,
  2026-12-20): 52 raw, 52 scored, SCORE 72.9, no unit withheld; under the
  flip rule 1 gained and 3 lost, not separated from noise; against the two
  mini rows 4 / 2 and 6 / 2, inside the spread; 15 of 19 fails on
  OpenCode's stop after three replies in a row ran to the cap. Listed,
  never ranked.
  omp 19.7.1 headless and air-gapped at the same budget (`Q4-XH-OMP`,
  2026-12-20): 47 raw, 47 scored, SCORE 66.0, no unit withheld; under the
  flip rule 0 gained and 5 lost (p 0.031), a loss under the rule; against
  the mini tool, mini text and OpenCode rows 2 / 5, 4 / 5 and 1 / 6,
  inside the spread; 23 of 24 fails on omp's length-stop recovery after
  replies that ran to the cap. Listed, never ranked. omp's three rows on
  the Spark pair are under DeepSeek-V4.1-Flash-1214-DERISKED (below).

</details>

- **Other builds.** SC117's UD-Q5_K_XL GGUF scored 55/71 in
  `Q4Q5-T2-H11` at 131,072 context and 201 tok/s. Unsloth's stock Q5
  scored 54/71 (`Q4Q5S-T2`). SC117's UD-Q8_K_XL scored 51/71
  (`Q4Q8-T2`) at 102 tok/s. Its Strata Balanced pack scored 45/71
  (`Q4ST-T2-H11`) and 48/71 on the repeat (`Q4ST-T2-S1`). Compare the
  [five-seed estimates](RESULTS.md#v5-leaderboard--best-configuration-per-model)
  for ranking. Historical reports include
  [V5_QWEN4_RTX5090-2026-12-06.md](reports/V5_QWEN4_RTX5090-2026-12-06.md) and
  [V5_QWEN4_STRATA_RTX5090-2026-12-14.md](reports/V5_QWEN4_STRATA_RTX5090-2026-12-14.md).
- **The card.** 29,560 MiB at the peak of `Q4-T2-H11` and 29,562 on
  `Q4-T2-S1`, against a limit of 30,000 MiB; those samples missed the load
  spike. At the switch (2026-12-14) the default micro-batch reached 30,038
  MiB while loading and was stopped; with `-ub 128` the live launch peaked
  at 29,616 MiB with a 256,033-token prompt. Not soaked (waived,
  [DECISIONS-2026-12-14](reports/DECISIONS-2026-12-14.md#1-qwen4-mix-33g-on-llamacpp-is-the-rtx-5090-default)).
  Do not raise `-c`, the draft length or `-np`, and do not run anything
  else on the card, without measuring the peak first.
- **One slot.** MTP on llama.cpp serves one stream; concurrent requests
  serialize.
- **Agent setup.** `AGENT_PROFILE=qwen4-best`: arm Q4_T2's switches (T2 at
  one stream), the same table as `deepseek-best`, `inkling-best` and
  `qwen38-best`.

**Qwen reasoning budget (2026-09-09):** every Qwen-family serve script (3.6
dense + MoE + NVFP4 + all 3.8 variants — not the Qwen4 default
`serve-qwen4-35b-a3b-abl-mix33g.sh`, whose measured launch passed no budget, not Gemma, and the Qwen-derived
community tunes qwopus/heretic/Fable-Fusion keep their own settings) bakes
`--reasoning-budget 20480` (same mechanism as the Fable-Fusion "MAX" tunes'
4096). The number comes from paired eval eras, not taste: a 4096 cap cost 18
task rescues that genuinely needed longer thinking, while fully-uncapped runs
paid 1.15–1.20× tokens and +6h wall on the *same* passes and lost tasks to
runaway loops (65–77k-token failures, 3600–4200s wall-timeouts). Measured
per-request productive thinking tops out around p99.5 ≈ 16.6–17.8k tokens
(3.6 champion and 3.8 alike); beyond ~20k only pathology appears (0.2–0.4%
of requests). 20480 keeps every measured win and caps the spiral. Override
globally with `REASONING_BUDGET` in conf (`-1` = unlimited); per-request
`enable_thinking` toggles are unaffected. A finite budget is its own eval
era: run provenance stamps the flag, and the result cache keys carry an
`rb<N>` component so capped and uncapped rows never replay across eras.

**The cap and long-horizon / agentic work (verified 2026-09-09, b10865
source):** the budget is **per generation request**, not per task or session
— at the cap the server force-closes the think tag and the model answers;
the request is never killed and the answer never truncated. Every turn of a
long agent loop gets a fresh 20,480-token thinking allowance (a 500-turn
orchestration has 500 budgets; each spawned subagent's requests carry their
own), cross-request reasoning accumulation is untouched (our own eval agent
loop passed its deepest 45k+-total thinkers 10/10 — that thinking was spread
across requests; per-request productive thinking never exceeded ~18k even
uncapped), and reasoning externalized to files/notes between steps is answer
content, uncapped by definition. Long-horizon work actually *benefits*: one
runaway request can no longer stall a pipeline. (Earlier turns' reasoning is
not carried forward in our configuration: no serve script passes
`--reasoning-preserve`, and the chat template strips `<think>` blocks from
prior assistant turns — `evals/README.md` § Where thinking tokens land. The
cap therefore bounds each turn's generation time, not accumulated context.) For the rare
single decision that needs deeper continuous thought, the API body accepts
**`reasoning_budget_tokens` per request** (verified in the b10865 request
schema; defaults to the server flag) — an orchestrator can raise or drop the
cap for exactly one hard call, or grant a subagent a bigger budget, without
touching the server. This is the designed-for hook for future always-on
long-horizon jobs.

**DGX Spark pair (spark-hydra):** the pair does not run these serve scripts.
Since 2026-12-20 (Max) it serves **DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw,
abliterated)** by default: served id `DeepSeek-V4.1-Flash-1214-DERISKED`, the adopted recipe
`dsv41-1214d` (unit `beast-recipe-dsv41-1214d`, clone `~/openbeast-recipes/dsv41-1214d-mia`) on
Mia's 1214 recipe v1.6.1 (1035d44, image `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562`; since 2026-12-24, v1.5.2 before), four
streams, 524,288-token context, the session cache on, thinking on, `AGENT_PROFILE=deepseek-best`
(the T2 setup). `beast-spark dsd` (`beastdsd`) serves it and makes it the boot selection. Its
measured rows (below) are on recipe v1.4.1, v1.4.2, v1.5.2 (DS1214D-T2-H11-CACHE-V152, 65/71, SCORE
89.7) and, since 2026-12-24, v1.6.1: DS1214D-T2-H11-CACHE-V161, 64/71, SCORE 90.8, the served recipe's
v5 reading. The combined board uses a five-seed estimate of 64.2/71
(90% range 62.4 to 66.0), SCORE 91.5, and displays the v1.4.1 run
separately. The [per-machine ranking](RESULTS.md#v5-leaderboard--best-configuration-per-model)
places this default third on the Spark pair
([SPARK_HYDRA.md](SPARK_HYDRA.md#the-default-deepseek-v41-flash-1214-derisked)).
**DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)**, the default from 2026-11-18 to
2026-12-20, is the one-command rollback, `beast-spark ds` (`beastds`): served id
`DeepSeek-V4.1-Flash-1017`, unit `deepseek-v41-inference`, eight streams
(`PARALLEL=8` since the 2026-11-23 [tuning session](reports/DEEPSEEK_TUNING-2026-11-23.md); four before),
524,288-token context of the model's 1,048,576 window, thinking on); its pack
folder and cache id end in `-v2`. **GLM-5.3-Flash** (`GLM-5.3-Flash-EXL3`) is
the staged alternative; its best v5 row is the T2 setup of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), on harness11
(2026-12-08, board row GLM-T2-H11): 59/71, SCORE 82.8, #3 then (#4 from 2026-12-15, #5 since 2026-12-16), single seed, 5
units gained and 2 lost against arm UP (2026-11-23: 56/71, SCORE 78.8, 6
units behind DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) under UP on the same harness;
[report](reports/V5_GLM_UP-2026-11-23.md)). **DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw)**, a
different model (Mia's v3 pack of the 1214 checkpoint, upstream TensorFold through Mia's
two-Spark 1214 recipe), had DS1214-T2-H11 (2026-12-15) as its ranked board row until 2026-12-19: T2's switches on
harness11, 62/71, SCORE 92.3 before the LANG fix of 2026-12-21 (89.1 since), then #2 (#3 on 2026-12-16), single seed, served with TensorFold's session (prefix) cache
off (Mia's recipe at 209f390), plus the rerun with caching on at 67f7fe4, DS1214-T2-H11-CACHE
(2026-12-16: 62/71, SCORE 89.6, efficiency 30 (29–32) against 24 (21–25) generated tok/s per solved question, median (IQR); listed, and
not the ranked row because its SCORE was lower under the LANG rule of the day), plus a partial budget reading on the same setup, DS1214-T2-H11-W8 (four times the wall,
stopped at 70 of 71 units for that rerun: 67/71 with the unfinished unit counted as lost; never
ranked), superseded by the caching-on budget reading DS1214-T2-H11-CACHE-W8 (2026-12-16: 63/71,
SCORE 90.3, with 1 unit lost when the engine went down mid-unit, counted as a fail; never ranked),
and the T2 again on Mia's recipe v1.4.2 (e3eaf5b), DS1214-T2-H11-CACHE-V142 (2026-12-17: 63/71, SCORE 90.3,
2 gained and 1 lost against DS1214-T2-H11-CACHE, inside the spread of a repeat; the control for the
pack's queued v1.4.2 arms; listed, a recipe revision, the original board retained DS1214-T2-H11),
and its wall-only budget reading on the same recipe, DS1214-T2-H11-CACHE-V142-W8 (2026-12-17: 66/71, SCORE 93.7,
3 gained and 0 lost against DS1214-T2-H11-CACHE-V142, each gain a wall fail there; 2 gained and 3 lost against the
DERISKED pack's T2_w8 on the same recipe, 67/71; never ranked; the pack's highest reading stays DS1214-T2-H11-W8),
and that T2_w8 with the per-turn cap at 32,768, DS1214-T2-H11-CACHE-V142-W8-C32 (2026-12-18: 64/71, SCORE 90.8,
2 gained and 4 lost against DS1214-T2-H11-CACHE-V142-W8, inside the spread of a repeat; 4 of 7 fails on the 14,400 s
wall; a budget reading of DS1214-T2-H11-CACHE-V142, never ranked),
and the T2 again on Mia's recipe v1.4.5 (e3571c7), DS1214-T2-H11-CACHE-V145 (2026-12-19: 62/71, SCORE 89.6,
2 gained and 3 lost against DS1214-T2-H11-CACHE-V142, inside the spread of a repeat, so the recipe step is not
separated from a redraw; the parity control the pack's v1.4.5 arms are read against; listed, a recipe revision,
the original board retained DS1214-T2-H11),
and that T2 with the act nudge off, DS1214-T2NN-H11-CACHE-V145 (2026-12-19: 65/71, SCORE 93.2, 3 gained and 0 lost
against DS1214-T2-H11-CACHE-V145, single seed, not separated from a redraw; all 6 fails on the 3,600 s wall; a
portable harness switch, so it competes, and its higher SCORE makes it the pack's ranked row since 2026-12-19,
#2 on the current board; the shipped DeepSeek setup stays T2 (with the nudge)),
and that T2 with the per-turn cap at 32,768, DS1214-T2C32-H11-CACHE-V145 (2026-12-19: 58/71, SCORE 80.0, 2 gained
and 6 lost against DS1214-T2-H11-CACHE-V145, single seed, 4 below the lowest of the pack's four T2 readings; all 13
fails on the 3,600 s wall, 6 of them with no file written; a budget reading of the v1.4.5 T2, listed, never ranked);
it is measured, not the default. **DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)**,
Mia's pack of Blackfrost-Research's refusal-editing weight change of the 1214 checkpoint, is its own model
with one ranked row: DS1214D-T2-H11-CACHE-V141 (2026-12-16), T2's switches on harness11, 65/71, SCORE 94.9,
single seed, served by Mia's 1214 recipe v1.4.1 (3f1096c) with the session cache on. The recipe
revision differs from the 1214 rows' (its patch 0086 drops cut tool calls), so the gap to them is not
read as an effect of the weights. Its T2 again on recipe v1.4.2 (e3eaf5b), DS1214D-T2-H11-CACHE-V142
(2026-12-17: 63/71, SCORE 90.3, 1 gained and 3 lost against DS1214D-T2-H11-CACHE-V141, inside the spread
of a repeat), is listed beside it, and the board displays the v1.4.1 run alongside its five-seed ranking estimate; the wall-only
budget reading on v1.4.2, DS1214D-T2-H11-CACHE-V142-W8 (2026-12-17: 67/71, SCORE 97.8, 4 gained and
0 lost against DS1214D-T2-H11-CACHE-V142; never ranked), is listed too. Its T2 on recipe v1.5.2
(f8a3630), the recipe the pair served until 2026-12-24, DS1214D-T2-H11-CACHE-V152 (2026-12-21: 65/71, SCORE 89.7, 4 gained
and 4 lost against DS1214D-T2-H11-CACHE-V141, inside the spread of a repeat), is listed as well; the
v1.4.1 row keeps the rank on its higher SCORE. **That reading is the highest we
have measured for any DeepSeek variant and for any local model on the v5 board**, at four times the unit
wall with the same turns and the same 8,192-token per-turn cap; ranks stay at equal budget, so it is
shown beside the ranked row, not in its place
([highest reading per model](RESULTS.md#highest-measured-reading-per-model-any-budget)). Three
foreign-harness reference rows run omp (oh-my-pi) on this pack at T2's budget, sealed on the Mac harness
host: DS1214D-XH-OMP-V152 (2026-12-21, omp 19.7.1, recipe v1.5.2: 59/71, SCORE 80.5), its cap sibling
DS1214D-XH-OMP-C32-V152 (the per-turn cap at 32,768: 61/71, SCORE 85.1) and DS1214D-XH-OMP198-V161
(2026-12-24, omp 19.8.14 with upstream's fix of the length-stop counter, recipe v1.6.1: 59/71, SCORE
83.9). At the 8,192 cap most of their fails end on omp's length-stop give-up. Another scaffold, so each
is listed, never ranked, and no rank moves
([HARNESS_NOTES](HARNESS_NOTES.md#foreign-harness-reference-row-on-the-spark-pair-omp-on-deepseek-v41-flash-1214-derisked-2026-12-21)). The wall is a
time limit of the eval only: in interactive use no wall stops a task, so with the same cap and turns
it is the closer reading of what this pack does for a user who lets it take its time. It is the
pair's default since 2026-12-20 ([RESULTS.md](RESULTS.md#every-v5-configuration-measured)). One model serves at a time, and the only supported
switch is `beast-spark` on spark-1 (`beastdsd`, `beastds`, `beastglm`, `beastup`,
`beastdown`, `beaststatus`). The recommended agent setup for both DeepSeek variants is
`AGENT_PROFILE=deepseek-best` (below). Hy4-flash (NVFP4), Tencent's model in
atakans' NVFP4 build on vLLM, is staged on the pair (`beasthy4`, never a
boot default) and measured: 60/71, SCORE 83.4 under arm H_T2 (T2 exactly),
5 units behind DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) under T2 on the same harness and pair, single seed
([report](reports/V5_HY4_FLASH-2026-11-22.md)). The runbook is
[SPARK_HYDRA.md](SPARK_HYDRA.md); the scores are on the
[v5 board](RESULTS.md#v5-leaderboard--best-configuration-per-model). For
bringing another EXL3 model to the pair offline, see [EXL3_PLAYBOOK.md](EXL3_PLAYBOOK.md). It covers what drops in, what needs a profile or recipe, the memory and disk math, and the `spark-model-intake.sh` preflight.

## Core lineup (v4-benchmarked / v3.5-legacy)

| Model | Quant | Weights | Context | VRAM (measured) | Notes |
|-------|-------|---------|---------|-----------------|-------|
| **Qwen3.6-27B** | **Q5_K_XL** | **19 GB** | **350K** | **~29.5 GB** | **Top accuracy**: 97.85% on v3.5, **96.62% on v4** (271/291, landed 2026-07-09) — a statistical tie with its MTP twin (see leaderboard). Slower per-token than the MoEs. |
| Qwen3.6-35B-A3B (MoE) | Q4_K_M | 20 GB | 512K | 27.8 GB | Fast MoE (3B active); 93.74% on v3.5; ~4.3 GB headroom (measured) |
| Gemma 4 31B-it | Q5_K_XL | 20 GB | 192K | ~28.5 GB | Different family; KV cost rises with context (20→25 KB/token); reduced from 220K on 2026-05-08 after a sustained-load crash at the tight 2,080 MiB headroom |
| Qwen3.6-27B **MTP** | Q5_K_XL | 20.4 GB | 288K | 29.4 GB | MTP draft heads baked in; tuned `n-max 8 / p-min 0.0` measures **184 tok/s vs 66.8 baseline (2.75×)**. Forces `-np 1` (no parallel slots); the old "no `--mmproj`" claim is unverified — see the retest item in TODO.md. 2.5 GB headroom at the tuned config. **95.63% on v4** (273/291) — a statistical tie with the non-MTP Qwen 27B (96.62%) at **2.75× the token throughput**; lossless speedup, exactly as MTP promises. |
| Qwen3.6-35B-A3B **MTP** (MoE) | Q4_K_M | 22.7 GB | 512K | 28.8 GB | Same as above for the MoE; tuned `n-max 4 / p-min 0.0` measures **379 tok/s vs 259 baseline (1.46×)**. Same `-np 1` constraint; matches the non-MTP MoE's 512K ceiling (3.1 GB headroom). 93.76% on v4 (254/291). |
| Qwopus3.6-27B-v2 | Q5_K_M | 19.2 GB | 416K | 29.3 GB | Jackrong SFT fine-tune of Qwen3.6-27B (Trace Inversion from Claude Opus 4.6/4.7); reasoning-enhanced. 2.6 GB headroom measured. YaRN config in this GGUF unverified — back off context if outputs degrade past ~128K. |
| Qwopus3.6-27B-v2 **MTP** | Q5_K_M | 19.5 GB | 336K | 29.3 GB | Same fine-tune with MTP heads; tuned `n-max 4 / p-min 0.0` measures **147 tok/s vs 68.5 baseline (2.14×)**. Same `-np 1` MTP constraint (the old no-`mmproj` claim is unverified — see TODO.md). 2.5 GB headroom (352K lands at 2,132 MiB — the known sustained-load crash zone). 93.00% on v4 (260/291). |
| Qwen3.6-27B **NVFP4** MTP | NVFP4 | 21.6 GB | 262K | 30.0 GB | **Blackwell-only** (native FP4 tensor cores, sm_120+; needs a GGML_TYPE_NVFP4 build). Tuned `n-max 4` measures ~115 tok/s decode; 95.7 v4 Score. Slower single-stream than its Q5 K-quant sibling — NVFP4's win is batched `-np 8` serving (see leaderboard notes). |
| Qwen3.6-35B-A3B **NVFP4** MTP (MoE) | NVFP4 | 24.3 GB | 262K | 29.5 GB | Same Blackwell-only constraint. Tuned `n-max 2` measures ~317 tok/s decode; 96.3 v4 Score. Same story vs its Q4_K_M sibling: K-quant wins single-stream, NVFP4 wins batched worker-fleet serving. |

All nine rows have their contexts and VRAM measured against the 2GB OS-headroom rule on a 32GB card (the four MTP/Qwopus rows measured 2026-07-07, the two NVFP4 rows 2026-07-10; VRAM column shows total GPU usage at max context, which includes ~1.3 GB of desktop baseline). See [`REFERENCE.md`](REFERENCE.md) for per-variant details and [`RESEARCH_FINDINGS.md`](RESEARCH_FINDINGS.md) §3 for the v4 MTP benchmark results.

**Pruned 2026-08-20** (Qwen3.6-era cleanup after Qwen3.8 landed; weight files
deleted from the reference rig, serve scripts and catalog rows removed,
leaderboard history retained — restore any of them by re-downloading from the
HF repos named below):

- **Qwen3.6-27B Uncensored (HauhauCS Aggressive) Q5_K_P** — 96.16% v3.5;
  double-displaced as the uncensored pick (HauhauCS → Heretic v2 → Qwen3.8
  Uncensored). `HauhauCS/Qwen3.6-27B-Uncensored-HauhauCS-Aggressive`.
- **Qwen3.6-35B-A3B Uncensored Q4_K_M** — 90.33% v3.5, lowest score in the
  fleet; role covered by the stock MoE + the new uncensored default.
  `HauhauCS/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive`.
- **Heretic v2 Q6_K** and the **BF16 archive** — Q6 dominated by its own Q5
  twin; the 51 GB BF16 had no serve script and was never used for custom
  quants. `llmfan46/Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved-GGUF`.
- **Qwen3.8-Uncensored `-noMTP-` twin** — the MTP file is a strict superset;
  no script ever referenced it.

## Fable-Fusion 711 (DavidAU) — added + profiled 2026-07-17

A community fine-tune family: DavidAU's [Qwen3.6-27B-Fable-Fusion-711-Uncensored-Heretic-NM-DAU-NEO-MAX-MTP](https://huggingface.co/DavidAU/Qwen3.6-27B-Fable-Fusion-711-Uncensored-Heretic-NM-DAU-NEO-MAX-MTP-GGUF) — Qwen3.6-27B (dense, reasoning ON) with Heretic uncensoring and NEO imatrix quants (output tensor kept full 16-bit). All four variants **measured on the RTX 5090** (q4_0 KV, greedy decode, 2026-07-17):

| Model | Quant | Context | VRAM used / free | Decode (greedy) | Serve script |
|-------|-------|---------|------------------|-----------------|--------------|
| Fable-Fusion 27B | Q5_K_M | **262K** (native) | 28.3 GB / 4.35 GB | ~66 tok/s | `serve-fable-fusion-27b-q5.sh` |
| Fable-Fusion 27B **MTP** | Q5_K_M | **262K** (native) | 29.9 GB / 2.72 GB | **~108 tok/s** (n2, 65% acc) | `serve-fable-fusion-27b-mtp-q5.sh` |
| Fable-Fusion 27B | Q6_K | **240K** | 30.1 GB / 2.46 GB | ~57 tok/s | `serve-fable-fusion-27b-q6.sh` |
| Fable-Fusion 27B **MTP** | Q6_K | **176K** | 30.1 GB / 2.49 GB | **~103 tok/s** (n2, 67% acc) | `serve-fable-fusion-27b-mtp-q6.sh` |

MTP is a **1.6–1.8× lossless speedup** here; the sweet spot is **`--spec-draft-n-max 2`** for both MTP builds (this fine-tune's draft head accepts shallow drafts, not deep — profiled with `scripts/profile-fable-fusion-mtp.sh {q5,q6}`). Q6_K also loads at the full 262K but only ~2.1 GB free (crash-zone edge), so it ships one notch down at 240K; Q6_K MTP is the tightest (weights + draft buffers) at 176K. **DavidAU's MTP rules** (in the script headers): keep **temperature ≤ 1.0** and **repetition_penalty = 1.0**, or switch to the non-MTP quant if acceptance drops below 50%. These "MAX" tunes over-reason, so the serve scripts default to `--reasoning-budget 4096` (override via `REASONING_BUDGET`). Recommended samplers (client-side): thinking `temp 1.0 / top_p 0.95 / top_k 20`, coding `temp 0.6`. Not yet on the eval leaderboard.

## Heretic v2 (llmfan46) — added + profiled 2026-07-17

[llmfan46/Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved](https://huggingface.co/llmfan46/Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved-GGUF) — Qwen3.6-27B (dense, reasoning ON), uncensored via Heretic v1.3.0 + MPOA (94% fewer refusals). Two MTP variants, both **Native-MTP-Preserved**: the 15 original Qwen3.6 MTP heads are kept intact (KL 0.0021 vs base, not retrained). **Measured on the RTX 5090** (q4_0 KV, greedy, 2026-07-17):

| Model | Quant | Context | VRAM used / free | Decode (greedy) | Serve script |
|-------|-------|---------|------------------|-----------------|--------------|
| Heretic v2 27B **MTP** | Q5_K_M | **262K** (native) | 29.6 GB / 2.97 GB | **~136 tok/s** (n8, 39% acc) | `serve-heretic-v2-27b-mtp-q5.sh` |

**The fastest Qwen3.6-era MTP build** — 136 tok/s vs the NEO models' 103–108 — because preserving the native draft heads gives much better acceptance at depth (a flat plateau topping at **n8**, profiled with `scripts/profile-heretic-v2-mtp.sh q5`); the native-MTP hypothesis held (base unsloth 27B MTP also peaked at n8, unlike DavidAU's NEO head at n2). Same MTP rules (temp ≤ 1.0, rep_pen 1.0). Not on the eval leaderboard. It was kept as the fallback uncensored until the Qwen3.8-Uncensored default earned a leaderboard row, which it has (#3 on v4, 2026-09-08). *The Q6_K twin (208K, 2.25 GB headroom, ~139 tok/s at n4) was pruned 2026-08-20 — dominated by this Q5 within its own family; re-download from the llmfan46 HF repo if ever needed.*

## Qwen3.8-27B (Qwen / unsloth) — added 2026-08-14, benchmarked 2026-08-21

[Qwen/Qwen3.8-27B](https://huggingface.co/Qwen/Qwen3.8-27B) ·
[unsloth/Qwen3.8-27B-GGUF](https://huggingface.co/unsloth/Qwen3.8-27B-GGUF) —
Qwen's newest 27B. The GGUF declares `general.architecture = qwen35`: a hybrid
Gated-DeltaNet stack of 64 trunk layers laid out as 16 × (3 × DeltaNet → 1 ×
full attention), i.e. `full_attention_interval = 4`. Only **16 of the 64 layers
carry a real KV cache**; the other 48 hold a constant-size recurrent state.
Native context is **262,144** (Qwen documents YaRN extension to 1M — we do not
enable it).

> **Correction (2026-08-14, same day).** This section originally called that
> "a new architecture, not a Qwen3.6 respin," and credited it for Qwen3.8
> holding more context than our older models. **That was wrong.** Qwen3.6-27B
> reports the *same* `qwen35` architecture with the *same* 64 trunk layers,
> `full_attention_interval = 4`, 16 full-attention layers, and identical
> `head_count_kv=4 / key_length=256 / value_length=256`. Both cost **~18
> KB/token** at `q4_0` — the "~28 KB/token" figure previously quoted for
> Qwen3.6 was carried over from older docs and is not what the GGUF describes.
> Qwen3.8 is an architecturally identical, newly-trained model. Every
> *measurement* below stands (they were taken empirically); only the
> architectural-novelty explanation was wrong. The one genuine structural
> difference is the MTP head — see below.

> **Second correction (2026-08-19, recorded 2026-09-08).** The ~18 KB/token
> figure above is *derived from the GGUF header*, and the 2026-08-19 context
> probes measured the real cost from VRAM deltas at **~24 KB/token non-MTP
> and ~28 KB/token with MTP n4** (the draft context scales with `-c` too).
> The gap is real overhead the header math doesn't see. **Use the measured
> numbers for any headroom arithmetic**; the 18 stands only as the
> header-derived floor. (Flagged in TODO.md when the probe landed; recorded
> here so headroom math stops inheriting the low figure.)

**Requires a llama.cpp with `LLM_ARCH_QWEN35`.** Ours already has it (build
2026-08-04, `b10066-188-g0ef6e55ed`) — **no upgrade and no vLLM needed**.

**Measured on the RTX 5090** (q4_0 KV, greedy 300-token decode, 2026-08-14):

| Model | Quant | Context | VRAM used / free | Decode (greedy) | Serve script |
|-------|-------|---------|------------------|-----------------|--------------|
| Qwen3.8 27B | UD-Q5_K_XL | **262K** (native) | 26.1 GB / **5.77 GB** | 67.6 tok/s | `serve-qwen38-27b-q5.sh` |
| Qwen3.8 27B **MTP** | UD-Q5_K_XL | **262K** (native) | 28.2 GB / 3.67 GB | **123.7 tok/s** (n4, 48% acc) | `serve-qwen38-27b-mtp-q5.sh` |
| Qwen3.8 27B | Q6_K | **262K** (native) | 28.2 GB / 3.65 GB | 61.5 tok/s | `serve-qwen38-27b-q6.sh` |
| Qwen3.8 27B **MTP** | Q6_K | 192K | 28.9 GB / 2.90 GB | **113.6 tok/s** (n4, 47% acc) | `serve-qwen38-27b-mtp-q6.sh` |

Three of the four configs hold the model's full native 262K, and the Q5 non-MTP
config leaves **5.8 GB free — the roomiest headroom in the lineup**. Only
Q6+MTP gives anything up: it loads at the full 262K (113.9 tok/s) but at 1,559
MiB free, inside the sustained-load crash zone that cost us Gemma at 220K and
Qwopus at 352K, so it ships one notch down at 192K.

Do **not** read that as an architectural win over the Qwen3.6 lineup — the KV
cost is the same ~18 KB/token on both (see the correction above). The context
differences across our 27B configs come from **file size and draft buffers**,
not architecture: a Q6 weighs ~2.7 GB more than a Q5, and MTP draft buffers
cost another ~0.7-1.7 GB, so each config lands where the 32 GB card allows.
Where Qwen3.6-class scripts run *past* 262,144 (the stock Qwen3.6-27B Q5 ships
`-c 358400`), they are exceeding the GGUF's declared `context_length` via rope
extension — a lever available to Qwen3.8 too, and one we have not exercised
or validated here.

**MTP heads ship inside the standard GGUF** (`qwen35.nextn_predict_layers = 1`,
tensors at `blk.64.nextn.*`; `block_count` is 65 = 64 trunk + 1 nextn). There is
**no separate `-MTP-GGUF` repo to download**, unlike Qwen3.6 — the MTP serve
scripts load the *same file* as their non-MTP twins and differ only in launch
flags. Served without `--spec-type`, those tensors log `unused tensor blk.64.*`
at startup; that is expected and harmless.

**Tuned draft depth** (measured sweep, both quants):

| n-max | Q5 decode | Q5 acceptance | Q6 decode | Q6 acceptance |
|-------|-----------|---------------|-----------|---------------|
| 2 | 116.5 tok/s | 63% | 112.4 tok/s | 67% |
| **4** | **123.7 tok/s** | 48% | **113.6 tok/s** | 47% |
| 6 | 107.7 tok/s | 36% | — | — |
| 8 | 106.6 tok/s | 28% | 111.0 tok/s | 32% |

Both ship **`n-max 4`** — a 1.83× (Q5) / 1.85× (Q6) lossless speedup. Note this
peaks **earlier than Qwen3.6-27B's n8**: Qwen3.8's acceptance falls off faster
with depth, so don't copy the 3.6 config across. The Q6 curve is essentially
flat (111–114 tok/s across the whole grid) — at 6-bit the model is
bandwidth-bound and draft depth barely matters. As with every MTP build, `-np 1`
is forced (no parallel slots) and `p-min 0.0` does not affect output quality.

**Recommended samplers** (client-side, per Qwen's card): thinking `temp 1.0 /
top_p 0.95 / top_k 20 / min_p 0.0 / presence_penalty 0.0`; non-thinking `temp
0.7 / top_p 0.80 / top_k 20 / presence_penalty 1.5`. Thinking is **on by
default** and the model exposes a `reasoning_effort` control (`xhigh` default /
`medium` / `low`) plus `preserve_thinking`. One open item we have **not** resolved:
llama-server reports the chat template supports `--reasoning-preserve`, which
Qwen defaults *on* — our scripts leave it off to match the rest of the lineup,
and it is the first thing to A/B when benchmarking, since it plausibly matters
most on the multi-turn agentic tasks Qwen's own numbers lean on.

### Vision — WORKING, verified 2026-08-14

Qwen3.8 is natively multimodal, but the language GGUF holds **no vision
tower**: it carries multimodal rope (`rope.dimension_sections = [11, 11, 10,
0]`) and an image/video-aware chat template, while the tower itself ships as a
separate `mmproj-F16.gguf` (928 MB, pinned in the registry, downloaded
2026-08-14). Pass it with `--mmproj` alongside the normal weight file.

**How it fits together.** The projector is a 461M-param ViT — 27 blocks,
1152-dim, patch 16, `spatial_merge_size 2` — whose output is mapped into the
LLM's 5120-dim embedding space. The chat template emits
`<|vision_start|><|image_pad|>…<|vision_end|>`; `libmtmd` swaps those pad
placeholders for real projected patch embeddings before the forward pass, so
the LLM attends over one uniform embedding sequence and cannot tell which
vectors came from pixels. It declares `clip.projector_type = qwen3vl_merger`,
which maps to our build's existing `PROJECTOR_TYPE_QWEN3VL` — **no llama.cpp
change needed.** Image cost is one token per 32×32 px (patch 16 with 2×2
merge): a 768×512 image is 384 tokens, 1024×1024 is 1,024 tokens. Verified by
reading a rendered code string and naming three shapes and colours in correct
left-to-right order from a synthetic test image.

| Model | Config | Context | VRAM used / free | Serve script |
|-------|--------|---------|------------------|--------------|
| Qwen3.8 27B **Vision** | Q5 + mmproj | **262K** (native) | 27.1 GB / 4.75 GB | `serve-qwen38-27b-vision-q5.sh` |
| Qwen3.8 27B **Vision + MTP** | Q5 + mmproj, n4 | 224K | 28.4 GB / 3.41 GB | `serve-qwen38-27b-vision-mtp-q5.sh` |

The vision tower costs **~979 MiB**, cheap enough that the full native 262K
survives intact without MTP. Vision **+** MTP together do not fit at 262K
(31,555 MiB / 1,052 MiB free — loads and answers, but deep in the crash zone),
so that config ships at 224K; 192K is available as an extra-margin fallback at
4,388 MiB free.

⚠️ **This overturns a standing constraint.** Every MTP script we ship carries
the note "`--mmproj` is not yet supported with MTP", inherited from a
2026-05-22 upstream limitation. **No such guard exists in the current
llama.cpp source**, and the combination was measured working — correct image
readback with the MTP draft path live at 64.6% acceptance on the same request.
Scope: proven for arch `qwen35` on our build. The Qwen3.6-era MTP scripts still
carry the old claim and have **not** been retested — don't assume it's lifted
for them without measuring.

Untested: **video** input (the template renders `<|video_pad|>` blocks), and
the `mmproj-BF16.gguf` variant.

**Benchmarked 2026-09-07 (v4, `--jobs 4`, uncapped reasoning): SCORE 97.7
(solve 98.2 / lang 96.1), 258/291 — leaderboard #2**, behind the Qwen3.6-27B
champion (98.7, 271/291). This row replaced the 2026-08-21 run (98.4,
261/291), which ran under a 4096-token reasoning cap the champion did not
have. The two rows also differ in harness era, engine build and concurrency
from the champion's July row, so the gap is not a clean generational
measurement. The per-language detail that follows is from the 2026-08-21 run
and has not been recomputed: identical 99.1 solve rate, and the
entire gap is **zig ports** (22 zig fails vs the champion's 11; non-zig
fails 8 vs 9 — Qwen3.8 is equal-or-better everywhere except zig). Note the
run's tokens: 26.6M vs the champion's 14.0M — Qwen3.8 reasons ~2× more
verbosely per task, which is a real interactive-latency cost that the tok/s
column doesn't show. The MTP and Q6 rows remain unbenchmarked
(`python evals/benchmark_all.py --models qwen38-27b-mtp-q5,qwen38-27b-q6,qwen38-27b-mtp-q6`);
Qwen3.6 precedent says MTP is a statistical capability tie with its twin.
Qwen's card claims SWE-bench Pro 61.7 and OSWorld-Verified 84.3 against Opus 4.6
Max's 53.4 / 72.7 (losing Terminal Bench 2.1, 73.0 vs 78.2) — vendor-reported,
on benchmarks our suite does not run. Treat as unverified until our own sweep
lands.

## Qwen3.8-27B-Uncensored (JonathanColetti) — added + profiled 2026-08-19 ⭐ the llama.cpp default and the RTX 5090 fallback

(The llama.cpp default when nothing is configured, and the RTX 5090's
fallback: the rig's default was this model until 2026-11-24 and is
Qwen4-35B-A3B abliterated, row Q4-T2-H11, since 2026-12-14.)

Agent setup since 2026-11-23 (the RTX 5090's default setup 2026-11-23 to
2026-11-24): `AGENT_PROFILE=qwen38-best` (v5 arm
Q_T2, 51/71 after the 2026-11-25 integrity rescan (52/71 before), board row `Q38U-T2`, single seed; see the top of this file).

[JonathanColetti/Qwen3.8-27B-Uncensored-GGUF](https://huggingface.co/JonathanColetti/Qwen3.8-27B-Uncensored-GGUF)
— Qwen3.8-27B with the refusal direction abliterated out of `self_attn.o_proj`
and `mlp.down_proj`, then imatrix-quantized (496 entries / 200 chunks). Same
`qwen35` hybrid Gated-DeltaNet architecture as the stock Qwen3.8 rows above;
abliteration edits weight *values*, not shapes, so nothing about the KV math
changes. **Measured on the RTX 5090** (q4_0 KV, greedy, seed 42, 2026-08-19):

| Model | Quant | Context | VRAM used / free | Decode (greedy) | Serve script |
|-------|-------|---------|------------------|-----------------|--------------|
| Qwen3.8 27B Uncensored | Q5_K_M | **262K** (native) | 25.6 GB / **6.25 GB** | 69.9 tok/s | `serve-qwen38-27b-uncensored-q5.sh` |
| **Qwen3.8 27B Uncensored MTP** ⭐ | Q5_K_M | **262K** (native) | 27.1 GB / **4.76 GB** | **140.2 tok/s** (n4, 56% acc) | `serve-qwen38-27b-uncensored-mtp-q5.sh` |

**Why this replaced Heretic v2 as the default (2026-08-19).** It is the first
swap that cost nothing on any axis:

| | Heretic v2 MTP Q5 (old) | Qwen3.8 Uncensored MTP Q5 (new) |
|---|---|---|
| Decode | ~136 tok/s | **140.2 tok/s** |
| Context | 262K native | 262K native (tie) |
| VRAM free | 2.97 GB | **4.76 GB** |
| Base model | Qwen3.6-27B | Qwen3.8-27B (newer) |

The headroom is the part that matters most. Heretic v2 shipped at 2.97 GB free,
which sits inside the sustained-load crash zone that forced Gemma 4 31B down
from 220K to 192K at 2,080 MiB (see the core lineup notes above). This config
leaves nearly 5 GB — the roomiest default we have ever shipped.

**MTP tuning.** The head ships *inside* the standard GGUF
(`qwen35.nextn_predict_layers = 1`, tensors at `blk.64.nextn.*`, block_count 65
= 64 trunk + 1 nextn), so the MTP and non-MTP rows are the **same weight file**
and differ only in launch flags. Full sweep at the native 262K
(`scripts/profile-qwen38-uncensored-mtp.sh`, results in
`.run/qwen38-uncensored-mtp-results.txt`):

| `n-max` | Decode | Draft acceptance | Mean accepted len | VRAM |
|---------|--------|------------------|-------------------|------|
| off | 69.9 tok/s | — | — | 25,476 MiB |
| 1 | 111.8 tok/s | 87.9% | 1.88 | 27,282 MiB |
| 2 | 132.4 tok/s | 71.4% | 2.43 | 27,432 MiB |
| **4** | **140.2 tok/s** | **56.1%** | **3.24** | **27,732 MiB** |
| 6 | 128.3 tok/s | 45.0% | 3.70 | 28,030 MiB |
| 8 | 120.9 tok/s | 31.9% | 3.54 | 28,330 MiB |
| 10 | 112.1 tok/s | 25.5% | 3.54 | 28,629 MiB |

**Abliteration moved the acceptance curve up but not sideways.** The peak sits
at **n4**, exactly where stock Qwen3.8-27B peaks — but at 56% acceptance and
140 tok/s versus stock's 48% and 123.7. This was worth measuring rather than
inheriting: the nextn head drafts out of the residual stream that abliteration
edits, so a *degraded* draft path was the live hypothesis going in. It got
better instead. (Do not copy the Qwen3.6-era `n8` config here — that optimum
belongs to a different base model, not to the architecture.)

The upstream repo also ships `-noMTP-` twins with the head stripped
(block_count 64). We deliberately do not use them: the MTP file is a strict
superset — served without `--spec-type` the extra tensors load and are ignored,
which is exactly what `serve-qwen38-27b-uncensored-q5.sh` does. The MTP file
is pinned in `scripts/weights.registry` and its sha256 matches the published
HF LFS oid; the `-noMTP-` pin was dropped with the 2026-08-20 prune.

Standard MTP constraints apply: `-np 1` is forced (concurrent requests
serialize — use the non-MTP script for a multi-user rig), temperature ≤ 1.0,
`repetition_penalty = 1.0`. Acceptance at 56% is comfortably above the ~50%
floor below which a non-MTP quant is the better trade.

✅ **Benchmarked 2026-09-08 (v4, `--jobs 4`, uncapped reasoning, non-MTP
row): SCORE 97.63 (solve 98.2 / lang 95.9), 255/291 — leaderboard #3.** Stock
Qwen3.8 scored 97.68 / 258/291 in the same campaign (identical 98.2 solve
rate), so abliteration shows no measurable capability cost: a tie within
run-to-run noise. These rows replaced the 2026-08-21 runs (98.38 / 259 and
98.44 / 261), which ran under a 4096-token reasoning cap. The MTP
row itself is still unbenchmarked
(`python evals/benchmark_all.py --models qwen38-27b-uncensored-mtp-q5`);
Qwen3.6 precedent says MTP ties its non-MTP twin on capability.

## Qwen3.8-Flash-Next-Uncensored (orcarouter) — added + baselined 2026-09-11 🐋 FIRST 100B+ MODEL

[orcarouter/Qwen3.8-Flash-Next-Uncensored-GGUF](https://huggingface.co/orcarouter/Qwen3.8-Flash-Next-Uncensored-GGUF)
— an abliteration (refusal direction orthogonalized out of the residual stream)
of Qwen/Qwen3.8-Flash-Next: **177B total parameters, 512 experts, 10 routed per
token**, architecture `qwen4exp` (Gated DeltaNet linear attention + Qwen Sparse
Attention, full attention only every 4th layer, 2 KV heads). This is the first
model OpenBeast ships that does **not fit in VRAM**: the IQ4_XS weights are
~97 GB (65 GB of experts at 1.36 GB per layer × 48 layers, 30 GB of embedding /
PLE tables, 2.4 GB of attention). It runs by keeping the experts of the first
35 layers in system RAM and everything else on the GPU — so it needs **≥ 96 GB
of free RAM** on top of the 5090. llama.cpp b10865+ loads it natively.

**Three-shard download.** The quant ships as `-00001-of-00003.gguf` …
`-00003-of-00003.gguf`. All three go in the weights directory under their
original names; the serve script points at shard 1 and llama.cpp follows the
split metadata to the rest. Never rename or concatenate them.

**Measured on the RTX 5090 + Ryzen 9 9950X3D / 128 GB DDR5** (thinking off,
single slot, q4_0 KV, 2026-09-11):

| Config (`-c 32768`) | Decode | Prompt proc. (1.6k) | VRAM |
|---|---|---|---|
| `--cpu-moe` (all experts in RAM, mmap) | 30 tok/s | 250 tok/s | 6.3 GB |
| `--n-cpu-moe 32` (16 expert layers on GPU, mmap) | 39 tok/s | 374 tok/s | 32.0 GB — no headroom |
| `--n-cpu-moe 35` (13 layers on GPU, mmap) | 38 tok/s | 334 tok/s | 23.1 GB |
| **`--n-cpu-moe 35 --load-mode none`** ⭐ | **38 tok/s** | **714 tok/s** | 23.3 GB |

The shipped script is the last row: `serve-qwen38-flash-next-unc-iq4xs.sh`.
`--load-mode none` copies the CPU-resident experts into process memory instead
of memory-mapping them; decode is unchanged but prompt processing doubles
(no page-fault cost). It costs ~65 GB of "used" RAM and ~40 s of load time.
Each expert layer moved onto the GPU buys ~0.6 tok/s for ~3 GB of VRAM; 13
layers leaves ~9 GB for the MTP draft head and long contexts.

**Decode is flat and RAM-bandwidth-bound.** Across a real opencode session
(78k prompt tokens, 11k generated) every request decoded at 33.7–36.7 tok/s
regardless of reply length, with the GPU at ~54% utilization. The 10 active
experts per token are read from DDR5 every step; that is the ceiling, not the
GPU. Faster RAM (more channels) is the upgrade that moves this number.

**Q4_K_M tested and rejected (2026-09-11).** 119 GB, 1.84 GB of experts per
layer, 11 layers on GPU: **31 tok/s** decode, 586 tok/s prompt, 28.1 GB VRAM,
79 GB RAM — slower than IQ4_XS on every axis. Both quants pull ~40 GB/s from
RAM (IQ4_XS 1.03 GB/token × 38 tok/s; Q4_K_M 1.33 GB/token × 31), so the
scattered 10-of-512 expert gather is bandwidth-bound at ~40 GB/s effective on
dual-channel DDR5 — well under the ~75 GB/s STREAM figure, which is why the
CPU looks "busy" while waiting. Bytes per token decide; IQ4_XS is the
smallest 4-bit quant and therefore the fastest. Smaller (IQ3_M/IQ2_M) would be
faster again at a quality cost; not tested.

**Context is nearly free.** KV lives on the GPU and costs ~14 KB/token (12
attention layers × 2 KV heads × 256 dim, q4_0; the DeltaNet state is
fixed-size): idle VRAM 23.3 GB at 32k → 23.8 at 64k → 24.5 at 128k → 26.4 at
the full **262K native context** (26.7 GB after a 29k-token prompt). RAM does
not change. The shipped script runs 262144. The cost is speed, not memory:
decode fell to 25 tok/s with 29k tokens in context; prompt ingestion held at
~800 tok/s (a 29k prompt reads in 36 s).

**Deployment decisions (Max, 2026-09-11):** single slot (`-np 1`); `-c 262144`;
opencode `limit.context` mirrors the script's `-c` (opencode cannot discover
it — change them together); output limit 32768.

**MTP + vision.** The repo also ships `…-MTP-draft.gguf` (4.1 GB, self-contained
draft head; the card reports 1.3–2× decode at ~67% acceptance) and
`mmproj-…-F16.gguf` (0.9 GB, vision). The draft is downloaded and pinned, the
projector is pinned PENDING (not yet downloaded); both are **untested**: the draft head needs llama.cpp PR #28243
(`danielhanchen:qwen4exp/mtp`, still an open draft as of 2026-09-11, not in
b10865), so it waits for a separate build. Vision should work with `--mmproj`
as for Qwen3.8-27B; unverified.

**Not benchmarked.** A v5-fast row at ~35 tok/s single-slot is a ~1-day job;
it is listed in `BENCH_EXCLUDED` with that reason until scheduled.

**Expert-cache result on Beast (2026-11-17).** The cached profile reached 76.84 decode tok/s against 38.76 static on the same short prompt and weights (1.98×). Prefill was 149.3 versus 152.6 tok/s. Both profiles used the normal 75% memory scope. See the [paired measurement](WEIGHT_STREAMING.md#flash-next-on-beast-measured-november-17-2026) for memory and test conditions.

## GLM-5.3-Flash abliterated (huihui-ai) UD-Q2_K_XL: big mode (added 2026-11-15, unmeasured)

[huihui-ai/Huihui-GLM-5.3-Flash-abliterated-GGUF](https://huggingface.co/huihui-ai/Huihui-GLM-5.3-Flash-abliterated-GGUF)
(rev `c43a9946`): unsloth's dynamic 2-bit quant of zai-org/GLM-5.3-Flash
(321B total, about 18B active, 288 experts with 8 routed, arch `glm5-next`),
with huihui's abliteration of layers 15–35. 101.25 GiB in four shards, pinned
by sha256.

- **Verified uncensored at the tensor level.** Over range reads against
  unsloth's stock quant, the ablated layers' attention output and shared
  experts differ, while the routed experts are byte-identical (huihui leaves
  the experts unablated).
- **Why this quant.** It is the best uncensored GGUF that fits 128 GB with
  room for the stack. UD-IQ3_XXS (112.1 GiB) does not fit the 90% scope.
  orcarouter's Q2_K (108.8 GiB, gated repo) only barely fits it, with no
  room left for the stack, so it is a fallback, not the pick
  ([WEIGHT_STREAMING.md](WEIGHT_STREAMING.md), the fit table and the
  fallback order).
- **Big mode is opt-in**: `./start.sh -d serve-glm53-flash-abl-q2kxl-big.sh`
  (while `INFERENCE_BACKEND=llama`; with another engine active, `scripts/engine.sh
  use llama --serve-script serve-glm53-flash-abl-q2kxl-big.sh`, and
  `scripts/engine.sh use default` to go back).
  - All 94.7 GiB of routed experts sit pinned in host RAM, under the
    profile's own **90% memory scope, rig only**. A 14 GiB VRAM cache serves
    the hot ones.
  - Target **20–30 tok/s**. Anchor: Project Maya measured 25.9–30.1 on our
    rig class with stock weights.
  - While it runs the 27B is not served: hydra's rig deployment reads
    MISMATCH and `routes.beast` falls to the Ti, or returns 503 on a
    rig-only install.
  - Back to daily: `./stop.sh && ./start.sh -d`.
- **Not benchmarked.** It is in `BENCH_EXCLUDED`, and a v5 cell is 2–3 GPU
  days. The runbook, the acceptance check and the decision path if this quant
  fails (other published quants first, self-quantizing last) are in
  [WEIGHT_STREAMING.md](WEIGHT_STREAMING.md).

**DeepSeek-V4.1-Flash does not fit usefully in 128 GB.** Its routed experts
are about 204 GB at 3 bpw. On 128 GB that means 1-bit experts with zero
headroom, or NVMe spill at an estimated ~11 tok/s. The rig's RAM is final
(Max, 2026-11-15), so it stays on the DGX Spark pair
([SPARK_HYDRA.md](SPARK_HYDRA.md)). There, DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s
shipped agent setup is the v5 arm T2 (65/71, board row DS-T2,
2026-11-19, the former pair default; UP_8k ties it at 65/71 with a lower
SCORE, 2026-11-21): one line in openbeast.conf, `AGENT_PROFILE=deepseek-best`
([SPARK_HYDRA.md E2b](SPARK_HYDRA.md#e2b-deepseek-best-configuration-v5-t2)).
The 1017 rollback ranks third on the combined board by the mean of
two T2 runs (SCORE 92.3). The 65/71 run scored 94.9. The forced-action
run (`DS-T2-FA-H11`, 64/71, SCORE 92.0) was the board entry from
December 11 to 18, 2026. It is now a one-model reading (the board ranks only settings that
work on every model served); the larger-budget readings
DS-T2-H11-X2 (66/71) and DS-T2-H11-W8 (65/71) are listed, not ranked.

## What the opencode picker shows (and what it doesn't)

Two things about the model list in opencode are worth knowing, because both
have caused confusion:

**1. llama-server serves exactly one model, and ignores the `model` id you
send.** `/v1/models` returns a single entry — whatever `start.sh` loaded.
Requesting a different id does not switch models; it is answered by the loaded
one, which reports its real name back. Switching models is a *rig-side* action
(`./start.sh serve-<something>.sh`), never a client-side pick. The catalog rows
exist to carry per-model `limit.context` and a readable label, not to route.

**2. The catalog is curated, and not every serve script is in it.** Models
whose weights are not on the reference rig are listed in
[`scripts/opencode-excluded.txt`](../scripts/opencode-excluded.txt) with a
reason, and omitted from `opencode.json` — otherwise the picker offers models
that cannot load. Their serve scripts, registry pins, benchmark rows and the
documentation above all remain: re-download the weights per
[INSTALL.md](INSTALL.md), delete the slug from that file, and the model is back
in the picker with no other change. `tests/test_scripts.sh` asserts every serve
script sits in exactly one of the two places, **and** that no catalog entry
lacks a serve script — the second direction is what let deleted models linger.

Currently excluded: Fable-Fusion 711 (×4), Qwopus3.6-27B-v2 (×2), Gemma 4 31B,
and GLM-5.3-Flash big mode (weights not fetched yet). The file also lists
beast-instinct's two launchers (instinct-scorer, openjev), which are not chat
models.

**On a client**, the catalog is a copy taken from the rig's checkout. It is
refreshed by `openbeast-client update`, or on its own with
`openbeast-client refresh-config` — which also probes the rig and adds a
live row for the model actually loaded, keyed by **the id the rig serves**
(what `/v1/models` returns), with its true `n_ctx`. That row is the only one
guaranteed correct, so it is pinned as the default (and as `small_model`).
Until 2026-10-09 the row was keyed `rig-live`, an id no server recognises, so
behind hydra or vLLM — which match the model id — every request was a 404;
`refresh-config` repoints a config still carrying it. Before
2026-08-19 the client catalog was frozen at install time and neither command
existed, which is why newly added models never appeared.

## Where model weights live

Weights are large (10s of GB each), so OpenBeast never requires you to store
them inside the repo. Every launch script resolves a weights directory through
`scripts/lib/weights.sh`, checking these in order (first match wins):

1. **`$OPENBEAST_WEIGHTS_DIR`**, environment variable, highest priority. Best
   for a one-off: `OPENBEAST_WEIGHTS_DIR=/mnt/nvme/gguf ./start.sh`.
2. **`WEIGHTS_DIR=` in `openbeast.conf`**, a repo-root config file for a
   persistent choice. Copy the template and edit it:
   ```bash
   cp openbeast.conf.example openbeast.conf
   # WEIGHTS_DIR=/mnt/nas/ai/weights   (NVMe, USB, NAS mount, ~ , or relative)
   ```
   `openbeast.conf` is gitignored, so your personal path is never committed.
3. **`./weights/`**, an in-repo folder, used automatically if it exists
   (older install instructions created it, and long-time setups still use it;
   today's `fetch-weight.sh` and `bootstrap.sh` use the resolved directory).
4. **`../weights/`**, the default for a fresh clone with no `./weights`: a
   sibling folder right next to the `openbeast` checkout.

Paths accept `~` and may be relative (resolved against the repo root). If the
resolved directory doesn't exist, the launch scripts print exactly how to point
OpenBeast at your weights instead of failing with a cryptic "model not found".

Every shipped weight is **sha256-pinned** in `scripts/weights.registry`;
`scripts/verify-weights.sh` checks a download against its pin (`--deep` for a
full hash). The registry also records each weight's licence, or `unread`
([Licences of the shipped weights](#licences-of-the-shipped-weights)). See [`INSTALL.md`](INSTALL.md) for per-model download commands.
