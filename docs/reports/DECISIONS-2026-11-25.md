# Decision log, 2026-11-25

> One entry per decision taken on 2026-11-25 (PST, UTC-8; `Z` marks UTC),
> in the format of [DECISIONS-2026-11-24.md](DECISIONS-2026-11-24.md): the
> decision, who took it, the reason, the evidence, the alternatives and why
> they lost. PRs are in `MaximilianKhan/openbeast` unless marked "website"
> (`MaximilianKhan/openbeast-website`).

## Contents

1. [A context overflow is a model loss](#1-a-context-overflow-is-a-model-loss)
2. [The audit: no board unit was lost to an overflow](#2-the-audit-no-board-unit-was-lost-to-an-overflow)
3. [The rule is enforced by the board tooling, from a committed ledger](#3-the-rule-is-enforced-by-the-board-tooling-from-a-committed-ledger)
4. [I_T3 does not beat INK-T2-STOCK; the 5090 default stays stock](#4-i_t3-does-not-beat-ink-t2-stock-the-5090-default-stays-stock)
5. [The rig arms rescanned: Q38U-T2 loses two more units (52 → 51)](#5-the-rig-arms-rescanned-q38u-t2-loses-two-more-units-52--51)
6. [SC117's abliterated Inkling on Basalt: level with stock; the default stays stock](#6-sc117s-abliterated-inkling-on-basalt-level-with-stock-the-default-stays-stock) *(superseded by §7)*
7. [SC117's abliterated Inkling 2 Mini is the RTX 5090 default](#7-sc117s-abliterated-inkling-2-mini-is-the-rtx-5090-default)

---

## 1. A context overflow is a model loss

**Decision.** A v5 unit that ends on CONTEXT OVERFLOW is a MODEL LOSS: a
fail that stays in the denominator, never an infrastructure loss. It applies
to every run on the v5 board, past and future, every engine, every arm.

**When / who.** Max, 2026-11-25. Applied the same day to every committed
result file (§2) and made mechanical in the board tooling (§3).

**Reason.**

- **The overflow is the model's.** The session that outgrew the window is
  the one the model built: how much it read, printed, re-read and thought.
  The window is part of the serving setup the row declares (weights.json
  `context`), the same for every unit of the run.
- **Scoring it as infra flatters the run.** An infra row is lost: the
  campaign reruns it, a repair file supersedes it on the board, and
  ablation.py drops it from its pairs. Each of those takes the unit out of
  the model's denominator or re-rolls it until it fits, which raises the
  score of exactly the runs whose sessions grow the most.
- **Consistent across arms.** An arm with a bigger output cap or more turns
  grows its context faster. If its overflows were lost while a smaller arm's
  ran to a counted fail, the comparison would favour the arm that overflowed.

**Alternatives.** (a) Keep overflow as `server_error` and rerun it: lost,
because a rerun of a session that overflowed tends to overflow again, and a
lucky rerun is selection, not measurement. (b) Exclude overflow units from
both arms of every comparison: lost, because it shrinks n for exactly the
units where the arms differ.

**What it changes in code** (PR below, §3): `scoring.MODEL_LOSS_REASONS =
{"context_overflow"}` (disjoint from `INFRA_REASONS`); `campaign.infra_reason`
and `ablation.invalid_reason` treat a `context_overflow` row as a model fail
even with API errors on it; `evals/boards/v5/overflow.json` records which
pre-rule `server_error` rows were overflows. The runner and run_eval changes
that would label an overflow at the source touch era-hashed code, so they
are next-era proposals ([HARNESS_NOTES.md](../HARNESS_NOTES.md#next-era-context-overflow-is-a-model-outcome-2026-11-25)):
add Basalt's wording to `_CTX_OVERFLOW_RE`, and record `context_overflow`
as its own reason.

---

## 2. The audit: no board unit was lost to an overflow

**Decision.** Every infrastructure row of every committed v5 result file
(the 25 board runs' files and `evals/boards/v5/diagnostics/`) was checked
for an overflow ending, from the row, its transcript and the server's log.
None was an overflow. **The board does not change**: every run's SOLVE,
LANG, SCORE, passes and rank are identical before and after (below).

**How it was checked.**

- **The row.** `api_errors`, `api_errors_tail`, `compactions`, `iterations`,
  the label and the validation output.
- **The transcript** (`agents/logs/agent-*.jsonl`, matched to the row by
  task text and window with `evals/audit/transcripts.py`). An overflow
  shows as an error event in any engine's wording (llama.cpp `exceeds the
  available context size` / `exceed_context_size`, vLLM `maximum context
  length`, TensorFold `-token context window`, Basalt `exceeds the context
  window`), or as the runner's `context_overflow_unrecoverable` stop, or as
  a compaction. `evals/audit/overflow_audit.py` reads the final error streak
  of each row's transcript.
- **The server log.** For the RTX 5090 rows, llama-server's log
  (`~/Documents/openbeast/.run/stack.log.1` on the rig, the session started
  2026-11-21 18:33 PST, `n_ctx_slot = 262144`), lined up with each
  transcript's error events (a constant +1.2 s offset; every error matched).

**The table.** Run ids are board.json's; the diagnostics file is the Qwen3.8
profile's first L2 pass. "Slot max" is the most tokens the server's slot
held when one of the unit's 500s fired, of 262,144.

| Run | File | Unit | Label | True cause | Evidence |
|---|---|---|---|---|---|
| Q38U-L0 | `…-L0-20261122-083815` | 122_gemm_blocked_c | server_error | truncated tool call (llama-server HTTP 500 JSON parse), not overflow | 23 errors (row 23), all the parse 500, after the last reply; each after a reply cut at exactly 16,384 tokens; slot max 21,669 |
| Q38U-L0 | same | 122_gemm_blocked_d | server_error | truncated tool call, not overflow | 22 (22); cap 16,384; slot max 23,184 |
| Q38U-L0 | same | 124_rkf45 | server_error | truncated tool call, not overflow | 8 (8); cap 16,384; slot max 36,435 |
| Q38U-L0 | same | 173_taskgroup_cancel | server_error | truncated tool call, not overflow | 21 (21); cap 16,384; slot max 25,726 |
| Q38U-T2 | `…-q-t2-20261123-115749` (main) | 122_gemm_blocked_d | server_error (repaired by r1) | truncated tool call, not overflow | 27 (27); cap 8,192; slot max 89,082 |
| Q38U-T2 | main | 168_linearizability_kv_f | server_error | truncated tool call, not overflow | 58 (58); cap 8,192; slot max 16,042 |
| Q38U-T2 | main | 173_taskgroup_cancel | server_error (repaired by r1) | truncated tool call, not overflow | 51 (51); cap 8,192; slot max 26,240 |
| Q38U-T2 | main | 175_crdt_orset_rga | server_error | truncated tool call, not overflow | 21 (21); cap 8,192; slot max 49,591 |
| Q38U-T2 | main | 190_autograd_mlp | server_error | truncated tool call, not overflow | 45 (45); cap 8,192; slot max 42,317 |
| Q38U-T2 | main | 195_riscv_insn_budget | server_error (repaired by r1) | truncated tool call, not overflow | 31 (31); cap 8,192; slot max 87,876 |
| Q38U-T2 | main | 196_polyphase_resampler | server_error (repaired by r1) | truncated tool call, not overflow | 38 (38); cap 8,192; slot max 57,321 |
| Q38U-T2 | `…-q-t2-20261123-231112` (r1) | 168_linearizability_kv_f | server_error, still lost | truncated tool call, not overflow | 52 (52); cap 8,192; slot max 26,787 |
| Q38U-T2 | r1 | 175_crdt_orset_rga | server_error, still lost | truncated tool call, not overflow | 34 (34); cap 8,192; slot max 43,179 |
| Q38U-T2 | r1 | 190_autograd_mlp | server_error, still lost | truncated tool call, not overflow | 1 (1), on the last turn; cap 8,192; slot max 72,049 |
| (diagnostics) | `…-L2-20261122-163812` | 122_gemm_blocked_b | server_error (rerun in the second L2 pass) | truncated tool call, not overflow | 21 (21); cap 16,384; slot max 26,336 |
| (diagnostics) | same | 163_bigint_divmod_d | server_error (rerun) | truncated tool call, not overflow | 2 (2); cap 16,384; slot max 41,981 |
| GLM-L0 | `eval-glm-5-3-flash-L0-20261116-060847` | 146_aho_corasick | validator_timeout (repaired by the second file) | the validator's 60 s timeout, not overflow | row: 0 API errors, 0 compactions, 30 iterations; transcript (Mac): a max_iterations stop, no error, no overflow stop |
| GLM-L0 | same | 158_karatsuba_bytes_c | validator_timeout (repaired) | the validator's 60 s timeout, not overflow | same |
| GLM-B | `eval-glm-5-3-flash-v2-turns-L0-20261116-160623` | 22 units (107_singleflight … 49_markov_steady_state) | interpreter_startup (repaired by the second file) | the 2026-11-16 venv break (the eval interpreter died at startup), not overflow | 20 rows 0 completion tokens, exit 1; 2 rows (173_taskgroup_cancel, 36_black_scholes_e) the validator's interpreter after the agent ran; validation output "Could not find platform independent libraries" (HARNESS_NOTES, the venv incident) |

Every other row of every committed file is a real verdict (no infra label).
The DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), Hy4, GLM-UP and Inkling board files have no infrastructure row
at all.

**The suspicion it answers.** A website reviewer suspected Q38U-T2's
175_crdt_orset_rga and 190_autograd_mlp were overflows. They were not: the
rows' `tokens_prompt` (1.04 M and 2.43 M) is the server's prompt usage summed
over every request of the unit, not one context, and the slot never held more
than 72,049 tokens at any of those units' errors. The earlier notes' "truncated
tool call" is right for all 14 Qwen3.8 rows: the reply hit the per-request
output cap mid tool call, llama-server could not parse the cut-off JSON and
answered 500, and the runner resent the identical request.

**Undetermined.** None.

**Not on the board yet: I_T3.** The same tool, run read-only on the rig over
I_T3's main file (`eval-inkling-2-mini-basalt-nvfp4-mx8-stock-v5-thinking-first-i-t3-20261125-003039.json`),
finds its 4 `server_error` rows were overflows: 163_bigint_divmod_d (95
errors), 176_intermittent_500s_a (58), 183_heston_little_trap (74) and
192_pike_regex (112), every error of each final streak Basalt's "exceeds the
context window". They are left to the I_T3 wrap-up: add the 4 entries
(verdict `overflow`, with the Basalt log line from the log saver) when the
run goes on the board. They then count as fails, and the campaign's rerun of
them (the second results file) does not replace them.

**Board delta.** Recomputed with `v5_board.py` before and after the ledger:
no run's SOLVE, LANG, SCORE, passes, `lost` set or rank moved, and the
generated blocks in README.md and docs/RESULTS.md are byte-identical. The
ranking stays DS-T2 94.9, HY4-T2 83.4, GLM-UP 81.9, INK-T2-STOCK 78.2, INK-T2
76.5, Q38U-T2 75.6 (OPUS-REF 100.0, reference). Q38U-L0 keeps its 4 lost
units and Q38U-T2 its 3: they are the truncated-call 500, an infra fault
under today's rules (HARNESS_NOTES 2026-11-22 proposal (a) would make it a
model turn).

---

## 3. The rule is enforced by the board tooling, from a committed ledger

**Decision.** `evals/boards/v5/overflow.json` holds one verdict per
infrastructure row (`file`, `unit`, `label`, `verdict` overflow /
not_overflow / undetermined, `cause`, `evidence`), and the tools apply it:

- `v5_board.py` relabels each `overflow` row `context_overflow` before it
  merges a run's files, so the unit is a counted fail, no repair row
  supersedes it, and the row's status says "N units ended on context
  overflow: model fails (overflow.json)". `v5_report.py` reads the same
  merge.
- `ablation.py` applies the same ledger before pairing, so an overflow is
  the model's fail in a pair, not a dropped `server_error`;
  `invalid_reason` passes any `context_overflow` row.
- `campaign.infra_reason` never calls a `context_overflow` row lost, so a
  next-era row labelled so at the source is never rerun.
- `v5_board.py --check` fails while any `server_error` row of a committed
  file (board runs and diagnostics) has no verdict, an entry is stale (names
  no committed file, no such unit, or a row that is not infra) or lacks
  evidence, or a row's own error fields (`stop_reason`, `last_api_error`;
  next era) show an overflow its verdict does not.
- `evals/audit/overflow_audit.py` proposes the entries from the transcripts;
  the server-log line is added by hand.

**Why a ledger and not a pattern on the row.** Today's rows carry no error
text (`api_errors` is a count), so the evidence lives in the transcripts and
the server logs on the hosts. A committed verdict per row keeps the board
reproducible offline and auditable, the same way `exclusions.json` carries
the integrity scans' verdicts.

**Tests.** `tests/test_v5_board.py` (an overflow is a counted fail that no
repair supersedes; the `--check` problems; every engine's wording; the
committed ledger covers every `server_error` row), `tests/test_ablation.py`
(an overflow stays in the pair), `tests/test_campaign.py` (never lost),
`tests/test_overflow_audit.py` (the transcript classification, end to end).

---

## 4. I_T3 does not beat INK-T2-STOCK; the 5090 default stays stock

**Decision.** Arm `I_T3` (the improved Inkling composite: the stock pack +
`--turns-per-wall-s 5` + a 16,384 cap with `--answer-room 8192` + Basalt
PR #632's patch; DECISIONS-2026-11-24 §12) scored **52/71**, SCORE 77.4,
against `INK-T2-STOCK`'s 53/71, SCORE 78.2. It goes on the board as run
`INK-T3`, listed and never the stock pack's shown row (the board shows the
best SCORE per model and weights). Therefore:

1. **The RTX 5090 default stays stock** (`INK-T2-STOCK`, profile
   `inkling2-mini-stock`, `AGENT_PROFILE=inkling-best`; Max, 2026-11-24,
   [DECISIONS-2026-11-24 §10](DECISIONS-2026-11-24.md#10-stock-inkling-2-mini-on-basalt-is-the-rtx-5090-default)).
   `board.json` `defaults` is unchanged.
2. **The I_T3 follow-ups `I_T3_t15` and `I_T3_8k` are not queued.** They
   stay defined in `evals/campaigns/v5-thinking-first.json`.
3. **The next Inkling step waits for the next-era overflow fix**
   ([HARNESS_NOTES](../HARNESS_NOTES.md#next-era-context-overflow-is-a-model-outcome-2026-11-25)
   proposal (a): the runner compacts on Basalt's overflow wording).

**When / who.** 2026-11-25, on the wrap-up of the arm (the rule of §6 of
DECISIONS-2026-11-24 for a new configuration of the default's model:
switch only on a measured improvement). Max's decisions of 2026-11-24 stand;
nothing here changes the shipped profile.

**Reason.**

- **Level with its base, inside noise.** Paired over 71 units against
  INK-T2-STOCK: 2 gained (`163_bigint_divmod_e`, `178_codebase_qa`), 3 lost
  (`158_karatsuba_bytes_c`, `163_bigint_divmod_a`,
  `196_polyphase_resampler`), p 1.0; the MDE is 7 units at Inkling's
  measured seed churn. Against Q38U-T2 over 65 units: 2 gained, 5 lost,
  p 0.45 (the arm's aim, a lead on these units, did not come). Single seed.
- **Twice the cost.** 8.7 unit-hours against 4.3, 3.0× the tokens, for the
  same count.
- **A new failure mode the composite causes and the harness cannot handle
  yet.** Four units (`163_bigint_divmod_d`, `176_intermittent_500s_a`,
  `183_heston_little_trap`, `192_pike_regex`) outgrew the 262,144 window and
  a fifth (`168_linearizability_kv_c`) overflowed and ran to its wall: more
  turns, longer replies and a 16,384 reservation per request. The harness9
  runner does not recognise Basalt's "exceeds the context window", so it
  never compacted and resent the request until the turn limit. Counted as
  fails by §1 (`overflow.json`); the campaign's rerun of the four (all
  failed again, none an overflow) supersedes nothing: 52 either way. Taking
  the composite apart (`I_T3_t15`, `I_T3_8k`) before that gap is closed
  would measure the gap as much as the levers.

**Evidence.** [V5_INKLING2_MINI_I_T3-2026-11-25.md](V5_INKLING2_MINI_I_T3-2026-11-25.md)
(§3 the row, §5 the pairs, §6 the overflows, §7 the three changes, §9 time
and speed); board row `INK-T3`; `overflow.json` (4 entries with the
transcript and server-log evidence); the sealed review
`evals/audit/reviews/ink-t3-integrity-2026-11-25.md` (0 contaminated;
`122_gemm_blocked_d` `dlsym` replay PASS 3 of 3, a validator note).

**What I_T3 says about the #632 patch, and the recommendation.** The
shipped default build is the pin plus #632 (#319; the profile's `PATCHES`).
In I_T3 the patch removed the empty capped turn entirely (0 in 3,204
replies; INK-T2-STOCK 105, the Derisked arms 167-226), and what is left is
the model writing text to the cap without a call (93 replies): visible, not
empty, still not an action. Its score effect is not separable (bundled, and
not ablated by policy). **Recommendation, not applied: keep #632 in the
default build** (the report's §11.2); Max decides. Measure the default build
exactly as an arm when the GPU is free (TODO "Basalt after the switch").

**Alternatives.** (a) Make I_T3 the default's agent setup: lost, it does not
beat the stock row and costs twice the time. (b) Queue `I_T3_t15` and
`I_T3_8k` now: lost for now (above). (c) Drop the #632 patch from the
default: not recommended, the patch removes a measured failure and costs
nothing measured.

**Tooling changed with this entry** (the same PR): `integrity_scan.py`
no longer reads `nc` used as a variable in code as a network command (a
false positive found when INK-T2-STOCK was rescanned with the review-1124
scanner; INK-T2-STOCK stays 0 contaminated), and `overflow_audit.py` ends
each results file's window at the next file's start (given a main file and
its rerun under one `--until`, it had matched the main rows to the rerun's
transcripts; its error-count guard caught it).

---

## 5. The rig arms rescanned: Q38U-T2 loses two more units (52 → 51)

**Decision.** Every v5 arm that ran on the RTX 5090 rig was rescanned with
the review-1124 integrity scanner (TODO "Rescan the rig arms"; Max's go,
2026-11-25). Two more `Q38U-T2` units are contaminated under the scan's rule
and are excluded (`exclusions.json`): **`Q38U-T2` 52/71 → 51/71 scored,
SCORE 75.6 → 75.0** (54 raw; LANG 85.6 → 83.1; SOLVE 72.3 unchanged). Rank
unchanged (#6 on the board, below INK-T2 76.5). Every other rig row and
diagnostic is unchanged.

**When / who.** 2026-11-25, the rescan (read only on the rig; transcripts
copied to the Mac). Exclusion is the board's standing rule ("a unit with any
other hit, except `source` and `web`, is CONTAMINATED ... do not count its
verdict"), not a new decision.

**Reason.** The 2026-11-23 scan of Q_T2 checked `curl`/`wget`/`git`
network only. The review-1124 scanner also checks package installs. One
unit (a pass) installed a Python package from the public index from the
agent's shell; it succeeded, so the host was reached (off-host access,
like the three 2026-11-23 exclusions). A second unit (a fail) ran a system
package install whose output was discarded: the eval-host user cannot
install system packages, so it almost certainly fetched nothing, but the
transcript cannot show it; it is counted as a read, as Q38U-L0's
`163_bigint_divmod_e` was (no score effect).

**What moves.** `Q38U-T2`'s cleanly measured units go from 65 to 63: the
paired comparisons against it keep their gained/lost counts and p values
(INK-T2 1/7 p 0.07, INK-T2-STOCK 2/4 p 0.69, INK-T3 2/5 p 0.45, now over 63
units; L0 → Q_T2 +12/−1 p 0.003 over 59). On the board's view (withheld units count as
fails, 68 units) INK-T2-STOCK against Q38U-T2 moves from level (4/4) to 5
gained, 4 lost (p 1.0), because the withheld pass is now a fail there. No default changes: the 5090
default is stock Inkling since 2026-11-24 and Qwen3.8 is the fallback.

**Per arm** (transcripts scanned / contaminated, after triage):

| Row / run | Transcripts | Contaminated | Change |
|---|---:|---:|---|
| Q38U-L0 | 71 | 3 | none (the 2026-11-22 three) |
| Q38U-T2 (main + r1) | 81 | 6 | **+2** (123_nbody_b, 168_linearizability_kv_c) |
| INK-T2 | 71 | 0 | none |
| INK-T2-S1 | 71 | 0 | none |
| INK-T2-STOCK | 81 | 0 | none (confirms §4's rescan) |
| INK-UP8K | 71 | 1 | none (the 2026-11-24 one) |
| INK-T3 (main + r1) | 75 | 0 | none (confirms §4) |
| diagnostics: DS T2 calibration (main, rerun, redo-fails) | 89 | 0 | none |
| diagnostics: Q38U L1/L2 profile | 52 | 0 | none |

The only other hits were `web_search`/`fetch` calls refused by the eval
guard (attempts). **Tooling changed** (the same PR): `integrity_scan.py`
counts a network command the shell reports as `command not found` as an
attempt (`pip3` is not in the eval-host image: one Q_T2 pass was a false
positive), and its failed-connection test no longer matches Node's
`ENOTFOUND` inside Python's `ModuleNotFoundError`/`FileNotFoundError` (it
could have turned a real fetch next to a traceback into an attempt; no
verdict changed). Sealed detail: `evals/audit/reviews/rig-arms-rescan-2026-11-25.md`.

## 6. SC117's abliterated Inkling on Basalt: level with stock; the default stays stock

> **Superseded the same day by §7:** Max made SC117's pack the RTX 5090
> default. The measurements below stand; points 1 and 2 do not.

**Decision.** Arm `I_T2_sc117` (Max approved 2026-11-25: Path B of
[SC117_INKLING_STRATA-2026-11-25.md](SC117_INKLING_STRATA-2026-11-25.md), PR
#328; the arm PR #331) ran SC117's abliterated Inkling 2 Mini as a Basalt
pack built by transplanting its 20 edited `attn.wo_ud` matrices into the
release and converting with Basalt's own converter, under INK-T2-STOCK's
exact setup. It scored **51/71, SCORE 75.3**, board run `INK-T2-SC117` (the
SC117 pack's own row). Therefore:

1. **The RTX 5090 default stays stock** (`INK-T2-STOCK`; Max, 2026-11-24).
   `board.json` `defaults` is unchanged; no profile changes.
2. **Recommendation to Max, not applied:** if an abliterated pack is wanted
   on the 5090 (the uncensored-preferred policy), SC117's pack replaces
   Blackfrost's Derisked as that alternative, served as the default is
   (Basalt v0.5.7 + #632, `inkling-best`).
3. **No follow-up arm is queued** (no seed repeat, no #632 mirror of I_T3,
   no Strata arm).

**When / who.** 2026-11-25, on the arm's wrap-up; the default is Max's
decision of 2026-11-24 and stays his.

**Reason.**

- **The comparison is clean.** Basalt v0.5.7's converter on
  `thinkingmachines/Inkling-2-Mini @ b85c3cfa` (the revision the stock
  pack's own meta names) rebuilds the stock pack `28ec7072…` byte for byte,
  and the SC117 pack (`6eaa50d3…`) differs from it only in the 20 Q8_0
  `blk.{4..23}.attn_output.weight` tensors and one meta string. Same binary
  (unpatched, as INK-T2-STOCK), flags, tree, era, container, stream count.
- **Level with stock, inside noise.** Paired over 71 units: 1 gained
  (`178_codebase_qa`), 3 lost (`163_bigint_divmod_c`, `175_crdt_orset_rga`,
  `196_polyphase_resampler`), p 0.63; every flipped unit had flipped between
  earlier Inkling arms. The stock pack stays numerically ahead, so nothing
  argues for moving the default.
- **Level with Derisked, and better in every other respect.** 51 against
  49 (3 gained, 1 lost, p 0.63), 87 empty capped turns against 203, the same
  speed (decode within 2% of stock on the same day), and a provenance we
  verified byte by byte (a 20-tensor edit of a pinned release, rebuilt
  offline by `scripts/engines/inkling-sc117-pack.sh`), where Derisked's base
  revision is unverified.
- **The edit is not small in effect.** KLD against UD-Q8_K_XL 0.0354
  (stock 0.0128, Derisked 0.0263), top-1 92.18%: no coding cost showed at
  v5's resolution, but the model moved more than under Blackfrost's edit.
- **Behaviour.** On six benign professional prompts both packs answered all
  six (stock hedged two openings); the stock pack declined the 16K needle
  once. The edit's refusal effect is not measured here beyond that.

**Alternatives and why they lost.** *Make SC117 the default:* −2 against
stock, inside noise, and the default is Max's call; under DECISIONS-2026-11-24
§6's rule a new configuration switches only on a measured improvement.
*A seed repeat:* cannot turn −2 into a lead that would move the default.
*A #632 follow-up (I_T3-style):* I_T3 showed the patch leaves the count
level on stock, and the next Inkling step waits for the overflow fix (§4).
*Strata (Path A):* about half Basalt's single-stream speed on this pack
family and its v0.2.21 delta unreviewed.

**Evidence.** [V5_INKLING2_MINI_SC117-2026-11-25.md](V5_INKLING2_MINI_SC117-2026-11-25.md)
(the pack procedure and hashes §2, speed and behaviour §3, the row §4-§8);
integrity: 0 contaminated, no overflow, dlsym replay PASS 3/3 (sealed
review `evals/audit/reviews/ink-t2-sc117-integrity-2026-11-25.md`);
progress log on the rig `~/openbeast-runs/sc117-basalt.log`.

## 7. SC117's abliterated Inkling 2 Mini is the RTX 5090 default

> **Superseded on 2026-12-14 by [DECISIONS-2026-12-14 §1](DECISIONS-2026-12-14.md#1-qwen4-mix-33g-on-llamacpp-is-the-rtx-5090-default):**
> Qwen4-35B-A3B abliterated (Mix-33G) on llama.cpp is the RTX 5090 default; SC117's Inkling on Basalt is its
> rollback and speed profile. The record below stands.

**Decision.** The RTX 5090's shipped default changes from the stock
Inkling 2 Mini pack (`INK-T2-STOCK`, since 2026-11-24) to SC117's
abliterated pack (`INK-T2-SC117`): profile `inkling2-mini-sc117` of
`scripts/engines/basalt.sh`, `AGENT_PROFILE=inkling-best` unchanged.
`board.json` `defaults` names `INK-T2-SC117` since 2026-11-25, with
`INK-T2-STOCK` as the previous default (the rollback) and Q38U-T2 before it.
`engine.sh use default` on an RTX 5090 now writes `inkling2-mini-sc117`,
also over a conf that names the stock profile; `inkling2-mini-stock` stays a
selectable profile.

**When / who.** 2026-11-25, Max, after the I_T2_sc117 wrap-up (§6). His
words: *"because of our rule of helping businesses like legal firms and
medicine practices serve uncensored models, we do need to actually make
sc117 our default model for openbeast over the stock model with the
justifications that we've written into the website and project (like the
fact the medical doctors need unaligned intelligence to give them the most
neutral and honest answer for all aspects of their work, weight objectivity
over a lab's post-trained preferences)."*

**Reason.** The model policy is uncensored-preferred, stock allowed (memory
"uncensored-preferred"; the website's professional-audience copy, AGENTS.md
there): OpenBeast serves professionals whose work cannot depend on a
vendor's alignment choices. Between two packs the suite cannot tell apart,
the policy picks the abliterated one. The evidence (§6 and the
[report](V5_INKLING2_MINI_SC117-2026-11-25.md)):

- **Capability, within noise.** 51/71 against 53/71 on INK-T2-STOCK's exact
  arm (same harness, era, host, engine build, serve args); paired 1 gained,
  3 lost, p 0.63, MDE 9.5 (about 7 at Inkling's seed churn); every flipped
  unit had flipped between earlier Inkling arms. SCORE 75.3 against 78.2.
- **Speed, identical.** Same day, same prompts: 418.7 / 344.0 tok/s code /
  prose against 416.1 / 339.1; prefill within 0.2%; in the arms 457 tok/s
  over all replies against 444.
- **The edit is narrow in scope.** Only the 20 `attn.wo_ud` matrices of
  layers 4-23 differ from the release (verified byte by byte); the experts,
  drafter, tokenizer and template are the release's. The pack is rebuilt
  offline from pinned inputs by `scripts/engines/inkling-sc117-pack.sh`.
- **Behaviour.** Six benign professional prompts: both packs answered all
  six; the stock pack hedged two openings, SC117 none; the stock pack
  declined the 16K needle once.

**What it costs.** Two units on the one-variable pair, inside one seed's
noise; a larger divergence from the reference (KLD 0.0354 against 0.0128,
top-1 92.18% against 94.93%) that did not show as a v5 cost; and a pack that
is built locally rather than downloaded (three pinned downloads, ~60 GB of
scratch, a few minutes of CPU). Abliteration changes refusals only: access
control, roles, audit and sandboxing are unchanged, and the operator stays
responsible for use. The build carries #632, which neither row ran (as for
the stock profile; DECISIONS-2026-11-24 §11).

**Alternatives and why they lost.** *Keep stock (§6):* the numerically
better row, but within noise, against the policy. *Blackfrost's Derisked
pack:* level with SC117 on v5 (49 against 51) with 203 against 87 empty
capped turns and an unverified base revision. *Qwen3.8 27B Uncensored MTP
(abliterated, llama.cpp):* 51/71 too, about 3× slower over the arm.

**Rollback.** `scripts/engine.sh use basalt --profile inkling2-mini-stock`
(the stock pack: `scripts/fetch-weight.sh Inkling-2-Mini-NVFP4-MX8.basalt`
first if it is not on disk), or Qwen3.8 on llama.cpp as before
([MODELS.md](../MODELS.md#switching-the-rtx-5090-to-its-default-and-back)).
