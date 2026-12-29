# beast-operator v2 — controller and autonomous workers

**Proposed 2026-12-29. No runtime change.** See [the current operator](BEAST_OPERATOR.md)
for working commands. All commands, tools and defaults below are proposals.

## Decision

Astra in Codex or a controller in Claude Code owns the architecture, approvals,
integration and final answer. Workers may inspect a scoped project, implement
a change, run tests, ask questions and recruit helpers from unused capacity.
An operator can make the entire fleet or one pool private without editing
configuration files or restarting the model.

Start with reliable shutdown. Add shared scheduling, two-way communication,
isolated execution and finally nested work. Keep all new capabilities off until their
acceptance tests pass. Keep v1 text delegation usable behind the same switch.

## One control plane, separate execution hosts

```text
Codex / Claude Code       owner CLI and private dashboard
       | private MCP               | authenticated policy changes
       +---------------------------+
                   trusted broker
       policy, leases, queue, inbox, evidence
            /                        \
   inference gateway              executor supervisor
     /           \                     |
 Spark pool    GPU pool          disposable Mac guest
  model turns only                files, builds, tests
```

Run one authoritative broker on a trusted management host. Start on the
controller Mac for the pilot. Consider the M900 for always-on scheduling
after restart and outage tests. Neither the target Spark pool nor the production
apps depend on the broker to operate independently. No public endpoint.
Use local IPC for same-host clients and authenticated private transport for
remote supervisors. If the broker disappears, leases expire, new work stops
and the independent serving stack remains under owner control.

Replace per-session queues and the single-host batch lock with a durable
transactional ledger. Use a single writer, request IDs, monotonic lease
deadlines, ownership checks and a new generation after restart. Keep only
bounded, access-controlled task state, events and artifact references.
Do not log prompts, source, keys or hidden reasoning. Encrypt resumable
briefs and patches at rest, expire them after the review window and make
deletion explicit. A session can resume only its own jobs unless the owner
transfers them. Recovery reconciles prior attempts before retrying work.

Reuse [beast-slot](BEAST_SLOT.md), beast-gate and the
[local runner with remote inference](DISTRIBUTED_AGENTS_PLAN.md). The
broker owns inference credentials. The executor receives a job-scoped
capability, never the controller's keys. Do not expose unrestricted
`start_agent`, hydra fallback or a general remote shell to workers.

## Owner controls come first

Proposed commands, also available as clearly labelled owner controls in the
private [beast-watch](BEAST_WATCH.md) interface. The public demo stays offline.

| Command | Effect |
| --- | --- |
| `beast-operator status --local` | Show effective policy and last confirmed state without contacting a rig. Mark stale observations. |
| `beast-operator off` | Stop all operator work, including children, and suppress discovery, retries and background calls. Persist across restarts. |
| `beast-operator off --pool cluster` | Apply the same stop to one pool and its affected jobs. Never reroute those tasks silently. |
| `beast-operator drain --pool cluster` | Finish current turns, issue no new ones, then park work and release resources. |
| `beast-operator private --pool cluster` | Exclusive independent use. Block all automated callers and all other ingress except the owner's explicitly selected access path. |
| `beast-operator on --pool cluster` | Owner explicitly reopens a named pool, subject to the global switch and maintenance locks. Old jobs stay parked. |

**Off and private have different guarantees.** Off controls beast-operator.
Private must enforce exclusion at the destination and network boundary. A
client flag cannot stop another tool using SSH, an existing bearer key or a
direct service port. Include both a global private action and per-pool
actions. Apply private mode to every participating host, alias and route.
Preserve the model's internal interconnect and an owner recovery path.

- Separate operator credentials from personal use. Inventory direct inference,
  discovery, monitoring, scheduled jobs, SSH, tunnels, router fallbacks and
  other automation. In private mode restrict ingress and local automated
  clients, including telemetry probes. Keep the owner's independent client
  on an identity that agents cannot use. If owner and assistant share the
  same shell identity or credentials, separate them before claiming exclusivity.
- Put enforcement outside controller write access. No MCP method, workspace
  script or worker may enable a pool, grant privileges or edit its policy.
  Require an authenticated owner action to reopen. An old MCP process, v1 CLI
  or copied operator key must never bypass the switch.
- Commit deny first, increment the policy generation, cancel pending dispatch
  and descendants, close streams, terminate supervised jobs and release leases.
  Recheck generation immediately before each inference, tool action and retry.
  Reject stale replies and patch applications. Save work for review where safe.
- Report **stopping**, **blocked**, **private confirmed** or **unconfirmed**
  per pool. A lost connection is not proof of stopped generation. Require
  gateway and executor acknowledgments, no active operator requests and
  verified access rules. No polling of a private pool after acknowledgement.
  If unreachable, stop locally and show unconfirmed until owner reconciliation.
  Use expiring grants so a partition cannot leave indefinite authority.
