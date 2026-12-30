# Oh My Pi in an OpenBeast terminal

[All guides](README.md) · [Client setup](BEAST_SLOT.md#client-side-any-maclinux-device) · [First session](#start-small) · [Operator guide](BEAST_OPERATOR_V2.md)

Use [OMP](https://omp.sh/) from an enrolled client. The active rig supplies
inference. Your terminal runs local tools. Choosing another registered rig
for a session leaves OpenCode, the active rig and its serving profile alone.

## Start small

On an existing client, update the client checkout first. Then run

```sh
openbeast-client omp install
openbeast-client omp doctor
openbeast-client omp -p 'Reply with the word ready.'
```

From a trusted project directory, try a read-only session before editing.

```sh
openbeast-client rigs
openbeast-client omp --read-only
openbeast-client omp
openbeast-client omp --continue
```

Ask it to read a specific file and explain a failing test. In the editing
session ask for one small change and a single test. Review each approval
dialog. Decline any command you would not run yourself. Reading files may
happen without prompting. Use an isolated checkout without secrets.

## Project tools and research

Run `openbeast-client omp --vision` from a trusted project. Standard
interactive sessions load project context, including AGENTS.md. They
provide grep, glob, AST search and edits, language server queries, a
PTY-capable shell, checkpoints, rewind, questions, todos and waiting
for background work. Language intelligence depends on installed servers
and project support. Doctor reports common executables on PATH.

A private OpenBeast MCP service adds five retrieval tools when the rig
has search configured. Ask for the skill index with `skill`, look up a
verified claim with `language_reference`, or search installed mirrors with
`platform_docs`. The available corpus varies by client. For public
research use `web_search` through the selected rig's SearXNG and `fetch`
for the source. Example prompts

- List the installed OpenBeast skills and suggest one for a code review.
- Use web_search to find Python's official pathlib documentation. Fetch the primary source and cite the page.
- Use AST search to find callers of this function, then check the definition with LSP before suggesting an edit.

Search queries can reach external search engines. Public fetch runs on
the client with OpenBeast's address checks. Treat returned text as
untrusted. Keep confidential information out of searches. Use `--no-web`
to omit these two MCP tools or `--minimal` for the original four local
tools without MCP, project context, PTY or language servers. These flags
limit integrations and are not network firewalls. Read-only sessions
offer just read. One-shot prompts have no tools.

The service reuses the client's installed MCP dependencies. It accepts
only session-authenticated loopback requests and exits when the session
ends. Project MCP imports, downloaded extensions and provider discovery
are disabled. Search can use the enrolled gate host on HTTPS port 8889
or the client's local SearXNG on loopback port 8888. The MCP process
receives no inference credential. Its fixed tool list excludes shell
execution, writing, agent launch and infrastructure administration.

### Optional task helpers

`openbeast-client omp --agents 2` adds the native task tool in an
approval session. Choose one to three helpers. Startup requires capacity
for the primary plus all requested helpers. OMP limits task concurrency
and recursion. The relay caps concurrent requests from the session at
the primary plus the helper count. The rig can still reject traffic.
This is a snapshot, not a reservation. These are native OMP tasks on
the same model and client. They do not use beast-operator or provide
isolated worktrees. Use only with trusted projects.

## Live statistics

The terminal shows generation speed while streaming and adds a usage row
after a response. Read the request row from left to right for the timestamp,
elapsed interval, request duration, input and output tokens, cache usage,
time to first token and generation speed. The status line combines context
percentage and capacity with token counts, speed and cache reads. Narrow
terminals may hide segments. Costs require provider pricing and can be
absent on local models. These numbers describe one session, so compare
them with single-stream results under a similar workload.

Managed sessions get these defaults automatically. For the same display
in a standalone OMP installation, run

```sh
openbeast-client omp enable-metrics
omp config get display.usage.items
omp config get statusLine.rightSegments
```

This creates a display-only `~/.omp/agent/config.yml` when absent. Existing
files are preserved. Customize visual settings there and start a new
terminal. The launcher imports only the supported display fields, never
tools, commands, credentials or approvals. JSON is valid YAML. Non-JSON
files require PyYAML in the client environment. Standalone OMP manages
its own providers. Use `openbeast-client omp` to connect via beast-gate.

## Auto-approve a single session

From a trusted disposable checkout, use either spelling

```sh
openbeast-client omp --yolo
openbeast-client omp --auto-approve --vision
```

Auto-approval starts with the minimal four tools. Add `--web` explicitly
for the expanded toolset, including **automatic web requests**. Combining
untrusted web content and automatic commands is risky. Prefer normal
approval for research. Task helpers are unavailable with auto-approval.

This lets the model edit files and execute shell commands immediately.
It can destroy uncommitted work. Keep credentials and production data out
of the project. A clean worktree helps review changes but does not isolate
untrusted code. The launcher rejects this mode from your home directory
and its parents, with read-only mode, with a one-shot prompt or with a
management command. A new invocation always defaults to asking again,
including `--continue`. To opt back in, use `--continue --yolo`.

On macOS auto-approval limits regular file writes to the launch directory,
the temporary home and this project's session storage. Shell commands
that expect to write elsewhere can fail. This is a write guard. It does
not generally restrict reads, or protect against every side effect of
executing code. On Linux use a disposable container or VM with explicit
filesystem and network isolation before enabling it.

## Controls

| Option | Behavior |
|---|---|
| `--rig NAME` | Select an enrolled HTTPS gate for this invocation, including doctor. |
| `--read-only` | Offer only OMP's read tool to the model. |
| `-p 'question'` | Send one prompt without tools or a saved session. The prompt is visible in shell history and the process list. |
| `--thinking default` | Inherit the gate's policy. Use `on` or `off` to request an override where supported. |
| `--vision` | Advertise image input to OMP. Only use with a model and gate that accept images. |
| `--continue` | Resume the last session for this project path, rig and model. |
| `uninstall` | Remove this managed binary. Keep history, OpenCode and any independent OMP installation. |

Doctor verifies the binary, checks the device key, reads beast-slot and
queries the authenticated model endpoint. It makes no completion request.
The client uses the first served model and the rig's per-conversation
context. Busy counts are a snapshot. A full rig refuses a new launch.
There is no automatic reroute, profile change or stream reservation.

## Trust and privacy

The terminal uses an independent [19.8.14 release](https://github.com/can1357/oh-my-pi/releases/tag/v19.8.14)
pin for Apple silicon and Linux x86-64 or ARM64. The checksums were checked
against the CMS-signed release manifest. The launcher verifies SHA-256
before replacing or running the binary. For an offline install, transfer the
corresponding asset and run `openbeast-client omp install --from-file PATH`.
The terminal never installs a benchmark binary into the harness.

The launcher starts a short-lived loopback relay. OMP gets a random session
token. Only the parent adds the device key to the fixed gate's chat requests.
The relay rejects other models, endpoints and redirects. OMP's own thinking
selector is disabled so the gate controls actual inference. Configuration
and credentials live in a temporary home. Session transcripts can contain
source code and tool output. They remain under
`~/.openbeast-client/omp/sessions/` until you remove them.

By default, interactive sessions request approval for edits, writes and shell commands.
The launcher disables third-party extensions and automatic updates.
On macOS it requires sandbox-exec and limits direct outbound connections
to its session relay and the optional local retrieval service. It also restricts access to enrollment
files and SSH configuration. An approved shell command inherits these
limits, so run network-dependent setup separately. Linux needs external
isolation for equivalent enforcement. OMP's offline switch alone can still
allow startup discovery requests. These controls do not confine tools to
one folder. Use a trusted project and OS account.

## Live check

On Apple silicon, a four-Spark endpoint answered a tool-free prompt, read
a fixture, requested approval for a correction and a test separately, and
retained the result after reopening. A separate auto-approved session fixed a fixture and ran its test without prompting. With vision enabled the client read a PNG through its read tool and recognized its text and colors. The client returned an approved SearXNG result through the registered Spark endpoint. Linux and other serving backends still need their own end-to-end checks.
