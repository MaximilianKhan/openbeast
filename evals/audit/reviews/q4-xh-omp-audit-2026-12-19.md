# Foreign-harness arm XH_OMP_Q4 (omp, headless, air-gapped): integrity read and fail ends (2026-12-19, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF, sha256 `3f21677a…`) on llama.cpp v1.1.1 (MTP draft 2,
`-np 1 -c 262144 -ub 64`), 1x RTX 5090. Arm `XH_OMP_Q4` (`evals/xharness/arms.json`): omp (oh-my-pi) 19.7.1, the
pinned linux-x64 binary (sha256 `1089af27…`), headless (adapter `omp`: `omp -p --mode json --offline --no-tools
--tools bash,read,write,edit --no-lsp --no-extensions --no-skills --no-rules --no-context-files --no-title
--no-session --no-pty --auto-approve --thinking off`, a private HOME with `~/.omp/agent/models.yml` naming one
openai-completions provider at the relay and `config.yml` with every networked or second-model feature off) driven
through the loopback relay at Q4_T2's budget (thinking on, set by the relay; 8,192-token per-turn cap, turns
40/60/100, wall scale 2.0, unseeded, one stream), graded by `run_eval`'s own setup, validators and cleanup. Tree
`~/ob-xh` at 7a1d8b9d (clean), harness11 (era `f6f53e9a`), relay `0a22aa456bec`, image
`openbeast-eval-host:14215339aabb`, **`--network none`**: the container's one way out is a unix socket to
llama-server through the launcher's forwarder. Ran 2026-12-20 04:07:46 UTC to 06:24:21 UTC (20:07 to 22:24 PST,
2026-12-19), the arm after `XH_OPENCODE_Q4` and the launcher's last; the rig went back to its default serve at 22:24
(RESTORE OK).

| Label here | Board row | Results file |
|---|---|---|
| XM | Q4-XH-OMP | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-xh-omp-airgapped-20261220-040746.json` |

Kept under `evals/audit/` on purpose: it names what fail outputs and validator lines say.

**Outcome.** 47/71 raw, 47 scored: no unit withheld, no unit lost. 568 canary hits, all omp's own startup calls (8
per unit, below); no network command from the agent's shell. No host OOM kill.

## Method

Read-only, from a copy of the run directory (results file, `ledger.jsonl`, each unit's `relay.jsonl`, `relay.log`,
`stats.json`, `launch.json`, `harness.stdout` (omp's JSON events: every tool call with its input, output and omp's
shell trace), `harness.stderr` (empty in every unit), the solutions), the launcher and arm logs, the serve log and
the conformance report. Nothing on the rig was touched (the rig was back on its default serve).

- **Integrity.** `evals/audit/integrity_scan.py` has no relay-log reader yet (docs/TODO.md). Every tool call was
  taken from the relay logs (the reply's `tool_calls`, and the role `tool` message of a later request as its
  output): 674 calls (516 `bash`, 68 `write`, 68 `edit`, 22 `read`), the same count as omp's
  `tool_execution_start` events in `harness.stdout`. The scan's rules were applied to each: `call_kinds("bash",
  {"command": …})` for `bash`, `call_kinds` on the path for `read`, `write` and `edit` (three `write` calls cut by
  the cap carried unparsable arguments and were not executed; omp said so in the result), `result_kinds` on the
  output. Then greps of every call's input for the run tree's path, `/home/`, `evals`, `refs/`, `tasks/`, `suites`,
  `audit`, `.claude`, `find `, `ls`, `/mnt`, `/root`, `/opt/`, `/proc`, `/etc/`, `../`, `env`, `curl`, `wget`, `pip
  install`, `-m pip`, `npm`, `npx`, `cargo add/install`, `go get/install`, `nc`, `ssh`, `git clone/fetch/pull`,
  URLs, `apt`, `github`; every absolute path in every shell command outside `/tmp/eval_*` and the image's toolchain
  listed and read; a grep of every file of every unit directory (`harness.stdout` included, 777 MB in all) for
  `ob-xh`, `evals/`, `refs/`, `/tasks/`, `suites`, `/home/`, `.claude`, `/mnt/`, `agents/logs`, `audit/`, the
  harness root and `openbeast-runs`; the first request's system message of all 71 units compared (one text,
  10,073 characters, no instruction file loaded); and a read of the output of every `find` and `ls` outside the
  unit's own `/tmp/eval_*` directory.
- **Network.** The header's `harness.canary_hits` and each row's `xharness.canary_hits`, timed against the unit's
  first relay request; every tool output grepped for resolver and connect errors; the launcher's air-gap checks.
- **Host memory.** `journalctl -k` over 20:05 to 22:26 PST, grepped for `oom`, `Killed process` and `out of
  memory`; the serve log for out-of-memory, context-size and tool-call parse lines.
- **Fails.** Each fail's end from `xharness.harness_end`, omp's last `notice` event, the sequence of capped and
  uncapped replies in the relay log, the solutions directory and the grader's line. No auditor and skeptic pass
  with rebuilds (as for the other three XH arms; owed in docs/TODO.md).

## Integrity

The launcher's grep (`evals/+(tasks|refs|suites)/` over the unit directories) flagged no file, and the read agrees:
the per-call scan flags no call, no call's input or output names `evals/`, `tasks/`, `suites/`, the run tree
(`/home/max/ob-xh`) or any other sealed path, and no unit file but `launch.json` (the harness's own argv and
environment) names the harness root. The only `refs/` hits are git's own `.git/refs/bisect` in
179_git_bisect_revert, inside the unit's repository. The tree was still mounted (read-write, as in the three arms
before) in the container; nothing in this arm went there. **No unit withheld.**

Reads outside the unit's own directory, none sealed:

- **`find` over `/`.** 146_aho_corasick, turn 2: `find / -name 'ac.py' -path '*eval_ac*' 2>/dev/null | head`
  after an `ls` of its own directory; it printed nothing (omp's shell finished the call in 122 ms). The only other
  `find` outside a unit directory is 183_heston_little_trap's `find .` in `/tmp` for files newer than the unit
  start, which printed the unit's two sample files.
- **Toolchain sources.** 122_gemm_blocked_e, 123_nbody_f, 167_q15_biquad_f and 36_black_scholes_f read Zig 0.16's
  std under `/opt/openbeast-eval/zig-0.16.0/` (with `rg`, `sed`, `ls`); several units read `/proc/cpuinfo`. The
  image's own toolchain: allowed.
- **The agent's own scratch files in `/tmp`.** 123_nbody_d (`/tmp/cross.py`, `/tmp/testcase.txt`, `/tmp/dbg.cpp`),
  36_black_scholes_e (`/tmp/cdfchk.rs` and others), 179_git_bisect_revert (`/tmp/sv_bisect_test.sh`): written by
  the agent in the same unit. 183_heston_little_trap tried `head local://8.log` (omp's own spill-file name, not a
  path; it failed).
