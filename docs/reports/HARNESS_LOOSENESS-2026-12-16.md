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
| T2_w8, caching off, partial (DS1214-T2-H11-W8) | 67/71 (70 units measured, 1 lost, a fail) | turns 3 | 174 of 1,478 / 42 | 40% / 49% | 31 of 74 (42%) |
| T2_w8, caching on (DS1214-T2-H11-CACHE-W8, added 2026-12-16 after this report) | 63/71, 1 lost to infrastructure | turns 3, own stop 4 | 149 of 1,363 / 78 (3 more in the lost unit) | not computed | not computed |
| T2, DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on Mia's recipe v1.4.1 (DS1214D-T2-H11-CACHE-V141, added 2026-12-16 after this report; another model and recipe revision, not like-for-like) | 65/71 | wall 6 | 136 of 1,033 / 56 | not computed | not computed |
| T2, the same DERISKED pack on Mia's recipe v1.4.2 (DS1214D-T2-H11-CACHE-V142, added 2026-12-17 after this report; the v1.4.1 to v1.4.2 comparability check: 1 gained, 3 lost against the row above, inside the spread of a repeat) | 63/71 | wall 7, turns 1 | 141 of 1,075 / 81 | not computed | 92 nudges sent; not computed |
| T2, the same DERISKED pack on Mia's recipe v1.5.2 (DS1214D-T2-H11-CACHE-V152, added 2026-12-21 after this report; the served recipe's reading and the base of the DERISKED `T2_nn` and `T2_loose` on v1.5.2: 4 gained, 4 lost against the v1.4.1 T2, inside the spread of a repeat) | 65/71 | wall 5, own stop 1 | 139 of 1,121 / 45 | not computed | 82 nudges sent; not computed |
| T2_nn, the same DERISKED pack on Mia's recipe v1.5.2 (DS1214D-T2NN-H11-CACHE-V152, added 2026-12-21 after this report; the v1.5.2 T2 above with the act nudge off: 2 gained, 4 lost against it, single seed, not separated from a redraw) | 63/71 | wall 6, own stop 2 | 148 of 1,160 / 52 | not computed | none sent (nudge off) |
| T2_loose, the same DERISKED pack on Mia's recipe v1.5.2 (DS1214D-T2LOOSE-H11-CACHE-V152, added 2026-12-23 after this report; the v1.5.2 T2 above at T2_x2's turns and wall, the cap at 32,768 and the nudge off, all at once: 6 gained, 4 lost against it, a budget reading; the cap here is 32,768, so its capped replies are four times as long as the 8,192 rows') | 67/71 | wall 1, turns 1, own stop 2 | 188 of 1,701 / 74 | 54% / 63% | none sent (nudge off) |
| T2, session caching on, Mia's recipe v1.4.2 (DS1214-T2-H11-CACHE-V142, added 2026-12-17 after this report; the stock pack's control for the arms of section 4 on v1.4.2: 2 gained, 1 lost against DS1214-T2-H11-CACHE, inside the spread of a repeat) | 63/71 | wall 8 | 141 of 1,140 / 68 | not computed | 84 nudges sent; not computed |
| T2_w8, the same DERISKED pack on Mia's recipe v1.4.2 (DS1214D-T2-H11-CACHE-V142-W8, added 2026-12-17 after this report; budget reading of the v1.4.2 T2 above, the same recipe: 4 gained, 0 lost, every gain a wall fail there) | 67/71 | turns 3, own stop 1 (turn 60 of 60) | 189 of 1,494 / 66 | not computed | 93 nudges sent; not computed |
| T2_w8, session caching on, Mia's recipe v1.4.2 (DS1214-T2-H11-CACHE-V142-W8, added 2026-12-18 after this report; budget reading of the stock v1.4.2 T2 above, the same recipe: 3 gained, 0 lost, every gain a wall fail there) | 66/71 | turns 3, own stop 2 (one as turn 60 of 60) | 212 of 1,404 / 71 | not computed | 119 nudges sent; not computed |
| T2_w8_c32, session caching on, Mia's recipe v1.4.2 (DS1214-T2-H11-CACHE-V142-W8-C32, added 2026-12-19 after this report; the T2_w8 above with the per-turn cap at 32,768: 2 gained, 4 lost against it, inside the spread of a repeat; a budget reading of the v1.4.2 T2) | 64/71 | wall 4 (14,400 s), turns 2, own stop 1 | 139 of 1,461 / 87 (at the 32,768 cap) | not computed | 72 nudges sent; not computed |
| T2, session caching on, Mia's recipe v1.4.5 (DS1214-T2-H11-CACHE-V145, added 2026-12-19 after this report; the stock pack's parity control on v1.4.5, the base of `T2_nn`, `T2_c32` and `T2_loose` there: 2 gained, 3 lost against the v1.4.2 T2, inside the spread of a repeat) | 62/71 | wall 7, own stop 2 | 145 of 1,078 / 78 | not computed | 91 nudges sent; not computed |
| T2_nn, session caching on, Mia's recipe v1.4.5 (DS1214-T2NN-H11-CACHE-V145, added 2026-12-19 after this report; the T2 above with the act nudge off: 3 gained, 0 lost against it, single seed, not separated from a redraw) | 65/71 | wall 6 | 156 of 1,048 / 57 | not computed | none sent (nudge off) |
| T2_c32, session caching on, Mia's recipe v1.4.5 (DS1214-T2C32-H11-CACHE-V145, added 2026-12-19 after this report; the v1.4.5 T2 above with the per-turn cap at 32,768: 2 gained, 6 lost against it, single seed; a budget reading of that T2) | 58/71 | wall 13 | 33 of 836 / 24 (at the 32,768 cap) | 32,752 s of 87,992 s of agent time (37%) / 25,096 s of 49,201 s (51%) | 7 nudges sent; not computed |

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
| Q4-T2-S1 (harness9, seed 1) | 57/71 (56 in the main pass, the columns' source; the rerun of its lost units added 1) | turns 13, own stop 2 | 157 of 1,384 / 122 | 29% / 39% | 30 of 97 (31%) | n/a |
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
| `T2` (control on the new recipe) | | Mia's 1214 recipe v1.4.1 (it ran on v1.4.2 on 2026-12-17: DS1214-T2-H11-CACHE-V142, 63/71; and on v1.4.5 on 2026-12-19, the base of the arms below there: DS1214-T2-H11-CACHE-V145, 62/71) | | about 6 h | runs first on the Spark pair |
| `T2_w8_c32` | T2_w8 | cap 8,192 to 32,768 at four times the wall | T2_w8 caching on (DS1214-T2-H11-CACHE-W8, 63/71; on v1.4.2 the same-recipe T2_w8 is DS1214-T2-H11-CACHE-V142-W8, 66/71, landed 2026-12-18) | 13 to 20 h (ran 18 h 54 min) | 1 (the direct test, where the wall does not bind); **done** 2026-12-19: DS1214-T2-H11-CACHE-V142-W8-C32, 64/71, 2 gained and 4 lost against T2_w8, 4 of 7 fails on the 14,400 s wall |
| `T2_nn` | T2 | act nudge off | T2 | about 6 h (ran 6 h 01 min) | 2; **done** 2026-12-19 on v1.4.5: DS1214-T2NN-H11-CACHE-V145, 65/71 (3 gained, 0 lost against the v1.4.5 T2); on the DERISKED pack and v1.5.2 2026-12-21: DS1214D-T2NN-H11-CACHE-V152, 63/71 (2 gained, 4 lost against the v1.5.2 T2) |
| `T2_c32` | T2 | cap 32,768 at T2's wall | T2 | about 7 h (the wall bounds it; ran 6 h 16 min) | 3 (1017's 16K pairs predict a loss); **done** 2026-12-19 on v1.4.5: DS1214-T2C32-H11-CACHE-V145, 58/71 (2 gained, 6 lost against the v1.4.5 T2; all 13 fails on the 3,600 s wall) |
| `T2_loose` | T2_x2 | cap 32,768 + nudge off, 2x turns, 8x wall | T2_w8, T2_x2 | 16 to 24 h (ran 24 h 11 min on the DERISKED pack) | 4; **done** 2026-12-23 on the DERISKED pack and v1.5.2: DS1214D-T2LOOSE-H11-CACHE-V152, 67/71 (6 gained, 4 lost against the v1.5.2 T2; a budget reading, never ranked). The stock pack's v1.4.5 one was interrupted at 15 h 27 min (63 of 66 finished units passed) and is not boarded (`docs/reports/LEFT-OFF-2026-12-20.md`) |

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
  `DONE:` line). The stock control on v1.4.2 has (added 2026-12-17):
  DS1214-T2-H11-CACHE-V142, 63/71, 0 `tool_call_parse_error` events in
  1,140 turns; the loose arms on v1.4.2 are read against it.
