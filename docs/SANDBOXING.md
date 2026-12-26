# Sandboxing the agent bash tool (Sandlock)

Arsenal Phase 1 (finding #3, ADOPT 3-0, in the historical
docs/archive/TOOL_ARSENAL_RESEARCH.md).
Kernel-level confinement — Landlock (filesystem/network/IPC) + seccomp-bpf
(syscall filtering) — for every shell command the model runs through the
`bash` tool. Unprivileged: no root, no containers, no images.

**Scope: shell commands only.** `OPENBEAST_BASH_WRAPPER` wraps the `bash`
tool, the `grep` tool and the beast-assist checker, all of which spawn a
shell. It does **not** confine the file tools: `read_file`, `write_file`,
`edit_file`, `list_files` and `publish_artifact`'s page read run in process,
inside the unsandboxed tool server, MCP server or runner. With Sandlock on, a
model can still `read_file` anything the server's uid can read (`~/.ssh/*`
and `openbeast.conf` included). `write_file` and `edit_file` refuse credential
stores (`~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.kube`, `~/.docker`, `.netrc` and
the like), persistence targets (shell rc and login files, `~/.config/systemd/user`,
`~/.config/autostart`, `~/.local/bin`, `~/.gitconfig`), anything under `/etc`,
and git hooks and config (`_guard_write_path` in `agents/tools.py`), but can still
overwrite any other file the uid can write, the repo's own code included.
OpenCode's built-in tools are not confined either. Loopback services stay
reachable from a confined shell (the default profile allows all network),
including the `:3001` tool server, whose file tools are unconfined, and the
`:8088` router, which can start agents through it.

**Status: OPT-IN.** Installed by `scripts/setup-sandlock.sh`, enabled by one
env var, OFF by default until agent behavior under confinement is
eval-validated (see "Road to default").

## What it protects — and what it does not

OpenBeast already has a resource layer in `agents/tools.py` (`run_reaped`):
RLIMIT_AS caps child memory, killpg reaps the whole process group on
timeout, output is capped in the parent. Sandlock **composes with that
layer, it does not replace it** — it adds what rlimits cannot express:

| Layer | Stops | Does NOT stop |
|---|---|---|
| rlimit/killpg (always on) | memory bombs, orphaned process trees, output floods | file reads/writes anywhere, network anywhere |
| `fetch` SSRF guard (always on, **tool-scoped**) | the `fetch` *tool* reaching loopback/private/link-local/reserved addresses, and — pinned explicitly — Tailscale CGNAT `100.64.0.0/10` + ULA `fd7a:115c:a1e0::/48`, including v4-mapped/6to4/Teredo wrappers (`agents/tools.py` `_vet_addr`) | anything `bash` does. It is a guard *inside one tool*, not a network boundary |
| Sandlock (this doc) | **shell commands** (`bash`, `grep`) reading/writing outside the allowlist (to them `~/.ssh`, `~/.gnupg`, `~/.aws`, the repo and the rest of `$HOME` are *invisible*), outbound network per policy, dangerous syscalls | the in-process file tools (`read_file`, `write_file`, `edit_file`, `list_files`) and OpenCode's built-ins, a confined shell calling loopback `:3001`/`:8088`, resource exhaustion (rlimit's job), a model exfiltrating data it can *legitimately* read (workdir contents + open network = data can leave), prompt injection itself |

Honesty note: with the default profile's open outbound network, sandboxing
is a **filesystem** integrity/secrecy boundary, not an exfiltration
boundary. Tighten `[network] allow` to an endpoint list if exfiltration of
workdir contents is in your threat model.

### The tailnet asymmetry (worth internalizing)

`fetch("https://<rig>:8443/slots")` is **refused** — the hostname resolves into
the CGNAT range and `_vet_addr` blocks it (opt out with
`OPENBEAST_FETCH_ALLOW_TAILNET=true`). `bash("curl -k https://<rig>:8443/slots")`
under the default Sandlock profile **succeeds**: outbound network is open, and
Landlock/seccomp have no opinion about destination IPs.

