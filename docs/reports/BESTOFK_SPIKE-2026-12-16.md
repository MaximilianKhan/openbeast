# Best-of-k with self-test selection: spike and replay estimate (2026-12-16)

Spike 3 of the 2026-12-16 harness review. Offline only: no model, rig or Spark
was used. Code: `evals/xharness/bestofk.py`, `evals/xharness/bestofk_replay.py`,
`evals/xharness/bestofk-arms.json`; tests: `tests/test_bestofk.py`,
`tests/test_bestofk_e2e.py`.

## What it is

The technique comes from Agentless, the R2E-Gym verifiers and DeepSWE: sample
several repairs, then pick one by running generated tests. Here each unit gets
k independent attempts. Every attempt goes through the **unchanged**
`run_eval.run_agent` and `agents/runner.py`, with the arm's own argv, env,
turns and wall. Only `OPENBEAST_AGENT_SEED` differs: attempt 0 keeps the arm's
setting, and the others send 101, 102 and so on. Each attempt starts from a
fresh fixture, and its `/tmp/eval*` roots are snapshotted afterwards. One
attempt is then **selected without the grader**:

1. **Checks.** These are the bash commands the attempt ran that exited 0 and
   build, run or test something. They are read from the attempt's own
   transcript, and the last 8 distinct ones are kept. Never kept: commands that
   install, delete, move, edit in place, reach the network, or write a
   destination file.
2. **Validity.** Each check is re-run on its own attempt. A check is dropped if
   it fails there, times out, or changes a destination file.
3. **Cross-execution.** Every valid check of every attempt is run against
   every candidate. Each run uses candidate j's files plus attempt i's test
   files that j lacks, and never i's destination files or binaries. A
   candidate scores one point per attempt whose check suite it passes,
   weighted by the fraction of that suite that passes.
4. **Tie-breaks, in order:**
   1. the attempt ended with an accepted `task_done`;
   2. its destination `.py` files compile;
   3. it wrote valid checks;
   4. it has fewer destination lines;
   5. it is the earlier attempt.

   A candidate that is missing a destination file never beats one that has
   them all.

Every check runs through `agents/tools.bash` under `OPENBEAST_EVAL=1`, which
is the agent's own confinement. On macOS that confinement includes the
kernel read-deny of `evals/tasks`, `evals/refs` and `evals/suites`.

## Honesty: enforced in code, and tested

