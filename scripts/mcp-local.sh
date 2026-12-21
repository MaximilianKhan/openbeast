#!/usr/bin/env bash
# The checkout's own tool server for OpenCode's project config (opencode.json,
# mcp "local-tools"), started with a Python that can import its dependencies.
#
# A bare `python3 agents/mcp_server.py` died on client machines: there
# python3 is usually Homebrew's newest, with no `mcp` package (2026-12-20,
# "local-tools is broken" on the Mac), while the rig's and the Sparks'
# python3 have it. The first interpreter that imports `mcp` wins:
#   1. $OPENBEAST_MCP_PYTHON           an explicit choice
#   2. ~/.openbeast-client/venv        the client's hash-pinned venv
#   3. python3, python3.13, python3.12, python3.11 on PATH
# Nothing found: one clear line on stderr and exit 1 (OpenCode shows it).
set -u
repo="$(cd "$(dirname "$0")/.." && pwd)"
for py in "${OPENBEAST_MCP_PYTHON:-}" "$HOME/.openbeast-client/venv/bin/python3" \
          python3 python3.13 python3.12 python3.11; do
  [ -n "$py" ] || continue
  command -v "$py" >/dev/null 2>&1 || [ -x "$py" ] || continue
  if "$py" -c 'import mcp' >/dev/null 2>&1; then
    exec "$py" "$repo/agents/mcp_server.py" "$@"
  fi
done
echo "local-tools: no Python with the 'mcp' package (set OPENBEAST_MCP_PYTHON, or install the client: scripts/setup-client.sh; or pip install -r agents/requirements.txt)" >&2
exit 1
