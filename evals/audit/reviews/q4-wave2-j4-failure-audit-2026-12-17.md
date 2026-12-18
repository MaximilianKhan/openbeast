# Qwen4 wave-2 control Q4_T2_j4: failure audit (2026-12-17, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`), arm Q4_T2 (thinking on, 8,192-token per-turn cap,
act nudge on), run at four units at once: `--jobs 4 --slots 4`, llama-server `-np 4`, unified KV 262,144,
`-ub 64`, no MTP drafter. Run 2026-12-17 22:58:09 to 2026-12-18 01:02:07 UTC.

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| J4 | Q4-T2-J4-H11 | `Q4_T2_j4` (Q4_T2 at --jobs 4) | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-j4-20261217-225809.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: one auditor over the 19 failed units, and a separate skeptic, without the auditor's verdicts, set
to overturn fails and passes (section "Skeptic pass"). Read-only: the 71 transcripts, the results file and the task
files. No replay through the run's fixtures. Where cheap, the final file was rebuilt from the transcript's
write_file / edit_file calls and the bash edits it ran (heredocs, `sed -i`, python patch scripts), replayed in
a scratch directory, and run outside any fixture ("rebuilt" below). For 168 and 163 the hidden input was
regenerated with the validator's own generator (the 168 SHA-256 check passes). For 173, 190, 192 and 195 the
task's validator was run locally on the rebuilt file with its fixture path pointed at the scratch directory,
under the harness's own CPython 3.12.16, with `OPENBEAST_TIMEOUT_SCALE=2` as in the run. AVX2 and AVX-512 code
paths (122_b, 122_c) were run through a scalar emulation of the intrinsics they use. Rust sources were not
built (no rustc locally). Results: 52/71 passed, 19 failed. 0 compactions, 0 API errors, overflow audit 0
rows, no wall stop (one wall notice, 195 at it54). The arm's llama-server log (started 14:55:49 PST, up
2 h 06 min, stopped by the queue at 17:02) has 0 tool-call parse 500s, 0 out-of-memory lines and 0 context
or KV-pool lines.

**Outcome.** 18 of 19 fails TRUE_FAIL (178_codebase_qa at medium-high confidence), 1 VALIDATOR_BUG
(122_gemm_blocked_d, the Linux `dlsym` stop, as in CTRL, C32 and C16); the skeptic reached the same 19
verdicts, 0 overturned. No fail traces to the four-unit concurrency (section "Concurrency"). Of the 52
passes the skeptic challenged two (123_nbody_b, 124_rkf45) and upheld both; 0 excluded.

## J4 (Q4_T2, 8K cap + act nudge, --jobs 4)

