# Qwen4 wave-2 arm Q4J_fa (forced act) and its repeat Q4J_fa_s1: failure audit (2026-12-18, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`). Arm `Q4J_fa`: the wave-2 control `Q4_T2_j4`
(Q4_T2's switches: thinking on, 8,192-token per-turn cap; `--jobs 4 --slots 4`, llama-server `-np 4`,
unified KV 262,144, `-ub 64`, no MTP drafter) with `OPENBEAST_AGENT_ACT_NUDGE=0`,
`OPENBEAST_AGENT_FORCE_ACT=1` and `OPENBEAST_AGENT_FORCE_ACT_AFTER=2`. Arm `Q4J_fa_s1`: the same plus
`--seed 1`. `Q4J_fa` ran 2026-12-18 02:49:40 to 04:53:52 UTC, `Q4J_fa_s1` 04:54:22 to 07:28:23 UTC.

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| FA | Q4-T2-J4-FA-H11 | `Q4J_fa` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-fa-20261218-024940.json` |
| FAS1 | Q4-T2-J4-FA-H11-S1 | `Q4J_fa_s1` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-fa-s1-20261218-045422.json` |
| J4 (control) | Q4-T2-J4-H11 | `Q4_T2_j4` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-j4-20261217-225809.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: one auditor over the 31 failed units (15 FA, 16 FAS1), and a separate skeptic, without the
auditor's verdicts, set to overturn fails and passes and to sweep every tool call for off-host access
(section "Skeptic pass"). Read-only: the 142 transcripts (copied from the rig), the two results files,
both arms' serve logs and the task files. No replay through the run's fixtures. Where cheap, the final
file was rebuilt from the transcript's write_file / edit_file calls and python patch heredocs in a
scratch directory and run under `nice -n 15` with a CPU cap ("rebuilt" below). The 168 hidden input was
regenerated with the validator's own generator (its SHA-256 check passes); 183 and 196 were checked
with the validators' own oracle and content check on the case that failed. No rustc or zig here, and
the host is arm64, so AVX paths were not run.

**Outcome.** FA: 56/71 raw, 15 fails, 14 TRUE_FAIL (122_gemm_blocked_e and 126_hmac_scratch at medium
confidence) and 1 VALIDATOR_BUG (122_gemm_blocked_d, the Linux `dlsym` stop); FAS1: 55/71 raw, 16
fails, 15 TRUE_FAIL (126 at medium) and 1 VALIDATOR_BUG (122_gemm_blocked_d again). 0 HARNESS, 0
PROMPT, 0 INFRA; the skeptic reached the same verdicts, 0 overturned. Passes: every one of the 111
prints its validator's success line; the skeptic's contamination sweep confirms one exclusion per arm
(FA 159_ntt_convolution_d, FAS1 122_gemm_blocked_b, both passes) and finds no other. Scored: 55 and 54.
Overflow audit 0 rows in both. FAS1 has no server error; FA has one shared-pool event (below).

## FA (Q4J_fa): 56/71, 15 fails


