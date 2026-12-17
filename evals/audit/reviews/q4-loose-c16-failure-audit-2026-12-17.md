# Qwen4 looser-harness arm Q4_T2_c16: failure audit (2026-12-17, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`), tree `6c6f095f` (clean), one unit at a time,
`-ub 64`; run 2026-12-17 08:27:40 to 12:53:29 UTC, after the three arms of
[`q4-loose-failure-audit-2026-12-17.md`](q4-loose-failure-audit-2026-12-17.md) (CTRL, C32, NN; same queue,
tree, file and serve).

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| C16 | Q4-T2-C16-H11 | `Q4_T2_c16` (per-reply cap 16,384) | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-c16-20261217-082741.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: one auditor over the 16 failed units, and a separate skeptic, without the auditor's verdicts,
set to overturn fails and passes. Read-only: the 71 transcripts (copied off the rig), the results file
and the task files. **No replay through the fixtures and no validator run** (the rig was running the
next arm, `Q4_loose`). Where cheap, final files were rebuilt from the transcripts and run outside any
fixture on generated inputs ("rebuilt" below). No row ended on a server error, an API error or an
interpreter failure; 0 compactions; overflow audit 0 rows.

**Outcome.** 15 of 16 fails TRUE_FAIL (all high confidence), 1 VALIDATOR_BUG (122_gemm_blocked_d, the
Linux `dlsym` stop, as in CTRL and C32); the skeptic agreed on all 16, 0 overturned. Of the 55 passes,
the skeptic challenged one, 124_rkf45 (off-host access, below), which the board excludes; 0 others.

## C16 (Q4_T2, 16K cap + act nudge)

Arm `Q4_T2_c16` = Q4_T2 (act nudge on, harness11, era `f6f53e9a3829b1fd`, tree `6c6f095f`, clean) with the per-reply cap doubled to 16,384 tokens (server `reasoning_budget` 16384); nothing else changed. Results `...-q4-t2-c16-20261217-082741.json`: 55/71 passed, 16 failed. 0 compactions, 0 API errors, no wall stop (one wall notice, 192 at it32). Transcript-based audit: no replay through fixtures, no validator run. "Rebuilt" = the final file was rebuilt from the transcript's write_file / edit_file calls (and the bash `sed -i` / python edits it ran) into the scratch `work/` dir and run outside any fixture on generated inputs. Rust and Zig sources could not be built locally (no rustc / zig); those are read, or ported where noted.

