# Next-era harness helpers, replayed on the transcripts we have (2026-12-17)

Spike for the overnight harness review (2026-12-16/17). Five helpers for a
**future** harness era are built as standalone modules in
`agents/harness_next/`, and a replay tool, `evals/audit/next_era_replay.py`,
feeds every existing harness11 transcript we hold to them, reply by reply and
call by call, exactly as a next-era runner would. Nothing imports the modules
from `agents/runner.py` (an era file), no era file changed, and no model,
engine, rig or Spark was touched. All counts below are readings of recorded
transcripts. **None is a measured pass**: no validator was run, because the
fixtures live under `/tmp/eval_*` and live arms were running.

| Helper | Module | What it would do in the runner |
|---|---|---|
| (a) result-keyed stall detector | `stall.py` | append a stall message to a tool result when results repeat, failures repeat, or numbered scratch files pile up |
| (b) text and cut call recovery | `textcall.py` | run a complete call that arrived as text; answer a cut, text or withheld call with harness11's cut-call message |
| (c) draft reuse | `draft.py` | save the code draft from a capped, call-free reply and name the file in the capped-think message |
| (d) overwrite guard | `overwrite.py` | warn before a destination file that last passed the agent's own check is rewritten |
| (e) turn-economy hint | `turn_hint.py` | tell turn-limited models that several calls in one reply cost one turn |

## 1. Data

Seventeen harness11 arms (1,206 units, 28,117 replies), all from read-only
copies of the harness host's trees (`agents/logs/` and `evals/results/`),
matched to result rows with `evals/audit/transcripts.py`. Unit counts and
pass counts match the board for every arm.

- DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), Spark pair, TensorFold:
  DS-T2-H11, -S1, -X2, -W8, DS-T2-FA-H11.
- DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw): DS1214-T2-H11 (recipe
  209f390, caching off), -CACHE, -W8 (partial, 70 units), -CACHE-W8 (67f7fe4).
- DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated), T2 on
  Mia's 1214 recipe 3f1096c (v1.4.1, **patch 0086**), 65/71.
- GLM-5.3-Flash: GLM-T2-H11, -W8, -X2. Hy4-flash NVFP4 (vLLM): HY4-T2-H11, -W8, -X2.
- Qwen4-35B-A3B on Strata (SC117 Strata Balanced pack): Q4ST-T2-H11.

**Not available here:** the Qwen4 Mix-33G GGUF rows on llama.cpp (Q4-T2-H11,
Q4-T2-X2), whose transcripts are on the rig only. That is where the audits
found the `183_heston_little_trap` test2..test35 loop and the five "worse
file at the end" units. The rig was off limits during this spike, so (a) and
(d) are not yet replayed on the rows that motivated them (section 8).

Run it again (offline, a few seconds per arm):

```bash
python3 evals/audit/next_era_replay.py \
  "DS1214-T2-H11-CACHE=<copy>/eval-deepseek-v4-1-flash-1214-...-t2-20261216-005807.json@<copy>/logs@engine=tensorfold-mia-1214-67f7fe4" \
  "Q4ST-T2-H11=<copy>/eval-qwen4-...-q4-t2-20261214-032019.json,<copy>/...-093607.json@<copy>/logs@tz=UTC@engine=strata" \
  --multi <copy>/logs --json replay.json
python3 -m pytest tests/test_harness_next.py -q
```

Point it at **copies**: never at a live tree's `agents/logs/` while an arm runs.

## 2. The replay table

Stall columns use the shipped defaults (section 3). "Early fire in pass units"
is a fire in a passing unit more than 5 replies before its end, the
false-alarm proxy from the review's success criterion (under 10%). The text
column is: DSML calls cut at the cap that arrived as text / cut calls the
server withheld (inferred) / complete text calls naming a tool the runner
does not have.

