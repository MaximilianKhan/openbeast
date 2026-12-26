#!/bin/bash
# MTP draft-depth profiler for Qwen3.8-27B-Uncensored (abliterated) Q5_K_M:
# scripts/profile-mtp.sh on serve-qwen38-27b-uncensored-mtp-q5.sh.
#
#   ./scripts/profile-qwen38-uncensored-mtp.sh          # sweep at the serve script's 262144 ctx
#   SWEEP_CTX=131072 ./scripts/profile-qwen38-uncensored-mtp.sh
#   SWEEP_N="1 2 4" ./scripts/profile-qwen38-uncensored-mtp.sh
#
# Sweeps --spec-draft-n-max over {none,1,2,4,6,8,10} (none = the no-MTP
# baseline) and reports, per config, the sustained DECODE tok/s, the draft
# acceptance rate + mean accepted length, and VRAM used. Greedy (temp 0, fixed
# seed) so the generated tokens are IDENTICAL across every n: a pure speed
# comparison. The launch is the serve script's own (profile-mtp.sh reads its
# -m, -c and flags), so the numbers are the ones the shipped script delivers.
#
# WHY THIS MODEL NEEDS ITS OWN SWEEP: the MTP head ships INSIDE the standard
# GGUF (qwen35.nextn_predict_layers = 1, tensors at blk.64.nextn.*, block_count
# 65 = 64 trunk + 1 nextn) — same layout as stock Qwen3.8-27B. But the trunk has
# been abliterated, and the nextn head drafts from the trunk it was trained
# beside. Abliteration edits the refusal direction out of the residual stream,
# which is exactly what the draft head predicts into, so draft acceptance can
# move even though the tensor layout is untouched. Stock Qwen3.8 peaks at n4
# (123.7 tok/s, 48% acceptance) while Qwen3.6-27B wanted n8 — the optimum is
# not a property of the architecture. MEASURE, don't inherit.
#
# Results: .run/qwen38-uncensored-mtp-results.txt (+ per-n launch logs).
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
case "${1:-}" in
  -h|--help) source "$SCRIPT_DIR/lib/usage.sh"; ob_usage "$0"; exit 0 ;;
esac
if [[ -f "$SCRIPT_DIR/lib/backend.sh" ]]; then
  source "$SCRIPT_DIR/lib/backend.sh"
  ob_llama_only "$(basename "$0")" || exit 0
fi
if [[ $# -gt 0 ]]; then
  echo "Unknown option: $1 (see --help) — this script takes no arguments (tune it with SWEEP_CTX / SWEEP_N)." >&2
  exit 2
fi
exec "$SCRIPT_DIR/profile-mtp.sh" --as "$(basename "$0")" --tag qwen38-uncensored-mtp \
  serve-qwen38-27b-uncensored-mtp-q5.sh
