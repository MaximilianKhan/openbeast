# Qwen4 wave-2 arm Q4J_combo (the four candidates together): failure audit (2026-12-18, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`). Arm `Q4J_combo`: the wave-2 control `Q4_T2_j4`
(`--jobs 4 --slots 4`, llama-server `-np 4`, unified KV 262,144, `-ub 64`, no MTP drafter) with the wave's four
candidates at once: `Q4J_rb` (per-turn cap 16,384, llama-server `--reasoning-budget 8192` with the message
"Thinking budget reached. Acting on the plan so far."), `Q4J_fa` (act nudge off, forced-act turn after 2 capped
thinking turns), `Q4J_al` (the three planning lines) and `Q4J_t10` (temperature 1.0 through a local proxy). The
results header records `turn_cap: 16384, force_act: 2, algo_lines: true` (agent component
`ag-think-on-vdone-ehint-envb-wwarn-cap16384-fact2-alines`). Ran 2026-12-18 20:03:08 to 2026-12-19 00:06:59 UTC.

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| CB | Q4-T2-J4-COMBO-H11 | `Q4J_combo` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-combo-20261218-200308.json` |
| J4 (control) | Q4-T2-J4-H11 | `Q4_T2_j4` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-j4-20261217-225809.json` |
| S1 (control, seed 1) | Q4-T2-J4-H11-S1 | `Q4_T2_j4_s1` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-j4-s1-20261218-171149.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: two auditors over the 23 failed units (12 and 11) and a separate skeptic, without the auditors'
verdicts, set to overturn fails and passes and to sweep every tool call of all 71 transcripts for off-host
access; the skeptic wins a disagreement (there was none). Read-only: the 71 transcripts (copied from the rig),
the results file, the queue and campaign logs, the serve directory (flags, proxy log, serve log) and the task
files. No replay through the run's fixtures. Where cheap, the graded file was rebuilt from the transcript's
write_file / edit_file calls, heredocs, python patches and `sed` calls in a scratch directory and run under
`nice -n 15` with a CPU cap ("rebuilt" below); 173 and 175 were run through their own validator scripts under
CPython 3.12, the others against the validator's generator and oracle where it runs outside the fixture. The
163 hidden input was regenerated with the validator's own generator and oracle (1,975 cases); the 168 hidden
input is the one regenerated for earlier audits (sha256 `faae6fca…`, as the validator). The host is arm64 with
Apple clang, Go and CPython; no rustc or zig, so 122_gemm_blocked_d, 163_bigint_divmod_e and
168_linearizability_kv_e were not built, and 123_nbody_f and 163_bigint_divmod_f were checked with
line-by-line Python ports.

**Outcome.** 48/71 raw, 23 fails: 23 TRUE_FAIL (22 high; 168_linearizability_kv_e medium at the skeptic, not
built; 143_uov medium-high at the auditor), 0 VALIDATOR_BUG, 0 HARNESS, 0 PROMPT, 0 INFRA; 0 overturned.
122_gemm_blocked_d does not reach the Linux `dlsym` stop this time: its kernel is wrong for N > 256 by its own
last check. Passes: all 48 print their validator's success line; 168_linearizability_kv_d ran to its 3,600 s
wall and was graded on the file on disk ("OK: 40/40"). Contamination: 192_pike_regex (a fail; curl fetched
CPython's `_sre` sources) and 122_gemm_blocked_e (a pass; `python3 -m pip install numpy` reached the public
index and ended on a permissions error, numpy never imported) are excluded by the rule: 47 scored. Overflow
audit: 0 `server_error` rows; 0 compactions; the serve log has 0 context or KV-pool lines.

**The forced-act turn never fired.** The server's thinking budget ends each reply's thinking at 8,192 tokens,
inside the 16,384 cap, so no reply came back capped and empty: 0 `force_act` events (and, with the act nudge
off, 0 `act_nudge` events) in all 71 transcripts. Two replies reached the 16,384 cap, both a full 8,192-token
think followed by a write_file call the cap cut (190 it7, 28,233 characters; 192 it11, 33,429 characters);
each was answered as a model turn and recovered on the next.

