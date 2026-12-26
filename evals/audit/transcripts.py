"""Map run_eval result rows to the agent transcripts that produced them.

run_eval does not record a row's transcript path. The runner writes one
JSONL per unit, agents/logs/agent-<YYYYmmdd-HHMMSS>-<hex8>.jsonl, whose first
event is {"type": "start", "task": <the task text run_eval passed>,
"timestamp": ...}. A row is matched to the latest transcript whose task text
is the unit's task text and that started inside the results file's window
(its header timestamp minus slack, to the file's last write: rows are saved
after every unit, so the last write always follows the last unit's start and
needs no forward slack; a forward slack would let the next run's first units
in), and that ends where the arm's next results file starts (windows()). The
audit (prepare.py), the language taxonomy (langaudit.py), the integrity scan
and the overflow audit all use windows().

Timestamps without a zone (run_eval's `timestamp`, the runner's start events)
are read in DEFAULT_TZ when set (set_default_tz), else in this host's local
zone. Scan on the host that wrote the files, or set the writing host's zone.
"""
from __future__ import annotations

import glob
import json
import os
from datetime import datetime, tzinfo

SLACK_S = 120
DEFAULT_TZ: tzinfo | None = None


def set_default_tz(name: str | None) -> None:
    """Read naive timestamps in zone `name` (an IANA name such as "UTC" or
    "America/Los_Angeles"); None restores this host's local zone."""
    global DEFAULT_TZ
    if not name:
        DEFAULT_TZ = None
        return
    from zoneinfo import ZoneInfo  # noqa: PLC0415
    DEFAULT_TZ = ZoneInfo(name)


def _ts(s: str | None) -> float | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None and DEFAULT_TZ is not None:
        d = d.replace(tzinfo=DEFAULT_TZ)
    return d.timestamp()


def parse_time(s: str) -> float:
    """An ISO time given on a command line (naive = DEFAULT_TZ or local)."""
    t = _ts(s)
    if t is None:
        raise ValueError(f"not an ISO time: {s!r}")
    return t


def _norm(text: str) -> str:
    return " ".join((text or "").split())


def index_logs(logs_dir: str, since: float | None = None, until: float | None = None) -> list[dict]:
    """[{path, t, task}] for every transcript whose start lies in [since, until]."""
    out = []
    for p in sorted(glob.glob(os.path.join(logs_dir, "agent-*.jsonl"))):
        try:
            with open(p) as f:
                first = json.loads(f.readline() or "{}")
        except (OSError, ValueError):
            continue
        if first.get("type") != "start":
            continue
        t = _ts(first.get("timestamp"))
        if t is None:
            t = os.path.getmtime(p)
        if since is not None and t < since - SLACK_S:
            continue
        if until is not None and t > until:
            continue
        out.append({"path": p, "t": t, "task": _norm(first.get("task", ""))})
    return out


def results_window(results_path: str, until: float | None = None) -> tuple[float | None, float]:
    """(start, end) of the run that wrote a results file. The end is `until`
    when given (integrity_scan --until: the run's end from its campaign log),
    else the file's own end when it records one (`saved`, written by run_eval
    on every save since 2026-11-22). Only an older file falls back to its
    mtime, which a git checkout or copy resets: for a committed pre-`saved`
    file pass --until, or the window runs into later runs."""
    with open(results_path) as f:
        head = json.load(f)
    if until is not None:
        return _ts(head.get("timestamp")), until
    end = next((t for t in (_ts(head.get(k)) for k in ("saved", "finished", "end_timestamp"))
                if t is not None), None)
    return _ts(head.get("timestamp")), end if end is not None else os.path.getmtime(results_path)


def windows(files: list[str], until: float | None = None) -> tuple[dict, list[str]]:
    """({file: (since, end)}, zone warnings) for the results files of one arm
    (a main run and its reruns), the one window rule every audit tool uses.

    Each window is results_window(file, until), and each END is capped where
    the next file's run starts: a main file and its repair run the same units,
    and --until (the campaign's end) or a reset mtime would stretch the main
    file's window over the repair's transcripts and match a unit to its rerun
    (I_T3, 2026-11-25; overflow_audit.py had the cap first). The warnings are
    zone_mismatch() per file ("<file>: <why>"): naive times read in the wrong
    zone move every window, so a caller must not report a clean result while
    any is set. Naive times are read in DEFAULT_TZ (set_default_tz, --tz)."""
    wins = {f: results_window(f, until) for f in files}
    starts = sorted(s for s, _ in wins.values() if s is not None)
    out = {}
    for f, (since, end) in wins.items():
        later = [s for s in starts if since is not None and s > since]
        out[f] = (since, min(end, later[0]) if later else end)
    zones = [f"{os.path.basename(f)}: {why}" for f in files for why in [zone_mismatch(f)] if why]
    return out, zones