| Arm | Units (pass) | Stall: units fired, pass / fail | Early fire in pass units | Turn-limit fails fired | Replies after first fire, in fails | Text cut / withheld / unknown tool | Empty capped: with a draft (starts outside the tail) | Draft reused by the next destination write (≥50% of lines) | Overwrite warnings (pass / fail units) | End regressions, failed units | Write→run pairs (in turn-limit fails) | Multi-call replies |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DS1017-T2-H11 | 71 (61) | 2 / 1 | 1 (2%) | 0 of 0 | 21 | 9 / 0 / 0 | 108 of 163 (70) | 28 | 4 (4 / 0) | 1 | 97 (0) | 77 of 1,302 |
| DS1017-T2-H11-S1 | 71 (63) | 1 / 0 | 1 (2%) | 0 of 0 | 0 | 9 / 0 / 0 | 94 of 150 (60) | 13 | 5 (4 / 0) | 0 | 117 (0) | 80 of 1,504 |
| DS1017-T2-H11-X2 | 71 (66) | 5 / 1 | 5 (8%) | 1 of 3 | 55 | 11 / 0 / 0 | 185 of 334 (131) | 40 | 11 (6 / 2) | 1 | 131 (5) | 73 of 2,275 |
| DS1017-T2-H11-W8 | 71 (65) | 3 / 0 | 3 (5%) | 0 of 5 | 0 | 16 / 0 / 0 | 148 of 226 (95) | 39 | 1 (1 / 0) | 2 | 115 (17) | 78 of 1,690 |
| DS1017-T2-FA-H11 | 71 (64) | 1 / 3 | 1 (2%) | 0 of 0 | 35 | 9 / 0 / 0 | 58 of 112 (32) | 12 | 4 (2 / 2) | 2 | 111 (0) | 91 of 1,374 |
| DS1214-T2-H11 | 71 (62) | 0 / 0 | 0 (0%) | 0 of 0 | 0 | 0 / 0 / 0 | 65 of 105 (33) | 19 | 2 (2 / 0) | 0 | 89 (0) | 35 of 909 |
| DS1214-T2-H11-CACHE | 71 (62) | 2 / 1 | 2 (3%) | 1 of 1 | 33 | 0 / 0 / 0 | 74 of 123 (42) | 24 | 2 (2 / 0) | 1 | 102 (0) | 30 of 1,155 |
| DS1214-T2-H11-W8 | 70 (67) | 4 / 1 | 4 (6%) | 1 of 3 | 9 | 0 / 0 / 0 | 96 of 174 (61) | 29 | 4 (4 / 0) | 0 | 101 (5) | 28 of 1,478 |
| DS1214-T2-H11-CACHE-W8 | 71 (63) | 2 / 2 | 2 (3%) | 2 of 6 | 60 | 0 / 0 / 0 | 94 of 149 (55) | 21 | 2 (2 / 0) | 1 | 88 (11) | 34 of 1,420 |
| DS1214D-T2 (v1.4.1) | 71 (65) | 0 / 0 | 0 (0%) | 0 of 0 | 0 | 0 / **11** / 0 | 82 of 136 (56) | 25 | 2 (1 / 1) | 1 | 80 (0) | 24 of 1,042 |
| GLM-T2-H11 | 71 (59) | 0 / 0 | 0 (0%) | 0 of 0 | 0 | 0 / 0 / 2 | 91 of 128 (62) | 13 | 0 | 0 | 103 (0) | 87 of 994 |
| GLM-T2-H11-W8 | 71 (57) | 1 / 3 | 1 (2%) | 2 of 7 | 53 | 0 / 0 / 1 | 123 of 174 (97) | 16 | 6 (2 / 3) | 5 | 164 (25) | 77 of 1,617 |
| GLM-T2-H11-X2 | 71 (58) | 2 / 5 | 2 (3%) | 2 of 6 | 313 | 0 / 0 / 1 | 120 of 185 (85) | 16 | 2 (1 / 1) | 5 | 161 (11) | 75 of 2,224 |
| HY4-T2-H11 | 71 (55) | 5 / 8 | 5 (9%) | 6 of 10 | 273 | 0 / 0 / 0 | 18 of 37 (8) | 4 | 2 (1 / 1) | 2 | 185 (39) | 10 of 1,831 |
| HY4-T2-H11-W8 | 71 (60) | 4 / 9 | 4 (7%) | 9 of 11 | 279 | 0 / 0 / 0 | 24 of 41 (11) | 6 | 2 (2 / 0) | 0 | 230 (59) | 14 of 2,058 |
| HY4-T2-H11-X2 | 71 (61) | 12 / 8 | 12 (20%) | 5 of 6 | 547 | 0 / 0 / 0 | 22 of 37 (9) | 1 | 5 (3 / 2) | 2 | 220 (22) | 19 of 2,955 |
| Q4ST-T2-H11 | 71 (47) | 5 / 9 | 5 (11%) | 7 of 18 | 244 | 1 / **44** / 0 | 18 of 44 (8) | 3 | 0 | 3 | 213 (93) | 55 of 2,289 |

## 3. (a) Stall detector