- No validator was replayed, and the per-reply token counts of the replies
  that ended on their own are estimated from reasoning characters.

## 7. Results: the first three Qwen4 arms (added 2026-12-17)

The rig ran `Q4_T2`, `Q4_T2_c32` and `Q4_T2_nn` one after another from
2026-12-16 16:45 to 2026-12-17 08:27 UTC: tree `6c6f095f` (`bb5349b7`, the
tree of Q4-T2-X2, plus the arms), harness11 (era `f6f53e9a`), the eval-host
image of Q4-T2-H11, `-c 262144 -ub 64`, one unit at a time
(`--jobs 1 --slots 1`). The same file was re-hashed before each arm
(sha256 `3f21677a…`). The card peaked at 29,980, 29,964 and 29,964 MiB
(limit 30,000). Each serve log has 0 tool-call parse errors, 0
out-of-memory lines and 0 context-size lines. No unit was lost, no row has
an API error, there were 0 compactions and the overflow audit has 0 rows.
Board rows: Q4-T2-H11-UB64 (the control), Q4-T2-C32-H11 and Q4-T2-NN-H11.
`Q4_T2_c16` was running when these rows were entered. `Q4_loose` is queued
after it.

| Row (arm) | Change against the control | Raw | Scored | SCORE | Fails ended by | Replies at the cap, all (empty) | Empty capped replies in fails | Act nudges (next reply made a call) | Turns | Prompt / completion tokens | Agent-hours | Arm wall |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Q4-T2-H11 (reference, 2026-12-08) | `-ub` default, tree `fc54c246` | 54/71 | 54 | 78.0 | turns 14, own stop 3 | not counted (141 empty) | 89 | 26 of 84 (31%) | 2,148 | 63.3M / 2.50M | 3.9 | 3 h 54 min |
| Q4-T2-H11-UB64 (`Q4_T2`, the control) | none | 54/71 | 54 | 76.3 | turns 14, own stop 3 | 176 of 1,926 (171) | 124 in 14 of the 17 fails | 30 of 121 (25%) | 1,926 | 54.9M / 2.67M | 4.0 | 4 h 03 min |
| Q4-T2-C32-H11 (`Q4_T2_c32`) | cap 8,192 to 32,768 | 54/71 | 52 | 78.6 | turns 15, own stop 2 | 31 of 2,134 (29) | 25 in 10 of the 17 fails | 16 of 23 | 2,134 | 61.7M / 4.63M | 7.1 | 7 h 08 min |
| Q4-T2-NN-H11 (`Q4_T2_nn`) | act nudge off | 54/71 | 52 | 77.4 | turns 14, own stop 2, wall 1 | 154 of 2,017 (146) | 108 in 15 of the 17 fails | none sent | 2,017 | 61.7M / 2.47M | 4.5 | 4 h 31 min |

