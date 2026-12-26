#!/usr/bin/env python3
"""
The tables of a v5 campaign report, generated from result files.

A campaign report (docs/reports/) compares the arms of one model. Its numbers
come from here, not from memory: every committed board run of that model
(evals/boards/v5/board.json, scored exactly as evals/v5_board.py scores it,
exclusions included), plus any arm not on the board yet, given as files.

Per arm: its efficiency (generated tok/s per solved question, median (IQR),
with the generated tokens and the minutes per solved question; v5_board.efficiency_stats), its exact weights (the board run's weights.json entry), passed, SCORE / SOLVE / LANG, the seven languages, unit-hours, mean
minutes per unit, wall hits (rows the harness killed at the wall,
`agent_exit_code == -1`) and how many of those passed on the code left at the
kill, and the turn range of the wall-hit units. Per pair of arms: the units
gained and lost, by unit id. Last, every unit whose verdict differs across
the arms.

An arm whose file does not yet hold all 71 units is "in progress": it gets
"N of M done" and no SCORE (a partial run's missing units are not fails).

Unit ids and pass/fail only: this script prints nothing from a unit's task
text, validator output or solution, so its output may go into docs/.

Usage:
  python3 evals/v5_report.py                               # the Spark pair's default model (board.json
                                                           # "defaults"), its board runs
  python3 evals/v5_report.py --preset ds1017               # DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2,
                                                           # 2.9 bpw), the rollback, with its campaign's pairs
  python3 evals/v5_report.py --arm U=evals/results/eval-...-u-<ts>.json \\
      --arm UP=evals/results/eval-...-up-<ts>.json        # + arms not on the board yet
  python3 evals/v5_report.py --model "GLM-5.3-Flash" --pair A:B
  python3 evals/v5_report.py --json
  python3 evals/v5_report.py --weights-id dsv41f-mia-exl3-2.9bpw-eaq1.1-v2   # one quantization
  python3 evals/v5_report.py --model "Hy4-flash (NVFP4)" --context DS-T2,GLM-C,OPUS-REF \\
      --pair DS-T2:H_T2                                   # a context run by its board id
  python3 evals/v5_report.py --arm ... --write docs/reports/<report>.md
      # replace the block between <!-- v5-report:start --> and <!-- v5-report:end -->
  python3 evals/v5_report.py --check docs/reports/<report>.md [DOC ...]
      # regenerate the block with the report's own documented --write command
      # and exit 1 if the committed block differs (tests/test_v5_report.py runs
      # it over every report that carries a block)

It reads only; with --write it rewrites that one block of that one file.
The generated block of a dated report is live: it is regenerated whenever the
board's scoring changes, while the report's hand-written figures stay as they
were written (docs/reports/README.md).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys

EVALS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(EVALS_DIR)
sys.path.insert(0, EVALS_DIR)

import campaign  # noqa: E402
import v5_board  # noqa: E402

# The board model key of DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw),
# the Spark pair's default until 2026-12-20 and its rollback since. It used to be
# this script's default; a bare run now reports the current default (review U031-13).
DS1017_MODEL = "DeepSeek-V4.1-Flash (Mia EXL3)"
# Context rows for the headline table (board run ids): the other model's best
# and the reference ceiling.
DEFAULT_CONTEXT = ("GLM-C", "OPUS-REF")
# Pairs read in a model's campaign (base:arm); a pair is shown when both arms
# exist. Only the 1017 campaign has a fixed list; any other model names its
# pairs with --pair.
CAMPAIGN_PAIRS = {DS1017_MODEL: ("T:T_s1", "T:T2", "T2:T3", "T2:U", "U:UP", "UP:UPA",
                                 "U:U_8k", "U_8k:UP_8k", "UP_8k:UPA_8k", "T2:UP_8k")}
# --preset NAME: a named model (and through CAMPAIGN_PAIRS, its pairs)
PRESETS = {"ds1017": DS1017_MODEL}


def default_model(board: dict | None = None, platform: str = "spark-pair") -> str:
    """The board model of the platform's shipped default (board.json "defaults")."""
    board = board if board is not None else v5_board.load_board()
    runs = {r["id"]: r for r in board["runs"]}
    for d in board.get("defaults", []):
        if d.get("platform") == platform and d.get("run") in runs:
            return runs[d["run"]]["model"]
    raise SystemExit(f"board.json \"defaults\" names no {platform} run: pass --model")


