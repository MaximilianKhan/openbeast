#!/usr/bin/env bash
# beast-den — the OPTIONAL herdr-core backend (DEN_BACKEND=herdr).
#
#   ./scripts/den/herdr.sh install --from <ark drive|tarball> [--prefix DIR] [--run]
#   ./scripts/den/herdr.sh check [--json]      the pin, the den's core, your own herdr configs
#   ./scripts/den/herdr.sh status [--json]     is the den's herdr-core running
#   ./scripts/den/herdr.sh shred [--run]       overwrite + remove the den core's state
#   ./scripts/den/herdr.sh scan <binary>       sha256, pin, network-code markers
#   ./scripts/den/herdr.sh pin                 the pinned version and hashes
#
# tmux is the default holder; nothing here is needed unless you set
# DEN_BACKEND=herdr in openbeast.conf. docs/HERDR_BACKEND.md says why you
# might, and what it costs.
#
# Offline by construction: install reads a tarball from the ark drive
# (files/herdr-core/<version>/<platform>/) or a path you give, checks its
# sha256 against the pin in agents/den_herdr.py, unpacks the bare binary and
# its licence files into ~/.local/opt/herdr-core-<version>/, and checks the
# binary's own sha256. It never downloads, never runs `hc update`, never
# runs the installer script, and never runs the binary. Every command that
# writes is a dry run unless --run.
#
# Refuses as root and inside a den terminal. Bash 3.2-compatible; it never
# sources lib/conf.sh (agents/den.py reads the few keys it needs itself).

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="${REPO_DIR:-$(cd "$SCRIPT_DIR/../.." && pwd)}"

case "${1:-}" in
  ""|-h|--help|help)
    sed -n '3,9p' "$0" | sed 's/^# \{0,1\}//'
    exit 0 ;;
esac

PY="${OPENBEAST_PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "ERROR: python3 is required" >&2
  exit 2
fi
export OPENBEAST_REPO_DIR="${OPENBEAST_REPO_DIR:-$REPO_DIR}"
exec "$PY" "$REPO_DIR/agents/den_herdr.py" "$@"
