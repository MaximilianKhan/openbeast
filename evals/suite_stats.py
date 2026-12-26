#!/usr/bin/env python3
"""
Suite statistics generator — the single source of truth for eval-suite counts.

Docs used to hand-write counts (313 / 323 / 223 effective units all appeared
at various times); this computes them from evals/tasks/*.json so they can't
drift. Cite THESE numbers, or better, paste the --markdown output.

Since v5 there are two sets of numbers: the task LIBRARY (every file in
evals/tasks/, v4's dropped units included, so v4 stays runnable for
history) and the SUITE (the manifest evals/suites/<SUITE_VERSION>.json:
v5 = 71 scored units over 34 base tasks, no probe units). Docs may
cite either; --check accepts both.

Usage:
  python3 evals/suite_stats.py               # human-readable summary
  python3 evals/suite_stats.py --markdown    # docs-ready markdown block
  python3 evals/suite_stats.py --json        # machine-readable
  python3 evals/suite_stats.py --check       # verify README/evals/AGENTS docs cite
                                             # the current headline numbers
                                             # (exit 1 on drift) — used by tests
"""

import argparse
import glob
import json
import os
import re
import sys
from collections import Counter

EVALS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(EVALS_DIR)
TASKS_GLOB = os.path.join(EVALS_DIR, "tasks", "*.json")

sys.path.insert(0, EVALS_DIR)
import suite_manifest  # noqa: E402  (stdlib only: norm_lang, unit_task)

# Docs that must cite the current headline numbers (checked by --check).
# Not docs/RESULTS.md: it keeps historical counts (137 / 159 / 33 base tasks)
# on purpose.
CHECKED_DOCS = ["README.md", os.path.join("evals", "README.md"), "AGENTS.md"]


def collect() -> dict:
    """Compute all suite statistics from the task specs on disk."""
    base_tasks = 0
    effective_units = 0
    varianted_tasks = 0
    diff_base = Counter()
    diff_units = Counter()
    lang_units = Counter()
    categories = Counter()

    for path in sorted(glob.glob(TASKS_GLOB)):
        with open(path) as f:
            spec = json.load(f)
        base_tasks += 1
        diff = spec.get("difficulty", "medium")
        diff_base[diff] += 1
        categories[spec.get("category", "(uncategorized)")] += 1

        variants = spec.get("variants")
        if variants:
            varianted_tasks += 1
            effective_units += len(variants)
            diff_units[diff] += len(variants)
            for v in variants:
                lang_units[v.get("language", "python")] += 1
        else:
            effective_units += 1
            diff_units[diff] += 1
            # A variant-less task still declares its language: 179 is shell.
            lang_units[suite_manifest.norm_lang(spec.get("language"))] += 1

    suite_version = "unknown"
    ver_path = os.path.join(EVALS_DIR, "SUITE_VERSION")
    if os.path.exists(ver_path):
        with open(ver_path) as f:
            suite_version = f.read().strip() or "unknown"

    manifest = None
    man_path = os.path.join(EVALS_DIR, "suites", f"{suite_version}.json")
    if os.path.exists(man_path):
        with open(man_path) as f:
            man = json.load(f)
        units = man.get("units") if isinstance(man.get("units"), list) else []
        if units and isinstance(units[0], dict):
            scored = [u for u in units if u.get("role", "scored") == "scored"]
            manifest = {
                "suite": man.get("suite"),
                "scored_units": len(scored),
                "probe_units": len(units) - len(scored),
                "base_tasks": len({suite_manifest.unit_task(u) for u in scored}),
                "language_units": dict(Counter(u.get("lang") for u in scored)),
                "categories": dict(Counter(u.get("category") for u in scored).most_common()),
                "arms": {a: sum(1 for u in units if a in u.get("arms", []))
                         for a in (man.get("arms") or {})},
                "ref_seq_h": (man.get("budget") or {}).get("ref_seq_h"),
            }

    return {
        "suite_version": suite_version,
        "base_tasks": base_tasks,
        "effective_units": effective_units,
        "varianted_tasks": varianted_tasks,
        "difficulty_base": dict(diff_base),
        "difficulty_units": dict(diff_units),
        "language_units": dict(lang_units),
        "categories": dict(categories.most_common()),
        "manifest": manifest,
    }