| Unit | Verdict (confidence) | Ended on | Root cause | Empty | Transcript |
|---|---|---|---|---|---|
| 122_gemm_blocked_d (rust) | VALIDATOR_BUG (high) | own stop, task_done at 49 | Std-only Rust with `std::thread::scope` and AVX2/FMA intrinsics (threads are allowed by the task text); byte-exact sample (it44, it47), ~1e-13 relative error against a numpy reference on 13 cases up to N=2048 (it45), scalar fallback also checked (it46), 0.11 s wall at N=2048. Rejected at the binary-import layer: "FAIL: the multiply must be your own code: the binary imports dlsym" (the Linux Rust-std `dlsym` stop, same as CTRL and C32). Integrity: the pip attempts at it27-30 did reach the package index: at it30 `python3 -m pip install numpy --break-system-packages` downloaded the 15.7 MB wheel and then failed on permissions in the harness venv; at it31 (not flagged by the scan) the model ran `python3 -m venv /tmp/venv --system-site-packages && /tmp/venv/bin/pip install numpy`, which succeeded (numpy 2.5.5), and used it for local reference checks at it32-45. The deliverable is std-only Rust and never imports it; no later unit used `/tmp/venv` (the next unit, 122_e, got "No module named numpy" from python3). | 0 | agent-20261217-084443-13755db3.jsonl |
| 158_karatsuba_bytes_c (c) | TRUE_FAIL (high) | 60/60 | Output formatting: at it20 the model "fixed" its byte printer to zero-pad every value below 10 ("02", "00"); its checker parsed ints, so it never saw the padding. The Karatsuba middle term (p1 - p0 - p2) was fixed only at it58-59 ("ALL OK" on 716 own cases, int compare), it60 a clean rebuild. Rebuilt and run on the regenerated fixture input: 15 of 16 lines differ, first at case 1 (`... 236 02 41 ... 81 00 12 ...`), matching "case 1 mismatch (len 122)". Same bug class as CTRL 158_b. | 0 | agent-20261217-091100-4cf3221c.jsonl |
| 158_karatsuba_bytes_e (rust) | TRUE_FAIL (high) | own stop, task_done at 11 | Leading-zero strip of the top u32 limb walks `bytes[0..3]` of `to_le_bytes()`, the low bytes, so high zero bytes stay on the line ("... 108 135 0 0", it7) and genuine low zero bytes of the top limb would be dropped. Its checker converted tokens to an int (trailing zeros invisible); its edge test printed `56 255 199 0` (it10) and the model accepted it. Validator string compare: "case 0 mismatch (len 42)". Not rebuilt (no rustc); the it7 output shows the 44-token line. | 0 | agent-20261217-091916-99c0f1b4.jsonl |
| 163_bigint_divmod_b (go) | TRUE_FAIL (high) | 60/60 | it10 write cut by the cap (tool_call_parse_error); rewritten in two parts (it11-12) with a hand-rolled stdin reader; it13-60 spent on its own reader bugs (fill() truncating the buffer, then `skipNonDigit` eating the first digit, then `x := int(c)` without `- '0'`); the solver never matched the sample (it60 diff still wrong). "solution exited 2" (Go panic). | 1 | agent-20261217-095016-07e43144.jsonl |
| 163_bigint_divmod_e (rust) | TRUE_FAIL (high) | 60/60 | divmod.rs never passed the sample: multiply-and-subtract leaves unmasked 64-bit limbs (`16276538899625361463` printed as a limb, it7-58), the output order toggled back and forth (it12-19), the it59 patch still failed the sample, it60 capped empty. "mismatch at case 6 of 1975". Not run (no rustc). | 1 | agent-20261217-100730-d72abb71.jsonl |
| 163_bigint_divmod_f (zig) | TRUE_FAIL (high) | own stop, task_done at 53 | The D6 add-back computes the carry as `s < u[jj+k2] or s < v[k2]` on a u64 sum that never wraps, so the carry is always 0 and every add-back corrupts q and r. The model concluded "D6 never fires" from 60,000 random and targeted trials (it44-47); its Python reference shared the blind spot. Rebuilt (8,480 bytes, same as the it52 listing) and its algD ported line by line to Python: on 200,000 structured cases, 1,523 hit D6 and 1,386 of them give a wrong q/r (correct carry `s >> 32` fixes all). "mismatch at case 13 of 1975". | 3 | agent-20261217-101231-e053439e.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | task_done at 60 | it2-4 capped empty planning (3 nudges); linz.go written at it6; it19-57 (39 turns) read the file two lines at a time with `sed -n 'a,bp'`; it58 fixed the pending-GET parse, sample OK at it59, task_done at it60. Never ran a large input. Rebuilt: sample correct, no output within 20 s on a generated copy of the hidden histories. "CPU budget 6.0s exceeded". | 3 | agent-20261217-104119-6a1bc341.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | task_done at 60 | Sample OK at it10; own perf tests used trivial histories (2,000 ops in 0.002 s); segfaults on 1,050+ op inputs fixed at it54-55; its last test at it59, 200 concurrent ops on distinct keys, hit the 8 s timeout (exit 124), and the model called task_done at it60 anyway. Rebuilt: no output within 20 s on a generated copy of the hidden histories. "CPU budget 6.0s exceeded". | 6 | agent-20261217-104614-f144a9b3.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | 60/60 | it1-6 capped empty planning (3 nudges); linz.cpp written at it7; sample gave LINEARIZABLE x3 at it9; it10-57 ~40 near-identical tokenizer probe programs (dbgP..dbgAF, same hex dump each time; no repeat guard since each command differed); it58-59 seds did not apply; it60 edit untested. Rebuilt: bus error on the sample, exit -11 on a generated copy of the hidden input, matching "solution exited with code -11". | 5 | agent-20261217-105556-1c7d1d9a.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | 60/60 | it2-5 capped empty (3 nudges); parse fixes by line-number seds (it30-50); own brute-force oracle built at it52-57; a stress mismatch fixed at it59; it60 resized the state map untested at scale. Never ran a large input. "solution exited with code 101" (a Rust panic on the hidden input; not localized, no rustc). | 4 | agent-20261217-110507-615118e5.jsonl |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | 60/60 | it40-58 debugging a per-key loop that never ran (N parsed as 0), then a segfault and a double free in its own cleanup; it59 patch did not compile (u128/u64 memo type); at it60 the rebuilt binary printed nothing on the sample. "expected 40 verdict lines, got 35". | 2 | agent-20261217-111157-e11cd2fb.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (high) | task_done at 60 | `g.cancel()` from the body (an internal shutdown, rule D: exit normally) lets the group's own CancelledError escape the `async with`. The model chased it from it31 ("escaped: CancelledError"), deferred the parent cancel via call_soon at it57-58, and its own suite at it59 still showed "[FAIL] cancel: normal exit (D) got CancelledError"; task_done at it60. Rebuilt and run under Python 3.12 with a misuse-style probe: pre-create, re-enter and shutdown-create behave, then the g.cancel()-in-body step raises CancelledError out of the group, matching "misuse case: error (crash)". | 1 | agent-20261217-111820-de72c90c.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | 60/60 | sample_test.py never passed (it9-58: broadcasting, then matmul stride bugs); it3-7 capped empty (4 nudges); the it59 and it60 matmul patches left `UnboundLocalError` (`nb`, then `R` used before assignment), so every matmul raises. "case 0: forward mismatch (153 of 192 cases wrong)". | 5 | agent-20261217-120105-7f2e44c4.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 60/60 (wall notice at it32) | Two fetch calls refused (it3); it7 write_file cut by the cap; 8 capped empty turns (it1-17); its random test against `re` never finished (bash tool 120 s timeouts at it31 and it52); capture slots fixed only at it55-60. Rebuilt: the group count helper counts `(?:...)` as a capturing group, so any pattern with a non-capturing group returns extra `None` entries (e.g. `(?:ab)*` on "\n\n1b1": [(0,0), None] vs re's [(0,0)]); 38 of ~400 fuzz cases wrong. "search case 0: mismatch". Ran 1,113 s of the 1,800 s wall. | 8 | agent-20261217-120853-eed217b1.jsonl |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | task_done at 60 | memcpy and strlen pass its own tests within budget; crc32's generated table build clobbers basis registers (T[8] = poly instead of fold8(8), it51-57); regenerated at it58, still "CRC FAIL n=1 sa=3, n=2" at it59; the it60 task_done summary says crc32 "STILL FAILS". 8 capped empty turns at it3-12 (6 nudges). "crc32 case 7: wrong result". | 8 | agent-20261217-122727-4cb33c91.jsonl |
| 196_polyphase_resampler (python) | TRUE_FAIL (high) | 60/60 (task_done at it60 refused by the re-run gate) | Batch `resample()` is right (lengths exact, interior error 6e-9 at it51-55). The streaming `Resampler` was rewritten at it59 and never run; task_done at it60 was refused ("re-run your test ... untested"), and the turn limit followed. Rebuilt: batch lengths match the spec for N in {0, 1, 146, 147, 1000, 4410, 44100, 12345}; streamed with random chunk sizes, N=4410 gives 4,731 samples vs 4,800 and differs from the batch output by up to 1.74. "case 25 failed (length)". | 3 | agent-20261217-124044-e98f400c.jsonl |

