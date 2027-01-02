# Linux Rust GEMM replay · January 2, 2027

The Linux validator for `122_gemm_blocked_d` mistook an ordinary Rust
thread startup for evidence of dynamic library use. We reproduced the
rejection on 79 archived submissions. Correcting this guard provides
65 unit credits across board and seed files. The [v5.1 ledger](../../evals/boards/v5/regrades.json)
records changes by file and unit. The board also accounts for other
validator corrections, so these counts alone do not predict rank changes.

| Archived Linux submissions | Original guard reproduced | Passed twice | Already excluded | Credits |
| --- | ---: | ---: | ---: | ---: |
| Board runs | 40 | 39 | 8 | 31 |
| Seed records | 39 | 34 | 0 | 34 |
| Total | 79 | 73 | 8 | 65 |

## What caused it

The reference implementation passed the original six hidden cases.
Adding an empty `std::thread::spawn` and joining it caused a rejection at
the import check. On this Linux toolchain (rustc 1.100.0), Rust's standard
library uses `dlsym@GLIBC_2.34` to query `__pthread_get_minstack`.
The guard stopped before any numerical case ran.

The [validator](../../evals/tasks/122_gemm_blocked.json) now allows this
specific Linux Rust import when the binary also has both `pthread_create`
and `pthread_attr_setstacksize` and the null-terminated stack query name.
That fingerprint is a heuristic. It cannot prove every call's origin.
The source, remaining imports, linkage and runtime map checks still apply.
The [regression tests](../../tests/test_gemm_linux_rust.py) exercise the
fingerprint and its boundaries. The [Darwin investigation](V5_GEMM_DARWIN_2027-01-02.md)
covers a separate platform issue.

## Evidence and limits

For the 40 board runs, we used three external harness snapshots, the
selected best-of-three solution, seven previously archived sources
cross-checked against the transcripts, and 29 transcript reconstructions.
Reconstruction used recorded writes and edits, including literal patches.
A reconstruction is evidence of the submitted program with less certainty
than a saved final file. Source hashes identify the replayed bytes.

We ran the old guard and two independent corrected validations in isolated
Linux containers without network access. The validator drew six fresh
hidden cases per complete validation. We retained the original concurrency
settings for the time allowance. This procedure checks archived code,
without asking a model for another answer. The unchanged reference and
the threaded control both passed the revised validator twice. The linked
BLAS, incorrect edge and reversed operand controls remained rejected.

One board submission (`Q4Q8-T2`) and four seed submissions (`Q4F_r4`,
`SR_Q4Q8_r4`, `SR_Q4ST_r2`, `SR_Q4ST_r5`) still failed numerical
comparisons. `SR_Q4Q5_r2` exceeded the CPU allowance even on two serial
rechecks. Those six failures stand. Eight other board submissions passed
but independently failed integrity review, so their scores also stay
unchanged for this unit. Seed credits affect estimates through the
campaign's existing repeated-unit rules.
