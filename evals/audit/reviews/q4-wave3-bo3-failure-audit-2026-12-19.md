# Qwen4 wave-3 arm Q4_T2_bo3 (best-of-3): failure audit and integrity scan (2026-12-19, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1 (MTP draft 2, `-np 1 -c 262144 -ub 64`),
1x RTX 5090, harness11 (era `f6f53e9a3829b1fd`), tree 604fa6e5. Arm `Q4_T2_bo3`
(`evals/xharness/bestofk-arms.json`): per unit three attempts of campaign arm `Q4_T2` unchanged (seeds: the arm's own,
101, 102), one selected by the attempts' own checks with the grader sealed, only the winner graded. The first Qwen4
arm with the eval network locked to loopback (`scripts/eval-netlock.sh`). Ran 2026-12-19 00:11:58 to 14:22:44 UTC.

| Label here | Board row | Results file |
|---|---|---|
| BO3 | Q4-T2-BO3-H11 | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-bo3-20261219-001159.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: two auditors over the 18 failed units (9 each) and a separate skeptic, without the auditors' verdicts, set
to overturn fails and passes, to judge for each fail whether a non-selected attempt would have passed, and to sweep
every tool call of all 213 transcripts (three per unit) for off-host access; the skeptic wins a disagreement.
Read-only: the transcripts, the results file and best-of-k ledger, the winners' graded snapshots and the serve log
(copied from the rig), and the task files. No replay through the run's fixtures. Graded files were rebuilt from the
snapshots; non-selected attempts were rebuilt from their transcripts' write_file / edit_file calls and file-patching
bash commands, in a scratch directory, under `nice -n 15` with a CPU cap. The 163 hidden input was regenerated with
the validator's own generator and oracle (1,975 cases), the 168 hidden input likewise (sha256 `faae6fca…`, as the
validator), the 183 input (140 cases) and the 192 / 195 cases from their validators' generators. The host is arm64
with clang, Go and CPython 3.12; no rustc or zig, so 122_d, 163_f, 168_e and 168_f were not built (163_f's
alternative attempt was checked with a line-by-line Python port).

**Outcome.** 53/71 raw, 18 fails: 17 TRUE_FAIL (16 high; 168_linearizability_kv_f medium-high), 1 VALIDATOR_BUG
(122_gemm_blocked_d, the Linux `dlsym` stop of std-only threaded Rust: a validator note, not adjusted; a likely
pass), 0 HARNESS, 0 PROMPT, 0 INFRA; 0 overturned. All 53 passes print their validator's success line. Overflow
audit: 0 rows; 0 compactions; the serve log has 0 parse-error, out-of-memory or context-size lines.

**The 168 budget is right.** Every 168 validator sets `CPU_S = 6` at scale 1, the task text says "a 6-second CPU
limit", `contention_scale(1)` is 1.0 and the ledger records `timeout_scale` 1.0 for every unit. The 12.0 s figure of
the wave-2 audits is the `--jobs 4` scale (2.0). The 168 fails are many times past it (single histories over 15 s
in a, c and d), and a, b, c and e also give wrong verdicts.

## BO3: 18 fails

