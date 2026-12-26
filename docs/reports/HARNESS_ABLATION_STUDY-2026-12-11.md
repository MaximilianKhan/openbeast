# What an agent harness buys a local model: the OpenBeast v5 ablation study

**Draft 0.8, 2026-12-17; review fixes 2026-12-26.** Changelog: 2026-12-26,
a review against the board (findings C05-1 to C05-7, U025-4 to U025-6):
Appendix A is now generated from the board by `evals/v5_board.py`, with the
SCOREs of the LANG fix of 2026-12-21 (pass counts unchanged); the study's
capability grouping is renamed from "tier" to "pass-count band" so that it
cannot be read as the board's Tier column (section 7.4.1); the band table
holds every T2 reading now on the board and its SCORE column is the
current one; the budget tables of section 7.4.3 add the budget readings
boarded since, each against its own `budget_of` base; the claims table,
sections 4.10, 4.11 and 7.4.4 to 7.4.6 and the queue of section 12 are
corrected to match. 2026-12-17 (draft 0.8), every row
measured since draft 0.7 read in by axis in a new section 10 (reply cap,
wall, act nudge, loose bundles, serving recipe, weights), with the
caching-on wall reading of DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw),
DS1214-T2-H11-CACHE-W8 (63, +1 against its base, superseding the partial
67), the first row of DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9
bpw, abliterated), DS1214D-T2-H11-CACHE-V141 (65, on Mia's 1214 recipe
v1.4.1), and the Qwen4 `Q4_T2_c16` reading (55 raw, no board row yet;
the row added later: Q4-T2-C16-H11);
the summary, sections 3.3, 4.10, 4.11, 6, 7.4 and the appendix updated to
match; a note on the efficiency metric being redefined (section 11); and
the queue as of 2026-12-17 (section 12). 2026-12-17, the first three looser-harness rows of Qwen4 Mix-33G (Q4-T2-H11-UB64, the control; Q4-T2-C32-H11, the 32,768 cap; Q4-T2-NN-H11, the act nudge off; 54 raw each) added to sections 7.4.2, 7.4.4 and 7.4.7. 2026-12-16 (draft 0.7), the three
rows of DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) added (DS1214-T2-H11,
the partial DS1214-T2-H11-W8 and DS1214-T2-H11-CACHE: sections 2.2, 3.3,
4.10, 4.11, 6, 9 and the appendix), and a new section 7.4, the cross-band
view: a stated banding rule, every harness lever by band with MEASURED and
NOT MEASURED cells, and a test of the hypothesis that a tight harness helps
weaker models and constrains stronger ones against the data on hand. The
looser-budget arms being analysed in
`docs/reports/HARNESS_LOOSENESS-2026-12-16.md` (in progress on its own
branch) have a reserved slot in section 7.4.7. 2026-12-14
(draft 0.6), the last two budget readings, GLM-T2-X2 and Q38U-T2-X2, added to
the summary, sections 3.1, 4.10, 4.12, 6, 7, 8, 9 and the appendix; the
shared `/tmp` of the Mac harness host added to section 8. 2026-12-15, row Q4ST-T2-S1 (the seed repeat of the Strata row, 50 raw against 47) added to the summary, sections 3.3 and 4.11, the claims table and the appendix. 2026-12-14, row Q4ST-T2-H11 (Qwen4 on the Strata engine) added to
section 4.11, the claims table and the appendix. 2026-12-13, an adversarial number audit against
the board files corrected 23 figures and lowered four claim grades. Every
number here comes from `evals/boards/v5/board.json` or from the ledger in
[`docs/HARNESS_NOTES.md`](../HARNESS_NOTES.md); the appendix table is
generated from the board. Where this draft and the board disagree, the board
is right.

## Summary

Draft 0.8 read 63 passes of one 71-unit coding suite that are on the
board (62 full, one stopped at 70 of 71 units; the last of them,
`Q4_T2_c16`, is row Q4-T2-C16-H11: 55 raw, 54 scored, `budget_of`
Q4-T2-H11, 6 gained and 5 lost), plus one reference run; the board has
grown since (95 passes on 2026-12-26), and Appendix A lists every row on
it. The 63 passes span six open-weight
model families (eight models, counting the three DeepSeek-V4.1-Flash packs,
1017, 1214 and 1214-DERISKED, as the board does), five inference engines and
two hardware classes, changing
the agent harness a piece at a time. The question was which harness changes
make a local model solve more tasks, which of them hold across models, and
which depend on the model's size, speed or engine.

Six findings carry the study.

1. **Three changes carry the largest measured gains, each isolated on one model.**
   Letting the model think before it acts (+15 units on GLM, one arm, with
   the wall doubled so the turn count stays equal),
   giving it a turn budget scaled to the wall clock and a loop-aware runner
   (+10 on GLM over two arms), and capping each reply at 8,192 tokens instead
   of 16,384 (+3 to +4 on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), three times, one variable). On other
   models they were measured only inside bundles. They form
   the core of the setup we call T2, under which GLM reads 59 of 71 against 26
   for the configuration the campaign started from.
2. **Most other harness additions did not separate from noise.** Compiler
   diagnostics on write, a verify-before-done check, an environment block,
   wall-clock warnings, language packs, a forced-act turn and a planning
   prompt were each measured at least once. One has a clean one-variable gain
   (planning lines, +3 on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) at one cap). None lost units reliably
   except a frozen "algorithmic procedure" pack, which cost 3 units twice.
3. **Readings of one setup span up to 4 units on the slow platform.**
   DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s T2 has read 65, 61, 63 and 62, across a harness version and a
   system update. Hy4's T2 has read 60 and 55 across a harness version, and
   60 again at four times the wall. The four seed repeats inside one
   harness version differ by 2, 2, 3 and at least 3 units (the Qwen4
   Mix-33G seed row has 6 units lost to `server_error` and counted as
   fails); the fourth, Qwen4 on the Strata engine, moved 17 units for a net
   of 3. An unseeded repeat of Qwen4 Mix-33G's T2 (2026-12-16, one serving
   setting changed) read 54 again with 10 units changing sides, so its four
   T2 readings are 54, 57, 54 and 54. A single run cannot establish
   an effect smaller than that, and most harness effects are smaller than
   that. Much of what looked like
   signal early in the campaign was this spread.
4. **What limits a model depends on how fast it is served, not only on how
   strong it is.** Models served at about 30 tokens a second per stream fail
   on the wall clock. Models served at 140 to 500 tokens a second fail mostly
   on the turn limit: Inkling never reaches the wall at T2 and three of the
   four Qwen4 builds reach it on 0 to 2 units, while Qwen3.8 ends 7 and 9
   fails on it and the Qwen4 Q8 build 7. The two groups need different budget
   settings, and a comparison across them confounds harness and budget.
5. **More budget raised the count on the two slowly served models that
   can use it, and on one of the four fast ones.** Doubling turns and raising the wall took
   DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) from 61 to 66 and Hy4 from 55 to 61. DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s 66 is 5 above its
   same-era base, 3 above that base's seed repeat and 1 above the highest of
   the setup's four base-budget readings, so it is at the edge of its spread
   and not past it. Hy4's is one unit above what more wall alone read, so its size is
   not established, but four of its gains passed on turns the base limit
   does not allow. The same kind of increase left both Qwen4 builds flat,
   bought Inkling one unit and GLM none (58 against 59), and took Qwen3.8
   from 52 to 58 raw, 5 of its 7 gains past the base turn limit; Qwen3.8 is
   the one fast model whose base run ended most fails at the wall. More wall
   alone cost GLM two. A unit bought with
   wall alone cost 1.4 to 4.5 million prompt tokens; a unit bought with
   turns and wall together cost 10 to 17 million (section 4.10). When extra
   budget does not convert, the transcripts show why: loops the runner
   cannot see, no awareness of the turn count, and late turns that make a
   working file worse. The second DeepSeek pack, DeepSeek-V4.1-Flash-1214
   (Mia EXL3 v3, 2.9 bpw), read the wall twice and the two readings
   disagree: with the session cache off four times the wall took it from 62
   to 67 (a partial row, 70 of 71 units, the missing unit counted as a
   fail), 5 of its 8 wall-ended fails passing; with the cache on and a
   newer recipe, the rerun that supersedes it read 63 against a base of 62,
   2 of 7 wall-ended fails passing, with one unit lost to the serving going
   down (section 10.3). So on that pack the wall's effect is not
   established.
6. (Draft 0.8. With every budget reading boarded since, each against its
   own base, the top band's mean falls to +2.0, level with the middle band:
   section 7.4.3.) **Across pass-count bands, the mean gain from a looser budget is
   highest in the top open-weight band and the most consistent there, and
   the banding cannot be separated from serving speed** (section 7.4).
   Grouped by their T2 readings, the two DeepSeek packs gained +4, +5 and +1
   from looser budgets (mean +3.3, reading the 1214 pack's wall at its
   caching-on row; with the superseded partial row instead, +4, +5 and +5,
   mean +4.7); GLM and Hy4 −2, −1, +5 and +6 (mean +2.0); the four 5090
   models 0, 0, +1 and +6 (mean +1.75). Every single pair is at or within 2
   units of the 4-unit margin, and each lower band holds one row larger
   than the top band's smallest. The gap between band means shrank with the
   caching-on row and remains inside one pair's margin. No looser budget
   cost any model more than 2 units (at draft 0.8; boarded since, the 32,768
   cap at T2's wall on the 1214 pack, DS1214-T2C32-H11-CACHE-V145, read −4,
   and the bundled Q4-T2-J4-COMBO-H11 −4 against its control: section
   7.4.3), and no arm has made a lower-band model's
   budget tighter than T2. Loosening the reply cap (to 16,384 or 32,768) or
   removing the act nudge on Qwen4 Mix-33G read 55, 54 and 54 raw against a
   control of 54 (section 10). The one lever with repeated evidence for a
   tighter setting, the 8,192 reply cap, was measured on the top open band,
   where it helped. So the data on hand support "the strongest local models
   use extra budget" more than "a tight harness helps the weaker ones", and
   every band boundary coincides with a platform boundary: the top two
   bands are the Spark-pair models, the third is the 5090.

The practical result is a harness in two layers. A common core that every
model gets, and three per-model settings: the per-reply cap, the turn budget
per second of wall, and how a stalled turn is broken (which depends on
whether the engine honours a thinking-off request). Section 7 gives the
settings by model class.

## 1. Questions

- **Q1.** Which harness changes raise the pass count, and by how much?
- **Q2.** Does one harness serve every model, or does each need its own?
- **Q3.** How do the needs of a large model served slowly differ from those
  of a smaller model served fast?
- **Q4.** How large is run-to-run spread, and what does that do to the claims
  a single run can support?
- **Q5.** When a unit fails, is the cause the model, the budget, the harness
  or the task?

## 2. Setup

### 2.1 The suite

v5 is 71 scored units over 34 base tasks: 32 units in Python and 39 in Go,
C, C++, Rust, Zig and shell, most of them ports of the Python problems. Each unit gives the agent a
task statement, a working directory and a tool set (file read, write and
edit, grep, shell, a plan tool and, in most arms, web tools). A hidden
validator grades the files the agent leaves. The agent never sees validator
output.

Two numbers are reported for each run. **Passed** is the unit count.
**SCORE** is 0.75 times a problem-solving term over base tasks plus 0.25
times a language-breadth term, so it weighs a task that exists in one
language more than one port among six. The two can order runs differently:
DS-T2-FA-H11 has one pass fewer than DS-T2 and a higher SCORE. This study
argues from pass counts and unit-level churn and quotes SCORE beside them.

The reference ceiling is Claude Opus 5.5 under Claude Code's own tools, with
no turn cap and twice the wall: 71 of 71 (68 at the strict wall). It shows
that every unit is solvable. It is not a harness arm.

### 2.2 Models, engines and hardware

| Model | Engine | Hardware | Streams | Speed per stream | What binds first |
|---|---|---|---|---|---|
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | TensorFold | two DGX Sparks | 4 | about 30 tok/s | the wall |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | TensorFold (Mia's two-Spark 1214 recipe) | two DGX Sparks | 4 | 21.6 completion tokens per agent-second with the session cache off, 28.4 with it on | the wall |
| GLM-5.3-Flash (EXL3, 4 bpw) | TensorFold | two DGX Sparks | 4 | 15 to 26 tok/s on capped turns | the wall, then turns |
| Hy4-flash (NVFP4) | vLLM | two DGX Sparks | 4 | not re-measured here | turns |
| Qwen3.8 27B Uncensored MTP (GGUF Q5) | llama.cpp | one RTX 5090 | 1 | about 140 tok/s | both |
| Qwen4-35B-A3B (four GGUF builds) | llama.cpp | one RTX 5090 | 1 | not re-measured here | turns (the Q8 build: both) |
| Qwen4-35B-A3B (SC117 Strata Balanced pack, section 4.11) | Strata | one RTX 5090 | 1 | about 300 tok/s at the gate | turns |
| Inkling 2 Mini (three Basalt packs) | Basalt | one RTX 5090 | 1 | about 500 tok/s, 8 to 9 s a turn | turns |

Two hardware classes, then. The **Spark-pair class** holds models too large
for one 32 GB card, served across two machines at tens of tokens a second.
The **5090 class** holds models that fit one card and run five to fifteen
times faster per stream. A 60-turn unit's wall is 3,600 s on the Sparks and 900 to
1,800 s on the 5090, depending on the arm's wall scale.

### 2.3 Eras

The runner, the tool set, the system prompt and the validators' library are
hashed into an "era". A change to any of them moves the era, and rows from
different eras are compared only with a parity rerun beside them. The study
spans harness 6 to harness 11. The changes that moved it:

| Era | What changed |
|---|---|
| runner v2 (arm A) | turn budget told up front; repeat-call and no-op-plan guards; a platform line; named timeouts |
| harness 7, 8 | wall passed to the agent; a path bug that cost GLM 107 turns in one arm fixed; the eval sandbox sealed |
| harness 9 | partial token statistics; sandbox review; eval fetch guard |
| harness 10 | the forced-act turn, done-when-verified, planning lines as switches |
| harness 11 | a tool call cut off by the output cap is answered as a model turn, not a server error |

### 2.4 The arms

An arm is one full pass of the suite under one configuration. The named
setups used below:

- **L0.** The daily configuration with the original runner. Thinking off for
  GLM.
- **A, B, C, E** (GLM). A: runner v2. B: A plus turns scaled to the wall. C:
  B plus thinking, at twice the wall. E: C plus diagnostics, the edit hint,
  verify-done, a Zig pack, a host pack, the environment block and wall
  warnings.
- **T.** The "thinking-first composite": everything in E with current packs.
  Cap 16,384.
- **T2.** T with an 8,192-token cap on each reply and a text nudge to act
  after a capped reply with no tool call. **The yardstick setup**: every
  model has a T2 row.
- **T3.** T2 at a 4,096 cap.
- **U, UP, UPA** and their `_8k` forms. U: T2's switches with a forced-act
  turn in place of the nudge, a done-when-verified rule and the web tools
  hidden. UP: U plus three planning lines. UPA: UP plus a frozen procedure
  pack. Without the suffix the cap is 16,384; with it, 8,192.
- **`_s1`.** The same arm under `--seed 1`: a noise draw.
- **`_w8`, `_x2`.** Budget readings: four times the wall at the same turns,
  or twice the turns with a larger wall. Listed on the board, never ranked.
- **`_fa`.** T2 with only the forced-act turn swapped in for the nudge.

## 3. Method

### 3.1 Design

The campaign was not a factorial. It began as a ladder on one model (GLM: L0,
A, B, C, E), then moved to "composite first": run the bundle believed best,
then remove or swap one piece at a time. One-variable pairs exist for the
reply cap (four pairs), the planning lines (two), the procedure pack (two),
the harness 11 rule (seven parity pairs), the wall (four, one of them
partial), wall plus turns (seven) and the forced-act turn (one). The
weights pack (DeepSeek 1017 against 1214) and the serving recipe with its
session cache (1214, off against on) have one pair each, and the second
changes two things at once. Everything else was measured only
inside a bundle, and the text says so wherever that applies.

### 3.2 Reading a pair

For two runs of the same 71 units we report the count change and the churn:
units gained and units lost. A +3 that is 3 gained and 0 lost is a different
observation from a +3 that is 9 gained and 6 lost, although one run of each
cannot tell them apart from spread.

### 3.3 Spread

Same-setup repeats on the board:

| Setup | Readings | Range | Kind of repeat |
|---|---|---|---|
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) T | 61, 61 | 0 (one unit swapped each way) | seed, across harness 8 to harness 9 |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) T2 | 65, 61, 63, 62 | 4 | harness 9, harness 11, seed, harness 9 again three weeks later |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) T2 | 62, 62, 63 | 1 (the first two: 2 swapped each way) | harness 11, one recipe version and the session cache apart (caching off, then on), then recipe v1.4.2 (DS1214-T2-H11-CACHE-V142, 2026-12-17); not a seed repeat |
| Hy4 T2 | 60, 55, 60 | 5 | harness 9, harness 11, more wall that was hardly used |
| Qwen4 Mix-33G T2 | 54, 57, 54, 54 (raw) | at least 3 | seed, harness 11, and an unseeded harness 11 repeat at `-ub 64` (Q4-T2-H11-UB64, 5 gained and 5 lost against Q4-T2-H11); the seed row (57) has 6 units lost to `server_error` and counted as fails, so 57 is a lower bound |
| Qwen4 SC117 Q5 T2 | 55, 55 (raw) | 0 (4 swapped each way) | harness 11 |
| Qwen3.8 T2 | 54, 52 (raw) | 2 | harness 11 |
| Qwen4 Strata T2 | 47, 50 (raw) | 3 (17 units changed sides) | seed |
| Inkling Derisked T2 | 49, 51 | 2 | seed |
| Inkling stock T2 | 53, 52 | 1 | harness 11 |
| Inkling SC117 T2 | 51, 51 | 0 (1 swapped each way) | harness 11 |

Three things follow.

- **The working margin is 4 units.** A difference of 4 or fewer between two
  single runs is not a result on the Spark models or on Qwen4. On Inkling
  under Basalt it is about 2.
- **An equal count hides churn.** The two Qwen4 Q5 runs both read 55 with 8
  units changing sides; the two harness 11 Mix-33G runs both read 54 with
  10. Unit-level claims ("this change rescued unit X")
  need repeats more than count-level claims do.
- **The early estimate was too small.** The first seed pair (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) T, 61
  and 61) suggested about one unit of noise. The T2 readings showed four.
  Findings made under the one-unit estimate are re-graded in section 6.

A caveat on the DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) T2 series: the 65 was read before an OS and driver
update on the Sparks and the three lower readings after it. The harness 9
code reran at 62, so the harness did not cause the drop. Spread and the
update cannot be separated with one reading before it.

### 3.4 Integrity

Every row is scanned for contamination: the agent's transcript is searched
for reads of sealed paths (other checkouts, the eval cache, the harness
source) and for network access from the shell. Flagged transcripts are read
by hand. A contaminated unit is counted as not passed, for the count and for
SCORE (the denominator stays 71), and is reported as a withheld pass or an
excluded fail. A unit that ends on a context
overflow is a model fail. A row in flight during a harness-host outage is
voided and rerun whatever its verdict. Raw result files are kept beside the
board.

Exclusions can move SCORE without a pass moving. The study therefore quotes
raw counts for the 5090 rows, where the Linux harness host has no network
deny on the agent's shell and exclusions occur.

## 4. Results by harness change

Evidence grades used in the headings: **established** (one variable, repeated
or far outside the margin), **supported** (one variable, once, outside or at
the margin, or bundled but consistent on several models), **not separated**
(inside the margin), **rejected** (repeated loss, or a mechanism shown not to
work).

### 4.1 Thinking before acting: supported, far outside the margin

GLM arm B to arm C adds per-request thinking and doubles the wall so that the
turn count stays equal. 36 to 51 scored (54 raw): +15 from one arm that
changes two things, thinking and the wall. On the
first 21 units, 10 were rescued and none lost, and 14 of the 18 passes
finished inside B's original wall, which points to the thinking and not the
time; that reading rests on the 21-unit partial, one run, one model. It costs about 2.3 times B's time per unit.

No other harness change in the study moved more than 5 units on a full pass
(the largest budget change is +6, section 4.10).
Thinking also changes which other fixes matter. Language-knowledge errors
outside Zig vanish under thinking: arm C had no knowledge failure outside
Zig and one host-userland error, where 10 of arm B's failed units had host
errors. Lint-style mistakes stop occurring too.

Thinking brings its own failure, which the next two sections address: a
reply that is all reasoning, reaches the output cap, and leaves nothing. In
GLM's arm C, 78 replies ended this way, all 78 with no content and no tool
call, and 13 of the 17 failures were units that never wrote their file.

### 4.2 A turn budget tied to the wall, and a runner that sees loops: supported

GLM L0 to A (runner v2) is +5, 11 rescued and 6 lost. A to B (turns scaled to
the wall instead of a fixed count) is another +5. Both are single runs on one
model, with thinking off, so their size under thinking is not measured. The
direction is supported by the audit that motivated them: 43 of L0's 45
failures were the model's own, but most ended on the turn cap with 70 to 90%
of the wall unspent.

On Qwen3.8 the bundle from L0 to T2 is 40 to 54 raw (39 to 51 scored), across
an era. That
is the whole bundle (runner v2, scaled turns, the assists, the cap and the
nudge), not this change alone.

### 4.3 The per-reply cap: established for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), supported elsewhere

This is the one harness setting with repeated one-variable evidence.

