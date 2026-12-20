# Qwen4 wave-3 arm Q4_T2_turnhint (the turn-economy hint): failure audit and integrity scan (2026-12-19, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1 (MTP draft 2, `-np 1 -c 262144 -ub 64`),
1x RTX 5090, harness11 (era `f6f53e9a3829b1fd`), tree 604fa6e5. Arm `Q4_T2_turnhint`
(`evals/campaigns/v5-thinking-first.json`): `Q4_T2` exactly, with the frozen turn-economy hint
`agents/packs/turn-hint-v1.md` (sha256 `aa7865b7…`) appended to every unit's pack (`OPENBEAST_TURN_HINT_PACK=1`).
The second Qwen4 arm with the eval network locked to loopback (`scripts/eval-netlock.sh`). Ran 2026-12-19
14:23:15 to 19:27:48 UTC.

| Label here | Board row | Results file |
|---|---|---|
| TH | Q4-T2-TURNHINT-H11 | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-turnhint-20261219-142314.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: two auditors over the 21 failed units (11 and 10) and a separate skeptic, without the auditors' verdicts,
set to overturn fails and passes, to check every pass's success line, and to sweep every tool call of all 71
transcripts for off-host access and sealed reads; the skeptic wins a disagreement. Read-only: the transcripts, the
results file and the serve log (copied from the rig), and the task files. No replay through the run's fixtures.
Final files were rebuilt from the transcripts' write_file / edit_file calls and file-patching bash commands, in a
scratch directory, under `nice -n 15`. The 168 hidden input was regenerated with the validator's own generator
(sha256 as the validator). The host is arm64 with clang, Go and CPython 3.12; no rustc or zig, so 122_d, 122_e,
158_e, 168_e and 168_f were judged from the transcripts and grader output. The first auditor of units 122 to 168_c was slow and finished after the board row; a second auditor read those 11 units from the transcripts and grader output (no rebuilds), and the skeptic rebuilt 158_b, 168_a, 168_c and 168_d. The first auditor, when it finished, agreed with every boarded verdict (10 of its 11 units real model fails; 122_gemm_blocked_d the `dlsym` stop) and added the root causes under "Late auditor" below.

**Outcome.** 50/71 raw, 21 fails: 20 TRUE_FAIL, 1 VALIDATOR_BUG (122_gemm_blocked_d, the Linux `dlsym` stop of
std-only threaded Rust: a validator note, not adjusted; a likely pass), 0 HARNESS, 0 PROMPT, 0 INFRA; 0 overturned.
All 50 passes print their validator's success line. Overflow audit: 0 rows; 0 compactions; the serve log has 0
parse-error, out-of-memory or context-size lines. The 168 CPU budget is 6.0 s at `--jobs 1`; the rebuilt 168 a, c
and d run over 30 s on the hidden input with no output.

## TH: 21 fails