def arm_label(run: dict) -> str:
    """The campaign arm's short name ("v5-thinking-first T2" -> "T2"), else the run id."""
    arm = run.get("campaign_arm")
    return arm.split()[-1] if arm else run["id"]


def rows_of(run: dict, base_dir: str) -> dict:
    """{unit: row} as the board merges them (repairs fill infra rows only)."""
    paths = [os.path.join(base_dir, f) for f in run["files"]]
    if run.get("reference"):
        return v5_board.load_reference(paths[0])[1]
    return v5_board.merge_runs(paths)[1]


def process_stats(rows: dict, manifest: dict) -> dict:
    """Unit-hours, wall hits and the turn range of the wall-hit units."""
    secs, hits, hit_pass, turns = 0.0, 0, 0, []
    done = 0
    for uid in manifest:
        r = rows.get(uid)
        if r is None:
            continue
        done += 1
        if isinstance(r.get("elapsed_seconds"), (int, float)):
            secs += float(r["elapsed_seconds"])
        if r.get("agent_exit_code") == -1:
            hits += 1
            hit_pass += bool(r.get("passed"))
            if isinstance(r.get("iterations"), int):
                turns.append(r["iterations"])
    return {"done": done, "unit_hours": round(secs / 3600, 2),
            "mean_min": round(secs / 60 / done, 1) if done else None,
            "wall_hits": hits, "wall_hit_passed": hit_pass,
            "wall_hit_turns": [min(turns), max(turns)] if turns else None}


def arm_result(run: dict, manifest: dict, base_dir: str, exclusions: dict,
               weights: dict | None = None) -> dict:
    s = v5_board.score_run(run, manifest, base_dir, exclusions)
    rows = rows_of(run, base_dir)
    p = process_stats(rows, manifest)
    verdicts = {}
    for uid in manifest:
        r = rows.get(uid)
        if r is None:
            continue
        lost = (not run.get("reference")) and v5_board.infra_reason(r)
        verdicts[uid] = None if lost else bool(r.get("passed")) and uid not in s["excluded"]
    header = ({} if run.get("reference")
              else campaign.load_rows(os.path.join(base_dir, run["files"][0]))[0])
    harness = header.get("harness") or {}
    # The per-turn cap: the agent switch (harness9 on), else the reasoning
    # budget the run declared (arm T declared the runner's 16384).
    cap = ((harness.get("agent_switches") or {}).get("turn_cap")
           or int((header.get("server") or {}).get("reasoning_budget") or 0) or None)
    return {
        "label": run.get("label") or arm_label(run), "id": run["id"], "model": run["model"],
        # the name the tables print for another model's run (v5_board.display_name: the
        # weights entry's exact variant and bpw), so a regenerated block keeps that name
        "display": v5_board.display_name(run, weights or {}),
        "config": run.get("config", ""), "reference": bool(run.get("reference")),
        "on_board": bool(run.get("on_board", True)),
        "weights_id": run.get("weights_id"),
        "weights": ((weights or {}).get(run.get("weights_id")) or {}).get("label"),
        "era": harness.get("era"), "turn_cap": cap,
        "complete": p["done"] == len(manifest), "done": p["done"], "units": len(manifest),
        "passed": s["passed"], "passed_raw": s["passed_raw"],
        "score": s["score"], "solve": s["solve"], "lang": s["lang"],
        "by_lang": s["by_lang"], "excluded": sorted(s["excluded"]), "lost": s["lost"],
        **{k: p[k] for k in ("unit_hours", "mean_min", "wall_hits", "wall_hit_passed",
                             "wall_hit_turns")},
        "efficiency": s["efficiency"],
        "verdicts": verdicts,
    }


def pair_delta(a: dict, b: dict) -> dict:
    """Units b passed that a failed (gained) and the reverse (lost), over the
    units both arms have a verdict for."""
    both = [u for u in a["verdicts"] if u in b["verdicts"]
            and a["verdicts"][u] is not None and b["verdicts"][u] is not None]
    gained = sorted(u for u in both if b["verdicts"][u] and not a["verdicts"][u])
    lost = sorted(u for u in both if a["verdicts"][u] and not b["verdicts"][u])
    return {"base": a["label"], "arm": b["label"], "compared": len(both),
            "gained": gained, "lost": lost, "net": len(gained) - len(lost)}


