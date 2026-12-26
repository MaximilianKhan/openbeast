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
#   scripts/lsp-bridge.sh install [--run] [--with-servers] [--from DIR]
#                                                pinned Serena (git commit + uv.lock checked) into
#                                                ~/.openbeast-client/lsp; --with-servers: brew gopls,
#                                                rust-analyzer (and zls when zig is present) on a Mac;
#                                                --from DIR: offline, from a bundle `stage` made
#   scripts/lsp-bridge.sh stage DIR [--run]      online: write an offline bundle to DIR (Serena's wheel,
#                                                its uv.lock closure checked against the lock's hashes,
#                                                Serena's pyright if fetched here, MANIFEST.json)
#   scripts/lsp-bridge.sh config [--run]         (re)write Serena's config (read-only tool set, no dashboard)
#   scripts/lsp-bridge.sh uninstall [--run]      remove ~/.openbeast-client/lsp (the next sync drops the entry)
#
# Changing commands print their plan and change nothing without --run.
# Environment: OB_LSP_HOME (~/.openbeast-client/lsp), UV (uv on PATH),
# OFFLINE=true (install --run then refuses the network and names --from).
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
# Temp directories made below are removed however the script ends (a failed
# `uv` under set -e used to exit before the `rm -rf`, leaving the clone).
_CLEAN=""
_cleanup() { local d; for d in $_CLEAN; do rm -rf "$d"; done; }   # mktemp paths: no spaces
trap _cleanup EXIT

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

host_platform() { printf '%s-%s\n' "$(uname -s | tr '[:upper:]' '[:lower:]')" "$(uname -m | sed 's/^aarch64$/arm64/')"; }
is_offline() { [ "${OFFLINE:-false}" = true ]; }

# Clone Serena at the pinned tag into $1/serena and check commit + uv.lock.
fetch_verified_serena() {
  local tmp="$1" commit lock
  commit="$(pin serena.commit)"; lock="$(pin serena.uv_lock_sha256)"
  command -v git >/dev/null 2>&1 || die "git is required"
  say "  → fetch $(pin serena.repo) at $(pin serena.tag)"
  git clone -q --depth 1 --branch "$(pin serena.tag)" "$(pin serena.repo)" "$tmp/serena" 2>/dev/null || { rm -rf "$tmp"; die "clone failed"; }
  [ "$(git -C "$tmp/serena" rev-parse HEAD)" = "$commit" ] || { rm -rf "$tmp"; die "tag $(pin serena.tag) is not commit $commit (moved tag?)"; }
  [ "$(sha256 "$tmp/serena/uv.lock")" = "$lock" ] || { rm -rf "$tmp"; die "uv.lock sha256 differs from the pin"; }
  ok "commit and uv.lock match the pin"
}