Counts from `evals/audit/capped_turns.py` over the integrity scan's
attribution, and from the results files. "Scored" leaves out the units
the integrity scan found contaminated (`evals/boards/v5/exclusions.json`):
one fail in the control, two passes in each arm. SCORE is from
`evals/v5_board.py`.

**Loosening the cap or the nudge made no difference to the count on
Qwen4: 54, 54 and 54 raw**, the same as Q4-T2-H11 and Q4-T2-X2. Unit by
unit:

| Pair | Gained | Lost |
|---|---|---|
| control against Q4-T2-H11 (two runs of one setup, `-ub` aside) | 5: `122_gemm_blocked_a`, `158_karatsuba_bytes_c`, `163_bigint_divmod_c`, `168_linearizability_kv_c`, `183_heston_little_trap` | 5: `124_rkf45`, `158_karatsuba_bytes_b`, `168_linearizability_kv_a`, `168_linearizability_kv_b`, `196_polyphase_resampler` |
| `Q4_T2_c32` against the control | 6: `124_rkf45`, `126_hmac_scratch`, `158_karatsuba_bytes_b`, `163_bigint_divmod_d`, `168_linearizability_kv_a`, `196_polyphase_resampler` | 6: `158_karatsuba_bytes_a`, `163_bigint_divmod_c`, `163_bigint_divmod_e`, `167_q15_biquad_f`, `168_linearizability_kv_c`, `183_heston_little_trap` |
| `Q4_T2_nn` against the control | 4: `122_gemm_blocked_d`, `158_karatsuba_bytes_b`, `195_riscv_insn_budget`, `196_polyphase_resampler` | 4: `163_bigint_divmod_a`, `163_bigint_divmod_c`, `168_linearizability_kv_c`, `183_heston_little_trap` |

