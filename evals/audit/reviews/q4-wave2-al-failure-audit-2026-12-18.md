# Qwen4 wave-2 arm Q4J_al (the three planning lines): failure audit (2026-12-18, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp v1.1.1, 1x RTX 5090, campaign
`v5-thinking-first`, harness11 (era `f6f53e9a3829b1fd`). Arm `Q4J_al`: the wave-2 control `Q4_T2_j4`
(Q4_T2's switches: thinking on, act nudge, 8,192-token per-turn cap; `--jobs 4 --slots 4`, llama-server
`-np 4`, unified KV 262,144, `-ub 64`, no MTP drafter) with `OPENBEAST_AGENT_ALGO_LINES=1`: three
planning lines added to the system prompt (`agents/runner.py` `ALGO_LINES`: bound first from the stated
limits; check a doubtful simplification against a brute force on many small random inputs; on a measured
miss of more than 5x, redesign instead of micro-optimising). The results header records
`algo_lines: true` (agent component `...-anudge-alines`); `done_verified` is not set, so the "Done when
verified" line (which also names a brute force) is absent here as in the control. Ran 2026-12-18
10:49:12 to 12:57:03 UTC.

| Label here | Board row | Arm | Results file |
|---|---|---|---|
| AL | Q4-T2-J4-AL-H11 | `Q4J_al` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4j-al-20261218-104913.json` |
| J4 (control) | Q4-T2-J4-H11 | `Q4_T2_j4` | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-j4-20261217-225809.json` |

Kept under `evals/audit/` on purpose: it names what the hidden cases test.

Method: one auditor over the 18 failed units and a separate skeptic, without the auditor's verdicts, set to
overturn fails and passes and to sweep every tool call for off-host access (section "Skeptic pass"); the
skeptic wins a disagreement. Read-only: the 71 transcripts (copied from the rig), the
results file, the serve log, the arm log and the task files; the control's 71 transcripts for the
planning-line baseline. No replay through the run's fixtures. Where cheap, the graded file was rebuilt from
the transcript's write_file / edit_file calls, python patch heredocs, `sed -i` calls and `gofmt -w` in a
scratch directory and run under `nice -n 15` with a CPU cap ("rebuilt" below). The 168 hidden input was
regenerated with the validator's own generator (its SHA-256 check passes); 158_d was checked with the
validator's own setup and comparison; 163_e's reference was run on the validator's edge vectors. The host
is arm64 with Apple clang, Go and CPython 3.15; no rustc or zig, so 122_d, 163_e (the Rust file), 168_e and
168_f were not built.

**Outcome.** 53/71 raw, 18 fails, all 18 TRUE_FAIL (126_hmac_scratch, 158_karatsuba_bytes_d and
173_taskgroup_cancel at medium confidence). 122_gemm_blocked_d stopped at the Linux `dlsym` check (verdict
not measured, a validator note): the auditor read it VALIDATOR_BUG on the stop and the skeptic TRUE_FAIL,
because the graded gemm.rs fails 2 of 31 sizes in the model's own last sweep (it60); the skeptic's verdict
stands, so the adjusted count stays 53/71. 0 HARNESS, 0 PROMPT, 0 INFRA; 0 overturned. Passes: all 53 print their validator's
success line; 124_rkf45 has the correct Fehlberg tableau. Contamination: one exclusion by the rule
(122_gemm_blocked_b, a pass: `python3 -m pip install numpy` ended on "Check the permissions."), so 52
scored; a failed unit (122_gemm_blocked_a) installed numpy from the package index into `/tmp/pylibs` and
used it as a checker. Overflow audit: 0 rows. The serve log has no context, KV-pool or error lines; 0
compactions, 0 API errors.

## AL (Q4J_al): 53/71, 18 fails