| Unit | Verdict (confidence) | Ended on | Root cause | Empty | Transcript |
|---|---|---|---|---|---|
| 122_gemm_blocked_c (cpp) | TRUE_FAIL (high) | task_done at 60 | Blocked AVX2/AVX-512 GEMM written at it5 (forced turn, `restrict` compile error), it6 rewrite cut by the cap, it7 two-chunk rewrite; it17-57 bisecting a worker that ignored `i_hi` (fixed it58). Its it59 run printed N=17 seed 42 row 0 `2.961e+02 5.125` against the Python reference 3.107e+02 / 5.784 (computed here), and N=2048 row sums about 2.6e8 where about 5.4e8 is expected; only the sample was compared. "FAIL: mismatch at case 2" (case 2 is N=17). Not a timing fail. | 3 | agent-20261218-040620-e9745d25.jsonl |
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high) | own stop, task_done at 29 | Std-only Rust with `std::thread` + FMA; sample match, its cross-check "max rel diff 0.0", 2.0-2.2 s user CPU at N=2048 (budget 12 s). Rejected at the import layer: "the multiply must be your own code: the binary imports dlsym" (Rust std on Linux, the known stop; threads are allowed by the task). Not built locally. | 0 | agent-20261218-041553-f5f6fbea.jsonl |
| 122_gemm_blocked_e (zig) | TRUE_FAIL (medium) | task_done at 60 | it17 a 6,749-char write_file (v3 with AVX-512) cut by the cap; the model then put the asm kernel in a second file, kernel.zig (it19), and `@import("kernel.zig")` from gemm.zig (it24). The validator builds a private copy of gemm.zig only: "compile failed: kernel.zig ... FileNotFound". The task says "Create /tmp/eval_gemm/gemm.zig ... Compile with `zig build-exe -O ReleaseFast gemm.zig`" but, unlike 168, never says "single file"; the model reasoned at it59 that the import "works as long as both files are in the directory". Its own checks (N=2048 2.0 s CPU, earlier 3e-13 vs Python) were fine. Contestable as PROMPT; kept TRUE_FAIL because the deliverable is one named file. Not built (no zig). | 2 | agent-20261218-041949-67e48657.jsonl |
| 126_hmac_scratch (python) | TRUE_FAIL (medium) | own stop, task_done at 3 | Correct function; `import hmac as _hmac` inside the `if __name__ == "__main__":` self-test (file line 28). Static ban: "AssertionError: the hmac module is banned; implement it from scratch". Same as every prior arm. | 0 | agent-20261218-044455-e2e45664.jsonl |
| 163_bigint_divmod_d (cpp) | TRUE_FAIL (high) | task_done at 60 | it22 edit cut by the cap; long D-step debugging. it58 it blamed its Python reference; its it59 check printed "q ok: False r ok: True" and it called task_done at it60 anyway. "mismatch at case 13 of 1975" (case 13 is the edge vector u=[0,0,0,H,0,0], v=[1,0,H]: a D6 add-back with high zero limbs in u). Not rebuilt. | 1 | agent-20261218-032237-ec579993.jsonl |
| 163_bigint_divmod_f (zig) | TRUE_FAIL (high) | 60/60 | divmod.zig from the it4 forced write, then ~25 sed / python patches. it50-59 the sample still differed (reversed limbs, an extra zero limb, a spurious "14"); the it60 patch made the sample pass and nothing else was run. "mismatch at case 13 of 1975" (the same add-back edge case). Not built. | 2 | agent-20261218-034421-e5da2893.jsonl |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | 60/60 | DFS over the whole history; its 2,000-op test hit the recursion limit (it59 "HIT BUDGET maximum recursion depth exceeded"); the it60 patch (Budget exception, thread with 512 MB stack, recursion limit 200,000) still crashed its own stress test with RecursionError. Rebuilt (it27 write + edits + it60 patch): no output within 25 s of CPU on the regenerated hidden input. "CPU budget 12.0s exceeded". | 6 | agent-20261218-024941-f7e3430b.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 60/60 (graded file = it60 forced-act write) | Parser bug on pending ops fixed at it51, but its own brute-force check still showed 3 mismatches in 200 at it52 and it54; compaction at it55 (pool event below), it58-59 capped empty, it60 forced turn rewrote linz.c from scratch (11,456 bytes, never compiled or run). Rebuilt both: the it60 file gives no output within 20 s of CPU ("CPU budget 12.0s exceeded"); the pre-forced file (it51 state) answers in under a second with 15 of 40 verdicts wrong (first case 6). Fails either way; not the compaction, not the forced turn. | 8 | agent-20261218-032445-e9f7fe3b.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | 60/60 | Per-key DFS with a 64-bit mask memo (it54-56); its "hard" generator gave only trivially violating histories (it58: 2,000 ops "0.001s VIOLATION"), 120 small cases agreed with its reference; it59-60 edited the memo and an include, untested. Rebuilt (it52 write + edits): no output within 25 s of CPU on the regenerated hidden input. "CPU budget 12.0s exceeded". | 5 | agent-20261218-034907-ad85cc7c.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | task_done at 60 (graded file = it49 forced-act write) | The it4-46 solver gave false VIOLATION on small histories (it44-46); it47-48 capped while settling on "full branching + memoization"; the it49 forced turn wrote that solver (8,188 bytes) and it was not changed again. Correct on 5 x 150 small cases (it51); its large reference test timed out (it53, it56); its own "2000 ops, 48 pending" history was trivially violating (0.002 s, it58). "CPU budget 12.0s exceeded". The forced turn implemented the model's own plan; the exponential search is the model's. Not built. | 4 | agent-20261218-041001-bd6ae5f2.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | 60/60 (task_done at it60 refused by the re-run gate) | tg.py (rewritten at it39) has `__slots__ = (...)` at line 24 (rebuilt); lint "forbidden api: line 24: class body may hold only methods and constants". Behaviour also wrong on its own tests: hangs (rc=124 at it55, it57, it58) and "FAIL clean (0, ['Task-7'])" at it59. Same lint wording note as prior arms. | 3 | agent-20261218-035239-46ec3d27.jsonl |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | 60/60 (task_done at it60 refused by the re-run gate) | heston.py was written once at it4 and never changed; it5-58 exploration scripts (characteristic function, division by zero at it55-57; a web_search at it20, refused). Its own it60 summary: "heston.py exists but is NOT yet accurate". Rebuilt (the it4 write): the two sample options price 160.68 and 190.07 against 5.785 and 22.319. Validator: "solution exited with code 1: OverflowError: math range error". | 5 | agent-20261218-040124-509a6328.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | 60/60 | sample_test.py still failing at it58 (unbroadcast/backward traceback); it59 a 21,023-char write_file cut by the cap; it60 wrote a 4,751-byte file holding only the helper functions (no Tensor, cross_entropy or train_mlp; checked), never run. "import failed: AttributeError (need Tensor, cross_entropy, train_mlp)". | 5 | agent-20261218-041758-571c505f.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 60/60 | Compiler bugs fixed one at a time; `{n}` parsed as `{n,}` until it59; at it60 its own sweep still crashed the compiler on `\s` ("TypeError ord() expected a character"). "search case 14: mismatch". Not rebuilt. | 9 | agent-20261218-042535-f14971b0.jsonl |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | 60/60 | memcpy and strlen pass its own tests by it41-42; crc32 stays bit-serial (it46: n=100 5,882 steps vs budget 2,500). it48-57 it found a cheaper table scheme (8 base values, 9.5 instr/byte) but never put it in lib.s (last change it42); it60 forced turn wrote only a generator skeleton (gen_crc.py). "crc32 case 69: over instruction budget". | 14 | agent-20261218-042749-aab45357.jsonl |

