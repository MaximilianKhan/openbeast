# herdr vs beast-den: adopt, build or hybrid (2026-12-15)

A condensed record of the investigation that led to beast-den
([BEAST_DEN.md](../BEAST_DEN.md)). It joins two documents written during it:
the comparison of the options (written 2026-12-14) and the recommendation
that followed. Research only: nothing was installed or run on any OpenBeast
host for it.

The question was how to "go into a session with the custom harness for the
two Sparks" from the MacBook, the Mac mini and a phone, and whether to do it
by adopting herdr, a terminal-session product, by building our own, or by a
hybrid on herdr's core.

**Citation keys.**

- `repo:` is the OpenBeast checkout at `896f9aa1`, as `path:line`.
- `core@v0.1.23:` is herdr-core at tag v0.1.23 (`d2148434`); `core:` is
  herdr-core master `74d904e4`; `app:` is herdr-app.
- `tmux:` is tmux master `037105e`.
- `r1`–`r5` (research notes: herdr-core, herdr's clients, OpenBeast's
  existing surfaces, the security threat model, alternatives), `p1`–`p3`
  (the three plans: adopt, build, hybrid), `s1`/`s2` (the comparison and the
  revised build plan) and `review-pN-*` (21 adversarial reviews: security,
  offline and privacy, resources, UX, maintenance, fit and simplest path, for
  each plan) are the investigation's working notes. They are not kept in the
  repository; the findings they support are summarised here.

Host names, tailnet names, addresses and keys appear only as placeholders.

---

## 1. The verdict

**Build it in-house, small, on top of what we already own: beast-den.** The
recommended option is B′, the revised in-house plan:

- first, a beast-chat **Continue** follow-up for the T2 harness;
- then **tmux** as the terminal holder, under beast-chat's existing auth,
  ledger and push;
- herdr stays a reference design and a possible future holder backend, not a
  dependency.

The three plans made the same mistake, and every reviewer caught it:

1. **The headline scenario already shipped.** A T2 session on spark-1,
   started, watched, steered, paused and stopped from a phone or the
   MacBook, with ntfy push, is beast-chat (`repo:docs/BEAST_CHAT.md:20-28`;
   `r3` §0, §2). The one missing piece was a **follow-up after the run
   ends**: a send to a finished session returned 409
   (`repo:agents/chat_server.py:3510-3514`).
2. **All three plans split the ledger.** Each ran T2 from a second clone
   under a second account, so the operator's beast-chat could no longer see
   those sessions (`repo:agents/sessions.py:72-73`). They also lost harness
   fidelity on the way: the clone had no `INFERENCE_MODEL`, so the runner
   fell back to `qwen-27b-q5` (`repo:agents/runner.py:53`); the language
   pack was dropped on follow-ups, because an explicit `--context-file` wins
   (`repo:agents/lang/pack_context.py`, "CALLER CONTEXT"); and the
   toolchains (zig) were unreachable.
3. **The genuinely new capability is a live terminal you can attach from any
   device**: OpenCode, shells and CLI agents that survive a disconnect, plus
   a "needs you" signal across hosts. tmux already does the hard part, and it
   is mature, ISC-licensed and small:
   - read-only, size-ignoring viewers: `attach -r` sets
     `CLIENT_READONLY|CLIENT_IGNORESIZE` (`tmux:cmd-attach-session.c:134`);
   - `window-size latest` by default (`tmux:options-table.c:2049-2053`);
   - raw PTY bytes delivered to `pipe-pane` and to control-mode clients
     *before* tmux's own parser runs, so OSC 7501 status stays readable:
     `window_pane_read_callback` calls `bufferevent_write(wp->pipe_event, …)`
     and `control_write_output()` before `input_parse_pane()`
     (`tmux:window.c:1722-1747`);
   - a server-side screen model (`capture-pane -e`);
   - scrollback held in memory only, never written to disk.

What herdr adds on top of tmux is a native phone app, a desktop app,
agent-to-agent `hc send`, and an SSH relay. The phone app is closed source
(`r2` §0.4). The desktop app runs `curl releases.herdr.dev/core/install.sh |
sh` when it finds no core (`app:src/core_bin.rs:236-252`). The agent
messaging and the relay are exactly what the security review flagged as the
largest new risk (`r4` §0.3, A5).

