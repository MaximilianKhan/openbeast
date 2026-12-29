#!/usr/bin/env bash
# A separate client entry point. Never start a listener or modify the default MCP.
set -euo pipefail
if [ "${BEAST_OPERATOR:-}" != true ]; then
  echo "beast-operator disabled (set BEAST_OPERATOR=true on this client)" >&2
  exit 2
fi
root="$(cd "$(dirname "$0")/.." && pwd -P)"
python="${OPENBEAST_OPERATOR_PYTHON:-$HOME/.openbeast-client/venv/bin/python}"
if [ ! -x "$python" ]; then
  echo "Install the OpenBeast client or set OPENBEAST_OPERATOR_PYTHON to its Python executable." >&2
  exit 2
fi
exec "$python" -E -s "$root/agents/beast_operator.py" "$@"
