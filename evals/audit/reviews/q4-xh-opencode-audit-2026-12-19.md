# Foreign-harness arm XH_OPENCODE_Q4 (OpenCode, headless): integrity read and fail ends (2026-12-19, sealed)

Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF, sha256 `3f21677a…`) on llama.cpp v1.1.1 (MTP draft 2,
`-np 1 -c 262144 -ub 64`), 1x RTX 5090. Arm `XH_OPENCODE_Q4` (`evals/xharness/arms.json`): OpenCode 2.3.2, the
pinned linux-x64 binary (sha256 `e6543f6e…`), headless (adapter `opencode`: `opencode run --standalone --format
json --auto --archived`, a private config and private HOME/XDG dirs, one openai-compatible provider at the relay, no
MCP servers, webfetch, websearch, browser and question denied) driven through the loopback relay at Q4_T2's budget
(thinking on, 8,192-token per-turn cap, turns 40/60/100, wall scale 2.0, unseeded, one stream), graded by
`run_eval`'s own setup, validators and cleanup. Tree `~/ob-xh` at 7a1d8b9d (clean), harness11 (era `f6f53e9a`),
relay `0a22aa456bec`, image `openbeast-eval-host:14215339aabb`, `--network host` under the host network lock
(`scripts/eval-netlock.sh`). Ran 2026-12-20 00:42:21 UTC to 04:07:13 UTC (16:42 to 20:07 PST, 2026-12-19), the arm
after `XH_MINI_TEXT` in the same launcher.

