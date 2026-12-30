#!/bin/bash
# Nightly read-only observer. See docs/BEAST_REFRESH.md.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
for py in "${OPENBEAST_PYTHON:-}" python3.15 python3.14 python3.13 python3.12 python3.11 python3; do
    if [[ -n "$py" ]] && command -v "$py" >/dev/null &&
       "$py" -I -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
        exec "$py" -I "$root/agents/refresh.py" "$@"
    fi
done
echo 'beast-refresh needs Python 3.11+ (set OPENBEAST_PYTHON)' >&2
exit 2
