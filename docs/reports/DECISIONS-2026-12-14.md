# Decision log, 2026-12-14

> One entry per decision taken on 2026-12-14 (PST, UTC-8), in the format of
> [DECISIONS-2026-11-25.md](DECISIONS-2026-11-25.md): the decision, who took
> it, the reason, the evidence, what it costs, the alternatives and why they
> lost, and the rollback.

## Contents

1. [Qwen4 Mix-33G on llama.cpp is the RTX 5090 default](#1-qwen4-mix-33g-on-llamacpp-is-the-rtx-5090-default)

---

## 1. Qwen4 Mix-33G on llama.cpp is the RTX 5090 default

**Decision.** The RTX 5090's shipped default changes from Inkling 2 Mini
with SC117's abliteration on Basalt (board row `INK-T2-SC117-H11`, profile
`inkling2-mini-sc117`, since 2026-11-25) to **Qwen4-35B-A3B abliterated,
OrcaRouter's Mix-33G GGUF, on llama.cpp at 262,144 context** (board row
`Q4-T2-H11`). It is served by `scripts/serve-qwen4-35b-a3b-abl-mix33g.sh`
with `AGENT_PROFILE=qwen4-best`. Inkling 2 Mini SC117 on Basalt becomes the
**rollback and the speed profile**. The stock Inkling pack and Qwen3.8 27B
Uncensored MTP Q5 keep the roles they had: the rollback before it, and the
llama.cpp fallback that an unset `openbeast.conf` serves.

**When / who.** 2026-12-14, Max, after the Strata reading of the same model
([V5_QWEN4_STRATA_RTX5090-2026-12-14.md](V5_QWEN4_STRATA_RTX5090-2026-12-14.md))
closed the question of which Qwen4 build to serve. His words: *"i say we
don't even need a soak, and can just default to the orcarouter for the 5090
… update our default and preference across the entire website and repo."*

*(Written before the switch; superseded by the line below.)*
**Applied on the reference rig: pending.** This entry and the PR that
carries it change what `main` ships. The rig itself still serves Inkling 2
Mini SC117 on Basalt: an eval arm holds the GPU. The switch, its date and
the card peak measured at it are an open item in [TODO.md](../TODO.md).

**Applied on the reference rig: 2026-12-14 21:10 PST** (see "Applied" at the
end of this entry).