**Design.** Keyed on the **result**, normalized (timings, addresses, pids,
macOS's `/private` prefix and the digits in numbered file names removed), not
on the call. Four patterns act; one is reported only:

| Pattern | Rule (shipped default) | Prior art |
|---|---|---|
| `same_result` | the same normalized observation 4 times among the last 6 observing calls (bash, read, grep, list); acknowledgements ("done", "BUILD_OK") and heredoc writes are not observations | OpenHands: the same action with the same observation ×4 (action-keyed) |
| `error_repeat` | the same failure signature 4 times among the last 5 failing calls; a generic line ("AssertionError", rustc's "aborting due to") keeps the line before it | OpenHands: action → error ×3 |
| `file_churn` | 8 members of one numbered script family (`test2.py`, `test3.py`, ...; inputs such as `hard7.txt` excluded) | none upstream |
| `ab_pingpong` | A-B-A-B over 6 calls, results included | OpenHands: ping-pong ×6 |
| `monologue` | 3 replies in a row with no call (reported, not acted on: the act nudge's job) | OpenHands: monologue ×3 |

OpenHands' `StuckDetector` ([docs](https://docs.openhands.dev/sdk/guides/agent-stuck-detector))
and Gemini CLI's `LoopDetectionService` (the same call 5 times in a row,
repeated content chunks, an LLM self-check; secondary sources cited in
`stall.py`) both key on the action. Neither fires on test2..test35 as shipped,
because the command text changes every time; our runner's repeat guard
(`_call_key`, 3 identical calls in a row) does not either. A unit test pins
that.

**Tuning.** A sweep over the 17 arms (default vs looser):

Cells for GLM, Hy4 and Qwen4 Strata read "early fires in pass units (share); turn-limit fails fired".

| Rule set | DeepSeek (10 arms): early fire in pass units | fails fired | turn-limit fails fired | GLM (3 arms) | Hy4 (3 arms) | Qwen4 Strata |
|---|---|---|---|---|---|---|
| shipped (error 4/5, churn 8) | 19 of 638 (3%) | 9 of 71 | 5 of 18 | 3 of 174 (2%); 4 of 13 | 21 of 176 (12%); 20 of 27 | 5 of 47 (11%); 7 of 18 |
| error 3/5 | 37 (6%) | 16 | 9 | 6 (3%); 8 | 30 (17%); 23 | 11 (23%); 12 |
| `same_result` alone | 1 (0%) | 1 | 1 | 0; 1 | 9 (5%); 8 | 2 (4%); 2 |
| `error_repeat` alone | 13 (2%) | 6 | 4 | 3 (2%); 4 | 12 (7%); 18 | 3 (6%); 3 |

**True and false positives, read by hand.** Of 14 randomly drawn fires, 11
describe a real repetition: the same `ZeroDivisionError` four times while the
fix missed (HY4-T2-H11 `163_bigint_divmod_a`), bash timeouts four in a row
(HY4-T2-H11-W8 `168_linearizability_kv_e`, turn limit), the same debug output
after edits (`163_bigint_divmod_f`, `192_pike_regex`), an A-B oscillation
between two results (HY4-T2-H11-X2 `173_taskgroup_cancel`), and two
renamed-file loops of exactly the test2..test35 kind: `/tmp/t4.py`..`t8.py` in
DS-T2-FA-H11 `183_heston_little_trap` (failed), and `dbg7.cpp`.. plus
`karat_asan5`..`9` on Qwen4 Strata (`122_gemm_blocked_c`,
`158_karatsuba_bytes_c`, both turn-limit fails; the second is an ASan-on-macOS
loop). Two of the three spurious ones counted numbered test inputs as scratch
scripts (inputs are now excluded); the third counted timeouts of different
commands as one failure. Generic one-word errors ("AssertionError") are now
kept with their context line. The "early fires
in passing units" are mostly real repetitions the model escaped on its own, so
the proxy over-counts harm; whether the message helps or distracts there is
not measurable offline.

**Plausible conversions.** Units that ended on the turn limit with a fire and
many replies left after it: Hy4 20 of 27 such fails across its three arms
(273 to 547 replies after the first fire per arm), Qwen4 Strata 7 of 18 (244
replies). The audit's evidence that a message can break a loop: both long
Qwen4 loops in Q4-T2-X2 broke on the turn the "3 turns left" notice appeared.
The ledger's counter-evidence: Qwen4 does not convert extra turns (Q4-T2-X2
54 = Q4-T2-H11 54). On DeepSeek the detector is nearly silent (fails end on
the wall, not in loops), so it is a tier-2/3 lever.

## 4. (b) Text, cut and withheld tool calls

- **DSML text, cut at the cap (DeepSeek-V4.1-Flash-1017 on TensorFold):** 9,
  9, 11, 16 and 9 replies in its five arms, every one a `write_file` or `bash`
  envelope (39 and 15) that `finish_reason: length` cut. This is the ledger's "9 calls in 8
  units on DS-T2-H11" exactly. Each got the generic cap message; with
  `textcall.classify` each gets the cut-call message naming its tool. No
  complete DSML call arrived as text in these arms (omp's heal-to-call path
  would not have fired).
- **Withheld by the server (patch 0086, Strata).** There is no trace of the
  call, so it is inferred: an empty reply that ended on `length` whose
  reasoning **ended on its own** (sentence punctuation or a line break, not
  mid-word) **and** ends on an intent to act ("Let me write the file now.").
  Scored on the four 1214 rows at 67f7fe4/209f390, whose server still returned
  cut calls: hiding those calls the way 0086 does, the rule finds **40 of 45**
  (89%), and flags **5 of 551** genuine think-only replies (0.9%); on every
  non-withholding arm, 20 of 2,142 (0.9%). On the v1.4.1 row it flags **11**
  replies in 8 units (5 passed, 3 failed), against 8 cut calls the same
  recipe family returned at 67f7fe4 for T2 with caching on; in 7 of the 11 the
  next reply re-sent a large `write_file` or ran out the cap again, the case
  the cut-call message exists for. On Strata the server closes thinking at
  6,144 tokens and keeps 2,048 for the answer, so every empty capped reply is
  a cut answer: 44, the ledger's "44 empty" exactly, in 12 units (9 failed);
  in 25 of the 44 the next reply ran out the cap again with no call.
- **Unknown tool names:** GLM-5.3-Flash wrote 4 complete calls as text in
  GLM's own markup, all to a tool named `edit` (ours is `edit_file`). They are
  not run (the tool set is checked); today's prose nudge stands.

This is a correctness fix of harness11's kind, not a score lever: it makes
the cut-call message engine-independent, so the parity tables mean the same
thing on TensorFold 1017, Mia v1.4.x and Strata.

## 5. (c) Draft reuse

Across the 17 arms, 1,420 of 2,318 empty capped replies (61%) hold a draft
(DeepSeek-V4.1-Flash-1214 T2 caching on: 74 of 123; the looseness report
counted 78). The runner already hands back the last 6,000 characters, and
**505 of the 1,420 drafts start inside that tail**, so the extra a saved draft
offers is the other 915 (64%), mostly long fenced files that the tail cuts in half.
The next write to a destination reused at least half of a draft's lines 309
times. Hand reading of 12 drafts: complete fenced files in the destination
language, and some pseudocode blocks that the language check lets through
when the fence has no tag (a known false-positive class).

**Plausible conversions.** Units that failed on the wall and later wrote the
same draft they had already produced: DS-T2-H11 five units (`168_*` a, b, d,
e and `173_taskgroup_cancel`, 7,768 s between the capped reply and that write,
summed), DS1214D-T2 six units (2,138 s), DS1214-T2-H11-CACHE three (1,374 s).
And `168_linearizability_kv_c`, which in four DeepSeek rows held a draft and
never wrote its destination at all. The ledger's caveat applies: the 168
family failed on speed when it did get working time, so the saved wall may
convert to a model fail, not a pass. Since DS-T2-FA-H11's forced act already
turned 33 of 33 stalls into a call, draft reuse adds information, not an act.

## 6. (d) Overwrite guard

A pass mark needs a check-like command (diff, assert, a test runner, an
expected file), exit 0, a success word on a short line and no failure word.
Destination files carried a pass mark in 33 to 54 units per arm. Warnings are
rare: 0 to 11 per arm, 54 in all, mostly in passing units (the rewrite
improved the file). Failed units where the warned file never passed again:
`168_linearizability_kv_e` (DS-T2-H11-X2), `168_linearizability_kv_b`
(DS-T2-FA-H11), `192_pike_regex` and `195_riscv_insn_budget` (GLM-T2-H11-W8).
"End regressions" (the final file never passed, an earlier version did) are
concentrated in the 168 family, whose own checks are the sample, which the
speed-failing versions also pass. No conversion can be claimed without a
validator replay. The behaviour this guard targets was found on Qwen4 GGUF
(five units in Q4-T2-H11), which is not in this data.

## 7. (e) The turn-economy hint

**What the runner does (read from `agents/runner.py`, harness11).** One
iteration of `for iteration in range(1, max_iter + 1)` is one model reply;
every call of that reply runs inside it (`for tc in message.tool_calls`), and
`budget_line` says "N tool turns (model replies)". So several calls in one
reply cost one turn, and nothing tells the model so. A unit test pins this
(three calls in reply 1, `task_done` in reply 2, `max_iter=2`, run completes).
The request does not send `parallel_tool_calls`; the engines return several
calls anyway, in 0.6% (Hy4 on vLLM) to 6.7% (Qwen3.8 on llama.cpp) of replies.

**Surface.** Adjacent single-call replies one reply could have held (a small
write or edit that succeeded, then a bash run; two reads): 80 to 230 per arm,
about 6 to 11% of replies. In turn-limit fails: about 5 per unit on Qwen4
Strata (93 in 18), about 4 to 5 on Hy4. The cap is per reply, so batching a
large write with its test raises the cut-call risk on Qwen4, whose cap binds
on writes: the hint says to batch small steps only.

**Can it ship without an era change? Yes, through the packs channel, with a
small non-era code change.** It cannot go in `system-prompt*.md`, `budget_line`
or anywhere in `agents/runner.py` (era files). `run_eval.packs_flag` already
appends the frozen algorithmic pack to every unit's `--context-file` when
`OPENBEAST_ALGO_PACK=1`, and `packs_flag` is not in `cache.HARNESS_FUNCTIONS`.
A hint pack needs the same few lines there (a switch and a pinned file): the
`pack1-<sha8>` cache component moves, the harness fingerprint does not. A
test checks this on a patched copy of `run_eval.py` (a statement added to
`packs_flag` leaves the fingerprint unchanged; the same statement in
`run_agent` changes it). The switch is not added in this spike (additive only):
it is a `run_eval.py` change for Max to approve, and the hint would reach the
model as "Background context", weaker than a system-prompt line.

## 8. Which helpers merit a next-era ablation arm

| Helper | Verdict | Arm (next era) | Expected effect, and why |
|---|---|---|---|
| (b) text/cut/withheld calls | **Yes, as a correctness fix** (like harness11's cut-call rule) | a parity row, not an arm: DeepSeek-V4.1-Flash-1214 on v1.4.2 at T2 and Qwen4 Strata T2, reading cut-call messages sent vs inferred | removes an engine-dependent difference in what the model is told (9 to 16 replies an arm on 1017, about 11 on v1.4.1, 44 on Strata); score inside the spread |
| (a) stall detector | **Yes, on tier 2/3** | `T2_stall` on Qwen4 Mix-33G GGUF (control `Q4_T2`) and Hy4 T2, about 4 h on the 5090 and 6 h on the Sparks; first replay Q4-T2-H11 and Q4-T2-X2 transcripts on the rig (read-only) to confirm it fires on `183_heston_little_trap` | fewer turns spent in loops (Hy4: 270 to 550 replies after a fire in failed units per arm); passes 0 to +2, because the ledger says Qwen4 does not convert turns; judge on loops broken and prompt tokens |
| (c) draft reuse | **Not alone**; fold into the forced-act arm | `T2_fa_draft` on DeepSeek-V4.1-Flash-1214 at `T2_w8` only after `T2_fa`'s seed repeat holds | wall saved on wall-bound units; watch confident wrong writes |
| (d) overwrite guard | **No arm yet** | replay on Q4-T2-H11 first; if it fires in the five audited units, fold into candidate arm 3 (turn N of M + "the file as it stands is graded") | small; 0 to 11 warnings an arm here |
| (e) turn-economy hint | **No standalone arm** | if run: `Q4_T2_batch` (hint pack) vs `Q4_T2`, read turns per unit and calls per reply | fewer turns per unit, passes inside the spread; it passes if it costs nothing |

## 9. Risks and limits

- One seed per row and no validator replay: every "conversion" above is a
  reading. The spread rule (about 4 units) applies to any arm.
- The withheld-call rule is a text heuristic tuned on DeepSeek's phrasing
  ("Let me write ..."); a model that ends its reasoning differently will be
  missed. Strata needs no heuristic (answer room). Re-score it on the first
  v1.4.2 row, where the engine's own `complete_tool_calls` block (Mia report,
  "0086 and harness11") may offer a direct signal.
- The stall messages are untested on a model. A wrong "stop doing X" can cost
  a unit that was converging; the early-fire rate in passing units (3% on
  DeepSeek, 11 to 12% on Hy4 and Qwen4 Strata) is the exposure.
- Transcripts keep 2,000 characters of each result, so the replay sees less
  than the live runner would (exit codes of long outputs are unknown and
  counted as not passed).
