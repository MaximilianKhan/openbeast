#!/bin/bash
# OpenBeast — weights directory resolver.
#
# Sourced by every model launch script to decide WHERE the .gguf weight files
# live. Weights are large (10s of GB each), so users should not have to copy
# them into the repo. This resolves a WEIGHTS_DIR from several sources so the
# same checkout works whether your weights sit on an NVMe, a USB drive, a NAS
# mount, or right next to the repo.
#
# Resolution order (first match wins):
#   1. $OPENBEAST_WEIGHTS_DIR       — env var, highest priority (per-shell override)
#   2. WEIGHTS_DIR= in openbeast.conf — repo-root config file (persistent, gitignored)
#   3. $REPO_DIR/weights            — legacy in-repo dir, IF it exists (back-compat)
#   4. $REPO_DIR/../weights         — default for a fresh clone: a sibling folder
#                                     next to the openbeast checkout
#
# Paths may use ~ and may be relative (resolved against the repo root).
#
# Requires REPO_DIR to be set before sourcing.

: "${REPO_DIR:?REPO_DIR must be set before sourcing lib/weights.sh}"

# Expand a leading ~ to $HOME (POSIX-safe; no eval).
_ob_expand_tilde() {
  case "$1" in
    "~")    printf '%s\n' "$HOME" ;;
    "~/"*)  printf '%s\n' "$HOME/${1#\~/}" ;;
    *)      printf '%s\n' "$1" ;;
  esac
}

# Read KEY's value from openbeast.conf, if present, WITHOUT sourcing
# lib/conf.sh (which mints and appends a SearXNG secret on first use).
# Ignores comments and surrounding whitespace/quotes; last assignment wins.
# Named apart from conf.sh's _ob_conf_value so sourcing both never shadows it.
_ob_weights_conf_key() {
  local key="$1" conf="$REPO_DIR/openbeast.conf"
  [[ -f "$conf" ]] || return 1
  local line
  line="$(grep -E "^[[:space:]]*${key}[[:space:]]*=" "$conf" | tail -n1)" || return 1
  [[ -n "$line" ]] || return 1
  # strip key, leading/trailing space, and matching quotes
  line="${line#*=}"
  line="${line#"${line%%[![:space:]]*}"}"   # ltrim
  line="${line%"${line##*[![:space:]]}"}"   # rtrim
  # A quoted value may be followed by a `# comment` (openbeast.conf.example;
  # the same rule as lib/conf.sh's _ob_conf_value): take what is in the quotes.
  local q="${line:0:1}" rest after
  if [[ "$q" == '"' || "$q" == "'" ]]; then
    rest="${line:1}"
    if [[ "$rest" == *"$q"* ]]; then
      after="${rest#*"$q"}"
      after="${after#"${after%%[![:space:]]*}"}"
      if [[ -z "$after" || "$after" == \#* ]]; then
        line="${rest%%"$q"*}"
        [[ -n "$line" ]] || return 1
        printf '%s\n' "$line"
        return 0
      fi
    fi
  fi
  line="${line#\"}"; line="${line%\"}"
  line="${line#\'}"; line="${line%\'}"
  [[ -n "$line" ]] || return 1
  printf '%s\n' "$line"
}

# WEIGHTS_DIR is a directory, so an unquoted trailing ` # comment` is a
# comment here, as bash and lib/tailnet_policy.sh read it:
# `WEIGHTS_DIR=/mnt/nvme/gguf   # fast disk` used to resolve to the path
# "/mnt/nvme/gguf   # fast disk", and the -d guard below then aborted every
# serve and run script (review U073-2). Only for this key:
# _ob_weights_conf_key serves other keys too, whose values may hold " #".
_ob_read_conf() {
  local d
  d="$(_ob_weights_conf_key WEIGHTS_DIR)" || return 1
  [[ "$d" == \#* ]] && return 1          # `WEIGHTS_DIR=  # later`: unset
  d="${d%%[[:space:]]#*}"
  d="${d%"${d##*[![:space:]]}"}"         # rtrim
  [[ -n "$d" ]] || return 1
  printf '%s\n' "$d"
}

_ob_resolve_weights_dir() {
  local dir=""
  if [[ -n "${OPENBEAST_WEIGHTS_DIR:-}" ]]; then
    dir="$OPENBEAST_WEIGHTS_DIR"
  elif dir="$(_ob_read_conf)"; then
    : # dir set from conf
  elif [[ -d "$REPO_DIR/weights" ]]; then
    dir="$REPO_DIR/weights"
  else
    dir="$REPO_DIR/../weights"
  fi

  dir="$(_ob_expand_tilde "$dir")"
  # Make relative paths relative to the repo root.
  case "$dir" in
    /*) ;;                       # already absolute
    *)  dir="$REPO_DIR/$dir" ;;
  esac
  printf '%s\n' "$dir"
}

WEIGHTS_DIR="$(_ob_resolve_weights_dir)"
export WEIGHTS_DIR

# Friendly guard: if the resolved dir is missing, tell the user exactly how to
# point OpenBeast at their weights instead of failing later with a cryptic
# "model not found" from llama.cpp.
#
# Escape hatch for bootstrap.sh (whose JOB is to create the dir on a fresh
# machine): with OPENBEAST_WEIGHTS_MKDIR=1 the missing dir is created instead
# of being fatal — this file is sourced, so `exit 1` would kill the caller.
if [[ ! -d "$WEIGHTS_DIR" ]]; then
  if [[ "${OPENBEAST_WEIGHTS_MKDIR:-0}" == "1" ]]; then
    mkdir -p "$WEIGHTS_DIR" || {
      echo "Error: could not create weights directory: $WEIGHTS_DIR" >&2
      exit 1
    }
  else
    echo "Error: weights directory not found: $WEIGHTS_DIR" >&2
    echo "" >&2
    echo "Point OpenBeast at your weights in one of these ways:" >&2
    echo "  • export OPENBEAST_WEIGHTS_DIR=/path/to/weights" >&2
    echo "  • set WEIGHTS_DIR=/path/to/weights in $REPO_DIR/openbeast.conf" >&2
    echo "    (copy openbeast.conf.example to get started)" >&2
    echo "  • create the default sibling folder: $REPO_DIR/../weights" >&2
    exit 1
  fi
fi