## 2. The options

| | **A: adopt herdr** (`p1`) | **B: build** (`p2` as written) | **C: hybrid** (`p3`, on herdr-core) | **B′: build, revised** (recommended) |
|---|---|---|---|---|
| Session engine | herdr-core v0.1.23 on each host, the desktop app on a Mac hub, the closed phone app | our own Python PTY holder plus a policy server | herdr-core v0.1.23 under a Python bridge mounted in beast-chat | **tmux** (ISC, pinned in the ark), driven by a small Python module mounted in beast-chat |
| T2 path | a PTY wrapper around `agent.sh --steer` in a second clone | a REPL using `--resume` | a PTY shim in a second clone | **beast-chat Continue**, under the operator account, on the live ledger |
| Phone | herdr's app (closed), an SSH key per phone | an xterm.js page | an xterm.js pane in the beast-chat PWA | the same pane (M2); Continue in the existing PWA (M0) |
| Network surface | SSH only | a new tailnet port | none new (beast-chat `:8445`) | none new (beast-chat `:8445`) |
| Plan's own effort | 14 agent-days | 16 | 17 | about 2 to first value, about 39 for everything |
| Reviewers' re-estimate | 25–30 (`review-p1-maintenance`) | 35–45 (`review-p2-maintenance`) | 35–42 (`review-p3-maintenance`) | as above, with 30 % for review rounds |

## 3. Criterion by criterion

### 3.1 Security (weight 20)

The ground truth (`r4` §0):

- a session on a Spark is a shell, and the Spark's operator account is in
  `sudo` and `docker`, so that shell is root;
- herdr-core has no authorization of its own: "Anyone who can connect to its
  API can run commands, read and change files" (`core:docs/security.md:3-4`);
- a "separate unprivileged account" is **not a boundary** on these hosts
  without much more work: loopback `:3001` runs bash as the operator and is
  keyless unless `MCPO_ADMIN_KEY` is set
  (`repo:agents/openapi_tools.py:44-46,429-430`); the TCPStore and NCCL
  ports answer on loopback (`repo:scripts/backends/spark-guard.sh:17-30`);
  the login header can be forged when `CHAT_LOGIN_FROM=loopback`
  (`repo:docs/BEAST_CHAT.md:337-360`); and the account owns its own
  `authorized_keys`, binaries and audit (`review-p1-security` B1–B2,
  `review-p3-security` B1–B4).

| | Weak points | Strengths | Score |
|---|---|---|---|
| A | No read tier and no per-device write tier; every device a full shell. `hc exec/file/send` lets a model move across hosts. The `<hc from>` tag is unescaped (`core:notes.rs:206-212`). The core **types a child's output into the parent**, so a compromised Spark agent can type into the owner's Mac shell (`core:remote.rs:629-655`, `notes.rs:73-97`). The Mac hub is one hop from every host. Revocation is SSH-key surgery the session account can undo | OpenSSH transport; no new port | **3** |
| C | The same engine underneath. Policy state lives in herdr's document store, which same-uid agents can rewrite (`doc.set`, `terminal.label`); same-uid processes keep full RPC (exec, file) | beast-chat's two tiers, 404s and audit around it | **5** |
| B | Policy and workload share one uid. Reads authorized by the login header alone (a lost phone keeps reading). Child results go in as `[operator message]` text (`repo:agents/runner.py:1578-1584`) | Owns the write path | **5** |
| B′ | Honest residual: in operator mode a den write is operator code execution, the same trust beast-chat's `chat` scope already grants through custom jobs (`r3` §1.1), but interactive and with screens visible | beast-chat's reviewed auth: login **and** a device key for content reads; a separate `den` scope; hot revocation that works offline; audit with byte counts only; no hand-off, relay or cross-host exec; scrollback in memory only; an isolated mode (S) defined for model-driven terminals | **7** |

### 3.2 Fit with the architecture and the evals (weight 15)

- **Era lock.** All four options leave `runner.py`, `tools.py` and the
  prompts untouched.
- **Ledger.** A, B and C put T2 in a second ledger. B′ keeps one: Continue
  starts an ordinary beast-chat agent with a fresh id, and terminals live in
  a separate registry that never pretends to be a ledger kind, which avoids
  the coercion to `agent` and the killpg path found in
  `review-p2-maintenance` B3.
