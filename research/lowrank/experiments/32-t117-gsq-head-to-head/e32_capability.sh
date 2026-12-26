#!/bin/bash
# E32 step (e): v5-fast capability rows for the T1.17 artifacts.
# Leaderboard-ineligible research rows (run_eval standalone never touches
# leaderboard.json). Era: capped 20480 explicitly (serve.sh alone doesn't
# bake it), b10865, same as the 09-09/10 campaign cells.
# Order: IQ3 pair first (their card's task-lossless + beats-UD claims),
# IQ2 pair second. ~3.5h/row on 3.8-class verbosity ≈ 14h total.
# HISTORICAL (2026-09, Qwen3.8 era); do not run on a serving rig. It runs
# its own llama-server on a dedicated port (E32_PORT, default 8090),
# refuses if anything already answers there, stops only the pid it
# started (never `pkill -f llama-server`), and writes logs to logs/ next
# to this file. It still ignores the eval-arm lock and the rig's VRAM
# rule, so it exits at once unless E32_FORCE=1.
set -uo pipefail
if [ "${E32_FORCE:-}" != 1 ]; then
  echo "$(basename "$0"): historical E32 chain; refusing to run (set E32_FORCE=1" \
       "on a box with nothing else on the GPU)" >&2
  exit 1
fi
E32=$(cd "$(dirname "$0")" && pwd)
OB=${OPENBEAST_ROOT:-$(cd "$E32/../../../.." && pwd)}
WEIGHTS=${WEIGHTS:-$OB/weights}
S=$WEIGHTS/research-staging
PORT=${E32_PORT:-8090}
LOGS=$E32/logs
mkdir -p "$LOGS"
cd "$OB" || exit 1
# start_server <alias> <gguf> <serve log> [serve.sh args] -> SPID, or return 1
start_server() {
  local alias="$1" gguf="$2" slog="$3"; shift 3
  if curl -s -o /dev/null --max-time 3 "http://localhost:$PORT/health"; then
    echo "[$(date +%T)] REFUSED $alias: something already serves :$PORT" >&2
    return 1
  fi
  nohup scripts/serve.sh -m "$gguf" -a "$alias" -c 262144 -p "$PORT" "$@" \
    --reasoning-budget 20480 > "$slog" 2>&1 &
  SPID=$!
  for _ in $(seq 1 90); do
    kill -0 "$SPID" 2>/dev/null || break        # ours died: stop polling
    curl -sf --max-time 3 "http://localhost:$PORT/health" >/dev/null 2>&1 && return 0
    sleep 2
  done
  echo "[$(date +%T)] SERVER FAILED $alias (see $slog)"
  stop_server; return 1
}
stop_server() { kill "$SPID" 2>/dev/null || true; wait "$SPID" 2>/dev/null || true; }
row() { # row <alias> <gguf>
  local alias="$1" gguf="$2"
  echo "[$(date +%F' '%T)] ROW START $alias"
  start_server "$alias" "$gguf" "$LOGS/e32-serve-$alias.log" || return 0
  python3 -u evals/run_eval.py --suite v5-fast --jobs 4 \
    --base-url "http://localhost:$PORT/v1" > "$LOGS/e32-cap-$alias.log" 2>&1
  echo "[$(date +%F' '%T)] ROW EXIT $? $alias"
  stop_server
  return 0
}
echo "=== capability chain start $(date +%F' '%T) ==="
row GSQ-RCO-IQ3S-research "$S/Qwen3.8-27B-GSQ-RCO-IQ3_S.gguf"
row UD-IQ3S-research      "$S/Qwen3.8-27B-UD-IQ3_S.gguf"
row GSQ-RCO-IQ2XS-research "$S/Qwen3.8-27B-GSQ-RCO-IQ2_XS.gguf"
row UD-IQ2S-research      "$S/Qwen3.8-27B-UD-IQ2_S.gguf"
echo "=== capability chain complete $(date +%F' '%T) ==="