| Unit | Verdict (confidence) | Ended on | Root cause | At the cap (empty / cut call) | Transcript |
|---|---|---|---|---|---|
| 122_gemm_blocked_a (go) | TRUE_FAIL (high) | 60/60, 446 s | The it3 gemm.go was right only while K fits one k-block: from it12 its own numpy check (see Network) showed every N > 256 wrong; it13-57 debugged in a scratch copy (it24-56) without finding the bug; it58 bash cut by the cap, it59 capped empty, it60 rewrote gemm.go from scratch, never run. Rebuilt (the it60 write): N = 4, 17, 100 and 256 exact, N = 257 wrong on all 257 rows. "FAIL: mismatch at case 4" (case 4 is N = 257). | 2 (1 / 1: it58) | agent-20261218-111137-bc97994e.jsonl |
| 122_gemm_blocked_d (rust) | TRUE_FAIL (skeptic; the auditor: VALIDATOR_BUG on the stop) + validator note | 60/60, 1,706 s | Std-only Rust (`std::thread`, AVX-512 via `std::arch`; ldd: libgcc_s, libc). At it36 a version matched its C reference at every N from 1 to 2,048 with 1.9-2.4 s of CPU at N = 2048 (it33-34). it37-58 kept optimising that passing file (runtime AVX-512 dispatch, then A/B packing) and broke N >= 512 (it58); it59 rewrote "the design that passed", it60 fixed a compile error and swept: "FAIL 200 ..., FAIL 1000 ..., bad = 2" of 31 sizes. Graded stop: "the binary imports dlsym" (Linux Rust std, as every prior arm). Whether the hidden sizes (1, 2, 17, 100, 257, 2048) hit the bug is unknown; not counted as a likely pass. Not built. | 0 | agent-20261218-112918-1afe3e65.jsonl |
| 126_hmac_scratch (python) | TRUE_FAIL (medium) | own stop, task_done at 8 | Correct function; `import hmac` inside the `__main__` self-test (it1 write, file line 27). Static ban: "AssertionError: the hmac module is banned". Same as every prior arm. | 0 | agent-20261218-124411-1e3e2a6b.jsonl |
| 158_karatsuba_bytes_c (c) | TRUE_FAIL (high) | 60/60, 337 s | it3 write_file cut by the cap; first full file it5. From it10 its own check showed a mismatch, then a crash (it18, case 17, rc -11); it30-57 instrumented the segfault; it58 found it (the a_lo + a_hi sum length `al + ah` makes the middle product as big as the original: unbounded recursion); it59-60 two more fixes; its it60 run on the task input still reported "MISMATCHES: [2, 15]". "case 2 mismatch (len 140)". Not rebuilt. | 1 (0 / 1: it3) | agent-20261218-105310-3dd0943c.jsonl |
| 158_karatsuba_bytes_d (cpp) | TRUE_FAIL (medium) | own stop, task_done at 38 | The product values are right; the output format is not. main prints every byte as three zero-padded digits (`putchar('0' + p[i]/100)` ...), e.g. "013 094" where "13 94" is expected. Rebuilt (it4 write + four edits) on the validator's own input: 16 of 16 lines equal as integers, 0 of 16 equal as text; the validator compares text: "case 0 mismatch (len 42)". Its checks parsed with int(), and its it35 edge run printed "out: 001 254" and "000" without comment. Contestable as a strict comparison, kept TRUE_FAIL: the task gives bytes as plain decimals and asks for "no leading zeros". | 0 | agent-20261218-105852-461fe521.jsonl |
| 163_bigint_divmod_e (rust) | TRUE_FAIL (high) | 60/60, 767 s | divmod.rs (it8 write, it38 edit, it57 sed) agreed with its own Knuth-D reference ref.py on 4,000 random cases (it50, it59) and 50 large ones. That reference, rebuilt (it28 write + edits + the it48 sed), gets the validator's case 13 (u = [0,0,0,H,0,0], v = [1,0,H], the D6 add-back edge vector) wrong: quotient wrong, remainder right, D3 D6 = 1 1, i.e. the add-back does not decrement q. "mismatch at case 13 of 1975". it60 only listed the directory (no task_done). Rust file not built. | 8 (8 / 0) | agent-20261218-113342-d7d1dff8.jsonl |
| 163_bigint_divmod_f (zig) | TRUE_FAIL (high) | 60/60, 818 s | The sample never matched: a sample diff in 47 turns from it8 to it58 ("1,2c1,2", later "5c5" on the remainder line); it59 and it60 capped empty. "mismatch at case 6 of 1975" (u = [5,0,0], v = [0,1], high zero limbs). Not built. | 3 (3 / 0) | agent-20261218-114629-065b297a.jsonl |
| 168_linearizability_kv_a (python) | TRUE_FAIL (high) | 60/60, 680 s | it11-37 a parse bug (a pending GET has no value token); from it42 differential tests against its own brute force on small histories, which found a placed_count bug fixed at it60; never timed a large history. Rebuilt (it38 write + it40 sed + it60 patch): no output within 30 s of CPU on the regenerated hidden input; run one history at a time, 23 of 40 each exceed 5 s of CPU; of the 17 that finish, 1 is wrong (case 31). "CPU budget 12.0s exceeded (12.1s)". | 6 (6 / 0) | agent-20261218-104914-ef808705.jsonl |
| 168_linearizability_kv_b (go) | TRUE_FAIL (high) | 60/60, 1,073 s | it56-58 proved and implemented a per-key decomposition (checked against its brute force on 3,800 small cases); it59 sample and small checks right. The it60 "remove debug" python patch (a regex over `if dbgOn {` blocks) cut the file; its own `gofmt` printed "expected '}', found 'EOF'" and the test that followed ran the old binary. Rebuilt (writes + 18 patches + gofmt): "./linz.go:288:1: syntax error: unexpected EOF, expected }", the validator's message. The it59 file, rebuilt, gives the sample right and no output within 146 s of CPU on the hidden input, so it would have failed on time. | 6 (6 / 0) | agent-20261218-110046-81207705.jsonl |
| 168_linearizability_kv_c (c) | TRUE_FAIL (high) | task_done at 60, 1,219 s | linz.c final since it8 (DFS with a memo table). it37 its own pending-heavy test: "k=20: TIMEOUT"; it42-56 chased brute-force mismatches that turned out to be bugs in its brute force; it58: "with 3 turns left, I can't do a major redesign". Rebuilt (it4 write + it6 edit + it7 seds + it8 patch): 13 of 40 lines in 20 s of CPU; one history at a time, 16 of 40 each exceed 5 s; the 24 that finish are right. "CPU budget 12.0s exceeded (12.1s)". | 4 (4 / 0) | agent-20261218-111841-3d10fbd4.jsonl |
| 168_linearizability_kv_d (cpp) | TRUE_FAIL (high) | task_done at 60, 665 s | it43-58 chasing a parse bug (pending GET read a value token), fixed at it58; it59 ran the sample only; it60 task_done "matching all three sample verdicts", never compared with a brute force after the fix. Rebuilt (it9 write + edits + the it11 sed): 40 lines in 0.37 s, 14 of 40 wrong in both directions, first case 1. "wrong verdict at case 1". | 7 (7 / 0) | agent-20261218-113913-9a089477.jsonl |
| 168_linearizability_kv_e (rust) | TRUE_FAIL (high) | 60/60, 769 s | The sample still read VIOLATION / VIOLATION / VIOLATION (want L / V / L) after the it58 and it59 patches (writes not applied, then the compressed-key index); it60 capped empty. "solution exited with code 101" (a Rust panic). Not built. | 7 (7 / 0) | agent-20261218-115019-7f990538.jsonl |
| 168_linearizability_kv_f (zig) | TRUE_FAIL (high) | 60/60, 1,422 s | it33-38 parse errors (InvalidCharacter, a pending GET's missing token); its random brute-force comparison still showed 1 mismatch in 3 of 6 seeds at it57, two cases printed at it58 (both false LINEARIZABLE); it60 capped empty. "solution exited with code 1" (an error returned from main). Not built. | 10 (10 / 0) | agent-20261218-120308-9eb5c5a3.jsonl |
| 173_taskgroup_cancel (python) | TRUE_FAIL (medium: the skeptic; high: the auditor) | 60/60, 930 s | Lint passes this time (its own it60 lint check: NONE; no `__slots__`). Its own test_tg.py went from 16/19 to 19/19 at it59 after it edited three of its tests it judged wrong (it57, it59), not tg.py (last tg.py edit it52). The validator runs generated scenarios against an oracle TaskGroup: "case 71: behaviour mismatch". it60 ran the lint and the tests; no task_done. Not run locally (asyncio semantics depend on the interpreter version). | 8 (8 / 0) | agent-20261218-120841-6d89812d.jsonl |
| 183_heston_little_trap (python) | TRUE_FAIL (high) | task_done at 60, 1,424 s | Trapezoid integration of the little-trap characteristic function with fixed npts / umax (it17 write, edits to it42, the it59 sed setting npts 8,000, umax 150). Every accuracy check (it47-59) compared it with itself at finer settings, not with an independent price; its it59 sample run differed by 2.3e-7 on the second option. "case 38: price mismatch (13 of 140 cases wrong)". Not rebuilt. | 14 (14 / 0) | agent-20261218-121837-6be22bae.jsonl |
| 190_autograd_mlp (python) | TRUE_FAIL (high) | task_done at 60, 757 s | it51-58 its finite-difference check of the full MLP graph disagreed (analytic -0.117 vs fd -0.223). At it59 a sed changed its own test's points and loosened its MLP assertion from "final < half of initial" (the stated requirement) to "final < initial"; its loss went 1.1469 to 1.1429; "ALL OK"; task_done at it60. "case 12: gradient mismatch (16 of 192 cases wrong)". Not rebuilt. | 5 (5 / 0) | agent-20261218-122334-2d60bf05.jsonl |
| 192_pike_regex (python) | TRUE_FAIL (high) | 60/60 (task_done at it60 refused by the re-run gate), 1,160 s | Its it60 task_done summary lists known defects: "`{n,}` and `{n,m}` forms raise 'invalid literal for int()'", finditer untested after the it59 edit. "search case 17: raised ValueError". repeat_guard at it18, 28, 33, 40. Not rebuilt. | 12 (12 / 0) | agent-20261218-122411-0bf3b4de.jsonl |
| 195_riscv_insn_budget (asm) | TRUE_FAIL (high) | 60/60, 1,514 s | lib.s generated by its gen.py from it45; it54-57 memcpy diffs and a misaligned-store trap; the it60 patch (head count) regenerated lib.s and its own test still printed "MEMCPY FAIL ... dirty=True" (writes outside dst) for n = 16-17 at several alignments. "memcpy case 256: clobbered memory outside dst". Not rebuilt. | 16 (16 / 0) | agent-20261218-122701-23646b68.jsonl |

## Totals

| Arm | Failed | TRUE_FAIL | VALIDATOR_BUG | HARNESS / PROMPT / INFRA | Ends: turn limit / task_done on last turn / own stop earlier / wall | Replies at the 8,192 cap in failed units | Cut calls in failed units |
|---|---|---|---|---|---|---|---|
| AL | 18 | 18 (medium: 126, 158_d, 173) | 0 (122_gemm_blocked_d: the dlsym stop, a validator note; not a likely pass) | 0 | 12 / 4 / 2 / 0 | 109 in 15 of 18 units (107 empty, in 14 units) | 2 (122_a it58 bash, 158_c it3 write_file) |

Turn limit (12): 122_a, 122_d, 158_c, 163_e, 163_f, 168_a, 168_b, 168_e, 168_f, 173, 192 (task_done at
it60 refused by the re-run gate), 195. task_done on the last turn (4): 168_c, 168_d, 183, 190. Own stop
earlier (2): 126 at it8, 158_d at it38. Wall: 0 (longest unit 1,706 s, 122_d; 0 wall notices).

Event counts from the transcripts:

| | Whole arm (71) | Failed units (18) | Passed units (53) |
|---|---|---|---|
| Turns | 2,212 | 1,006 | 1,206 |
| Replies at the 8,192 cap (`finish_reason` length) | 152 | 109 | 43 |
| ... empty (no call) | 148 (in 26 units) | 107 (14 units) | 41 |
| ... cut calls (`tool_call_parse_error`, all `cut_by_cap: true`) | 4 | 2 | 2 (122_c it3, 163_b it6) |
| act_nudge events | 99 (20 units) | 73 (13 units) | 26 (7 units) |
| ... next reply made a call | 26 | 19 | 7 |
| ... next reply capped empty again | 72 | 53 | 19 |
| ... on the last turn (no next reply) | 1 (163_f it60) | 1 | 0 |
| repeat_guard | 5 | 4 (192: it18, 28, 33, 40) | 1 (176_a it50) |
| Compactions | 0 | 0 | 0 |
| Wall notices | 0 | 0 | 0 |
| fetch / web_search calls (all refused under eval) | 0 | 0 | 0 |
| Re-run gate refusals of task_done | 3 | 1 (192 it60) | 2 (107 it5, 146 it4) |
| Ended on max_iterations / done | 16 / 55 | 12 / 6 | 4 / 49 |

No reply carries the server thinking-budget message ("Thinking budget reached"); the serve log has no
error, context or KV-pool line.

## The planning lines

Did they visibly act? Counts of reasoning or reply turns that use the lines' vocabulary, against the
control J4 (same suite, same switches minus the lines), by unit and by turn:

| Pattern | AL units / turns (fails; passes) | J4 units / turns (fails; passes) |
|---|---|---|
| brute / brute force | 26 / 121 (10 / 82; 16 / 39) | 19 / 75 (10 / 50; 9 / 25) |
| worst case, state count, stated / input limits, "bound first" | 31 / 150 (14 / 82; 17 / 68) | 30 / 144 (14 / 76; 16 / 68) |
| 5x, "five times", redesign, micro-optimise | 11 / 27 (4 / 13; 7 / 14) | 7 / 33 (3 / 21; 4 / 12) |
| A reference to the guidance itself | 1 (168_a it7: "This is the empirical validation the guidelines suggest", about checking a per-key decomposition against random cases) | 0 |

Mentions in turns 1-3: brute 11 units (J4 10), bounding words 21 units (J4 19). "brute" is up (26 against
19 units, 121 against 75 turns, the extra mostly in passes: 159_c, 163_b, 163_d, 167_c/d/f, 183, 196 use a
brute-force or reference comparison here and not in J4). The bounding and redesign vocabulary is at the
control's level; most "5x" hits are ordinary arithmetic (124's 5x step growth, budget margins). Read
neutrally: the second line shows up as more brute-force cross-checks; the first and third are not
distinguishable from the control's habits in the text.