- **Fidelity.** B′'s Continue is a fresh T2 run: the environment block fires
  (`repo:agents/runner.py:1826-1832` skips it only on `--resume`); the pack
  is kept, because caller context is folded in by `_pack_context_args`
  (`repo:agents/chat_server.py:3751-3760`); and the live configuration gives
  the model id, the toolchains and the profile exactly as beast-chat's **+**
  does. B's `--resume` chain loses turn 1 at turn 3, rebuilds lossily (2,000
  characters), drops the environment block and says the run was
  "interrupted" (`repo:agents/runner.py:1727-1736`, `242-303`).
- **Evals.** B′ never runs eval entry points in a PTY; `job.sh` stays the
  measured path; den input to eval-tagged terminals is refused.

Scores: A 3, B 4, C 4, **B′ 8**.

### 3.3 Offline-first (weight 10)

- A and C work over SSH and LAN SSH offline, but write unsent drafts and
  screen snapshots unencrypted at every handover
  (`core@v0.1.23:runtime.rs:1022-1053`), default their update and installer
  paths to `releases.herdr.dev`, and have no offline bootstrap for the new
  account's Python dependencies (`repo:agent.sh:30-56`).
- B depends on Tailscale for the phone, with no stated WAN-down path.
- B′ installs tmux and xterm.js from the ark, documents a LAN `ssh -L`
  break-glass to a loopback TCP port where the login header is ignored and a
  key is required, and has a per-client offline matrix.
- All share the iOS push caveat: instant iOS ntfy needs the `ntfy.sh`
  upstream (`repo:extensions/ntfy/README.md:109-130`).

Scores: A 5, B 5, C 5, **B′ 7**.

### 3.4 Privacy (weight 5)

A: a closed phone app with unknown key storage and scrollback caching
(`r2` §0.4), and Herdr Cloud on the upstream roadmap
(`core:network.rs:45-46`). C: no closed client, the same on-disk
snapshots. B and B′: nothing leaves the tailnet; B′'s pushes carry ids only,
scrollback stays in memory, and the phone view blanks when hidden.

Scores: A 4, B 7, C 6, **B′ 7**.

### 3.5 Spark resources (weight 10)

Memguard kills a rank when `MemAvailable` stays under 2.5 GiB for 4 s
(`repo:docs/reports/DEEPSEEK_TUNING-2026-11-23.md:101`;
`repo:scripts/backends/data/recipe-engines.json:22`). spark-1's lowest
reading while serving is about 5.1 GiB, so the real margin is about 2.65
GiB, and the stack cap already spends most of it (`repo:start.sh:1422-1449`).
Every plan set its guard **below** the memguard floor (A a 1.5 GiB slice, B
1536 MB, C 2048 MB) and hosted T2 on spark-1. B′ hosts heavy sessions on the
rig by default, derives one budget from `memguard_floor_gib`, gives each
terminal its own transient scope with `oom_score_adj=1000`, adds a shedder
that acts before memguard and a boot gate, and caps spark-1 at shells by
default. tmux's per-server memory is a few MB (to be measured on DGX OS).

Scores: A 4, B 5, C 5, **B′ 6**.

### 3.6 Multi-device UX (weight 15)

| Device | A | B | C | B′ |
|---|---|---|---|---|
| MacBook | herdr's desktop app (polished) | browser and CLI | browser and CLI | browser, and `den.sh attach` (real tmux over the operator's existing ssh) |
| Mac mini | **no path** (`review-p1-ux`) | not mentioned | read-only PWA | read-only PWA by default (it is the internet-facing host) |
| Phone | native app, but closed, iOS 26+, forced-command support unknown, no push, arrives last | PWA, follow-up refused while blocked | PWA, typing limited to 60 a minute (`repo:agents/chat_server.py:2637`) | **Continue in the existing PWA on day 1**; a terminal pane in M2 with its own input budget, a reader mode and a key bar |
| T2 view | the runner's console: model text cut at 200 characters, no reasoning (`repo:agents/runner.py:2094,2210`) | a REPL in xterm | a transcript in xterm | **beast-chat's own transcript**, better than any terminal rendering |

