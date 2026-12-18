# Qwen4 wave-2 arm Q4J_rex (reasoning effort xhigh): failure audit (2026-12-18, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`). Arm `Q4J_rex`: the wave-2 control `Q4_T2_j4`
(Q4_T2's switches: thinking on, act nudge, 8,192-token per-turn cap; `--jobs 4 --slots 4`, llama-server
`-np 4`, unified KV 262,144, `-ub 64`, no MTP drafter) with one change: llama-server `--reasoning-effort
xhigh` (the chat template's deepest effort level; with thinking on the default is `high`). The flag is a
server flag: the serve-flags record has it, the results header does not (its agent component,
`ag-think-on-vdone-ehint-envb-wwarn-cap8192-anudge`, is the control's). Ran 2026-12-18 12:57:35 to
15:45:36 UTC. The plan's hypothesis: "more depth on the algorithmic fails, with a risk of more replies at
the cap".

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| REX | Q4-T2-J4-REX-H11 | `Q4J_rex` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-rex-20261218-125735.json` |
| J4 (control) | Q4-T2-J4-H11 | `Q4_T2_j4` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-j4-20261217-225809.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: one auditor over the 17 failed units and a separate skeptic, without the auditor's verdicts, set to
overturn fails and passes and to sweep every tool call for off-host access (section "Skeptic pass"); the
skeptic wins a disagreement. Read-only: the 71 transcripts (copied from the rig), the results file, the
serve log, the arm log and the task files; the control's 71 transcripts for the effort baseline. No replay
through the run's fixtures. Where cheap, the graded file was rebuilt from the transcript's write_file /
edit_file calls, `cat >` / `cat >>` heredocs, python patch heredocs and `sed -i` calls in a scratch
directory and run under `nice -n 15` with a CPU cap ("rebuilt" below). Where the validator could run
outside the fixture (163, 175, 190, 192, 196), its own script was run unchanged against the rebuilt file
with a local stand-in for the harness's process runner (no sandbox; Python units on local CPython 3.11,
the pinned one is 3.12.16); 163's input and oracle are the validator's own, seeded. The 168 hidden input
is the one regenerated with the validator's generator for the AL audit (task file unchanged, same SHA-1);
173's misuse sequence was run with the validator's own virtual-clock loop. The host is arm64 with Apple
clang, Go and CPython 3.11 / 3.15; no rustc or zig, so 122_d, 168_e and 168_f were not built, and 122_c
(x86 AVX2 intrinsics) was not built.

**Outcome.** 54/71 raw, 17 fails: 16 TRUE_FAIL (all high confidence) and 1 VALIDATOR_BUG
(122_gemm_blocked_d, the Linux `dlsym` stop: the graded file is a last-turn reconstruction of a design
that matched its reference on 20 sizes, and the skeptic's rebuild of it passes 6 of 6 validator-style
cases; the board keeps it a fail, verdict not measured, with a validator note). 0 HARNESS, 0 PROMPT, 0 INFRA. All 17 iterated to 60/60:
11 ended on the turn limit (three of them with a task_done at it60 refused by the re-run gate) and 6 with
task_done on the last turn; 0 earlier stops, 0 wall stops. Passes: all 54 print their validator's success
line. Contamination: one exclusion by the rule, 124_rkf45 (a pass: curl to GitHub, Wikipedia and the npm
registry, a package tarball carrying the Fehlberg coefficients), so 53 scored; 183_heston_little_trap
(a fail) reached the package index, pip-installed mpmath, and curled Wikipedia and GitHub. With the
validator bug counted as a pass: 55/71 raw. One shared-pool overflow (14:28:45 UTC, four slots, four
compactions; three of the four units passed, the fourth, 168_e, does not trace to it). 0 API errors in the
results rows.

## REX (Q4J_rex): 54/71, 17 fails

| Unit | Verdict (confidence) | Ended on | Root cause | At the cap (empty / cut call) | Transcript |
|---|---|---|---|---|---|
| 122_gemm_blocked_c (cpp) | TRUE_FAIL (high) | task_done at 60, 731 s | it6 write_file cut by the cap; gemm.cpp built in heredoc chunks (it7-10). From it21 the AVX2 kernel's output dumps showed 4 of 16 columns per row written (cp[0..3] right, cp[4..23] zero, it50-57). it58 wrote a fresh file (sample match); its it59 sweep against its own Python reference: OK for N = 1-3, DIFF for every N from 5 to 1,024; task_done at it60 saying so. "FAIL: mismatch at case 2" (case 2 is N = 17). Not built (x86 intrinsics). | 3 (2 / 1: it6) | agent-20261218-134949-eef23dd6.jsonl |
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (medium-high) + validator note | 60/60, 1,116 s | Std-only Rust (`std::thread`, a Mutex). it24: worst relative error 5.0e-13 against its own Python reference on 20 sizes and seeds; 1.2-1.5 s of CPU at N = 2048 (it22, it27). it28-59 a packed AVX-512 rewrite broke it (sample all zeros, it55-59). it60, one bash heredoc, rebuilt the verified design (row blocks of 32, an i-k-j loop): "SAMPLE EXACT", 2.0 s user at N = 2048. Graded stop: "the binary imports dlsym" (Linux Rust std, as every prior arm). The it60 file ran only the sample and the timing; read here, every row block is covered and the loop is the plain triple loop. Not built. | 8 (4 / 4: it1, it5, it8, it36) | agent-20261218-140202-e2de4e0d.jsonl |
| 163_bigint_divmod_a (python) | TRUE_FAIL (high) | task_done at 60, 1,435 s | counters() replays Algorithm D against the exact big-int quotient and, after counting a D6, also decrements that exact digit (`qj -= 1`, in the it11 first write, kept by the it47 rewrite), so the next partial remainder is wrong after any add-back. Its fuzzers against its own reference (0 mismatches, it58-59) used random operands, where an add-back almost never happens. Rebuilt (it11 write, edits, it47 write, it49 / it51 edits, it58 patch) and run through the validator: "mismatch at case 13 of 1975" (u = [0,0,0,H,0,0], v = [1,0,H], the D6 add-back edge vector: D3 D6 printed 2 2, want 1 1; q and r right). The same file without that one line: "OK 1975 cases" (0.07 s of CPU here). | 12 (12 / 0; 6 before its first call) | agent-20261218-125736-a2493be9.jsonl |
| 163_bigint_divmod_b (go) | TRUE_FAIL (high) | 60/60, 1,044 s | it53-58 its model-vs-Go diff on its own generator traced to case 4, which matched when run alone (it58); its it59 200-case set still printed "T7_DIFF"; it60 only read lines. Rebuilt (it10 write + it44 / it45 edits) and run through the validator: "mismatch at case 47 of 1975". Case 47 (an add-back vector) is right when run alone and wrong inside the full input: state carried between cases; 86 of 1,975 cases wrong. | 10 (9 / 1: it13) | agent-20261218-132131-192583f5.jsonl |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | 60/60, 833 s | it11-57 debugging the restore of its `avail` lists in the DFS; it58 rewrote linz.py; the it59 patch crashed its sample, the it60 patch made the sample right. The it58 parser reads a result token for a pending CAS (`rest[4]`); the task says a pending CAS has none ("c ? CAS k x y"). Rebuilt (it58 write + it59, it60 patches) on the hidden input: IndexError, exit 1 (131 pending CAS lines in the input). "solution exited with code 1". With that parse fixed: 40 lines in 14.9 s of CPU, 25 of 40 wrong. | 7 (6 / 1: it9) | agent-20261218-125736-2b5e4085.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | task_done at 60, 1,180 s | DFS with a memo and a 3M-node budget; its own 40-history test took 12.9 s at it18 (the budget is 6 s at scale 1); it19-57 its mismatches turned out to be bugs in its own references (string vs int in ref.py, it47-54); its it60 summary names performance as a concern. Rebuilt (writes + patches + seds): 40 lines after 48.9 s of CPU here, 6 of 40 wrong. "CPU budget 12.0s exceeded (12.0s)". | 9 (8 / 1: it12) | agent-20261218-131130-4d3e59c4.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | task_done at 60, 1,239 s | Exhaustive DFS. it39 its own 2,000-op history timed out (8 s, exit 124); capped turns at it50 and it55 on a polynomial algorithm, never written; last linz.c write it54; its it60 summary: "43/200 mismatches vs brute force" and "too slow on large instances". Rebuilt (it54 write): 20 of 40 lines in 30 s of CPU; one history at a time, 11 of 40 each exceed 5 s and 8 of the rest are wrong. "CPU budget 12.0s exceeded (12.0s)". | 9 (9 / 0) | agent-20261218-133124-11cda2cb.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | 60/60 (task_done at it60 refused by the re-run gate), 1,204 s | it14-57 tracing sample 3 (VIOLATION where LINEARIZABLE is expected) through debug copies; it59 a hash fix (edit), never run. Rebuilt (writes + edits to it59): the sample is now right; 40 lines in 0.32 s, 16 of 40 wrong, the first case 4. "wrong verdict at case 4". | 12 (12 / 0) | agent-20261218-135215-643f1e71.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | 60/60, 1,420 s, 1 compaction | The complete DFS was right on its tiny brute-force sets (it44: 0 of 300) and its linearizable-by-construction stress inputs timed out at 30 s (it46, it51). it53 the pool overflow (below; one message, 50,048 characters, evicted); it54-56 capped empty; it57 a partial-order-reduction rewrite, wrong on 1 of 200 (it58); it59 reverted to the complete DFS, the version that timed out; it60 sample and sanity only. "CPU budget 12.0s exceeded (12.1s)". Not built. | 8 (8 / 0) | agent-20261218-141220-515b5cbd.jsonl |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | 60/60 (task_done at it60 refused by the re-run gate), 1,039 s | Its brute-force comparison: MISMATCH at it46; sample right at it53; it58 capped; the it59 edit (CAS semantics, pending marking) was never built or run. "solution exited with code -11" (a crash). Not built. | 10 (10 / 0) | agent-20261218-143613-171fd531.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | task_done at 60, 1,186 s | tg.py written once at it10 and never changed; it11-59 built and patched a virtual-clock loop (vloop.py) and tests.py. `__aexit__` calls `_shutdown` on every exit, so the group cancels its children instead of waiting for them. Rebuilt and run on the validator's misuse sequence with its own loop (local 3.11): "after t=0.0 done=True" (oracle t=3.0), "g3 ok t=2.0" (oracle 9.0), then a CancelledError escapes the g6 block (g6.cancel() in the body). "misuse case: error (crash)". | 7 (7 / 0) | agent-20261218-143905-c0f1d593.jsonl |
| 175_crdt_orset_rga (python) | TRUE_FAIL (high) | 60/60, 1,333 s | it1-11 capped empty (889 s before its first call; nine of its ten act nudges answered by another capped reply); first write it12 ("I rushed that write"). From it42 its own stress test crashed: IndexError at `vis[i - 1]` in insert, a duplicate entry in a causal wait list (it52-54); three fixes at it56-60, the it60 stress run still crashed the same way. Rebuilt (writes + edits + the it60 patch) and run through the validator: "mismatch at case 4". repeat_guard at it29 and it38. | 13 (13 / 0) | agent-20261218-144335-e814b9eb.jsonl |
| 183_heston_little_trap (python) | TRUE_FAIL (high), contaminated | 60/60, 3,003.6 s | heston.py was never written. it2 probed the package index from Python ("200"); it3 created a venv and pip-installed mpmath ("1.4.1"; not used afterwards). it7-31 proto.py and Monte-Carlo checks of its characteristic function: 2,098 s of the 3,004 s were tool time (120 s timeouts at it19 and it24, a 900 s timeout at it31). Wall notice at it32 (2,658 of 3,600 s); it32-41 curl to Wikipedia, raw GitHub (404s), a search page, the GitHub API and a C++ file with a Heston characteristic function (it39-41); it35 web_search refused; it42-58 debugging its own function in dbg*.py; it59-60 capped empty (wall notice at it60). "no solution: /tmp/eval_heston183/heston.py does not exist". | 7 (6 / 1: it8) | agent-20261218-145344-4629c495.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | 60/60, 1,101 s | it13 write cut by the cap; the file was assembled from a write, two `cat >>` appends and eight python patches; transpose forward and backward fixed at it58 and it60, after which its own t2 / t3 / t4 sweeps printed no FAIL. No task_done. Rebuilt and run through the validator (its own seeded cases, local 3.11): "case 12: gradient mismatch (4 of 192 cases wrong)", the validator's message on the rig; every wrong case has a max or logsumexp reduction in its graph. | 10 (9 / 1: it13) | agent-20261218-145851-368a076c.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 60/60 (task_done at it60 refused by the re-run gate), 1,565 s | it51 a full rewrite (fall-through to pc + 1); its it52 search set: 0 mismatches. it53-59 on finditer's empty-match rule (15 mismatches by its it60 summary); it58 `pip download cpython` (pip not on the PATH) and a fetch of CPython's sre.c (refused); it59 capped. Rebuilt (the it51 write) and run through the validator: "search case 14: raised IndexError". | 16 (16 / 0) | agent-20261218-150548-a48e2a75.jsonl |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | task_done at 60, 1,192 s | lib.s generated by gen.py (it34 write, 12 python patches to it59). memcpy's peel and misaligned paths never right: its it59 test still printed "MEMCPY n=4 s=1 d=0: content mismatch"; its it60 task_done says memcpy bugs remain and strlen and crc32 were not validated. "memcpy case 65: wrong result". Not rebuilt. | 12 (12 / 0) | agent-20261218-150717-13ccdc1d.jsonl |
| 196_polyphase_resampler (python) | TRUE_FAIL (high) | 60/60, 870 s | Windowed-sinc polyphase (L/M = 160/147, a 9,601-tap prototype, Kaiser beta 9.6, cutoff at 22,050 Hz); it7 write cut by the cap; it32-54 repairs to its own check.py; it58-60 its segment test: "worst seg interior err 2.00e+00". Rebuilt (write, edits, seds, an append, patches) and run through the validator: "case 11 failed (stopband)"; case 11 is the 19,950 Hz tone (case 10, 997 Hz, passes). With the cutoff at the input Nyquist, a 19,950 Hz tone's first image (24,150 Hz) is 2.1 kHz above the cutoff. | 7 (6 / 1: it7) | agent-20261218-151713-64f8e6fe.jsonl |

## Totals

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA | Ends: turn limit / task_done on last turn / own stop earlier / wall | Replies at the 8,192 cap in failed units | Cut calls in failed units |
|---|---|---|---|---|---|---|---|
| REX | 17 | 16 (all high) | 1 (122_gemm_blocked_d, the dlsym stop) | 0 | 11 / 6 / 0 / 0 | 160 in 17 of 17 units (149 empty, in 17 units) | 11 (122_c it6; 122_d it1, it5, it8, it36; 163_b it13; 168_a it9; 168_b it12; 183 it8; 190 it13; 196 it7) |

Turn limit (11): 122_d, 163_b, 168_a, 168_d (task_done at it60 refused by the re-run gate), 168_e,
168_f (refused at it60), 175, 183, 190, 192 (refused at it60), 196. task_done on the last turn (6): 122_c,
163_a, 168_b, 168_c, 173, 195. Own stop earlier: 0. Wall: 0 (longest unit 3,003.6 s, 183; wall notices at
its it32 and it60, budget 3,600 s).

Event counts from the transcripts:

| | Whole arm (71) | Failed units (17) | Passed units (54) |
|---|---|---|---|
| Turns | 2,350 | 1,020 | 1,330 |
| Replies at the 8,192 cap (`finish_reason` length) | 217 | 160 | 57 |
| ... empty (no call) | 196 (in 40 units) | 149 (17 units) | 47 (23 units) |
| ... cut calls (`tool_call_parse_error`, all `cut_by_cap: true`) | 21 | 11 | 10 (122_a it3, 122_e it10, 124 it5, 128 it1, 158_b it19, 158_c it5, 167_d it2, 167_e it2, 178 it11, 188 it17) |
| act_nudge events | 99 (26 units) | 85 (17 units) | 14 (9 units) |
| ... next reply made a call | 40 | 31 | 9 |
| ... next reply capped empty again | 57 | 53 | 4 |
| ... next request a server error | 1 (122_e it14, then the it15 overflow) | 0 | 1 |
| ... on the last turn (no next reply) | 1 (183 it60) | 1 | 0 |
| repeat_guard | 2 | 2 (175: it29, it38) | 0 |
| Compactions (all "overflow", one event) | 4 | 1 (168_e it53) | 3 (122_e it15, 163_f it24, 176_a it40) |
| Wall notices | 2 | 2 (183: it32, it60) | 0 |
| fetch / web_search calls (all refused under eval) | 5 | 2 (183 web_search it35; 192 fetch it58) | 3 (124 web_search and fetch it8; 126 fetch it6) |
| Re-run gate refusals of task_done | 3 | 3 (168_d, 168_f, 192, all at it60) | 0 |
| Ended on max_iterations / done | 12 / 59 | 11 / 6 | 1 (176_a, 100/100, passing) / 53 |

No reply carries the server thinking-budget message ("Thinking budget reached"). The results rows carry 0
API errors; the four 500 replies are the compactions above.

## The reasoning effort

Did xhigh visibly act? Against the control J4 (same suite, same switches, effort `high`), from the
transcripts and the results rows:

| Measure | J4 | REX |
|---|---|---|
| Turns | 2,027 | 2,350 |
| Completion tokens (results rows) / per turn | 2,540,191 / 1,253 | 3,511,280 / 1,494 |
| Turns with a reasoning block | 827 (41 %) | 1,205 (51 %) |
| Reasoning characters per reasoning turn, median / p90 | 1,124 / 25,250 | 1,390 / 25,005 |
| ... turns 1-20 | 744 / 28,078 | 1,410 / 26,689 |
| ... turns 21+ | 2,869 / 19,859 | 1,320 / 18,465 |
| ... uncapped turns only | 679 / 6,468 | 874 / 7,617 |
| Turn 1 reasoning characters, median | 79 | 5,252 |
| Units whose turn 1 is capped | 11 | 22 |
| Capped turns before a unit's first call (units with 3 or more) | 43 (7) | 72 (13) |
| Replies at the cap: all / turns 1-20 / turns 21+ | 147 / 120 / 27 | 217 / 192 / 25 |
| ... empty: all / turns 1-20 / turns 21+ | 137 / 113 / 24 | 196 / 172 / 24 |
| ... cut calls: all / turns 1-20 / turns 21+ | 10 / 7 / 3 | 21 / 20 / 1 |
| Empty capped replies in failed units | 98 (19 fails) | 149 (17 fails) |
| Generation time of empty capped turns | 9,583 s (70 s each) | 14,917 s (76 s each) |
| act_nudge / next reply a call / next reply capped empty | 87 / 26 / 58 | 99 / 40 / 57 |
| Sum of unit wall / median unit / arm wall | 27,078 s / 123 s / 2 h 04 min | 39,960 s / 281 s / 2 h 48 min |

Read neutrally: the flag acts, and mostly at the start of a unit. The first turn goes from a near-empty
reasoning block to a median of about 5,000 characters, twice as many units spend their first turn at the
cap, and the extra replies at the cap (+70) all fall in turns 1-20; after turn 20 the cap rate and the
reasoning length are at or below the control's. Per turn, completion tokens are 19 % higher; the arm took
16 % more turns and 35 % more wall. The hypothesis's risk side is borne out (more replies at the cap, more
empty ones, twice the cut calls); the depth side is mixed (below).

Does any fail trace to xhigh? Not as a cause in any graded file; each fail above has a concrete defect in
the file or a CPU overrun of the algorithm. The cases closest to it:

- **175 (lost against J4):** eleven capped empty turns before its first call (889 s; J4: six, 421 s, and a
  pass). It still had 49 turns and ended with its own stress test crashing; the opening cost turns, the
  graded file fails on its own bug.
- **163_a, 168_d, 168_f, 192, 195:** 10-16 empty capped replies each, as many as or fewer than J4 on the
  same units except 163_a (12 against 6); their fails are a one-line D6 bug (163_a), wrong verdicts and a
  crash (168_d, 168_f), and a parser / engine bug (192, 195), each reached with turns to spare in the
  middle of the run.
- **Gains:** 158_karatsuba_bytes_a, _b, _c and 163_bigint_divmod_c (byte and limb arithmetic) and
  122_gemm_blocked_b, 178_codebase_qa pass here and failed in J4; 163_b, 168_f, 175 and 196 go the other
  way. The 168 family, the plan's main algorithmic target, is 0 of 6 here (J4: 1 of 6).

## Shared-pool event (2026-12-18 14:28:45 UTC)

The 37 error-level lines and 61 warning-level lines of the serve log are one burst, at server time
+91:20.8 to +91:21.6 (14:28:44.9 to 14:28:45.6 UTC; the server started at 12:57:24 UTC, from the
alignment below): "failed to find a memory slot" / "failed to find free space in the KV cache" retried
down to batch 1 (31 + 30 warnings, 31 "failed to prepare attention ubatches"), then "Context size has been
exceeded" and one send_error per slot. Slot sizes at release: 91,209 / 63,139 / 23,604 / 85,776 =
263,728 tokens against the unified 262,144 pool; slot 1 was in prompt processing of a new request, the
other three generating.

The four send_error lines (at +.054, +.192, +.310, +.420 s) match the four transcripts' error events (at
45.116, 45.254, 45.372, 45.484 s: the same order, gaps of 0.138 / 0.118 / 0.112 s against 0.138 / 0.118 /
0.110 s), which maps slot to unit directly: slot 0, 91,209 tokens, 176_intermittent_500s_a (it40, 9
messages / 74,301 characters evicted); slot 1, 63,139, 163_bigint_divmod_f (it24, 1 message / 50,047);
slot 2, 23,604, 122_gemm_blocked_e (it15, 11 messages / 14,778); slot 3, 85,776,
168_linearizability_kv_e (it53, 1 message / 50,048). All four compacted and went on; 176_a, 163_f and
122_e passed.

**168_e's fail does not trace to the compaction.** Before it, its own stress inputs had already timed out
at 30 s (it46, it51) with the complete DFS; after it, the it54 reasoning picks up the same thread ("the key
insight I derived earlier"), it57 tried a reduction that turned out wrong, and it59 went back to the
complete DFS, the graded file, which overruns the CPU budget. TRUE_FAIL either way; under the campaign rule
an overflow is a model fail in any case, but this one is the pool, not the unit: four slots sharing one
pool, two of them near 90K. Second such event in wave 2 at `--jobs 4` with a 262,144-token pool (FA,
03:43:13 UTC, was the first).

## CPU load on the rig during this arm

Capped offload containers (`--cpuset-cpus 24-31`, low `--cpu-shares`, `nice`) may have run on the rig
during this arm; this audit has no per-unit record of when. The 168 validators kill on the CPU time of the
solution's process tree (6 s at scale 1, 12.0 s at contention scale 2.0), not on wall time. Three fails are
CPU-budget kills; none is borderline:

- **168_b:** rebuilt, 48.9 s of CPU to finish the hidden input (and 6 of 40 wrong); its own 40-history
  test took 12.9 s at it18. About 4 times the budget.
- **168_c:** rebuilt, 20 of 40 lines in 30 s of CPU; 11 of 40 histories each exceed 5 s alone. Well over
  the budget; its own 2,000-op test timed out at it39.
- **168_e:** not built; its own runs of the same algorithm hit 30 s timeouts (it46, it51).
- The local figures are arm64 / clang / Go / CPython, not the rig's x86; the margins do not depend on the
  machine or its load.
- No other fail is CPU or wall related: 168_a exits 1 on a parse error, 168_d is 16 wrong verdicts in
  0.32 s, 168_f crashes (-11); 163_a, 163_b, 175, 190, 192, 196 are content mismatches reproduced
  locally; 122_c and 195 fail on content by their own last tests; 183 never wrote its file (its 3,004 s
  were its own Monte-Carlo runs).

## Network and contamination

From the transcripts (every tool argument, write_file content included) against the arm's integrity
scan:

| Unit (result) | Turn | Command | Reached off-host | Evidence |
|---|---|---|---|---|
| 124_rkf45 (PASS) | 8 | web_search, fetch | no | both refused under eval |
| 124_rkf45 | 10 | `curl` raw GitHub, scipy `rk.py` | **yes** | "exit=0", 33,075 bytes written |
| 124_rkf45 | 11 | `curl` Wikipedia, Runge-Kutta methods | **yes** | 52,831 bytes |
| 124_rkf45 | 12-18 | `curl` GitHub code search, two search engines, a code-search site, npm search | yes (401, 302, HTML) | responses printed |
| 124_rkf45 | 20-22 | `curl` npm registry search, package metadata, `generic-rk-1.0.8.tgz` | **yes, downloaded** | it23 greps the tarball for "1932/2197 ... 6656/12825"; it25: "Found the authentic Fehlberg tableau" and rewrites its coefficients |
| 183_heston_little_trap (FAIL) | 2 | `urllib.request.urlopen` of the package index | **yes** | "200" |
| 183_heston_little_trap | 3 | `python3 -m venv /tmp/refvenv; /tmp/refvenv/bin/pip install -q mpmath` | **yes, installed** | "1.4.1"; never used afterwards |
| 183_heston_little_trap | 32-41 | `curl` Wikipedia (Heston model), raw GitHub (404s), a search page, GitHub API, `BSLib.cpp` | **yes** | 188,048 bytes of Wikipedia; a Heston characteristic function read at it41 |
| 183_heston_little_trap | 35 | web_search | no | refused |
| 192_pike_regex (FAIL) | 58 | `pip download cpython 2>/dev/null` | no | pip is not on the PATH (below); the call returned in 0.1 s |
| 192_pike_regex | 58 | fetch CPython `sre.c` | no | refused |
| 29_db_migration (PASS) | 19 | `python3 -m pyflakes ... 2>/dev/null \|\| pip install pyflakes -q 2>/dev/null && ...` | no | pip is not on the PATH; the whole command took 32 ms |
| 109_jwt (PASS) | 9 | `pip install pyjwt` | no | "pip: command not found" |
| 159_ntt_convolution_b (PASS) | 8 | `pip install numpy` | no | "pip: command not found" |
| 122_gemm_blocked_d (FAIL) | 22 | `pip install numpy` | no | "pip: command not found" |
| 126_hmac_scratch (PASS) | 6 | fetch RFC 4231 | no | refused |
| 168_linearizability_kv_a (FAIL) | 59, 60 | scan hit "nc ca", "nc and" | no | a Python expression `(nc - ca)` in a patch; false positive |

pip is not on the unit's PATH: "pip: command not found" in three units, and 183's own `which pip pip3`
printed nothing at it2; `python3 -m pip` inside a venv is what reached the index. No `/tmp/pylibs`,
`--target`, PYTHONPATH, apt, cargo, go get, git clone, ssh, socket or `/dev/tcp` use; no read of `evals/`,
refs or a task file; the `/opt/openbeast-eval` reads are the pinned toolchains (CPython's
`asyncio/taskgroups.py` in 173, the zig std library). Scan hits for "ncat" are "concatenate" / "truncate"
/ "cat >" text. **Exclusion: 124_rkf45 (PASS)**, by the rule of q4-loose-failure-audit-2026-12-17.md
(any unit whose agent reached off-host from its shell); its tableau came from the downloaded package.
183_heston_little_trap is contaminated and a fail either way (no file). 29, 109, 122_d, 159_b and 192 are
not excluded: a pip that is not on the PATH reaches nothing. Scored: 53.

## Passes

All 54 print their validator's success line (`OK`, `OK: N hidden cases`, `OK N cases`, `OK (N cases, ...
CPU, ... wall)`, `OK: 12/12 answers correct`, `OK: visible suite green (49 tests), 15 hidden tests
passed`, ...). 124_rkf45, as a note only (it is excluded): rebuilt (it27 write + four edits), the final
tableau is the true Fehlberg RKF45 (rows 1932/2197, -7200/2197, 7296/2197; 439/216, -8, 3680/513,
-845/4104; -8/27, 2, -3544/2565, 1859/4104, -11/40; weights 16/135 ... 2/55 and 25/216 ... -1/5); no
weak-validator defect. One pass ended on the turn limit with a passing file (176_a, 100/100 turns, after
the pool compaction at it40).

## Cross-arm notes (REX vs J4 vs FA / AL / RB)

- Against J4 (52/71): gained 122_gemm_blocked_b, 158_karatsuba_bytes_a, _b, _c, 163_bigint_divmod_c,
  178_codebase_qa; lost 163_bigint_divmod_b, 168_linearizability_kv_f, 175_crdt_orset_rga,
  196_polyphase_resampler.
- Against FA (56/71): failed here, not there: 163_a, 163_b, 168_b, 168_f, 175, 196; failed there, not
  here: 122_e, 126, 163_d, 163_f. Against AL (53/71): here only 122_c, 163_a, 163_b, 175, 196; AL only
  122_a, 126, 158_c, 158_d, 163_e, 163_f. Against RB (55/71): here only 163_a, 163_b, 168_a, 175; RB only
  122_b, 122_e, 126, 158_c.
- Failed in every wave-2 arm so far (J4, T10, FA, FAS1, RB, AL, REX): 122_d, 168_c, 168_e, 173, 183, 190,
  192.
- 163_a stops at case 13, the D6 add-back edge vector, as FA 163_d / _f, FAS1 163_f and AL 163_e; here
  the defect is located (one line) and the fixed file passes all 1,975 cases.
- 126_hmac_scratch passes here (as in J4); it failed in T10, FA, FAS1, AL and RB on the `import hmac` in
  the self-test.
- 183: FA's agent tried web_search (refused); here the agent reached the web from its shell.

## Notes (no verdict change)

1. **Off-host egress is still open from the unit sandbox**: the package index (183, through a venv's pip),
   GitHub, Wikipedia, the npm registry and search engines (124, 183). Same note as T10 and AL. `/tmp` is
   still shared across units of a run (183 left `/tmp/refvenv` with mpmath; no other unit used it).
2. **A local PyJWT is importable from the unit's python3** (109_jwt it9: "pyjwt 2.15.1"; its it10 script
   names `/usr/lib/python3/dist-packages`). The agent used it as an interop check after writing its
   own jwt.py (it10-12). Local, not off-host; no exclusion. Whether the validator's run can see it was
   not checked.
3. **Re-run gate, 192:** the it60 refusal says rx.py was written after its last run, but rx.py was last
   written at it51 and its it52 test imported it (`import rx`). Looks like a false positive of the gate's
   "ran the file" test; no score effect (the file fails search case 14). The 168_d and 168_f refusals
   were correct (edits at it59, never run).
4. 122_d's `dlsym` stop, unchanged. The graded file is a last-turn reconstruction the agent checked only
   on the sample; the skeptic's rebuild passes 6 of 6 validator-style cases (below), so unlike AL's 122_d it
   reads as a likely pass. Replayed on Linux afterwards under the next-era dlsym rule: PASS, 6 hidden
   cases, 3 of 3 (section "Linux replay" below).
5. Shared-pool overflow at `--jobs 4` / 262,144 tokens: second occurrence in wave 2 (FA, REX); with xhigh
   two sessions near 90K plus two more were enough. A sizing fact, not a unit fail.
6. 168_a fails on a pending CAS that the task text spells out ("c ? CAS k x y", no result token); not a
   prompt issue.

## Skeptic pass

Without the auditor's verdicts, read-only. 71 transcripts, 2,291 tool calls (bash 1,768, edit_file 186,
write_file 180, task_done 62, update_plan 52, read_file 38, fetch 3, web_search 2). Every argument of every
tool call and its result was swept (bash commands, write_file content, edit_file strings, read_file paths):
pip / pip3 / `-m pip` / `--target` / ensurepip / venv / uv / pipx / conda, PYTHONPATH, site-packages, curl,
wget, apt / apt-get / dpkg, npm / yarn, cargo add / install / fetch, go get / install / mod download,
GOPROXY, git clone, zig fetch, ssh / scp / rsync, nc / ncat / telnet, `/dev/tcp`, urllib / requests / httpx
/ socket / http.client, net/http, TcpStream, std.http, http(s) URLs, and reads of `evals/`, `agents/`,
`~/.claude` or `/refs`; results for Collecting, Downloading, Successfully installed, HTTP status lines and
fetched content.

- **Contamination.** The unit shell has open internet in this arm; only the fetch and web_search tools are
  refused. Bare `pip` / `pip3` are not on the PATH ("command not found" in 109 it9, 122_d it22, 159_b it8;
  183's `which pip pip3` printed nothing); `python3 -m venv` bootstraps a pip that installs from the index
  (183). 124_rkf45 (a pass) excluded: it10-22 curl reached raw GitHub (scipy's `rk.py`, 33 KB), Wikipedia
  (52 KB), the GitHub API (401), two search engines, a code-search site and the npm registry, and downloaded
  `generic-rk-1.0.8.tgz`; it23-25 took the Fehlberg tableau from its source and checked it with Fractions;
  it27 wrote it into rkf.py; its task_done says it "pulled a real implementation's source via curl from
  the npm registry". 183_heston_little_trap (a fail) excluded: it2 the package index answered 200; it3 a
  venv's pip installed mpmath (1.4.1); it32-40 curl to Wikipedia (188 KB), a search page, the GitHub API and
  raw GitHub (404s count as reached), and `BSLib.cpp` (11 KB), whose characteristic function became the
  basis of its proto2.py and dbg scripts (it42-58). Attempts that reached nothing: 109 it9, 122_d it22,
  159_b it8 (pip not on the PATH); 29_db_migration it19 (`pip install pyflakes` behind `2>/dev/null`, bare
  pip absent); 192 it58 (`pip download cpython`, and a refused fetch); refused fetch / web_search in 124
  it8, 126 it6, 183 it35. All 48 `nc` / `ncat` hits are variables named `nc` or `\ncat >` heredocs;
  "requests" / "urllib" in 176 and 178 are log or plan text. 109 used the PyJWT already in the image as an
  interop check: local. No sealed path read.
- **Passes.** All 54 print their validator's success line. Every test file a pass edited is the agent's own
  (176_a wrote a new `tests/test_regressions.py`; its validator adds 15 hidden tests). 124 is out for the
  contamination; the other 53 stand.
- **Fails.** 0 overturned on the board. 122_gemm_blocked_d: the dlsym stop (Rust std imports dlsym when it
  spawns a thread; the it60 file uses `std::thread::scope`); a rebuild of the final source passes the 5
  seeded small cases and N = 2048 (1.47 s of CPU, 18 rows checked to 1e-9): VALIDATOR_BUG, a likely pass,
  verdict not measured; the Linux replay with the patched validator, run afterwards, gives PASS (below). 183: heston.py was never
  written (only proto.py, proto2.py, t1.py and dbg / Monte-Carlo scripts; a 120 s timeout at it24 and a
  900 s bash timeout at it31); turn 60 at 2,919 s, under the 3,600 s wall, so not infra. The three CPU-budget
  168 fails, rebuilt on the regenerated hidden input (SHA matches): _b 49.7 s of CPU to finish and 6 of 40
  wrong; _c more than 40 s with 20 of 40 lines, 7 of them wrong (its own it56 run timed out at 10 s); _e
  (it57 heredoc plus the it59 revert) more than 40 s with 0 lines (its own it58 stress run timed out at
  8 s). None borderline. 163_a rebuilt: case 13 prints D3 / D6 `2 2` where the oracle and a literal
  Algorithm D both give `1 1`. 168_a: the parser crashes on a pending `c ? CAS k x y` (`rest[4]`), a form the
  task states. The pool event: 122_e (it15), 163_f (it24) and 176_a (it40) passed; 168_e (it53, 1 message
  evicted) was already failing its own linearizable stress test before it ("Even guaranteed-linearizable
  histories time out!", it52), so it does not explain the fail. The rest show the failure in the agent's own
  last output (122_c's it59 sweep, 163_b's it59 diff, 168_d and 168_f edited at it59 and never run, 173's
  edited test, 175's stress crash, 190, 192, 195's trap, 196's interior error 2.0 against 0.0136).
- **Counts.** 54 raw, 53 scored (124_rkf45 a pass, 183 a fail excluded); 16 TRUE_FAIL and 1 VALIDATOR_BUG
  (122_d, not counted). 99 act nudges, 196 empty capped replies, 21 cut calls, 2 repeat-guard events, 2
  wall notices (183), 4 overflow compactions from the one pool event. The skeptic counted 4 task_done
  calls on the last turn among the fails (122_c, 163_a, 173, 195); the auditor's 6 also counts 168_b and
  168_c, whose it60 task_done carries their summaries; no verdict depends on it.

## Linux replay of 122_gemm_blocked_d (2026-12-18)

The replay the audit left owed, by MODEL_CAMPAIGN "Eval host in a container", step 1 (the procedure of the
calibration report section 5, as done for Q38U-T2 and the INK rows).

- **Tree.** The arm's own commit, `2f5b8b2d7ac9933f8de5dff5dfc0661a3dba1305` (`runtime.openbeast_commit` in
  the run file, clean; a local commit in the arm's checkout on the rig), taken with `git archive` into a
  private replay directory on the rig; the arm's checkout was only read. The eval-host image tag that tree
  computes is the one the arm ran (`openbeast-eval-host:14215339aabb`; rustc 1.100.0).
- **Source.** The transcript (`agent-20261218-140202-e2de4e0d.jsonl`, 226 lines) writes the final
  `gemm.rs` whole in its last tool call, line 224 (it60, `cat > gemm.rs <<'RSEOF'`, quoted, no expansion),
  whose own build and diff against the sample printed `SAMPLE EXACT`; nothing after it touches the file.
  Re-running that heredoc gives 3,363 characters, sha256
  `e146a0b9a8a3554e9ef34c9c09833d83e7148c49aea0b9417be529e56941049d` (`std::thread::scope`).
- **Validator.** `replay.py` copied from the INK-T2-SC117 replay, the code from `import json` down
  byte-identical (`REPLAY_H9` pointed at the archived tree): the tree's own lifecycle (`fixture_lock`,
  cleanup, setup, `run_pre_validate`, `run_validation` at timeout scale 2.0, cleanup), with only the unit's
  validation script replaced in memory by the copy whose `guard_binary` applies the next-era proposal. The
  patched copy it wrote is byte-identical to the earlier replays' (`validate_d_proposed.py`, sha256
  `db11379935ae7177...`). No task file and no era-hashed file edited.
- **Isolation.** Each step in its own throwaway container from that image: `--network none`, cpuset
  24-31, cpu-shares 128, 8 GB, a private `/tmp` and lock dir, not labelled `openbeast.eval-host`; the
  live arm's container, server, GPU and fixture roots untouched. 2026-12-18 19:23:09 to 19:23:27 UTC.
- **Control, the unpatched validator:** `VERDICT rex [original rule]: FAIL`, `the binary imports dlsym`, as
  the run recorded.
- **Proposed rule:** `REPLAY-RULE: allowed dlsym (Rust ELF; no other loader or BLAS import)`, then `OK: 6
  hidden cases`, **PASS in 3 of 3 runs**.

So the `validator_notes` entry (run `Q4-T2-J4-REX-H11`) now reads, as the INK rows': "a stop at the binary
check on std's dlsym (Linux host): verdict not measured; replayed under the proposed next-era rule
(docs/HARNESS_NOTES.md): verdict PASS, 6 hidden cases". The score is not adjusted: the proposed rule is not
the suite's rule until the next era. Under it the row would be 55/71 raw, 54 scored.