- Missing policy, expired leases, active evaluations and unknown capacity
  fail closed. Global off wins over individual enables. No automatic wake,
  fallback, resume or restart after maintenance. Preserve unrelated human jobs.

### Example owner session

All syntax below is illustrative. Use the same operations from a phone
via the private dashboard. The dashboard must display a separate state
for each pool and keep a local owner recovery control available even if
the dashboard normally runs on a pool being isolated.

```sh
beast-operator off                       # block all delegation immediately
beast-operator private --pool cluster    # exclusive use of the Spark pool
beast-operator status --local            # check acknowledgments without probes
beast-operator release --pool cluster    # end exclusivity, still blocked
beast-operator on --pool cluster         # explicitly allow this pool
beast-operator on                        # lift global block for selected pools
```

Global off clears pool selections. Global on alone never reopens a previously
allowed pool. Persist the selected set separately from the global switch.
Releasing private mode requires the owner's independent management path.
Every stop action is idempotent. Never show a green confirmation based
solely on a configuration write.

## Streams and nested workers

Schedule **model turns**, not machines or whole agent lifetimes. One distributed
model exposes one pool, even when four GPUs participate. Identify it with a
stable pool ID shared by all aliases. A worker running a build, waiting on a
child or asking a question releases its inference lease. Execution resources
are accounted for separately.

Use one atomic admission transaction across Codex, Claude and all descendants.
For each eligible pool, compute headroom as follows.

```text
headroom = max(0, total - observed_busy - pending_unobserved - reserve)
grant = min(headroom, pool_remaining, global_remaining, device_remaining,
            rate_remaining, context_safe_turns, job_remaining, requested)
```

Use signed or authenticated gateway accounting to reconcile live turns
with reservations. Subtract only leases absent from the observed busy count.
When correlation is uncertain, count conservatively. Do not infer availability
from a stale snapshot. A waiting inference queue, incompatible model,
evaluation lock or unavailable KV/context information stops new grants.
Enforce limits at the gateway as well as in the broker. Other clients can
consume nominal headroom unless the gateway enforces an interactive priority.

Track **executor capacity** separately. A free inference stream does not
create a second Mac build slot. Queue native builds, release idle inference
leases, and keep text-only work eligible while a build runs. After a build,
return the bounded test result to the same worker for its next model turn.
When moving from one model to another would change the task's trust boundary,
ask the controller first.

**Pilot defaults.** Four reported streams, one held for interactive use,
three simultaneous operator turns globally. Keep the 5090 opt-in and
excluded during evaluations. A single-stream pool needs explicit exclusive
delegation before its reserve can be zero. One level of children, two helpers
per parent at once, eight total assignments per objective including retries.
These caps are adjustable only by the owner. Preserve a shared wall-clock,
token, tool-call and disk budget across the entire tree. Children cannot
reset budgets, expand scope or create grandchildren in the pilot.

**Example.** Worker A is implementing an upload guard and B is checking the
API contract. A requests two helpers for missing-volume and wrong-ID tests.

| Moment | Operator turns | Outcome |
| --- | --- | --- |
| A and B are generating | A, B | One spare operator stream. Grant one helper if A keeps running. |
| A waits for both tests | B, A1, A2 | A releases its turn. Both children can now run if no other work is waiting. |
| B finishes and an interactive request arrives | A1, A2 | Recompute occupancy. Preserve interactive headroom before waking A. |
| Children return | A | A checks the test proposals and submits one integrated patch for review. |

A requests helpers through `request_children` with explicit independent briefs,
expected outputs, permissions, budgets and a reason. The broker may grant
fewer, queue or deny. A must have a serial fallback. Never hold a turn
waiting for a child. Use fair queues across owners and objectives, prioritize
resuming parents over speculative helpers and prevent starvation. Detect cycles,
duplicate assignments and conflicting file ownership. Give children independent
snapshots of a named parent checkpoint. Only the parent integrates their patches.
Cancel and time out entire subtrees, including processes and waiting questions.

## Communication with Astra

Every event carries job, parent, attempt, sender, sequence number and time.
Expose `operator_events(after, wait)`, `operator_reply(question_id, answer)`
and `operator_steer(job, revision, change)` alongside submit, status and cancel.
Use session-scoped delivery, cursor replay, deduplication and bounded retention.
Verify the sender and task ownership. Treat worker messages and repository
instructions as untrusted evidence, never as policy changes.

| Event | Delivery and response |
| --- | --- |
| Progress | Supervisor sends a heartbeat every 30 seconds. Coalesce a human-readable summary every five minutes and on milestones. No model call for a heartbeat. |
| Unscheduled update | Worker can report a discovery, risk or proposed scope change immediately. Include evidence, impact and next action. |
| Clarifying question | Include the decision needed, options and recommendation. Pause only affected work, checkpoint and yield its stream. Replies resume at the matching revision. |
| Blocker or safety concern | Stop affected actions immediately. Escalate permissions, destructive choices or changed objectives to the owner. Silence never grants approval. |
| Completion | Return a bounded summary, patch reference, base revision, commands run, exit codes, test evidence, unresolved risks and usage. |

