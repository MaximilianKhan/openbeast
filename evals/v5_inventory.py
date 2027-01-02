"""Read-only inventory of historical v5 outcomes. Run from a v5.1 checkout."""

import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import patch

import v5_board as board
from solve_rate import board_import

BOARD = Path(board.BOARD_DIR)
SEEDS = Path(board.SOLVE_RATE_RESULTS_DIR)
ROOT = Path(board.REPO_ROOT)


def snapshot(spec, changes, verify):
    """Rebuild the seed letters and all estimates with exactly one ledger.

    Use the same scorer on both sides, including the same fixed outcomes,
    integrity exclusions, repair policy and bootstrap seed. The board importer
    and scorer both load their ledger internally, so scope this to the CLI.
    """
    spec = deepcopy(spec)
    letters = {}
    with patch.object(board, "load_regrades", return_value=changes):
        for entry in spec["solve_rate"]:
            paths = [str(SEEDS / f) for f in entry["files"]]
            exclusions = board_import.ablation.load_extra_exclusions(
                [ROOT / f for f in entry.get("exclusions", [])])
            repeats, _ = board_import.build_repeats(paths, entry["seeds"], exclusions)
            if verify and repeats != entry["repeats"]:
                raise ValueError(f'{entry["run"]}: seed archive differs from board')
            entry["repeats"] = repeats
            letters[entry["run"]] = repeats
            if not verify:
                stats = board.solve_rate_stats(entry)
                entry["headline"] = {k: board._r1(stats[k]) for k in entry["headline"]}
        result = board.build(spec, exclusions=board.load_exclusions())
        units = {}
        manifest = board.load_manifest()
        exclusions = board.load_exclusions()
        for r in spec["runs"]:
            if r.get("reference"):
                continue
            _, scored = board.score_rows(r, manifest, exclusions=exclusions)
            units.update({(r["id"], t["id"], None): t["passed"] for t in scored})
        for entry in spec["solve_rate"]:
            for uid, values in letters[entry["run"]].items():
                for seed, value in zip(entry["seeds"], values, strict=True):
                    units[entry["run"], uid, seed] = {"P": True, "F": False, "-": None}[value]
    return result, letters, units


def index_changes(entries):
    changes = {}
    for item in entries:
        key = item["file"], item["unit"]
        if key in changes:
            raise ValueError(f"duplicate verdict {key}")
        changes[key] = item["passed"]
    return changes


def archive(spec, changes):
    """Emit a record per observed outcome, retaining even superseded attempts."""
    files = {}
    for group, root, kind, field in (("runs", BOARD, "board", "id"),
                                     ("solve_rate", SEEDS, "seed", "run")):
        for r in spec[group]:
            if r.get("reference"):
                continue
            for name in r["files"]:
                path = root / name
                if path in files:
                    raise ValueError(f"duplicate archive file {name}")
                files[path] = kind, r[field]
        if set(root.glob("eval-*.json")) - files.keys():
            raise ValueError(f"unmapped {kind} files")
    for path in sorted((BOARD / "diagnostics").glob("eval-*.json")):
        files[path] = ("diagnostic", None)
    if len({p.name for p in files}) != len(files):
        raise ValueError("ambiguous archive basenames")
    remaining = dict(changes)
    records = []
    for path, (kind, run) in files.items():
        data = json.loads(path.read_text(encoding="utf-8"))["tasks"]
        if len({t["id"] for t in data}) != len(data):
            raise ValueError(f"duplicate outcome in {path.name}")
        for t in data:
            if type(t.get("passed")) is not bool:
                raise ValueError(f"invalid outcome in {path.name}")
            key = path.name, t["id"]
            if kind == "diagnostic" and key in changes:
                raise ValueError(f"diagnostic in score ledger {key}")
            records.append(dict(kind=kind, run=run, file=path.name, unit=t["id"],
                                seed=board_import.seed_of(str(path)) if kind == "seed" else None,
                                reason=t.get("reason"), raw=t["passed"],
                                revised=remaining.pop(key, t["passed"])))
    if remaining:
        raise ValueError(f"unmatched verdicts {sorted(remaining)}")
    return records


def inventory():
    spec = board.load_board()
    entries = board.load_regrades()
    changes = index_changes(entries)
    records = archive(spec, changes)
    old, prior, initial = snapshot(spec, [], False)
    new, now, final = snapshot(spec, entries, True)
    runs = []
    for a, b in zip(old["runs"], new["runs"], strict=True):
        if a["id"] != b["id"]:
            raise ValueError("different runs in baseline")
        runs.append(dict(run=b["id"], reference=b["reference"], model=b["display"],
                         before=a["passed"], after=b["passed"], units=b["units"],
                         score_before=a["score"], score_after=b["score"],
                         excluded=list(b["excluded"]), lost=b["lost"], overflow=b["overflow"]))
    seeds = []
    for e in spec["solve_rate"]:
        rid = e["run"]
        for j, seed in enumerate(e["seeds"]):
            before = Counter(v[j] for v in prior[rid].values())
            after = Counter(v[j] for v in now[rid].values())
            seeds.append(dict(run=rid, seed=seed, before=before, after=after))
    # A net delta alone can hide a spurious credit paired with a spurious debit.
    applied = {k: (initial[k], final[k]) for k in initial if initial[k] != final[k]}
    for x in records:
        if x["revised"] != x["raw"]:
            key = x["run"], x["unit"], x["seed"]
            if applied.pop(key, None) != (x["raw"], x["revised"]):
                raise ValueError(f"correction did not reach the scored unit {key}")
    if applied:
        raise ValueError("unexpected changes outside the ledger")
    previous = {r["weights_id"]: r for r in old["best"]}
    models = []
    keys = ("id", "rank", "tier", "rank_score", "rank_passed", "rank_basis")
    for row in new["best"]:
        if not row["reference"]:
            a = previous[row["weights_id"]]
            models.append(dict(model=row["display"], before={k: a[k] for k in keys},
                               after={k: row[k] for k in keys}))
    return dict(runs=runs, seeds=seeds, models=models, archive=records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="include each file and raw unit")
    args = parser.parse_args()
    data = inventory()
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return
    for kind in ("board", "seed", "diagnostic"):
        rows = [r for r in data["archive"] if r["kind"] == kind]
        print(kind, len({x["file"] for x in rows}), "files", len(rows), "outcomes",
              sum(not x["raw"] for x in rows), "raw failures")
        print(Counter((x["unit"], x["revised"]) for x in rows if x["raw"] != x["revised"]))
    for row in data["models"]:
        print(model_line(row))


def model_line(row):
    columns = ("rank", "tier", "rank_passed", "rank_score")
    cells = [f'{row["before"][k]} → {row["after"][k]}' for k in columns]
    return "| " + " | ".join([row["model"], *cells]) + " |"


if __name__ == "__main__":
    main()
