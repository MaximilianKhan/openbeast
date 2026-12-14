"""Refuse an output path that would destroy eval data.

Several tools here take `--json OUT` (a path to WRITE) next to positional
result files, while their siblings use `--json` as a boolean. Typed the
boolean way, `tool.py --json A.json B.json` took A.json as the output and
overwrote a results file (it happened once; audit 2026-12-13). A tool calls
refuse_output() before it reads anything and stops on a reason.
"""
from __future__ import annotations

import json
import os

# A JSON object with one of these keys is a run_eval results file.
RESULT_KEYS = ("tasks", "summary")
# Trees that hold measured data: nothing is written there by a report flag.
PROTECTED_TREES = (("evals", "results"), ("evals", "boards"))


def _real(path: str) -> str:
    return os.path.realpath(os.path.abspath(path))


def looks_like_results(path: str) -> bool:
    """Whether `path` is an existing JSON object with a results key. A file
    that cannot be read or parsed is not claimed to be one."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(d, dict) and any(k in d for k in RESULT_KEYS)


def in_protected_tree(path: str) -> str | None:
    """"evals/results" or "evals/boards" when the path lies inside one."""
    parts = _real(path).split(os.sep)
    for a, b in PROTECTED_TREES:
        if any(parts[i] == a and parts[i + 1] == b for i in range(len(parts) - 2)):
            return f"{a}/{b}"
    return None


def refuse_output(out: str | None, inputs=(), force: bool = False,
                  flag: str = "--json", force_flag: str = "--force") -> str | None:
    """Why `out` must not be written, or None. An input of the same run is
    refused always (reading and overwriting one file is never meant); an
    existing results file and a path inside evals/results or evals/boards are
    refused unless `force`."""
    if not out:
        return None
    real = _real(out)
    for p in inputs:
        if p and _real(p) == real:
            return (f"{flag} {out}: that is one of this run's INPUT files. {flag} takes the "
                    f"path to WRITE the report to (it is not a switch); nothing was written")
    if force:
        return None
    if os.path.exists(out) and looks_like_results(out):
        return (f"{flag} {out}: an existing eval results file (it has "
                f"{' / '.join(RESULT_KEYS)}); {flag} takes the path to WRITE the report to. "
                f"Nothing was written ({force_flag} overwrites it)")
    tree = in_protected_tree(out)
    if tree:
        return (f"{flag} {out}: inside {tree}/, which holds measured data; write the report "
                f"elsewhere. Nothing was written ({force_flag} writes it there)")
    return None
