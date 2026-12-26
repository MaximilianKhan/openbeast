> *Naming (noted 2026-11-19):* "v5-fast" here is the 112-unit fast subset of the **v4** suite, renamed `v4-fast` on 2026-11-15. It is not the 71-unit v5 suite ([reading notes](../../../README.md#reading-notes)).

# E32 / T1.17 — GSQ-RCO head-to-head on Qwen3.8-27B (staged 2026-09-09)

The decisive experiment (CONTRIBUTIONS-PLAN C2; NEXT-STEPS-2026-09-08
synthesis): same shipped Qwen3.8-27B artifacts, IST-DASLab's GSQ-RCO
refined checkpoints vs our one-shot whitened gguf-refine, graded by KLD
vs BF16 truth + v5-fast capability. Framing per L6 Claim 2 (PDF-verified):
**search-and-granularity**, not surrogate-vs-outcome — at layer
granularity GSQ optimizes our exact quadratic, by 20 GPU-epochs of
stochastic relaxation where we take one exact CPU pass.

## Staged artifacts (verified on disk 2026-09-09)
- weights/research-staging/BF16/Qwen3.8-27B-BF16-0000{1,2}-of-00002.gguf (54.7 GB)
- weights/research-staging/Qwen3.8-27B-GSQ-RCO-IQ2_XS.gguf (8.4 GB)
- weights/research-staging/Qwen3.8-27B-GSQ-RCO-IQ3_S.gguf (11.8 GB)
- weights/research-staging/imatrix-qwen3.8-27b.gguf (theirs, 1000×4096-chunk)
- research/lowrank/data/wikitext-2-raw/ (corpus, shared with E27)

## Provenance of `fineweb-edu-control.txt` (noted 2026-12-14)
The text of the FineWeb control (`fineweb_control.sh`). Source dataset:
`HuggingFaceFW/fineweb-edu`, config `sample-10BT`, first 400 documents,
pulled 2026-09-11 through the HF datasets-server (a one-off pull; no script
in the tree regenerates it). Licence: Open Data Commons Attribution License
(ODC-By) v1.0, and the dataset is also subject to CommonCrawl's Terms of
Use. The file is unedited public web content and may contain third-party
contact lines as they appeared on the crawled pages. It is kept
byte-identical because it is the input of the committed FineWeb results
(`kldfw40-*.log`, `results-fineweb-40ch.txt`, `paired-fineweb-40ch.txt`).
Its sha256 is `60bdd64474d9dbc38807230f7de53a0d5618e69cf4c0cd60575b358dbcd4d18a`
(1,686,620 bytes; recorded 2026-12-26: `shasum -a 256 fineweb-edu-control.txt`).
The file stays in git so the control re-runs offline. A fetch script was not
added: the dataset revision of the 2026-09-11 pull was not recorded, so a
script could not be shown to rebuild these bytes; the hash is what detects a
different copy. The repository's [`NOTICE`](../../../../NOTICE) carries the
ODC-By attribution.

## Sequence (GPU; starts after the diagnostics A/B verdict)
a. `gen_ref38.sh` — BF16 reference logits, 40 chunks. E27 measured
   ~15 s/pass with partial offload → ~10-15 min. Output:
   data/bf16ref38-40.logits (~? GB; E27's 27B-40ch was the same shape).
b. Gram capture on 3.8 — needs the RESEARCH build
   (llama.cpp/build-research/, b10866 = b10865 + kernel patch); standard
   mechanism first, L5 MTP-graph variant only if the standard capture is
   clean. 3.8 is qwen35-arch (hybrid GDN) — the E22-era MoE/GDN capture
   gates (PSD/symmetry/counts) apply.
c. gguf-refine our arm ON THE SAME shipped baselines their model card
   compares against (Unsloth UD quants). Baseline downloads TBD (which
   exact rungs their card names — check card before pulling).
d. `measure38.sh <label> <gguf>` per artifact: KLD table
   {shipped baseline, GSQ-RCO, ours} × {IQ2_XS, IQ3_S} + paired
   per-chunk stats (PROTOCOL #3/#4).
e. v5-fast capability rows for the GSQ artifacts via temp serve scripts
   — leaderboard-INELIGIBLE research rows (partial suite; also a
   different-provenance base). Anchor numbers to beat/match, from their
   card (PDF-verified 09-09): Q2_K-class avg 50.03→56.28 on Qwen3-8B —
   note that is 8B/K-quant; their 27B IQ rows have no published task
   table, which is exactly the gap our v5-fast rows fill.
   NOTE: serve scripts for these get the family reasoning cap 20480
   (qwen family policy, PR #45); provenance stamps it — same era as the
   09-09 A/B cells.

## Registered readings (pre-committed before any number lands)
1. Primary: paired per-chunk KLD, ours-vs-GSQ-RCO at each rung. |t|<2 ⇒
   tie ⇒ one-shot whitened matches 20-epoch trained refinement at ~0 GPU
   cost (the consumer-hardware asymmetry IS the positioning). t≤−2 ⇒ we
   beat trained search (report loudly). t≥+2 ⇒ the gap SIZES what
   block-granularity training buys — the table is the contribution
   either way (L6 Claim 2c).
2. GSQ's token-reduction side effect: v5-fast rows record completion
   tokens — replicate/refute at 27B.
3. Both arms vs shipped baseline: does refinement (either kind) close
   the IQ2_XS→IQ3_S gap fraction that K-quant re-rounding measured
   (~half a tier, §3)?

## Open pre-flight items
- [x] GSQ code eyeball — README-LEVEL RESOLVED 2026-09-09
      (github.com/IST-DASLab/GSQ): "GSQ refines the discrete
      assignments and projects the result back into the same K-Quant
      format" — K-quant path = codes refined, format projection;
      scales are trainable in their GENERAL recipe (scales_lr in
      configs) but the K-quant refit wording says assignments only.
      CODE-LEVEL confirmation — CLOSED 2026-09-11 as UNVERIFIABLE: the
      public repo (@03fc164) contains NO GGUF path at all (0 gguf/ggml
      hits in code); scales are trained fp32 parameters emitted verbatim
      to safetensors/Humming; production configs don't even load. The
      shipped GGUFs come from an unreleased pipeline → mechanism
      attribution for their K/IQ artifacts is unknown; we compare
      artifacts, not mechanisms (JOURNAL 2026-09-11 11:10).
- [x] Their model card's named baselines → UD-IQ2_S, UD-Q2_K_XL, UD-IQ3_S staged + measured (09-10).
- [x] bf16ref38 disk check (~data/ has 440G free — fine). Ticked 2026-12-26: the
      logits were written (`gen-bf16ref38-40.log`) and every KLD run below used them.

## Status 2026-09-11
KLD half FINAL (paired-wikitext-40ch.txt = canonical stats; 09-10 journal t values superseded).
Running: capability rows (np1, v2/v3 chains), FineWeb control, PPL@2048 check, IQ stability repro — orchestrated by [`scratch/archive/post_e32.sh`](../../../../scratch/archive/post_e32.sh) (+ `_b`; moved from `scratch/` into `scratch/archive/`, see research/README.md). All of these finished except the IQ2 capability pair (started 09-17, never completed); see "Final" below.

## Final (2026-09-15)

Added 2026-12-26 from the committed outputs; the 2026-10-09 JOURNAL entry
("WRITE-UP: paper/final/ built; three E32 results journaled late") is the
narrative record, and the paper reports these in §4.3 and the ledger.

- **KLD, wikitext-2, 40 chunks** (`paired-wikitext-40ch.txt`, canonical):
  ours vs GSQ-RCO at IQ2: −0.0837 (t=−11.49, 40/40); at IQ3: −0.0173
  (t=−9.48, 38/40). GSQ-RCO vs its untrained UD baseline: IQ2 +0.0715
  (t=+11.68), IQ3 +0.0152 (t=+8.56). Ladder: bare UD-Q2_K_XL beats
  ours-IQ2S+adapter, +0.0337 (t=+11.59, 0/40).
- **KLD, FineWeb-Edu control, 40 chunks** (`paired-fineweb-40ch.txt`):
  GSQ-RCO's deficit vs UD shrinks to IQ2 +0.0073 (t=+1.66) and IQ3 +0.0033
  (t=+2.07); our increments hold (IQ2_S −0.0103, t=−9.40; Q2_K_XL −0.0052,
  t=−9.20; IQ3_S −0.0022, t=−8.65); ours vs GSQ-RCO −0.0175 (t=−3.94) and
  −0.0055 (t=−3.39); bare UD-Q2_K_XL still beats ours-IQ2S+adapter, +0.0471
  (t=+10.72).
- **PPL at c=2048** (`results-ppl2048.txt`): the sign flips with context.
  GSQ-RCO IQ2_XS 6.834 ± 0.043 vs UD-IQ2_S 7.119 ± 0.047; GSQ-RCO IQ3_S
  6.306 ± 0.039 vs UD-IQ3_S 6.417 ± 0.041.
- **Capability, IQ3 pair** (`capability-verdict-iq3-final.txt`, v4-fast,
  112 units; re-audited 2026-09-29): GSQ-RCO IQ3_S 88/112 vs UD-IQ3_S
  76/112, paired 16/4, net +12, p=0.012, inside the Q5-class band (82-91).
  The file's own header notes that its serve-log CUDA gate was not
  checked. The IQ2 capability pair started 09-17 and was never completed;
  our own arm was never run on the suite.
- **IQ stability repro** (`iq-stability-repro.md`, 2026-09-15): UD-IQ3_S at
  -np 6 ran 100 minutes with and without CUDA graphs, errors=0, no crash.

Reading: KLD at 512 ranks GSQ-RCO below its own baseline; PPL at 2048 and
the coding suite rank it above. The comparison is of artifacts, not
mechanisms (see the GSQ code note above).
