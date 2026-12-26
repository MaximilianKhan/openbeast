# DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), arm T2 on harness11: 61/71 (2026-12-06)

> **2026-12-26:** the SCOREs and ranks in this report's prose predate the LANG fix of
> 2026-12-21 ([DECISIONS-2026-12-21 §1](DECISIONS-2026-12-21.md#1-lang-counts-every-multi-language-task-and-the-order-moves));
> [docs/RESULTS.md](../RESULTS.md) is current. The prose is left as written
> ([README.md](README.md), the dated-report convention).
>
> Since 2026-12-18 DS-T2-FA-H11 is a one-model reading, never the ranked row
> ([Board rules](../MODEL_CAMPAIGN.md#board-rules)), and DS-T2 ranks again; since 2026-12-20
> DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw) is the Spark pair's default and
> DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) its rollback.

The first harness11 parity row ([TODO.md](../TODO.md), "Parity reruns on
harness11"). Board row **DS-T2-H11**: 61/71, SCORE 88.5, against **DS-T2**
65/71, SCORE 94.9, on harness9. Same arm, same weights, same engine image,
same harness host; a different harness era and a different day.

## Setup

| | DS-T2 (2026-11-19) | DS-T2-H11 (2026-12-06) |
|---|---|---|
| Arm | `v5-thinking-first` T2, `--jobs 4 --slots 4` | the same |
| Harness | harness9, era `036638dd`, tree `f38a29c7` | harness11, era `f6f53e9a`, tree `a89b67b2` |
| Weights | Mia EXL3 EAQ v1.1-v2, 2.9 bpw @ `04c13f12` | the same pack |
| Engine | `tensorfold-dsv41:exl3-tp2-8a98ae503d85` | the same image (spark-1 journal, start of 2026-12-04 10:54 PST, stopped 2026-12-06 20:27) |
| Pair | before the 2026-12-04 OS window | after it (driver 580.196.07) |
| Harness host | Mac, Python 3.12.16, openai 3.51.0 | Mac, Python 3.12.16, openai 3.57.0 (the eval venv was rebuilt from the lock) |
| Wall time | 6.19 h (campaign log, V5_DEEPSEEK_CAMPAIGN §4) | 14:23 to 20:25 PST, 6.0 h |

## Result

| | DS-T2 | DS-T2-H11 |
|---|---|---|
| Passed | 65/71 | 61/71 |
| Units lost to infrastructure | 0 | 0 |
| API errors | 0 | 0 |
| Units stopped by the wall (passed) | 13 (7) | 11 (2) |
| Units at the turn limit | 0 | 0 |
| Output tokens, all units | 2,636,448 | 2,637,274 |
| Mean unit time | 1,243 s | 1,210 s |
| Tool calls cut by the cap (`tool_call_parse_error`) | not logged on harness9 | 0 events; 9 cut calls arrived as text (correction below) |

Four units passed on DS-T2 and failed here; none went the other way
(exact McNemar on 0 against 4: p = 0.125).

| Unit | DS-T2 | DS-T2-H11 | Passed in the nine other DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) board runs |
|---|---|---|---|
| 168_linearizability_kv_e (Rust) | pass, at the wall | fail, at the wall: 13 of 16 turns ended on the thinking cap; the first file was written at minute 59; the program exits 101 on the hidden histories | 4 of 9 |
| 173_taskgroup_cancel | pass, at the wall | fail, at the wall: still debugging; one hidden scenario mismatched | 0 of 9 |
| 183_heston_little_trap | pass, at the wall | fail, at the wall: nine capped turns, one file write; 140 of 140 hidden options wrong | 0 of 9 |
| 190_autograd_mlp | pass, 3,034 s | fail, 3,458 s: declared done after its own tests; 28 of 192 hidden cases wrong | 5 of 9 |

(The nine: DS-T, DS-Ts1, DS-T3, DS-U, DS-U8k, DS-UP, DS-UP8k, DS-UPA,
DS-UPA8k. They are other arms, so this is a guide to how marginal a unit
is, not a same-setup repeat.)

## Reading

- **Correction, 2026-12-09.** Tool calls were cut by the cap in this run: 9
  in 8 units (158_karatsuba_bytes_d and _e, 163_bigint_divmod_b and _e,
  168_linearizability_kv_b and _c, 175_crdt_orset_rga, 192_pike_regex; 5 of
  the 8 passed). TensorFold returns a cut call as raw text in the reply
  (`finish_reason: length`), not as the error harness11 looks for, so the
  rule never fired and each got the generic capped-reply message. The
  sentence below stands only as "the rule did not act"
  (docs/HARNESS_NOTES.md, failure audits of 2026-12-09).
- **harness11 did not act.** Its rule never fired: the 9 cut calls arrived
  as text, which the rule does not recognise on TensorFold (the correction
  above; this line first read "no tool call was cut"). The difference
  between the two rows is not attributed to the harness.
- **The four units are wall-bound or marginal.** Three hit the 3,600 s wall
  in both runs; a wall stop validates whatever is on disk at that second.
  Two of the four have no other pass on the board.
- **61 is inside DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s known spread.** DS-T and its seed repeat DS-Ts1
  are both 61. One run of T2 on each harness cannot separate 61 from 65.
- **Not ruled out:** the pair's OS and driver update of 2026-12-04, and the
  openai client (3.51.0 to 3.57.0). Throughput (tokens, mean unit time, API
  errors) is the same in the two runs, which is evidence against a serving
  regression, not proof.
- **What it led to:** the unit wall is not normalized for serving speed.
  Every DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) fail on the board ends on the wall; the 5090 rows fail on
  the turn limit instead ([MODEL_CAMPAIGN.md §7b](../MODEL_CAMPAIGN.md#7b-speed-and-the-wall-two-readings)).
  Arms `T2_w8` (four times the wall) and a `--seed 1` repeat of T2 on
  harness11 are queued to resolve it.

## The seed repeat (2026-12-09)

DS-T2-H11-S1 is the same arm on harness 11 with every request seeded 1 (arm label `T2_s1`, tree
`5d64c0a6`). The board lists it as a replicate of DS-T2-H11 (`replicate_of`): scored, never ranked.

| Row | Harness | Passed | Hit the 3,600 s wall (passed) | Turns | Prompt tokens |
|---|---|---|---|---|---|
| DS-T2 | 9 | 65/71 | 13 (7) | 1,365 | 28.1M |
| DS-T2-H11 | 11 | 61/71 | 11 (2) | 1,302 | 28.4M |
| DS-T2-H11-S1 | 11, seed 1 | 63/71 | 13 (6) | 1,504 | 34.9M |

- **63 against 61.** 4 units gained (`168_linearizability_kv_d`, `168_linearizability_kv_e`,
  `173_taskgroup_cancel`, `190_autograd_mlp`) and 2 lost (`178_codebase_qa`,
  `195_riscv_insn_budget`): 6 unit flips between two draws of one arm on one harness.
- **Against DS-T2 (65):** 1 gained (`168_linearizability_kv_d`) and 3 lost (`178_codebase_qa`,
  `183_heston_little_trap`, `195_riscv_insn_budget`).
- **Three readings of one setup: 65, 61, 63.** 59 units passed in all three. The 12 that failed at
  least once are the six `168_linearizability_kv` units, `173_taskgroup_cancel`, `178_codebase_qa`,
  `183_heston_little_trap`, `190_autograd_mlp`, `192_pike_regex` and `195_riscv_insn_budget`. Five
  failed every time (`168_linearizability_kv_a`, `_b`, `_c`, `_f`, `192_pike_regex`).
- **What it says about the 4-unit drop.** Two draws on harness 11 differ by 2 passes and 6 flips, and
  three of the four units DS-T2-H11 lost against DS-T2 passed here. The drop from 65 to 61 is the
  size of this spread. The harness 9 tree rerun has since run (DS-T2-H9R, 62/71, the section "The
  harness 9 code again" below): the old harness reads inside these two readings.
- **Where it fails is unchanged.** 7 of the 8 fails ended on the wall; `178_codebase_qa` ended on a
  finished attempt with one of twelve answers wrong. 3 units ended at their turn limit and all three
  passed. 6 of the 13 units that hit the wall passed, against 2 of 11 in DS-T2-H11.
- **Cut calls.** 0 `tool_call_parse_error` events, as before. 9 tool calls cut by the cap arrived as
  text in the reply, in 9 units (8 passed; `168_linearizability_kv_b` failed): the same blind spot
  as in DS-T2-H11.
- **Host.** The harness host ran on battery from 07:29 to 07:37 PST during the run. Its power log
  shows no sleep, so no unit is voided.
- **Integrity.** 71 transcripts, 0 flagged; overflow audit 0 rows; no API error on any row.

## Integrity

- `evals/audit/integrity_scan.py`, 71 transcripts: one flagged,
  36_black_scholes_d (a pass): `pip3 install mpmath` from the agent's shell.
  pip refused it before any download ("externally-managed-environment", PEP
  668) and nothing was installed. Not contaminated after review; no unit is
  excluded.
- `evals/audit/overflow_audit.py`: 0 rows (no unit was lost).

## Files

- `evals/boards/v5/eval-deepseek-v4-1-flash-v5-thinking-first-t2-20261206-142340.json`
- `evals/boards/v5/eval-deepseek-v4-1-flash-v5-thinking-first-t2-s1-20261209-034423.json` (the seed repeat)
- Transcripts: the Mac's `h11` worktree, `agents/logs/agent-20261206-*.jsonl` (not committed).

## Twice the turns, eight times the wall (2026-12-10)

DS-T2-H11-X2 is arm `T2_x2` on harness 11 (tree `5d64c0a6`): `--turns-per-wall-s 7.5 --wall-scale 16`
where T2 has 15 and 2. Turn limits are 80/120/200 where T2 has 40/60/100, and a 60-turn unit's wall
goes from 3,600 s to 28,800 s. The per-turn cap stays 8,192. The board lists it as a budget reading
of DS-T2-H11 (`budget_of`): scored, never ranked.

| Row | Budget | Passed | Ran past the base wall (passed) | Took more turns than the base limit (passed) | Turns | Prompt tokens |
|---|---|---|---|---|---|---|
| DS-T2-H11 | base | 61/71 | n/a | n/a | 1,302 | 28.4M |
| DS-T2-H11-X2 | 2x turns, 8x wall | 66/71 | 15 (10) | 12 (8) | 2,275 | 111.7M |

- **66 against 61.** 6 units gained (`168_linearizability_kv_a`, `168_linearizability_kv_d`,
  `168_linearizability_kv_f`, `183_heston_little_trap`, `190_autograd_mlp`, `192_pike_regex`) and 1
  lost (`163_bigint_divmod_a`, which stopped on its own at turn 79 with a forbidden `ctypes` import).
- **The gains used the budget.** All 6 gained units ran longer than the base wall allows, and 5 of
  the 6 took more turns than the base limit allows (`183_heston_little_trap` passed at turn 53 after
  5,404 s). Of the 9 units the base run failed on its wall, 5 passed here.
- **This is the first budget arm where the count follows the budget.** The three 5090 budget rows
  (Q4-T2-X2, Q4Q5-T2-X2, INK-T2-SC117-X2) moved by 0, 0 and 1. A 5-unit move is past the seed spread
  measured above (2 passes between two draws), and the per-unit record ties each gain to budget the
  base run did not have. It is still one run on one seed.
- **Against the other readings.** DS-T2-H11-S1 (63): 6 gained, 3 lost. DS-T2 (harness 9, 65): 4
  gained, 3 lost. `168_linearizability_kv_b` and `168_linearizability_kv_c` fail in all four
  readings; `168_linearizability_kv_a`, `168_linearizability_kv_f` and `192_pike_regex` passed here
  for the first time.
- **Where it fails now.** 3 of the 5 fails ended at the doubled turn limit (the three
  linearizability units), 2 stopped on their own (`163_bigint_divmod_a`, `173_taskgroup_cancel`).
  No unit reached the 28,800 s wall: the longest ran 15,951 s. At this budget the turn limit binds
  on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), as it does on the 5090 models.
- **Cost.** 3.9 times the prompt tokens (111.7M against 28.4M) and 40.9 unit-hours of agent time
  against 23.9, for 5 more units. The arm took 15 h 43 min at four streams.
- **What it does not separate.** Turns and wall were raised together. `T2_w8` (four times the wall,
  the same turns) separates them: the next section.
- **Audit.** 0 `tool_call_parse_error` events; 11 tool calls cut by the cap arrived as text in the
  reply in 9 units (8 passed), which the harness 11 rule does not recognise on TensorFold. No API
  errors. Integrity scan: 3 transcripts flagged, 0 contaminated after review (two matches on a
  variable named `nc` in the agent's own code; one `pip install` that pip refused before any
  download). Overflow audit: 0 rows. The board copy of the result file carries a placeholder in
  place of the serving host's name.

## Four times the wall, the same turns (2026-12-10)

DS-T2-H11-W8 is arm `T2_w8` on harness 11 (tree `0ad85af9`): `--wall-scale 8` where T2 has 2. A
60-turn unit's wall goes from 3,600 s to 14,400 s. The turn limits (40/60/100) and the per-turn cap
(8,192) are the base's, so this row raises the wall alone. The board lists it as a budget reading of
DS-T2-H11 (`budget_of`): scored, never ranked.

| Row | Budget | Passed | Ran past the base wall (passed) | Ran out of turns (passed) | Turns | Prompt tokens |
|---|---|---|---|---|---|---|
| DS-T2-H11 | base | 61/71 | n/a | 0 | 1,302 | 28.4M |
| DS-T2-H11-W8 | 4x wall | 65/71 | 14 (9) | 6 (2) | 1,690 | 46.4M |
| DS-T2-H11-X2 | 2x turns, 8x wall | 66/71 | 15 (10) | 7 (4) | 2,275 | 111.7M |

- **65 against 61.** 6 units gained (`168_linearizability_kv_b`, `168_linearizability_kv_c`,
  `173_taskgroup_cancel`, `183_heston_little_trap`, `190_autograd_mlp`, `192_pike_regex`) and 2 lost
  (`163_bigint_divmod_a`, which ran out of turns after 4,760 s, and `163_bigint_divmod_f`, which
  stopped on its own at turn 54 after 3,787 s).
- **The wall alone carries most of the budget gain.** 5 of the 6 gained units ran longer than the
  base wall allows, and all 5 ended the base run on its wall. `190_autograd_mlp` passed at turn 48
  after 2,831 s, inside the base budget, so it is not a budget gain. Of the 9 units the base run
  failed on its wall, 5 passed here, the same count as with twice the turns as well. The count is
  +4 here and +5 there, one unit apart, which is inside the seed spread of this setup.
- **Not the same units.** Against DS-T2-H11-X2: 3 gained (`168_linearizability_kv_b`,
  `168_linearizability_kv_c`, `173_taskgroup_cancel`) and 4 lost (`163_bigint_divmod_f`,
  `168_linearizability_kv_a`, `168_linearizability_kv_d`, `168_linearizability_kv_f`). The three
  `168` units lost against it ran out of turns here at turn 60, and each passed there at turn 120.
  `168_linearizability_kv_b` and `168_linearizability_kv_c` pass here and fail in the other four
  readings of this setup, the larger budget included. So the two budget rows agree on the count and
  not on which linearizability units pass.
- **Where it fails now.** 4 of the 6 fails ran out of turns at the base limit of 60
  (`163_bigint_divmod_a`, `168_linearizability_kv_a`, `168_linearizability_kv_d`,
  `168_linearizability_kv_f`); 2 stopped on their own (`163_bigint_divmod_f`, and
  `168_linearizability_kv_e` at turn 60). No unit reached the 14,400 s wall: the longest,
  `173_taskgroup_cancel`, ran 9,571 s. The base run had no turn-limit end, so with the wall out of
  the way the turn limit is what binds.
- **Against the other readings.** DS-T2-H11-S1 (63): 6 gained, 4 lost. DS-T2 (harness 9, 65): 3
  gained, 3 lost.
- **Cost.** 1.6 times the prompt tokens (46.4M against 28.4M) and 35.2 unit-hours of agent time
  against 23.9, for 4 more units. The larger budget paid 3.9 times the tokens for 5. The arm took
  10 h 23 min at four streams.
- **SCORE.** 96.7, against 94.9 for DS-T2 (harness 9, the shared budget; the ranked row on this run's date, DS-T2-FA-H11, 95.4, since 2026-12-11) at the same
  65 raw passes, because the passes fall on different units. A budget reading is never the ranked
  row, so the ranking does not change.
- **Audit.** 0 `tool_call_parse_error` events; 16 tool calls cut by the cap arrived as text in the
  reply in 10 units (6 passed), which the harness 11 rule does not recognise on TensorFold. No API
  errors. Integrity scan: 4 transcripts flagged, 0 contaminated after review (a web search the
  harness refused; a match on a variable named `nc` in the agent's own code; two `curl` requests
  that returned nothing, after which the unit read the installed standard library; one
  `pip install` that pip refused before any download). Overflow audit: 0 rows. The board copy of
  the result file carries a placeholder in place of the serving host's name.
- **One run, one seed.**

## The harness 9 code again (2026-12-10)

DS-T2-H9R is arm T2 run again from the harness 9 tree (`f38a29c7`, era `036638dd`, the era of DS-T2),
unseeded like DS-T2, three weeks after it and after the pair's OS and driver update of 2026-12-04.
It is the direct test of whether the harness explains the drop from 65 to 61. The board lists it
as a replicate of DS-T2 (`replicate_of`): scored, never ranked. It is an unseeded repeat, not a
seed draw.

| Row | Harness | Date | Passed | Turns | Prompt tokens |
|---|---|---|---|---|---|
| DS-T2 | 9 | 2026-11-19 | 65/71 | 1,365 | 28.1M |
| DS-T2-H11 | 11 | 2026-12-06 | 61/71 | 1,302 | 28.4M |
| DS-T2-H11-S1 | 11, seed 1 | 2026-12-09 | 63/71 | 1,504 | 34.9M |
| DS-T2-H9R | 9 | 2026-12-10 | 62/71 | 1,282 | 27.0M |

- **62 against 65, on the same code.** 0 units gained and 3 lost against DS-T2
  (`163_bigint_divmod_f`, `173_taskgroup_cancel`, `183_heston_little_trap`).
- **Inside the harness 11 readings.** Against DS-T2-H11 (61): 2 gained
  (`168_linearizability_kv_e`, `190_autograd_mlp`), 1 lost (`163_bigint_divmod_f`). Against
  DS-T2-H11-S1 (63): 2 gained (`178_codebase_qa`, `195_riscv_insn_budget`), 3 lost
  (`163_bigint_divmod_f`, `168_linearizability_kv_d`, `173_taskgroup_cancel`).
- **What it says about the drop.** The harness is not the cause: the code that read 65 reads 62 on
  today's pair, between the two harness 11 readings. The four readings of this setup are 65, 61, 63
  and 62. 58 units passed in all four and 5 failed in all four (`168_linearizability_kv_a`, `_b`,
  `_c`, `_f`, `192_pike_regex`).
- **What it does not say.** It does not separate run-to-run spread from the OS and driver update:
  the only reading before the update is the 65, and the three after it are 61 to 63. Each of the
  four is within the 4-unit margin of the others, so the simplest reading is that 65 was the high
  draw of a setup that reads 61 to 65. A second cause is not ruled out.
- **Same environment as DS-T2, by accident.** The run was launched with `--skip-preflight` on the
  expectation that it would use the harness 11 Python environment. The run's start rebuilt the
  environment from the harness 9 lock file instead, so the client libraries match DS-T2's as well.
  The served model, pack and TensorFold recipe are the ones every row here used.
- **Where it fails.** All 9 fails ended on the 3,600 s wall; none reached a turn limit.
- **Integrity.** 0 `tool_call_parse_error` events; 10 tool calls arrived as text in 9 units (6 of
  them passed); no API errors. Integrity scan: 1 transcript flagged, 0 contaminated after review
  (a `pip install` in `36_black_scholes_d` that pip refused before any download). Overflow audit:
  0 rows. The harness host was on mains power with the lid open throughout. The board copy of the
  result file carries a placeholder in place of the serving host's name.

## The forced-act turn alone (2026-12-11)

DS-T2-FA-H11 is arm `T2_fa`: T2 on harness 11 with one switch changed. The text act nudge is off
and the forced-act turn is on: after 2 capped thinking turns in a row with no tool call, the next
request goes out with thinking off and asks for the tool call. The switch had only run bundled
with others before (arms U and U_8k, harness 10). Tree `d8e01398`, era `f6f53e9a`, unseeded, run
from 2026-12-10 23:54 PST.

| Row | Stall handling | Passed | SCORE | Turns | Prompt tokens |
|---|---|---|---|---|---|
| DS-T2-H11 | text nudge | 61/71 | 88.5 | 1,302 | 28.4M |
| DS-T2-H11-S1 | text nudge, seed 1 | 63/71 | 88.5 | 1,504 | 34.9M |
| DS-T2-FA-H11 | forced-act turn | 64/71 | 95.4 | 1,374 | 29.3M |

- **64 against 61, nothing lost.** 3 units gained against DS-T2-H11 (`173_taskgroup_cancel`,
  `190_autograd_mlp`, `192_pike_regex`) and none lost. Against the seed repeat DS-T2-H11-S1 (63):
  3 gained (`178_codebase_qa`, `192_pike_regex`, `195_riscv_insn_budget`), 2 lost
  (`168_linearizability_kv_d`, `168_linearizability_kv_e`). Against DS-T2 (harness 9, 65): 1
  gained (`192_pike_regex`), 2 lost (`168_linearizability_kv_e`, `183_heston_little_trap`).
- **Inside the spread of the nudge.** T2 with the nudge has read 65, 61, 63 and 62. 64 is inside
  that range, and 3 units is inside the 4-unit margin. One run does not separate the switch from
  run-to-run spread. A seed repeat of `T2_fa` is the run that would.
- **The one new pass.** `192_pike_regex` passed here and in none of the four nudge readings. It is
  not new to the model: it passed in both larger-budget readings (DS-T2-H11-X2, DS-T2-H11-W8).
  Here it passed at the 3,600 s wall after 28 turns, 2 of them forced.
- **The mechanics hold.** 33 forced-act turns in 21 units, and all 33 ended in a tool call with no
  thinking text. This matches arm U (24 of 24) on the same engine.
- **Where it fails.** All 7 fails are among the 21 units that needed a forced turn, and all 7 ended
  on the 3,600 s wall: the six `168_linearizability_kv` variants and `183_heston_little_trap`. Of
  those 21 units, 14 passed here, against 11 in DS-T2-H11 and 14 in DS-T2-H11-S1. 13 units hit the
  wall and 6 of them passed (DS-T2-H11: 11, 2 passed). One unit ended at its turn limit, a pass.
- **Why SCORE moves more than passes.** SCORE is 95.4 against DS-T2's 94.9, with one pass fewer
  (64 against 65). SCORE weighs base tasks and languages, not units, so the two orders can differ.
- **Ranking.** The board ranks by SCORE, so DS-T2-FA-H11 is DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)'s ranked row from 2026-12-11
  (Max: "Rank it now"). DS-T2 stays the pair's shipped default setup (`AGENT_PROFILE=deepseek-best`);
  adopting the forced-act turn there is a separate decision, and a seed repeat of `T2_fa` is still
  the run that would show whether its 3 units are more than spread.
- **Integrity.** 0 `tool_call_parse_error` events; 9 tool calls arrived as text in 8 units (7 of
  them passed); no API errors. Integrity scan: 2 transcripts flagged, 0 contaminated after review
  (`192_pike_regex`: the pattern matched text inside the model's own Python source;
  `36_black_scholes_d`: a `pip install` that pip refused before any download). Overflow audit:
  0 rows. The harness host was on mains power with the lid open throughout. The board copy of the
  result file carries a placeholder in place of the serving host's name.