**Reason.** Max's reasons for this build, given while the bake-off rows came
in, against SC117's UD-Q5_K_XL GGUF of the same model: it runs faster (290
against 201 tok/s), it serves twice the context (262,144 against 131,072),
and *"its general strengths are clear"*. The model policy is
uncensored-preferred, stock allowed
([DECISIONS-2026-11-25 §7](DECISIONS-2026-11-25.md#7-sc117s-abliterated-inkling-2-mini-is-the-rtx-5090-default));
this build is abliterated, so the policy is met as it was by the previous
default.

**Evidence.** Both rows are arm T2's switches at one stream on harness 11,
on the same rig and tree (`fc54c246`), driven from the rig's eval-host
container, single seed each.

| | Qwen4-35B-A3B abliterated, Mix-33G (new default) | Inkling 2 Mini SC117 abliterated (previous default) |
|---|---|---|
| Board row | `Q4-T2-H11` (2026-12-08) | `INK-T2-SC117-H11` (2026-12-10) |
| Passed, raw | 54/71 | 51/71 |
| Passed, scored | 54/71 (2 contaminated fails excluded) | 51/71 (0 excluded) |
| SCORE | 78.0 | 76.8 |
| Problem-solving / language breadth | 78.5 / 76.4 | 75.4 / 81.0 |
| First reading (harness 9) | `Q4-T2`: 54 raw, 53 scored, SCORE 75.8 | `INK-T2-SC117`: 51/71, SCORE 75.3 |
| Seed replicate | `Q4-T2-S1`: 57/71, SCORE 81.6 | none of this pack |
| Units lost to infrastructure | 0 | 0 |
| Mean unit time | 196 s | 237 s |
| Engine | llama.cpp v1.1.1 (`1579b025`), MTP draft 2, f16 KV | Basalt v0.5.7, DSpark, fp8 KV |
| Weights | one GGUF, 33.1 GB, downloaded and verified | a 19.6 GB pack, built offline from three pinned downloads |
| Served context | 262,144 | 262,144 |
| Decode, one stream | 290 tok/s at the gate (code 295, prose 273) | 419 / 344 tok/s code / prose at the gate; 457 over the arm's replies (2026-11-25) |
| Card peak during the arm | 29,560 MiB | 24,336 MiB |

- **The suite does not separate the two models.** 54 against 51 raw is a gap
  of 3; same-setup reruns differ by about 4 units
  ([HARNESS_NOTES.md](../HARNESS_NOTES.md)). Unit by unit (computed from the
  two committed result files with `evals/v5_board.py`'s merge): 48 pass in
  both, 6 pass on Qwen4 only (`122_gemm_blocked_e`, `163_bigint_divmod_e`
  and `_f`, `168_linearizability_kv_a` and `_b`, `176_intermittent_500s_a`),
  3 on Inkling only (`122_gemm_blocked_a`, `126_hmac_scratch`,
  `158_karatsuba_bytes_c`). The decision does not rest on this difference.
- **The Qwen4 GGUF readings agree with each other.** Seven readings of the
  model's GGUF builds at this budget are 53 to 57 raw
  ([report §6b to §6f](V5_QWEN4_RTX5090-2026-12-06.md)); this build's harness
  11 rerun moved 8 units against its first reading (4 gained, 4 lost).
- **The Strata engine build is not the default.** SC117's Strata Balanced
  pack on the Strata engine read 47/71 raw, 44 scored, SCORE 68.3
  (`Q4ST-T2-H11`), below every GGUF reading by 6 or more, and was not faster
  end to end.
- **The engine is the pinned one.** `scripts/llama.cpp.ref` names the commit
  the rows ran (`1579b025`, v1.1.1), so no engine pin moves with this
  decision.

**What it costs.**

- **Speed.** About a third slower per token than the previous default: 290
  tok/s against roughly 420 to 460 at one stream. Over the arm the units did
  not take longer (mean 196 s against 237 s), because fewer tokens were
  generated per unit; a long single reply is where the difference shows.
- **Card headroom.** The measured peak is 29,560 MiB (29,562 on the seed
  replicate) against the rule for this card, never past 30 of 32 GB (the
  eval gate's limit is 30,000 MiB): about 440 MiB of margin. Inkling peaked
  at 24,336 MiB. A soak under the guard was proposed before the switch;
  **Max waived it.** Nothing else may hold the card while this model serves,
  and `-c`, the draft length and the slot count stay as measured.
- **The shipped launch is not byte for byte the measured one.** The rows ran
  a bare `llama-server` command. The serve script goes through `serve.sh`,
  which adds `--kv-unified`, `--metrics`, a host-RAM prompt cache sized from
  the host (`--cache-ram`; the measured launch ran the 8,192 MiB default),
  its own host, port and key handling, and names the KV type (`-ctk f16`,
  the measured default, because `serve.sh` defaults to q4_0). The script's
  header lists every difference. Its card peak was read at the switch: see
  "Applied" below.
- **A 33.1 GB download** in place of a pack built locally, and no
  `--reasoning-budget` in the script (the measured launch passed none; the
  other Qwen serve scripts pass 20480).
- **One stream.** MTP serves one slot on llama.cpp, as Qwen3.8 MTP does;
  Basalt also served one.

**What changes in the repo.**

- `evals/boards/v5/board.json` `defaults`: `rtx5090` names `Q4-T2-H11` and
  `qwen4-best` since 2026-12-14; `INK-T2-SC117-H11` joins `previous` as the
  rollback, ahead of `INK-T2-STOCK` and `Q38U-T2`.
- `scripts/serve-qwen4-35b-a3b-abl-mix33g.sh` and its
  `scripts/weights.registry` row (sha256 `3f21677a…`, 33,102,024,960 bytes).
- `scripts/engine.sh use default` on an RTX 5090 writes
  `INFERENCE_BACKEND=llama` and `SERVE_SCRIPT=serve-qwen4-35b-a3b-abl-mix33g.sh`,
  removes Basalt's keys, refuses when the weight is not on the box, and
  names `AGENT_PROFILE=qwen4-best` for the operator to set.
  `ob_engine_default` returns `llama` for every rig; Basalt is reached by
  name, and `inkling2-mini-sc117` stays its default profile.
- `AGENT_PROFILE=qwen4-best`: a fourth name for the T2 switch table
  (`scripts/lib/conf.sh`).
- **Unchanged:** an unset `openbeast.conf` still launches Qwen3.8 27B
  Uncensored MTP Q5 (`serve-qwen38-27b-uncensored-mtp-q5.sh`), and
  `bootstrap.sh` still downloads that weight. A fresh install does not have
  a 33 GB file; the 5090 default is a second step
  ([INSTALL.md](../INSTALL.md#rtx-5090-the-default-model-qwen4-35b-a3b-abliterated-mix-33g-on-llamacpp)).

**Alternatives and why they lost.** *Stay on Inkling 2 Mini SC117:* faster,
5 GB more headroom, and level on the suite; Max chose Qwen4 for its general
strengths, and Inkling stays one command away. *SC117's UD-Q5_K_XL GGUF of
Qwen4 (`Q4Q5-T2-H11`, 55/71, SCORE 76.7):* level on the suite, 201 tok/s and
131,072 context, a card peak of 29,256 MiB on its first arm. *SC117's
UD-Q8_K_XL (`Q4Q8-T2`, 53 raw):* experts in system RAM, 102 tok/s. *The
stock Unsloth Q5 (`Q4Q5S-T2`, 54/71):* level, and stock where an abliterated
build is available. *SC117's Strata Balanced pack on Strata
(`Q4ST-T2-H11`):* 7 units lower. *A soak first:* waived, above.

**Rollback.** Offline and immediate, the packs and the Basalt build stay on
disk:

```bash
cd ~/Documents/openbeast
sed -i 's/^AGENT_PROFILE=.*/AGENT_PROFILE=inkling-best/' openbeast.conf
scripts/engine.sh use basalt --profile inkling2-mini-sc117   # the previous default, and the speed profile
```

The stock pack is `scripts/engine.sh use basalt --profile inkling2-mini-stock`;
Qwen3.8 is `scripts/engine.sh use llama --serve-script serve-qwen38-27b-uncensored-mtp-q5.sh`
with `AGENT_PROFILE=qwen38-best`
([MODELS.md](../MODELS.md#switching-the-rtx-5090-to-its-default-and-back)).

**Applied (2026-12-14 21:10 PST).** The reference rig serves Qwen4-35B-A3B
abliterated Mix-33G on llama.cpp v1.1.1 (1579b025) at 262,144 context
through `scripts/serve-qwen4-35b-a3b-abl-mix33g.sh` with `-ub 128` (PR #434),
`AGENT_PROFILE=qwen4-best`. The live checkout was fast-forwarded from
ec80cb63 to 5d75f231. Conformance: PASS. Healthcheck: all 10 services
healthy.

What happened first. Started at llama-server's default micro-batch, the
launch reached 30,038 MiB while loading, past the 30,000 MiB rule for this
card, and a guard stopped it. The bake-off's own bare command did the same,
and the desktop session holds about 900 MiB of the card. Measured under the
guard at 262,144 context with one 256,033-token prompt:

| Micro-batch | Peak | Prompt | Decode |
|---|---|---|---|
| `-ub 256` | 29,784 MiB | 5,702 tok/s | 175 to 186 tok/s |
| `-ub 128` | 29,604 MiB | 4,353 tok/s | 175 to 186 tok/s |

`-ub 128` shipped for the wider margin. Live after the switch, the same
prompt through the stack: peak 29,616 MiB (384 MiB under the 30,000 MiB
limit), prompt 4,354 tok/s, decode 173 tok/s; a short prompt decoded at 309
tok/s. So the 29,560 MiB read as the peak during the arm, and the "about 440
MiB of margin" above, understated the load spike: the margin of the live
launch is 384 MiB, and it holds only with nothing else on the card.
