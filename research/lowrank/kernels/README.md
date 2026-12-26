# beast-rank kernels — vendored patch

## Status (2026-12)

- **Serving does not use these kernels.** Every rig builds llama.cpp at the
  pinned commit in [`scripts/llama.cpp.ref`](../../../scripts/llama.cpp.ref)
  (`bootstrap.sh` checks it out; `scripts/update.sh --llama` moves it). No
  serving build carries this patch. The 5090 default since 2026-12-14 is
  Qwen4-35B-A3B abliterated Mix-33G on that pin.
- **The work is parked.** The GPU runs it would need sit in the "GPU
  BACKLOG — parked 2026-10-09" section of [`docs/TODO.md`](../../../docs/TODO.md).
  The same file lists rebasing the `beast-rank-kernels` branch onto the
  current pin and measuring it against stock as an optional candidate (the
  item "beast's previous llama-server was built from Max's
  `beast-rank-kernels` branch").
- **Which binary carried what.** That TODO item names the replaced binary as
  commit `d4389a4d`, build 10865. `d4389a4d` is upstream tag `b10865` itself,
  the base of the patch, with nothing committed on top. A tree with this
  patch committed reports build 10866 @ `8e126574f`. The 2026-09-09 rebase
  note below says serving then used the pristine b10865 build. The two
  records agree on the commit. The hash alone does not settle whether that
  binary carried the kernels: a build of `d4389a4d` with the patch present
  as uncommitted changes would report the same build and commit. Checking
  that needs the rig's llama.cpp tree (`git -C llama.cpp status`,
  `git stash list`) and is open.
- **This directory is the durable copy.** The two patches here are all that
  survives a re-clone of `llama.cpp/`. The recipes below apply each patch on
  its own base.

## What the patches are

The low-rank VRAM campaign needed changes to llama.cpp itself: correction paths
in the CUDA MMVQ kernels, quantize-side re-rounding support, graph-level
hookup, gradient/covariance capture in `imatrix`, and a standalone
`gradmatrix` extractor. Measured result: **+79% on the 0.6B kernel trilogy**
(see [`../MASTER-TABLE.md`](../MASTER-TABLE.md) and
[`../RESULTS_ROLLUP.md`](../RESULTS_ROLLUP.md)). The fused-kernel experiment
reports are in [`../experiments/14-fused-kernel/`](../experiments/14-fused-kernel/).
They were measured on the original b10254 tree (see "History"), so their
`file:line` references point to that tree. In the vendored b10865 patch the
same code sits at shifted lines.

**Why this directory exists.** The OpenBeast repo gitignores `llama.cpp/`
(`.gitignore:2`), so no OpenBeast commit captures that work. Until 2026-08-14
it existed only as uncommitted files in one working tree. A re-clone of
`llama.cpp/`, a repo move or a careless `git checkout .` would have erased it,
and nothing could have restored it.

| Patch | Base (upstream tag) | Branch | Commit in the patch |
|-------|---------------------|--------|---------------------|
| `0001-beast-rank-low-rank-VRAM-research-kernels-gradmatrix.patch` | `b10865` = `d4389a4dd920d24c9592f1dc3badbd69be23bd09` | `beast-rank-kernels` | `8e126574f` |
| `0001-beast-rank-E23-shared-output-basis-for-MoE-LoRA.patch` | `b10254` = `0ef6e55edb306fcbcf73e6f1f41923cccb9cf7f8` | `beast-rank-moe-shared-basis` | `7c6b835b4` |

**The two patches have different bases and both touch `src/llama-graph.cpp`.**
No single base takes both. Apply each by its full file name on its own branch,
as below. Never `git am` a glob like `0001-*.patch`: both files match it, the
E23 patch sorts first, and the series stops part-way with an `am` session open.

## The kernels patch (base b10865)

`0001-beast-rank-low-rank-VRAM-research-kernels-gradmatrix.patch` touches
16 files, with 1,373 insertions and 32 deletions. The counts below come from
the patch's own diffstat:

| Area | Files (+added / −removed) |
|------|-------|
| CUDA kernels | `ggml-cuda/mmvq.cu` (+260/−7), `quantize.cu` (+174/−6), `quantize.cuh` (+8/−1), `ggml-cuda.cu` (+131/−7), `common.cuh` (+27) |
| ggml core | `ggml-alloc.c` (+58/−2), `ggml.c` (+40), `ggml.h` (+1), `ggml-cpu/*` (+2/−1) |
| llama | `llama-graph.cpp` (+33/−7), `llama-context.cpp` (+8/−1) |
| tooling | `tools/imatrix/imatrix.cpp` (+208), `tools/gradmatrix/` (NEW: `gradmatrix.cpp` 418 lines, `CMakeLists.txt` 4), `tools/CMakeLists.txt` (+1) |

Runtime knobs it adds include `GGML_CUDA_DISABLE_LORA_FUSION` and
`GGML_CUDA_LORA_TQ_MIN_ROWS`.

### Reapplying after a re-clone

```bash
cd llama.cpp
git fetch origin --tags
git checkout -b beast-rank-kernels d4389a4dd920d24c9592f1dc3badbd69be23bd09   # tag b10865
git am ../research/lowrank/kernels/0001-beast-rank-low-rank-VRAM-research-kernels-gradmatrix.patch
git log -1 --format=%h        # a fresh am gives a new hash; the exported commit was 8e126574f
```

A build of this branch reports build 10866. It goes into its own build
directory (`build-research/` by convention, see
[`../../README.md`](../../README.md)) and never into the `build/` that
`serve.sh` uses.

