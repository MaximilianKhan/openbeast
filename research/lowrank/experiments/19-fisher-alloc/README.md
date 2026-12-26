# E19 — closed-form Fisher bit allocation (M2): INVALID, do not build from it

> Added 2026-12-26 (review). The experiment ran on 2026-08-04 (night
> block 5); its only write-up is the M2 row of
> [`../../prior-art/MANIFOLD-CANDIDATES.md`](../../prior-art/MANIFOLD-CANDIDATES.md)
> and the "M2 field-tested negative" line in
> [`../../JOURNAL.md`](../../JOURNAL.md). No script was committed.

`alloc.json` maps each of 400 weight tensors to a bit width from the
closed-form allocation b* = b₀ + log₂ RMS + ½ log₂ F (arXiv:2505.12988),
with F an **input-activation-only** Fisher proxy. The tensor names are the
hybrid 27B's (64 blocks: 16 classic-attention layers with
`attn_q/k/v/output`, 48 linear-attention layers with
`attn_qkv/attn_gate/ssm_out`, FFN in every block). Values run from −2.81
to +5.74 bits, mean 3.20.

**This allocation is INVALID. Do not build an adapter or a quant from it.**
The input-only proxy gives `ffn_down` a mean of 1.17 bits and 26 tensors a
negative width, so it starves the tensor kind E07 measured as load-bearing:
the one-sided-proxy trap, reproduced at closed-form speed. The formula is
valid only with the grad-side Fisher factor as well, which M3 (two-sided
whitening, `../20-gradgram/`) later captured. The file is kept as the
record of the negative result.
