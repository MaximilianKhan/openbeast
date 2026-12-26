# The paper

`paper.pdf` — *Frozen-Grid Re-Rounding and the Limits of Low-Rank Correction for
llama.cpp Quantization: A Paired Audit.*

| file | what it is |
|---|---|
| `paper.pdf` | the paper (Typst build) |
| `paper.tex`, `paper-latex.pdf` | the same paper as one self-contained LaTeX file, and its compiled proof |
| `paper.md` | the same text as one Markdown file |
| `sections/*.md` | the source of truth; edit these |
| `figures.py`, `figures/` | the two figures, as `.svg` (Typst) and `.pdf` (LaTeX); every number is copied from a named results file |
| `build.py` | assembles the sections, turns `[source: …]` markers into artifact tags and `arXiv:` ids into a numbered reference list (entries from `refs.json`), writes `paper.typ` and `paper.tex`, compiles both |
| `latex.py` | the LaTeX backend `build.py` calls (Markdown subset → LaTeX, table layout, §-reference links, log check) |
| `fetch_refs.py`, `refs/`, `refs.json` | the bibliographic record: `refs/arxiv-*.xml` are the saved arXiv API responses, `refs/review.json` the hand-kept cross-check outcome, `refs.json` what `fetch_refs.py` derives from them, in first-citation order (`--fetch` re-downloads over https and replaces the saved responses only when every batch arrived whole) |
| `strip_notes.py` | how `sections/` was first derived from `../draft/`; a one-time migration, kept as history, that refuses to run now that `sections/` exists |

Rebuild:

```sh
python3 figures.py                             # only when a figure changes
mise exec typst@0.15.1 -- python3 build.py     # or any typst ≥ 0.13 on PATH
```

That one command writes `paper.md`, `paper.typ`, `paper.pdf`, `paper.tex` and
`paper-latex.pdf`. `--no-latex` skips the LaTeX half; `--keep-log` leaves the
TeX log in `paper-latex.log`. Without Tectonic it still writes `paper.tex`
and says so.

Requirements: Python 3.9 or newer for `build.py`, `latex.py` and
`fetch_refs.py` (standard library only; checked with 3.9 and 3.15), and
matplotlib (3.x) for `figures.py`. The title block's date is `DATE` in
`build.py`; change it when a rebuild revises the text.

The build stops, rather than print something wrong, when:

- a `[source: …]` marker names an experiment directory or a project note
  (`RESULTS_ROLLUP.md`, `JOURNAL.md` …) that does not exist under
  `research/lowrank` (Appendix B would otherwise print a path that leads
  nowhere). A marker that names no known artifact at all is dropped with a
  warning; free text beside a path (a time, a claim number, a file inside the
  directory just named) is expected and adds no tag;
- `refs.json` is not in the text's first-citation order, or cites a different
  set (run `python3 fetch_refs.py`, offline, to regenerate it);
- in the LaTeX half, a "§x.y" or an appendix "A.x" / "B.x" reference has no
  heading, or the TeX log reports a missing glyph (`paper-latex.pdf` is then
  left as it was).

### The LaTeX build

`paper.tex` is generated — edit `sections/*.md`, never the `.tex`. It uses
the article class and standard packages only (geometry, fontspec,
amsmath/amssymb, microtype, graphicx, xcolor, booktabs, array, tabularx,
longtable, enumitem, hyperref) and needs a Unicode engine, because the text's
symbols (−, ×, ≈, σ, Δ, →, ‖, H̃ …) are passed through as UTF-8. Fonts are
Libertinus Serif and DejaVu Sans Mono, loaded by file name from the TeX
distribution; the two characters they lack (ᵀ, ≳) are mapped in
`latex.UNICODE`. The build fails if the TeX log reports a "Missing
character", and prints every overfull box wider than 1 pt.

Engine: **Tectonic 0.17.0** (no TeX is installed system-wide; Tectonic is one
static binary and needs no root). `build.py` looks for `$TECTONIC`, then
`tectonic` on PATH, then `~/.local/share/openbeast/tectonic/tectonic`:

```sh
mkdir -p ~/.local/share/openbeast/tectonic && cd ~/.local/share/openbeast/tectonic
f=tectonic-0.17.0-x86_64-unknown-linux-musl.tar.gz     # pick the row for this machine below
curl -sLO https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%400.17.0/$f
echo "8533d07f9ccbd7a65824b9e0459041bca34af1eb33daba48f59215593753a3b7  $f" | sha256sum -c   # macOS: shasum -a 256 -c
tar xzf $f && ./tectonic --version
```