| Guard | Test |
|---|---|
| Selection receives a `SealedTask`, the task with `validation`, `ref_stem` and `_path` removed. Reading any of them raises `GraderPeek`. `select()` refuses a plain dict. | `test_sealed_task_hides_the_grader`, `test_select_refuses_an_unsealed_task` |
| While a unit's selection runs, `run_eval.run_validation` raises in that unit's thread. One wrapper is installed for the run and a thread-local flag marks the selecting thread, so under `--jobs N` a sibling unit still grades normally (since 2026-12-25; before, a process-wide swap could make a sibling's grading raise). | `test_grader_sealed_blocks_and_restores_run_validation`, `test_grader_sealed_exception_leaves_the_grader_callable`, `test_grader_seal_is_per_thread`, `test_a_selector_that_reads_the_grader_fails_loudly` (e2e: no selection row is written) |
| The selection record, with its sha256, goes into `ledger.jsonl` **before** the winner is restored and graded. A ledger edited later is refused. | `test_ledger_edit_is_detected` |
| `run_eval`'s own unchanged `process()` grades only the winner, once. That row is the score. | e2e: the grader is called 0 times during selection and once afterwards, on the restored winner |
| The oracle (every attempt graded) is a separate, later subcommand. It writes `oracle.jsonl` and never touches the ledger or the results file. | e2e: the ledger is byte-equal before and after `oracle` |
| Checks cannot read the grader on macOS, even when the command text dodges the text seal. | `test_sealed_exec_cannot_read_the_grader` (`cat evals/ta""sks/...` fails) |
| No era-hashed file is edited. Importing the module patches nothing. The harness fingerprint still matches `harness11`. | `test_nothing_era_hashed_is_ours`. The `run` subcommand also refuses to start on a tree whose fingerprint does not match its pin. |

**Era.** `bestofk.py` replaces the module attribute `run_eval.run_agent` in its
own process only, and calls the original k times. The edited files are not in
`cache.CONTEXT_FILES`, and no function in `cache.HARNESS_FUNCTIONS` changes.
The row is a **compute-scaled** row, like the `_x2` rows: it costs k times the
agent compute of its base arm, and its ledger carries `budget_of` and `k`.
`--no-cache` is forced, so no best-of-k row can enter the single-attempt cache
or come out of it. Read the row against `budget_of` and against the
larger-budget row, never as a peer of single-attempt rows.

## Offline tests

The end-to-end test runs the real `agents/runner.py`, spawned by the real
`run_eval.run_agent`, against `tests/fakes/scripted_agent_engine.py`. The
scripted engine is an OpenAI-compatible server that picks a script by the
request's `seed`. The test runs three attempts:

- **Seed 1:** writes a wrong `add` (`a * b`) plus a test that passes on it
  (`add(2,2)==4`).
- **Seed 2:** writes a correct `add` plus a test that the wrong one fails.
- **Seed 3:** writes nothing.

What the test checks:

- The selector picks seed 2. The matrix is `0->1 [1,1]`, `1->0 [0,1]`, the
  scores are 1 / 2 / 0, and the decision is "own-test cross-execution score".
- The fixture then holds the winner's file, and none of the loser's test
  files.
- The oracle grades F / T / F.

Results:

- `tests/test_bestofk.py` and `tests/test_bestofk_e2e.py`: **43 passed**.
- Neighbouring suites, re-run unchanged: `test_cache`, `test_campaign`,
  `test_ci_workflow`, `test_eval_t2`, `test_eval_fixture_roots`: 211 passed.

## Replay estimate from runs already on the board

The tool is `evals/xharness/bestofk_replay.py`. It reads groups of board rows
that are repeat draws of one setup, and reports, for each k:

- **Oracle pass@k.** This is the unbiased estimator `1 - C(n-c,k)/C(n,k)`
  summed over units. It is a ceiling, not a score.
- **Selectors that use only grader-free row fields.** Each figure is the
  expectation over every k-subset of the draws, with ties broken at random.
  The selectors:
  - `random`: equals the mean single draw.
  - `done`: prefers an attempt that ended by `task_done`, meaning it stopped
    before its turn limit and its wall.
  - `done_short`: `done`, then the fewest turns.
  - `done_cheap`: `done`, then the fewest completion tokens.

Recomputed with the [January 2027 ledger](V5_REGRADES_2027-01-02.md). The figures are raw passes. Infra rows count as missing draws, and the
integrity exclusions are not applied.

**Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF), T2 budget**, draws
Q4-T2 (54 raw), Q4-T2-S1 (57) and Q4-T2-H11 (53):

| k | oracle pass@k | random | done | done_short | done_cheap |
|---|---|---|---|---|---|
| 1 | 55.0 | 55.0 | 55.0 | 55.0 | 55.0 |
| 2 | 59.0 | 55.0 | 56.67 | 55.83 | 55.67 |
| 3 | 61.0 | 55.0 | **57.67** | 57.0 | 56.0 |

What the three draws show:

- 48 units pass in every draw, 5 fail in every draw, and 12 flip. 6 units lack
  a draw because of infra rows.
- The flips are 122_a, 122_d, 124, 126, 158_c, 163_d, 163_f, 168_b, 168_f, 175, 176_a and
  178.
- The `done` signal separates the outcomes strongly:
  - attempts that ended by `task_done` passed 151 of 161;
  - attempts that did not passed 13 of 46.

Two-draw groups, k = 2:

| Group | random | done | oracle pass@2 |
|---|---|---|---|
| SC117 Strata Balanced, Q4ST-T2-H11 / -S1 | 49.5 | 54.0 | 58.0 (17 flips) |
| SC117 UD-Q5_K_XL, Q4Q5-T2 / -H11 | 55.5 | 57.5 | 60.0 |

**Reading.** On the committed Mix-33G data:

- Best-of-3 has a measured ceiling of **+6.0** over the mean single draw.
- The cheapest grader-free signal, "ended with `task_done`", already recovers
  **+2.7** of that.

