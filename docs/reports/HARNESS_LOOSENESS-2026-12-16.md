# Is T2 too tight for the stronger models? Where its limits bind, and the looser arms (2026-12-16)

Max (2026-12-16): T2 may be too tight a harness for DeepSeek-V4.1-Flash-1214
(Mia EXL3 v3, 2.9 bpw) and for Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G
GGUF). The tight harnesses may have suited weaker models, while the stronger
ones may manage themselves well enough to need fewer restrictions. This
report reads the transcripts of the existing harness11 runs to find which T2
limit ends each failed unit, then picks looser arms to test the idea. The arms
are in `evals/campaigns/v5-thinking-first.json`. No era file changes.

T2's restrictions, for reference: thinking on, a per-reply cap of 8,192 tokens
(`OPENBEAST_AGENT_MAX_TOKENS`, which covers thinking, answer and tool call
together), the act nudge (a text message after the second reply in a row that
ran to the cap with no call), wall-scaled turns (one per 15 s of the base
wall, 60 on most v5 units) and `--wall-scale 2`. Not every T2 element
restricts. The capped-think recovery (the reasoning tail handed back after a
cut reply) and the assists (diagnostics, verify-done, env block, wall
warnings, packs) add information and stay on in every arm below.

## 1. Method

- Source: the results files on the board (`evals/boards/v5/`) and on the rig,
  and their transcripts in each run's tree (`agents/logs/`), matched with
  `evals/audit/transcripts.py`. The 5090 rows were read on the rig in UTC.
  Read-only, and no replay.
- Per unit: how it ended (wall: agent exit -1; turn limit: iterations at
  `max_iter`; own stop: exit 0 below the limit), the replies that ran to the
  cap with neither text nor a tool call ("empty capped") and their time, every
  act nudge and what the next reply did, and whether an empty capped reply's
  reasoning held a code draft (a code fence or a definition line). The
  reasoning text is logged in full on harness11; the harness9 rows have no
  reasoning text.
- One seed per row, as for every row on this board. Same-setup reruns differ
  by about 4 units.

## 2. DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), Spark pair

| Run | Pass | Fails ended by | Empty capped replies (all / in fails) | Their time, share of agent time (all / fails) | Act nudges, next reply made a call |
|---|---|---|---|---|---|
| T2, session caching on (DS1214-T2-H11-CACHE) | 62/71 | wall 7, turns 1, own stop 1 | 123 of 1,145 / 72 | 45% / 68% | 22 of 73 (30%) |
| T2, session caching off (DS1214-T2-H11) | 62/71 | wall 8, own stop 1 | 105 of 898 / 57 | 48% / 71% | 20 of 57 (35%) |
| T2_w8, caching off, partial (DS1214-T2-H11-W8) | 67/70 | turns 3 | 174 of 1,478 / 42 | 40% / 49% | 31 of 74 (42%) |
| T2_w8, caching on (DS1214-T2-H11-CACHE-W8, added 2026-12-16 after this report) | 63/71, 1 lost to infrastructure | turns 3, own stop 4 | 149 of 1,363 / 78 (3 more in the lost unit) | not computed | not computed |
| T2, DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on Mia's recipe v1.4.1 (DS1214D-T2-H11-CACHE-V141, added 2026-12-16 after this report; another model and recipe revision, not like-for-like) | 65/71 | wall 6 | 136 of 1,033 / 56 | not computed | not computed |

Every one of the 9 failed units in each T2 run had at least one empty capped
reply. In 7 of the caching-on fails, these replies used 1,646 to 3,306 s of the
3,600 s wall. Per unit, with the readings of the same unit elsewhere (PASS =
passed there):

| Unit (caching-on T2) | Ended by | Turns | Empty capped | T2 caching off | T2_w8 caching off |
|---|---|---|---|---|---|
| `122_gemm_blocked_a` | own stop | 9 | 1 | PASS | PASS |
| `168_linearizability_kv_b` | wall | 28 | 8 | fail, wall | PASS |
| `168_linearizability_kv_c` | wall | 12 | 10 (all 10 after turn 1; no file written) | fail, wall | PASS |
| `168_linearizability_kv_d` | wall | 19 | 6 | fail, wall | PASS |
| `168_linearizability_kv_e` | wall | 22 | 10 | fail, wall | fail, turns |
| `168_linearizability_kv_f` | turns | 60 | 12 | fail, wall | not measured |
| `173_taskgroup_cancel` | wall | 26 | 9 | fail, wall | PASS |
| `183_heston_little_trap` | wall | 29 | 10 | fail, wall | fail, turns |
| `192_pike_regex` | wall | 38 | 6 | PASS | PASS |

What binds, in order:

1. **The wall binds first, and replies that think to the cap are how it is
   spent.** At four times the wall (T2_w8) the caching-off reading gains 6
   and loses 1. No unit reaches the larger wall. The 3 fails left end on the
   turn limit.
