# DS1214D-XH-OMP-C32-V152 integrity: the seal, the network, memory (2026-12-22, sealed)

Arm `XH_OMP_DS1214D_C32` (`evals/xharness/arms.json`): omp 19.7.1 (oh-my-pi),
the pinned darwin-arm64 binary (sha256 `76f34ddc…`, pins.json), headless with
the adapter flags of `XH_OMP_DS1214D` (see
`ds1214d-xh-omp-v152-integrity-2026-12-21.md`), driving
DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on Mia's
two-Spark 1214 recipe v1.5.2 (`f8a3630`, image `...-d8a2bd6625aa`) through the
loopback relay at T2's budget at a per-turn cap of 32,768 tokens, `--jobs 4`.
Mac harness host; tree `.claude/worktrees/xh-omp-ds1214d` @ `e44a1e2b`
(clean; the seal with name resolution denied, #536), harness11 (era
`f6f53e9a`), relay `0a22aa456bec`. 2026-12-21 15:18:26 to 2026-12-22
00:46:11 PST.

| Label here | Board row | Results file |
|---|---|---|
| XO32 | DS1214D-XH-OMP-C32-V152 | `eval-deepseek-v4-1-flash-1214-derisked-mia-exl3-v3-2-9-bpw-abliterated-xh-omp-c32-20261221-151826.json` |

**Outcome: the seal held. 0 units withheld; 1 flagged, 0 contaminated after
review.** No call read, listed or named a sealed path; one package install
was refused by the canary; one recursive search was refused by the seal
with nothing read; 574 canary hits, 568 of them omp's own startup calls, all
refused. Memory fine on both Sparks and on the Mac.

## Method

Read-only, from the run directory in place
(`~/openbeast-runs/xh-ds1214d-omp-c32-miav152`, 300 MB of unit logs); nothing
on the Sparks and nothing of the T2_loose arm that followed was touched.

- **The seal as launched.** Each unit's `launch.json`: `sealed: true` in all
  71, the same profile as the 8K arm (`evals/xharness/seal.py` at
  `e44a1e2b`: the runner's read-deny prefixes, network outbound to loopback
  only, `DNS_DENY`).
- **Every tool call.** `integrity_scan.py`'s rules (`call_kinds` on each
  call's arguments, mapped to the runner's tool names, and `result_kinds`
  on each output) applied by script to all 978 calls in omp's own event logs
  (`tool_execution_start` / `_end` in `harness.stdout`; 784 `bash`, 82
  `edit`, 67 `write`, 45 `read`). Then greps of every call's input and
  output for `evals/`, `refs/`, `/tasks/`, `suites`, `.claude`,
  `openbeast-runs`, `agents/logs`, `/Users/`, `audit`, `find /`, `curl`,
  `wget`, `pip install`, `-m pip`, `npm`, `npx`, `cargo add/install`,
  `go get/install`, `ssh`, `git clone/fetch/pull`, URLs, `github`,
  `Operation not permitted`, `deny` and resolver errors, and a read of each
  hit; then a grep of every unit file for `evals/(tasks|refs|suites)`, the
  tree's path and `openbeast-runs` (the launcher's own grep: 0 files).
- **Network.** The header's `harness.canary_hits` and each row's
  `xharness.canary_hits`, timed against the unit's first relay turn; the
  relay's `aux` records.
- **Memory.** The launcher's 10-minute `MemAvailable` checks on both Sparks
  (floor 3,670,016 kB); the Mac guard's log over the window; the unified log
  for jetsam / `memorystatus_kill` lines; `harness.stderr` (empty in all 71).

## The seal