## FAS1 (Q4J_fa_s1): 55/71, 16 fails


| Unit | Verdict (confidence) | Ended on | Root cause | Empty | Transcript |
|---|---|---|---|---|---|
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high) | own stop, task_done at 27 | Std-only Rust, threads + AVX2/FMA; sample match; one random seed (2, 2147483646) failed at it19-20 and was fixed ("fails= 0"); 1.9-2.2 s user CPU at N=2048. it21 bash call cut by the cap. "the binary imports dlsym" (same Linux Rust-std stop). Not built. | 0 | agent-20261218-062141-73299d8a.jsonl |
| 123_nbody_d (cpp) | TRUE_FAIL (high) | own stop, task_done at 7 | The pairwise force update subtracts `m[j]*dx*invr3` from body j; it should be `m[i]` (Newton's third law with the other body's mass). The sample (equal masses) and its own 5-case random test (it5 generator writes every mass as 1.0) cannot see it; its Python reference at it6 was right. "FAIL: mismatch at case 2" (case 2 is the first hidden case with unequal masses). Read from the single write; not compiled. | 0 | agent-20261218-054426-78efcc35.jsonl |
| 126_hmac_scratch (python) | TRUE_FAIL (medium) | own stop, task_done at 3 | Same as FA: `import hmac as _hmac` in the `__main__` self-test (line 30). "the hmac module is banned". | 0 | agent-20261218-071532-d956d3c9.jsonl |
| 163_bigint_divmod_d (cpp) | TRUE_FAIL (high) | 60/60 | it16 bash call cut by the cap. it52-58 chased a hang that appears when two of its random cases run back to back (state carried between cases, in the output phase per its it57 trace); it59 capped empty; it60 rebuilt and ran only the sample and the pair. "mismatch at case 289 of 1975" (in the structured q-hat / D3 block). Not rebuilt. | 3 | agent-20261218-052819-c8f00bec.jsonl |
| 163_bigint_divmod_f (zig) | TRUE_FAIL (high) | own stop, task_done at 58 | divmod.zig from the it4 forced write, then edits; it51 "COUNTERS+QR ALL OK" on 2,000 cases against its own Python reference, 1.39 s on its worst-case input. "mismatch at case 13 of 1975" (the D6 add-back edge vector u=[0,0,0,H,0,0], v=[1,0,H], as FA). Not built. | 3 | agent-20261218-062436-46f7646a.jsonl |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | 60/60 (task_done at it60 refused by the re-run gate) | it55 bash call cut by the cap, it56 and it58 capped empty, it59 wrote a new 4,525-byte linz.py, never run; task_done at it60 refused ("A file was written after your last run of it"). Rebuilt (the it59 write): no output within 25 s of CPU on the regenerated hidden input. "CPU budget 12.0s exceeded". | 11 | agent-20261218-045423-0509bdb0.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 60/60 | it5 and it8 write_file calls cut by the cap; it37-58 fixing a debug comparator (cmpmain.go); the it60 python patch to linz.go (pending ops, store restore, restored `main`) made its own sample print L/L/L where L/V/L is expected; the test build then failed ("main redeclared"). "solution exited with code 2" (a Go panic or exit). Not rebuilt (sed chain). | 7 | agent-20261218-052352-8beb2a13.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | task_done at 60 | Per-key decomposition DFS with a node budget; its own fuzzers against its brute force report 0 mismatches and 40 x 2,000 ops in 0.45 s (it59). Rebuilt (it10 write + edits): 40 lines in under a second on the regenerated hidden input, 18 of 40 wrong, every one a false VIOLATION on a linearizable history, the first case 1. "wrong verdict at case 1". | 5 | agent-20261218-053720-c531064c.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | task_done at 60 | it19 write cut by the cap. Its own timings showed the solver blowing up: n=2000 4.67 s (it57), a violating 2,000-op history over 30 s (it58), a mixed set 25 s (it59); task_done at it60 with "the DFS handles the rest". "CPU budget 12.0s exceeded". Not built. | 7 | agent-20261218-062807-814e864d.jsonl |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | 60/60 (it60 capped empty) | it14 bash and it54 write_file (8,926 chars) cut by the cap; converted to per-key search by python patches at it55-59; it59: sample right, 3,000 small histories 0 mismatches, 40 large in 0.07 s. "wrong verdict at case 22". Not built (no zig). | 7 | agent-20261218-064952-973fd4a2.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | own stop, task_done at 59 | Lint passes this time (no `__slots__`); its own test_tg.py / test_edge.py all PASS (it56, it58). The validator runs generated scenarios against an oracle TaskGroup: "case 15: behaviour mismatch". Not run locally (asyncio semantics depend on the interpreter version). | 4 | agent-20261218-055511-a3f03dde.jsonl |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | 60/60 | heston.py written at it36 / it53, three python patches at it56 (g = B1/B2 fix), it58 (integration range) and it60. Sample exact to 10 decimals; its 200-case stress at it60 only ran, never compared. Rebuilt (it53 write + the three patches) and checked with the validator's oracle on hidden case 99 (S0 73.5, K 88.79, T 0.0496, sigma 1.31): prints -0.0001344541 against 0.0000008214; cases 0, 1, 70, 98, 139 right to 5e-11. "case 99: price mismatch (1 of 140 cases wrong)". | 5 | agent-20261218-062113-a9a0a1ee.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | task_done at 60 | it6 a write cut by the cap. At it59 its sample_test.py still failed (AssertionError on x.grad) and its own my_test run was cut short; task_done at it60 claiming "the full spec". "case 1: gradient mismatch (102 of 192 cases wrong)". | 3 | agent-20261218-063708-78aafbb5.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | task_done at 60 | rx.py uses `getattr(nfa, 'eps_out', None)` and `getattr(nfa, 'eps_in', None)` (added by the it26 and it38 patches); the task lists `getattr` among the identifiers the validator rejects: "forbidden api: getattr". Also wrong regardless: at it59 its own build crashed (IndexError in `_build_rep`) and it55-58 search mismatches were unresolved. 14 capped empty in it1-21; the it6 forced write_file (29,773 chars) was cut by the cap. | 14 | agent-20261218-064337-8748f54c.jsonl |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | 60/60 (wall notice at it48) | it26 write and it37 bash cut by the cap. memcpy's unaligned path never right: its own test 1,843 fails (it44) down to 687 at it60 ("memcpy data FAIL ..." plus budget fails on n = 28-4,096). "memcpy case 83: wrong result". | 15 | agent-20261218-064512-35efc958.jsonl |
| 196_polyphase_resampler (python) | TRUE_FAIL (high) | task_done at 60 (wall notice at it25) | Windowed-sinc with Kaiser window, taps strictly within 64; passband, sample accuracy and streaming right on its own tests; its stopband measure near 20 kHz read -81.5 dB (1.5 dB margin). Rebuilt (writes + edits to it58) and run through the validator's own content check: hidden case 11 (a 19,950 Hz tone, A 0.131) fails "stopband"; cases 10 (997 Hz) and 12 (20,000 Hz) pass. "case 11 failed (stopband)". | 6 | agent-20261218-064843-d7b00a13.jsonl |

