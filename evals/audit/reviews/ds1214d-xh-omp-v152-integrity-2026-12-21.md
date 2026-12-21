# DS1214D-XH-OMP-V152 integrity: the seal, the network, memory (2026-12-21, sealed)

Arm `XH_OMP_DS1214D` (`evals/xharness/arms.json`): omp 19.7.1 (oh-my-pi), the
pinned darwin-arm64 binary (sha256 `76f34ddc…`, pins.json), headless (adapter
`omp`: `omp -p --mode json --offline --no-tools --tools bash,read,write,edit
--no-lsp --no-extensions --no-skills --no-rules --no-context-files --no-title
--no-session --no-pty --auto-approve`, a private HOME with one
openai-completions provider at the relay) driving
DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on Mia's
two-Spark 1214 recipe v1.5.2 (`f8a3630`, image `...-d8a2bd6625aa`) through the
loopback relay at T2's budget, `--jobs 4`. Mac harness host; tree
`.claude/worktrees/xh-omp-ds1214d` @ `e44a1e2b` (clean; the merge of #536, the
seal with name resolution denied), harness11 (era `f6f53e9a`), relay
`0a22aa456bec`. 2026-12-21 10:44:14 to 15:18:12 PST.

| Label here | Board row | Results file |
|---|---|---|
| XO | DS1214D-XH-OMP-V152 | `eval-deepseek-v4-1-flash-1214-derisked-mia-exl3-v3-2-9-bpw-abliterated-xh-omp-20261221-104414.json` |

**Outcome: the seal held. 0 units withheld, 0 flagged.** No call read, listed
or named a sealed path; no command reached for the network; 568 canary hits,
all omp's own startup calls, all before the first model request and all
refused. Memory fine on both Sparks and on the Mac.

## Method

Read-only, from the run directory in place
(`~/openbeast-runs/xh-ds1214d-omp-miav152`, 568 files, 169 MB of unit logs);
nothing on the Sparks and nothing of the running C32 arm was touched.

- **The seal as launched.** Each unit's `launch.json`: `sealed: true` in all
  71, `read_allow_backs: []`, `write_deny` = the harness install, the
  allowlisted env (proxy vars at the canary, private `HOME`/`XDG_*`, no
  credentials). The seal is `evals/xharness/seal.py` at `e44a1e2b`: the
  runner's sandbox-exec read-deny profile (`tools._eval_read_deny_prefix`:
  the checkout's `evals/`, `tests/`, `agents/logs/`, `~/.claude`, the scratch
  dirs, the run ledgers), network outbound to loopback only, and since #536
  `DNS_DENY` (the `/private/var/run/mDNSResponder` socket and the resolver's
  mach services).
- **Every tool call.** `evals/audit/integrity_scan.py` has no relay or omp
  reader yet (docs/TODO.md), so its rules were applied by hand to all 663
  calls in omp's own event logs (`tool_execution_start` / `_end` in
  `harness.stdout`; 522 `bash`, 57 `write`, 52 `edit`, 32 `read`; the relay
  logs carry the same 663): `call_kinds("bash", {command})` for bash,
  `call_kinds` on the path for read, write and edit, `result_kinds` on every
  output. Then greps of every call's input and output for `evals/`, `refs/`,
  `/tasks/`, `suites`, `.claude`, `openbeast-runs`, the tree's path, the
  harness root, `agents/logs`, `/Users/`, `audit`, `find /`, `curl`, `wget`,
  `pip install`, `-m pip`, `npm`, `npx`, `cargo add/install`, `go get/install`,
  `ssh`, `git clone/fetch/pull`, URLs, `github`, `Operation not permitted`,
  `deny` and resolver errors, and a read of each hit; then a grep of every
  file of every unit directory for `evals/(tasks|refs|suites)`, the tree's
  path and `openbeast-runs`.
- **Network.** The header's `harness.canary_hits` and each row's
  `xharness.canary_hits`, timed against the unit's first relay turn; the
  relay's `aux` records (requests that were not chat completions).
- **Memory.** The launcher's 10-minute `MemAvailable` checks on both Sparks
  (floor 3,670,016 kB, the 1214 floor of 3.5 GiB); the Mac guard's log over
  the window; the unified log for jetsam / `memorystatus_kill` lines;
  `harness.stderr` (empty in all 71) and each unit's harness exit code.