def build(model: str | None = None, extra: list[tuple[str, list[str]]] | None = None,
          pairs: list[str] | None = None, context: tuple[str, ...] = DEFAULT_CONTEXT,
          board: dict | None = None, base_dir: str = v5_board.BOARD_DIR,
          manifest: dict | None = None, exclusions: dict | None = None, strict_pairs: bool = False,
          weights: dict | None = None, weights_id: str | None = None) -> dict:
    """weights_id keeps one quantization of the model (a report compares arms on
    the same weights; another bpw or pack is another report)."""
    board = board if board is not None else v5_board.load_board()
    model = model if model is not None else default_model(board)
    weights = weights if weights is not None else v5_board.load_weights()
    manifest = manifest if manifest is not None else v5_board.load_manifest()
    exclusions = exclusions if exclusions is not None else v5_board.load_exclusions()
    runs = [r for r in board["runs"] if r["model"] == model
            and (weights_id is None or r.get("weights_id") == weights_id)]
    for label, files in extra or []:
        runs.append({"id": label, "label": label, "model": model, "on_board": False,
                     "config": "not on the board yet",
                     "files": [os.path.abspath(f) for f in files]})
    arms = [arm_result(r, manifest, base_dir, exclusions, weights) for r in runs]
    ctx = [arm_result(r, manifest, base_dir, exclusions, weights)
           for r in board["runs"] if r["id"] in context and r["model"] != model]
    # a context run (another model's) is named in a pair by its board id, so a
    # cross-model delta on one harness reads "DS-T2:H_T2" (2026-11-22, Hy4 vs DeepSeek)
    by_label = {**{c["id"]: c for c in ctx}, **{a["label"]: a for a in arms}}
    deltas = []
    for p in pairs if pairs is not None else CAMPAIGN_PAIRS.get(model, ()):
        base, _, arm = p.partition(":")
        if strict_pairs and not (base in by_label and arm in by_label):
            raise SystemExit(f"--pair {p}: unknown " + ", ".join(s for s in (base, arm) if s not in by_label)
                             + f" (known: {', '.join(sorted(by_label))})")
        if base in by_label and arm in by_label:
            deltas.append({**pair_delta(by_label[base], by_label[arm]), "base": base, "arm": arm})
    differ = sorted(u for u in manifest
                    if len({a["verdicts"].get(u) for a in arms
                            if a["verdicts"].get(u) is not None}) > 1)
    # the name the header prints: the weights entry's exact variant and bpw when every
    # arm shares one (v5_board.display_name), else the board's model key (review U026-22)
    displays = {a["display"] for a in arms}
    display = displays.pop() if len(displays) == 1 else model
    return {"model": model, "display": display, "units": len(manifest), "arms": arms,
            "context": ctx, "deltas": deltas, "differ": differ}


# --- rendering ------------------------------------------------------------------------

def _passed(a: dict) -> str:
    if not a["complete"]:
        return f"{a['passed']} of {a['done']} done (in progress)"
    raw = f" ({a['passed_raw']} raw)" if a["passed_raw"] != a["passed"] else ""
    return f"{a['passed']}/{a['units']}{raw}"


def _score(a: dict, key: str) -> str:
    return f"{a[key]:.1f}" if a["complete"] else "—"


def _name(a: dict, r: dict) -> str:
    """An arm of the report's model by its label; another model's run by its
    display name (exact variant and bpw) and label."""
    return a["label"] if a["model"] == r["model"] else f"{a.get('display') or a['model']}: {a['label']}"