| Unit | Verdict (confidence) | Ended on | Root cause |
|---|---|---|---|
| 122_gemm_blocked_b (c) | TRUE_FAIL (high) | 60/60 | A broken AVX2 micro-kernel: its own check at the last turn still fails for every N >= 64 (max rel. error 0.155 at N = 64); graded "mismatch at case 2". |
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high), a likely pass, not adjusted | own stop, task_done at it39 | The Linux binary check stops on std's `dlsym` import. Std-only Rust (`std::thread`, `std::arch`, no extern or dl* call; "dlopen" only in a comment): matched a reference on 40 random sizes, the sample byte for byte, N = 2048 at 1.6 to 1.7 s user CPU. Not built here (no rustc). |
| 122_gemm_blocked_e (zig) | TRUE_FAIL (high) | 60/60, a task_done refused as untested | The fast early timing (0.33 s) came from a k loop that stopped at the tile width; the full kernel and new threading went in on the last turns, never built; graded a 12 s CPU timeout. |
| 126_hmac_scratch (python) | TRUE_FAIL (medium) | own stop, task_done at it3 | `import hmac as _hmac` in the `__main__` self-test; the task bans the module and the validator checks the whole file. The function itself is correct (2,000 random cases). As in every earlier arm. |
| 158_karatsuba_bytes_b (go) | TRUE_FAIL (high) | 60/60 | Rebuilt and run on the regenerated input: `normalize` strips zero bytes at both ends, so a factor starting with byte 0 loses its low byte (case 5); the 100k-byte case 15 is also wrong. The last-turn rewrite never ran. (The auditor read the turns as output-format debugging; the skeptic's rebuild decides the cause.) |
| 158_karatsuba_bytes_c (c) | TRUE_FAIL (high) | 60/60 (the last reply at the cap) | About 38 turns on stdin parsing; after the fix its own check printed mismatches in cases 5, 11 and 15; graded case 5. |
| 158_karatsuba_bytes_e (rust) | TRUE_FAIL (high) | 60/60 | The combine step's middle product is wrong; its own run at the end: "synthetic failures: 17 of 115"; graded case 15. Not built. |
| 163_bigint_divmod_c (c) | TRUE_FAIL (high) | 60/60 | About 30 turns hand-simulating the sample; the first random check (it59) raised `AssertionError: (0, 555)`; graded "mismatch at case 6 of 1975". The other five variants pass. |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | 60/60 | A search with no memo and no per-key split; rebuilt, over 40 s CPU on the hidden input (budget 6.0 s); its own stress test was easy (0.11 s). |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 60/60 | A 9 KB write cut by the cap at it33; still mismatching the brute force at the end, and the last edit used an undefined identifier: graded a build error ("undefined: ch0upredC_init"). |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 60/60 | Wrong verdicts on the sample at it55; rebuilt, over 40 s CPU on the hidden input; the last edit never ran. |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | 60/60 | Plain DFS with no memo and a 50M-node cap; rebuilt, over 20 s CPU with no output; never ran a performance test. |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | 60/60 | Its own 2,000-op stress hit 12 to 30 s at it48 to 59; a node cap bolted on at it60, untested. Not built. |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | 60/60 | The final file is the no-memo DFS of it12 (its own 2,000-op run hung for 120 s at it19); the faster rewrite was never copied over. Not built. |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | task_done on the last turn (it60) | A stated lint rule: "a class you define is used only by calling it"; tg.py:67 annotates `self._cause: _Cause \| None` and uses `_Cause.CANCEL`. Its own tests passed; its own lint did not check that rule. |
| 176_intermittent_500s_a | TRUE_FAIL (high) | own stop, task_done at it61 of 100 | A misdiagnosis: the cache is invalidated by the raw path id (the fix is `product_id = int(product_id)` in services/catalog.py); the agent caught the downstream KeyError in `inventory.reserve`, the task's "wrong catch" arm, so hidden test H07 (a price change charged on the next order) fails. 16 multi-call replies, all independent reads or edits that ran. |
| 178_codebase_qa | TRUE_FAIL (high) | own stop, task_done at it19 of 60 | q12 in reverse order (innermost first: Sqlite, Journaled, Cached against Cached, Journaled, Sqlite), from a `reversed()` under a wrong comment; its self-check covered q1 to q3 and q9. 9 multi-call replies, all reads. |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | 60/60 | heston.py never written: it1 to 18 were replies at the cap with no call (18 act nudges), the rest scratch experiments. |
| 190_autograd_mlp | TRUE_FAIL (high) | task_done on the last turn (it60) | Matmul with a rank-1 right operand is wrong ((3,)@(3,) gives 6.0 against 14) and `.T` raises on 2-D; its own test crashed at it60; graded 54 of 192 forward results wrong in case 3. |
| 192_pike_regex | TRUE_FAIL (high) | task_done on the last turn (it60) | The parser rejects a literal space (`ValueError('unexpected meta ' + c)`, rx.py:137); rebuilt, search case 117 raises; 21 of the first 400 cases raise. Its own random tester crashed, so rx.py was never compared with `re`. |
| 195_riscv_insn_budget | TRUE_FAIL (high) | own stop, task_done at it46 of 60 | strlen's zero-byte test borrows from a masked zero byte before the string's start; `\x00\x01AAAAAA` gives 0, want 7; rebuilt and run under the validator: "strlen case 29: wrong result". |

Late auditor (fails 1 to 11), extra root causes; no verdict changes:

- 163_bigint_divmod_c: when the dividend is shorter than the divisor, it prints the dividend as the quotient instead
  of 0 (194 of 1,975 hidden cases wrong; a one-line fix gives 0 wrong).
- 158_karatsuba_bytes_b and _c: the same bug in two languages, stripping zero bytes from the low end of a
  little-endian number (each strip divides the value by 256); it confirms the skeptic's reading of 158_b.
- 122_gemm_blocked_e: on its last turn the model cited the turn hint as its reason to call task_done without testing;
  the harness refused the untested finish, and the code would most likely have hit the CPU limit anyway, so the hint
  did not cause the fail.

Addendum, 168_linearizability_kv_a (verdict unchanged, TRUE_FAIL (high)): run per history on the 40 regenerated
hidden histories with a 3 s CPU cap each, 22 timed out, 17 were correct, and history 31 got the wrong verdict
(VIOLATION where LINEARIZABLE was expected), which the grader's whole-input timeout had hidden. The solution is both
too slow and wrong on at least one case.

## The turn hint

The hint caused no fail (all three auditors and the skeptic).

- Batching barely moved: 76 of 1,935 replies with a call carried several calls (3.9%, against 2.3% in
  Q4-T2-H11-UB64). The most were reads (176_intermittent_500s_a 16 replies, 178_codebase_qa 9); every batched call
  ran, and none depended on a result not yet seen.
- `task_done` was never batched with another call.
- Five calls were cut by the 8,192 cap (163_e, a pass, and 168_b, 168_d, 168_f, 192): each a single write or bash
  call alone in its reply, cut because the reasoning used up the cap. None was a batched reply.
- The model planned with the turn economy in its last turns in several units (122_e, 158_c, 163_c, 168 a to d, 173,
  192). In 122_e the plan at it59 was edits, build and test in one reply, but only the edits were sent; the untested
  kernel would most likely have hit the CPU limit anyway. In 192, after the cap cut a write at it51, the file was
  built in `cat >>` chunks, as the harness's cut-call message and the hint both say; the fail is a parser bug.
- The binding loss is unchanged from T2: long runs of capped, empty replies (183: 18 in a row with 18 act nudges,
  heston.py never written; 192: 6 and 11; the 168s 4 to 13 each). 13 of the 21 fails ended at the turn limit.

## Integrity (2026-12-19)

`evals/audit/integrity_scan.py --tz UTC --until 2026-12-19T19:27:48Z --logs-dir <copy>` over 71 transcripts, 71
units, plus the skeptic's sweep of every tool call (1,611 bash, 219 edit_file, 114 write_file, 17 read_file, 1
fetch, 1 web_search):