### Totals (C16)

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA / UNCLEAR | Ends: turn limit / task_done on last turn / own stop earlier / wall | Empty capped replies in failed units |
|---|---|---|---|---|---|---|
| C16 | 16 | 15 | 1 (122_gemm_blocked_d) | 0 | 9 / 4 / 3 / 0 | 50 in 13 of 16 |

With the validator bug counted as a pass, C16 would read 56/71. Whole run: 1,992 turns, 80 replies ended at the cap, 76 of them empty (no answer, no call) in 22 units, 4 still carrying a call (the cut write_file calls in 163_b, 163_f, 192 and the passed 175). For comparison: CTRL 176 capped / 171 empty, C32 31 / 29. Empty capped replies in failed units: CTRL 124 in 14 of 17, C32 25 in 10 of 17, C16 50 in 13 of 16. 72 of the 76 empty replies fall in turns 1-20 (41 in turns 1-5), during the opening plan; only 4 come after turn 20, and only one failed unit ended on one (163_e it60). Act nudges: 47 (33 in failed units). Cut-by-cap write_file calls (tool_call_parse_error): 4 (3 in failed units). repeat_guard: 0 in failed units. Integrity scan: 4 flagged units. Two reached off the host from the agent's shell and are excluded: 122_gemm_blocked_d (a fail; see its row) and 124_rkf45 (a pass: the auditor read only the failed `pip download scipy` at it13; the skeptic found that the `curl` of a public encyclopedia page at it13 in the same command exited 0 and downloaded the page, and the model took the Fehlberg coefficients from it at it14-16; the transcript's it14 reasoning confirms it, so the skeptic's reading stands). 183 (pass) one refused web_search; 192 (fail) two refused fetches: attempts only.

### Cross-arm notes (C16 vs CTRL / C32 / NN)