| Pair (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)) | Cap | Passed | Churn |
|---|---|---|---|
| U to U_8k | 16,384 to 8,192 | 59 to 63 | 6 gained, 2 lost |
| UP to UP_8k | 16,384 to 8,192 | 62 to 65 | 3 gained, 0 lost |
| UPA to UPA_8k | 16,384 to 8,192 | 59 to 62 | 5 gained, 2 lost |
| T2 to T3 | 8,192 to 4,096 | 65 to 65 | 3 gained, 3 lost |

Three pairs, same era, one variable, +4, +3 and +3. Each is inside the
margin alone. Three in the same direction with 14 gained against 4 lost is
the strongest replicated effect in the study after thinking.

The mechanism is time. A reply that thinks to a 16,384 cap at 30 tokens a
second takes about nine minutes of a 60-minute wall and returns nothing.
Halving the cap halves the cost of each such reply. Four of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s six
lost units under the 16,384 cap ran out of wall at 11 to 26 turns where the
8,192 arm had 28 to 49 on the same units (one hit the wall at 53 turns, one
ran out of turns). At 4,096 the count holds and different units
pass: the ones that need many short write-and-test turns gain, and the ones
that need one long derivation lose.

On other models the cap was changed only inside bundles. Hy4 gained 5 moving
from GLM's best setup at 16,384 to T2 at 8,192, with wall hits falling from
13 to 5. GLM's wall-hit units at 16,384 all had 2 to 4 capped thinking turns,
13 of them ending after 10 turns or fewer. GLM at 8,192 (GLM-T2-H11) reads 59
against 56 for its best 16,384 row, with other things changed. All of this is
consistent with the cap mattering wherever serving is slow. None of it is a
one-variable measurement outside DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw).

On Inkling, whose turns take 8 to 9 seconds, a larger cap with more turns
(I_T3: 16,384 and 180 turns) read 52 against 53. A fast model does not pay
the time cost that makes the cap matter.

### 4.4 Breaking a stall: mechanism established, score effect not separated

Two ways to break a run of capped, call-free replies were tried.

**The text nudge** tells the model it was cut off and should act now. In the
failed units of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s T2 run, 22 of 114 nudges (19%) were followed by a
tool call. On Qwen4 the next reply capped again 56 times of 82.

**The forced-act turn** sends the next request with thinking off and asks
for the tool call. Where the engine honours thinking off, it always works:

| Model, engine | Forced turns that ended in a tool call |
|---|---|
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), TensorFold (arm U) | 24 of 24 |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), TensorFold (arm T2_fa) | 33 of 33 |
| GLM, TensorFold (arm UP) | 22 of 22 |
| Inkling, Basalt (arm I_UP8k) | 18 of 68 |

On Basalt the request for thinking off becomes an effort level that the
model can still think under: 67 of the 68 forced turns thought, 56 ran to
the cap, and the forced requests missed the prompt cache both ways, costing
about 26 minutes of a four-hour arm. Hy4 on vLLM ignores the thinking switch
altogether. A forced-act turn must be gated on a probe that shows zero
reasoning characters for that model on that engine.

The score effect is where the evidence runs out. Isolated on T2 (arm
`T2_fa`), DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) read 64 against 61 for the same era's nudge run: 3
gained, 0 lost. Against the nudge run's seed repeat (63) it is 3 gained, 2
lost. The nudge readings span 61 to 65. Bundled (U_8k against T2) it had read
63 against 65. So: the mechanism is reliable on TensorFold, the count does
not fall, and one run cannot show a gain.

Breaking the stall does not rescue the units that stall most. All 7 of
`T2_fa`'s fails are units that needed a forced turn, and all 7 still ended
on the wall. Six are the variants of one task family whose failure an
earlier review traced to an early design commitment that cannot meet the
task's limits. Acting sooner on a design that cannot work is not a pass.

### 4.5 Planning lines: supported

Three general lines added to the prompt (bound the problem first; test a
doubtful simplification against a brute force; redesign after a large miss
of the time limit), naming no task. DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) U to UP at 16,384: 59 to 62, 4
gained and 1 lost. At 8,192: 63 to 65, 2 gained and 0 lost. Two one-variable
pairs in the same direction, 6 gained against 1 lost, each inside the margin
alone. No other model has an isolating pair.

**Since 2026-12-18, a band-3 pair.** Qwen4 Mix-33G at four units at once
(wave-2 arm `Q4J_al`, Q4-T2-J4-AL-H11, report section 6.7): 52 to 53 raw
against its control Q4-T2-J4-H11, 7 gained and 6 lost, below the wave's
bar of +4, so no repeat ran. The lines show in the wording (a brute-force
check named in 26 units against 19) and not in the count beyond the
spread.

The bundle that contains them (UP) never beat the model's T2-family setup on
any of three models: DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) 65 against 65, GLM +2 over the 68 units both
rows measured cleanly, Inkling 49 against 49.

### 4.6 A frozen procedure pack: rejected

A fixed pack of algorithmic procedures appended to the prompt. DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) UP
to UPA: 62 to 59, 0 gained and 3 lost. UP_8k to UPA_8k: 65 to 62, 0 gained
and 3 lost. It also used the most unit-hours of the ten DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) campaign arms (29.9
against UP's 26.5). Two pairs, nothing
gained in either. This is the only addition in the study with a repeated
loss.

### 4.7 The assists: not separated

Compiler diagnostics on file writes with an edit hint, a verify-before-done
check, an environment block on the first turn, and wall-clock warnings were
added together. GLM C to E: 51 to 50. On Hy4, T2's whole bundle against a
setup with no assists and a 16,384 cap is +5, which the cap may explain. No
model has a measured gain from the assists alone.

The transcripts say why the gain is small under thinking. In arm E the first
checked write was clean in 21 of 23 units: a model that thinks before writing
front-loads correctness, and a diagnostic has little to report. The
environment block saves a probing turn. Wall warnings arrive late when one
capped reply lasts 12 to 15 minutes. None showed harm. They stay on in T2
because T2 is the measured setup, not because they are shown to help.

### 4.8 Language and host packs: supported for one language

Zig is the only language in which models failed for lack of knowledge: the
0.16 standard library differs from what every model was trained on. On GLM
with thinking off, a Zig pack took the Zig units from 0 of 6 to 3 of 6. With
thinking on, the one unit run with pack v2 compiled on its first write using
the pack's skeleton, where the same model without the pack spent 11 to 28
turns per unit on knowledge errors and searching the library source. A thinking model does not guess
an old API; it routes around the new one to the nearest primitive it
believes survives, so a pack must name that escape route and say whether it
works.

The host pack (facts probed from the tool host, such as a BSD `sed` or a
missing `timeout`) targets friction that cost about 95 turns across GLM's
early arms. Its effect on the count has no isolating arm.

For DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), packs are not the limit: Go and Zig are near their ceiling in
every arm and Python carries the swings.

### 4.9 The cut-call rule (harness 11): a correctness fix, not a score lever

When the output cap cuts a tool call's arguments, llama.cpp returns a server
error. The old runner resent the identical request until the unit died, and
the unit was recorded as an infrastructure loss. Harness 11 answers it as a
model turn.

| Model, engine | Before | After | Cut calls answered | Units lost to the old error |
|---|---|---|---|---|
| Qwen4 Mix-33G, llama.cpp | 54 raw | 54 raw | 8 in 7 units | 0 (was 7, rerun) |
| Qwen4 SC117 Q5, llama.cpp | 55 raw | 55 raw | 5 in 5 units | 0 (was 8, 1 never recovered) |
| Qwen3.8, llama.cpp | 54 raw | 52 raw | 18 in 14 units | 0 (was 7, 3 never recovered) |
| Inkling stock, Basalt | 53 | 52 | 0 | not applicable |
| Inkling SC117, Basalt | 51 | 51 | 0 | not applicable |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), TensorFold | 65 | 61 | 0 seen; 9 arrived as text | not applicable |
| Hy4, vLLM | 60 | 55 | 0 | not applicable |

Where the error occurs the rule removes the infrastructure loss and the
count stays inside the margin (0, 0 and −2 raw on the three llama.cpp pairs). The rule's detector is engine-specific. TensorFold
returns a cut call as text inside the reply, which the rule does not
recognise, so those replies get the generic message. Basalt closes the cut
arguments into valid JSON and runs the truncated call. Three engines, three
behaviours for the same event: a harness must detect a cut call from the
finish reason and the reply's shape, not from one engine's error.

### 4.10 Budget: raises DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s count against its same-era base, is used by Hy4, and converts on one fast model of four

| Model | Base | More wall, same turns | Twice the turns, more wall | Prompt-token cost |
|---|---|---|---|---|
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (Spark pair) | 61 | 65 (6 gained, 2 lost) | 66 (6 gained, 1 lost) | 1.6 times; 3.9 times |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) (Spark pair, session cache off; superseded) | 62 | 67, partial: 70 of 71 units, the missing one a fail (6 gained, 1 lost) | not run | 2.5 times; not run |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) (Spark pair, session cache on, recipe at 67f7fe4) | 62 | 63, one unit lost to infrastructure and counted as a fail (3 gained, 2 lost) | not run | 1.4 times; not run |
| Hy4 (Spark pair) | 55 | 60 (7 gained, 2 lost) | 61 (6 gained, 0 lost) | 1.18 times; 2.55 times |
| GLM (Spark pair) | 59 | 57 (1 gained, 3 lost) | 58 (2 gained, 3 lost) | 2.78 times; 6.09 times |
| Qwen4 Mix-33G (5090) | 54 raw | not run | 54 raw (5 gained, 5 lost) | 2.1 times |
| Qwen4 SC117 Q5 (5090) | 55 raw | not run | 55 raw (4 gained, 4 lost) | 2.05 times |
| Inkling SC117 (5090) | 51 raw | not run | 52 raw (1 gained, 0 lost) | 2.2 times |
| Qwen3.8 (5090) | 52 raw | not run | 58 raw (7 gained, 1 lost) | 2.24 times |

**DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) converts.** 9 of its 10 base fails ended on the wall (the tenth,
`190_autograd_mlp`, stopped on its own at 3,458 s on turn 57 of 60). With
four times the wall, 5 of those 9 passed, and 5 of the 6 gains ran past the
base wall (the sixth, `190_autograd_mlp`, passed inside it: a redraw). The wall alone carries most of the
effect (+4 of +5). With the wall lifted, the turn limit becomes the binding
limit.

**DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) converts the same way**
(DS1214-T2-H11-W8, 2026-12-15, session cache off on both sides). 8 of its
9 base fails ended on the wall. With four times the wall, 5 of those 8
passed (four `168_linearizability_kv` units and `173_taskgroup_cancel`),
all five running past the base wall; the sixth gain, `122_gemm_blocked_b`,
passed at turn 8 inside the base budget, a redraw. The one loss,
`163_bigint_divmod_e`, ran out of turns at 60 after 7,937 s. All three
fails ran out of turns, so here too the turn limit binds once the wall is
lifted. The row stopped at 70 of 71 units when Max ordered the caching-on
rerun; the in-flight unit, `168_linearizability_kv_f`, counts as a fail.
The two packs' wall-only rows, one arm on one tree, read 65 and 67 (4
gained, 2 lost between them). One run each, one seed.

**The caching-on rerun does not repeat it** (DS1214-T2-H11-CACHE-W8,
2026-12-16, Mia's recipe at 67f7fe4, session cache on on both sides; it
supersedes the partial row). Against its own base, DS1214-T2-H11-CACHE
(62), it reads 63: 3 gained (`122_gemm_blocked_a` at 821 s, a redraw;
`168_linearizability_kv_b` and `192_pike_regex`, both past the base wall)
and 2 lost (`168_linearizability_kv_a`, `190_autograd_mlp`, each a new
program with its own bug). Of the base run's 7 wall fails, 2 passed; 8
units ran past the base wall and 4 passed. No unit reached the larger wall
(longest 8,103 s of 14,400). Of the 7 fails, 3 ran out of turns at 60 and
4 stopped on their own. One unit, `168_linearizability_kv_f`, is lost: the
recipe's memory guard stopped one rank at 14:51 and the unit's last 57
turns failed against an unreachable server; it counts as a fail, and its
rerun on the 67f7fe4 image is owed. The two 1214 wall readings, +5 and +1,
differ by 4: at the margin, with the recipe version and the cache changed
between them, so the gap is not read as a caching effect. On the 1214 pack
the wall's effect is not established (section 6).

**Hy4's gain is mostly a redraw.** With more wall alone, only 3 units ran
past the base wall (2 of them gains), and four of its gains passed at the
same turn limit they had failed at before, two of them inside the base wall. Its three readings of one setup are 60, 55 and 60. With twice the
turns as well it reads 61: 4 of the 6 gains took more turns than the base
limit allows, and three passed on turn 120 of 120, so the turns were used.
But the count is one above the wall-only row (4 gained, 3 lost against it),
and both rows converted 4 of the base run's 11 turn-limit fails. On the
count, twice the turns is not separated from a redraw. SCORE does move (87.4
against 79.9 and 83.2, where the harness 11 row read 82.8 before the LANG
fix of 2026-12-21; SOLVE 87.7 where every earlier Hy4 T2 row has 81.5).
Cost: 2.55 times the prompt tokens.

**GLM's wall hid its turn limit.** 11 of its 12 base fails ended on the wall.
Given four times the wall, 10 of those 11 failed again, 7 at the 60-turn
limit. With twice the turns as well it reads 58: none of those 7 passed (5
ran to 120 of 120 turns again, 2 stopped on their own after 103 and 110),
and the one gain that used the budget, `168_linearizability_kv_a` at turn
102, is matched by three losses. On GLM the count followed neither the wall
nor the turns, at 6.09 times the base prompt tokens.

**Three of the four 5090 models do not convert.** On Qwen4 Q5, 17 units used the extra
turns and none of the base run's 8 turn-limit fails passed. The transcript
audit found where the turns went: two units looped for 69 and 81 consecutive
turns on calls that differed only in a file name, which the repeat guard
does not see.

**Qwen3.8 does.** 58 raw against 52: 5 of its 7 gains took more turns
than the base limit allows (at turns 70 to 111) and 3 of those also ran
past the base wall; the other 2 passed inside the base limits. Its base run
ended 9 of its 19 fails at the wall, where the other 5090 base rows end 0
to 2 there, so it is the fast model whose budget looked most like the slow
models'. Turns and wall were raised together, so the row does not say which
one mattered. One run, one seed; the arm ran in two parts four days apart,
at comparable speed (102.8 and 104.7 completion tokens per wall second).

**What the extra budget did, unit by unit.** A gain is only evidence for
the budget if the unit used it. The table counts, for each larger-budget row,
the units that ran past a base limit, how many of those passed, and how many
of those passes were base fails (a conversion in the strict sense). 5090
counts are raw.

| Row | Net | Units past the base turn limit: ran, passed, converted | Units past the base wall: ran, passed, converted | Base turn-limit fails that passed | Base wall fails that passed |
|---|---|---|---|---|---|
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), wall only | +4 | 0 | 14, 9, 5 | none in the base | 5 of 9 |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), turns and wall | +5 | 12, 8, 5 | 15, 10, 6 | none in the base | 5 of 9 |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), wall only (partial, cache off; superseded) | +5 | 0 | 17, 14, 5 | none in the base | 5 of 8 |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), wall only (cache on) | +1 | 0 | 8, 4, 2 | 0 of 1 (the unit lost to infrastructure) | 2 of 7 |
| Hy4, wall only | +5 | 0 | 3, 2, 2 | 4 of 11 | 1 of 2 |
| Hy4, turns and wall | +6 | 21, 11, 4 | 7, 3, 3 | 4 of 11 | 2 of 2 |
| GLM, wall only | −2 | 0 | 16, 5, 1 | none in the base | 1 of 11 |
| GLM, turns and wall | −1 | 11, 2, 1 | 17, 7, 1 | none in the base | 2 of 11 |
| Qwen4 Mix-33G, turns and wall | 0 | 22, 9, 2 | not counted here | 5 of 14 | none in the base |
| Qwen4 SC117 Q5, turns and wall | 0 | 17, 5, 0 | not counted here | 0 of 8 | 0 of 2 |
| Inkling SC117, turns and wall | +1 | 23, 5, 1 | not counted here | 1 of 18 | none in the base |
| Qwen3.8, turns and wall | +6 | 25, 12, 5 | 17, 6, 3 | 2 of 7 | 3 of 9 |

Hy4's 11 counts every base fail that ended on turn 60 of 60. One of them,
`183_heston_little_trap`, was also killed by the wall on that turn and is
counted in the wall column too (10 turn-limit only, 2 wall, 4 own stops = 16
fails).

Three readings follow.

- **Strict conversions past the turn limit: 5 for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), 4 for Hy4, 1
  for GLM; 2, 0 and 1 for the three Qwen4 and Inkling builds, 5 for
  Qwen3.8.** Between 11 and 25 units ran past the base turn limit on every
  model. What differs is what happened there. On DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) and Hy4 5 of 12
  and 4 of 21 such units were conversions, on Qwen3.8 5 of 25; on GLM 1 of
  11 and on the other 5090 builds 2 of 22, 0 of 17 and 1 of 23, so there
  the extra turns went to units that passed anyway or failed anyway.
- **Hy4's two budget rows convert the same number of base turn-limit fails
  (4 of 11), but not the same way.** With wall alone the four passed at the
  base turn limit. Two passed inside the base wall (`163_bigint_divmod_c`
  and `_f`): nothing in the arm could have caused that, so they are a
  redraw. Two passed after it (`168_linearizability_kv_c` at 4,819 s and
  `_f` at 3,861 s) and needed the longer wall. With twice the turns, two of
  the four passed on turn 120 of 120 (`168_linearizability_kv_c`,
  `183_heston_little_trap`): those passes could not exist at the base
  limit. The other two passed at turns 32 and 44, inside it. The count
  cannot tell these apart. The turn numbers and the clock can.
- **A fail at a limit is not the same as a fail because of the limit.** Hy4
  failed 11 units at its turn limit in the base run (one of them also a
  wall kill, as noted under the table). With twice the turns,
  6 of its 10 fails still ended at the limit, now doubled. GLM failed 11 at
  the wall; with four times the wall, 10 failed again. The limit a unit
  ends on names where the run stopped, not what it lacked.

**What a unit costs.** Extra prompt tokens over the base run, divided by the
net units gained:

| Row | Extra prompt tokens | Net units | Prompt tokens per net unit | Unit-hours, base to arm |
|---|---|---|---|---|
| Hy4, wall only | 6.9M | +5 | 1.4M | 19.8 to 22.8 |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), wall only | 18.0M | +4 | 4.5M | 23.9 to 35.2 |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), wall only (partial, session cache off) | 24.0M | +5 | 4.8M | 22.4 to 43.7 |
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), wall only (session cache on) | 10.8M | +1 | 10.8M | 21.2 to 26.1 |
| Hy4, turns and wall | 58.5M | +6 | 9.7M | 19.8 to 28.4 |
| DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), turns and wall | 83.3M | +5 | 16.7M | 23.9 to 40.9 |
| Inkling SC117, turns and wall | 88.3M | +1 | 88.3M | 4.7 to 7.0 |
| Qwen3.8, turns and wall | 89.7M | +6 | 14.9M | 12.0 to 19.7 |
| GLM, wall only | 36.1M | −2 | no gain | 29.4 to 44.4 |
| GLM, turns and wall | 103.0M | −1 | no gain | 29.4 to 57.1 |
| Qwen4 Mix-33G, turns and wall | 72.1M | 0 | no gain | 3.9 to 6.2 |
| Qwen4 SC117 Q5, turns and wall | 63.9M | 0 | no gain | 7.6 to 13.0 |

Wall is the cheap budget and turns are the expensive one, by a factor of
about 3.7 on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) and about 7 on Hy4, per net unit. The reason is mechanical: every extra turn
resends the conversation, so prompt tokens grow roughly with the square of
the turn count, while a longer wall at the same turns only lets slow turns finish.
Against base runs of 0.40M (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)) and 0.53M (Hy4) prompt tokens a unit,
a unit bought with turns cost the tokens of 42 and 18 whole base units. Hy4's wall-only
figure is flattered by the redraw inside it (section 4.10 above): the
honest reading is that its wall was nearly free and bought little.

**The design consequence.** A fixed doubled turn limit for every unit is the
wrong shape. Most units finish well inside the base limit and are unaffected;
the cost is concentrated in the 11 to 25 units that run on, and on GLM and
three of the four 5090 models almost none of that spend converts. A budget that extends a unit only
when it is still making progress (a new passing test, a file that compiles
where it did not) would keep the conversions and drop most of the cost. No
arm has measured this. It is experiment 9 in section 9.

### 4.11 Weights variants as a control

The same harness on different builds of one model bounds how much of a
difference is the weights.

| Model | Builds at T2 | Readings |
|---|---|---|
| Inkling 2 Mini | stock; Derisked (abliterated); SC117 (abliterated) | 53, 52; 49, 51; 51, 51 |
| Qwen4-35B-A3B (raw counts) | Mix-33G; SC117 Q5; stock Q5; SC117 Q8 | 54, 57, 54, 54; 55, 55; 54; 53 |
| Qwen4-35B-A3B on another engine (raw counts) | SC117 Strata Balanced pack on the Strata engine | 47, 50 (seed repeat) |
| DeepSeek-V4.1-Flash, harness 11 | 1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw); 1214 (Mia EXL3 v3, 2.9 bpw); 1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 61, 63; 62, 62, 63; 65, 63 (recipe v1.4.1 and v1.4.2, section 10) |

The harness 9 Qwen4 rows (Mix-33G, its seed repeat, SC117 Q5, stock Q5 and
Q8) carry 0, 6, 1, 2 and 2 unrecovered `server_error` units, counted as
fails.

