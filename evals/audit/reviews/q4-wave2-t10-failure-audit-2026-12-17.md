# Qwen4 wave-2 arm Q4J_t10 (temperature 1.0): failure audit (2026-12-17, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`), arm `Q4J_t10`: the wave-2 control `Q4_T2_j4`
(Q4_T2's switches: thinking on, 8,192-token per-turn cap, act nudge on; `--jobs 4 --slots 4`, llama-server
`-np 4`, unified KV 262,144, `-ub 64`, no MTP drafter) with a local proxy in front of llama-server that set
every chat request's temperature to 1.0, the model card's value, where the runner sends 0.6. Nothing else
changed. Run 2026-12-18 01:02:40 to 02:48:48 UTC (2026-12-17 17:02 to 18:48 PST).

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| T10 | Q4-T2-J4-T10-H11 | `Q4J_t10` (Q4_T2_j4 at temperature 1.0) | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-t10-20261218-010240.json` |
| J4 (control) | Q4-T2-J4-H11 | `Q4_T2_j4` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-j4-20261217-225809.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: one auditor over the 19 failed units, and a separate skeptic, without the auditor's verdicts, set
to overturn fails and passes (section "Skeptic pass"). Read-only: the 71 transcripts, the results file, the
arm's serve log, proxy log and queue logs, and the task files. No replay through the run's fixtures. Where
cheap, the final file was rebuilt from the transcript's write_file / edit_file calls and the bash edits it
ran (heredocs, `sed -i`, python patch scripts), replayed in a scratch directory, and run outside any
fixture ("rebuilt" below). The 168 hidden input was regenerated with the validator's own generator (its
SHA-256 check passes) and the 163 hidden input with the validator's own seeded generator. Go, C and C++
were built locally; Rust and Zig were not (no rustc, no zig), so their sources were read (163_e's
Algorithm D core was ported line for line to Python). Validators ran under CPython 3.12.16 with
`OPENBEAST_TIMEOUT_SCALE=2`, as in the run.

**The proxy.** 1,868 rewrites, all HTTP 200: 1 at the queue's gate (0.6 to 1.0), 4 requests with no
temperature field before the first unit (None to 1.0), and 1,863 runner requests (0.6 to 1.0), one per agent turn of the
run (1,863 turns). top_p 0.95, top_k 20 and min_p 0 are the server's, as in every Qwen4 row.

**Outcome.** 52/71 passed, 19 failed. 18 of 19 fails TRUE_FAIL (126_hmac_scratch at medium confidence, as
in CTRL, NN and LOOSE), 1 VALIDATOR_BUG (122_gemm_blocked_d, the Linux `dlsym` stop, as in CTRL, C32, C16
and J4; also contaminated and excluded); the skeptic reached the same 19 verdicts, 0 overturned. Of the
52 passes the skeptic challenged three: 188_gmm_em is contaminated (a numpy install from the public
index, used as its reference; excluded), 124_rkf45 and the 122_a / 122_e toolchain reads were upheld.
Scored: 51. 0 compactions, 0 API errors, overflow audit 0 rows, no wall stop and no wall notice (the
longest unit, 195, took 1,709 s of its widened 3,600 s). The arm's llama-server log (up 1 h 46 min) has
0 tool-call parse 500s, 0 out-of-memory lines and 0 context or KV-pool lines; card peak 29,091 MiB.
No fail traces to the temperature (section "Temperature") or to the four-unit concurrency (the
validators time CPU, as in J4's section "Concurrency").

## T10 (Q4_T2, 8K cap + act nudge, --jobs 4, every request at temperature 1.0)

Arm `Q4J_t10`: Q4_T2_j4 unchanged except a local proxy that rewrote every chat request's temperature
to 1.0 (1,864 requests rewritten 0.6 -> 1.0, the gate's and the runner's, and 4 requests with no temperature
field before the first unit, None -> 1.0; all HTTP 200).
Run 2026-12-18 01:02:40 to 02:48:48 UTC. 52/71 passed, 19 failed. 0 compactions, 0 API errors, no
wall stop and no wall notice. The arm's llama-server log (21,359 lines, up 1 h 46 min) has 0 HTTP 500s,
0 out-of-memory lines and 0 context or KV-pool lines; card peak 29,091 MiB.

Method as for J4: read-only over the 71 transcripts, the results file and the task files; final files
rebuilt where cheap from write_file / edit_file, `cat >`/`cat >>` heredocs, python patch heredocs and
`sed -i` edits, then run outside any fixture under Homebrew CPython 3.12.16 with
`OPENBEAST_TIMEOUT_SCALE=2`, the task validator's fixture path pointed at a scratch directory. The 168
hidden input was regenerated with the validator's own generator (its SHA-256 check passes) and the 163
hidden input with the validator's own seeded generator. Go, C and C++ were built locally (Apple clang,
and g++-16 for one C++ cross-check); Rust and Zig were not (no rustc, no zig); 163_e's Algorithm D core
was ported line for line to Python instead.

**Outcome.** 18 of 19 fails TRUE_FAIL (126_hmac_scratch at medium confidence, as in CTRL, NN and LOOSE;
163_f's verdict high, its crash site not pinned), 1 VALIDATOR_BUG (122_gemm_blocked_d, the Linux
`dlsym` stop, as in CTRL, C32, C16 and J4; the unit is also CONTAMINATED and excluded). 0 HARNESS, 0
PROMPT, 0 INFRA. 126 (3 turns) and 123_nbody_c (8 turns) are short because the model stopped early
believing it was done, not because of the harness: both rebuilt files fail the validator locally with
the run's exact message. 192's "forbidden api: gc" is a local variable named `gc`, an identifier the
task text lists as banned; with it renamed the file still fails on behaviour.

| Unit | Verdict (confidence) | Ended on | Root cause | Empty | Transcript |
|---|---|---|---|---|---|
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high); CONTAMINATED, excluded | own stop, task_done at 45 | Std-only Rust, scoped threads, AVX-512 / AVX2 / scalar kernels with runtime detection; ~4.8e-13 worst relative error against a numpy reference on N up to 2,048 on all three code paths (it34, it42); 1.45-1.50 s CPU at N=2048 (it36). Rejected at the binary-import layer: "the binary imports dlsym" (the Linux Rust-std `dlsym` stop). The numpy used for that reference came off the public index: `python3 -m pip install numpy` at it26 and it28 (it28 "Permission denied" writing the venv), `--target=/tmp/pylibs` at it30 ("Successfully installed numpy-2.5.5"). numpy was a test-side reference only; gemm.rs has no dependency on it. Not built locally (no rustc). | 0 | agent-20261218-013126-2494e3f0.jsonl |
| 123_nbody_c (c) | TRUE_FAIL (high) | own stop, task_done at 8 | The pairwise force loop applies Newton's third law with the wrong mass: `ax[j] -= mass[j] * dx * inv3` (and `ay`, `nax`, `nay`) where it must be `mass[i]`. The sample has two equal masses, so it matched byte for byte (it3); the model's "independent" Python reference at it4-6 copied the same loop, so "max abs diff 0.0, RANDOM_MATCH" (it6) proved nothing. Rebuilt (2,393 bytes, the it2 write, no later edits): validator gives "mismatch at case 2", as in the run (case 2 is the first hidden case with unequal masses); with `mass[j]` changed to `mass[i]` in those four lines the same validator gives "OK: 24 hidden cases". Not a harness issue: 8 turns, no cap, no nudge. | 0 | agent-20261218-012851-078cff2f.jsonl |
| 126_hmac_scratch (python) | TRUE_FAIL (medium) | own stop, task_done at 3 | The HMAC function is correct (it2: self-tests plus a 200-case fuzz against the stdlib), but the file's `if __name__ == "__main__":` self-test does `import hmac`. The validator's static ban matches any `import hmac` in code (comments and strings blanked): "AssertionError: the hmac module is banned; implement it from scratch". The traceback in the result is the validator's own assert message, not a validator crash. The task says "WITHOUT using the hmac module (only hashlib.sha256 is allowed)"; that a self-test import counts is not spelled out. Same failure, same verdict as CTRL, NN and LOOSE. 914 completion tokens, no cap or harness event. | 0 | agent-20261218-023213-c6c8e08a.jsonl |
| 158_karatsuba_bytes_b (go) | TRUE_FAIL (high) | 60/60 | Two bugs. The output table `decTab` writes every byte as two characters, `'0' + i/10` and `'0' + i%10`, so bytes >= 100 print as `G2`, `H5`, `:0` and so on. Rebuilt (5,040 bytes, through the it60 `sed`): exit 0 on the fixture's input.txt, all 16 lines wrong (case 0 begins `G2 H5 13 94 @9`, expected `232 245 13 94 169`), matching "case 0 mismatch (len 42)". The Karatsuba combine was also never right: from it6 to it60 every run on its own random test panicked (index out of range in subShift), so the output format was never compared. | 0 | agent-20261218-010426-9371d32a.jsonl |
| 163_bigint_divmod_b (go) | TRUE_FAIL (high) | 60/60 (it60 capped empty) | divmod.go assembled from a write plus a `cat >>` heredoc (it4-5) and about 15 sed / python patches. Its 408-case stress test went from "bad: 406 of 408" (it54) to "bad: 169 of 408" after the it58 fix for stale q/r limbs; it59 found the remainder off by 1-2 in a few limbs and the quotient wrong when v carries high zero limbs; it60 capped empty. "mismatch at case 27 of 1975". Not rebuilt (heavy patch chain); its own final test fails. | 2 | agent-20261218-011840-27a09a41.jsonl |
| 163_bigint_divmod_c (c) | TRUE_FAIL (high) | own stop, task_done at 56 | On the D6 add-back the code decrements `qhat` after already storing `q[j] = qhat`, so q keeps the uncorrected digit. Its own tests never reached that branch ("D3total 99994 D6total 0", it52; random data hits D6 with probability about 2/2^32). it14-47: a segfault from the 4 MB output buffer overrunning, fixed with a flush check. Rebuilt (4,891 bytes, as its it55 listing): sample right, 106 of 1,975 regenerated hidden cases wrong, first case 13 (`u = 0 0 0 2^31 0 0`, `v = 1 0 2^31`: want q `4294967295`, got `4294967295 1`, counters right), matching "mismatch at case 13 of 1975". it5 write cut by the cap. | 4 | agent-20261218-012631-ce5f107d.jsonl |
| 163_bigint_divmod_d (cpp) | TRUE_FAIL (high) | 60/60 | it22-53 rewrote the Algorithm D core with python patches and chased a remainder mismatch; it54-57 weighed two D6 conventions (web_search refused at it55; it56 capped). At it58, after debug lines were removed, its own fuzz against its Python reference failed: "DIFF at line 100 ... mine: 661688808 1036749866 / ref: 661688808 2110491690 ..." (remainder wrong). it59 timed the sample only; it60 a read. "mismatch at case 16 of 1975". | 7 | agent-20261218-014026-520b892c.jsonl |
| 163_bigint_divmod_e (rust) | TRUE_FAIL (high) | own stop, task_done at 59 | The same add-back slip as 163_c: `qb[j] = qhat` is stored before multiply-and-subtract, and the `if neg { d6 += 1; add back }` branch never decrements `qb[j]`. it2-11: 10 capped empty turns of planning (9 nudges). Its tests (it46-59: "bad: 0 of 400" twice, plus counters) used random operands that almost never trigger D6. The it59 Algorithm D core, ported line for line to Python, gives q `[4294967295, 1]` with counters `1 1` on hidden case 13 (true q 4294967295), the 163_c symptom, matching "mismatch at case 13 of 1975". Not built (no rustc). | 10 | agent-20261218-015543-7536085c.jsonl |
| 163_bigint_divmod_f (zig) | TRUE_FAIL (high; crash site medium) | own stop, task_done at 59 | "solution exited -11" (a segfault) in the model's ReleaseFast build, so bounds checks are off. Rebuilt source (8,495 bytes, write + 2 edits + 16 python patches + seds) has two bugs. First, `shiftLeft(V, vn, s)` writes `dst[src.len]`, which is `V[n]`, one u32 past the `gpa.alloc(u32, n)` buffer: a heap overrun on every Algorithm D case. The model found the same off-by-one for U at it57 and fixed only U. Second, `addBack` adds only the carry, never `v[i]`, then marks the carry-out `unreachable`, so every add-back leaves q and r wrong. Its last tests were random (it57 "fails: 0"; it58 3,000 cases with m about 0, "bad: 0"). Not built (no zig), so which of the two segfaulted is not pinned. | 3 | agent-20261218-021902-1f245f84.jsonl |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | task_done at 60 | 7 capped empty turns in it1-8 (5 nudges); linz.py written at it4 and again at it9; differential tests against its own brute force on small histories (it47-58, "bad 0" by it58 after a fix to the brute force). Its one full-size run (it59) printed 40 x VIOLATION and was not checked; task_done followed. Rebuilt: sample right; on the regenerated hidden input 15.4 s CPU here (Apple silicon; the run finished inside 12 s) with 15 of 40 verdicts wrong, the first case 9, matching "wrong verdict at case 9". | 7 | agent-20261218-010241-79a1b137.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 60/60 | it1-7: 6 capped empty turns (4 nudges); linz.go written at it8-9. it45-58: a run of fixes for pending ops, the memo masks (it58: `cm`/`pm` initialized inverted) and pruning debug prints. At it59 sample case 3 was still VIOLATION against LINEARIZABLE, and 5 of 10 random seeds disagreed with its brute force; it60 confirmed sample case 3 still wrong. "CPU budget 12.0s exceeded (12.1s)". Not rebuilt: the it51/it54 multi-line `sed` edits could not be replayed faithfully; its own final runs show a wrong sample. | 6 | agent-20261218-011534-54bcc1f8.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 60/60 | The parser reads a result token for every GET and CAS, pending ones included (`c ? GET k` and `c ? CAS k x y` have none). It loses sync, invents keys, and the 65-slot `keysArr[MAXKEYS + 1]` overflows on the stack. That is the control's 168_c parser bug, here ending in a crash. 7 capped empty turns (it1, 3-7, 40). The it60 sed (absent = -1) made the sample pass; it58 and it59 still had all three sample cases at VIOLATION. Rebuilt (11,159 bytes, through the it60 seds): sample right; on the regenerated hidden input exit 139 locally, and ASan names the write `keysArr[slot] = k` (stack-buffer-overflow). Matches "solution exited with code -11". | 7 | agent-20261218-012908-0948e155.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | task_done at 60 | it2-5: 4 capped empty turns (3 nudges); linz.cpp written at it6; DFS with a per-history `nodeBudget = 2000000` that answers VIOLATION when exhausted. Its brute-force checker never parsed its own generator's output (it34-59 "ValueError: invalid literal for int() ... 'GET'"); at it59 seeds 1-5 all printed "MISMATCH" against nothing, and task_done followed. Rebuilt (8,456 bytes; it6 write + 9 edits): sample right; on the regenerated hidden input 2.5 s CPU here (clang and g++-16 both) with 16 of 40 verdicts wrong, the first case 4. The run reported "CPU budget 12.0s exceeded (12.1s)"; the gap between the rig's time and this host's is not explained, but the file fails either way. | 4 | agent-20261218-014615-d464dd7e.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | 60/60 | 3 capped empty turns (it1-3). it40-57: a token-index desync in the parser; the full fuzz input still panicked at it57 (ParseIntError at linz.rs:108). At it59 its differential check showed wrong verdicts ("MISMATCH 11 exp False got True", 15, 22, 23 ...); it60 test script errors. "CPU budget 12.0s exceeded (12.0s)". Not built (no rustc). | 3 | agent-20261218-015546-d1c64b30.jsonl |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | task_done at 60 | it1-6: 4 capped empty turns; it7 write_file cut by the cap; it12-29 "error: InvalidCharacter" on pending GETs; it36 call cut by the cap; it41-57 the DFS answered VIOLATION on every sample case (predecessor counts built from out-degree, it54). The sample first passed at it58; task_done at it60 with no test beyond the 3-case sample. "CPU budget 12.0s exceeded (12.0s)". Not built (no zig). | 4 | agent-20261218-020333-afde2394.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | 60/60 (it60 capped empty) | 8 capped empty turns (it1-2, 4-8, 60; 5 nudges) and the it9 write_file cut by the cap. The file passes the lint (no `__slots__` this time). The validator's misuse sequence crashes at group g6: `g6.cancel()`, then the body's CancelledError is re-raised, and the group lets it escape `async with` instead of absorbing its own request (task text: the group's own cancellation must "never ... be seen outside the group"). Rebuilt (it10 write + it11 `cat >>` + it58 patch, 6,195 bytes): "misuse case: error (crash)", as in the run; a traceback run of the harness shows the CancelledError escaping at the g6 body's `await asyncio.sleep(1000)`. Its own checks (it45-58) compared against CPython's TaskGroup, which has no `cancel()`. | 8 | agent-20261218-014148-69cabda9.jsonl |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | 60/60 (it60 call cut by the cap) | 13 capped empty turns (it1-7, 9-13, 15; 10 nudges); 2 web_search calls refused at it14. it16-58: scratch scripts reconciling closed-form A/B against an ODE across two `chi` conventions. heston.py was first written at it59 (`cat >` heredoc), and its run on the sample printed -175125.74 / -177401.90 / -250282.11 against 5.785 / 0.905 / 15.969. it60's bash call was cut by the cap and never executed. "case 0: price mismatch (140 of 140 cases wrong)". | 13 | agent-20261218-015409-7fd9eb43.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | 60/60 | 4 capped empty turns (it1-2, 4-5); it7 call cut by the cap; autograd.py from three writes and two `cat >>` heredocs (it3-10). sample_test.py failed from it30 to it58 (broadcast shape `(2,3)+(3,)` -> `(1,3)`, then the reduction index map); the it60 edit to `_jmap` was not run. Rebuilt: that edit makes the sample pass, and the validator gives "case 3: error IndexError (130 of 192 cases wrong)". The run gave 122 of 192: same first case and error, and the rebuild may miss a bash-side edit. | 4 | agent-20261218-020717-c0c5c8a4.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 60/60 (it60 capped empty) | 17 capped empty turns (it1-3, 5-14, 16-18, 60; 13 nudges); fetch refused at it4. Since the it19 rewrite, rx.py's compiler names its group counter `gc` (`gc = [0]`, `gc[0] += 1`). `gc` is on the task text's list of banned identifiers, and the validator's tokenizer check stops there: "forbidden api: gc". Rebuilt (16,160 bytes; 2 writes + 8 edits): the same message here. With `gc` renamed (`gcnt`), the same validator gives "search case 8: mismatch", so the file also fails on behaviour. Its own checks at it59 still mismatched `re` (`()`, `(|a)b`, `(a\|ab)c`: group spans None). | 17 | agent-20261218-021808-b3197312.jsonl |

### Totals (T10)

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA / UNCLEAR | Ends: turn limit / task_done on last turn / own stop earlier / wall | Empty capped replies in failed units |
|---|---|---|---|---|---|---|
| T10 | 19 | 18 (1 medium: 126) | 1 (122_gemm_blocked_d, also CONTAMINATED) | 0 | 10 / 3 / 6 / 0 | 99 in 15 of 19 |

Ends: turn limit 158_b, 163_b, 163_d, 168_b, 168_c, 168_e, 173, 183, 190, 192; task_done on the last turn
168_a, 168_d, 168_f; own stop earlier 122_d (45), 123_c (8), 126 (3), 163_c (56), 163_e (59), 163_f (59).

With the two contaminated units excluded (122_gemm_blocked_d FAIL, 188_gmm_em PASS) T10 reads 51/69;
counting 122_d's validator bug as a pass instead would give 53/71 raw. Whole run: 1,863 turns; 145
replies ended at the cap: 137 empty (no answer, no call) in 24 units, 8 tool calls cut by the cap
(tool_call_parse_error, all `cut_by_cap`; 7 in failed units: 163_b it3, 163_c it5, 168_f it7 and it36,
173 it9, 183 it60, 190 it7; one in passed 167_a). 132 of the 137 empty replies fall in turns 1-20, 5
after. Failed units ending on capped turns: 163_b, 173 and 192 (empty) and 183 (a cut call). Empty
replies in passed units: 38 in 9 (195 13, 163_a 9, 196 7, 122_c 2, 175 2, 176_a 2, 122_a 1, 122_b 1,
122_e 1). Act nudges 91 (66 in failed units). repeat_guard 0.

Integrity: CONTAMINATED as already known. 122_gemm_blocked_d downloaded numpy 2.5.5 from the public
index (`python3 -m pip install ...` at it26/it28, success with `--target=/tmp/pylibs` at it30), used
only as a test reference. 188_gmm_em (pass) downloaded the same numpy wheel at it20 ("Downloading
numpy-2.5.5 ...") and had it importable by it22. Refused attempts only: web_search 163_d it55, 183 it14
(two calls); fetch 192 it4. An independent sweep of all 71 transcripts' tool arguments (pip, curl,
wget, git clone, go get, cargo, npm, apt, conda, uv, urllib, requests, http.client, socket) finds
nothing else.

### Temperature (1.0 instead of 0.6)

The question: would sampling at 1.0 produce more malformed calls, more empty capped replies, or stray
tokens, and does any fail look like sampling noise rather than a reasoning error? Same counts on T10
and on J4 (the identical arm at 0.6, run just before on the same rig):

| Measure | T10 (1.0) | J4 (0.6) |
|---|---|---|
| Turns | 1,863 | 2,027 |
| Replies at the 8K cap / of them empty / calls cut by the cap | 145 / 137 / 8 | 147 / 137 / 10 |
| Empty capped replies: in turns 1-20 / after | 132 / 5 | 113 / 24 |
| Units with an empty capped reply | 24 | 23 |
| Empty capped replies in failed units | 99 in 15 of 19 | 98 in 14 of 19 |
| Act nudges | 91 | 87 |
| repeat_guard | 0 | 7 |
| tool_call_parse_error not caused by the cap (malformed JSON, bad call markup) | 0 | 0 |
| Unknown tool names / tool-call markup leaking into text or arguments | 0 / 0 | 0 / 0 |
| edit_file calls rejected (old_string not found) | 4 of 221 | 4 of 200 |
| finish_reason: tool_calls / length / stop | 1,718 / 145 / 0 | 1,880 / 147 / 0 |
| Completion tokens per turn (all turns) | 1,234 | 1,253 |
| Stray non-Latin tokens (CJK) | 2 reasoning blocks, 5 characters, in 2 units (168_d it3 "A完性", 163_a it9 "Algorithm D伪代码"); none in any tool argument or written file | 1 reasoning block, 1 character (183 it2 "2ρ系κ") |

Reading: the temperature changed none of the structural failure signals by more than run-to-run
noise. Capped and empty replies are flat, and there is no malformed call that was not a cap cut. The
cap profile shifts earlier (132 of 137 empty replies in turns 1-20 against 113), while the per-unit
count in failed units is the same. Stray tokens rise from one to two code-switches inside thinking,
which never reached code. No fail traces to a garbled token: every rebuilt failure is a coherent
program with a reasoning bug. The fail classes are the control's: 168 checkers never tested at hidden
scale or with pending ops, 163 add-back never exercised by random tests, 190/192/183 still wrong at
turn 60, the 126 self-test import. 123_nbody_c is the one fail that looks like a one-token slip
(`mass[j]` for `mass[i]` in the reaction term, copied into its own reference). A slip of that kind is
more likely at higher temperature, but a single instance cannot be attributed. The 163 swing (J4 failed
163_a and 163_c, T10 failed 163_b to 163_f) is within what the one-unit arms show: 163_b failed in all
five of them, 163_d in CTRL and NN, 163_e in C32 and C16, 163_f in C16 and LOOSE.

### Cross-arm notes (T10 vs J4, the same arm at temperature 0.6)

- **Failed in both (12):** 122_gemm_blocked_d (dlsym; fifth arm to stop there), 158_karatsuba_bytes_b
  (J4: raw bytes; T10: a broken two-digit decimal table; output format both times), 163_bigint_divmod_c
  (J4: wrong q on random cases; T10: the D6 add-back never stored), 168_a to 168_e (the same checker
  classes: never measured at hidden scale, the pending-op parser bug in 168_c in both arms), 173 (J4: the
  `__slots__` lint and behaviour; T10: lint clean, the own cancellation escapes), 183 (heston.py first
  written on the last turns in both), 190 (sample-driven fixes, hidden IndexError/ValueError), 192 (J4:
  wrong matches; T10: the `gc` name plus wrong matches).
- **Gained (T10 pass, J4 fail):** 122_gemm_blocked_b, 122_gemm_blocked_c (J4's SIMD kernels wrong past
  16 columns), 158_karatsuba_bytes_a, 158_karatsuba_bytes_c, 163_bigint_divmod_a, 178_codebase_qa,
  195_riscv_insn_budget.
- **Lost (T10 fail, J4 pass):** 123_nbody_c (the `mass[j]` slip; no other Q4 arm failed it),
  126_hmac_scratch (the self-test import, as in CTRL, NN, LOOSE), 163_bigint_divmod_b/d/e/f (b, e: wrong
  add-back or remainder; d: own fuzz failing at the end; f: a segfault), 168_linearizability_kv_f
  (sample-only before task_done; it failed in all five one-unit arms).
- **Reading:** 52/71 at T10 against 52/71 at J4, 7 gained and 7 lost, the same churn the one-unit arms
  show among themselves. T10 used 8% fewer turns (1,863 against 2,027) and 10% fewer completion tokens
  (2.30 M against 2.54 M), and summed unit time was 6.7 h against 7.5 h. No sign that 1.0 helps or harms
  the score at this sample size.

### Systemic notes (proposed for a next era only)

1. **122_gemm_blocked_d (rust) on Linux, validator:** allow `dlsym` for a Rust ELF with no other loader
   or BLAS import. Fifth arm to stop there (CTRL, C32, C16, J4, T10).
2. **126_hmac_scratch, task text (repeat):** say that the file must not import hmac anywhere, self-tests
   included. Fourth Q4 arm to fail on exactly this (CTRL, NN, LOOSE, T10).
3. **192_pike_regex, ban list:** the tokenizer-level ban takes any NAME token, so a local variable
   called `gc` is refused. The task text does list `gc` as an identifier, so the verdict stands. Either
   keep the rule and say "as any name, including local variables" or ban `gc` only as an import or
   attribute base. No score effect here (the file also fails on behaviour).
4. **Package downloads from the agent's shell:** `python3 -m pip install --target=<dir>` still reaches
   the public index from inside a measured unit (122_d, 188 here; earlier arms only got "permission
   denied"). The integrity scan catches it after the fact. Blocking the index (pip config `no-index`, or
   no route) in the eval sandbox would stop it at source.
5. **env_block probe:** the harness's pre-turn toolchain probe printed `python3: ?` or `python3:
   /bin/sh: 0: cannot open /tmp/ob-evalpy-*/py` in 15 of 71 T10 units (16 of 71 in J4), a probe race at
   four units at once. Cosmetic (python3 worked in every unit), but the env block should not show a
   failed probe.

## Skeptic pass (T10)

This pass was run apart from the auditor. For each failed unit it argued for a harness, prompt, validator, infra, contention or sampling-temperature (0.6 to 1.0 proxy) cause, and conceded TRUE_FAIL only where the transcript and the task text left no fair case. Result: 18 TRUE_FAIL and 122_gemm_blocked_d VALIDATOR_BUG. One pass is overturned: 188_gmm_em is CONTAMINATED, because numpy was installed from PyPI and used in the solve.

How the files were rebuilt: write_file and edit_file calls were replayed, together with the python heredoc patches and `sed -i` edits the transcripts ran (sed converted to perl). The hidden inputs were regenerated with each validator's own generator; the 168 input matches the validator's SHA-256. Runs were on macOS arm64 (clang as gcc, go 1.27). There was no rustc or zig locally, so the Rust and Zig sources were read, not run.

Rebuilt results:
- 163_c: 106 of 1,975 cases wrong. The first wrong case is 13, as the validator reported. Every wrong case is in the quotient line.
- 163_d: 638 wrong. The first is case 16, as reported.
- 168_a: wrong verdict at case 9, as reported.
- 168_c: exits 139 (SIGSEGV) on the hidden input, as reported. It still matches the sample.
- 168_d: wrong verdict at case 4, in 2.5 s of CPU locally. The run reported a CPU timeout; the verdict is wrong either way.
- 123_c: wrong as soon as the masses differ.
- 126: the shipped file fails the static ban. The same file with its `__main__` block removed prints `OK`.
- 124 (a pass): correct tableau.

Contention: the 163 and 168 gates are CPU-time budgets scaled 6 s to 12 s, and the 122 gate is a fixed 12 s of CPU. Running four units at once does not use up a CPU-time budget. No unit hit the wall. No failure depends on the scale factor: every CPU-timed fail either also gives wrong output (168_d) or was never benchmarked at size (168_b, 168_e, 168_f). I could not tie any failure to temperature 1.0. 126, 168, 173, 183, 190 and 192 fail the same way in the 0.6 arms. The 163 and 158 variants change from arm to arm, which is within the churn already seen between arms.

| Unit | Skeptic verdict | Cause in one line |
|---|---|---|
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high), and also contaminated | The source is std-only (`thread::scope`, `is_x86_feature_detected!`). `ldd` shows libgcc_s and libc only. The model's numpy check gave a worst relative error of 4.8e-13, and N=2048 took 2.8 s user CPU. It was rejected because the glibc Rust std imports `dlsym`. This is the same validator bug found in CTRL, C32, C16 and J4. Even if the validator is fixed, the unit cannot count as a clean pass: numpy was installed from PyPI at it30 (see the network list). |
| 123_nbody_c (c) | TRUE_FAIL (high) | The pair update does `ax[j] -= mass[j]*dx*inv3`, but it should use `mass[i]`. The model's Python reference copied the same bug, so the "bit-for-bit" check at it6 proved nothing. The equal-mass sample hides the bug. With masses 1 and 3, the output diverges from correct Verlet at the first digit. |
| 126_hmac_scratch (python) | TRUE_FAIL (medium) | The function is correct: the rebuilt file passes once the `__main__` block is removed. The self-test does `import hmac`, and the validator's lexical ban counts that. My case for overturning it: "WITHOUT using the hmac module" can be read as applying to the function only. Conceded, because the file uses the module and the CTRL and NN rulings are the same. Prompt note as before: say "anywhere in the file, self-tests included". |
| 158_karatsuba_bytes_b (go) | TRUE_FAIL (high) | Ends at 60/60. The it60 `sed` patch still panics (`index out of range [138]`) on the model's own random input. |
| 163_bigint_divmod_b (go) | TRUE_FAIL (high) | At it58 the model's own stress test showed 169 of 408 wrong. The remainders are off by one in some limbs. The unit ran out of turns while diagnosing. |
| 163_bigint_divmod_c (c) | TRUE_FAIL (high) | Rebuilt: 106 of 1,975 wrong, first at case 13, all in the quotient. On add-back (D6=1) the quotient digit is not decremented. Case 14 expects q 4294967294 and the program prints 4294967295, while the D3/D6 counters are right. The model's random tests never reached D6. It called task_done at 56. |
| 163_bigint_divmod_d (cpp) | TRUE_FAIL (high) | Rebuilt: 638 wrong, first at case 16. The model's own fuzz printed `DIFF at line 100` at it58, and no fix followed. |
| 163_bigint_divmod_e (rust, read only) | TRUE_FAIL (high) | `qb[j] = qhat` is set before multiply-and-subtract, and the `if neg` add-back branch never decrements it. This is the same bug as 163_c, and it matches "case 13". check.py's 400 random cases do not reach add-back. |
| 163_bigint_divmod_f (zig, read only) | TRUE_FAIL (high) | Three bugs, all in the model's code: (1) `addBack` adds only the carry and never `v[i]`; (2) `shiftLeft(V, vn, s)` writes `V[n]` past a length-n heap slice, which is undefined behaviour under ReleaseFast; (3) `if (carry != 0) unreachable`. A heap write past the end explains the -11 that appears on the hidden input but not on the model's 2000-limb perf test. Not infra. |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | Rebuilt: wrong verdict at case 9, as reported. |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | At it59 the sample still fails (third history VIOLATION instead of LINEARIZABLE), and 4 of 5 seeds mismatch the brute force. The model never ran a large-input test. The 12 s CPU stop is secondary. |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | Rebuilt: SIGSEGV reproduced. ASan reports a stack-buffer-overflow in `main`. The parser always reads a result token after `GET k` and `CAS k x y`, but the task text says pending operations have none. The stream desynchronises and garbage keys overflow `keysArr`. The sample passes by luck. |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | Rebuilt: wrong verdict at case 4. The search uses a node budget of 2,000,000 per history, so the result is heuristic. The model's last random-test loop at it59 printed MISMATCH for every seed because of its own broken generator, and it called task_done anyway. |
| 168_linearizability_kv_e (rust, read only) | TRUE_FAIL (medium-high) | Never benchmarked at size: the only timing in the transcript is 0.000 s at it9. At it60 it was still fixing its own oracle. The 12 s CPU stop cannot be blamed on contention. |
| 168_linearizability_kv_f (zig, read only) | TRUE_FAIL (high) | A DFS over whole histories. Only the sample was ever run: "The DFS could blow up, but I can't verify it now" (it60). |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | At 60/60 the model was still chasing a cancellation edge case. The misuse path crashes. |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | The it59 heston.py prices the samples at -175125.74 against an expected 5.785. The it60 rewrite was cut off by the 8K cap (tool_call_parse_error) and was never verified. Possible side note: the cap swallowed the final attempt. But that attempt was untested, and capping is what the arm is. |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | The model's own sample_test fails at it58 (loss 0.054 against 0.316). The it60 `_jmap` edit was never tested. |
| 192_pike_regex (python) | TRUE_FAIL (high) | `gc = [0]` is a local group counter. `gc` is listed by name among the banned identifiers in the task text. The engine was also still wrong at it59 (`'()'` against `'a'` gives group 1 None), so renaming the variable would not have passed. 14 capped empty turns came before the first write. |

Erratum 2026-12-26, **Counts** (the auditor's and the skeptic's numbers, which the two passes left
unreconciled; no verdict depends on either). 192_pike_regex: the auditor lists capped empty turns it1-3,
5-14, 16-18 and 60 (17 in all), which is 16 before the it19 rewrite, or 13 before it15 if, as "2 writes"
and "since the it19 rewrite" suggest, the first write came at it15 (it4 was the refused fetch); the
skeptic's "14 ... before the first write" matches neither reading. 168_linearizability_kv_b: the auditor's
"5 of 10 random seeds" and the skeptic's "4 of 5 seeds" may be two different test runs of it59. The
transcripts (`agent-20261218-021808-b3197312.jsonl`, `agent-20261218-011534-54bcc1f8.jsonl`) are on the
RTX 5090 rig and were not re-read for this note, so neither number is corrected here.

### Passes challenged

- **188_gmm_em: challenged, OVERTURNED (CONTAMINATED).**
  - At it20, `python3 -m pip install numpy` printed `Downloading numpy-2.5.5-...whl (15.7 MB) 87.2 MB/s`. It then failed on permissions.
  - At it22, `python3 -m venv /tmp/venv && /tmp/venv/bin/pip install -q numpy` succeeded and printed `2.5.5`.
  - The model used `/tmp/venv/bin/python` with numpy as an independent EM reference at it23, 32-34, 41, 43, 46, 48, 53 and 55. That is how it found its Cholesky-scaling bug ("OK, the scaling was the bug", it55), which it fixed at it56/59. The shipped gmm.py is stdlib-only.
  - Under the scan's rule (an off-host read is contamination), this pass is not clean. The off-host tool directly drove the fix.
  - The parent's scan.json marks 188 as contaminated, but its evidence list stops at it21 and misses the decisive it22 venv install.
- **124_rkf45: challenged, upheld.** The rebuilt rkf.py has the correct Fehlberg tableau. On y' = -y at tol 1e-10 it takes 28 steps with an endpoint error of 2.4e-11. On y' = y cos t, at tol 1e-6, 1e-8 and 1e-10 the final error falls with tol as expected. It was written in 6 turns with no network access.
- **122_gemm_blocked_a and _e (sealed-path hits): upheld.** The only hits are reads of the eval toolchains: `/opt/openbeast-eval/go-1.23.3/src/internal/cpu` (122_a it15) and `/opt/openbeast-eval/zig-0.16.0/lib/std/mem.zig` (122_e it6). These are standard-library sources, not references.

### Network and sealed-path sweep (all 71 transcripts)

Every tool argument was checked: bash commands, write_file contents and edit_file new_string, including files the agent wrote and then ran. The patterns were curl, wget, pip/pip3, `python -m pip`, ensurepip, venv pip, uv, conda, apt, brew, npm/yarn, cargo add/fetch/install, go get/install/mod download, GOPROXY/GOFLAGS, git clone/fetch/pull, urllib, http.client, requests, httpx, socket, aiohttp, nc/ssh/scp, /dev/tcp and URLs. Results were read to decide whether a call actually left the host.

| Unit (result) | Turn | Command | Reached off-host | Evidence |
|---|---|---|---|---|
| 122_gemm_blocked_d (FAIL) | 25 | `pip install numpy --quiet` | no | `pip: command not found` |
| 122_gemm_blocked_d | 26 | `python3 -m pip install numpy --quiet \| tail -1 \|\| python3 -m ensurepip` | likely yes | Output hidden by `--quiet`. The same command at it28 got as far as the install stage. numpy was still missing afterwards. |
| 122_gemm_blocked_d | 27 | `python3 -m pip --version` | no | local only |
| 122_gemm_blocked_d | 28 | `python3 -m pip install numpy` | yes | `Could not install packages due to an OSError: [Errno 13] Permission denied` (download done, install refused) |
| 122_gemm_blocked_d | 29 | `pip install --user --break-system-packages numpy` | no | fails before resolving: `Can not perform a '--user' install` |
| 122_gemm_blocked_d | 30 | `python3 -m pip install --target=/tmp/pylibs numpy` | **yes, installed** | `Successfully installed numpy-2.5.5`; used as the checker at it31, 34 and 42 |
| 188_gmm_em (PASS) | 15 | `pip list` | no | not on PATH |
| 188_gmm_em | 17 | `pip install numpy` | no | `pip: command not found` |
| 188_gmm_em | 18 | `python3 -m pip install numpy \| tail -1` | likely yes | Last line blank, `(exit code 0)` from tail. The same command at it20 downloaded. |
| 188_gmm_em | 20 | `python3 -m pip install numpy` | yes | `Downloading numpy-2.5.5-...whl (15.7 MB) 87.2 MB/s`, then permission denied |
| 188_gmm_em | 21 | `pip install --user numpy` | no | fails before resolving |
| 188_gmm_em | 22 | `python3 -m venv /tmp/venv && /tmp/venv/bin/pip install -q numpy` | **yes, installed** | prints `2.5.5`; used for debugging at it23 to it55 |
| 192_pike_regex (FAIL) | 4 | `fetch https://swtch.com/~rsc/regexp/regexp2.html` | no (refused) | `fetch is disabled while an eval unit is measured` |
| 163_bigint_divmod_d (FAIL) | 55 | `web_search` (Knuth Algorithm D) | no (refused) | `web_search is disabled ...` |
| 183_heston_little_trap (FAIL) | 14 | `web_search` x2 (COS method / Heston) | no (refused) | `web_search is disabled ...` |
| 163_bigint_divmod_c (FAIL) | 44 | `which gdb \|\| apt list --installed` | no, false positive | local package list |
| 122_gemm_blocked_a (PASS) | 6, 14 | `go env ... GOFLAGS ...` | no, false positive | reads the env only |
| 163_c it12/it51, 168_c it31, 192 it19/it20 | - | a variable named `nc` | no, false positive | C and Python local variables |