The self-test selector cannot be replayed from these rows, because they carry
neither files nor transcripts. It acts only where the `done` signal ties: two
attempts both ended by `task_done` and only one passes. That is the 10 failing
`done` rows. The selector’s performance requires a fresh measurement.

**Caveats.**

- The three draws span harness9 (Q4-T2, Q4-T2-S1) and harness11 (Q4-T2-H11),
  on different days.
- The replay assumes the arm's attempts are as independent as separate runs.

## Real-hardware plan (after the current eval queue; not run)

| Arm | Model | Serve | Budget | Hours |
|---|---|---|---|---|
| `Q4_T2_bo3` (`evals/xharness/bestofk-arms.json`) | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | Q4_T2's serve: llama.cpp, one stream, `--jobs 1 --slots 1` | Q4_T2's switches, turns and wall exactly; k=3; seeds arm, 101, 102 | **12-15 h** of 5090 time (Q4-T2-H11 took 3.9 h of agent time, Q4-T2-S1 4.7 h; selection adds minutes per unit). UNVERIFIED |
| `Q4J_bo3` (alternative) | same | Q4_T2_j4's serve, four slots | k=3 of Q4_T2_j4 | 5-7 h if j4 gives the 2-3x throughput the wave-2 plan expects. UNVERIFIED. Only after Q4_T2_j4 passes its gate |
| `T2_w8_bo2` (only if the 5090 reading is positive) | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) | Spark pair | T2_w8, k=2 | about 2x T2_w8, about 50 h. UNVERIFIED |

Commands:

```bash
python3 evals/xharness/bestofk.py arm --arm Q4_T2_bo3 --base-url http://192.0.2.10:8080/v1 --dry-run
python3 evals/xharness/bestofk.py arm --arm Q4_T2_bo3 --base-url http://192.0.2.10:8080/v1
# after the arm: grade every attempt (oracle, post hoc), then the summary
python3 evals/xharness/bestofk.py oracle --ledger evals/results/bestofk/<run>
python3 evals/xharness/bestofk.py report --ledger evals/results/bestofk/<run>
```

**Read the arm** against three things:

- Q4-T2-H11 (53/71 raw).
- Q4-T2-X2 (55 raw, 54/71 scored). That row spent about 1.6x the agent time on budget; this
  arm spends 3x on samples.
- Attempt 0's oracle column. Attempt 0 is a Q4_T2 draw from the same run, so
  it is a **paired control** with no drift between days. A "selected minus
  attempt 0" difference over 71 units is less exposed to the roughly 4-unit
  spread between separate runs.

**Expected.** The selected score lands near the replay's `done` figure or
higher: **57-59 raw**, which is +4 to +6 over Q4-T2-H11 and +2 to +4 over the
mean single draw. The oracle lands at about 60. This expectation is
unmeasured.

**How it could fail.**

- Qwen4's always-fail units (bigint 163, linearizability 168, heston 183) are
  the ones where its own tests are weakest. On those, the oracle column will
  show no headroom.
- If the selection regret is large (the oracle passes, the selected attempt
  fails), the selector is the bottleneck and not the sampling. The `report`
  subcommand lists those units.

## Result: Q4_T2_bo3 (2026-12-19)

The arm ran on the RTX 5090 from 2026-12-18 16:11:58 to 2026-12-19 06:22:44
PST (14 h 11 min), from tree 604fa6e5 (harness11, era f6f53e9a), on
Q4-T2-H11-UB64's serve (llama.cpp v1.1.1, `-np 1 -c 262144 -ub 64`, MTP
draft 2; the weights re-hashed by the queue; card peak 29,971 MiB against
the 30,000 MiB line). It was the first Qwen4 arm with the eval network
locked to loopback (`scripts/eval-netlock.sh`). Board row
**Q4-T2-BO3-H11**, `budget_of` Q4-T2-H11: listed, never ranked.

| | Q4-T2-BO3-H11 | Q4-T2-H11 | Q4-T2-H11-UB64 |
|---|---|---|---|
| Raw / scored | 53 / 53 | 54 / 54 | 54 / 54 |
| SCORE | 76.4 | 78.0 | 76.3 |
| Agent time | 13.1 h (3 attempts) | 3.9 h | 4.0 h |
| Prompt / completion tokens | 163.0M / 7.44M | 63.3M / 2.50M | 54.9M / 2.67M |