Abliteration costs at most a few units and is inside the spread on both
models. Quantization level from Q5 to Q8 on Qwen4 does not move the count.
Neither is a harness finding. Both say that a harness comparison across
builds of one model is safe to within the margin.

That holds on one engine. The same Qwen4 with the same switches on the
Strata engine and SC117's Balanced pack reads 47 raw (Q4ST-T2-H11), 6 below
the lowest of the seven GGUF readings, with 2 units gained and 9 lost against
Mix-33G and 3 and 11 against SC117 Q5. Engine, pack format, KV cache type and
draft head all differ at once, and it is one seed, so the cause is not
separated. One mechanism is measured: this engine leaves 2,048 of the 8,192
reply tokens for the answer, and a tool call cut there is dropped, so the
turn comes back empty and the cut-call rule of section 4.9 never sees it
(62 capped replies, 44 empty; 38 of the 62 in units every Qwen4 build
fails). The report is
[V5_QWEN4_STRATA_RTX5090-2026-12-14](V5_QWEN4_STRATA_RTX5090-2026-12-14.md).
A row is a model, its weights, its engine and its harness; a comparison
across engines is not covered by the margin above.

The seed repeat (Q4ST-T2-S1, 2026-12-15) reads 50 raw: 3 below the lowest
GGUF reading, where the first run was 6 below, with 10 units gained and 7
lost against it. Both Strata readings are below all seven GGUF readings
(mean 48.5 against 54.6), and the paired sign tests against each GGUF row
no longer come near 0.05 (p = 0.27 to 0.55). So the direction held on a
second seed and the size did not. At the unit level the first run was one
draw: four of its five Strata-only fails passed on the second. The
reply-cap mechanism repeated (49 capped replies, 35 empty).

**The second DeepSeek pack (2026-12-15 and 16).** DeepSeek-V4.1-Flash-1214
(Mia EXL3 v3, 2.9 bpw) is a different model from DeepSeek-V4.1-Flash-1017
(Mia EXL3 EAQ v1.1-v2, 2.9 bpw) on the board, served on the same pair by
TensorFold through Mia's two-Spark 1214 recipe, on the same harness 11 tree
and switches. Its two T2 readings are 62 and 62, against 61 and 63 for the
1017 pack: 2 units gained and 1 lost against DS-T2-H11. Its wall-only
reading is 67 (partial) against 65. On the count the two packs are not
separated. Two things differ besides the weights, and the rows name both.

- **The serving configuration.** DS1214-T2-H11 ran the recipe at 209f390
  with TensorFold's session (prefix KV) cache off; DS1214-T2-H11-CACHE ran
  the recipe at 67f7fe4 with it on. Same count, 2 units swapped each way,
  SOLVE equal (90.8), SCORE 89.1 against 89.6 through LANG (92.3 against
  89.6 before the LANG fix of 2026-12-21, which reversed the order). Speed changed:
  28.4 completion tokens per agent-second against 21.6, 1,155 turns against
  909, 10 wall-stopped units against 13. Two changes at once, so neither the
  recipe version nor the cache is isolated; on the count, both together did
  nothing measurable.
- **The cut-call detector.** On the 1214 pack TensorFold returned 5, 8 and
  19 cut tool calls (in the three rows) in the form harness 11 recognises,
  where on the 1017 pack it returned them as text that the rule cannot see
  (section 4.9). All 32 were answered as turns. The weights and the recipe
  changed together, so which of them changed the format is not known; the
  rule now acts on this serving setup and still has no isolating pair
  there.

The 1214 rows' failure audits (`evals/audit/reviews/ds1214-*`) classed all
21 fails across the three rows TRUE_FAIL. Two behaviours of section 4.13
recur on the newer pack: thinking to the cap with no call (up to 8
consecutive capped turns and no file written in `168_linearizability_kv_c`
and `_e`), and, with four times the wall, a late rewrite that broke a
version the model's own checks had passed (`163_bigint_divmod_e`,
`183_heston_little_trap`), behaviour 4, first seen on Qwen4.

**A third DeepSeek pack (2026-12-16).** DeepSeek-V4.1-Flash-1214-DERISKED
(Mia EXL3 v3, 2.9 bpw, abliterated), a weight edit of the 1214 model that
changes refusals, read 65 at T2 (DS1214D-T2-H11-CACHE-V141): 5 gained and 2
lost against DS1214-T2-H11-CACHE (62). The weights and the serving recipe
(Mia's v1.4.1, which withholds cut tool calls) changed together, so this
+3 is inside the spread and is not read as an effect of either. Like the
other two abliterated pairs above, it does not show abliteration costing
units. Section 10.6 has the detail.

### 4.12 Where budget lands: the task families

The 71 units are variants of 34 base tasks. Thirteen base tasks pass in
every row below. Of the other nineteen, the table shows the eight on which
the rows differ most: the count of variants passed, base run then larger-budget rows (W = four times the wall, X = twice
the turns as well; 5090 counts raw):

| Base task (variants) | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) base, W, X | Hy4 base, W, X | GLM base, W, X | Qwen4 Mix base, X | Qwen4 Q5 base, X | Inkling SC117 base, X | Qwen3.8 base, X |
|---|---|---|---|---|---|---|---|
| 163_bigint_divmod (6) | 6, 4, 5 | 2, 6, 4 | 5, 5, 5 | 3, 2 | 6, 4 | 1, 1 | 3, 4 |
| 168_linearizability_kv (6) | 0, 2, 3 | 0, 3, 2 | 1, 0, 1 | 2, 1 | 0, 0 | 0, 0 | 0, 0 |
| 122_gemm_blocked (5) | 5, 5, 5 | 5, 4, 5 | 5, 5, 5 | 3, 4 | 4, 3 | 3, 3 | 3, 3 |
| 183_heston_little_trap (1) | 0, 1, 1 | 0, 0, 1 | 1, 1, 1 | 0, 1 | 0, 0 | 0, 0 | 0, 1 |
| 190_autograd_mlp (1) | 0, 1, 1 | 0, 0, 0 | 0, 0, 0 | 0, 0 | 0, 0 | 0, 0 | 0, 0 |
| 192_pike_regex (1) | 0, 1, 1 | 0, 0, 0 | 0, 0, 0 | 0, 0 | 0, 0 | 0, 0 | 0, 0 |
| 173_taskgroup_cancel (1) | 0, 1, 0 | 0, 0, 0 | 0, 0, 0 | 0, 0 | 0, 0 | 0, 0 | 0, 1 |
| 195_riscv_insn_budget (1) | 1, 1, 1 | 0, 0, 0 | 0, 0, 0 | 0, 1 | 1, 1 | 0, 0 | 0, 0 |

- **Budget lands on four base tasks.** Linearizability checking (168), the
  Heston pricer (183), the autograd MLP (190) and the Pike regex VM (192)
  account for 11 of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s 12 gained units across its two budget rows
  and 3 of Hy4's 6 with twice the turns. Qwen3.8's gains land elsewhere as
  well as here: two big-integer units, two biquad units (167), 173, 176 and
  183; none on 168. They are the long-build tasks of
  the suite: each needs a design, an implementation of a few hundred lines
  and a debugging loop against hidden cases.
- **Two of them separate the models.** 190 and 192 pass for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) at
  either larger budget and for no other model in these rows. Budget there
  is necessary and not sufficient.
- **Big-integer division (163) is the spread, not the budget.** Its count
  rises and falls with no relation to the budget: both ways on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)
  (6, 4, 5) and Hy4 (2, 6, 4), down on Qwen4 Q5 (6, 4) and Qwen4 Mix (3, 2),
  level on GLM (one unit swapped each way, then level again) and on Inkling, up on Qwen3.8 (3, 4). Most of the churn between
  two runs of one setup in section 3.3 is this base task and 168. A suite
  revision that wants a tighter spread should look at these two first.
- **One base task (173) passes twice in 17 rows** (DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) with four times
  the wall, Qwen3.8 with twice the turns and wall). It is at the edge of what
  any of these models does on this harness.

### 4.13 Why units fail

Two audits read every failed transcript of one run each.

| | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), Spark pair (10 fails) | Qwen4 Mix-33G, 5090 (17 fails) |
|---|---|---|
| Limit that ended the unit | the wall, 9 of 10; none reached the turn limit | the turn limit, 14 of 17; none reached the wall |
| Primary cause: model | 4 | 13 |
| Primary cause: budget | 2 | 2 |
| Primary cause: harness | 4 | 1 |
| Primary cause: task | 0 | 1 |
| Capped replies with no call | 103 in failed units, 79% of their wall | 89 of 920 turns in failed units |

Seven behaviours recur. They are the study's list of what a next harness
should address.

1. **Thinking to the cap without acting** is the largest single cost on both
   models and both engines.
2. **Loops the repeat guard cannot see.** One unit wrote 33 numbered test
   files with the same result.
3. **No awareness of the turn count until the end.** The model's reasoning
   first mentions the budget at turn 58 of 60 in 10 of 14 turn-limit units.
   Both long loops broke on the turn the "3 turns left" notice appeared.
4. **Late turns that make things worse.** Five units ended with a worse file
   than an earlier one.
5. **A correct answer never saved.** One unit had a correct solution in a
   scratch script with 270 s left and did not write it to the graded path.
6. **Cut calls recover at a cost.** The retry often goes through a shell
   heredoc, which skips the edit diagnostics.
7. **Cut calls are invisible on one engine.**

## 5. Infrastructure findings that changed results

These are not harness features, but each one moved numbers, and a study that
omits them would overstate its own precision.

- **A broken interpreter scored 22 units as model failures** until the harness
  host's toolchains were pinned and an agent's startup death became an
  unscored infrastructure row.
- **A path regex kept a sentence's final period** and made the done-check
  demand a file that could not exist. It cost GLM 107 turns in one arm and
  led one agent to search the machine for the checker, where it read a cached
  validation result. Three passes were withheld.
- **The agent's `python3` was not the validators'.**
- **The validator's lint matched a word inside a comment** and failed a
  correct solution.
- **A validator rule fails every threaded Rust solution on Linux** (seven so
  far, across five models' worth of attempts). Each is replayed by hand.
- **The harness host slept** during two arms. 29 rows in flight were voided
  and rerun.
- **A shared Python environment was rebuilt by a run from an older tree**,
  refusing three queued arms.

The lesson for method: before attributing a difference to a model or a
harness change, rule out the host. In this campaign the host explained more
single-arm surprises than any model did.

## 6. What is believed, graded

| Claim | Grade | Basis |
|---|---|---|
| Thinking is the largest lever | supported, far outside the margin | +15 on GLM, one run, thinking and a doubled wall together; every later model runs with it |
| A wall-scaled turn budget and loop guards help | supported | +5 and +5 on GLM, thinking off, single runs |
| An 8,192 reply cap helps a slowly served model | established for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw); supported for Hy4 and GLM | three one-variable pairs; bundles elsewhere |
| A 4,096 cap is no gain over 8,192 | supported | one pair, 3 in and 3 out |
| The forced-act turn reliably produces a call where thinking off is honoured | established | 79 of 79 on TensorFold |
| The forced-act turn fails where thinking off is not honoured | established | 18 of 68 on Basalt |
| The forced-act turn raises the count over the nudge | not separated | +3 once, inside a 4-unit spread; −2 bundled |
| Planning lines help | supported | two one-variable pairs, 6 in and 1 out, one model |
| A frozen procedure pack hurts | rejected | −3 twice, nothing gained |
| Diagnostics, verify-done, environment block, wall warnings help | not separated | −1 on GLM bundled; no isolating arm |
| A Zig pack helps Zig | supported | 0 to 3 of 6 thinking off; transcript evidence thinking on |
| Packs for other languages help | not supported | no non-Zig knowledge failure under thinking |
| The cut-call rule raises the count | rejected as a score lever; kept as a correctness fix | three llama.cpp pairs: 0, 0 and −2 raw |
| More wall converts for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | supported, at the margin against one base reading | +4 (wall only, equal to the 4-unit margin) and +5 (turns and wall) against a base of 61; the base's seed repeat is 63 and the setup's highest base-budget reading is 65 |
| More wall converts for DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | not separated (lowered 2026-12-17 from "supported, partial") | two readings that disagree: +5 (partial, session cache off, superseded) and +1 (cache on, recipe 67f7fe4, one unit lost to infrastructure); 5 of 8 and 2 of 7 wall-ended fails passed |
| The 1214 pack and the 1017 pack differ at T2 | not separated | 62 and 62 against 61 and 63; 63 (cache on) and 67 (partial) against 65 at four times the wall |
| The DERISKED edit of 1214 changes the count | not separated | 65 (v1.4.1) and 63 (v1.4.2) against 62, 62 and 63, with the recipe version (cut calls withheld from v1.4.1 on) changed too; inside the 1017 pack's 61 to 65 |
| The session cache changes the count | not separated | 62 against 62 with the recipe version changed too; speed 28.4 against 21.6 completion tokens per agent-second |
| A looser reply cap or no act nudge changes a band-3 model's count | not separated (Qwen4 Mix-33G only) | 54 (cap 32,768), 55 (cap 16,384, Q4-T2-C16-H11) and 54 (nudge off) raw against a same-queue control of 54; fails end on the turn limit in every arm |
| The gain from a looser budget grows with band | a tendency, not established | band means +3.3 (+4.7 with the superseded partial row), +2.0 and +1.75 at draft 0.8; with every budget reading boarded since, each against its own base, +2.0, +2.0 and +1.2 (2026-12-26): the top band no longer leads; each lower band holds one row larger than the top band's smallest; bands coincide with platforms (section 7.4) |
| A tight harness helps lower-band models | not established; the tighter-than-T2 direction is not measured | looser budgets moved bands 2 and 3 by −2 to +6, never below −2 (pure budget rows only; the bundled Q4-T2-J4-COMBO-H11, a `budget_of` row that adds the forced act, planning lines and temperature 1.0, read −4 raw against its control Q4-T2-J4-H11); a looser cap bundle cost Hy4 5 (HY4-C, harness 9); no arm tightened a lower-band model below T2 (section 7.4) |
| More turns convert for Hy4 | not separated | +6 against a base of 55, but +1 against the wall-only row at 60; 4 gains used the extra turns |
| More budget converts for fast models | not supported in general; supported once, for Qwen3.8 | four 5090 pairs, +0, +0, +1 and +6 raw; Qwen3.8's is the one whose base run was wall-bound, one run, turns and wall raised together |
| More turns convert for GLM | not supported | 58 against 59 at twice the turns and eight times the wall, 57 at four times the wall alone; 0 of the 7 turn-limit fails of the wall-only row passed |
| Abliteration costs coding ability | not separated | inside the spread on two models |
| A harness comparison across builds of one model is safe across engines | not supported | Qwen4 on Strata reads 47 and 50 raw on two seeds against 53 to 57 on llama.cpp; the second reading is inside the 4-unit margin of the lowest GGUF reading; four differences at once |
| One reading of an arm is good to about one unit | rejected | seed repeats inside one harness version differ by 2, 2, 3 and at least 3 (the 3 with 17 units changing sides); readings across a harness version by up to 5 |

## 7. The harness, by model class

### 7.1 The common core

Every model gets these. Each is either established, or costs nothing and is
a correctness property.

- Thinking on, with the wall scaled so that thinking does not eat the turn
  count.
- A turn budget tied to the wall, stated up front, with a notice near the
  end.
- Guards on repeated identical calls and no-op plan updates.
- A capped, call-free reply keeps the tail of its reasoning for the next
  turn.
- A cut tool call is answered as a turn and never retried verbatim.
- A context overflow is a model outcome.
- A sealed sandbox, a pinned toolchain, and the validators' own interpreter
  on the agent's path.
- A pack for any language whose toolchain is newer than the model's
  training.

### 7.2 The per-model settings

| Setting | Slowly served, large (Spark-pair class) | Fast, single card (5090 class) |
|---|---|---|
| Per-reply cap | 8,192. A capped reply costs minutes; halve the cost. Do not go to 16,384 | 8,192 as measured. A larger cap cost nothing on Inkling and bought nothing |
| Turns per second of wall | the default (one turn per 15 s) binds late on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), where the wall binds first, and binds first on Hy4. Twice the turns converted 5 units on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) and 4 on Hy4 past the base limit, at about 3.7 and 7 times the prompt-token cost per net unit of wall alone; on GLM 1, with no net gain | the default binds first. Inkling's turns take 8 to 9 s. Raising turns alone has not been measured; twice the turns and wall converted 5 units on Qwen3.8 and 0 to 2 on the other three builds (section 4.10) |
| Wall | the binding limit for DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw): four times the wall is +4. For GLM it only uncovers the turn limit | not reached by Inkling at T2; reached by Qwen3.8 on 9 and 10 units and by the Qwen4 Q8 build on 7 |
| Breaking a stall | forced-act turn where a probe shows thinking off is honoured (TensorFold). Otherwise the nudge | the nudge. On Basalt a forced turn costs more than it saves. A small explicit thinking budget on the forced turn is the untested alternative |
| Where the next gain is | the stall (79% of failed units' wall on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)) and early design commitment | loop detection on results, a running turn count, and protecting a working file in the last turns |

### 7.3 What "band" means here

The study does not have a clean capability axis. It has two hardware classes
in which size and speed are confounded: the larger models are also the slowly
served ones. Three statements survive that confound.

- **Speed sets which limit binds.** This is arithmetic, and it holds whatever
  the model's strength.
- **A stronger model converts budget; a weaker one does not.** DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s
  fails were 4 model-caused of 10 and it converted a larger wall. Qwen4's
  were 13 model-caused of 17 and it converted nothing. Hy4 sits between:
  it used doubled turns on four units, and the two hardest long-build tasks
  stayed out of reach at any budget (section 4.12). Two readings sit across
  this line. GLM, a large model, converted almost nothing at either larger
  budget. Qwen3.8, the lowest-ranked model of the 5090 class, converted 5
  units past its turn limit with twice the turns and wall; its base run was
  the one fast row bound by the wall. So the statement holds as a tendency,
  one run per model, and which limit binds predicts conversion at least as
  well as strength does. The harness can remove the fails it causes and
  lift a limit. It cannot supply a design the model does not find.
- **Scaffolding matters more the weaker the configuration.** Runner fixes
  were worth +10 to GLM with thinking off. With thinking on, the same class
  of fix (the assists) was worth nothing measurable. Thinking absorbed much
  of what scaffolding was compensating for.

### 7.4 The cross-band view (2026-12-16)

Max's hypothesis, in his words: a tight harness (thinking caps, act
nudges, turn and wall budgets) helps lower-quality models but may constrain
higher-quality ones, which "already manage themselves so well that they can
have looser restrictions". This section groups the models into capability
bands by their v5 results, lays every harness lever out by band, and reads
the hypothesis against the rows on the board. It adds no run. Every cell is
marked MEASURED (a pair on the board isolates the lever on a model of that
band), BUNDLED (the lever changed with something else) or NOT MEASURED.

#### 7.4.1 The banding rule

**A model's pass-count band is the mean raw pass count of all its readings at T2's
budget** (any harness version from 9 on, any seed, any recipe version,
every weights build on one engine; budget readings and other arms
excluded, and so are Qwen4's wave-2 rows at four units at once,
Q4-T2-J4-*, which ran another concurrency and mostly one more switch;
the four the board records as repeats (`replicate_of`), 52, 52, 54 and 54, would put the
GGUF builds' mean at 54.0, band 3 either way): **band 1 at 61 or
more, band 2 from 56 to 60, band 3 at 55 or less.** The reference is kept
apart, because it ran under its own scaffold.

The band is this study's own grouping by pass count (draft 0.8 called it a
tier). It is not the Tier column of the board (`docs/RESULTS.md`), which is a
paired-bootstrap confidence tier at 0.90 over each model's ranked row; the
two can disagree: the board puts Qwen4 Mix-33G (Q4-T2-H11) and Inkling stock
(INK-T2-STOCK-H11) in its tier 2 and the Strata row (Q4ST-T2-H11) in a tier
4, and all three are band 3 here.

