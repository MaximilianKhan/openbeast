#!/usr/bin/env bash
# Which OpenBeast release a checkout (or a client copy) is.
#
# Sourced by start.sh (--version), scripts/doctor.sh (the "Release" row),
# scripts/client.sh (`version`) and scripts/setup-client.sh (the recorded
# source commit). Bash 3.2-compatible: client.sh and setup-client.sh run on
# macOS's /bin/bash. Reads only; never touches the network.
#
# The release is the root VERSION file (bumped in each release PR; the newest
# docs/RELEASE_NOTES_vX.md must match it, tests/test_release_version.py). The
# commit comes from git when the directory is a checkout; a copy without
# .git (an unpacked archive used in place) falls back to a file that records
# it, written by setup-client.sh as $CLIENT_DIR/source-commit.

# ob_release_version <repo>: the VERSION string, or "unknown".
ob_release_version() {
  _orv=""
  [ -f "$1/VERSION" ] && _orv="$(sed -n '1{s/[[:space:]]//g;p;}' "$1/VERSION" 2>/dev/null)"
  case "$_orv" in
    [0-9]*.[0-9]*.[0-9]*) printf '%s\n' "$_orv" ;;
    *) echo unknown ;;
  esac
}

# ob_release_commit <repo> [recorded-file]: the 12-hex short commit of the
# checkout, else the one the recorded file holds, else "".
ob_release_commit() {
  _orc=""
  # Only the directory's own .git (a dir, or a linked worktree's file): git
  # alone walks up, and a copy without .git inside another repo (a dotfiles
  # repo in $HOME) would name that repo's commit instead of the recorded one.
  if [ -e "$1/.git" ] && command -v git >/dev/null 2>&1; then
    _orc="$(git -C "$1" rev-parse --verify -q --short=12 'HEAD^{commit}' 2>/dev/null || true)"
  fi
  if [ -z "$_orc" ] && [ -n "${2:-}" ] && [ -f "$2" ]; then
    _orc="$(sed -n '1{s/[[:space:]]//g;p;}' "$2" 2>/dev/null | cut -c1-12)"
  fi
  case "$_orc" in
    *[!0-9a-f]*|"") echo "" ;;
    *) printf '%s\n' "$_orc" ;;
  esac
}

# ob_release_line <repo> [recorded-file]: one human line —
#   "release 2.0.0 + 37 commits, 77636a92abcd"   (a checkout past its tag)
#   "release 2.0.0, 8ee95cd5abcd"                (on the tag, or no tag here)
#   "release 2.0.0 (commit unknown)"             (no git, nothing recorded)
# "N commits" counts from the tag vVERSION; a shallow client copy has no
# tags, so it shows the version and commit only.
ob_release_line() {
  _orl_v="$(ob_release_version "$1")"
  _orl_c="$(ob_release_commit "$1" "${2:-}")"
  _orl_n=""
  if [ -n "$_orl_c" ] && [ "$_orl_v" != unknown ] && [ -e "$1/.git" ] \
     && git -C "$1" rev-parse --verify -q "refs/tags/v$_orl_v" >/dev/null 2>&1; then
    _orl_n="$(git -C "$1" rev-list --count "v$_orl_v..HEAD" 2>/dev/null || true)"
  fi
  if [ -z "$_orl_c" ]; then
    echo "release $_orl_v (commit unknown)"
  elif [ -n "$_orl_n" ] && [ "$_orl_n" != 0 ]; then
    if [ "$_orl_n" = 1 ]; then
      echo "release $_orl_v + 1 commit, $_orl_c"
    else
      echo "release $_orl_v + $_orl_n commits, $_orl_c"
    fi
  else
    echo "release $_orl_v, $_orl_c"
  fi
}