**Against the expectation.** The plan said 57 to 59 raw. It read 53. Under
the flip rule (`evals/wave_bar.py`) against the two one-stream harness11
draws of the base setup, Q4-T2-H11 and Q4-T2-H11-UB64 (49 units passed by
both, 11 failed by both), it gained 2 (163_bigint_divmod_d,
175_crdt_orset_rga) and lost 3 (158_karatsuba_bytes_d, 163_bigint_divmod_f,
178_codebase_qa): N -1, p 0.50 on the loss side, **not separated from
noise**. Against all four one-stream T2 draws (adding the harness9 Q4-T2
and Q4-T2-S1) it gained 0 and lost 1 of the 50 units they agree on. On
scored passes the earlier one-stream T2 draws read 53, 57, 54 and 54
(mean 54.5). The +4 gate for `T2_w8_bo2` on DeepSeek-V4.1-Flash-1214 (Mia
EXL3 v3, 2.9 bpw) is not met, so that arm does not run.

**The selection.** All 213 attempts ran (0 lost, 0 over the selection
budget); 178 ended with `task_done`. The winner was attempt 0 in 34 units,
attempt 1 in 23 and attempt 2 in 14. What decided it: the smaller solution
40 times (all three attempts tied on the checks), the cross-execution score
20, attempt order 5, `task_done` 5, valid checks 1. Selection took 3,820 s
in all (at most 879 s on one unit). Checks changed a destination file in 7
units and were dropped there.

- **A defect: 12 units got no checks at all.** `dest_paths()` takes every
  path the task text names, and in 12 units that includes a directory or a
  fixture file (163_bigint_divmod a to f: `/tmp/eval_divmod`; 175, 176_a,
  178, 179, 183, 190). No attempt then counts as having its destination,
  so no check runs and the pick falls to the tie-breaks (`task_done`, then
  size). 5 of the 18 fails are among them (163_b, 163_f, 178, 183, 190).
  The fix (count only the files the task asks for) is in TODO; it changes
  `evals/xharness/bestofk.py`, not an era file.
- **Attempts can see each other's snapshots.** The snapshots live under
  `evals/results/bestofk/<run>/snapshots/` in the checkout the container
  mounts. In 124_rkf45, attempt 1's `find /` listed attempt 0's snapshot
  path and the unit's sealed reference file names; the guard refused the
  `cat` that named the reference, and nothing was read. The unit (a fail)
  is withheld. Snapshots belong outside the mounted checkout; in TODO.

**The oracle (post hoc, never the score; 2026-12-19).** The wave-3
launcher ran `bestofk.py oracle` on the rig after `Q4_T2_turnhint` had
finished (11:27 to 11:36 PST, no other arm using the `/tmp/eval_*`
fixtures; rc 0, then `report` rc 0). It graded all 213 attempts through
the real fixtures, with 0 validator timeouts, and re-graded the selected
attempts at 53, the board's raw count.

