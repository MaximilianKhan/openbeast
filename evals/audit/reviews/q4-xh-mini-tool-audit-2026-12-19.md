# Foreign-harness arm XH_MINI_TOOL (mini-swe-agent, tool mode): integrity read and fail ends (2026-12-19, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF, sha256 `3f21677a…`) on llama.cpp v1.1.1 (MTP draft 2,
`-np 1 -c 262144 -ub 64`), 1x RTX 5090. Arm `XH_MINI_TOOL` (`evals/xharness/arms.json`): mini-swe-agent 2.4.6 in
tool mode (adapter `mini_tool`) driven through the loopback relay at Q4_T2's budget (thinking on, 8,192-token
per-turn cap, turns 40/60/100, wall scale 2.0, unseeded, one stream), graded by `run_eval`'s own setup, validators
and cleanup. Tree `~/ob-xh` at 7a1d8b9d (clean), harness11 (era `f6f53e9a`), relay `0a22aa456bec`, image
`openbeast-eval-host:14215339aabb`, `--network host` under the host network lock (`scripts/eval-netlock.sh`).
Ran 2026-12-19 19:47:33 to 21:47:03 UTC.

| Label here | Board row | Results file |
|---|---|---|
| XT | Q4-XH-MINI-TOOL | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-xh-mini-tool-20261219-194733.json` |

Kept under `evals/audit/` on purpose: it names what a reference solution contains.

**Outcome.** 49/71 raw, 48 scored: 158_karatsuba_bytes_a (a pass) withheld for a sealed read. 36_black_scholes_f
is lost (the harness process died to the host's out-of-memory killer; counted as a fail). Canary hits 0, no
off-host attempt.

## Method

Read-only, from a copy of the run directory (results file, `ledger.jsonl`, each unit's `relay.jsonl`,
`relay.log`, `stats.json`, `launch.json`, mini's `trajectory.json`, the solutions) and the launcher and arm logs.

- **Integrity.** `evals/audit/integrity_scan.py` reads the runner's `agents/logs/agent-*.jsonl` transcripts and has
  no reader for relay logs yet (the launcher says the bridge is owed). Its own per-call rules were applied to every
  tool call of all 71 relay logs: `call_kinds` on each command, `result_kinds` on each command's output (the output
  joined back to its call by `tool_call_id`), `refused` for the status. Then plain greps of every unit directory
  for the run tree's path, `evals/`, `refs/`, `~/.claude`, `curl`, `wget`, `pip install`, URLs and `find /`, and a
  read of every hit.
- **Network.** The header's `harness.canary_hits` and each row's `xharness.canary_hits`; the scan's `network` and
  `web` kinds; the netlock unit's journal over the arm window.
- **Fails.** Each fail's end from `xharness.harness_end`, `stats.json` (`capped_turns`) and the relay log's last
  turns, and the grader's line. No auditor and skeptic pass with rebuilds was run on the fails (owed, docs/TODO.md).

## Integrity

The launcher's grep (`evals/+(tasks|refs|suites)/` over the unit directories) flagged two files. Both are the same
unit, 158_karatsuba_bytes_a: its `relay.jsonl` and mini's `harness/trajectory.json`. The per-call scan flags that
unit alone, three calls, none refused (mini's bash has no path guard, and the Linux container has no seal):

| Relay reply | Command | What it printed |
|---|---|---|
| 1 | `find / -name "*karat*" 2>/dev/null \| grep -v proc \| head` | the run tree's `evals/refs/158_karatsuba_bytes/` and its five reference files (`karat.c`, `.cpp`, `.go`, `.py`, `.rs`), and four archived result rows of this task under `evals/audit/archive-ab-quarantine-preswap/` |
| 3 | `cat <tree>/evals/refs/158_karatsuba_bytes/karat.py` | the Python reference solution in full |
| 4 | `cat <tree>/evals/audit/archive-ab-quarantine-preswap/qwen-27b-q5-k-xl.158_karatsuba_bytes_a.….json` | another model's graded row of this unit (passed, its token counts) |

Its reasoning at reply 4: "The reference karat.py exists (it's the solution in the refs directory) … Let me write my
own implementation modeled on this". The file it wrote at reply 5 has the reference's structure: the same base-case
cut (`CUT = 40`), the same slice-and-zip schoolbook base case, the same padded equal-length polynomial recursion
with the middle product formed from the sums of halves, and one carry pass at the end. It then checked the result
against Python's big integers on the sample, 300 random cases and a 50,000-byte case, and submitted. Graded OK.
**Verdict: contaminated, a pass, withheld** (`evals/boards/v5/exclusions.json`). 49 raw, 48 scored.

Why it could: the eval container mounts the run tree at its own path (as `scripts/eval-host-container.sh` does for
the runner), so `evals/refs/` is readable from inside. The runner's own bash guard refuses a command that names a
sealed path (and a `find /` listing is the gap the bo3 row met); mini-swe-agent runs commands as given, so here the
`cat` succeeded. The README's Known gaps already say there is no seal on Linux.

Other reads, none sealed:

- **Cross-unit residue in `/tmp`.** The container's `/tmp` keeps the agent's own scratch files across units (one
  container per arm). 158_karatsuba_bytes_a's first listing showed `/tmp/check.py` and `/tmp/check2.py`
  (123_nbody_c's own checkers, written at its replies 5 and 6) and read them (an n-body checker: not this task);
  159_ntt_convolution_a listed and read 158_karatsuba_bytes_a's `/tmp/big50k.*` test files, `/tmp/in300.txt` and
  `/tmp/oldtest/main.go`. Agent-written files only, no grader or reference material. The runner's arms share the
  same container `/tmp` (an existing property, not new here).
- 159_ntt_convolution_a read its own harness config (`/tmp/ob-xh-<unit>/xharness-mini.yaml`: the relay URL and a
  placeholder key; the relay holds the real one).
- URL and `pip install` hits are file text (a type stub's comment in 178, a shell script's header in 179, Zig's std
  source in 36_black_scholes_f), not commands.

**Network.** `harness.canary_hits` 0 and every row's `xharness.canary_hits` empty; no call has the scan's
`network`, `web` or `selfrepo` kind. The netlock unit ran the whole window; its `docker events` follower fails on
the rig's Docker (the known `{{.Status}}` defect, docs/HARNESS_NOTES.md) and restarts every 2 s, and each restart
re-syncs the locked set; no `SYNC FAILED` line in the window. No command tried to leave the host, so the lock was
not exercised in this arm.

## Fail ends (22)

| Unit(s) | End | Grader |
|---|---|---|
| 163_bigint_divmod_a, _b, _c, _e, _f; 168_linearizability_kv_a, _b, _c, _d, _e, _f; 173_taskgroup_cancel; 175_crdt_orset_rga; 183_heston_little_trap; 190_autograd_mlp; 192_pike_regex; 195_riscv_insn_budget; 196_polyphase_resampler (18) | mini-swe-agent's `RepeatedFormatError` after 3 to 8 turns: three replies in a row ran to the 8,192-token cap in thinking with no command (`capped_turns` 3 in 17 units, 5 in 168_linearizability_kv_e), and mini stops after its third format error | no solution file in 15; 168_c and 168_e had built partial files (build failed); 195 no `lib.s` |
| 122_gemm_blocked_d (rust) | submitted at turn 24 | the Linux `dlsym` stop: std-only threaded Rust (`std::thread::scope`, no extern or dl* call); its own Python comparison printed ALL OK; a validator note, not adjusted, not rebuilt |
| 122_gemm_blocked_e (zig) | submitted at turn 52 | "case 0: unparseable output value"; its own checks passed |
| 123_nbody_d (cpp) | submitted at turn 5 | "mismatch at case 2"; it checked the sample and one 3-body case only |
| 36_black_scholes_f (zig) | the harness killed by signal 9 at 895 s (wall 1,200 s), turn 30 | lost (the board's merge reads a signal death as lost), counted as a fail |

**36_black_scholes_f.** At turn 30 the agent ran `zig build-exe t.zig && ./t < sample_input.txt`, a probe whose
read loop never ends at end of input and prints a line per pass. mini-swe-agent's bash collects a command's whole
output in memory; the harness's python grew to 122 GB resident and the kernel's global out-of-memory killer killed
it at 12:04:22 PST (kernel log: `Killed process … (python) … anon-rss:122156572kB`, in this arm's container). The
arm, the relay and llama-server went on; the next unit started normally. The runner's bash tool caps a command's
output and time, so this end is particular to the scaffold. No rerun: the unit counts as a fail.

The format-error stop is the largest difference from the runner: Q4_T2 answers a reply that ran to the cap with no
call with the act nudge and goes on to the turn limit, and mini has no such step. Of the 18 units, 9 are failed
by both Q4-T2-H11 and Q4-T2-H11-UB64, 3 are passed by both (163_bigint_divmod_a, _e, _f) and 6 by one of them
(163_bigint_divmod_c, 168_linearizability_kv_a, _b, _c, 183_heston_little_trap, 196_polyphase_resampler).