herdr's native apps are the one UX advantage any option has over B′.
Scores: A 6, B 5, C 6, **B′ 6**.

### 3.7 Maintenance and supply chain (weight 10)

- **A and C: pinning v0.1.23 is a fork from day one.** The 37 commits since
  the tag fix exactly the parts we would reuse (`8519dde` fair holder
  output, `53ff0d0` a leak in waits, `74d904e` blocked status). On master,
  iroh and Herdr Cloud are non-optional dependencies (427 crates against
  60). The offline rebuild needs Rust 1.95, Zig 0.16 and an unchecked-out
  Ghostty submodule, and is unproven. linux-aarch64 is not tested in
  upstream CI (`r1` §2). One maintainer wrote 232 of the 292 commits.
- **B** writes a PTY holder in Python, the hard part.
- **B′** writes only glue in Python on a 15-year-old holder. Its new supply
  chain is tmux (from the ark, per host OS) and xterm.js (the repository's
  first vendored JavaScript, pinned by sha256).

Scores: A 3, B 5, C 3, **B′ 7**.

### 3.8 Effort (weight 5) and time to value (weight 10)

| | Realistic effort (agent-days) | First real value |
|---|---|---|
| A | 25–30 | after M3, about 2–3 weeks, and only after owner prerequisites |
| B | 35–45 | after M2, about 2–3 weeks |
| C | 35–42 | after M5, about 3 weeks |
| B′ | about 39 in all, about 20 for M0–M3 | **M0 (Continue) in one night**; rig terminals in about a week |

Scores, effort: A 5, B 4, C 3, B′ 4. Time to value: A 4, B 4, C 4, **B′ 9**.

## 4. Weighted scores

| Criterion | Weight | A adopt | B build | C hybrid | **B′ build, revised** |
|---|---:|---:|---:|---:|---:|
| Security | 20 | 3 | 5 | 5 | **7** |
| Fit | 15 | 3 | 4 | 4 | **8** |
| Offline-first | 10 | 5 | 5 | 5 | **7** |
| Privacy | 5 | 4 | 7 | 6 | **7** |
| Spark resources | 10 | 4 | 5 | 5 | **6** |
| Multi-device UX | 15 | 6 | 5 | 6 | **6** |
| Maintenance, supply chain | 10 | 3 | 5 | 3 | **7** |
| Effort | 5 | 5 | 4 | 3 | **4** |
| Time to value | 10 | 4 | 4 | 4 | **9** |
| **Weighted total (/10)** | 100 | **4.00** | **4.80** | **4.65** | **6.95** |

A total is Σ(weight × score) / 100; A is (60+45+50+20+40+90+30+25+40)/100 =
4.00. Sensitivity: doubling UX to 30 (normalised) gives A 4.26 and B′ 6.83,
so the ranking holds; B′ stays first under any weighting that keeps
security at 10 or more; for A to win, security, fit and maintenance together
would have to weigh under 20. The reviewers' mean "fixability" was A 4.9,
B 5.0, C 5.3, and every plan's fixes converged on the same changes, which
B′ applies: T2 follow-ups inside beast-chat, one ledger, rig-first hosting,
tmux as the holder.

## 5. Pros and cons

**A, adopt herdr.** Pros: polished native clients (desktop, iPhone, iPad,
Android); OSC 7501 status, a mature terminal model (libghostty-vt) and a
leader/observer attach; SSH-only transport; works over LAN SSH offline;
Apache-2.0. Cons: no authorization in the core; every device a full shell;
models move across hosts through `hc exec/send/file`; child output typed
into the parent, the Mac included; a closed phone app; unencrypted snapshots
on disk; an upstream moving to a cloud relay; a dead-end pin with no proven
offline rebuild; one maintainer and aarch64 untested upstream; a second T2
console and ledger; nothing for the Mac mini.

**B, build as written.** Pros: our auth model; no third-party code; a
swappable holder seam. Cons: a Python PTY holder that is a single point of
failure in one unit; a lossy `--resume` chain; policy and workload under one
uid; login-only reads; a federation hub holding write keys to every peer;
agent results arriving as operator messages; an estimate about a third of
the realistic one.

