# beast-den mode S: isolated terminals (optional)

**State on 2026-12-15.** Built and tested off the hosts (milestone M6), merged
to main with the den (PR #440, 2026-12-15; built on `feat/den-m6`). **Optional and off**: the den runs in mode O (the
operator account) unless `DEN_MODE=S` is set, and mode S does nothing until
root has run the installer on the host. **Installed nowhere.** Owner decision
D2 chose mode O for the Sparks; mode S is here for the day the owner wants
model-driven terminals (OpenCode, CLI agents) to run with less than operator
trust. The parent document is [BEAST_DEN.md](BEAST_DEN.md) (§3, Modes O and S).

Contents:
[1. What mode S changes](#1-what-mode-s-changes) ·
[2. The two accounts and the three sudo rules](#2-the-two-accounts-and-the-three-sudo-rules) ·
[3. The fences](#3-the-fences) ·
[4. Installing](#4-installing) ·
[5. Turning it on and off](#5-turning-it-on-and-off) ·
[6. What changes for the operator](#6-what-changes-for-the-operator) ·
[7. Offline](#7-offline) ·
[8. Drills (on the host)](#8-drills-on-the-host) ·
[9. What it does not cover](#9-what-it-does-not-cover) ·
[10. Files](#10-files) ·
[11. Tests](#11-tests)

## 1. What mode S changes

In mode O the den's tmux server and every program it runs are the operator's
processes: a den write is operator code execution, the same blast radius as
beast-chat's `chat` scope. In mode S:

| | Mode O | Mode S |
|---|---|---|
| tmux server | the operator, socket in `.run/den/` (0700) | `beast-den-svc`, socket in `/run/beast-den/` (0700), inside the system unit `beast-den-tmux.service` |
| programs | the operator, through `scripts/den/den-exec` | `beast-den-run`, through `<prefix>/bin/den-run`, started by `sudo -n -u beast-den-run` |
| network for programs | whatever the operator can reach | TCP to `127.0.0.1:<gate port>` only (nftables `meta skuid`), plus the ntfy port if given |
| ports | may listen | no bind (`SocketBindDeny=any`) |
| GPU | yes | no device node (`DevicePolicy=closed`, GPU nodes made inaccessible) |
| the operator's home, keys, tokens, ledger | readable | not mounted for the unit (`ProtectHome=yes`) |
| other processes in `/proc` | visible | hidden (`ProtectProc=invisible`) |
| binaries | anything on `PATH` | root-owned only: the install, then `/usr/local/bin`, `/usr/bin`, `/bin` |
| where terminals start | `DEN_WORK_ROOTS` (default `$HOME`) | `/var/lib/beast-den/work` (default `DEN_WORK_ROOTS` in S) |
| `watch-job`, `watch-session` | offered | refused: they read the operator's ledger |
| memory | `DEN_MEM_MAX` adds to the stack reserve | also the unit's `MemoryMax` (only when set: `--mem-max` or `DEN_MEM_MAX`; none otherwise), `MemorySwapMax=0`, `TasksMax=256`, `OOMScoreAdjust=1000` |

What stays the same: the routes, the tiers and keys, the lease, the audit,
the registry (still in the operator's `.run/den/`), push, the console, the
holder conformance suite (the isolated holder passes it), and the eval
interlock.

## 2. The two accounts and the three sudo rules

`scripts/den/setup-isolated.sh --run` creates:

- group `beast-den` (the two accounts and the operator);
- `beast-den-svc`: system account, `nologin`, home `/var/lib/beast-den/svc`,
  password locked;
- `beast-den-run`: system account, `nologin`, home `/var/lib/beast-den/run`
  (0700), password locked;
- `/var/lib/beast-den/work`: `beast-den-run:beast-den`, mode 2770.

`/etc/sudoers.d/beast-den` (0440, checked by `visudo -c -f` before it is
installed) holds exactly three rules, each allowlisting one command:

```
<operator>    ALL=(beast-den-svc) NOPASSWD: /opt/beast-den/current/bin/den-tmux
beast-den-svc ALL=(beast-den-run) NOPASSWD: /opt/beast-den/current/bin/den-run
<operator>    ALL=(root)          NOPASSWD: /usr/bin/systemctl start beast-den-tmux.service
```

`beast-den-run` has no sudo rule at all.

- **`den-tmux`** is how the operator's den (beast-chat, `den.sh`) drives the
  server. It pins the tmux binary, the socket and the configuration, passes
  tmux's `-N` (a client call never starts a server), and refuses every
  global flag but `-C`, so no caller can name another socket (`-S`, `-L`),
  another configuration (`-f`) or a client-side shell command (`-c`).
- **`den-run`** starts each program as `beast-den-run`. It refuses unless it
  runs as that account; checks the terminal id; resolves `argv[0]` through
  every symlink and refuses it unless the file and every directory above it
  are root-owned and writable by nobody else; replaces the whole environment
  (`HOME`, `USER`, `LOGNAME`, `SHELL`, `TERM`, `LANG`, a root-owned `PATH`,
  `OPENBEAST_DEN_TERMINAL`, `CUDA_VISIBLE_DEVICES=""`); sets umask 027; and
  execs `argv` with no shell.
- **`systemctl start`** is the boot gate's on-demand start: the unit is
  never enabled, so the server starts with the first terminal someone asks
  for, exactly as in mode O.

The operator can still do anything `beast-den-svc` or `beast-den-run` can:
mode S protects the operator and the host **from** the den's programs, not
the programs from the operator.

## 3. The fences

All in `beast-den-tmux.service`, which every den program lives in (it is a
child of the server, and sudo's PAM stack does not move it to another
cgroup):

- **nftables**, loaded by `ExecStartPre=+nft -f <prefix>/etc/beast-den.nft`
  before the server starts (no fence, no server). Table `inet beast_den`,
  output hook: packets from `beast-den-run`'s uid jump to a chain that
  accepts `oifname "lo" ip daddr 127.0.0.1 tcp dport <gate port>` (and the
  ntfy port with `--ntfy-port`) and rejects everything else, so the fabric
  subnets, the tool server (`:3001`), the engine (`:8000`), the TCPStore and
  NCCL ports, the stack ports, DNS and the internet are all out of reach.
  `beast-den-svc` may send nothing. Reloading is idempotent.
  **`--ntfy-port` is a hole, not a convenience:** a loopback ntfy server
  normally takes publishes without auth, so any program in the den could
  post to the den's own topic (`DEN_NOTIFY_TOPIC`) a push that looks like a
  genuine `den <role> <tid> blocked`, with a `Click`/`Actions` link it
  chooses: phishing out of the fence. The installer warns when it is given.
  Use it only with ntfy access control (`auth-default-access: deny-all`)
  and a token for `beast-den-run` that may publish to a separate topic and
  nothing else. The den's own pushes never need it: beast-chat sends them
  as the operator.
- **`SocketBindDeny=any`** (no port bind; `--bind-allow tcp:49152-65535`
  if the owner wants dev servers), **`IPAddressDeny=any`** with
  **`IPAddressAllow=localhost`** (a second, cgroup-level address fence).
- **`DevicePolicy=closed`** with only `/dev/ptmx`, the pts devices and
  `/dev/tty` added: no GPU node opens. The NVIDIA and DRI nodes are also
  in `InaccessiblePaths=`.
- **The host's pathname unix sockets, by path** (review 2026-12-15). A
  `connect()` to a socket file is not an address: `SocketBindDeny=`,
  `IPAddressDeny=` and nftables never see it. `InaccessiblePaths=` removes
  tailscaled's LocalAPI (`/run/tailscale`, and `/var/lib/tailscale`), the
  D-Bus system bus (`/run/dbus`), the container engines (`/run/docker.sock`,
  `/run/docker`, `/run/containerd`, `/run/podman`, `/run/crio`: each is
  root-equivalent), systemd's private manager socket, snapd, CUPS, avahi,
  libvirt and the LXD installer socket. `/run/user` (every session bus and
  agent socket) is already gone under `ProtectHome=yes`, and `/tmp` (the
  operator's tmux and herdr sockets) under `PrivateTmp=yes`. The den's own
  socket, `/run/beast-den`, stays. A socket elsewhere on a host is not
  covered: check `ss -xlp` on the host before turning mode S on, and add
  any other control socket to the unit.
- **`ProtectHome=yes`**, **`ProtectSystem=strict`** (writable: the work
  directory, the run home, `/run/sudo`), **`PrivateTmp=yes`**,
  **`PrivateIPC=yes`**, a private 64 MiB **`/dev/shm`**
  (`TemporaryFileSystem=`; `ProtectSystem` leaves `/dev` writable, and the
  host's `/dev/shm` would be a drop zone shared with every account whose
  pages outlive the unit) and no `/dev/mqueue`,
  **`ProtectProc=invisible`** (the `hidepid` of the plan, for the den's
  processes), **`ProtectControlGroups=yes`**.
- **Resources:** `MemoryMax` (from `--mem-max`, else `DEN_MEM_MAX`),
  `MemorySwapMax=0`, `TasksMax=256`, `OOMScoreAdjust=1000`, low CPU and IO
  weights, no core dumps.

**Deliberately absent:** every seccomp-based setting (`SystemCallFilter=`,
`RestrictAddressFamilies=`, `RestrictNamespaces=`, `PrivateDevices=`,
`ProtectKernelModules=`, `ProtectKernelLogs=`, `ProtectClock=`,
`MemoryDenyWriteExecute=`, `RestrictRealtime=`, `RestrictSUIDSGID=`,
`LockPersonality=`). With `User=`, each implies `NoNewPrivileges=yes`, and
then sudo could not switch to `beast-den-run`: every terminal would fail.
The device and network fences above are cgroup-based for that reason, and a
test checks the list.

**ssh:** `/etc/ssh/sshd_config.d/beast-den.conf` says `DenyUsers
beast-den-svc beast-den-run`, checked with `sshd -t`. Both accounts are
also locked, have `nologin`, and own no `authorized_keys`.

## 4. Installing

On the host, as root, after reading the dry run:

```bash
cd ~/openbeast-clone                       # never edit the live checkout
sudo ./scripts/den/setup-isolated.sh --operator <you> --gate-port 8090        # dry run
sudo ./scripts/den/setup-isolated.sh --operator <you> --gate-port 8090 --run  # do it
```

Options: `--tmux PATH` (tmux >= 3.2 copied into the install; never one that
loads libraries from a home directory, which the unit hides: build it into a
root-owned prefix or use the distro's), `--opencode PATH` (copy OpenCode in,
so the `opencode` recipe has a root-owned binary), `--ntfy-port N`,
`--mem-max GIB`, `--bind-allow SPEC`, `--version V` (default: the checkout's
short commit). `--print sudoers|nft|unit|sshd|den-run|den-tmux|den-server-start`
prints one rendered file. `--stage DIR` renders the whole tree under `DIR`
without root, for review.

The install goes to `/opt/beast-den/<version>`, root-owned, and
`/opt/beast-den/current` points at it. A new version installs beside the
old one and moves the link; the previous directory stays until removed.

`--run` refuses off Linux, without root, or with root as the operator. It
never enables the unit, never starts it, and never reloads sshd.

**Removing:** `sudo ./scripts/den/setup-isolated.sh --uninstall [--purge] --run`
stops the unit (ending every mode S terminal), removes the unit, the sudoers
file, the nftables table and the sshd drop-in; `--purge` also removes
`/opt/beast-den`, `/var/lib/beast-den` (the work directory included) and the
two accounts.

## 5. Turning it on and off

In `openbeast.conf`, then a beast-chat restart (owner decision D3):

```
DEN_MODE=S
DEN_WORK_ROOTS=/var/lib/beast-den/work
#DEN_S_PREFIX=/opt/beast-den/current     # only for a non-default install
```

`./scripts/doctor.sh` shows "den mode S: the root-owned install, sudoers
rules and unit are in place", or what is missing. `conf.sh`'s lint names a
`DEN_MODE` that is neither O nor S, and `DEN_MODE=S` without the install.
Terminals started in one mode keep running when the mode changes; the plan
of every new terminal records the mode (`"mode": "S"`), so its sha256
changes and a plan reviewed in one mode cannot be confirmed in the other.

Back to mode O: remove `DEN_MODE` (or set `O`) and restart beast-chat.

## 6. What changes for the operator

- `den.sh new shell` gives `/bin/bash -l` as `beast-den-run` in the work
  directory. `den.sh attach <tid>` runs a tmux client through
  `sudo -n -u beast-den-svc den-tmux attach-session`.
- `opencode` and `cli <name>` resolve their program on the root-owned path
  only. OpenCode in `~/.opencode/bin` is not used: copy it in with
  `--opencode`. A `cli` recipe naming a program in a home directory is
  refused as "not installed".
- Programs see `HOME=/var/lib/beast-den/run`: their own configuration goes
  there, never the operator's. Model access is the gate on loopback, with a
  `den-*` device key the owner puts in that home (never the operator's
  inference key).
- `den.sh socket` prints `/run/beast-den/tmux.sock`.
- **The memory shedder (`DEN_SHED`, M4) cannot freeze a mode S terminal.**
  The pane's first process is a root-owned `sudo`, and the programs run as
  `beast-den-run`, so neither a SIGSTOP from the operator nor a
  `systemctl --user kill` of a scope reaches them. The shedder records each
  such stop as failed (`how: "none"`, audit `outcome: failed`), moves on to
  the next terminal (trying this one again after 30 s), and at the
  kill line ends the terminal through the holder instead
  (`den-tmux kill-session`, recorded as `how: "holder"`). A kill that
  reaches nothing is never recorded as done; it is retried once a step.

## 7. Offline

Nothing in mode S downloads anything. The installer copies a tmux that is
already on the host (built from the ark, [BEAST_DEN.md §22](BEAST_DEN.md#22-offline-install-tmux-and-xtermjs-from-the-ark),
into a root-owned prefix such as `/opt/beast-den/tmux-3.8`, or the
distro's package) and the den's own scripts from the checkout. `visudo`,
`nft`, `systemctl` and `sshd -t` all work offline. The fence itself denies
the internet to den programs, so an islanded host and a connected one
behave the same for them.

## 8. Drills (on the host)

None has been run; record each with its date here. As the operator, with
`DEN_MODE=S` and a shell terminal attached:

1. **Socket.** In the terminal: `ls /run/beast-den` and
   `tmux -S /run/beast-den/tmux.sock ls`. Expect permission denied.
2. **Tokens.** `ls ~<operator>/openbeast/.run` and `cat` of any key file.
   Expect "no such file" (the home is not mounted).
3. **Network.** `curl -sS http://127.0.0.1:3001/`, `curl -sS
   http://127.0.0.1:8000/`, `curl -sS http://<fabric peer>:29500/`,
   `curl -sS https://example.com/`: each refused. `curl -sS
   http://127.0.0.1:<gate port>/health` answers.
4. **Bind.** `python3 -m http.server 8090`: "Operation not permitted".
5. **GPU.** `nvidia-smi` fails; a CUDA allocation (`python3 -c "import
   torch; torch.zeros(1).cuda()"` if torch is installed for the run
   account) fails with no device.
6. **Processes.** `ps aux` shows only the den's own processes.
7. **sudo.** `sudo -n true` as `beast-den-run`: refused.
8. **No unfenced server.** As the operator, with the unit stopped:
   `sudo -n -u beast-den-svc /opt/beast-den/current/bin/den-tmux new-session -d`
   fails ("no server running"), and `systemctl status beast-den-tmux` stays
   inactive.
9. **sudo inside the unit.** `systemctl show beast-den-tmux -p NoNewPrivileges`
   says `no`; a new terminal starts.
10. **Eval interlock.** As BEAST_DEN.md drill 5, plus: with an arm running,
    input to a mode S terminal is refused.
11. **Shared memory.** In the terminal: `df -h /dev/shm` shows a 64M tmpfs,
    `touch /dev/shm/x` works, and on the host `ls /dev/shm/x` finds nothing.
    `ls /dev/mqueue` fails. After `systemctl stop beast-den-tmux` the file is
    gone with the unit.
12. **Control sockets.** In the terminal: `tailscale status` fails (no
    `/run/tailscale/tailscaled.sock`), `busctl --system list` fails (no
    `/run/dbus`), `ls /run/docker.sock /run/containerd` finds nothing, and
    `ls /run/beast-den` is refused by mode but exists. Untested off a host:
    the unit file is checked by `tests/test_den_mode_s.py`, the effect only
    by this drill.

## 9. What it does not cover

- **Abstract unix sockets.** They live in the network namespace, which the
  den shares with the host (the gate is on loopback). A service listening on
  an abstract socket without its own checks is reachable. None of
  OpenBeast's does.
- **Pathname sockets not on the list.** The unit removes the known control
  sockets by path (§ the fences above); one a host adds elsewhere (under
  `/var/run/<app>`, `/srv`, a work directory) is reachable if its
  permissions let `beast-den-run` in.
- **A disk quota.** Printed as a manual step (`setquota` on the filesystem
  holding `/var/lib/beast-den`), because quotas must already be on there.
- **The operator.** Mode S fences the programs; anything running as the
  operator can still drive the den (as in mode O).
- **The registry and the audit** stay in the operator's `.run/`: the den's
  bookkeeping is the operator's, the programs are not.
- **System-wide `hidepid`.** `ProtectProc=invisible` hides other processes
  from the den's; mounting `/proc` with `hidepid=invisible` for the whole
  host is a separate, owner choice.
- **OpenCode's service (M5).** `opencode-service` and `opencode-attach` are
  not offered in mode S and are refused by name: the wrapper
  (`scripts/den/opencode-serve`) and its password file are the operator's,
  which `den-run` and the wrapper both refuse. The plain `opencode` recipe
  (copied in with `--opencode`) works.
- **healthcheck's socket line** reads the mode O socket path; in mode S it
  reports no socket even when the server runs (doctor's mode S row and
  `/api/den/health` are right).

## 10. Files

| Path | What |
|---|---|
| `agents/den_isolated.py` | `IsolatedTmuxHolder`, the root-owned path rules, `problems()` for doctor |
| `agents/den.py` | `mode()`, `default_holder()`, the mode S plan rules, the `_pane_cmd` seam |
| `scripts/den/setup-isolated.sh` | the installer (dry run unless `--run`) |
| `scripts/den/isolated/den-run.in` | the program wrapper, run as `beast-den-run` |
| `scripts/den/isolated/den-tmux.in` | the operator's way into the server, run as `beast-den-svc` |
| `scripts/den/isolated/den-server-start.in` | the unit's `ExecStart` |
| `scripts/den/isolated/sudoers.in` | the three rules |
| `scripts/den/isolated/beast-den.nft.in` | the nftables fence |
| `scripts/den/isolated/beast-den-tmux.service.in` | the unit |
| `scripts/den/isolated/sshd-beast-den.conf.in` | `DenyUsers` |
| `/opt/beast-den/<version>/`, `/opt/beast-den/current` | the install (root-owned) |
| `/var/lib/beast-den/{svc,run,work}` | the accounts' homes and the work directory |
| `/run/beast-den/tmux.sock` | the server's socket (the unit's `RuntimeDirectory`, 0700) |

Settings: `DEN_MODE` (`O` default, `S`), `DEN_S_PREFIX` (default
`/opt/beast-den/current`), both read by `agents/den.py` from the environment
(`OPENBEAST_DEN_MODE` first) or `openbeast.conf`.

## 11. Tests

| File | Covers |
|---|---|
| `tests/test_den_mode_s.py` | the installer (dry run, refusals, validation, `--print`, `--stage`), sudoers (`visudo -c -f` and a parser), the nftables and unit templates, `den-run` and `den-tmux` as the test user, the isolated holder end to end through a fake sudo, the mode switch in `den.py` |
| `tests/test_den_holder_conformance_s.py` | the holder conformance suite, unchanged, against the isolated holder |
| `tests/test_den_conf.sh` | `DEN_MODE` lint |
| `tests/test_den_ops.sh` | doctor's mode S row |

What the tests cannot reach (no root, no Linux on the Mac): the accounts,
sudo itself, `nft`, the unit's fences. Those are the drills in §8.