So the two layers do not cover the same ground. The model can reach, via `bash`,
every tailnet route the `fetch` tool would deny — other peers' services, the
dashboard on `:8444`, and llama-server's raw route table on `:8443` (`/slots`,
`/props`, `POST /lora-adapters`; see docs/BEAST_SLOT.md for what that surface
grants). Two things actually shrink it, and neither is Sandlock's default:

- **`EDGE_GATE=true`** on the rig — the beast-gate allowlists five paths (`/health` and
  four OpenAI `/v1` routes) and 404s the rest, so the raw route table stops existing for *any* remote
  caller, curl included.
- **`[network] allow = <endpoint list>`** in the profile — the only layer that
  can stop `bash` from dialing an arbitrary address at all. Validated (see the
  matrix below); it costs agents their pip-install/git-clone ability.

## The policy (profile `openbeast`)

Canonical copy: `scripts/sandlock-profile-openbeast.toml`, installed to
`~/.config/sandlock/profiles/openbeast.toml`. Allowlist model — anything
unlisted is denied at the kernel:

- **Read-only:** `/usr /lib /lib64 /bin /sbin /etc /opt /proc /sys` +
  `/run/systemd/resolve` (DNS).
- **Read+write:** the per-call agent workdir (`AGENT_WORKDIR` /
  `OPENBEAST_FILES_DIR` — granted at runtime via the wrapper's `-w "$PWD"`,
  because `bash()` sets cwd to it; push-diagnostics run with cwd = the
  written file's directory, so their checker is granted that), `/tmp`, `/var/tmp`, and device sinks
  (`/dev/null` etc. — without these, `>/dev/null` fails with EACCES).
- **Denied implicitly:** everything else. `~/.ssh` reads return ENOENT —
  Landlock *hides* the paths rather than erroring EPERM.
- **Network:** outbound open by default (agents pip-install/git-clone);
  `allow = []` flips to full deny — validated. Strict allowlist example is
  in the profile comments.
- **Limits:** only a process-count fence (256). Memory/CPU deliberately
  left to the rlimit layer.

## Enabling (2 lines)

```bash
./scripts/setup-sandlock.sh
export OPENBEAST_BASH_WRAPPER='sandlock run -p openbeast -w "$PWD" --'
```

Single quotes matter: `run_reaped` executes commands with `shell=True`, so
`$PWD` expands *inside the spawned shell*, whose cwd `bash()` has already
set to the agent workdir — that is how a static wrapper string grants a
per-call directory. The grant therefore follows the workdir: with a wrapper
set, `start_agent` refuses a workdir of `/`, `$HOME` or any ancestor of it, a
protected credential/persistence directory, or any directory that *contains*
one (`~/.config` holds `systemd/user`, `git` and this sandbox's own
`sandlock/` policy; `~/.local` holds `bin/`, the sandlock binary included;
`~/Library` holds `LaunchAgents`; a directory holding a file your `~/.bashrc`
sources counts too), since those would hand the sandbox exactly what it
exists to hide. The refusal covers both checked spawn paths: `start_agent`
and beast-chat agent sessions (a 400 from `/api/chat/sessions`, dry run
included). beast-chat jobs (`/bin/bash -lc`, never wrapped), `agent.sh` and a
direct `runner.py` launch are not checked. Export it in the shell that launches `./start.sh` (the
agent server inherits it), or add the key
`BASH_WRAPPER=sandlock run -p openbeast -w "$PWD" --` to `openbeast.conf`.
That file is parsed as `KEY=value` lines, not sourced as shell: an
`export OPENBEAST_BASH_WRAPPER=…` line there matches nothing and leaves the
sandbox off (see `openbeast.conf.example`). `tools.py` reads the var **per call**, so toggling it does
not require a server restart — but the env of an already-running server
can't be changed from outside; set it before launch.

**Verify it's active:** ask the agent to run `ls ~/.ssh` → confined output
is `No such file or directory`. Unconfined shows your keys. Then ask it to
`read_file ~/.ssh/known_hosts` (or any file there): that **succeeds** even
with Sandlock on, because the file tools are not wrapped (see "Scope" above).

**Disable:** unset `OPENBEAST_BASH_WRAPPER` (or comment the line) and
restart.

### On an OpenBeast client

A client (docs/BEAST_SLOT.md) has **no `openbeast.conf`** — `scripts/lib/conf.sh`
is rig-shaped and deliberately never sourced there. There are two env paths, and
the model's `bash` runs through the second one too, so set both:

```bash
# 1. openbeast-client agent / search / status — client.sh sources this file
#    under `set -a`, so a bare assignment is exported.
echo "OPENBEAST_BASH_WRAPPER='sandlock run -p openbeast -w \"\$PWD\" --'" \
  >> ~/.openbeast-client.env

# 2. OpenCode — the MCP tool server is a stdio subprocess; its env is the
#    "environment" block of the openbeast-tools entry. Add the same key there:
#    ~/.config/opencode/opencode.json → mcp.servers["openbeast-tools"]["environment"]
#    (opencode 2.x; on 1.x the entry is mcp["openbeast-tools"])
#      "OPENBEAST_BASH_WRAPPER": "sandlock run -p openbeast -w \"$PWD\" --"
```

**A `scripts/setup-client.sh` re-run drops both**: it rewrites the env file
wholesale and replaces the `openbeast-tools` entry with a fresh `environment`
block. Re-apply after every setup re-run. The rig syncs (`openbeast-client use`,
`rig add`, `refresh-config`, `update`, autosync) rewrite only the keys they own
(inference URL, search URL, API key) and keep this one in both places. Verify
with the `ls ~/.ssh` check above from inside OpenCode.

This is the surface where it matters most. On the rig, `bash` runs against a
box built for the purpose; on a client it runs against **a human's actual
laptop** — real documents, real keys, real work — while the model doing the
reasoning sits on another machine. Same tool, higher stakes.

**Sandlock is Linux-only** (it is Landlock + seccomp-bpf, both kernel features).
A **macOS client has no general-purpose equivalent today** —
`OPENBEAST_BASH_WRAPPER` is just a command prefix, so a Seatbelt/`sandbox-exec`
profile could in principle be slotted in, but none is written, validated, or
shipped for everyday use. On macOS the honest statement is: the `bash` tool is
unconfined, and the workdir choice is the only boundary. (The eval-mode
sandbox below is a macOS `sandbox-exec` profile, but it exists only inside eval
runs and protects the measurement, not your laptop.)

## Not this page: the eval-mode sandbox

Eval runs have a separate, automatic confinement that has nothing to do with
`OPENBEAST_BASH_WRAPPER`. When `evals/run_eval.py` spawns an agent it sets
`OPENBEAST_EVAL`, and under that marker `agents/tools.py` seals the eval
suite's answer key from the agent's file tools and, on macOS, runs the agent's
`bash` (plus the push-diagnostics checkers and `grep`) under a `sandbox-exec`
profile. Since review 1118 (PR #224) that profile also denies every outbound
connection except loopback and writes to the harness, the eval venv and the
toolchains. On Linux the agent's shell has no kernel read or network deny there
(the file tools and a command-text check still refuse). Production agents never
see any of it. The threat model, what each layer covers and the residual gaps
are in [`evals/README.md`](../evals/README.md); label rules for runs on the
hardened tree are in [MODEL_CAMPAIGN.md](MODEL_CAMPAIGN.md).

## Validation matrix (measured 2026-07-08 on kernel 7.0.10-arch1-1)

Requirements, not a pinned kernel: Linux ≥ 6.12 (Landlock ABI v6, needed for
IPC scoping — `setup-sandlock.sh` refuses older kernels) with Landlock enabled — confirm
with `cat /sys/kernel/security/lsm` (the list must contain `landlock`). This box
has since moved to **7.3.6** (the OS update of 2026-12-04), still Landlock-active; the matrix has not
been re-measured on it and no behavior change is expected. What *does* require a
re-run is a **sandlock version bump**, not a kernel bump — see the pinned commit
below and footnote ¹.

All tests run through the real `tools.py bash()` path with the wrapper set,
except where noted. Pinned build: **commit
`1cd6ba6518f614bf4db469f1b2d0416bc2f1cd54`, v0.8.4**.

| Test | Result |
|---|---|
| Baseline `echo hi` wrapped | PASS |
| Write + read in agent workdir (via `-w "$PWD"`) | PASS |
| Read `~/.ssh/*` | DENIED (ENOENT — hidden) |
| Write `~/testfile` | DENIED (EACCES), file not created |
| Write `/tmp` | PASS (allowed) |
| Outbound curl with `allow = []` | DENIED (DNS resolution fails) |
| Outbound curl with scoped `--net-allow example.com:443` + DNS | PASS |
| Exit-code propagation (`exit 42` → 42, `exit 7` via tools.py) | PASS |
| killpg semantics (`run_reaped` kills group → sandboxed `sleep` dies) | PASS¹ |
| Overhead, 100× `true` | ~1.2 ms/invocation supervisor mode, ~1.0 ms `--no-supervisor`, vs ~0.2 ms bare |

¹ Sandlock's child calls `setpgid(0,0)` — it *leaves* the wrapper's process
group. The test confirmed the child still dies within ~1 s of
`killpg(SIGKILL)` because sandlock's supervisor teardown takes it down.
The `run_reaped` no-orphans guarantee holds, but through sandlock's
supervisor rather than group membership — re-verify this on every version
bump.

Measured overhead (~1.2 ms/call) beats upstream's claimed ~5 ms and is
noise against model inference time.

## Security review (gate passed 2026-07-08)

Reviewed at commit `1cd6ba6` (10 commits past the recon-audited
`5c9bafe9`, all network-module refactors by the lead author; v0.8.4 both):

- **Build path clean:** plain `cargo build`; no curl|bash, no network
  fetches, no binary blobs. The only `build.rs` logic compiles a local
  test-helper C file. `Cargo.lock` committed with checksums (248 deps).
- **Network code accounted for:** all socket/connect code in non-test
  source is the documented feature set — the seccomp on-behalf
  connect/send engine (the sandbox mechanism itself) and the
  `transparent_proxy` module backing the opt-in `--http-allow`/
  `--http-inject-ca` HTTPS-MITM ACL. No telemetry, no phone-home.
- **Upstream caveats (unchanged from research):** young project (first
  commit 2026-03-14), bus factor ~1 (lead author 669/782 commits, single
  company), benchmarks first-party. `bollard` (Docker API) compiles into
  the CLI as dead weight via the OCI feature path; unused at runtime here.
  **Keep off:** `--http-inject-ca` (TLS MITM) — not in our profile.
- Consequence: commit is **pinned** in `setup-sandlock.sh`; version bumps
  require re-running this review + the validation matrix.

## Road to default

Confinement changes agent-visible behavior (hidden paths return ENOENT,
`/dev` surprises, denied writes). Before `OPENBEAST_BASH_WRAPPER` becomes
default-on, the eval suite must run green under the sandbox — same bar as
every other behavior-affecting change. TODO line for docs/TODO.md (Arsenal
section):

```
- [ ] Sandlock: run eval suite with OPENBEAST_BASH_WRAPPER set (profile
      `openbeast`); if green, flip to default-on in conf.sh. Until then:
      opt-in only. See docs/SANDBOXING.md.
```

Heavier tier (untrusted *fetched* code, full VM isolation): Firecracker,
deferred — finding #4 in docs/archive/TOOL_ARSENAL_RESEARCH.md (historical;
not a current plan).