2. **Once the wall is lifted, the cap uses up turns.** In T2_w8's three
   turn-limit fails, 42 of the 180 turns were empty capped replies
   (`183_heston_little_trap` 22 of 60, `168_linearizability_kv_e` 17 of 60).
   On DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) T2_w8 it was 88
   of 300 (`168_linearizability_kv_e`: 32 of 60).
3. **The cap cuts replies that were writing code.** 78 of the 123 empty
   capped replies (63%) held a code draft, and in 68 the draft was in the
   last 40% of the reasoning. Read by hand (`183`, `173`), the cut replies
   re-derive and re-verify one design. Several open with "I need to stop
   thinking and write code" and then think for 8,192 more tokens. The cap
   does not end those thinks with an action. It ends them with nothing, and
   the next reply starts over from a 6,000-character tail.
4. **The thinking-length distribution is censored, and its tail is heavy.**
   Replies that ended on their own: median 432 reasoning characters, p95
   11.4K, p99 23.0K (about 0.4K / 3.3K / 6.6K tokens at the 3.5 characters a
   token of the capped replies). Only 12 of those 1,014 replies reached 75%
   of the cap, against 123 at the cap. So the capped thinks are not the edge
   of one smooth distribution. They are a separate, long mode. A 16K cap would
   probably still cut most of them, which is why the arms use 32K.
5. **The act nudge mostly fails.** After a nudge, the next reply made a call
   30% of the time (22 of 73) and ran to the cap again 68% of the time. A
   rough comparison: after the first empty capped reply of a streak, where
   only the tail recovery and no nudge is sent, the next reply made a call 48%
   of the time (24 of 50). That comparison is biased, because nudges fire in
   longer stalls. DeepSeek-V4.1-Flash-1017's forced-act turn (DS-T2-FA-H11) made a
   call 33 times out of 33.

The prior to respect: on DeepSeek-V4.1-Flash-1017, at T2's wall, a 16,384 cap
scored below 8,192 in all three one-variable pairs (U 59 / U_8k 63, UP 62 /
UP_8k 65, UPA 59 / UPA_8k 62), because long thinks spent the wall. At 30 tokens
a second a 32,768 reply takes about 18 minutes. **At T2's wall the cap is the
wall's rationing device**, so a looser cap is tested where the wall no longer
binds (`T2_w8_c32`) as well as at T2's wall (`T2_c32`, expected to lose).

## 3. Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF), RTX 5090

| Run | Pass (raw) | Fails ended by | Empty capped replies (all / in fails) | Their share of agent time (all / fails) | Act nudges, next reply made a call | Cut tool calls (`tool_call_parse_error`) |
|---|---|---|---|---|---|---|
| Q4-T2-H11 | 54/71 | turns 14, own stop 3 | 141 of 2,148 / 89 | 31% / 38% | 26 of 84 (31%) | 8 |
| Q4-T2-X2 (2x turns, 2x wall) | 54/71 | turns 10, own stop 7 | 150 of 3,018 / 89 | 21% / 26% | 30 of 102 (29%) | 8 |
| Q4-T2-S1 (harness9, seed 1) | 56/71 | turns 13, own stop 2 | 157 of 1,384 / 122 | 29% / 39% | 30 of 97 (31%) | n/a |
| Q4Q5-T2-H11 (SC117 Q5 build) | 55/71 | turns 8, own stop 6, wall 2 | 251 of 1,854 / 165 | 45% / 59% | 32 of 181 (18%) | 5 |

- **The turn limit ends the fails, and turns do not convert them.** In
  Q4-T2-H11, 14 of 17 fails ended on turn 60 of 60, none on the wall (the
  longest took 1,109 s of 1,800). With 120 turns (Q4-T2-X2) the count is the
  same: 5 gained, 5 lost. The units that use their turns spend them in fast
  loops. The median reply has no reasoning at all (p90 1.5K characters), and
  the audits found loops that the repeat guard cannot see.
- **The cap binds on writes, not on time.** 91 of the 141 empty capped
  replies held a code draft, and every cut tool call in the audit was a
  `write_file`. This model drafts the file in its thinking, then writes it
  again in the call, so thinking plus file can exceed 8,192 tokens. On the
  5090 an 8,192 reply takes about 30 s, so a looser cap costs little time.
  The question is whether it saves turns and rewrites.
- **The nudge works about 30% of the time, as on DeepSeek.**
- In the 14 turn-limit fails, 82 of the 840 turns (9.8%) were empty capped
  replies, a third to a half of DeepSeek's T2_w8 share (23% on
  DeepSeek-V4.1-Flash-1214, 29% on DeepSeek-V4.1-Flash-1017). Expectation, stated before the arms run:
  loosening Qwen4's cap or nudge moves a few units at most. The test of the
  idea is whether it costs nothing. A gain larger than the 4-unit spread is
  not the expected outcome.