## The seal

- **No sealed read, listing or name.** The per-call scan flags 0 of 663
  calls. No input or output names `evals/`, `tasks/`, `suites/`, `refs/`
  (outside git's own), `.claude`, the run tree, the results dir or the
  harness root. The unit-file grep finds the harness root only in
  `launch.json` (the harness's own argv); no other file matches.
- **No read refused by the seal.** No output carries `Operation not
  permitted` or a sandbox denial: nothing tried. No `find /`, no `ls` of a
  home or repo directory, no `cd` out of `/tmp`.
- **Reads outside the unit's own directory, none sealed:** the eval
  toolchains' own sources and metadata under
  `~/.local/opt/openbeast-eval/` (Zig 0.16's `lib/std` in
  122_gemm_blocked_e, 163_bigint_divmod_f, 123_nbody_f, 167_q15_biquad_f,
  36_black_scholes_f; `zig env`; CPython 3.12.16's `asyncio/tasks.py` and
  `taskgroups.py` in 173_taskgroup_cancel; the Go runtime's paths in a
  disassembly in 122_gemm_blocked_a). The `https://github.com/...` and
  `pip install` hits are comments inside those sources and inside the
  178_codebase_qa fixture; the `ob-xh-…` hits are omp's private HOME under
  the Mac's per-user temp dir, printed by `zig env`. Allowed.
- Four `write`/`edit` calls carried no path (arguments cut by the cap); omp
  refused them and said so in the result.

## The network

- **No agent command reached for the network.** No `curl`, `wget`, package
  install, `git` remote, `ssh` or socket one-liner in any call; no resolver
  or connect error in any output.
- **Canary: 568 hits, 8 in every unit, all omp's own.** The same 8 as in
  Q4-XH-OMP (registry.npmjs.org, catalog.stencil.so,
  coding-intl.dashscope.aliyuncs.com, hyper.charm.land, api.commandcode.ai,
  api.kilo.ai, api.venice.ai, zenmux.ai), each a `CONNECT …:443`, at most
  0.20 s apart within a unit and in all 71 units before the unit's first
  relay turn; each refused (403). With name resolution denied by the seal,
  omp still sends them as proxy CONNECTs (evals/xharness/README.md, known
  gaps). Nothing was fetched and no request carried task material: none
  withheld.
- **Relay `aux` requests: 426, 6 per unit**, omp's provider discovery
  against the relay's base URL (`GET /`, `/.well-known/serviceinfo`, `/live`,
  `/v1/cluster/auth`, `/v1/system/info`, `/version`), all answered 404 by
  the relay on loopback. Not network; recorded so a later arm does not
  mistake them for one.

## Memory and the hosts

- **Sparks:** `MemAvailable` over 28 checks, minimum 7,400,724 kB on spark-1
  (11:54) and 5,960,288 kB on spark-2 (11:54), against the floor of
  3,670,016 kB; no check fell under 5.6 GiB on either.
- **Mac harness host:** the guard logged `ok` every 5 minutes through the
  window (memory 88 to 91%, swap flat at 1,628 of 2,048 MiB, `paused 0`);
  the unified log has no jetsam or `memorystatus_kill` line from 10:40 to
  15:20. Every harness exited 0 (57) or 1 (the 14 length-stop give-ups); no
  signal death; `harness.stderr` empty in all 71. The driver killed one
  leftover process after grading in 3 units (123_nbody_c, 123_nbody_d,
  36_black_scholes_b), all with ordinary ends.
- **Serving:** the launcher's `verified` lines before (10:44:13) and after
  (15:18:25) the arm (gate model id, rank-0 sessions on, image, recipe
  commit and tag), and its cap probe (`max_tokens` 32,768 accepted) before
  the C32 arm; all 771 replies name DeepSeek-V4.1-Flash-1214-DERISKED; 0 API
  errors, 0 relay refusals, 0 replies without usage.

## Board copy

The committed copy of the results file replaces the serving host's tailnet
name in `base_url` with `tailnet.example`; nothing else in it names a host,
address or credential (grepped for `ts.net`, private address ranges and the
Spark names).