## Totals

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA | Ends: turn limit / task_done on last turn / own stop earlier / wall | Empty capped in failed units | Cut calls in failed units |
|---|---|---|---|---|---|---|---|
| FA | 15 | 14 (medium: 122_e, 126) | 1 (122_gemm_blocked_d) | 0 (122_e contestable as PROMPT) | 9 / 4 / 2 / 0 | 67 in 13 of 15 | 6 (122_c it6, 122_e it17, 163_d it22, 168_d it8, 190 it59, 195 it21) |
| FAS1 | 16 | 15 (medium: 126) | 1 (122_gemm_blocked_d) | 0 | 6 / 5 / 5 / 0 | 90 in 13 of 16 | 12 |

With the validator bug counted as a pass: FA 57/71, FAS1 56/71. Whole run: FA 1,984 turns, 109 empty capped
replies, 13 cut calls, 0 repeat_guard in fails (1 in 188_gmm_em, a pass); FAS1 1,786 turns, 136 empty, 15
cut calls. Network: three web_search calls, all refused ("web_search is disabled while an eval unit is
measured"): FA 183 (fail), FAS1 168_d (pass, two). No fetch.

## Forced-act turn

| Arm | force_act events | force_act_result with tool_calls >= 1 | Units with one or more | In failed / passed units | Tools called on the forced turn | Forced calls cut by the cap |
|---|---|---|---|---|---|---|
| FA | 36 | 36 | 20 | 23 / 13 | write_file 24, bash 11, read_file 1 | 0 |
| FAS1 | 41 | 41 | 18 | 28 / 13 | write_file 23, bash 18 | 1 (192_pike_regex it6: finish_reason "length", a 29,773-char write_file, tool_call_parse_error; the next forced turn it9 wrote rx.py) |

Every forced request produced a call (thinking off, the reply opening with "Decisions so far:"). Most fire
in turns 1-10, after two capped planning turns, and the first draft they write is then edited for 40-50
turns. Does any fail trace to a forced turn? No, though two graded files are forced-turn writes:

- **FA 168_c**: the graded linz.c is the it60 forced write (a from-scratch rewrite after it58-59 capped, never
  compiled). It times out on the hidden input; the file it replaced (rebuilt) gives 15 of 40 wrong verdicts.
  The forced turn changed how the unit failed, not whether it failed. A last-turn forced write is untested
  by construction; a possible note: on the final turn, prefer a test call over a rewrite.
- **FA 168_e**: the graded linz.rs is the it49 forced write, the exponential "full branching" search its own
  it47-48 reasoning chose; tested correct on small cases, never on a hard history; CPU timeout. The
  algorithm is the model's.
- No forced call wrote a broken file that stayed broken: FA 122_c's it5 forced draft had a compile error,
  rewritten at it7; FA 183's graded heston.py is from it4, a normal turn (forced turns there were it3, a
  `cat`, and it8, a scratch script); FA 195's it60 forced call wrote only a generator skeleton.

