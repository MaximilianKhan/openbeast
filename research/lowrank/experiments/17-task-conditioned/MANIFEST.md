# MANIFEST: the E14-cond code corpora (written 2026-12-26)

What the three text files here are, where their bytes came from, and how to
check them. `check_corpora.py` (same directory, offline, standard library)
re-checks everything in this file.

## Source

All three files are slices of **one contiguous dump of llama.cpp C/C++ source
files**, 3,642,502 bytes, concatenated with no separators. The README's
earlier wording ("our own repos (openbeast + llama.cpp sources)") was
inaccurate: the corpora hold no OpenBeast code. Licence: MIT, copyright "The
ggml authors"; the notice is in [`LICENSE-llama.cpp`](LICENSE-llama.cpp).

- **Upstream commit.** Not recorded when the dump was made (committed
  2026-08-11, with the campaign tree then on llama.cpp `0ef6e55ed`, tag
  b10254). Checked 2026-12-26 against that commit: `src/llama-cparams.cpp`
  is the first 100 bytes of code-train, `ggml/src/ggml-backend-reg.cpp`
  sits whole at offset 2,986,026 and `ggml/src/ggml-backend.cpp` whole at
  3,232,278, byte for byte. The ggml-backend.cpp of b10865 (`d4389a4d`)
  does not match. So the dump is consistent with `0ef6e55ed`; that is a
  check of three files, not a proof for the rest.
- **File order.** Not recorded, and not recovered here. It could be
  recovered by matching the dump against a checkout of `0ef6e55ed`.
- **Third-party note inside the text.** One excerpt reads "adapted from
  https://github.com/cmp-nct/ggllm.cpp [MIT License]", as upstream has it.

## The files

| File | Bytes | Lines | sha256 | Slice of the dump |
|---|---:|---:|---|---|
| `code-train.txt` | 3,000,000 | 79,444 | `3540bfaed4f8093fcde126ab92824186cd08b54f7ab87ab718c5ee1b3b4bb53a` | bytes [0, 3,000,000) |
| `code-test.txt` | 400,000 | 11,833 | `19efa4ca24eaec8e902bfb301dd3ec206214f9b8a85af859d1cbfe04c5ab6231` | bytes [3,242,502, 3,642,502), the last 400,000 |
| `code-calib-train-only.txt` | 3,242,502 | 85,526 | `491516d45018554c57954b5ce603d804380e84d406ebf15094b66493e876b9f8` | bytes [0, 3,242,502): code-train plus the 242,502-byte gap |

`code-calib-train-only.txt` + `code-test.txt`, concatenated, is the original
dump: sha256 `c3e3072aeccddae864a285dc205124a1c5721a105abc171b0edf8dad3810e33a`.

## The held-out repair (2026-12-26)

Until 2026-12-26 the dump itself was committed here as `code-calib.txt`: the
whole of code-train, then the gap, then **all of code-test as its tail**.
No README named it, so a calibration run pointed at it would have read the
held-out corpus without anyone noticing. It was truncated to the bytes
before code-test and renamed `code-calib-train-only.txt`; nothing is lost,
since the two files above rebuild the dump exactly.

**No published number changes.** Which file built `data/gram06b-code` was not
recorded, but it does not matter: llama-imatrix reads chunks from the front,
the first 3,000,000 bytes of the old file were identical to code-train, and
the capture used 40 chunks (at the campaign's usual `-c 512`, 20,480
tokens, about 70 KB; even at `-c 4096` about 0.6 MB), far short of offset
3,242,502. Either file gave the same Grams. The
exact capture command for gram06b-code (file, `--chunks`, `-c`) is not in
the record; `data/gram06b-code/grams.json` on the rig would hold the token
count.

## How disjoint train and test are

- **Byte-disjoint by construction.** No byte of the dump is in both, and a
  242,502-byte gap separates them.
- **File-disjoint, as far as checked.** The cut points fall inside files, but
  both boundary files end or begin inside the gap: ggml-backend-reg.cpp runs
  from train into the gap (ends at 3,004,028), ggml-backend.cpp starts in the
  gap (3,232,278) and runs into test. So no file has bytes in both, provided
  each file appears once in the dump (the unrecorded file list is why this
  is "as far as checked").
- **Not line-disjoint.** 23 of the 3,166 distinct lines over 40 characters in
  code-test also occur in code-train (0.7%): loop headers, logging and assert
  boilerplate common to the ggml sources. No 2,000-byte window of code-test occurs in any
  calibration corpus (`check_corpora.py`, check 4).
