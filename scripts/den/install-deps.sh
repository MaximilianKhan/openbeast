#!/bin/bash
# beast-den's host software from the ark, with the network off (D10).
#
#   ./scripts/den/install-deps.sh verify --from DIR [--only tmux|xterm]
#   ./scripts/den/install-deps.sh plan   --from DIR [--prefix P] [--bindir B]
#   ./scripts/den/install-deps.sh tmux   --from DIR [--prefix ~/.local/opt] [--bindir ~/.local/bin] [--jobs N] [--force]
#   ./scripts/den/install-deps.sh xterm  --from DIR [--vendor-dir D] [--write]
#
# DIR is an ark drive filled with `./scripts/ark.sh fetch --to DIR` (the
# tarballs sit under files/<entry>/<version>/any/), or any folder holding
# them. Every tarball is checked against scripts/den/deps.lock.json before it
# is opened, and against the drive's ark.lock when there is one.
#
#   tmux   builds libevent 2.1.13 and ncurses 6.6 (static) and tmux 3.8 into
#          ~/.local/opt/<name>-<version>, then links ~/.local/bin/tmux, where
#          the den finds it with no setting. Linux aarch64/x86_64 and macOS.
#          Needs cc and make; pkg-config is optional. No sudo, no network.
#   xterm  re-derives agents/chat_ui/vendor/xterm/ from the two npm tarballs
#          and compares every file with VENDOR.lock; --write restores one that
#          is missing or different.
#
# Runbook: docs/BEAST_DEN_DEPS.md. Nothing here updates itself, and nothing
# runs on a schedule. Bash 3.2-compatible.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ $# -eq 0 || "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'
  [[ $# -eq 0 ]] && exit 2 || exit 0
fi

pick_python() {
  local c
  for c in "${OPENBEAST_PYTHON:-}" python3.14 python3.13 python3.12 python3.11 python3.10 python3 /usr/bin/python3; do
    [[ -n "$c" ]] || continue
    if command -v "$c" >/dev/null 2>&1 \
       && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
      printf '%s\n' "$c"
      return 0
    fi
  done
  return 1
}

PY="$(pick_python)" || { echo "ERROR: no python >= 3.9 found (set OPENBEAST_PYTHON, or use the ark drive's ./ark, which carries one)" >&2; exit 2; }
exec "$PY" -I "$HERE/install_deps.py" "$@"