| Band | Model | T2 readings (raw) | Mean | SCORE of those rows | Platform | Where its fails end at T2 (harness 11) |
|---|---|---|---|---|---|---|
| reference | Claude Opus 5.5 (Claude Code's tools, no turn or reply cap) | 71 | 71 | 100.0 | API | none failed at T2's wall scale; 3 at half of it |
| 1 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 65, 61, 63, 62 | 62.8 | 85.1 to 94.9 | Spark pair, TensorFold | the wall |
| 1 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 62, 62, 63, 62 | 62.25 | 89.1 to 90.3 | Spark pair, TensorFold (recipe 209f390, 67f7fe4, v1.4.2, v1.4.5) | the wall |
| 1 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 65, 63, 65, 64 | 64.25 | 89.7 to 94.9 | Spark pair, TensorFold (recipe v1.4.1, v1.4.2, v1.5.2, v1.6.1) | the wall |
| 2 | GLM-5.3-Flash (EXL3, 4 bpw) | 59 | 59.0 | 82.8 | Spark pair, TensorFold | the wall |
| 2 | Hy4-flash (NVFP4) | 60, 55 | 57.5 | 83.4, 79.9 | Spark pair, vLLM | the turn limit |
| 3 | Qwen4-35B-A3B, four GGUF builds | 54, 57, 54, 54, 55, 55, 54, 53 | 54.5 | 72.9 to 81.6 | RTX 5090, llama.cpp | the turn limit |
| 3 | Qwen3.8 27B Uncensored MTP | 54, 52 | 53.0 | 72.2, 71.0 | RTX 5090, llama.cpp | the wall and the turn limit |
| 3 | Inkling 2 Mini, three Basalt packs | 49, 51, 53, 52, 51, 51 | 51.2 | 70.6 to 76.4 | RTX 5090, Basalt | the turn limit |
| 3 | Qwen4-35B-A3B, SC117 Strata Balanced pack | 47, 50 | 48.5 | 66.2, 73.5 | RTX 5090, Strata | the turn limit |

Three limits on what the rule can carry:

- **The bands are an ordering, not a separation.** No band-1 reading is
  below a band-2 reading (61 against 60), but adjacent band means are about
  3 units apart (62.25, the lowest band-1 mean, against 59.0; 57.5 against
  54.5), inside the 4-unit margin of a single pair, and bands 2 and 3
  overlap reading for reading (Hy4's 55 against Qwen4's 57). SCORE orders
  the band means the same way, but individual rows overlap (85.1 and up;
  79.9 to 83.4; 81.6 and down): Hy4's harness 11 row at 79.9 sits below
  Qwen4's seed repeat at 81.6 (before the LANG fix of 2026-12-21 the ranges
  were 88.5 and up, 82.8 to 83.4 and 81.6 and down, with no overlap). The
  1017 pack, the stock 1214 pack and the DERISKED pack have four readings
  each, and so does Qwen4 Mix-33G (of the GGUF builds' eight); GLM has one. The DERISKED pack
  is a weight edit of the 1214 model; its readings (65, 63, 65, 64) pooled
  with the stock 1214 readings (62, 62, 63, 62) give a mean of 63.25, band 1
  either way (2026-12-18: the v1.4.2 rows of both packs added; 2026-12-26:
  the stock v1.4.5 row and the DERISKED v1.5.2 and v1.6.1 rows).
- **Band is platform.** Bands 1 and 2 are exactly the Spark-pair models,
  band 3 exactly the 5090 models. A difference between bands is also a
  difference in serving speed (about 15 to 30 against 140 to 500 tokens a
  second per stream), in engine and in harness host. Two models cross the
  line on which limit binds: Hy4 (band 2, turn-bound like the 5090) and
  Qwen3.8 (band 3, ending 9 of its 19 fails at the wall like the Sparks).
  They are the only leverage the data has for telling band apart from the
  binding limit.
- **Which limit binds, by row** (fails ending at the wall / at the turn
  limit / on the model's own stop, harness 11 T2 rows, counted from the
  board's files: an agent exit code of −1 is a wall stop, a final turn equal
  to the unit's limit a turn-limit end):

| Band | Row | Fails | Wall / turns / own stop |
|---|---|---|---|
| 1 | DS-T2-H11 | 10 | 9 / 0 / 1 |
| 1 | DS-T2-H11-S1 | 8 | 7 / 0 / 1 |
| 1 | DS1214-T2-H11 | 9 | 8 / 0 / 1 |
| 1 | DS1214-T2-H11-CACHE | 9 | 7 / 1 / 1 |
| 1 | DS1214D-T2-H11-CACHE-V141 (DERISKED, recipe v1.4.1) | 6 | 6 / 0 / 0 |
| 1 | DS1214D-T2-H11-CACHE-V142 (DERISKED, recipe v1.4.2) | 8 | 7 / 1 / 0 |
| 1 | DS1214D-T2-H11-CACHE-V152 (DERISKED, recipe v1.5.2, added 2026-12-21) | 6 | 5 / 0 / 1 |
| 1 | DS1214-T2-H11-CACHE-V142 (stock 1214, recipe v1.4.2) | 8 | 8 / 0 / 0 |
| 1 | DS1214-T2-H11-CACHE-V145 (stock 1214, recipe v1.4.5) | 9 | 7 / 0 / 2 |
| 1 | DS1214-T2NN-H11-CACHE-V145 (stock 1214, recipe v1.4.5, act nudge off) | 6 | 6 / 0 / 0 |
| 1 | DS1214-T2C32-H11-CACHE-V145 (stock 1214, recipe v1.4.5, the cap at 32,768; a budget reading) | 13 | 13 / 0 / 0 |
| 2 | GLM-T2-H11 | 12 | 11 / 0 / 1 |
| 2 | HY4-T2-H11 | 16 | 2 / 10 / 4 |
| 3 | Q4-T2-H11 | 17 | 0 / 14 / 3 |
| 3 | Q4-T2-H11-UB64 (the repeat) | 17 | 0 / 14 / 3 |
| 3 | Q4Q5-T2-H11 | 16 | 2 / 8 / 6 |
| 3 | Q38U-T2-H11 | 19 | 9 / 7 / 3 |
| 3 | INK-T2-STOCK-H11 | 19 | 0 / 18 / 1 |
| 3 | INK-T2-SC117-H11 | 20 | 0 / 18 / 2 |
| 3 | Q4ST-T2-H11 | 24 | 1 / 18 / 5 |

#### 7.4.2 Every lever, by band

Margins for a single pair: band 1 about 4 units (the 1017 pack's T2 has
read 61 to 65); band 2 not sized by any seed repeat (Hy4's readings across
a harness version span 5); band 3 about 3 to 4 on llama.cpp (Qwen4), 3
with 17 units changing sides on Strata, about 2 on Basalt. Counts are raw;
"6/2" is units gained and lost.

| Lever | Band 1: DeepSeek 1017, 1214 | Band 2: GLM, Hy4 | Band 3: the 5090 models |
|---|---|---|---|
| Thinking on, from off | NOT MEASURED (always on) | MEASURED once: GLM +15 scored (+18 raw, 19/1), with the wall doubled to keep the turn count | BUNDLED: Qwen3.8 L0 to T2, +14 raw across a harness version with every T2 switch |
| Reply cap 16,384 to 8,192 | MEASURED three times (1017): +4 (6/2), +3 (3/0), +3 (5/2) | BUNDLED: Hy4 +5 (7/2) with the assists and the nudge; GLM 56 against 59 across setups | BUNDLED: Inkling −1 (2/3) with three times the turns and an engine patch (I_T3) |
| Reply cap 8,192 to 32,768 | MEASURED twice (1214): at four times T2's wall (recipe v1.4.2) −2 (2/4) against its `T2_w8`, inside the spread of a repeat, 4 of 7 fails then on the 14,400 s wall (`T2_w8_c32`, DS1214-T2-H11-CACHE-V142-W8-C32); at T2's wall (recipe v1.4.5) −4 (2/6) against its T2, all 13 fails on the 3,600 s wall and 6 of them with no file written (`T2_c32`, DS1214-T2C32-H11-CACHE-V145), single seed | NOT MEASURED | MEASURED once: Qwen4 Mix-33G 0 (6/6) against its control; replies at the cap 176 to 31, fails still end on turns. The 16,384 dose (`Q4_T2_c16`, Q4-T2-C16-H11): +1 raw (55, 54 scored; 6 gained, 5 lost against Q4-T2-H11, its `budget_of` base) |
| Act nudge removed (no act prompt) | MEASURED once (1214, recipe v1.4.5): +3 (3/0) against its v1.4.5 T2, single seed, not separated from a redraw (`T2_nn`, DS1214-T2NN-H11-CACHE-V145) | NOT MEASURED | MEASURED once: Qwen4 Mix-33G 0 (4/4) against its control |
| Reply cap 8,192 to 4,096 | MEASURED once (1017): 0 (3/3) | NOT MEASURED | NOT MEASURED (Strata's 6,144-token thinking limit is an engine property, not this lever) |
| Act nudge to forced-act turn | MEASURED once (1017): +3 (3/0) against the base, +1 (3/2) against its seed repeat; 57 of 57 forced turns made a call | mechanism only: GLM 22 of 22 forced turns made a call (inside UP); Hy4 cannot run it (vLLM ignores the switch); count NOT MEASURED | mechanism fails on Basalt (18 of 68); count BUNDLED (Inkling 49 against 49, five switches); llama.cpp NOT MEASURED |
| Cut-call rule, harness 9 to 11 | inert on 1017 (calls arrived as text), 65 to 61, which the harness 9 rerun (62) shows is not the harness; acts on 1214 (32 calls answered), no pair | inert on Hy4 (60 to 55, 0 cut calls); GLM no parity pair | acts on llama.cpp: 0, 0, −2 raw (8, 5 and 18 calls answered); inert on Basalt: −1, 0 |
| Four times the wall, same turns (`_w8`) | MEASURED three times: 1017 +4 (6/2); 1214 +5 (6/1, partial, cache off, superseded); 1214 +1 (3/2, cache on, one unit lost to infrastructure) | MEASURED twice: Hy4 +5 (7/2, 2 of the gains used the wall); GLM −2 (1/3) | NOT MEASURED |
| Twice the turns and more wall (`_x2`) | MEASURED once: 1017 +5 (6/1); 1214 NOT MEASURED | MEASURED twice: Hy4 +6 (6/0; +1 over its `_w8`); GLM −1 (2/3) | MEASURED four times: Qwen4 Mix-33G 0 (5/5), Qwen4 SC117 Q5 0 (4/4), Inkling SC117 +1 (1/0), Qwen3.8 +6 (7/1) |
| Serving configuration | recipe version and session cache together: 0 (2/2) on 1214; speed +31%. Recipe v1.4.1 (cut calls withheld) together with the DERISKED weights: +3 (5/2), BUNDLED | NOT MEASURED (one engine per model) | engine and pack format together: Qwen4 on Strata 6.1 below the GGUF mean over two seeds; direction repeated, size did not |
| Weights build of one model | 1017 to 1214: +1 (2/1) at T2, +2 (4/2) at four times the wall with the 1214 cache off, −2 (2/4) with it on; 1214 to 1214-DERISKED: +3 (5/2), with the recipe version changed too | NOT MEASURED | abliteration and quantization: within 1 to 4 (three Inkling packs, four Qwen4 GGUFs) |
| Seed (noise) | MEASURED: 0 (1/1) on T; 2 (4/2) on T2 | NOT MEASURED: no seed repeat on GLM or Hy4 | MEASURED: Inkling 2 (2/0), Qwen4 at least 3 (5/2), Strata 3 (10/7); an unseeded Qwen4 repeat at another prompt micro-batch (`-ub 64`), 0 (5/5) |
| Assists (diagnostics, verify-done, environment block, wall warnings) | NOT MEASURED alone | BUNDLED: GLM −1 (C to E, with packs) | NOT MEASURED |
| Planning lines | MEASURED twice (1017): +3 (4/1), +2 (2/0) | BUNDLED (GLM UP) | BUNDLED (Inkling UP_8k) |
| Frozen procedure pack | MEASURED twice (1017): −3 (0/3), −3 (0/3) | NOT MEASURED | NOT MEASURED |

The pattern in the table is itself a finding: band 1 has the one-variable
pairs, band 2 has the bundles, band 3 has the budget readings. Almost no
lever is measured in all three bands. The budget levers are the exception,
and they are the only place a cross-band statement can be tested.

#### 7.4.3 Does the gain from a looser budget grow with band?

Every budget reading on the board at draft 0.8, read against its own harness 11 base:

| Band | Row (lever) | Base | Net | Gained / lost | Gains that used the extra budget |
|---|---|---|---|---|---|
| 1 | DS-T2-H11-W8 (wall) | 61 | +4 | 6 / 2 | 5 of 6 |
| 1 | DS-T2-H11-X2 (turns and wall) | 61 | +5 | 6 / 1 | 6 of 6 |
| 1 | DS1214-T2-H11-W8 (wall, partial, cache off; superseded) | 62 | +5 | 6 / 1 | 5 of 6 |
| 1 | DS1214-T2-H11-CACHE-W8 (wall, cache on) | 62 | +1 | 3 / 2 | 2 of 3 |
| 2 | HY4-T2-W8 (wall) | 55 | +5 | 7 / 2 | 2 of 7 |
| 2 | HY4-T2-X2 (turns and wall) | 55 | +6 | 6 / 0 | 4 of 6 |
| 2 | GLM-T2-W8 (wall) | 59 | −2 | 1 / 3 | 1 of 1 |
| 2 | GLM-T2-X2 (turns and wall) | 59 | −1 | 2 / 3 | 1 of 2 |
| 3 | Q4-T2-X2 (turns and wall) | 54 | 0 | 5 / 5 | 2 of 5 |
| 3 | Q4Q5-T2-X2 (turns and wall) | 55 | 0 | 4 / 4 | 0 of 4 |
| 3 | INK-T2-SC117-X2 (turns and wall) | 51 | +1 | 1 / 0 | 1 of 1 |
| 3 | Q38U-T2-X2 (turns and wall) | 52 | +6 | 7 / 1 | 5 of 7 |

Budget readings boarded after draft 0.8's table, each against its own
`budget_of` base (added 2026-12-26; raw counts; "used the extra budget"
not counted for these rows):

| Band | Row (lever) | Base | Net | Gained / lost |
|---|---|---|---|---|
| 1 | DS1214-T2-H11-CACHE-V142-W8 (wall, stock 1214, recipe v1.4.2) | DS1214-T2-H11-CACHE-V142, 63 | +3 | 3 / 0 |
| 1 | DS1214D-T2-H11-CACHE-V142-W8 (wall, DERISKED, recipe v1.4.2) | DS1214D-T2-H11-CACHE-V142, 63 | +4 | 4 / 0 |
| 1 | DS1214-T2-H11-CACHE-V142-W8-C32 (wall and the cap at 32,768, recipe v1.4.2) | DS1214-T2-H11-CACHE-V142, 63 | +1 | 3 / 2 |
| 1 | DS1214-T2C32-H11-CACHE-V145 (the cap at 32,768, recipe v1.4.5) | DS1214-T2-H11-CACHE-V145, 62 | −4 | 2 / 6 |
| 1 | DS1214D-T2LOOSE-H11-CACHE-V152 (turns, wall and the 32,768 cap, nudge off; recipe v1.5.2) | DS1214D-T2-H11-CACHE-V152, 65 | +2 | 6 / 4 |
| 3 | Q4-T2-C32-H11 (the cap at 32,768) | Q4-T2-H11, 54 | 0 | 4 / 4 |
| 3 | Q4-T2-C16-H11 (the cap at 16,384) | Q4-T2-H11, 54 | +1 | 6 / 5 |
| 3 | Q4-T2-LOOSE-H11 (turns, wall and the 32,768 cap, nudge off) | Q4-T2-H11, 54 | +3 | 8 / 5 |
| 3 | Q4-T2-J4-RB-H11 (the cap at 16,384 with a server thinking budget, four units at once) | Q4-T2-H11, 54 | +1 | 5 / 4 |
| 3 | Q4-T2-BO3-H11 (three attempts per unit, best of three) | Q4-T2-H11, 54 | −1 | 5 / 6 |

Q4-T2-J4-COMBO-H11 is a `budget_of` row too but is left out of the means:
it adds the forced act, planning lines and temperature 1.0 to the cap
(48 raw, −4 against its control Q4-T2-J4-H11, −6 against Q4-T2-H11). The
v1.4.2 W8-C32 row reads −2 against its `T2_w8` (section 7.4.2); the board's
`budget_of` names the T2 row, so +1 here.

"Used the extra budget" means the gained unit ran past the base wall or
the base turn limit (section 4.10); the rest passed inside the base
budget, a redraw.

| Band | Rows | Mean net | Gained / lost, pooled | Net per base fail | Gains that used the budget |
|---|---|---|---|---|---|
| 1 (the 1214 wall read at its caching-on row) | 3 | +3.3 | 15 / 5 | 10 of 29 (0.34) | 13 of 15 (87%) |
| 1 (draft 0.7: the 1214 wall read at the superseded partial row) | 3 | +4.7 | 18 / 4 | 14 of 29 (0.48) | 16 of 18 (89%) |
| 2 | 4 | +2.0 | 16 / 8 | 8 of 56 (0.14) | 8 of 16 (50%) |
| 3 | 4 | +1.75 | 17 / 10 | 7 of 72 (0.10) | 8 of 17 (47%) |
| 1, every budget row on the board (2026-12-26; the caching-on 1214 wall row, not the partial one) | 8 | +2.0 | 33 / 17 | 16 of 68 (0.24) | not counted for the five rows added |
| 3, every budget row on the board but the COMBO bundle (2026-12-26) | 9 | +1.2 | 45 / 34 | 11 of 157 (0.07) | not counted for the five rows added |

Read with care. The pooled counts are not independent: the two 1017 rows
share a base, as do each Hy4 and GLM pair. Every single pair is within 2
units of the 4-unit margin. And each lower band holds one row larger than
the top band's smallest: Hy4 +6 in band 2, Qwen3.8 +6 in band 3, against
the 1214 pack's +1. The caching-on row (2026-12-17 update) brought the band-1
mean from +4.7 to +3.3; the order of the means held, and the gap from band
1 to band 2 (1.3 units) is now smaller than one pair's margin. With every
budget row boarded since (2026-12-26), each against its own base, the
band-1 mean is +2.0, level with band 2's, and band 3's +1.2: the top band's
lead of draft 0.8 does not survive the later rows, which include the one
budget row that lost more than 2 units, the cap at 32,768 at T2's wall
(−4).

What the table supports: **on average the top open band gained most from
looser budgets, and almost all of its gains used them; in the lower bands
about half of the gains were redraws.** The size of the top band's lead
rests on which 1214 wall reading is counted. It does not separate band from the
binding limit. The band-1 base runs ended 9 of 10, 8 of 9 and 7 of 9 fails
on the wall, the limit every budget row lifts; yet the caching-on 1214 row
converted 2 of its base's 7 wall fails where the caching-off one converted
5 of 8, so a wall-bound base does not guarantee conversion even inside
band 1. In band 3 the one model that
gained, Qwen3.8, is the one whose base run was wall-bound; in band 2 the
wall-bound model, GLM, gained nothing. So each predictor has one
exception: "band" fails on Qwen3.8, "the wall binds" fails on GLM. One run
per row, one seed.

#### 7.4.4 Do the stronger models stay under the thinking cap?

Replies that ran to the 8,192-token reply cap, as a share of all replies
(from the rows' notes and reports, counted by `evals/audit/capped_turns.py`
or the per-model reports; "not recorded" means no whole-run count exists):

| Band | Row | Engine | At the cap / all replies | Share |
|---|---|---|---|---|
| 1 | DS1214-T2-H11 | TensorFold | 110 / 909 | 12.1% |
| 1 | DS1214-T2-H11-CACHE | TensorFold | 131 / 1,155 | 11.3% |
| 1 | DS1214-T2-H11-W8 | TensorFold | 193 / 1,478 | 13.1% |
| 1 | DS1214-T2-H11-CACHE-W8 | TensorFold | 162 / 1,363 | 11.9% |
| 1 | DS1214D-T2-H11-CACHE-V141 (DERISKED, recipe v1.4.1) | TensorFold | 138 / 1,033 | 13.4% |
| 1 | DS1214D-T2-H11-CACHE-V142 (DERISKED, recipe v1.4.2) | TensorFold | 141 / 1,075 | 13.1% |
| 1 | DS1214D-T2-H11-CACHE-V142-W8 (DERISKED, recipe v1.4.2) | TensorFold | 189 / 1,494 | 12.7% |
| 1 | DS1214D-T2-H11-CACHE-V152 (DERISKED, recipe v1.5.2, added 2026-12-21) | TensorFold | 140 / 1,121 | 12.5% |
| 1 | DS1214-T2-H11-CACHE-V142 (stock 1214, recipe v1.4.2) | TensorFold | 143 / 1,140 | 12.5% |
| 1 | DS1214-T2-H11-CACHE-V142-W8 (stock 1214, recipe v1.4.2) | TensorFold | 213 / 1,404 | 15.2% |
| 1 | DS1214-T2-H11-CACHE-V142-W8-C32 (stock 1214, recipe v1.4.2, the cap at 32,768) | TensorFold | 139 / 1,461 | 9.5% |
| 1 | DS1214-T2-H11-CACHE-V145 (stock 1214, recipe v1.4.5) | TensorFold | 148 / 1,078 | 13.7% |
| 1 | DS1214-T2NN-H11-CACHE-V145 (stock 1214, recipe v1.4.5, act nudge off) | TensorFold | 160 / 1,048 | 15.3% |
| 1 | DS1214-T2C32-H11-CACHE-V145 (stock 1214, recipe v1.4.5, the cap at 32,768) | TensorFold | 33 / 836 | 3.9% |
| 1 | DS-T2-H11 (1017) | TensorFold | not recorded; 103 in its failed units | not recorded |
| 2 | GLM-T2-X2 (the doubled budget) | TensorFold | 194 / 2,224 | 8.7% |
| 2 | Hy4, any row | vLLM | not recorded | not recorded |
| 3 | Q38U-T2 | llama.cpp | 305 empty / 2,037 (empty ones only) | 15.0% or more |
| 3 | Q38U-T2-X2 | llama.cpp | 420 / 3,284 | 12.8% |
| 3 | Q4-T2-H11 | llama.cpp | not recorded; 89 of 920 turns in its failed units | not recorded |
| 3 | Q4-T2-H11-UB64, Q4-T2-NN-H11 (the control, the nudge off) | llama.cpp | 176 / 1,926; 154 / 2,017 | 9.1%; 7.6% |
| 3 | Q4-T2-C32-H11 (the 32,768 cap) | llama.cpp | 31 / 2,134 at 32,768 | 1.5% |
| 3 | INK-T2, INK-T2-S1 (Derisked) | Basalt | 293 / 1,935; 240 / 1,911 | 15.1%; 12.6% |
| 3 | INK-T2-STOCK, INK-T2-SC117 | Basalt | 190 / 2,032; 141 / 1,996 | 9.4%; 7.1% |
| 3 | Q4ST-T2-H11, Q4ST-T2-S1 | Strata | 62 / 2,289; 49 / 2,285 | 2.7%; 2.1% |

The top open band runs to the 8,192 cap on 11 to 15% of its replies (the
two rows at a 32,768 cap reach it on 9.5% and 3.9%; 13.4% on
the DERISKED pack, where recipe v1.4.1 also turns some cut calls into
empty capped replies, so its figure is not like-for-like): inside the
band-3 range (2 to 15%) and above GLM's 8.7%. Nothing here shows a stronger
model staying under the cap. The spread inside band 3 follows the engine
more than the model: Basalt's unpatched build adds empty capped turns
(upstream #588), Strata keeps 2,048 tokens of the cap for the answer, and
llama.cpp lets thinking run to the whole cap. A cross-band comparison of
this rate is therefore an engine comparison as much as a model one. The
reference model ran with no reply cap, so its rate is NOT MEASURED.

#### 7.4.5 Does a tight setting help the lower bands?

- **No arm has made a band-2 or band-3 model's setting tighter than T2.**
  No 4,096 cap, no halved turns, no halved wall below T2's on those models.
  The direction "tight helps weak" is NOT MEASURED.
- **A looser budget never cost a lower-band model more than 2 units; a
  looser cap once cost 5, in a bundle.** (Pure budget rows only; the
  bundled Q4-T2-J4-COMBO-H11, a `budget_of` row with the forced act,
  planning lines and temperature 1.0 added, read −4 raw against its control
  Q4-T2-J4-H11.) The eight lower-band budget rows
  above read −2, −1, +5, +6, 0, 0, +1 and +6, five of them inside 2 units
  of the base, at 1.2 to 6.1 times its prompt tokens. Two lower-band
  setups loosened the reply cap to 16,384: Inkling's I_T3 (with three
  times the turns and an engine patch) read 52 against 53, and Hy4's HY4-C
  (GLM's best setup: no assists, no nudge) read 55 against HY4-T2's 60
  (harness 9, 7 gained and 2 lost going to T2). HY4-C is the one
  lower-band reading in the direction of "tight helps weak". It is a
  bundle of three changes, one run, one unit past the margin, on a model
  served at Spark speed, where the cap's time cost (section 4.3) applies
  whatever the band. For the lower bands, then: a tight budget is cheaper
  at about the same count, and a tight cap helped once, on a slowly served
  model, in a bundle.
- **The one tighter setting with repeated evidence helped the top open
  band.** The 8,192 cap against 16,384 is +3 to +4 three times on the 1017
  pack (section 4.3). At T2's wall this runs against "a tight harness
  constrains the stronger model". The mechanism measured is time: at about
  30 tokens a second a capped 16,384-token reply costs about nine minutes
  of a 60-minute wall. Whether the cap constrains the same model once the
  wall no longer binds was measured twice at 32,768 on the 1214 pack:
  at four times the wall (2026-12-18/19) −2 against its `T2_w8`, inside the
  spread, with the wall binding again, and at T2's wall (2026-12-19) −4
  against its T2 (section 10.2; section 7.4.6, arm 4).
- **Scaffolding mattered most in the weakest configuration, not the
  weakest model.** Runner fixes bought GLM +10 with thinking off and the
  assists nothing measurable with thinking on (section 7.3). That is the
  same model at two strengths, a within-model version of the hypothesis,
  and it is consistent with it, one run per arm.
- **The reference converts extra wall too.** Claude Opus 5.5 under its own
  scaffold, no turn or reply cap, passed 68 at the base wall and 71 at
  twice it (T2's wall scale): the same run read against two clocks, not an
  arm.

#### 7.4.6 Verdict, and the arms that would settle it

**On the data on hand, the hypothesis is half supported and half open.**
The half about stronger models is supported as a tendency: the top open
band converts looser budgets more consistently than the bands below it
(+4, +5, +1 at draft 0.8, the superseded partial row read +5; nearly every
gain used the budget), and so does the reference. With the budget rows
boarded since, each against its own base, band 1's eight rows read −4 to
+5, mean +2.0, level with band 2 (section 7.4.3): the tendency rests on
the rows of draft 0.8.
But the tight setting with the best evidence, the 8,192 reply cap, helped
that same top band, and the top band runs to the cap as often as the bands
below it, so "manage themselves" is not visible in the thinking length.
The half about weaker models is neither established nor refuted: looser
budgets left the lower bands' counts flat at a higher cost, a looser cap
cost Hy4 5 units once in a bundle (the time mechanism of a slowly served
model explains that as well as its band does), and no arm has tightened a
lower-band setting below T2. Every band is also a platform, so what
looks like a band effect may be the binding limit (Qwen3.8 is the
exception that suggests so; GLM is the exception that suggests not).

Arms that would settle it, by information per unit-hour:

1. **A speed-matched wall on a 5090 model.** Qwen4 Mix-33G at T2 with the
   wall scaled down until its tokens per unit match the Spark pair's, then
   the same with four times that wall. It makes a band-3 model wall-bound
   like band 1 and asks whether it converts the wall as band 1 does. 5090
   hours only.
2. **A band-3 model served on the Spark pair** (Qwen4-35B-A3B at T2 and
   `T2_w8`): the same question from the other side, with the platform held
   equal.
3. **Tighter than T2 on bands 2 and 3**: a 4,096 cap and, separately, half
   the turns on Qwen4 Mix-33G and on GLM, with the same arm on
   DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) for symmetry. The
   direction "tight helps weak" has no arm at all.
4. **The cap loosened with the wall lifted**: `T2_w8` at a 16,384 cap
   against `T2_w8` at 8,192, on DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9
   bpw) and on Qwen4 Mix-33G. It asks whether the cap constrains a strong
   model once time is not the limit. (Run 2026-12-19 at a 32,768 cap on
   the 1214 pack, recipe v1.4.2: 64 against 66, 2 gained and 4 lost; the
   larger replies made the 14,400 s wall bind again. Section 10.2.)
5. **Stall handling loosened**: the nudge off and no forced-act turn, on
   the same two models. Does a top-band model recover from a capped turn
   without being told?
6. **The top band's missing budget rows**: DeepSeek-V4.1-Flash-1214 (Mia
   EXL3 v3, 2.9 bpw) `T2_x2`. Its caching-on `T2_w8` ran on 2026-12-16
   (DS1214-T2-H11-CACHE-W8, +1); with the partial row it disagrees with,
   a repeat of the 1214 `T2_w8` on one recipe is now the more useful arm
   (done 2026-12-18 on recipe v1.4.2: DS1214-T2-H11-CACHE-V142-W8, 66/71,
   3 gained and 0 lost against the v1.4.2 `T2`).
7. **Seed repeats where none exist**: GLM T2 and Hy4 T2 on harness 11
   (band 2 has no sized margin), and one budget row per band (no budget row
   has been repeated).
8. **A model above the local bands under the same runner**: Claude Opus 5.5
   through the OpenBeast runner at T2's switches. It is the only way to see
   whether T2 costs a stronger model anything with the harness held equal.
   It puts an outside API in the eval loop, which is Max's decision.

#### 7.4.7 Looser arms: measured and in flight

A separate analysis, [HARNESS_LOOSENESS-2026-12-16](HARNESS_LOOSENESS-2026-12-16.md)
(on main), chose and queued looser arms for DeepSeek-V4.1-Flash-1214 (Mia
EXL3 v3, 2.9 bpw) and Qwen4. This study does not repeat its analysis. Its
rows enter the tables of sections 7.4.2 and 7.4.3 when they land on the
board; section 10 reads them by axis.

| Model | Arm | Lever loosened | Base | Reading |
|---|---|---|---|---|
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | `T2` (control on recipe v1.4.2), `T2_w8`, `T2_w8_c32`, `T2_nn`, `T2_c32`, `T2_loose` | cap, nudge, all three at twice the turns | DS1214-T2-H11-CACHE (62), DS1214-T2-H11-CACHE-W8 (63) | queued on the Spark pair (section 12); the v1.4.2 control (DS1214-T2-H11-CACHE-V142, 63), `T2_w8` (DS1214-T2-H11-CACHE-V142-W8, 66) and `T2_w8_c32` (DS1214-T2-H11-CACHE-V142-W8-C32, 64; 2 gained, 4 lost against `T2_w8`) done; the rest on v1.4.5: the v1.4.5 control (DS1214-T2-H11-CACHE-V145, 62), `T2_nn` (DS1214-T2NN-H11-CACHE-V145, 65; 3 gained, 0 lost against that control, all 6 fails on the wall) and `T2_c32` (DS1214-T2C32-H11-CACHE-V145, 58; 2 gained, 6 lost against that control, all 13 fails on the wall; a budget reading) done |
| Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | `Q4_T2`, the control: Q4-T2-H11-UB64 | none (`-ub 64`) | Q4-T2-H11 (54 raw) | 54 raw, 54 scored; 5 gained, 5 lost: the spread of a repeat |
| Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | `Q4_T2_c32`: Q4-T2-C32-H11 | reply cap 8,192 to 32,768 | the control (54 raw) | 54 raw, 52 scored; 6 gained, 6 lost. Replies at the cap 176 to 31; 15 of 17 fails still end on the turn limit; 1.8 times the agent time |
| Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | `Q4_T2_nn`: Q4-T2-NN-H11 | act nudge off | the control (54 raw) | 54 raw, 52 scored; 4 gained, 4 lost; 14 of 17 fails end on the turn limit |
| Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | `Q4_T2_c16`: Q4-T2-C16-H11 | reply cap 8,192 to 16,384 (the dose) | the control (54 raw) | 55 raw, 54 scored; 6 gained, 5 lost; 13 of 16 fails end on the turn limit; `budget_of`, listed |
| Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | `Q4_loose`: Q4-T2-LOOSE-H11 | cap 32,768, nudge off, twice the turns and wall | Q4-T2-X2 (54 raw); the control | 57 raw, 57 scored; against Q4-T2-X2 8 gained, 5 lost; 9 of 14 fails end on the 120-turn limit; 2.1 times Q4-T2-X2's completion tokens; `budget_of`, listed |

**The Qwen4 reading (2026-12-17).** Loosening the reply cap or the act
nudge made no difference to Qwen4's count: 54, 54 and 54 raw, the same as
Q4-T2-H11 and Q4-T2-X2; the 16,384 dose read 55, one unit from the
control, inside the 10-flip churn of the control's own repeat. That is consistent with its fails ending on turns
(14 to 15 of 17 in every arm), a limit neither lever changes. For the
hypothesis of section 7.4: a band-3 model was not constrained by T2's cap
or nudge in a way this suite can measure, and loosening them cost it
nothing in count. The 32,768 cap cost 1.8 times the agent time. One run
per arm. The details and unit lists are in HARNESS_LOOSENESS-2026-12-16
section 7. The bundle (`Q4_loose`, all three levers at twice the turns
and wall) read 57 raw: +3 against Q4-T2-H11 and Q4-T2-X2, the same
distance as the seed repeat Q4-T2-S1 from Q4-T2, so no effect is read;
its fails still end on turns (9 of 14), at 2.1 times Q4-T2-X2's completion
tokens (HARNESS_LOOSENESS-2026-12-16 section 9).

## 8. Threats to validity

- **One suite.** 71 units over 34 base tasks, weighted to algorithmic and
  systems problems. Nothing here speaks to repository-scale work.
- **Single runs.** Most arms have one reading. Section 3.3 gives the size of
  the hole.
- **Bundles.** The assists, and every cross-model reading of the cap and the
  planning lines, changed with something else.
- **Eras.** Several comparisons cross an era. Parity pairs bound the effect
  on the 5090 (0, 0, −2, −1 and 0 raw on five pairs) and leave it open on the Sparks.
- **Two harness hosts.** Spark arms are driven from a Mac, 5090 arms from a
  Linux container. The hosts differ in userland and in what the sandbox can
  deny.
- **A system update mid-campaign** on the Sparks, and a driver change in the
  5090's container.
- **Deterministic decoding.** The Spark server was found effectively
  deterministic at the sampling settings sent, so unseeded repeats diverge
  through small input differences, not through sampling. Spread measured here
  is trajectory sensitivity, which is what a user would see, but it is not a
  sampling variance.
- **Bands are confounded with speed and engine** (sections 7.3 and 7.4).
  Every band boundary in section 7.4 is also a platform boundary, and the
  band means of adjacent bands differ by less than the margin of one pair.
- **Concurrent units share the Mac harness host's `/tmp`.** Every unit
  works in fixed, task-named directories under `/tmp`, and at `--jobs 4`
  the agent's shell can list another running unit's files. One pass
  (`188_gmm_em`, GLM-T2-X2) was excluded for a search of `/tmp` that found
  nothing; whether any unit read another unit's files was not checked. It
  is a harness gap, open ([HARNESS_NOTES](../HARNESS_NOTES.md)).
- **The wall is not normalised for speed.** A token budget per unit would be
  a fairer limit across platforms and has not been tried.

## 9. What would settle the open questions

Ordered by information per unit-hour.

1. **Seed repeats, three per arm, on the yardstick and on each candidate.**
   Without them no effect under 5 units can be claimed. The first: `T2_fa`
   under seed 1.
2. **The cap on GLM and Hy4, one variable.** T2 at 16,384 against T2 at 8,192
   on the same era. This turns "supported" into "established" or removes it.
3. **The assists, removed one at a time from T2** on one Spark model and one
   5090 model. Any that does not cost more than the spread when removed
   leaves the default.
4. **The next-era runner changes, one arm each** (section 4.13): a stall
   guard keyed on results; a running turn count; cut-call detection from the
   finish reason; no turn charged for an empty capped reply.
5. **A forced turn with a small thinking budget on Basalt**, gated on a
   probe.
6. **Turns alone on the 5090 models** (`--turns-per-wall-s 5` at the 8,192
   cap) after the loop guard lands, so extra turns are not spent in loops.
7. **A token budget per unit in place of the wall**, to compare platforms on
   equal work.
8. **A second suite**, to test whether the ordering of levers holds outside
   v5.
9. **A turn budget that extends on progress.** Base limits for every unit,
   with an extension granted only while the unit's own checks improve.
   Predicted from section 4.10: most of the conversions of the doubled
   limit at a fraction of its 10 to 17 million prompt tokens per unit.
10. **Seed repeats of Hy4's base setup on one harness version.** Its three
    base-budget readings cross a harness version and a wall change. Until
    its spread is sized, the 61 at twice the turns cannot be placed.
11. **Turns and wall apart on Qwen3.8**, and a seed repeat of its
    doubled-budget arm. Its 58 against 52 is the one fast-model budget
    gain; one arm with only the wall raised separates the two limits.
12. **The cross-band arms of section 7.4.6**: a speed-matched wall on a
    5090 model, a band-3 model on the Spark pair, tighter-than-T2 settings
    on bands 2 and 3, the cap loosened with the wall lifted, stall handling
    loosened, DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) `T2_x2`, and
    a model above the local bands under the same runner. The first two
    separate band from serving speed; nothing else on the list can.

## 10. Since draft 0.7: the new rows by axis (2026-12-17)

Six readings landed between 2026-12-16 and 2026-12-17: five board rows and
one finished arm without a row yet. They are read here by the axis each
one moves, against the margin of section 3.3. Two rules govern how they
are listed:

- **Listed, not ranked.** A row marked `replicate_of` (a repeat of a setup)
  or `budget_of` (the same harness with more wall, turns or per-turn
  tokens) is shown and scored on the board but never sets a model's rank.
  A model's rank is always read at T2's budget.
- **The margin.** Qwen4 Mix-33G's T2 has now read 54, 57, 54 and 54 raw,
  and the last repeat changed 10 units (5 each way) for no net change. The
  1017 pack's T2 has read 61 to 65. The working margin stays **4 units** on
  both platforms; nothing below is outside it.

| Row | Model | Axis | Read against | Raw | Net | Gained / lost | On the board |
|---|---|---|---|---|---|---|---|
| Q4-T2-H11-UB64 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | spread: a repeat, prompt micro-batch `-ub 64` | Q4-T2-H11 (54) | 54 | 0 | 5 / 5 | `replicate_of`: listed, not ranked |
| Q4-T2-C32-H11 | the same | reply cap 8,192 to 32,768 | the control, Q4-T2-H11-UB64 (54) | 54 (52 scored) | 0 | 6 / 6 | `budget_of Q4-T2-H11`: listed, not ranked |
| Q4-T2-C16-H11 | the same | reply cap 8,192 to 16,384 | the control (54) | 55 (54 scored) | +1 | 6 / 5 | `budget_of Q4-T2-H11`: listed, not ranked |
| Q4-T2-NN-H11 | the same | act nudge off | the control (54) | 54 (52 scored) | 0 | 4 / 4 | an arm: competes, ranks below Q4-T2-H11 on SCORE (77.4 against 78.0) |
| DS1214-T2-H11-CACHE-W8 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | wall, four times | DS1214-T2-H11-CACHE (62) | 63 | +1 | 3 / 2 | `budget_of`: listed, not ranked; supersedes the partial DS1214-T2-H11-W8 |
| DS1214D-T2-H11-CACHE-V141 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | weights and serving recipe (v1.4.1) together | DS1214-T2-H11-CACHE (62) | 65 | +3 | 5 / 2 | the model's ranked row (its only row) |
| DS1214D-T2-H11-CACHE-V142 | the same | serving recipe v1.4.1 to v1.4.2 (the same 0086) | DS1214D-T2-H11-CACHE-V141 (65) | 63 | -2 | 1 / 3 | a recipe revision: competes, listed; V141 ranks on the higher SCORE (94.9 against 90.3) |
| DS1214D-T2-H11-CACHE-V142-W8 | the same | wall, four times | DS1214D-T2-H11-CACHE-V142 (63) | 67 | +4 | 4 / 0 | `budget_of`: listed, not ranked (repointed from V141 on 2026-12-17) |
| DS1214D-T2-H11-CACHE-V152 | the same | serving recipe v1.4.1 to v1.5.2 (0086 kept; 0094 to 0118 added; the vision sidecar on, idle) | DS1214D-T2-H11-CACHE-V141 (65) | 65 | 0 | 4 / 4 | a recipe revision (2026-12-21), the served recipe's reading and the control of its v1.5.2 arms: competes, listed; V141 ranks on the higher SCORE (94.9 against 89.7) |
| DS1214-T2-H11-CACHE-V142 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | serving recipe 67f7fe4 to v1.4.2 (0086 added) | DS1214-T2-H11-CACHE (62) | 63 | +1 | 2 / 1 | a recipe revision and the pack's v1.4.2 control (section 12, arm 3): competes, listed; DS1214-T2-H11 ranks on the higher SCORE (92.3 against 90.3) |
| DS1214-T2-H11-CACHE-V142-W8 (entered 2026-12-18) | the same | wall, four times (section 12, arm 4) | DS1214-T2-H11-CACHE-V142 (63) | 66 | +3 | 3 / 0 | `budget_of`: listed, not ranked; SCORE 93.7 |
| DS1214-T2-H11-CACHE-V142-W8-C32 (entered 2026-12-19) | the same | per-turn cap 8,192 to 32,768 at four times the wall (section 12, arm 5) | DS1214-T2-H11-CACHE-V142-W8 (66) | 64 | −2 | 2 / 4 | `budget_of` DS1214-T2-H11-CACHE-V142 (the board's base must not be a budget reading): listed, not ranked; SCORE 90.8 |
| DS1214-T2-H11-CACHE-V145 (entered 2026-12-19) | the same | serving recipe v1.4.2 to v1.4.5 (0100, 0108 added) | DS1214-T2-H11-CACHE-V142 (63) | 62 | −1 | 2 / 3 | a recipe revision and the pack's v1.4.5 control (section 12, arms 6 to 8 and the v1.4.5 arms after them): competes, listed; DS1214-T2-H11 ranks on the higher SCORE (92.3 against 89.6) |
| DS1214-T2NN-H11-CACHE-V145 (entered 2026-12-19) | the same | act nudge off (section 12, arm 6) | DS1214-T2-H11-CACHE-V145 (62) | 65 | +3 | 3 / 0 | an arm: a portable harness switch, competes; the pack's ranked row on the higher SCORE (93.2 against DS1214-T2-H11's 92.3), still #3 |
| DS1214-T2C32-H11-CACHE-V145 (entered 2026-12-19) | the same | per-turn cap 8,192 to 32,768 at T2's wall (section 12, arm 7) | DS1214-T2-H11-CACHE-V145 (62) | 58 | −4 | 2 / 6 | `budget_of` DS1214-T2-H11-CACHE-V145: listed, not ranked; SCORE 83.2; 58 is 4 below the lowest of the pack's four T2 readings (62 to 63) |
| Q4-T2-J4-H11 (entered 2026-12-17, after this section's first draft) | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | serving: four units at once on a four-slot server (`-np 4`, unified KV), no MTP drafter; the wave-2 control | Q4-T2-H11 (54) | 52 | -2 | 6 / 8 | `replicate_of`: a serving repeat, listed, not ranked |
| Q4-T2-J4-T10-H11 (entered 2026-12-17) | the same | sampling: temperature 1.0 on every request (a proxy; the runner sends 0.6) | Q4-T2-J4-H11 (52) | 52 | 0 | 7 / 7 | flip rule: 1 / 3, not separated from noise; `replicate_of`: a serving change (the request's temperature rewritten in front of the server), listed, not ranked; 51 scored, SCORE 78.5 |
| Q4-T2-J4-FA-H11 (entered 2026-12-18) | the same | forced-act turn in place of the act nudge (`Q4J_fa`) | Q4-T2-J4-H11 (52) | 56 | +4 | 8 / 4 | past the wave's first (pass-count) bar with a confirming repeat; under the flip rule that replaced it (2026-12-18, Max; both control draws) 2 gained / 2 lost, not separated from noise; was the Mix-33G ranked row on SCORE (80.2, 55 scored) until the board rule of 2026-12-18: thinking off is not honoured by Basalt, so it is `model_specific`, a one-model reading, never ranked; the default stays Q4-T2-H11 |
| Q4-T2-J4-FA-H11-S1 (entered 2026-12-18) | the same | the same under `--seed 1` (`Q4J_fa_s1`) | Q4-T2-J4-H11 (52) | 55 | +3 | 9 / 6 | flip rule: 2 / 3, not separated from noise; `replicate_of Q4-T2-J4-FA-H11`: listed, not ranked; 54 scored, SCORE 78.1 |
| Q4-T2-J4-RB-H11 (entered 2026-12-18) | the same | reply cap 8,192 to 16,384 with llama-server's thinking budget at 8,192 (`Q4J_rb`) | Q4-T2-J4-H11 (52) | 55 | +3 | 7 / 4 | below the wave's first bar, no repeat; flip rule: 1 / 2, not separated from noise; `budget_of Q4-T2-H11` (a larger per-turn cap): listed, not ranked; 55 scored, SCORE 78.4 |
| Q4-T2-J4-AL-H11 (entered 2026-12-18) | the same | the three planning lines in the system prompt (`Q4J_al`, `OPENBEAST_AGENT_ALGO_LINES=1`) | Q4-T2-J4-H11 (52) | 53 | +1 | 7 / 6 | below the wave's first bar, no repeat; flip rule: 1 / 1, not separated from noise; a harness switch that runs on every served model, so it competes; the Mix-33G ranked row since the board rule of 2026-12-18 (Q4-T2-J4-FA-H11 is a one-model reading); 52 scored, SCORE 78.7 |
| Q4-T2-J4-REX-H11 (entered 2026-12-18) | the same | the chat template's reasoning effort at xhigh on the server (`Q4J_rex`, `--reasoning-effort xhigh`) | Q4-T2-J4-H11 (52) | 54 | +2 | 6 / 4 | below the wave's first bar, no repeat; flip rule: 1 / 2, not separated from noise; `replicate_of`: a serving change (the template's effort set on the server), listed, not ranked; 53 scored, SCORE 76.4 |
| Q4-T2-J4-NOTH-H11 (entered 2026-12-18) | the same | thinking off on every request (`Q4J_noth`, `--thinking off`) | Q4-T2-J4-H11 (52) | 43 | -9 | 4 / 13 | below the wave's first bar, no repeat; flip rule: 1 / 8, a measured loss (p 0.020); a harness switch that Basalt does not honour for Inkling, so `model_specific`: a one-model reading, listed, not ranked; 42 scored, SCORE 63.9 |
| Q4-T2-J4-H11-S1 (entered 2026-12-18) | the same | spread: the control under `--seed 1` (`Q4_T2_j4_s1`, the wave's noise draw) | Q4-T2-J4-H11 (52) | 54 | +2 | 9 / 7 | `replicate_of Q4-T2-H11`: a seed repeat, listed, not ranked; the second control draw the flip rule reads every arm against (2026-12-18); 54 scored, SCORE 74.7 |
| Q4-T2-J4-COMBO-H11 (entered 2026-12-18) | the same | the four candidates together: the 16,384 cap with the server's thinking budget at 8,192, the forced-act turn, the planning lines, temperature 1.0 (`Q4J_combo`) | Q4-T2-J4-H11 (52) | 48 | -4 | 5 / 9 | flip rule: 1 / 5, not separated from noise (p 0.109); below the old bar, no repeat; the forced-act turn makes it `model_specific` and the 16,384 cap `budget_of Q4-T2-H11`: listed, not ranked; 47 scored, SCORE 70.6 |
| Q4-T2-BO3-H11 (entered 2026-12-19) | the same | best-of-3: three Q4_T2 attempts per unit at one stream, one picked by the attempts' own checks (`Q4_T2_bo3`, `evals/xharness/bestofk.py`); the first Qwen4 row with the eval network locked to loopback | Q4-T2-H11 (54) | 53 | -1 | 4 / 5 (on the units both scored) | flip rule against Q4-T2-H11 and Q4-T2-H11-UB64: 2 / 3, not separated from noise (p 0.50); the replay expected 57 to 59; three attempts' compute, so `budget_of Q4-T2-H11`: listed, not ranked; 53 scored (a fail withheld), SCORE 76.4 |
| Q4-T2-TURNHINT-H11 (entered 2026-12-19) | the same | the turn-economy hint pack: about 160 tokens saying the turn limit counts replies, not calls (`Q4_T2_turnhint`, `OPENBEAST_TURN_HINT_PACK=1`), one stream, under the network lock | Q4-T2-H11 (54) | 50 | -4 | 3 / 8 (on the units both scored) | flip rule against Q4-T2-H11 and Q4-T2-H11-UB64: 3 / 5, not separated from noise (p 0.36); multi-call replies 2.3% to 3.9%, replies per unit not fewer; a pack runs on every model served, so it competes and stays below Q4-T2-J4-AL-H11; 50 scored, SCORE 74.0 |

### 10.1 Spread: one more repeat, the same answer

Q4-T2-H11-UB64 reran Qwen4's harness 11 T2 with one serving difference
(`-ub 64`, forced by the card's 30,000 MiB line after a driver update;
HARNESS_LOOSENESS section 5). It read 54 with 5 gained and 5 lost. Its
fails end as Q4-T2-H11's did: 14 at the turn limit, 3 on the model's own
stop. Across the control, Q4-T2-H11 and the two Qwen4 arms below, 45 units
passed in all four runs and 8 failed in all four (`163_bigint_divmod_b`,
`168_linearizability_kv_d`, `_e`, `_f`, `173_taskgroup_cancel`,
`175_crdt_orset_rga`, `190_autograd_mlp`, `192_pike_regex`). So on this
model a run decides 18 units, and any one of them can move in a repeat.
The 10-flip churn is the yardstick for the arms of 10.2 and 10.4: each
arm changed 12 and 8 units against the control.

Q4-T2-J4-H11 (2026-12-17) ran the same T2 at four units at once on a
four-slot server, the control of wave 2
([QWEN4_WAVE2-2026-12-16](QWEN4_WAVE2-2026-12-16.md) section 6). It read
52 raw, 6 gained and 8 lost against Q4-T2-H11 (7 and 9 against
Q4-T2-H11-UB64): 14 flips, the largest churn of an unchanged T2 setup on
this model so far, and -2 net, inside the 4-unit margin. run_eval widens
the wall and the validators' time budgets by its contention scale (2.0 at
four units), so no unit reached the wall, and the suite took 2.1 hours
against 3.9. No effect of the concurrency is read; it is listed as a
serving repeat (`replicate_of`), as Q4-T2-H11-UB64 is.

Q4-T2-J4-H11-S1 (wave-2 arm `Q4_T2_j4_s1`, report section 6.10) is the
control again under `--seed 1`, the noise draw the wave's protocol uses to
size its margin at four units. It read 54 raw, 9 gained and 7 lost against
the control: +2 by count, so the pass-count bar as first written stayed
control + 4 (56) and the repeat bar control + 3 (55), and 16 unit flips, the largest churn of an unchanged
T2 setup on this model so far. 45 units passed in both control draws and
10 failed in both. Six of the 7 units both forced-act draws gained are
among its 9 gains, and every other thinking-on wave-2 arm gained 4 or 5 of
the same 6: units the first control draw failed and a second unchanged draw
passed. Against the two control draws' mean (53) the forced-act draws read
+3 and +2. Listed as a seed repeat (`replicate_of Q4-T2-H11`, the control's
original). On 2026-12-18 Max replaced the pass-count bar with a reading in
unit flips against both control draws: an arm's gains count only on units
both draws failed (9) and its losses only on units both passed (45), by an
exact sign test (`evals/wave_bar.py`; the wave-2 report section 6.11).
Under it no thinking-on wave-2 arm is separated from noise (1 to 2 gained,
1 to 5 lost each) and thinking off is a measured loss (1 gained, 8 lost).

Q4-T2-J4-COMBO-H11 (wave-2 arm `Q4J_combo`, report section 6.12) is the
four-unit setup with the wave's four candidates at once: `Q4J_rb`'s 16,384
cap with the server ending the thinking at 8,192 tokens, the forced-act
turn in place of the act nudge, the three planning lines and temperature
1.0. It read 48 raw, 5 gained and 9 lost against the control and 4 / 10
against the seed draw; under the flip rule 1 gained and 5 lost (p 0.109),
not separated from noise. It lost three units every other row of these
weights passed (123_nbody_f, 143_uov, 167_q15_biquad_b). With the thinking
budget in the bundle no reply ran to the cap empty, so the forced-act turn
never fired. The forced-act switch makes it a one-model reading
(`model_specific`) and the 16,384 cap a budget reading (`budget_of
Q4-T2-H11`, as Q4-T2-J4-RB-H11), listed and never ranked.

Q4-T2-BO3-H11 (arm `Q4_T2_bo3`, [BESTOFK_SPIKE](BESTOFK_SPIKE-2026-12-16.md#result-q4_t2_bo3-2026-12-19))
is test-time sampling on the one-stream T2 setup: three Q4_T2 attempts per
unit, one picked by the attempts' own checks with the grader sealed. It
read 53 raw and 53 scored at 3.3 times the agent time. Against the two
one-stream harness11 draws (Q4-T2-H11, Q4-T2-H11-UB64), the flip rule
gives 2 gained and 3 lost, not separated from noise; the spike's replay
of committed draws had put it at 57 to 59. On this band-3 model three
times the agent time bought no measurable count, as twice the turns and
wall (Q4-T2-X2) did not. It is also the first rig row with the agent's shell
on loopback only, so it is read against earlier rig rows on scored
passes.

Q4-T2-TURNHINT-H11 (arm `Q4_T2_turnhint`, the turn-economy hint pack) is
the one-stream T2 setup with about 160 tokens appended to every unit's
pack: the turn limit counts replies, not tool calls; small independent
steps can share a reply; a large write and `task_done` go alone. It read
50 raw and 50 scored, under the same network lock. Against the two
one-stream harness11 draws the flip rule gives 3 gained and 5 lost, not
separated from noise. The lever moved its own measure a little (replies
with several calls 2.3% to 3.9% of call replies) and not the binding one:
replies per unit did not fall, and 13 of the 21 fails still ended at the
turn limit. As with the doubled turns of Q4-T2-X2, more room per turn did
not convert on this band-3 model. A pack is runner text, portable to every
served model, so the row competes; at SCORE 74.0 it stays below the ranked
row.

Q4-T2-J4-T10-H11 (wave-2 arm `Q4J_t10`, report section 6.4) is the same
four-unit setup with every request's temperature set to 1.0, the model
card's value. It read 52 raw again, 7 gained and 7 lost against the
control: another 14-flip churn with no net change, so temperature 0.6
against 1.0 is not separated on this model.

Q4-T2-J4-REX-H11 (wave-2 arm `Q4J_rex`, report section 6.8) is the same
four-unit setup with the chat template's reasoning effort at its deepest
level, xhigh, set on the server. It read 54 raw, 6 gained and 4 lost
against the control: +2, below the wave's bar. The model thought more
(1,205 reasoning turns against 827) and the 8,192 cap took it: 217 replies
at the cap, 196 empty, against 147 and 137, at 1.4 times the completion
tokens. Listed as a serving repeat (`replicate_of`), as the temperature
run is.

Q4-T2-J4-NOTH-H11 (wave-2 arm `Q4J_noth`, report section 6.9) is the same
four-unit setup with thinking off on every request. It read 43 raw, 4
gained and 13 lost against the control: -9, the largest move of the wave,
and past the four-unit spread in the other direction. Without thinking the
replies carried 601 completion tokens per turn against 1,253, and the
units took a median of 34 turns against 15; 2 replies reached the cap
against 147. Thinking off is not honoured by Basalt for Inkling, so the row
is a one-model reading (`model_specific`), listed and never ranked.

Q4-T2-J4-FA-H11 (wave-2 arm `Q4J_fa`, report section 6.5) is the same
four-unit setup with the forced-act turn in place of the act nudge. It read
56 raw, 8 gained and 4 lost against the control, and its seed repeat
Q4-T2-J4-FA-H11-S1 read 55, 9 gained and 6 lost: control + 4, then control
+ 3, the wave's two pass-count bars, so the queue logged it confirmed;
under the flip rule that replaced them the draws read 2 gained / 2 lost and
2 / 3, not separated from noise. 7 units were
gained in both draws, and 5 of the 7 are units the control had lost against
Q4-T2-H11. Against the one-unit Q4-T2-H11 (54) the two draws read +2 and +1,
inside the margin; the one-unit check (wave-2 report section 3, step 3,
`Q4_T2_fa`) was cancelled on 2026-12-18 and did not run. Every forced turn ended in a call (36 of 36 and 41 of 41), where
the next reply after an act nudge made a call 30% of the time in the
control. The same switch on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2,
2.9 bpw) read +3 with none lost (DS-T2-FA-H11).

### 10.2 The reply cap (the thinking cap)

**Band 3, Qwen4 Mix-33G: no count change at 16,384 or 32,768.** Raw 54
at 8,192 (the control), 55 at 16,384 and 54 at 32,768: no dose response
outside the spread. The 32,768 arm shows the mechanism and its price.
Replies that ran to the cap fell from 176 of 1,926 to 31 of 2,134, and
empty capped replies in failed units from 124 to 25. The turn limit still
ended 15 of the 17 fails. It cost 1.7 times the completion tokens and 1.8
times the agent time (7.1 against 4.0 hours). Two units reached the
1,800 s wall, both passes. For the 16,384 arm only the count is known
here, as the campaign coordinator reported it (not re-derived by this
draft; Appendix B): no board row, unit list or failure audit yet, and its
row is owed. (2026-12-26: the row is on the board since, Q4-T2-C16-H11,
55 raw, 54 scored, 6 gained and 5 lost against Q4-T2-H11.)

**Band 3, the cap with the thinking capped where T2 capped it.**
Q4-T2-J4-RB-H11 (wave-2 arm `Q4J_rb`, report section 6.6) raises the cap
to 16,384 and has llama-server end the thinking at 8,192 tokens, at four
units at once. It read 55 raw, 7 gained and 4 lost against its control
Q4-T2-J4-H11 (52): +3, below the wave's bar of +4, so no repeat ran. The
mechanism acted as designed: 236 replies had their thinking ended by the
server, every one went on to a tool call, and no reply reached the 16,384
cap, so there were no empty capped replies and no act nudges (the control:
147 replies at the 8,192 cap, 137 empty). The turn limit still ended 14 of
the 16 fails, and the run cost 1.6 times the control's completion tokens
and 1.7 times its agent time. Against the cap alone at one unit
(Q4-T2-C16-H11, 55 raw) it moved 4 units each way.

**Band 1: measured once on the 1214 pack, with the wall lifted (added
2026-12-19).** `T2_w8_c32` (DS1214-T2-H11-CACHE-V142-W8-C32, the direct
test of section 7.4.6 arm 4, recipe v1.4.2) against its `T2_w8`
(DS1214-T2-H11-CACHE-V142-W8, the same recipe and wall) reads **66 to 64:
2 gained (`168_linearizability_kv_e`, `173_taskgroup_cancel`), 4 lost
(`168_linearizability_kv_d`, `_f`, `190_autograd_mlp`,
`192_pike_regex`)**, inside the spread of a repeat. The empty capped
replies fell from 212 of 1,404 (15.1%) to 139 of 1,461 (9.5%), but each
one now costs up to 32,768 tokens: completion tokens 2.49 times, agent
time 2.07 times (57.9 against 28.0 unit-hours), the arm 18 h 54 min
against 9 h 08 min. With the larger cap the 14,400 s wall binds again: 6
units reached it (none at 8,192), and 4 of the 7 fails ended there
(`168_linearizability_kv_a`, `_c`, `183_heston_little_trap`,
`192_pike_regex`); `168_linearizability_kv_c` reached it after 15 turns,
13 of them empty capped replies. One run, one seed on each side. The
1017 pack's three pairs, where 8,192 against 16,384 was +4, +3 and +3 at
T2's wall, read as a time mechanism (a capped 16,384-token reply costs
about nine minutes at Spark speed).

**Band 1 at T2's wall (added 2026-12-19).** `T2_c32` on recipe v1.4.5
(DS1214-T2C32-H11-CACHE-V145) against its v1.4.5 T2
(DS1214-T2-H11-CACHE-V145) reads **62 to 58: 2 gained
(`122_gemm_blocked_e`, `175_crdt_orset_rga`), 6 lost
(`163_bigint_divmod_c`, `168_linearizability_kv_a`,
`176_intermittent_500s_a`, `183_heston_little_trap`,
`195_riscv_insn_budget`, `196_polyphase_resampler`)**, single seed; 58 is
4 below the lowest of the pack's four T2 readings (62 to 63), while the 8
flips alone (2/6) do not separate it from a redraw. The mechanism is the
1017 pairs' one at twice the dose: a capped reply took a median of 1,129 s
against 286 s at the same rate, all 13 fails ended on the 3,600 s wall
with a reply in flight, and 6 of them never wrote their graded file, each
after 2 or 3 capped replies. Replies at the cap fell from 148 of 1,078 to
33 of 836; long replies that ended in a call under the cap took about
29% of the fails' time as well. On the 1214 pack the cap at 32,768 read
below its 8,192 base both at T2's wall (−4) and at four times it (−2).

**Reading.** On the fast platform the cap is a cost lever, not a count
lever: loosening it bought no units and doubled the time. Whether that
holds where the wall does not bind on a slowly served model is what
`T2_w8_c32` answers: on the stock 1214 pack it bought no units either
(−2, inside the spread) and the larger replies brought the wall back into
play.

### 10.3 The wall

**DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), session cache on.**
DS1214-T2-H11-CACHE-W8 read 63 against 62: 3 gained (2 past the base
wall, 1 a redraw at 821 s), 2 lost, and one unit lost when the serving
went down (counted as a fail; the rerun of `168_linearizability_kv_f` on
the 67f7fe4 image was dropped on 2026-12-18, so it stays lost). Of the base's 7 wall fails, 2 passed and 5
failed again (3 at the 60-turn limit, 2 on their own stop). It used the
budget less than the partial caching-off row: 8 units ran past the base
wall (17 there), and no unit reached the larger wall (longest 8,103 s of
14,400). Cost: 1.4 times the prompt tokens, 26.1 unit-hours against 21.2.

The two 1214 wall readings, +5 (partial, cache off, recipe 209f390) and
+1 (cache on, recipe 67f7fe4), are 4 apart and have two serving changes
between them, so neither the cache nor the recipe is blamed. The
band-1 wall claim now rests on the 1017 pack: +4 (wall only) and +5
(turns and wall). The 1214 claim is lowered to "not separated"
(section 6).

**DeepSeek-V4.1-Flash-1214 on one recipe (v1.4.2), added 2026-12-18.**
The stock pack's `T2_w8` on recipe v1.4.2 (DS1214-T2-H11-CACHE-V142-W8)
against its same-recipe `T2` (DS1214-T2-H11-CACHE-V142) reads **63 to
66: 3 gained, 0 lost**. All 3 gains (`168_linearizability_kv_b`,
`168_linearizability_kv_d`, `192_pike_regex`) failed on the 3,600 s wall
in the base and passed past it (3,946 to 8,565 s); the base's 5 other
wall fails failed again, 3 out of turns at 60 (`168_linearizability_kv_a`,
`_c`, `183_heston_little_trap`) and 2 on their own stop
(`168_linearizability_kv_e` as turn 60 of 60, `173_taskgroup_cancel` at
turn 36). 10 units ran past the base wall and 6 passed; no unit reached
the larger wall (longest 8,565 s of 14,400). So on one recipe the wall
converts 3 of the stock pack's 8 wall fails, against 4 of 7 on the
DERISKED pack (+4) and the 1017 pack's +4 net; the three same-recipe or
same-serving wall pairs on band 1 read +4, +4 and +3. Cost: 1.80 times
the prompt tokens, 28.0 unit-hours against 21.7. Against the DERISKED
`T2_w8` on the same recipe (67): 2 gained, 3 lost. One run, one seed on
each side.

**DeepSeek-V4.1-Flash-1214-DERISKED is wall-bound at T2.** 11 units hit
the 3,600 s wall and 5 passed; all 6 fails ended there, none at a turn
limit. Its `T2_w8` on recipe v1.4.2 (DS1214D-T2-H11-CACHE-V142-W8,
2026-12-17) read 67/71: 3 gained, all three units the base run failed on
its wall (`163_bigint_divmod_a`, `168_linearizability_kv_a`,
`173_taskgroup_cancel`), and 1 lost (`168_linearizability_kv_f`, which
ran out of turns inside the base wall). 12 units ran past the base wall
and 9 passed; no unit reached the larger wall; the 4 fails are four
`168_linearizability_kv` variants, 3 out of turns and 1 stopping on its
own as turn 60 of 60, so once the wall is lifted the turn limit binds. That
base ran recipe v1.4.1. The DERISKED `T2` on v1.4.2
(DS1214D-T2-H11-CACHE-V142, 2026-12-17) is now the row's base, and the
same-recipe pair reads **63 to 67: 4 gained, 0 lost**. All 4 gains
(`168_linearizability_kv_a`, `173_taskgroup_cancel`,
`183_heston_little_trap`, `192_pike_regex`) failed on the 3,600 s wall in
the base and passed past it (5,006 to 7,159 s); the base's 3 other wall
fails (`168_linearizability_kv_c`, `_d`, `_e`) and its one turn-limit
fail (`_f`) failed again. So on one recipe the wall converts 4 of the
DERISKED pack's 7 wall fails, the largest wall-only gain of the three
packs (1017: +4 net, 6 gained and 2 lost; 1214 with the cache on: +1).
The v1.4.2 `T2` itself read 2 below the v1.4.1 `T2` (1 gained, 3 lost,
all four wall-edge units), inside the spread of a repeat. One run, one
seed on each side. The `T2_w8` reading, 67/71 and SCORE 97.8, is the
highest of every DeepSeek row and of every local model on the v5 board;
it stays a listed budget reading, shown beside the pack's ranked row in
RESULTS.md's highest-reading table (2026-12-17).

### 10.4 The act nudge

**Band 3, Qwen4 Mix-33G: no count change with the nudge off.** 54 raw
against 54, 4 gained and 4 lost. Empty capped replies 146 against 171;
the repeat guard fired 17 times against 3; 4.5 agent-hours against 4.0. In
the control the reply after a nudge made a call 30 times in 121 (25%),
close to Q4-T2-H11's 31%. Two units never wrote their deliverable after
long runs of empty capped replies, a shape seen only without the nudge;
one run, not read as an effect. The nudge, on this model, neither helps
nor hurts the count measurably.

**Band 1: `T2_nn` on the 1214 pack (2026-12-19, recipe v1.4.5):
DS1214-T2NN-H11-CACHE-V145, 65/71**, against its v1.4.5 T2 (62): 3
gained, 0 lost, single seed. 65 is 2 above the highest of the pack's four
T2 readings (62, 62, 63, 62) and inside the 1017 pack's T2 span (61 to
65); 3 flips are too few to read a direction, so it is not separated from
a redraw. All 6 fails ended on the wall, none at a turn limit; empty
capped replies 156 of 1,048 against 145 of 1,078. On both bands measured
so far (Qwen4 0, 1214 +3) removing the nudge has not lowered the count.
The forced-act alternative (DS-T2-FA-H11, 64, +3 against its base and +1
against the base's seed repeat) still has one reading.

### 10.5 Loose bundles (cap, nudge, turns and wall together)

**Band 3, Qwen4 (2026-12-17): `Q4_loose`, Q4-T2-LOOSE-H11, 57 raw, 57
scored** (cap 32,768, nudge off, twice the turns and wall; read against
Q4-T2-X2, 54 raw). Against Q4-T2-X2: 8 gained, 5 lost; against Q4-T2-H11:
8 gained, 5 lost. The prediction from the one-lever arms (each 54 or 55,
no measured lever to sum) is not contradicted: +3 is the swing of one
repeat on this model (Q4-T2 54, its seed repeat Q4-T2-S1 57), so no effect
is read. 9 of 14 fails end on the 120-turn limit, 4 on their own, 1 on the
wall; 2 units met the 262,144-token window at turn 119 and were compacted,
with no verdict change. Cost: 6.24M completion tokens and 9.9 agent-hours,
against 2.97M and 6.2 for Q4-T2-X2. Efficiency 224 tok/s median per solved
question (IQR 166 to 250). Listed as `budget_of: Q4-T2-H11`, never ranked.
Audit: `evals/audit/reviews/q4-loose-bundle-failure-audit-2026-12-17.md`.

**Band 1: `T2_loose`** (the same on the 1214 pack at eight times the wall)
is the last of the Spark queue. (2026-12-26: interrupted 2026-12-20 and
not boarded; the DERISKED pack's complete `T2_loose` on recipe v1.5.2 is
DS1214D-T2LOOSE-H11-CACHE-V152, 67/71: section 12, arm 8.)

### 10.6 Serving recipe and engine version

Mia's two-Spark recipe for the 1214 packs has moved five times under this
study, and each move is a serving variable the rows must name:

| Recipe | Session cache | Cut tool call (cut by the reply cap) reaches the harness as | Rows |
|---|---|---|---|
| 209f390 | off | a parse error the harness 11 rule answers (5 in DS1214-T2-H11) | DS1214-T2-H11, DS1214-T2-H11-W8 (partial) |
| 67f7fe4 | on | the same (8 and 13 answered) | DS1214-T2-H11-CACHE, DS1214-T2-H11-CACHE-W8 |
| v1.4.1 (3f1096c) | on | withheld by patch 0086 when its arguments do not parse: an empty capped reply, which gets the capped-think nudge (0 parse errors) | DS1214D-T2-H11-CACHE-V141 |
| v1.4.2 (e3eaf5b), pinned 2026-12-16, session marks off | on | as v1.4.1 (the review found no change on the text-serving path; 0 parse errors in all three v1.4.2 rows) | DS1214D-T2-H11-CACHE-V142, DS1214D-T2-H11-CACHE-V142-W8, DS1214-T2-H11-CACHE-V142, DS1214-T2-H11-CACHE-V142-W8, DS1214-T2-H11-CACHE-V142-W8-C32 |
| v1.4.5 (e3571c7), pinned 2026-12-18, session marks off, 0106's caps and the loop guard off | on | as v1.4.2, and also withheld when the reply ends in a bare tool-call opener (0108); a DSML parameter without `string=` now parses (0100); 0 parse errors in DS1214-T2-H11-CACHE-V145 | DS1214-T2-H11-CACHE-V145 (the parity control) and the v1.4.5 Spark arms (section 12) |
| v1.5.2 (f8a3630), pinned 2026-12-20 for the DERISKED pack, the pair's default; session marks off, 0106's caps and the loop guard off, the vision sidecar on | on | as v1.4.5 (0094 to 0118 kept as shipped); 0 parse errors in DS1214D-T2-H11-CACHE-V152 | DS1214D-T2-H11-CACHE-V152 (added 2026-12-21: 65/71 against 65 on v1.4.1, 4 gained and 4 lost, not separated from a redraw) and the DERISKED v1.5.2 arms queued after it |

Consequences for reading the rows:

- **v1.4.x rows are not like-for-like with 67f7fe4 rows** on the cut-call
  path. The stock 1214 `T2` on v1.4.2 is the new control (done
  2026-12-17: DS1214-T2-H11-CACHE-V142, 63/71, 2 gained and 1 lost against
  DS1214-T2-H11-CACHE, 0 parse errors against 8, all 8 fails on the
  wall), and the queued loose arms are read against it, not against
  DS1214-T2-H11-CACHE.
- **The DERISKED `T2` on v1.4.2 is the v1.4.1 to v1.4.2 comparability
  check**, a repeat of DS1214D-T2-H11-CACHE-V141 on the newer recipe.
  Done 2026-12-17: DS1214D-T2-H11-CACHE-V142, 63/71 against 65 (1 gained,
  3 lost, every flipped unit at the wall's edge in one run or the other),
  0 parse errors in both, 13.1% of replies empty at the cap against
  13.2%, 29.9 completion tokens per agent-second against 30.4. Not
  separated from a redraw, so v1.4.2 rows are read with v1.4.1 rows as
  one serving setup for the count, with the revision named. The board
  lists both T2 rows and ranks V141 on its higher SCORE, as it does the
  two stock 1214 recipe rows.
- **Speed.** The DERISKED row ran at 30.4 completion tokens per
  agent-second, against 28.4 for DS1214-T2-H11-CACHE and 30.2 for its
  `T2_w8`. These are the rows' notes' figures, not the board's efficiency
  column (section 11).
- **The 5090 serve.** Qwen4's arms ran at `-ub 64` to stay under 30,000
  MiB; the repeat at that setting read the same count (10.1), so `-ub`
  is not shown to matter to the count.

### 10.7 The model: DeepSeek-V4.1-Flash-1214-DERISKED

DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) is
Mia's v3 EXL3 pack of a weight edit of the 1214 model that changes
refusals. Its first row, DS1214D-T2-H11-CACHE-V141, read **65/71, SCORE
94.9**, on harness 11 at T2 exactly, served by recipe v1.4.1 with the
session cache on.

| Against | Their count | Gained / lost |
|---|---|---|
| DS1214-T2-H11-CACHE (stock 1214, 67f7fe4, cache on) | 62 | 5 / 2 |
| DS1214-T2-H11 (stock 1214, 209f390, cache off) | 62 | 4 / 1 |
| DS-T2-FA-H11 (1017, forced act) | 64 | 3 / 2 |

Read: **+3 against the stock pack, inside the spread, with the weights and
the recipe changed together.** It equals the highest 1017 T2 reading
(DS-T2, 65, harness 9). Not separated from the other two packs; the
abliteration did not cost units measurably, as on Inkling and Qwen4
(section 4.11). Unit detail: `163_bigint_divmod_a`, which had passed in
every DeepSeek row at T2's budget, failed because the model swapped a
passing pure-Python solution for a C core loaded through ctypes, which
the validator's lint refuses; the four `168_linearizability_kv` fails
wrote searches over the CPU budget; `173_taskgroup_cancel` reproduced its
bug and did not fix it before the wall. 6 of 6 fails TRUE_FAIL; no fail is
explained by patch 0086. Its band is 1 (section 7.4.1).

### 10.8 What the new rows change

- **Summary finding 5:** the 1214 pack's wall reading is now two readings
  that disagree (+5, +1); the wall claim for band 1 rests on the 1017 pack.
- **Summary finding 6 and section 7.4.3:** the band-1 mean gain from a
  looser budget is +3.3 with the caching-on row (it was +4.7 with the
  superseded partial). The order of band means held (+3.3, +2.0, +1.75);
  the band-1 lead is now smaller than one pair's margin. (2026-12-26: with
  every budget row boarded since, band 1's mean is +2.0, level with band
  2: section 7.4.3.)
- **Section 7.4.5's hypothesis ("tight constrains the strong"):** on the
  band-3 side, loosening T2's cap or nudge did not move Qwen4's count, so
  T2 did not hold that model down in a way the suite can see. The band-1
  side is the queued Spark arms.
- **Claims (section 6):** "more wall converts for 1214" lowered to not
  separated; two claims added (DERISKED, band-3 cap and nudge), both not
  separated.

## 11. The efficiency metric was redefined (2026-12-17)

The board's efficiency column changed while this draft was written. Until
2026-12-17 it was, per solved question, the prompt plus completion tokens
divided by the agent's seconds, quoted as mean ± SD. Since then (openbeast
PR #471) it is, per solved question, the **generated (completion) tokens over
the seconds the question took, reported as the median with its interquartile
range**, beside the generated tokens and the minutes per solved question. This study quotes no efficiency
figure from that column; where it gives a speed it is the rows' notes'
completion tokens per agent-second, or prompt tokens and unit-hours, and
it says so. The definition that holds is the board's: `evals/README.md`,
"Efficiency", and [the board's
section](../RESULTS.md#efficiency-per-solved-question). Compare an efficiency figure
only with one computed under the same definition.

## 12. What is queued next (2026-12-17)

Order as of 2026-12-17. ETAs are not given; the queues decide them. Every
arm is read against its own control in the same queue, single seed unless
named.

**Spark pair, DeepSeek, Mia's 1214 recipe v1.4.2:**

| # | Arm | Model | Read against | What it settles |
|---|---|---|---|---|
| 1 | DERISKED `T2_w8` (**done** 2026-12-17: DS1214D-T2-H11-CACHE-V142-W8, 67/71, SCORE 97.8; against arm 2, its same-recipe base since 2026-12-17: 4 gained, 0 lost) | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | arm 2 (63; `budget_of` repointed from DS1214D-T2-H11-CACHE-V141, recipe v1.4.1, against which it read 3 gained, 1 lost) | the wall on a third pack; `budget_of`, listed, not ranked |
| 2 | DERISKED `T2` (**done** 2026-12-17: DS1214D-T2-H11-CACHE-V142, 63/71, SCORE 90.3; 1 gained, 3 lost) | the same | DS1214D-T2-H11-CACHE-V141 (65) | v1.4.1 against v1.4.2, and a repeat of the pack's T2: not separated from a redraw; listed, V141 stays the ranked row |
| 3 | 1214 `T2` (**done** 2026-12-17: DS1214-T2-H11-CACHE-V142, 63/71, SCORE 90.3; 2 gained, 1 lost) | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | DS1214-T2-H11-CACHE (62), with the recipe change named | the control for arms 4 to 8: not separated from a redraw against 67f7fe4; listed, DS1214-T2-H11 stays the ranked row |
| 4 | 1214 `T2_w8` (**done** 2026-12-18: DS1214-T2-H11-CACHE-V142-W8, 66/71, SCORE 93.7; 3 gained, 0 lost) | the same | arm 3 | a third reading of the 1214 wall, on one recipe: +3, every gain a wall fail of arm 3; `budget_of`, listed, not ranked |
| 5 | 1214 `T2_w8_c32` (**done** 2026-12-19: DS1214-T2-H11-CACHE-V142-W8-C32, 64/71, SCORE 90.8; against arm 4: 2 gained, 4 lost) | the same | arm 4 | does the cap constrain the top band once the wall does not bind (7.4.6, arm 4) |
| 6 | 1214 `T2_nn` (**done** 2026-12-19 on v1.4.5: DS1214-T2NN-H11-CACHE-V145, 65/71, SCORE 93.2; 3 gained, 0 lost against the v1.4.5 T2) | the same | the v1.4.5 T2 (DS1214-T2-H11-CACHE-V145, 62/71, done 2026-12-19; 2 gained, 3 lost against arm 3) | the act nudge on band 1 |
| 7 | 1214 `T2_c32` (**done** 2026-12-19 on v1.4.5: DS1214-T2C32-H11-CACHE-V145, 58/71, SCORE 83.2; 2 gained, 6 lost against the v1.4.5 T2; a budget reading) | the same | the v1.4.5 T2 | the cap at T2's wall (the 1017 pairs predict a loss) |
| 8 | 1214 `T2_loose` (on v1.4.5, started 2026-12-19 23:19; **interrupted** 2026-12-20 at 66 of 71 finished units, not boarded: [LEFT-OFF-2026-12-20](LEFT-OFF-2026-12-20.md) section 2. The DERISKED pack's complete `T2_loose` on recipe v1.5.2, DS1214D-T2LOOSE-H11-CACHE-V152, is read in [HARNESS_NOTES](../HARNESS_NOTES.md) and [HARNESS_LOOSENESS](HARNESS_LOOSENESS-2026-12-16.md)) | the same | the v1.4.5 T2, and arm 4 across the recipe step | the bundle at twice the turns |

The rerun of `168_linearizability_kv_f` for DS1214-T2-H11-CACHE-W8 on the
67f7fe4 image was dropped on 2026-12-18 (Max): the unit stays lost, and the
67f7fe4 caches were purged on both Sparks the same day.

**RTX 5090, Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF):**

| # | Arm | Read against | What it settles |
|---|---|---|---|
| done | `Q4_loose`: Q4-T2-LOOSE-H11, 57 raw (2026-12-17) | Q4-T2-X2 (54 raw), the control | the bundle on band 3: inside the spread of a repeat (section 10.5) |
| done | `Q4_T2_c16`: Q4-T2-C16-H11, 55 raw, 54 scored | the control | the cap dose (HARNESS_LOOSENESS section 8) |
| 3 | Wave 2 ([QWEN4_WAVE2-2026-12-16](QWEN4_WAVE2-2026-12-16.md)): `Q4_T2_j4` (four units at once; **done** 2026-12-17: Q4-T2-J4-H11, 52 raw, 6 gained and 8 lost against Q4-T2-H11, inside the spread, `replicate_of`; the gate passed), then the `Q4J_` arms (forced act, temperature 1.0, a server-side reasoning budget, planning lines, effort xhigh, thinking off, a seed repeat, a combination) | Q4-T2-J4-H11 (52 raw); a candidate needs 56 (control + 4), then a repeat at 55 (control + 3). `Q4J_t10` **done** 2026-12-17 (Q4-T2-J4-T10-H11, 52 raw, 7 gained and 7 lost, below the bar); `Q4J_fa` **done** 2026-12-18 (Q4-T2-J4-FA-H11, 56 raw, and its repeat Q4-T2-J4-FA-H11-S1, 55 raw: past both bars, confirmed at four units; the Mix-33G ranked row, SCORE 80.2, until the board rule of 2026-12-18 made it a one-model reading; not separated from noise under the flip rule, so its one-unit check `Q4_T2_fa` was cancelled on 2026-12-18); `Q4J_rb` **done** 2026-12-18 (Q4-T2-J4-RB-H11, 55 raw, 7 gained and 4 lost, below the bar, `budget_of`); `Q4J_al` **done** 2026-12-18 (Q4-T2-J4-AL-H11, 53 raw, 52 scored, 7 gained and 6 lost, below the bar, a harness switch that competes and stays below Q4-T2-J4-FA-H11); `Q4J_rex` **done** 2026-12-18 (Q4-T2-J4-REX-H11, 54 raw, 53 scored, 6 gained and 4 lost, below the bar, a serving change, `replicate_of`); `Q4J_noth` **done** 2026-12-18 (Q4-T2-J4-NOTH-H11, 43 raw, 42 scored, 4 gained and 13 lost, below the bar, a one-model reading, `model_specific`); `Q4_T2_j4_s1` **done** 2026-12-18 (Q4-T2-J4-H11-S1, 54 raw, 54 scored, 9 gained and 7 lost, the noise draw: +2, the bar stays 56, `replicate_of`); `Q4J_combo` **done** 2026-12-18 (Q4-T2-J4-COMBO-H11, 48 raw, 47 scored, 5 gained and 9 lost; flip rule 1 / 5, not separated from noise; a one-model reading, `model_specific`); the wave's arms are all read (wave-2 report sections 6.2 and 6.5 to 6.12) | which harness lever, if any, moves a band-3 model past its spread |
| done | `Q4_T2_bo3` (best-of-3 with self-test selection; 2026-12-18 16:11 to 2026-12-19 06:22 PST, the first arm under the network lock): Q4-T2-BO3-H11, 53 raw, 53 scored | Q4-T2-H11 (54); Q4-T2-H11-UB64 (54) | a compute-scaled row (`budget_of`, listed, not ranked): flip rule 2 gained / 3 lost, not separated from noise, against the replay's 57 to 59; `T2_w8_bo2` (gated on +4 raw) does not run; the oracle (post hoc, 2026-12-19): pass@3 59, attempts 56 / 54 / 47, selection regret in 6 units |
| done | A turn-hint pack through the `packs_flag` switch (`Q4_T2_turnhint`, planned as `Q4_T2_batch`; 2026-12-19 06:23 to 11:27 PST, under the network lock): Q4-T2-TURNHINT-H11, 50 raw, 50 scored | Q4-T2-H11 (54); Q4-T2-H11-UB64 (54) | fewer turns per unit at no count cost: not met. Flip rule 3 gained / 5 lost, not separated from noise; turns 2,099 against 1,926 and 2,148; multi-call replies 2.3% to 3.9% |

Wave 2 runs four units at once, which changes the wall through the
contention scale; its rows are read against `Q4_T2_j4`, never against the
one-unit rows directly.

**After all of the above: foreign-harness reference rows** (`XH_*`,
[HARNESS_LANDSCAPE-2026-12-17](HARNESS_LANDSCAPE-2026-12-17.md) section
7.5): `XH_MINI_TOOL` and `XH_MINI_TEXT` (mini-swe-agent, tool and text
protocols), `XH_OPENCODE_Q4`, `XH_OPENCODE_DS1214` and `XH_OMP_Q4`
(air-gapped), each at T2's cap, thinking, turns and wall through a relay
that enforces them. They change about ten variables at once against the
runner, so they are reference rows: listed, never ranked, like the
Claude Opus 5.5 row. They ask what the runner's assists are worth against
a minimal loop and against the frontend users drive. The first,
`XH_MINI_TOOL`, read 49 raw, 48 scored on 2026-12-19 (Q4-XH-MINI-TOOL), and
`XH_MINI_TEXT` 48 raw, 46 scored (Q4-XH-MINI-TEXT), 2 gained and 3 lost
against the tool mode; `XH_OPENCODE_Q4` read 52 raw, 52 scored
(Q4-XH-OPENCODE), 1 gained and 3 lost under the flip rule against the two
one-stream T2 draws, not separated from noise; and the last, the
air-gapped `XH_OMP_Q4`, read 47 raw, 47 scored (Q4-XH-OMP), 0 gained and 5
lost under the same rule (p 0.031, a loss under the rule). Between the four
rows every pairwise reading is inside the spread of a repeat, and in each
the largest group of fails ends on the outside loop's own stop after
replies that ran to the cap in thinking, where the runner answers with the
act nudge (the four side by side:
[HARNESS_NOTES](../HARNESS_NOTES.md#foreign-harness-reference-rows-mini-swe-agent-on-qwen4-2026-12-19)).

## Appendix A. Every row on the board

**SCOREs regenerated after the 2026-12-21 LANG rule; pass counts unchanged;
the board is authoritative.** Since 2026-12-26 this table is generated by
`evals/v5_board.py --write` from `evals/boards/v5/board.json` (the
`v5-study-rows` block; `--check` fails when it falls behind), so it lists
every row on the board as of its last regeneration. The hand-kept table it
replaces stopped at Q4-T2-J4-REX-H11 (2026-12-18), carried the SCOREs of the
old LANG rule, and had one row (DS1214D-T2-H11-CACHE-V152) added by hand on
the new rule. The LANG fix of 2026-12-21 (`docs/reports/DECISIONS-2026-12-21.md`)
changed SCORE and LANG, never a pass count: a SCORE quoted in the body of
this study before that date can differ from this table, and this table is
the one to quote. "Passed" is after exclusions; "Raw" is before. A dash
means the run recorded no usable figure.

<!-- v5-study-rows:start -->
<!-- generated by evals/v5_board.py: do not hand-edit -->

| Row | Model | Passed | Raw | SCORE | SOLVE | LANG | Prompt tokens | Completion tokens | Mean s/unit | Role |
|---|---|---|---|---|---|---|---|---|---|---|
| GLM-L0 | GLM-5.3-Flash | 26/71 | 26 | 45.5 | 50.8 | 29.7 | 16,649,273 | 422,241 | 409.2 | arm |
| GLM-A | GLM-5.3-Flash | 31/71 | 31 | 53.8 | 60.0 | 35.0 | 18,725,452 | 448,632 | 401.3 | arm |
| GLM-B | GLM-5.3-Flash | 36/71 | 36 | 58.6 | 63.1 | 45.3 | 55,749,046 | 677,770 | 701.4 | arm |
| GLM-C | GLM-5.3-Flash | 51/71 | 54 | 74.0 | 75.4 | 69.8 | 14,274,788 | 1,056,366 | 1740.3 | arm |
| OPUS-REF | Claude Opus 5.5 | 71/71 | 71 | 100.0 | 100.0 | 100.0 | 0 | 0 | 220.2 | reference |
| GLM-E | GLM-5.3-Flash | 50/71 | 50 | 71.9 | 72.3 | 70.8 | 16,568,150 | 1,226,455 | 1712.7 | arm |
| DS-T | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 61/71 | 61 | 85.1 | 84.6 | 86.7 | 16,187,228 | 1,232,335 | 1350.6 | arm |
| DS-T2 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 65/71 | 65 | 94.9 | 96.9 | 88.9 | 28,140,397 | 2,636,448 | 1243.3 | arm |
| DS-T2-H9R | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 62/71 | 62 | 89.7 | 90.8 | 86.7 | 27,014,021 | 2,449,093 | 1272.1 | repeat of DS-T2 |
| DS-T2-H11 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 61/71 | 61 | 85.1 | 84.6 | 86.7 | 28,399,916 | 2,637,274 | 1210.5 | arm |
| DS-T2-H11-S1 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 63/71 | 63 | 88.5 | 87.7 | 91.1 | 34,936,464 | 2,679,396 | 1334.9 | repeat of DS-T2-H11 |
| DS-T2-H11-X2 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 66/71 | 66 | 95.5 | 96.9 | 91.1 | 111,737,853 | 4,985,456 | 2073.7 | budget reading of DS-T2-H11 |
| DS-T2-H11-W8 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 65/71 | 65 | 96.7 | 100.0 | 86.7 | 46,422,871 | 3,804,011 | 1783.5 | budget reading of DS-T2-H11 |
| DS-T2-FA-H11 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 64/71 | 64 | 92.0 | 93.8 | 86.7 | 29,294,011 | 2,493,762 | 1255.6 | arm; one-model reading |
| DS-Ts1 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 61/71 | 61 | 85.7 | 84.6 | 88.9 | 18,833,187 | 2,868,308 | 1351.3 | repeat of DS-T |
| DS-T3 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 65/71 | 65 | 91.5 | 90.8 | 93.9 | 38,279,928 | 2,260,595 | 1092.3 | arm |
| DS-U | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 59/71 | 59 | 82.3 | 81.5 | 84.4 | 23,588,215 | 2,792,411 | 1325.1 | arm |
| DS-UP | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 62/71 | 62 | 88.0 | 87.7 | 88.9 | 24,624,938 | 2,878,231 | 1341.7 | arm |
| DS-UPA | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 59/71 | 59 | 80.5 | 78.5 | 86.7 | 28,279,120 | 3,264,679 | 1514.0 | arm |
| DS-U8k | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 63/71 | 63 | 88.5 | 87.7 | 91.1 | 30,429,276 | 2,519,544 | 1202.2 | arm |
| DS-UP8k | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 65/71 | 65 | 91.4 | 90.8 | 93.3 | 26,876,212 | 2,456,141 | 1159.2 | arm |
| DS-UPA8k | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 62/71 | 62 | 88.0 | 87.7 | 88.9 | 27,402,927 | 2,520,048 | 1206.5 | arm |
| HY4-T2 | Hy4-flash (NVFP4) | 60/71 | 60 | 83.4 | 81.5 | 89.0 | 47,921,687 | 1,605,430 | 1194.8 | arm |
| HY4-T2-H11 | Hy4-flash (NVFP4) | 55/71 | 55 | 79.9 | 81.5 | 75.1 | 37,819,775 | 1,387,436 | 1006.1 | arm |
| HY4-T2-W8 | Hy4-flash (NVFP4) | 60/71 | 60 | 83.2 | 81.5 | 88.0 | 44,681,354 | 1,589,255 | 1156.9 | budget reading of HY4-T2-H11 |
| HY4-T2-X2 | Hy4-flash (NVFP4) | 61/71 | 61 | 87.4 | 87.7 | 86.7 | 96,282,170 | 1,855,854 | 1437.6 | budget reading of HY4-T2-H11 |
| Q38U-L0 | Qwen3.8 27B Uncensored MTP | 39/71 | 40 | 58.4 | 60.0 | 53.8 | 15,413,787 | 3,452,557 | 398.9 | arm |
| HY4-C | Hy4-flash (NVFP4) | 55/71 | 55 | 82.2 | 84.6 | 74.8 | 35,144,307 | 1,967,131 | 1485.8 | arm |
| Q38U-T2 | Qwen3.8 27B Uncensored MTP | 51/71 | 54 | 72.2 | 72.3 | 72.0 | 57,838,480 | 4,697,822 | 574.0 | arm |
| Q38U-T2-H11 | Qwen3.8 27B Uncensored MTP | 48/71 | 52 | 71.0 | 72.3 | 67.0 | 72,137,746 | 5,037,130 | 607.6 | arm |
| GLM-UP | GLM-5.3-Flash | 56/71 | 56 | 78.8 | 78.5 | 80.0 | 17,278,440 | 2,144,728 | 1710.3 | arm |
| GLM-T2-H11 | GLM-5.3-Flash | 59/71 | 59 | 82.8 | 81.5 | 86.7 | 20,226,521 | 1,910,253 | 1490.1 | arm |
| GLM-T2-W8 | GLM-5.3-Flash | 57/71 | 57 | 77.7 | 75.4 | 84.4 | 56,310,460 | 2,960,914 | 2252.8 | budget reading of GLM-T2-H11 |
| INK-T2 | Inkling 2 Mini Derisked (Basalt NVFP4-MX8) | 49/71 | 49 | 70.6 | 72.3 | 65.3 | 70,883,493 | 5,367,401 | 226.5 | arm |
| INK-T2-S1 | Inkling 2 Mini Derisked (Basalt NVFP4-MX8) | 51/71 | 51 | 71.9 | 72.3 | 70.7 | 64,747,685 | 4,959,068 | 209.6 | repeat of INK-T2 |
| INK-T2-STOCK | Inkling 2 Mini (Basalt NVFP4-MX8) | 53/71 | 53 | 75.3 | 75.4 | 75.1 | 64,862,866 | 4,900,235 | 215.9 | arm |
| INK-T2-STOCK-H11 | Inkling 2 Mini (Basalt NVFP4-MX8) | 52/71 | 52 | 76.4 | 78.5 | 70.2 | 71,306,876 | 5,461,334 | 223.7 | arm |
| INK-UP8K | Inkling 2 Mini Derisked (Basalt NVFP4-MX8) | 49/71 | 49 | 68.9 | 69.2 | 68.0 | 73,541,527 | 5,300,048 | 202.7 | arm |
| INK-T3 | Inkling 2 Mini (Basalt NVFP4-MX8) | 52/71 | 52 | 74.7 | 75.4 | 72.4 | 203,079,166 | 8,478,549 | 439.2 | arm |
| INK-T2-SC117 | Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8) | 51/71 | 51 | 72.5 | 72.3 | 72.9 | 62,001,879 | 4,367,930 | 241.8 | arm |
| INK-T2-SC117-H11 | Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8) | 51/71 | 51 | 74.1 | 75.4 | 70.2 | 71,453,629 | 4,046,396 | 236.9 | arm |
| INK-T2-SC117-X2 | Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8) | 52/71 | 52 | 76.4 | 78.5 | 70.2 | 159,758,331 | 5,398,558 | 352.8 | budget reading of INK-T2-SC117-H11 |
| Q4-T2 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 53/71 | 54 | 75.8 | 75.4 | 76.9 | 48,211,141 | 2,454,614 | 193.4 | arm |
| Q4-T2-S1 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 57/71 | 57 | 81.6 | 81.5 | 81.8 | 37,679,715 | 2,607,363 | 210.4 | repeat of Q4-T2 |
| Q4-T2-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 54/71 | 54 | 78.0 | 78.5 | 76.4 | 63,308,951 | 2,495,092 | 196.4 | arm |
| Q4-T2-X2 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 53/71 | 54 | 79.3 | 81.5 | 72.4 | 135,415,343 | 2,969,088 | 315.2 | budget reading of Q4-T2-H11 |
| Q4Q5-T2 | Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF) | 53/71 | 55 | 75.5 | 75.4 | 76.0 | 73,139,032 | 3,917,710 | 353.5 | arm |
| Q4Q5-T2-H11 | Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF) | 55/71 | 55 | 73.5 | 70.0 | 84.0 | 60,663,785 | 3,495,278 | 386.8 | arm |
| Q4Q5-T2-X2 | Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF) | 53/71 | 55 | 78.4 | 81.5 | 68.9 | 124,591,499 | 4,749,776 | 660.9 | budget reading of Q4Q5-T2-H11 |
| Q4Q5S-T2 | Qwen4-35B-A3B (Unsloth UD-Q5_K_XL GGUF, stock) | 54/71 | 54 | 75.9 | 75.4 | 77.3 | 47,004,991 | 2,813,910 | 278.2 | arm |
| Q4Q8-T2 | Qwen4-35B-A3B abliterated (SC117 UD-Q8_K_XL GGUF) | 52/71 | 53 | 72.9 | 72.3 | 74.7 | 46,568,186 | 2,916,875 | 493.2 | arm |
| Q4ST-T2-H11 | Qwen4-35B-A3B abliterated (SC117 Strata Balanced) | 44/71 | 47 | 66.2 | 69.2 | 56.9 | 67,461,405 | 2,961,103 | 313.1 | arm |
| Q4ST-T2-S1 | Qwen4-35B-A3B abliterated (SC117 Strata Balanced) | 47/71 | 50 | 73.5 | 78.5 | 58.7 | 61,768,608 | 2,721,680 | 296.7 | repeat of Q4ST-T2-H11 |
| GLM-T2-X2 | GLM-5.3-Flash | 57/71 | 58 | 78.2 | 75.4 | 86.7 | 123,188,153 | 3,583,787 | 2897.6 | budget reading of GLM-T2-H11 |
| Q38U-T2-X2 | Qwen3.8 27B Uncensored MTP | 55/71 | 58 | 80.5 | 82.3 | 75.2 | 161,829,687 | 7,342,679 | 998.1 | budget reading of Q38U-T2-H11 |
| DS1214-T2-H11 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 62/71 | 62 | 89.1 | 90.8 | 84.0 | 15,866,825 | 1,735,494 | 1134.2 | arm |
| DS1214-T2-H11-W8 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 67/71 | 67 | 96.0 | 96.9 | 93.3 | 39,878,548 | 3,178,553 | 2248.8 | budget reading of DS1214-T2-H11 (partial: 70 of 71 units) |
| DS1214-T2-H11-CACHE | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 62/71 | 62 | 89.6 | 90.8 | 86.2 | 25,020,984 | 2,168,576 | 1074.5 | arm |
| DS1214-T2-H11-CACHE-W8 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 63/71 | 63 | 90.3 | 90.8 | 88.9 | 35,769,017 | 2,840,548 | 1333.1 | budget reading of DS1214-T2-H11-CACHE |
| DS1214D-T2-H11-CACHE-V141 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 65/71 | 65 | 94.9 | 96.9 | 88.9 | 21,096,033 | 2,155,186 | 997.6 | arm |
| Q4-T2-H11-UB64 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 54/71 | 54 | 76.3 | 75.4 | 79.1 | 54,858,971 | 2,667,736 | 202.9 | repeat of Q4-T2-H11 |
| Q4-T2-C32-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 52/71 | 54 | 78.6 | 81.5 | 69.9 | 61,740,842 | 4,630,761 | 358.6 | budget reading of Q4-T2-H11 |
| Q4-T2-NN-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 52/71 | 54 | 74.7 | 75.4 | 72.4 | 61,706,510 | 2,473,315 | 226.8 | arm |
| Q4-T2-C16-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 54/71 | 55 | 79.7 | 81.5 | 74.2 | 53,574,613 | 3,083,265 | 222.2 | budget reading of Q4-T2-H11 |
| DS1214D-T2-H11-CACHE-V142-W8 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 67/71 | 67 | 97.8 | 100.0 | 91.1 | 40,972,915 | 3,115,916 | 1392.8 | budget reading of DS1214D-T2-H11-CACHE-V142 |
| DS1214D-T2-H11-CACHE-V142 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 63/71 | 63 | 90.3 | 90.8 | 88.9 | 21,952,780 | 2,147,700 | 1011.4 | arm |
| DS1214D-T2-H11-CACHE-V152 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 65/71 | 65 | 89.7 | 87.7 | 95.6 | 23,346,931 | 2,239,999 | 1012.1 | arm |
| DS1214D-T2NN-H11-CACHE-V152 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 63/71 | 63 | 91.8 | 93.8 | 85.8 | 25,457,669 | 2,243,675 | 1059.9 | arm |
| DS1214D-T2LOOSE-H11-CACHE-V152 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 67/71 | 67 | 97.8 | 100.0 | 91.1 | 68,818,335 | 9,535,556 | 3459.6 | budget reading of DS1214D-T2-H11-CACHE-V152 |
| Q4-T2-LOOSE-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 57/71 | 57 | 81.7 | 81.5 | 82.2 | 128,239,601 | 6,238,315 | 502.1 | budget reading of Q4-T2-H11 |
| Q4-T2-J4-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 52/71 | 52 | 78.3 | 81.5 | 68.4 | 59,567,378 | 2,540,191 | 381.4 | repeat of Q4-T2-H11 |
| Q4-T2-J4-T10-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 51/71 | 52 | 75.8 | 78.5 | 68.0 | 53,831,143 | 2,298,379 | 339.4 | repeat of Q4-T2-H11 |
| DS1214-T2-H11-CACHE-V142 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 63/71 | 63 | 90.3 | 90.8 | 88.9 | 22,804,091 | 2,351,297 | 1100.8 | arm |
| Q4-T2-J4-FA-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 55/71 | 56 | 80.2 | 81.5 | 76.0 | 57,183,996 | 2,329,055 | 406.5 | arm; one-model reading |
| Q4-T2-J4-FA-H11-S1 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 54/71 | 55 | 78.1 | 78.5 | 76.9 | 47,394,783 | 2,833,207 | 500.3 | repeat of Q4-T2-J4-FA-H11; one-model reading |
| Q4-T2-J4-RB-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 55/71 | 55 | 78.4 | 78.5 | 78.2 | 63,464,688 | 4,135,774 | 650.4 | budget reading of Q4-T2-H11 |
| Q4-T2-J4-AL-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 52/71 | 53 | 76.1 | 78.5 | 68.9 | 64,362,941 | 2,572,143 | 411.9 | arm |
| DS1214-T2-H11-CACHE-V142-W8 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 66/71 | 66 | 93.7 | 93.8 | 93.3 | 41,041,471 | 3,157,431 | 1420.4 | budget reading of DS1214-T2-H11-CACHE-V142 |
| Q4-T2-J4-REX-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 53/71 | 54 | 73.5 | 72.3 | 76.9 | 73,613,012 | 3,511,280 | 562.8 | repeat of Q4-T2-H11 |
| Q4-T2-J4-NOTH-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 42/71 | 43 | 61.7 | 63.1 | 57.4 | 81,633,819 | 1,495,419 | 283.9 | arm; one-model reading |
| Q4-T2-J4-H11-S1 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 54/71 | 54 | 74.7 | 72.3 | 81.8 | 54,503,254 | 3,409,633 | 545.4 | repeat of Q4-T2-H11 |
| Q4-T2-J4-COMBO-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 47/71 | 48 | 70.6 | 72.3 | 65.4 | 64,164,500 | 4,068,463 | 649.8 | budget reading of Q4-T2-H11; one-model reading |
| Q4-T2-BO3-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 53/71 | 53 | 73.5 | 72.3 | 76.9 | 163,026,710 | 7,441,849 | 662.7 | budget reading of Q4-T2-H11 |
| DS1214-T2-H11-CACHE-V142-W8-C32 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 64/71 | 64 | 90.8 | 90.8 | 91.1 | 39,953,663 | 7,866,033 | 2936.2 | budget reading of DS1214-T2-H11-CACHE-V142 |
| DS1214-T2-H11-CACHE-V145 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 62/71 | 62 | 89.6 | 90.8 | 86.2 | 22,484,182 | 2,193,517 | 1061.2 | arm |
| Q4-T2-TURNHINT-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 50/71 | 50 | 71.3 | 72.3 | 68.4 | 61,668,693 | 2,811,091 | 255.1 | arm |
| Q4-XH-MINI-TOOL | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 48/71 | 49 | 72.5 | 75.4 | 63.7 | 15,810,949 | 1,107,737 | 87.7 | foreign harness, never ranked |
| Q4-XH-MINI-TEXT | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 46/71 | 48 | 66.4 | 66.9 | 64.9 | 32,255,637 | 2,075,041 | 145.4 | foreign harness, never ranked |
| DS1214-T2NN-H11-CACHE-V145 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 65/71 | 65 | 93.2 | 93.8 | 91.1 | 20,068,318 | 2,291,244 | 1115.3 | arm |
| Q4-XH-OPENCODE | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 52/71 | 52 | 72.9 | 72.3 | 74.7 | 60,354,162 | 2,180,981 | 171.2 | foreign harness, never ranked |
| Q4-XH-OMP | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 47/71 | 47 | 66.0 | 66.2 | 65.3 | 15,596,911 | 1,782,829 | 113.5 | foreign harness, never ranked |
| DS1214-T2C32-H11-CACHE-V145 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 58/71 | 58 | 80.0 | 78.5 | 84.4 | 12,373,012 | 2,516,060 | 1239.3 | budget reading of DS1214-T2-H11-CACHE-V145 |
| DS1214D-XH-OMP-V152 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 59/71 | 59 | 80.5 | 78.5 | 86.7 | 15,931,107 | 1,394,856 | 557.6 | foreign harness, never ranked |
| DS1214D-XH-OMP-C32-V152 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 61/71 | 61 | 85.1 | 84.6 | 86.7 | 38,951,758 | 2,557,286 | 1010.8 | foreign harness, never ranked |
| DS1214D-T2-H11-CACHE-V161 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 64/71 | 64 | 90.8 | 90.8 | 91.1 | 18,652,073 | 2,119,517 | 992.7 | arm |
| DS1214D-XH-OMP198-V161 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | 59/71 | 59 | 83.9 | 84.6 | 81.8 | 18,214,622 | 1,512,461 | 631.9 | foreign harness, never ranked |
<!-- v5-study-rows:end -->

