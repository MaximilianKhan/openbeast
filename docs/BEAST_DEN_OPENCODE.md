# beast-den M5: OpenCode's own service behind the den gate

**State on 2026-12-15.** Built and tested on a Mac (OpenCode 2.3.2, tmux 3.8),
merged to main with the den (PR #440, 2026-12-15; built on `feat/den-m5`). **Off by default** (`DEN_OPENCODE=false`), and it
needs `BEAST_DEN=true` as well. **Deployed nowhere**: turning it on is a
beast-chat restart (owner decision D3). Owner decision D11 asked for it.
The den itself is in [BEAST_DEN.md](BEAST_DEN.md).

This page also documents **D7, the iOS push choice** ([§9](#9-d7-den-push-to-ios-open-or-instant)),
because it was built in the same branch.

## 1. What it is

OpenCode 2 has a server of its own, `opencode serve`: one process that keeps
OpenCode's sessions and serves its TUI, its web UI and its HTTP API, and that
outlives every client. A session started from the MacBook can be picked up
from the phone, because it lives in the server, not in the TUI.

M5 runs that server **for the den**:

- **On loopback only.** `opencode serve --hostname 127.0.0.1 --port 49380`.
  Nothing new listens on the tailnet or the LAN. Other devices reach it
  through beast-chat's den routes, `/api/den/opencode/...`, with the den's
  keys and its tiers, its 404 rule, its audit and its rate limits.
- **With a password in a 0600 file.** `.run/den/opencode.password`,
  generated on first use (256 bits), inside the den's 0700 directory. The
  wrapper `scripts/den/opencode-serve` reads it and hands it to OpenCode as
  `OPENCODE_PASSWORD`, never on a command line. The proxy adds it to each
  request on the way in; no client ever sees it. **It goes only to this
  account's own listener:** before the first credentialed request (and at
  most every 5 s after), the den checks that every process listening on
  `127.0.0.1:<port>` runs as the operator (`/proc/net/tcp` on Linux, `lsof`
  on macOS) and otherwise sends nothing, so another local user who binds the
  port while the service is down never receives the password. A failed
  connection and the end of any event stream drop the cached answer, so
  the first request after the service dies checks again instead of
  trusting the last 5 s (review C02-6, 2026-12-25).
- **Out of every child's environment, not out of the account's reach.**
  The wrapper starts `opencode serve --stdio` (review 2026-12-15). In that
  mode OpenCode 2.3.2 reads `OPENCODE_PASSWORD` and then deletes it (and
  `OPENCODE_SERVER_PASSWORD`) from its own environment, so the agent's shell
  tool, its PTYs and every program they start no longer inherit it. With
  plain `serve` they did: `env` in an agent's shell printed it, and a
  prompt-injected agent could call `127.0.0.1:<port>` itself and approve its
  own permission requests, past the den's tiers, the eval lock and the
  audit. **What stays open:** the agent runs as the operator, and the
  operator's account can read the 0600 file and the server's start
  environment (`ps eww <pid>` on macOS, `/proc/<pid>/environ` on Linux).
  OpenCode 2.3.2 takes its password from the environment only (no file, no
  descriptor; its `service.json` password is read only by `serve
  --service`, which the den never runs). Closing it needs OpenCode under
  another account; mode S does not run OpenCode today. `den.sh opencode
  doctor` (and `scripts/doctor.sh`) warns about it on every run. Until then:
  keep OpenCode's `bash` and `external_directory` permissions on `ask`, and
  leave `DEN_OPENCODE=false` where it is not needed.
- **Never `opencode pair --remote`, never `serve --service`.** The wrapper
  accepts exactly two command shapes and refuses everything else
  ([§4](#4-the-wrapper)).
- **Status from its event stream.** A watcher inside beast-chat reads
  OpenCode's `GET /api/event` and sets the den status: a permission request or
  a question is `blocked`, a running turn is `working`, a finished turn is
  `done`, a failed one is `error` ([§6](#6-status-from-the-event-stream)).
  Pushes are id-only, through the den's own push path.

It is **OpenCode's own harness, not the T2 harness**. A T2 follow-up is still
Continue in beast-chat ([BEAST_DEN.md §10](BEAST_DEN.md#10-continue-with-a-summary)).

## 2. Turning it on

```bash
# openbeast.conf
BEAST_CHAT=true
BEAST_DEN=true
DEN_OPENCODE=true
#DEN_OPENCODE_PORT=49380      # loopback port; OpenCode's own service uses 49374
#DEN_OPENCODE_MODE=terminal   # or: service
```

| Key | Default | What it does |
|---|---|---|
| `DEN_OPENCODE` | `false` | The switch. Off: no `/api/den/opencode` route, no `opencode-service` or `opencode-attach` recipe, `den.sh opencode` exits 3, beast-chat never imports `agents/den_opencode.py` |
| `DEN_OPENCODE_PORT` | `49380` | The loopback port, 1024 to 65535. Linted |
| `DEN_OPENCODE_MODE` | `terminal` | `terminal`: a den terminal holds the server. `service`: a user unit of its own ([§5](#5-service-mode)). Linted |

`conf.sh` exports the three only with `BEAST_DEN=true`. Then restart
beast-chat (D3). OpenCode itself must be installed on the host (Homebrew,
npm, or OpenCode's own installer; `OPENBEAST_DEN_OPENCODE_BIN` names a binary
in the environment of the process that runs the den).

```bash
./scripts/den.sh opencode start            # terminal mode: prints the terminal id
./scripts/den.sh opencode status           # up/down, password enforced, terminal
./scripts/den.sh opencode stop
./scripts/den.sh opencode doctor           # the rows doctor.sh prints
./scripts/den.sh opencode unit [--install] # service mode: the user unit
./scripts/den.sh opencode password-path    # where the password is; never prints it
./scripts/den.sh opencode events [--for S] # the status changes, live
```

The same refusals as `den.sh`: exit 3 when off, 2 as root or inside a den
terminal.

## 3. The recipes

| Recipe | Runs | Rules |
|---|---|---|
| `opencode-service` | `opencode-serve serve <pwfile> <opencode> serve --hostname 127.0.0.1 --port N` | Terminal mode only. One per host (a second is refused, naming the first). Refused when the port is in use. `cwd` under `DEN_WORK_ROOTS`, never the live checkout. Generates the password on first use |
| `opencode-attach` | `opencode-serve attach <pwfile> <opencode> --server http://127.0.0.1:N <dir>` | OpenCode's TUI in a den terminal, attached to the server. Refused when nothing listens on the port. Same directory rule |

Both are agent-type recipes: refused (409) while an eval runs, like
`opencode` and `cli`. Both go through the console's dry run and
`confirm_sha256`; the plan carries the password file's **path**, never its
content. **On the phone, `opencode-attach` is the way in today**: the
console's xterm pane shows the TUI, and the session it shows lives in the
server, so closing the pane loses nothing.

## 4. The wrapper

`scripts/den/opencode-serve` (Bash 3.2) accepts exactly:

```text
opencode-serve serve  <pwfile> <opencode> serve --hostname 127.0.0.1 --port <N>
opencode-serve attach <pwfile> <opencode> --server http://127.0.0.1:<N> <absolute dir>
```

The serve shape execs `<opencode> serve --stdio --hostname 127.0.0.1 --port
<N>` (§1: the password leaves OpenCode's environment once read). `--stdio`
ends the server when its stdin ends, so the wrapper gives it a FIFO of its
own, made in a fresh 0700 directory, opened read-write (it never reaches end
of file) and unlinked at once: nothing else can write to it, and no process
is left behind. The server's first line is then `{"url":"http://127.0.0.1:<N>"}`
instead of `server listening on ...`. Ctrl-C in the den terminal still stops
it (the terminal stays its controlling terminal).

Anything else exits 64 and runs nothing: another host (`0.0.0.0`, a tailnet
or LAN address), `--service`, `pair`, `--cors`, an extra flag, a relative
binary. The password file must be a regular file (not a link), owned by this
account, with no group or other bits, holding at least 16 characters.
Before the exec it unsets `TMUX`, every `OPENBEAST_*` but
`OPENBEAST_DEN_TERMINAL`, every `*_KEY`, `*_TOKEN`, `*_SECRET`,
`*_PASSWORD`, `*_PASSWD` and the notify settings, then sets
`OPENCODE_PASSWORD`, `OPENCODE_DISABLE_AUTOUPDATE=1` and
`OPENCODE_DISABLE_MODELS_FETCH=1`.

**The relay, checked.** OpenCode's remote access (`opencode pair --remote`)
goes through the public OpenTunnel relay (`opentunnel.xyz`). On OpenCode
2.3.2, with `remote` set in OpenCode's own `service.json` and all egress
pointed at a local listener that records connection attempts:
`opencode serve --service` dialled `CONNECT opentunnel.xyz:443` within a
second; `opencode serve` without `--service` made **no connection at all**.
`tests/test_den_opencode.py::test_real_opencode_password_and_no_relay_egress`
repeats that check through the wrapper on any host with OpenCode installed.
Doctor still warns when OpenCode's *own* background service has `remote`
configured, because `opencode service start` would use it.

## 5. Service mode

Neither M5 recipe is offered with `DEN_MODE=S` (isolated accounts): the
wrapper and the password file belong to the operator, so the isolated
account could not start them. `den.sh new opencode-service` there is refused
with that reason ([BEAST_DEN_MODE_S.md §9](BEAST_DEN_MODE_S.md)).

`DEN_OPENCODE_MODE=service` runs the same wrapper as a user unit of its own,
outside the stack, so no stack restart touches it:

- Linux: `~/.config/systemd/user/beast-den-opencode.service`, started with
  `systemctl --user start beast-den-opencode.service`;
- macOS: `~/Library/LaunchAgents/local.openbeast.den-opencode.plist`
  (`RunAtLoad` false, `KeepAlive` false), started with `launchctl bootstrap
  gui/<uid> <plist>` (an already-loaded label, exit 5 or 37, is fine once
  `launchctl print` shows it), then `launchctl kickstart
  gui/<uid>/local.openbeast.den-opencode` (no `-k`: a running service is
  left alone), then a wait of up to 15 s for the port to answer; nothing
  listening is exit 1 and names `.run/den/opencode-service.log`. Until
  2026-12-25 start ran only `bootstrap`, which loads a `RunAtLoad`-false job
  but never runs it, so service mode on macOS exited 0 with nothing
  listening (review U005-2). Until 2026-12-15 it carried `KeepAlive` with
  `SuccessfulExit` false, which made launchd restart it after any non-zero
  exit, an OOM or memguard kill included, without the eval-lock check.

`./scripts/den.sh opencode unit` prints it; `--install` writes it (0600) and
the password file, and **starts nothing**. `den.sh opencode start|stop` then
call `systemctl --user` or `launchctl`. The unit's environment is `HOME`, a
`PATH` without `scripts/den`, the locale and the XDG directories, nothing
else. In service mode the status has no terminal to sit on, so it is pushed
as `den <role> opencode <state>` and shown by `GET /api/den/opencode`.

The Linux unit sits under the den's M4 controls like a den terminal:
`Slice=beast-den.slice`, `MemoryHigh`/`MemoryMax`/`MemorySwapMax=0` from
`DEN_MEM_MAX` (render the unit again after changing it),
`OOMScoreAdjust=1000`, and `Restart=no`, so a memguard or OOM kill is final
(on macOS too: no `KeepAlive`). Every value the unit writes has `%` doubled
(and `$` on `ExecStart=`), and a value holding a line break is refused, so
an environment value can never add a setting of its own.
It has no `[Install]` section: it never starts at boot, only through
`den.sh opencode start`, which an eval arm's lock refuses. A drain
(`den-spark.sh drain`, model switches, `beast-spark down`, OS updates) stops
it whenever `DEN_DRAIN` is not `off`.

## 6. Status from the event stream

Inside beast-chat, a watcher thread (started with the den's pump) connects
to `http://127.0.0.1:N/api/event` with the password, reads the server-sent
events, and maps them to den_status records under `opencode/<session>`:

| OpenCode event | Den status |
|---|---|
| `session.status` busy or retry, `session.execution.started` | `working` |
| `session.status` idle or `session.idle` after working, `session.execution.succeeded` | `done` |
| `session.execution.failed` | `error` |
| `permission.asked` | `blocked` (permission) until `permission.replied` |
| `form.created` | `blocked` (question) until `form.replied` or `form.cancelled` |
| `session.execution.interrupted`, `session.deleted` | the session's records cleared |

On every (re)connect it clears what it knew and seeds from
`GET /api/permission/request` and `GET /api/form`, so a permission that was
asked while beast-chat was down still shows as `blocked`. When the stream
drops, the records are cleared; it reconnects with backoff (1 s to 30 s).
**No text is kept**: not the message, not the tool input, not the
permission's resources, not a form's title. In terminal mode the status lands
on the `opencode-service` terminal, so the den list shows it and the den's
push rules apply (`den <role> <tid8> blocked`).

Event names are OpenCode 2.3.2's (from its `/openapi.json`). An event the
watcher does not know changes nothing.

## 7. The routes

Mounted by `agents/den_api.py` only with `DEN_OPENCODE=true`:

| Route | Tier | What |
|---|---|---|
| `GET /api/den/opencode` | list | mode, port, listening, password enforced, events connected, merged state, the service terminal |
| `GET /api/den/opencode/<path>` | content (`den` or `den-read`) | an allowlisted OpenCode read |
| `POST`/`PATCH`/`DELETE /api/den/opencode/<path>` | write (`den`, same origin) | an allowlisted OpenCode write |

The allowlist (`agents/den_opencode.py`, `READ_ROUTES` and `WRITE_ROUTES`):

- **reads:** `api/event` (streamed), `api/info`, `api/location`,
  `api/agent`, `api/command`, `api/model`, `api/project`, `api/skill`,
  `api/worktree`, `api/vcs/...`, `api/permission/request`, `api/form`,
  `api/session`, `api/session/<id>[/context|diff|form|inbox|message|permission[/<id>]]`;
- **file reads, in the write tier** (a `den` key and a same-origin request,
  never `den-read`): `api/fs/list`, `api/fs/find`, `api/fs/read/<path>`.
  They are GETs, count against the read budget and pass during an eval arm,
  but every file and directory they name, symlinks resolved, must lie under
  `DEN_WORK_ROOTS` and outside the denied paths (403 otherwise): the den's
  own state (`.run/den`) and the run dir, the live checkout (its
  `openbeast.conf`), OpenCode's own config dir, and `~/.ssh`, `~/.gnupg`,
  `~/.config/openbeast`, `~/.openbeast-client`, `~/.config/gh`, `~/.netrc`,
  `~/.aws`, `~/.docker`. While the service runs in the home directory
  itself (the default in mode O, where `DEN_WORK_ROOTS` defaults to `~`)
  every file route is 403: start it in a work directory and set
  `DEN_WORK_ROOTS` to one; doctor warns while the roots include `~`. Until
  2026-12-25 only the den's state and run dir were denied, so with the
  default roots a `den` key could read the account's keys (review C02-3; a
  `den` key can open a shell anyway, so this narrows the proxy, not the
  key). Relative paths resolve in the service's own directory,
  read from its `GET /api/location`; a caller cannot choose another one.
  Before 2026-12-15 they were in the read tier, so the internet-facing
  headless client's `den-read` key could read any file of the account;
- **writes:** create a session; prompt, command, interrupt, compact, fork,
  agent, model, background, view, shell on a session; reply to a permission
  or a form; revert stage, commit and clear; edit or delete a session, an
  inbox item, a form.

**Everything else is 404 and never reaches OpenCode**, among them
`/api/pair` and `/auth/connect/*` (pairing), `/api/credential`,
`/api/integration`, `/api/config`, `/api/plugin`, `/api/debug`, `/api/rpc`,
every PTY `connect` and `connect-token`, OpenCode's web UI at `/`, any path
with an empty, `.` or `..` segment, and any percent-encoded path. Methods
other than GET, HEAD, POST, PATCH and DELETE are 404.

What crosses: the method, the path, a query string, a body of at most
1 MiB, and only `Content-Type`, `Accept` and `Last-Event-ID`. **The query**
may hold only the parameters the published routes take (`QUERY_NAMES`:
`limit`, `cursor`, `search`, `path`, `types` and the like), at most 32, and
is forwarded re-encoded from what was checked. Above all `location`,
`location[directory]` (in any spelling, `location%5Bdirectory%5D` too),
`directory`, `project` and `subpath` are refused with 400: OpenCode 2.3.2
honours `location[directory]` from the query on every route that takes it
(checked: `GET /api/fs/read/x?location%5Bdirectory%5D=/` reads `/x`, and
`api/vcs/diff` diffs any repository), which walked straight out of
`DEN_WORK_ROOTS`. **A write's body** must be JSON, and a top-level
`location`, `directory`, `workspace` or `worktree` is refused with 400: a
session runs in the service's own directory. A read takes no body. The caller's own `Authorization`, cookies, login headers and
`Origin` are never forwarded; the den's Basic password is added. On the way
back only `Content-Type`, `Cache-Control`, `ETag` and `Last-Modified` pass, so
no `Set-Cookie` and no `WWW-Authenticate` (a browser never prompts). The
content type passes only when it is `application/json`,
`text/event-stream` or `text/plain`; anything else becomes
`application/octet-stream`, and a file read is always
`application/octet-stream` with `Content-Disposition: attachment`. Every
answer carries `X-Content-Type-Options: nosniff` and
`Content-Security-Policy: default-src 'none'; sandbox`, so nothing OpenCode
returns (an HTML or SVG file from the work tree, say) can run script on
beast-chat's origin. A 401
from OpenCode becomes 502 ("refused the den's password"), a dead service
503. Event streams: at most 2 per device and 8 in all; each re-checks the
caller's authorization every few seconds and ends on revocation. A stream's
slot and upstream connection are freed twice over, by the generator and by
the response's background task, so a client that leaves before the first
byte cannot leak the slot and wedge its device at 429 (review U005-3). Reads count
against the den's read budget, writes against its write budget; every call
is audited in `.run/den-audit.jsonl` by rule name and upstream status, never
by body.

There is **no new listener**. OpenCode's own web UI is not published (its
absolute asset paths do not survive a prefix). The phone uses the den
console's terminal pane with `opencode-attach`, or OpenCode's API through
these routes.

## 8. Offline

Everything here works with the WAN unplugged: the server binds loopback,
the password is a local file, the proxy is beast-chat, the watcher is
loopback, and the wrapper turns off OpenCode's auto-update and its models.dev
fetch. What does not work offline is whatever the operator's OpenCode
provider needs: point it at the local gate (it normally is). Install OpenCode
from a local copy (`npm` cache or a release binary on the ark drive); the ark
does not pin OpenCode yet (owed).

## 9. D7: den push to iOS, open or instant

| `DEN_PUSH_IOS` | What happens |
|---|---|
| `open` (default) | Den pushes go to the den topic on your ntfy server as before. Android and desktop get them at once over the tailnet; **iOS shows them when the ntfy app is opened**. Nothing leaves the box |
| `instant` | After each accepted den push, beast-chat sends the relay (`DEN_PUSH_UPSTREAM`, default `https://ntfy.sh`) **one poll request**: `POST <relay>/<sha256 of "<NTFY_BASE_URL>/<topic>">`, an empty body and `X-Poll-ID: <message id>`. The phone wakes and fetches the message from your server over the tailnet |

`instant` is **a metadata leak**: the relay learns that a den message exists,
when, and a stable hash of the topic URL. The role, the terminal id and the
state never go to it, nor the title, the link or any token. **No push leaves
the box offline**: with `OFFLINE=true`, or while beast-island reports the
internet gone, no poll request is sent and iOS falls back to app-open. It
needs `NTFY_BASE_URL`, the URL the phone subscribed with, because the hash
must match the one the ntfy app computes. A redirect from the relay is never
followed.

It is per topic: the chat topic is not relayed. The ntfy server's own
`NTFY_UPSTREAM_BASE_URL` is **server-wide** and forwards every topic, the
den's included, whatever `DEN_PUSH_IOS` says; when it is set, beast-chat
sends nothing itself and doctor warns that the den topic rides it. To relay
only the den topic, unset `NTFY_UPSTREAM_BASE_URL` and set
`DEN_PUSH_IOS=instant`.

Lint warns on an unknown value, on `instant` without `NTFY_BASE_URL`, on
`instant` with `OFFLINE=true`, and on a relay that is not an `https` origin.
Doctor's `beast-den` section prints the choice in force.

## 10. Doctor, stop, start

- **doctor** (`beast-den` section): the iOS push row always (with a den
  topic), and with `DEN_OPENCODE=true` the OpenCode rows: the binary, the
  password file's mode, whether the service is up with the password
  enforced (or refusing the den's password, or something else on the port
  answering without one), OpenCode's own service having `remote` configured,
  service mode without a unit, and **always a warning** that OpenCode's
  agents run as this account and can read the den's OpenCode password
  (§1). Report only.
- **stop.sh** leaves the service alone and says so (it is a den terminal or
  its own unit).
- **start.sh** starts nothing for it: the boot gate of the den holds.

## 11. Files and tests

| Path | What |
|---|---|
| `agents/den_opencode.py` | config, password, plans, the event watcher, the proxy, units, doctor rows, the CLI |
| `agents/den_push.py` | D7: the iOS choice, the poll request, doctor rows |
| `scripts/den/opencode-serve` | the wrapper |
| `.run/den/opencode.password` (0600) | the password |
| `tests/test_den_opencode.py` | off by default, password, wrapper shapes, recipes, the allowlist, tiers through beast-chat, password injection, status mapping and push, units, and the real-OpenCode check (skips loudly without OpenCode) |
| `tests/test_den_push.py` | D7: default, instant, offline, no double relay, validation, wiring |
| `tests/test_den_m5.sh` | the conf keys, lint, `den.sh opencode` refusals, Bash 3.2 |
| `tests/test_den_ops.sh` | doctor's M5 and D7 rows, stop's line |

## 12. Still owed

- The console has no OpenCode view of its own; the phone uses
  `opencode-attach` in the terminal pane, or the API.
- `opencode --server` from a laptop through `/api/den/opencode` (the TUI
  sends Basic auth, not a den key) is not wired; use `openbeast-client den
  attach` to the `opencode-attach` terminal over ssh.
- The ark does not pin OpenCode; an offline install is manual.
- Per-terminal memory scopes (M4, built) apply to it like any den terminal;
  `bun`'s footprint on a Spark under them is not measured yet.
- The event names are OpenCode 2.3.2's; a later OpenCode that renames them
  degrades to "no status", never to a wrong one.
- Push acceptance on a real iPhone (D7 `instant`) is not run.
