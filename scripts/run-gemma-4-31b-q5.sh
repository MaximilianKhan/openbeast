#!/bin/bash
# Gemma 4 31B-it (unsloth UD Q5_K_XL) on RTX 5090 (32GB VRAM)
# 192K context: ~29,800 MiB total / ~2,800 MiB headroom, the same setting as
# serve-gemma-4-31b-q5.sh. 220K (30,688 MiB / 2,080 MiB headroom) crashed
# under sustained load on 2026-05-08 (docs/REFERENCE.md).
# Per-token KV: 128K→200K=20 KB, 200K→250K=25 KB. Measured 2026-05-05.
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$SCRIPT_DIR/lib/weights.sh"
exec "$SCRIPT_DIR/run.sh" \
  -m "$WEIGHTS_DIR/gemma-4-31B-it-UD-Q5_K_XL.gguf" \
  -c 196608 \
  "$@"