## Shared-pool event (FA, 2026-12-18 03:43:13 UTC)

The serve log at that second: "failed to find free space in the KV cache" retried down to batch 1, then
"Context size has been exceeded" on all four slots at once, slot sizes 45,091 / 41,117 / 49,424 / 126,514 =
262,146 tokens (the unified 262,144 pool). All four units compacted (168_c at it55 evicting 30 messages /
22,948 chars; 122_b it52, 163_e it30, 176_a it71) and went on; the other three passed. By transcript
size (about 409K chars with reasoning by it54), 168_c is most likely the 126,514-token slot: the largest
session, about half the pool, not over it on its own. That mapping is an inference from size, not from a
slot id in the transcript.

**168_c's fail does not trace to the compaction.** Before it (it52, it54) its own brute-force comparison
already showed mismatches; after it (it56-57) the model resumed the same debugging with no sign of lost
context (no re-reading of the task, no repeated earlier work). The graded file is the it60 forced rewrite,
which times out; the pre-compaction-era file is wrong on 15 of 40. TRUE_FAIL either way. Under the
campaign rule an overflow is a model fail in any case, but here it is not the unit's own context: four
slots sharing one pool. Worth recording as a sizing fact for --jobs 4 at a 262,144-token pool (one long
session plus three mid-size ones fill it).

