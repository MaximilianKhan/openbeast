"""Foreign-harness reference rows: run a v5 unit under an OUTSIDE agent
harness (mini-swe-agent, OpenCode, omp) at the budgets of one of our arms,
behind a loopback relay that enforces those budgets and logs every turn.

Nothing here is era code: it imports evals/run_eval.py, evals/suite_manifest.py
and agents/tools.py read-only and changes none of them. Rows it writes are
reference rows, listed beside the board and never ranked (evals/xharness/README.md).
"""