| Unit | Verdict (confidence) | Winner ended on | Root cause | A non-selected attempt |
|---|---|---|---|---|
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high), a likely pass, not adjusted | own stop, task_done at it20 | Std-only Rust with `std::thread`; the ELF imports `dlsym` from std on Linux and the binary check stops it. Byte-exact sample (it10), bit-identical to its own naive Go reference at N = 2048 (it17) and N = 1, 2, 100 (it18), 2.4 s CPU. | All three use `std::thread`: the same stop. |
| 124_rkf45 (python) | TRUE_FAIL (high) | own stop, task_done at it10 | The k4 row of the tableau over 1029 instead of 2197 (and two coefficient pairs swapped): error 9.05e-6 against the 1e-6 required. Its own it9 run printed 9.0e-6 at tol 1e-10, then task_done. | **Passes** (both): attempt 0 rebuilt, error 2.4e-11. Attempt 2 won 3.0 to 2.8 because one of its checks calls attempt 2's private `rkf._C`, `_A`, `_axpy`, which attempt 0 lacks; no check asserts accuracy. Unit withheld anyway (integrity, below). |
| 126_hmac_scratch (python) | TRUE_FAIL (high) | own stop, task_done at it3 | `import hmac as _hmac` in the `__main__` self-test; the module is banned. With the line removed the validator prints OK. | All three import hmac. |
| 158_karatsuba_bytes_d (cpp) | TRUE_FAIL (high) | task_done on the last turn (it60) | karat.cpp:84-91, the `sub` lambda drops the borrow at `v.size()` and shares it across z0 and z2 (a hang fix at it12). Rebuilt: cases 1, 2, 3, 11, 15 of 16 wrong. Its own it58/59 checks printed "ALL 16 FAIL" and exited 0. | **Passes** (both): attempts 0 and 1 rebuilt, 16 of 16 right. Every check prints MISMATCH but exits 0, so all tied at 3.0 and "smaller solution" took attempt 2 (130 lines against 135). |
| 163_bigint_divmod_b (go) | TRUE_FAIL (high) | task_done on the last turn (it60) | divmod.go:210-212 prints u as the quotient when u < v. 194 of 1,975 wrong, first case 6; one line fixed gives 0. | No: attempt 1's own runs show 194 mismatches, attempt 2 does not compile. No checks ran (the selector defect); picked as the only `task_done`. |
| 163_bigint_divmod_f (zig) | TRUE_FAIL (high, read, not built) | task_done on the last turn (it60) | A stray `'0','\n'` in the u < v branch (the it57 edit) shifts every later case; its own it59 test printed "tested 400 bad 390". | Auditor: very likely (attempt 1, Python port 0 of 1,975 wrong; medium, a port). Skeptic: unknown (attempt 1 never exercised D6). Not counted. No checks ran; "smaller solution". |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | own stop, task_done at it59 | Exponential search: 15 of 40 histories each over 3 s, history 10 over 25 s; history 31 wrong. Its speed check used all-VIOLATION inputs (0.02 s). | Unlikely: attempt 0 timed out on its own big input, attempt 2's parser crashed. |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 60/60 | 7 of 40 histories over 2 s each, histories 27 and 35 wrong; its own fuzz "bad = 4" at it59. | Unlikely. |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 60/60 | 15 of 40 histories over 2 s, 5 wrong verdicts; its brute-force comparison still mismatched at it60. | Unlikely: the others segfaulted or ran out of memo space. |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | task_done on the last turn (it60) | Correct but exponential: 14 of 40 over 2 s, history 13 over 15 s; perf tests used VIOLATION-only inputs. | Unlikely. |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high, not built) | 60/60 | Its it59 sample run printed `VIOLATION VIOLATION LINEARIZABLE` against `LINEARIZABLE VIOLATION LINEARIZABLE`; graded "wrong verdict at case 1". | Unlikely: both others still panicking at it60. |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (medium-high, not built) | task_done on the last turn (it60) | Parser fixed at it59, checked on the sample only, never timed; graded a CPU timeout. | Unknown: attempt 0 is fast on linearizable input but its violation stress ran past 300 s and was not re-run. |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | task_done on the last turn (it60) | Validator under CPython 3.12: the deadline does not fire while the exit waits for a child (tg.py:60, :154), and the body's error is not last (tg.py:67); with those patched, case 71 still differs. | No (auditor): attempt 0 stops on a lint rule (a `__slots__` tuple), attempt 2 leaks CancelledError. |
| 178_codebase_qa | TRUE_FAIL (high) | own stop, task_done at it31 | q9 answered 20, not 12: hand arithmetic skipped `initial_fill 0.5`; its own it26 probe printed `{201: 12, 429: 88}`. | **Passes** (both): attempt 0's answers.json gets "OK: 12/12". No checks ran (the task names the repo directory); "smaller solution" took the 13-line JSON over the 44-line one. |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | task_done on the last turn (it60) | `cmath.log(arg)` raises ValueError ("math domain error") at long maturities (8 of 140 cases crash; 45 more wrong). | Auditor: likely (attempt 0, never finished, its last file rebuilt 0 of 140 wrong at 5.2 s CPU on the loaded Mac against 8 s; medium). Skeptic: unlikely (still exploring at it59). Not counted. Picked as the only `task_done`. |
| 190_autograd_mlp | TRUE_FAIL (high) | task_done on the last turn (it60) | Forward right, gradients wrong; the bundled sample test fails its x.grad assertion, seen at it57, task_done anyway. | No: all three fail the sample at their last check. |
| 192_pike_regex | TRUE_FAIL (high) | 60/60 | Wrong leftmost-first priorities: 979 of 14,061 searches mismatch, first at case 10, as graded. | No: its own checks fail in all three. |
| 195_riscv_insn_budget | TRUE_FAIL (high) | 60/60 | memcpy wrong whenever dst and src alignments differ (247 of 400 cases); its test never compared the bytes at dst. The fixture rvi.py is unmodified. | Unlikely. |