## Appendix B. Sources

- The ledger: [`docs/HARNESS_NOTES.md`](../HARNESS_NOTES.md).
- The board and its rules: [`docs/RESULTS.md`](../RESULTS.md),
  `evals/v5_board.py`.
- Campaign method: [`docs/MODEL_CAMPAIGN.md`](../MODEL_CAMPAIGN.md).
- Per-model reports in this directory: `V5_DEEPSEEK_CAMPAIGN-2026-11-20.md`,
  `V5_DEEPSEEK_T2_HARNESS11-2026-12-06.md`, `V5_GLM_UP-2026-11-23.md`,
  `V5_HY4_FLASH-2026-11-22.md`, `V5_HY4_T2_HARNESS11-2026-12-07.md`,
  `V5_QWEN38_RTX5090-2026-11-22.md`, `V5_QWEN4_RTX5090-2026-12-06.md`,
  `V5_INKLING2_MINI_RTX5090-2026-11-24.md`,
  `V5_INKLING2_MINI_I_T3-2026-11-25.md`,
  `V5_INKLING2_MINI_SC117-2026-11-25.md`,
  `V5_EVAL_HOST_CALIBRATION-2026-11-23.md`,
  `V5_QWEN4_STRATA_RTX5090-2026-12-14.md`.
- The failure audits of the DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw)
  rows: `evals/audit/reviews/ds1214-t2-failure-audit-2026-12-15.md`,
  `ds1214-t2-w8-failure-audit-2026-12-16.md`,
  `ds1214-t2-cacheon-failure-audit-2026-12-16.md`, and their integrity
  reviews beside them.
