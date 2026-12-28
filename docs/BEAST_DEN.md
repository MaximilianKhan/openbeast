# beast-den: persistent terminals and multi-turn agents, from any device

**State on 2026-12-15.** Every milestone (M0 to M7) and every owner
decision (D1 to D11) is built and tested off the hosts, and merged to main
(PR #440, 2026-12-15; built on `feat/beast-den-full`): the tmux den, Continue, the Spark controls (M4),
OpenCode's service (M5), mode S (M6), the client CLI (M7), the optional
herdr-core backend, the eval interlock, the tailnet policy checker, device
classes and the offline install. **Off by default** (`BEAST_DEN=false`):
with the key unset, every script and server behaves exactly as before, and
the tests prove it. That includes Continue for finished agents
([§10](#10-continue-with-a-summary)): its route, its console button and its
push action exist only with the key on. Every further piece (`DEN_SPARK`,
`DEN_OPENCODE`, `DEN_MODE=S`, `DEN_BACKEND=herdr`, `DEN_PUSH_IOS=instant`,
`DEN_CONTINUE_TARGET=gate`) has its own key and is off too.

**Deployed nowhere.** Turning it on is a beast-chat restart, which the
owner has put off for later (D3). What is still owed is all live work on the
hosts: the beast-chat restarts, the measured memory run on the Sparks, the
offline and revocation drills, the owner's key debt (D4) and applying the
tailnet policy (D5). [§18](#18-milestones-what-is-built-what-is-not) and
[§19](#19-owner-decisions) list each one, and `docs/TODO.md` ("beast-den:
what is owed") tracks them.

**The companion pages** (each built on its own branch, merged into
`feat/beast-den-full` and with it to main in PR #440):

| Page | What |
|---|---|
| [HERDR_BACKEND.md](HERDR_BACKEND.md) | the optional herdr-core holder (`DEN_BACKEND=herdr`), D1's "fork" choice |
| [BEAST_DEN_MODE_S.md](BEAST_DEN_MODE_S.md) | mode S: isolated accounts, the root installer and its fences (M6) |
| [BEAST_DEN_OPENCODE.md](BEAST_DEN_OPENCODE.md) | OpenCode's own service behind the den gate (M5, D11), and the iOS push choice (D7) |
| [BEAST_DEN_DEPS.md](BEAST_DEN_DEPS.md) | tmux and xterm.js installed offline from the ark (D10) |
| [TAILNET_POLICY.md](TAILNET_POLICY.md) | the tailnet policy template and its offline checker (D5, gate 8) |

The design record is
[reviews/HERDR_VS_BEAST_DEN-2026-12-15.md](reviews/HERDR_VS_BEAST_DEN-2026-12-15.md):
why we built this instead of adopting herdr, the scores, and the four
conditions under which herdr would be looked at again
([§20](#20-herdr-the-comparison-in-short-and-when-to-look-again)).

Contents:
[1. What it is](#1-what-it-is) ·
[2. The trust statement](#2-the-trust-statement) ·
[3. Modes O and S](#3-modes-o-and-s) ·
[4. Turning it on](#4-turning-it-on) ·
[5. The local CLI](#5-the-local-cli-scriptsdensh) ·
[6. How the terminals are held](#6-how-the-terminals-are-held) ·
[7. Status](#7-status-what-a-program-reports) ·
[8. The console and the routes](#8-the-console-and-the-routes) ·
[9. Push](#9-push) ·
[10. Continue with a summary](#10-continue-with-a-summary) ·
[11. The client CLI](#11-the-client-cli) ·
[12. Devices](#12-the-device-matrix) ·
[13. Offline](#13-the-offline-matrix) ·
[14. Evals](#14-evals-no-contamination) ·
[15. Memory](#15-the-memory-budget-and-not-a-rescue-channel) ·
[16. The stack](#16-the-stack-start-stop-healthcheck-doctor-dashboard) ·
[17. The security bar](#17-the-security-bar-before-a-spark) ·
[18. Milestones](#18-milestones-what-is-built-what-is-not) ·
[19. Owner decisions](#19-owner-decisions) ·
[20. herdr](#20-herdr-the-comparison-in-short-and-when-to-look-again) ·
[21. Drills](#21-drills) ·
[22. Offline install](#22-offline-install-tmux-and-xtermjs-from-the-ark) ·
[23. Files and settings](#23-files-and-settings) ·
[24. Troubleshooting](#24-troubleshooting) ·
[25. Tests](#25-tests)

---

## 1. What it is

beast-den is the "live terminals" half of OpenBeast's session control. It
sits next to beast-chat ([BEAST_CHAT.md](BEAST_CHAT.md)), which stays the
structured console for `runner.py` agent sessions and `job.sh` jobs.

It adds two things:

1. **Continue** (milestone M0), inside beast-chat. A finished agent session
   gets a follow-up turn: a new agent session whose task is the operator's
   message and whose context is a digest of the chain so far. The Spark T2
   harness becomes a multi-turn conversation from the phone, the MacBook or
   the Mac mini, on the one ledger beast-chat already keeps.
2. **Persistent terminals** (M1 to M3). A shell, OpenCode, an allowlisted CLI
   agent or a read-only log watcher keeps running when every viewer goes
   away, and any viewer can attach to it again: from the same machine with
   `scripts/den.sh attach`, from another machine over ssh with
   `openbeast-client den attach`, or from a phone in the beast-chat console's
   terminal pane.

Three choices shape it:

- **tmux holds the terminals.** One tmux server per host, on its own socket,
  with a committed configuration. tmux is ISC-licensed, mature, small, keeps
  scrollback in memory only, and hands its control-mode clients the raw bytes
  a program writes before its own parser runs, so the den can read the
  status a program reports (OSC 7501) although tmux never forwards it.
  Operators who already use herdr can put a pinned herdr-core behind the
  same seam instead (`DEN_BACKEND=herdr`, D1); everything in front of it
  stays the den's.
- **The routes live inside beast-chat.** `/api/den/*` is mounted by
  `agents/chat_server.py` when the den is on. There is no new port, no new
  listener and no new process with its own network surface. The den shares
  beast-chat's socket, Host pinning, device registry and 404 rule.
- **Recipes are resolved on the host.** A client names a recipe (`shell`,
  `opencode`, `watch-job`, `watch-session`, `cli <name>`) and the host
  decides the exact argv. No client ever sends a command line.

What it is **not**:

- not an agent hand-off or relay: no model-originated text ever becomes
  operator input, and there is no cross-host exec;
- not a second ledger: den terminals have their own registry, and their ids
  are refused (404) by every beast-chat ledger route;
- not a way to run evals: eval entry points are refused in every recipe, and
  `scripts/job.sh` stays the measured path;
- not a rescue channel on a Spark whose memory is exhausted ([§15](#15-the-memory-budget-and-not-a-rescue-channel));
- not a native phone app: the phone uses the beast-chat PWA.

## 2. The trust statement

**A den write is operator code execution.** A device that holds a key with
the `den` scope can start a shell on the host as the operator account and
type into it. On a DGX Spark the operator account is in `sudo` and `docker`,
so that is root on the box.

This is the **same blast radius** as beast-chat's `chat` scope today, which
can already start custom shell jobs on the host (`plan_session` in
`agents/chat_server.py`). The den adds no privilege to any credential that
exists. It adds a new *kind* of access, interactive and with screens
visible, and that kind is governed separately:

- **A separate scope.** Writes need `den`. Reading a terminal's content
  needs `den` or `den-read`. `chat` never implies either, and neither implies
  `chat`. Absence is never a grant.
- **Every refusal is 404.** An unknown terminal, a missing key, a revoked
  key, a key without the scope and a foreign `Origin` all answer the same.
- **Revocation is one step, offline and hot.** `scripts/clients.sh revoke
  <id>` is read on the next request; an open stream re-checks its
  authorization while it runs and ends ([§21](#21-drills), drill 1).
- **Scopes can expire.** `clients.sh enroll|rotate --expires DAYS` and
  `clients.sh scope <id> add den --expires DAYS|never` set a per-scope
  `scope_expires`, which beast-chat honours. A value that does not parse
  counts as expired.
- **Audit with counts only.** Input is recorded as post and byte counts per
  lease per minute. Never the text, never base64 of it, never a hash of it.
- **Secrets stay out of terminals and logs.** Scrollback lives in tmux's
  memory and in the 1 MiB rings inside beast-chat, never on disk. Each
  program starts with `TMUX`, every `OPENBEAST_*` variable and every
  variable named like a secret removed. `OPENBEAST_DEN_TERMINAL` is set in
  every den terminal, and the key-printing commands of `scripts/clients.sh`
  refuse while it is set.

**Residual risks, stated:**

1. In mode O any process running as the operator can drive the den's tmux
   server, exactly as it can already drive everything else as that user.
   The socket's 0700 directory keeps other accounts out, not the operator's
   own processes.
2. A tmux server crash ends its terminals. Nothing respawns them; the den
   marks them `lost` and pushes one notice.
3. A phone that renders a terminal holds its scrollback in the browser's
   memory while the page is open. The view blanks when the page is hidden,
   and "Lock den" forgets the key, but a phone unlocked in someone else's
   hands shows what is on screen.
4. The device keys sit in the browser beside a page that renders hostile
   terminal output. With the den on they live in the tab's session storage,
   not local storage: a key that types into terminals is gone when the tab
   closes (a copy an older console left in local storage is moved over and
   deleted), so a new tab asks for it again. xterm.js renders to canvas and
   DOM text, never HTML; titles render with `textContent`; the content
   security policy runs only scripts from this origin and the console's own
   inline scripts, by their sha256 (never `'unsafe-inline'`), so injected
   markup cannot run. A browser bug that breaks those is still a way to the
   key.
5. Den push titles name a host role and the last 8 characters of a terminal
   id. With `DEN_PUSH_IOS=instant`, the relay (ntfy.sh by default) learns
   that a den message exists and when, never its text ([§9](#9-push)).

## 3. Modes O and S

| Mode | Who runs the tmux server and the programs | For | State |
|---|---|---|---|
| **O: operator** | The operator account, the same account beast-chat runs as | Human shells, OpenCode, log watchers, on the Mac (local only), the rig, and the Sparks after [§17](#17-the-security-bar-before-a-spark) | **Built** (M1 to M3) |
| **S: isolated** | Two accounts. `beast-den-svc` owns the tmux server, its socket and the control client, from a root-owned read-only install. `beast-den-run` runs the programs through a root-owned `sudo -n -u` rule allowlisted to one wrapper | Model-driven terminals (OpenCode, CLI agents) on the Sparks, if the owner wants more than operator trust | **Built, optional, installed nowhere** (M6; [BEAST_DEN_MODE_S.md](BEAST_DEN_MODE_S.md)). D2 chose mode O |

Mode O is honest rather than lax. The reviews that preceded this design
showed that one extra account is no boundary on these hosts without the
whole of mode S's fence: loopback `:3001` runs bash as the operator and is
keyless unless `MCPO_ADMIN_KEY` is set, the TensorFold rendezvous ports
answer on loopback, and an account that owns its own `authorized_keys`, its
binaries and its audit can undo every control. A half-isolated account gives
a false sense of safety and splits the ledger and the toolchains.

Mode S, as built ([BEAST_DEN_MODE_S.md](BEAST_DEN_MODE_S.md)), is turned on
with `DEN_MODE=S` after root has run `scripts/den/setup-isolated.sh --run`
(a dry run without `--run`). It adds: three sudoers rules of one command
each; nftables `meta skuid beast-den-run` (TCP output only to
`127.0.0.1:<gate port>` and, if given, the ntfy port; everything else
rejected; `beast-den-svc` gets no network at all); the system unit
`beast-den-tmux.service`, never enabled, whose `ExecStartPre` loads the fence
(no fence, no server), with `SocketBindDeny=any`, `DevicePolicy=closed` and
the GPU nodes inaccessible, `ProtectHome`, `ProtectSystem=strict`,
`PrivateTmp`, a private `/dev/shm` and IPC namespace,
`ProtectProc=invisible`, `MemoryMax` (only when `--mem-max` or `DEN_MEM_MAX` sets one), `MemorySwapMax=0`, `TasksMax=256` and
`OOMScoreAdjust=1000`; a root-owned, read-only `/opt/beast-den/<version>`;
locked accounts with `nologin` and an sshd `DenyUsers` drop-in. Not covered,
by design or left to the owner: a disk quota (printed as a manual step),
system-wide `hidepid`, abstract unix sockets, and OpenCode's service (its
recipes are not offered in mode S).

## 4. Turning it on

The keys, in `openbeast.conf` (documented in `openbeast.conf.example`, read
by `scripts/lib/conf.sh` and linted there):

| Key | Default | What it does |
|---|---|---|
| `BEAST_DEN` | `false` | The switch. With it off, `conf.sh` exports nothing of the den, beast-chat never imports `agents/den_api.py`, no `/api/den`, `/vendor` or `…/continue` route exists, a finished agent's push has no Continue action, `/api/chat/health` has no `continue` field, and the console's content security policy is byte-identical to before |
| `DEN_WORK_ROOTS` | `$HOME` | Colon-separated directories a `shell`, `opencode` or `cli` terminal may start in. Never inside the live checkout, whatever this says. Lint warns about relative entries and entries inside the live checkout; the den itself refuses a start inside the live checkout, comparing real paths |
| `DEN_MAX_TERMINALS` | `8` | Live terminals at once, 1 to 64 |
| `DEN_MEM_MAX` | unset | GiB the den's terminals may use in all. `start.sh` adds it, rounded up, to `MEM_RESERVE_GB` ([§15](#15-the-memory-budget-and-not-a-rescue-channel)) |
| `DEN_SPAWN_FLOOR_GIB` | `4.5` | Refuse a new terminal while `MemAvailable` is below this (Linux). A value below 4.5 (memguard's 2.5 GiB floor + 2, under the shedder's stop line + 0.5) is raised to 4.5 and linted |
| `DEN_HOST_ROLE` | `local` | A label for this host in den pushes, such as `rig` or `spark-1`. It never names a tailnet host |
| `DEN_NOTIFY_TOPIC` | unset | The den's own ntfy topic on `CHAT_NOTIFY_URL`'s server ([§9](#9-push)) |
| `DEN_BACKEND` | `tmux` | What holds the terminals: `tmux` or `herdr` (a pinned herdr-core 0.1.23; [HERDR_BACKEND.md](HERDR_BACKEND.md)). `DEN_HERDR_BIN` and `DEN_HERDR_STATE_DIR` go with it |
| `DEN_MODE` | `O` | `O` (the operator, D2's choice) or `S` (isolated, after `setup-isolated.sh`; [§3](#3-modes-o-and-s)). `DEN_S_PREFIX` names mode S's install, default `/opt/beast-den/current` |
| `DEN_SPARK` and its keys | off | The Spark controls of M4: `DEN_SHED`, `DEN_SCOPES`, `DEN_SERVER_UNIT`, `DEN_BOOT_GATE` (`DEN_BOOT_GRACE_S`, `DEN_BOOT_READY_URL`), `DEN_DRAIN`, `DEN_MAX_AGENT_TERMINALS` ([§15](#15-the-memory-budget-and-not-a-rescue-channel)) |
| `DEN_CONTINUE_TARGET` | `host` | Where Continue runs (D9): `host`, or `gate` with `DEN_CONTINUE_GATE_URL`, `DEN_CONTINUE_GATE_KEY_FILE`, `DEN_CONTINUE_MODEL`, `DEN_CONTINUE_PROFILE` ([§10](#10-continue-with-a-summary)) |
| `DEN_OPENCODE` | `false` | OpenCode's own service behind the den gate (M5), with `DEN_OPENCODE_PORT` (49380) and `DEN_OPENCODE_MODE` (`terminal` or `service`) ([BEAST_DEN_OPENCODE.md](BEAST_DEN_OPENCODE.md)) |
| `DEN_PUSH_IOS` | `open` | iOS push (D7): `open` (seen when the app opens) or `instant` (a poll request to `DEN_PUSH_UPSTREAM`, default `https://ntfy.sh`; never sent offline) |
| `TAILNET_POLICY_FILE` | unset | A copy of the tailnet policy that doctor checks offline ([TAILNET_POLICY.md](TAILNET_POLICY.md)) |

`BEAST_DEN=true` also needs `BEAST_CHAT=true` for anything beyond the local
CLI: the routes live in beast-chat. Lint and doctor both say so.

**Deploying** means restarting beast-chat with the new conf
(`./stop.sh && ./start.sh -d`, or `systemctl --user restart openbeast` where
the stack runs as a unit). Inference is not touched, but it is a live
service, and on the reference hosts that restart is owner decision D3.
`./scripts/doctor.sh` then shows a `beast-den` section; a beast-chat started
before the switch shows "the running beast-chat has no den routes".

**Keys.** Enroll each device for what it should do ([§12](#12-the-device-matrix)):

```bash
./scripts/clients.sh enroll phone --label "personal phone" --class phone --scope chat   # den, expiring in 90 days
./scripts/clients.sh enroll macbook --class laptop                                     # den
./scripts/clients.sh enroll mini --class server                                        # den-read only
./scripts/clients.sh class <id> laptop|phone|server|none                               # set the class later
./scripts/clients.sh show phone              # "device_class phone", "den (until 2027-03-15)"
```

A class (D6) only adds its grant and never removes one. A phone's `den`
always expires (90 days by default; a longer `--expires` or `never` is
refused, and a later `scope add den` keeps the ceiling). A server class
never holds `den`: `scope add den`, `rotate` and `enroll` refuse it. The
class is stored as `device_class`. `--scope` and `--expires` still work for
anything a class does not cover.

A key is printed once. Paste it into the console's key sheet, in the
separate **den key** field (`bc.denkey`), or write it to a 0600 file on a
laptop ([§11](#11-the-client-cli)). Inside a den terminal, `clients.sh
enroll`, `rotate`, `show`, `scope`, `class`, `unrevoke`, `max-tokens`,
`max-inflight` and `remove` refuse (`OPENBEAST_DEN_TERMINAL` is set); `list` and `revoke` still work, so
a compromised session can be cut off from inside one.

## 5. The local CLI (`scripts/den.sh`)

```bash
./scripts/den.sh new shell [--cwd DIR] [--title T] [--dry-run] [--confirm SHA]
./scripts/den.sh new opencode [--cwd DIR]
./scripts/den.sh new watch-job <ledger-id>       # read-only, for its whole life
./scripts/den.sh new watch-session <ledger-id>   # read-only
./scripts/den.sh new cli <name>                  # an allowlisted agent CLI
./scripts/den.sh ls [--all] [--json]
./scripts/den.sh attach [-r] <tid>
./scripts/den.sh kill <tid>
./scripts/den.sh watch [<tid>...] [--for SECONDS] [--json]
./scripts/den.sh socket
./scripts/den.sh opencode start|stop|status|unit [--install]|events   # M5, with DEN_OPENCODE=true
```

The companion commands, each off or a dry run unless asked:
`./scripts/den-spark.sh` (M4: `status`, `budget`, `gate`, `boot-gate`,
`shed`, `drain`, `pin`, `units`), `./scripts/den/herdr.sh` (the herdr
backend: `install`, `check`, `status`, `shred`, `scan`, `pin`),
`./scripts/den/install-deps.sh` (tmux and xterm.js from the ark: `verify`,
`plan`, `tmux`, `xterm`), `sudo ./scripts/den/setup-isolated.sh` (mode S)
and `python3 agents/eval_lock.py [--json]` (the eval lock's state).

It refuses with exit 3 unless `BEAST_DEN=true` (environment or
`openbeast.conf`), refuses as root, and refuses inside a den terminal. It is
Bash 3.2 compatible and never sources `scripts/lib/conf.sh` (a read-only
command must not mutate `openbeast.conf`; the same reasoning as `job.sh`).

**Recipes** are resolved on the host:

| Recipe | Runs | Rules |
|---|---|---|
| `shell` | the account's login shell, `-l` | `--cwd` under `DEN_WORK_ROOTS`, never inside the live checkout |
| `opencode` | `opencode` | OpenCode's own harness, not T2. Same directory rule |
| `watch-job <id>` | `tail -n +1 -F` on the job's ledger log | Read-only for its whole life. The log must be a regular file under the ledger directory. Eval-flagged when the record names an eval entry point |
| `watch-session <id>` | `tail -n +1 -F` on the agent's transcript | Read-only. The transcript must sit under the ledger or log directories. beast-chat's transcript view stays the primary T2 view |
| `cli <name>` | the argv listed under `name` in `.run/den-recipes.json` | That file must be a 0600 regular file owned by the operator; anything else is refused |
| `opencode-service` | `opencode serve` on `127.0.0.1:DEN_OPENCODE_PORT`, through `scripts/den/opencode-serve` | Only with `DEN_OPENCODE=true`, one per host, never in mode S ([BEAST_DEN_OPENCODE.md](BEAST_DEN_OPENCODE.md)) |
| `opencode-attach` | OpenCode's TUI attached to that service | The same; the service must be running |

In mode S the `shell` is a root-owned bash, `opencode` and `cli` resolve
only on root-owned paths, and the `watch-*` recipes are refused (they read
the operator's ledger). `opencode`, `cli`, `opencode-service` and
`opencode-attach` are the agent-type recipes (`den.AGENT_RECIPES`): the eval
interlock refuses them, and `DEN_MAX_AGENT_TERMINALS` caps them.

`.run/den-recipes.json` example:

```json
{"cli": {"pi": {"argv": ["pi", "--model", "local"]},
         "logs": {"argv": ["journalctl", "--user", "-f"], "read_only": true}}}
```

Every recipe whose resolved argv names `evals/profile.py`,
`evals/campaign.py`, `evals/run_eval.py` or `evals/benchmark_all.py` is
refused. Use `scripts/job.sh`.

**Review, then start.** `--dry-run` prints the argv, the directory, whether
input is allowed and a sha256 of the plan; `--confirm <sha256>` starts only
that exact plan. The console and the HTTP route require the pair.

**Attach.** `attach <tid>` runs a real tmux client on the den's socket.
Detach with the prefix key, then `d`, and the program keeps running.
`attach -r` observes only: no input reaches the program and the viewer never
resizes the window, whatever its own size.

**A program that ends stays readable.** With `remain-on-exit`, its last
screen and scrollback stay until `kill`. The registry marks it `exited`,
with its exit status. `kill` releases the window and its scrollback.

**`watch`** prints status changes as they happen and, while it runs, answers
the OSC 7501 feature probe ([§7](#7-status-what-a-program-reports)).

## 6. How the terminals are held

**One tmux server per host.** It runs on its own socket,
`<run>/den/tmux.sock`, in a 0700 directory that the den checks is owned by
this account and is not a symlink. The server starts on demand, from the
first terminal anyone asks for, with a scrubbed environment (`HOME`, `USER`,
`LOGNAME`, `SHELL`, the locale, `TMPDIR`, `TZ` and a `PATH` without
`scripts/den`) and the committed `scripts/den/tmux.conf`. Your own tmux
server and `~/.tmux.conf` are never touched. A unix socket path is capped at
104 bytes on macOS: when `<run>/den/tmux.sock` would be longer than 100
bytes, the socket goes to a 0700 directory of our own,
`/tmp/openbeast-den-<uid>/<hash>/tmux.sock`, and `<run>/den/socket-path`
records where. The usual `~/openbeast/.run/den/tmux.sock` is short and never
falls back.

**`scripts/den/tmux.conf`** sets: history 20000 lines, `remain-on-exit on`,
`exit-empty off`, `exit-unattached off`, `destroy-unattached off`,
`update-environment ""`, no clipboard (no OSC 52), no passthrough, no
window renames, no titles, `monitor-bell on`, and `tmux-256color` with a
`screen-256color` fallback when the host has no such terminfo entry.

**Sizing.** Windows use `window-size manual`. A `client-attached` and a
`client-resized` hook resize a window to the client's size **only for a
writer client**. A read-only client never resizes, even when it is the only
client attached. This is deliberate: tmux's `ignore-size` flag does not stop
a lone read-only client from sizing a window (`resize.c`,
`ignore_client_size`), which test M1-T2 reproduced. One side effect: in a
writer attach from `den.sh`, tmux's status line takes one row of the
client's height.

`manual` is a **per-window** option, set by the den in the same tmux command
as the `new-session` that creates the window (the hub in `start`, each
terminal in `spawn`, and the hub of mode S in `den-server-start`), so no
client ever sees the window with another value. It is deliberately not in
`tmux.conf`: a global `window-size manual` makes tmux 3.4, the tmux of
Ubuntu 24.04 and so of DGX OS 7, segfault in `spawn_window` on every
`new-session -d`. The server died before its first session and the den
reported `could not start the den tmux server: server exited unexpectedly`.
Newer tmux (3.8 from the ark, Homebrew's on macOS) did not crash, which is
why it was first seen on Linux. `tests/test_den_holder_conformance.py`
checks that the global value is not `manual` and every den window's is.

Two more tmux 3.4 differences the holder absorbs, both pinned by tests in
the same file:

- **`paste-buffer -S`** does not exist in tmux 3.4, which refuses it
  ("unknown flag -S"). Newer tmux sanitizes pasted control characters with
  vis(3) unless given `-S`; tmux 3.4 pastes every byte raw without it. The
  holder reads the server's own `list-commands paste-buffer` once and passes
  `-S` only where it exists, so `send` writes the exact bytes on both.
- **An exited program left unreaped.** tmux 3.4 at times leaves a finished
  terminal's process a zombie until some other child of the server exits:
  the pane reads dead with no exit status and no dead time, indefinitely.
  When `terminals()` sees a dead pane without a status it runs one no-op
  job (`run-shell true`); its exit makes the server reap every exited child
  and record the status. A dead pane still without a status (or signal) is
  reported dead after 2 seconds with the status unknown.

**Each terminal is its own tmux session**, named by its terminal id. A
`hub` session links every terminal's window, and **one** read-only
control-mode client attached to the hub reads `%output` and
`%extended-output` for all of them, with `pause-after` and automatic
continue, and gap events when tmux drops output. Whether a linked window's
output reaches a client attached to another session was the plan's open
question (M1-T3). It was tested: it does, bytes intact, so the per-pane FIFO
fallback the plan kept in reserve is not needed.

**Input** goes through `load-buffer -` into a private buffer named
`den-<random>`, then `paste-buffer -d -r -S`. That writes the exact bytes to
the pane: no vis(3) escaping, no line-feed-to-carriage-return translation,
no copy mode in the way. The plan named `send-keys -H`, but tmux 3.8 refuses
`send-keys` with "client is read-only" whenever the client it picks as
current is read-only, and the den's own hub client is read-only.

**`scripts/den/den-exec`** starts every program. It unsets `TMUX`,
`TMUX_PANE`, every `OPENBEAST_*` variable and every variable named like a
secret (`*_KEY`, `*_TOKEN`, `*_SECRET`, `*_PASSWORD`, `*_PASSWD`), sets
`OPENBEAST_DEN_TERMINAL=<tid>`, removes `scripts/den` from `PATH`, and execs
the argv directly, with no shell in between. It also unsets `HC_*` and
`HERDR_*` (herdr-core sets them in its terminals). With `DEN_SCOPES` (M4) it
writes 1000 to its own `oom_score_adj` and, where `systemd-run --user
--scope` works, execs the program in `beast-den-<tid>.scope` under
`beast-den.slice` with `MemoryMax=DEN_MEM_MAX`, `MemoryHigh` at 90 % and no
swap; with no user bus (macOS, a container) it execs plainly
([§15](#15-the-memory-budget-and-not-a-rescue-channel)).

**The registry**, `<run>/den/terms.json`, is the den's own list: 0600,
rewritten atomically under `flock`, and only when an entry changed (the
pump reconciles every 2 s; an unchanged registry is not rewritten). A file
that cannot be **read** (permissions, an I/O error) is an error, never an
empty list: the terminals it lists still run, and forgetting them would
leave them uncounted, unshed and unkillable. A file that cannot be
**parsed** is moved aside to `terms.json.corrupt-<ts>` by the next write
(never by a reader, which reports it), and every terminal tmux still holds
is re-adopted as a `live` entry with recipe `unknown`, `recovered: true`
and **read-only** (what the lost entry said is gone, so input is never
guessed; read and kill work). It is not the session ledger. Each entry holds the terminal id, the
recipe and its argument, the title, the directory, the argv, the host role,
who started it, when, its state (`live`, `exited` or `lost`), the eval and
read-only flags, the tmux server's epoch, the exit status and the plan's
sha256. Ended entries are pruned to the newest 100.

**Terminal ids** are `d-<epoch>-<8 hex>`, where the epoch is the tmux
server's start time. An entry whose epoch is not the running server's (a
reboot, a crashed server) can never be live again: reconcile marks it
`lost`, reports it once, and **nothing is ever respawned**.

**The holder seam.** `agents/den.py` defines `Holder`: five data-path
methods (`spawn`, `snapshot`, `send`, `resize`, `events`) and the lifecycle
calls the den needs (`start`, `epoch`, `terminals`, `kill`, `close`).
Three backends pass it: `TmuxHolder` (the default), mode S's
`IsolatedTmuxHolder` (`agents/den_isolated.py`,
`tests/test_den_holder_conformance_s.py`) and the optional `HerdrHolder`
(`agents/den_herdr.py`, `DEN_BACKEND=herdr`,
[HERDR_BACKEND.md](HERDR_BACKEND.md)). `tests/test_den_holder_conformance.py`
is the suite every backend must pass. Each registry entry names its holder
(`holder`), so after a switch of `DEN_BACKEND` or `DEN_MODE` the other
backend's terminals stay listed and `den.sh kill <tid>` ends them through the
holder that has them.

## 7. Status: what a program reports

`agents/den_status.py` is a pure, incremental parser, safe when a sequence
is split across reads. In order of authority:

1. **OSC 7501**, the Program Status Protocol, revision 0.4:
   `ESC ] 7501 ; state=…:kind=…:id=…:progress=…:title=…:msg=… ST`. `state`
   is one of `idle`, `working`, `done`, `blocked`, `error`, `clear`; `kind`
   (blocked only) is `permission`, `question` or `auth`; `title` and `msg`
   are base64 UTF-8 and refused whole when they hold a control character.
   The parser keeps the protocol's limits (4096-byte sequences, 256 records
   per terminal, least recently reported evicted first), clears a record's
   subtree on `clear`, drops every record on RIS, and drops `working` and
   `blocked` records at an OSC 133 `A` prompt mark and at exit.
2. **OSC 9** (ignoring ConEmu's numbered `9;N` sub-commands), **OSC 777**
   `notify`, **OSC 99** (kitty): one-off attention events, never a state.
3. **BEL** outside any string sequence: an attention event.

The merged state per terminal is `idle`, `working`, `blocked`, `done`,
`error` or `exited`. Report text never leaves the parser and its model: no
route returns it, no push carries it, and the audit never sees it.

**The feature probe.** A program may send `ESC ] 7501 ; ? ST` to ask whether
anyone reads its reports. The den answers with exactly
`ESC ] 7501 ; ? : states=idle,working,done,blocked,error ESC \` and writes
nothing else into a terminal, ever. Only one watcher answers: the one holding
`<run>/den/.watch.lock`, which is beast-chat's pump when the den is mounted,
or `den.sh watch` otherwise. Answers are rate-limited to a burst of 4, then
one every 0.5 s. **With no watcher running, probes go unanswered**, which is
the honest reply: nobody is reading the status.

Two exceptions, both stated in the code:

- **On the herdr backend** herdr-core answers the probe itself, in every
  terminal (its reply also lists `kinds=permission,question,auth`). The
  holder says so (`answers_probes`), and the den's watcher and pump then
  stay silent, so a program never gets two replies. There, a probe is
  answered whether or not anyone watches.
- **Under a live eval lock** ([§14](#14-evals-no-contamination)) the den
  still answers probes: the reply is fixed bytes from the den, never model
  text, and checking the lock on every output chunk would cost more than it
  protects.

## 8. The console and the routes

With the den on, the console shows a ⌨ button in its header (only when
`/api/den/health` answers for this device). `#/den` lists the terminals with
a status pill and read-only and lease tags, and has a new-terminal sheet
whose review goes through the console's existing confirm sheet (argv,
directory, warnings). `#/den/<tid>` loads the vendored xterm.js and attaches.

**Routes** (`agents/den_api.py`, mounted by `agents/chat_server.py`):

| Route | Tier | What |
|---|---|---|
| `GET /api/den/health` | list | enabled, holder, whether the tmux server runs, live count, open streams, the pump, the host role. 404 to an unidentified caller |
| `GET /api/den/terms` | list | metadata and status, never content (`?all=1` includes ended terminals) |
| `GET /api/den/terms/{tid}/screen` | content | a `capture-pane` snapshot; `?reader=1` gives joined plain text for a phone |
| `GET /api/den/terms/{tid}/stream` | content | server-sent events: `hello`, `out` (base64 bytes), `repaint`, `status`, `size`, `state`, `end` |
| `POST /api/den/terms` | write | `{recipe, arg?, cwd?, title?, dry_run}` then `{…, confirm_sha256}`. A start without a confirmed plan is 409 |
| `POST /api/den/terms/{tid}/lease` | write | take or release the writer lease; `force` takes it from another device |
| `POST /api/den/terms/{tid}/input` | write + lease | bytes for the program |
| `POST /api/den/terms/{tid}/resize` | write + lease | the writer's size |
| `POST /api/den/terms/{tid}/kill` | write | end the terminal and release its window |
| `GET /vendor/xterm/<file>` | none | the vendored xterm.js files, served only when their sha256 matches `VENDOR.lock` |
| `GET /api/den/opencode` | list | OpenCode's service status (only with `DEN_OPENCODE=true`) |
| `GET/HEAD /api/den/opencode/<path>` | content (`fs/*`: write) | an allowlisted read of OpenCode's v2 API; the password is added on the way up, never forwarded from the caller; no `location`/`directory` query; file reads need a `den` key, stay inside `DEN_WORK_ROOTS` and outside the denied paths (the live checkout, `~/.ssh` and the other credential dirs), and are off while the service runs in `~` itself (docs/BEAST_DEN_OPENCODE.md) |
| `POST/PATCH/DELETE /api/den/opencode/<path>` | write | an allowlisted write; pairing, credentials, config, plugins, PTY and the web UI are 404 and never reach OpenCode ([BEAST_DEN_OPENCODE.md §7](BEAST_DEN_OPENCODE.md#7-the-routes)) |

**Tiers.**

- **List:** an identity as beast-chat reads it (a tailnet login on the unix
  socket, the locality token, a `chat` key) or a key with `den` or
  `den-read`.
- **Content:** a device key with `den` or `den-read` is **required**; a
  tailnet login alone never reads a screen. The key alone (no login) is
  enough: that is the LAN break-glass, where a TCP connection carries no
  login header ([§13](#13-the-offline-matrix)), and the headless client. So
  the key is the one factor for content, and revoking it cuts reads within
  one request.
- **Write:** a key with `den`. Input and resize also need the lease.
- The locality token (`.run/chat-local.token`) passes every tier: a caller
  that can read it is already on the box as the operator.
- Every failure is 404. A POST whose `Origin` is foreign is 404. Keys travel
  only in headers, never in a URL.

**The writer lease.** One writer per terminal, held in beast-chat's memory.
It lapses 120 s after its last input, resize or take. A take by the device
that already holds it (the console renews every 60 s) refreshes the same
lease and keeps its id, so input already in flight is never refused. A
second device gets
409 unless it sends `force`, and the console asks before forcing. Taking the
lease with a size resizes the window to that size, and the answer says so
(`resized`, the old and new size, and a warning): a phone taking control of
a 160-column window shrinks it for everyone. **Observers never resize**:
they fit the window's size into their own view. A beast-chat restart drops
every lease; viewers repaint.

**The input budget** is its own token bucket per device: bursts of 40
posts, 20 posts a second sustained, 64 KiB a second, at most 64 KiB per
post. It is separate from beast-chat's 60 writes a minute, so two minutes of
steady typing never meets a 429. `new`, `lease` and `kill` share a separate
limit of 60 a minute per device. Input to a read-only (`watch-*`) or
eval-flagged terminal is refused at lease and at input, for its whole life,
and the den never answers an OSC 7501 probe in one: the reply is input too.

**The stream.** One pump thread inside beast-chat reads the hub control
client and feeds, per terminal, a 1 MiB in-memory ring, the status parser
and the probe answerer. A subscriber's cursor is `<ring>:<seq>`. A cursor
the ring cannot serve (a restart, lost bytes, a slow subscriber) gets a
**repaint**: a `capture-pane` snapshot, clipped to 512 KiB, with the cursor
position restored, then live `out` frames. No per-subscriber queue can grow:
a subscriber that falls more than a ring behind is repainted, never
buffered. `capture-pane` carries no OSC title, so a title a program set
before you attached shows only when it sets one again. A gap (tmux dropped
output under `pause-after`) gives the ring a new id, so every subscriber,
the caught-up ones included, is repainted rather than handed bytes that
follow the missing ones. Viewer caps: 4 per terminal, 4 per device, 16 in
all. Stream opens and screen reads have their own budget of 120 a minute
per device, apart from the write limit.

**Terminal queries.** The stream carries a program's raw output, and tmux
has already answered every terminal query in it (device attributes, cursor
position, colour queries, focus reports) inside the pane. The console's
xterm.js therefore swallows those queries instead of answering them a second
time, and the console drops anything shaped like a terminal report before it
reaches `/input`. Without that, a writer's xterm.js would type `ESC[?1;2c`
into vim as keystrokes.

**On the phone.** A key bar (Esc, Tab, a sticky Ctrl, ^C, arrows, `/ | ~ -`,
Enter). A compose box that sends one paste (bracketed when the program asked
for bracketed paste), with a "sending…/queued" echo. Reader mode shows the
screen as plain text that wraps. The view blanks when the page is hidden and
repaints on return. Titles render with `textContent`; links open only after
a confirm, and only `http(s)`. "Lock den" forgets the den key on this
device.

**The vendored xterm.js.** `agents/chat_ui/vendor/xterm/` holds
`@xterm/xterm@6.0.0` (`xterm.js`, `xterm.css`, its licence) and
`@xterm/addon-fit@0.11.0` (`addon-fit.js`, its licence), byte for byte from
the npm tarballs, with `VENDOR.lock` recording each tarball's URL, the
registry's integrity, its sha256, and each file's path and sha256. A file
that does not match is not served. The console's `script-src` is the
sha256 of each of its own inline scripts, computed by `chat_server.console_csp`
from the bytes it serves, and never `'unsafe-inline'`. With the den on, the
policy adds `'self'` to `script-src` and `style-src` and nothing else; nothing
is loaded from a CDN. To refresh: download the exact tarball (or restore it
from the ark, [§22](#22-offline-install-tmux-and-xtermjs-from-the-ark)), check its sha512 against the registry's
`dist.integrity`, copy the listed files unchanged, update `VENDOR.lock`, and
run `tests/test_den_api.py` (it re-hashes every file).

**Audit.** `.run/den-audit.jsonl`, 0600, rotated at 50 MB, in beast-chat's
audit schema with a `term` field (`ts`, `login`, `device`, `verified`,
`peer`, `route`, `term`, `outcome`, `ms`). Input is one row per lease per
minute with post, byte and refused counts. An input post refused before a
lease is known (bad base64, too large, an unknown terminal, a missing or
wrong `x-den-lease`) is its own `http_<code>` row, sampled at 60 a minute per
device. Unverified denials are sampled at 60 a minute per peer. The M4
shedder and drain write through the same writer in the same schema, with
`login`, `device` and `route` all `den-shed` or `den-drain`, `outcome` `ok`
or `failed` (a signal that reached nothing), and their own fields beside
(`action`, `level`, `how`, `avail_gib`; `reason`, `mode`, `drained`, `kept`).

## 9. Push

A terminal that **enters** `blocked`, `done`, `error` or `exited` is pushed,
at most once per 30 s per terminal, never on first sight (a beast-chat
restart does not replay history). The title is `den <role> <tid8> <state>`
(the host role and the last 8 characters of the id) and the link opens
`#/den/<tid>`. Never report text, never a terminal title. Terminals lost at
a reboot give **one** push: "N terminal(s) lost".

It goes through beast-chat's existing ntfy path: `DEN_NOTIFY_TOPIC` names a
topic on the same server as `CHAT_NOTIFY_URL`, with the same token file.
On a server locked down to `deny-all`, the den topic needs its own grants
for the chat and phone accounts, by name (no wildcard prefix: topic names
are credentials), or every den push is refused:
[extensions/ntfy/README.md § Locking it down](../extensions/ntfy/README.md#locking-it-down).
`DEN_NOTIFY_TOPIC` is a credential the way the chat topic URL is: conf.sh
hands it to the chat server alone, and with the den on every child's
environment has `*NOTIFY_TOPIC*` removed. Without `CHAT_NOTIFY_URL` or the
topic, den push is off.

With the den on, a finished agent's `done` push from beast-chat also carries
an ntfy action, `view, Continue, <link>/continue`, which opens the session
with the Continue sheet up ([§10](#10-continue-with-a-summary)). With the den
off the push is exactly as before: no `Actions` header.

**iOS (owner decision D7, built).** `DEN_PUSH_IOS=open`, the default: iOS
shows den pushes when the ntfy app is opened, and nothing leaves the box.
`DEN_PUSH_IOS=instant`: after each den push beast-chat itself sends one
empty poll request to `DEN_PUSH_UPSTREAM` (default `https://ntfy.sh`) at the
sha256 of the topic URL, for the den topic only, so iOS wakes at once. That
relay learns that a den message exists, and when: a metadata leak, accepted
only by setting the key. With `OFFLINE=true` or beast-island offline nothing
is sent and iOS falls back to app-open. When the ntfy server's own
`NTFY_UPSTREAM_BASE_URL` is set it already forwards every topic, so the den
sends nothing and doctor warns. Android and desktop receive pushes directly
over the tailnet either way. Details: [BEAST_DEN_OPENCODE.md §9](BEAST_DEN_OPENCODE.md#9-d7-den-push-to-ios-open-or-instant).
Not yet tried on a real iPhone: `instant` delivery, typing in iOS Safari
(IME, dictation) and the compose box.

**OpenCode in service mode** pushes `den <role> opencode <state>` from its
event stream; in terminal mode its states land on the `opencode-service`
terminal and use the push above.

## 10. Continue with a summary

The full description is in [BEAST_CHAT.md, Continue a finished agent](BEAST_CHAT.md#continue-a-finished-agent).
The short form, because it is what makes the T2 harness multi-turn:

- `POST /api/chat/sessions/<id>/continue` on a finished agent session
  (`done`, `failed`, `stopped`, `lost`) starts a **new** agent session
  through the same planning path as the console's **+**: the live
  configuration's model, profile and toolchains; the T2 environment block,
  because the run is fresh; the language pack folded into the one
  `--context-file`.
- Its context is a **chain digest**: for each of up to 8 sessions back, the
  task, the outcome, the files touched and the last 8 steps, newest first,
  at most 64 KiB, secret-scrubbed, deterministic. It reaches the runner as a
  0600 `--context-file` (`continue-<sha24>.txt` in the log directory), never
  on argv, which other accounts on the host can read in `/proc` (mode S adds
  such accounts). The follow-up message itself is still the runner's task
  argument, so it is on argv: `agents/runner.py` is era-locked.
- **It is a summary, not the history.** The model sees the digest and
  re-reads files when it needs them. `runner.py --resume` is not used: it
  rebuilds history lossily, frames the run as interrupted, skips the
  environment block, and `runner.py` is era-locked.
- The chain is recorded as `meta.continued_from`, `chain_root` and
  `chain_turn` on the new session, merged after the runner registers.
- It needs a `chat` key (not `den`), refuses inside an eval environment,
  refuses a running session ("use Send") and a job, and is a dry run first
  with a `confirm_sha256` start.
- It exists only with `BEAST_DEN=true`. With the den off the route is not
  mounted (404 like any unknown path), the identified `/api/chat/health`
  answer has no `continue` field, and the console, which reads that field,
  shows no Continue button.
- `continued_from`, `chain_root` and `chain_turn` are written only by
  Continue. A `meta` sent to `POST /api/chat/sessions` that carries them has
  them stripped, the way `pack` is, so a chain cannot be forged to pull an
  unrelated session's transcript into a digest.

**Where the follow-up runs (D9, built; `agents/chat_continue.py`).**
`DEN_CONTINUE_TARGET=host`, the default, is the behaviour above. `gate` runs
the follow-up on this host's disk against another host's beast-gate, for
example on the rig against spark-1's, to spare the Spark's memory; the
tools then act on **this** host's files. It reads `DEN_CONTINUE_GATE_URL`
(https, or plain http to loopback only, for the `ssh -L` break-glass; no
credentials, query or fragment), `DEN_CONTINUE_GATE_KEY_FILE` (default
`~/.config/openbeast/den-continue-gate.key`: 0600, ours, not a symlink, one
key), `DEN_CONTINUE_MODEL` (optional) and `DEN_CONTINUE_PROFILE` (default
`deepseek-best`; `none` keeps this host's switches). The URL and the model go
on the runner's argv, so the plan's sha256 covers them; the key goes only
into the runner's environment, never argv, the dry run, the ledger or the
audit. The key is a `den-*` device enrolled on the gate's host (in-flight
cap 1). A request may send `target: host|gate`: an unknown one is 400, a
setting that cannot work is 409 naming the setting. The dry run reports
`target`, `target_url` and `target_profile`; the audit row carries `target`.
Not yet: the console offers no target choice, and a change of
`DEN_CONTINUE_PROFILE` between dry run and start is not caught by the
confirm.

## 11. The client CLI

`openbeast-client` (`scripts/client.sh`, Bash 3.2) gains two areas, driven
by `scripts/lib/client_chat.py`:

```bash
openbeast-client chat ls [--rig R] [--state S] [--json]
openbeast-client chat show <session-id> [--rig R]
openbeast-client chat continue <session-id> "next: add a test" [--rig R] [--workdir DIR] [--max-iter N] [--yes | --dry-run]
openbeast-client den ls [--rig R | --all] [--ended] [--json]
openbeast-client den attach <tid> [-r] [--rig R] [--print]
```

- `chat continue` always asks for the dry run first and prints the turn,
  the digest size, the pack and the plan's sha256, then starts **that**
  plan (`confirm_sha256`). Without `--yes` it asks on the terminal; with no
  terminal and no `--yes` it starts nothing.
- `den ls --all` asks every registered rig with that rig's own den key and
  names a rig that refused or did not answer. It lists metadata only; the CLI
  never fetches terminal content.
- `den attach` runs `ssh -t -- <alias> <repo>/scripts/den.sh attach [-r]
  <tid>`. The alias, the remote checkout and the id are each checked before
  they are used; nothing from the network reaches the command line. It uses
  your own ssh configuration; it is the MacBook's path, never the phone's.

**Keys: their own files, never the inference key.** Each rig in the
registry (`~/.config/openbeast/rigs.json`) may name:

| Field | Set with | Holds |
|---|---|---|
| `chat_url` | `rig add <rig> --chat-url URL` (`none` = default) | the rig's beast-chat. Default `https://<host>:8445`. `http://` only for a loopback address (the break-glass forward) |
| `chat_key_file` | `--chat-key-file F` or `--chat-key-stdin` (written to `~/.config/openbeast/rigs/<rig>.chat.key`, 0600) | a device key with the `chat` scope |
| `den_key_file` | `--den-key-file F` or `--den-key-stdin` (`<rig>.den.key`) | a key with `den-read` (or `den`) |
| `ssh` | `--ssh ALIAS` | an alias from `~/.ssh/config` for `den attach` |
| `den_repo` | `--den-repo DIR` | the checkout on the rig holding `scripts/den.sh`, default `openbeast` under the login's home |

A chat or den key equal to the rig's inference key is refused, at `rig add`
and again at use: one stolen file must never carry both inference and a
write scope. Enroll a separate device id for it. Keys are read from their
files and sent only in the `X-OpenBeast-Device-Key` header, never on argv,
never printed. A redirect is never followed. Every 404 is explained in one
line (an unknown id, not authorized, or the feature off on the rig), because
the server cannot say which.

## 12. The device matrix

Owner decision D6, built as `clients.sh --class` ([§4](#4-turning-it-on)):

| Device | Class | Den scope | Console | CLI | Notes |
|---|---|---|---|---|---|
| MacBook | `laptop` | `den` | yes | `openbeast-client den attach`, `chat continue` | ssh to the rig for attach; the break-glass device |
| Personal phone | `phone` | `den`, **expires, 90 days at most** | yes (PWA, key bar, compose, reader) | none | no ssh path with shell rights, by design; the tailnet policy denies it `:22` |
| Mac mini | `server` | `den-read` only, `den` refused | read-only | `den ls --all` | it is the internet-facing host, so it never holds a write key |
| A host's own agents (`den-rig`, …) | none | none (a gate key) | none | none | a `den-*` gate device: `clients.sh enroll` writes `max_inflight: 1` and 30 requests a minute (the gate reads the field, never the name); Continue's `gate` target (D9) |
| Anything else on the tailnet | none | none | list tier at most (an allowed login) | none | `CHAT_OPERATORS` decides which logins may list |

Hosts:

| Host | Stage | Mode | What runs there |
|---|---|---|---|
| MacBook | M1 | O, **local CLI only, never published** | `scripts/den.sh` with the same tmux configuration, for local persistence |
| RTX 5090 rig | M1 CLI, M3 through its beast-chat | O | the default host for OpenCode and heavy terminals |
| spark-1 | M4 | O (D2), after [§17](#17-the-security-bar-before-a-spark) | shells and watchers by default; `DEN_SPARK=true`, `DEN_MAX_AGENT_TERMINALS=1` |
| spark-2 | M4, before spark-1 | O (D2); S is there if the owner wants it | it runs no OpenBeast service today, so a den there is a new resident service. Agents there would reach spark-1's gate through a dedicated restricted `ssh -L`, never the existing model link; that forward is not scripted yet |

There is **no hub and no federation**. Each host enforces its own registry
and its own keys, so a revocation is per host, and the drills are per host.
Each host's console is its own origin (its own `:8445`), so a phone that
uses two hosts installs two home-screen apps.

**More Sparks** (four arrive 2026-12-26; the topology is not decided:
[TODO.md](TODO.md#four-sparks-arriving-2026-12-26-what-is-owed)). The rule,
until host rows are written for them:

- A new Spark gets no den on arrival. Once its group is serving, the den may
  go only on that serving group's head (the Spark beside its command center,
  as spark-1 is for the pair), under the same `DEN_SPARK=true` and
  `DEN_MAX_AGENT_TERMINALS=1`. A new worker gets none; spark-2's row above is
  its own owner decision and does not extend to other workers.
- The security bar of [§17](#17-the-security-bar-before-a-spark) is per host,
  in the order the rig, then each worker that has a den, then each head.
- Each head enforces its own registry and keys, so revocation and the drills
  of [§21](#21-drills) are once per head: list each head's registry
  (`scripts/clients.sh list` on it) when you revoke a device.
- Host rows for the new Sparks are written here once the topology is chosen.

## 13. The offline matrix

| Client | WAN up | WAN down, tailnet peers still up | Tailscale down, or its certificate expired |
|---|---|---|---|
| MacBook | console or CLI | console (direct path) | **Break-glass:** `ssh -L 127.0.0.1:<port>:127.0.0.1:<chat-port> <host-lan-address>`, then `openbeast-client rig add <rig> --chat-url http://127.0.0.1:<port>`. On beast-chat's TCP port the login header is ignored when `CHAT_LOGIN_FROM=unix`, so the device key is what counts. Or `ssh -t <host> 'openbeast/scripts/den.sh attach <tid>'` |
| Phone | console | console, only while its tailnet session and the direct path survive on home Wi-Fi | **No den path.** No phone holds an ssh key with shell rights |
| Mac mini | read-only console | as above | none |

- Doctor reports the den's own rows; the `tailscale serve` certificate for
  `:8445` cannot renew offline, and watching its expiry is a doctor item
  still owed (M3 offline drill).
- tmux and xterm.js install from the ark with the network off
  (`scripts/den/install-deps.sh`, [§22](#22-offline-install-tmux-and-xtermjs-from-the-ark));
  so does herdr-core for the optional backend (`scripts/den/herdr.sh
  install --from <drive>`). OpenCode itself is not in the ark yet.
- Den terminals are interactive, so beast-island does not guard them. A
  shell keeps working offline; a program inside it that needs the internet
  fails the way it would anywhere.
- Push needs the ntfy server on the tailnet; `DEN_PUSH_IOS=instant` sends
  nothing offline, and iOS falls back to app-open ([§9](#9-push)).
- The M4 controls, mode S, the eval lock and the tailnet policy checker use
  no network at all. Continue's `gate` target needs the tailnet to the
  gate's host, or the LAN `ssh -L` forward; with neither, use `target: host`.
- When Tailscale's control plane is down, nodes keep enforcing the last
  policy they received, which is why the policy must be right before the
  den is enabled ([TAILNET_POLICY.md §6](TAILNET_POLICY.md#6-offline)).

## 14. Evals: no contamination

- Den terminals never run eval entry points ([§5](#5-the-local-cli-scriptsdensh)).
  `scripts/job.sh`, with its stdin on `/dev/null`, stays the measured path.
- **The eval interlock (D8, built).** While `OPENBEAST_EVAL` or
  `OPENBEAST_TASK_PATHS` is in beast-chat's environment, or a live
  `eval-arm.lock` exists, agent-type terminals (`opencode`, `cli`,
  `opencode-service`, `opencode-attach`: one list, `den.AGENT_RECIPES`) are
  refused with 409 from the API and the CLI alike, **input to every den
  terminal** (shells too) is refused, and so are a new lease and a resize
  (a lease taken before the arm started cannot keep resizing a window), OpenCode's service will not start in
  service mode, and the OpenCode proxy refuses every write (prompt, shell,
  command) with 409. A new shell still starts, with a warning. Continue
  refuses on the same environment markers **and on a live
  `eval-arm.lock`** (review 2026-12-15; before, it saw only the markers).
- `evals/profile.py` and `evals/campaign.py` hold the lock for the measured
  run (`agents/eval_lock.py`, outside the era hash, which a test pins):
  `<run>/eval-arm.lock` and a host-wide copy under
  `~/.local/state/openbeast/`, so an arm run from a clone is seen too. Each
  holder is a pid plus its start time; a lock whose holders are all gone is
  **stale and ignored**, and the next eval prunes it. A file that is not the
  tooling's JSON (written by hand) counts as live. `--dry-run` writes
  nothing. An ignored SIGHUP (`nohup`) stays ignored for the eval's
  children. `OPENBEAST_EVAL_LOCK=a:b` overrides both paths, `off` writes
  none; `python3 agents/eval_lock.py [--json]` prints the state (`--check`
  exits 4 while it is live: `scripts/update.sh`, `scripts/engine-gate.sh`
  and `scripts/video.sh up` refuse on it), and doctor
  names a live holder (and a stale lock) in its den section. Waiting for
  the lock's flock gives up after 5 s (`FLOCK_TIMEOUT_S`), so a stuck
  process can never block a campaign start (the hold is then a warning).
  A holder record with a pid of 0 or below is never alive (`kill(0, 0)`
  tests a process group and always succeeds).
- **The lock is HOST-LOCAL.** It is a file on the host the eval process
  runs on, and only that host's den reads it. What that leaves open,
  stated plainly:
  - **An arm driven from another host is invisible.** A campaign run from
    the Mac against the Sparks' gate holds the *Mac's* lock; spark-1's den
    sees nothing, takes agent terminals and input, and its OpenCode proxy
    takes writes, all against the measured pair. Until the design below
    exists, the operator's rule stands: nothing on the den of a host an arm
    measures, by hand.
  - **Running sessions keep going.** The lock refuses new agent terminals,
    input and proxy writes. An agent already running in a den terminal, an
    OpenCode session already mid-turn, or a Continue already started is not
    stopped and keeps generating against the endpoint.
  - **Design, owed (docs/TODO.md, "Publish the eval-arm lock to the
    measured host"):** (1) `eval_lock.hold()` takes the arm's target gate
    (`--base-url` / the campaign's endpoint) and, when it is not loopback,
    also writes the holder record to that host: a `POST
    /api/den/eval-lock` on the target's beast-chat with the campaign's own
    device key (a new `eval` scope, enrolled per runner host), renewed every
    60 s and dropped on release; the den treats a record older than 180 s as
    stale, so a dead runner never wedges it. The target's den then reads its
    own lock and the published ones alike. (2) Independently, beast-gate on
    the target refuses requests from `den-*` keys (and the den's Continue
    key) while any lock, local or published, is live: the inference path is
    the one place every den route ends up, so this also stops sessions
    that are already running. (3) A running den agent at lock time is
    reported by doctor and on the arm's start line, never killed by the
    eval.
- Not covered: `evals/run_eval.py` and `evals/benchmark_all.py` run directly
  hold no lock (only `profile.py` and `campaign.py` do), and a local
  `den.sh attach` is a tmux client, not den input, so it stays the operator's
  break-glass during an arm.
- Input to an eval-flagged terminal is refused for its whole life.
- `den-*` gate devices carry `max_inflight: 1` (written by
  `clients.sh enroll`), so a den OpenCode or Continue stream holds at most
  one of the pair's slots (M4). The gate reads the field, never the name.

## 15. The memory budget, and "not a rescue channel"

On a DGX Spark, memguard kills a rank when `MemAvailable` stays under
2.5 GiB for 4 s (`scripts/backends/data/recipe-engines.json`,
`memguard_floor_gib`). The numbers below were first sized on the 1017 era,
when spark-1's lowest reading while serving was about 5.1 GiB (a margin of
about 2.65 GiB). **They are tighter on today's default,**
DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw) on recipe v1.6.1
([SPARK_HYDRA.md](SPARK_HYDRA.md#the-default-deepseek-v41-flash-1214-derisked);
these are the 1214 family's recorded readings, and the v1.6.1 upgrade window
measured no memory cost against v1.5.2): 6.1 to 6.4 GiB available on each Spark after load, 4.66 GiB at the worst
serving point (rank 0, pool 786,432) and 4.96 GiB at worst with vision under
load, and the owner accepts **about 3.5 GiB free per Spark** as the floor for
the 1214 family (2026-12-16). Re-derived against those readings:

- The `DEN_MEM_MAX` formula below gives about 4.66 − 2.5 − 1 ≈ 1.2 GiB at
  the measured worst point, and **nothing at the accepted floor**
  (3.5 − 2.5 − 1 = 0, and below zero once the WebUI's drift is taken off).
- The spawn gate (4.5 GiB) sits only 0.16 GiB under the worst measured
  serving point and 1 GiB above the accepted floor, so near a serving low
  the den refuses new terminals, which is what it is for.
- The shedder's stop line (floor + 1.5 = 4.0 GiB) is about 0.66 GiB under
  the worst measured point.
- At the accepted floor, 3.5 GiB, the shedder's **kill line (floor + 1 =
  3.5 GiB) fires** (it acts at or below the line): every non-pinned den
  terminal would be SIGKILLed whenever 1214 serving sits at the floor the
  owner accepts.

So, until the measured acceptance run below exists: **on spark-1 (and
spark-2) the den stays shells and read-only watchers**, no agent terminals
and no OpenCode service, and the floor + 2 clamp on the spawn gate is not
loosened (it is what keeps the spawn gate above the shedder's stop and kill
lines). An agent that needs the pair's model runs in the rig's den and
reaches the pair through the gate (`DEN_CONTINUE_TARGET=gate`, D9).

**What is built:**

- **One budget, `DEN_MEM_MAX`.** `start.sh` adds it, rounded up to whole
  GiB, to `MEM_RESERVE_GB`, so the stack's own cap on a unified-memory box
  shrinks by the den's budget and the model keeps its reserve. Unset, or the
  den off: no change. The plan's formula for it is `lowest measured
  MemAvailable − memguard floor (2.5) − 1 GiB safety − the WebUI's drift`.
  On spark-1 that was about 0.5 GiB on the 1017 era and is at most about
  1.2 GiB on the 1214 default (none at its accepted floor), which is why
  spark-1 defaults to shells.
- **A spawn gate.** No new terminal while `MemAvailable` is below
  `DEN_SPAWN_FLOOR_GIB` (default 4.5 = the floor + 2 GiB; Linux only). It is
  never lower than the floor + 2: below that it would sit inside the
  shedder's stop and kill lines.
- **A boot gate.** `start.sh` never launches tmux. The den's server starts
  with the first terminal someone asks for. After a reboot the registry's
  `live` entries become `lost`, one push says how many, and nothing is
  respawned.

**Built in M4 (`agents/den_spark.py`, `scripts/den-spark.sh`; every piece
off unless its key or `DEN_SPARK=true` turns it on):**

- **The shedder** (`DEN_SHED`): samples `MemAvailable` every 0.25 s. At the
  floor + 1.5 GiB it SIGSTOPs one terminal per second, agent-type and newest
  first; at the floor + 1 GiB it SIGKILLs every non-pinned terminal; stopped
  ones resume one at a time after 5 s at or above the spawn gate. It uses
  the host's holder (tmux, mode S, herdr). A signal that reaches nothing is
  audited as a failure (`outcome: failed`) and never recorded as done; at
  the kill line the terminal is then ended through its holder. A stop that
  reached nothing moves on to the next terminal in the same step and is
  tried again after 30 s (`STOP_RETRY_S`: each attempt is an audit row and a
  push; memory back at the resume line forgets the failures),
  so one briefly unreadable pid never exempts a terminal from the stop
  level for its whole life. The kill line's margin (floor + 1 GiB) is not a
  setting, and a test keeps it at least 1 GiB above memguard's floor. The
  stopped list is kept in `<den>/shed-stopped.json`: a shedder that leaves
  (beast-chat stops, `--for` ends, SIGTERM) resumes what it froze, and one
  that died hands the list to the next. Mode S terminals cannot be frozen
  (their processes are another account's), only ended at the kill line.
- **Headroom warnings.** `./scripts/den-spark.sh status` (and doctor, with
  `DEN_SPARK` or `DEN_SHED` on) warns when `MemAvailable` now is under the
  spawn gate, and louder at or under the stop or kill line; `den-spark.sh
  budget --low GIB` warns the same way about a measured low. At the 1214
  family's accepted 3.5 GiB floor the warning is the kill line's.
- **Per-terminal scopes** (`DEN_SCOPES`): `den-exec` re-execs each program in
  a `systemd-run --user --scope` under `beast-den.slice`, with `MemoryMax`
  from `DEN_MEM_MAX` and `OOMScoreAdjust=1000`.
- **The server's own unit** (`DEN_SERVER_UNIT`) and **the boot gate**
  (`DEN_BOOT_GATE`), for tmux and herdr-core alike.
- **Drain hooks** in `beast-spark` model switches and `down`, `engine.sh`,
  and `spark-os-update.sh` (`DEN_DRAIN` all, agents or off). A drain resumes a
  stopped terminal before ending it, and stops OpenCode's service-mode unit
  (an agent) too. `beast-spark up` drains only when a unit will stop or
  start (an `up` with the selection already serving alone ends nothing).
  Every Spark, not only the head: each rank that
  `scripts/backends/*/spark-node.sh` launches (every beast-recipe-rendered
  unit, through `spark-cluster.sh start`) drains its own host first
  (`sp_den_drain` in `scripts/backends/lib.sh`). The ranks of Mia's recipe
  units (DeepSeek-V4.1-Flash-1214-DERISKED, DeepSeek-V4.1-Flash-1017,
  GLM-5.3-Flash) start without that hook, so
  `DEN_DRAIN_PEERS=<ssh target> ...` in `~/.config/openbeast/beast-spark.env`
  (empty by default: no ssh) makes `beast-spark` drain those hosts too, over
  ssh with BatchMode, a 5 s ConnectTimeout and no ControlMaster; a peer that
  cannot be reached is a WARNING, never a failed switch.
- **The agent cap** (`DEN_MAX_AGENT_TERMINALS`) and the gate's `den-*`
  in-flight cap ([§14](#14-evals-no-contamination)).

**Still owed:** the measured acceptance run (`MemAvailable` sampled during a
long-needle bench plus one OpenCode build and 3 shells; pass only if
spark-1's lowest `MemAvailable` stays at or above 4.0 GiB and
`memguard.log` gains no line; rig first, then spark-2, then spark-1, never
during an eval arm). No den memory low has been measured on a Spark yet,
and no sampler script for the run is committed (the plan called it
`memsample.sh`); `./scripts/den-spark.sh status` reads `MemAvailable` once.

**Not a rescue channel.** When a Spark's unified memory is exhausted, the
GB10 freezes rather than OOM-killing ([SPARK_HYDRA.md](SPARK_HYDRA.md)). A
den terminal is a process on that same box and freezes with it. Do not plan
to "log in through the den" to fix a Spark under memory pressure; use the
recovery steps in [COMMANDS.md §14](COMMANDS.md#14-emergency-recovery).

## 16. The stack: start, stop, healthcheck, doctor, dashboard

**`start.sh`** does not launch tmux, anywhere. With the den on, after
beast-chat is ready it prints that the den is mounted and that its tmux
server starts with the first terminal. It adds `DEN_MEM_MAX` to the reserve
([§15](#15-the-memory-budget-and-not-a-rescue-channel)).

**`stop.sh`** never ends den terminals: their tmux server is reached by no
pidfile and no path pattern there. With the den on it says so, with the
registry's live count and how to end one. It reads the den's state before
anything is stopped, so the line is true: **on a Linux host where the den's
tmux server was started inside the stack's unit, stopping that unit ends
it**, and `stop.sh` then says that instead. With `DEN_OPENCODE=true` it
also says that it leaves OpenCode's den service alone.

**Linux hosts.** Under `./start.sh -d`, the stack runs as the transient
unit `openbeast-stack`, and a process beast-chat starts inherits that unit.
A den tmux server first started by beast-chat therefore lives inside it, and
`./stop.sh`, `systemctl --user restart openbeast` and every stack restart
end every den terminal. Doctor warns when this is the case. The fix is
`DEN_SERVER_UNIT=true` (M4, on with `DEN_SPARK`): the den then starts its
server with `systemd-run --user --scope --unit=beast-den-tmux
--slice=beast-den.slice`, outside `openbeast-stack`, and if there is no user
bus it starts it plainly and says why. Without the key, start it outside the
stack by hand, from a login shell:

```bash
systemd-run --user --scope --unit=beast-den-tmux ./scripts/den.sh new shell
```

The tmux server forks inside that scope and outlives the command; beast-chat
then finds it running and uses it. Neither has been run on a real systemd
yet: the first run on the rig checks that `systemd-run --user --scope` works
under beast-chat's unit. On macOS the stack is a plain background
process and the tmux server is a daemon of its own, so the question does not
arise.

**`scripts/healthcheck.sh`** prints one `INFO beast-den:` line with the
registry's live count and whether the socket exists, in every mode,
`--restart` included, and a `WARNING` for a den directory the den would
refuse or a server inside the stack unit. It never restarts the den and the
line never changes its exit code: a restarted tmux cannot bring a program
back, so a "repaired" den would only hide what was lost. In mode S its
socket check still reads the mode O path and reports no socket even with the
server up; doctor's mode S row and `/api/den/health` are right (owed).

**`scripts/doctor.sh`** has a `beast-den` section with the den on:

| Row | Pass | Warns when |
|---|---|---|
| beast-chat | | `BEAST_DEN=true` without `BEAST_CHAT=true` |
| tmux | `tmux X.Y at <path>` | no tmux 3.2 or newer (`OPENBEAST_DEN_TMUX` first, then `PATH`, Homebrew, `~/.local/bin`); the fix names `install-deps.sh tmux` |
| den directory | 0700, ours | a symlink, not a directory, another owner, a loose mode |
| registry | live / exited / lost counts | unreadable, not 0600 |
| audit | | `.run/den-audit.jsonl` not 0600 |
| stack unit | | the tmux server runs inside `openbeast-stack` |
| eval lock | | (information) a live eval arm, named, and what the den refuses meanwhile; a stale lock is its own row |
| login header | | `CHAT_LOGIN_FROM` is not `unix` |
| push | | the den topic rides an ntfy upstream while `OFFLINE=true`; `DEN_PUSH_IOS=instant` with the server's own upstream set (`agents/den_push.py doctor`) |
| herdr | the pin, the core | `DEN_BACKEND=herdr` with no pinned binary, a core with machines, `HC_TRANSPORT` set, your own herdr config pointing at the den's core, a checkout under a macOS-protected folder (`agents/den_herdr.py doctor`) |
| mode S | the install, sudoers and unit in place | `DEN_MODE=S` with the install incomplete (`agents/den_isolated.py`) |
| OpenCode | service running | `DEN_OPENCODE=true` with no OpenCode 2, a password file the den would refuse, something else answering on the port or refusing the password, OpenCode's own background service with remote access on (`agents/den_opencode.py doctor`) |
| routes | mounted, live count, server state | the running beast-chat predates `BEAST_DEN=true`; the den reports a problem |

With `TAILNET_POLICY_FILE` set, a separate tailnet-policy section prints
every checker rule as a row, and a failed rule makes doctor exit 1; with the
den on it also warns when Tailscale SSH (`RunSSH`) is on, read from
`tailscale debug prefs` ([TAILNET_POLICY.md §5](TAILNET_POLICY.md#5-doctor)).
Every row is a report; doctor changes nothing. Not yet rows: the M4
shedder alive, scopes in use, the server in its own unit, and the
`tailscale serve` certificate's expiry for `:8445`.

**The dashboard** (`extensions/dashboard`) adds a `beast-den` row to its
service list, with no port of its own ("inside beast-chat"), and
`/api/slot` adds **`services.den`**, a plain bool, the same rule as
`services.instinct`: present only with the den on, `true` when beast-chat is
on and its den health route (`/api/den/health`, asked with beast-chat's
locality token from `<run>/chat-local.token`, as doctor asks it) answers 200
with `"enabled": true`. A beast-chat started before the switch has no den
routes, and reads as `false`. Never a count, a role or an id: the
slot document is unauthenticated ([BEAST_SLOT.md](BEAST_SLOT.md)).

## 17. The security bar before a Spark

All ten gates must pass on a host before the den is enabled there, each with
a test or a doctor check, in the order rig, then spark-2, then spark-1 (with more Sparks: the rig, then each worker, then each head; [§12](#12-the-device-matrix)).

| # | Gate | Where it stands |
|---|---|---|
| 1 | **No new listener.** Routes only inside beast-chat, which runs in socket mode (`CHAT_LOGIN_FROM=unix`); the tmux socket in a 0700 directory; nothing new on `0.0.0.0` | Built and tested; doctor warns on loopback login mode |
| 2 | **The account.** Mode O accepted by the owner (D2), or mode S for model-driven terminals | D2 chose mode O; mode S built and optional ([BEAST_DEN_MODE_S.md](BEAST_DEN_MODE_S.md)) |
| 3 | **Tiers.** List = login or a den key; content = a `den-read`/`den` device key is required (a login alone never reads a screen; the key alone does, for the LAN break-glass and the headless client); write = `den`; every failure 404 | Built and tested |
| 4 | **Revocation**, one step, offline and hot, for reads and writes | Built and tested; the drill on each host is owed ([§21](#21-drills)) |
| 5 | **Audit** with counts only, rotated | Built and tested |
| 6 | **Injection controls.** No model-originated input path; the den CLI off the model's `PATH`; input to eval and watch terminals refused; no eval entry points | Built and tested, except: confirm that `scripts/` is not on the model `bash` tool's `PATH` on each host (`den-exec` removes only `scripts/den`) |
| 7 | **Secrets.** Scrollback in memory only; `OPENBEAST_DEN_TERMINAL` makes key-printing commands refuse; the phone view blanks when hidden | Built for `clients.sh`; `scripts/limits.sh` and any other key-printing command still to do |
| 8 | **Tailnet policy (D5).** Tags; grants for the owner's personal devices only to `:8445`; phones denied `:22`; shared-in nodes denied; Funnel off; Tailscale SSH off on the Sparks | Policy written: template, offline checker, doctor rows ([TAILNET_POLICY.md](TAILNET_POLICY.md)). Owed, by the owner: tag the hosts, paste the policy into the admin console, `tailscale set --ssh=false` on the Sparks if it is on, set `TAILNET_POLICY_FILE` |
| 9 | **Debt paid (D4).** Plaintext gate keys and the WebUI password file shredded; `rig_pull` restricted; `MCPO_ADMIN_KEY` set on spark-1 | D4: the owner's own steps; owed (sudo and live changes), one checklist in [TODO.md "Secrets debt"](TODO.md#secrets-debt-owner-max-sudo) |
| 10 | **Supply chain and offline.** tmux and xterm.js pinned in the ark and installed offline; no auto-update; the LAN break-glass drilled with the WAN unplugged | Pinned and installable offline (`scripts/den/install-deps.sh`, [BEAST_DEN_DEPS.md](BEAST_DEN_DEPS.md)), run on macOS arm64 from the real tarballs; the run on the rig (x86_64) and the Sparks (aarch64) and the drill are owed |

Plus the resource bar of [§15](#15-the-memory-budget-and-not-a-rescue-channel)
(M4, built; its measured acceptance run is owed), and `den-*` gate devices
with an in-flight cap of 1 (built).

## 18. Milestones: what is built, what is not

Every milestone is built and tested off the hosts (macOS, tmux 3.8, real
processes where a test needs them). None has run on the rig or a Spark: the
right-hand column says what each still owes.

| M | Content | State |
|---|---|---|
| **M0** | beast-chat Continue: route, digest, chain meta, console Continue sheet and breadcrumb, ntfy Continue action; D9's `gate` target | **Built**, tests 1–8 of the plan plus unit tests and `tests/test_den_continue_target.py`. Owed: the console's target choice |
| **M1** | `agents/den.py` (tmux holder, registry, hub, control client), `den_status.py`, `scripts/den.sh`, `tmux.conf`, `den-exec` | **Built**; T1–T7 pass on macOS with tmux 3.8. T8 (tmux built from the ark offline) passed on macOS arm64 with `install-deps.sh tmux` (the conformance suite 19/19 against that tmux). Owed: T8 on Linux x86_64 and aarch64 |
| **M2** | `agents/den_api.py`, scoped `device_for`, `den`/`den-read` scopes and expiry, lease, input bucket, stream ring and repaint, xterm.js pane, reader mode, key bar, audit | **Built**; route tests and a headless-Chromium console test. The two-minute typing test is proven with a fake clock and a burst, not over a real link. Owed: the iOS spike on a real phone |
| **M3** | dashboard row, `services.den`, doctor and healthcheck rows, stop/start wording, id-only push, ark entries, this document | **Built**. Owed: the offline drill and the per-platform push acceptance |
| **M4** | Spark enablement: budget, spawn gate, shedder, per-terminal scopes, server in its own unit, boot gate, drain hooks, agent cap, `den-*` in-flight caps | **Built** ([§15](#15-the-memory-budget-and-not-a-rescue-channel)); systemd tested with fakes only. Owed: the measured budget and acceptance run (rig, spark-2, spark-1), the first real `systemd-run --user`, `spark-os-update.sh install-remote` again on each Spark so the root copy has the drain hook, and `DEN_DRAIN_PEERS` in spark-1's `beast-spark.env` once a den runs on a worker Spark (Mia's recipe units start the worker ranks without the per-host hook) |
| **M5** | OpenCode 2's service behind the `den` gate (loopback bind, password in a 0600 file, never `pair --remote` or `serve --service`), status from its event stream, two recipes, the proxy routes | **Built** on a Mac with OpenCode 2.3.2 ([BEAST_DEN_OPENCODE.md](BEAST_DEN_OPENCODE.md)). Owed: OpenCode in the ark, its memory on a Spark, a console view of its own |
| **M6** | Mode S: two accounts, three sudo rules, the nftables fence, the system unit, the root installer | **Built**, installed nowhere; D2 keeps mode O ([BEAST_DEN_MODE_S.md](BEAST_DEN_MODE_S.md)). Owed, if ever installed: the host drills of its §8 (real sudo, `nft`, the unit's fences) |
| **herdr** | herdr-core 0.1.23 as an optional holder (D1's fork): pin, offline install, method allowlist, state shredding, doctor | **Built**; the conformance suite passes against a fake core and, live, against the real core on macOS arm64 ([HERDR_BACKEND.md](HERDR_BACKEND.md)). Owed: a live run on Linux |
| **M7** | `openbeast-client chat ls/show/continue`, `den ls --all/attach`, `client_rigs.py` chat URL and key fields | **Built**, tested under `/bin/bash` 3.2 |

## 19. Owner decisions

All eleven were decided on 2026-12-15. What the code does for each, and
what stays the owner's: the live actions (restarts, sudo, the tailnet, the
hosts).

| D | Decision | What is built | Still owed |
|---|---|---|---|
| D1 | **Build beast-den entirely, and offer herdr as an option** for people whose stack already uses it (a fork: our den, with herdr-core integrated behind it) | the den on tmux (default) and `DEN_BACKEND=herdr` ([HERDR_BACKEND.md](HERDR_BACKEND.md)) | a herdr run on Linux |
| D2 | **Mode O**: den terminals run as the operator account, on every host | mode O; mode S built as an option, installed nowhere | nothing, unless the owner later wants mode S |
| D3 | **Restart later**: beast-chat is not restarted now | nothing is deployed | the beast-chat restart on each host where it runs, at a time the owner picks relative to the eval queue |
| D4 | **The owner pays the debt**: shred the plaintext gate keys and the WebUI password file, restrict `rig_pull`, set `MCPO_ADMIN_KEY` on spark-1 | nothing (sudo and live steps) | all of it (gate 9 of [§17](#17-the-security-bar-before-a-spark)); tracked in [TODO.md "Secrets debt"](TODO.md#secrets-debt-owner-max-sudo) |
| D5 | **The policy is written** | `scripts/tailnet/policy.example.hujson`, `policy-check.py`, doctor rows ([TAILNET_POLICY.md](TAILNET_POLICY.md)) | tag the hosts, apply the policy in the console, Tailscale SSH off on the Sparks, `TAILNET_POLICY_FILE` on the owner's Mac |
| D6 | **Built**: device classes | `clients.sh --class` (laptop, phone or server), `clients.sh class <id>` ([§12](#12-the-device-matrix)) | enrolling the real devices |
| D7 | **Built**: push on app open by default, instant iOS opt-in | `DEN_PUSH_IOS` ([§9](#9-push)) | the acceptance on a real iPhone |
| D8 | **Built**: the eval interlock | `profile.py` and `campaign.py` hold `eval-arm.lock`, outside the era hash ([§14](#14-evals-no-contamination)) | drill 5 on each host |
| D9 | **Built**: Continue from the rig against spark-1's gate | `DEN_CONTINUE_TARGET=gate` ([§10](#10-continue-with-a-summary)) | a `den-rig` key on spark-1 and the rig's conf |
| D10 | **Built**: host software from the ark | `scripts/den/install-deps.sh` ([BEAST_DEN_DEPS.md](BEAST_DEN_DEPS.md)), `scripts/den/herdr.sh install` | running it on the rig and the Sparks |
| D11 | **Built**: OpenCode's service behind the den gate | M5 ([BEAST_DEN_OPENCODE.md](BEAST_DEN_OPENCODE.md)) | turning it on with the restart (D3) |

The questions as they were first put, kept for the record:

- **D1. Build, not adopt.** Confirm beast-den as the direction, with herdr
  frozen at "look again at the four triggers" ([§20](#20-herdr-the-comparison-in-short-and-when-to-look-again)).
- **D2. Operator or isolated on the Sparks.** Run den terminals on spark-1
  as the operator (mode O: the same trust as `chat`, cheap, one ledger), or
  wait for mode S for agent-type terminals. And: may spark-2 host a resident
  OpenBeast service at all? Today it runs none.
- **D3. Live restarts.** Deploying Continue and the den means restarting
  beast-chat on each host where it runs. When, relative to the eval queue.
- **D4. Pay down the debt.** Shred the plaintext gate keys and the WebUI
  password file, restrict `rig_pull`, set the MCPO keys on spark-1. Sudo or
  live changes, tracked as one checklist in
  [TODO.md "Secrets debt"](TODO.md#secrets-debt-owner-max-sudo).
- **D5. A tailnet policy.** Tags, grants, phones denied `:22`, shared-in
  nodes denied. None was documented in the repository.
- **D6. Which devices get `den` and which `den-read`.**
- **D7. iOS push.** Accept the `ntfy.sh` upstream for instant iOS delivery
  (a metadata leak, and no push offline), or keep push on app open only.
- **D8. The eval interlock.** May `evals/campaign.py` and `evals/profile.py`
  write `eval-arm.lock`? An eval-tooling change; confirm the files are
  outside the era hash first (done: `tests/test_eval_lock.py` pins it).
- **D9. Where T2 follow-ups run.** On spark-1, as today, using its memory
  and its disk for tools; or also from the rig against spark-1's gate, with
  tools on the rig's disk, to spare Spark memory.
- **D10. Host software.** Build or install tmux from the ark on the Sparks
  and the rig (a host package change). The vendored xterm.js is the
  repository's first vendored JavaScript.
- **D11. OpenCode service (M5).** Publish OpenCode 2's own service behind
  the `den` gate on the rig and the Sparks. Never with `pair --remote`.

## 20. herdr: the comparison in short, and when to look again

herdr is a terminal-session product: a Rust core (herdr-core) that holds
PTYs, a desktop app, and closed-source phone apps, with agent-to-agent
messaging and an SSH relay. We compared adopting it (A), building our own
(B as first planned, B′ as revised) and a hybrid on herdr-core (C), against
21 adversarial reviews. The record, with citations, is
[reviews/HERDR_VS_BEAST_DEN-2026-12-15.md](reviews/HERDR_VS_BEAST_DEN-2026-12-15.md).

Weighted totals out of 10: **B′ (this) 6.95**, B as first written 4.80,
the hybrid 4.65, adoption 4.00. The reasons, briefly:

- the headline scenario, T2 sessions on the Sparks from any device, was
  already beast-chat; the missing piece was a follow-up after a run ends,
  which Continue adds on the one ledger;
- tmux already solves the hard part of live terminals (read-only viewers, a
  server-side screen, raw bytes for status, nothing on disk);
- herdr-core has no authorization of its own, hands models cross-host exec,
  types a child's output into its parent's terminal across machines, writes
  unencrypted screen snapshots at handover, ships a closed phone app, and is
  moving to a bundled cloud network, so pinning a release is a fork on day
  one with no proven offline rebuild.

**Look again only when all four hold:**

1. the network (iroh, Herdr Cloud) becomes an optional cargo feature in a
   release;
2. a per-client authorization tier exists, at least read-only;
3. linux-aarch64 is in upstream CI;
4. the phone app's source, or its storage behaviour, is published.

**Since D1 (2026-12-15)** it is in, as an option rather than an adoption:
`DEN_BACKEND=herdr` puts the den's terminals in a pinned herdr-core 0.1.23
behind `den.Holder`, passing `tests/test_den_holder_conformance.py`, with
the den's own authorization, audit and tiers in front of it; machines added
to the core are refused, and its state is shredded on stop. The four
triggers above still decide whether it could ever be more than that.
[HERDR_BACKEND.md](HERDR_BACKEND.md) is the runbook.

## 21. Drills

Each drill is per host, run by the owner when the host is enabled. None has
been run on a live host. Record each result with its date in this section.

1. **Revocation.** With a terminal streaming on the phone: on the host,
   `./scripts/clients.sh revoke <phone-id>`. Expect the stream to end with
   `end` (unauthorized) within its recheck interval, the next screen read
   404, and the next input 404. Repeat with the WAN unplugged. Then
   `unrevoke` and confirm the phone needs nothing else.
2. **Break-glass.** WAN unplugged, Tailscale stopped on the MacBook: the
   `ssh -L` of [§13](#13-the-offline-matrix), then
   `openbeast-client den ls --rig <rig>` and `openbeast-client chat ls`.
   Expect both to answer with the device keys and no login.
3. **Reboot.** Two live terminals, reboot the host. Expect, after beast-chat
   is up: both `lost` in `den.sh ls --all`, one push "2 terminal(s) lost",
   no respawn, and `start.sh`'s output naming no tmux.
4. **Stop.** On a Linux host, start the den's server outside the stack
   ([§16](#16-the-stack-start-stop-healthcheck-doctor-dashboard)), then
   `./stop.sh && ./start.sh -d`. Expect the terminals alive and attachable
   afterwards, and `stop.sh` to have said it left them alone.
5. **Eval interlock.** While a real arm runs (`profile.py` or `campaign.py`
   holding the lock; `python3 agents/eval_lock.py` says live), a new
   `opencode` terminal from the console is 409, input to an existing shell
   is 409, and a new shell starts with a warning. After the arm ends, all
   three work again with no step in between.
6. **Probe.** In a den terminal, `printf '\033]7501;?\033\\'` with beast-chat
   running answers with the fixed reply; with beast-chat stopped and no
   `den.sh watch`, nothing answers. (On the herdr backend herdr-core answers
   either way; [§7](#7-status-what-a-program-reports).)
7. **Memory (M4, Sparks only).** The measured acceptance of [§15](#15-the-memory-budget-and-not-a-rescue-channel).
8. **Drain.** One shell and one pinned shell live; run a model switch with
   `beast-spark`. Expect the unpinned one ended with `drained: <reason>`,
   the pinned one alive, and a `den-drain` audit row.
9. **Tailnet policy.** From the phone, `:22` on each host is refused and
   `:8445` answers; from a device outside the owner's, nothing answers.
   `./scripts/doctor.sh` with `TAILNET_POLICY_FILE` set shows no failed rule.

Mode S and the herdr backend have drills of their own:
[BEAST_DEN_MODE_S.md §8](BEAST_DEN_MODE_S.md#8-drills-on-the-host) and
[HERDR_BACKEND.md](HERDR_BACKEND.md).

## 22. Offline install: tmux and xterm.js from the ark

The ark catalog (`agents/ark/catalog.toml`, [BEAST_ARK.md](BEAST_ARK.md))
pins:

| Entry | Version | Artifact | Pin |
|---|---|---|---|
| `tmux` | 3.8 | the source release from GitHub | sha256 from GitHub's release-asset digest; git commit of the tag |
| `libevent` | 2.1.13 | the source release from GitHub | the same |
| `ncurses` | 6.6 | the GNU source tarball | trust on first use (GNU publishes a gpg `.sig` only; `fetch --allow-unverified`). The entry notes Homebrew's pin as a cross-check; `scripts/den/deps.lock.json` uses that pin, checked against the real tarball |
| `xterm-js` | 6.0.0 | the npm tarball of `@xterm/xterm` | its sha256 and the registry's sha512 integrity, the same values as `VENDOR.lock` |
| `xterm-addon-fit` | 0.11.0 | the npm tarball of `@xterm/addon-fit` | the same |
| `herdr-core` | 0.1.23 | release binaries for linux-aarch64, linux-x86_64, darwin-arm64 (only for `DEN_BACKEND=herdr`) | tarball and binary sha256, `update = "manual"` |

Online, once: `./scripts/ark.sh fetch --to DIR` fills a drive with them.
With no network, one command builds tmux into your home
([BEAST_DEN_DEPS.md](BEAST_DEN_DEPS.md) is the runbook):

```bash
./scripts/den/install-deps.sh verify --from DIR    # hashes only, against deps.lock.json and the drive's ark.lock
./scripts/den/install-deps.sh plan   --from DIR    # prints the build, runs nothing
./scripts/den/install-deps.sh tmux   --from DIR    # libevent + ncurses (static) + tmux 3.8, links ~/.local/bin/tmux
./scripts/den/install-deps.sh xterm  --from DIR    # re-derives the vendored xterm.js and compares (--write restores)
./scripts/den/herdr.sh install --from DIR --run    # only for DEN_BACKEND=herdr
```

Every tarball is checked before it is opened; extraction refuses absolute
paths, `..`, links leaving the tree and device files; the build strips
proxies and stray compiler flags; the result must say `tmux 3.8` and pass a
smoke test on a private socket before it is linked. It needs `cc` and `make`,
no sudo and no `pkg-config`. It was run on macOS arm64 (the den's conformance
suite passed against the result, 19/19); not yet on the rig or a Spark. On
macOS it works around a real SDK bug (`pipe2` declared by a newer SDK than
the running system, which crashed tmux).

The den finds `~/.local/bin/tmux` with no setting. `OPENBEAST_DEN_TMUX` also
names a binary, but it is an environment variable of the process that runs
the den (beast-chat, `den.sh`), not an `openbeast.conf` key: `conf.sh` does
not export it, so written into the conf it never reaches a beast-chat started
by `start.sh` or the stack unit. The link is the step to use. On the Mac,
Homebrew's tmux works (`/opt/homebrew/bin/tmux` is found without settings).
The den needs 3.2 or newer and checks the version itself. Nothing in the den
updates itself. Inside den terminals on the Sparks, whether the system
terminfo has `tmux-256color` is unchecked; BEAST_DEN_DEPS.md names the
`TERMINFO_DIRS` fix.

## 23. Files and settings

| Path | What |
|---|---|
| `agents/den.py` | the holder, the registry, recipes, the local CLI's implementation |
| `agents/den_status.py` | the status parser and model |
| `agents/den_api.py` | the routes, tiers, lease, bucket, stream, push, audit |
| `agents/chat_continue.py` | Continue's chain digest |
| `agents/chat_ui/vendor/xterm/` | the vendored xterm.js and `VENDOR.lock` |
| `scripts/den.sh`, `scripts/den/tmux.conf`, `scripts/den/den-exec` | the local CLI, the tmux configuration, the program wrapper |
| `scripts/lib/den_report.sh` | the read-only facts doctor, healthcheck and stop print |
| `scripts/lib/client_chat.py` | `openbeast-client chat` and `den` |
| `<run>/den/` (0700) | `tmux.sock`, `terms.json` (0600), `.terms.lock`, `.watch.lock`, `socket-path` when the socket fell back |
| `<run>/den-recipes.json` (0600) | the `cli` allowlist |
| `<run>/den-audit.jsonl` (0600) | the audit |
| `<run>/den-notify-state.json` | the push rate state |
| `<run>/eval-arm.lock`, `~/.local/state/openbeast/eval-arm.lock` | the eval interlock marker (`agents/eval_lock.py`) |
| `agents/den_spark.py`, `scripts/den-spark.sh`, `scripts/den/systemd/*.in` | M4: gates, shedder, scopes, drain, the den's user units |
| `<run>/den/shed-stopped.json`, `<run>/den/pins.json` | the terminals the shedder froze; the pinned terminals |
| `agents/den_opencode.py`, `scripts/den/opencode-serve`, `agents/den_push.py` | M5 and D7 ([BEAST_DEN_OPENCODE.md](BEAST_DEN_OPENCODE.md)) |
| `agents/den_isolated.py`, `scripts/den/setup-isolated.sh`, `scripts/den/isolated/*.in` | mode S ([BEAST_DEN_MODE_S.md](BEAST_DEN_MODE_S.md)) |
| `agents/den_herdr.py`, `scripts/den/herdr.sh`, `scripts/den/herdr-config.toml` | the herdr-core backend ([HERDR_BACKEND.md](HERDR_BACKEND.md)) |
| `scripts/den/install-deps.sh`, `scripts/den/install_deps.py`, `scripts/den/deps.lock.json` | offline tmux and xterm.js ([BEAST_DEN_DEPS.md](BEAST_DEN_DEPS.md)) |
| `scripts/tailnet/policy-check.py`, `scripts/tailnet/policy.example.hujson`, `scripts/lib/tailnet_policy.sh` | the tailnet policy ([TAILNET_POLICY.md](TAILNET_POLICY.md)) |
| `agents/eval_lock.py` | the eval-arm lock that `evals/profile.py` and `evals/campaign.py` hold (D8) |
| `agents/edge.py` (`device_max_inflight`), `scripts/clients.sh` (`--class`, `class`, `--max-inflight`, `max-inflight`) | the `den-*` in-flight cap and the device classes (M4, D6) |
| `.run/den/opencode.password` (0600) | OpenCode's service password, generated on first use (M5) |

`<run>` is `.run/` in the checkout. Environment overrides, mainly for tests
and unusual layouts: `OPENBEAST_RUN_DIR`, `OPENBEAST_DEN_DIR`,
`OPENBEAST_DEN_TMUX` (the tmux binary), `OPENBEAST_CONF` (which
`openbeast.conf` to read), `OPENBEAST_REPO_DIR`. `agents/den.py` reads its
conf keys from `OPENBEAST_<KEY>`, then the plain environment name, then
`openbeast.conf`, the same precedence as `conf.sh`; `conf.sh` exports the
plain names when the den is on (the M4, D9, mode S keys are read by the
Python modules themselves and not exported). Every key is documented in
`openbeast.conf.example` and linted by `conf.sh` ([§4](#4-turning-it-on) lists
them). Test and drill seams: `OPENBEAST_DEN_MEMINFO`, `OPENBEAST_DEN_UPTIME`
(M4), `OPENBEAST_EVAL_LOCK` (D8), `OPENBEAST_DEN_OPENCODE_BIN` (M5).

## 24. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `den.sh: beast-den is off` (exit 3) | `BEAST_DEN` is not `true` in the environment or `openbeast.conf` |
| No ⌨ button in the console | the running beast-chat predates `BEAST_DEN=true` (restart it), or this device has no identity the list tier accepts |
| Every den route is 404 | the key lacks `den`/`den-read`, is revoked or expired, or the den is off on that host. `clients.sh show <id>` names the scopes and their expiry |
| `tmux >= 3.2 not found` | install or build tmux and link it to `~/.local/bin/tmux` ([§22](#22-offline-install-tmux-and-xtermjs-from-the-ark)); `OPENBEAST_DEN_TMUX` works only in the environment of the process that runs the den |
| `<dir> is owned by uid N` / `is not a plain directory` | the den directory was replaced; remove it and let the den recreate it (0700) |
| A phone view is tiny or cut | observers never resize; use reader mode, or take control (that resizes for everyone, and says so) |
| Input refused | the terminal is `watch-*` or eval-flagged (for its whole life), another device holds the lease, or an eval arm is running (`python3 agents/eval_lock.py`) |
| 409 on a new OpenCode terminal | an eval arm is running (environment markers or a live `eval-arm.lock`), memory is below the spawn floor, or `DEN_MAX_AGENT_TERMINALS` is reached |
| A new terminal refused right after boot | `DEN_BOOT_GATE`: the server waits `DEN_BOOT_GRACE_S` after boot and for `DEN_BOOT_READY_URL`; `./scripts/den-spark.sh boot-gate` says why |
| A terminal frozen (no output, no input) | the shedder stopped it under memory pressure; it resumes after 5 s above the spawn gate. `./scripts/den-spark.sh status`; pin what must never be shed |
| `DEN_BACKEND=herdr` refuses to start | the binary is not the pinned one, the core has machines added, or the socket directory is wrong: `./scripts/den/herdr.sh check` |
| herdr terminals hang at start on macOS | the checkout is under a privacy-protected folder (`~/Documents`, `~/Desktop`, `~/Downloads`, iCloud): herdr-core runs outside the terminal app's grant; doctor says so ([HERDR_BACKEND.md §9](HERDR_BACKEND.md#9-macos)) |
| Old terminals missing from the list after a backend or mode switch | each backend sees its own; `den.sh ls --all` lists them and `den.sh kill <tid>` ends them through their holder |
| Terminals gone after `./stop.sh` on Linux | the tmux server was inside `openbeast-stack` ([§16](#16-the-stack-start-stop-healthcheck-doctor-dashboard)) |
| A title set before attach is missing | `capture-pane` carries no OSC title; it shows when the program sets one again |
| No push | `CHAT_NOTIFY_URL` or `DEN_NOTIFY_TOPIC` unset; or the state is not one that pushes; or iOS with `DEN_PUSH_IOS=open` (opening the app shows it), or `instant` while offline |
| `/api/den/opencode/...` is 404 | `DEN_OPENCODE` is off, the path is not on the allowlist, or the key lacks the tier; 503 means the service is down, 502 that it refused the password |

## 25. Tests

| File | Covers |
|---|---|
| `tests/test_chat_continue.py` | Continue: the plan's acceptance tests, the digest, chain walking, refusals, audit |
| `tests/test_den_status.py` | OSC 7501 fixtures, OSC 9/777/99, BEL, split-sequence fuzz |
| `tests/test_den_holder_conformance.py` | the `Holder` suite against real tmux, a fake herdr-core, and (with `OPENBEAST_TEST_HERDR_LIVE=1`) the real one; skips loudly without tmux |
| `tests/test_den_holder_conformance_s.py` | the same suite against mode S's holder through a fake sudo |
| `tests/test_den_registry.py` | ids, reconcile, lost after a restart, pruning |
| `tests/test_den_api.py` | off by default, tiers and 404s, revocation and expiry, lease, bucket, stream, repaint, push, audit, vendor hashes, a real-tmux end-to-end |
| `tests/test_den_console_browser.py` | the console in headless Chromium against a real beast-chat and tmux (skips without a browser) |
| `tests/test_den_sh.sh` | `den.sh` and `den-exec` |
| `tests/test_den_conf.sh` | the conf keys and their lint |
| `tests/test_den_ops.sh` | `den_report.sh`, doctor, healthcheck, stop, start's reserve |
| `tests/test_client_chat.py` | `openbeast-client chat` and `den` under `/bin/bash` |
| `tests/test_beast_slot.py` | `services.den` |
| `tests/test_clients.sh` | the `den` scopes, expiry, refusal inside a den terminal, device classes, `max-inflight` |
| `tests/test_den_spark.py`, `tests/test_den_m4_gate.py` | M4: thresholds, gates, shedder, scopes, server unit, boot gate, drain, units, the gate's `den-*` cap |
| `tests/test_den_continue_target.py` | D9: Continue's `gate` target, the key never on argv, the conf.sh profile table |
| `tests/test_den_opencode.py`, `tests/test_den_push.py`, `tests/test_den_m5.sh` | M5 and D7: the wrapper, the allowlist, the proxy, status, units, the iOS poll |
| `tests/test_den_mode_s.py` | mode S: the installer's renders (sudoers through `visudo -c`), the holder, the path rules |
| `tests/test_eval_lock.py`, `tests/test_den_eval_interlock.py` | D8: the lock's lifetime, stale handling, signals, outside the era hash; what the den refuses under it |
| `tests/test_den_herdr.py`, `tests/test_den_herdr_sh.sh` | the herdr backend: the pin, the client allowlist, the hello check, shredding, `herdr.sh` |
| `tests/test_den_install_deps.py` | D10: verification before opening, safe extraction, the build plan (a real build is opt-in) |
| `tests/test_tailnet_policy.py`, `tests/test_tailnet_policy.sh` | D5: every checker rule, the template, doctor's rows |
| `tests/test_den_docs.py` | this page and the map link every companion page; no built milestone is marked unbuilt |

All of them are in `tests/run_tests.sh` (the shell suites by name, the
Python ones through the full pytest run).