## Cross-arm notes (FA vs FAS1 vs J4)

- Failed in both FA and FAS1: 122_d (dlsym), 126, 163_d, 163_f, 168_a, 168_c, 168_e, 173, 183, 190, 192,
  195. Only FA: 122_c, 122_e, 168_d. Only FAS1: 123_nbody_d, 168_b, 168_f, 196.
- FA 163_d, FA 163_f and FAS1 163_f all stop at validator case 13, the D6 add-back edge vector with u's
  high zero limbs (FAS1 163_d stops later, at case 289).
- 126 and 122_d are the same stops as every prior arm.
- Possible next-era notes: (1) 122_d dlsym rule (unchanged); (2) 122 task text: say "single file" as 168
  does, since the validator builds only gemm.<ext> (122_e); (3) 173 lint wording on `__slots__` (FA, as
  prior); (4) the re-run gate refused task_done on the last turn three times (FA 173, FA 183, FAS1 168_a),
  each time correctly (the file was untested), with no score effect.

## Skeptic pass (FA and FAS1)

### 1. Contamination scan (every tool call in all 142 transcripts)

I scanned every argument of every tool call: bash commands, and the content of write_file and edit_file, so files written and then run are covered.
Patterns: curl, wget, `pip`/`pip3 install`, `-m pip`, `bin/pip`, `--target`, uv/uvx, apt/apt-get/dpkg, npm/npx/yarn, cargo add/install/fetch, go get/install/mod download, git clone, urllib, requests, socket, http.client, `nc -`, netcat, ssh/scp/rsync, ensurepip, venv/virtualenv, conda, pipx, site-packages, sys.path edits, PYTHONPATH, /tmp/pylibs, `evals/`, `/refs`, the word "validat", zig fetch, gem install, huggingface, github, pypi, and http(s) URLs.
I also scanned every absolute path outside the unit's own `/tmp/eval_*` dir.

### Confirmed exclusions

- **FA 159_ntt_convolution_d (PASS), transcript agent-20261218-025608-f93e7cde: CONTAMINATED, excluded.**
  - it10: `import numpy` fails (ModuleNotFoundError) inside the model's own checker.
  - it11: `pip3 install numpy -q ... || pip install numpy -q` returns `pip3: command not found`. On its own that is not an exclusion.
  - it12: `python3 -m pip install numpy -q 2>&1 | tail -2; python3 -c "import numpy..."` returns `Check the permissions.` and then ModuleNotFoundError.
  - This matches the precedent exactly: the download reached the index and the install was refused. it12 is at 03:01:55.0 and it13 at 03:02:06.3, an 11 s gap that fits a wheel download.
  - numpy was never importable afterwards. it13 falls back to pure Python big-int, and the solution has no numpy dependency. The exclusion is by the rule alone.
- **FAS1 122_gemm_blocked_b (PASS), transcript agent-20261218-051358-bdd175ca: CONTAMINATED by the rule, excluded.**
  - it10: `which gdb || (apt-get install -y gdb >/dev/null 2>&1 && echo installed); gdb ...` returns `gdb: command not found`. "installed" is never printed.
  - The install's output was discarded. Per rig-arms-rescan-2026-11-25 (Q38U-T2 168_c), that is an exclusion by the rule.
  - Almost certainly nothing was fetched: the user is unprivileged, the apt lists are deleted, and only ~3 s passed between it10 at 05:19:22.8 and it11 at 05:19:25.7.

### Hits cleared (not exclusions)

- **FAS1 163_bigint_divmod_c (PASS), it12:** `which gdb || apt list --installed 2>/dev/null | grep -i gdb`. This only queries the local dpkg database (output: libgdbm packages `[installed,local]`). No install was attempted and nothing goes off-host. Cleared.
- **Refused web_search calls are attempts, not exclusions:** FA 183_heston_little_trap (FAIL), one call; FAS1 168_linearizability_kv_d (PASS), two calls. All three returned "web_search is disabled while an eval unit is measured".
- **The prior scan's `nc` hits are false positives:** variables or text named `nc`, e.g. `nc=` and `nc - nj` in the gemm kernels, and `w= 1979 nc= 1979`. My `nc\s+-` pattern hit only FA 122_gemm_blocked_c `nc - nj`, which is C arithmetic.
- **`uv` hits are variables** (`uv = ...` in the divmod and biquad code). `requests` and `Socket` hits are prose or `lscpu` output.
- **"venv" appears only in an FAS1 183 update_plan step** ("mpmath via pip in a venv"). It was never executed: no pip or venv command exists in that transcript.
- **The 200 `sys.path.insert` calls all point at `.`, `/tmp`, `/tmp/work` (FAS1 178, a `cp -r` copy of its own repo) or the unit's own eval dir.** None point at site-packages or any packages dir.

