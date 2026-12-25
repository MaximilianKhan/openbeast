#!/usr/bin/env python3
"""Turn one model's finished solve-rate repeats into its board.json "solve_rate"
entry (docs/reports/SOLVE_RATE_PLAN-2026-12-21.md, sections 2 and 3).

  python3 evals/solve_rate/board_import.py --tag inksc117 --platform rtx5090 \\
      --recipe "Basalt v0.5.7 unpatched, ..." --report docs/reports/SOLVE_RATE_5090-2026-12-25.md \\
      [--run INK-T2-SC117-H11] [--exclusions evals/solve_rate/exclusions-sr-5090.json] \\
      [--copy] [--write] FILE.json [FILE.json ...]

FILE is a run_eval results file of one repeat (a main run, or a rerun of its
lost units). The files are grouped by the seed their header records
(harness.agent_switches.seed); each seed's files are merged with the board's
own merge (v5_board.merge_runs: overflow relabel, voided rows dropped, a later
row replaces only an infrastructure row). A repeat may span several files: the
Qwen4 default's repeats are its flaky-set baseline (32 units) plus the one unit
the campaign added, under the same seed.

Each repeated unit gets one letter per seed: P pass, F fail, - no valid outcome
(an infrastructure or invalid row, v5_board.infra_reason / ablation.invalid_reason,
or a pass withheld by an --exclusions entry: the integrity scan's verdicts, in
ablation.py's format, one entry per unit and file). The units not repeated are
counted at the fixed outcome of the frozen sets file
(evals/solve_rate/sets-2026-12-21.json); the repeated units must cover the
model's uncertain set U and, with the fixed units, the whole suite.

Without --write it prints the entry. --copy also copies the files into
evals/solve_rate/results/ (host names under .ts.net scrubbed to tailnet.example;
a file with a home path is refused) and lists them in the entry's "files", so
the entry can be rebuilt from the repository (tests/test_solve_rate_import.py).
--write replaces the entry of the same weights in evals/boards/v5/board.json and
drops that model from "solve_rate_pending"; then run
  python3 evals/v5_board.py --write && python3 evals/v5_board.py --check
"""
import argparse
import collections
import json
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
EVALS = os.path.dirname(HERE)
sys.path.insert(0, EVALS)

import ablation  # noqa: E402
import v5_board  # noqa: E402

SETS_FILE = os.path.join(HERE, "sets-2026-12-21.json")
RESULTS_DIR = v5_board.SOLVE_RATE_RESULTS_DIR
TAILNET = re.compile(r"\.[A-Za-z0-9-]+\.ts\.net\b")
HOME = re.compile(r"/(?:home|Users)/[A-Za-z][A-Za-z0-9._-]*/")


def load_sets(path: str = SETS_FILE) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def set_of(sets: dict, tag: str) -> dict:
    for s in sets["sets"]:
        if s["tag"] == tag:
            return s
    raise SystemExit(f"no uncertain set for tag {tag!r} in the sets file "
                     f"(tags: {', '.join(s['tag'] for s in sets['sets'])})")


def resolve(path: str) -> str:
    """A bare file name is read from evals/solve_rate/results/."""
    if os.path.sep not in path and not os.path.exists(path):
        return os.path.join(RESULTS_DIR, path)
    return path


def seed_of(path: str) -> int:
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    seed = ((d.get("harness") or {}).get("agent_switches") or {}).get("seed")
    if not isinstance(seed, int):
        raise SystemExit(f"{os.path.basename(path)}: the header records no seed")
    for t in d.get("tasks") or []:
        if t.get("agent_seed") not in (None, seed):
            raise SystemExit(f"{os.path.basename(path)}: row {t.get('id')} ran seed {t['agent_seed']}, "
                             f"the header says {seed}")
    return seed


def header_problems(paths: list[str]) -> list[str]:
    """Every repeat must run one era from a clean tree."""
    eras, bad = set(), []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        eras.add((d.get("harness") or {}).get("era"))
        if (d.get("runtime") or {}).get("openbeast_dirty"):
            bad.append(f"{os.path.basename(p)}: ran from a dirty tree")
    if len(eras) != 1 or None in eras:
        bad.append(f"the repeats ran more than one harness era: {sorted(map(str, eras))}")
    return bad


def build_repeats(paths: list[str], seeds: list[int], exclusions: list[dict]) -> tuple[dict, dict]:
    """({unit: "PF-.."} in seed order, {seed: [file names]})."""
    by_seed = collections.defaultdict(list)
    for p in paths:
        by_seed[seed_of(p)].append(p)
    extra = sorted(set(by_seed) - set(seeds))
    if extra:
        raise SystemExit(f"files of seeds outside the campaign's {seeds}: {extra}")
    missing = [s for s in seeds if s not in by_seed]
    if missing:
        raise SystemExit(f"no file for seed(s) {missing}: the campaign is not finished")
    withheld = {(e["file"], e["unit"]) for e in exclusions}
    letters: dict = collections.defaultdict(dict)
    for s in seeds:
        files = sorted(by_seed[s], key=lambda p: os.path.basename(p).rsplit("-", 2)[-2:])
        # v5_board.merge_runs, file by file, so each row keeps the name of the file it came from
        merged: dict = {}
        for p in files:
            _, rows_p = v5_board.merge_runs([p])
            for u, r in rows_p.items():
                old = merged.get(u)
                if old is None or (v5_board.infra_reason(old[0]) and not v5_board.infra_reason(r)):
                    merged[u] = (r, os.path.basename(p))
        for u, (r, src) in merged.items():
            if (src, u) in withheld or v5_board.infra_reason(r) or ablation.invalid_reason(r):
                letters[u][s] = "-"
            else:
                letters[u][s] = "P" if r.get("passed") else "F"
    repeats = {u: "".join(letters[u].get(s, "-") for s in seeds) for u in sorted(letters)}
    return repeats, {s: sorted(os.path.basename(p) for p in by_seed[s]) for s in seeds}


