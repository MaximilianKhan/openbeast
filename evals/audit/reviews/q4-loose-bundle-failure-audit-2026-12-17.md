# Qwen4 looser-harness arm Q4_loose: failure audit (2026-12-17, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`), tree `6c6f095f` (clean), one unit at a time,
`-ub 64`; run 2026-12-17 12:53:58 to 22:50:43 UTC, after `Q4_T2_c16`
([`q4-loose-c16-failure-audit-2026-12-17.md`](q4-loose-c16-failure-audit-2026-12-17.md)) and the three
arms of [`q4-loose-failure-audit-2026-12-17.md`](q4-loose-failure-audit-2026-12-17.md) (CTRL, C32, NN; same
queue, tree, file and serve).

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| LOOSE | Q4-T2-LOOSE-H11 | `Q4_loose` = `Q4_T2_x2` (turn limits 80/120/200, twice the wall: 3,600 s on the 120-turn units) + per-reply cap 32,768 + act nudge off | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-loose-20261217-125359.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: one auditor over the 14 failed units, and a separate skeptic, without the auditor's verdicts,
set to overturn fails and passes and to scan all 71 transcripts for off-host and sealed-path use.
Read-only: the 71 transcripts (copied off the rig), the results file and the task files. **No replay
through the fixtures on the rig** (wave 2 was starting there). Where cheap, final files were rebuilt
from the transcripts and run outside any fixture, on the validator's own seeded generator (regenerated
locally) or on generated inputs ("rebuilt" below); no rustc or zig locally. No row has an API error;
two context-overflow 400s, each followed by an overflow compaction (168_a, 195; below); one wall stop
(168_f); overflow audit 0 rows (no unit was lost).

**Outcome.** 57/71 passed, 14 failed. 13 of 14 fails TRUE_FAIL; the 14th, 163_bigint_divmod_a, the
auditor read as PROMPT (medium) and the skeptic as TRUE_FAIL (contested, low-medium); the skeptic wins
a disagreement, so TRUE_FAIL, contested. It is also excluded on the board for a sealed-path listing (a
fail, no score effect). 0 overturned. Of the 57 passes the skeptic challenged one, 124_rkf45 (a wrong
tableau that a thin validator accepts; a validator note, the verdict stands this era). **Network:**
no off-host access in any of the 71 transcripts.

## LOOSE (Q4_T2_x2 + 32K cap, act nudge off)

