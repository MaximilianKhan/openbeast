#!/usr/bin/env bash
# openbeast-lsp — language servers for OpenCode 2.x through Serena (MCP).
#
# OpenCode 2.x runs no language servers (its V1→V2 migration guide), so
# go-to-definition, references and diagnostics reach the model only as MCP
# tools. Serena (https://github.com/oraios/serena, pinned in
# scripts/lsp-bridge/pins.json) is one MCP server for all six v5 languages
# (Python, Go, C, C++, Rust, Zig); it starts each language server on demand.
# OpenBeast runs it READ-ONLY: a fixed tool set of symbol lookup, references
# and diagnostics (editing and shell stay with openbeast-tools), no web
# dashboard, its per-project data kept out of your repositories.
# The client sync (scripts/lib/client_rigs.py) adds the `openbeast-lsp` MCP
# entry to opencode.json once this is installed. docs/LSP_BRIDGE.md.
#
#   scripts/lsp-bridge.sh doctor                 Serena, uv, and which language servers this machine has
#   scripts/lsp-bridge.sh install [--run] [--with-servers]
#                                                pinned Serena (git commit + uv.lock checked) into
#                                                ~/.openbeast-client/lsp; --with-servers: brew gopls,
#                                                rust-analyzer (and zls when zig is present) on a Mac
#   scripts/lsp-bridge.sh config [--run]         (re)write Serena's config (read-only tool set, no dashboard)
#   scripts/lsp-bridge.sh uninstall [--run]      remove ~/.openbeast-client/lsp (the next sync drops the entry)
#
# Changing commands print their plan and change nothing without --run.
# Environment: OB_LSP_HOME (~/.openbeast-client/lsp), UV (uv on PATH).
# Bash 3.2-compatible (stock macOS).
set -euo pipefail