To port it onto a newer upstream, such as the current pin, apply it at its
base as above and then `git rebase <target>`. Expect conflicts: upstream
changes several of these files often, and `mmvq.cu` is where past rebases went
wrong (see "History"). If `git am` refuses, fall back to `git apply --3way`.

**Stale text inside the patch.** The commit message embedded in the patch
still describes the first rescue. It says the work was developed "against
b10066-188-g0ef6e55ed" and committed "as a rescue point before rebasing", and
its per-file list (for example `llama-context.cpp +7`, `imatrix.cpp +205`)
predates the rebases. The diff and its diffstat are current. The next
regeneration of the patch with `git format-patch` fixes the message. Until
then, this README is the authority on the base.

## The E23 shared-basis patch (base b10254)

`0001-beast-rank-E23-shared-output-basis-for-MoE-LoRA.patch` is a second,
independent rescue. It was found on 2026-08-15 in the `.wt-e23` worktree, one
day after the kernels rescue, and was at risk in the same way.

`build_lora_mm_id()` applied `lora_b` per-expert unconditionally via
`ggml_mul_mat_id`. The patch adds the shared-basis case: when `lora_b` is 2D
(`ne[2] == 1`) while the base weight is per-expert (`ne[2] > 1`), apply a single
output basis across every expert with a plain `ggml_mul_mat`. One file,
`src/llama-graph.cpp`: 14 insertions, 5 deletions.

This is the adapter *shape* the E28/E29 bytes results depend on. A shared basis
lets rank be spent once instead of once per expert, which is where
"−16.6% adapter bytes at tied KLD" comes from. Without it, the graph builder
cannot express that adapter at all against an MoE base.

- **Developed against:** `0ef6e55ed` (tag `b10254`), 2026-08-04
- **Committed:** `7c6b835b4` on llama.cpp branch `beast-rank-moe-shared-basis`
- **Not** included in the kernels patch. That branch's `llama-graph.cpp`
  differs, so the 2026-08-14 rescue did not capture this.

```bash
cd llama.cpp
git checkout -b beast-rank-moe-shared-basis 0ef6e55edb306fcbcf73e6f1f41923cccb9cf7f8   # tag b10254
git am ../research/lowrank/kernels/0001-beast-rank-E23-shared-output-basis-for-MoE-LoRA.patch
```

⚠️ **Not rebased.** Unlike the kernels patch, this still sits on `b10254`.
No one has tried porting it to b10865 or to the current pin. It touches
`build_lora_mm_id`, which upstream may have moved. Once it is ported, vendor
the pair as one `0001`/`0002` series with one base.

## History

### First rescue, 2026-08-14 (base b10254)

The work was developed 2026-08-03/04 against
`0ef6e55edb306fcbcf73e6f1f41923cccb9cf7f8` (tag `b10254`). It was committed
2026-08-14 as `3690cab8b` on the local branch `beast-rank-kernels`, and was
built and measured with the 2026-08-04 build of that tree. That first export
(16 files, 1,367 insertions) is no longer vendored: the 2026-09-09 rebase
below replaced it.

### Rebase 2026-08-14: onto b10434

Carried forward 180 commits to upstream `b10434` (branch commit `7ffa5cb9c`).

**Conflicts: 3 files, 4 hunks.** All 11 other files merged automatically,
including every CUDA kernel (`mmvq.cu`, `quantize.cu`, `ggml-cuda.cu`,
`common.cuh`).

| File | Conflict | Resolution |
|------|----------|------------|
| `ggml/src/ggml.c` | upstream added `ggml_build_forward_order()` at the same spot as our `ggml_gradmatrix_cut_op()` | kept both — independent additions |
| `src/llama-context.cpp` (1) | upstream introduced `uint32_t res;` where we declare `gradmatrix_scale` | kept both declarations |
| `src/llama-context.cpp` (2) | upstream restructured early-returns into one accumulated `res` | **took upstream's structure and did NOT re-apply the scale here** — the final `return gradmatrix_scale*res;` already covers both branches; scaling in both places would compound to 64× |
| `tools/imatrix/imatrix.cpp` | upstream added a non-finite check where we call `gram_accumulate()` | kept both, finite check **first**, so bad activations abort before polluting the Gram matrix |

Verified beyond compiling. It built clean (0 errors, all binaries including
`llama-gradmatrix`) and was measured against the pre-rebase numbers on
Qwen3.8-27B Q5 + MTP n4 @ 262144:

| | Decode | Draft acceptance | VRAM |
|---|---|---|---|
| pre-rebase (b10254) | 123.7 tok/s | 196/407 = 48% | 28,852 MiB |
| **post-rebase (b10434)** | **121.8 tok/s** | **196/407 = 48%** | 28,843 MiB |

The −1.5% is run-to-run noise, and the draft counts are *byte-identical* at
temperature 0, so the compute path is unchanged. This run was also the
mandatory post-rebuild tok/s check for the upstream MTP throughput regression
(#25489, see [`../../../docs/LLAMACPP_WATCH.md`](../../../docs/LLAMACPP_WATCH.md)),
and it showed no sign of that regression. At the time this tree was a side
build, never the serving build.

### Rebase 2026-09-09: onto b10865 (the vendored patch)

Resolved: glu_limit/lora union (common.cuh ×2), halve_iters template-param
insertion + lora instantiation shift (mmvq.cu — the trap), SET_ROWS assert
union (ggml.c), KIMI_K3 branch + gradmatrix_scale union (llama-context.cpp,
scale applied once at final return). Compiles clean as b10866 @ `8e126574f`,
and this is the commit the vendored patch exports. At the time, serving used
the pristine b10865 build and this patch lived only in a side build. The
older side builds of 2026-08 were marked deletable then. The llama.cpp pin
has since replaced the b10865 serving build (see "Status").