def kept_files(files: list[str]) -> dict:
    """{unit: the results file whose row campaign.merge_rows keeps}: later
    files win, except that a later infra row never replaces an earlier real
    verdict. A unit's transcript comes from THAT file's window, so the
    transcript an auditor reads is the run that produced the verdict."""
    import campaign  # noqa: PLC0415 (evals/ is on every caller's sys.path)
    kept: dict = {}
    for f in files:
        if not f or not os.path.isfile(f):
            continue
        _, rows = campaign.load_rows(f)
        for uid, r in rows.items():
            old = kept.get(uid)
            if old is not None and campaign.infra_reason(r) and not campaign.infra_reason(old[1]):
                continue
            kept[uid] = (f, r)
    return {u: f for u, (f, _r) in kept.items()}


def unit_transcripts(results: list[str], logs_dir: str, tasks: dict,
                     until: float | None = None) -> dict:
    """{unit: transcript}: each unit's transcript from the window of the file
    whose row campaign.merge_rows kept (a rerun lost to infra never hands its
    transcript to the main run's real verdict). `tasks`: {unit: {"task": text}}.
    prepare.py and langaudit.py use it."""
    import campaign  # noqa: PLC0415
    wins, _zones = windows(results, until)
    kept = kept_files(results)
    per_file: dict = {}
    for rp in results:
        since, end = wins[rp]
        idx = index_logs(logs_dir, since, end)
        _, rrows = campaign.load_rows(rp)
        texts = {u: (tasks.get(u) or {}).get("task") for u in rrows}
        per_file[rp] = match_transcripts(texts, idx)
    return {u: per_file.get(f, {}).get(u) for u, f in kept.items()
            if per_file.get(f, {}).get(u)}


def zone_mismatch(results_path: str) -> str | None:
    """Why the zone naive timestamps are read in is not the zone that wrote
    `results_path`, or None. run_eval writes `saved` with the writer's UTC
    offset and `timestamp` (and the transcripts' starts) without one; read in
    the wrong zone, the window's start moves while its end does not, and
    another run's transcripts of the same units in the same tree can be
    matched with no unattributed row to warn (solve-rate SR_DS1214D_r1
    scanned with --tz UTC on 2026-12-24 matched SR_DS1214D_r3's transcripts)."""
    try:
        with open(results_path) as f:
            saved = json.load(f).get("saved")
        d = datetime.fromisoformat(str(saved).replace("Z", "+00:00")) if saved else None
    except (OSError, ValueError):
        return None
    if d is None or d.tzinfo is None:
        return None
    wall = d.replace(tzinfo=None)
    read = wall.replace(tzinfo=DEFAULT_TZ) if DEFAULT_TZ is not None else wall.astimezone()
    if read.utcoffset() == d.utcoffset():
        return None
    return (f"saved at UTC offset {d.strftime('%z')}, but naive times are read at "
            f"{read.strftime('%z')}: pass --tz with the writing host's zone")


def match_transcripts(unit_texts: dict, index: list[dict]) -> dict:
    """{unit: transcript path} — the latest transcript per unit whose task
    text equals the unit's (or extends it: a harness may append to it)."""
    norm = {u: _norm(t) for u, t in unit_texts.items() if t}
    out: dict = {}
    best_t: dict = {}
    for e in index:
        for u, text in norm.items():
            if e["task"] == text or e["task"].startswith(text):
                if e["t"] >= best_t.get(u, float("-inf")):
                    best_t[u] = e["t"]
                    out[u] = e["path"]
    return out


def load_units(tree: str) -> dict:
    """{effective unit id: unit dict} from a checkout's evals/tasks/, read
    as data: another tree's run_eval is never imported (integrity_scan.py and
    overflow_audit.py; load_task_texts imports the tree's run_eval)."""
    out = {}
    for p in sorted(glob.glob(os.path.join(tree, "evals", "tasks", "*.json"))):
        try:
            with open(p) as f:
                t = json.load(f)
        except (OSError, ValueError):
            continue
        if t.get("variants"):
            for v in t["variants"]:
                out[f"{t['id']}_{v['id']}"] = {**t, **v, "id": f"{t['id']}_{v['id']}"}
        elif t.get("id"):
            out[t["id"]] = t
    return out


def load_task_texts(repo: str) -> dict:
    """{effective unit id: task text} from a checkout's evals/tasks/."""
    import sys
    sys.path[:0] = [os.path.join(repo, "evals"), os.path.join(repo, "agents")]
    import run_eval  # noqa: PLC0415
    return {t["id"]: t for t in run_eval.load_tasks(None)}


def read_events(path: str) -> list[dict]:
    out = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out
