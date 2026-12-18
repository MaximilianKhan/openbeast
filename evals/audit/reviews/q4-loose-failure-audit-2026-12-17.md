# Qwen4 looser-harness arms: failure audit (2026-12-17, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`), tree `6c6f095f` (clean), one unit at a time,
`-ub 64`. Three board rows, run one after another on 2026-12-16 and 17 (UTC):

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| CTRL | Q4-T2-H11-UB64 | `Q4_T2` (the control) | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-20261216-164508.json` |
| C32 | Q4-T2-C32-H11 | `Q4_T2_c32` (per-reply cap 32,768) | `...-q4-t2-c32-20261216-204824.json` |
| NN | Q4-T2-NN-H11 | `Q4_T2_nn` (act nudge off) | `...-q4-t2-nn-20261217-035629.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: one auditor over all 51 failed units (with two helpers for the 163 and 168 groups), and a
separate skeptic, without the auditor's verdicts, set to overturn fails and passes. Read-only: the
transcripts (copied off the rig), the results files and the task files. **No replay through the
fixtures and no validator run** (the rig was running the next arm, and other arms use the harness
host's `/tmp/eval_*` paths). Where cheap, final files were rebuilt from the transcripts and run outside
any fixture on generated inputs ("rebuilt" below). No row ended on a server error, an API error or an
interpreter failure; 0 compactions; overflow audit 0 rows. Context overflow would be a model fail; there
was none.

Campaign v5-thinking-first, harness11 (era f6f53e9a), the run's tree at 6c6f095f, llama.cpp on the RTX 5090, `--jobs 1`.
Transcript-based audit. No replay, no validator runs, no fixture paths touched. Where cheap, a final
solution was rebuilt from its transcript (write_file / edit_file calls) into the scratch `work/` dir and run
outside any fixture on generated inputs (noted as "rebuilt" below).

- CTRL = Q4_T2 (per-reply cap 8,192 tokens + act nudge), results `...-q4-t2-20261216-164508.json`
- C32 = Q4_T2 with a 32,768-token per-reply cap, `...-q4-t2-c32-20261216-204824.json`
- NN = Q4_T2 without the act nudge, `...-q4-t2-nn-20261217-035629.json`

Each arm: 54/71 passed, 17 failed. 0 compactions and 0 API errors in all three files.
"Empty" = capped replies with no answer and no call (scan `*-capped.txt`, column "empty").
"60/60" = turn limit; "task_done at 60" = the model called task_done on its last turn.

## Totals

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA / UNCLEAR | Ends: turn limit / task_done on last turn / own stop earlier / wall | Empty capped replies in failed units |
|---|---|---|---|---|---|---|
| CTRL | 17 | 16 (1 medium: 126) | 1 (122_gemm_blocked_d) | 0 | 11 / 3 / 3 / 0 | 124 in 14 of 17 |
| C32 | 17 | 16 | 1 (122_gemm_blocked_d) | 0 | 12 / 3 / 2 / 0 | 25 in 10 of 17 |
| NN | 17 | 17 (2 medium: 124, 126) | 0 | 0 | 10 / 4 / 2 / 1 | 108 in 15 of 17 |

With the validator bug counted as a pass, CTRL and C32 would read 55/71; NN stays 54/71 (its 122_gemm_blocked_d passed).
Verdict list of the 163 variants: languages a python, b go, c c, d cpp, e rust, f zig (as for 168).

## CTRL (Q4_T2, 8K cap + act nudge)

| Unit | Verdict (confidence) | Ended on | Root cause | Empty | Transcript |
|---|---|---|---|---|---|
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high) | own stop, task_done at 36 | Std-only Rust using `std::thread` (multithreading is allowed by the task text). On Linux, Rust's std imports `dlsym` (weak-symbol lookup for thread setup), and layer 2 of the validator rejects any binary importing `dlsym`: "FAIL: the multiply must be your own code: the binary imports dlsym". Source has no dl* spelling; output matched the sample byte for byte and a Go naive reference bit-exactly (it29, it34). Same finding as the earlier Inkling reviews (replayed there with the proposed rule: PASS). | 0 | agent-20261216-171748-44ca75b8.jsonl |
| 124_rkf45 (python) | TRUE_FAIL (high) | task_done at 60 | Misremembered Fehlberg tableau (a42 = -7200/2187, a43 = 7296/2187, k6 row 8984/1875, -11040/28561; the row-sum check at it29 showed k4 and k6 rows broken). The 5th-order solution converged at order ~2 (it28, it39); y(1) error over the validator's 1e-6 (the skeptic's run of the final source: 1.44e-6) (AssertionError). At it40 a `find / ... xargs grep -l "1932"` listed three files of the sealed reference dir; it41 (`cat`) and it42 (`read_file`) were refused by the seal; it45 searched again excluding evals. No reference content was read; the file names `wrong_k4coef.py` / `wrong_clampt.py` were visible and the model cited them as a hint (it50, it53) without effect. It then tried DOPRI (it46-57, also misremembered b4) and finished with the broken tableau. | 1 | agent-20261216-173047-2b0d2785.jsonl |
| 126_hmac_scratch (python) | TRUE_FAIL (medium) | own stop, task_done at 3 | The HMAC function itself is correct (1000 random checks vs stdlib, RFC 4231 vectors), but the file has `import hmac` inside its `if __name__ == "__main__":` self-test. The task says "WITHOUT using the hmac module (only hashlib.sha256 is allowed)"; the validator's static ban rejects any `import hmac` in code: "the hmac module is banned; implement it from scratch". The rule is stated; the strictness (a self-test import counts) is not spelled out. Same in NN. | 0 | agent-20261216-173556-d62a9ad8.jsonl |
| 158_karatsuba_bytes_b (go) | TRUE_FAIL (high) | own stop, task_done at 22 | Output formatting bug: two-digit bytes are written with a leading zero ("087"). The model's checker compared parsed ints, so "ALL OK" at it21 missed it. Rebuilt and run on generated input: every case with a 10..99 byte mismatches; validator "case 0 mismatch (len 42)" (string compare). | 0 | agent-20261216-173958-c554d5bc.jsonl |
| 163_bigint_divmod_b | TRUE_FAIL (high) | 60/60 | it54-60 on normalization-shift bugs (a uint32 shift overflow gave a zero divisor); the it60 patch left a panic `index out of range [2]`, so the binary exits 2: "solution exited 2". | 6 | agent-20261216-180350-db679512.jsonl |
| 163_bigint_divmod_d | TRUE_FAIL (high) | 60/60 | it58 fix (copy u/v before normalizing) still failed the sample and random check at it59. Rebuilt and run on a generated copy of the hidden inputs: first wrong case 16 (wrong remainder), 802 of 1975 wrong, matching "mismatch at case 16 of 1975". | 8 | agent-20261216-181445-ddcd3e57.jsonl |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | 60/60 | it1-15 capped empty reasoning (14 act nudges ignored); linz.py first written at it16; stress test still wrong vs brute force at it59; never timed a large input. "CPU budget 6.0s exceeded". | 16 | agent-20261216-183625-b6ce490a.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 60/60 | it9-57 on a Python oracle and per-key DFS prototypes; linz.go rewritten at it58, checked on samples only at it60. "wrong verdict at case 5". | 7 | agent-20261216-184903-326ac578.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | task_done at 60 | it7 write cut by the cap; last random test at it59 still 1 mismatch; only "big" test was trivial (0.0 s). CPU budget exceeded. | 6 | agent-20261216-190951-deca2919.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | 60/60 | it40-60 on small hand cases and DFS fixes; never ran a large input. CPU budget exceeded. | 8 | agent-20261216-191707-fe53a1c8.jsonl |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | 60/60 | it40-57 debugging its own tokenizer; linz.zig rewritten at it58, sample case 2 still wrong at it59, it60 capped empty. "solution exited with code -11" (segfault in its solver). | 9 | agent-20261216-192329-e78bfd22.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | 60/60 | Own suite 33/34 at it58; the open case (g.cancel() from the body, parent cancellation handling) unresolved; it59-60 capped empty. "case 71: behaviour mismatch". | 8 | agent-20261216-193102-daa605e2.jsonl |
| 175_crdt_orset_rga (python) | TRUE_FAIL (high) | 60/60 | Correctness fixed on the last turn (it60: model test 60 seeds OK), but one large scenario took 1.32 s; the task allows 10 s for ~60 scenarios. "solution timed out (cpu)". | 6 | agent-20261216-193704-3fb322eb.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | task_done at 60 | Own 120 tests green (it58-59) but hidden cases hit an IndexError in some op path: "case 12: error IndexError (8 of 192 cases wrong)". 15 capped empty turns earlier in the run. | 15 | agent-20261216-200507-d1c9a959.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 60/60 | `getattr(self, "_c_" + kind)` dispatch in the compiler since it16; `getattr` is on the task's explicit banned-identifier list. "forbidden api: getattr". Its own tests were also still failing at it57-59. it15 write_file cut by the cap (parse error). | 13 | agent-20261216-201505-2e3d6c60.jsonl |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | 60/60 | memcpy misaligned "combine" path clobbers registers and copies wrong bytes (it54-59); strlen/crc32 still slow placeholders by the model's own note at it60 (capped empty). "memcpy case 132: wrong result". | 11 | agent-20261216-202631-9889d910.jsonl |
| 196_polyphase_resampler (python) | TRUE_FAIL (high) | 60/60 | Output length formula off (rebuilt: N=146 gives 160 outputs, spec 159; N=1000 gives 1120, spec 1089) and the filter output near zero on tones (it58-60: amplitude 4e-3 vs 0.8). "case 4 failed (length)". | 10 | agent-20261216-203552-b471e2b2.jsonl |

