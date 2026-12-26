#!/usr/bin/env bash
# E27 / ABLATION-PLAN T1.3+T1.5: score one config vs the 100-chunk BF16
# truth logits (data/bf16ref27b-100.logits, generated + verified
# 2026-08-11, JOURNAL pre-registration 15:10). Same pattern as
# measure40.sh; logs go to kld100-<label>.log, rows to results-100ch.txt.
# usage: measure100.sh <label> <model.gguf> [--lora adapter.gguf]
set -euo pipefail
cd "${OPENBEAST_ROOT:-$(cd "$(dirname "$0")/../../../.." && pwd)}"
E27=research/lowrank/experiments/27-bf16-rederivation
label="$1"; model="$2"; shift 2
log="$E27/kld100-$label.log"
llama.cpp/build/bin/llama-perplexity \
  -m "$model" "$@" \
  -f research/lowrank/data/wikitext-2-raw/wiki.test.raw \
  --kl-divergence \
  --kl-divergence-base research/lowrank/data/bf16ref27b-100.logits \
  -ngl 99 -c 512 --no-warmup > "$log" 2>&1
# bytes= is the -m base file; adapters (--lora) are listed beside it
# (adapter_bytes= / total_bytes=) so a corrected row is not read as the
# same size as its bare base. wc -c, not GNU stat, for macOS clients.
bytes=$(wc -c < "$model" | tr -d ' ')
sizes="bytes=$bytes"
adapter=0; prev=""
for a in "$@"; do
  if [ "$prev" = "--lora" ]; then adapter=$((adapter + $(wc -c < "$a"))); fi
  prev="$a"
done
if [ "$adapter" -gt 0 ]; then
  sizes="$sizes adapter_bytes=$adapter total_bytes=$((bytes + adapter))"
fi
# build the whole row first and append it once: a run that ends without
# the summary lines gets a 'FAILED' row, never a half-written one
if ppl=$(grep -E "Mean PPL\(Q\) " "$log" | head -1 | tr -s ' ') && [ -n "$ppl" ] \
   && kld=$(grep -E "Mean    KLD" "$log" | head -1 | tr -s ' ') && [ -n "$kld" ] \
   && top=$(grep -E "Same top p" "$log" | tail -1 | tr -s ' ') && [ -n "$top" ]; then
  printf '%s %s %s %s %s\n' "$label" "$sizes" "$ppl" "$kld" "$top" >> "$E27/results-100ch.txt"
else
  printf '%s %s FAILED (no summary lines in %s)\n' "$label" "$sizes" "$log" >> "$E27/results-100ch.txt"
fi
tail -1 "$E27/results-100ch.txt"
