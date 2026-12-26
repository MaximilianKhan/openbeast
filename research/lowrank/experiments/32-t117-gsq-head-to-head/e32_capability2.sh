#!/bin/bash
# E32 capability chain v2 — IQ3 pair only, STABILITY-HARDENED:
# -np 1 (single slot; the crashes appeared under -np 6 concurrent
# kernels) + --jobs 1, and a per-row validity stamp: any CUDA error in
# the serve log marks the row INVALID. The zero-token / harness-death
# audit is e32_cap_verdict.py's (scratch/row_validity.py), not this
# script's; read every row through it.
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
row() {
  local alias="$1" gguf="$2"
  local slog="$LOGS/e32v2-serve-$alias.log"
  echo "[$(date +%F' '%T)] ROW START $alias (np1)"
  start_server "$alias" "$gguf" "$slog" -np 1 || return 0
  python3 -u evals/run_eval.py --suite v5-fast --jobs 1 \
    --base-url "http://localhost:$PORT/v1" > "$LOGS/e32v2-cap-$alias.log" 2>&1
  local rc=$?
  # grep -c prints 0 AND exits 1 on no match: `|| echo 0` made that "0\n0"
  local crashes; crashes=$(grep -c "CUDA error" "$slog" 2>/dev/null || true)
  crashes=${crashes:-0}
  echo "[$(date +%F' '%T)] ROW EXIT $rc $alias — serve CUDA errors: $crashes $( [ "$crashes" -gt 0 ] && echo '→ ROW INVALID' || echo '→ row clean so far' )"
  stop_server
  return 0
}
echo "=== capability v2 (np1) start $(date +%F' '%T) ==="
row GSQ-RCO-IQ3S-np1 "$S/Qwen3.8-27B-GSQ-RCO-IQ3_S.gguf"
row UD-IQ3S-np1      "$S/Qwen3.8-27B-UD-IQ3_S.gguf"
echo "=== capability v2 complete $(date +%F' '%T) ==="