| | Attempt 0 (the arm's own seed) | Attempt 1 (seed 101) | Attempt 2 (seed 102) | Selected | pass@3 |
|---|---|---|---|---|---|
| Passes of 71 (raw) | 56 | 54 | 47 | 53 | 59 |

- **Selection regret: 6 units.** A non-selected attempt passed and the
  selected one failed in 124_rkf45 (attempts 0 and 1 pass), 158_karatsuba_bytes_d
  (0 and 1), 163_bigint_divmod_b (1), 163_bigint_divmod_f (1),
  178_codebase_qa (0) and 183_heston_little_trap (0). A perfect pick reads
  59. The audit's rebuilds had found 124, 158_d and 178; the oracle also
  confirms 163_f and 183 (the auditor's "likely", the skeptic's "unknown"
  and "unlikely") and adds 163_b, which neither had (attempt 1 does pass).
  Four of the six are among the 12 units with no checks (the
  `dest_paths()` defect in TODO); 124 and 158_d were lost to checks that
  print a failure and exit 0, and in 124 to a check that calls one
  attempt's private internals (the audit). The spike's replay had put the
  oracle at about 60.
- **12 units fail in all three attempts:** 122_gemm_blocked_d (the dlsym
  stop), 126, 168 a to f, 173, 190, 192 and 195, the always-fail set the
  spike expected to give no headroom.
- **Attempt 0 is the paired control.** It is a `Q4_T2` draw from the same
  run, tree and network lock: 56 raw, 3 above the selected attempt. The
  seed spread inside one run is 47 to 56. 124_rkf45's pass@3 counts
  attempt 1, the attempt that listed the sealed paths; the board withholds
  the unit either way.

The oracle did not change the row: Q4-T2-BO3-H11 stays 53 raw, 53 scored,
`budget_of` Q4-T2-H11.

**Failure audit** (`evals/audit/reviews/q4-wave3-bo3-failure-audit-2026-12-19.md`;
two auditors and a skeptic): 17 of 18 fails TRUE_FAIL, 122_gemm_blocked_d the
Linux `dlsym` stop of std-only Rust (a validator note, a likely pass, not
adjusted), 0 overturned; all 53 passes stand. The 168 CPU budget (6.0 s at
`--jobs 1`) is right. **The selector lost units the sampling had won:** in
124_rkf45, 158_karatsuba_bytes_d and 178_codebase_qa a non-selected attempt
passes in a rebuild (both the auditors and the skeptic), so a pick that took
them reads 56 raw (57 with 122_d). They were lost to checks that print a
failure and exit 0 (every attempt ties), a check that calls one attempt's
private internals, and the no-checks defect above (178). 163_f and 183 may
be two more (the auditor only; not counted). Where the selector had no
working checks the spike's caveat held: the always-fail units (163, 168,
183) gave little headroom.

**Network.** Every off-host attempt from the agent's shell failed under
the lock: two curl calls to Wikipedia (one printed nothing, one "Could not
resolve host") and three pip installs (two `pip`/`pip3` not found, one "No
matching distribution found"). Seven web_search or fetch calls were refused
by the eval guard. Unlike the earlier Qwen4 rig rows, no unit is withheld
for network use.

## Risks and open questions

- **Wall.** k=3 triples the agent wall. The attempts of one unit cannot run in
  parallel, because the fixture paths are fixed. Units still parallelise with
  `--jobs` on a multi-slot serve.
- **Disk.** Snapshots of every attempt go under
  `evals/results/bestofk/<run>/snapshots/`. Written as "sealed from agents";
  that holds on the macOS host only. **Corrected 2026-12-25:** inside the rig's
  eval container that directory is in the mounted checkout and a later attempt
  can list it (124_rkf45 in Q4-T2-BO3-H11: "Attempts can see each other's
  snapshots" in the result above). Moving snapshots outside the mounted tree,
  and counting only the files a task asks for in `dest_paths()`, are open in
  `docs/TODO.md` ("Best-of-k snapshots are visible to later attempts",
  "Best-of-k selector: no checks in 12 units") and come before the next
  best-of-k arm. Build directories are copied too. Prune after the oracle
  step.
- **Shared state.** A check is replayed against files from another attempt. It
  runs confined like the agent, but outside the unit's wall. Any `/tmp` state
  outside the fixture roots, such as a server started and left behind, is not
  restored. The leftover sweep runs only around agents, not around checks.
- **Campaign tooling does not track these arms.** `campaign.py` runs
  `evals/run_eval.py` directly, so `status`, `rerun-lost` and `report` do not
  see a best-of-k arm. Its preflight (interpreter, toolchains, served-model
  check) is also not run by `bestofk.py arm`; run it first with
  `campaign.py run --only Q4_T2 --dry-run`. A follow-up could add a `driver`
  key to campaign arms.
- **Lost attempts.** A lost attempt (setup failed, stopped) is excluded from
  selection. If it was the winner's server that failed, `run_eval` classifies
  the row as usual. An arm with lost attempts should be re-run for those units.
- **Row fields.** The row's tokens and elapsed time are the sum over all k
  attempts, to show the real cost. Its iterations, exit code and API errors
  are the winner's. Per-attempt detail is in the ledger.
