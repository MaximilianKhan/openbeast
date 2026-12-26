#!/bin/bash
# OpenBeast extension system (ODS-absorbed, docs/TODO.md).
#
# An extension is an OPTIONAL service that attaches to the stack without editing
# core files — the sanctioned way to add anything beyond the opinionated core,
# so the core stays lean. Each lives in extensions/<name>/ with:
#
#   manifest          KEY=value metadata (required): NAME, DESCRIPTION, KIND
#                     KIND is 'compose' (a docker-compose fragment) or
#                     'process' (a script start.sh runs in the background).
#   compose.yaml      KIND=compose: a compose fragment merged via `-f`.
#   run.sh            KIND=process: launched in the background by start.sh;
#                     must exec its server in the foreground (start.sh reaps it).
#
# Enabled extensions are listed in openbeast.conf `EXTENSIONS="a b"` (resolved
# by lib/conf.sh, space-separated). scripts/ext.sh is the enable/disable CLI.
#
# Requires REPO_DIR set. Sourced by start.sh, stop.sh, and scripts/ext.sh.
: "${REPO_DIR:?REPO_DIR must be set before sourcing lib/extensions.sh}"

_OB_EXT_DIR="$REPO_DIR/extensions"

# One metadata value from an extension manifest. $1=name $2=key.
ob_ext_meta() {
  local f="$_OB_EXT_DIR/$1/manifest" v
  [[ -f "$f" ]] || return 1
  v="$(grep -E "^[[:space:]]*$2[[:space:]]*=" "$f" | tail -1)" || return 1
  v="${v#*=}"; v="${v#"${v%%[![:space:]]*}"}"; v="${v%\"}"; v="${v#\"}"
  printf '%s\n' "$v"
}

# All extensions present on disk, one name per line (sorted).
ob_ext_available() {
  [[ -d "$_OB_EXT_DIR" ]] || return 0
  # A glob, not `find -printf` (GNU-only: BSD find on a Mac printed nothing,
  # with the error hidden). The glob also skips dot-directories. `|| continue`,
  # not `&&`: with no subdirectory the unmatched glob's failed test would be
  # the loop's status, and under pipefail a `$(ob_ext_available)` aborted.
  local d
  for d in "$_OB_EXT_DIR"/*/; do
    [[ -d "$d" ]] || continue
    basename "$d"
  done | sort
}

# Enabled extensions that actually exist on disk, one name per line. Reads the
# EXTENSIONS conf value (space-separated); silently skips names with no dir.
# A word that is not a plain name (^[A-Za-z0-9][A-Za-z0-9_-]*$ — the rule
# ext.sh enforces) is skipped WITH a warning: a hand-edited `dashboard/`,
# `../x` or `*` would otherwise flow into every consumer below as a path
# fragment — compose `-f` args, pidfile names, run.sh lookups. Split with
# `read -a`, not an unquoted `for … in $EXTENSIONS`, which glob-expanded a
# `*` into whatever files sat in the caller's cwd.
ob_ext_enabled() {
  local name words=()
  read -r -a words <<< "${EXTENSIONS:-}" || true
  for name in ${words[@]+"${words[@]}"}; do
    if [[ ! "$name" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]]; then
      echo "Warning: ignoring invalid extension name '$name' in EXTENSIONS (letters, digits, - and _ only)" >&2
      continue
    fi
    [[ -d "$_OB_EXT_DIR/$name" ]] && printf '%s\n' "$name"
  done
  return 0
}

ob_ext_is_enabled() { # $1=name -> 0 if enabled
  local n; for n in $(ob_ext_enabled); do [[ "$n" == "$1" ]] && return 0; done; return 1
}

# `-f <path>` args for every enabled compose-kind extension (for `docker
# compose`). Emits nothing if none — callers prepend the core -f themselves.
ob_ext_compose_args() {
  local name
  while IFS= read -r name; do
    [[ -z "$name" ]] && continue
    if [[ "$(ob_ext_meta "$name" KIND)" == "compose" && -f "$_OB_EXT_DIR/$name/compose.yaml" ]]; then
      printf -- '-f\n%s\n' "$_OB_EXT_DIR/$name/compose.yaml"
    fi
  done < <(ob_ext_enabled)
}

# Enabled process-kind extension names, one per line.
ob_ext_processes() {
  local name
  while IFS= read -r name; do
    [[ -z "$name" ]] && continue
    [[ "$(ob_ext_meta "$name" KIND)" == "process" && -x "$_OB_EXT_DIR/$name/run.sh" ]] && printf '%s\n' "$name"
  done < <(ob_ext_enabled)
}
