#!/usr/bin/env bash
# beast-den — persistent terminals, held by tmux, on this host.
#
#   ./scripts/den.sh new shell [--cwd DIR] [--title T] [--dry-run] [--confirm SHA]
#   ./scripts/den.sh new opencode | watch-job <id> | watch-session <id> | cli <name>
#   ./scripts/den.sh ls [--all] [--json]
#   ./scripts/den.sh attach [-r] <tid>
#   ./scripts/den.sh kill <tid>
#   ./scripts/den.sh watch [<tid>...] [--for SECONDS] [--json]
#   ./scripts/den.sh opencode start|stop|status|doctor|unit|password-path|events
#
# A den terminal keeps running when you detach (tmux's prefix, then d) or
# lose the connection; `attach` picks it up again from any terminal on this
# host. `attach -r` observes only: no input reaches the program, and the
# viewer never resizes the window, whatever its own size.
#
# OFF unless BEAST_DEN=true (environment or openbeast.conf). The den uses its
# own tmux server, on a socket in a 0700 directory under .run/den/, started
# on demand with the committed scripts/den/tmux.conf; your own tmux server
# and ~/.tmux.conf are never touched. No network listener is opened.
#
# Recipes are resolved on this host; nothing here runs an arbitrary command:
#   shell           your login shell, in a directory under DEN_WORK_ROOTS
#                   (default: your home), never inside the live checkout
#   opencode        OpenCode, same directory rule
#   watch-job ID    follow a beast-chat job's log, read-only
#   watch-session ID  follow an agent session's transcript, read-only
#   cli NAME        an agent CLI allowlisted in .run/den-recipes.json (0600)
# Eval entry points (evals/profile.py, campaign.py, run_eval.py,
# benchmark_all.py) are refused; scripts/job.sh stays the measured path.
#
# `watch` prints status changes reported by the programs (OSC 7501, OSC 9,
# 777, 99, BEL). While it runs it also answers the OSC 7501 feature probe.
#
# Deliberately does NOT source lib/conf.sh (agents/den.py reads the few keys
# it needs itself): a read-only command must not mutate openbeast.conf, the
# same reasoning as scripts/job.sh and scripts/clients.sh.
#
# Bash 3.2-compatible.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="${REPO_DIR:-$(cd "$SCRIPT_DIR/.." && pwd)}"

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
# M5: OpenCode's own service behind the den gate (DEN_OPENCODE=true;
# docs/BEAST_DEN_OPENCODE.md).
if [[ "${1:-}" == "opencode" ]]; then
  shift
  exec "$PY" "$REPO_DIR/agents/den_opencode.py" "$@"
fi
exec "$PY" "$REPO_DIR/agents/den.py" "$@"
