#!/bin/bash
# Serve Qwen4-35B-A3B abliterated, OrcaRouter's Mix-33G GGUF, with its in-file
# MTP head, at 262,144 context: THE RTX 5090 DEFAULT since 2026-12-14 (Max;
# docs/reports/DECISIONS-2026-12-14.md, evals/boards/v5/board.json "defaults").
# On a 5090 `scripts/engine.sh use default` selects this script. An unset
# openbeast.conf still launches serve-qwen38-27b-uncensored-mtp-q5.sh (the
# llama.cpp fallback; scripts/lib/conf.sh): this file is 33.1 GB and is fetched
# on purpose, never by bootstrap.
#
# The model: orcarouter/Qwen4-35B-A3B-abliterated-GGUF @ b2a21ecd9c38, file
# Qwen4-35B-A3B-abliterated-Mix-33G.gguf, 33,102,024,960 bytes, sha256
# 3f21677a16d5... (scripts/weights.registry; evals/boards/v5/weights.json
# qwen4-35b-a3b-orcarouter-abliterated-mix-33g has the evidence). Arch
# qwen4exp: 40 trunk blocks + the nextn MTP head, 256 experts, top-8; the
# refusal subspace projected out of the BF16, then quantized per tensor
# (Mix-33G). Get it:  ./scripts/fetch-weight.sh Qwen4-35B-A3B-abliterated-Mix-33G.gguf
#
# MEASURED on the reference rig (1x RTX 5090, llama.cpp v1.1.1 @ 1579b025, the
# commit scripts/llama.cpp.ref pins):
#   bake-off 2026-12-05   290 tok/s decode at 262,144 context with MTP 2
#                         (220 without a drafter; MTP 3 and 4 were slower,
#                         267 and 257), a 208K-token prompt read at 7,700 tok/s
#   board row Q4-T2-H11   2026-12-08, 53/71 raw, SCORE 75.65, one pass, 0 units
#                         lost; the card peaked at 29,560 MiB
#   board row Q4-T2-S1    the card peaked at 29,562 MiB
# docs/reports/V5_QWEN4_RTX5090-2026-12-06.md is the report.
#
# THE 30 GB RULE AND -ub 128. The owner's rule for this card is never past
# 30 of 32 GB (the eval gate's limit is 30,000 MiB). The arm's sampled peak
# (29,560 MiB above) missed a spike at load: at the switch on 2026-12-14 the
# measured launch itself, and this script with llama-server's default
# micro-batch (-ub 512), reached 30,038 MiB while loading, with the rig's
# desktop session holding about 900 MiB of the card, and the guard stopped it.
# Measured that evening on the rig under the guard, the same launch at 262,144
# context with one 256,033-token prompt and its reply:
#   -ub 256   peak 29,784 MiB (216 under the limit), prompt 5,702 tok/s
#   -ub 128   peak 29,604 MiB (396 under the limit), prompt 4,353 tok/s
#   decode 175 to 186 tok/s at that context in both
# Applied 2026-12-14 21:10 PST (the switch to this default, live, -ub 128):
#   peak 29,616 MiB (384 under the limit), 256,033-token prompt — the figure
#   AGENTS.md and docs/MODELS.md quote; the rows above are the evening sweep.
# This script ships -ub 128 for the wider margin; the micro-batch changes the
# prompt-reading speed and the compute buffer, not the context or the model.
# Nothing else on the card while this serves (no ComfyUI, no second model),
# and do not raise -c, -ub, the draft length or the slot count without
# measuring the peak first. The roomier profile is Inkling 2 Mini SC117 on
# Basalt (peak 24,336 MiB on row INK-T2-SC117-H11), which is also the
# rollback and the faster one:
#   scripts/engine.sh use basalt --profile inkling2-mini-sc117
#
# WHY THESE FLAGS. They are the measured launch (the model card's command):
#   -ot per_layer_token_embd=CPU + --load-mode mmap --lazy-mode on
#       the 11.5 GB n-gram embedding table stays off the card (read from the
#       mapped file on demand); about 21.6 GB of weights go on the card.
#       OB_HOST_RESIDENT_MIB tells serve.sh so: without it serve.sh counts
#       the whole 33.1 GB file as host-resident when it sizes the host
#       prompt cache. 11000 MiB is that table rounded down, so the on-card
#       share serve.sh works out errs high. On the reference card neither
#       -c nor --cache-ram changes (the 122 GB rig's cache stays at its
#       48 GiB-capped 35% either way)
#   -ctk f16 -ctv f16
#       the measured rows ran llama-server's default KV type, f16 K and V.
#       serve.sh's own default is q4_0, which is NOT measured for this model
#       (neither its scores nor its card peak), so f16 is named here, for
#       both sides
#   --spec-type draft-mtp --spec-draft-n-max 2
#       the in-file MTP head, at the bake-off's fastest draft length
#   --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0
#       the model card's sampling, as measured
#   -np 1
#       MTP supports one slot (upstream); concurrent requests serialize
# No --reasoning-budget: the measured launch passed none. REASONING /
# REASONING_BUDGET in openbeast.conf still apply (serve.sh puts them last).
#
# DIFFERENCES FROM THE MEASURED LAUNCHER, all of them (serve.sh adds these to
# every llama.cpp launch; the measured one was a bare llama-server command):
#   --kv-unified          passed here, not in the measured launch (one slot,
#                         so the pool is that slot's 262,144 either way)
#   -ctk f16 -ctv f16     explicit here, the default there: the same KV type
#   --metrics             the Prometheus endpoint (beast-slot's queue depth)
#   --cache-ram <MiB>     the host prompt cache, sized by serve.sh from host
#                         RAM (PROMPT_CACHE_RAM_MB); the measured launch ran
#                         llama-server's default, 8192. Host RAM, not the card
#   --host / --port       BIND_HOST and 8080 here; 127.0.0.1:18080 there
#   the API key           LLAMA_API_KEY through the environment here (none
#                         when it is empty); --api-key-file there
#   LLAMA_ARG_CORS_ORIGINS  set by serve.sh; unset there
#   --reasoning*          only if openbeast.conf sets REASONING(_BUDGET)
# Same in both: -m (this file), -a (the alias below, which campaign arm Q4_T2's
# preflight expects), -ngl 99, -c 262144, --jinja, -np 1 and every flag in the
# list above, except -ub 128 (above), which the measured launch did not pass.
#
# Agent setup: AGENT_PROFILE=qwen4-best (openbeast.conf), the switches of the
# measured row.
#
# Endpoint: http://localhost:8080/v1/chat/completions
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$SCRIPT_DIR/lib/weights.sh"
export OB_HOST_RESIDENT_MIB="${OB_HOST_RESIDENT_MIB:-11000}"
exec "$SCRIPT_DIR/serve.sh" \
  -m "$WEIGHTS_DIR/Qwen4-35B-A3B-abliterated-Mix-33G.gguf" \
  -a "qwen4-35b-a3b-abliterated-mix-33g" \
  -c 262144 \
  -np 1 \
  -ub 128 \
  -ctk f16 \
  -ctv f16 \
  --jinja \
  --load-mode mmap \
  --lazy-mode on \
  -ot per_layer_token_embd=CPU \
  --temp 1.0 \
  --top-p 0.95 \
  --top-k 20 \
  --min-p 0.0 \
  --spec-type draft-mtp \
  --spec-draft-n-max 2 \
  "$@"