_self="$0"
while [ -L "$_self" ]; do
  _t="$(readlink "$_self")"
  case "$_t" in /*) _self="$_t" ;; *) _self="$(dirname "$_self")/$_t" ;; esac
done
REPO="$(cd "$(dirname "$_self")/.." && pwd)"
PINS="$REPO/scripts/lsp-bridge/pins.json"
OB_LSP_HOME="${OB_LSP_HOME:-$HOME/.openbeast-client/lsp}"
SERENA_BIN="$OB_LSP_HOME/bin/serena"
SERENA_HOME_DIR="$OB_LSP_HOME/serena-home"
UV="${UV:-$(command -v uv || true)}"
PY="$(command -v python3 || echo python3)"
RUN=0

say()  { printf '%s\n' "$*"; }
ok()   { printf '  \342\234\223 %s\n' "$*"; }
bad()  { printf '  \342\234\227 %s\n' "$*"; }
warn() { printf '  ! %s\n' "$*"; }
die()  { printf 'lsp-bridge: %s\n' "$*" >&2; exit 1; }
pin()  { "$PY" -c 'import json,sys
d=json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."): d=d[k]
print(d)' "$PINS" "$1"; }
do_or_say() {
  local what="$1"; shift; [ "$1" = "--" ] && shift
  if [ "$RUN" -eq 1 ]; then say "  → $what"; "$@"; else say "  would: $what"; fi
}
sha256() { (shasum -a 256 "$1" 2>/dev/null || sha256sum "$1") | awk '{print $1}'; }

server_lines() {   # "<lang> <bin>" for the six languages
  "$PY" -c 'import json,sys
for k,v in json.load(open(sys.argv[1]))["servers"].items(): print(k, v["bin"])' "$PINS"
}

zig_zls_match() {  # 0 when zig and zls are both present with the same major.minor
  command -v zig >/dev/null 2>&1 && command -v zls >/dev/null 2>&1 || return 1
  local z l
  z="$(zig version 2>/dev/null | cut -d. -f1-2)"; l="$(zls --version 2>/dev/null | cut -d. -f1-2)"
  [ -n "$z" ] && [ "$z" = "$l" ]
}

cmd_doctor() {
  local fails=0 lang bin
  say "openbeast-lsp doctor (Serena $(pin serena.version))"
  if [ -x "$SERENA_BIN" ]; then ok "serena: $SERENA_BIN"; else bad "serena not installed — scripts/lsp-bridge.sh install --run"; fails=$((fails+1)); fi
  if [ -f "$SERENA_HOME_DIR/serena_config.yml" ]; then ok "config: $SERENA_HOME_DIR/serena_config.yml"
  else bad "no Serena config — scripts/lsp-bridge.sh config --run"; fails=$((fails+1)); fi
  [ -n "$UV" ] && ok "uv: $UV" || warn "uv not found (needed only to install)"
  while read -r lang bin; do
    case "$lang" in
      python)
        if [ -d "$SERENA_HOME_DIR/language_servers/static/PyrightServer" ] || ls -d "$SERENA_HOME_DIR"/language_servers/*yright* >/dev/null 2>&1; then
          ok "python: pyright (Serena's copy in $SERENA_HOME_DIR)"
        elif command -v npm >/dev/null 2>&1; then
          warn "python: pyright not fetched yet: Serena gets it from npm on first use (online once)"
        else bad "python: no npm, so Serena cannot fetch pyright"; fi ;;
      zig)
        if zig_zls_match; then ok "zig: zls $(zls --version 2>/dev/null) for zig $(zig version)"
        elif command -v zig >/dev/null 2>&1; then warn "zig $(zig version): no zls of the same major.minor on PATH"
        else warn "zig: no zig on this machine (Zig navigation off)"; fi ;;
      *)
        if command -v "$bin" >/dev/null 2>&1; then ok "$lang: $bin ($(command -v "$bin"))"
        else warn "$lang: $bin not on PATH ($(pin "servers.$lang.brew" 2>/dev/null || true))"; fi ;;
    esac
  done < <(server_lines)
  [ "$fails" -eq 0 ] && say "ready" || say "$fails problem(s)"
  [ "$fails" -eq 0 ]
}

# Serena's own config template, from the installed package, with our keys.
write_config() {
  local tpy="$OB_LSP_HOME/tools/serena-agent/bin/python"
  [ -x "$tpy" ] || die "Serena's python not found at $tpy (install first)"
  mkdir -p "$SERENA_HOME_DIR" "$OB_LSP_HOME/projects"
  "$tpy" - "$SERENA_HOME_DIR/serena_config.yml" "$OB_LSP_HOME/projects" "$PINS" <<'EOF'
import json, re, sys
from importlib import resources
out, projects, pins = sys.argv[1:4]
tmpl = resources.files("serena").joinpath("resources/serena_config.template.yml").read_text()
tools = json.load(open(pins))["fixed_tools"]
want = {
    "agent_interface": "tools",            # one MCP tool per operation; the REPL interface runs model-written Python
    "web_dashboard": "False",
    "web_dashboard_open_on_launch": "False",
    "gui_log_window": "False",
    "log_level": "30",
    "project_serena_folder_location": '"%s/$projectFolderName/.serena"' % projects,
    "fixed_tools": json.dumps(tools),
    "base_modes": "[]",
    "default_max_tool_answer_chars": "30000",
}
lines, seen, skip = tmpl.splitlines(), set(), False
res = []
for ln in lines:
    m = re.match(r"^([a-z_]+):", ln)
    if m:
        skip = False
        if m.group(1) in want:
            res.append("%s: %s   # openbeast-lsp" % (m.group(1), want[m.group(1)]))
            seen.add(m.group(1))
            skip = True                    # drop the template's list items under this key
            continue
    elif skip and (ln.startswith("  -") or ln.startswith("- ")):
        continue
    else:
        skip = False if not ln.startswith(" ") else skip
    res.append(ln)
missing = set(want) - seen
if missing:
    sys.exit("template lacks keys: %s" % ", ".join(sorted(missing)))
open(out, "w").write("# Written by OpenBeast scripts/lsp-bridge.sh (read-only tools, no dashboard). Rewritten by `config --run`.\n" + "\n".join(res) + "\n")
print("wrote", out)
EOF
}

prefetch_pyright() { SERENA_HOME="$SERENA_HOME_DIR" "$SERENA_BIN" download-ls-dependencies python 2>&1 | tail -1; }

cmd_install() {
  local with_servers=0 commit lock tmp
  while [ $# -gt 0 ]; do
    case "$1" in --run) RUN=1 ;; --with-servers) with_servers=1 ;; *) die "install: unknown option $1" ;; esac; shift
  done
  commit="$(pin serena.commit)"; lock="$(pin serena.uv_lock_sha256)"
  say "openbeast-lsp install (Serena $(pin serena.tag), commit ${commit:0:12})"
  if [ -x "$SERENA_BIN" ] && [ "$(cat "$OB_LSP_HOME/installed-commit" 2>/dev/null)" = "$commit" ]; then
    ok "Serena $commit already installed"
  elif [ "$RUN" -eq 1 ]; then
    [ -n "$UV" ] || die "uv is required (brew install uv)"
    command -v git >/dev/null 2>&1 || die "git is required"
    tmp="$(mktemp -d)"
    say "  → fetch $(pin serena.repo) at $(pin serena.tag)"
    git clone -q --depth 1 --branch "$(pin serena.tag)" "$(pin serena.repo)" "$tmp/serena" 2>/dev/null || { rm -rf "$tmp"; die "clone failed"; }
    [ "$(git -C "$tmp/serena" rev-parse HEAD)" = "$commit" ] || { rm -rf "$tmp"; die "tag $(pin serena.tag) is not commit $commit (moved tag?)"; }
    [ "$(sha256 "$tmp/serena/uv.lock")" = "$lock" ] || { rm -rf "$tmp"; die "uv.lock sha256 differs from the pin"; }
    ok "commit and uv.lock match the pin"
    (cd "$tmp/serena" && "$UV" export --frozen --no-dev --no-hashes --no-emit-project --format requirements-txt -o "$tmp/constraints.txt" >/dev/null)
    mkdir -p "$OB_LSP_HOME/bin" "$OB_LSP_HOME/tools"
    UV_TOOL_DIR="$OB_LSP_HOME/tools" UV_TOOL_BIN_DIR="$OB_LSP_HOME/bin" \
      "$UV" tool install --force --python "$(pin serena.python)" --constraints "$tmp/constraints.txt" "$tmp/serena" 2>&1 | tail -2
    [ -x "$SERENA_BIN" ] || { rm -rf "$tmp"; die "uv tool install left no $SERENA_BIN"; }
    printf '%s\n' "$commit" > "$OB_LSP_HOME/installed-commit"
    rm -rf "$tmp"
    ok "installed $SERENA_BIN (dependencies at uv.lock's versions)"
  else
    say "  would: clone $(pin serena.repo) at $(pin serena.tag), check commit $commit and uv.lock, uv tool install into $OB_LSP_HOME"
  fi
  do_or_say "write Serena's config (read-only tools, no dashboard) in $SERENA_HOME_DIR" -- write_config
  # pyright comes from npm on first use: fetch it now, while online (offline-first)
  if command -v npm >/dev/null 2>&1; then
    do_or_say "pre-fetch pyright into $SERENA_HOME_DIR" -- prefetch_pyright
  fi
  if [ "$with_servers" -eq 1 ]; then
    if [ "$(uname -s)" = Darwin ] && command -v brew >/dev/null 2>&1; then
      local f
      for f in gopls rust-analyzer; do
        command -v "$f" >/dev/null 2>&1 || do_or_say "brew install $f" -- env HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_ENV_HINTS=1 brew install "$f"
      done
      if command -v zig >/dev/null 2>&1 && ! zig_zls_match; then
        warn "zig $(zig version) is here: install the zls release of the same major.minor (brew's zls follows the latest zig)"
      fi
    else
      warn "--with-servers installs only on a Mac with Homebrew; on Linux see docs/LSP_BRIDGE.md"
    fi
  fi
  [ "$RUN" -eq 1 ] && say "done. The next \`openbeast-client update\` or refresh-config adds openbeast-lsp to opencode." || say "(dry run: add --run to do it)"
}

cmd_uninstall() {
  [ "${1:-}" = --run ] && RUN=1
  do_or_say "remove $OB_LSP_HOME (Serena, its config and per-project data)" -- rm -rf "$OB_LSP_HOME"
  [ "$RUN" -eq 1 ] && say "the next sync removes the openbeast-lsp entry from opencode.json" || say "(dry run: add --run to do it)"
}

CMD="${1:-help}"; [ $# -gt 0 ] && shift
case "$CMD" in
  doctor) cmd_doctor ;;
  install) cmd_install "$@" ;;
  config) [ "${1:-}" = --run ] && RUN=1; do_or_say "write Serena's config in $SERENA_HOME_DIR" -- write_config ;;
  uninstall) cmd_uninstall "$@" ;;
  -h|--help|help) sed -n '2,26p' "$_self" | sed 's/^# \{0,1\}//' ;;
  *) die "unknown command: $CMD (doctor|install|config|uninstall)" ;;
esac