def render(r: dict) -> str:
    langs = v5_board.LANGS
    out = [f"<!-- generated by evals/v5_report.py for {r.get('display') or r['model']}: do not hand-edit -->", "",
           "**Arms**", "",
           "| Arm | Run | Weights | On the board | Era | Turn cap | Passed | SCORE | SOLVE | LANG |",
           "|---|---|---|---|---|---:|---:|---:|---:|---:|"]
    for a in r["arms"] + r["context"]:
        name = _name(a, r)
        out.append(f"| {name} | {a['id']} | {a['weights'] or '—'} | {'yes' if a['on_board'] else 'not yet'} | "
                   f"{a['era'] or '—'} | {a['turn_cap'] or '—'} | {_passed(a)} | "
                   f"{_score(a, 'score')} | {_score(a, 'solve')} | {_score(a, 'lang')} |")
    out += ["", "**Per language** (passed / units of that language; an in-progress arm's passes are over the units done so far)", "",
            "| Arm | " + " | ".join(lbl for _, lbl in langs) + " |",
            "|---|" + "---:|" * len(langs)]
    for a in r["arms"] + r["context"]:
        name = _name(a, r)
        out.append(f"| {name} | " + " | ".join(
            f"{a['by_lang'][k][0]}/{a['by_lang'][k][1]}" for k, _ in langs) + " |")
    out += ["", "**Time and the wall** (wall hit = the harness killed the agent at the unit's wall, "
            "`agent_exit_code == -1`; turns are counted only where the row carries them, "
            "from harness9 on)", "",
            "| Arm | Units done | Unit-hours | Mean min / unit | Wall hits | Passed at the wall | "
            "Failed at the wall | Turns of the wall-hit units |",
            "|---|---:|---:|---:|---:|---:|---:|---|"]
    for a in r["arms"]:
        t = a["wall_hit_turns"]
        mean = a["mean_min"] if a["mean_min"] is not None else "—"     # no unit done yet
        out.append(f"| {a['label']} | {a['done']} | {a['unit_hours']:.1f} | {mean} | "
                   f"{a['wall_hits']} | {a['wall_hit_passed']} | "
                   f"{a['wall_hits'] - a['wall_hit_passed']} | "
                   f"{f'{t[0]}-{t[1]}' if t else '—'} |")
    out += ["", "**Efficiency** (per solved question: the tokens the model generated (completion, "
            "reasoning included) / the seconds it took to finish it; the median over the solved questions "
            "with recorded usage, with the interquartile range p25–p75 in brackets; IQR N/A when n < 2; the "
            "range is the spread across questions, not a confidence interval; definition and caveats: "
            "docs/RESULTS.md, Efficiency per solved question)", "",
            "| Arm | Units at once | Measured / solved | Efficiency, tok/s: median (IQR) | "
            "Generated tokens / solved question: median (IQR) | Minutes / solved question: median (IQR) | "
            "Wall-killed passes |",
            "|---|---:|---:|---:|---:|---:|---:|"]
    eff_rows = []
    for a in r["arms"] + r["context"]:
        name = _name(a, r)
        e = a["efficiency"]
        dag = "†" if e["n"] < e["solved"] and not a["reference"] else ""
        # v5_board._eff_cell: the tok/s figure with its † / ‡ marks, as on the board
        eff_rows.append({"display": name, "id": a["id"], "efficiency": e})
        out.append(f"| {name} | {e['jobs'] or '—'} | {e['n']}/{e['solved']}{dag} | "
                   f"{v5_board._eff_cell(eff_rows[-1])} | {v5_board._iqr(e['gen_tokens'])} | "
                   f"{v5_board._iqr(e['seconds'], 60, 1)} | {e['partial']} |")
    notes = v5_board._eff_notes(eff_rows)
    if notes:
        out += [""] + [n + "  " for n in notes[:-1]] + notes[-1:]
    if r["deltas"]:
        out += ["", "**Units gained and lost** (arm against base, over the units both have a verdict for)", "",
                "| Base → arm | Compared | Net | Gained | Lost |", "|---|---:|---:|---|---|"]
        for d in r["deltas"]:
            out.append(f"| {d['base']} → {d['arm']} | {d['compared']} | {d['net']:+d} | "
                       f"{', '.join(d['gained']) or '—'} | {', '.join(d['lost']) or '—'} |")
    if r["differ"]:
        labels = [a["label"] for a in r["arms"]]
        out += ["", "**Units whose verdict differs across the arms** (P pass, F fail, "
                "· not run yet, L lost to infrastructure); every other unit has the same "
                "verdict in every arm", "",
                "| Unit | " + " | ".join(labels) + " |", "|---|" + ":---:|" * len(labels)]
        for u in r["differ"]:
            cells = []
            for a in r["arms"]:
                v = a["verdicts"].get(u, "missing")
                cells.append("·" if v == "missing" else "L" if v is None else "P" if v else "F")
            out.append(f"| {u} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", help="the board model (default: the model of the Spark pair's default "
                                    "row in board.json \"defaults\")")
    ap.add_argument("--preset", choices=sorted(PRESETS),
                    help="a named model with its campaign's pairs: ds1017 = DeepSeek-V4.1-Flash-1017 "
                         "(Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the pair's rollback")
    ap.add_argument("--arm", action="append", default=[], metavar="LABEL=FILE[,FILE]",
                    help="an arm not on the board yet: its label and result file(s)")
    ap.add_argument("--pair", action="append", metavar="BASE:ARM",
                    help="a delta to show (default: the campaign's pairs that exist)")
    ap.add_argument("--context", default=",".join(DEFAULT_CONTEXT),
                    help="board run ids of other models for the headline table (default: %(default)s)")
    ap.add_argument("--weights-id", help="only the arms on this weights.json entry (one quantization)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write", metavar="DOC",
                    help="splice the tables into DOC between the v5-report markers")
    ap.add_argument("--check", action="extend", nargs="+", default=[], metavar="DOC",
                    help="regenerate each DOC's block with that DOC's own documented --write command and "
                         "exit 1 if a committed block differs (takes no other option)")
    return ap


