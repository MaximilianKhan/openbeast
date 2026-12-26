# beast-den on herdr-core: the optional backend

**State on 2026-12-15.** Built and tested off the Sparks, merged to
main with the rest of the den (PR #440, 2026-12-15; built on
`feat/den-herdr`). **Off by default**: tmux holds the den's terminals unless
`DEN_BACKEND=herdr` is set. Deployed nowhere. The holder conformance suite
passes against a fake herdr-core on every run and against the real pinned
herdr-core 0.1.23 on a Mac when asked to (`OPENBEAST_TEST_HERDR_LIVE=1`,
[§12](#12-tests)).

This is the owner's decision D1 of 2026-12-15: build beast-den entirely,
**and** let people who already live in herdr choose it as the holder.
beast-den stays the product; herdr-core becomes one of two engines under it.
The design record for the den itself is [BEAST_DEN.md](BEAST_DEN.md); the
comparison that chose tmux as the default is
[reviews/HERDR_VS_BEAST_DEN-2026-12-15.md](reviews/HERDR_VS_BEAST_DEN-2026-12-15.md).

Contents:
[1. The choice](#1-the-choice) ·
[2. What stays the same](#2-what-stays-the-same) ·
[3. What is different](#3-what-is-different) ·
[4. Threats and what the den does about each](#4-threats-and-what-the-den-does-about-each) ·
[5. Turning it on](#5-turning-it-on) ·
[6. Offline install from the ark](#6-offline-install-from-the-ark) ·
[7. Switching back](#7-switching-back) ·
[8. Using the herdr apps yourself](#8-using-the-herdr-apps-yourself) ·
[9. macOS](#9-macos) ·
[10. The pin and bumps](#10-the-pin-and-bumps) ·
[11. Doctor](#11-doctor) ·
[12. Tests](#12-tests) ·
[13. Files and settings](#13-files-and-settings) ·
[14. What is not done](#14-what-is-not-done)

---

## 1. The choice

| | tmux (default) | herdr-core (optional) |
|---|---|---|
| Who it suits | everyone; nothing else to learn | operators who already run herdr on their machines and want the den's terminals held by the same runtime |
| Licence, age | ISC, 15+ years | Apache-2.0, about 8 weeks old, one main maintainer |
| Platforms the den uses | every host (built from the ark) | linux-aarch64 (the Sparks, **not tested in upstream CI**), linux-x86_64, macOS arm64 |
| Status from programs (OSC 7501) | the den parses the raw bytes; the den answers the probe | the den parses the bytes; **herdr-core answers the probe itself** ([§3](#3-what-is-different)) |
| Scrollback | in tmux's memory only | in the core's memory, plus screens it saves to its state directory at handover (kept on tmpfs, [§4](#4-threats-and-what-the-den-does-about-each)) |
| Supply chain | source tarball, sha256 in the ark, built offline | release binary, sha256 over HTTPS only (upstream signs nothing), re-pinned per binary here |
| A terminal survives | beast-chat and stack restarts, not a reboot | the same, and also a core restart (its holder process keeps the programs) |
| Local attach | `den.sh attach` runs tmux; detach with the prefix then `d` | `den.sh attach` runs `herdr-core attach`; detach with `ctrl+\` |
| Snapshot fidelity | colours and attributes (`capture-pane -e`) | plain text (`terminal.read`); the live stream keeps colours |

Pick herdr only if the second column's benefits matter to you. The den's
security bar ([BEAST_DEN.md §17](BEAST_DEN.md#17-the-security-bar-before-a-spark))
is the same either way, and nothing here lowers it.

## 2. What stays the same

Everything the den is sits **in front of** herdr-core, unchanged:

- recipes resolved on the host, `dry_run` + `confirm_sha256`;
- the registry (`terms.json`), its ids, `lost` and `exited`, no respawn;
- scopes (`den`, `den-read`), the 404 rule, the writer lease, the input
  token bucket, the audit with counts only;
- eval refusals, read-only `watch-*` terminals, `OPENBEAST_DEN_TERMINAL`;
- `den-exec` starts every program, with the same environment scrub, now
  also removing `HC_*` and `HERDR_*` (herdr sets `HC_TERMINAL_ID`,
  `HC_TERMINAL_SOCKET` and `HC_SCOPE` in each terminal, which would hand a
  program the den core's socket and an identity there);
- the routes, the console, push, Continue.

herdr-core is a **holder only**: it owns the PTYs. It is never on the
network, never reachable by a client the den did not authorize, and never
asked to do anything beyond ten JSON-RPC methods.

## 3. What is different

Three behaviours of herdr-core change what the den sees. Each is pinned by a
test.

1. **The probe answer.** herdr-core is itself an OSC 7501 terminal: it
   answers a program's `ESC ] 7501 ; ? ST` in every terminal, watcher or
   not, with
   `ESC ] 7501 ; ? : states=idle,working,done,blocked,error : kinds=permission,question,auth ESC \`
   (observed against 0.1.23). The den therefore never adds its own reply on
   this backend (`HerdrHolder.answers_probes`; `den.py` watch and the
   `den_api` pump check it), so a program gets exactly one answer. The
   tmux rule "no watcher, no answer" does not hold on herdr: the core reads
   the status even when no den watcher runs. In read-only and eval-flagged
   terminals the core also answers; those run `tail`, which ignores its
   input.
2. **First paint.** Every observer attach starts with a rendered first paint
   (the screen as the core's ghostty model holds it), then the program's raw
   bytes. The holder reports each (re)attach as a gap, so the den's ring
   repaints and its status parser resets, exactly as after a tmux gap. The
   paint replays the latest status report, so the parser is right again at
   once.
3. **Input and resize ride an attach.** herdr's `terminal.send` pastes text
   and presses Enter, and `terminal.keys` takes key names; neither writes
   exact bytes. The holder writes input as DATA frames on a **passive**
   (`resumed`) leader attach per terminal, at the terminal's current size,
   so typing never changes the size, and a resize is a RESIZE frame on that
   same attach, applied before the call returns. herdr gives control of the
   grid to whoever typed or resized last: a person attached with
   `den.sh attach` at another size and a phone typing through the den trade
   the size, the same trade the den's lease already makes explicit
   ([BEAST_DEN.md §8](BEAST_DEN.md#8-the-console-and-the-routes)).

## 4. Threats and what the den does about each

From the herdr research (r1 core, r4 security, p1 adopt, p3 hybrid). Every
control is in `agents/den_herdr.py` and has a test in
`tests/test_den_herdr.py` unless noted.

| herdr-core's risk | Control |
|---|---|
| **No authorization at all**: "anyone who can connect to its API can run commands" (its `docs/security.md`) | The core runs on its own session (`HC_SESSION=den`) with `HC_SOCKET` in `<run>/den/herdr/` (0700, ours, checked before every connect) or, when that path is too long, a 0700 directory under `/tmp/openbeast-den-<uid>/`. Only beast-chat and `den.sh` talk to it, behind the den's scopes, lease and audit. Residual (as with tmux in mode O): any process of the operator's own account can reach the socket |
| **A TCP transport** (`HC_TRANSPORT=tcp`, loopback with an HMAC secret, on master after 0.1.23) | 0.1.23 has none. `HC_TRANSPORT` is never passed to the core; doctor warns when it is set anywhere in your environment or shell files |
| **Cross-host exec, send and file** (`hc exec --on`, `hc file write --on`, `machine.*`) | A client-side allowlist: the den sends only `hello`, `server.status`, `server.stop`, `terminal.run/list/get/kill/rm/read/attach`. Everything else (`machine.*`, `file.*`, `machine.exec`, `terminal.send/keys/put*`, `doc.*`, `events.subscribe`, `templates.list`, `server.restart`) is refused before a byte is written. A den core that has machines added is refused at `start` and `spawn`, and doctor warns. The fake core's call log proves only allowlisted methods arrive |
| **Child output auto-typed into the parent** (notes, `<hc from=…>` tags, unescaped) | Every `terminal.run` carries `no_parent: true` and `no_notify: true`, never `caller` or `on`; the committed config sets `notes = false` (`scripts/den/herdr-config.toml`). The den has no parent terminals at all |
| **Unencrypted screen snapshots on disk** (written at every holder handover; the state directory holds screens, history, records) | `XDG_STATE_HOME` is a 0700 directory on tmpfs on Linux (`$XDG_RUNTIME_DIR`, else `/dev/shm`; checked against the mount table). `restore_screen = false`, `history_mb = 2`. `stop_server` and `herdr.sh shred --run` overwrite every file with zeros and remove the tree; shredding is refused while a core answers. macOS has no tmpfs: the state sits in `<run>/den/herdr/state` (0700) and doctor says so |
| **The cloud/relay network** (Herdr Cloud, iroh QUIC, public relays; on master, very likely in the next release) | The pinned 0.1.23 binaries carry none of its markers (`iroh::`, `iroh-relay`, `cloud.herdr.dev`, the relay hosts, `telemetry.herdr.dev`, `herdr-invite/`), checked on all three at pin time and each time the den starts a new core (a core already running is not re-scanned). `hello` must list exactly the 36 methods of 0.1.23's released API: a core offering `network.*`, `login`, `invite`, `join` or any other new method is refused |
| **A core already running on the den socket that is not the pinned binary** (a version string is what any program can claim in its `hello`) | Every new connection, the reader and the writer alike, asks the kernel who is at the other end (`SO_PEERCRED` on Linux, `LOCAL_PEERPID`/`LOCAL_PEERCRED` on macOS), refuses a peer of another uid, and hashes that process's executable (`/proc/<pid>/exe` on Linux, the mapped file itself; `proc_pidpath` on macOS) against the pins. A mismatch, or a peer it cannot identify, is refused before any call (review 2026-12-15; before, a running core was trusted on its `hello` alone). On macOS the path is re-read, so a binary swapped on disk after the core started is judged by the new file: the 0700 install directory is the fence there |
| **Self-update and remote install** (`hc update`, `machine add --install` download from releases.herdr.dev) | `HERDR_RELEASES_URL=http://127.0.0.1:9/` in the core's environment: any update attempt fails at once, offline. The binary lives in `~/.local/opt/herdr-core-<version>/`, found only there or at `DEN_HERDR_BIN`, never by a PATH lookup (a user's own herdr install updates itself). Only a binary whose sha256 is pinned runs |
| **Unsigned releases** (sha256 in a manifest fetched over the same HTTPS) | The tarball hashes are in the ark catalog and in `agents/den_herdr.py` (a test checks they agree), and each **unpacked binary** has its own pin. The install never trusts a manifest at install time |
| **The login environment** (the core captures your login shell's environment for its terminals) | `den-exec` still removes every `OPENBEAST_*`, `HC_*`, `HERDR_*` and secret-named variable before a program starts |
| **A young project, one maintainer, aarch64 untested upstream** | Pinned, `update = "manual"` in the ark, a bump is a review ([§10](#10-the-pin-and-bumps)). tmux stays the default and the way back |

## 5. Turning it on

1. Put the release tarball for each platform on the ark drive (online, once):
   `./scripts/ark.sh fetch herdr-core`.
2. On the host, offline: `./scripts/den/herdr.sh install --from <drive>` to
   see the plan, then the same with `--run`
   ([§6](#6-offline-install-from-the-ark)).
3. In `openbeast.conf`: `DEN_BACKEND=herdr`.
4. `./scripts/den/herdr.sh check` must report no `WARN`.
5. Restart beast-chat when the owner allows (D3). `den.sh` picks the
   backend up at once.

Terminals started under tmux stay in tmux, untouched; the registry marks
them `lost` once the den reads its epoch from herdr, because a backend sees
only its own terminals. Switch when no terminal you care about runs.

## 6. Offline install from the ark

```bash
./scripts/den/herdr.sh install --from /Volumes/ARK            # dry run: verify and plan
./scripts/den/herdr.sh install --from /Volumes/ARK --run      # unpack
./scripts/den/herdr.sh install --from ./herdr-core-linux-aarch64.tar.gz --run
```

`--from` takes the drive (it looks in
`files/herdr-core/0.1.23/<platform>/`) or the tarball itself. The script:

1. checks the tarball's sha256 against the pin, refusing any other bytes;
2. unpacks **only** `herdr-core`, `LICENSE` and `THIRD-PARTY-NOTICES`
   (regular files only; links refused; the macOS `Herdr Core.app` is left
   out) into a temporary directory beside the destination;
3. checks the unpacked binary's own sha256 and scans it for network code;
4. moves it into `~/.local/opt/herdr-core-0.1.23/` (or `--prefix`).

It never downloads, never runs the binary, never runs upstream's
`install.sh`, `hc update` or `hc machine add`. It refuses as root and inside
a den terminal. On a host with no ark drive, copy the one tarball over
however you like; the hash check is the same.

The other commands: `check [--json]`, `status [--json]`,
`shred [--run]`, `scan <file>` (sha256, pin, network markers of any binary
or tarball, for a bump), `pin`.

## 7. Switching back

`DEN_BACKEND=tmux` (or remove the line), then restart beast-chat. Nothing
is ended by the switch: herdr's terminals keep running in their core until
you stop it. Each registry entry names the backend that holds it
(`holder`), so after the switch they stay `live` in `den.sh ls` (the tmux
holder cannot see them, which does not mean they ended) and `den.sh kill
<tid>` ends each through herdr whatever `DEN_BACKEND` says now; the same
holds for tmux terminals after a switch to herdr, and across `DEN_MODE`. To
end them and erase the core's state:

```bash
./scripts/den.sh ls                            # what is still there
./scripts/den.sh kill <tid>                    # each one you want gone
./scripts/den/herdr.sh shred --run             # after the core is stopped
```

The core stops with `herdr-core server stop` run with the den's environment
(`HC_SOCKET=<run>/den/herdr/h.sock HC_SESSION=den`), or by the holder's
`stop_server` in a Python shell. `rm -rf ~/.local/opt/herdr-core-0.1.23`
removes the binary.

## 8. Using the herdr apps yourself

You may keep using the Herdr desktop app, the phone app and `hc` for your
own work on the same machines. They coexist with the den because they
never meet it:

- **They use a different core.** The apps reach a machine by running
  `herdr-core connect` over ssh, which talks to the **default** session's
  socket (`$XDG_RUNTIME_DIR/herdr-core/default.sock` or under
  `~/.local/state/herdr-core/`). The den's core is session `den` on a socket
  inside `<run>/den/herdr/`, with its own state and config directories. The
  apps cannot see den terminals, and the den never lists yours.
- **Never point a herdr client at the den's core.** herdr has no
  authorization: a phone that reached the den's socket would type into den
  terminals with no `den` scope, no lease, no audit, no revocation, and the
  den's whole trust statement ([BEAST_DEN.md §2](BEAST_DEN.md#2-the-trust-statement))
  would be gone. Concretely, never set `HC_SOCKET` to the den's socket or
  `HC_SESSION=den` in a shell start-up file, `~/.ssh/environment` or your
  own `~/.config/herdr-core/config.toml` (`socket =`), and never add a den
  host to herdr as a machine with `--session den` (herdr's `machine.add`
  takes a session). Doctor warns on each of these except the last, which
  lives inside your own core's state where the den does not look.
- **The phone's ssh key is a full shell.** The herdr phone app holds an ssh
  key (or rides Tailscale SSH) that is a login as you on every machine you
  add. That is herdr's model, outside the den, and on a DGX Spark it is
  root ([BEAST_DEN.md §2](BEAST_DEN.md#2-the-trust-statement)). The den's
  tailnet policy (owner decision D5) denies phones port 22 on the Sparks; use the beast-chat console's
  den pane from the phone instead, which carries a revocable, scoped key.
- **Keep your own herdr quiet on a den host.** Doctor warns when the
  desktop app's telemetry is on (`"telemetry": false` in
  `~/.config/herdr-app/settings.json`, or `HERDR_TELEMETRY=0`), when the
  Herdr TUI's `[update] version_check` or `manifest_check` is on (the
  second applies remote screen-detection rules), when your own
  `herdr-core` config names a `cloud_url`, and when your own
  `~/.local/bin/herdr-core` carries the network code. Never `hc login` or
  `hc join` on a den host.

## 9. macOS

- The core runs as a one-shot launchd job (herdr's own design, so it
  outlives the terminal app). That job is **outside the terminal app's
  privacy grant**: if the den's checkout sits under `~/Documents`,
  `~/Desktop`, `~/Downloads` or iCloud Drive, the core cannot open
  `scripts/den/den-exec` and every den terminal hangs at start (found in
  the live run on 2026-12-15). Doctor warns. Use a checkout elsewhere (the
  usual `~/openbeast` is fine) or the tmux backend.
- There is no tmpfs, so the core's state is on disk, 0700, and shredded
  when the den's core stops.

## 10. The pin and bumps

| What | Pin |
|---|---|
| version | 0.1.23 (2026-12-01), protocol generation 1, the latest release on 2026-12-15 |
| source | tag `v0.1.23` = `d21484342a1431b018f41e753b328ad049983649` |
| tarballs | linux-aarch64 `7ea2d4a3…483d`, linux-x86_64 `c2779a18…066d`, macos-aarch64 `42627cb9…6d09` (full hashes in `agents/den_herdr.py` and `agents/ark/catalog.toml`) |
| binaries | linux-aarch64 `87417ce9…3054`, linux-x86_64 `10efdba0…eebee`, macos-aarch64 `afd6f11c…f66d` |

A bump is a security review, never `ark update`:

1. `./scripts/den/herdr.sh scan <new binary>` and read the markers; a
   build with the network code is not adopted;
2. diff its `released.openrpc.json` against 0.1.23's method list
   (`RELEASED_METHODS`); any new method is reviewed before it is added;
3. add the new hashes to `HERDR_PINS` and the ark catalog (one test checks
   they agree);
4. run `tests/test_den_herdr.py` and the conformance suite with
   `OPENBEAST_TEST_HERDR_LIVE=1` on a Mac and on linux-aarch64 (upstream
   does not test aarch64).

## 11. Doctor

`./scripts/doctor.sh` (with `BEAST_DEN=true`) and `./scripts/den/herdr.sh
check` print the same rows. With `DEN_BACKEND=herdr`: the binary matches
its pin and carries no network code; the socket directory is 0700 and ours;
the state goes to tmpfs (Linux) or is on disk (macOS, info); the checkout is
not under a macOS privacy folder; the den's config is the committed one;
the core answers and has no machines. Whatever the backend: anything that
points a herdr client at the den's core, `HC_TRANSPORT`, your own app's
telemetry and updates, your TUI's phone-home checks, a `cloud_url`, your
own herdr-core with the network code. Doctor only reads: it creates no
directory and starts no core.

## 12. Tests

| File | What |
|---|---|
| `tests/test_den_holder_conformance.py` | the Holder contract, each test for `tmux`, `herdr-fake` (always) and `herdr-live` (the real pinned binary; skipped with the reason unless it is installed and `OPENBEAST_TEST_HERDR_LIVE=1`): spawn without a shell, environment scrub (no `HC_*`), exact bytes in and out, resize, events with contiguous offsets, exit status kept, kill, epoch lifecycle, close never ends a terminal, a terminal outliving its starter's process group, OSC 7501 status through the den's watcher, exactly one probe answer |
| `tests/test_den_herdr.py` | frames, the allowlist and the hello check, the binary pin and network scan, paths and modes, tmpfs detection, the committed config, the core's environment, what every run carries, only allowlisted methods reaching the core, refusal of a core with machines, of a network-era core and of another version, shredding, labels, input never resizing, the backend switch, doctor's rows, the offline install |
| `tests/test_den_herdr_sh.sh` | `herdr.sh` (static checks, dry runs, refusals), `den-exec` dropping `HC_*`/`HERDR_*`, the conf keys and their lint, the doctor wiring |
| `tests/fixtures/herdr/fake_herdr_core.py` | the fake core: herdr's framed JSON-RPC over a unix socket, real PTYs, a first paint, the 7501 probe answer, saved screens at stop, a call log |

The live run on 2026-12-15 (macOS arm64, herdr-core 0.1.23 from the pinned
tarball, a throwaway den dir; the core was stopped and its state shredded at
the end): 15 of 15 holder tests pass, after two findings that this document
records (the core's own probe answer, [§3](#3-what-is-different); the macOS
privacy folder, [§9](#9-macos)).

## 13. Files and settings

| Setting | Default | What |
|---|---|---|
| `DEN_BACKEND` | `tmux` | `tmux` or `herdr`; anything else is refused and linted |
| `DEN_HERDR_BIN` | `~/.local/opt/herdr-core-0.1.23/herdr-core` | the pinned binary; only a pinned sha256 runs |
| `DEN_HERDR_STATE_DIR` | tmpfs on Linux, `<run>/den/herdr/state` on macOS | where the core's state goes |

Each has an `OPENBEAST_` environment override, as every den key does.

| Path | What |
|---|---|
| `agents/den_herdr.py` | the holder, the pin, the checks, the installer and the CLI |
| `scripts/den/herdr.sh` | the CLI wrapper (Bash 3.2) |
| `scripts/den/herdr-config.toml` | the den core's committed config |
| `<run>/den/herdr/` | 0700: `h.sock` (and holder sockets), `config/`, `data/`, `state/` on macOS, `socket-path` when the socket fell back to `/tmp` |
| `$XDG_RUNTIME_DIR/openbeast-den-herdr-<hash>/` | Linux: the core's state on tmpfs |

## 14. What is not done

- **No live run on Linux.** The live suite ran on macOS arm64 only. Run it on
  the rig (x86_64) and on a Spark (aarch64, untested upstream) before
  `DEN_BACKEND=herdr` is used there; both are live hosts and owner decision
  D3.
- **systemd --user on Linux.** herdr-core starts its core with
  `systemd-run --user`, which needs a user session bus and, to survive
  logout, `loginctl enable-linger`. Whether a core started from beast-chat's
  unit lands outside the stack's cgroup (so `stop.sh` does not end it, the
  question doctor already asks of tmux) is unverified.
- **M4 on herdr.** The boot gate (`DEN_BOOT_GATE`) and the server's own
  unit (`DEN_SERVER_UNIT`) apply to herdr-core's start as to tmux's
  (`HerdrHolder.start` calls `den_spark.server_start_prefix`); per-terminal
  scopes come from `den-exec`, which every herdr terminal runs through. The
  shedder reads pids from herdr's listing and, at the kill line, ends a
  terminal through `terminal.kill` when a signal reaches nothing. None of it
  has run on a Spark with herdr yet.
- **No reader mode with colours.** `snapshot` is herdr's plain text; the
  live stream is unaffected.
- **Mode S** (isolated accounts) is built on tmux only; `DEN_MODE=S` with
  `DEN_BACKEND=herdr` is refused ([BEAST_DEN_MODE_S.md](BEAST_DEN_MODE_S.md)).
