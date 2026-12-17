# What an agent harness buys a local model: the OpenBeast v5 ablation study

**Draft 0.7, 2026-12-16.** Changelog: 2026-12-17, the first three looser-harness rows of Qwen4 Mix-33G (Q4-T2-H11-UB64, the control; Q4-T2-C32-H11, the 32,768 cap; Q4-T2-NN-H11, the act nudge off; 54 raw each) added to sections 7.4.2, 7.4.4 and 7.4.7. 2026-12-16 (draft 0.7), the three
rows of DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) added (DS1214-T2-H11,
the partial DS1214-T2-H11-W8 and DS1214-T2-H11-CACHE: sections 2.2, 3.3,
4.10, 4.11, 6, 9 and the appendix), and a new section 7.4, the cross-tier
view: a stated tiering rule, every harness lever by tier with MEASURED and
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

We ran 57 passes of one 71-unit coding suite (56 full, one stopped at 70 of
71 units), plus one reference run, across six open-weight model families
(seven models, counting the two DeepSeek-V4.1-Flash packs, 1017 and 1214, as
the board does), five inference engines and two hardware classes, changing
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
   of 3. A single run cannot establish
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
   (Mia EXL3 v3, 2.9 bpw), repeated the wall reading: four times the wall
   took it from 62 to 67 (a partial row, 70 of 71 units, the missing unit
   counted as a fail), 5 of its 8 wall-ended fails passing.
6. **Across capability tiers, the mean gain from a looser budget is
   highest in the top open-weight tier and the most consistent there, and
   the tiering cannot be separated from serving speed** (section 7.4).
   Grouped by their T2 readings, the two DeepSeek packs gained +4, +5 and +5
   from looser budgets (mean +4.7); GLM and Hy4 −2, −1, +5 and +6 (mean
   +2.0); the four 5090 models 0, 0, +1 and +6 (mean +1.75). Every single
   pair is at or within 2 units of the 4-unit margin, and each lower tier
   holds one row as large as the top tier's. No looser budget
   cost any model more than 2 units, and no arm has made a lower-tier model's
   budget tighter than T2. The one lever with repeated evidence for a
   tighter setting, the 8,192 reply cap, was measured on the top open tier,
   where it helped. So the data on hand support "the strongest local models
   use extra budget" more than "a tight harness helps the weaker ones", and
   every tier boundary coincides with a platform boundary: the top two
   tiers are the Spark-pair models, the third is the 5090.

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
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) T2 | 62, 62 | 0 (2 swapped each way) | harness 11, one recipe version and the session cache apart (caching off, then on); not a seed repeat |
| Hy4 T2 | 60, 55, 60 | 5 | harness 9, harness 11, more wall that was hardly used |
| Qwen4 Mix-33G T2 | 54, 57, 54 (raw) | at least 3 | seed, harness 11; the seed row (57) has 6 units lost to `server_error` and counted as fails, so 57 is a lower bound |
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
  units changing sides. Unit-level claims ("this change rescued unit X")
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
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) (Spark pair, session cache off) | 62 | 67, partial: 70 of 71 units, the missing one a fail (6 gained, 1 lost) | not run | 2.5 times; not run |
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

**Hy4's gain is mostly a redraw.** With more wall alone, only 3 units ran
past the base wall (2 of them gains), and four of its gains passed at the
same turn limit they had failed at before, two of them inside the base wall. Its three readings of one setup are 60, 55 and 60. With twice the
turns as well it reads 61: 4 of the 6 gains took more turns than the base
limit allows, and three passed on turn 120 of 120, so the turns were used.
But the count is one above the wall-only row (4 gained, 3 lost against it),
and both rows converted 4 of the base run's 11 turn-limit fails. On the
count, twice the turns is not separated from a redraw. SCORE does move (87.4
against 82.8 and 83.2; SOLVE 87.7 where every earlier Hy4 T2 row has 81.5).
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
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), wall only (partial) | +5 | 0 | 17, 14, 5 | none in the base | 5 of 8 |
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
| Qwen4-35B-A3B (raw counts) | Mix-33G; SC117 Q5; stock Q5; SC117 Q8 | 54, 57, 54; 55, 55; 54; 53 |
| Qwen4-35B-A3B on another engine (raw counts) | SC117 Strata Balanced pack on the Strata engine | 47, 50 (seed repeat) |
| DeepSeek-V4.1-Flash, harness 11 | 1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw); 1214 (Mia EXL3 v3, 2.9 bpw) | 61, 63; 62, 62 |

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
  SOLVE equal (90.8), SCORE 92.3 against 89.6 through LANG. Speed changed:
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
| More wall converts for DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | supported, just past the margin, partial | +5 (wall only) against a base of 62, with one unit unmeasured and counted as a fail; 5 of 8 wall-ended fails passed; one run, session cache off on both sides |
| The 1214 pack and the 1017 pack differ at T2 | not separated | 62 and 62 against 61 and 63; 67 (partial) against 65 at four times the wall |
| The session cache changes the count | not separated | 62 against 62 with the recipe version changed too; speed 28.4 against 21.6 completion tokens per agent-second |
| The gain from a looser budget grows with tier | a tendency, not established | tier means +4.7, +2.0 and +1.75; each lower tier holds one row as large as the top tier's; tiers coincide with platforms (section 7.4) |
| A tight harness helps lower-tier models | not established; the tighter-than-T2 direction is not measured | looser budgets moved tiers 2 and 3 by −2 to +6, never below −2; a looser cap bundle cost Hy4 5 (HY4-C, harness 9); no arm tightened a lower-tier model below T2 (section 7.4) |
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

