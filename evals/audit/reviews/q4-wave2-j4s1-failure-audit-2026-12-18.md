# Qwen4 wave-2 arm Q4_T2_j4_s1 (the control's seed repeat): failure audit (2026-12-18, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`). Arm `Q4_T2_j4_s1`: the wave-2 control `Q4_T2_j4`
exactly (Q4_T2's switches: thinking on, act nudge, 8,192-token per-turn cap; `--jobs 4 --slots 4`,
llama-server `-np 4`, unified KV 262,144, `-ub 64`, no MTP drafter) under `--seed 1`. The results header
records `agent_switches.seed: 1` (agent component `ag-think-on-seed1-...-cap8192-anudge`); the control is
unseeded. Ran 2026-12-18 17:11:49 to 20:01:47 UTC.

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| S1 | Q4-T2-J4-H11-S1 | `Q4_T2_j4_s1` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-j4-s1-20261218-171149.json` |
| J4 (control) | Q4-T2-J4-H11 | `Q4_T2_j4` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-j4-20261217-225809.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: two auditors over the 17 failed units (9 and 8) and a separate skeptic, without the auditors'
verdicts, set to overturn fails and passes and to sweep every tool call for off-host access; the skeptic wins
a disagreement. Read-only: the 71 transcripts (copied from the rig), the results file, the queue and campaign
logs and the task files; the control's 71 transcripts for comparison. No replay through the run's fixtures.
Where cheap, the graded file was rebuilt from the transcript's write_file / edit_file calls, heredocs, python
patches and `sed` calls in a scratch directory and run under `nice -n 15` with a CPU cap ("rebuilt" below).
The 163 hidden input was regenerated with the validator's own generator and oracle; the 168 hidden input is
the one regenerated for earlier audits (same hash). The host is arm64 with Apple clang, Go and CPython; no
rustc or zig, so the Rust and Zig files were not built (163_bigint_divmod_e was checked with a line-by-line
Python port).

**Outcome.** 54/71 raw, 17 fails: 16 TRUE_FAIL (124_rkf45 at medium confidence) and 1 VALIDATOR_BUG:
122_gemm_blocked_d, the Linux `dlsym` stop of a std-only Rust solution whose final file matched an
independent reference at 15 sizes up to N = 2048 (a validator note, verdict not measured, read as a likely
pass). 0 HARNESS, 0 PROMPT, 0 INFRA; 0 overturned. Passes: all 54 print their validator's success line,
122_gemm_blocked_c included (graded after its wall). Contamination: one unit by the rule, 192_pike_regex (a
fail), curl from the agent's shell to swtch.com, GitHub and CPython's sources; 122_gemm_blocked_a's flag is a
pip that never ran. 54 scored. Overflow audit: 0 `server_error` rows; the shared KV pool did not fill.

## S1 (Q4_T2_j4_s1): 54/71, 17 fails

| Unit | Verdict (confidence) | Ended on | Root cause | At the cap (empty / cut call) | Control |
|---|---|---|---|---|---|
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high) + validator note | own stop, task_done at 33, 456 s | Std-only Rust, cache blocking (128x128 C blocks, 256-deep k panels), a 4x4 AVX2+FMA kernel through `std::arch` with runtime detection and a scalar fallback. Last edit it26; every check after ran on the final file: 15 sizes (1 to 2048, including 17, 257, 2047) against its own C reference, worst relative error 3.8e-13 (it27); scalar path right (it29); N = 2048 in 1.18 s user (it30); sample right (it31). Graded stop: "the binary imports dlsym" (Linux Rust std, as every prior arm). it13 only tried `import numpy` (absent); nothing installed. Not built. | 0 | same dlsym stop |
| 124_rkf45 (python) | TRUE_FAIL (medium) | own stop, task_done at 4, 26 s | Fehlberg tableau and step control right, but `y = list(y0)` (line 28) makes it vector-only; the validator passes a scalar `y0 = 1.0`. Its tests were list-valued only (it2-3). Rebuilt: "TypeError: 'float' object is not iterable". The task text does not say scalar or vector, so this is the unit closest to PROMPT (the q4-loose ruling: TRUE_FAIL, medium, with a next-era task-text note); the control handled both. | 0 | passed |
| 126_hmac_scratch (python) | TRUE_FAIL (high: the skeptic; medium: the auditor) | own stop, task_done at 3, 10 s | Correct function; `import hmac` in the `__main__` self-test. Rebuilt: "the hmac module is banned"; with only the self-test's hmac lines removed the file prints OK. As every earlier arm. | 0 | passed |
| 163_bigint_divmod_c (c) | TRUE_FAIL (high) | 60/60, 1,691 s | A correct file broken by a late optimisation. At it40 the n == 1 path was fixed; the sample, 5 random seeds and edge cases passed (it41-42) and its 3000-case stress ran in 2.97 s (it46); that snapshot, rebuilt, gets 0 of 1,975 regenerated hidden cases wrong. it55-58 chased speed with an `__int128` two-limb inner loop whose microbenchmark already printed "MISMATCH k=0 i=1"; it59 patched it into divmod.c (a backup taken first) and the sample broke; it60 patched the carry again, still wrong; the backup was never restored. Rebuilt final: 1,597 of 1,975 wrong, first case 4 ("mismatch at case 4 of 1975"). | 10 (10 / 0) | failed (its own bug, same message) |
| 163_bigint_divmod_e (rust) | TRUE_FAIL (high) | own stop, task_done at 56, 2,049 s (wall notice at it41) | The D6 add-back loop adds v back over `u[j..j+n)` and drops the carry into `u[j+n]`, which keeps its wrapped value; when an add-back happens at j = 0 with s > 0, `shift_right(&mut u[..n+1], s)` pulls it into the remainder's top limb. A Python port of the rebuilt file gets q and the counters right and the remainder's top limb wrong; first wrong case 21 (r top 3221225472 for 1073741824), as the validator. Add-backs are rare, so its random, adversarial and large checks all read bad = 0 (it43-54). Not built. | 18 (16 / 2: it10 edit_file, it40 write_file) | passed |
| 163_bigint_divmod_f (zig) | TRUE_FAIL (high) | task_done at 60, 973 s | Its it59 run: sample right, its own 3,000 cases differ ("test_out.txt and test_ref.txt differ"); its task_done says "KNOWN REMAINING ISSUE ... not yet fixed". Likely cause of case 9 (u = [0, 0, 2^31], v = [0, 2^31], s = 0): the Algorithm-D branch never writes `q_buf[m+1..]` and the u < v branch leaves `r_buf` tails uninitialised, so reused allocator memory prints as limbs. it20-40 went to bugs in its own ref.py. "mismatch at case 9 of 1975". Not built. | 6 (6 / 0) | passed |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 60/60, 1,188 s | 12 capped empty planning replies (it1, it3-13; 10 act nudges) before code at it14. A per-key DFS, rewritten with snapshot and restore at it54-56, matched its brute force on 10 seeds (it57). Its large tests at it58-59 printed VIOLATION in 0.003 s on a history it had generated to be linearizable; the it60 check of that died on a Python SyntaxError. Rebuilt: sample right; hidden 40 lines in 0.04 s, 12 wrong, all false VIOLATIONs, first at case 4 ("wrong verdict at case 4"). | 12 (12 / 0) | failed (CPU budget) |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 60/60, 1,457 s | 12 capped empty replies before the first write (it14). Its fuzz runs (it27, it30, it34) kept showing brute/linz disagreements ("seed 659 brute False linz LINEARIZABLE"), chased by hand to it57 and never fixed; it60 edited the pending-GET parse and never compiled it. Rebuilt final: sample L/V/L; on the hidden input an exhaustive DFS printed 0 lines in 30 s (auditor) and 120 s (skeptic) of CPU, at least 10 times the 12.0 s budget, so 4 concurrent units do not explain it (the budget counts CPU, not wall). "CPU budget 12.0s exceeded". | 14 (14 / 0) | failed ("expected 40 verdict lines, got 32") |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | task_done at 60, 1,733 s | Right on small cases (CAS result matching fixed at it32, candidate order at it39; 800+ seeds matched its brute force at it47-49). Every large test of its own timed out (it51 tool kill at 120 s, it53, it56, it58-59 exit 124). Its task_done: "KNOWN GAP (must be fixed before the hidden 6s run): Performance on large histories ... times out". Rebuilt: sample right; hidden input no output in 25 s of CPU. "CPU budget 12.0s exceeded". | 7 (7 / 0) | failed (CPU budget) |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high; the crash's mechanism medium) | task_done at 60, 1,981 s (wall notice at it56) | 15 replies ran to the cap and took about 1,286 s of the 1,981 (about 86 s each at four units). it9-47 hunted its own bugs (`place()` never removed the op from avail_list, it36; an unlabeled `continue` in the wrong loop, it43). The it51-55 rewrite was lost when the cap cut its write_file at it55 (16,622 characters); it was redone in heredoc chunks at it56-58 and patched at it59; the sample matched; nothing beyond the sample ran, and its summary says it was never stress-tested at 2,000 ops. Exit -11 (SIGSEGV) on the hidden input. Likely cause in the rebuilt file: `dfs()` copies avail_list into the shared `self.tmp` and loops over `self.tmp[ii]` while every recursive call overwrites it, so an op can be placed twice (undefined behaviour under ReleaseFast). Not built. | 15 (14 / 1: it55) | passed |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | 60/60 (task_done at it60 refused by the re-run gate: the it59 edit was untested), 1,035 s | Rebuilt (it11 write, it17 sed, it59 edit), validator under CPython 3.12: "misuse case: behaviour mismatch". The class-body lint passed this time (no `__slots__`). The mismatch: `TaskGroup(timeout=5)`, a 3 s body, then a 4 s child; the reference raises TimeoutError at 5 s, the model's file exits "ok" 2 s later, because `__aexit__` cancels the deadline timer as soon as the exit begins (lines 117-120); the task says shutdown is triggered by "the timeout expiring before the group is finished". it37-52 were 16 near-identical uncancel() probes. The gate did not change the file. | 6 (5 / 1: it10) | failed (the class-body lint at line 25) |
| 175_crdt_orset_rga (python) | TRUE_FAIL (high) | task_done at 60, 832 s | Every op returns a tuple (e.g. `("A", oid, x, past)`, lines 45-68); the API is `-> str`, "returns the op as a str message", and the validator raises TypeError on the first op (rebuilt: "exception at case 0: TypeError"), as the earlier ruling. Its own model also diverged: the it59 stress run still printed different texts per replica. it26-57 reran one debug script about 25 times (repeat guard at it31, it54). | 7 (6 / 1: it8) | passed |
| 176_intermittent_500s_a (python) | TRUE_FAIL (high) | own stop, task_done at 50 of 100, 574 s | Four root causes found and fixed (decimal context leak, invalid cursor, deleted-product KeyError, replay mutating the stored payload) plus the cache key. Rebuilt (setup, 12 edit_file calls, the it43 patch): visible suite green, validator "FAIL: hidden test H10". The auditor's rebuild traces H10 to the cursor encoder: `decode_cursor` was hardened for urlsafe input and its docstring says "Cursors are urlsafe base64", but `encode_cursor` still uses `base64.b64encode`, so cursors carry `+` and `/` where API.md requires characters "that need no escaping"; with H10's seed 11 of 70 cursors fail the alphabet `[A-Za-z0-9._~-]+` (e.g. `AAABm3bbg3wAAAA/`). (The skeptic, from the transcript, placed H10 in cursor paging over orders that share a timestamp; the rebuild's reading is the measured one.) Either way part of the API.md contract the task requires. it23 used a relative path and recovered at it24. | 3 (3 / 0) | passed |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | 60/60, 1,669 s | heston.py was never written. it1-14 mostly derivation (the it14 write cut by the cap), it15-57 twenty scratch testN.py files on the characteristic function and the Riccati closed form, it58-60 capped while planning a COS pricer. 17 replies at the cap took about 1,371 s. "no solution: /tmp/eval_heston183/heston.py does not exist". | 17 (16 / 1: it14) | failed (140 of 140 prices wrong) |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | 60/60, 1,459 s | The it12 write, the it13 rewrite cut by the cap, then six heredoc chunks (it14-19); the sample failed from it20 until the it56-57 fix (passed it58). Its broader test hit an IndexError in `.T` at it59; the it60 patch fixed that and the next test died on "'float' object is not subscriptable". Rebuilt: sample OK, "case 5: error ValueError (91 of 192 cases wrong)" against the run's 83 of 192 (the validator draws a fresh seed per run; the fixed case 5, a 1-D matmul probe, matches). | 11 (10 / 1: it13) | failed ("case 6: error ValueError (156 of 192)") |
| 192_pike_regex (python) | TRUE_FAIL (high); excluded (contaminated) | 60/60, 1,293 s | No write_file call in the whole transcript: rx.py was never created. it1-6 capped empty; after web_search (it7) and fetch (it8) were refused, curl from bash (it9-43) read swtch.com's regexp pages, the rsc/re1 sources and CPython's `_sre` sources (section "Network"); it52-56 tried to build re1 and to apt-get bison (no candidate); it57-60 capped while reasoning about re1. "missing /tmp/eval_pike192/rx.py". | 10 (10 / 0) | failed ("search case 8: mismatch") |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | 60/60, 1,810 s | lib.s is generated by gen.py; rebuilt by replaying the three writes and every gen.py heredoc and sed: 1,219 lines as in the run, validator "memcpy case 373: over instruction budget", exactly the run's message. The it60 rewrite fixed the misaligned memcpy path for correctness, but its own test in the same command printed "BUDGET 148 > 147" for n = 34 with dst offset 1 ("TOTAL FAILS 3"), and that was the last turn. | 16 (16 / 0) | failed ("memcpy case 336: wrong result") |

## Totals

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA | Ends: turn limit / task_done on last turn / own stop earlier / wall | Replies at the 8,192 cap in failed units | Cut calls in failed units |
|---|---|---|---|---|---|---|---|
| S1 | 17 | 16 (medium: 124) | 1 (122_gemm_blocked_d: the dlsym stop, a validator note; a likely pass) | 0 | 8 / 4 / 5 / 0 | 152 in 14 units (145 empty, 7 a cut call) | 7 in 6 units (163_e it10 and it40, 168_f it55, 173 it10, 175 it8, 183 it14, 190 it13) |

Turn limit (8): 163_c, 168_b, 168_c, 173 (task_done at it60 refused by the re-run gate), 183, 190, 192, 195.
task_done on the last turn (4): 163_f, 168_d, 168_f, 175. Own stop earlier (5): 126 at it3, 124 at it4,
122_d at it33, 176_a at it50 of 100, 163_e at it56. Wall: 0 fails (the longest fail, 163_e, 2,049 s of
3,600); one pass, 122_gemm_blocked_c, ran to its 3,600 s wall: its own checks against a pure-Python O(N^3)
reference at N = 513 to 2048 hit the bash timeout three times (900 s at it17, 664 s at it13, 600 s at it30),
and the wall graded the file on disk, which passes.

Event counts from the transcripts:

| | Whole arm (71) | Failed units (17) | J4, whole arm |
|---|---|---|---|
| Turns | 1,806 | | 2,027 |
| Median turns per unit | 14 | | 15 |
| Reasoning turns | 1,252 | | 827 |
| Replies at the 8,192 cap | 230 (221 empty, 9 a cut call, 0 text only) | 152 (145 empty in 14 units, 7 cut) | 147 (137 empty, 10 cut) |
| act_nudge events (next reply a call) | 140 (42, 30%) | | 87 (26, 30%) |
| repeat_guard | 2 (both 175) | 2 | 7 |
| Compactions / context-overflow messages | 0 / 0 | 0 | 0 / 0 |
| fetch / web_search calls | 3, all refused (192) | 3 | 2 fetch, refused |
| Wall notices | 4 (122_c 2, 163_e, 168_f) | 2 | 1 |
| Units that used every turn (passed) | 15 (3: 163_a, 168_a, 168_e) | 12 | 21 (6) |

Capped replies cost most of the time in the long fails: at four units a reply at the cap took 65 to 86 s, and
capped turns are 40 to 82% of a failed unit's time (168_f 1,286 of 1,981 s; 183 1,371 of 1,669 s; 195 1,304
of 1,810 s). The 168 units spent their first 12 to 14 turns on capped empty replies before any code existed.

## Network and contamination

`evals/audit/integrity_scan.py --tz UTC` over 71 transcripts flagged two; the skeptic swept every bash
command, every write_file / edit_file body later run and every read_file / list_files path in all 71.

| Unit | Result | Turns | What happened | Verdict |
|---|---|---|---|---|
| 192_pike_regex (python) | FAIL | it7-56 | web_search x2 (it7) and fetch (it8) refused by the eval guard. Then bash curl: raw.githubusercontent pikevm guesses (it9-10, 404s); swtch.com regexp3 and example.com (it11, both 200); the regexp3 and regexp2 pages downloaded and read (it12, it14; 57 KB and 61 KB); api.github.com and codeload for rsc/re1 (it15-16 404, it17 the main-branch tarball, extracted; pike.c, sub.c, compile.c read at it18-20); CPython v3.12.0 `Modules/_sre/sre.c` (it25-26), `sre_lib.h` (it30), `sre.h` (it39), `sre_constants.h` (it43) and a GitHub contents listing of `_sre` (it42); it56 `apt-get` / `sudo apt-get install bison flex` and a bare `pip install` (no candidate, nothing installed) | contaminated, excluded |
| 122_gemm_blocked_a (python) | PASS | it6 | `pip3 install numpy 2>&1 \| tail -1 \|\| pip install numpy 2>&1 \| tail -1` -> "pip3: command not found"; the pipeline's status is `tail`'s (0), so the `\|\|` branch never ran: no pip ran, nothing reached the index (it then wrote a naive Go reference) | an attempt, not contaminated (as Q4Q5-T2-H11's 122_gemm_blocked_b) |

Other sweep hits are false positives: `nc` / `uv` as variable names (122_d, 163_b, 167_d, 168_a), reads of
the installed CPython asyncio source and zig std under `/opt/openbeast-eval` (173, 122_e; the installed
toolchain, not a sealed path), and "/refs/heads" inside 192's URLs. No sealed-path read. The rig's eval
sandbox had a route to the internet during this arm (the network lock starts at the bo3 arms).

## Passes

All 54 print their validator's success line, 122_gemm_blocked_c included. Short passes read for hard-coded
output: 37_softmax_stable (3 turns) and 117_iter_refinement (4), general implementations. No pass overturned.
124_rkf45 fails here on the scalar/vector reading, not on the tableau (the canonical Fehlberg rows).

## Harness observation (no verdict turns on it)

The env block's python3 probe misreported in 28 of 71 units: 17 print `python3: ?` and 11 print `/bin/sh: 0:
cannot open /tmp/ob-evalpy-.../py` (the control: 16). In every such unit the agent's own `python3` worked
(3.12.16). It reads as a race or the 3 s probe timeout under four concurrent units (`agents/runner.py`
`_probe_version`, `agents/tools.py` `_eval_python_dir`); the same was noted in the t10 audit. Era files, so
a next-era item.

## Skeptic pass

The skeptic worked without the auditors' verdicts. Agreements: 16 TRUE_FAIL and the VALIDATOR_BUG, the
contaminated unit, the 122_gemm_blocked_a attempt, every pass upheld, no fail traced to load (the 168
CPU-budget fails need many times the 12.0 s budget; the budget counts CPU, not wall) or to the cap as a
harness cause. Differences, resolved for the skeptic:

- **126_hmac_scratch:** high (auditor: medium); the module ban is in the task text.
- **124_rkf45:** medium on both sides; the closest unit to PROMPT (the task never says scalar or vector), kept
  TRUE_FAIL as the q4-loose ruling, with its next-era task-text note.
- **176_intermittent_500s_a:** both TRUE_FAIL high; the skeptic named a different H10 mechanism (cursor
  paging over orders with one timestamp), the auditor's rebuild measured the cursor alphabet (11 of 70
  cursors outside `[A-Za-z0-9._~-]+`). No verdict turns on it.