**C, hybrid on herdr-core.** Pros: mounted in beast-chat, no new port;
herdr's screen model and status for free; our auth on top. Cons: all of A's
supply-chain and pin costs plus our own bridge; policy in a store that
same-uid agents can rewrite; a ledger split; typing limited by beast-chat's
write gate; document names herdr rejects (`core@v0.1.23:src/addr.rs:6-14`);
the most expensive option.

**B′, build revised.** Pros: the owner's scenario (multi-turn T2 from any
device) in about one night, inside the console already in use; one ledger,
the live configuration and real T2 fidelity (environment block, pack,
toolchains, model id); the most mature holder there is; no new tailnet port
and auth already reviewed; rig-first resources; herdr-core can still be a
holder backend later. Cons: the phone terminal is a browser pane, not a
native app; we own glue code (about 2.5–3.5k lines plus tests) and the first
vendored JavaScript; tmux must be 3.2 or newer and DGX OS's version is
unknown, so we stage our own from the ark; in operator mode a den write is
operator code execution, and isolated mode costs about 5 more days; a tmux
crash ends its terminals; Continue is "continue with a summary", not a true
resume, and the documentation says so.

## 6. What B′ replaces, keeps and enables

| Today | Replaced by |
|---|---|
| A send to a finished session returns 409; a follow-up means a new agent and a hand-pasted transcript (`r3` §3.1) | beast-chat **Continue**: chained sessions with a capped digest of the earlier transcripts, linked in the console |
| `ssh -t <spark> opencode`, which dies with the connection; ad-hoc `nohup` (`r3` §2) | `den.sh new opencode`, a persistent tmux terminal you can re-attach from any device |
| "or a tmux pane" as an undocumented convention (`repo:docs/MODEL_CAMPAIGN.md:394`) | one documented den tmux configuration and socket |
| no phone terminal; phone SSH undocumented (`r3` §1.13) | a terminal pane in the beast-chat PWA |
| per-host, per-checkout session silos (`r3` §3.5) | a Terminals view per host and `openbeast-client den ls --all` |

Kept on purpose: beast-chat as the console, extended; the ledger, `job.sh`
(still the measured path for evals), the MCP `start_agent` family,
beast-gate (inference only) and the eval locks; OpenCode as its own harness,
hosted but not turned into T2.

Enabled: a multi-turn T2 conversation from the phone, the MacBook and the
mini; live attach to OpenCode, a shell or a CLI agent on the rig (and on the
Sparks once gated), surviving disconnects and stack restarts; a "needs you"
inbox from OSC 7501, OSC 9/777/99 and BEL, pushed with id-only payloads;
read-only watching of long consoles such as an eval job's log; later,
OpenCode 2's own service behind the same `den` gate without its public relay
(`r5` §3.4).

## 7. When to look at herdr again

herdr's unique additions are native apps, an agent-to-agent CLI and an SSH
relay hub. Revisit adoption, as a den holder backend behind the M1 seam
(`den.Holder` and its conformance suite), only when **all four** hold:

1. herdr-core makes the iroh / cloud network an optional cargo feature in a
   release;
2. per-client authorization exists, at least a read-only tier;
3. linux-aarch64 is in upstream CI;
4. the phone app's source, or its storage behaviour, is published.

The bump guard from the adopt and hybrid plans is kept for that day: refuse
any herdr-core whose `Cargo.lock` contains `iroh` or another network crate.

## 8. The recommendation as made

**The call: build in-house, beast-den, on tmux, inside beast-chat.**

**The name.** No clash in `docs/`, `agents/` or `scripts/`. A den is where a
beast rests between hunts and where you find it as you left it, which is
what a persistent terminal is. It pairs with beast-chat: chat is where you
talk to the harness, the den is where the live processes live. Not
"beast-herd": that names the product not adopted, and suggests herding
agents across hosts, which the plan excludes. `den.sh`, `/api/den/*`,
`BEAST_DEN`, the `den` scope and `docs/BEAST_DEN.md` read naturally.

**The first slice (M0): Continue for T2 in beast-chat.** A route and a
console sheet that start a **new** ordinary T2 agent session through the
existing `plan_session` path with a dry run and `confirm_sha256`; a context
that is a capped chain digest (64 KiB, up to 8 hops) folded with the
language pack; linkage written by touch-merge after the runner registers;
behind the existing `chat` write scope, eval locks and audit. No new port,
account, process or privilege; nothing added to Spark memory beyond one
more beast-chat agent; no era-locked file touched. Deploying it is a
beast-chat restart, an owner decision. Also safe at once: the local den
CLI on the MacBook against Homebrew tmux, with the holder conformance suite,
the OSC 7501 fixtures and the linked-window `%output` check.