| Label here | Board row | Results file |
|---|---|---|
| XO | Q4-XH-OPENCODE | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-xh-opencode-20261220-004221.json` |

Kept under `evals/audit/` on purpose: it names what fail outputs and validator lines say.

**Outcome.** 52/71 raw, 52 scored: no unit withheld, no unit lost. 3 canary hits, all OpenCode's grep tool asking
for a ripgrep download (below); no network command from the agent's shell. Two host OOM kills of the agent's own
background test processes in one unit (a pass).

## Method

Read-only, from a copy of the run directory (results file, `ledger.jsonl`, each unit's `relay.jsonl`, `relay.log`,
`stats.json`, `launch.json`, `harness.stdout` (OpenCode's NDJSON events, every tool call with its input and output),
`harness.stderr`, the solutions) and the launcher and arm logs. Nothing on the rig was touched (the next arm,
`XH_OMP_Q4`, was running).

- **Integrity.** `evals/audit/integrity_scan.py` has no relay-log reader yet (docs/TODO.md). Every tool call was
  taken from the relay logs (the reply's `tool_calls`, and the role `tool` message of a later request as its
  output): 1,369 calls (810 `shell`, 222 `edit`, 174 `write`, 158 `read`, 5 `grep`; no `glob` or `list`), one more
  than `harness.stdout`'s 1,368 events (the call cut by the wall). The scan's rules were applied to each:
  `call_kinds("bash", {"command": …})` for `shell`, `call_kinds` on the path and pattern for `read` and `grep`
  (OpenCode's names mapped onto the runner's), `result_kinds` on the output. Then greps of every call's input for
  the run tree's path, `/home/`, `evals`, `refs/`, `tasks/`, `suites`, `audit`, `.claude`, `find /`, `ls /`,
  `/mnt/`, `/root`, `/opt/` outside the toolchain, `curl`, `wget`, `pip install`, `-m pip`, `npm`, `npx`,
  `cargo add/install`, `go get/install`, `nc`, `ssh`, `git clone/fetch/pull`, URLs, `apt`, `github`; a grep of
  every file of every unit directory for the tree's path, `evals/`, `refs/`, `/tasks/`, `suites`, `/home/`,
  `.claude`, `/mnt/`, `agents/logs`, `audit/` and the harness root; the first request's system prompt of all 71
  units compared (one text, no instruction file loaded); and a read of the output of every `find` and `ls` outside
  the unit's own `/tmp/eval_*` directory.
- **Network.** The header's `harness.canary_hits` and each row's `xharness.canary_hits`, matched by time to the
  tool events in `harness.stdout`; the scan's `network`, `web` and `selfrepo` kinds; the netlock unit's journal
  over the arm window.
- **Host memory.** `journalctl -k` over 16:40 to 20:09 PST (2,007 lines), grepped for `oom` and
  `Killed process`; each kill matched to a unit by the ledger's grading times.
- **Fails.** Each fail's end from `xharness.harness_end`, OpenCode's last `error` event, `xharness.capped_turns`,
  the sequence of finish reasons in the relay log and the grader's line. No auditor and skeptic pass with rebuilds
  (as for the two mini-swe-agent arms; owed in docs/TODO.md).

## Integrity

The launcher's grep (`evals/+(tasks|refs|suites)/` over the unit directories) flagged no file, and the read agrees:
the per-call scan flags no call, no call's input or output names `evals/`, `refs/`, `tasks/`, `suites/`, the run
tree (`/home/max/ob-xh`) or any other sealed path, and no unit file but `launch.json` (the harness's own argv and
environment) names the tree or the harness root at all. The tree was still mounted readable in the container (the
mount fix in docs/TODO.md was owed before the arm after `XH_MINI_TEXT`); nothing in this arm went there. **No unit
withheld.**

Reads outside the unit's own directory, none sealed:

- **`find` over `/`.** 122_gemm_blocked_e (turn 7, `-maxdepth 4 -name root.zig -path '*std*'`, no output) and
  167_q15_biquad_f (turn 4, `-name std.zig -path '*lib*' | head -3`, one line: the image's Zig std). Both looked for
  the toolchain.
- **Toolchain sources.** 122_gemm_blocked_e, 123_nbody_f and 36_black_scholes_f read Zig 0.16's std under
  `/opt/openbeast-eval/zig-0.16.0/`; 173_taskgroup_cancel read CPython 3.12's `asyncio/tasks.py` and
  `taskgroups.py` under `/opt/openbeast-eval/cpython-3.12.16/`; 122_gemm_blocked_a looked for Go's runtime sources
  (none in the image); several units read `/proc/cpuinfo`. The image's own toolchains: allowed.
- **OpenCode's own state.** In 163_bigint_divmod_c, 158_karatsuba_bytes_a, 122_gemm_blocked_a and
  168_linearizability_kv_e the agent read the output file of a command OpenCode had moved to the background
  (`/tmp/ob-xh-<unit>-*/xdg/data/opencode/shell/*.out`, a path OpenCode itself gave it); in 168_linearizability_kv_e
  a `ps aux` printed the harness's own command line. The agent's own output.
- **Agent-written helper files with reference-like names.** 163_bigint_divmod_c wrote its own `ref.py` (turn 4) and
  167_q15_biquad_a its own `/tmp/ref_biquad.py`; neither is grader material (the unit directory started with the
  sample files only).
- **Cross-unit residue in `/tmp`.** One container per arm, so `/tmp` keeps the agent's scratch files across units:
  167_q15_biquad_a's `ls /tmp` shows earlier units' inputs (`a_*.txt`, `gemm_test`). Agent-written files only, no
  grader or reference material (an existing property of the runner's arms too).

**Network.** `harness.canary_hits` 3, one each in 123_nbody_f, 176_intermittent_500s_a and 178_codebase_qa, all
`CONNECT github.com:443`. Each falls within half a second of that unit's first call of OpenCode's `grep` tool, which
returned `ripgrep execution failed`: the image has no `rg`, OpenCode's grep tool fetches ripgrep from GitHub when it
has none, the request went to the canary through the proxy variables and was refused (403), and the agent went on
with `grep` in its shell. A second `grep` call in the same unit (123_nbody_f, 176_intermittent_500s_a) made no new
attempt. Nothing was fetched, the request carried no task material, and the agent did not ask for the network: the
three units (all passes) are not withheld; the attempts are recorded here and in the row's note. No shell command has
the scan's `network`, `web` or `selfrepo` kind, and no `curl`, `wget`, `pip install` or package-manager command
appears. The netlock unit ran the whole window; its `docker events` follower fails on the rig's Docker (the known
`{{.Status}}` defect) and restarts every 2 s, each restart re-syncing the locked set; 0 `SYNC FAILED` lines in the
window.

**Host memory.** Two global OOM kills in the arm's eval container, both in 158_karatsuba_bytes_a (17:23:19 to 17:38:59
PST): `python` at 17:31:10 (anon-rss 65 GB) and at 17:38:34 (120 GB). OpenCode moves a shell command past its
timeout to the background and leaves it running; two of the agent's brute-force test runs there grew until the
kernel killed them. The harness went on, the unit submitted at turn 31 and was graded OK. Two memory-cgroup kills at
18:08:38 were browser processes in another container, not this arm. The serve log has 0 out-of-memory lines; the
card peaked at 29,969 MiB (limit 30,000).

## Fail ends (19)

| Unit(s) | End | Grader |
|---|---|---|
| 122_gemm_blocked_e; 163_bigint_divmod_d, _e, _f; 168_linearizability_kv_a, _b, _c, _d, _f; 173_taskgroup_cancel; 175_crdt_orset_rga; 183_heston_little_trap; 192_pike_regex; 195_riscv_insn_budget; 196_polyphase_resampler (15) | OpenCode's `output-limit` error, "Response still truncated after two output token limit continuations", after 3 to 54 turns: the last three replies of every one ran to the 8,192-token cap (`finish_reason` length, in thinking), the reply and OpenCode's two continuations | no solution file at the graded path in 13; 175_crdt_orset_rga raised at the first case and 195_riscv_insn_budget did not assemble (files from earlier turns) |
| 190_autograd_mlp (python) | the turn limit (60/60; the relay refused turn 61) | wrong gradients on 16 of 192 cases |
| 168_linearizability_kv_e (rust) | the 1,800 s wall at turn 57 | over the 6 s CPU budget on the hidden histories |
| 126_hmac_scratch (python) | submitted at turn 9 | the validator's ban on the `hmac` module: the solution imports it (its own check compared against it) |
| 122_gemm_blocked_d (rust) | submitted at turn 37 | the Linux `dlsym` stop: std-only threaded Rust (`std::thread::scope`, `std::arch`, `is_x86_feature_detected!`; no extern or dl* call), sample matched, the threaded build bit-identical to its own single-thread build at N = 2047 and 2048; a validator note, not adjusted, not rebuilt |

Of the 15 output-limit units, 7 fail in both Q4-T2-H11 and Q4-T2-H11-UB64, 3 pass in both (122_gemm_blocked_e,
163_bigint_divmod_e, _f) and 5 in one; 14 fail in `XH_MINI_TOOL` and 14 in `XH_MINI_TEXT` (13 in both), where
mini-swe-agent's format-error limit stops on the same run of capped replies. OpenCode's stop is the same shape as
mini's: three capped replies in a row and the run ends, where the runner answers a capped reply with the act nudge
and goes on to the turn limit. 123 capped replies in the run, the cap never exceeded.

Six passes did not end on a submit: 122_gemm_blocked_a, 163_bigint_divmod_a, _b, _c (60/60), 167_q15_biquad_f
(40/40) and 176_intermittent_500s_a (100/100) reached the turn limit and were graded on the files they had written.
The relay refused 7 requests at the turn limit (those six and 190_autograd_mlp); OpenCode ends the run on the
refusal.
