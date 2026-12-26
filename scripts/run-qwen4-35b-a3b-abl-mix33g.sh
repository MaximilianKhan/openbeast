#!/bin/bash
# Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G) interactive chat on the RTX
# 5090: the 5090 default's model, in llama-cli instead of llama-server.
#
# Every flag below is the serve script's (scripts/serve-qwen4-35b-a3b-abl-
# mix33g.sh has the measurements and why each flag is there), minus the
# server-only ones (-a, -np, --metrics, --host/--port, the prompt cache):
#   -c 262144 -ub 128          the context and micro-batch the card peak was
#                              measured at (29,604 MiB with a 256K prompt);
#                              do not raise either without measuring
#   -ctk f16 -ctv f16          the measured KV type (run.sh's default is q4_0)
#   -ot per_layer_token_embd=CPU --load-mode mmap --lazy-mode on
#                              the 11.5 GB embedding table stays off the card
#   --spec-type draft-mtp --spec-draft-n-max 2
#                              the in-file MTP head, at the measured draft length
#   --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0
#                              the model card's sampling
# The card rule holds here too: never past 30 of 32 GB, so nothing else may
# hold the card while this runs (stop the stack first: ./stop.sh).
# tests/test_llama_serving.sh pins -m, -c and these flags to the serve script's.
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$SCRIPT_DIR/lib/weights.sh"
exec "$SCRIPT_DIR/run.sh" \
  -m "$WEIGHTS_DIR/Qwen4-35B-A3B-abliterated-Mix-33G.gguf" \
  -c 262144 \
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
