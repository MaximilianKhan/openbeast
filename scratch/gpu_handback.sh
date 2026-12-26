#!/bin/bash
# Wait for the live eval cell to finish, then make sure the GPU is actually
# free — llama-server gone AND its VRAM released, which are not the same
# moment (the ops lesson from 2026-09-11: pkill returns long before the
# allocator gives the memory back).
set -uo pipefail
cd "${OB_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
L=scratch/logs/campaign; BENCH=${1:?pid}
say() { echo "[$(date +%F' '%T)] $*" | tee -a "$L/gpu-handback.log"; }

say "waiting for cell P0a (pid $BENCH) to finish; nothing else is queued"
while kill -0 "$BENCH" 2>/dev/null; do sleep 30; done
say "cell P0a exited"

# benchmark_all stops its own server, but confirm rather than assume.
for i in $(seq 1 20); do
  pgrep -x llama-server >/dev/null 2>&1 || break
  [ "$i" -eq 1 ] && say "llama-server still up — asking it to stop"
  pkill -x llama-server 2>/dev/null || true
  sleep 3
done
pgrep -x llama-server >/dev/null 2>&1 && { say "llama-server ignored SIGTERM — SIGKILL"; pkill -9 -x llama-server 2>/dev/null || true; }

# VRAM: wait for it to actually drain, don't just report the first reading.
# The busiest GPU counts (one line per card), and an empty or non-numeric
# answer (nvidia-smi missing or failing, e.g. after an Xid) is UNKNOWN, never
# free: "GPU FREE" is printed only for a reading under 2000 MiB.
used=""
for i in $(seq 1 40); do
  used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -n1)
  [[ "$used" =~ ^[0-9]+$ ]] && [ "$used" -lt 2000 ] && break
  sleep 3
done
if ! [[ "$used" =~ ^[0-9]+$ ]]; then
  say "VRAM UNKNOWN — nvidia-smi gave no reading ('${used}'); NOT handing back"; exit 1
fi
if [ "$used" -ge 2000 ]; then
  say "VRAM still ${used} MiB after 120 s — NOT handing back"; exit 1
fi
say "GPU FREE — ${used} MiB in use (desktop only), no eval processes left"
say "row banked: $(ls -t evals/results/eval-qwen3-8-27b-uncensored-q5-k-m-*.json 2>/dev/null | head -1)"
say "resume when you want it back: bash scratch/tier3_zig_ab.sh  (5 cells left)"