### 7.3 What "tier" means here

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

### 7.4 The cross-tier view (2026-12-16)

Max's hypothesis, in his words: a tight harness (thinking caps, act
nudges, turn and wall budgets) helps lower-quality models but may constrain
higher-quality ones, which "already manage themselves so well that they can
have looser restrictions". This section groups the models into capability
tiers by their v5 results, lays every harness lever out by tier, and reads
the hypothesis against the rows on the board. It adds no run. Every cell is
marked MEASURED (a pair on the board isolates the lever on a model of that
tier), BUNDLED (the lever changed with something else) or NOT MEASURED.

#### 7.4.1 The tiering rule

**A model's tier is the mean raw pass count of all its readings at T2's
budget** (any harness version from 9 on, any seed, every weights build on
one engine; budget readings and other arms excluded): **tier 1 at 61 or
more, tier 2 from 56 to 60, tier 3 at 55 or less.** The reference is kept
apart, because it ran under its own scaffold.

| Tier | Model | T2 readings (raw) | Mean | SCORE of those rows | Platform | Where its fails end at T2 (harness 11) |
|---|---|---|---|---|---|---|
| reference | Claude Opus 5.5 (Claude Code's tools, no turn or reply cap) | 71 | 71 | 100.0 | API | none failed at T2's wall scale; 3 at half of it |
| 1 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 65, 61, 63, 62 | 62.8 | 88.5 to 94.9 | Spark pair, TensorFold | the wall |
| 1 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 62, 62 | 62.0 | 89.6, 92.3 | Spark pair, TensorFold | the wall |
| 2 | GLM-5.3-Flash (EXL3, 4 bpw) | 59 | 59.0 | 82.8 | Spark pair, TensorFold | the wall |
| 2 | Hy4-flash (NVFP4) | 60, 55 | 57.5 | 82.8, 83.4 | Spark pair, vLLM | the turn limit |
| 3 | Qwen4-35B-A3B, four GGUF builds | 54, 57, 54, 55, 55, 54, 53 | 54.6 | 75.5 to 81.6 | RTX 5090, llama.cpp | the turn limit |
| 3 | Qwen3.8 27B Uncensored MTP | 54, 52 | 53.0 | 73.6, 75.0 | RTX 5090, llama.cpp | the wall and the turn limit |
| 3 | Inkling 2 Mini, three Basalt packs | 49, 51, 53, 52, 51, 51 | 51.2 | 75.3 to 79.1 | RTX 5090, Basalt | the turn limit |
| 3 | Qwen4-35B-A3B, SC117 Strata Balanced pack | 47, 50 | 48.5 | 68.3, 73.5 | RTX 5090, Strata | the turn limit |

Three limits on what the rule can carry:

- **The tiers are an ordering, not a separation.** No tier-1 reading is
  below a tier-2 reading (61 against 60), but adjacent tier means are about
  3 units apart (62.0 against 59.0; 57.5 against 54.6), inside the 4-unit
  margin of a single pair, and tiers 2 and 3 overlap reading for reading
  (Hy4's 55 against Qwen4's 57). SCORE orders the tiers the same way, with
  no overlap (88.5 and up; 82.8 to 83.4; 81.6 and down). Only the 1017 pack
  has four readings; GLM has one.
- **Tier is platform.** Tiers 1 and 2 are exactly the Spark-pair models,
  tier 3 exactly the 5090 models. A difference between tiers is also a
  difference in serving speed (about 15 to 30 against 140 to 500 tokens a
  second per stream), in engine and in harness host. Two models cross the
  line on which limit binds: Hy4 (tier 2, turn-bound like the 5090) and
  Qwen3.8 (tier 3, ending 9 of its 19 fails at the wall like the Sparks).
  They are the only leverage the data has for telling tier apart from the
  binding limit.
- **Which limit binds, by row** (fails ending at the wall / at the turn
  limit / on the model's own stop, harness 11 T2 rows, counted from the
  board's files: an agent exit code of −1 is a wall stop, a final turn equal
  to the unit's limit a turn-limit end):

| Tier | Row | Fails | Wall / turns / own stop |
|---|---|---|---|
| 1 | DS-T2-H11 | 10 | 9 / 0 / 1 |
| 1 | DS-T2-H11-S1 | 8 | 7 / 0 / 1 |
| 1 | DS1214-T2-H11 | 9 | 8 / 0 / 1 |
| 1 | DS1214-T2-H11-CACHE | 9 | 7 / 1 / 1 |
| 2 | GLM-T2-H11 | 12 | 11 / 0 / 1 |
| 2 | HY4-T2-H11 | 16 | 2 / 10 / 4 |
| 3 | Q4-T2-H11 | 17 | 0 / 14 / 3 |
| 3 | Q4Q5-T2-H11 | 16 | 2 / 8 / 6 |
| 3 | Q38U-T2-H11 | 19 | 9 / 7 / 3 |
| 3 | INK-T2-STOCK-H11 | 19 | 0 / 18 / 1 |
| 3 | INK-T2-SC117-H11 | 20 | 0 / 18 / 2 |
| 3 | Q4ST-T2-H11 | 24 | 1 / 18 / 5 |

#### 7.4.2 Every lever, by tier

Margins for a single pair: tier 1 about 4 units (the 1017 pack's T2 has
read 61 to 65); tier 2 not sized by any seed repeat (Hy4's readings across
a harness version span 5); tier 3 about 3 to 4 on llama.cpp (Qwen4), 3
with 17 units changing sides on Strata, about 2 on Basalt. Counts are raw;
"6/2" is units gained and lost.

| Lever | Tier 1: DeepSeek 1017, 1214 | Tier 2: GLM, Hy4 | Tier 3: the 5090 models |
|---|---|---|---|
| Thinking on, from off | NOT MEASURED (always on) | MEASURED once: GLM +15 scored (+18 raw, 19/1), with the wall doubled to keep the turn count | BUNDLED: Qwen3.8 L0 to T2, +14 raw across a harness version with every T2 switch |
| Reply cap 16,384 to 8,192 | MEASURED three times (1017): +4 (6/2), +3 (3/0), +3 (5/2) | BUNDLED: Hy4 +5 (7/2) with the assists and the nudge; GLM 56 against 59 across setups | BUNDLED: Inkling −1 (2/3) with three times the turns and an engine patch (I_T3) |
| Reply cap 8,192 to 32,768 | NOT MEASURED (`T2_w8_c32`, `T2_c32` queued on 1214) | NOT MEASURED | MEASURED once: Qwen4 Mix-33G 0 (6/6) against its control; replies at the cap 176 to 31, fails still end on turns |
| Act nudge removed (no act prompt) | NOT MEASURED (`T2_nn` queued on 1214) | NOT MEASURED | MEASURED once: Qwen4 Mix-33G 0 (4/4) against its control |
| Reply cap 8,192 to 4,096 | MEASURED once (1017): 0 (3/3) | NOT MEASURED | NOT MEASURED (Strata's 6,144-token thinking limit is an engine property, not this lever) |
| Act nudge to forced-act turn | MEASURED once (1017): +3 (3/0) against the base, +1 (3/2) against its seed repeat; 57 of 57 forced turns made a call | mechanism only: GLM 22 of 22 forced turns made a call (inside UP); Hy4 cannot run it (vLLM ignores the switch); count NOT MEASURED | mechanism fails on Basalt (18 of 68); count BUNDLED (Inkling 49 against 49, five switches); llama.cpp NOT MEASURED |
| Cut-call rule, harness 9 to 11 | inert on 1017 (calls arrived as text), 65 to 61, which the harness 9 rerun (62) shows is not the harness; acts on 1214 (32 calls answered), no pair | inert on Hy4 (60 to 55, 0 cut calls); GLM no parity pair | acts on llama.cpp: 0, 0, −2 raw (8, 5 and 18 calls answered); inert on Basalt: −1, 0 |
| Four times the wall, same turns (`_w8`) | MEASURED twice: 1017 +4 (6/2); 1214 +5 (6/1, partial, cache off) | MEASURED twice: Hy4 +5 (7/2, 2 of the gains used the wall); GLM −2 (1/3) | NOT MEASURED |
| Twice the turns and more wall (`_x2`) | MEASURED once: 1017 +5 (6/1); 1214 NOT MEASURED | MEASURED twice: Hy4 +6 (6/0; +1 over its `_w8`); GLM −1 (2/3) | MEASURED four times: Qwen4 Mix-33G 0 (5/5), Qwen4 SC117 Q5 0 (4/4), Inkling SC117 +1 (1/0), Qwen3.8 +6 (7/1) |
| Serving configuration | recipe version and session cache together: 0 (2/2) on 1214; speed +31% | NOT MEASURED (one engine per model) | engine and pack format together: Qwen4 on Strata 6.1 below the GGUF mean over two seeds; direction repeated, size did not |
| Weights build of one model | 1017 to 1214: +1 (2/1) at T2, +2 (4/2) at four times the wall | NOT MEASURED | abliteration and quantization: within 1 to 4 (three Inkling packs, four Qwen4 GGUFs) |
| Seed (noise) | MEASURED: 0 (1/1) on T; 2 (4/2) on T2 | NOT MEASURED: no seed repeat on GLM or Hy4 | MEASURED: Inkling 2 (2/0), Qwen4 at least 3 (5/2), Strata 3 (10/7); an unseeded Qwen4 repeat at another prompt micro-batch (`-ub 64`), 0 (5/5) |
| Assists (diagnostics, verify-done, environment block, wall warnings) | NOT MEASURED alone | BUNDLED: GLM −1 (C to E, with packs) | NOT MEASURED |
| Planning lines | MEASURED twice (1017): +3 (4/1), +2 (2/0) | BUNDLED (GLM UP) | BUNDLED (Inkling UP_8k) |
| Frozen procedure pack | MEASURED twice (1017): −3 (0/3), −3 (0/3) | NOT MEASURED | NOT MEASURED |

The pattern in the table is itself a finding: tier 1 has the one-variable
pairs, tier 2 has the bundles, tier 3 has the budget readings. Almost no
lever is measured in all three tiers. The budget levers are the exception,
and they are the only place a cross-tier statement can be tested.

#### 7.4.3 Does the gain from a looser budget grow with tier?

Every budget reading on the board, read against its own harness 11 base:

| Tier | Row (lever) | Base | Net | Gained / lost | Gains that used the extra budget |
|---|---|---|---|---|---|
| 1 | DS-T2-H11-W8 (wall) | 61 | +4 | 6 / 2 | 5 of 6 |
| 1 | DS-T2-H11-X2 (turns and wall) | 61 | +5 | 6 / 1 | 6 of 6 |
| 1 | DS1214-T2-H11-W8 (wall, partial) | 62 | +5 | 6 / 1 | 5 of 6 |
| 2 | HY4-T2-W8 (wall) | 55 | +5 | 7 / 2 | 2 of 7 |
| 2 | HY4-T2-X2 (turns and wall) | 55 | +6 | 6 / 0 | 4 of 6 |
| 2 | GLM-T2-W8 (wall) | 59 | −2 | 1 / 3 | 1 of 1 |
| 2 | GLM-T2-X2 (turns and wall) | 59 | −1 | 2 / 3 | 1 of 2 |
| 3 | Q4-T2-X2 (turns and wall) | 54 | 0 | 5 / 5 | 2 of 5 |
| 3 | Q4Q5-T2-X2 (turns and wall) | 55 | 0 | 4 / 4 | 0 of 4 |
| 3 | INK-T2-SC117-X2 (turns and wall) | 51 | +1 | 1 / 0 | 1 of 1 |
| 3 | Q38U-T2-X2 (turns and wall) | 52 | +6 | 7 / 1 | 5 of 7 |

"Used the extra budget" means the gained unit ran past the base wall or
the base turn limit (section 4.10); the rest passed inside the base
budget, a redraw.

| Tier | Rows | Mean net | Gained / lost, pooled | Net per base fail | Gains that used the budget |
|---|---|---|---|---|---|
| 1 | 3 | +4.7 | 18 / 4 | 14 of 29 (0.48) | 16 of 18 (89%) |
| 2 | 4 | +2.0 | 16 / 8 | 8 of 56 (0.14) | 8 of 16 (50%) |
| 3 | 4 | +1.75 | 17 / 10 | 7 of 72 (0.10) | 8 of 17 (47%) |

Read with care. The pooled counts are not independent: the two 1017 rows
share a base, as do each Hy4 and GLM pair. Every single pair is within 2
units of the 4-unit margin. And each lower tier holds one row as large as
the top tier's: Hy4 +6 in tier 2, Qwen3.8 +6 in tier 3.

What the table supports: **on average the top open tier gained most from
looser budgets, and almost all of its gains used them; in the lower tiers
about half of the gains were redraws.** It does not separate tier from the
binding limit. The two tier-1 base runs ended 9 of 10 and 8 of 9 fails on
the wall, the limit every budget row lifts. In tier 3 the one model that
gained, Qwen3.8, is the one whose base run was wall-bound; in tier 2 the
wall-bound model, GLM, gained nothing. So each predictor has one
exception: "tier" fails on Qwen3.8, "the wall binds" fails on GLM. One run
per row, one seed.

#### 7.4.4 Do the stronger models stay under the thinking cap?

Replies that ran to the 8,192-token reply cap, as a share of all replies
(from the rows' notes and reports, counted by `evals/audit/capped_turns.py`
or the per-model reports; "not recorded" means no whole-run count exists):

| Tier | Row | Engine | At the cap / all replies | Share |
|---|---|---|---|---|
| 1 | DS1214-T2-H11 | TensorFold | 110 / 909 | 12.1% |
| 1 | DS1214-T2-H11-CACHE | TensorFold | 131 / 1,155 | 11.3% |
| 1 | DS1214-T2-H11-W8 | TensorFold | 193 / 1,478 | 13.1% |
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

The top open tier runs to the cap on 11 to 13% of its replies: inside the
tier-3 range (2 to 15%) and above GLM's 8.7%. Nothing here shows a stronger
model staying under the cap. The spread inside tier 3 follows the engine
more than the model: Basalt's unpatched build adds empty capped turns
(upstream #588), Strata keeps 2,048 tokens of the cap for the answer, and
llama.cpp lets thinking run to the whole cap. A cross-tier comparison of
this rate is therefore an engine comparison as much as a model one. The
reference model ran with no reply cap, so its rate is NOT MEASURED.

#### 7.4.5 Does a tight setting help the lower tiers?

- **No arm has made a tier-2 or tier-3 model's setting tighter than T2.**
  No 4,096 cap, no halved turns, no halved wall below T2's on those models.
  The direction "tight helps weak" is NOT MEASURED.
- **A looser budget never cost a lower-tier model more than 2 units; a
  looser cap once cost 5, in a bundle.** The eight lower-tier budget rows
  above read −2, −1, +5, +6, 0, 0, +1 and +6, five of them inside 2 units
  of the base, at 1.2 to 6.1 times its prompt tokens. Two lower-tier
  setups loosened the reply cap to 16,384: Inkling's I_T3 (with three
  times the turns and an engine patch) read 52 against 53, and Hy4's HY4-C
  (GLM's best setup: no assists, no nudge) read 55 against HY4-T2's 60
  (harness 9, 7 gained and 2 lost going to T2). HY4-C is the one
  lower-tier reading in the direction of "tight helps weak". It is a
  bundle of three changes, one run, one unit past the margin, on a model
  served at Spark speed, where the cap's time cost (section 4.3) applies
  whatever the tier. For the lower tiers, then: a tight budget is cheaper
  at about the same count, and a tight cap helped once, on a slowly served
  model, in a bundle.
- **The one tighter setting with repeated evidence helped the top open
  tier.** The 8,192 cap against 16,384 is +3 to +4 three times on the 1017
  pack (section 4.3). At T2's wall this runs against "a tight harness
  constrains the stronger model". The mechanism measured is time: at about
  30 tokens a second a capped 16,384-token reply costs about nine minutes
  of a 60-minute wall. Whether the cap constrains the same model once the
  wall no longer binds is NOT MEASURED (section 7.4.6, arm 4).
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
tier converts looser budgets more consistently than the tiers below it
(+4, +5, +5; nearly every gain used the budget), and so does the reference.
But the tight setting with the best evidence, the 8,192 reply cap, helped
that same top tier, and the top tier runs to the cap as often as the tiers
below it, so "manage themselves" is not visible in the thinking length.
The half about weaker models is neither established nor refuted: looser
budgets left the lower tiers' counts flat at a higher cost, a looser cap
cost Hy4 5 units once in a bundle (the time mechanism of a slowly served
model explains that as well as its tier does), and no arm has tightened a
lower-tier setting below T2. Every tier is also a platform, so what
looks like a tier effect may be the binding limit (Qwen3.8 is the
exception that suggests so; GLM is the exception that suggests not).

Arms that would settle it, by information per unit-hour:

1. **A speed-matched wall on a 5090 model.** Qwen4 Mix-33G at T2 with the
   wall scaled down until its tokens per unit match the Spark pair's, then
   the same with four times that wall. It makes a tier-3 model wall-bound
   like tier 1 and asks whether it converts the wall as tier 1 does. 5090
   hours only.
2. **A tier-3 model served on the Spark pair** (Qwen4-35B-A3B at T2 and
   `T2_w8`): the same question from the other side, with the platform held
   equal.
3. **Tighter than T2 on tiers 2 and 3**: a 4,096 cap and, separately, half
   the turns on Qwen4 Mix-33G and on GLM, with the same arm on
   DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) for symmetry. The
   direction "tight helps weak" has no arm at all.
4. **The cap loosened with the wall lifted**: `T2_w8` at a 16,384 cap
   against `T2_w8` at 8,192, on DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9
   bpw) and on Qwen4 Mix-33G. It asks whether the cap constrains a strong
   model once time is not the limit.
5. **Stall handling loosened**: the nudge off and no forced-act turn, on
   the same two models. Does a top-tier model recover from a capped turn
   without being told?
6. **The top tier's missing budget rows**: DeepSeek-V4.1-Flash-1214 (Mia
   EXL3 v3, 2.9 bpw) `T2_x2`, and its caching-on `T2_w8`.
7. **Seed repeats where none exist**: GLM T2 and Hy4 T2 on harness 11
   (tier 2 has no sized margin), and one budget row per tier (no budget row
   has been repeated).
8. **A model above the local tiers under the same runner**: Claude Opus 5.5
   through the OpenBeast runner at T2's switches. It is the only way to see
   whether T2 costs a stronger model anything with the harness held equal.
   It puts an outside API in the eval loop, which is Max's decision.

#### 7.4.7 Looser arms in flight (reserved)

A separate analysis, `docs/reports/HARNESS_LOOSENESS-2026-12-16.md` (in
progress on its own branch, not on main when this draft was written), is
choosing and queueing looser arms for DeepSeek-V4.1-Flash-1214 (Mia EXL3
v3, 2.9 bpw) and Qwen4. This study does not repeat its analysis. Its rows
enter the tables of sections 7.4.2 and 7.4.3 when they land on the board.

| Model | Arm | Lever loosened | Base | Reading |
|---|---|---|---|---|
| DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | named in HARNESS_LOOSENESS-2026-12-16 | named there | DS1214-T2-H11-CACHE (62) | NOT YET MEASURED |
| Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | `Q4_T2`, the control: Q4-T2-H11-UB64 | none (`-ub 64`) | Q4-T2-H11 (54 raw) | 54 raw, 54 scored; 5 gained, 5 lost: the spread of a repeat |
| Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | `Q4_T2_c32`: Q4-T2-C32-H11 | reply cap 8,192 to 32,768 | the control (54 raw) | 54 raw, 52 scored; 6 gained, 6 lost. Replies at the cap 176 to 31; 15 of 17 fails still end on the turn limit; 1.8 times the agent time |
| Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | `Q4_T2_nn`: Q4-T2-NN-H11 | act nudge off | the control (54 raw) | 54 raw, 52 scored; 4 gained, 4 lost; 14 of 17 fails end on the turn limit |
| Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | `Q4_T2_c16`, `Q4_loose` | cap 16,384; cap, nudge, turns and wall together | the control; Q4-T2-X2 | running, queued |

**The Qwen4 reading (2026-12-17).** Loosening the reply cap or the act
nudge made no difference to Qwen4's count: 54, 54 and 54 raw, the same as
Q4-T2-H11 and Q4-T2-X2. That is consistent with its fails ending on turns
(14 to 15 of 17 in every arm), a limit neither lever changes. For the
hypothesis of section 7.4: a tier-3 model was not constrained by T2's cap
or nudge in a way this suite can measure, and loosening them cost it
nothing in count. The 32,768 cap cost 1.8 times the agent time. One run
per arm. The details and unit lists are in HARNESS_LOOSENESS-2026-12-16
section 7.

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
- **Tiers are confounded with speed and engine** (sections 7.3 and 7.4).
  Every tier boundary in section 7.4 is also a platform boundary, and the
  tier means of adjacent tiers differ by less than the margin of one pair.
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
12. **The cross-tier arms of section 7.4.6**: a speed-matched wall on a
    5090 model, a tier-3 model on the Spark pair, tighter-than-T2 settings
    on tiers 2 and 3, the cap loosened with the wall lifted, stall handling
    loosened, DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) `T2_x2`, and
    a model above the local tiers under the same runner. The first two
    separate tier from serving speed; nothing else on the list can.