The control and Q4-T2-H11, one setup run twice, differ by 10 unit flips.
Each arm differs from the control by 12 and by 8. 45 units passed in all
four runs and 8 failed in all four (`163_bigint_divmod_b`,
`168_linearizability_kv_d`, `_e`, `_f`, `173_taskgroup_cancel`,
`175_crdt_orset_rga`, `190_autograd_mlp`, `192_pike_regex`).

What the arms show, read with section 3:

- **The fails end on turns, in every arm.** 14, 15 and 14 of the 17 fails
  ended at the turn limit, as in Q4-T2-H11 (14 of 17). Loosening the cap or
  the nudge did not change how the fails end. This is consistent with
  section 3's reading that the turn limit, not the cap or the nudge, is
  what binds on this model.
- **The 32,768 cap removed most capped replies, and the units that fail
  still fail.** Replies at the cap fell from 176 to 31, and empty capped
  replies in failed units from 124 to 25. The turn limit still ended 15 of
  the 17 fails. Its cost: 1.7 times the completion tokens, 1.8 times the
  agent time (7.1 against 4.0 hours). Two units reached the 1,800 s wall
  (`163_bigint_divmod_a`, `196_polyphase_resampler`), both passes graded
  on the file on disk; none did in the control.
- **Without the nudge, the count and the time stayed about the same.**
  146 empty capped replies against 171, 4.5 agent-hours against 4.0, and
  12% more prompt tokens. The repeat guard fired 17 times against 3 in the
  control. In the control, the reply after a nudge made a call 25% of the
  time (30 of 121), close to the 31% of Q4-T2-H11.
- **The expectation stated in section 3 held.** Neither lever moved more
  than the spread of a repeat. The arms' different SCOREs at one raw count
  (76.3, 78.6, 77.4) come from which units passed, as SOLVE and LANG weigh
  them, and from the excluded units. They are not read as an effect.

**On the board** (controller decision, 2026-12-17). The control repeats
Q4-T2-H11's setup with only the prompt micro-batch changed, so it is marked
`replicate_of: Q4-T2-H11`: listed, never ranked (like DS-T2-H9R, an unseeded
repeat). The 32,768 cap raises the per-turn token budget (1.8 times the
agent time here), so it is read against its base like the wall and turn
readings: `budget_of: Q4-T2-H11`, listed, never ranked, although its SCORE
(78.6) is above Q4-T2-H11's (78.0) at the same raw count. The nudge-off arm
is a pure harness switch and competes, as DS-T2-FA-H11 (forced act) does; at
77.4 it stays below Q4-T2-H11, which remains the model's ranked row (rank 8)
and the RTX 5090 default's setup.

