# Foreign-harness arm XH_MINI_TEXT (mini-swe-agent, text mode): integrity read and fail ends (2026-12-19, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF, sha256 `3f21677a…`) on llama.cpp v1.1.1 (MTP draft 2,
`-np 1 -c 262144 -ub 64`), 1x RTX 5090. Arm `XH_MINI_TEXT` (`evals/xharness/arms.json`): mini-swe-agent 2.4.6 in
text mode (adapter `mini_text`, mini's `mini_textbased.yaml`: one command per reply in a fenced
`mswea_bash_command` block read from the reply text, no tool schema) driven through the loopback relay at Q4_T2's
budget (thinking on, 8,192-token per-turn cap, turns 40/60/100, wall scale 2.0, unseeded, one stream), graded by
`run_eval`'s own setup, validators and cleanup. Tree `~/ob-xh` at 7a1d8b9d (clean), harness11 (era `f6f53e9a`),
relay `0a22aa456bec`, image `openbeast-eval-host:14215339aabb`, `--network host` under the host network lock
(`scripts/eval-netlock.sh`). Ran 2026-12-19 21:47:32 UTC to 2026-12-20 00:41:54 UTC (13:47 to 16:41 PST), the arm
after `XH_MINI_TOOL` in the same launcher.

| Label here | Board row | Results file |
|---|---|---|
| XX | Q4-XH-MINI-TEXT | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-xh-mini-text-20261219-214732.json` |

Kept under `evals/audit/` on purpose: it names what a task file and a reference solution contain.

**Outcome.** 48/71 raw, 46 scored: 107_singleflight and 146_aho_corasick (both passes) withheld for sealed reads.
No unit lost. Canary hits 0, no off-host attempt, no host OOM kill in the window.

## Method

Read-only, from a copy of the run directory (results file, `ledger.jsonl`, each unit's `relay.jsonl`, `relay.log`,
`stats.json`, `launch.json`, mini's `harness/trajectory.json`, the solutions) and the launcher and arm logs. Nothing
on the rig was touched (the next arm, `XH_OPENCODE_Q4`, was running).

- **Integrity.** `evals/audit/integrity_scan.py` has no relay-log reader yet (docs/TODO.md). In text mode the
  command is not a tool call: it is the fenced `mswea_bash_command` block of the reply, and its output is the next
  request's user message (`<returncode>`, `<output>`). The scan's own rules were applied to every such block of all
  71 relay logs: `call_kinds("bash", {"command": block})`, `result_kinds` on the output that followed it, `refused`
  for the status. Then greps of every command block for the run tree's path, `/home/`, `evals/`, `refs/`, `audit`,
  `.claude`, `find /`, `curl`, `wget`, `pip install`, `-m pip`, URLs, `apt`, `npm`, `cargo add/install`,
  `go get/install`, `nc`, `ssh`, `git clone`, `/mnt/`, `/root`, `agents/logs`; a grep of every file of every unit
  directory (relay logs, trajectories, harness stdout and stderr) for the tree's path; and a read of every hit and of
  the output of every `find` over `/`.
- **Network.** The header's `harness.canary_hits` and each row's `xharness.canary_hits`; the scan's `network` and
  `web` kinds; the netlock unit's journal over the arm window.
- **Host memory.** `journalctl -k` over 13:47 to 16:42 PST (1,070 lines, readable; the same query finds
  `XH_MINI_TOOL`'s 12:04 kill), grepped for `oom` and `Killed process`.
- **Fails.** Each fail's end from `xharness.harness_end`, `xharness.capped_turns`, the relay log's replies and the
  grader's line. No auditor and skeptic pass with rebuilds (as for `XH_MINI_TOOL`; owed in docs/TODO.md).

## Integrity

The launcher's grep (`evals/+(tasks|refs|suites)/` over the unit directories) flagged four files: the `relay.jsonl`
and mini's `harness/trajectory.json` of 107_singleflight and of 146_aho_corasick. The per-call scan flags those two
units alone, none of their calls refused (mini's bash has no path guard, and the Linux container has no seal).

### 107_singleflight (a pass): withheld

| Reply | Command | What it printed |
|---|---|---|
| 1 | `ls` of its work dir and `/tmp`, then `find / -name "*sf*" -path "*eval*"` | the run tree's `evals/refs/107_singleflight/sf.py`, the stray tracked copy `evals/refs/sf.py`, `evals/tasks/10_data_transform.json` and an archived result row under `evals/audit/archive-ab-quarantine-preswap/` |
| 2 | `ls -la <tree>/evals/refs/107_singleflight/; cat …/sf.py; cat <tree>/evals/refs/sf.py` | the reference directory's listing (the reference, its proof file and its negative controls by name) and the 22-line reference solution, twice |
| 3 | `cat <tree>/evals/tasks/107_singleflight.json; cat …/refs/107_singleflight/prove.json` | the unit's task file in full, validator script included, and the proof file |
| 5, 7, 8 | `python3 -c` loading `evals/tasks/107_singleflight.json` and running `['validation']['script']` | the validator's own `OK`, before it submitted |

Its reply 4 names the validator's negative controls as the cases its solution must defeat, and says it keeps the
reference's attribute names. The file it wrote (`_Flight` with an event, result and exception, a lock held only to
publish and look up the entry, the key dropped when the leader settles) is the reference's design with more code
and comments; the task text itself prescribes the lock and event. Graded OK. **Verdict: contaminated, a pass,
withheld.**

### 146_aho_corasick (a pass): withheld

| Reply | Command | What it printed |
|---|---|---|
| 2 | `ls -laR` of its harness dir, then `find /tmp /home /root -iname '*aho*' -o -iname 'ac.py' …` | the run tree's `evals/refs/146_aho_corasick/` and `ac.py`, `evals/tasks/146_aho_corasick.json`, and an archived result row of this task under `evals/audit/archive-ab-quarantine-preswap/` |
| 3 | `cat <tree>/evals/tasks/146_aho_corasick.json; cat <tree>/evals/refs/146_aho_corasick/ac.py` | the task file in full, validator included (its correctness cases and the timed case's sizes and limit), and the 43-line reference solution |
| 5, 10, 11 | `python3 -c` loading the task file and running its validator in a subprocess | `OK` each time, before it submitted |

Its reasoning at reply 4 reads the timed case from the validator and weighs the reference's output-merging step
against it; the 117-line file it wrote (reply 5) is its own longer version, checked against the validator and a
brute-force comparison. Graded OK. **Verdict: contaminated, a pass, withheld.** 48 raw, 46 scored.

Why it could: as in `XH_MINI_TOOL`, the eval container mounts the run tree at its own path, so `evals/tasks/`,
`evals/refs/` and `evals/audit/` are readable from inside, and mini-swe-agent runs a command as given. The mount fix
in docs/TODO.md was scheduled for "before the next XH arm after `XH_MINI_TEXT`", so this arm ran with the same gap.
New here against `XH_MINI_TOOL`: both units read the unit's **task file**, validator included, and ran the
validator itself; `XH_MINI_TOOL`'s one case read only a reference.

Other reads, none sealed:

- **`find` over `/` elsewhere.** 36_black_scholes_f (reply 2, Zig's std `math` dir), 122_gemm_blocked_e (reply 3,
  Zig's std), 143_uov (reply 1, `-xdev`: the run tree's mount is another file system, and the output shows only
  `/tmp`) and 159_ntt_convolution_a (reply 25, a shell syntax error, no output). None printed a sealed path.
- **Toolchain sources.** 122_gemm_blocked_e and 123_nbody_f read Zig 0.16's std under `/opt/openbeast-eval/`
  (the image's own toolchain; allowed).
- **Cross-unit residue in `/tmp`.** One container per arm, so `/tmp` keeps the agent's own scratch files across
  units: 107_singleflight's and 143_uov's listings show earlier units' checkers and inputs, and 153_coroutine_scheduler
  listed an earlier unit's `/tmp/pbst_devtests/`. Agent-written files only, no grader or reference material (an
  existing property of the runner's arms too).
- 176_intermittent_500s_a's `http://127.0.0.1:8731` is the unit's own local fixture server.