| machine | Tectonic 0.17.0 asset | sha256 |
|---|---|---|
| x86_64 Linux (the rig) | `tectonic-0.17.0-x86_64-unknown-linux-musl.tar.gz` | `8533d07f9ccbd7a65824b9e0459041bca34af1eb33daba48f59215593753a3b7` |
| aarch64 Linux (a DGX Spark) | `tectonic-0.17.0-aarch64-unknown-linux-musl.tar.gz` | `b10954a95404f3ab2328d2fa59a5ebab8e657f893fab096f98be8db7c0c979b8` |
| Apple silicon Mac | `tectonic-0.17.0-aarch64-apple-darwin.tar.gz` | `a3f1cac7c5678f01661a92212f58480ae3b0634115d880dbc59e2953ded45667` |
| Intel Mac | `tectonic-0.17.0-x86_64-apple-darwin.tar.gz` | `7c90ef5b6ddb1eb1937e4337add5237b79338e4b9676459fa91187d24d6cdf80` |

Typst without mise: the release assets of
[typst v0.15.1](https://github.com/typst/typst/releases/tag/v0.15.1), unpacked
anywhere on PATH:

| machine | Typst 0.15.1 asset | sha256 |
|---|---|---|
| x86_64 Linux | `typst-x86_64-unknown-linux-musl.tar.xz` | `a6d077d0a95eed5a2eba715b2dae06be954f624ccbf85758a03f389ded33118c` |
| aarch64 Linux | `typst-aarch64-unknown-linux-musl.tar.xz` | `5aa8d74a3d906e60ea12a66ac2f37f8eef1b14cbad7182a745e393a10c23dcee` |
| Apple silicon Mac | `typst-aarch64-apple-darwin.tar.xz` | `48f62ed034aa3a7978309579ac6ca00045e2ef0da73114e8af27cfd8e74dc05a` |
| Intel Mac | `typst-x86_64-apple-darwin.tar.xz` | `7f9fdd9584866245de9a79e0add8f9236fae6f40a8a45e2c4771ccc14db4e0fa` |

Every sha256 is the digest GitHub publishes for that release asset (checked
2026-12-26; the x86_64 Linux Tectonic one also 2026-10-09); the Apple silicon
pair was used for the 2026-12-26 rebuild. Typst embeds the fonts it needs and
works offline. Tectonic does not: the first compile downloads the packages
and fonts it needs into its cache (`~/.cache/Tectonic` on Linux,
`~/Library/Caches/TectonicProject.Tectonic` on macOS, or `$TECTONIC_CACHE_DIR`;
`tectonic -X show user-cache-dir` prints the one in use; network, about a minute); later ones
reuse the cache in seconds and need no network. For a machine that is
offline, warm the cache once on a machine with network (one `python3 build.py`
is enough) and copy that cache directory to the same place on the offline
machine, together with the two binaries; neither tool is in the beast-ark
manifest yet. mise's registry has no Tectonic. Tectonic names its output after
the input, which would overwrite the Typst `paper.pdf`, so `build.py`
compiles into a temporary directory and copies the result to
`paper-latex.pdf`; by hand that is
`tectonic --outdir /tmp/x paper.tex`. With a full TeX Live,
`xelatex -jobname=paper-latex paper.tex` run twice should give the same
document — not tried here.

What differs from the Typst PDF, by construction: section headings are
starred and keep the numbers written in the Markdown (LaTeX's counters
cannot produce "4.3b"), every "§x.y" is a link to its heading and the build
stops on one that has no heading; citations are `\cite` into a
`thebibliography` in first-citation order, so the numbers are the Typst
build's; figures float; the figure PDFs embed DejaVu Sans and break their y
label over two lines (the SVGs are set by Typst in the document font).

`../draft/` is the working draft with its dated revision notes; it is kept
as history and is no longer the current text.

References: every cited arXiv id (50) resolves, and each record's title was
read against the sentence that cites it and its row in `../references.md` —
no mismatch (2026-10-09). Authors, title and year are arXiv's; a venue is
printed only where the arXiv record or `../references.md` states one, and
`refs.json` keeps the sentence it was read from. An id that `refs.json` does
not verify falls back to its short name with a trailing "(unverified)". After
citing a new id, run `python3 fetch_refs.py --fetch`, check the new title
against the text, then rebuild.

Before a formal submission: three entries print as arXiv preprints because
their only venue statement is soft (`refs/review.json`, `venue_withheld`:
LoftQ, LQ-LoRA, Punica — confirm against the proceedings), the check above
covers each work's identity, not the specific numbers the text attributes
to it (`../references.md` §Verification flags still stands), and the author
line and venue are the author's to settle.
