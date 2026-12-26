# E14-cond — task-conditioned correction (dir: 17-task-conditioned)

The functional-rank sweep's designed experiment (its "E14"): the
surviving form of pure factorization is CONDITIONAL — fix the target
distribution and functional rank collapses. Test: does conditioning the
correction's covariance to the target distribution buy on-distribution
quality at identical bytes?

## Method (0.6B, fully offline)

- Corpora: llama.cpp sources (C/C++, MIT, notice in
  [`LICENSE-llama.cpp`](LICENSE-llama.cpp)): 3.0 MB code-train / 0.4 MB
  code-test, byte-disjoint slices of one dump (see Provenance).
- Same base for all cells: Q2_K-imat (wiki-quantized — only the
  CORRECTION conditions). Two fc r64 F16 adapters, identical bytes:
  wiki-Grams (gram06b) vs code-Grams (gram06b-code, 40 chunks).
- 2x2 + bare PPL matrix.

## Provenance (added 2026-12-26)

[`MANIFEST.md`](MANIFEST.md) records the source (one 3,642,502-byte dump of
llama.cpp files, consistent with upstream `0ef6e55ed`), the slice each file
is, the sha256 of all three corpora and how disjoint train and test are.
`python3 check_corpora.py` re-checks the hashes and that no calibration
corpus holds code-test text.

| Corpus | sha256 |
|---|---|
| `code-train.txt` | `3540bfaed4f8093fcde126ab92824186cd08b54f7ab87ab718c5ee1b3b4bb53a` |
| `code-test.txt` | `19efa4ca24eaec8e902bfb301dd3ec206214f9b8a85af859d1cbfe04c5ab6231` |
| `code-calib-train-only.txt` | `491516d45018554c57954b5ce603d804380e84d406ebf15094b66493e876b9f8` |

- **Capture command.** gram06b-code was a 40-chunk llama-imatrix Gram
  capture of the 0.6B model on the code corpus; the exact command (input
  file, `--chunks`, `-c`) was not recorded. Whichever file it read, the bytes
  were code-train's: see the next point.
- **Held-out repair, 2026-12-26.** The directory used to hold
  `code-calib.txt`, the whole dump, whose last 400,000 bytes are code-test.
  It is now truncated before code-test and named
  `code-calib-train-only.txt`. The result below is unaffected: imatrix reads
  chunks from the front, the old file's first 3,000,000 bytes were code-train,
  and 40 chunks stop far short of the code-test offset (3,242,502). Details in
  MANIFEST.md.

## Result

| adapter \ eval | wikitext | code |
|---|---|---|
| bare | 43.33 | 3.794 |
| wiki-cond fc r64 | **27.58** | 3.061 |
| code-cond fc r64 | 34.90 | **2.746** |

1. **Conditioning pays: +10.3% on-distribution** (2.746 vs 3.061) — the
   code-conditioned adapter recovers 43% more of the bare gap on code.
   The correction subspace is measurably distribution-specific.
2. **Specialization costs off-distribution**: code-cond on wiki = 34.90
   (vs 27.58) — this is a trade, not a free lunch.
3. Asymmetric generalization: wiki stats transfer to code far better
   than code stats to wiki (breadth of the calibration distribution
   matters — matches SliceGPT's Alpaca>>WikiText healing observation).

## Product implication (OpenBeast)

Per-workload correction adapters at zero serving-stack cost: a
code-serving deployment ships a code-conditioned adapter for ~10% extra
on-task quality at the same bytes; llama.cpp's per-request lora API
means beast-slot could select the adapter per client workload. Queued
as a beast-slot enhancement candidate. [Noted 2026-12: never queued;
now a parked idea in `../../TODO.md` (PARKED / IDEAS).]

## Paper role

The conditional-factorization section's empirical anchor: the general
dream is dead (quadruple triangulation, prior-art/arxiv-functional-rank-
healing.md), the conditional form is alive and cheap to exploit.