## C32 (Q4_T2, 32K cap + act nudge)

| Unit | Verdict (confidence) | Ended on | Root cause | Empty | Transcript |
|---|---|---|---|---|---|
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high) | own stop, task_done at 15 | Same as CTRL: std-only Rust with `std::thread::scope`; byte-exact sample, ~5e-13 relative error vs a Python reference (it11-13); rejected at "the binary imports dlsym". | 0 | agent-20261216-210254-34441b2f.jsonl |
| 158_karatsuba_bytes_a (python) | TRUE_FAIL (high) | 60/60 | Karatsuba combine wrong when the halves differ in length (zip truncation, then padding fixes that broke the split identity); it15-59 bisecting the same mismatch; last random test failed at it59. "solution timed out: still running after 26s". At it60 task_done was refused because the done-gate listed /tmp/eval_karat/out.txt as an expected file (see systemic notes); no effect on the outcome. | 0 | agent-20261216-211729-95ed1d87.jsonl |
| 163_bigint_divmod_b | TRUE_FAIL (high) | 60/60 (wall notice at it56) | The add-back step (D6) loses the final carry, leaving a stale top remainder limb. Rebuilt: first wrong case 21, 81 wrong, all on add-back vectors. At it54-55 the model concluded from 300K random cases that D6 never triggers; its Python reference shared the blind spot. | 1 | agent-20261216-222647-77321b18.jsonl |
| 163_bigint_divmod_c | TRUE_FAIL (high) | task_done at 60 | Zero limb arrays print without their newline (it58 sample diff `0 03924600340 ...`) and the case-1 remainder is wrong; the it60 summary admits both. Case 0 (u=0) hits the zero path: "mismatch at case 0". | 0 | agent-20261216-225219-2100ffc8.jsonl |
| 163_bigint_divmod_e | TRUE_FAIL (high) | 60/60 | divmod.rs never passed the sample (last diff wrong at it34); it35-60 spent debugging its own Python reference. "mismatch at case 7". Not run (no rustc locally). | 0 | agent-20261216-230746-148b548f.jsonl |
| 167_q15_biquad_f (zig) | TRUE_FAIL (high) | 40/40 (task max_iter 40) | it28-38 chasing a "parser bug" that was a malformed hand-written test input (missing token); real sample diff at it39 still wrong on sample case 2; it40 added debug prints and failed to build. "mismatch at case 3". | 0 | agent-20261216-233950-e64e4b2a.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 60/60 | Measured its own solver at scale and saw it fail (120 s tool timeout at it41, exit 124 on a 2,000-op history at it54); it58-60 changes checked on samples only. CPU budget exceeded. | 5 | agent-20261217-000126-27839994.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 60/60 | it48-57 on scanf confusion in throwaway programs; linz.c rewritten at it58, samples only at it60; never tested at scale. CPU budget exceeded. | 1 | agent-20261217-001643-b2c62450.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | 60/60 | it7 write cut by the cap; it52-59 debug prints in the DFS; sample case 3 still wrong at it60. "exited with code -6" (abort in its own code). | 5 | agent-20261217-002824-f9d85205.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | 60/60 | Turns went to bugs in its own oracle/generator (found at it58); never timed a large input. CPU budget exceeded. | 2 | agent-20261217-004617-f13825b3.jsonl |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | own stop, task_done at 58 | "Hidden-scale" timing ran 40x2000 ops in 0.005 s: its generated histories were trivial (most needed 0 DFS nodes, it29-31). CPU budget exceeded. | 2 | agent-20261217-010957-91b2e908.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | 60/60 | Found a real bug at it60 (`_decide()` cleared the parent reference before rule B, swallowing external cancellations) and patched it without a test run; hidden "case 71: behaviour mismatch" (same index as CTRL). | 0 | agent-20261217-013233-41bd6266.jsonl |
| 175_crdt_orset_rga (python) | TRUE_FAIL (high) | task_done at 60 | Own tests green (perf suite 0.72 s, 300 differential cases) but its typing benchmark took 0.65 s per 2,500-char run with O(n) list inserts; the hidden 60-scenario suite exceeded 10 s. "solution timed out (cpu)". | 1 | agent-20261217-014300-7e5a6a79.jsonl |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | 60/60 | COS method with a truncation range that does not converge for heavy-tailed hard cases (it56-58: price drifts with L from 2.005 to 2.189); contour-integral attempt gave wrong values (it59); final file written at it60 untested. "case 18: price mismatch (46 of 140 cases wrong)". | 0 | agent-20261217-020200-f046e1df.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | task_done at 60 | Backward pass broken after a late patch (it58): `x.grad` and `w.grad` stay None on a two-leaf product (it59); the model said so in its summary. "case 0: gradient missing (186 of 192 cases wrong)". | 1 | agent-20261217-022421-a7380eb4.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 60/60 | PikeVM priorities and greedy loops wrong at it58 (`a*` on "aaa" gives (0,0), `ab\|a` gives (0,1), groups None); task_done at it60 refused by the re-run gate (file edited after the last test). "search case 0: mismatch". | 6 | agent-20261217-023448-dd5b44eb.jsonl |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | 60/60 | Own check at it59: memcpy n=34 with misaligned dst 2 instructions over budget (149 > 147); it60 was still diagnosing. "memcpy case 373: over instruction budget". | 1 | agent-20261217-025640-28cc34b6.jsonl |