- `docs/reports/HARNESS_LOOSENESS-2026-12-16.md` (the looser arms for
  DeepSeek-V4.1-Flash-1214 and Qwen4; section 7.4.7), merged after draft
  0.7; its section 7 holds the first three Qwen4 results, and their
  failure audit is `evals/audit/reviews/q4-loose-failure-audit-2026-12-17.md`.
- Section 10's sources: the board notes of DS1214-T2-H11-CACHE-W8 and
  DS1214D-T2-H11-CACHE-V141, their failure audits under
  `evals/audit/reviews/`, the ledger's budget and second-pack tables,
  `docs/reports/MIA_1214_RECIPE_V141-2026-12-16.md` and
  `MIA_1214_RECIPE_V142-2026-12-16.md` (the recipe moves),
  `QWEN4_WAVE2-2026-12-16.md` (wave 2 and its protocol) and
  `HARNESS_LANDSCAPE-2026-12-17.md` (best-of-k, the turn hint and the
  `XH_*` arms). The `Q4_T2_c16` count (55 raw) is the campaign
  coordinator's reading of the finished arm, 2026-12-17. This draft's one
  read-only look at the rig's campaign directory found only the campaign
  state file and no results file, so the count is not re-derived here; it
  had no board row yet (2026-12-26: it has since, Q4-T2-C16-H11).
- The tables of section 7.4 that are not quoted from a row's note were
  counted from the board's result files with `evals/v5_board.py`'s merge
  (an agent exit code of −1 is a wall stop; a final turn equal to the
  unit's limit is a turn-limit end).
