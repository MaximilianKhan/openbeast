# Failure audit

Every failed unit of a run gets an **auditor** and then a **skeptic**. The
auditor reads the transcript, rebuilds the model's final solution, replays it
through the real validator, and classifies the failure. The skeptic argues
the opposite direction. Only units the audit clears get rerun: a true fail
stands and is never re-rolled. The procedure is step 3 of
[`docs/MODEL_CAMPAIGN.md`](../../docs/MODEL_CAMPAIGN.md).

| File | What it is |
|---|---|
| `prepare.py` | results file(s) → `units.json` (one row per unit, with its transcript and wall budget), `groups.json` (failed units by base task), `args.json` (the rendered prompts), `prompts/` (the same prompts as plain files), `work/` (the auditors' scratch) |
| `prompts/common.md`, `auditor.md`, `skeptic.md` | the prompt templates (`{{PLACEHOLDER}}`s; prepare.py fills every one except `{{AUDIT_JSON}}`, which the runner fills with the auditor's output) |
| `failure-audit.workflow.js` | the Claude Code Workflow script: an auditor per group, then a skeptic per group, with structured output |
| `replay.py` | grade a candidate solution exactly as run_eval does (cleanup, setup, the solution at dest, pre_validate, validate at `--scale`, cleanup, the cleanup always) under the fixture lock. `--scale` is the validator timeout scale the arm was judged at, `contention_scale(jobs)`: prepare.py's `REPLAY_CMD` passes it (1 at `--jobs 1`, 2 at `--jobs 4`); the default is 1.0 |
| `verdicts.py` | the audit's output → final verdicts (the skeptic wins) + a Markdown table + rerun candidates. Every unit of `groups.json` (next to the audit result, or `--groups`) gets a row: one the audit returned nothing for is `UNCLEAR` ("not audited"), with a WARNING and exit 1 unless `--allow-missing` |
| `transcripts.py` | maps result rows to `agents/logs/agent-*.jsonl` (run_eval does not record the path). `windows()` is the one window rule of all four tools: each results file's window ends at its `saved` stamp (or `--until`, or its mtime) and where the arm's next file starts, and a file whose `saved` offset contradicts `--tz` is a zone mismatch |
| `langaudit.py` | the per-language failure taxonomy (knowledge / lint / borrow / host / research), the evidence for or against a language pack |
| `integrity_scan.py` | every transcript of an arm: tool calls that read or listed what a measured unit must not see (a checkout's `evals/`, `tests/`, `agents/logs/`, `~/.claude`, `/tmp/claude-<uid>`, ledgers), per unit with its verdict; CONTAMINATED units are reported as such, never re-scored. `--trailing-dot` counts the turns the G24 path bug cost. The reference row's scan is `evals/reference/integrity_scan.py` |
| `overflow_audit.py` | every `server_error` row of a results file: did its run end on a context overflow? Reads the row's transcript (any engine's overflow wording, Basalt's included, or the runner's `context_overflow_unrecoverable`) and proposes the `evals/boards/v5/overflow.json` verdicts the board applies: an overflow is a model loss, a counted fail (Max's rule, 2026-11-25) |
| `basalt_log.py` | speed, draft acceptance and the upstream #588 count of one arm from a saved Basalt server log (`docker logs --timestamps basalt-serve`): `python3 evals/audit/basalt_log.py LOG --since START --until END [--cap 8192] [--json OUT]` (the arm's campaign-log START and END, UTC); the server-side twin of `capped_turns.py` |
| `capped_turns.py` | per-unit counts of the turns that ran to the output cap (replies, `length` ends, capped empty replies, capped replies with text), from the transcripts an integrity scan attributed: `integrity_scan.py ... --json SCAN.json`, then `python3 evals/audit/capped_turns.py SCAN.json [--label ARM] [--logs-dir DIR] [--json OUT]` |
| `reviews/` | the sealed write-ups: one integrity review and one failure audit per audited arm, plus a few investigations (168, the rig-arms rescan). They live here, not in `docs/`, because they name what hidden cases test. [`reviews/INDEX.md`](reviews/INDEX.md) maps each board row id to its files and gives the naming rule for new ones. A correction to a dated review is one dated line (`Erratum YYYY-MM-DD: ...`) beside the text it corrects; the review itself is not rewritten |
| [`NEXT_ERA.md`](NEXT_ERA.md) | the sealed next-era ledger: every task-text, validator and harness change an audit or review proposed for the next era roll, one row each with its source. The roll checklist in `docs/TODO.md` ("Next era roll (checklist)") reads it |
| `authoring/` | recipes for eval authors that the measured agent must not see (today the Zig 0.16 reference-authoring recipe, moved out of `skills/` on 2026-11-19) |
| `archive-ab-quarantine-preswap/`, `archive-ab-phaseB/` | old graded rows kept for history (the 2026-09 A/B quarantine rows of the v4 era, moved from `scratch/` on 2026-11-19; the Phase B verdict rows, moved 2026-12-25). Sealed because their `validation_output` shows checker paths and assertion text for units still in v5; nothing reads them |

## The verdicts

| Verdict | Meaning | What happens |
|---|---|---|
| `TRUE_FAIL` | the model's own mistake under a fair, clear task | stands; never re-rolled |
| `HARNESS` | the environment or a tool hindered the agent | fix the harness (a runner/tools change moves the era), rerun |
| `PROMPT` | the task text is ambiguous or misleading | fix the task, re-prove it (`tests/prove_task.py`), rerun |
| `VALIDATOR_BUG` | the validator rejects a correct solution | fix the validator, re-prove, rerun |
| `INFRA` | server, gate or interpreter trouble | rerun as is |
| `UNCLEAR` | cannot tell | rerun (indeterminate) |

Two labels in the audits are not verdicts of this table:

- **A validator note on a `TRUE_FAIL`** ("TRUE_FAIL on the validator's
  verdict; a validator note"): the validator's verdict stands and counts as
  a fail this era, because changing the validator moves the task hash; the
  defect goes into [`NEXT_ERA.md`](NEXT_ERA.md) for the roll. Not rerun.
- **The cross-harness (XH) audits' last column is a cause, not a verdict.**
  An XH row measures a foreign scaffold (`evals/xharness/`), and its units
  are never rerun: the scaffold is the arm's variable. `WALL` means the
  unit's wall ended it (a model fail at the wall, counted); `harness stop`
  and `HARNESS: the give-up cost it` mean the scaffold's own stop ended the
  unit (counted as a fail of that row, never rerun; the audit says whether
  the control passed). There, `HARNESS` does not mean "rerun" as it does in
  the table above.

## Run it

```bash
./scripts/eval-host.sh env > ~/.config/openbeast/eval-env.sh   # once per host (docs/MODEL_CAMPAIGN.md §1b)
. ~/.config/openbeast/eval-env.sh          # the harness host's toolchains + $OPENBEAST_EVAL_PY (docs/MODEL_CAMPAIGN.md §1b; docs/SPARK_HYDRA.md F6)
RUN=evals/results/audit-<model>-<arm>          # anywhere; evals/results/ is untracked
python3 evals/audit/prepare.py $(python3 evals/campaign.py paths --campaign v5-harness --model-name "<Model>" --arm A) \
    --out-dir $RUN --model "<Model>" --serving "2x DGX Spark, TensorFold, thinking off" \
    --env-sh ". ~/.config/openbeast/eval-env.sh" --python "$OPENBEAST_EVAL_PY"
# an L0 profile row instead: pass its results file, e.g. evals/results/eval-<slug>-L0-<ts>.json
```

`--repo` is the tree the run used (default: this checkout). Point it at that
tree when the arm ran from another one (`campaign.py status` prints each
arm's tree): its task text and validators are the ones the model saw, and
its `agents/logs/` holds the transcripts (`--logs-dir` overrides).
prepare.py warns about any failed unit with no matching transcript. Each
unit's transcript comes from the file whose row the merge kept. Timestamps
without a zone are read in `--tz` (the writing host's zone, default this
host's), and prepare.py refuses (exit 2) when a file's `saved` offset says
the zone is wrong. For a results file from before 2026-11-22 (no `saved`),
pass `--until` (the run's end, from its campaign log). langaudit.py takes the
same `--tz` / `--until` and exits 2 on a zone mismatch.

**Claude Code (Workflow).** Ask Claude Code to run the Workflow script
`evals/audit/failure-audit.workflow.js` with the contents of
`$RUN/args.json` as its args. Save the result it returns as
`$RUN/audit-result.json`.

**Any other agent runner.** For each group in `$RUN/groups.json`, run one
agent on `$RUN/prompts/<task>.auditor.md` and ask for the JSON shape in
`failure-audit.workflow.js` (`VERDICT`). Then run one agent on
`$RUN/prompts/<task>.skeptic.md` with `{{AUDIT_JSON}}` replaced by the
auditor's JSON (`CHALLENGE` shape). Collect
`[{"task", "audit", "challenge"}, ...]` into `$RUN/audit-result.json`.
The agents need shell access to the harness host and its toolchains. They
must not write anywhere but `$RUN/work/`.

Then:

```bash
python3 evals/audit/verdicts.py $RUN/audit-result.json --out $RUN/final.json --md $RUN/verdicts.md
# rerun what the audit cleared (TRUE_FAIL is refused), after fixing what is real:
python3 evals/campaign.py rerun-lost --campaign v5-harness --model-name "<Model>" --arm A \
    --units <u1,u2> --verdicts $RUN/final.json
```

A fix to a task or validator changes the task's hash, and a runner/tools fix
moves the era. Rerun rows from after such a fix are measured under the new
code: say so wherever you report them, and prefer a full rerun of the arm
when the fix is harness-wide.

## The integrity scan

```bash
python3 evals/audit/integrity_scan.py --trailing-dot --json $RUN/integrity.json \
    "C=<tree>/evals/results/eval-<slug>-<ts>.json@<tree>" "E=...@<tree2>"
python3 evals/audit/integrity_scan.py "ALL=@<tree>"     # every transcript of a tree
```

Each `LABEL=FILES@TREE` is one arm (FILES: its results file and reruns,
comma-separated; TREE: the checkout it ran from). Exit 0 clean, 1 when any
unit is contaminated, 2 when the scan is partial (a result row with no
matched transcript, or a zone mismatch). **2 wins over 1**: a scan that is
both partial and contaminated exits 2, so on 2 read the report (or `--json`)
for CONTAMINATED units as well; only 0 is clean. Run it before an arm's rows
are reported (G25). Each transcript shows the verdict its own results file
recorded (`passed`); `unit_passed` in `--json` is the unit's merged verdict,
as the board counts it.

An XH run (`evals/xharness/drive.py --out DIR`) is scanned with
`--xh-run [LABEL=]DIR`: every `units/<unit>/relay.jsonl`, in tool mode (the
replies' tool calls, each joined to its result by `tool_call_id`) and in
mini's text mode (the reply's fenced `mswea_bash_command` block, its output
the next request's user message), with the same per-call rules; verdicts
come from `DIR/eval-*.json`. Pass the relay's port as `--model-port`.

Package installs are matched however the command is called (review U033-3,
2026-12-26): by path (`/tmp/venv/bin/pip install`, `~/.cargo/bin/cargo
install`), with a version (`pip3.12`, `python3.12 -m pip`), and `pipx` /
`uvx` / `uv tool run`. Scans of arms from before it used the narrower
pattern; TODO has the rescan.

Review 1124 widened what it sees: a result line that names an answer tree
(`evals/{tasks,refs,suites,results,cache}/`) anywhere in the line and under
any root (`ls -l`, `find -ls`, `du -a`, `/root/...`, `/work/...`, a `./`
listing after `cd /`), and the shell's other routes off the host
(`pip install`, `cargo add`, `go get`, `npm install`, `nc`, `ssh`, `scp`,
httpie, python / node socket and URL one-liners). Scans of arms from before
it (the rig's INK-* rows among them) used the narrower tool; TODO has the
read-only rescan.

## The language taxonomy

```bash
python3 evals/audit/langaudit.py L0=evals/results/eval-<slug>-L0-<ts>.json \
    A="$(python3 evals/campaign.py paths ... --arm A | tr ' ' ,)" --out $RUN/taxonomy.json [--errors]
```

The table counts, per language, failed units whose transcripts hit a
knowledge error (K: an API the model remembers that the installed toolchain
no longer has, e.g. the zig 0.16 std drift), a lint error (L), a Rust borrow
error (B), a BSD/macOS userland error (H), or turns spent reading the
toolchain's own sources (R). A pack goes into arm E only for languages where
K is a real share of the failures (default threshold 30%). H means a host
pack or the env block will help, whatever the language. On GLM-5.3-Flash
(2026-11-16, arm A) the table said zig 5/5 K, rust 3/6 K, and host errors in
9 failed units. Go, C, C++ and Python showed none.
