#!/bin/bash
# MTP draft-depth profiler for the Heretic v2 (llmfan46) MTP build:
# scripts/profile-mtp.sh on serve-heretic-v2-27b-mtp-q5.sh.
#
#   ./scripts/profile-heretic-v2-mtp.sh q5     # profile the Q5_K_M GGUF
#   SWEEP_CTX=200000 ./scripts/profile-heretic-v2-mtp.sh q5
#   SWEEP_N="none 4 8" ./scripts/profile-heretic-v2-mtp.sh q5
#
# q5 is the only quant: the Q6_K weight was pruned 2026-08-20 (dominated by
# Q5) and nothing pins, fetches or serves it any more.
#
# Sweeps --spec-draft-n-max over {none,1,2,4,6,8,10} (none = the no-MTP
# baseline) and reports, per config, the sustained DECODE tok/s, the draft
# acceptance rate + mean accepted length, and VRAM used, at the serve
# script's own launch (its -m, -c and flags: -fa on, -ngld 99, the q4_0 draft
# cache). Greedy (temp 0, fixed seed), so only the draft depth varies.
#
# NOTE: these preserve the NATIVE Qwen3.6 MTP heads (unlike DavidAU's modified
# NEO head that peaked at n2), so the optimum may sit deeper (base unsloth 27B
# MTP peaked at n8). MEASURE — don't assume. Per the model card: if the best
# acc= stays below ~0.50, prefer a non-MTP quant.
#
# Results: .run/heretic-v2-mtp-<quant>-results.txt (+ per-n launch logs).
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
case "${1:-}" in
  -h|--help) source "$SCRIPT_DIR/lib/usage.sh"; ob_usage "$0"; exit 0 ;;
esac
if [[ -f "$SCRIPT_DIR/lib/backend.sh" ]]; then
  source "$SCRIPT_DIR/lib/backend.sh"
  ob_llama_only "$(basename "$0")" || exit 0
fi
case "${1:-}" in
  q5) ;;
  "") echo "Usage: $0 q5   (the MTP GGUF to profile; see --help)" >&2; exit 2 ;;
  q6) echo "q6 is gone: the Heretic v2 Q6_K weight was pruned 2026-08-20 and nothing pins or serves it." >&2
      echo "Usage: $0 q5   (the MTP GGUF to profile)" >&2; exit 2 ;;
  *)  echo "Unknown option: $1 (see --help)" >&2
      echo "Usage: $0 q5   (the MTP GGUF to profile)" >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { echo "Unknown option: $2 (see --help) — one argument only: q5." >&2; exit 2; }
exec "$SCRIPT_DIR/profile-mtp.sh" --as "$(basename "$0")" --tag "heretic-v2-mtp-$1" \
  "serve-heretic-v2-27b-mtp-$1.sh"