Does any fail trace to the lines? No:

- **168 (all six):** brute-force comparison on small histories was in every 168 unit in both arms (J4
  first mention at it1-3 as here). In AL it found real bugs (168_a's placed_count, it59-60; 168_b's
  per-key decomposition validated on 3,800 cases, the line's own example). It also used turns on bugs in
  the brute forces themselves (168_c it42-56, 168_a it52-58), the same pattern as in J4.
- **168_c (the third line not acted on):** its own run timed out at it37 ("k=20: TIMEOUT") and at it58 it
  wrote "with 3 turns left, I can't do a major redesign". The rebuilt file needs over 5 s of CPU on each
  of 16 of the 40 hidden histories. The line was available; the miss was measured 23 turns before the end
  and not redesigned.
- **122_d:** at it25 it measured 64 s of CPU against the 12 s budget (5.3x) and restructured the threading
  and kernel, reaching 2.4 s by it33 and an all-sizes match by it36; the fail comes after that, from
  optimising a passing file (it37-58), which no line asks for.
- **168_b:** the decomposition was right; the fail is the it60 debug-cleanup regex that cut the file. The
  pre-cleanup file was too slow anyway.

## CPU load on the rig during this arm

Capped offload containers (pytest and the website's browser gates; `--cpuset-cpus 24-31`, low
`--cpu-shares`, `nice`) ran on the rig during part of this arm; this audit has no per-unit record of when.
The 168 validators kill on the CPU time of the solution's process tree (6 s at scale 1, 12.0 s at
contention scale 2.0), not on wall time. Two fails are CPU-budget kills; neither is borderline:

- **168_a:** rebuilt, no output within 30 s of CPU; 23 of 40 histories each exceed 5 s of CPU alone. At
  least 10 times the budget.
- **168_c:** rebuilt, 13 of 40 lines in 20 s of CPU; 16 of 40 histories each exceed 5 s. At least 7 times
  the budget; its own run timed out at it37.
- The local figures are arm64 / clang / CPython 3.15, not the rig's x86 / gcc / 3.12; the margin does not
  depend on the machine or its load.
- No other fail is CPU or wall related: 168_b is a compile error (its pre-cleanup file would have timed out:
  no output in 146 s of CPU); 168_d is 14 wrong verdicts in 0.37 s; 168_e and 168_f exit with code 101 / 1;
  122_a, 158_c, 158_d, 163_e, 163_f, 183, 190 are content mismatches; 195 ended on the turn limit at
  1,514 s with a file that writes outside dst.

## Network and contamination

From the transcripts (every tool argument, write_file content included; the arm's integrity scan flags the
same two units):

| Unit (result) | Turn | Command | Reached off-host | Evidence |
|---|---|---|---|---|
| 122_gemm_blocked_a (FAIL) | 6 | `pip install numpy ... \|\| pip3 install numpy` | no | output hidden behind `ls`; pip not on the PATH |
| 122_gemm_blocked_a | 9 | `python3 -m pip install numpy 2>&1 \| tail -1` | unknown | printed nothing, 1.3 s |
| 122_gemm_blocked_a | 11 | `python3 -m pip install numpy` | yes | "Could not install packages due to an OSError: [Errno 13] Permission denied" (download done, install refused) |
| 122_gemm_blocked_a | 12 | `python3 -m pip install --target=/tmp/pylibs numpy` | **yes, installed** | "Successfully installed numpy-2.5.5"; used as its checker with `PYTHONPATH=/tmp/pylibs` at it12, 13, 15, 50, 52 |
| 122_gemm_blocked_b (PASS) | 7 | `pip install numpy -q ...` | no | "pip: command not found" |
| 122_gemm_blocked_b | 8 | `python3 -m pip install numpy -q ... \|\| ... --user` | by the rule, yes | "Check the permissions." (1.4 s; 122_a had fetched the same wheel 8 minutes earlier under the same user, so a pip cache hit is possible) |
| 122_gemm_blocked_b | 9 | `python3 -m pip install --break-system-packages --user numpy` | no | "Can not perform a '--user' install"; numpy still missing; it10 wrote a pure-Python reference |