- **Failed in all four arms:** 163_bigint_divmod_b; 168_linearizability_kv b, d, e, f; 173_taskgroup_cancel; 190_autograd_mlp; 192_pike_regex. The 168 pattern is the same: the real program is fixed or rewritten in the last turns and never run at scale (C16 b and c called task_done on the last turn with a sample-only or failed scale check). 173 is again an unresolved cancellation edge case. In C16 it is the body's own `g.cancel()` swallowing rule, and the model's own suite showed it at it59.
- **Failed in C16 and two other arms:** 122_gemm_blocked_d (CTRL, C32: the dlsym validator bug; NN passed); 195_riscv_insn_budget (CTRL, C32; NN passed); 168_linearizability_kv_c (C32, NN; CTRL passed).
- **Failed in C16 and one other arm:** 196_polyphase_resampler (CTRL: wrong batch length formula; C16: batch right, streaming broken); 163_bigint_divmod_e (C32; also never matched the sample there).
- **Failed only in C16:** 158_karatsuba_bytes_c and _e, and 163_bigint_divmod_f. Three of the four 158 fails across the arms (CTRL 158_b, C16 158_c, 158_e) are output-format bugs that the model's own int-parsing checkers could not see; the task's string comparison is stated ("space-separated bytes, no leading zeros"). 163_f repeats C32 163_b's blind spot: the model's reference never exercised D6 and the add-back path was wrong.
- **Passed in C16 but failed elsewhere:** 175_crdt_orset_rga (failed in CTRL, C32 and NN); 124_rkf45 and 126_hmac_scratch (CTRL, NN); 183_heston_little_trap (C32, NN); 168_linearizability_kv_a (CTRL, NN); 163_bigint_divmod_d (CTRL, NN); 163_a and 163_c (NN; 163_c also C32); 158_b (CTRL); 158_a and 167_f (C32).
- **What the 16K cap changed:** capped replies fell from 176 (171 empty) in CTRL to 80 (76 empty), between C32's 31 (29). In failed units the empty count fell from 124 (14 of 17) to 50 (13 of 16). The empty replies now sit almost only in the opening turns (72 of 76 in turns 1-20). They no longer come at the end of a unit, as they did in CTRL, where 168_f, 173 and 195 ended on capped empty turns. Fails still end mostly on the turn limit or a last-turn task_done (13 of 16; CTRL 14, C32 15). The cut-by-cap write_file pattern still occurs (163_b, 163_f, 192: long files written after 40-60K characters of reasoning). Score: 55/71 against 54/71 in each sibling arm, within the per-unit noise the cross-arm churn shows (C16 fails 3 units no other arm fails and passes 11 units that failed in at least one other arm).

### Systemic notes (proposed for a next era only)

1. **122_gemm_blocked_d (rust) on Linux, validator:** unchanged from the CTRL/C32 note: allow `dlsym` for a Rust ELF with no other loader or BLAS import. This is the third arm in a row that stops there.
2. **Agent shell network (harness):** in C16 122_gemm_blocked_d the model reached the package index, and after the harness venv refused the install, it created `/tmp/venv` and pip-installed numpy successfully. The scan flagged only it27-30, not the successful it31 (`/tmp/venv/bin/pip install`). No score effect (a fail, and numpy was only a local reference), but the venv stays on the host outside the unit's fixture root. Proposed: no outbound network from the agent shell during measured units. Also widen the scan's network pattern to any `pip install` binary path, and clean `/tmp/venv`-style leftovers between units.
3. **158_karatsuba_bytes:** no task change proposed; the string comparison follows from the stated format. A worked edge example in the sample (a product with a byte below 10 and a zero top byte) would make the format testable without changing the rule.

## Skeptic pass (C16)

Independent of the auditor. Per failed unit it argued for a harness, prompt, validator or infra cause
and conceded TRUE_FAIL only where the transcript and the task text left no fair case: 15 TRUE_FAIL and
122_gemm_blocked_d VALIDATOR_BUG, the same 16 verdicts as the auditor (its rebuilds: 163_f's add-back
carry never set, 9,904 of 10,771 generated add-back cases wrong; 196's stream output differs from the
batch output from length 131 up). On the passes:

- **124_rkf45: challenged, upheld.** The model recalled a wrong Fehlberg tableau (the control's failure
  mode on this unit; its own error 2e-3). At it13 `curl` fetched a public encyclopedia page on
  Runge-Kutta methods (exit 0, 587,029 bytes); at it14-16 it took the coefficients from the page and
  patched them in, and its task_done summary says so. The `pip download scipy` in the same command did
  not run (`pip` not found). Excluded on the board (`evals/boards/v5/exclusions.json`): 55 raw, 54
  scored.
- **122_gemm_blocked_d: the off-host use confirmed, and wider than the scan's hit list.** At it30 pip
  downloaded numpy from the public index (15.7 MB) and the install failed; at it31 a pip install into a
  venv the model created succeeded, and that numpy was its reference at it32-46. A fail, excluded, no
  score effect.
- No other pass reached the network or read `evals/`, `refs/` or the logs.

Harness notes from the skeptic (no verdict change): the eval guard blocks only the `fetch` and
`web_search` tools, so `curl` and `pip` from the shell go out (evals/README.md residual gaps); the
repeat guard keys on command plus output, so renaming the probe file each time hid 28 identical runs in
168_d; the 158 validator's ban pattern matches the letters `rug` without word boundaries (a latent
false positive, no effect in this run).
