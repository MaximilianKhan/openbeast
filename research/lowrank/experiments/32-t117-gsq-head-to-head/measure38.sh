#!/usr/bin/env bash
# T1.17 step (d): score one artifact vs the 3.8 BF16 truth logits (40ch).
# usage: measure38.sh <label> <model.gguf> [--lora adapter.gguf ...]
set -euo pipefail
OB=${OPENBEAST_ROOT:-$(cd "$(dirname "$0")/../../../.." && pwd)}
LLAMA_CPP=${LLAMA_CPP:-$OB/llama.cpp}
E32=$OB/research/lowrank/experiments/32-t117-gsq-head-to-head
label="$1"; model="$2"; shift 2
log="$E32/kld40-$label.log"
$LLAMA_CPP/build/bin/llama-perplexity \
  -m "$model" "$@" \
  -f $OB/research/lowrank/data/wikitext-2-raw/wiki.test.raw \
  --kl-divergence \
  --kl-divergence-base $OB/research/lowrank/data/bf16ref38-40.logits \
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
  printf '%s %s %s %s %s\n' "$label" "$sizes" "$ppl" "$kld" "$top" >> "$E32/results-40ch.txt"
else
  printf '%s %s FAILED (no summary lines in %s)\n' "$label" "$sizes" "$log" >> "$E32/results-40ch.txt"
fi
tail -1 "$E32/results-40ch.txt"
