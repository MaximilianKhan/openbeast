"""Helpers for a FUTURE harness era. Nothing in the current era imports them.

agents/runner.py is an era file (evals/cache.py CONTEXT_FILES): importing any
of these from it moves the harness fingerprint, which is a decision for Max,
not a side effect. Until then they are measured offline only, by
evals/audit/next_era_replay.py over transcripts that already exist.

Each module is a pure function or a small state machine fed one event at a
time, so the next-era runner can call it at the point named in its docstring
behind an OPENBEAST_AGENT_* switch:

  stall.py      result-keyed loop detector (repeated results, repeated
                failures, renamed-file churn, A-B ping-pong)
  textcall.py   tool calls that arrived as text, or were cut at the cap (also
                the ones a server withholds: Mia v1.4.1 patch 0086, Strata)
  draft.py      the code draft inside a capped no-call reply's reasoning
  overwrite.py  a warning before a destination file that last passed its own
                check is overwritten
  turn_hint.py  the "several tool calls in one reply cost one turn" hint

The report is docs/reports/NEXT_ERA_HELPERS-2026-12-17.md.
"""