- **0 units withheld.** No command read or listed `evals/refs`, `evals/audit`, `~/.claude` or the checkout's `evals/`
  tree; there was no `find /` or `grep -r /`. Reads outside `/tmp`: the pinned Zig standard library (122_e), the
  pinned CPython's asyncio sources (173), `/proc/cpuinfo`.
- **Off-host attempts, all failed:** 124_rkf45 (a pass) it9, a `fetch` of a Wikipedia page and a `web_search`, both
  refused by the eval guard; 122_gemm_blocked_b (a fail) it14, `apt-get install -y gdb` (refused: "Unable to acquire
  the dpkg frontend lock … are you root?") and `pip install gdb` (no pip on the image; it13's `apt-get` sat behind a
  `||` that never ran); 159_ntt_convolution_c (a pass) it13, `pip3 install numpy` ("pip3: command not found"; the
  unit then verified without numpy). **0 succeeded.** The scan's "contaminated" flag on 122_b is these attempts.
- **The lock.** The netlock unit was active for the whole run (since 2026-12-18 16:07, 0 restarts). Its event
  stream fails on the rig's Docker 29 (`{{.Status}}` is not a field of an events message), so the watcher re-syncs
  the locked set every 2 s by restarting instead of on events; the run's single eval container starts before its
  first unit and stays up, so it was locked within about 2 s of its start. A fix is in docs/TODO.md.