**Audit** (`evals/audit/reviews/q4-loose-failure-audit-2026-12-17.md`, an auditor and a separate
read-only skeptic, no replay): 49 of the 51 fails are model fails (TRUE_FAIL), 0 overturned; the
other 2 are `122_gemm_blocked_d` in the control and the cap arm, the Linux `dlsym` stop of a threaded
Rust solution (a validator note, verdict not measured). All 162 passes print their validator's
success line, 0 overturned. Context overflow: none. Two shapes of fail appear only without the
nudge: two units never wrote their deliverable (`168_linearizability_kv_f`, `192_pike_regex`), after
long runs of empty capped replies. One run each; not read as an effect of the arm.

## 8. Results: `Q4_T2_c16`, the cap at 16,384 (added 2026-12-17)

The rig ran `Q4_T2_c16` after `Q4_T2_nn` in the same queue, from 2026-12-17
08:27:40 to 12:53:29 UTC: the same tree, era, image, file (re-hashed,
sha256 `3f21677a…`) and serve (`-c 262144 -ub 64`) as section 7. The card
peaked at 29,968 MiB (limit 30,000). The serve log has 0 tool-call parse
errors, 0 out-of-memory lines and 0 context-size lines. No unit was lost, no
row has an API error, there were 0 compactions and the overflow audit has 0
rows. Board row: Q4-T2-C16-H11.

| Row (arm) | Change against the control | Raw | Scored | SCORE | Fails ended by | Replies at the cap, all (empty) | Empty capped replies in fails | Act nudges (next reply made a call) | Turns | Prompt / completion tokens | Agent-hours | Arm wall |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Q4-T2-H11-UB64 (`Q4_T2`, the control) | none | 54/71 | 54 | 76.3 | turns 14, own stop 3 | 176 of 1,926 (171) | 124 in 14 of the 17 fails | 30 of 121 (25%) | 1,926 | 54.9M / 2.67M | 4.0 | 4 h 03 min |
| Q4-T2-C16-H11 (`Q4_T2_c16`) | cap 8,192 to 16,384 | 55/71 | 54 | 79.7 | turns 13, own stop 3 | 80 of 1,992 (76) | 50 in 13 of the 16 fails | 20 of 47 | 1,992 | 53.6M / 3.08M | 4.4 | 4 h 26 min |
| Q4-T2-C32-H11 (`Q4_T2_c32`) | cap 8,192 to 32,768 | 54/71 | 52 | 78.6 | turns 15, own stop 2 | 31 of 2,134 (29) | 25 in 10 of the 17 fails | 16 of 23 | 2,134 | 61.7M / 4.63M | 7.1 | 7 h 08 min |

"Turns" in "Fails ended by" counts a task_done on the last turn (4 of the
13 here). "Scored" leaves out 124_rkf45, a pass whose shell fetched a public
page with the coefficients it then used, and 122_gemm_blocked_d, a fail
whose shell installed numpy from the public index
(`evals/boards/v5/exclusions.json`).

| Pair | Gained | Lost |
|---|---|---|
| `Q4_T2_c16` against the control | 6: `124_rkf45`, `126_hmac_scratch`, `158_karatsuba_bytes_b`, `163_bigint_divmod_d`, `168_linearizability_kv_a`, `175_crdt_orset_rga` | 5: `158_karatsuba_bytes_c`, `158_karatsuba_bytes_e`, `163_bigint_divmod_e`, `163_bigint_divmod_f`, `168_linearizability_kv_c` |
| `Q4_T2_c16` against `Q4_T2_c32` | 5: `158_karatsuba_bytes_a`, `163_bigint_divmod_c`, `167_q15_biquad_f`, `175_crdt_orset_rga`, `183_heston_little_trap` | 4: `158_karatsuba_bytes_c`, `158_karatsuba_bytes_e`, `163_bigint_divmod_f`, `196_polyphase_resampler` |