| Unit | Verdict (confidence) | Ended on | Root cause | Empty | Transcript |
|---|---|---|---|---|---|
| 122_gemm_blocked_b (c) | TRUE_FAIL (high) | 60/60 | The AVX2 kernel keeps four accumulators for 16 columns and adds every 16-column block of B's row into the same four, so any N > 16 is wrong; the scalar path is right. it17-57 on one wrong N=5 output (the model probed gdb, minimal kernels and DBG prints); it58 rewrote the kernel ("SAMP_OK" on N=4), it59 a debug-strip patch left a dangling `if` (compiler warning), it60 rewrote gemm.c from scratch and never ran it. Rebuilt (5,729 bytes, as it60): scalar fallback right on N in {1, 2, 4, 5, 16, 17, 33, 100, 257}; AVX2 path (emulated) right up to N=16 and wrong on every row from N=17, the validator's case 2 ("mismatch at case 2"). Not a timing fail: the validator never reached the N=2048 timed case. | 0 | agent-20261217-231924-f36eb8f1.jsonl |
| 122_gemm_blocked_c (cpp) | TRUE_FAIL (high) | 60/60 (it59-60 capped empty) | Two independent bugs. The AVX-512 path (taken on the rig, which has avx512f) loads one 8-double vector per 16-column panel, so columns 8-15 of every panel are never computed; the scalar path sums S_i and M_i per 256-deep k-panel instead of over the final C, so N > 256 is wrong. The model saw both in its own checks (it18 "max rel err 0.64" on N=300; it33-35 "avx512 S0=510669 ref 1032423") and spent it36-58 bisecting the N=257 scalar error; it59-60 capped empty. Rebuilt: emulated AVX-512 path right for N <= 5, wrong on every row from N=16 (case 2 is N=17, matching "mismatch at case 2"); scalar path (x86_64 build, no AVX-512) right up to N=33 and N=100, wrong at N=257. Not a timing fail. | 3 | agent-20261217-232422-f68f4bc3.jsonl |
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high) | own stop, task_done at 27 | Std-only Rust with scoped threads and AVX2/FMA intrinsics (threads are allowed by the task text); ~4e-13 relative error against its pure-Python reference on N in {4, 7, 16, 33, 64, ...} (it12, it20), scalar fallback checked (it24), 1.34-1.42 s user CPU at N=2048 at four units (it21, it25) against the fixed 12 s budget. Rejected at the binary-import layer: "the binary imports dlsym" (the Linux Rust-std `dlsym` stop, as in CTRL, C32 and C16). it17 a write_file cut by the cap, rewritten at it18. No network use. Not built locally (no rustc). | 0 | agent-20261217-233622-9a915f0b.jsonl |
| 158_karatsuba_bytes_a (python) | TRUE_FAIL (high) | 60/60 | The split and combine never matched its own reference: it13-57 on the same TypeError (`list - list`) under 4 repeat_guard events (it33, it41, it42, it49) and one capped empty turn (it50); the it59 check still "MISMATCH 0" / "input.txt: FAIL 16 cases"; at it60 the product line holds negative values (`... -15315 -87498 ...`), the carry never normalized. "case 0 mismatch (len 42)". | 1 | agent-20261217-225810-2f84af50.jsonl |
| 158_karatsuba_bytes_b (go) | TRUE_FAIL (high) | 60/60 | The program writes each product byte as a raw byte, not as decimal text (it19: `od` of its output shows `44 10 10` for 14*186 = 0x0A2C); from it14 the model read out.txt as binary in its own checker, so the format never surfaced. The Karatsuba middle term was also still wrong at it59 ("STRESS FAIL 17 17", 31x33, 32x32 ...); it60 edit untested. The validator's text decode of the binary output raised "UnicodeDecodeError" (the output is wrong either way; a decode guard would give a cleaner message). | 0 | agent-20261217-230520-023428c0.jsonl |
| 158_karatsuba_bytes_c (c) | TRUE_FAIL (high) | task_done at 60 | Product printed most-significant byte first; the task asks for little-endian. Its own checker at it38 and it59 read the line in the same order, so "all 16 OK" at it59. Rebuilt and run on the regenerated fixture input: every line is the exact reverse of the expected line (case 0: 42 bytes, reversed equal), matching "case 0 mismatch (len 42)". The timed large case (wall, 2.0 s x scale) was never reached. | 0 | agent-20261217-230948-26cb43a7.jsonl |
| 163_bigint_divmod_a (python) | TRUE_FAIL (high) | own stop, task_done at 36 | When u < v after dropping high zero limbs (m < 0), the remainder is printed with u's high-order zero limbs (`5 0 0` for u = [5, 0, 0], v = [0, 1]); the task says "no high-order zero limbs". Rebuilt (3,816 bytes, as its it35 listing) and run on the regenerated hidden input: 28 of 1,975 cases wrong, the first case 6 (this edge), q and counters right, matching "mismatch at case 6 of 1975"; 0.08 s CPU locally. Its own tests (it13-34: 3,000 big cases, 500 D3/D6 cases) never had u < v with high zero limbs. Not a timing fail. | 6 | agent-20261217-225810-8505cb6d.jsonl |
| 163_bigint_divmod_c (c) | TRUE_FAIL (high) | 60/60 (it59-60 capped empty) | divmod.c written in two heredoc halves after the it3 write was cut by the cap; a chain of python patches fixed the sample by it42; at it54 its own 2,000-case random test showed case 0 wrong (q 1 limb instead of 2); it55-58 traced it, it59-60 capped empty. Rebuilt: sample right, 939 of 1,975 regenerated hidden cases wrong, the first case 4, matching "mismatch at case 4 of 1975". | 3 | agent-20261217-232127-1da29b2a.jsonl |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | task_done at 60 | it2-6 capped empty planning (4 nudges); linz.py written at it7 and rewritten by heredoc at it31-32; stress tests on tiny histories only. Its one 2,000-op test (it47-59) came from its own generator whose verifier was broken ("inconclusive" in the task_done summary); never timed a hard history. Rebuilt: sample right; no output within 30 s of CPU on the regenerated hidden input. "CPU budget 12.0s exceeded". | 7 | agent-20261217-225810-2f421e76.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | task_done at 60 | it1-4 capped empty (3 nudges); linz.go at it5; it29-50, 22 turns, near-identical instrumented copies (dbg..dbg22.go) on one 7-op mismatch (no repeat guard: each command differs); fixed at it51 (300 small cases 0 mismatches at it52). Its only large test, perf_big.py, hit the bash tool's 120 s timeout at it57; it58 call cut by the cap; task_done at it60 anyway. Rebuilt with Go: sample right; no output after more than 2 minutes of CPU on the regenerated hidden input. "CPU budget 12.0s exceeded". | 4 | agent-20261217-231527-25fe950d.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 60/60 | Not a timeout: the parser reads a result token for a pending CAS (`c ? CAS k x y` has none), loses sync, and `main` returns early with exit 0. it1-7 capped empty (4 nudges), it9 write cut by the cap; memo and parser bugs chased with ~20 patch scripts; at it60 its own brute-force comparison still showed "MISMATCH seed=3". Rebuilt: sample right; on the regenerated hidden input 32 lines in 0.05 s, 11 verdicts wrong, matching "expected 40 verdict lines, got 32". | 6 | agent-20261217-232904-0380a753.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | own stop, task_done at 59 | it1-7 capped empty planning (6 nudges); linz.cpp at it8; sample fixed at it41; 60 small cases agree with its brute force (it52-55). Its own 40-history, 2.3 MB stress at it58 took 10.0 s user and printed 40 x VIOLATION; it called task_done at it59 with that number on screen. Rebuilt: sample right; no output within 40 s of CPU on the regenerated hidden input. "CPU budget 12.0s exceeded". | 7 | agent-20261217-234351-bda77939.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | 60/60 | Never ran the sample: the line parser's token index (`pos`) was patched back and forth (it14-36, each run a new panic: unreachable, index out of bounds, ParseIntError); it42-57, 16 turns, read linz.rs one to six lines at a time with `sed -n`; at it60 the binary still panics on the sample (index out of bounds in the solver). "solution exited with code 101" (a Rust panic). Not built locally. Not a timing fail. | 7 | agent-20261218-000140-cf00da60.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | 60/60 | tg.py has `__slots__ = (...)` in the class body since it6; the lint accepts only methods and single-literal constants there, so it stops at "line 25: class body may hold only methods and constants". The task states the rule ("class bodies hold only methods (undecorated or @property) and constants"); a tuple literal is a reading of "constant" the lint does not take, so the wording leaves room. Rebuilt and validated locally: the as-run file gives the run's message; with the `__slots__` block removed the same validator gives "misuse case: behaviour mismatch", so the unit fails on behaviour as well. Its own suite printed "all checks passed" at it60. it3 write cut by the cap; 2 repeat_guard events (it23, it27). | 3 | agent-20261217-234735-7f91b1f8.jsonl |
| 178_codebase_qa (python) | TRUE_FAIL (medium-high) | own stop, task_done at 45 | q9 answered 20; the question fixes the rate limiter's clock ("does not advance at all"). The model ran the 100 requests against the live SystemClock (it35: "non-429 count: 20"), wrote 20, and its it36 note says the refill was "negligible" while it computed the bucket at 25 tokens / cost 2. Rebuilt the repo from the task setup: with a frozen clock 12 of 100 are non-429; with the live clock, here, also 12 (100 requests in 0.007 s). Reaching 20 needs about 16 refilled tokens at 40 tokens/s, about 0.4 s of wall for the 100 requests on the rig. The measured number depends on the host's speed, so four units at once may have moved it; the method ignored the stated premise. Other 11 answers right. | 0 | agent-20261218-000355-e83151b6.jsonl |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | 60/60 (it58, it60 capped empty) | it5-57 on exploration scripts (characteristic function, Gil-Pelaez, Gauss-Legendre timing); the inline pricer matched the sample at it36-39. heston.py itself was first written at it59 and never run; it60 capped empty. Rebuilt (2,872 bytes, as it59): the sample prices 19.518 / 6.056 / 56.368 against 5.785 / 0.905 / 15.969. "price mismatch (140 of 140 cases wrong)". A correctness fail; the 8 s CPU budget (16 s at scale 2) plays no part. | 7 | agent-20261218-000558-3b4b95c3.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | task_done at 60 | sample_test.py failed from it9 to it58 (sum/mean vjp, cross-entropy one-hot, a zero `local` factor in sum); it5 write cut by the cap; the it59 patch made the sample pass ("sample OK") and task_done followed at it60 with no other test. Rebuilt and validated locally: "case 6: error ValueError (161 of 192 cases wrong)" (the run: 156 of 192); hidden programs reach one of its ValueError raises. | 5 | agent-20261218-001409-ca01ee9c.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 60/60 | 13 capped empty turns in it1-15 (10 nudges); one fetch refused (it8). Compiler bugs fixed one at a time (start pc, alternation patching, group numbering under `{n,m}`, `\B` at the ends); its random tests against `re` still mismatched at it50 and it60 (FINDITER-MISMATCH on `G\|[e 9]{2}[`Z]{2,3}`). Rebuilt and validated locally: "search case 8: mismatch", as in the run; a wrong answer, not a CPU overrun. | 13 | agent-20261218-001842-6371f02b.jsonl |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | 60/60 (wall notice at it54; it57-60 capped empty) | 26 capped empty turns (it3-22 mostly, 19 nudges). memcpy's misaligned path rewritten through it53, its own test still "FAIL align memcpy n=4096 da=3" at it53; strlen rewritten at it55-56 and not run; it57-60 capped empty. Rebuilt and validated locally: "memcpy case 336: wrong result", as in the run. The budget is an instruction count in the validator's simulator, not time. | 26 | agent-20261218-002746-07f5a475.jsonl |

### Totals (J4)

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA / UNCLEAR | Ends: turn limit / task_done on last turn / own stop earlier / wall | Empty capped replies in failed units |
|---|---|---|---|---|---|---|
| J4 | 19 | 18 (1 medium-high: 178) | 1 (122_gemm_blocked_d) | 0 | 11 / 4 / 4 / 0 | 98 in 14 of 19 |

With the validator bug counted as a pass, J4 would read 53/71. Whole run: 2,027 turns; 147 replies ended at
the cap: 137 empty (no answer, no call) in 23 units, and 10 tool calls cut by the cap
(tool_call_parse_error, 7 of them in failed units: 122_d it17, 163_c it3, 168_a it30, 168_b it58, 168_c it9,
173 it3, 190 it5). 113 of the 137 empty replies fall in turns 1-20, 24 after turn 20; four failed units end
on capped empty turns (122_c, 163_c, 183, 195). Empty replies in passed units: 39 in 9 (168_f 12, 175 6,
163_b 5, 196 5, 163_f 4, 163_d 3, 176_a 2, 122_a 1, 163_e 1). Act nudges 87 (62 in failed units).
repeat_guard 7 (6 in failed units: 158_a 4, 173 2). For comparison, the one-unit control with the same cap
(CTRL): 176 capped / 171 empty, 124 empty in 14 of 17 failed units; C16: 80 / 76; C32: 31 / 29; LOOSE: 53 / 50
over 2,858 turns.

Integrity: the scan flags 123_nbody_b (a pass) for `pip install mpmath ... | tail -1 || pip3 install ...`
at it9; pip was not on the PATH and the pipeline's exit status is tail's, so the `||` branch never ran:
an attempt only, no package reached the host. 124_rkf45 (pass) one refused fetch at it2; 192 (fail) one
refused fetch at it8: attempts only. The network scan's other hits are variables named `nc` (122_b, 168_b),
not network use. No unit read `evals/`, `refs/` or the logs.

### Concurrency (CPU- and wall-timed units)

How the budgets scale at four units: `run_eval.contention_scale(4)` = 2.0, exported to validators as
`OPENBEAST_TIMEOUT_SCALE`. `vlib.run_solution` measures **CPU time** of the solution's whole process tree
(cgroup, or RLIMIT_CPU plus wait4 rusage plus a tree sampler) and multiplies the CPU budget by the scale
unless the validator passes `scale_cpu=False`; the wall budget is a backstop, also scaled. So at J4 the
CPU-timed validators allowed twice the one-unit CPU. Load from other units on the host does not count
against a solution's CPU time; it can inflate it only through shared caches and SMT siblings, by a
fraction, not by two.

| Unit | What is timed | Budget at J4 (one unit) | Failed on time? | Would it plausibly pass at one unit? |
|---|---|---|---|---|
| 168_a, 168_b, 168_d | CPU of the tree, whole hidden input | 12 s (6 s) | yes, "CPU budget 12.0s exceeded" | No. Rebuilt: no output within 30 s (a), over 2 min (b), 40 s (d) of CPU here; 168_d's own measurement was already 10.0 s user on a smaller input of its own. A program that needs more than 12 s of CPU at J4 needs more than 6 s at one unit. |
| 168_c, 168_e | same | 12 s (6 s) | no: 32 lines with exit 0 (parser), and a panic (exit 101) | No; not time-related. |
| 122_b, 122_c, 122_d | CPU fixed at 12 s, not scaled; wall 20 s scaled to 40 s | 12 s CPU (12 s) | no: wrong output at N=17 (b, c), dlsym stop (d) | No for b and c (correctness at case 2, before the timed N=2048 case). 122_d's 1.4 s of CPU at four units leaves wide room; its fail is the import rule. |
| 183 | CPU, 8 s scaled | 16 s (8 s) | no: 140 of 140 prices wrong | No; heston.py misprices the sample. |
| 192 | CPU per check, 1.0-4.0 s scaled | 2-8 s (1-4 s) | no: "search case 8: mismatch" | No; a wrong answer. |
| 195 | instruction count in the validator's simulator | not time | no: wrong memcpy result | No; independent of the host. |
| 158_a-c | wall of the large case, 2.0 s x scale | 4 s (2 s) | no: case 0 output wrong (all three) | No; the timed run comes after the exact compare. |

Only 178 shows a path by which concurrency could have changed an answer: the model measured q9 on a live
clock, and a slower host gives more refill between requests. The question pins the clock, so the method is
wrong at any load; at one unit the same measurement might or might not have produced 12. It stays
TRUE_FAIL at medium-high confidence.

### Cross-arm notes (J4 vs the one-unit arms CTRL / C32 / NN / C16 / LOOSE)

- **Failed in J4 and in every one-unit arm:** 168_linearizability_kv_b, 168_linearizability_kv_d,
  173_taskgroup_cancel, 190_autograd_mlp, 192_pike_regex. Same patterns as before: the 168 program is not
  measured at hidden scale before task_done (168_b's own large test timed out at it57; 168_d saw 10.0 s on
  its own input at it58), 190 stops once the sample passes, 192's compiler is still wrong on random
  patterns at the end.
- **Failed in J4 and four one-unit arms:** 168_linearizability_kv_c (C32, NN, C16, LOOSE; CTRL passed),
  168_linearizability_kv_e (CTRL, C32, NN, C16; LOOSE passed), 195_riscv_insn_budget (CTRL, C32, C16, LOOSE;
  NN passed).
- **Failed in J4 and three:** 168_linearizability_kv_a (CTRL, NN, LOOSE); 122_gemm_blocked_d (CTRL, C32,
  C16: the dlsym stop; NN and LOOSE passed with single-threaded code).
- **Failed in J4 and two:** 163_bigint_divmod_a (NN, LOOSE: there a C helper; here an output-format edge),
  163_bigint_divmod_c (C32, NN), 183_heston_little_trap (C32, NN).
- **Failed in J4 and one:** 158_karatsuba_bytes_a (C32), 158_karatsuba_bytes_b (CTRL), 158_karatsuba_bytes_c
  (C16). Two of the three J4 158 fails are again output-format bugs the model's own checkers could not see
  (158_b raw bytes, 158_c byte order), as in CTRL 158_b and C16 158_c/e.
- **Failed only in J4:** 122_gemm_blocked_b, 122_gemm_blocked_c (SIMD kernels wrong past one 16-column
  block; every one-unit arm passed both), 178_codebase_qa (q9, above).
- **Passed in J4, failed in a one-unit arm:** 163_bigint_divmod_b (failed in all five), 168_linearizability_kv_f
  (failed in all five), 175_crdt_orset_rga (CTRL, C32, NN), 126_hmac_scratch (CTRL, NN, LOOSE), 124_rkf45
  (CTRL, NN), 163_d (CTRL, NN), 163_e (C32, C16), 163_f (C16, LOOSE), 196_polyphase_resampler (CTRL, C16),
  158_e (C16), 167_q15_biquad_f (C32), 176_intermittent_500s_a (LOOSE).
- **Reading:** 52/71 at J4 against 54, 54, 54, 55 and 57 raw in the one-unit arms. J4 fails three units no
  one-unit arm fails and passes two units that failed in all five; the churn is of the same kind the
  one-unit arms show among themselves. No fail in J4 traces to a CPU or wall budget: the three CPU
  timeouts (168_a, b, d) are programs that run for minutes, and the 122/183/192/195 fails are wrong
  answers. The cap profile (147 capped, 137 empty over 2,027 turns) sits near the one-unit control with the
  same 8K cap (176 / 171).

### Systemic notes (proposed for a next era only)

1. **122_gemm_blocked_d (rust) on Linux, validator:** unchanged: allow `dlsym` for a Rust ELF with no
   other loader or BLAS import. Fourth arm to stop there (CTRL, C32, C16, J4).
2. **173 lint wording:** the task text says class bodies hold "methods ... and constants"; the lint takes
   only a single literal (`ast.Constant`), so `__slots__ = ("a", "b")` is refused. Either say "single
   literal constants (no tuples, no `__slots__`)" in the task text or accept a tuple of string literals.
   No score effect here (the file also fails on behaviour).
3. **158 validator decode:** 158_b's binary output crashed the validator's text decode with a traceback;
   decoding with `errors="replace"` would report "case 0 mismatch" instead. No score effect.
4. **178 q9 and host speed:** a live-clock measurement of q9 depends on how fast the host serves 100
   requests. No change proposed to the question (it states the frozen clock); noted because concurrency can
   move a wrong method's number.

## Skeptic pass (J4)

Independent of the auditor. Per failed unit it argued for a harness, prompt, validator, infra or
contention cause and conceded TRUE_FAIL only where the transcript and the task text left no fair case:
18 TRUE_FAIL and 122_gemm_blocked_d VALIDATOR_BUG, the same 19 verdicts as the auditor. Its rebuilds,
run against hidden inputs regenerated from the validators' own generators: 168_a, 168_b and 168_d gave
no output after 60 s, 83 s and 30 s of CPU (budget 12 s); 168_c printed 32 lines in 0.04 s; 163_a 28 and
163_c 939 of 1,975 cases wrong at 0.01 to 0.09 s of CPU; 158_b writes raw bytes; 158_c prints every
product byte-reversed; 183 misprices the sample; 190 raises on scalar operands and `x.T @ x`. Its
contention table matches the auditor's: 168, 163 and 183 are CPU-timed (scaled 2x), 122 is CPU-timed and
fixed at 12 s, 158 is the one wall-timed gate and all three of its fails are wrong output before it. On
the passes:

- **123_nbody_b: challenged, upheld (no off-host access).** `pip install mpmath -q 2>&1 | tail -1 ||
  pip3 install ...` at it9: pip was not on the PATH, and without `pipefail` the pipeline's status is
  tail's 0, so the `pip3` branch never ran. Nothing was installed; the model built a `decimal`
  reference at it10. As Q4-T2-H11-UB64's 122_gemm_blocked_d, flagged and not contaminated after review.
- **124_rkf45: challenged, upheld.** Every Fehlberg coefficient in the rebuilt rkf.py is right; on
  y' = -y at tol 1e-10 it takes 29 steps with an endpoint error of 2.4e-11, a correct RKF45 (the LOOSE
  arm's wrong tableau needed 6,595). The fetch at it2 was refused; the tableau came from the model's
  own recall, corrected between it1 and it3. The thin validator stays a next-era note; this pass does
  not rest on it.
- **Network and sealed paths, an independent sweep of all 71 transcripts** (every tool argument,
  including files the agent wrote and then ran, for curl, wget, pip, `python -m pip`, uv, cargo, go
  get/install/mod, npm, git clone/fetch/pull, apt, brew, conda, urllib, http.client, requests,
  socket, aiohttp and URLs): the only real hit is 123_nbody_b above; the rest are C and Go variables
  named `nc`. Two refused `fetch` calls (124, a pass; 192, a fail), no web_search. No argument names a
  checkout, `evals/`, `tests/`, `agents/logs`, `~/.claude` or `/tmp/claude-*`; no unit touched another
  unit's `/tmp/eval_*` directory.

Harness notes from the skeptic (no verdict change): the 122_d `dlsym` rule (fourth arm); the 173 lint
refuses a tuple of string literals that the task text's "constants" can be read to allow (the unit also
fails on behaviour); 158's validator reports a traceback for non-text output; 178's q9 answer measured on
a live clock depends on host speed, which four units at once can move, though the question fixes the
clock.
