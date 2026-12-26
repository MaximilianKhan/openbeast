#!/usr/bin/env python3
"""Write a family's validator template into every variant of its task JSON.

A family whose variants run one validator with only the language changed
keeps that validator once, as evals/refs/<unit>/validator.py.in, with
@LANG@ where the variant's language goes (163_bigint_divmod and
167_q15_biquad today). Edit the template, then run this; --check writes
nothing and exits 1 when the task JSON is stale
(tests/test_eval_v5_families_a.py runs it for every template it finds).

The task JSON keeps the indent it already has (163 uses 2 spaces, 167 one),
so a sync only ever changes the validator scripts, never the layout.

  python3 evals/sync_validator.py <unit> [<unit> ...] [--check]
  python3 evals/sync_validator.py --all [--check]
"""
import json
import os
import sys

EVALS = os.path.dirname(os.path.abspath(__file__))
REFS = os.path.join(EVALS, "refs")
TASKS = os.path.join(EVALS, "tasks")
TEMPLATE = "validator.py.in"


def template_units() -> list[str]:
    """Every unit that keeps a validator template."""
    return sorted(d for d in os.listdir(REFS)
                  if os.path.isfile(os.path.join(REFS, d, TEMPLATE)))


def detect_indent(text: str) -> int:
    """The indent of the first indented line (json.dumps writes one level
    per nesting step, so the first member line carries exactly one)."""
    for line in text.splitlines()[1:]:
        stripped = line.lstrip(" ")
        if stripped and len(stripped) < len(line):
            return len(line) - len(stripped)
    return 2


def build(unit: str) -> tuple[str, str, str]:
    """(task JSON path, its current text, the text it should have)."""
    with open(os.path.join(REFS, unit, TEMPLATE)) as f:
        tmpl = f.read()
    out = os.path.join(TASKS, unit + ".json")
    with open(out) as f:
        current = f.read()
    task = json.loads(current)
    for v in task["variants"]:
        v["validation"]["script"] = tmpl.replace("@LANG@", v["language"])
    want = json.dumps(task, indent=detect_indent(current), ensure_ascii=False) + "\n"
    return out, current, want


def main(argv: list[str]) -> int:
    check = "--check" in argv
    units = [a for a in argv if not a.startswith("--")]
    if "--all" in argv:
        units = template_units()
    if not units:
        print(__doc__.strip())
        return 2
    rc = 0
    for unit in units:
        if not os.path.isfile(os.path.join(REFS, unit, TEMPLATE)):
            print(f"{unit}: no evals/refs/{unit}/{TEMPLATE}")
            rc = 2
            continue
        out, current, want = build(unit)
        same = current == want
        if check:
            print(f"{unit}: " + ("up to date" if same else "STALE: rerun evals/sync_validator.py " + unit))
            rc = rc or (0 if same else 1)
            continue
        if not same:
            with open(out, "w") as f:
                f.write(want)
        print(f"{unit}: " + ("unchanged " if same else "wrote ") + out)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