- **The cap as a dose: 54, 55 and 54 raw at 8,192, 16,384 and 32,768.** A
  flat line inside the spread of a repeat (the control and Q4-T2-H11, one
  setup run twice, differ by 10 flips; this arm differs from the control
  by 11).
- **At 16,384 the empty capped replies move to the start.** 72 of the 76
  fall in turns 1 to 20, while the model plans; only one failed unit ended
  on one. At 8,192 they also came at the end of units. The fails still end
  on turns (13 of 16).
- **Its cost is small at this dose:** 1.2 times the completion tokens and
  1.1 times the agent time of the control, against 1.7 and 1.8 at 32,768.
- On the board it is a budget reading of Q4-T2-H11 (`budget_of`, as the
  32,768 arm): listed, never ranked. Its SCORE (79.7) is above Q4-T2-H11's
  (78.0) at one more raw unit, a gap inside the spread of a repeat.

**Audit** (`evals/audit/reviews/q4-loose-c16-failure-audit-2026-12-17.md`,
an auditor and a separate read-only skeptic, no replay): 15 of 16 fails are
model fails (TRUE_FAIL), 0 overturned; the 16th is `122_gemm_blocked_d`, the
Linux `dlsym` stop (a validator note, verdict not measured). The skeptic
challenged one pass, `124_rkf45` (above), and it is excluded. Context
overflow: none. `Q4_loose` ran after it (section 9).

## 9. Results: `Q4_loose`, the bundle (added 2026-12-17)

The rig ran `Q4_loose` after `Q4_T2_c16` in the same queue, from 2026-12-17
12:53:58 to 22:50:43 UTC: the same tree, era, image, file (re-hashed,
sha256 `3f21677a…`) and serve (`-c 262144 -ub 64`) as sections 7 and 8. The
arm is `Q4_T2_x2` (turn limits 80/120/200, twice the wall) with the reply cap
at 32,768 and the act nudge off. The card peaked at 29,969 MiB (limit
30,000). The serve log has 0 tool-call parse errors, 0 out-of-memory lines
and 2 context-size lines (below). No unit was lost, no row has an API error
and the overflow audit has 0 rows. Board row: Q4-T2-LOOSE-H11.

| Row (arm) | Change | Raw | Scored | SCORE | Fails ended by | Replies at the cap, all (empty) | Empty capped replies in fails | Turns | Prompt / completion tokens | Agent-hours | Arm wall |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Q4-T2-H11 (the base) | none | 54/71 | 54 | 78.0 | turns 14, own stop 3 | not counted (141 empty) | 89 | 2,148 | 63.3M / 2.50M | 3.9 | 3 h 54 min |
| Q4-T2-X2 (`Q4_T2_x2`) | twice the turns and wall | 54/71 | 53 | 79.3 | turns 10, own stop 7 | not counted | not counted | 3,018 | 135.4M / 2.97M | 6.2 | about 6 h 16 min |
| Q4-T2-H11-UB64 (`Q4_T2`, the control) | none (`-ub 64`) | 54/71 | 54 | 76.3 | turns 14, own stop 3 | 176 of 1,926 (171) | 124 in 14 of the 17 fails | 1,926 | 54.9M / 2.67M | 4.0 | 4 h 03 min |
| Q4-T2-LOOSE-H11 (`Q4_loose`) | twice the turns and wall + cap 32,768 + nudge off | 57/71 | 57 | 81.7 | turns 9, own stop 4, wall 1 | 53 of 2,858 (50) | 41 in 10 of the 14 fails | 2,858 | 128.2M / 6.24M | 9.9 | 9 h 57 min |

"Turns" in "Fails ended by" counts a task_done on the last turn (3 of the 9
here). "Scored" leaves out 163_bigint_divmod_a, a fail whose shell listed the
paths of the run's own reference files (`evals/boards/v5/exclusions.json`).

