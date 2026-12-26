# E11 — CALDERA-style alternation with a black-box quantizer (0.6B)

> Added 2026-12-26 (review). The experiment ran on 2026-08-03/04; its
> write-up is the "E11 (alternation) PROVEN" entry and the "0.6B
> composition ladder" of the third block in [`../../JOURNAL.md`](../../JOURNAL.md).
> `results.txt` is the raw log.

**Idea.** Round 0 quantizes W to Q0 and extracts a low-rank correction C0
of W − Q0. Round k writes W′ = W − C(k−1), quantizes W′ to Qk, and extracts
Ck as the correction of **W − Qk** (always against the original reference).
The quantizer spends its bits on what the correction does not carry.
Stop-on-worse: stop when a round's PPL is not lower than the last.

**Result (from `results.txt`).** Diagonal whitening, r64: 31.29 → 30.58
(round 1) → 30.50 (round 2), identical bytes, whitened capture
0.37 → 0.46 → 0.51. Full covariance (E10), r64: 27.58 → 26.96 (round 1);
round 2 with r128 Q8 factors (`fcalt2-r128q8`, 382 MB): PPL 25.27, KLD
0.2086, top-1 77.9%, below Q3_K_M's 26.06 (347 MB, so at +10% bytes).

## Reproducing a round

`e11_alternate.py` does only step 1 (the W′ write). Its docstring says the
quantize / extract / measure steps were "driven by the shell wrapper";
**that wrapper was never committed**, so the commands below are
reconstructed from the journal and the other experiments' Run blocks, not
copied from a recorded run. Flags marked *reconstructed* are the likely
values, not verified ones.

```bash
R=research/lowrank
IMAT=$R/data/qwen3-0.6b.imatrix.gguf
REF=weights/Qwen3-0.6B-Q8_0.gguf
PREV=<adapter of the previous round>.gguf   # round 1: the round-0 adapter

# 1. W' = W - C(k-1): corrected tensors written as F16, the rest passed through
python3 $R/experiments/11-alternation/e11_alternate.py "$REF" "$PREV" -o alt-k-f16.gguf

# 2. Quantize W' to the same base type as round 0 (Q2_K with the same imatrix;
#    --allow-requantize because the pass-through tensors are Q8_0: reconstructed)
llama.cpp/build/bin/llama-quantize --allow-requantize --imatrix "$IMAT" \
    alt-k-f16.gguf qwen3-0.6b-Q2K-alt-k.gguf Q2_K

# 3. Extract the round-k correction of W - Qk (reference = the ORIGINAL Q8_0).
#    Diagonal rounds: no --gram-dir. Full-covariance rounds: the E10 0.6B Grams.
python3 $R/experiments/04-served-v0/extract_adapter.py \
    "$REF" qwen3-0.6b-Q2K-alt-k.gguf "$IMAT" \
    --gram-dir <E10 0.6B gram dir> --q8-factors --rank 128 \
    -o fcalt-k-r128q8.gguf

# 4. Measure as in E04/E10: llama-perplexity on wikitext-2-test with --lora,
#    KLD against the Q8_0 reference logits.
```

What is not recorded anywhere: the round-0 adapter file names, the gram
directory path, and whether round 2 of the fc chain subtracted the r64 or
the r128 round-1 adapter. The empty `PPL=` lines in `results.txt` are
failed or aborted runs of the same configs, rerun on the lines below them.
