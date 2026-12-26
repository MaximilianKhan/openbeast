#!/bin/bash
# Serve Qwen3.6-27B Q5_K_XL **with MTP** (Multi-Token Prediction) on RTX 5090
# Model: unsloth/Qwen3.6-27B-MTP-GGUF — MTP heads baked into the same GGUF
# (~1.4 GB heavier than the non-MTP build).
#
# MTP launch flags (per unsloth's official Qwen3.6 MTP guide + llama.cpp
# docs/speculative.md):
#   --spec-type draft-mtp     enables the MTP draft path
#   --spec-draft-n-max 8      drafts 8 tokens ahead per step
#   --spec-draft-p-min 0.0    draft unconditionally (no probability gate)
# Tuned empirically 2026-07-07: n8/p0.0 = 184 tok/s vs 66.8 baseline (2.75x),
# 55% draft acceptance. Deeper (n12+) or gated (p-min 0.5/0.75) configs all
# measured slower — MTP drafts are nearly free, so aggressive drafting wins.
# p-min does NOT affect output quality (target model verifies every draft).
#
# **CRITICAL CONSTRAINTS (upstream limitations, 2026-05-22):**
#   - **`-np 1` is forced** — MTP does not yet support more than one parallel
#     slot. Concurrent requests serialize.
#   - **`--mmproj` + MTP: status UNKNOWN, not impossible.**
# --mmproj was long documented as incompatible with MTP (2026-05-22 upstream
# note). DISPROVEN for arch qwen35 on our build 2026-08-14: Qwen3.8 +
# --mmproj + --spec-type draft-mtp ran correctly with the draft path live at
# 64.6% acceptance, and no such guard exists in the current llama.cpp source.
# UNTESTED for this model — treat as unknown, not impossible. See
# docs/TODO.md.
#
# Context: 288K (-c 294912) — measured 2026-07-07 at the tuned n-max 8:
# 30,063 MiB used / 2,544 MiB headroom on the 32 GB card. n8's draft buffers
# cost ~600 MiB over n4, so 320K went TIGHT (30,959 MiB / 1,648 MiB); we
# trade 32K of context for the 2.75x decode speed. (KV per token: the same
# qwen35 layout as Qwen3.8, see serve-qwen38-27b-q5.sh; size from the
# measured MiB above, which include the MTP draft buffers.)
#
# Endpoint: http://localhost:8080/v1/chat/completions
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$SCRIPT_DIR/lib/weights.sh"
# Reasoning budget 20480 (2026-09-09, extended to the whole Qwen family per
# Max): per-request thinking cap. Measured on the 27B tails (3.6 champion
# p99.5 = 16.6k, 3.8 p99.5 = 17.8k tokens/request; >20k = 0.2-0.4% of
# requests, runaway/marathon-correlated). Room for every measured productive
# think, ceiling on the spiral. Global conf REASONING_BUDGET (-1 = unlimited)
# overrides — serve.sh appends the global flag after this one, last wins.
exec "$SCRIPT_DIR/serve.sh" \
  -m "$WEIGHTS_DIR/Qwen3.6-27B-MTP-UD-Q5_K_XL.gguf" \
  -a "Qwen 27B MTP Q5" \
  -c 294912 \
  -np 1 \
  --spec-type draft-mtp \
  --spec-draft-n-max 8 \
  --spec-draft-p-min 0.0 \
  --reasoning-budget 20480 \
  "$@"
