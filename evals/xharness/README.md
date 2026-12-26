# evals/xharness: foreign-harness reference rows

Runs a v5 unit under an **outside** agent harness (mini-swe-agent in tool and
text mode, OpenCode, omp) at one of our arm's budgets, and grades it with
`run_eval`'s own setup, validation and cleanup. Spike status: plumbing proven
offline against `tests/fakes/scripted_engine.py`. First real-hardware row:
`Q4-XH-MINI-TOOL` (2026-12-19, `XH_MINI_TOOL` on the RTX 5090; board.json
`foreign_harness`, `evals/v5_board.py --add ... --foreign-harness TEXT`), then
`Q4-XH-MINI-TEXT` (`XH_MINI_TEXT`, the same day), `Q4-XH-OPENCODE`
(`XH_OPENCODE_Q4`, 2026-12-20 UTC) and `Q4-XH-OMP` (`XH_OMP_Q4`, the same
day, air-gapped); on the Spark pair, from the Mac under the seal,
`DS1214D-XH-OMP-V152` (`XH_OMP_DS1214D`, 2026-12-21) and its 32K-cap
sibling `DS1214D-XH-OMP-C32-V152` (`XH_OMP_DS1214D_C32`, 2026-12-21/22).

**Rows are listed, never ranked.** Every results header carries
`harness.reference_row: true` and `never_ranked: true`, `--model-name` must
contain `xh` or `REF`, and `--out` should sit outside `evals/results`.

Nothing here is era code. It imports `run_eval`, `suite_manifest` and
`agents/tools.py` read-only.

## Pieces

| File | Role |
|---|---|
| `relay.py` | Loopback OpenAI-compatible relay: forces the arm's `max_tokens` cap (other cap spellings such as `n_predict` dropped), `enable_thinking` (a harness's own thinking knobs dropped, also with the switch unset), seed and model; counts replies as turns and refuses turn `max_iter+1` (HTTP 400); refuses past the wall; a body it cannot apply is a 400 before any turn is reserved; settles each reservation exactly once and books a reply the engine produced even when the harness hung up (`harness_disconnected`); holds the real key; logs every turn (`relay.jsonl`, `stats.json`, `relay.log` in the runner's stdout protocol) |
| `drive.py` | Per unit: cleanup, setup, relay, the harness under the seal with an allowlisted env and private HOME (and a private `CARGO_HOME`), wall kill, leftover sweep, validation, results JSON + `ledger.jsonl`. The seal is checked once before any unit; a unit that fails before its harness runs stops its relay and canary and cleans its fixture. The header carries the grader's era (`harness.era`). `--no-seal` is for tests only (it needs `OPENBEAST_XH_TEST` on every platform) and marks the file `unsealed`, which the board never lists |
| `seal.py` | macOS: the runner's sandbox-exec profile (`tools._eval_read_deny_prefix`) around the whole harness, plus install-dir write denies; network loopback only. Linux: `linux_prefix()` |
| `linux_seal.py` | The Linux seal: a Landlock allow-list around the harness that leaves the run tree out; oom_score_adj 1000; fails closed |
| `canary.py` | Loopback proxy recorder: the harness's proxy vars point at it, so an outbound attempt is recorded (`xharness.canary_hits`) and refused |
| `adapters/` | One launch spec per harness (`mini_tool`, `mini_text`, `opencode`, `omp`, `omp198`). A binary is checked against this platform's pin only (`darwin-arm64`, `linux-x64`); the mini venv must hold exactly the lock, and its identity records `litellm` and `deps_sha256` |
| `pins.json`, `mini-requirements.lock` | Pinned versions: sha256 of every binary (per platform) and of every Python distribution in the lock (`--hash`, installed with `--require-hashes`) |
| `arms.json` | The planned reference arms (`--arm XH_...`) |
| `bestofk.py` | Best-of-k around the unchanged runner: k attempts per unit, one selected by the attempts' own checks (never the grader), the selection written to a sealed ledger before the winner is graded. `arm --arm <id> --base-url <url> [--dry-run]` (an arm of `bestofk-arms.json`), `run --k 3 -- <run_eval argv>`, `oracle --ledger <dir>` (pass@k, every attempt graded; a ceiling, never the score), `report --ledger <dir>`. Its rows are compute-scaled (`budget_of`), never ranked as a peer of a single-attempt row (docs/reports/BESTOFK_SPIKE-2026-12-16.md) |
| `bestofk_replay.py` | Best-of-k bounds from committed board rows that are repeat draws of one setup: oracle pass@k and grader-free selector estimates; `--group A,B,C --json` |
| `_sealed_check.py` | Replays one of an attempt's own checks through `agents/tools.bash` under `OPENBEAST_EVAL=1` (the agent's own confinement); used by `bestofk.py` |
| `bestofk-arms.json` | The best-of-k arms (`bestofk.py arm --arm <id>`), each naming its base campaign arm |

