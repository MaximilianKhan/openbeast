#!/usr/bin/env bash
# A separate client entry point. Never start a listener or modify the default MCP.
set -euo pipefail
entry=beast_operator.py
if [ "${BEAST_OPERATOR_V2:-}" = true ] || [ -e "${XDG_CONFIG_HOME:-$HOME/.config}/openbeast/v2/installed" ]; then
  entry=op_client.py
fi
case "$entry:${1:-}" in
  op_client.py:off|op_client.py:drain|op_client.py:private|op_client.py:status|op_client.py:compare|op_client.py:diagnostics|op_client.py:on|op_client.py:release) ;;
  *) if [ "${BEAST_OPERATOR:-}" != true ]; then
  echo "beast-operator disabled (set BEAST_OPERATOR=true on this client)" >&2
  exit 2
fi ;;
esac
root="$(cd "$(dirname "$0")/.." && pwd -P)"
python="${OPENBEAST_OPERATOR_PYTHON:-$HOME/.openbeast-client/venv/bin/python}"
if [ ! -x "$python" ]; then
  echo "Install the OpenBeast client or set OPENBEAST_OPERATOR_PYTHON to its Python executable." >&2
  exit 2
fi
exec "$python" -E -s "$root/agents/$entry" "$@"
