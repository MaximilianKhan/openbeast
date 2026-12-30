# beast-operator v2

[All guides](README.md) · [Install](#install-on-a-trusted-controller-mac) · [Daily use](#daily-use-with-codex) · [Execution hosts](#execution-hosts) · [Stop and privacy](#stop-and-privacy)

**Experimental, disabled by default.** A single broker schedules turns for Codex,
Claude Code and the CLI. The controller owns the design, approval and integration.
Use the [assignment desk](artifacts/beast-operator.html) offline. The public
simulator never contacts your machines.

**When to delegate.** Use workers for independent assignments with clear
acceptance tests. Keep short, dependent changes with the controller when
elapsed time matters. In [four paired trials](reports/OPERATOR-2026-12-30.md),
the solo controller finished first each time. Delegation reduced controller
output on the two Python batches. Measure both effects on your own workload.

## Example

While the controller defines a storage migration, a worker traces missing mounts.
It asks whether an absent disk can be initialized. Answer once, then have it
request separate tests for a missing volume and a wrong volume. It yields its
stream while waiting. Children receive explicit briefs and can only use the
same pool and equal or lower access. The parent reads their evidence and
proposes a combined result. You verify the cases before accepting anything.

With four reported streams, one busy and one reserved, two turns may start.
When the parent yields, another controller may get the next turn. One free
stream runs helpers serially. Zero leaves them queued until capacity returns
or the deadline passes. Discovery is advisory. Counting live leases as well
as observed occupancy can temporarily underuse capacity. Keep evaluations
and all aliases of the same backend out of the pool. A local evaluation lock
cannot see remote campaigns. Respect shared KV and per-device limits.

## Install on a trusted controller Mac

Use a separate checkout and OpenBeast client environment with the pinned
dependencies. The broker runs in the foreground. Keep the controller awake.
The following is a separate deployment from the [v1 client](BEAST_OPERATOR.md).

1. Create a mode 0700 directory at `~/.config/openbeast/v2`. Use mode 0600
   regular files. Follow the v1 schema for `operator.json` and `rigs.json`,
   with a dedicated enrolled inference key in this directory and its absolute
   path as `key_file`. Use the exact model ID. Set `timeout` up to 600 seconds.
   Begin with `host.json` containing `{}`. Remove the old v1 operator policy
   from service and restart old MCP processes before relying on v2 controls.
   Keep personal enrollment separate.
2. Compile the owner prompt and start one broker. The installed marker routes
   the updated wrapper to v2 even when the environment changes.

```sh
swiftc agents/operator-owner.swift -o agents/operator-owner
touch ~/.config/openbeast/v2/installed
export BEAST_OPERATOR=true BEAST_OPERATOR_V2=true
scripts/beast-operator.sh broker
```

3. In another shell use the same flags. Approve selection and activation
   locally. Replace `cluster` with your configured alias. Register one stdio
   server per controller using an absolute path and both flags. Reopen sessions.

```sh
op="$PWD/scripts/beast-operator.sh"
"$op" status --local
"$op" on --pool cluster
"$op" on
"$op" capacity
codex mcp add beast-operator --env BEAST_OPERATOR=true --env BEAST_OPERATOR_V2=true -- "$op" mcp --client codex
claude mcp add --scope user -e BEAST_OPERATOR=true -e BEAST_OPERATOR_V2=true beast-operator -- "$op" mcp --client claude
python3 scripts/operator-guidance.py
python3 scripts/operator-guidance.py apply
```

The last two commands preview and install a managed instruction block with
private backups. Use `remove` to undo it. Never add personal details to the
repository. The environment flag makes the client available. It cannot
reopen a disabled broker.

## Daily use with Codex

Once the owner has [installed the broker](#install-on-a-trusted-controller-mac),
registered the MCP server and installed the guidance, run these in a terminal
on the controller Mac.

```sh
bop on
codex
```

Approve the prompts on the Mac. With one configured pool, `bop on` selects it
and enables delegation globally. A selected pool can still be inactive while
global delegation is off. The shortcut skips completed steps and refuses to
override holds, draining or ambiguous pool choices. For multiple pools use
the explicit commands above.

A new Codex session discovers the registered tools. Existing sessions may
need reopening after registration. Toggling the broker later requires no
MCP reinstall. The controller decides which tasks benefit from delegation.
Opening Codex alone sends no worker assignment. Try this in a trusted project.

> Check operator_local and, if enabled, operator_capacity. If a stream is
> available, send one level-zero worker this text-only task. Suggest two
> boundary tests for a cache capped at 50 GB with 20 GB of disk space held
> free. Include the expected result of each test. Check the answer yourself.
> Do not send files or change anything.

Run `bop` for global and pool state without contacting
a rig. Run `bop off` to cancel operator work and clear pool selections for
**all controllers sharing this broker**. Check the printed state. Independent
model sessions can continue. A missing broker means the state is unknown.

### Measure delegation

Run `bop status` in a terminal to watch the local broker. It refreshes every
second. While open it asks the broker for capacity about every three seconds
when enabled pools lack recent samples. The broker checks admission policy
before contacting a server. No model turn is submitted. Keys **1–4** show live work, history, matched comparisons and all workers.
Press **s** to cycle through state, elapsed time and generated tokens in
the worker table. Use **j/k**, arrows or Page Up/Down to scroll, **g/G**
for the top or bottom, **p** to pause the display, **r** to refresh and **q** to exit.
`bop status --once` prints a report. Use `--json` for scripts. Piped bare
status stays brief. Set `NO_COLOR=1` for monochrome.

Read the two bars independently.

- **Operator** shows running model turns against the worker limit. A lease
  can precede a server request.
- **All clients** shows server slots occupied by any client, including OMP,
  and physical slots free at the last sample. A terminal between requests
  may use no slots. An example with OMP alone is 0 of 8 operator workers
  and 1 of 16 server slots busy, leaving 15 free.
- **Op capacity** estimates additional operator turns after reservations,
  limits, queue pressure and active work. Do not add it to free server slots.

Counts older than 15 seconds show as stale. No server reading means unknown
usage. Off and private pools stay unpolled. Reports and JSON also request
fresh capacity when needed. Use `bop` or `beast-operator status --local`
for a strictly local check.

The latest completed batch stays visible between requests. The console summarizes the last 50 retained batches. History includes
tests and unscored work. At most 200 records are retained, preserving up
to 100 production samples when benchmark traffic dominates. A reported
admission limit is the server default. A device may have a lower cap.

For local timed experiments the optional private directory
`$XDG_CONFIG_HOME/openbeast/v2/trial` (default `~/.config/openbeast/v2/trial`)
may link to the controller's trial folder. The dashboard reads the schedule
and scored results from `schedule.json` and `progress.json`, the last sent
batch reference from `run.log` and the watchdog check from `health.json`.
The next window is scheduled work and may be skipped if another client
is busy. The trial panel disappears an hour after its scheduled finish.
Missing trial data never prevents inspection of broker activity.

Worker tok/s divides reported generation by summed worker seconds
including request latency. Batch wall time can be shorter when turns overlap.
Initial wait ends when the first model turn is scheduled. Returned tasks
await controller review. Final turn counts may include reasoning. A dash
marks missing measurements. The private beast-watch operator page shows
the same timing and outcome data.

The v2 broker accepts up to eight parallel workers. Both the per-pool
`limit` and global `parallel` must allow eight. Available streams, queue,
rate, context and reserve checks still apply. Eight workers with a reserved
stream need more than eight server slots. Use the 16-slot Swarm profile for
this trial. An operator policy change turns delegation off until the owner
runs `bop on` again. The default server profile remains Interactive.

For a policy with `max_tokens` above 2,048, the broker estimates effort from
the task and context size. Set the optional `effort` field to override
`auto`. Policy and remaining batch limits always take precedence.

| Effort | Initial tokens | One length retry |
| --- | ---: | ---: |
| simple | 1,024 | 2,048 |
| routine | 2,048 | 4,096 |
| review | 4,096 | 8,192 |
| deep | 8,192 | 16,384 |

At the original 2,048 ceiling, automatic short initial text turns retain
the 1,536 limit. A retry replaces the partial response. The largest policy
allows at most 196,608 generated tokens and 32 turns per batch. A batch
timeout of 1,200 seconds accommodates slow decoding. Individual requests
remain bounded by the batch deadline. Unexpected tool calls and uncertain
transport errors never trigger a retry.

For temporary instrumentation, set `BEAST_OPERATOR_DIAGNOSTICS_UNTIL`
to a fixed Unix expiry timestamp in the broker environment before launch,
at most 72 hours ahead. `bop diagnostics` reads up to 4,096 recent model turns
from local memory. A restart clears samples. The broker drops them on expiry.
The samples include timing, tier, cap, retry, stop category and usage.
Reasoning counts are null when absent. The diagnostic buffer excludes prompts,
responses, reasoning text and credentials. Normal encrypted job retention
is separate. Treat any manually exported files as private.

For an enabled controller, estimate whether three independent tasks merit
delegation. This example assumes 120 seconds solo and 15 seconds of briefing
and integration. It probes eligible capacity without submitting work.

```sh
BEAST_OPERATOR=true bop plan --tasks 3 --solo-seconds 120 --overhead-seconds 15
```

MCP clients can pass the same three inputs to `operator_capacity` using
underscores. The planner adds median batch durations for each wave size, including
a partially filled final wave, then adds controller overhead. Estimates
require three successful samples per size and include retries. It recommends local work when capacity
is unavailable or fewer than 80% of at least three comparable batches
returned fully without a negative verdict. Fewer than three successes leave
the estimate open. Results are advisory. Work complexity and pool mix vary.

For a controlled comparison, give two fresh sessions the same read-only
snapshot, prompt, time budget and acceptance checks. Keep the same frontier
model and settings. Allow delegation in only one session. Alternate order
across repetitions. Count elapsed time through verified delivery and all
frontier input and output tokens, including briefing, review and rework.
Record the assisted result against the solo result with measured values.

```sh
bop compare --solo-seconds "$SOLO_S" --assisted-seconds "$ASSISTED_S" \
  --solo-tokens "$SOLO_TOKENS" --assisted-tokens "$ASSISTED_TOKENS" \
  --quality equal
```

Use `better`, `equal` or `worse`. The broker keeps the last 50 pairs without
task text. Totals exclude regressions and retain negative savings. Worker
generation alone cannot tell us how many frontier tokens we saved.

### What this teaches us about scaling OpenBeast

Treat the operator as a test bed for the whole open-source stack. The first
cleanup trial showed how one incomplete response could delay unrelated
clients through shared backoff. It also showed why parallel worker time
alone cannot establish a speedup. The earlier logs grouped several causes
of incomplete replies together, so their exact cause remains unknown.

Before moving planning, execution and review entirely onto local models,
repeat these comparisons with a local controller. Test mixed interactive
and batch workloads, preserve stream reservations and isolate task failures.
Track verified completions per hour, queue delays, review effort and regressions
as clients join. Use those measurements to choose defaults for each deployment.

### Install the bop shortcut

Keep the trusted checkout in a stable location. From its root, link the
executable once. This works across shells with `~/.local/bin` on PATH and
leaves existing shortcuts alone. Check for a name conflict first.

```sh
command -v bop
mkdir -p "$HOME/.local/bin"
ln -s "$PWD/scripts/bop.py" "$HOME/.local/bin/bop"
"$HOME/.local/bin/bop" status
```

If `bop` is already taken, choose a different name before linking.
For an alias instead of a link, put **one** of the following in your
usual shell startup file. Substitute the absolute path to your checkout.

- Zsh login shells on macOS use `~/.zprofile`. Use `~/.zshrc` for interactive
  shells that also include non-login sessions.
- Bash uses `~/.bashrc` for interactive non-login sessions. Check that your
  login profile sources it if needed.

```sh
alias bop='/absolute/path/to/openbeast/scripts/bop.py'
```

For Fish use `~/.config/fish/config.fish`.

```fish
function bop
    /absolute/path/to/openbeast/scripts/bop.py $argv
end
```

Open a new terminal and run `bop status`. Never put `bop on` itself in a
startup file. The shortcut only controls an existing v2 installation with
the installed marker, working client Python and owner approval helper.
Shell setup does not install a broker on Linux or a remote worker.

## Run and supervise

```sh
printf '%s\n' '[{"id":"mount","interactive":true,"question":"What if list() returns null for missing and [] for empty?","check":"Give one test for each case."}]' | "$op" submit
"$op" events "$batch" --after 0 --wait 20
printf '%s' 'Fail closed on a missing disk.' | "$op" reply "$batch" --question-id 3
printf '%s' 'Also cover duplicate names.' | "$op" steer "$batch" --id mount --revision 1
"$op" status "$batch"
"$op" patch "$batch" --id mount
"$op" cancel "$batch"
```

Set `batch` to the private receipt. Use actual question sequence and task
revision from the inbox. Patch retrieval requires a level 3 proposal.
Use a fresh random 32-digit hexadecimal request ID for safe submit retries.
MCP provides operator_local, operator_capacity, operator_submit, operator_events,
operator_status, operator_reply, operator_steer, operator_patch, operator_cancel
and operator_outcome. After independent review record an outcome with
`"$op" outcome "$batch" --decision accepted --seconds 45`. Use your own
review duration. A rejection is final. A regression can supersede acceptance.
Turn time is summed across parallel calls and can exceed elapsed time.
Subscribe by long polling up to 30 seconds. Check the gap flag and resync
from status. Heartbeats run every 30 seconds, summaries every five minutes.
A worker can ask a blocking question or send a progress note. The batch
deadline wins over the question timeout. Steering discards an obsolete answer.
There are no background calls to a paid controller.

An interactive batch has up to eight tasks including descendants, at most two helpers per parent,
one level of nesting, eight model turns per task, 32 total and five builds.
Set interactive to true for helpers and updates. Include a small skill excerpt,
example and explicit check. Plain text mode handles independent questions.
A review result is a proposal. Treat all files, diffs and messages as untrusted.
The broker encrypts its checkpoint with a local key. Anyone controlling that
account can read it. Completed batches expire after 24 hours. Aggregate
history retains 200 entries. Crashes park pending work. Never replay blindly.

## Execution hosts

Level 0 receives text. Level 1 can list, search and read selected committed blobs.
Level 2 permits precise edits in private memory and fixed guest builds.
Level 3 also authorizes export of a proposed diff. The broker constructs it
from the approved base and private edits. The controller applies it separately. Set review to true for an independent
read-only review worker. Review its response alongside the original proposal.

Example private host configuration, with placeholders to replace locally.

```json
{
  "projects": {
    "sample": {
      "repo": "/absolute/path/to/trusted/clone",
      "revision": "<40-character commit>",
      "files": ["Math.swift"],
      "level": 2,
      "recipe": "swift-simulator"
    }
  },
  "builds": true,
  "executor": "executor-alias",
  "watch": {"login": "owner@example.org", "origin": "https://<addr>:8450"}
}
```

Omit executor for a controller-local guest. A remote executor needs pinned
SSH host keys, noninteractive authentication and the trusted supervisor
`agents/op_guest.py` at `~/.local/share/beast-operator/op_guest.py`.
Use an isolated account and restrict the key to this command. Provision
a verified Tart app there as `tart.app` with a local template named
`operator-xcode` under `TART_HOME=$HOME/.local/share/beast-operator/tart`.
Use a clean Apple silicon macOS image with Xcode, Python 3 and the Tart guest
agent. No credentials or shared directories. Leave 110 GiB free after setup.
A failed preflight disables that build. Never substitute a host shell.
A disposable 2 CPU, 6 GiB VM has no uplink and expires on loss of renewals.
The Python recipe runs unittest discovery. The Swift recipe compiles an
unsigned simulator module. Neither signs an app or deploys it. Only approved
paths enter the guest, up to 100 files and 256 KB. Inspect files for secrets.
Verify cleanup after interruption before enabling another build.

## Stop and privacy

- `off` cancels outstanding operator work and clears selections. Add
  `--pool cluster` to isolate one pool. `drain` lets existing inference
  turns finish and parks remaining work. Use `status --local` to check.
- `private --pool cluster` blocks this broker and reports **unconfirmed**
  with exit code 3. `release --pool cluster` requires owner authentication
  and leaves it off. Select and enable explicitly to resume new work.
- The broker cannot establish exclusive access while other tools share your
  account, SSH identity or direct model routes. It cannot prove upstream
  generation stopped. Do not use this control as a network isolation guarantee.
  Independent enforcement remains a [rollout requirement](BEAST_OPERATOR_V2_PLAN.md).
- Only expose watch.sock through an authenticated tailnet reverse proxy
  which replaces Tailscale identity headers. Never proxy broker.sock.
  Configure exact login and HTTPS origin. The phone shows redacted activity,
  controls and aggregate usage. Reopening always requires local approval.
- To roll back, stop all workers, verify local status, disable the service,
  remove MCP entries and remove the managed guidance. Leave old policies
  disabled. Running the client without a broker fails closed.

## Dashboard on a controller with a sandboxed reverse proxy

When the proxy cannot open a Unix socket, use the optional loopback adapter
on a dedicated trusted user machine. In the private watch object set
`loopback_port` to an unused high port and `proxy_path` to a fresh random
48-character lowercase hex string. Point the authenticated HTTPS proxy at
`http://127.0.0.1:<port>/<proxy_path>/`. Include the trailing slash.
The dashboard verifies the forwarded login and exact host. Mutations also
require same-origin and a custom header. No task submission or retrieval is
available here. Local users able to inspect proxy configuration can imitate
these headers, so avoid this adapter on shared hosts. Never expose it over
a public tunnel. Check both the page and /summary through the proxy.

## Pilot evidence

A synthetic live batch on a four-stream Spark pool used three concurrent
turns at peak, with one reserved. Five briefs led to seven results including
two helpers. A worker paused for a color selection and used the answer.
A second asked two helpers for products, received 51 and 84, and returned
135. The batch reached review in 11.8 seconds. This is a single functional
check. It establishes neither a speedup nor a reduction in paid usage.

### Rolling queues and individual review

For 2–16 independent text assignments, set `work_kind` to
`implementation` on each brief. The default is adaptive rolling. Set
`rolling=false` or `--no-rolling` for the legacy fixed queue of up to eight
tasks. Pass `rolling=true` or `--rolling` for other independent text work.
Benchmarks always select their policy explicitly. Ordinary use allows up
to eight concurrent model calls, subject to lower owner and device caps.
The broker rechecks capacity before refilling slots and dispatches the
longest estimates first. Project and interactive work retain the regular
queue and its existing authorization checks.

Use a shared `family` only for comparable work. Options include
`cache`, `admission`, `intervals`, `scheduling`, `dependencies`, `logs`,
`partitioning` and `routing`. A named implementation family begins at
deep effort and can drop to review after two qualifying completions
below 2,900 generated tokens each. The default family uses at least five
samples to learn a same-kind estimate. Estimates use up to 24 verified,
single-turn answers from accepted work on the same pool and model.
Explicit effort takes precedence. Benchmark work, corrections and
regressions contribute no samples. See the [paired audit](reports/OPERATOR-2026-12-30.md).

The optional `python-function` contract requests a
restricted `solve(x)` response. The broker never executes that answer.

Read the result and verify it independently. Call `operator_assess` with
the task ID and current revision. Accept or reject each answer, or give
one specific correction. For example, with the operator enabled and
`batch` set to the private receipt, a controller could run

```bash
printf '%s' 'Handle a duplicate timestamp at the window boundary.' |
  beast-operator assess "$batch" --id window --revision 0 --decision repair
beast-operator status "$batch" --wait 20
# Only after checking the replacement against the acceptance tests
beast-operator assess "$batch" --id window --revision 1 --decision accepted
```

A correction keeps the original deadline, authorization and remaining
budget. Other answers stay intact. Accept a rolling batch with
`operator_outcome` only once every answer has passed review.

To measure the tradeoff, use `scripts/operator_bench.py briefs` with
Python in the operator environment. It prints 16 test-design tasks and
a fingerprint. A separate solo controller can submit JSON containing
that fingerprint and an `answers` map keyed by task ID to `solo` on stdin.
With an enabled pool, run `fixed --width 8 --rig <pool>` and
`rolling --width 8 --rig <pool>` under the same conditions. Add
`--repair` equally to both. Compare verified answers, elapsed time,
generated tokens and first-pass accuracy. See the [fixed-batch baseline](reports/OPERATOR-2026-12-29.md).

### Measuring 8, 12 and 16 workers

On an idle Mac coordinator with a single enabled pool, 16 independent
server streams and an ordinary eight-worker policy with one reserved
stream, use the operator Python environment in the repository root.

```sh
BEAST_OPERATOR=true python3 -I scripts/operator_bench.py sweep --rig <pool> --repair
```

Check the device-specific gate allowance first. The shared discovery
response can advertise 16 while your device only permits eight. The
command does not change that allowance. Local owner authentication is
required because the 16-worker test uses the reserved slot. Permission
expires after 15 minutes, six ordered text-only batches, a policy change
or a broker restart. The order is 8, 12, 16, 16, 12, 8. The runner spaces
starts by at least 62 seconds, emits each result on stderr and stops on
incomplete work or a missed peak. A lease counts dispatched calls. Confirm
actual service from the gate audit before drawing a conclusion. Never
interpret a failed transport as a safe request to replay.

### Paced synthetic benchmarks

For a controlled, automatically graded text experiment, pass `benchmark=true`
to `operator_submit`. The broker accepts one such batch at a time, up to
eight noninteractive level-zero tasks (16 with rolling enabled) and 16 KiB of serialized briefs.
Active benchmark work uses the normal inbox and the same rate, stream,
reservation, authorization, timeout and evaluation checks as other work.

Completed benchmark results remain available for the normal 24 hours,
with a separate limit of 128 benchmark batches per retention window.
They release their regular inbox slot and stay out of the planner's timing
estimates. The 32-slot regular inbox limit is unchanged. Check `inbox_used`
in local status for occupancy instead of counting retained entries in
`jobs`. Earlier untagged trials keep their original classification.

Local CLI controllers can opt in to early disposal by submitting a benchmark
RPC with a unique request ID and `ephemeral=true`. Only after storing the
results and recording a final outcome may the owner call `retire` with
the receipt. This removes the benchmark payload and retains numeric history.
Retired request IDs cannot be reused for 24 hours.