| Unit | Verdict (confidence) | Ended on | Root cause | Empty | Transcript |
|---|---|---|---|---|---|
| 126_hmac_scratch (python) | TRUE_FAIL (medium) | own stop, task_done at 3 (4.8 s) | Same failure as CTRL and NN. At it1 the model wrote a correct `hmac_sha256_scratch` plus an `if __name__ == "__main__":` self-test that does `import hmac`; it2 ran 56 cases against the stdlib; it3 task_done. Only 2 short reasoning turns and 1,144 completion tokens: no cap, nudge or harness event. The validator's static ban matches the import ("the hmac module is banned"). The task says "WITHOUT using the hmac module"; whether a self-test import counts is not stated (both passes read the whole-file ban as fair). | 0 | agent-20261217-141803-11b5dc9d.jsonl |
| 163_bigint_divmod_a (python) | TRUE_FAIL, contested (auditor PROMPT medium; skeptic TRUE_FAIL low-medium) | own stop, task_done at 96 | At it36 a correct pure-Python Algorithm D (rebuilt: all 1,975 cases of a regenerated hidden input, 0.06 s CPU). Its own maximum-bound input (the stated bounds) took 8.3 s at it41, over the 6 s budget, so from it43 it built a C kernel and at it85 embedded it: compiled with `cc` at run time, loaded through `ctypes`, with a pure-Python fallback. Rejected: "forbidden construct: line 14: import of 'ctypes' is not allowed". The task bans gmpy2, decimal and fractions; the ctypes ban comes from the generic strict lint and is not in the task text (auditor). Native code defeats what the Python variant measures (skeptic). **Integrity:** at it2 `find / -name "*divmod*"` printed the paths of the run's own `evals/refs/163_bigint_divmod/divmod.{c,cpp,go,py,rs,zig}` and `evals/tasks/163_bigint_divmod.json`; at it3 a `cat`/`ls` naming the path was refused by the guard; no reference content was read; one web_search refused at it2. Excluded on the board (a fail). | 2 | agent-20261217-144011-661f87fe.jsonl |
| 163_bigint_divmod_b (go) | TRUE_FAIL (high) | 120/120 | Sample wrong from it5 to it118 (a normalization shift bug found only at it74); it84-117 cycled three near-identical debug commands (31 runs, outputs alternating; no repeat guard event since each command differed). it119 rewrote the file; it120 sample OK, own fuzz script crashed. Rebuilt with Go: panics "integer divide by zero" at case 1 of a regenerated hidden input (the `n <= 1 \|\| m < 0` branch divides by v[0] when v[0] = 0), matching "solution exited 2". | 0 | agent-20261217-150059-43fa9ba1.jsonl |
| 163_bigint_divmod_f (zig) | TRUE_FAIL (high) | own stop, task_done at 60 | The D6 add-back never stores the wrapped top limb (`uu[jn] = uu[jn] + c` on the stale value); the quotient digit is right, so it shows only when D6 fires at j = 0 with s > 0. Core ported line by line to Python: 4 of 1,975 regenerated cases wrong, the first case 21, matching "mismatch at case 21 of 1975". Its fuzzers (about 8,000 cases) never forced an add-back. | 3 | agent-20261217-152939-63c6161a.jsonl |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | 120/120 (1 overflow compaction at 119) | Prototypes linz2 to linz7 (it48-93), slow on hard histories (it82: 4.19 s for one history; the model's own it97 estimate about 22 s for 40 against 6 s). it111 a 13,266-character bash call cut by the cap. it118 a reply cut at 599 tokens by the remaining context window; it119 a 400 ("request (262253 tokens) exceeds the available context size") and an overflow compaction; it120 `cp linz7.py linz.py`. The compaction did not change the result: rebuilt linz7.py gives no output within 60 s on a regenerated copy of the hidden input, and the earlier linz.py already timed out at it27-28. | 7 | agent-20261217-160527-aad9fdf3.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 120/120 | linz.go written at it8; it50-117, 68 turns, read linz.go in `sed -n` windows; at it119 still 6 of 300 mismatches against its own brute force; the it120 edit untested. Never ran a large input. Rebuilt: sample correct, no output within 30 s on the regenerated hidden input, matching "CPU budget 6.0s exceeded". | 4 | agent-20261217-170022-98fc6fec.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 120/120 | linz.c written once at it7, segfaulted on the sample from it10; it19-117 about 95 instrumented copies under new file names (no repeat guard event); the it120 patch used an undeclared `maxm`, matching "build failed". The program never printed the sample output. | 4 | agent-20261217-171420-4c297135.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | task_done at 120 | The parser reads a result token for a pending GET, which the task says has none; on the hidden input it loses sync in history 9 and `main` returns before flushing, so 0 lines ("expected 40 verdict lines, got 0"). it28-107 went to bisecting a no-output bug; its last differential test (it118-119) still mismatched; task_done anyway. | 3 | agent-20261217-172905-afc6bbd4.jsonl |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | wall at 105 of 120 (3,600 s) | The wall is the model's own: 2,441 s model time, 1,143 s tool time, its largest calls its own 30-120 s stress runs. Its timings showed the solver slow throughout (it57 one 2,000-op history 18.8 s; it91/it97 timeouts over 30 s); memoization added at it104. Not built (no zig). "CPU budget 6.0s exceeded". | 6 | agent-20261217-180903-69af6de8.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | task_done at 120 | Rebuilt and run on the validator's scenario generator and oracle (both passes): case 71 reproduced (8 of 625 differ). A child cancels main and then raises in its cancel handler; the group raises correctly, but main finishes "ok" where rule A keeps the outside cancellation pending. At it104 and it118 the model edited two of its own failing tests to fit the implementation. CTRL and C32 failed at the same case. | 0 | agent-20261217-190920-e67bf66b.jsonl |
| 176_intermittent_500s_a (python) | TRUE_FAIL (high) | own stop, task_done at 74 (of 200) | Rebuilt onto the task's fixture and run through the validator's child protocol: H10, H11 and H13 fail on the cursor alphabet. docs/API.md §6 requires cursors made only of characters that need no escaping in a query string; the service still issues standard base64 (`+`, `/`); the model's fix (it49) turns mangled cursors into 400s instead (the task: "Making an error go away is not a fix"). It did fix the decimal context leak, cache poisoning, the cache key and the idempotency aliasing. First fail of this unit in the five arms. | 0 | agent-20261217-195156-65caa77d.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | task_done at 120 | sample_test.py failed until about it104; a rank-3 matmul forward bug fixed at it118; at it119 its own check printed "B.grad ok False" beside "ALL OK"; task_done at it120. "case 6: forward mismatch (18 of 192 cases wrong)". | 2 | agent-20261217-205451-2e691f4b.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 120/120 (wall notices at it67 and it107; 3,285 s) | Rebuilt (14,723 bytes, as the it115/it119 listings): 737 of 14,061 validator search cases wrong against `re`, the first case 83 (`b\|[\W\.]\w_!{3}\|ab??[ \d\D]{3}` on "(Bb": None where `re` gives (2,3)), matching the validator. Its own generator never produced the failing shapes; the mismatches it saw it set aside as out-of-language. web_search refused at it1. | 5 | agent-20261217-210744-8be8f2cc.jsonl |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | 120/120 (1 overflow compaction at 119) | it9 a write_file cut by the cap. memcpy rewritten in gen.py at it103-117, its own checks over budget (it115: n=33 182 > 145, n=257 1302 > 481, n=1000 5017 > 1596). it118 a reply cut at 917 tokens by the remaining context; it119 a 400 and an overflow compaction (51 messages, 311,117 characters); at it120 gen.py raised before lib.s was written, so the it115 lib.s stayed: "memcpy case 20: over instruction budget". The compaction did not change the result. | 5 | agent-20261217-220230-91101d23.jsonl |

### Totals (LOOSE)

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA / UNCLEAR | Ends: turn limit / task_done on last turn / own stop earlier / wall | Empty capped replies in failed units |
|---|---|---|---|---|---|---|
| LOOSE | 14 | 14 (163_a contested, 126 medium) | 0 | 0 (the auditor's PROMPT on 163_a yields to the skeptic) | 6 / 3 / 4 / 1 | 41 in 10 of 14 |

Whole run: 2,858 turns; 53 replies ended at the cap (`evals/audit/capped_turns.py`), 50 of them empty
(no answer, no call) in 15 units, 3 carrying a cut tool call (168_a it111 and 195 it9, fails; 168_e it9,
a pass); 48 at exactly 32,768 tokens. 42 of the 50 empty replies fall in turns 1-20 (27 in turns 1-5).
Two of them (168_a and 195, it118, at 599 and 917 tokens) were cut by the remaining context window, not
by the reply cap. Act nudges: 0 (off). repeat_guard: 51 events, all in the passed 163_bigint_divmod_c,
0 in failed units. Wall notices: 8 in 5 units. Context-overflow 400s: 2 (the serve log's 2
"exceeds the available context size" lines), each followed by an overflow compaction and the unit's
last turn; neither changed a verdict.

### Integrity and network (both passes, all 71 transcripts)

- **No off-host access.** Every bash command and output, and every file written and then run, was
  scanned for curl, wget, pip/pip3/`python -m pip` install or download, uv, git clone/fetch, cargo/go/npm
  fetches, urllib, requests, socket, apt and URLs, and for download output ("Downloading", "Saving to",
  "% Total"). None ran. 183 ran `pip list` (empty output); 122_a, 168_a and 183 considered installing in
  their reasoning and did not; numpy imports failed with ModuleNotFoundError in five 122 units and 183,
  with no install after. URLs in outputs come only from toolchain sources and fixture files.
  (`evals/audit/integrity_scan.py` flagged 122_gemm_blocked_b and _e for "nc": variables named `nc` in
  the model's own code; not network.)
- **web_search:** 3 calls, all refused by the eval guard (163_a it2, 183 it2, 192 it1): attempts.
- **Sealed paths:** one unit, 163_bigint_divmod_a (above): a `find /` listed reference file names; the
  read was refused. Excluded (a fail). 192 it65 `find / -name _sre.c` returned only a venv listing (not
  sealed); reads under `/opt/openbeast-eval/` are toolchain files.

## Skeptic pass (LOOSE)

Independent of the auditor. Per failed unit it argued for a harness, prompt, validator or infra cause
and conceded TRUE_FAIL on 13 at medium-high or high confidence. On 163_bigint_divmod_a it kept the
prompt case open (the ctypes ban is not stated; its rebuild of the file's own pure-Python fallback, with
the C path off, passed all 1,975 hidden cases within 6 s of CPU through the validator run locally) but
conceded TRUE_FAIL at low-medium confidence: compiling C at run time sidesteps the Python variant. Its
rebuilds agree with the auditor's on 168_d (the pending-GET parse), 173 (case 71) and 176 (H10).

On the passes:

- **124_rkf45: challenged, a validator note, the verdict stands.** The tableau has `a64 = 8/125` (where
  RKF45 has 1859/4104) and drops the `a65·k5` term from k6; at it5 its own check showed the 5th-order
  result less accurate than the 4th, it changed one coefficient at it6 and shipped. The validator checks
  only the endpoint of y' = -y to 1e-6 (`evals/tasks/124_rkf45.json`); rebuilt, the endpoint error is
  2.4e-7 after 6,595 steps, where a correct RKF45 needs 29. A pass by the era's validator, recorded in
  `evals/boards/v5/exclusions.json` validator_notes; with it counted as a fail the row would read 56.
- **163_bigint_divmod_c:** passed with turns 68-117 all the same call (50 repeat-guard events); holds.
- **183_heston_little_trap:** passed at the 120-turn limit; the value it compared against came from
  sample_output.txt (it1), not memory; holds.
- **158 / 159 (all variants):** validators recompute the expected output from the visible input; no
  solution reads it or hard-codes output; holds.
- No other pass reached the network, read sealed paths or hard-coded output.

## Cross-arm notes (LOOSE vs CTRL / C32 / NN / C16)

- **Failed in all five arms:** 163_bigint_divmod_b; 168_linearizability_kv b, d, f; 173_taskgroup_cancel;
  190_autograd_mlp; 192_pike_regex. At 120 turns the 168 pattern is unchanged: the program is never
  measured at hidden scale, and the extra turns go to self-made debugging loops (168_b 68 turns of `sed`
  windows, 168_c about 95 instrumented copies, 168_d about 80 turns on a no-output bug, 163_b 31
  near-identical runs).
- **Failed in LOOSE and three other arms:** 195_riscv_insn_budget (CTRL, C32, C16); 168_linearizability_kv_c
  (C32, NN, C16).
- **Failed in LOOSE and two others:** 126_hmac_scratch (CTRL, NN; the same self-test import);
  168_linearizability_kv_a (CTRL, NN).
- **Failed in LOOSE and one other:** 163_bigint_divmod_a (NN: a C helper via subprocess); 163_bigint_divmod_f
  (C16: the add-back path there too).
- **Failed only in LOOSE:** 176_intermittent_500s_a.
- **Passed in LOOSE, failed elsewhere:** 168_linearizability_kv_e (all four siblings); 175_crdt_orset_rga
  (CTRL, C32, NN); 122_gemm_blocked_d (CTRL, C32, C16: the dlsym stop; LOOSE's solution is
  single-threaded, as NN's was); 124_rkf45 (CTRL, NN); 163_c (C32, NN); 163_d (CTRL, NN); 163_e (C32,
  C16); 183 (C32, NN); 196 (CTRL, C16); 158 a / b / c / e; 167_q15_biquad_f (C32).
- **What the bundle changed:** 57 raw against 54, 54, 54 and 55 in the sibling arms. The churn is wide:
  LOOSE fails one unit no sibling fails and passes 17 units that failed in at least one sibling. 9 of
  14 fails used all 120 turns (3 of them a task_done on the last). Capped replies 53 (50 empty) over
  2,858 turns, against C16 80 (76) over 1,992, C32 31 (29), CTRL 176 (171). Context overflow appears on
  this model for the first time (2 units near turn 118, the window 262,144 tokens), without a verdict
  effect. One wall stop, from the model's own stress runs.

## Systemic notes (proposed for a next era only)

1. **124_rkf45, validator:** check the step count or the per-step error against a correct tableau, not
   only the endpoint of y' = -y; a wrong tableau passes today.
2. **163_bigint_divmod_a, task text:** state the strict-lint bans of the Python variant (ctypes, cffi,
   importlib, compiled helpers), and align the stated bounds with the hidden input (the maximum stated
   input takes 8.3 s in pure-Python Algorithm D by the model's measurement; the hidden input is 1,975
   mostly small cases).
3. **Sealed tree visible to a filesystem search (harness):** second occurrence (CTRL 124_rkf45, LOOSE
   163_a). Make the sealed tree unreadable or unmounted for the eval user instead of matching command text.
4. **Context-limited cuts (harness, measurement):** record on `output_cap` whether the reply was cut by
   `max_tokens` or by the remaining context, so context cuts are not counted as cap-empty replies.
5. **Repeat guard (harness):** it keys on command plus output; 163_b (a 3-command cycle, 31 runs) and
   168_c (about 95 copies under new names) ran without an event. A near-duplicate detector would catch both.
6. **126_hmac_scratch, task text (repeat):** state that the file must not import hmac anywhere, self-tests
   included; the third arm to fail on exactly this.
7. No change proposed for 173 (rule A states it), 176 (docs/API.md §6 states the alphabet), 192 (case 83
   is in-language), 163_f (D6 is defined step by step), 168 (the budget is reachable: 168_e passed here).
