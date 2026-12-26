#!/bin/bash
# MTP draft-depth profiler for the Fable-Fusion-711 MTP builds:
# scripts/profile-mtp.sh on serve-fable-fusion-27b-mtp-<quant>.sh.
#
#   ./scripts/profile-fable-fusion-mtp.sh q5     # profile the Q5_K_M MTP GGUF
#   ./scripts/profile-fable-fusion-mtp.sh q6     # profile the Q6_K MTP GGUF
#   SWEEP_CTX=131072 ./scripts/profile-fable-fusion-mtp.sh q5   # smaller ctx
#
# Sweeps --spec-draft-n-max over {none,1,2,4,6,8,10} (none = the no-MTP
# baseline) and reports, per config, the sustained DECODE tok/s, the draft
# acceptance rate + mean accepted length, and VRAM used, at the serve
# script's own launch (its -m, -c and flags). Greedy (temp 0, fixed seed), so
# only the draft depth varies.
#
# Why this exists: the MTP optimum is model-specific — our unsloth Qwen 27B
# MTP peaked at n8, the NVFP4 27B at n4. DavidAU ships no recommended flags,
# so measure. Per DavidAU: if the best acc= stays below ~0.50, prefer the
# non-MTP build. These weights are not on the reference rig any more
# (scripts/opencode-excluded.txt); fetch one before a sweep.
#
# Results: .run/fable-fusion-mtp-<quant>-results.txt (+ per-n launch logs).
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
  q5|q6) ;;
  "") echo "Usage: $0 {q5|q6}   (which MTP GGUF to profile; see --help)" >&2; exit 2 ;;
  *)  echo "Unknown option: $1 (see --help)" >&2
      echo "Usage: $0 {q5|q6}   (which MTP GGUF to profile)" >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { echo "Unknown option: $2 (see --help) — one argument only: q5 or q6." >&2; exit 2; }
exec "$SCRIPT_DIR/profile-mtp.sh" --as "$(basename "$0")" --tag "fable-fusion-mtp-$1" \
  "serve-fable-fusion-27b-mtp-$1.sh"