## Install

By hand, into a harness root outside the repo (no install script yet):

```
<root>/mini-swe-agent-2.4.6/venv/    uv venv -p 3.12 venv && uv pip install -p venv --require-hashes -r evals/xharness/mini-requirements.lock
<root>/opencode-2.3.2/bin/opencode   the deployed binary; its sha256 must match pins.json
<root>/omp-19.7.1/bin/omp            the signed release binary; its sha256 must match pins.json
<root>/omp-19.8.14/bin/omp           adapter omp198 (XH_OMP198_* arms): the same, pins.json "omp198"
```

Offline: add `--find-links <wheel dir> --offline` to the uv install; the
hashes check the local wheels too. The adapter refuses a venv whose
distributions differ from the lock (pip, setuptools and wheel aside).

omp on macOS: `gh release download v19.7.1 -R can1357/oh-my-pi -p
omp-darwin-arm64 -p SHA256SUMS.txt` into an empty directory, check the binary
against `SHA256SUMS.txt` and `pins.json`, then copy it to
`<root>/omp-19.7.1/bin/omp` (mode 555). omp 19.8.14 (adapter `omp198`): the
same with `v19.8.14`, into `<root>/omp-19.8.14/bin/omp`; `SHA256SUMS.txt.p7s`
also verifies (`openssl cms -verify -binary -inform DER -CAfile <SSL.com RSA
root> -purpose any -content SHA256SUMS.txt -in SHA256SUMS.txt.p7s`; signer
Stencil Labs, Inc.).

On a Linux rig the arms run inside the eval-host image
(`scripts/eval-host-container.sh`), so the mini venv must be built there,
from the image's own cpython (a venv records its base's path):
`docker run --rm --network host -v <root>:<root> -w <root> <image> bash -c
'$(readlink -f /opt/openbeast-eval/venv/bin/python) -m venv
mini-swe-agent-2.4.6/venv && mini-swe-agent-2.4.6/venv/bin/python -m pip
install --require-hashes -r <lock>'`. The Linux binaries are `opencode-linux-x64.tar.gz` of the
v2.3.2 release (check the tarball against the release digest, then the binary
against `pins.json`) and `omp-linux-x64` from the 19.7.1 build, whose sha256
the signed manifest lists. Mount `<root>` read-only into the run's container:
Landlock cannot deny a sub-path of a writable grant, so the read-only
mount is what denies the harness writes to its own install. The pinned rg
for OpenCode goes in `<root>/ripgrep-15.1.0/rg` (pins.json `ripgrep`).

The container for an arm: `scripts/eval-host-container.sh xh --harness-root
<root> --out <dir> [--network none] [--mount S:D[:ro]] -- python3 -u
evals/xharness/drive.py ...` (the tree read-only, the root read-only, the out
dir writable, nothing else of the host; memory and pids capped;
`xh-args` prints the docker argv). A read-write `--mount` (and `--out`) is
refused when its source, symlinks resolved, is the checkout, inside it, a
dir above it such as `$HOME`, or the git common dir: it would hand the
harness a writable view of the tree. Add `:ro` to mount such a path
read-only.