def entry_for(args, board: dict, manifest: dict, sets: dict, paths: list[str]) -> dict:
    s = set_of(sets, args.tag)
    rule = sets["rule"]
    k, seeds = rule["k"], rule["seeds"]
    run = args.run or s["ranked_row"]
    runs = {r["id"]: r for r in board["runs"]}
    if run not in runs:
        raise SystemExit(f"{run} is not a board run")
    if runs[run]["weights_id"] != s["weights_id"]:
        raise SystemExit(f"{run} is a row of {runs[run]['weights_id']}, the set is of {s['weights_id']}")
    bad = header_problems(paths)
    if bad:
        raise SystemExit("\n".join(bad))
    excl = ablation.load_extra_exclusions(args.exclusions) if args.exclusions else []
    repeats, files = build_repeats(paths, seeds, excl)
    unknown = sorted(u for u in repeats if u not in manifest)
    if unknown:
        raise SystemExit(f"units not in the suite: {unknown}")
    short_of_u = sorted(set(s["units"]) - set(repeats))
    if short_of_u:
        raise SystemExit(f"the repeats miss units of U({args.tag}): {short_of_u}")
    fixed = {"pass": s["fixed_pass"], "fail": s["fixed_fail"]}
    if fixed["pass"] + fixed["fail"] + len(repeats) != len(manifest):
        raise SystemExit(f"fixed {fixed} and {len(repeats)} repeated units do not make the suite's {len(manifest)}")
    e = {"run": run, "model": runs[run]["model"], "platform": args.platform, "arm": s["arm"],
         "recipe": args.recipe, "date": args.date, "k": k, "seeds": seeds, "fixed": fixed,
         "repeats": repeats}
    st = v5_board.solve_rate_stats(e)
    e["headline"] = {"e": v5_board._r1(st["e"]), "lo": v5_board._r1(st["lo"]), "hi": v5_board._r1(st["hi"]),
                     "pass_all": st["pass_all"], "pass_any": st["pass_any"]}
    e["report"] = args.report
    if args.copy:
        e["files"] = [f for s_ in seeds for f in files[s_]]
    if args.exclusions:
        e["exclusions"] = [os.path.relpath(os.path.abspath(x), v5_board.REPO_ROOT) for x in args.exclusions]
    if args.note:
        e["note"] = args.note
    return e


def copy_scrubbed(paths: list[str]) -> None:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    for p in paths:
        with open(p, encoding="utf-8") as f:
            text = f.read()
        text = TAILNET.sub(".tailnet.example", text)
        if HOME.search(text):
            raise SystemExit(f"{os.path.basename(p)} carries a home path: scrub it before it is committed")
        dst = os.path.join(RESULTS_DIR, os.path.basename(p))
        if os.path.abspath(p) != os.path.abspath(dst):
            with open(dst, "w", encoding="utf-8") as f:
                f.write(text)


def write_board(entry: dict, path: str = v5_board.BOARD_FILE) -> None:
    with open(path, encoding="utf-8") as f:
        board = json.load(f)
    ids = {r["id"]: r["weights_id"] for r in board["runs"]}
    w = ids[entry["run"]]
    sr = [x for x in board.get("solve_rate", []) if ids.get(x["run"]) != w]
    board["solve_rate"] = sr + [entry]
    pending = [x for x in board.get("solve_rate_pending", []) if ids.get(x["run"]) != w]
    if "solve_rate_pending" in board:
        board["solve_rate_pending"] = pending
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(board, indent=2, ensure_ascii=False) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", help="run_eval results files of the repeats (bare names: evals/solve_rate/results/)")
    ap.add_argument("--tag", required=True, help="the model's tag in the sets file (ds1214d, q4, inksc117, ...)")
    ap.add_argument("--platform", required=True, choices=sorted(v5_board.SOLVE_RATE_PLATFORMS))
    ap.add_argument("--recipe", required=True, help="the serve the repeats ran on, one line")
    ap.add_argument("--report", required=True, help="the report file of the repository")
    ap.add_argument("--run", help="the board run whose setup the repeats ran (default: the set's ranked row)")
    ap.add_argument("--date", default=date.today().isoformat(), help="the date the last repeat finished")
    ap.add_argument("--exclusions", action="append", default=[], help="an integrity exclusions file (ablation.py format)")
    ap.add_argument("--note", help="one neutral paragraph for the entry")
    ap.add_argument("--copy", action="store_true", help="copy the files into evals/solve_rate/results/ and list them")
    ap.add_argument("--write", action="store_true", help="put the entry into board.json")
    a = ap.parse_args(argv)
    paths = [resolve(p) for p in a.files]
    for p in paths:
        if not os.path.isfile(p):
            raise SystemExit(f"no such file: {p}")
    e = entry_for(a, v5_board.load_board(), v5_board.load_manifest(), load_sets(), paths)
    if a.copy:
        copy_scrubbed(paths)
    if a.write:
        write_board(e)
        print(f"board.json: solve_rate entry for {e['run']} written; now run "
              "python3 evals/v5_board.py --write && python3 evals/v5_board.py --check")
    else:
        print(json.dumps(e, indent=2, ensure_ascii=False))
    st = v5_board.solve_rate_stats(e)
    h = e["headline"]
    print(f"E {h['e']} of {st['units']} ({h['lo']}–{h['hi']}), pass^{e['k']} {h['pass_all']}, "
          f"pass@{e['k']} {h['pass_any']}, single runs {', '.join(map(str, st['single_runs']))}"
          + (f", † units {', '.join(st['short'])}" if st["short"] else ""), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
