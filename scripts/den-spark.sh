#!/usr/bin/env bash
# beast-den M4 — Spark enablement for the den on this host.
#
#   ./scripts/den-spark.sh status [--json]          settings, thresholds, MemAvailable, warnings
#   ./scripts/den-spark.sh budget --low GIB [--drift GIB]   DEN_MEM_MAX from a measured low
#   ./scripts/den-spark.sh gate [RECIPE]            would a new terminal start now?
#   ./scripts/den-spark.sh boot-gate                may the den's tmux server start now?
#   ./scripts/den-spark.sh shed [--once] [--for S] [--dry-run]   the memory shedder
#   ./scripts/den-spark.sh drain [--reason R] [--mode all|agents|off] [--include-pinned] [--dry-run]
#   ./scripts/den-spark.sh pin|unpin <tid>          the shedder and drains skip a pinned terminal
#   ./scripts/den-spark.sh pins
#   ./scripts/den-spark.sh units [--install DIR]    the den's systemd user units (never enabled)
#
# OFF unless BEAST_DEN=true, and each control below has its own key
# (DEN_SPARK=true turns them all on): DEN_SHED, DEN_SCOPES, DEN_SERVER_UNIT,
# DEN_BOOT_GATE, DEN_DRAIN, DEN_MAX_AGENT_TERMINALS (agents/den_spark.py,
# docs/BEAST_DEN.md §15). `budget` works with the den off.
#
# The thresholds come from memguard's floor (2.5 GiB, recipe-engines.json):
# spawn gate floor+2, stop terminals at floor+1.5 (agent-type and newest
# first), kill every non-pinned terminal at floor+1. The kill margin is not
# a setting. `status` (and doctor) warn when MemAvailable now is under the
# spawn gate, and `budget` when the measured low is: on the 1214 family's
# accepted 3.5 GiB floor the den has no headroom (docs/BEAST_DEN.md §15).
#
# `drain --hook` is what beast-spark, engine.sh and spark-os-update.sh call
# before they stop a model or reboot: it never fails its caller and says
# nothing when the den is off.
#
# Offline: nothing here uses the network. Never as root.
# Deliberately does NOT source lib/conf.sh (agents/den.py reads the keys).
# Bash 3.2-compatible.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="${REPO_DIR:-$(cd "$SCRIPT_DIR/.." && pwd)}"

case "${1:-}" in
  ""|-h|--help|help)
    sed -n '3,12p' "$0" | sed 's/^# \{0,1\}//'
    exit 0 ;;
esac

PY="${OPENBEAST_PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  # A hook must never fail its caller for want of python.
  for a in "$@"; do [[ "$a" == --hook ]] && exit 0; done
  echo "ERROR: python3 is required" >&2
  exit 2
fi
export OPENBEAST_REPO_DIR="${OPENBEAST_REPO_DIR:-$REPO_DIR}"
exec "$PY" "$REPO_DIR/agents/den_spark.py" "$@"