# Check an offline bundle against the pins before anything is installed:
# MANIFEST.json names the pinned commit and uv.lock, this platform and the
# pinned python minor; every file's sha256 matches the manifest, nothing is
# unlisted; and every dependency wheel's sha256 is one uv.lock records (the
# lock itself pinned by sha256), so only Serena's own wheel, built by
# `stage` from the checked commit, rests on the manifest alone.
verify_bundle() {
  "$PY" - "$1" "$PINS" "$(host_platform)" <<'EOF'
import hashlib, json, os, re, sys
d, pins, plat = sys.argv[1:4]
p = json.load(open(pins))["serena"]
def die(m):
    sys.exit("lsp-bridge: bundle %s: %s" % (d, m))
def sha(f):
    h = hashlib.sha256()
    with open(f, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()
try:
    m = json.load(open(os.path.join(d, "MANIFEST.json")))
except (OSError, ValueError) as e:
    die("no readable MANIFEST.json (%s); make one online with: scripts/lsp-bridge.sh stage <dir> --run" % e)
if m.get("commit") != p["commit"]:
    die("made for Serena commit %s, the pin is %s" % (str(m.get("commit"))[:12], p["commit"][:12]))
if m.get("uv_lock_sha256") != p["uv_lock_sha256"]:
    die("its uv.lock is not the pinned one")
if m.get("platform") != plat:
    die("made on %s, this machine is %s (wheels are per platform: stage on a %s box)" % (m.get("platform"), plat, plat))
if not str(m.get("python", "")).startswith(p["python"] + "."):
    die("wheels are for python %s, the pin is %s" % (m.get("python"), p["python"]))
files = m.get("files") or {}
if "uv.lock" not in files or "constraints.txt" not in files:
    die("MANIFEST.json lists no uv.lock or constraints.txt")
on_disk = set()
for root, _, names in os.walk(d):
    for n in names:
        rel = os.path.relpath(os.path.join(root, n), d)
        if rel != "MANIFEST.json":
            on_disk.add(rel)
extra = sorted(on_disk - set(files))
if extra:
    die("files not in MANIFEST.json: %s" % ", ".join(extra[:5]))
for rel, want in sorted(files.items()):
    f = os.path.join(d, rel)
    if not os.path.isfile(f):
        die("missing %s" % rel)
    if sha(f) != want:
        die("sha256 of %s differs from MANIFEST.json" % rel)
if sha(os.path.join(d, "uv.lock")) != p["uv_lock_sha256"]:
    die("uv.lock sha256 differs from the pin")
locked = set(re.findall(r"sha256:([0-9a-f]{64})", open(os.path.join(d, "uv.lock")).read()))
own = "serena_agent-%s-" % p["version"]
wheels = [r for r in files if r.startswith("wheels/")]
if not any(os.path.basename(r).startswith(own) for r in wheels):
    die("no %s*.whl" % own)
for r in wheels:
    if not os.path.basename(r).startswith(own) and files[r] not in locked:
        die("%s is not a file uv.lock records" % r)
print("%d files, sha256 match; %d dependency wheels are uv.lock's" % (len(files), len(wheels) - 1))
EOF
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
  if [ -x "$SERENA_BIN" ]; then ok "serena: $SERENA_BIN"
  else
    fails=$((fails+1))
    if is_offline; then bad "serena not installed, and OFFLINE=true: install it from a bundle — scripts/lsp-bridge.sh install --from DIR --run (DIR made online by: stage DIR --run)"
    else bad "serena not installed — scripts/lsp-bridge.sh install --run (offline: install --from DIR --run, DIR made online by stage DIR --run)"; fi
  fi
  if [ -f "$SERENA_HOME_DIR/serena_config.yml" ]; then ok "config: $SERENA_HOME_DIR/serena_config.yml"
  else bad "no Serena config — scripts/lsp-bridge.sh config --run"; fails=$((fails+1)); fi
  if [ -n "$UV" ]; then ok "uv: $UV"
  elif [ -x "$SERENA_BIN" ]; then warn "uv not found (needed only to install)"
  else bad "uv not found: Serena is not installable here, online or offline (brew install uv)"; fails=$((fails+1)); fi
  while read -r lang bin; do
    case "$lang" in
      python)
        if [ -d "$SERENA_HOME_DIR/language_servers/static/PyrightServer" ] || ls -d "$SERENA_HOME_DIR"/language_servers/*yright* >/dev/null 2>&1; then
          ok "python: pyright (Serena's copy in $SERENA_HOME_DIR)"
        elif command -v npm >/dev/null 2>&1; then
          warn "python: pyright not fetched yet: Serena gets it from npm on first use (online once)"
        else bad "python: no pyright and no npm: not installable offline except from a bundle that carries it (stage on a box with pyright fetched)"; fi ;;
      zig)
        if zig_zls_match; then ok "zig: zls $(zls --version 2>/dev/null) for zig $(zig version)"
        elif command -v zig >/dev/null 2>&1; then warn "zig $(zig version): no zls of the same major.minor on PATH"
        else warn "zig: no zig on this machine (Zig navigation off)"; fi ;;
      *)
        if command -v "$bin" >/dev/null 2>&1; then ok "$lang: $bin ($(command -v "$bin"))"
        else warn "$lang: $bin not on PATH (Mac: brew $(pin "servers.$lang.brew" 2>/dev/null || true); Linux: $(pin "servers.$lang.linux" 2>/dev/null || true))"; fi ;;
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

install_from() {   # $1: a bundle made by `stage` (or by install --run: $2=online); no network
  local dir
  dir="$(cd "$1" && pwd)"
  [ -n "$UV" ] || die "uv is required (brew install uv; offline: the ark's uv)"
  verify_bundle "$dir" | sed 's/^/  ✓ bundle: /'   # pipefail + set -e: a refusal ends here
  mkdir -p "$OB_LSP_HOME/bin" "$OB_LSP_HOME/tools"
  UV_OFFLINE=1 UV_TOOL_DIR="$OB_LSP_HOME/tools" UV_TOOL_BIN_DIR="$OB_LSP_HOME/bin" \
    "$UV" tool install --force --offline --no-index --find-links "$dir/wheels" \
      --python "$(pin serena.python)" --constraints "$dir/constraints.txt" \
      "serena-agent==$(pin serena.version)" 2>&1 | tail -2
  [ -x "$SERENA_BIN" ] || die "uv tool install left no $SERENA_BIN (is python $(pin serena.python) installed? uv python find $(pin serena.python))"
  printf '%s\n' "$(pin serena.commit)" > "$OB_LSP_HOME/installed-commit"
  if [ "${2:-}" = online ]; then ok "installed $SERENA_BIN from the hash-checked files (uv: no index)"; return 0; fi
  ok "installed $SERENA_BIN from $dir (no network)"
  if [ -f "$dir/language_servers.tar.gz" ]; then
    mkdir -p "$SERENA_HOME_DIR"
    tar -C "$SERENA_HOME_DIR" -xzf "$dir/language_servers.tar.gz"
    ok "Serena's language servers (pyright) unpacked into $SERENA_HOME_DIR"
  else
    warn "the bundle carries no pyright: Python navigation needs npm online once"
  fi
}

# Write a bundle to $1 (absolute or relative; made if missing): the checked
# Serena clone's uv.lock and constraints, Serena's wheel, its uv.lock closure
# downloaded with pip --require-hashes, and MANIFEST.json. $2=1 also packs
# Serena's pyright from $SERENA_HOME_DIR. Used by `stage` and by the online
# `install --run` (which then installs from it with no index).
build_bundle() {
  local dir="$1" pack="$2" tmp pyv plat
  plat="$(host_platform)"
  mkdir -p "$dir/wheels"
  dir="$(cd "$dir" && pwd)"   # absolute: the uv export below runs from inside the clone
  tmp="$(mktemp -d "${TMPDIR:-/tmp}/ob-lsp.XXXXXX")"; _CLEAN="$_CLEAN $tmp"
  fetch_verified_serena "$tmp"
  cp "$tmp/serena/uv.lock" "$dir/uv.lock"
  (cd "$tmp/serena" && "$UV" export --frozen --no-dev --no-emit-project --format requirements-txt -o "$tmp/locked.txt" >/dev/null \
     && "$UV" export --frozen --no-dev --no-hashes --no-emit-project --format requirements-txt -o "$dir/constraints.txt" >/dev/null) \
    || { rm -rf "$tmp"; die "uv export failed"; }
  "$UV" build -q --wheel --python "$(pin serena.python)" --out-dir "$dir/wheels" "$tmp/serena" \
    || { rm -rf "$tmp"; die "building Serena's wheel failed"; }
  say "  → download the uv.lock closure (hash-checked)"
  "$UV" run -q --no-project --python "$(pin serena.python)" --with pip -- \
    python -m pip download -q --isolated --no-deps --require-hashes --index-url https://pypi.org/simple/ \
      -r "$tmp/locked.txt" -d "$dir/wheels" || { rm -rf "$tmp"; die "pip download failed"; }
  pyv="$("$UV" run -q --no-project --python "$(pin serena.python)" -- python -c 'import platform; print(platform.python_version())')"
  if [ "$pack" -eq 0 ]; then
    :   # an online install: Serena's own pyright, if any, is already in place
  elif [ -d "$SERENA_HOME_DIR/language_servers" ]; then
    tar -C "$SERENA_HOME_DIR" -czf "$dir/language_servers.tar.gz" language_servers
    ok "packed Serena's language servers from $SERENA_HOME_DIR"
  else
    warn "no $SERENA_HOME_DIR/language_servers here: the bundle carries no pyright (install --run here first, then stage again)"
  fi
  rm -rf "$tmp"
  "$PY" - "$dir" "$PINS" "$plat" "$pyv" <<'EOF'
import hashlib, json, os, sys, time
d, pins, plat, pyv = sys.argv[1:5]
p = json.load(open(pins))["serena"]
files = {}
for root, _, names in os.walk(d):
    for n in names:
        f = os.path.join(root, n)
        rel = os.path.relpath(f, d)
        if rel != "MANIFEST.json":
            files[rel] = hashlib.sha256(open(f, "rb").read()).hexdigest()
json.dump({"what": "openbeast-lsp offline bundle (scripts/lsp-bridge.sh stage)",
           "serena": p["tag"], "commit": p["commit"], "uv_lock_sha256": p["uv_lock_sha256"],
           "platform": plat, "python": pyv,
           "made_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "files": dict(sorted(files.items()))},
          open(os.path.join(d, "MANIFEST.json"), "w"), indent=1)
print("  ✓ %s/MANIFEST.json: %d files" % (d, len(files)))
EOF
}

cmd_install() {
  local with_servers=0 from="" commit lock tmp
  while [ $# -gt 0 ]; do
    case "$1" in
      --run) RUN=1 ;; --with-servers) with_servers=1 ;;
      --from) [ $# -ge 2 ] || die "install: --from needs a directory"; from="$2"; shift ;;
      *) die "install: unknown option $1" ;;
    esac; shift
  done
  commit="$(pin serena.commit)"; lock="$(pin serena.uv_lock_sha256)"
  say "openbeast-lsp install (Serena $(pin serena.tag), commit ${commit:0:12})"
  if [ -x "$SERENA_BIN" ] && [ "$(cat "$OB_LSP_HOME/installed-commit" 2>/dev/null)" = "$commit" ]; then
    ok "Serena $commit already installed"
  elif [ -n "$from" ]; then
    [ -d "$from" ] || die "install --from: no directory $from"
    if [ "$RUN" -eq 1 ]; then install_from "$from"
    else say "  would: check the bundle $from against the pins (commit, uv.lock, platform, every sha256), then uv tool install --offline from it into $OB_LSP_HOME"; fi
  elif [ "$RUN" -eq 1 ]; then
    is_offline && die "OFFLINE=true: install --run fetches from GitHub and PyPI. Install from a bundle instead: scripts/lsp-bridge.sh install --from DIR --run, with DIR made on an online machine of this platform by: scripts/lsp-bridge.sh stage DIR --run (docs/LSP_BRIDGE.md, Offline)"
    [ -n "$UV" ] || die "uv is required (brew install uv)"
    # Hash-checked, as the offline path is: build a bundle here (every
    # dependency downloaded with pip --require-hashes against uv.lock's
    # hashes), verify it, then install from it with no index. This used to
    # export the lock --no-hashes as constraints and let uv fetch every
    # transitive package from PyPI checked by version only.
    tmp="$(mktemp -d "${TMPDIR:-/tmp}/ob-lsp.XXXXXX")"; _CLEAN="$_CLEAN $tmp"
    build_bundle "$tmp/bundle" 0
    install_from "$tmp/bundle" online
    rm -rf "$tmp"
    ok "dependencies hash-checked against uv.lock"
  else
    say "  would: clone $(pin serena.repo) at $(pin serena.tag), check commit $commit and uv.lock, download its closure hash-checked (pip --require-hashes), uv tool install from those files into $OB_LSP_HOME"
  fi
  do_or_say "write Serena's config (read-only tools, no dashboard) in $SERENA_HOME_DIR" -- write_config
  # pyright comes from npm on first use: fetch it now, while online (offline-first)
  if [ -z "$from" ] && ! is_offline && command -v npm >/dev/null 2>&1; then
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

cmd_stage() {
  local dir="" plat
  while [ $# -gt 0 ]; do
    case "$1" in --run) RUN=1 ;; -*) die "stage: unknown option $1" ;; *) dir="$1" ;; esac; shift
  done
  [ -n "$dir" ] || die "stage: name a directory: scripts/lsp-bridge.sh stage DIR --run"
  plat="$(host_platform)"
  say "openbeast-lsp stage → $dir (Serena $(pin serena.tag), $plat, python $(pin serena.python))"
  if [ "$RUN" -ne 1 ]; then
    say "  would: clone $(pin serena.repo) at $(pin serena.tag), check commit and uv.lock, build Serena's wheel"
    say "  would: download uv.lock's closure for python $(pin serena.python) on $plat (pip --require-hashes)"
    say "  would: pack $SERENA_HOME_DIR/language_servers (pyright) when it is there"
    say "  would: write $dir/MANIFEST.json (sha256 of every file)"
    say "(dry run: add --run to do it)"
    return 0
  fi
  is_offline && die "OFFLINE=true: stage downloads from GitHub and PyPI; run it on an online machine of the target's platform"
  [ -n "$UV" ] || die "uv is required (brew install uv)"
  if [ -d "$dir" ] && [ -n "$(ls -A "$dir" 2>/dev/null)" ]; then die "stage: $dir is not empty"; fi
  build_bundle "$dir" 1
  dir="$(cd "$dir" && pwd)"
  verify_bundle "$dir" | sed 's/^/  ✓ bundle: /'
  say "done. Carry $dir to the offline machine ($plat), then: scripts/lsp-bridge.sh install --from $dir --run"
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
  stage) cmd_stage "$@" ;;
  config) [ "${1:-}" = --run ] && RUN=1; do_or_say "write Serena's config in $SERENA_HOME_DIR" -- write_config ;;
  uninstall) cmd_uninstall "$@" ;;
  -h|--help|help) awk 'NR>1 && /^#/ {sub(/^# ?/, ""); print; next} NR>1 {exit}' "$_self" ;;
  *) die "unknown command: $CMD (doctor|install|stage|config|uninstall)" ;;
esac