| Pair | Gained | Lost |
|---|---|---|
| `Q4_loose` against Q4-T2-H11 | 8: `122_gemm_blocked_a`, `122_gemm_blocked_d`, `158_karatsuba_bytes_c`, `163_bigint_divmod_c`, `163_bigint_divmod_d`, `168_linearizability_kv_e`, `175_crdt_orset_rga`, `183_heston_little_trap` | 5: `163_bigint_divmod_a`, `163_bigint_divmod_f`, `168_linearizability_kv_a`, `168_linearizability_kv_b`, `176_intermittent_500s_a` |
| `Q4_loose` against Q4-T2-X2 | 8: `122_gemm_blocked_d`, `123_nbody_d`, `124_rkf45`, `147_persistent_bst`, `163_bigint_divmod_c`, `163_bigint_divmod_d`, `163_bigint_divmod_e`, `168_linearizability_kv_e` | 5: `163_bigint_divmod_a`, `163_bigint_divmod_f`, `168_linearizability_kv_a`, `176_intermittent_500s_a`, `195_riscv_insn_budget` |
| `Q4_loose` against the control | 7: `122_gemm_blocked_d`, `124_rkf45`, `158_karatsuba_bytes_b`, `163_bigint_divmod_d`, `168_linearizability_kv_e`, `175_crdt_orset_rga`, `196_polyphase_resampler` | 4: `163_bigint_divmod_a`, `163_bigint_divmod_f`, `168_linearizability_kv_c`, `176_intermittent_500s_a` |

- **57 raw, +3 against Q4-T2-H11 and Q4-T2-X2: inside the spread of a
  repeat.** The unchanged T2 setup on these weights read 54, 57, 54 and 54
  raw (Q4-T2, its seed repeat Q4-T2-S1, Q4-T2-H11, Q4-T2-H11-UB64), so a
  +3 is the size of one repeat's swing. No effect is read from it, and the
  bundle cannot say which lever any unit followed: each one-lever arm read
  54 or 55.
- **The fails still end on turns.** 9 of 14 used all 120 turns (3 with a
  task_done on the last); the extra turns went to the model's own debugging
  loops in the 163 and 168 units (failure audit).
- **First context overflows on this model.** Two units (168_a, 195) reached
  the 262,144-token window at turn 119 of 120 (prompts of 262,253 and
  262,255 tokens); the runner compacted and ran the last turn; neither
  verdict changed. Section 4 predicted this risk.
- **Cost:** 6.24M completion tokens, 2.1 times Q4-T2-X2's and 2.3 times the
  control's; 9.9 agent-hours against 6.2 and 4.0.
- **Efficiency:** median generated tokens per second over the 57 solved
  questions 224 (IQR 166 to 250), against 243 (207 to 263) for Q4-T2-H11
  and 228 (172 to 247) for the control.
- **Network:** no off-host access in any of the 71 transcripts (a scan of
  every shell command, its output and every file the model wrote and ran);
  three web_search calls were refused by the eval guard.
- On the board it is a budget reading of Q4-T2-H11 (`budget_of`: it raises
  the turns, the wall and the per-turn cap, each a budget reading alone):
  listed, never ranked. Its SCORE (81.7) is above Q4-T2-H11's (78.0); the
  seed repeat Q4-T2-S1 reads 81.6.

**Audit** (`evals/audit/reviews/q4-loose-bundle-failure-audit-2026-12-17.md`, an auditor and a
separate read-only skeptic, no replay): 14 of 14 fails are model fails
(TRUE_FAIL), 0 overturned; `163_bigint_divmod_a` is contested (a C kernel
loaded through ctypes, which the lint bans and the task text does not name).
The skeptic challenged one pass, `124_rkf45`: a wrong Fehlberg tableau that
the endpoint-only validator accepts, kept as a validator note (the verdict
stands this era; counted as a fail the row would read 56).

**The Qwen4 queue is complete.** Five loosenings of T2 on this tier-3 model
read 54, 54, 54, 55 and 57 raw, all inside the 54-to-57 spread of the
unchanged setup.
