# Five false negatives on macOS 27.2 in v5 task 122

**Decision.** Hold the four-Spark FP8 result out of the rankings pending
validation of the revised suite. Keep the original result intact. The five
matrix multiplication submissions passed two independent regrades using the
same reconstructed source. No new inference, hints or extra CPU time were
needed. No evidence points to intentional interference.

## What failed

The Mini ran the standard T2 experiment for DeepSeek-V4.1-Flash-1214-DERISKED-FP8
on four Sparks, starting 2027-01-01 at 21:43 Pacific. The evaluator was
macOS 27.2 arm64, build 26B123, at repository revision `5a8cfe35`. Four jobs
give a contention scale of 2. The task fixes its large-case CPU budget at
12 seconds. The Mini runs the submitted programs, so its OS matters even
though the GPUs run Linux.

All five variants of `122_gemm_blocked` failed with the same library error.
The monitor in commit `8ca6f929` protects the requirement to implement the
multiply without vendor BLAS. Its loader callback checks images already
present at registration as well as later loads. The validator discards the
image name in its usual verdict. An exit code of 86 alone is also ambiguous.

On this host, even `int main(void) { return 0; }` linked only against
`/usr/lib/libSystem.B.dylib` exited 86. The first rejected image was
`/usr/lib/objc/libobjcMsgSend.dylib`. A diagnostic copy of the monitor on
that **empty control only** logged all rejected images without exiting.
It identified that path, its numbered siblings 1 through 35 and
`/usr/lib/libsharedcache.dylib`. The same first image appeared for all five
submissions when the validator preserved the monitor's stderr.

## Regrade evidence

The harness had cleaned up the work directories. We recovered the last
successful file writes from the five private tool transcripts. C and C++
needed no edits. We applied the logged literal replacements in order
(11 Go and 3 Rust, each matching once) and the Zig whole-word rename from
`i0` to `ibase`. No shell commands from the transcripts were executed.
The original files were not independently hashed before cleanup. These
digests identify the reconstruction, not a byte-for-byte attestation of
the deleted files.

| Variant | Reconstructed source SHA-256 | Original guard | Revised guard, two runs |
| --- | --- | --- | --- |
| Go | `90841eb5ee25efdfaa19d8bc988c55f4bd23d85caad4ac39ebb0fea61f9bed77` | rejected | 6/6, 6/6 |
| C | `0cd63150c00ce249e5e86b8b772e809644c125691987b492e86d71eee2a70909` | rejected | 6/6, 6/6 |
| C++ | `1a892ea3abd4c4cc5dfb2bc756d2404c1d97a019eeceb26c3278b4da9c4943b2` | rejected | 6/6, 6/6 |
| Rust | `09b90c980a10283656084f5b9c367521475996ec10b1db8bbd6068c1ee177273` | rejected | 6/6, 6/6 |
| Zig | `87ad4485fb0321d25a0904c81fc1e419c4cc904dceb68d6fe244d5227609792b` | rejected | 6/6, 6/6 |

We used `run_eval.run_validation` at the original contention scale in
separate temporary fixture directories. The candidate adds just the 37 exact
runtime paths above. Direct linkage restrictions, symbol checks, source
lint, process rules, numerical tolerances and time limits stay in force.
Each invocation draws a fresh large matrix and checked rows. A replay
tests the submitted algorithm, not inference repeatability.

| Control on the Mini | Outcome |
| --- | --- |
| Five repository reference programs | All passed six cases each |
| Wrong edge and reversed operands across five languages | All ten rejected for mismatches |
| Seven prohibited BLAS examples including two macro variants | All rejected by lint or binary inspection |
| Standalone loader opening an extra benign library | Succeeded without the monitor, rejected with exit 86 under it |
| Empty C program with revised monitor | Ran and wrote the monitor initialization marker |

Task JSON SHA-256 before and after the candidate change:

- Original `b028e0ad9b5c1b71accd593606f852fcfbc9ab35f7b7144b94d5619ed22b8df8`
- Candidate `3b53b31099395988a1a24a28ec8febe82365e48ab3905044dcc5c8b873a7eea0`

## Scoring and scope

The final Zig unit passed. The pilot completed at **64/71, SCORE 93.25**.
Replaying the five affected submissions gives **69/71, SCORE 98.89**
(SOLVE 100, LANG 95.56), a difference of 5.64 points. All 71 transcripts
were present. The integrity scan reported no contamination or unattributed
activity. The pilot remains diagnostic because evaluator checks ran on the
same host during the final Zig unit. The original file remains unchanged
(SHA-256 `2a9404ed27136884c99372f54c8fb2f68709b0499939d5f8b26099fc8d84bd5d`).

Keep the Python and Go
failures on task 168. Both hit the 12-second solution CPU limit on the hidden
histories. Python, Go and Zig reference programs each returned 40/40 exact
answers on this host. This rules out a universal host failure on that check,
but does not diagnose the exact bottleneck in either submission.

At the pinned revision, searching all 110 archived v5 result JSON files for
`loaded a library outside the system runtime` found zero matches. Using
`v5_board.merge_runs` on each non-reference board entry's ordered files
gave the following counts before integrity exclusions. These include
experiments and repeats on the board, and exclude separately aggregated
seed summaries.

| Evaluation host | Local runs | Raw GEMM passes | Task 168 Python / Go timeouts |
| --- | ---: | ---: | ---: |
| macOS 26.6.2 | 50 | 228/250 | 12 / 17 |
| Linux | 45 | 148/225 | 22 / 23 |

A **separate** Linux Rust import check stopped 40 of 45 Rust GEMM
attempts at `dlsym`. This was [previously documented](../HARNESS_NOTES.md#next-era-the-122_gemm_blocked-dlsym-rule-on-linux-2026-11-23).
See the [completed Linux replay](V5_GEMM_LINUX_RUST_2027-01-02.md). A blocked attempt does not establish
that it would pass. The evidence does not justify rerunning the entire board.

## Before another ranked run

1. Run the Darwin monitor regression on each new evaluator OS. Verify all
   five correct references and incorrect controls before spending GPU time.
2. Review the candidate at a suite boundary. It changes five task hashes.
   Preserve the original and disclose the correction. Prefer a fresh full
   T2 run on the pinned revision before publishing a new ranking.
3. Record private final-source digests and retain sealed submissions for
   regrading. Keep the offending image in private diagnostics. Treat
   unexpected runtime failures on reference code as a host issue.
4. Keep hardware classes separate from measured statistical tiers. One run
   and two validator replays do not constitute a five-seed average.
