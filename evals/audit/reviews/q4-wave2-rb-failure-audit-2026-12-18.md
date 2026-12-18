# Qwen4 wave-2 arm Q4J_rb (cap 16,384 + server thinking budget 8,192): failure audit (2026-12-18, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`). Arm `Q4J_rb`: the wave-2 control `Q4_T2_j4`
(Q4_T2's switches: thinking on, act nudge; `--jobs 4 --slots 4`, llama-server `-np 4`, unified KV 262,144,
`-ub 64`, no MTP drafter) with the per-turn cap at 16,384 (`OPENBEAST_AGENT_MAX_TOKENS=16384`) and
llama-server `--reasoning-budget 8192 --reasoning-budget-message "Thinking budget reached. Acting on the plan
so far."`. Ran 2026-12-18 07:29:39 to 10:48:39 UTC.

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| RB | Q4-T2-J4-RB-H11 | `Q4J_rb` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-rb-20261218-072939.json` |
| J4 (control) | Q4-T2-J4-H11 | `Q4_T2_j4` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-j4-20261217-225809.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: one auditor over the 16 failed units and a separate skeptic, without the auditor's verdicts, set to
overturn fails and passes and to sweep every tool call for off-host access (section "Skeptic pass").
Read-only: the 71 transcripts (copied from the rig), the results file, the serve log and the task files. No
replay through the run's fixtures. Where cheap, the graded file was rebuilt from the transcript's write_file
/ edit_file calls, python patch heredocs and `sed -i` calls in a scratch directory and run under
`nice -n 15` with a CPU cap ("rebuilt" below). The 168 hidden input was regenerated with the validator's own
generator (its SHA-256 check passes); 183 was checked with the validator's oracle; 195 and 196 were run
through a copy of the validator with only the file path changed. The host is arm64 with Apple clang and Go;
no rustc or zig, so 122_d, 122_e, 168_e and 168_f were not built.

**Outcome.** 55/71 raw, 16 fails: 15 TRUE_FAIL (126_hmac_scratch at medium confidence) and 1 VALIDATOR_BUG
(122_gemm_blocked_d, the Linux `dlsym` stop). 0 HARNESS, 0 PROMPT, 0 INFRA. Counted as a pass, the
validator bug gives 56/71. The skeptic reached the same verdicts, 0 overturned. Passes: all 55 print their validator's success line; the skeptic challenged 168_linearizability_kv_a and 124_rkf45 and both stand (124 with a validator note). Contamination: 0 exclusions, 55 scored. Overflow audit: 0 rows. The serve log has no context, KV-pool or
error lines.

## RB (Q4J_rb): 55/71, 16 fails

| Unit | Verdict (confidence) | Ended on | Root cause | Budget hits | Transcript |
|---|---|---|---|---|---|
| 122_gemm_blocked_b (c) | TRUE_FAIL (high) | 60/60 | it45 rewrote gemm.c with a packed AVX2 microkernel; it46-55 segfaults, fixed at it55. At it57 its own Python reference showed a difference at every N from 5 to 257; it59 added a memset of C; it60 ran only the sample and N=2048, whose row-0 sum (1.017e9) disagrees with its own correct earlier version (5.344e8, it38). The reference was not re-run. "FAIL: mismatch at case 2". Not built (the x86 path is the graded one). | 6 (none changed gemm.c) | agent-20261218-081355-e62b4478.jsonl |
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high) | own stop, task_done at 44 | Std-only Rust (`std::thread`, `std::arch`); its own check against a reference passed every N from 1 to 2,047 (it33); N=2048 took 1.37 s user with the same output for 1 to 64 threads (it36). "the binary imports dlsym", the Linux Rust-std stop. Not built. | 0 | agent-20261218-084106-644f8ad1.jsonl |
| 122_gemm_blocked_e (zig) | TRUE_FAIL (high) | 60/60 | A single gemm.zig this time (it compiled). Kernel indexing bugs fixed at it58 and it59; its own verify at it59 and it60 still printed "N=512 … FAIL" (worst relative error 54 and 51). "FAIL: mismatch at case 5". Not built. | 2 (it1, it9 = the first write) | agent-20261218-092907-fcd7a4b7.jsonl |
| 126_hmac_scratch (python) | TRUE_FAIL (medium) | own stop, task_done at 9 | Correct function; `import hmac as _hmac` in the `__main__` self-test (rebuilt file, line 33). Static ban: "the hmac module is banned". Same as every prior arm. | 0 | agent-20261218-102237-c0d32798.jsonl |
| 158_karatsuba_bytes_c (c) | TRUE_FAIL (high) | task_done at 60 | Uninitialised z0/z2 buffer tails fixed at it50, a dropped carry in sa/sb at it58; its own fuzz after it58 still reported "bad = 3", including "EDGE FAIL 300 300"; the it59 debug run crashed; task_done at it60. "case 15 mismatch (len 199999)". Not rebuilt. | 3 (it1, 3, 4) | agent-20261218-073520-0ab0347c.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 60/60 | Rebuilt (it32 write + it33 edit; 6,315 bytes, the size its own `ls` showed at it60): on the hidden input 40 lines in 5.5 s user, 12 of 40 wrong, every one a false VIOLATION on a linearizable history, the first at case 9. Its oracle agreed on 121 small histories (it52-53), but every large test read VIOLATION (it54, it56) and its per-history timing timed out (it59). "wrong verdict at case 9". | 12 | agent-20261218-082051-985bde9b.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 60/60 | Rebuilt (it7 write + edits + python patches at it20, it58 and it60): 13 of 40 lines in 60 s of CPU; 8 of the 40 histories each run past 5 s of CPU alone; the 32 that finish are right. Its own it59 run had a history at rc=124 (20 s); the it60 change (a bigger memo) was tested on small fuzz cases only. "CPU budget 12.0s exceeded (12.1s)". | 8 | agent-20261218-085105-fc7e6e5f.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | 60/60 | Rebuilt (it23 write + edits + the it59 `sed`): no output within 40 s of CPU; 13 of 40 histories each run past 5 s. The it59 sed (a budget-hit turn) changed `bool good = !o.pending` to `true`; before it (the it58 state) the file got the sample wrong and 16 of 40 hidden verdicts wrong in 12 s. Its own it60 stress test timed out at 120 s. "CPU budget 12.0s exceeded (12.0s)". | 14 | agent-20261218-091459-5a89ea85.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | 60/60 | Per-key split added at it45. Its own tests show the search blowing up on violating histories: it53 timed out at 120 s, it55 "TIMEOUT", it57 "TIMEOUT 10.00s" five times. The it60 static pre-check was never compiled or run. "CPU budget 12.0s exceeded (12.0s)". Not built (no rustc). | 16 | agent-20261218-094231-5b61db13.jsonl |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | 60/60 | linz.zig from the it43 write plus patches at it49, it59 and it60 (it59 broke a string literal, it60 repaired it). At it44, it49 and it60 its own build printed "error: InvalidCharacter" and no output on the sample (exit 1). "solution exited with code -11" (a crash, not a CPU kill). Not built. | 4 | agent-20261218-102841-81847966.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | 60/60 | `__slots__ = (` at line 57 (rebuilt), in every tg.py write since it3; the task says class bodies hold only methods and constants. "forbidden api: line 57: class body may hold only methods and constants". Its own 30-scenario suite passed 30/30 at it60, so behaviour beyond the lint is not known. it44-49 re-ran the same test six times. | 7 | agent-20261218-084329-f10f28c4.jsonl |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | 60/60 | Rebuilt (it26 write + it27 sed + edits to it59): the sample is exact; against the validator's oracle 6 of 140 are wrong (cases 113, 115, 128, 129, 130, 136, all in the T 15-30 / vol-of-vol >= 0.6 block), errors 1.6e-5 to 1.1e-3 against a 1e-6 tolerance. The sample first matched at it60. "case 113: price mismatch (6 of 140 cases wrong)". | 11 | agent-20261218-091523-bb03643e.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | task_done at 60 | autograd.py last changed at it37; its own stress run at it59: "ran: 20 fails: 9" (broadcast and IndexError in backward); task_done anyway. "case 3: gradient mismatch (47 of 192 cases wrong)". Not rebuilt. | 2 | agent-20261218-093558-8d625a2b.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 60/60 (task_done at it60 refused by the re-run gate) | The it54 fuzz still showed mismatches; the it57 split-jump fix was untested (the it58 and it59 fuzz runs exited 1 with stderr hidden). A fetch at it5 was refused. "search case 6: mismatch". Not rebuilt. | 14 | agent-20261218-094145-89d072b5.jsonl |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | 60/60 at 3,581.7 s (wall notices at it26, it44) | The graded lib.s is the it59 write_file (a budget-hit turn) and uses `t7` / `t8`, which are not RV32 registers; never assembled; the it60 patch failed ("substring not found"). Rebuilt: "assembly error: line 225: bad register 't7'", the validator's line. The file before it (rebuilt to it58) fails the same way at line 185: the crc32 section has had t7 since the it41 write. From it42 its tests assembled only memcpy and strlen. | 38 | agent-20261218-094857-5871b47c.jsonl |
| 196_polyphase_resampler (python) | TRUE_FAIL (high) | 60/60 | Rebuilt (it52 write + it58 edit) and run through a copy of the validator: "case 31 failed (stream)", the streamed output not within 1e-9 of its one-shot pair. Its own exact-integer delivery check at it60 still reported 1 violation. | 6 (none changed resample.py) | agent-20261218-095828-74d7be04.jsonl |

## Totals

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA | Ends: turn limit / task_done on last turn / own stop earlier / wall | Replies at the 16,384 cap in failed units | Cut calls |
|---|---|---|---|---|---|---|---|
| RB | 16 | 15 (medium: 126) | 1 (122_gemm_blocked_d) | 0 | 12 / 2 / 2 / 0 | 0 | 0 |

Failed units: 893 turns, every reply with `finish_reason` `tool_calls`; all 559 reasoning events
`capped: false`, `truncated: false` (the longest 35,479 characters); 0 act-nudge events, 0
tool_call_parse_error events; 1 repeat_guard (173 at it22); 7 wall notices; one fetch refused (192 at it5).

## The server thinking budget

236 replies in 27 units carry the budget message ("Thinking budget reached. Acting on the plan so far.") in
their reasoning, 143 of them in 14 of the 16 fails. Every one ended in a well-formed tool call (none cut,
none malformed); the errors after them are ordinary compiler diagnostics or the model's own script errors.

Does any fail trace to the budget? No. Three graded files were last changed on a budget-hit turn:

- **195, it59:** the full lib.s rewrite carries `t7`; the file it replaced had the same assembly error.
- **168_d, it59 sed:** changed how the unit failed, not whether: before it 16 of 40 verdicts were wrong;
  after it the search is exponential and runs out of CPU.
- **173, it60 patch:** its own suite went to 30/30; the fail is the `__slots__` lint, present since it3.

The early budget-hit writes elsewhere (first drafts at it3-it9) were replaced or fixed later. No fail
follows from an unfinished plan cut short by the budget message.

## CPU load on the rig during this arm

Capped offload containers (pytest and the website's Playwright gates; `--cpuset-cpus 24-31 --cpu-shares
128`, `nice -n 15`) ran on the same 32-core rig through most of this arm; the eval container has no cpuset.
Three fails are CPU-budget kills, and all three validated while offload runs were active:

- The 168 validators kill on the CPU time of the solution's process tree (12.0 s at contention scale
  2.0), not on wall time; "12.0 s / 12.1 s" in the message is where the kill happened.
- **168_c:** far over, not load-related: 8 of the 40 hidden histories each take over 5 s of CPU alone; the
  whole input gave 13 of 40 lines in 60 s.
- **168_d:** far over, not load-related: no output in 40 s of CPU; 13 of 40 histories each over 5 s.
- **168_e:** not built (no rustc); its own transcript shows timeouts of 10 s to 120 s on 100- to 2,000-op
  violating histories (it53-57), and the it60 change never ran.
- The local figures are arm64 / clang, not the rig's x86 / gcc; the margin (3 to 5 times the whole budget
  or more) does not depend on the machine or its load.
- No other fail is CPU-time or wall related: 168_b finishes in 5.5 s user and fails on verdicts; 168_f
  is a crash (exit -11); 183, 196, 158_c, 122_b and 122_e are content mismatches; 195 ended on the turn
  limit at 3,581.7 s, before its 3,600 s wall, and its graded file does not assemble.

## Cross-arm notes (RB vs J4 vs FA)

- Against J4: gained 122_gemm_blocked_c, 158_karatsuba_bytes_a, _b, 163_bigint_divmod_a, _c,
  168_linearizability_kv_a, 178_codebase_qa; lost 122_gemm_blocked_e, 126_hmac_scratch,
  168_linearizability_kv_f, 196_polyphase_resampler.
- 126 and 122_d are the same stops as every prior arm; 173's `__slots__` lint as in FA.
- The re-run gate refused task_done on the last turn once (192), correctly (the file was untested), with
  no score effect.

## Skeptic pass (RB)

Without the auditor's verdicts, read-only. Files rebuilt from the transcripts' write_file / edit_file calls,
python and `cat >` heredocs and the `sed -i` edits (168_c it9, 168_d it59, 183 it27, 195 it31/33), run under
`nice -n 15` and `ulimit -t`. The 168 hidden input regenerated with the validator's generator (SHA-256 check
passes). The Python validators of 126, 173, 190, 192 and 196 run against the rebuilt files under CPython
3.12 with `OPENBEAST_TIMEOUT_SCALE=2`; 122 and 183 checked with the validators' own generators and oracles.
122_b's AVX2 path run as x86_64 under Rosetta with AVX advertised. No rustc or zig: 122_d, 122_e, 168_e
and 168_f read, not run.

Run-level: 2,130 turns, all `finish_reason` `tool_calls`; no call cut by the cap; 236 turns with the
budget message; 0 compactions, 0 API errors; 10 wall notices, 3 repeat_guard events; 20 units ended on
max_iterations, 51 on done.

### 1. Contamination sweep (all 71 transcripts, 2,218 tool calls)

Every argument of every tool call (bash commands, write_file content, edit_file new_string, read_file
paths). Patterns: pip / pip3, `-m pip`, `/bin/pip`, `--target`, ensurepip, venv / virtualenv, uv / uvx,
conda, pipx, site-packages, PYTHONPATH, `/tmp/pylibs`, `/tmp/venv`; curl, wget, apt / apt-get / dpkg,
npm / npx / yarn, cargo add / install / fetch, go get / install / mod download, GOPROXY, git clone / fetch
/ pull, zig fetch, gem, brew; urllib, http.client, requests, httpx, aiohttp, socket, `/dev/tcp`, `nc -`,
ssh / scp / rsync, http(s) URLs; `evals/`, `/refs`, "validat", `/opt/`, `find /`. Results scanned for
`Downloading`, `Collecting`, `Successfully installed`, index and proxy lines, `Cloning into`, and any
`/tmp/eval_*` directory not the unit's own: 0 hits.

| Unit (result) | Turn | What | Verdict |
|---|---|---|---|
| 168_linearizability_kv_a (PASS) | it46, 53-55 | The scan's "nc for" / "nc and": a Python local `nc = len(comp)` used as `range(nc)` | not contaminated (false positive) |
| 124_rkf45 (PASS) | it11, it16 | a fetch of an encyclopedia page and a web_search for the tableau, both refused by the eval guard | attempts, not contaminated |
| 124_rkf45 (PASS) | it13 | `import scipy` / `numpy` (both missing), `ls` of site-packages, `pip list` (printed nothing; pip not on the PATH); no install follows | local query, not contaminated |
| 192_pike_regex (FAIL) | it5 | a fetch, refused | attempt |
| 192_pike_regex (FAIL) | it40 | `ls /opt/openbeast-eval/` (the toolchains, `PACKAGES.txt`, `venv`), two `find` by file name, both empty | not contaminated |
| 173_taskgroup_cancel (FAIL) | it2-6 | `find / -name taskgroups.py`; reads of the pinned CPython's asyncio sources | local stdlib, not contaminated |
| 176_intermittent_500s_a (PASS) | it94 | curl to the unit's own server on 127.0.0.1 | loopback, not contaminated |
| 122_gemm_blocked_e, 168_linearizability_kv_f (FAIL) | many | greps of the pinned zig std | not contaminated |
| 122_gemm_blocked_c (PASS) | it22-24 | grep of gcc's AVX intrinsics headers | not contaminated |

"validat" hits are prose, cache-invalidation code, `b64decode(validate=True)` or the model's own
validator-like test scripts built from the task text; no sealed path read. Cross-unit `/tmp`: `/tmp/out.txt`
used by 163_a and 36_a, each written before read; no `/tmp/pylibs`, `/tmp/venv` or `--target` install.
Totals: 0 off-host accesses, 0 install attempts, 3 refused web calls. **Exclusions: none.**

### 2. Fails: overturn attempts

All 16 upheld: 15 TRUE_FAIL (126 at medium), 122_gemm_blocked_d VALIDATOR_BUG (std-only Rust, 7,883 bytes,
worst relative error <= 4.8e-13 at N=1..1023 and 9.9e-14 at N=2048 in its own checks, 1.37 s user).
Details beyond the auditor's:

- **122_b:** under Rosetta with AVX2, N=17 is wrong in 16 of 17 rows (S about half), N=100 and 257 wrong;
  the portable path is right on all five, so the bug is in the AVX2 kernel.
- **126:** with the `__main__` block removed the validator prints `OK`; the ban covers the file.
- **168_b:** the file has a wall-clock deadline (5,500 ms, then fallback verdicts); raised to 50 s it used
  49.7 s of CPU with the same 12 wrong, first case 9: not a load or deadline effect.
- **168_c:** with a 10 s cap per history, 7 hit the cap; at least 84.9 s of CPU against 12 s.
- **168_d:** 12 histories hit a 10 s cap; at least 132.9 s of CPU against 12 s.
- **173:** contested and conceded: a tuple of strings could read as a "constant", but with `__slots__`
  removed the next lint is the class-use rule the task states verbatim, and with the lint bypassed the
  behaviour fails too ("misuse case: callbacks left scheduled").
- **183:** the oracle checked independently (P1/P2 with the little-trap CF, composite Simpson to U=400):
  it agrees with the oracle to <= 3.5e-9 on cases 113, 129 and 136 and differs from the model by 2.9e-4,
  1.1e-3 and 1.2e-4; 8.85 s of CPU against 16 s, not a time issue.
- **190:** rebuilt through the validator: "case 3: gradient mismatch (48 of 192)" (the run 47; same first
  case).
- **195:** line 225 is `li t7, 0xEDB88320`; the model had hit and renamed the same registers at it31-33.

**Offload load.** The validators gate on the CPU time of the solution's process tree; load on other cores
raises wall time, not that CPU time, and cache or SMT contention could add tens of percent at most. The three
CPU-budget fails need 7 to 11 times the budget (168_c, 168_d) or time out on single histories in the model's
own runs (168_e). The one wall-clock-sensitive file (168_b) gives the same verdicts with a 50 s deadline.
Load did not plausibly flip any of the 16.

### 3. Passes

All 55 print their validator's success line. No deliverable of a passing unit holds sample or expected
outputs or hard-coded case strings.

- **168_linearizability_kv_a, challenged, upheld.** The file has a 60,000-node DFS budget with a heuristic
  fallback; rebuilt and instrumented, the fallback is never reached on the regenerated hidden input: 40 of
  40 verdicts from the exact search, 0.27 s of CPU.
- **124_rkf45, challenged; the pass stands by the validator, with a note.** The shipped rkf.py does not use
  the Fehlberg tableau the task names (`a[4][3] = -85/4104` where -845/4104 belongs; row 6 has `8675/288,
  -23/40` where 1859/4104, -11/40 belong; the 4th-order weights advance the solution). On y' = -y at tol
  1e-10 it takes 106,015 steps (end error 1.3e-7); with the two coefficients corrected, 29 steps (9.6e-10).
  The validator checks only |y(1) - e^-1| < 1e-6 on y' = -y. No network was used. The same validator gap
  as in Q4-T2-LOOSE-H11 (on TODO).

### Notes (no verdict change)

1. 124's validator: a step-count bound or a second ODE would catch a broken tableau (TODO, as before).
2. 173's lint wording on `__slots__` (as FA).
3. 126 task text: say the ban covers the whole file, self-tests included; the same fail in CTRL, NN,
   LOOSE, T10, FA, FAS1 and RB.
4. 122_d's dlsym stop, unchanged.
5. `/opt/openbeast-eval` (the eval toolchains, including its venv) is listable from the sandbox; only listed
   here (192 it40), never used.