def _report(a: argparse.Namespace, ap: argparse.ArgumentParser, root: str | None = None) -> dict:
    """The report the parsed options ask for; root resolves relative --arm files."""
    if a.preset and a.model and a.model != PRESETS[a.preset]:
        ap.error(f"--preset {a.preset} is model {PRESETS[a.preset]!r}; drop --model")
    model = a.model or (PRESETS[a.preset] if a.preset else default_model())
    extra = []
    for spec in a.arm:
        label, eq, files = spec.partition("=")
        if not eq or not files:
            ap.error(f"--arm wants LABEL=FILE[,FILE], got {spec!r}")
        extra.append((label, [os.path.join(root, f) if root else f for f in files.split(",")]))
    # a --pair typed on the command line must resolve; the campaign's defaults skip what has not run
    return build(model, extra, a.pair, tuple(c for c in a.context.split(",") if c),
                 weights_id=a.weights_id, strict_pairs=bool(a.pair))


def documented_command(path: str) -> list[str] | None:
    """The options of DOC's own regenerate command: the last `python3 evals/v5_report.py
    ... --write DOC` in the doc (backslash continuations joined, # comments dropped),
    without its --write. None if the doc documents no such command."""
    with open(path, encoding="utf-8") as f:
        text = re.sub(r"\\\n", " ", f.read())
    target = os.path.normpath(os.path.relpath(os.path.abspath(path), REPO_DIR))
    found = None
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("python3 evals/v5_report.py"):
            continue
        argv = shlex.split(line, comments=True)[2:]
        if "--write" in argv:
            i = argv.index("--write")
            if i + 1 < len(argv) and os.path.normpath(argv[i + 1]) == target:
                found = argv[:i] + argv[i + 2:]
    return found


def check_doc(path: str) -> tuple[bool, str]:
    """(fresh, message): DOC's committed v5-report block against what its own
    documented command generates from the committed board now."""
    argv = documented_command(path)
    if argv is None:
        return False, (f"{path}: no `python3 evals/v5_report.py ... --write {path}` command "
                       "in the doc to regenerate its block from")
    ap = _parser()
    a = ap.parse_args(argv)
    r = _report(a, ap, root=REPO_DIR)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    new = v5_board.splice(text, "v5-report", render(r))
    if new is None:
        return False, f"{path}: no <!-- v5-report:start --> / <!-- v5-report:end --> block"
    if new != text:
        cmd = " ".join(shlex.quote(x) for x in ["python3", "evals/v5_report.py", *argv, "--write",
                                                 os.path.relpath(os.path.abspath(path), REPO_DIR)])
        return False, f"{path}: the generated block is stale; regenerate it from the repo root with:\n  {cmd}"
    return True, f"{path}: the generated block is current"


def main() -> int:
    ap = _parser()
    a = ap.parse_args()
    if a.check:
        if a.model or a.preset or a.arm or a.pair or a.weights_id or a.json or a.write:
            ap.error("--check takes no other option: it runs the doc's own documented command")
        ok = True
        for doc in a.check:
            fresh, msg = check_doc(doc)
            print(msg, file=sys.stdout if fresh else sys.stderr)
            ok = ok and fresh
        return 0 if ok else 1
    r = _report(a, ap)
    if not r["arms"]:
        print(f"no board runs for model {r['model']!r}", file=sys.stderr)
        return 1
    if a.write:
        return write_block(a.write, render(r))
    print(json.dumps(r, indent=2) if a.json else render(r))
    return 0


def write_block(path: str, body: str) -> int:
    """Replace the v5-report block of a doc; refuse a doc without one."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    new = v5_board.splice(text, "v5-report", body)
    if new is None:
        print(f"{path}: no <!-- v5-report:start --> / <!-- v5-report:end --> block", file=sys.stderr)
        return 1
    if new != text:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)
        print(f"  wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
