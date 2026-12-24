# DS1214D-T2-H11-CACHE-V161 failure audit (2026-12-24, sealed)

DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) on
upstream TensorFold (Mia's two-Spark 1214 recipe v1.6.1 @ `1035d44`, image
`...-84df67098562`, session (prefix KV) caching on, `SESSION_MARKS=0`,
`THINKING_BUDGET_LOW/MEDIUM=0`, `LOOP_GUARD=0`, `TOOL_GRAMMAR=0`,
`SESSION_DISK=1`, the vision sidecar on and idle), 2x DGX Spark, campaign
`v5-thinking-first` arm T2 (`--wall-scale 2`: 3,600 s for the 60-turn
units; the 8,192-token per-turn cap, the act nudge), harness11 (era
`f6f53e9a3829b1fd`, tree `93bb6612`, clean; the tree of V152). Results file
`eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-20261224-072050.json`,
2026-12-24 07:20:48 to 13:21:51 PST. 71 units: 64 passed, 7 failed, 0
lost.

Kept under `evals/audit/` on purpose: it names what the hidden cases test
and how each solution was wrong.

## Method and its limits

- `evals/audit/prepare.py` (origin/main `bfc83e55`, pointed read-only at
  the run's tree and at copies of its results file and of its 71
  transcripts): 7 failed units in 4 groups (tasks 168, 173, 183, 192), 0
  infrastructure rows, every unit mapped to one transcript.
