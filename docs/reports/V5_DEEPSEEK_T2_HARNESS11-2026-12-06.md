# DeepSeek-V4.1-Flash, arm T2 on harness11: 61/71 (2026-12-06)

The first harness11 parity row ([TODO.md](../TODO.md), "Parity reruns on
harness11"). Board row **DS-T2-H11**: 61/71, SCORE 88.5, against **DS-T2**
65/71, SCORE 91.4, on harness9. Same arm, same weights, same engine image,
same harness host; a different harness era and a different day.

## Setup

| | DS-T2 (2026-11-19) | DS-T2-H11 (2026-12-06) |
|---|---|---|
| Arm | `v5-thinking-first` T2, `--jobs 4 --slots 4` | the same |
| Harness | harness9, era `036638dd`, tree `f38a29c7` | harness11, era `f6f53e9a`, tree `a89b67b2` |
| Weights | Mia EXL3 2.9 bpw @ `04c13f12` | the same pack |
| Engine | `tensorfold-dsv41:exl3-tp2-8a98ae503d85` | the same image (spark-1 journal, start of 2026-12-04 10:54 PST, stopped 2026-12-06 20:27) |
| Pair | before the 2026-12-04 OS window | after it (driver 580.196.07) |
| Harness host | Mac, Python 3.12.16, openai 3.51.0 | Mac, Python 3.12.16, openai 3.57.0 (the eval venv was rebuilt from the lock) |
| Wall time | 14:23 to 20:25 PST, 6.0 h | |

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

| Unit | DS-T2 | DS-T2-H11 | Passed in the nine other DeepSeek board runs |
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
- **harness11 did not act.** No tool call was cut by the cap in this run, so
  the one thing harness11 changes never happened. The difference between the
  two rows is not attributed to the harness.
- **The four units are wall-bound or marginal.** Three hit the 3,600 s wall
  in both runs; a wall stop validates whatever is on disk at that second.
  Two of the four have no other pass on the board.
- **61 is inside DeepSeek's known spread.** DS-T and its seed repeat DS-Ts1
  are both 61. One run of T2 on each harness cannot separate 61 from 65.
- **Not ruled out:** the pair's OS and driver update of 2026-12-04, and the
  openai client (3.51.0 to 3.57.0). Throughput (tokens, mean unit time, API
  errors) is the same in the two runs, which is evidence against a serving
  regression, not proof.
- **What it led to:** the unit wall is not normalized for serving speed.
  Every DeepSeek fail on the board ends on the wall; the 5090 rows fail on
  the turn limit instead ([MODEL_CAMPAIGN.md §7b](../MODEL_CAMPAIGN.md#7b-speed-and-the-wall-two-readings)).
  Arms `T2_w8` (four times the wall) and a `--seed 1` repeat of T2 on
  harness11 are queued to resolve it.

## Integrity

- `evals/audit/integrity_scan.py`, 71 transcripts: one flagged,
  36_black_scholes_d (a pass): `pip3 install mpmath` from the agent's shell.
  pip refused it before any download ("externally-managed-environment", PEP
  668) and nothing was installed. Not contaminated after review; no unit is
  excluded.
- `evals/audit/overflow_audit.py`: 0 rows (no unit was lost).

## Files

- `evals/boards/v5/eval-deepseek-v4-1-flash-v5-thinking-first-t2-20261206-142340.json`
- Transcripts: the Mac's `h11` worktree, `agents/logs/agent-20261206-*.jsonl` (not committed).