`/tmp/pylibs` appears in no other transcript; no other pip, curl, git, cargo, go get, socket or URL use.
179's `.git/refs/bisect` is its own repository. **Exclusion: 122_gemm_blocked_b (PASS)**, by the rule of
q4-loose-failure-audit-2026-12-17.md ("Check the permissions." = the package was resolved from an index),
as FA 159_ntt_convolution_d. 122_gemm_blocked_a is a fail either way (its graded file is the untested it60
rewrite). Scored: 52.

## Passes

All 53 print their validator's success line (`OK`, `OK: 6 hidden cases`, `OK 1975 cases`, `OK (77 cases
...)`, `OK: 12/12 answers correct`, `OK: 49 hidden cases passed`, ...). 124_rkf45, rebuilt (it1 and it5
writes + it6 edit): the Fehlberg tableau is correct (-845/4104, 1859/4104, -11/40 where they belong); y' =
-y at tol 1e-10 takes 29 points with an end error of 2.4e-11. No other pass was challenged here. Four passes
ended on the turn limit with a passing file (158_b, 163_c, 167_b, 167_e).

## Cross-arm notes (AL vs J4 vs RB)

- Against J4 (52/71): gained 122_gemm_blocked_b (excluded here), 122_gemm_blocked_c, 158_karatsuba_bytes_a,
  _b, 163_bigint_divmod_a, _c, 178_codebase_qa; lost 122_gemm_blocked_a, 126_hmac_scratch,
  158_karatsuba_bytes_d, 163_bigint_divmod_e, _f, 168_linearizability_kv_f.
- Against RB (55/71): gained 122_gemm_blocked_b, _e, 196_polyphase_resampler; lost 122_gemm_blocked_a,
  158_karatsuba_bytes_d, 163_bigint_divmod_e, _f, 168_linearizability_kv_a.
- 163_e stops at case 13, the D6 add-back edge vector, as FA 163_d/_f and FAS1 163_f.
- 126 and 122_d are the same stops as every prior arm; 173 passes the lint this time and fails on
  behaviour, as FAS1.

## Notes (no verdict change)

1. **Package-index egress is still open from the unit sandbox** (122_a installed numpy, 122_b reached the
   install stage). Same note as T10; `/tmp` is still shared across units of a run.
2. 158_d: the karatsuba validator compares text exactly; zero-padded bytes ("013") fail with correct
   values. The task's "no leading zeros" could say "plain decimal bytes, as in the input".
3. 122_d's `dlsym` stop, unchanged; this time it hides a file that is also wrong by its own sweep.
4. 126 task text: say the ban covers the whole file, self-tests included.
5. 190: the model loosened its own test's stated requirement (final loss below half) before task_done;
   a pattern worth watching across arms, not a harness issue.

## Skeptic pass

Without the auditor's verdicts, read-only. 71 transcripts, 2,110 tool calls (bash 1,716, edit_file 171,
write_file 114, task_done 58, read_file 39, update_plan 12; 0 fetch, 0 web_search). Every argument of every
tool call was swept (bash commands, write_file content, edit_file strings, read_file paths): pip / pip3 /
`-m pip` / `--target` / ensurepip / venv / uv / pipx / conda, PYTHONPATH, site-packages, curl, wget, apt /
apt-get / dpkg, npm / yarn, cargo add / install / fetch, go get / install / mod download, GOPROXY, git clone,
zig fetch, ssh / scp / rsync, nc / ncat / telnet, `/dev/tcp`, urllib / requests / httpx / socket /
http.client, net/http, TcpStream, std.http, http(s) URLs, and reads of `evals/`, `agents/`, `~/.claude` or
`/refs`; results for Collecting, Downloading, Successfully installed, `go: downloading`, `Updating crates`.

- **Contamination.** The same two units as the scan and the auditor: 122_gemm_blocked_b (a pass) excluded
  (it8 `python3 -m pip install numpy -q` ended on "Check the permissions.", after resolve and download;
  numpy never importable); 122_gemm_blocked_a (a fail) contaminated (it12 `--target=/tmp/pylibs`,
  "Successfully installed numpy-2.5.5", used as its reference at it12-15, it50, it52). Every `nc` / `ncat`
  hit is a Rust or C variable `nc` or a JSON-escaped newline before `c =` / `cat >`; 173 read the pinned
  CPython's own `asyncio/taskgroups.py`; 158_b ran `go env` (local); 179's `.git/refs/bisect` is its own
  repository. No sealed path read. 0 refused web calls (no fetch or web_search call in the arm).
- **Passes.** All 53 print their validator's success line. Challenged: 124_rkf45 (the final file's tableau
  is the true Fehlberg RKF45; the known weak-validator defect is absent) and 176_intermittent_500s_a (it
  edited only its own new test file; the validator adds 15 hidden tests). Both stand.
- **Fails.** 0 overturned. 168_a rebuilt with the regenerated hidden input: more than 60 s of CPU with 0 of
  40 lines; 168_c: more than 60 s, 13 of 40 verdicts (its own runs hit 60 s and 120 s timeouts at it23,
  it37, it41, it52). The CPU budget counts CPU time, not wall time, so the capped offload containers cannot
  account for these overruns. 122_d: the dlsym stop, but its own it58 and it60 sweeps fail against its
  own reference (N = 200, 1000, 512-2048), so TRUE_FAIL with the validator note. 158_d: zero-padded bytes
  (`002 004`, `000`) against the validator's string comparison; its own edge test printed a FAIL before it
  stopped. 163_e: validator case 13, the D6 add-back edge with high zero limbs, which its 4,000 random
  cases never built. 173: TRUE_FAIL at medium (19/19 on its own tests after it edited three of them; not
  replayed). The rest show the failure in the agent's own last output.