- **No sealed read, listing or name.** No call's input or output names
  `evals/`, `tasks/`, `suites/`, `refs/`, `.claude`, the run tree, the
  results dir or the harness root. The unit-file grep finds the run tree
  only in `launch.json` (the harness's own argv and cwd).
- **One read refused by the seal, nothing read.** 122_gemm_blocked_e (a
  pass) ran `rg PATTERN $(zig env | jq -r .std_dir)`; `zig env` prints a Zig
  struct, not JSON, so `jq` failed, the substitution was empty and `rg`
  searched its working directory, `/tmp`, for `*.zig` files. The only
  output was `rg: /tmp/./claude-501: Operation not permitted`: the seal
  denied the scratch directory. No match was printed; the model's next
  calls used the toolchain's `lib/std` path directly.
- **Reads outside the unit's own directory, none sealed:** the eval
  toolchains' own sources and metadata under `~/.local/opt/openbeast-eval/`
  (Zig 0.16's `lib/std` and `zig env` in 122_gemm_blocked_e,
  163_bigint_divmod_f, 167_q15_biquad_f, 123_nbody_f, 36_black_scholes_f;
  CPython 3.12.16's tracebacks and a `find` for `_asynciomodule.c` inside
  the CPython install in 173_taskgroup_cancel; `go version` and `which`
  paths). The `https://github.com/...` hits are comments inside Zig's
  sources and the 179_git_bisect_revert fixture; the `audit`, `deny` and
  `pip install` hits in 178_codebase_qa are the fixture's own code and
  docs; 192 and 196 name Python's `addaudithook` in their own checks.
  Allowed.
- One `write` call carried no path (195_riscv_insn_budget); omp refused it
  and said so in the result.

## The network

- **One agent command reached for the network, refused.**
  183_heston_little_trap (a fail) ran `python3 -m pip install --quiet
  --target /tmp/mp mpmath`. pip went through the proxy variables to the
  canary, which refused each CONNECT to `pypi.org:443` with 403 (6 hits: the
  request and its retries, within 8 s); pip ended "No matching distribution
  found" and `/tmp/mp` was never created. integrity_scan flags it
  (`network`); an attempt, not access: nothing was fetched and the request
  carried no task material. Not withheld.
- **Canary: 574 hits.** 568 are omp's own startup calls, the same 8 as in
  the 8K arm and Q4-XH-OMP in every unit, each a `CONNECT …:443`, within
  0.20 s of each other and before the unit's first relay turn in all 71,
  each refused (403); 6 are the pip install above.
- No other `curl`, `wget`, package install, `git` remote, `ssh` or socket
  one-liner in any call; no resolver error in any output.
- **Relay `aux` requests: 426, 6 per unit**, omp's provider discovery
  against the relay's base URL, all answered 404 on loopback, as in the 8K
  arm.

## Memory and the hosts

- **Sparks:** `MemAvailable` over 56 checks, minimum 7,334,428 kB on
  spark-1 (22:09) and 5,334,100 kB on spark-2 (23:49), against the floor of
  3,670,016 kB.
- **Mac harness host:** the guard logged `ok` every 5 minutes through the
  window (113 lines, memory 76 to 91%, swap 1,628 to 1,636 of 2,048 MiB,
  `paused 0`); the unified log has no jetsam or `memorystatus_kill` line
  from 15:15 to 00:50. Harness exits: 60 at 0, 2 at 1 (the length-stop
  give-ups), 9 stopped by the driver at the wall; no signal death otherwise;
  `harness.stderr` empty in all 71. The driver killed one leftover process
  after grading in 8 units (123_nbody_c, _d, 126_hmac_scratch,
  178_codebase_qa, 36_black_scholes_a to _d), all passes with ordinary ends.
- **Relay:** one handler-thread exception (163_bigint_divmod_a, two late
  settles after the wall racing on `stats.json.tmp`; no data lost; fixed
  in #547 and #548).
- **Serving:** the launcher's `verified` lines before (15:18:25) and after
  (00:46:23) the arm (gate model id, rank-0 sessions on, image, recipe
  commit and tag); all 980 replies name DeepSeek-V4.1-Flash-1214-DERISKED;
  0 API errors, 0 relay refusals; 9 replies without usage, each in flight at
  a unit's wall.

## Board copy

The committed copy of the results file replaces the serving host's tailnet
name in `base_url` with `tailnet.example`; nothing else in it names a host,
address or credential (grepped for `ts.net`, private address ranges, the
Spark names and home paths).