**Not at once, on purpose:** anything on spark-1 or spark-2; any `tailscale
serve` change; any new account, sudoers or nftables rule; any `clients.sh`
enrollment.

**The security bar before a Spark** is ten gates (no new listener, the
account, tiers, revocation, audit, injection controls, secrets, a tailnet
policy, the debt paid, supply chain and offline), plus a resource bar (one
budget from memguard's floor, a spawn gate at the floor + 2 GiB, a shedder
at the floor + 1.5 / + 1 GiB, per-terminal scopes, a boot gate with no
respawn, drain hooks, `den-*` gate keys capped at one in flight) and a
measured pass: spark-1's lowest `MemAvailable` at or above 4.0 GiB with no
new memguard line, under a long-needle bench, one den build and three
shells, never during an eval arm. [BEAST_DEN.md §17](../BEAST_DEN.md#17-the-security-bar-before-a-spark)
tracks each gate's state.

**Decisions only the owner can make:** D1 build, not adopt; D2 operator or
isolated mode on the Sparks, and whether spark-2 may host a resident
service; D3 the live restarts; D4 paying down the security debt; D5 a
tailnet policy; D6 which devices get `den` and which `den-read`; D7 iOS
push through the `ntfy.sh` upstream or not; D8 the eval-arm lock in the
eval tooling; D9 where T2 follow-ups run; D10 host installs of tmux and the
first vendored JavaScript; D11 publishing OpenCode 2's service behind the
den gate. [BEAST_DEN.md §19](../BEAST_DEN.md#19-owner-decisions)
states each one.

## 9. What changed between the plan and the build

Recorded on 2026-12-15, after M0–M3 and M7 were built off the Sparks:

- Input goes through `load-buffer` and `paste-buffer -d -r -S`, not
  `send-keys -H`: tmux 3.8 refuses `send-keys` whenever the client it picks
  as current is read-only, and the den's hub client is read-only.
- Sizing is `window-size manual` with writer-only resize hooks, not
  `window-size latest` with `aggressive-resize`: tmux's `ignore-size` does
  not stop a lone read-only client from sizing a window (`resize.c`,
  `ignore_client_size`).
- The linked-window `%output` question (M1-T3) was answered yes, so the
  per-pane FIFO fallback was not built.
- The tmux socket falls back to a 0700 directory under `/tmp` when its
  usual path exceeds the macOS socket-path limit.
- On Linux, a tmux server first started by beast-chat under `./start.sh -d`
  lives inside the stack's unit and ends with it; until the server gets its
  own unit (M4), the documented interim is to start it outside the stack,
  and `stop.sh` and doctor say which case a host is in.

## 10. Owner decision D1, the same day: an optional herdr-core holder

Added 2026-12-26. On 2026-12-15 the owner's decision D1 was to build
beast-den in full **and** let people who already live in herdr choose a
pinned herdr-core 0.1.23 as the holder (`DEN_BACKEND=herdr`, off by
default). That overrides section 7 for an opt-in backend; the design,
threats and pin are in [HERDR_BACKEND.md](../HERDR_BACKEND.md) (§4 threats,
§10 the pin and bumps). What it changes in this review:

- The four conditions of section 7 now gate making herdr the **default**
  holder, or bumping its pin past 0.1.23, not offering it at all.
- The iroh guard was built differently from the `Cargo.lock` check
  proposed above. The den scans each herdr-core binary for the network
  code's byte markers (`iroh::`, `iroh-relay`, the cloud and relay hosts)
  when it starts a new core, requires `hello` to list exactly the methods
  of 0.1.23's released API (refusing `network.*`, `login`, `invite`,
  `join` and any other new method), and sends only an allowlist of ten
  methods (`agents/den_herdr.py`: `NETWORK_MARKERS`, `RELEASED_METHODS`,
  `ALLOWED_METHODS`).
- tmux stays the default holder, as section 8 recommends.
