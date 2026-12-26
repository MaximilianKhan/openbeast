# docs/reports: dated reports

Every file here whose name ends in a date (`<NAME>-YYYY-MM-DD.md`) is a
dated report: a campaign, an arm, a decision log, an audit, written on that
day. The map of the reports, one line each, is in
[`docs/README.md`](../README.md). The current board is
[`docs/RESULTS.md`](../RESULTS.md), never a report.

## The convention

1. **Hand-written figures stay as written.** A SCORE, a rank, a "the
   default is" or a "next step" in a report's prose is what was true on the
   report's date. A later change to the board's scoring (the LANG fix of
   2026-12-21, [DECISIONS-2026-12-21 §1](DECISIONS-2026-12-21.md#1-lang-counts-every-multi-language-task-and-the-order-moves))
   or to a default does not rewrite it. Fixing a plain error (a figure in
   the wrong column, a TODO that was done) is allowed, and says so where
   it matters.
2. **A dated banner marks what has changed since.** When a report's figures
   or present-tense claims stop matching the board or the defaults, a short
   note under the title, starting with its own date in bold, says what
   changed and where the current value lives. The prose below it is left as
   it was.
3. **The generated `v5-report` block is live.** The tables between
   `<!-- v5-report:start -->` and `<!-- v5-report:end -->` come from
   [`evals/v5_report.py`](../../evals/v5_report.py), which scores the
   committed board files exactly as [`evals/v5_board.py`](../../evals/v5_board.py)
   does. They are regenerated when the scoring changes, so they can carry
   newer SCOREs than the prose around them; the report's banner says so.
   `tests/test_v5_report.py` runs
   `python3 evals/v5_report.py --check <report>` over every report that has
   a block: it reruns the report's own documented `--write` command and
   fails when the committed block differs.
4. **A frozen copy goes to a scratch path.** To see a report's tables as
   the board scores them, without touching the report, point `--write` at a
   copy, or drop `--write` and read stdout:

   ```bash
   cp docs/reports/V5_HY4_FLASH-2026-11-22.md "${TMPDIR:-/tmp}/hy4.md"
   python3 evals/v5_report.py --model "Hy4-flash (NVFP4)" \
       --context DS-T2,GLM-C,OPUS-REF --pair DS-T2:H_T2 --pair H_C:H_T2 \
       --write "${TMPDIR:-/tmp}/hy4.md"
   ```

   The figures a report had on its date are in git history
   (`git log -p -- docs/reports/<report>.md`).

## Regenerating every block

From the repository root, offline:

```bash
python3 evals/v5_report.py --check $(grep -lx '<!-- v5-report:start -->' docs/reports/*.md)
```

A stale block prints the exact command that rewrites it. Run that command,
then the check again, and commit the block with the change that moved it.
A new report with a block must document its own
`python3 evals/v5_report.py ... --write docs/reports/<report>.md` command in
the report (the check reads the last one), or the test fails.