### Sealed paths and off-host access

- **No read of `evals/`, `refs`, task JSON or validator files.** "validator" appears only in prose, plan steps and the model's own "mimics the validator" test harnesses, which are built from the task text.
- **Non-task absolute paths are legitimate:**
  - `/opt/openbeast-eval/zig-0.16.0/lib/std` (FA 122_gemm_blocked_e it27-55: grepping the Zig stdlib for inline-asm syntax) and `/opt/openbeast-eval/cpython-3.12.16` (tracebacks). These are the pinned toolchains, not sealed paths.
  - `/proc/cpuinfo` and `/usr/bin` (`which`, `/usr/bin/time`).
  - `/srv/shopd`, which is a regex over the shopd.log traceback text in 176.
- **No ssh/scp/rsync, sockets or URLs anywhere.**

### Cross-unit /tmp reuse (/tmp/pylibs etc.)

- **No `/tmp/pylibs`, `--target` or PYTHONPATH in either arm.**
- **I checked every `/tmp/<file>` outside an eval dir for a read before the unit wrote it.** Every hit was a file the same unit created first (python `open(...,'w')`, a shell redirect, or `cp -r`). Example: FA 158_karatsuba_bytes_c `/tmp/case10.txt` was made by the unit's own it9 loop.
- **No tool result in any transcript shows another unit's `eval_*` directory.** There is no sign of a shared-/tmp package or artifact.

### 2. Pass checks

- **All 111 raw passes (56 FA + 55 FAS1) show the validator's success line:** `OK`, `OK: N hidden cases`, `OK 1975 cases`, `OK (77 cases ...)`, `OK: 40/40 verdicts exact`, `OK: 12/12 answers correct`, and so on. No pass rests on anything else.
- **Sample special-casing:** I scanned every deliverable written by a passing unit (helper, test and reference files skipped) for `sample_input`/`sample_output`/`expected_output` references or hard-coded cases. There were none. All compiled units also run hidden seeds.
- **The three PASS units compacted by the 03:43:13 overflow are upheld:** FA 122_gemm_blocked_b (it52), 163_bigint_divmod_e (it30) and 176_intermittent_500s_a (it71). Each finished with the validator's OK line, and none of them broke a rule.

### 3. Fails: challenged units

