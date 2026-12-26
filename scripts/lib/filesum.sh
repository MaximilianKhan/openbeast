#!/bin/bash
# OpenBeast — portable file size and sha256, for scripts that run on Linux
# rigs AND macOS clients. Defines functions only; nothing runs at source time,
# so any script can source it (lib/weights.sh cannot be: it exits when the
# weights directory is missing).
#
# Why: `stat -c%s` and `sha256sum` are GNU-only. On a Mac, BSD stat rejects
# -c and prints nothing, which made fetch-weight.sh read an empty size and
# DELETE a correct multi-GB download as a "SIZE MISMATCH", and made
# verify-weights.sh abort under set -e before it verified anything.

# ob_fsize <path> — byte size of the file a path names, FOLLOWING symlinks
# (a weight is often a symlink into an HF blob store; the link's own length
# is not its size). Prints nothing and returns 1 when the file is unreadable,
# so a caller can tell "unknown" from a real number.
ob_fsize() {
  local b
  b="$(stat -L -c%s -- "$1" 2>/dev/null)" || b=""
  [[ "$b" =~ ^[0-9]+$ ]] || b="$(stat -L -f%z -- "$1" 2>/dev/null)" || b=""
  [[ "$b" =~ ^[0-9]+$ ]] || b="$(wc -c < "$1" 2>/dev/null | tr -d ' ')" || b=""
  [[ "$b" =~ ^[0-9]+$ ]] || return 1
  printf '%s\n' "$b"
}

# ob_sha256 <path> — lowercase hex sha256 of a file: sha256sum (GNU
# coreutils), else shasum -a 256 (macOS). Prints nothing and returns 1 when
# neither tool works on the file.
ob_sha256() {
  local out
  out="$(sha256sum -- "$1" 2>/dev/null)" || out=""
  out="${out%% *}"
  if ! [[ "$out" =~ ^[0-9a-f]{64}$ ]]; then
    out="$(shasum -a 256 -- "$1" 2>/dev/null)" || out=""
    out="${out%% *}"
  fi
  [[ "$out" =~ ^[0-9a-f]{64}$ ]] || return 1
  printf '%s\n' "$out"
}
