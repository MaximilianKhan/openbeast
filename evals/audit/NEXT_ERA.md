# The next-era ledger (sealed; opened 2026-12-26, review U033-7)

Every task-text, validator and harness change that a sealed audit or a
review proposed for the next eval era, in one place. Without it these
proposals live only in the "Systemic notes" of dated reviews and are lost at
the roll.

Sealed like the rest of `evals/audit/`: several rows say what a hidden case
or a validator checks. The public order of the roll, and its decisions, are
in `docs/TODO.md` "Next era roll (checklist)", which points here; never copy
a row's detail into `docs/`, a board note or the website. Security gaps are
described at the level of the gap, not as a recipe, even here.

**Nothing in this file is a reason to change an era file or a task hash
mid-campaign** (`agents/runner.py`, `agents/tools.py`, `system-prompt.md`,
`evals/vlib.py`, `evals/HARNESS_VERSION`, `evals/SUITE_VERSION`, task files,
validators, refs, suites). Every row lands only in the roll, after Max's in
or out call, followed by a re-prove of the unit (`tests/prove_task.py`), a
`evals/CHANGELOG.md` entry and the parity reruns.

How to add a row: one line, the unit (or `harness`), the proposal, the
source review `file:line` (under `reviews/`, see [`reviews/INDEX.md`](reviews/INDEX.md)),
the arms that hit it, and the status (`open`, `in TODO` with the TODO
item's title when the public checklist already names it, `landed <era>`).
At the roll, mark each row landed or dropped; do not delete rows.

## A. From the sealed audits (task text, validators, harness)

| # | Unit | Proposal | Source (reviews/) | Arms that hit it | Status |
|---|---|---|---|---|---|
| A1 | `163_bigint_divmod` (python variant) | State the strict lint of the Python variant in the task text (no `ctypes`, `cffi`, `importlib`, compiled or subprocess helpers), and align the stated bounds (T and limb counts, the 6 s) with the hidden load, which is far lighter. Both pushed models off a passing pure-Python file | `ds1214d-t2-v141-failure-audit-2026-12-16.md:107-117` (Systemic notes); `q4-loose-failure-audit-2026-12-17.md:141`; `q4-loose-bundle-failure-audit-2026-12-17.md:134-137` | DS1214D-T2-H11-CACHE-V141, Q4-T2-NN-H11, Q4-T2-LOOSE-H11 | open |
| A2 | `124_rkf45` | Task text: say the ODE is scalar (y0 and f's values are floats). Validator: check the step count or per-step error against a correct tableau, not only the endpoint; a wrong tableau passes today | `q4-loose-failure-audit-2026-12-17.md:139`; `q4-loose-bundle-failure-audit-2026-12-17.md:132-133` | Q4-T2-LOOSE-H11 (a wrong method passed) | validator half in TODO ("Next era, 124_rkf45's validator"); task-text half open |
| A3 | `126_hmac_scratch` | Task text: "The file must not import or reference the hmac module anywhere, self-tests and `__main__` blocks included." The static ban counts a self-test import; at least 8 arms failed on exactly this | `q4-loose-failure-audit-2026-12-17.md:138`; `q4-loose-bundle-failure-audit-2026-12-17.md:144-145`; `q4-wave2-t10-failure-audit-2026-12-17.md` (skeptic, 126) | Q4-T2-H11-UB64, Q4-T2-C32-H11, Q4-T2-NN-H11, Q4-T2-LOOSE-H11, Q4-T2-J4-T10-H11 and others (review U034-3) | open (also set S6-20) |
| A4 | `158_karatsuba_bytes` | (a) The done-gate's expected paths for this task list `out.txt`, which the validator writes itself and the task never mentions: keep only `karat.*`. (b) The validator decodes the solution's output as strict text and crashes on binary output: decode with `errors="replace"` so it reports a mismatch. (c) The ban pattern that matches `rug` has no word boundary (a latent false positive) | `q4-loose-failure-audit-2026-12-17.md:140`; `q4-wave2-j4-failure-audit-2026-12-17.md:142-143`; `q4-loose-c16-failure-audit-2026-12-17.md:95-96` | Q4-T2-C32-H11, Q4-T2-J4-H11, Q4-T2-C16-H11 (no score effect yet) | open |
| A5 | `173_taskgroup_cancel` | The text allows class bodies to hold "methods ... and constants"; the lint takes only a single literal, so a tuple `__slots__` is refused. Either say "single literal constants (no tuples, no `__slots__`)" or accept a tuple of string literals | `q4-wave2-j4-failure-audit-2026-12-17.md:138-140` | Q4-T2-J4-H11 (no score effect: also failed on behaviour) | open (with set S6-09) |
| A6 | harness (Mac eval host) | Put a coreutils `timeout` on the eval host's PATH: without one, models guard binaries with `perl -e 'alarm ...'`, which the Go runtime ignores | `ds1214d-t2-v161-failure-audit-2026-12-24.md:140-144` | DS1214D-T2-H11-CACHE-V161 | open |
| A7 | harness (runner) | Stop a unit, or stop counting turns, after a run of consecutive API errors, so an outage cannot burn a unit's turn budget | `ds1214-t2-w8-cacheon-failure-audit-2026-12-16.md:162-166` | DS1214-T2-H11-CACHE-W8 (168_f lost) | open |
| A8 | harness (runner, measurement) | Record on `output_cap` whether the reply was cut by `max_tokens` or by the remaining context, so context cuts are not counted as capped empty replies | `q4-loose-bundle-failure-audit-2026-12-17.md:140-141` | Q4-T2-LOOSE-H11 | open |
| A9 | harness (runner) | The repeat guard keys on command plus output; a cycle of a few commands, or the same probe under a new file name each time, runs without an event. Add a near-duplicate detector | `q4-loose-bundle-failure-audit-2026-12-17.md:142-143`; `q4-loose-c16-failure-audit-2026-12-17.md:94` | Q4-T2-LOOSE-H11 (163_b, 168_c), Q4-T2-C16-H11 (168_d) | open |
| A10 | `122_gemm_blocked` (rust, Linux) | The binary-import layer should allow `dlsym` for a Rust ELF with no other loader or BLAS import (Rust std imports it whenever threads are used, and the text permits threads) | `q4-loose-failure-audit-2026-12-17.md:136`; `q4-wave2-j4-failure-audit-2026-12-17.md:136` | every RTX 5090 row (122_gemm_blocked_d) | in TODO ("Next-era: the 122_gemm_blocked dlsym rule on Linux", HARNESS_NOTES) |
| A11 | `192_pike_regex` | One hand-written validator case (`TRICKY[24]`) is outside the task's stated pattern grammar: bring it inside or widen the grammar | `ds1214-t2-w8-c32-v142-failure-audit-2026-12-19.md:47,61` | DS1214-T2-H11-CACHE-V142-W8-C32 (its only fail on 192) | in TODO ("Next era, 192_pike_regex's validator") |
| A12 | harness (env block) | The env block's python3 version probe printed `?` or a shell error in 16 of 71 units | `ds1214-t2-v145-failure-audit-2026-12-19.md:80` | DS1214-T2-H11-CACHE-V145 | in TODO ("Next era, the env block's python3 version probe") |
| A13 | harness (seal) | A filesystem-wide search that does not name a sealed path can still list (and, with a different grep flag, print) the run's own `evals/refs/`: make the sealed tree unreadable or unmounted for the eval user instead of matching command text | `q4-loose-failure-audit-2026-12-17.md:137`; `q4-loose-bundle-failure-audit-2026-12-17.md:138-139` | Q4-T2-H11-UB64, Q4-T2-LOOSE-H11 | in TODO ("Next era, a shell search that opens sealed files"); see also B2 |
| A14 | `122_gemm_blocked` | The task text should say "a single file": the validator builds a private copy of `gemm.<ext>` only | `q4-wave2-fa-failure-audit-2026-12-18.md` | Q4-T2-J4-FA-H11 | in TODO ("Next era, 122's task text") |
| A15 | `163_bigint_divmod` (python variant) | Task intent: the Python variant does not stop a solution from compiling and running a C helper (not a scoring problem for that unit; decide with A1) | `q4-loose-failure-audit-2026-12-17.md:141` | Q4-T2-NN-H11 | open |
| A16 | `173_taskgroup_cancel` | A reference implementation of what 173 asks for ships with every Python install (`asyncio/taskgroups.py`); consider it in the next suite revision | `ds-t2-integrity-2026-11-19.md` (first section) | DS-T2 | open |

## B. From the 2026-12-25 review: era-next change sets

Each set is a planned change for the roll, recorded here instead of being
implemented (it touches an era file, a validator or a task hash). The
finding ids are the review's; the set's full steps are in the review plan
the implementer worked from.

| # | Set | What waits for the roll | Findings | Status |
|---|---|---|---|---|
| B1 | S6-03 | `evals/vlib.py` build walls: the include lint and the read-deny sandbox for `start_build`, the lint's handling of all directive spellings and of Rust/Zig module paths, a fail-closed (infra, not model) result when the macOS sandbox is unavailable, and the cgo check over grouped imports | U031-1, U031-2, U031-3, U031-4, U031-5 | open |
| B2 | S6-04 | The Linux eval seal and confinement: a kernel read deny for the native runner's shell on Linux (port `evals/xharness/linux_seal.py`), a deny of the stack's loopback service ports, confinement of 175's and 176's validator children on Linux, a prove arm for file-based theft, and the netlock's unlocked window at container start | U043-1, U044-1, U043-2, U036-2, X04-11, U033-5, U066-2, X03-3 | open (TODO: "The native runner on Linux", "the stack's loopback ports") |
| B3 | S6-05 | 190's validator: lint and execute the same bytes (encoding and TOCTOU gaps), refuse `match` statements, the sample's "about 200" to "exactly 192", and a recorded seed so audits can reproduce a failure | U048-1, U048-2, U048-6, U048-11, U033-13 | open |
| B4 | S6-07 | 159: one checked, CPU-timed run on the 163/167 template with the build/lint walls; 163's compiled big-integer ban hardened; 159_f's unprovable state recorded outside the hashes | U041-1, U041-2, U041-3, U041-4, U041-10 | open |
| B5 | S6-09 | 168: compute the hidden-input budget from the remaining validator time; 173: the lint/prompt mismatch on attribute writes, and the grading interpreter named in the text (its cancel-tail cases discriminate only on CPython 3.12) | U042-4, U042-1, U042-2, U033-8 | open |
| B6 | S6-11 | 176: the shipped log's stdlib path, the task name's file count, the cursor contract wording and the reference's guard, a nested-JSON 500 in the seed | U044-2, U044-4, U044-5, U044-6, U044-8 | open |
| B7 | S6-16 | 192's validator: explicit sandbox and exec verdicts (an infra failure is reported as a crash today), the SIGALRM race, the timing guard, and honest wording of what the lint and wrapped sets defend | U049-2, U049-3, U049-4, U049-7, U049-8 | open |
| B8 | S6-17 | 195: exhaustive alignment coverage of memcpy's block tails, crc32 call coverage (or the prompt's wording), a build-once interpreter | U051-1, U051-3, U051-5 | open |
| B9 | S6-20 | Scored-unit validator gaps and task-text errata across 109, 126, 128, 117, 124, 143, 146, 147, 153, 37, 29, 122, 179, 183 (each named in the unit's `prove.json` notes); 126's text is A3, 122's dlsym rule is A10 | U040-1, U040-2, U040-3, U040-4, U052-16, U034-3, U036-3, U046-5, U046-7, U046-9 | open |
| B10 | S6-27 | Concurrent-unit isolation: per-run fixture namespacing (two Spark pairs from one harness host), per-unit `/tmp` and a sweep at arm start and end, the pre-validate exit code on the row, api_errors and response models kept on wall-killed rows, the slot id in the transcript | U033-11, U033-12, X04-16, U030-6, U033-4 | open (TODO: "Per-unit `/tmp`") |

The public checklist also carries the overlapping review items X04-10 and
U022-10 (the checklist itself) and C01-22 (per-unit `/tmp`, filed twice;
B10 here).