## Appendix A. Every row on the board

Generated from `evals/v5_board.py`. "Passed" is after exclusions; "Raw" is
before. A dash means the run recorded no usable figure.

| Row | Model | Passed | Raw | SCORE | SOLVE | LANG | Prompt tokens | Completion tokens | Mean s/unit | Role |
|---|---|---|---|---|---|---|---|---|---|---|
| GLM-L0 | GLM-5.3-Flash | 26/71 | 26 | 48.2 | 50.8 | 40.5 | 16,649,273 | 422,241 | 409.2 | arm |
| GLM-A | GLM-5.3-Flash | 31/71 | 31 | 56.9 | 60.0 | 47.7 | 18,725,452 | 448,632 | 401.3 | arm |
| GLM-B | GLM-5.3-Flash | 36/71 | 36 | 60.4 | 63.1 | 52.3 | 55,749,046 | 677,770 | 701.4 | arm |
| GLM-C | GLM-5.3-Flash | 51/71 | 54 | 76.7 | 75.4 | 80.5 | 14,274,788 | 1,056,366 | 1740.3 | arm |
| OPUS-REF | Claude Opus 5.5 | 71/71 | 71 | 100.0 | 100.0 | 100.0 | 0 | 0 | 220.2 | reference |
| GLM-E | GLM-5.3-Flash | 50/71 | 50 | 74.7 | 72.3 | 81.7 | 16,568,150 | 1,226,455 | 1712.7 | arm |
| DS-T | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 61/71 | 61 | 88.5 | 84.6 | 100.0 | 16,187,228 | 1,232,335 | 1350.6 | arm |
| DS-T2 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 65/71 | 65 | 94.9 | 96.9 | 88.9 | 28,140,397 | 2,636,448 | 1243.3 | arm |
| DS-T2-H9R | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 62/71 | 62 | 89.7 | 90.8 | 86.7 | 27,014,021 | 2,449,093 | 1272.1 | repeat of DS-T2 |
| DS-T2-H11 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 61/71 | 61 | 88.5 | 84.6 | 100.0 | 28,399,916 | 2,637,274 | 1210.5 | arm |
| DS-T2-H11-S1 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 63/71 | 63 | 88.5 | 87.7 | 91.1 | 34,936,464 | 2,679,396 | 1334.9 | repeat of DS-T2-H11 |
| DS-T2-H11-X2 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 66/71 | 66 | 95.5 | 96.9 | 91.1 | 111,737,853 | 4,985,456 | 2073.7 | budget reading of DS-T2-H11 |
| DS-T2-H11-W8 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 65/71 | 65 | 96.7 | 100.0 | 86.7 | 46,422,871 | 3,804,011 | 1783.5 | budget reading of DS-T2-H11 |
| DS-T2-FA-H11 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 64/71 | 64 | 95.4 | 93.8 | 100.0 | 29,294,011 | 2,493,762 | 1255.6 | arm |
| DS-Ts1 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 61/71 | 61 | 85.7 | 84.6 | 88.9 | 18,833,187 | 2,868,308 | 1351.3 | repeat of DS-T |
| DS-T3 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 65/71 | 65 | 91.5 | 90.8 | 93.9 | 38,279,928 | 2,260,595 | 1092.3 | arm |
| DS-U | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 59/71 | 59 | 85.5 | 81.5 | 97.4 | 23,588,215 | 2,792,411 | 1325.1 | arm |
| DS-UP | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 62/71 | 62 | 88.0 | 87.7 | 88.9 | 24,624,938 | 2,878,231 | 1341.7 | arm |
| DS-UPA | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 59/71 | 59 | 83.8 | 78.5 | 100.0 | 28,279,120 | 3,264,679 | 1514.0 | arm |
| DS-U8k | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 63/71 | 63 | 88.5 | 87.7 | 91.1 | 30,429,276 | 2,519,544 | 1202.2 | arm |
| DS-UP8k | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 65/71 | 65 | 91.4 | 90.8 | 93.3 | 26,876,212 | 2,456,141 | 1159.2 | arm |
| DS-UPA8k | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | 62/71 | 62 | 88.0 | 87.7 | 88.9 | 27,402,927 | 2,520,048 | 1206.5 | arm |
| HY4-T2 | Hy4-flash (NVFP4) | 60/71 | 60 | 83.4 | 81.5 | 89.0 | 47,921,687 | 1,605,430 | 1194.8 | arm |
| HY4-T2-H11 | Hy4-flash (NVFP4) | 55/71 | 55 | 82.8 | 81.5 | 86.7 | 37,819,775 | 1,387,436 | 1006.1 | arm |
| HY4-T2-W8 | Hy4-flash (NVFP4) | 60/71 | 60 | 83.2 | 81.5 | 88.0 | 44,681,354 | 1,589,255 | 1156.9 | budget reading of HY4-T2-H11 |
| Q38U-L0 | Qwen3.8 27B Uncensored MTP | 39/71 | 40 | 63.3 | 60.0 | 73.3 | 15,413,787 | 3,452,557 | 398.9 | arm |
| HY4-T2-X2 | Hy4-flash (NVFP4) | 61/71 | 61 | 87.4 | 87.7 | 86.7 | 96,282,170 | 1,855,854 | 1437.6 | budget reading of HY4-T2-H11 |
| HY4-C | Hy4-flash (NVFP4) | 55/71 | 55 | 82.2 | 84.6 | 74.8 | 35,144,307 | 1,967,131 | 1485.8 | arm |
| Q38U-T2 | Qwen3.8 27B Uncensored MTP | 51/71 | 54 | 75.0 | 72.3 | 83.1 | 57,838,480 | 4,697,822 | 574.0 | arm |
| Q38U-T2-H11 | Qwen3.8 27B Uncensored MTP | 48/71 | 52 | 73.6 | 72.3 | 77.3 | 72,137,746 | 5,037,130 | 607.6 | arm |
| GLM-UP | GLM-5.3-Flash | 56/71 | 56 | 81.9 | 78.5 | 92.3 | 17,278,440 | 2,144,728 | 1710.3 | arm |
| GLM-T2-H11 | GLM-5.3-Flash | 59/71 | 59 | 82.8 | 81.5 | 86.7 | 20,226,521 | 1,910,253 | 1490.1 | arm |
| GLM-T2-W8 | GLM-5.3-Flash | 57/71 | 57 | 80.9 | 75.4 | 97.4 | 56,310,460 | 2,960,914 | 2252.8 | budget reading of GLM-T2-H11 |
| INK-T2 | Inkling 2 Mini Derisked (Basalt NVFP4-MX8) | 49/71 | 49 | 76.5 | 72.3 | 89.1 | 70,883,493 | 5,367,401 | 226.5 | arm |
| INK-T2-S1 | Inkling 2 Mini Derisked (Basalt NVFP4-MX8) | 51/71 | 51 | 78.3 | 72.3 | 96.4 | 64,747,685 | 4,959,068 | 209.6 | repeat of INK-T2 |
| INK-T2-STOCK | Inkling 2 Mini (Basalt NVFP4-MX8) | 53/71 | 53 | 78.2 | 75.4 | 86.7 | 64,862,866 | 4,900,235 | 215.9 | arm |
| INK-T2-STOCK-H11 | Inkling 2 Mini (Basalt NVFP4-MX8) | 52/71 | 52 | 79.1 | 78.5 | 81.0 | 71,306,876 | 5,461,334 | 223.7 | arm |
| INK-UP8K | Inkling 2 Mini Derisked (Basalt NVFP4-MX8) | 49/71 | 49 | 75.1 | 69.2 | 92.7 | 73,541,527 | 5,300,048 | 202.7 | arm |
| INK-T3 | Inkling 2 Mini (Basalt NVFP4-MX8) | 52/71 | 52 | 77.4 | 75.4 | 83.6 | 203,079,166 | 8,478,549 | 439.2 | arm |
| INK-T2-SC117 | Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8) | 51/71 | 51 | 75.3 | 72.3 | 84.1 | 62,001,879 | 4,367,930 | 241.8 | arm |
| INK-T2-SC117-H11 | Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8) | 51/71 | 51 | 76.8 | 75.4 | 81.0 | 71,453,629 | 4,046,396 | 236.9 | arm |
| INK-T2-SC117-X2 | Inkling 2 Mini SC117 abliterated (Basalt NVFP4-MX8) | 52/71 | 52 | 79.1 | 78.5 | 81.0 | 159,758,331 | 5,398,558 | 352.8 | budget reading of INK-T2-SC117-H11 |
| Q4-T2 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 53/71 | 54 | 75.8 | 75.4 | 76.9 | 48,211,141 | 2,454,614 | 193.4 | arm |
| Q4-T2-S1 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 57/71 | 57 | 81.6 | 81.5 | 81.8 | 37,679,715 | 2,607,363 | 210.4 | repeat of Q4-T2 |
| Q4-T2-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 54/71 | 54 | 78.0 | 78.5 | 76.4 | 63,308,951 | 2,495,092 | 196.4 | arm |
| Q4-T2-X2 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 53/71 | 54 | 79.3 | 81.5 | 72.4 | 135,415,343 | 2,969,088 | 315.2 | budget reading of Q4-T2-H11 |
| Q4Q5-T2 | Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF) | 53/71 | 55 | 75.5 | 75.4 | 76.0 | 73,139,032 | 3,917,710 | 353.5 | arm |
| Q4Q5-T2-H11 | Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF) | 55/71 | 55 | 76.7 | 70.0 | 96.9 | 60,663,785 | 3,495,278 | 386.8 | arm |
| Q4Q5-T2-X2 | Qwen4-35B-A3B abliterated (SC117 UD-Q5_K_XL GGUF) | 53/71 | 55 | 81.0 | 81.5 | 79.5 | 124,591,499 | 4,749,776 | 660.9 | budget reading of Q4Q5-T2-H11 |
| Q4Q5S-T2 | Qwen4-35B-A3B (Unsloth UD-Q5_K_XL GGUF, stock) | 54/71 | 54 | 78.8 | 75.4 | 89.2 | 47,004,991 | 2,813,910 | 278.2 | arm |
| Q4Q8-T2 | Qwen4-35B-A3B abliterated (SC117 UD-Q8_K_XL GGUF) | 52/71 | 53 | 75.8 | 72.3 | 86.2 | 46,568,186 | 2,916,875 | 493.2 | arm |
| Q4ST-T2-H11 | Qwen4-35B-A3B abliterated (SC117 Strata Balanced) | 44/71 | 47 | 68.3 | 69.2 | 65.6 | 67,461,405 | 2,961,103 | 313.1 | arm |
| Q4ST-T2-S1 | Qwen4-35B-A3B abliterated (SC117 Strata Balanced) | 47/71 | 50 | 73.5 | 78.5 | 58.7 | 61,768,608 | 2,721,680 | 296.7 | repeat of Q4ST-T2-H11 |
| GLM-T2-X2 | GLM-5.3-Flash | 57/71 | 58 | 78.2 | 75.4 | 86.7 | 123,188,153 | 3,583,787 | 2897.6 | budget reading of GLM-T2-H11 |
| Q38U-T2-X2 | Qwen3.8 27B Uncensored MTP | 55/71 | 58 | 83.4 | 82.3 | 86.8 | 161,829,687 | 7,342,679 | 998.1 | budget reading of Q38U-T2-H11 |
| DS1214-T2-H11 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 62/71 | 62 | 92.3 | 90.8 | 96.9 | 15,866,825 | 1,735,494 | 1134.2 | arm |
| DS1214-T2-H11-W8 | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 67/71 | 67 | 96.0 | 96.9 | 93.3 | 39,878,548 | 3,178,553 | 2248.8 | budget reading of DS1214-T2-H11 (partial: 70 of 71 units) |
| DS1214-T2-H11-CACHE | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | 62/71 | 62 | 89.6 | 90.8 | 86.2 | 25,020,984 | 2,168,576 | 1074.5 | arm |
| Q4-T2-H11-UB64 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 54/71 | 54 | 76.3 | 75.4 | 79.1 | 54,858,971 | 2,667,736 | 202.9 | repeat of Q4-T2-H11 |
| Q4-T2-C32-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 52/71 | 54 | 78.6 | 81.5 | 69.9 | 61,740,842 | 4,630,761 | 358.6 | budget reading of Q4-T2-H11 |
| Q4-T2-NN-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | 52/71 | 54 | 77.4 | 75.4 | 83.6 | 61,706,510 | 2,473,315 | 226.8 | arm |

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
- The tables of section 7.4 that are not quoted from a row's note were
  counted from the board's result files with `evals/v5_board.py`'s merge
  (an agent exit code of −1 is a wall stop; a final turn equal to the
  unit's limit is a turn-limit end).
