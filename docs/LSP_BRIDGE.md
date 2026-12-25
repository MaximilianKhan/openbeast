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
| Python | pyright | Serena fetches it from npm into its home. `install --run` pre-fetches it, so later use is offline |
| Go | gopls | `brew install gopls`; on Linux `GOTOOLCHAIN=local go install golang.org/x/tools/gopls@v0.17.1`, the pin in `scripts/lsp-bridge/pins.json` (the newest gopls whose `go.mod` asks for at most the eval hosts' go 1.23.3; v0.18.0 and later need 1.23.4) |
| C, C++ | clangd | Xcode's `/usr/bin/clangd` or `brew install llvm`; on Linux `apt install clangd` |
| Rust | rust-analyzer | `brew install rust-analyzer`; on Linux `rustup component add rust-analyzer` |
| Zig | zls | a zls whose major.minor equals `zig version`. Off on a machine with no zig (the Mac today) |

## Install, check, remove

```bash
scripts/lsp-bridge.sh install                    # the plan
scripts/lsp-bridge.sh install --run --with-servers   # pinned Serena + config + pyright; on a Mac also gopls and rust-analyzer
scripts/lsp-bridge.sh doctor                     # Serena, config, and each language's server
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
  and the first pyright fetch (npm), both done by `install --run`. Language
  servers that Serena would otherwise download (clangd) are found on PATH
  first.
- **Licence:** the Serena application is GPL-3.0-or-later (its SolidLSP
  library is MIT). OpenBeast runs it as a separate process and does not
  redistribute or link it.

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
`scripts/lsp-bridge.sh install --run` (needs `uv`, `git` and `npm`), and add
the servers with the Linux commands above. On the rig, pyright, gopls, clangd,
rust-analyzer and zls are already present.