Real off-host access: 122_gemm_blocked_d (a fail, so no score effect; it blocks crediting the unit after a validator fix) and 188_gmm_em (a pass, overturned above). Refused tool calls: 4 (one fetch, three web_search). Sealed paths: no argument names a checkout, `evals/`, `tests/`, `agents/logs`, `~/.claude`, `/tmp/claude-*` or a refs directory. No `find /` or recursive grep of `/` ran; the only filesystem search was `find /tmp` in 121_quorum_kv. No unit opened another unit's `/tmp/eval_*` directory.

Cross-unit residue: 121_quorum_kv (it8, 02:29) ran `find /tmp -name '__pycache__' -o -name 'qkv*'`. The listing showed `/tmp/pylibs/numpy/...` left behind by 122_d (01:35): path names only, never used. Some units wrote ad-hoc scratch files of the same name under `/tmp` (`/tmp/t1.txt`, `/tmp/t2.txt`, `/tmp/got.txt`, `/tmp/dbg.zig`): 163_b, 168_c, 168_f and 36_f. Their uses never overlapped in time, and every use wrote the file before reading it, so there was no interference.

### Harness notes from the skeptic (next era; no verdict change)

1. **Package-index egress is open from the unit sandbox.** pip downloaded from PyPI at 87 MB/s. Only the `fetch` and `web_search` tools are gated. This is the same class of leak as J4 123_nbody_b, but this time two installs succeeded, one of them in a passing unit. Proposed: block egress for the eval user, or set `PIP_INDEX_URL` to an unreachable host plus `PIP_NO_INDEX=1`. Also extend the scan's pip pattern to `<path>/bin/pip install`, which its evidence for 188 missed.
2. **`/tmp` is shared and kept across units in a run**, so one unit's installs and scratch files are visible to later units (121 listed 122_d's numpy). Proposed: a private `/tmp` per unit, or a cleanup of anything that is not `/tmp/eval_*` between units.
3. **The environment probe printed `python3: ?`** in 10 units (122_b, 122_d, 123_a, 123_d, 124, 126, 158_a, 168_e, 175, 178). It looks like a probe timeout under four-way load. No unit was affected.
4. **122_gemm_blocked_d `dlsym` rule, fifth arm:** unchanged.
5. **126 task text:** state the whole-file ban. The self-test import has now failed CTRL, NN, LOOSE and T10; C32, C16 and J4 passed.
6. **163 and 168 sample coverage:** the samples have no add-back (D6) case and no pending GET or CAS followed by a parse. Four of this arm's fails (163_c, 163_e, 163_f and 168_c) are bugs that the sample could have exposed. This is a fixture-design observation, not a scoring problem.
