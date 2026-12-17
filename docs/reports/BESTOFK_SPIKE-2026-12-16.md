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
| While selection runs, `run_eval.run_validation` is swapped for a function that raises. | `test_grader_sealed_blocks_and_restores_run_validation`, `test_a_selector_that_reads_the_grader_fails_loudly` (e2e: no selection row is written) |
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

The figures are raw passes. Infra rows count as missing draws, and the
integrity exclusions are not applied.

**Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF), T2 budget**, draws
Q4-T2 (54 raw), Q4-T2-S1 (57) and Q4-T2-H11 (54):

| k | oracle pass@k | random | done | done_short | done_cheap |
|---|---|---|---|---|---|
| 1 | 55.3 | 55.3 | 55.3 | 55.3 | 55.3 |
| 2 | 58.7 | 55.3 | 57.0 | 56.2 | 56.0 |
| 3 | 60.0 | 55.3 | **58.0** | 57.0 | 56.0 |

What the three draws show:

- 49 units pass in every draw, 6 fail in every draw, and 10 flip. 6 units lack
  a draw because of infra rows.
- The flips are 122_a, 126, 158_c, 163_d, 163_f, 168_b, 168_f, 175, 176_a and
  178.
- The `done` signal separates the outcomes strongly:
  - attempts that ended by `task_done` passed 152 of 161;
  - attempts that did not passed 13 of 46.

Two-draw groups, k = 2:

| Group | random | done | oracle pass@2 |
|---|---|---|---|
| SC117 Strata Balanced, Q4ST-T2-H11 / -S1 | 48.5 | 53.0 | 57.0 (17 flips) |
| SC117 UD-Q5_K_XL, Q4Q5-T2 / -H11 | 55.0 | 57.0 | 59.0 |

**Reading.** On the committed Mix-33G data:

- Best-of-3 has a measured ceiling of **+4.7** over the mean single draw.
- The cheapest grader-free signal, "ended with `task_done`", already recovers
  **+2.7** of that.

The self-test selector cannot be replayed from these rows, because they carry
neither files nor transcripts. It acts only where the `done` signal ties: two
attempts both ended by `task_done` and only one passes. That is the 9 failing
`done` rows. Its expected place is between 58.0 and 60.0.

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

- Q4-T2-H11 (54/71 raw).
- Q4-T2-X2 (54/71). That row spent about 1.6x the agent time on budget; this
  arm spends 3x on samples.
- Attempt 0's oracle column. Attempt 0 is a Q4_T2 draw from the same run, so
  it is a **paired control** with no drift between days. A "selected minus
  attempt 0" difference over 71 units is less exposed to the roughly 4-unit
  spread between separate runs.

**Expected.** The selected score lands near the replay's `done` figure or
higher: **57-59 raw**, which is +3 to +5 over Q4-T2-H11 and +2 to +4 over the
mean single draw. The oracle lands at about 60. This expectation is
unmeasured.

**How it could fail.**

- Qwen4's always-fail units (bigint 163, linearizability 168, heston 183) are
  the ones where its own tests are weakest. On those, the oracle column will
  show no headroom.
- If the selection regret is large (the oracle passes, the selected attempt
  fails), the selector is the bottleneck and not the sampling. The `report`
  subcommand lists those units.

## Risks and open questions

- **Wall.** k=3 triples the agent wall. The attempts of one unit cannot run in
  parallel, because the fixture paths are fixed. Units still parallelise with
  `--jobs` on a multi-slot serve.
- **Disk.** Snapshots of every attempt go under
  `evals/results/bestofk/<run>/snapshots/`, which is sealed from agents. Build
  directories are copied too. Prune after the oracle step.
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