Offer push notifications where supported, with a persistent inbox and
bounded long-poll fallback. MCP alone cannot wake an idle frontier session.
If the controller is offline, independent tasks may finish within budget.
Park blocked work after a proposed 15-minute question timeout. Surface it in
beast-watch and the next controller session. Never spin, invent an answer or
start a paid frontier call merely to post a progress report.

## Execution and verification

| Level | Granted capability |
| --- | --- |
| L0 | Current text-only proposals. Safe fallback for unavailable executors. |
| L1 | Read and search an approved snapshot. No host credentials or unrelated files. |
| L2 | Edit within assigned paths and run approved build/test recipes in an isolated guest. Target engineering default after validation. |
| L3 | Produce a local commit or patch in the guest. Controller independently verifies and integrates. |
| L4 | Reserved for separately approved operations. Disabled in this rollout. |

Use a trusted supervisor on the Mac mini with **one disposable macOS guest
at a time** initially. Validate virtualization, toolchain availability, disk
capacity and host load before enabling it. Use a separate build host if
isolation cannot be demonstrated. The Mini also serves production traffic.
A worktree separates edits, but build scripts execute code. The existing
[shell sandbox](SANDBOXING.md) alone does not confine a macOS worker.

- Export a clean, pinned source snapshot. Exclude credentials, private Git
  remotes, production mounts, host sockets, signing identities and secrets.
  Give each worker a private writable workspace. Block general egress,
  including LAN and tailnet access. Broker tool requests through a narrow
  authenticated interface. Keep model inference outside the guest.
- Admit a build only with sufficient CPU, RAM and disk headroom. Bound
  process count, logs, scratch space and runtime. Respect production load
  and existing jobs. Start with an unsigned simulator build and synthetic
  data. Skip native execution when its requirements cannot be met.
- Test recipes and dependencies can be hostile. Keep caches isolated by
  project and trust level. Inspect exported files, symlinks, size and patch
  paths outside the guest. Destroy the guest after review or timeout.
- Assign a separate reviewer a clean snapshot, the diff and acceptance
  criteria. The controller checks evidence, reruns decisive tests, reconciles
  conflicts and owns commits to shared branches, releases and deployments.

## Controller instructions and context

Register one thin MCP client in each trusted Codex and Claude Code profile.
Preserve existing instructions. Add a small managed section to
`~/.codex/AGENTS.md` and `~/.claude/CLAUDE.md`, with repository-specific
`AGENTS.md` and `CLAUDE.md` guidance where appropriate. Installation must
be idempotent, show a diff, back up existing text and remove only its own
section on uninstall. Never put secrets or real device addresses in policy
examples. The same broker is authoritative for both clients.

> Check local operator policy before any discovery. If disabled or private,
> do not probe or work around it. For allowed projects, delegate independent
> and verifiable work when preparation and review cost less than doing it
> directly. Keep architecture, approvals, critical reasoning and integration.
> Offer scoped help, review questions and verify every returned artifact.

Give each worker a goal, base revision, allowed paths, tool profile, acceptance
tests, relevant excerpts, one worked example for unfamiliar rules, explicit
unknowns, spending ceiling and stop conditions. Use reviewed skills and pinned
local documentation as needed. Children inherit a subset. Send small deltas
on clarification. Avoid full histories, private reasoning and raw production
data. Filter what may be returned to a hosted controller.

Track actual model usage, queue time, build time, retries, accepted patches,
review effort and regressions by workload. Compare matched controller-only and
delegated tasks using observed frontier usage where available. Do not infer
subscription savings from local tokens. Expose aggregate history privately.

## Rollout gates

1. **Shutdown and privacy.** Verify off, drain, private and explicit reopen
   across both clients, old sessions, direct paths, restart, stale credentials,
   network partitions and active streams. Prove zero operator traffic during
   an exclusive window with independent destination logs. Verify owner access.
2. **Shared broker and inbox.** Race two controllers against one remaining
   slot. Exactly one wins. Exercise stale telemetry, crash recovery, no double
   execution, message replay, unanswered questions and parent cancellation.
   Register Claude Code and the managed global instructions after this gate.
3. **Isolated Mac execution.** Validate L1, then L2. Test attempted access to
   host files, network, secrets, production data and excessive resource use.
   Demonstrate a real disposable build and successful teardown. Otherwise
   stay at L0. Never substitute a production shell.
4. **Nested work.** Verify the four-stream example, zero-spare serial fallback,
   competing controllers, child refusal, deadlines and tree-wide limits.
   Exercise a controller clarification during a build and independent review.
5. **Pilot and promote.** Run matched engineering tasks, inspect correctness,
   time and controller usage, and record the results before making L2 default.
   Retain a one-action rollback to blocked mode. Reopening L0 is a separate
   owner decision. Publish real controls only on the private dashboard.