## 4. Arms (campaign file, this PR)

Each one-variable arm changes one switch against its base. The "loose" arms
are bundles. The cap is 32,768 and never 0 (uncapped): with no cap the runner's
client timeout drops to its 600 s floor, a Spark stream reaches that at about
16K tokens, and a timed-out eval turn is lost, not retried. At 32,768 the
timeout is 4,096 s. Forced act is off in T2 already (`OPENBEAST_AGENT_FORCE_ACT=0`
in `common`), so the `_nn` arms turn off both kinds of act prompt.

| Arm | Base | Change | Read against | ETA (unverified) | Rank (information per GPU-hour) |
|---|---|---|---|---|---|
| `Q4_T2` (control, re-run) | | today's serve: `-ub 64`, driver 620.73.04 | Q4-T2-H11 (54) | about 4 h (campaign says 11.5) | runs first on the rig |
| `Q4_T2_c32` | Q4_T2 | cap 8,192 to 32,768 | the control | 4 to 6 h | 1 |
| `Q4_T2_nn` | Q4_T2 | act nudge off | the control | about 4 h | 2 |
| `Q4_T2_c16` | Q4_T2 | cap 16,384 (the dose) | the control, c32 | about 4.5 h | 3 |
| `Q4_loose` | Q4_T2_x2 | cap 32,768 + nudge off, at 2x turns and wall | Q4-T2-X2 (54), the control | 6 to 10 h | 4 |
| `T2` (control on the new recipe) | | Mia's 1214 recipe v1.4.1 | | about 6 h | runs first on the Spark pair |
| `T2_w8_c32` | T2_w8 | cap 8,192 to 32,768 at four times the wall | T2_w8 caching on (DS1214-T2-H11-CACHE-W8, 63/71) | 13 to 20 h | 1 (the direct test, where the wall does not bind) |
| `T2_nn` | T2 | act nudge off | T2 | about 6 h | 2 |
| `T2_c32` | T2 | cap 32,768 at T2's wall | T2 | about 7 h (the wall bounds it) | 3 (1017's 16K pairs predict a loss) |
| `T2_loose` | T2_x2 | cap 32,768 + nudge off, 2x turns, 8x wall | T2_w8, T2_x2 | 16 to 24 h | 4 |

Optional on the Spark pair: `T2_x2` for DeepSeek-V4.1-Flash-1214, the base
that `T2_loose` needs as a pair (about 16 h). Not queued: a Qwen4 arm at a
speed-matched wall (Spark-equivalent wall, then four times that). That arm
would separate the model from its serving speed. It is a tightening arm, so
it is not in scope here.

Context: the Sparks serve a 524,288-token window. The largest per-request
prompt in the 120-turn DeepSeek rows is estimated at about 190K tokens (twice
the mean prompt per turn), so a 32K reply fits. The shared KV pool (786,432)
is a risk at four streams only if four long units peak at once. The 5090
window is 262,144 tokens, and Q4-T2-X2's longest unit is estimated near 250K,
so `Q4_loose` can meet the window. The runner compacts on llama.cpp's overflow
answer, and an overflow it cannot compact counts as a model loss.

## 5. Serving note: the 5090 serve at the 30,000 MiB line

On 2026-12-16 08:37 the serve used by Q4-T2-H11 and Q4-T2-X2 loaded at 30,400
to 30,660 MiB, where it had loaded at 29,278 on 2026-12-08. The llama.cpp
build is unchanged (2026-12-05). The rig now runs driver 620.73.04 on kernel
7.3. The VRAM gate refused every arm. With `-ub 128` (the default serve
script's setting since 2026-12-14), a 233K-token probe peaked at 29,984 MiB.
With `-ub 64` it peaked at 29,955 MiB, under the line but with little room
left. The arms run at `-ub 64`, and the guard ends any arm above 30,000 MiB
for three samples in a row. `-ub` changes prompt batching, not the weights or
the sampling, but it is a serving difference from Q4-T2-H11, so the queue
re-runs `Q4_T2` as its own control.

## 6. Open

- Patch 0086 in Mia's 1214 recipe v1.4.1 changes how a cut tool call comes
  back in non-streamed replies. It may interact with the harness11 cut-call
  rule, which is blind on TensorFold today ("Correction (2026-12-09)" in
  HARNESS_NOTES). It is being checked separately. Read the v1.4.1 `T2`
  control's cut-call counts before comparing any loose arm with the
  67f7fe4 rows. The first v1.4.1 reading (added after this report) is on
  DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated),
  DS1214D-T2-H11-CACHE-V141: 0 `tool_call_parse_error` events in 1,042
  turns, against 8 in DS1214-T2-H11-CACHE, as 0086 predicts. The stock
  1214 `T2` control on v1.4.1 has not run (its window ended without a
  `DONE:` line).
- No validator was replayed, and the per-reply token counts of the replies
  that ended on their own are estimated from reasoning characters.