def render_text(s: dict) -> str:
    lines = [
        f"Suite {s['suite_version']}: {s['base_tasks']} base tasks / "
        f"{s['effective_units']} effective units "
        f"({s['varianted_tasks']} tasks with language variants)",
        "",
        "Difficulty (base tasks / effective units):",
    ]
    for d in ("easy", "medium", "hard"):
        lines.append(
            f"  {d:<7} {s['difficulty_base'].get(d, 0):>4} / "
            f"{s['difficulty_units'].get(d, 0):>4}"
        )
    lines.append("")
    lines.append("Language (effective units):")
    for lang, n in sorted(s["language_units"].items(), key=lambda kv: -kv[1]):
        lines.append(f"  {lang:<7} {n:>4}")
    lines.append("")
    lines.append(f"Categories ({len(s['categories'])}):")
    for cat, n in s["categories"].items():
        lines.append(f"  {n:>4}  {cat}")
    m = s.get("manifest")
    if m:
        lines += ["", f"Suite manifest {m['suite']}: {m['scored_units']} scored units over "
                      f"{m['base_tasks']} base tasks + {m['probe_units']} probe units "
                      f"({m['ref_seq_h']} reference-sequential hours, all arms)",
                  "  arms: " + ", ".join(f"{a} {n}" for a, n in m["arms"].items())]
    return "\n".join(lines)


def render_markdown(s: dict) -> str:
    langs = sorted(s["language_units"].items(), key=lambda kv: -kv[1])
    lines = [
        "<!-- generated by evals/suite_stats.py — do not hand-edit counts -->",
        f"**Suite {s['suite_version']}**: {s['base_tasks']} base tasks / "
        f"{s['effective_units']} effective units, {s['varianted_tasks']} tasks "
        f"with multi-language variants across {len(langs)} languages.",
        "",
        "| Difficulty | Base tasks | Effective units |",
        "|---|---:|---:|",
    ]
    for d in ("easy", "medium", "hard"):
        lines.append(
            f"| {d} | {s['difficulty_base'].get(d, 0)} | "
            f"{s['difficulty_units'].get(d, 0)} |"
        )
    lines += [
        "",
        "| Language | Effective units |",
        "|---|---:|",
    ]
    for lang, n in langs:
        lines.append(f"| {lang} | {n} |")
    m = s.get("manifest")
    if m:
        lines += ["", f"**Suite manifest {m['suite']}** (`evals/suites/{m['suite']}.json`): "
                      f"{m['scored_units']} scored units over {m['base_tasks']} base tasks, "
                      f"plus {m['probe_units']} unscored probe units.", "",
                  "| Language | Scored units |", "|---|---:|"]
        for lang, n in sorted(m["language_units"].items(), key=lambda kv: -kv[1]):
            lines.append(f"| {lang} | {n} |")
    return "\n".join(lines)


def check_docs(s: dict) -> int:
    """Verify the headline numbers appear in the checked docs. Fails (1) if a
    doc cites a stale count in one of these phrasings: "<N> base tasks"
    (library or manifest bases), "<N> effective units" (library units or
    manifest units), "<N> scored units" (the manifest's scored units) and
    "<N>-task / <M>-unit" (the library's base tasks / effective units)."""
    base, units = s["base_tasks"], s["effective_units"]
    m = s.get("manifest") or {}
    ok_base = {base} | ({m["base_tasks"]} if m else set())
    ok_units = {units} | ({m["scored_units"], m["scored_units"] + m["probe_units"]} if m else set())
    ok = True
    for rel in CHECKED_DOCS:
        path = os.path.join(REPO_ROOT, rel)
        if not os.path.exists(path):
            print(f"  SKIP {rel} (missing)")
            continue
        with open(path) as f:
            text = f.read()
        # Any "<N> base tasks" claim must cite the current count.
        stale = set()
        for hit in re.finditer(r"(\d+)\s+base\s+tasks", text):
            if int(hit.group(1)) not in ok_base:
                stale.add(f"{hit.group(1)} base tasks (now {sorted(ok_base)})")
        for hit in re.finditer(r"(\d+)\s+effective\s+units", text):
            if int(hit.group(1)) not in ok_units:
                stale.add(f"{hit.group(1)} effective units (now {sorted(ok_units)})")
        if m:
            for hit in re.finditer(r"(\d+)\s+scored\s+units", text):
                if int(hit.group(1)) != m["scored_units"]:
                    stale.add(f"{hit.group(1)} scored units (now {m['scored_units']})")
        for hit in re.finditer(r"(\d+)-task\s*/\s*(\d+)-unit", text):
            if (int(hit.group(1)), int(hit.group(2))) != (base, units):
                stale.add(f"{hit.group(1)}-task / {hit.group(2)}-unit library "
                          f"(now {base}-task / {units}-unit)")
        if stale:
            ok = False
            print(f"  DRIFT in {rel}:")
            for msg in sorted(stale):
                print(f"    - cites {msg}")
        else:
            print(f"  OK   {rel}")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    s = collect()
    if args.check:
        print(f"suite {s['suite_version']}: {s['base_tasks']} base / "
              f"{s['effective_units']} units — checking docs:")
        return check_docs(s)
    if args.json:
        print(json.dumps(s, indent=2))
    elif args.markdown:
        print(render_markdown(s))
    else:
        print(render_text(s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