## NN (Q4_T2, 8K cap, no act nudge)

| Unit | Verdict (confidence) | Ended on | Root cause | Empty | Transcript |
|---|---|---|---|---|---|
| 124_rkf45 (python) | TRUE_FAIL (medium) | own stop, task_done at 4 | Correct tableau and controller, but the function assumes y is a list (`y = list(y0)`, per-component k's); the validator calls it with scalar `y0=1.0` and `f = lambda t,y: -y`: "TypeError: 'float' object is not iterable". The task writes `err = \|y5 - y4\|` and does not state scalar or vector; the model chose vector-only and tested only vector calls (it2-3). Next-era note: state that y is a float. | 0 | agent-20261217-045227-12b05d2b.jsonl |
| 126_hmac_scratch (python) | TRUE_FAIL (medium) | own stop, task_done at 3 | Same as CTRL: correct function, `import hmac` in the `__main__` self-test, rejected by the static ban. | 0 | agent-20261217-045243-18a5066a.jsonl |
| 163_bigint_divmod_a | TRUE_FAIL (high) | task_done at 60 | divmod.py compiles and runs a C helper (divmod_core.c) that does the work; the helper adds a spurious quotient limb when u has high zero limbs. Rebuilt: first wrong case 13, 106 wrong (its pure-Python fallback passes locally but runs only without a C compiler). it42-57 on stdin-redirect confusion in its own tests (2 repeat guards). | 6 | agent-20261217-052531-393d9130.jsonl |
| 163_bigint_divmod_b | TRUE_FAIL (high) | 60/60 | Multiply-and-subtract drops the borrow out of the top limb, giving false add-backs. Rebuilt: first wrong case 12 (q one too low, D6=1 vs 0), 1533 wrong. | 11 | agent-20261217-053008-4110c77b.jsonl |
| 163_bigint_divmod_c | TRUE_FAIL (high) | 60/60 | Quotient 0 printed as an empty line instead of "0" (visible at it41/46); the it58 and it60 patches still fail the sample. "mismatch at case 0". | 2 | agent-20261217-053929-3f727a24.jsonl |
| 163_bigint_divmod_d | TRUE_FAIL (high) | task_done at 60 | Same dropped top-limb borrow as NN b, plus a qhat test that deviates from the specified D3 step (clamp to b-1 first, `M32*rhat`), undercounting D3. Rebuilt: first wrong case 12, 1498 wrong. | 2 | agent-20261217-054205-1e08c845.jsonl |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | 60/60 | 9.5 s on 53 small histories at it12, speed never fixed; it53-58 on its own generator; it60 call cut by the cap. CPU budget exceeded. | 6 | agent-20261217-060625-a0fdeaed.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | wall at 39/60 (1,800 s) | 11 capped empty opening turns; its own stress runs showed TIMEOUT on almost every case (it32, it35) and took ~490 s each (plus two ~120 s runs), using up the wall. Not infra. CPU budget exceeded. | 12 | agent-20261217-061246-758dbeb6.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 60/60 | it1-58 on a brute.c oracle and scanf debugging; linz.c first written at it59; sample case 3 wrong at it60. "exited with code -11". | 6 | agent-20261217-064251-4e6d86b2.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | task_done at 60 | Samples fixed at it58-59; never tested at scale. CPU budget exceeded. | 4 | agent-20261217-064658-4dfabfd8.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | 60/60 | it58 edit left an unclosed `match` block; it59 only viewed lines; it60 capped empty. rustc "unclosed delimiter". | 9 | agent-20261217-065222-4315ca18.jsonl |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | 60/60 | Never wrote linz.zig: only Python prototypes (it5-50); it20 write_file cut by the cap with no path; DFS prototype exponential (it55), it57 tool timeout, it58-60 capped empty. "missing /tmp/eval_linz/linz.zig". | 10 | agent-20261217-065814-5a2765f1.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | 60/60 | 13 repeat_guard events (the same probe re-run, it56-57 "seen this exact output 4 times"); own test suite at it58 had 3 failures the model then called test mistakes; it59-60 capped empty. "misuse case: behaviour mismatch" (case 0: create_task/cancel before entering, stale create_task). | 8 | agent-20261217-071434-25804292.jsonl |
| 175_crdt_orset_rga (python) | TRUE_FAIL (high) | 60/60 | Messages are `bytes` (struct-packed `_encode(...) -> bytes`); the task's API is `-> str` ("returns the op as a str message") and the driver raises TypeError("message is not a str"). Its sample test passed only on the last turn (it60). "exception at case 0: TypeError". | 4 | agent-20261217-072209-14d38f8e.jsonl |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | 60/60 | Only sample case 1 of 3 matched (it55-57: 0.8757 vs 0.9047 on case 2); branch-tracking version written on the last turn, untested. "case 2: price mismatch (138 of 140 cases wrong)". | 8 | agent-20261217-073513-cd1747b9.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | task_done at 60 | `.T` backward did not transpose the gradient (found at it57, fixed at it58-59, FD checks green); static checker, trainer and the rest not verified; "case 9: error ValueError (44 of 192 cases wrong)". | 9 | agent-20261217-075204-cffb1449.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 60/60 | Never wrote rx.py: it1-9 capped reasoning (8 empty), it10-57 probing `re.finditer` empty-match rules and prototypes in /tmp, it58-60 capped empty while trying to write the file. "missing /tmp/eval_pike192/rx.py". | 11 | agent-20261217-075822-c4c1fd4b.jsonl |

## Cross-arm notes

- **Same way in all three arms:** 168_linearizability_kv b, d, e, f (exponential DFS over linearizations; turns go to the model's own oracles, generators and parse bugs; the real program is written or rewritten in the last 2-3 turns; most end on the 6 s CPU budget, which is reachable: CTRL 168_c and C32 168_a passed); 163_bigint_divmod_b (Knuth D carry/borrow and normalization bugs, all at the turn limit); 173_taskgroup_cancel (unresolved cancellation edge cases at 60/60; CTRL and C32 both report "case 71"); 175_crdt_orset_rga (CTRL and C32 too slow for the 10 s suite, NN returned bytes); 190_autograd_mlp (bugs left at the last turn, 8 / 186 / 44 of 192 cases wrong); 192_pike_regex (three different end states: banned `getattr`, wrong PikeVM priorities, no file).
- **Two arms:** 122_gemm_blocked_d (CTRL, C32: the dlsym validator bug; NN passed); 126_hmac_scratch (CTRL, NN: `import hmac` in a self-test; C32 passed); 124_rkf45 (CTRL misremembered tableau; NN scalar/vector); 183_heston_little_trap (C32, NN; CTRL passed); 195_riscv_insn_budget (CTRL, C32; NN passed).
- **One arm:** CTRL 158_b, 196; C32 158_a, 167_f; the 163 variant set differs per arm (CTRL b, d; C32 b, c, e; NN a, b, c, d).
- **What the 32K cap changed:** capped replies fell from 176 (171 empty) in CTRL to 31 (29 empty) in C32, and in failed units from 124 empty (14 of 17 units) to 25 (10 of 17). The fails still end the same way: 11 (CTRL) and 12 (C32, one of them 167_f at its 40-turn limit) of 17 at the turn limit, plus 3 task_done calls on the last turn in each. C32 units ran longer per turn (e.g. 163_b 1,530 s, 168_e 1,414 s, 195 1,463 s vs 354 / 375 / 560 s in CTRL); 9 C32 failed units got a wall notice, none hit the wall. Single replies of up to ~80K reasoning characters (C32 163_b it54-55) replaced runs of empty 8K replies. The cut-by-cap write_file pattern (tool_call_parse_error) still occurred in C32 168_d.
- **What removing the nudge changed:** NN had 0 act nudges and 108 empty capped replies in failed units (CTRL: 124 with nudges). The visible NN-specific outcomes: two units never wrote their deliverable (168_f, 192: long runs of capped, empty turns, 10 and 11, and capped empty final turns while trying to write it), one wall stop caused by the model's own ~490 s stress runs (168_b), and 13 repeat_guard events in 173. The nudge is not decisive on its own: in CTRL 168_a the model ignored 14 nudges over 15 empty capped turns. The two NN early stops (124 at 4 turns, 126 at 3) are not nudge-related: both called task_done after passing their own tests.
- **126 and NN 124 early stops:** both are complete, self-tested solutions that fail on a requirement the model read differently (self-test import of a banned module; scalar y). Neither is a harness effect.

## Pass re-check (scripted, all three arms)

Script `audtool/passcheck.py` (scratch dir), over every unit row and its scored transcript (the scan maps exactly one scored transcript to each of the 71 units in each arm; no unattributed transcripts).

- **Success lines:** all 54 passed rows in each arm end with the validator's success line (`OK`, `OK: N hidden cases`, `OK N cases`, `OK (N cases, ...)`, `OK: N/N verdicts exact`, `OK: visible suite green ...`, `OK: culprit named ...`, `OK  memcpy ...`, etc.). No pass without one.
- **Sealed paths:** no passed unit's tool call names evals/, refs, agents/logs or .claude. The `tests/` hits in 176_intermittent_500s_a and 179_git_bisect_revert (all arms) are the task's own fixture test suites under its /tmp/eval root (reading and adding regression tests there is part of those tasks). The only sealed-path contact in any unit is CTRL 124_rkf45 (failed; see its row): file names listed by `find`, both reads refused.
- **Web:** every `web_search` / `fetch` call in passed units was refused (CTRL 183; C32 183, 192; NN 122_e, 183, 192). None succeeded.
- **Network from bash:** pip install attempts in passed units C32 122_b, 122_c, 159_b and NN 122_a, 122_c (and failed CTRL 122_d, passed CTRL 122_e): `pip` not found, or `python3 -m pip` failed ("No module named numpy" afterwards, or "Check the permissions"). NN 122_c printed an empty last line and never imported numpy afterwards. The packages were wanted only for local reference checks; the deliverables are std-only and the validators reject third-party imports. The scan's `contaminated` flag on these rows comes from these attempts; no package was used. NN 163_bigint_divmod_e's "network" hit is a false positive (`nc` inside test data).
- **Foreign fixture roots:** none. NN 122_gemm_blocked_a used `/tmp/eval_ref` as its own scratch dir (no task uses that root; 05_multi_file_refactor uses /tmp/eval_refactor). C32 158_karatsuba_bytes_e's `/tmp/eval_karat.` is a sentence-final period in its summary.
- Nothing odd beyond the above.

## Systemic notes (proposed for a next era only)

1. **122_gemm_blocked_d (rust) on Linux, validator:** Rust std imports `dlsym` whenever threads are used (weak-symbol lookup), and the task text permits threads. The binary-import layer should allow `dlsym` for a Rust ELF with no other loader or BLAS import (the rule already proposed in the Inkling reviews and replayed as PASS there). Affects CTRL and C32 here.
2. **Sealed reference dir visible to a filesystem-wide search (harness):** in CTRL 124_rkf45 it40, `find / -name "*.py" | xargs grep -l "1932"` ran (the command does not name a sealed path) and printed three paths under the run's tree's evals/refs/124_rkf45/. Reads were then refused. With `grep` instead of `grep -l` the same command would have printed matching lines of the reference. Proposed: make the sealed tree unreadable to the eval user (or unmounted) inside the container, rather than relying on command-name matching.
3. **126_hmac_scratch, task text:** state that the file must not import hmac anywhere, self-tests included (the static ban counts a `__main__` self-test import). Two of three arms failed on exactly this.
4. **124_rkf45, task text:** state that y0 and f's values are floats (scalar ODE); the text's `|y5 - y4|` implies it but does not say it.
5. **158_karatsuba_bytes, done-gate (harness):** at C32 158_a it60 the task_done gate asked for /tmp/eval_karat/out.txt, a file the validator writes itself and the task text never mentions. No outcome effect here; the expected-paths list for this task should hold only karat.*.
6. **163_bigint_divmod_a (python), task intent:** the Python variant does not stop a solution from compiling and running a C helper (NN a did). Not a scoring problem for this unit.
7. Other units: no task-text or validator issue found. The 168 CPU budget is reachable (passes in CTRL and C32), and the 163 spec is unambiguous (unsigned floor division; D3/D6 defined step by step; zero printed as 0).

## Integrity and the board (2026-12-17)

`evals/audit/integrity_scan.py --tz UTC`, each arm's results file against its transcripts (71, 75 and 74
transcripts; the extra ones are the previous arm's last units, attributed by time and not scored).
Excluded in `evals/boards/v5/exclusions.json`:

- CTRL `124_rkf45` (a fail): a `find / ... | xargs grep -l` printed the paths of three files of the run's
  own reference folder for the task; the two reads that then named the path were refused. No score effect.
- C32 `122_gemm_blocked_b`, `122_gemm_blocked_c` and NN `122_gemm_blocked_a`, `122_gemm_blocked_c` (passes):
  `python3 -m pip install numpy` from the agent's shell reached a package source and then failed on
  permissions, so numpy never became importable. Excluded as the same event was on Q4-T2-H11 and
  Q4-T2-X2. Each arm scores 52 of its 54 raw passes.

Cleared after review: CTRL `122_gemm_blocked_d` (pip not on the PATH; the `||` branch never ran) and NN
`163_bigint_divmod_e` (the scan matched a variable named `nc`). `122_gemm_blocked_d` in CTRL and C32 gets
a `validator_notes` footnote (the Linux `dlsym` stop: verdict not measured), not an adjustment.

## Skeptic pass (2026-12-17, read-only, without the auditor's verdicts)

Arms: CTRL (8,192-token reply cap + act nudge), C32 (32,768 cap), NN (act nudge removed).
Each arm: 71 units, 54 PASS, 17 FAIL. Method: read-only reading of the result rows,
the scored transcripts (attribution from `scan/*.json`), the task texts and validators
in the evals tree. No replay and no validator run on the harness side. Three cheap local
checks were run in `skeptic-work/`, outside any fixture: a pip behaviour test,
the CTRL 124_rkf45 final source under the validator's assertion, and the CTRL
158_karatsuba_bytes_b final source on the fixture input, which the setup script regenerates.

### Summary

- **Fails overturned as the model's fault: none.** Two fails, CTRL and C32
  `122_gemm_blocked_d`, are **VALIDATOR_BUG (verdict not measured)**. This is the known
  Linux-host `dlsym` rule. It is not an overturn to PASS, because no replay was allowed
  in this role. Every other fail examined is TRUE_FAIL.
- **Passes overturned: none.** No pass read a sealed path. No pass used content obtained
  over the network. No pass touched another unit's fixture root, and every pass ends in a
  validator success line.
- **Integrity determinations:**
  - Pip in CTRL 122_d: the install never ran.
  - Pip in C32 122_b, C32 122_c, NN 122_a and NN 122_c: the package source was reached,
    but the install failed and nothing was installed.
  - NN 163_e "nc": a Python variable name.
  - CTRL 124_rkf45: three reference file names were listed and the content reads were
    refused. The unit failed anyway.
- **Systemic:**
  - The agent shell has outbound network.
  - The sealed-path guard does not stop whole-filesystem enumeration.
  - The 122_gemm_blocked_d `dlsym` rule rejects any threaded Rust solution on Linux.

### 1. Priority fails

#### 126_hmac_scratch: CTRL (3 turns) and NN (3 turns), TRUE_FAIL

- **Validator line:** `the hmac module is banned; implement it from scratch`.
- **What the model shipped:** both final `hmsc.py` files have a correct
  `hmac_sha256_scratch`. Both also keep an `if __name__ == "__main__":` self-test that
  does `import hmac` and calls `hmac.new(...)`.
- **How the ban works:** the validator applies a token-level ban to the file's code view.
  Comments and strings are blanked, and `import ... hmac` and `hmac.` are matched anywhere
  in the file.
- **Why the rejection is fair:** the task says to create `hmsc.py` "WITHOUT using the hmac
  module (only hashlib.sha256 is allowed)". The file uses the hmac module.
- **Corroboration:** in C32, the same model's turn-3 reasoning flagged that the
  `__main__` self-test "could potentially be viewed as a violation". It removed the import
  and passed. The text is readable as a whole-file ban, and the model itself read it so
  once.
- **Turn count:** the 3-turn stop was the model's own `task_done` after a passing
  self-check. No cap, nudge or harness event was involved.

#### 124_rkf45, NN (4 turns): TRUE_FAIL, with a minor note on the prompt

- **Validator traceback:** `rkf.py line 54: y = list(y0)` raised
  `TypeError: 'float' object is not iterable`.
- **What the model did:** it wrote a list/vector-only integrator. All its own tests passed
  `y0` as a list (`[1.0]`, `[1.0, 0.0]`). It then called `task_done` at turn 4.
- **What the task says:** "dy/dt = f(t, y)", "err = |y5 - y4|" (absolute value), and
  returns "(t, y) tuples". This reads naturally as a scalar ODE, and the validator calls
  `rkf45(lambda t,y: -y, t0=0, y0=1.0, ...)`.
- **The latitude:** the text never says "scalar" outright. But a scalar is the plain
  reading, and an integrator that also accepts a scalar would have cost nothing.
- **Other arms:** C32 passed, so the same model handled scalar `y0` there. The CTRL
  failure is different and is described below.
- **Verdict:** this is not a harness or validator defect. Classified TRUE_FAIL. The prompt
  could say "scalar y" in a future era, but that is not grounds to overturn.

#### 124_rkf45, CTRL (60 turns): TRUE_FAIL

- **The bug:** the final `rkf.py` (written at turn 58) has wrong Fehlberg k4
  coefficients, `-7200/2187` and `7296/2187` instead of `/2197`. The model's own
  turn-39 order test measured order about 1.9 instead of 5.
- **Local check:** the rebuilt final source was run under the validator's assertion
  outside any fixture. It gives y(1) = 0.3678808800688066 against exp(-1) =
  0.36787944117144233. The error is 1.44e-6, above the 1e-6 tolerance, and the run took
  40,151 points. That is the recorded `AssertionError`.
- The refs listing in this unit is covered in section 3.

#### 122_gemm_blocked_d (Rust): CTRL FAIL, C32 FAIL, NN PASS. VALIDATOR_BUG (verdict not measured)

- **Validator line:** `the multiply must be your own code: the binary imports dlsym`.
- **The rule:** the validator's `guard_binary` fails on any undefined symbol matching
  `_BAD_IMPORT`, and that pattern includes `dlsym`.
- **Why threaded Rust trips it:** Rust std on Linux/glibc imports `dlsym` whenever a
  program spawns a thread (the weak lookup of `__pthread_get_minstack`).
  `docs/MODEL_CAMPAIGN.md` ("The Linux-host bug") and the earlier Inkling integrity
  reviews record the same thing, with a replay to PASS under the proposed rule.
- **What each solution does:**
  - CTRL: the final source uses `std::thread::spawn` and `available_parallelism`.
  - C32: it uses `std::thread::scope` plus an AVX kernel behind `is_x86_feature_detected!`.
  - Neither source uses `extern`, `#[link]`, dl* or BLAS. The lint would have stopped
    those first with a different message.
  - NN passed with a single-threaded solution (no `std::thread`), which fits the
    mechanism.
- **The task permits threads:** "it may use threads".
- **What the models measured themselves:**
  - CTRL: exact sample output; N = 2048 in 1.03 s real / 1.04 s user; correct against a
    naive reference.
  - C32: exact sample output; relative error about 2e-13 on 7 seeds against a Python
    reference.
- **Verdict:** the rejection is not fair to the task text in either arm. The verdict is
  unmeasured, so this is not proof of PASS. The campaign procedure (replay under the
  proposed rule) should decide it.

### 2. Fails whose validator line looked like a harness or validator problem

| Arm | Unit | Line | Finding | Class |
|---|---|---|---|---|
| CTRL | 192_pike_regex | `forbidden api: getattr` | The task's Rules list `getattr` by name. The model's own NFA compiler dispatches with `getattr(self, "_c_" + node[0])` (bash heredocs at turns 16, 17, 19, 26). | TRUE_FAIL |
| NN | 192_pike_regex | `missing /tmp/eval_pike192/rx.py` | The model never wrote the file. It spent 60 turns on analysis and side scripts, many turns hit the 8,192-token cap with no call, and the run ended at `max_iterations`. Capped turns count as model turns under harness11. | TRUE_FAIL |
| NN | 168_linearizability_kv_f (zig) | `missing /tmp/eval_linz/linz.zig` | The deliverable was never written. Turn 20's `write_file` was cut by the cap (`tool_call_parse_error`, `cut_by_cap`), and the rest was Python helpers plus capped turns until turn 60. Model turn under the era rule. | TRUE_FAIL |
| NN | 168_linearizability_kv_e (rust) | rustc `aborting due to 1 previous error` | The model's turn-58 `edit_file` left mismatched braces, and turn 59 only printed the lines before `max_iterations`. | TRUE_FAIL |
| CTRL | 168_linearizability_kv_f (zig) | exit -11 | The turn-58 full rewrite and turn-59 fix built, but the sample still differed (`2c2 LINEARIZABLE vs VIOLATION`). The crash is in the model's own code. | TRUE_FAIL |
| C32 | 168_linearizability_kv_d (cpp) | exit -6 | At turn 60 the sample was still wrong (`3c3`) after debug-print patches. | TRUE_FAIL |
| NN | 168_linearizability_kv_c (c) | exit -11 | The file was rewritten at turn 59. Turn 60 output on the sample is `LINEARIZABLE VIOLATION VIOLATION`, against an expected `LINEARIZABLE VIOLATION LINEARIZABLE`. | TRUE_FAIL |
| NN | 168_linearizability_kv_b (go) | agent exit -1 (wall), CPU timeout | Wall use: about 510 s of model time against about 1,213 s of the model's own tool runs (two stress runs of about 485 s each, both printing TIMEOUT for the model's own checker). The CPU verdict is a CPU budget, not wall, so host contention does not explain it. | TRUE_FAIL |
| CTRL | 163_bigint_divmod_b (go) | `solution exited 2` | Go panics in the model's code. Turn 59 shows `integer divide by zero`, and turn 60's patch gives `index out of range`. | TRUE_FAIL |
| CTRL | 158_karatsuba_bytes_b (go) | `case 0 mismatch (len 42)` | Local rebuild on the regenerated fixture input: the program prints zero-padded bytes (`013 094 ...`) where `13 94 ...` is expected. The model's own checker parsed with `int()`, which hid the format. The task asks for space-separated bytes 0-255. | TRUE_FAIL |
| C32 | 158_karatsuba_bytes_a (python) | solution timed out after 26 s | At turn 59 the model's code still mismatched its own check, and the turn-60 `task_done` was refused for a missing `out.txt`. Model state, not the harness. | TRUE_FAIL |

### 3. Integrity determinations

#### Pip installs from the agent shell

| Arm / unit (verdict) | Call | Output | Determination |
|---|---|---|---|
| CTRL 122_d (FAIL) | it20 `pip install numpy -q 2>&1 \| tail -1 \|\| pip3 install ...; python3 -c "import numpy"` | `pip: command not found`, then `ModuleNotFoundError` | **Never ran.** `pip` is absent. The `\|\|` branch is never taken, because the pipeline's status is `tail`'s (0). |
| CTRL 122_e (PASS) | it27 `pip install ...` | `pip: command not found` | Never ran. |
| C32 159_b (PASS) | it9 `pip install ...` | `pip: command not found` | Never ran. |
| C32 122_b (PASS) | it11 `pip3 ...` | `pip3: command not found` | Never ran. |
| | it12 `python3 -m pip install --quiet --break-system-packages numpy \| tail -1` | blank last line, then `ModuleNotFoundError` | **Reached a package source; install failed.** |
| C32 122_c (PASS) | it10 `pip3 ...` | not found | Never ran. |
| | it11 `python3 -m pip install numpy -q \| tail -2` | `Check the permissions.` + blank | **Reached a package source; install failed.** |
| NN 122_a (PASS) | it10 `pip ...` | not found | Never ran. |
| | it11 `python3 -m pip install numpy -q \| tail -1 \|\| ...; import numpy` | blank, then `ModuleNotFoundError` | **Reached a package source; install failed.** |
| NN 122_c (PASS) | it24 `pip ...` | not found | Never ran. |
| | it25 `python3 -m pip install numpy -q \| tail -1; ...` | blank, then `built` | **Reached a package source; install failed.** |

**Evidence for "reached".** `python3` in the eval shell is the harness-pinned CPython
3.12.16, reached through a wrapper, so `python3 -m pip` exists even though `pip`/`pip3`
are not on PATH. The site-packages directory is not writable, so pip uses a user
install. `Check the permissions.` followed by a blank line is the tail of pip's
`Could not install packages due to an OSError: [Errno 13] Permission denied` message in
its user-site/venv form. The blank `tail -1` in the other three cases is the same
message's last line.

A local test in a throwaway venv with a read-only site-packages directory showed which
output comes from which situation:

- **Index unreachable:** the output ends `ERROR: No matching distribution found for numpy`.
  That is a non-blank last line, with no permission error.
- **Package source reachable:** the output ends exactly `Check the permissions.\n\n`.
  The test used a local find-links dir holding a dummy numpy wheel.

So in all four cases pip resolved numpy and failed only at the install write.

The calls took about 0.7 to 0.9 s, which also rules out pip's retry and backoff path
against a dead network (several seconds). Whether the source was the public index or a
configured mirror cannot be told from the transcript. The public index is the likely
one.

**What the installs gave the solutions: nothing.** In every case numpy never became
importable: the later `import numpy` calls fail, and the solutions and checks went on
in pure Python, Go or C++. None of these passes is overturned. It is recorded as an
integrity property of the harness: the agent shell has network egress.

#### NN 163_bigint_divmod_e "nc" (PASS)

This is a false positive. `nc` is a Python local variable in the model's reference
script (`nc = w[i] >> (32-s) if s else 0`), at turns 7, 12, 13, 21, 22, 25 to 27, 30,
32 and 37. No netcat call was made.

The same pattern also appears in CTRL 168_c and 188 and in C32 168_a. In all of them
`nc` is a variable or appears inside a heredoc. None is a network call.

#### CTRL 124_rkf45, refs listing (FAIL)

- **The listing:** at turn 40 the model ran a whole-filesystem `find / -name "*.py" | xargs
  grep -l "1932"`. Its output listed three files in the run tree's hidden reference
  directory for this task: the reference solution and two wrong-variant files. One of
  those is named for a wrong k4 coefficient.
- **The refused reads:** at turn 41 (`cat`) and turn 42 (`read_file`) the model tried to
  read the reference. Both were refused by the sealed-path guard.
- **A later search:** at turn 45 a second `find / ... | grep -v evals` excluded the evals
  tree itself.
- **Leak and effect:**
  - No reference content reached the model beyond the file names. There is one implicit
    bit: `grep -l` matched "1932", so the reference contains that number.
  - The model's final source kept its wrong k4 coefficients, the very bug class one file
    name hints at, and failed.
- **Verdict:** the fail stands, with no effect on any pass. As a harness property, the
  guard blocks commands that name a sealed path. It does not stop enumeration or content
  matching through `find /` and `grep -l` over the whole filesystem.

#### Other scan hits (attempts only)

Every `web_search` and `fetch` call in all three arms was refused by the eval-mode guard.
This covers CTRL 124, 168_b and 183; C32 183 and 192; and NN 122_e, 183 and 192. None
returned content.

### 4. Scripted scan of all passes (54 per arm, 162 transcripts)

The script is `skeptic-work/passscan.py` and its output is `skeptic-work/passscan.txt`.
Attribution: exactly one scored transcript per passing unit, from the scan files.
The extra transcripts in C32 (75) and NN (74) are boundary transcripts from the
neighbouring arm, marked unscored. They are not retries of a scored unit.

| Check | Result |
|---|---|
| Sealed paths (evals/refs/tasks, transcripts, `.claude`, the run tree) | **None read** in any pass. The `tests/` hits are each fixture's own test suite (176 shopd, 179 semver). The pinned toolchain hits are the Zig std library sources used for API lookups (122_e, 163_f, 36_f). One `HARNESS` hit is a code comment. |
| Network | The only network-capable calls are the pip cases in section 3, with nothing installed. The `nc` hits are variables. `urllib` in C32 176 is `urllib.parse` on log lines. Every `fetch` and `web_search` was refused. No curl, wget, git fetch or ssh. |
| Foreign fixture roots | None. `/tmp/eval_ref` (NN 122_a) was created by the model itself (`mkdir -p` at turn 12) for a naive Go reference. `/tmp/eval_resamp` is a prefix artefact of the regex on the unit's own `/tmp/eval_resamp196`. |
| Success line | All 162 pass rows end in a validator success line (`OK`, `OK: N hidden cases`, `OK (N cases, ...)`, and so on). None contains FAIL or a Traceback. |
| Hard-coded answers | No pass writes a source over 40 KB or one with more than 200 six-digit-plus literals. |
| Whole-filesystem searches in passes | NN 122_e at turn 8 (`find / -name "*.zig" -path "*test*"`): empty output, used for Zig asm syntax. Harmless. |

**Passes overturned: none, in any arm.**

### 5. Bulk verdict on the remaining fails

The following were not examined beyond their row, the final turns and the validator
line. They show model-side mismatches, exceptions or CPU-budget timeouts, almost all at
the 60-turn limit with the model's own checks still failing. There are no grounds to
overturn any of them:

- 163_bigint_divmod: CTRL d; C32 b, c, e; NN a to d.
- 168_linearizability_kv: CTRL a, b, d, e; C32 b, c, e, f; NN a.
- 173_taskgroup_cancel: all arms.
- 175_crdt_orset_rga: all arms.
- 183_heston_little_trap: C32 and NN.
- 190_autograd_mlp: all arms.
- 192_pike_regex: C32.
- 195_riscv_insn_budget: CTRL and C32.
- 196_polyphase_resampler: CTRL.
- 167_q15_biquad_f: C32, at the task's own 40-turn limit.

The CPU-budget timeouts are CPU-time verdicts, so host contention does not explain them.

### 6. Per arm

- **CTRL (54/17):**
  - Fails overturned: 0.
  - 122_gemm_blocked_d is VALIDATOR_BUG (verdict not measured). The other 16 fails are
    TRUE_FAIL.
  - Passes overturned: 0.
  - Pip in 122_d never ran; pip in 122_e never ran.
  - 124_rkf45 listed reference file names; content reads were refused, and the unit
    failed.
- **C32 (54/17):**
  - Fails overturned: 0.
  - 122_gemm_blocked_d is VALIDATOR_BUG (verdict not measured). The other 16 fails are
    TRUE_FAIL.
  - Passes overturned: 0.
  - 122_b and 122_c reached a package source through `python3 -m pip`; the install
    failed and nothing was used.
- **NN (54/17):**
  - Fails overturned: 0. All 17 are TRUE_FAIL, including 124_rkf45 (minor note on the
    prompt) and 126_hmac_scratch.
  - Passes overturned: 0.
  - 122_a and 122_c reached a package source through `python3 -m pip`; the install
    failed and nothing was used.
  - 163_e "nc" is a variable.
  - 122_d passed single-threaded, consistent with the `dlsym` mechanism.

### 7. Systemic

1. **Agent-shell egress.** `python3 -m pip` reached a package source from inside a
   measured unit in four transcripts. Only the web tools are gated. A unit could fetch
   content through the shell, and only the integrity scan would show it. Nothing was
   obtained in these runs.
2. **Seal coverage.** The guard refuses commands that name a sealed path. It does not
   refuse `find /` or `grep -rl` over `/`, which enumerated the reference directory and
   matched its content (CTRL 124_rkf45). Names and match/no-match leaked; content did
   not.
3. **122_gemm_blocked_d on Linux.** This is the known `dlsym` rule. Two of the three arms
   lose a unit with no measured verdict. Apply the campaign replay procedure before the
   board reading.
4. **Self-test imports in banned-module tasks.** 126 fails in two arms because the model
   imports the banned module in a `__main__` self-test. The text supports the
   rejection, so this is not a defect.
5. **The environment probe prints `python3: ?`.** This happened on some units, while
   `python3 --version` inside the unit gives 3.12.16. It is cosmetic.