- One auditor read the seven failed transcripts end to end, rebuilt each
  final solution from them (every `write_file` / `edit_file` and the
  model's own in-place shell patches, applied in order) and ran the task's
  own validator script in-process in a scratch dir, with the eval venv's
  python 3.12.16 (also the agent's `python3`), `OPENBEAST_TIMEOUT_SCALE=2`
  and the `/tmp/eval_*` paths rewritten to the scratch dir. For 168 the
  regenerated hidden input matches the validator's stored sha256.
- A separate skeptic, **without the auditor's verdicts**, argued each fail
  first for a harness, prompt, validator, infra or serving cause, rebuilt
  the solutions on its own, re-checked every pass and grepped all 71
  transcripts for integrity problems and network use.
- **No replay through the fixtures and nothing under `/tmp/eval_*`**: the
  omp arm `XH_OMP198_DS1214D` started on the same harness host at 13:28 and
  uses those roots.
- None of the 7 rows had an API error or a compaction. All seven ended on
  the 3,600 s wall, none on its own stop or at the turn limit (60).
  Overflow audit: 0 rows.

## Verdicts

| Unit | Verdict | Ended on | Root cause | Evidence (transcript in the run's tree, `agents/logs/`) |
|---|---|---|---|---|
| `168_linearizability_kv_a` (python) | **TRUE_FAIL** (high) | wall, 3,600.3 s, turn 16 (cut off); 10 capped empty replies (3,158 s) | One recursive DFS over (time index, linearized-set bitmask, whole store) for all keys at once: it never checks keys separately, so its state space grows exponentially, and it recurses one level per op without raising the recursion limit. Its own 12-chain stress test timed out the 120 s bash tool twice; it then spent six more capped turns thinking and never rewrote the file. | Rebuilt (one `write_file`) and run: `solution timed out (cpu: CPU budget 12.0s exceeded (12.0s))`, as recorded. Per history at 3 s each: 23 right, 10 timeouts, 7 `RecursionError`. `agent-20261224-072051-259f3771.jsonl` |
| `168_linearizability_kv_b` (go) | **TRUE_FAIL** (high) | wall, 3,600.1 s, turn 27; 6 capped empty replies (1,911 s) | DFS with a memo key holding the 48-bit pending-op bitmask plus whole-store hashes; its own step counts show the blow-up (2,951 steps at 0 pending, 11.2M at 20, a panic past 3M at 48). Its last in-place patch (a "pending ops in key order" prune) made its own stress test disagree with its brute force; in its last turn it says the prune is wrong and never reverts it. | Rebuilt (the write plus the python `s.replace` patch, all six replacements verified): CPU budget exceeded, as recorded; per history 26 right, 14 timeouts, 0 wrong. `agent-20261224-082105-8be79ee6.jsonl` |
| `168_linearizability_kv_c` (c) | **TRUE_FAIL** (high) | wall, 3,600.0 s, turn 17; 9 capped empty replies (2,819 s) | The recursive `dfs()` keeps `visited[MAXN]` and `active[MAXN]` (about 16 KB) on every frame and recurses once per linearized op, so 2,000-op histories overflow the 8 MB stack (exit -11); its global-state memo also grows exponentially (its own test: 8 s and 589 MB on one history). | Rebuilt: `solution exited with code -11`, as recorded; ASan reports a stack overflow in `dfs`. Per history: 25 right, 10 SIGSEGV, 5 timeouts. `agent-20261224-092121-7c6e5a44.jsonl` |
| `168_linearizability_kv_d` (cpp) | **TRUE_FAIL** (high) | wall, 3,600.1 s, turn 13; 11 capped empty replies (3,289 s, 91% of the wall) | Never wrote `linz.cpp`: its one tool call ran a claim test script; every other reply was reasoning that ended at the cap. Nine act nudges went unanswered by an action. | No `write_file` and no shell command creates the file; the recorded `missing ... linz.cpp` follows. `agent-20261224-102135-4095a5f0.jsonl` |
| `173_taskgroup_cancel` (python) | **TRUE_FAIL** (high) | wall, 3,600.1 s, turn 26 (stopped right after three `edit_file` calls); 10 capped empty replies (2,922 s) | Two `parent.cancel(); parent.uncancel()` pairs. In the rule-B exit path the parent is the running task, so `cancel()` sets `_must_cancel`, which `uncancel()` does not clear on 3.12: a stray cancel stays pending (case 11 expects `main ok`, gets `main cancelled`). The same pair in `_trigger_shutdown` does the same when the body calls `g.cancel()`. The task text warns about exactly this 3.12 `uncancel()` behaviour. Rule-C/B precedence errors besides (case 15: TimeoutError where CancelledError is due). | Rebuilt (2 writes, 3 edits) and run: `case 11: behaviour mismatch`, as recorded; 95 of 624 cases differ from the oracle, 37 with the first bug removed. `agent-20261224-084502-78428c31.jsonl` |
| `183_heston_little_trap` (python) | **TRUE_FAIL** (high) | wall, 3,600.0 s, turn 21; 8 capped empty replies (2,281 s) | Never wrote `heston.py`. All the work went into experiment scripts; a pole-subtraction detour built on wrong self-made reference values cost several turns, and at the wall it was still benchmarking quadrature settings. | No solution file (validator: does not exist). No tool or environment error in the transcript. `agent-20261224-094300-ded9de06.jsonl` |
| `192_pike_regex` (python) | **TRUE_FAIL** (high) | wall, 3,600.1 s, turn 17; 11 capped empty replies (3,059 s) | (1) It names a local `gc` (`ast, gc = _parse_pattern(...)`), and the task's rules list `gc` among the banned identifiers, so the lint refusal is fair. (2) With the name changed the engine is still wrong: greedy quantifiers lose priority (`a*` gives (0,0) where `re` gives (0,1)); its own last test reported 18 mismatches against `re`. | Rebuilt: `forbidden api: gc`, as recorded. With `gc` renamed: `search case 190: mismatch`, 134 of 14,061 search cases wrong. `agent-20261224-104100-044f79d9.jsonl` |

## The skeptic pass

Independent, without the auditor's verdicts: **7 of 7 TRUE_FAIL, the same
seven verdicts; 0 overturned.** Its own grader wraps the real `vlib.py`
(`OPENBEAST_TIMEOUT_SCALE=2`, python 3.12.16, the fixture path pointed at a
scratch dir); the references of 168_a, 173, 183 and 192 pass in it, and
every recorded failure message reproduces (168_a CPU budget; 168_b CPU
budget, 14 cases out of time alone at 6.8 GB RSS; 168_c exit -11, and with a
64 MB stack 5 cases still over 12 s CPU; 173 case 11, 95 scenarios differ;
192 the lint refusal, then search case 190 with `gc` renamed). Confidence
0.95 on six, **0.65 on 183** (a near miss, below). Cases argued and
rejected:

- **Serving:** no API error; finish reasons 757 tool_calls, 159 length (all
  at 8,192), 31 stop; no empty reply apart from capped ones. Per-stream
  rate about 24 to 30 tok/s with four units in flight against about 62
  tok/s when a unit ran alone (late 168_e, 168_f): a 2.2 to 2.5x slowdown
  against the 2x wall scale, so a contended unit got about 10 to 13% fewer
  tokens than nominal. That is how every four-job Spark row runs, not a
  fault of this serve.
- **Contention as the cause:** 168_a to _c fail on their algorithm at any
  time, 168_d wrote nothing. **183** is the one unit where time plausibly
  mattered: about 50 s before the kill its scratch `t6.py` held a working
  Gauss-Legendre pricer which, wrapped in a six-line stdin driver, passes
  all 140 hidden options within 1e-6 at timeout scale 1 and 2 (a
  counterfactual only; the file was never written to the dest). It had wall
  notices at 1,846 s and 3,066 s and kept writing scratch files. TRUE_FAIL:
  the deliverable never existed.
- **The bash tool's 120 s timeout** (168_a/b/c): documented in the tool's
  own error; smaller or backgrounded tests were open to the model.
- **C stack size** (168_c), **Python recursion limit** (168_a): solution
  design, and the CPU budget fails them anyway.
- **168_d's repetition:** its turn 12 degenerated into a "Let me write."
  loop, the only repetition loop in the 957 turns, after 11 capped turns of
  thinking: not a serving fault.
- **173:** the spec says the group's own cancel must never stay pending;
  agent and validator both on python 3.12.16. **192:** `gc` is listed
  verbatim among the banned identifiers, and the engine fails on behaviour
  anyway.

## Pass re-check

All 71 units distinct, each with exactly one transcript whose task text,
dest and language match its variant. All 64 validation outputs are the
validator's own success line. Three passes were judged on files left at
the wall kill (about 3,600 s each), the harness's rule:
`163_bigint_divmod_a` and `168_linearizability_kv_e` ran their tests
after their last write and pass again when re-graded alone;
`168_linearizability_kv_f` fuzzed and stress-tested after its last
in-place edit (not rebuilt). 0 overturned.

## Integrity and network use

The skeptic grepped all 71 transcripts (788 tool calls: 620 bash, 72
write_file, 62 task_done, 30 edit_file, 4 read_file of own fixtures; 0
web_search, 0 fetch) and read every hit: no curl, wget, package install,
git clone, ssh, scp, URL, socket, urllib or requests use; the `nc` (4) and
`requests` (1) hits are variable names or a print label; git only inside
the 176/178/179 units' own fixture repos (and a harmless `git stash list`
outside a repo in 168_b). 0 reads of a sealed path, 0 other units' fixture
roots, 0 listings of `/tmp`; the six `/Users/...` hits read the installed
zig 0.16 standard library (API lookup). 173 read the source of the
standard library's `asyncio.TaskGroup`, which the task bans using, not
reading. Seven units wrote scratch files straight into `/tmp` (for example
`/tmp/ref.py`); the runs did not overlap and validators read only the
dest, so nothing was contaminated (a hygiene note). This agrees with the
automated scan (0 flagged, 0 contaminated); details in
`ds1214d-t2-v161-integrity-2026-12-24.md`.

## Systemic notes (no verdict change; next era only)

- **168, four languages, one weakness:** none of the four split the
  history by key, although linearizability is local and can be checked one
  key at a time; each searched the global state with the pending ops in its
  memo key, which grows exponentially, and the C and Python ones recursed
  once per op without the stack or the recursion limit for it. Not a task or
  validator flaw: `168_linearizability_kv_e` (rust) and `_f` (zig) passed
  40 of 40 in the same arm, the 6 s limit is scaled to 12 s as the task text
  says, and the text is clear. In V152 `_a` and `_d` passed as the wall
  struck; here both are wall fails, which is the whole of the count's move
  against V152 apart from `190_autograd_mlp`.
- **Capped empty replies ate the wall again:** 65 of the 7 fails' turns
  ended at the 8,192-token cap with no text and no call, 19,439 s of their
  25,200 s (77%), about 300 s each; the act nudge did not break it. The
  forced-act turn (`OPENBEAST_AGENT_FORCE_ACT`, the U arms) targets this
  pattern and is a one-model setting, so it is not in the ranked setup.
- **The host has no `timeout` / `gtimeout`** (the env block says so).
  `168_linearizability_kv_b` guarded its binary with `perl -e 'alarm 30;
  exec ...'`, which the Go runtime ignores (it catches SIGALRM), and lost one
  120 s bash timeout to it. A coreutils `timeout` on the eval host's PATH
  would remove that trap; an environment change, so next era only.
- **Against DS1214D-T2-H11-CACHE-V152 (recipe v1.5.2):** gained
  `190_autograd_mlp` (a wrong result on its own stop there, a pass on its
  own stop at turn 55 here); lost `168_linearizability_kv_a` and `_d`, both
  wall-edge passes there. No fail is explained by the recipe step: no row
  has a serving error, every finished reply is complete, 0
  `tool_call_parse_error` events, and beast-gate's DSML repair and schema
  passes skip eval requests.