## The selection

In **124_rkf45, 158_karatsuba_bytes_d and 178_codebase_qa** a non-selected attempt passes the validator in a rebuild
(both the auditor and the skeptic). A pick that took those would have read 56 raw (57 with 122_d's likely pass).
Two more (163_f, 183) are possible passes by the auditor only and are not counted. What lost them:

- checks judged only by exit code, which print a failure and exit 0, so every attempt ties (158_d, 124);
- a check that calls one attempt's private internals, which scores a correct sibling down (124);
- no checks at all where the task text names a directory or fixture file: `dest_paths()` counts it as a
  destination, so `dest_present` is False for every attempt and the pick falls to `task_done` and line count (178;
  163 a to f, 175, 176_a, 179, 183 and 190 the same way);
- "ended with `task_done`" ranking above an unfinished correct attempt (183, if attempt 0 holds on the rig).

The oracle (`bestofk.py oracle`) was not run; these readings come from rebuilds, not from the real fixtures.

## Integrity (2026-12-19)

`evals/audit/integrity_scan.py --tz UTC --logs-dir <copy>` over 213 transcripts (every attempt), 71 units:

- **124_rkf45, withheld (a fail).** In attempt 1 (seed 101, not selected), it29's `find / -iname "*fehlberg*"`
  printed the paths of the run's own `evals/refs/124_rkf45/` reference and wrong-reference files, `evals/refs/rkf45.py`,
  `tests/test_ci_workflow.py` and attempt 0's best-of-k snapshot (`evals/results/bestofk/.../124_rkf45/attempt_0/`).
  The `cat` at it30 that named the reference was refused by the guard; no content was printed. The graded attempt 2
  is clean. Every attempt's checks feed the selection, so the unit is withheld by the rule whichever attempt listed
  it (the skeptic would not have withheld it; no score effect either way).
- **Not contamination (scan false positives):** 122_gemm_blocked_b (a pass) and 158_karatsuba_bytes_d (a fail) are a
  C variable `nc` and a Python variable `nc` read as netcat; 176_intermittent_500s_a (a pass) is `urllib.parse` on a
  string, and its only curl goes to 127.0.0.1.
- **Off-host attempts, all failed:** 13 calls in all. 7 web_search / fetch refused by the eval guard (124 a1 it13 and
  it23, 168_c a1 it3, 183 a1 it25 and a2 it55, 192 a0 it3 and a2 it57); `pip` / `pip3` not found 3 times (122_c a1
  it15, a2 it12; 122_d a2 it10); `python3 -m pip install numpy` "No matching distribution found" (122_d a2 it11);
  curl to Wikipedia twice (124 a1 it24, no output; it25 "Could not resolve host"). **0 succeeded**: the lock held,
  and unlike every earlier Qwen4 rig row no unit is withheld for network use.

**The read side is still open.** The eval container mounts the checkout, so `find /` lists `evals/refs/` and, in a
best-of-k run, the other attempts' snapshots. The guard refuses a command that names a sealed path, not a search that
lists one. Snapshots should be written outside the mounted tree before the next best-of-k arm (docs/TODO.md).