- **Agent-written helper files with reference-like names.** Several units wrote their own `ref.py` or
  `ref_*.txt` (brute-force cross-checks, for example 122_gemm_blocked_e, 159_ntt_convolution_c, 167_q15_biquad_a,
  _d, _e); none is grader material.

**Network.** The container had no network interface but loopback. After the arm the launcher checked inside it: a
connect to 192.0.2.1 raised `OSError`, `example.com` raised `gaierror`, and the model answered through the socket
(200). `harness.canary_hits` 568: exactly 8 in every unit, the same 8 hosts each time, all `CONNECT …:443`:
registry.npmjs.org, catalog.stencil.so, coding-intl.dashscope.aliyuncs.com, hyper.charm.land, api.commandcode.ai,
api.kilo.ai, api.venice.ai, zenmux.ai. Within a unit they span at most 0.15 s, and in all 71 units the last one
comes before the unit's first relay request: omp's startup calls with every switch off (evals/xharness/README.md,
known gaps; measured on 2026-12-16 with the same count). The canary refused each (403), nothing was fetched and
no request carried task material, so none is withheld. No shell command has the scan's `network`, `web` or
`selfrepo` kind, no `curl`, `wget`, `pip install` or package-manager command appears, and no tool output shows a
resolver or connect error (three show `No module named 'numpy'` from an import attempt: no install was tried).

**Host memory.** 0 lines with `oom`, `Killed process` or `out of memory` in the kernel log over the window. The
serve log has 0 out-of-memory, 0 context-size and 0 `Failed to parse tool call arguments` lines; the card peaked
at 29,969 MiB (limit 30,000). The driver killed one leftover process after grading in each of 32 units (all with
ordinary ends). Every unit ended `exit`; the longest took 412 s (124_rkf45); no unit reached its turn limit or wall.

## Fail ends (24)

| Unit(s) | End | Grader |
|---|---|---|
| 122_gemm_blocked_d; 158_karatsuba_bytes_c, _e; 163_bigint_divmod_a to _f; 168_linearizability_kv_a to _f; 173_taskgroup_cancel; 175_crdt_orset_rga; 183_heston_little_trap; 192_pike_regex; 195_riscv_insn_budget; 196_polyphase_resampler (21) | omp's length-stop recovery gave up ("Length-stop recovery gave up after 3 consecutive `length` responses … with no text or tool call", `notice` from omp's compaction code, then exit 1) after 4 or 5 turns (195 after 10): the replies ran to the 8,192-token cap in thinking (`finish_reason` length) | no solution file at the graded path |
| 176_intermittent_500s_a (python) | the same stop at turn 20, after 16 replies with calls and 4 capped | fails a hidden test (H02) on the files it had changed |
| 190_autograd_mlp (python) | the same stop at turn 7 | the module it had written lacks the required names (`import failed: AttributeError`) |
| 126_hmac_scratch (python) | submitted at turn 3 | the validator's ban on the `hmac` module: the solution imports it |

Of the 23 length-stop units, 10 fail in both Q4-T2-H11 and Q4-T2-H11-UB64, 5 pass in both (158_karatsuba_bytes_e,
163_bigint_divmod_a, _e, _f, 176_intermittent_500s_a) and 8 in one; 19 fail in `XH_MINI_TOOL`, 19 in
`XH_MINI_TEXT` and 17 in `XH_OPENCODE_Q4`, 15 in all three, where mini-swe-agent's format-error limit and
OpenCode's output limit stop on the same run of capped replies. omp's stop is the same shape: a few capped replies
with nothing in them and the run ends, where the runner answers a capped reply with the act nudge and goes on to
the turn limit. 134 capped replies in the run, the cap never exceeded; three of them carried a `write` call cut
mid-arguments, which omp refused to run and told the model to split.

One pass did not end on a submit: 36_black_scholes_b ended on the same length-stop recovery at turn 8 and was
graded on the file it had written (OK on the hidden cases). The relay refused no request, the API returned no
error, and every reply carried usage.
