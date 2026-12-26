#!/usr/bin/env python3
"""Final verdicts of a failure audit, and what to do with each unit.

  python3 evals/audit/verdicts.py AUDIT.json [--out final.json] [--md table.md] \\
      [--groups groups.json] [--allow-missing]

AUDIT.json is either the failure-audit Workflow's return value
([{task, audit: {units, systemic_note}, challenge: {units}}]) or the merged
{"audits": {unit: ...}, "challenges": {unit: ...}} shape of the 2026-11-16
GLM audit. The skeptic's final_verdict wins over the auditor's; where they
disagree the row says so.

Coverage: every unit prepare.py sent to the audit (groups.json, read from
--groups or from AUDIT.json's directory) gets a final row. A unit the audit
returned no row for (a crashed auditor, one that answered for fewer units
than it was given) is UNCLEAR, root cause "not audited (auditor returned no
row)", and is listed in a WARNING; the exit is 1 unless --allow-missing.
Without a groups.json (the 2026-11-16 GLM audit's shape) coverage is not
checked.

What each verdict means for the run (docs/MODEL_CAMPAIGN.md §3):
  TRUE_FAIL       stands. Never re-rolled.
  PROMPT,
  VALIDATOR_BUG   fix the task / validator first (prove it again with
                  tests/prove_task.py; the fix moves the task hash), then
                  rerun the unit.
  HARNESS         fix the harness (an era move for runner/tools), then rerun.
  INFRA, UNCLEAR  rerun as is (indeterminate).
`campaign.py rerun-lost --units ... --verdicts final.json` refuses TRUE_FAIL.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

ACTION = {
    "TRUE_FAIL": "stands (never re-rolled)",
    "PROMPT": "fix the task text, re-prove, rerun",
    "VALIDATOR_BUG": "fix the validator, re-prove, rerun",
    "HARNESS": "fix the harness, rerun",
    "INFRA": "rerun",
    "UNCLEAR": "rerun (indeterminate)",
}


def load(path: str):
    with open(path) as f:
        return json.load(f)


NOT_AUDITED = "not audited (auditor returned no row)"


def final_verdicts(data, expected: dict | None = None) -> dict:
    """{unit: {verdict, auditor, skeptic, agree, confidence, root_cause,
    proposed_fix, task, systemic_note}}. `expected` ({task: [units]}, the
    audit's groups.json): every unit in it that the audit has no row for
    becomes UNCLEAR with root_cause NOT_AUDITED."""
    out = _final_verdicts(data)
    for task, units in (expected or {}).items():
        for u in units:
            if u not in out:
                out[u] = {**_row(u, {}, {}, task, ""), "root_cause": NOT_AUDITED}
    return out


def _final_verdicts(data) -> dict:
    out: dict = {}
    if isinstance(data, dict) and isinstance(data.get("result"), list):
        data = data["result"]        # a saved Workflow run record
    if isinstance(data, dict) and ("audits" in data or "challenges" in data):
        aud = data.get("audits") or {}
        ch = data.get("challenges") or {}
        for u in sorted(set(aud) | set(ch)):
            a, c = aud.get(u) or {}, ch.get(u) or {}
            out[u] = _row(u, a, c, None, "")
        return out
    if isinstance(data, dict) and all(isinstance(v, dict) and "verdict" in v for v in data.values()):
        return data          # already final
    for g in data or []:
        if not g:
            continue
        aud = {x["unit"]: x for x in ((g.get("audit") or {}).get("units") or [])}
        ch = {x["unit"]: x for x in ((g.get("challenge") or {}).get("units") or [])}
        note = (g.get("audit") or {}).get("systemic_note", "")
        for u in sorted(set(aud) | set(ch)):
            out[u] = _row(u, aud.get(u) or {}, ch.get(u) or {}, g.get("task"), note)
    return out


def _row(u, a, c, task, note) -> dict:
    final = c.get("final_verdict") or a.get("verdict") or "UNCLEAR"
    return {"unit": u, "task": task, "verdict": final,
            "auditor": a.get("verdict"), "skeptic": c.get("final_verdict"),
            "agree": c.get("agree"), "confidence": a.get("confidence"),
            "root_cause": a.get("root_cause", ""), "proposed_fix": a.get("proposed_fix", ""),
            "skeptic_reasoning": c.get("reasoning", ""), "systemic_note": note,
            "action": ACTION.get(final, "rerun")}


def markdown(final: dict) -> str:
    counts = collections.Counter(v["verdict"] for v in final.values())
    lines = ["| Unit | Final | Auditor | Skeptic agrees | Action | Root cause |",
             "|---|---|---|---|---|---|"]
    for u, v in sorted(final.items()):
        rc = " ".join((v.get("root_cause") or "").split())[:160].replace("|", "\\|")
        lines.append(f"| `{u}` | **{v['verdict']}** | {v.get('auditor') or '-'} | "
                     f"{'yes' if v.get('agree') else ('no' if v.get('agree') is False else '-')} | "
                     f"{v['action']} | {rc} |")
    head = ", ".join(f"{k} {n}" for k, n in counts.most_common())
    rerun = sorted(u for u, v in final.items() if v["verdict"] != "TRUE_FAIL")
    return (f"{len(final)} units: {head}.\n\n" + "\n".join(lines) + "\n\n"
            f"Rerun candidates (after their fixes): {', '.join(rerun) or 'none'}\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("audit")
    ap.add_argument("--out", help="write the final verdicts JSON here")
    ap.add_argument("--md", help="write the Markdown table here (default: stdout)")
    ap.add_argument("--groups", help="the audit's groups.json (prepare.py; default: the one next "
                                     "to AUDIT.json, when there is one)")
    ap.add_argument("--allow-missing", action="store_true",
                    help="exit 0 even when units of groups.json were never audited")
    a = ap.parse_args(argv)
    gpath = a.groups or os.path.join(os.path.dirname(os.path.abspath(a.audit)), "groups.json")
    expected = None
    if a.groups or os.path.isfile(gpath):
        expected = load(gpath)
    final = final_verdicts(load(a.audit), expected)
    missing = sorted(u for u, v in final.items() if v.get("root_cause") == NOT_AUDITED)
    if missing:
        print(f"WARNING: {len(missing)} unit(s) of {gpath} were never audited (UNCLEAR): "
              f"{', '.join(missing)}", file=sys.stderr)
    if a.out:
        with open(a.out, "w") as f:
            json.dump(final, f, indent=1)
    md = markdown(final)
    if a.md:
        with open(a.md, "w") as f:
            f.write(md)
    else:
        print(md)
    return 1 if missing and not a.allow_missing else 0


if __name__ == "__main__":
    sys.exit(main())