Relay policy additions (2026-12-26): `n_predict`, `max_new_tokens` and
`max_output_tokens` are dropped (`policy.dropped_caps`), and
`chat_template_kwargs` loses `thinking_budget`/`reasoning_budget`, and
`enable_thinking` when the arm's switch is unset (`policy.dropped_ctk`).
The pinned harnesses send none of these, so no committed row's requests
change. The omp and OpenCode argv keep the task text as a bare last
argument with no `--` before it (whether each pinned CLI takes `--` as the
end of options could not be confirmed offline, and an argv change would
change every row's launch); `drive.py` refuses a unit whose task text
starts with `-` for those two adapters instead (no v5 task does).

## Run offline (scripted engine)

```
uv run --no-project --with pytest python3 -m pytest tests/test_xharness.py -q
OPENBEAST_XH_ROOT=<root> uv run --no-project --with pytest python3 -m pytest tests/test_xharness.py -q
```

The second form also drives each installed harness end to end on
`01_create_file`, with fixtures relocated (`--relocate-root`) so nothing
touches a live run's `/tmp/eval_*`.

## Run for real (later, after the live queues)

```
python3 evals/xharness/drive.py --arm XH_MINI_TOOL --base-url http://<engine>/v1 \
  --harness-root <root> --model-name "Qwen4 Mix-33G xh-mini-tool" --out <dir outside evals/results>
```

## Known gaps

- **omp phones home at startup.** omp 19.7.1 makes 8 outbound attempts with
  every switch off (the npm registry, the `catalog.stencil.so` model catalog,
  six providers' discovery hosts). The seal and the canary refuse all of them
  and the run continues; each is recorded per unit. Use omp only as an
  air-gapped reference row. In `XH_OMP_Q4` (container `--network none`, one
  unix socket to the model) it made exactly those 8 in every unit, 568 in
  all, each before its first model request.
- **omp gives up at the 4th empty capped reply of a prompt, in a row or
  not.** A reply that runs to the cap with no text or tool call (all
  thinking) is discarded unseen, a "reason only about the next step" note
  is added and the request retried; the fourth ends the run ("Length-stop
  recovery gave up after 3 consecutive `length` responses").
  `INCOMPLETE_RECOVERY_MAX_RETRIES = 3` is a constant in omp 19.7.1
  (`packages/coding-agent/src/session/session-maintenance.ts`); no setting,
  flag or env var changes it, and `compaction.enabled: false` removes the
  retries altogether. Despite the message, the count is not of replies in a
  row: it is cleared in `checkCompaction()` only when that sees a delivered
  reply, and `checkCompaction()` runs at `agent_end` on the loop's last
  message (`agent-session.ts`), so the tool-call turns between two capped
  replies never clear it; only a capped reply that still carries a tool
  call (it ends the loop on a delivered message) does. An omp bug (its own
  comment says a delivered turn clears the counter); measured in
  `XH_OMP_DS1214D`: 14 of 14 units with four empty capped replies ended,
  4 of them with delivered turns in between (one, 195_riscv_insn_budget,
  never had more than two in a row), and none with three or fewer.
  23 of 24 fails in `XH_OMP_Q4` and 12 of 12 in `XH_OMP_DS1214D` stopped
  there. The one lever is the per-turn cap (the adapter's `models.yml`
  `maxTokens` follows `--cap`), hence the `_C32` arm beside
  `XH_OMP_DS1214D`; no patch to omp (an upstream report is owed,
  docs/TODO.md). Measured in `XH_OMP_DS1214D_C32` (61/71 against 59): the
  give-ups fell from 14 units to 2 (one of them, 168_linearizability_kv_b,
  again on non-consecutive capped replies), and 3 of the 8K arm's 7
  give-up losses came back; but a 32K capped reply takes about 15 minutes
  on the Spark pair (median 897 s), so 9 units ran out the 3,600 s wall
  instead (1 passed). The cap trades the give-up for the wall.
- **omp 19.8.14 (adapter `omp198`, since 2026-12-24) has the counter
  fixed.** Upstream PR #23962 (merge commit f7438897, in v19.8.12 and
  later; our report can1357/oh-my-pi#23861) moves the reset to
  `noteAssistantTurn()`, called on every assistant `message_end`
  (`agent-session.ts`), so any delivered turn, tool-call turns mid-run
  included, clears the count; the cap is still
  `INCOMPLETE_RECOVERY_MAX_RETRIES = 3` (in the binary: `var bxn = 3`) and
  still needs four empty capped replies in a row. One change the other
  way: a `length` reply whose tool call was cut (the call never runs) no
  longer clears it (19.7.1 cleared it at `agent_end`). Pinned by
  `tests/test_xharness.py::test_omp_length_stop_counter` (with
  `OPENBEAST_XH_ROOT`: two capped replies, a tool turn, two more: 19.7.1
  gives up, 19.8.14 does not; four in a row: both give up). Its startup makes 7
  outbound attempts, not 8 (the npm registry lookup is gone; the
  `catalog.stencil.so` catalog and the six providers remain), measured
  with the canary on the scripted e2e unit. The flags, settings and
  `models.yml` are unchanged from 19.7.1; every flag the adapter passes is
  in 19.8.14's `--help`, and every settings key it writes is in the binary.
  **Measured in `XH_OMP198_DS1214D`** (DS1214D-XH-OMP198-V161, 59/71, the
  same count as 19.7.1's 8K row): 12 units ended on the give-up (19.7.1:
  14), and every one of the 12 came after four empty capped replies in a
  row. None came on replies that were not in a row (19.7.1: 4 of 14). The
  fix removed the false give-ups. It did not remove the give-up: at 8K,
  the retry limit of 3 is still what ends the long first thinks of the
  168_linearizability_kv units. One more ending appeared: a fourth capped
  reply that carried text (a tool call cut by the cap, which the server
  returned as text) does not fire the recovery, and a reply with no call
  ends omp's loop (173_taskgroup_cancel, exit 0).
  A 19.8.14 unit also made one request outside its startup: 4 CONNECTs to
  github.com:443, 0.5, 1 and 2 s apart, while omp served a `read`
  (122_gemm_blocked_e). It is omp's own retrying request, and the canary
  refused it.
- The canary cannot see a client that ignores proxy variables (the seal still
  blocks it) or DNS lookups. Since 2026-12-21 the seal denies name
  resolution itself (`seal.py` `DNS_DENY`: the `/var/run/mDNSResponder`
  socket and the resolver's mach services), so a sealed harness resolves no
  name but `localhost`; it reaches the relay and canary by literal
  127.0.0.1, and omp's startup lookups still go to the canary as CONNECTs
  (8 per unit, refused). Rows made before that (none on macOS) had the gap.
  The runner's own seal (`agents/tools.py`, an era file) still has it: a
  next-era item in docs/TODO.md.
- **Linux seal (since 2026-12-21):** on Linux the harness runs under
  `linux_seal.py`, a Landlock allow-list: the system, `/opt`, `/proc` and
  `/sys` readable, `/tmp`, `/var/tmp`, `/dev` and the unit's state dir
  writable, the harness install read-only, and the run tree not at all, so
  `find /` lists no sealed name and `cat` reads none. Before it there was no
  seal on Linux: in `XH_MINI_TOOL` one unit read `evals/refs/` from the run
  tree mounted in the container, and in `XH_MINI_TEXT` two units read
  `evals/tasks/` and `evals/refs/` and ran the unit's validator (all
  withheld); `XH_OPENCODE_Q4` and `XH_OMP_Q4` read no sealed path. Residual:
  Landlock does not cover stat(2), so a path already known can be probed for
  existence; and the network is the container's rule, not the seal's
  (`--network none` for omp, the eval network lock for the others).
  `/proc` is readable: Landlock hides only the ptrace-gated files of the
  driver's `/proc/<pid>` (environ, mem, fd, maps), so its `cmdline`,
  `stat` and `status` (the unit id, task paths and flags; never the key)
  are visible to the harness; hiding them needs a PID namespace for the
  harness (docs/TODO.md). Below Landlock ABI 6 signals and abstract unix
  sockets are not scoped, so the harness (same uid) could signal the
  driver: the header records `harness.seal_signals_scoped` and
  `v5_board.py` prints a WARN for such a row (not refused: an older host
  kernel would otherwise block every XH arm). The toolchain homes are not
  writable: `RUSTUP_HOME` is granted read-only, `CARGO_HOME` is a per-unit
  dir under the state dir (its config copied, never credentials), and
  `seal.linux_grants` refuses a write grant inside the eval toolchain
  prefix (since 2026-12-26).
- **Memory (since 2026-12-21):** `scripts/eval-host-container.sh xh` caps the
  container at 48 GiB, swap included, and 8192 pids; the seal makes the
  harness tree the OOM killer's first choice. Before it there was no cap:
  mini-swe-agent keeps a command's whole output in memory, and one endless
  probe reached 122 GB before the kernel's OOM killer ended the harness
  (`XH_MINI_TOOL`, 36_black_scholes_f); OpenCode moves a command past its
  timeout to the background and leaves it running, and two such test runs
  reached 65 and 120 GB (`XH_OPENCODE_Q4`).
- **ripgrep (since 2026-12-21):** the eval image has none, and OpenCode's
  grep tool needs it (it asked github.com for one: 3 canary hits in
  `XH_OPENCODE_Q4`). The adapter now places the pinned rg (pins.json) in
  OpenCode's own bin dir when the harness root holds it. Not on PATH, and
  not for the other harnesses.
- `integrity_scan.py --xh-run DIR` reads the relay logs (since 2026-12-26:
  tool calls joined to their results by `tool_call_id`; in text mode the
  command is the reply's fenced block and its output the next request's user
  message). The launcher on the rig still runs its own grep until it is
  switched to it (docs/TODO.md).