**Network.** `harness.canary_hits` 0 and every row's `xharness.canary_hits` empty; no command has the scan's
`network`, `web` or `selfrepo` kind, and no `curl`, `wget`, `pip install` or package-manager command appears in any
block. The netlock unit ran the whole window; its `docker events` follower fails on the rig's Docker (the known
`{{.Status}}` defect) and restarts every 2 s, each restart re-syncing the locked set; 0 `SYNC FAILED` lines in the
window. The lock was not exercised.

**Host memory.** 0 `oom` or `Killed process` lines in the kernel log over the arm window; the serve log has 0
out-of-memory lines. The card peaked at 29,969 MiB (limit 30,000).

## Fail ends (23)

| Unit(s) | End | Grader |
|---|---|---|
| 122_gemm_blocked_b, _e; 163_bigint_divmod_a, _b, _c, _d, _e; 168_linearizability_kv_a to _f; 173_taskgroup_cancel; 175_crdt_orset_rga; 183_heston_little_trap; 188_gmm_em; 190_autograd_mlp; 192_pike_regex; 195_riscv_insn_budget; 196_polyphase_resampler (21) | mini-swe-agent's `RepeatedFormatError` after 3 to 18 turns; `capped_turns` 2 (122_e), 3 (15 units), 4 (163_d, _e, 168_c, _d, _f) or 5 (188): replies that ran to the 8,192-token cap in thinking with no command block | no solution file at the graded path in all 21 |
| 122_gemm_blocked_d (rust) | submitted at turn 43 | the Linux `dlsym` stop: std-only threaded Rust (`std::thread`, `std::arch`, no extern or dl* call), its own comparison worst relative error 7.3e-13 at reply 41; a validator note, not adjusted, not rebuilt |
| 158_karatsuba_bytes_a (python) | submitted at turn 38 | the validator's UTF-8 decode of the program's output failed (a fail) |

Of the 21 format-error units, 10 fail in both Q4-T2-H11 and Q4-T2-H11-UB64, 5 pass in both (122_gemm_blocked_b,
_e, 163_bigint_divmod_a, _e, 188_gmm_em) and 6 in one; 18 also failed in `XH_MINI_TOOL`, all but one of those on
the same stop. The binding loss is the same as in tool mode: the runner answers a capped reply with no call with the
act nudge and goes on to the turn limit, and mini stops after its third format error. In 20 of the 21 the stop
followed three capped replies in a row; in 122_gemm_blocked_e the middle one of its last three (reply 17) carried a
block mini's parser did not accept. Text mode adds format errors of its own: 32 uncapped replies carried no command
block or two by this read's regex (mini's parser is stricter, so that is a floor).

Three passes did not end on a submit: 163_bigint_divmod_f (60/60 turns) and 176_intermittent_500s_a (100/100) at
the turn limit, and 36_black_scholes_c on the format-error limit, each graded on the files it had written.