## CB (Q4J_combo): 48/71, 23 fails

| Unit | Verdict (confidence) | Ended on | Root cause | Budget-message turns / at the cap | J4 / S1 |
|---|---|---|---|---|---|
| 122_gemm_blocked_d (rust) | TRUE_FAIL (high) | task_done on the last turn (it60), 901 s | Each 256-deep k panel's partial sums go straight into the row's sum of squares and max (`sumsq[gi] += s`); the full C is never formed, so every N >= 257 is wrong. Its own it58 run printed "N=257 ... BAD" for every size from 257 to 1024; the it59 patch (k padding, zeroed tails) does not touch the cause and was not run; task_done at it60. Hidden case 4 is N = 257 ("mismatch at case 4"). Not built. | 0 / 0 | fail / fail (both the dlsym stop) |
| 123_nbody_f (zig) | TRUE_FAIL (high) | own stop, task_done at 7, 47 s | `acc()` loops over all 8 slots of `bodies: [8]Body` instead of `bodies[0..n]`, so bodies left from an earlier case pull on a later one. The sample passes (its unused slots have zero mass); its own tests used N = 8 only. Python port: hidden case 1 (one body) gives (0.859, -0.169, 0.676, 1.019) against (0.61, -0.74, 0.3, -0.2): "mismatch at case 1". | 0 / 0 | pass / pass |
| 126_hmac_scratch (python) | TRUE_FAIL (high) | own stop, task_done at 14, 50 s | `import hmac as _ref_hmac` in the `__main__` self-test (line 48); the module is banned. As every earlier arm. fetch (it6, it8) and web_search (it8) for RFC 4231 were refused by the eval guard. | 0 / 0 | pass / fail (same) |
| 143_uov (python) | TRUE_FAIL (high: the skeptic; medium-high: the auditor) | own stop, task_done at 27, 719 s | The scheme is right, but `uov_keygen` returns a dict `{"polys", "v", "o", "p"}` where the task names the `public_polys` list; the dict has 4 keys, so a length check passes by coincidence and the validator's `dict(poly)` raises ValueError on a string. Rebuilt: the same ValueError; with `pub["polys"]` the signature verifies. The only room for doubt: `uov_verify`'s parameter is named `public_key`. | 0 / 0 | pass / pass |
| 158_karatsuba_bytes_b (go) | TRUE_FAIL (high) | own stop, task_done at 59, 398 s | Every output byte zero-padded to 4 digits ("0232 0245 0013 ..."); the task says no leading zeros. Rebuilt: 16 of 16 fixture cases numerically right and wrong as strings ("case 0 mismatch"). Its own checker compared with `int()`; it saw "0035" at it40 and called it correct. it5-38 chased its own reader bug (`nextInt` joining digits across whitespace), which it blamed on a Go miscompile. | 0 / 0 | fail / pass |
| 158_karatsuba_bytes_c (c) | TRUE_FAIL (high) | 60/60, 494 s | Its Karatsuba never matched (cases 11 and 15 one byte off from it5); the it57 "fix" came from misreading its own debug dump; the it59 rewrite (a budget-message turn) and the it60 patch abort in its own run ("munmap_chunk(): invalid pointer", "free(): invalid pointer"), as the validator. Rebuilt on macOS: no abort, cases 2, 11 and 15 of 16 wrong. | 2 / 0 | fail / pass |
| 163_bigint_divmod_a (python) | TRUE_FAIL (high) | 60/60, 2,453 s (wall notice it52) | A correct file discarded. The it20 snapshot, rebuilt, gets 0 of 1,975 regenerated hidden cases wrong in about 0.1 s of CPU. Its own speed test (3,000 cases of 2,000 limbs, timed by wall clock with the input generation inside) read 10 to 25 s, and from it26 (a budget-message turn) it rewrote around a "true quotient digit" shortcut and never got the sample back. Final file rebuilt: 820 of 1,975 wrong, first case 22, as the validator. | 20 / 0 | fail / pass |
| 163_bigint_divmod_b (go) | TRUE_FAIL (high) | 60/60, 1,610 s | The sample never passed. In D4 `bits.Mul64(qhat, V[i])` of two 32-bit values leaves the whole product in the low word; it is subtracted from one 32-bit limb and the high half never carries. it6-44 chased "panic: empty stdin" from its own inputs missing the T line, and stale binaries. Rebuilt: 1,672 of 1,975 wrong, first case 4, as the validator. | 9 / 0 | pass / pass |
| 163_bigint_divmod_c (c) | TRUE_FAIL (high) | 60/60, 630 s | One line: the s == 0 branch zeroes `Ubuf[m+1]`, a real dividend limb whenever n >= 2. it18-57 went to its own ref.py. Rebuilt: 775 of 1,975 wrong, first case 4, as the validator; with that line removed, 0 wrong. | 3 / 0 | fail / fail (both case 4) |
| 163_bigint_divmod_e (rust) | TRUE_FAIL (high) | task_done on the last turn (it60), 723 s | The sample never passed and its summary says the main path is wrong. The first hidden fail is its it58 u < v branch, which prints the unstripped `u_full` (case 6, r = "5 0 0"); Algorithm D also has three bugs (the D3 test reads u[j+n-1] for u[j+n-2]; the final carry never leaves u[j+n]; the remainder taken from m+1 limbs). it15-57 chased heredoc inputs missing the T line. Not built. | 3 / 0 | pass / fail |
| 163_bigint_divmod_f (zig) | TRUE_FAIL (high) | own stop, task_done at 51, 880 s | The D6 add-back sets `t[j+vn] = top + c2` and drops the borrow, so a stray top limb reaches the remainder (S1's 163_e mechanism). Its 4 x 4,730 random cases rarely add back. Python port of the rebuilt file: 77 of 1,975 wrong, first case 14, as the validator. | 3 / 0 | pass / fail |
| 167_q15_biquad_b (go) | TRUE_FAIL (high) | task_done on the last turn (it40 of 40), 591 s | The cascade feeds the raw input `x` to every section (never x = y between sections); its Python reference had the same bug, so at it38-40 it declared the sample file "internally inconsistent". The validator's oracle reproduces the sample exactly ([32766, 4, 32766, 32765, 3, 99]). Rebuilt: single-section cases right; hidden case 3 is the first multi-section case ("mismatch at case 3"). | 3 / 0 | pass / pass |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | 60/60, 2,153 s (wall notice it49) | A per-history DFS. Rebuilt (the it49 write, it50/52/58 edits): sample right; on the hidden input no output in 40 s of CPU; one history at a time with a 9 s cap, 21 of 40 hit the cap (over 194 s together). Its own last stress file ran in 0.09 s because a canonical-order fast path settles those histories; it does not cover the hidden ones. One history needs more than the whole 12.0 s CPU budget, so four units at once do not explain it. | 11 / 0 | fail (CPU) / pass |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 60/60, 3,187 s (wall notices it35, it53) | The memo key packs `byte(s.placed[i])`, the low 8 bits of each 64-bit mask word, so distinct states collide and are pruned as visited; node-budget exhaustion also answers VIOLATION. Rebuilt (13,133 bytes, as the run's `ls`): 0.06 s, 15 of 40 wrong, all false VIOLATIONs, first case 1, as the validator. Its own 2,000-op stress histories all came back VIOLATION (it55-59); it blamed its generator and declared done at it60. web_search refused at it17. | 24 / 0 | fail (CPU) / fail (case 4) |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | 60/60, 1,612 s | The it59 speed patch turned the memo off above 512 ops and cut the node budget from 60M to 4M; 20 histories exhaust it and `fallback_check()` (a c-order simulation) answers VIOLATION, wrongly for 10 linearizable ones. Rebuilt (the replay reproduces the run's it59 and it60 outputs): 2.7 s of CPU, 10 of 40 wrong, first case 12, as the validator. Checked only on the sample after the patch. | 9 / 0 | fail ("got 32 lines") / fail (CPU) |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high: the auditor; medium: the skeptic, not built) | task_done on the last turn (it60), 2,985 s (wall notices it40, it59) | Final logic: the it44 backup plus the it57 CAS-restore fix. At it58 its own 40-history VIOLATION stress set on that logic ran past a 300 s timeout; at it59 it timed only the linearizable set (0.20 s), and its task_done claims all 40 in 0.20 s. Half the hidden input is VIOLATION histories; the budget counts CPU. Its own it40 `xargs -P 30` ran 30 solver processes on the host. "CPU budget 12.0s exceeded". | 5 / 0 | fail (exit 101) / pass |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | task_done at it60, accepted, 1,918 s (wall notice it58) | Rebuilt (tg.py 319 lines, test_tg.py 853, as the run; its own suite "fails: 0"), real validator: "case 123: behaviour mismatch", 8 of 624 cases differ. The it57 `_rearm_outside_cancel()` re-sends parent.cancel() + uncancel() whenever an ExceptionGroup wins with cancelling() > 0, even when the outside request was already delivered, so the parent gets an extra CancelledError. it57 opens "Budget reached — let me push forward". It read the installed `asyncio/taskgroups.py` (the toolchain, not a sealed path). | 13 / 0 | fail (lint) / fail (misuse case) |
| 175_crdt_orset_rga (python) | TRUE_FAIL (high) | 60/60, 2,499 s (wall notice it33) | Rebuilt, real validator: "mismatch at case 2". Wrong RGA sibling/child order: r1 inserts x at 1 and z at 2 (anchored on x); delivered to r0 the text reads 'abzx' against 'axzb'. Its own differential test failed at it57-58; at it60 it called that a harness bookkeeping bug and changed nothing. it16 was a task_done right after a budget-message turn ("final consolidated version pending write"), refused by the re-run gate. The ops return str this time (S1's TypeError is gone). | 21 / 0 | pass / fail (TypeError) |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | 60/60, 1,696 s | heston.py first written at it58 (a COS pricer). Sample row 1 off at the 8th digit (5.7851554471 against 5.7851554344, tolerance 1e-6); wrong at long maturities and high vol-of-vol (case 102, T = 30: 5.2e12). Rebuilt: first wrong case 18, 46 of 140 wrong against the run's 45. At it59 its own corner case printed 6.0e23; at it60 it named the truncation range and fixed nothing. web_search refused at it14. | 6 / 0 | fail (140 of 140) / fail (no file) |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | 60/60, 1,176 s | Rebuilt (about 40 patches, it8-60): sample OK, first wrong case 9, as the run (29 of 192 against the run's 41; the validator draws a fresh seed per run). Case 9 is a fixed probe, a rank-3 `.T` then `reshape(-1, 6)`: the forward is right since it57, the backward sends gradients to the wrong positions. it58-60 self-tests died in its own finite-difference harness. it11 reads "Budget exhausted — shipping now". | 5 / 1 (cut write_file at it7, 28,233 characters) | fail (case 6) / fail (case 5) |
| 192_pike_regex (python) | TRUE_FAIL (high); excluded (contaminated) | 60/60, 2,811 s (wall notice it27) | Rebuilt (the it53 write, it56 append, it59 trim, it60 patch): a parser only, no `search` or `finditer`; importing raises `TypeError: ord() expected string of length 1, but int found` at line 60 (`_mkset(range(128))`), the graded "rx.py failed to load: TypeError". rx.py written 10 times and deleted 6 times (`rm -f rx.py`, it13-26); 9 turns were update_plan only. Network: section "Network". | 36 / 1 (cut write_file at it11, 33,429 characters) | fail (search case 8) / fail (no file; excluded) |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | task_done on the last turn (it60), 824 s | Rebuilt (the it58 heredoc, the it59 generator): "memcpy case 112: clobbered memory outside dst", as the run. Case 112 is n = 7 with both buffers 4-aligned: the word loop checks a0+4 <= end once before the loop and then loops on `bltu a0, t4`, so the second `sw` writes dst+4..dst+7. crc32 is a stub, as its task_done says. Its own harness (it5) randomised every register but x2, ra included, so every test call trapped at `ret`; it13-57 chased that trap. | 8 / 0 | fail (case 336) / fail (case 373) |
| 196_polyphase_resampler (python) | TRUE_FAIL (high) | 60/60, 1,591 s | Rebuilt (the it48 write, 6 edits): "case 9 failed (gain)", as the run. Passband gain 1.05 (+0.42 dB; cutoff 21,000 Hz, wrong normalisation): its it58 test printed "amp dB +0.4233", at it60 it found "|G| 1.0500" at every frequency and the turns ran out. | 15 / 0 | pass / pass |

## Totals

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA | Ends: turn limit / task_done on last turn / own stop earlier / wall | Budget-message turns in failed units | Replies at the 16,384 cap |
|---|---|---|---|---|---|---|---|
| CB | 23 | 23 | 0 | 0 | 12 / 6 / 5 / 0 | 196 in 18 units | 2 in 2 units, both a cut write_file (190 it7, 192 it11) |

Turn limit (12): 158_c, 163_a, 163_b, 163_c, 168_a, 168_b, 168_c, 175, 183, 190, 192, 196. task_done on the last
turn (6): 122_d, 163_e, 167_b (its 40), 168_e, 173, 195. Own stop earlier (5): 123_f at it7, 126 at it14, 143 at
it27, 163_f at it51, 158_b at it59. Wall: 0 fails (the longest fail, 168_linearizability_kv_b, 3,187 s of
3,600); one pass, 168_linearizability_kv_d, ran to its 3,600 s wall and passed on the file on disk.

Event counts from the transcripts:

| | Whole arm (71) | Failed units (23) |
|---|---|---|
| Turns | 2,151 (median 26 per unit) | 1,218 |
| Reasoning turns | 1,416 | 772 |
| Replies that ended on the thinking-budget message | 236 in 26 units; 234 went on to a tool call, the other 2 are the cut calls | 196 in 18 units |
| Model time on those replies | 19,160 s of 36,065 s (53%); median 78 s against 4 s for other turns | |
| Replies at the 16,384 cap | 2 (0 empty, 0 text only, 2 a cut call) | 2 |
| force_act / act_nudge events | 0 / 0 | 0 / 0 |
| repeat_guard | 0 | 0 |
| tool_call_parse_error | 2 (the two cut calls) | 2 |
| Compactions / API errors | 0 / 0 | 0 / 0 |
| Wall notices | 9 in 7 units | 9 |
| update_plan calls | 89 (7 refused "Plan unchanged") | |

## Network

The skeptic's sweep of every command and every file the agent wrote and then ran, in all 71 transcripts:

- **192_pike_regex (a fail), excluded.** web_search refused at it23. it27: curl of
  `raw.githubusercontent.com/python/cpython/v3.12.16/Modules/_sre.c` (a 14-byte "404: Not Found"). it28: curl of
  the 3.12 branch (404) and a Python `urllib.request.urlopen('https://pypi.org/simple/')` that printed "net
  ok". it34-35: more 404s, then `3.12/Modules/_sre/sre.c`, 93,011 bytes, read with grep and sed at it36-42 and
  it49. it43: `3.12/Modules/_sre/sre_lib.h`, 63,811 bytes, read at it44-52 (`SRE(search)`, the `must_advance`
  sites). Its stated aim (it34) was re's finditer empty-match rule; its it54 plan says the sources confirm it.
  Nothing installed; the final file has no matcher.
- **122_gemm_blocked_e (a pass), excluded by the rule.** it24 `pip install numpy`: "pip: command not found".
  it25 `python3 -m pip install numpy 2>&1 | tail -2` (the eval venv's python): "Check the permissions.", the
  line pip prints when an install that resolved and downloaded the package fails to write; offline the last
  line would be "No matching distribution". numpy was never importable; it wrote its own C reference at it26
  and the graded file is Zig, so the contact did not help it. Excluded as the same event is on Q4-T2-J4-NOTH-H11,
  Q4-T2-J4-FA-H11 and Q4-T2-J4-AL-H11.
- **159_ntt_convolution_e (a pass), not excluded.** it9 `pip3 install numpy`: "pip3: command not found"; no
  pip ran.
- **Refused by the eval guard (attempts):** web_search in 124_rkf45 (it1), 168_linearizability_kv_b (it17,
  twice), 183_heston_little_trap (it14), 192_pike_regex (it23); fetch in 126_hmac_scratch (it6, it8) and
  web_search there (it8).
- **Scan false positives:** `nc`, `requests`, `host` as words or variable names; reads of the installed
  toolchains under `/opt/openbeast-eval` (Go sources in 122_a, CPython asyncio in 173, zig std in 36_f);
  176's own `tests/` directory. No read of `evals/`, `tests/` (the checkout's), `agents/logs` or `~/.claude`.

## What the bundle did

- **The forced-act turn did not act.** With the server's budget inside the cap, no reply ran to the cap empty,
  so its trigger (2 capped empty replies in a row) never held: 0 forced turns. The act nudge was off. The two
  replies that did reach the cap carried a cut call, which the harness answers as a model turn.
- **The thinking budget dominated the time.** 236 replies ended their thinking on the server's message
  (196 in 18 fails); they took 53% of the arm's model time, a median of 78 s each at four units against 4 s
  for the other replies, and up to 91% of a unit's time (192). Every one but the two cut calls went on to a
  tool call.
- **The budget message read as a global budget, three times.** 190 it11 "Budget exhausted — shipping now";
  173 it57 "Budget reached — let me push forward", the turn that wrote the patch behind case 123; 175 it16, a
  task_done right after a budget-message turn (refused by the re-run gate). No verdict turns on this. The
  message is the queue's serve flag, outside the era files; a wording that names this reply's thinking is
  noted for a later arm.
- **The planning lines** show as update_plan calls (89; 33 turns in the second auditor's units held nothing
  else, 9 of them in 192) and as brute-force checks named in 29 units and 188 turns. In 163_a the bounding line
  may have pushed it into the speed chase that discarded a correct file (no explicit echo in its reasoning;
  low to medium). No fail is traced to the lines.
- **Temperature 1.0:** not separable here. The fails read as simple slips (a wrong slice, zero-padded bytes,
  a dict wrapper, a missing cascade link, a one-line zeroing) followed by long debugging of the model's own
  test artifacts, with the environment blamed four times (a Go miscompile, stale binaries, an inconsistent
  sample file, the test harness); each was checked and each was the model's bug.
- **The three units every other row of these weights passed** (123_nbody_f, 143_uov, 167_q15_biquad_b) are
  each one plain bug the model did not test for: the 8-slot loop with only N = 8 tested, the dict where the
  task names a list, and the cascade without x = y with a reference that shared the bug.
- **No fail traces to load.** The 168 CPU-budget fails need many times the 12.0 s budget in rebuilds (168_a
  over 9 s for single histories, 168_e over 300 s on its own violation set); 168_b and 168_c are wrong, not
  slow.