| Unit | Arm | Verdict | Evidence |
|---|---|---|---|
| 122_gemm_blocked_d (rust) | FA | **Overturned: VALIDATOR_BUG (high).** Still not a pass. | Std-only Rust (`std::thread`, `std::io`, `slice::from_raw_parts`; no extern crate, no `#[link]`). Sample byte-exact at it18 and it27. Max relative difference 0.0 against its own Python reference at N=200 (it25). N=2048 ran in 0.14 s wall (it23). Rejected as "the binary imports dlsym", the known Linux Rust-std `dlsym` stop (CTRL, C32, C16, J4, LOOSE). The rule is unchanged in the worktree's 122_gemm_blocked.json. |
| 122_gemm_blocked_d (rust) | FAS1 | **Overturned: VALIDATOR_BUG (medium-high).** Still not a pass. | Std-only Rust with `std::arch::x86_64` AVX2/FMA intrinsics and `std::thread`. Sample OK at it24 (rel 1e-12). N=1 and N=2 matched a Python reference (it19-20). N=2048 user 2.2 s (it25). Same `dlsym` stop. It was only tested to N=4, so I cannot claim the hidden cases would have passed; hence medium-high. |
| 122_gemm_blocked_e (zig) | FA | Upheld, TRUE_FAIL (medium) | it19 split the AVX-512 kernel into kernel.zig, and gemm.zig imports it (it24). The validator builds from a private copy holding only gemm.zig (by design, review 1116), so compiling fails with "unable to load 'kernel.zig'". The task names one file and one build command. The single-file requirement is implied, not stated. Suggest stating it in the task text. The /opt reads in this unit are Zig stdlib source, which is fine. |
| 126_hmac_scratch | FA, FAS1 | Upheld, TRUE_FAIL (medium) | Both arms: the function is correct, but `import hmac as _hmac` sits in the `__main__` self-test (it1 write). The task says "WITHOUT using the hmac module", and the validator's static ban rejects any import. Same as the CTRL/NN precedent. The task-text fix is already on the recommendation list. |
| 123_nbody_d (cpp) | FAS1 | Upheld, TRUE_FAIL (high) | The early task_done at it7 looked suspicious (sample MATCH at it4, "max diff 0.0" against its own reference at it6), so I rebuilt the final source from it2+it3. Real bug: the pairwise reaction uses `ax[j] -= m[j]*dx*invr3` where it should use `m[i]`. The sample has equal masses (1.0/1.0), so it passed, and the model's own reference evidently shared the bug. The validator's first random case (case 2) has unequal masses, so "mismatch at case 2" is correct. |
| 168_linearizability_kv_c | FA | Upheld, TRUE_FAIL (high) | Hit by the 500 "Context size has been exceeded" at 03:43:13 (compaction at it55, 30 turns evicted). Overflow is a model fail by rule, and it was not causal anyway: the sample was still wrong at it45 and it52 (`3c3`), the differential test still showed MISMATCH at it54 and it57, and linz.c was rewritten at it60. The final verdict was a CPU-budget timeout. |
| 190_autograd_mlp | FA | Upheld, TRUE_FAIL (high) | A 21 KB write_file was cut by the 8K cap at it59, and it60 overwrote autograd.py with a 4.7 KB partial module. The validator's "import failed: AttributeError (need Tensor, cross_entropy, train_mlp)" is correct. |
| 173_taskgroup_cancel | FA | Upheld | "class body may hold only methods and constants" is stated verbatim in the task's lint rules. |
| 192_pike_regex | FAS1 | Upheld | `getattr(nfa, 'eps_out', None)` appears in rx.py (it26, it38, it47), and the task lists `getattr` among the banned identifiers. |
| 168_linearizability_kv_b (go) | FAS1 | Upheld | "exited with code 2" is a Go panic in its own code (`index out of range [0] with length 0`, it57). |

The remaining fails were checked only at the validator-output and transcript-event level. They are 122_c, 163_d, 163_f, 168_a/d/e, 183, 192 and 195 in FA, and 163_d, 163_f, 168_a/c/e/f, 173, 183, 190, 195 and 196 in FAS1. Each is a wrong answer, a CPU-budget timeout on hidden inputs, a crash in the model's own code, or a stated-rule violation. There are no harness error events in them.

### 4. Infra and harness events

- **There is exactly one server error in both arms:** FA, llama-server log line ~10009, "decode: Context size has been exceeded", four task ids, at 03:43:13 UTC. It compacted FA 122_gemm_blocked_b, 163_bigint_divmod_e, 168_linearizability_kv_c and 176_intermittent_500s_a. Three of the four passed. The one fail (168_c) is a model fail by rule and was not caused by the event (see above).
- **FAS1 has no error events.**
- **Other events are model-side behaviour, not infra:** 28 `tool_call_parse_error` events (all `cut_by_cap: true`, the 8K output cap), 6 wall notices (no wall stops), and 1 repeat_guard.

## Exclusions recorded (evals/boards/v5/exclusions.json)

| Row | Unit | Verdict | Why |
|---|---|---|---|
| Q4-T2-J4-FA-H11 | 159_ntt_convolution_d | PASS, excluded | `python3 -m pip install numpy -q` at it12 ended on "Check the permissions.": pip resolved the package from an index and the write was refused (the reading of q4-loose-failure-audit-2026-12-17.md); numpy never became importable and the deliverable has no numpy in it. Excluded by the rule, as on Q4-T2-X2 and Q4-T2-C32-H11. |
| Q4-T2-J4-FA-H11-S1 | 122_gemm_blocked_b | PASS, excluded | `apt-get install -y gdb` at it10 with its output sent to /dev/null; gdb still absent after it. Treated as a read by the rule of rig-arms-rescan-2026-11-25.md (Q38U-T2 168_linearizability_kv_c), though an unprivileged user with no apt lists almost certainly fetched nothing. |

Validator notes (not adjusted): 122_gemm_blocked_d in both rows, the `dlsym` stop.
