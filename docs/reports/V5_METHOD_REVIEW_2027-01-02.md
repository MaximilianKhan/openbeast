# v5 historical method and import review

The January 2 review went both ways. Some Rust matrix multiplication
submissions lost credit because a validator stopped before measuring the
answer. Some differential equation submissions received credit without
implementing the requested method. A third group violated an explicit import
restriction. The evidence supports no blanket adjustment.

## Coverage

These are counts of archived files at `5a8cfe35`, before repair merges,
integrity exclusions and run selection. One file may contain several
attempts. One correction can affect multiple derived numbers. Use the
generated board for scores.

| Historical task 124 passes | Archived | Recovered | Confirmed | Rejected | Missing |
|---|---:|---:|---:|---:|---:|
| macOS board | 48 | 45 | 41 | 4 | 3 |
| Linux board | 35 | 35 | 22 | 13 | 0 |
| Linux seed repeats | 35 | 35 | 26 | 9 | 0 |
| Total | 118 | 115 | 89 | 26 | 3 |

All recovered submissions passed the earlier validator again. The revised
check distinguishes the requested Runge–Kutta–Fehlberg method from other
ways of reaching an accurate result. We evaluated each recovered submission
twice with the revised check. GLM-B, GLM-C and GLM-E lack recoverable sources.
Their earlier results remain unverified. The first four-Spark FP8 run,
outside this snapshot, passed both checks and is included only in the
private macOS bundle.

For task 126, 48 files recorded the prohibited HMAC import. We inspected
the syntax trees of 50 source attempts, including three candidates for one
best-of-three result. All 50 contained the import in self-test code. The
restriction applies to the entire submission. Keep those failures and
make the file-wide scope explicit to future entrants. Separate local tests
from the submitted module.

For task 122, 39 of the 45 Linux Rust seed files stopped at the binary
guard. The other six had five passes and a compilation failure. All 39
reproduced the original guard verdict. On two revised checks 34 passed,
four produced incorrect values and one exceeded the CPU budget, including
a separate serial retry. This concerns the seed files only.

The older GLM-L0 C submission remained incorrect on replay. The GLM-B and
GLM-E C submissions were unavailable. A [historical calibration
report](V5_EVAL_HOST_CALIBRATION-2026-11-23.md) describes an earlier GLM-E
replay. That record cannot substitute for fresh independent verification.

## Reproduction

In a clean checkout at `5a8cfe35`, count the archived task records with
this read-only script.

```python
import collections
import json
from pathlib import Path

for directory in ("evals/boards/v5", "evals/solve_rate/results"):
    counts = collections.Counter()
    for path in Path(directory).glob("eval-*.json"):
        data = json.loads(path.read_text())
        system = data["runtime"]["platform"].split("-")[0]
        for task in data["tasks"]:
            unit = task["id"]
            if unit == "124_rkf45" and task["passed"]:
                counts[system, unit] += 1
            if unit == "126_hmac_scratch" and "hmac module is banned" in str(task.get("validation_output")):
                counts[system, unit] += 1
    print(directory, counts)
```

The import totals are 3 macOS board, 23 Linux board and 22 Linux repeats.
Use the revised checkout for `python3 -m pytest -q tests/test_rkf45_method.py`.
These public checks reproduce coverage and controls. Independent replay
of individual submissions requires the private transcripts. Reconstruct
the final successful writes and edits, verify source digests, run the
original and revised validators under the archived resource limits in
clean isolated workspaces, and compare both revised results. Never execute
commands from a saved transcript as a recovery step.

Private evidence bundles are identified by SHA-256 for maintainers.

| Bundle | SHA-256 |
|---|---|
| rkf-linux.json | `69550ca7fb93caa70e11f663e696d73c98d1d9b054b7ff867704542340be7cc3` |
| rkf-mac.json | `cd852b6a26e978f5dc674d226e1e95941c26aead89f5e14c982ef807791093da` |
| hmac-linux.json | `b640419dc0bd8d169f4a7f37b332e3dc60822224ce341b717bf4d5c416926b12` |
| hmac-mac.json | `c53528f99d3e778a287c2a3ea13d38f8963791728122bcf308832c966a9d5098` |
| seed-evidence.json | `9a734e650393283d2789af3c1545f78e6ba52e8d0defef85dc13bb791c62161e` |

## Timing controls and algorithm choice

The Mini completed some deliberately slow programs inside their deadlines.
That exposed two different issues. A fast Karatsuba implementation can be
legitimate even with a large schoolbook cutoff. For convolution, a fast
Karatsuba implementation can meet the time limit while failing the prompt's
requirement to use a number-theoretic transform (NTT). **Elapsed time alone
cannot certify algorithm choice.**

The Python multiplication and convolution controls now take at least 5.25 seconds. The
native multiplication controls and the Python and Rust convolution controls
perform more quadratic work. These changes test enforcement of the time
limit. The prompts, measured inputs and submission deadlines stay fixed.
A separate coroutine control checks completion order first so that a
blocking scheduler reports the semantic failure even on a loaded machine.

We screened historical passes for evidence of the wrong algorithm. The
counts describe raw archived passes, including repeats. Source recovery
includes matching transcripts and saved submissions.

| Evaluator | Task | Screened / raw passes | Python programs screened |
| --- | --- | ---: | ---: |
| Linux | 158 multiplication | 286 / 286 | 47 |
| Linux | 159 convolution | 226 / 226 | 45 |
| macOS | 158 multiplication | 222 / 235 | 46 |
| macOS | 159 convolution | 226 / 242 | 45 |

The recovered Python programs showed three recursive products or forward
and inverse transform calls in their syntax trees. Other languages received
a lighter check of source structure. No change to a score follows from
this screen. It leaves 29 Mac passes without recoverable source. Nine Linux
multiplication transcripts had ambiguous edits. A call site can be unused,
and a transcript may omit subsequent edits. Preserve final source privately
and review method compliance separately before accepting a new result.
