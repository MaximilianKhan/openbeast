# openbeast-lsp: language servers in OpenCode 2.x

OpenCode 2.x runs no language servers. Its V1-to-V2 migration guide says V2
"does not run language servers, expose LSP tools, or produce LSP
diagnostics", and an `lsp` block in `opencode.json` is ignored. So the model
gets go-to-definition, references and type errors only as MCP tools.

`openbeast-lsp` provides them through [Serena](https://github.com/oraios/serena),
pinned to v2.1.0 (commit `5e4f5cd1`, `uv.lock` sha256 checked). Serena is one
MCP server for all six v5 languages, and it starts each language server on
demand. Decided 2026-12-20 (Max asked for LSPs for the six languages); the
alternatives considered are listed at the end.

## What the model gets

Eight read-only tools, fixed by Serena's `fixed_tools`:

| Tool | Gives |
|---|---|
| `openbeast-lsp_get_symbols_overview` | the top-level symbols of a file |
| `openbeast-lsp_find_symbol` | a symbol by name path, optionally with its body |
| `openbeast-lsp_find_declaration` | where a symbol is declared |
| `openbeast-lsp_find_implementations` | implementations of an interface or abstract method |
| `openbeast-lsp_find_referencing_symbols` | every reference, with a code snippet |
| `openbeast-lsp_get_diagnostics_for_file` | the language server's errors and warnings for a file |
| `openbeast-lsp_get_diagnostics_for_symbol` | the same, for one symbol |
| `openbeast-lsp_restart_language_server` | restart after the code changed outside the session |

What is excluded, and why:

- **Editing and shell** (replace, insert, rename, create, delete,
  execute_shell_command). Edits stay with `openbeast-tools`.
- **Memories and onboarding.**
- **Serena v2's default REPL interface.** It runs model-written Python, so
  `agent_interface: tools` is set instead.

The schemas cost about 14K characters (roughly 3.5K tokens) of context per
session.

| Language | Server | Where it comes from |
|---|---|---|
| Python | pyright | pyright 1.1.403, the version Serena v2.1.0 pins (`PYRIGHT_VERSION` in its `solidlsp/language_servers/pyright_server.py`; recorded in `scripts/lsp-bridge/pins.json`, re-read on every Serena upgrade). Serena fetches it into its home on first use; `install --run` pre-fetches it, so later use is offline. Not in beast-ark: an offline machine gets it from the `stage` bundle |
| Go | gopls | `brew install gopls`; on Linux `GOTOOLCHAIN=local go install golang.org/x/tools/gopls@v0.17.1`, the pin in `scripts/lsp-bridge/pins.json` (the newest gopls whose `go.mod` asks for at most the eval hosts' go 1.23.3; v0.18.0 and later need 1.23.4). Not in beast-ark (the ark carries go itself): build it on a connected box and carry the binary |
| C, C++ | clangd | Xcode's `/usr/bin/clangd` or `brew install llvm`; on Linux `apt install clangd` |
| Rust | rust-analyzer | `brew install rust-analyzer`; on Linux `rustup component add rust-analyzer` |
| Zig | zls | a zls whose major.minor equals `zig version`. Off on a machine with no zig (the Mac today) |

## Install, check, remove

```bash
scripts/lsp-bridge.sh install                    # the plan
scripts/lsp-bridge.sh install --run --with-servers   # pinned Serena + config + pyright; on a Mac also gopls and rust-analyzer
scripts/lsp-bridge.sh doctor                     # Serena, config, and each language's server
scripts/lsp-bridge.sh stage DIR --run            # online: an offline bundle (see Offline below)
scripts/lsp-bridge.sh install --from DIR --run   # offline: install from that bundle
openbeast-client update                          # or refresh-config: adds the openbeast-lsp entry to opencode.json
opencode service restart                         # then reopen OpenCode
scripts/lsp-bridge.sh uninstall --run            # the next sync removes the entry
```

Everything lives in `~/.openbeast-client/lsp`:

- `bin/serena`, and `tools/`, the uv tool environment;
- `serena-home/`, which is `SERENA_HOME`: Serena's config and the pyright it
  fetched;
- `projects/<folder>/.serena`, Serena's per-project data, kept **out of your
  repositories**.

`scripts/lib/client_rigs.py` (`sync_lsp_entry`) writes the MCP entry on every
sync while Serena is installed, removes it when it is not, and never touches an
`openbeast-lsp` entry it did not write. The entry runs:

```
serena start-mcp-server --context ide --project-from-cwd \
    --enable-web-dashboard false --open-web-dashboard false --mode no-onboarding
```

with `SERENA_HOME` and a PATH that includes Homebrew, `~/go/bin` and
`~/.cargo/bin`. `--project-from-cwd` takes the nearest ancestor holding
`.git` (or `.serena/project.yml`) as the project. OpenCode starts the server
in the session's directory.

## Settings OpenBeast changes in Serena's config

`scripts/lsp-bridge.sh config --run` copies Serena's own template and sets
these keys:

- `agent_interface: tools`
- `fixed_tools` (from `scripts/lsp-bridge/pins.json`)
- `web_dashboard: False` and `web_dashboard_open_on_launch: False`
- `gui_log_window: False`
- `base_modes: []`
- `default_max_tool_answer_chars: 30000`
- `log_level: 30`
- `project_serena_folder_location` under `~/.openbeast-client/lsp/projects`

Serena may re-save the file in its own format (it did on first start). The
values stay.

## Network and licence

- **Network:** Serena has no telemetry in its config. With the dashboard off
  it opens no port and no browser. Network use is the install (GitHub, PyPI)
  and the first pyright fetch (npm), both done by `install --run`; an
  offline machine installs from a bundle instead (next section). Language
  servers that Serena would otherwise download (clangd) are found on PATH
  first.
- **Licence:** the Serena application is GPL-3.0-or-later (its SolidLSP
  library is MIT). OpenBeast runs it as a separate process and does not
  redistribute or link it.

## Offline

`install --run` needs GitHub, PyPI and npm. With `OFFLINE=true` it refuses
at once and names the offline path, and `doctor` names it when Serena is
missing. The offline path is a bundle, made on an online machine **of the
same platform** (wheels are per OS and CPU) and carried over:

```bash
# online, e.g. a Mac with the bridge installed (so pyright is fetched)
scripts/lsp-bridge.sh stage /Volumes/ark/openbeast-lsp --run
# offline, same platform
scripts/lsp-bridge.sh install --from /Volumes/ark/openbeast-lsp --run
```

The online `install --run` goes through the same files: it builds such a
bundle in a temporary directory (without the pyright archive), checks it the
way `install --from` does, and installs from it with no index, so every
dependency is checked against `uv.lock`'s hashes online too. (It used to
export the lock without hashes as constraints and let uv fetch each package
from PyPI, checked by version only.) The temporary directory is removed
however the script ends.

`stage DIR --run` clones Serena at the pinned tag and checks the commit and
the `uv.lock` sha256, builds Serena's wheel, downloads the `uv.lock` closure
for the pinned python with `pip download --require-hashes` (so pip checks
each file against the lock), packs `serena-home/language_servers` (pyright)
when this machine has fetched it, and writes `MANIFEST.json`: the pins, the
platform, the python and the sha256 of every file.

`install --from DIR --run` checks before it installs anything: the manifest
names the pinned commit and `uv.lock`, this platform and the pinned python
minor; every file's sha256 matches, no file is unlisted; the bundled
`uv.lock` is the pinned one, and every dependency wheel's sha256 is one that
`uv.lock` records. Then `uv tool install --offline --no-index --find-links
DIR/wheels`, and the pyright copy is unpacked into `serena-home`. Two items
rest on the manifest alone, because no upstream file pins them: Serena's
own wheel (built by `stage` from the checked commit) and the pyright
archive. Not in the bundle:

- **uv and python 3.12** must already be on the offline machine
  (`uv python find 3.12`); install fails with that hint otherwise.
- **node**, which pyright runs on.
- **gopls, clangd, rust-analyzer, zls**: they come with the toolchains (the
  rig has them; on a Mac, Homebrew while online). gopls is pinned (above).
- A lock entry with no wheel for the platform would arrive as an sdist and
  need a build backend offline; Serena v2.1.0's closure is not known to
  have one, but it has not been staged end to end yet (2026-12-25).

The bundle is not in beast-ark's catalog: the ark resolves its own pip
closure for a `name==version` requirement, while this bundle is Serena's
`uv.lock`. Keep the bundle directory on the ark drive beside the ark.

## Alternatives considered (2026-12-20)

| | mcp-language-server (isaacphi) | Serena (oraios), chosen |
|---|---|---|
| Licence | BSD-3-Clause | GPL-3.0+ app, MIT SolidLSP |
| Activity | last release v0.1.1 2025-05, last commit 2025-06; 70 open issues | v2.1.0 2026-10, pushed 2026-12; 32k stars |
| Shape | one Go process per language server (5 per session for six languages), fixed `--workspace` | one Python process for all languages, project from the working directory |
| Tools | definition, references, hover, diagnostics, codelens, plus `edit_file` and `rename_symbol` (not removable) | configurable; we fix 8 read-only tools |
| Zig | any LSP binary | zls built in |
| Install | `go install` (no release checksums) | uv tool from a pinned commit, deps at its `uv.lock` |

## Rig and Linux clients

The client sync is the same on Linux. Install with
`scripts/lsp-bridge.sh install --run` (needs `uv`, `git` and `npm`), or
offline with `install --from DIR --run` from a bundle staged on a Linux box
of the same CPU, and add the servers with the Linux commands above. On the rig, pyright, gopls, clangd,
rust-analyzer and zls are already present.
