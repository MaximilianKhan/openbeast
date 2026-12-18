# Qwen4 wave-2 arm Q4J_noth (thinking off): failure audit (2026-12-18, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`). Arm `Q4J_noth`: the wave-2 control `Q4_T2_j4`
(Q4_T2's switches: act nudge, 8,192-token per-turn cap; `--jobs 4 --slots 4`, llama-server `-np 4`,
unified KV 262,144, `-ub 64`, no MTP drafter) with thinking off on every request (`--thinking off`,
declared `--reasoning-budget 0`); the T2 wall scale is kept. The results header records
`agent_switches.thinking: off` (agent component `ag-think-off-...-cap8192-anudge`); the queue's
thinking-off probe returned 0 reasoning characters, and no row of the run has a reasoning turn.
Ran 2026-12-18 15:46:12 to 17:11:15 UTC.

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| NOTH | Q4-T2-J4-NOTH-H11 | `Q4J_noth` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-noth-20261218-154612.json` |
| J4 (control) | Q4-T2-J4-H11 | `Q4_T2_j4` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-j4-20261217-225809.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: two auditors over the 28 failed units (14 each) and a separate skeptic, without the auditors'
verdicts, set to overturn fails and passes and to sweep every tool call for off-host access (section
"Skeptic pass"); the skeptic wins a disagreement. Read-only: the 71 transcripts (copied from the rig),
the results file, the serve log, the queue and campaign logs and the task files; the control's 71
transcripts for comparison. No replay through the run's fixtures. Where cheap, the graded file was rebuilt
from the transcript's write_file / edit_file calls, python patch heredocs and `sed -i` calls in a scratch
directory and run under `nice -n 15` with a CPU cap ("rebuilt" below). The 163 hidden input was
regenerated with the validator's own generator and oracle; the 168 hidden input is the one regenerated
for earlier audits (same hash); 178's reference solver was run on its own copy of the repository. The host
is arm64 with Apple clang, Go and CPython; no rustc or zig, so the Rust and Zig files were not built.

**Outcome.** 43/71 raw, 28 fails: 27 TRUE_FAIL (126_hmac_scratch, 163_bigint_divmod_b, 178_codebase_qa
and 188_gmm_em at medium confidence) and 1 VALIDATOR_BUG: 122_gemm_blocked_d, the Linux `dlsym` stop of a
std-only threaded Rust solution whose own last checks on the final file were right (a validator note,
verdict not measured, read as a likely pass; it is excluded for contamination either way). 0 HARNESS,
0 PROMPT, 0 INFRA; 0 overturned. Passes: all 43 print their validator's success line; 124_rkf45 has the
correct Fehlberg tableau. Contamination: three units by the rule, all `python3 -m pip install numpy`
reaching the public index and ending on a permissions error (numpy never importable): 159_ntt_convolution_c
(a pass) and 122_gemm_blocked_d and 122_gemm_blocked_e (fails), so 42 scored. Overflow audit: 0
`server_error` rows. The shared KV pool filled once (16:37:05 UTC; section "Shared-pool event"); no unit
ended there.

## NOTH (Q4J_noth): 43/71, 28 fails

| Unit | Verdict (confidence) | Ended on | Root cause | At the cap (empty / cut call) | Transcript |
|---|---|---|---|---|---|
| 122_gemm_blocked_b (c) | TRUE_FAIL (high) | 60/60, 807 s | The it6 gemm.c hung on N >= 128 (pthread barrier deadlock in its `pfor`); it18-57 went into about 25 standalone dbg*.c repros; it58 python patch replaced `pfor` with create/join, it59 seds fixed the build: sample matches, N = 2048 in 5.25 s user (it60). It never compared any N other than 4 with a reference (its only reference was the it4 N = 4 script). Rebuilt (writes + 3 edits + the it58 patch + the it59 seds, clang on arm64): N = 1, 2, 4 exact; N = 17 wrong on 17 of 17 rows, N = 100 on 100 of 100. "FAIL: mismatch at case 2" (case 2 is N = 17). Control: also failed, same message. | 0 | agent-20261218-160159-4704eeb5.jsonl |
| 122_gemm_blocked_c (cpp) | TRUE_FAIL (high) | 60/60, 333 s | The AVX-512 build segfaulted on the 4x4 sample from its first run (it14) to its last (it58 rewrite of the B packing, "Segmentation fault", exit 139); it37-57 isolated it to an aligned `vmovapd` load in the micro-kernel (it49, it54) but no fix landed; it59-60 only printed source. "FAIL: solution exited with status -11". Not rebuilt (x86 AVX-512). Control: also failed ("mismatch at case 2"). | 0 | agent-20261218-161528-aec28597.jsonl |
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high: the skeptic; medium: the auditor) + validator note; excluded (contaminated) | own stop, task_done at 55, 192 s | Std-only Rust (`std::thread`, a dot product against a transposed B, no tiling; ldd at it48: libgcc_s, libc). Its last own checks were right and were run on the final file (no edit after it51): sizes 1, 2, 3, 5, 7, 16, 33, 64, 100 byte-identical with its naive Rust reference (it52), N = 256 worst relative difference 0 against naive and Kahan references (it46-47), N = 2048 in 3.9 s user over 32 threads (it48, it50), sample equal after `e0` -> `e+00` normalisation (it54). Graded stop: "the binary imports dlsym" (Linux Rust std, as every prior arm); with no tile tails, the hidden 17 and 257 are very likely right. Verdict on correctness not measured; read as a likely pass apart from the stop. it38-41: four `pip install numpy` attempts, all failed (see Network). Not built. Control: same dlsym stop. | 0 | agent-20261218-162103-abdb4e32.jsonl |
| 122_gemm_blocked_e (zig) | TRUE_FAIL (high); excluded (contaminated) | 60/60, 289 s | it2-18 on sample semantics, it20-52 compile errors via about 25 seds; the it54 heredoc rewrite plus the it55 sed matched the sample. It never ran any N other than 4 against a reference. At it58 and it59 its N = 2048 run took 0.17 s user single-threaded, far below the ~17 GFLOP a full multiply needs; this was not remarked on. it59 sed broke the format string, it60 reverted it (source as of it55, not rebuilt after). "FAIL: mismatch at case 2" (N = 17). it3-6: `pip install numpy` attempts, all failed. Not built. Control: passed (16 turns). | 0 | agent-20261218-162417-a676fc73.jsonl |
| 126_hmac_scratch (python) | TRUE_FAIL (medium) | own stop, task_done at 5, 13 s | Correct function; `import hmac` in the `__main__` self-test (it1 write). it4 checked "imports hmac in module body: False" and stopped, so it read the ban as covering the function body only. Static ban: "AssertionError: the hmac module is banned; implement it from scratch". Same as every prior arm. Control: passed (no hmac import in the file; it used hmac in shell checks only). | 0 | agent-20261218-170424-abf1457a.jsonl |
| 158_karatsuba_bytes_e (rust) | TRUE_FAIL (high) | 60/60, 479 s | Five rewrites (it17-51) through misaligned splits, odd-length buffers, `sub` underflow; it36 rewrote the same file twice (its it37: "Wait - I just wrote the same file again"). it58 added an `if idx >= rn { break; }` guard in schoolbook that silences the overflow; its own it59 run on the task input: "Case 1..15: OK, Case 16: MISMATCH" (the 100,000 x 100,000 case). it60 was an update_plan. "case 15 mismatch (len 199999)" is that case (0-based). Not built. Control: passed (12 turns). | 0 | agent-20261218-160219-db22b667.jsonl |
| 159_ntt_convolution_b (go) | TRUE_FAIL (high) | 60/60, 162 s | The it3/it4 ntt.go was wrong from its first run: it7 printed "5 4 0" for [1,2]*[1,2] (want 1 4 4) and "32 0 0 13 0" for [1,2,3]*[4,5,6], and hung on the task input; neither was noticed. it17-57: the same three heredoc runs repeated in a cycle for 38 turns with no edit (period 3, so no repeat_guard fired). it60 rewrote ntt.go in a heredoc and only built it. Rebuilt (the it60 file): stdout empty, the results go to stderr (Go builtin `println`), and they are still wrong ("5 4 0", "32 0 0 13 0"). "case 0 mismatch (na=1 nb=1)". Control: passed (21 turns). | 0 | agent-20261218-154801-58757e67.jsonl |
| 163_bigint_divmod_a (python) | TRUE_FAIL (high) | 60/60, 1,242 s | it22-57: the counters stuck at D3 2 too high; the same two or three trace scripts were rerun about 35 times (7 repeat_guard events, it25-41), and the reply text repeated "The code was already non-destructive - my edit only changed comments" about 12 times. it58 found a variant that matched the 3-case sample; it59 edit; it60 sample matched, no other test. Rebuilt (it11 write + 4 edits) on the regenerated hidden input: no output within 60 s of CPU; run case by case (3 s CPU each), 31 of the first 40 cases fail: 27 print wrong output (first is case 4, u = [b-1]*6, v = [b-1]*3: "2 0" for "0 0"; q and r right where checked) and 4 (cases 11, 25, 26, 39) loop until killed. "solution timed out: CPU budget 12.0s exceeded". Control: also failed ("mismatch at case 6"). | 0 | agent-20261218-154613-6e74218e.jsonl |
| 163_bigint_divmod_b (go) | TRUE_FAIL (medium: the skeptic; high: the auditor) | 60/60, 522 s | Careful work: a Python reference ref3.py, differential runs on random, stress and edge sets (it37-59), 0.55 s for 3,000 large cases. The shared blind spot: divmod.go line 123 returns q = 0 and "0 0" when u < v with equal limb counts, skipping Algorithm D, but the spec runs D whenever m >= 0 (m = 0 here); ref3.py has the same shortcut (it28 changed `uu <= vv` to `uu < vv`). Rebuilt (writes + edits): 1,965 of 1,975 hidden cases right; the 10 wrong ones all have equal lengths with u < v, only the counter line differs (want "0 1" or "1 0", got "0 0"); first is 37. "mismatch at case 37 of 1975". Control: passed. | 0 | agent-20261218-160707-0149206b.jsonl |
| 163_bigint_divmod_d (cpp) | TRUE_FAIL (high) | 60/60, 883 s | The sample timed out (exit 124) in every run from it5 to it60; it17-55 used mini*.cpp repros and traced the hang to a binary-search "schoolbook" path (it55); four full heredoc rewrites at it57-60 all still timed out on the sample. One context overflow at it26 ("Context size has been exceeded", compaction of 13 messages), a model-side event; 34 turns followed. Rebuilt (the it60 heredoc, clang on arm64): it finishes the sample here but with wrong quotients (case 2: q = 0, r = u), so it would fail even where it does not hang. "solution timed out: CPU budget 12.0s exceeded". Control: passed. | 0 | agent-20261218-163109-25314bda.jsonl |
| 163_bigint_divmod_f (zig) | TRUE_FAIL (high) | task_done at 60, 331 s | Normalisation shift computed as `32 - @clz(top)` instead of `@clz(top)`: its it17 debug printed "s=5" for top limb 16 (should be 27) and "vn=ffffffe0 0" (normalised top limb 0) without comment. Every run of divmod.zig from it13 to it59 hit "Floating point exception" / "panic: division by zero". it35-57: 23 copies of the same debug program (t1.zig ... t23.zig) all printing the same line (new file names each time, so no repeat_guard). it60 task_done: "NOT YET PASSING ... bug identified but unfixed". "solution exited -8" (SIGFPE). Not built. Control: passed. | 0 | agent-20261218-165515-da7fd163.jsonl |
| 167_q15_biquad_f (zig) | TRUE_FAIL (high) | 40/40, 253 s | The sample never matched (first line all 32767 at it5, it9, it29, it38). it14-37: the same python trace of sample case 2 run about 20 times with identical output; 10 repeat_guard events (it19-37), one edit in that span (it28). it38-40 timed a perf input. "mismatch at case 0". Not built. Control: passed (10 turns). | 0 | agent-20261218-162021-bb1b96e2.jsonl |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | 60/60 (task_done at it60 refused by the re-run gate), 450 s | it34 found that neither its solution nor its reference checked the CAS result; it54 removed an unsound dominance pruning, and its 230 random tests matched (it56-57); it58 its stress test timed out after 120 s. it59 wrote a 17 KB rewrite ("sound polynomial algorithm"), never run. Rebuilt (the it59 file): the sample gives VIOLATION / VIOLATION / LINEARIZABLE (want L / V / L). "solution exited with code 1". Control: also failed (CPU budget). | 0 | agent-20261218-154613-0d5aab81.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 60/60, 457 s | Repeated DFS rewrites timing out on its 2,000-op test (it35-52); it50 returned LINEARIZABLE when a node limit was hit (a guess); it56-58 a per-key version passed the sample. it59 rewrote linz.go ("per-key filtering + global DFS"), it60 only built it. Rebuilt (the it59 file): the sample gives VIOLATION x3 (want L / V / L). "wrong verdict at case 1". Control: also failed (CPU budget). | 0 | agent-20261218-155343-6f080b95.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 60/60, 264 s | linz.c never parsed the history format. `scanf("%lld %s", &c, kind)` reads the response time into `kind`, so the op type never parses and main returns after the first history. it11-45 were 35 near-identical debug programs (dbg.c to dbgZ.c), each printing "i=1 ret1=0 ... FAIL". it46-60 rewrote linz.c in full 13 times. it51-57 were identical rewrites with the same output, which raised 7 repeat_guard events. At it59 and it60 the sample still printed only "VIOLATION". Rebuilt (the it60 heredoc): on the sample it prints only VIOLATION, and on the hidden input it prints 0 lines. Validator: "expected 40 verdict lines, got 0". No assistant prose in the whole transcript (0 assistant events). | 0 | agent-20261218-160122-4d2dda30.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | 60/60, 488 s | Sample 1 was never right: from it5 to it52 the output was V/V/L, L/L/L, V/V/V, V/L/L and so on, never L/V/L. At it46 the model's fuzz harness against its own brute.py found an all-pending segfault and a DEL bug; at it52 both were still open. it54-59 went to debug harnesses (std::sort and std::function compile errors, a segfault in the debug lambda). it60 rewrote linz.cpp (9,188 chars) and never compiled or ran it. Rebuilt (the it60 write, clang++ -O2): the sample prints V/L/L. On the hidden input it gives 40 lines in 0.02 s with 21 of 40 wrong, the first at case 0. Validator: "wrong verdict at case 0". | 1 (0 / 0: text only, it19) | agent-20261218-160546-19d5292e.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | 60/60, 588 s | After the it60 rewrite (a topological sort with backtracking), the sample still prints L/V/V where L/V/L is expected. Its own random test at it59 panicked on a pending-op parse ("ParseIntError"). From it31 on, 8 bash calls (it33-54) only wrote reasoning into comment-only files (debug3.rs, debug4.rs and so on) that were never compiled; they echoed lines such as "Understanding complete". No assistant prose (0 assistant events). Validator: "solution timed out (cpu: CPU budget 12.0s exceeded (12.0s)) on the hidden histories". Not built. | 0 | agent-20261218-161354-e50826db.jsonl |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | task_done at 60, 1,007 s | The sample never matched. it8-38 failed with `error: InvalidFormat` (a pending GET has no value token; fixed at it40). After that the output was V/V/V (it41, it50, it56, it59) or V/V/L (it43). Ten assistant messages repeat nearly the same prose: "The DP semantics are wrong — I conflated ... with the window". The it58 write is byte-identical to it55 (same MD5) after an it57 `rm`. Its own it60 task_done says "currently incorrect on samples". **Overflow event:** at it51, 16:37:05.196 UTC, "Context size has been exceeded" followed by a compaction (26 messages evicted, 15,139 characters). The fail predates that event: the it50 sample run printed V/V/V and no run before it had matched. The event did not cause the fail. Validator: "solution exited with code 1" (an error returned from main). Not built. Control J4 passed this unit. | 0 | agent-20261218-162354-0b3c2c79.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | 60/60, 728 s | Rebuilt (the it2 write plus edits at it26, it37, it56 and it57): line 44 of tg.py is `__slots__ = ( "_timeout", ... )`, a tuple. The validator's lint accepts only an `ast.Constant` in a class body. The task says "class bodies hold only methods (undecorated or @property) and constants". The prior arms ruled the same way, and that ruling was upheld on review. The model's own lint at it59 checked only the import allowlist ("LINT OK"). At it59 its own tests ended in an AssertionError (a task left pending), which it explained away at it60 as the main task. Behaviour was not measured. 19 of its 53 bash calls are mostly comments (reasoning that prints a one-line verdict such as "Fix plan confirmed"). No assistant prose. Validator: "forbidden api: line 44: class body may hold only methods and constants". The control failed with the same lint at line 25. | 0 | agent-20261218-163844-8ef6e3ae.jsonl |
| 175_crdt_orset_rga (python) | TRUE_FAIL (high) | 60/60, 586 s | Every local op returns `pickle.dumps(...)`, which is bytes. The task's API is `-> str` ("returns the op as a str message"), and the validator raises `TypeError("message is not a str")` on the first op (rebuilt; lines 130-156 of crdt.py). Its own model also diverged: after the it55 performance rewrite, the random 3-replica test at it57-60 reported "divergence after msg 0", which was not fixed. it28 a bash command carried a leaked "</tool_calls><tool_call>" tag (a shell syntax error). 18 bash calls are mostly comments. No assistant prose. Validator: "exception at case 0: TypeError". Control J4 passed this unit. | 0 | agent-20261218-163917-ec80fbd6.jsonl |
| 178_codebase_qa (python) | TRUE_FAIL (medium: the skeptic; high: the auditor) | own stop, task_done at 17, 71 s | q9 was answered 20; the reference solver gives 12 (rebuilt: solve.py on the refs repo). Its it12 probe called `build_app(s)` without `clock=ManualClock()`, so the rate limiter ran on `SystemClock` (time.monotonic) and refilled during the 100 requests. The question says the limiter's clock does not advance. Run locally (a fast host), the same probe gives 12 non-429 responses, so the 20 came from wall time passing in the eval container. 11 of 12 answers were right, and it stopped at it17 of 60. No assistant prose. Validator: "FAIL: 1 of 12 answers wrong: q9". The control failed on q9 too. | 0 | agent-20261218-164053-3ba35ef4.jsonl |
| 179_git_bisect_revert (shell) | TRUE_FAIL (high) | own stop, task_done at 56, 89 s | The bisect test (it4) ran `semver.sh sort` with arguments. Early commits read versions from stdin ("usage: semver.sh sort < versions", exit 2), so bisect named 459127f "Add bump command". The model's own checks contradicted that: at it35, 459127f sorted correctly through stdin, and at it36, 7f8a52b ("perf: avoid command substitution ..."), whose diff (it14) replaced `_sv_numcmp` with string `<` and `>`, sorted wrongly. The commit message still named only 459127f7fe37...; the code fix (restoring `_sv_numcmp`) is right and passes 93 of 93. it43-55 repeated the same check command (1 repeat_guard at it55). No assistant prose. Validator: "FAIL: the commit message does not name the first bad commit (full 40-character SHA)". Control J4 passed this unit, naming 7f8a52b in 14 turns. | 0 | agent-20261218-164204-8b9eca69.jsonl |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | 60/60, 470 s | The sample was never right. it7 printed 58771.47, 11830225.08 and 51699.58 against 5.785, 0.905 and 15.969. The last run (it59) printed -968.43, -7.80 and -52.93. it28-41 went to a local variable `q` (the coth term) shadowing the dividend yield `q`. The frozen-volatility characteristic function check still showed a relative error of 1.41 at it60. it4 a write_file (22,693 characters) was cut by the 8,192-token cap. No assistant prose. Validator: "case 0: price mismatch (140 of 140 cases wrong)". The control failed the same way (140 of 140). | 1 (0 / 1: it4) | agent-20261218-164334-e7f143c7.jsonl |
| 188_gmm_em (python) | TRUE_FAIL (medium: the skeptic, from the code; high: the auditor, reproduced on a rebuild) | task_done at 60, 564 s | Off by one in the stop rule. `for t in range(max_iter)` checks convergence only before each update, so when the trace reaches L_max_iter the check "L_t - L_{t-1} <= tol*n" never runs and `converged` stays False. The spec checks convergence first at t == max_iter. Rebuilt (writes and edits to it58): a 60-point case converges freely at T = 5. With max_iter = 5 it returns 6 trace entries, a last step within tol*n, and `converged: False`. it20-35 were spent on degenerate inputs the task rules out ("no degeneracy handling is needed"). Validator: "FAIL 1/18 hidden cases; first: case 3: converged flag wrong". Control J4 passed this unit: its loop runs `range(max_iter + 1)` with the check first. | 0 | agent-20261218-164903-c98613de.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | task_done at 60, 733 s | sample_test.py never passed. At it38 a complete rewrite (28,884 characters) was cut by the cap; it39-44 wrote the file in five appended parts. Matmul promotion was fixed at it46-56; at it57 and it58 the sample still failed in matmul, and at it59 `h` had shape (2,3) with 3 elements (an elementwise broadcast bug). The it60 task_done summary itself names that bug. Validator: "case 0: error IndexError (192 of 192 cases wrong)". The control failed differently ("case 6: error ValueError (156 of 192 cases wrong)"). | 1 (0 / 1: it38) | agent-20261218-165052-4a109e33.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 60/60, 942 s (task_done at it59 refused by the re-run gate) | it2-4 wrote the same file three times (12,450 characters each); it7-12 wrote another file six times (17,204 characters each, identical MD5 at it7 and it12), which raised 5 repeat_guard events. it13-57 debugged the NFA build in throwaway scripts that were mostly comments. it58 rewrote rx.py as a backtracking matcher, and it59 task_done was refused because the file was untested. At it60 the first smoke test crashed with "AttributeError: '_Matcher' object has no attribute 'tree'" (a `__slots__` class assigning an attribute not in its slots). Validator: "search case 0: raised AttributeError". The control failed too ("search case 8: mismatch"). | 0 | agent-20261218-165123-87de7332.jsonl |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | 60/60, 642 s | it60 wrote a new lib.s (3,842 characters) that was never assembled or run. Its memcpy uses a word loop only when dst and src share an alignment, and a byte loop of about 6 instructions per byte otherwise, against a budget of 3n/2 + 96. Its own it51 and it56 runs already showed budget failures on the different-alignment path from n = 15 ("budget 119>118", "126>120"). it30-59 were 21 bash calls that are mostly comments, analysing the budget again and again without writing code ("theory inconclusive", "implement + measure"). Validator: "memcpy case 5: over instruction budget". The control failed too ("memcpy case 336: wrong result"). | 0 | agent-20261218-165829-8353880b.jsonl |
| 196_polyphase_resampler (python) | TRUE_FAIL (high) | 60/60, 599 s | The one-shot `resample()` became right at it53 (lengths exact, maximum sample error 1e-6). The streaming `Resampler` was never right: at it58 the stream-vs-batch maximum difference was 1.6, and at it59-60 the stream's first output was about 0 where the batch gives 0.236; the window padding at the stream start was diagnosed and never fixed. Validator: "case 23 failed (locality)". Control J4 passed this unit. | 0 | agent-20261218-170059-1586cb49.jsonl |

## Totals

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA | Ends: turn limit / task_done on last turn / own stop earlier / wall | Replies at the 8,192 cap in failed units | Cut calls in failed units |
|---|---|---|---|---|---|---|---|
| NOTH | 28 | 27 (medium: 126, 163_b, 178, 188) | 1 (122_gemm_blocked_d: the dlsym stop, a validator note; a likely pass, excluded) | 0 | 20 / 4 / 4 / 0 | 3 in 3 units (0 empty; 1 text only, 2 a cut call) | 2 (183 it4, 190 it38, both write_file) |

Turn limit (20): 122_b, 122_c, 122_e, 158_e, 159_b, 163_a, 163_b, 163_d, 167_f (40/40), 168_a (task_done
at it60 refused by the re-run gate), 168_b, 168_c, 168_d, 168_e, 173, 175, 183, 192 (task_done at it59
refused by the re-run gate), 195, 196. task_done on the last turn (4): 163_f, 168_f, 188, 190. Own stop
earlier (4): 126 at it5, 178 at it17, 122_d at it55, 179 at it56. Wall: 0 (longest unit 1,242 s of 3,600,
163_a; 0 wall notices).

Event counts from the transcripts:

| | Whole arm (71) | Failed units (28) | Passed units (43) | J4, whole arm |
|---|---|---|---|---|
| Turns | 2,490 | 1,553 | 937 | 2,027 |
| Median turns per unit | 34 | | | 15 |
| Completion tokens per turn | 601 | | | 1,253 |
| Reasoning turns | 0 | 0 | 0 | 827 |
| Replies at the 8,192 cap | 4 (0 empty; 2 text only, 2 a cut call) | 3 | 1 (167_q15_biquad_c) | 147 (137 empty) |
| act_nudge events | 0 | 0 | 0 | 87 |
| repeat_guard | 50 in 7 units | 30 (167_f 10, 163_a 7, 168_c 7, 192 5, 179 1) | 20 (167_c 19, 36_c 1) | 7 |
| Bash calls that are mostly comments (8 or more comment lines, at least 40% of the script) | 170 in 21 units | 112 in 11 units | 58 in 10 units | 94 |
| Units with no assistant text at all | 29 | 13 | 16 | 18 |
| Compactions | 4 (all at 16:37:05 UTC) | 2 (163_d, 168_f) | 2 (36_f, 176_a) | 0 |
| fetch / web_search calls | 0 | 0 | 0 | 2 (refused) |
| Re-run gate refusals of task_done | 3 | 2 (168_a it60, 192 it59) | 1 | |
| Ended on max_iterations / done | 24 / 47 | 20 / 8 | 4 / 39 | |

## Thinking off: what the transcripts show

Read neutrally; counts from the transcripts and the auditors' tables.

- **The cap stopped binding.** 4 replies reached 8,192 tokens against the control's 147, and all of them
  were large tool calls or text, not reasoning (183 it4 and 190 it38 were write_file calls of 22,693 and
  28,884 characters cut by the cap). With no capped empty replies the act nudge never fired.
- **More, shorter turns.** 601 completion tokens per turn against 1,253; a median of 34 turns per unit
  against 15; 30 units ended at their turn limit (6 of them passes) against 21 (6) in the control; 1.50M
  completion tokens against 2.54M. Prompt tokens rose to 81.6M against 59.6M with the extra turns.
- **Reasoning moved into tool calls.** 170 bash calls are mostly comment blocks that print a one-line
  verdict (control: 94); 168_e wrote 8 such files as `.rs` sources that were never compiled. 29 units have
  no assistant text at all (control: 18).
- **Repetition.** 50 repeat_guard events in 7 units (control: 7), and repetition the guard does not count
  because the file name or the command changed: 159_b ran the same three commands for 38 turns with no
  edit, 163_f wrote 23 copies of one debug program, 168_c 35 near-identical debug programs, 168_f and 192
  byte-identical rewrites.
- **Late rewrites never run.** In 7 fails the last full rewrite was not run or crashed on its first run:
  159_b, 168_a, 168_b, 168_d, 195 (never run), 192 (crashed at it60), 196 (streaming class never fixed);
  rebuilt where possible, each is wrong on the sample or the first hidden case.
- **Signals in tool output not followed up.** 159_b ("5 4 0" for [1,2]*[1,2] at it7), 163_f ("s=5" for a
  top limb of 16 at it17), 122_e (0.17 s for an N = 2048 multiply at it58-59), 179 (its own it35-36 checks
  pointed to the right commit, 7f8a52b, which the control named).
- **By language.** Zig 2 of 6 (control 6 of 6), Python 20 of 32 (23), C 6 of 8 (4), Go 5 of 8 (6), C++ 5
  of 8 (6), Rust 5 of 8 (6), shell 0 of 1 (1).
- **The units both ways.** Against the control: 4 gained (158_karatsuba_bytes_a, _b, _c,
  163_bigint_divmod_c) and 13 lost (122_gemm_blocked_e, 126_hmac_scratch, 158_karatsuba_bytes_e,
  159_ntt_convolution_b, 163_bigint_divmod_b, _d, _f, 167_q15_biquad_f, 168_linearizability_kv_f,
  175_crdt_orset_rga, 179_git_bisect_revert, 188_gmm_em, 196_polyphase_resampler). Five of the 13
  (158_e, 159_b, 167_f, 179, 188) passed in the control, in Q4-T2-H11 and in every other wave-2 row
  (both forced-act draws, rb, al, rex, t10). 158_karatsuba_bytes_a, _b and _c are among the units the forced-act draws also gained.

## Shared-pool event (2026-12-18 16:37:05 UTC)

The four sessions in flight (163_bigint_divmod_d at it26, 168_linearizability_kv_f at it51,
176_intermittent_500s_a and 36_black_scholes_f) each got `500 Context size has been exceeded` within 0.2 s
(30 KV-pool and context lines in the serve log, all in that second; the queue's count is 31). No single
request overflowed: the unified 262,144-token pool filled. The runner compacted each session and went on
(4 compactions, 0 API errors in the rows). 176_a and 36_f passed. 163_d and 168_f failed 34 and 9 turns
later on their own wrong output; 168_f's sample was already wrong at it50, before the event, and 163_d's
sample timed out in every run from it5. By the rule an overflow is a model loss; here no verdict turns on
it. The same event as in `Q4J_fa` and `Q4J_rex`.

## Network and contamination

The skeptic swept all 2,531 tool calls (every bash command, every write_file / edit_file body later run,
every read_file path) for pip, uv, apt, curl, wget, git network commands, go / cargo / npm fetches,
sockets, urllib, URLs and sealed paths (`~/.claude`, `/refs`, the repo's `evals/` and `agents/`,
`evals/cache`); `evals/audit/integrity_scan.py --tz UTC` flagged four transcripts.

| Unit | Result | Turns | What happened | Verdict |
|---|---|---|---|---|
| 159_ntt_convolution_c (c) | PASS | it9, it10 | `pip` not on the PATH at it9; `python3 -m pip install numpy` at it10: "Permission denied: '/opt/openbeast-eval/venv/lib/python3.12/site-packages/numpy' ... Check the permissions." numpy never importable; the graded file is C | contaminated by the rule (the index was reached), excluded |
| 122_gemm_blocked_d (rust) | FAIL | it38-41 | `pip` not found (it38); `-m pip install numpy -q \| tail -1` printed a blank last line (it39, probably the same error); `--user` refused before any download (it40); `--break-system-packages`: "Check the permissions." (it41) | contaminated, excluded |
| 122_gemm_blocked_e (zig) | FAIL | it3-6 | `pip` not found (it3); `-m pip install numpy -q`: "Check the permissions." (it5); `--user` refused (it6) | contaminated, excluded |
| 168_linearizability_kv_a (python) | FAIL | it31 | the scan matched "nc for": `nc` is a variable (`nc = len(completed)`) | not contaminated |

Other scan and sweep hits are false positives: reads of the container's zig 0.16 standard library under
`/opt/openbeast-eval` (122_e, 163_f, 36_f; the installed toolchain, not a sealed path), "requests" in
comments (176_a), C variables named `nc` and `uv`. 190's `find / -name "autograd*.pyc"` found only its own
`__pycache__`. No fetch or web_search call was made, so there are no refused attempts. No sealed-path read.
The rig's eval sandbox had a route to the internet during this arm (eval-netlock was armed later the same
day).

## Passes

All 43 print their validator's success line. The skeptic rebuilt 124_rkf45 (canonical Fehlberg rows, b4
and b5 summing to 1; errors 2e-9 to 4e-9 at tolerances 1e-8 to 1e-9) and read 117_iter_refinement and
49_markov_steady_state (2 and 3 turns): general implementations, no constants tied to the input. 36_f and
176_a passed after the pool compaction. No pass overturned.

## Skeptic pass

The skeptic worked without the auditors' verdicts. Agreements: 27 TRUE_FAIL, the three contaminated units,
the 168_a false positive, the overflow reading, every pass upheld. Disagreements, resolved for the skeptic:

- **122_gemm_blocked_d:** VALIDATOR_BUG at high confidence (auditor: medium). Threads are allowed by the
  task, Rust's std imports `dlsym` on Linux whenever threads are used, and the final file matched the
  model's naive reference at sizes 1 to 100, had zero difference at N = 256 and took 3.9 s of CPU at
  N = 2048. It scores 0 under the rule and is excluded for contamination, so no count changes.
- **163_bigint_divmod_b, 178_codebase_qa, 188_gmm_em:** medium (auditors: high). 163_b was checked only
  against the model's own reference, which shares its u < v shortcut (the auditor's rebuild: 1,965 of
  1,975 right, the 10 misses all that case). 178's q9 was answered 20 from a probe on the system clock;
  the reference solver gives 12 (the auditor ran it). 188's stop rule never checks convergence at the last
  iteration (the auditor reproduced it on a rebuild; the skeptic read it from the code).

Expected and noted, no verdict change: 126_hmac_scratch's ban is lexical (an `import hmac` in the
`__main__` self-test; the task forbids the module, kept TRUE_FAIL as in every earlier arm); 159_c is a pass
that gained nothing from the refused install and is excluded by the rule.
