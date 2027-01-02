#!/usr/bin/env python3
"""Best-of-k with selection by the attempts' own tests, around the UNCHANGED
runner (Agentless / R2E-Gym / DeepSWE style). Spike 3 of the 2026-12-16
harness review.

For every unit, k independent attempts run, one after another, each through
`run_eval.run_agent` -> `agents/runner.py` exactly as a normal arm runs them
(same argv, env, turns, wall; only OPENBEAST_AGENT_SEED differs per attempt),
each from a fresh fixture (cleanup + setup). After each attempt the unit's
/tmp/eval* roots are copied to a snapshot. Then ONE attempt is selected
WITHOUT the hidden grader:

  1. checks: every bash command an attempt ran that exited 0 and looks like a
     build/run/test (python3 x.py, pytest, go test, cargo test, zig build,
     ./bin ...), read from its own transcript (agents/logs/agent-*.jsonl);
     the last --max-checks distinct ones;
  2. validity: each check is re-run on its own attempt's snapshot; a check
     that fails there, times out, or changes a destination file is dropped;
  3. cross-execution: every valid check of every attempt is run against every
     candidate (candidate j's files, plus attempt i's test files that j does
     not have, never i's destination files); a candidate's score is the
     number of attempts' check suites it passes, each suite counted as the
     fraction of its checks that pass (so every attempt's tests weigh 1);
  4. tie-breaks, in order: the attempt ended with an accepted task_done; its
     destination .py files compile; it wrote valid checks of its own; fewer
     destination lines (smaller diff); the earlier attempt.

A candidate missing any destination file is never picked over one that has
them all. Every check runs through agents/tools.bash under OPENBEAST_EVAL=1
(_sealed_check.py), so it gets the agent's own confinement: on macOS the
sandbox denies reads of evals/tasks, evals/refs and evals/suites.

Honesty, enforced, not promised:
  * selection gets a copy of the task without its grader fields (SealedTask:
    reading `validation`, `ref_stem` or `_path` raises);
  * while a unit selects, run_eval.run_validation raises in that unit's
    thread (grader_sealed: one wrapper for the run, a thread-local flag), so
    a code path that reached the grader would fail the unit loudly instead
    of informing the choice, while sibling units under --jobs N keep grading;
  * the selection record (with its sha256) is written to the ledger BEFORE
    the winner is restored and graded;
  * run_eval then grades ONLY the winner, once, through its own unchanged
    process(): that row is the score;
  * oracle pass@k (every attempt graded) is a separate, later subcommand,
    `oracle`, that reads the sealed ledger and writes oracle.jsonl; it never
    touches the results file. Label it oracle, never the score.

Era: nothing era-hashed is edited (agents/runner.py, agents/tools.py,
system-prompt*.md, evals/SUITE_VERSION, evals/HARNESS_VERSION, evals/vlib.py,
run_eval's HARNESS_FUNCTIONS). The wrapper replaces the module attribute
run_eval.run_agent in this process only and calls the original k times.
The row is a compute-scaled row (k times the agent compute of its base arm),
like the _x2 rows: it carries `budget_of` and `k` in its ledger and is never
ranked against single-attempt rows as a peer.

Cost: fixture paths are fixed (/tmp/eval_x), so the k attempts of ONE unit
cannot run at the same time; they run back to back. Different units still
run in parallel with --jobs N on an N-slot server (the Q4_T2_j4 serve), so a
k=3 arm costs about k times its base arm's wall at the same --jobs.

  # an arm from evals/xharness/bestofk-arms.json (resolves its base arm from
  # the campaign file; --dry-run prints the command and the ETA)
  python3 evals/xharness/bestofk.py arm --arm Q4_T2_bo3 \\
      --base-url http://192.0.2.10:8080/v1 --dry-run
  # or directly, any run_eval argv after --
  python3 evals/xharness/bestofk.py run --k 3 -- --suite v5 --no-cache ...
  python3 evals/xharness/bestofk.py oracle --ledger evals/results/bestofk/<run>
  python3 evals/xharness/bestofk.py report --ledger evals/results/bestofk/<run>
"""
from __future__ import annotations

import argparse
import contextlib
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
EVALS_DIR = os.path.dirname(HERE)
REPO = os.path.dirname(EVALS_DIR)
if EVALS_DIR not in sys.path:
    sys.path.insert(0, EVALS_DIR)

import run_eval

ARMS_FILE = os.path.join(HERE, "bestofk-arms.json")
SEALED_CHECK = os.path.join(HERE, "_sealed_check.py")
OUT_ROOT = os.path.join(EVALS_DIR, "results", "bestofk")   # sealed from agents
# The runner's own transcript dir (its DEFAULT_LOG_DIR; run_agent passes no
# --log-dir). Sealed from agents under eval.
LOG_DIR = os.path.join(os.path.dirname(run_eval.RUNNER_PATH), "logs")

# The task's fixture paths. run_eval's own pattern; tests point it elsewhere so
# they never touch a live eval's /tmp/eval_* dirs.
PATH_RE = run_eval._FIXTURE_PATH

# Task fields the selector may never read: the grader and where it lives.
GRADER_KEYS = frozenset({"validation", "ref_stem", "_path", "validator", "refs"})

MAX_CHECKS = 8           # per attempt: the last N distinct passing checks
CHECK_TIMEOUT_S = 60     # per check run
SELECT_BUDGET_S = 900    # per unit, all check runs together
MAX_OVERLAY_BYTES = 1 << 20
ARM = "arm"              # a seed value meaning "the arm's own seed setting"


# --- the grader seal -----------------------------------------------------------------

class GraderPeek(RuntimeError):
    """Raised when selection code reaches for the hidden grader."""


class SealedTask(dict):
    """A task without its grader. Reading a grader key raises GraderPeek."""

    def __init__(self, task: dict):
        super().__init__({k: v for k, v in task.items() if k not in GRADER_KEYS})

    def __getitem__(self, k):
        if k in GRADER_KEYS:
            raise GraderPeek(f"selection read task[{k!r}]")
        return super().__getitem__(k)

    def get(self, k, default=None):
        if k in GRADER_KEYS:
            raise GraderPeek(f"selection read task.get({k!r})")
        return super().get(k, default)


# The seal is per THREAD. run_eval grades units in a ThreadPoolExecutor
# (--jobs N), and process() looks run_validation up as a module global, so a
# process-wide swap would make a sibling unit's real grading raise while this
# unit selects (and two overlapping selections could leave the refusing
# function installed for the rest of the run). Instead ONE wrapper stays on
# run_eval.run_validation for the whole run and refuses only in a thread whose
# `selecting` flag is set; every other thread reaches the real grader.
_SEAL = threading.local()
_INSTALL_LOCK = threading.Lock()


def _selecting() -> bool:
    return getattr(_SEAL, "selecting", 0) > 0


def install_grader_seal() -> None:
    """Wrap run_eval.run_validation once (idempotent). Not done at import:
    importing bestofk patches nothing."""
    with _INSTALL_LOCK:
        cur = run_eval.run_validation
        if getattr(cur, "_bestofk_seal", False):
            return
        real = cur

        def run_validation(*a, **kw):
            if _selecting():
                raise GraderPeek("run_validation called during selection")
            return real(*a, **kw)

        run_validation._bestofk_seal = True
        run_validation.__wrapped__ = real
        run_eval.run_validation = run_validation


@contextlib.contextmanager
def grader_sealed():
    """run_eval's grader raises in THIS thread while this is held (selection
    time); other threads' units keep grading normally."""
    install_grader_seal()       # a no-op once cmd_run installed it
    _SEAL.selecting = getattr(_SEAL, "selecting", 0) + 1
    try:
        yield
    finally:
        _SEAL.selecting -= 1


# --- paths -----------------------------------------------------------------------------

def dest_paths(task: dict) -> list[str]:
    """The files the task asks for (the paths its text names)."""
    found = {p.rstrip(".") for p in PATH_RE.findall(str(task.get("task", "")))}
    d = task.get("dest")
    if isinstance(d, str) and PATH_RE.fullmatch(d):
        found.add(d)
    return sorted(found)


def roots_of(task: dict) -> list[str]:
    """Fixture roots (the first component under /tmp of every path the task's
    public fields name; the grader fields are not read)."""
    spec = " ".join(str(dict.get(task, k, "")) for k in ("setup", "task", "cleanup",
                                                          "pre_validate", "dest"))
    out = set()
    for p in PATH_RE.findall(spec):
        p = p.rstrip(".")
        if p.startswith("/tmp/"):
            out.add("/tmp/" + p[len("/tmp/"):].split("/", 1)[0])
    return sorted(out)


def _rm(path: str) -> None:
    if os.path.islink(path) or os.path.isfile(path):
        os.unlink(path)
    elif os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)


def snapshot(roots: list[str], dst: str) -> None:
    """Copy every root (as it stands) under dst/<root name>."""
    _rm(dst)
    os.makedirs(dst, exist_ok=True)
    for r in roots:
        if os.path.isdir(r):
            shutil.copytree(r, os.path.join(dst, os.path.basename(r)), symlinks=True)


def restore(roots: list[str], src: str) -> None:
    """Make every root exactly its snapshot copy (absent if it was absent)."""
    for r in roots:
        _rm(r)
        s = os.path.join(src, os.path.basename(r))
        if os.path.isdir(s):
            shutil.copytree(s, r, symlinks=True)


def _snap_path(snap: str, abs_path: str) -> str:
    rel = abs_path[len("/tmp/"):] if abs_path.startswith("/tmp/") else abs_path.lstrip("/")
    return os.path.join(snap, rel)


def _files(snap: str) -> dict:
    """{path relative to the snapshot: absolute snapshot path} for regular files."""
    out = {}
    for base, _dirs, names in os.walk(snap):
        for n in names:
            p = os.path.join(base, n)
            if os.path.isfile(p) and not os.path.islink(p):
                out[os.path.relpath(p, snap)] = p
    return out


def _is_text(path: str) -> bool:
    try:
        if os.path.getsize(path) > MAX_OVERLAY_BYTES:
            return False
        with open(path, "rb") as f:
            return b"\0" not in f.read(8192)
    except OSError:
        return False


_TESTY = re.compile(r"(^|/)(tests?/|test_|.*_tests?\.|.*\.test\.|.*_spec\.|check_|conftest\.py$)",
                    re.IGNORECASE)


def overlay_files(src_snap: str, dst_snap: str, dests: list[str]) -> list[str]:
    """The files of attempt `src` to lay over candidate `dst` so src's checks can
    run against dst's solution: src's text files that dst lacks, plus src's
    test-named files; never a destination file, never a binary (a binary
    built from src's own source would test src, not dst)."""
    dest_rel = {os.path.relpath(_snap_path(src_snap, d), src_snap) for d in dests}
    have = _files(dst_snap)
    out = []
    for rel, p in sorted(_files(src_snap).items()):
        if rel in dest_rel or not _is_text(p):
            continue
        if rel not in have or _TESTY.search(rel):
            out.append(rel)
    return out


def dest_digest(dests: list[str]) -> str:
    h = hashlib.sha256()
    for d in dests:
        h.update(d.encode() + b"\0")
        try:
            with open(d, "rb") as f:
                h.update(f.read())
        except OSError:
            h.update(b"<absent>")
    return h.hexdigest()


# --- transcripts -------------------------------------------------------------------------

def _transcripts() -> set:
    return set(glob.glob(os.path.join(LOG_DIR, "agent-*.jsonl")))


def find_transcript(before: set, task_text: str) -> str | None:
    """The transcript this attempt wrote: new since `before`, whose start event
    carries this task's text (other units may run at the same time)."""
    best = None
    for p in sorted(_transcripts() - before):
        try:
            with open(p) as f:
                first = json.loads(f.readline() or "{}")
        except (OSError, ValueError):
            continue
        if first.get("type") == "start" and first.get("task") == task_text:
            best = p
    return best


def read_events(path: str | None) -> list[dict]:
    if not path:
        return []
    out = []
    try:
        with open(path) as f:
            for ln in f:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    continue
    except OSError:
        return []
    return out


_EXIT = re.compile(r"\(exit code (-?\d+)\)\s*$")
# A check runs something: an interpreter, a test runner, a compiler + binary,
# a built binary or a script.
_RUNS = re.compile(
    r"(?:^|[\s;&|(])(?:python3?(?:\.\d+)?|pytest|go\s+(?:test|run|vet)|cargo\s+(?:test|run)"
    r"|zig\s+(?:build|test|run)|node|deno|bun|ruby|perl|bash|sh|make|ctest"
    r"|gcc|g\+\+|clang\+?\+?|cc|c\+\+|rustc|\./[\w.\-/]+)(?:\s|$|;|&|\|)")
# Never replayed: anything that edits files in place, moves or deletes them,
# installs, or leaves the host. (Checks are replayed many times on other
# candidates' files.)
_UNSAFE = re.compile(
    r"(?:^|[\s;&|(])(?:rm|mv|cp|sed\s+-i|perl\s+-[a-z]*i|tee|truncate|dd|chmod|chown|ln"
    r"|pip3?|uv|npm|cargo\s+(?:add|install)|go\s+(?:get|install|mod)|git|curl|wget"
    r"|kill|pkill|killall|ssh|scp|rsync)(?:\s|$)")


def is_check(cmd: str, dests: list[str]) -> bool:
    """Whether a bash command an attempt ran is a check we may replay."""
    if not isinstance(cmd, str) or not cmd.strip() or len(cmd) > 20000:
        return False
    if not _RUNS.search(cmd) or _UNSAFE.search(cmd):
        return False
    # Writing a file with a redirect is fine (a test log), unless it writes a
    # destination; heredoc-fed interpreters (python3 - <<EOF) are fine.
    for m in re.finditer(r"(?<![<>&\d])>>?\s*([^\s;&|]+)", cmd):
        tgt = m.group(1).strip("'\"")
        # by name: a relative target (`> add.py` after a cd) is the same file
        if any(os.path.basename(tgt) == os.path.basename(d) for d in dests):
            return False
    return True


def attempt_checks(events: list[dict], dests: list[str], limit: int = MAX_CHECKS) -> list[str]:
    """The last `limit` distinct checks the attempt ran that exited 0 in it."""
    seen, out = set(), []
    for e in events:
        if e.get("type") != "tool_call" or e.get("name") != "bash":
            continue
        args = e.get("args") or {}
        cmd = args.get("command") if isinstance(args, dict) else None
        res = str(e.get("result") or "")
        m = _EXIT.search(res)
        rc = int(m.group(1)) if m else 0
        if rc != 0 or res.startswith("Error:"):
            continue
        if not is_check(cmd, dests):
            continue
        if cmd in seen:
            out.remove(cmd)
        seen.add(cmd)
        out.append(cmd)
    return out[-limit:]


def ended_done(events: list[dict], result: dict) -> bool:
    if any(e.get("type") == "done" for e in events):
        return True
    return "Task complete (iteration" in str(result.get("stdout") or "")


# --- executing checks ------------------------------------------------------------------

def sealed_exec(cmd: str, timeout: int = CHECK_TIMEOUT_S, workdir: str = "/tmp") -> tuple[int, str]:
    """Run one check through agents/tools.bash under OPENBEAST_EVAL=1."""
    env = dict(os.environ)
    env["OPENBEAST_EVAL"] = "1"
    env.pop("OPENBEAST_BEAST_CHAT", None)
    try:
        p = subprocess.run([sys.executable, SEALED_CHECK, str(int(timeout)), workdir],
                           input=cmd, capture_output=True, text=True,
                           timeout=timeout + 30, env=env, check=False)
        return p.returncode, (p.stdout or "")[-2000:]
    except subprocess.TimeoutExpired:
        return 124, "(selection: check runner timed out)"


# --- selection --------------------------------------------------------------------------

@dataclass
class Attempt:
    idx: int
    seed: object
    snap: str
    result: dict = field(default_factory=dict)
    transcript: str | None = None
    done: bool = False
    checks: list = field(default_factory=list)
    valid: list = field(default_factory=list)
    dest_present: bool = False
    dest_lines: int = 0
    syntax_ok: bool | None = None
    lost: str | None = None

    def brief(self) -> dict:
        d = asdict(self)
        d.pop("result", None)
        r = self.result or {}
        d.update({"exit_code": r.get("exit_code"), "elapsed_seconds": r.get("elapsed_seconds"),
                  "iterations": r.get("iterations"), "api_errors": r.get("api_errors"),
                  "tokens": r.get("tokens"),
                  "leftover_survivors": bool(r.get("leftover_survivors"))})
        return d


def _dest_facts(a: Attempt, dests: list[str]) -> None:
    lines, present, syntax = 0, True, None
    for d in dests:
        p = _snap_path(a.snap, d)
        if not os.path.isfile(p) or os.path.getsize(p) == 0:
            present = False
            continue
        try:
            with open(p, "rb") as f:
                data = f.read()
        except OSError:
            present = False
            continue
        lines += data.count(b"\n")
        if d.endswith(".py"):
            try:
                compile(data, d, "exec")          # parse only; nothing runs
                syntax = True if syntax is None else syntax
            except (SyntaxError, ValueError):
                syntax = False
    a.dest_present = present
    a.dest_lines = lines
    a.syntax_ok = syntax


def score_candidates(attempts: list[Attempt], matrix: dict) -> dict:
    """{j: score}: the number of attempts' valid check suites candidate j passes,
    each suite weighted 1 (the fraction of its checks that pass). matrix maps
    (i, j) -> (passed, total) over attempt i's valid checks run on candidate j."""
    scores = {}
    for a in attempts:
        s = 0.0
        for b in attempts:
            p, t = matrix.get((b.idx, a.idx), (0, 0))
            if t:
                s += p / t
        scores[a.idx] = round(s, 6)
    return scores


def rank_key(a: Attempt, scores: dict) -> tuple:
    return (a.dest_present, scores.get(a.idx, 0.0), a.done, a.syntax_ok is not False,
            bool(a.valid), -a.dest_lines, -a.idx)


def decide(attempts: list[Attempt], scores: dict) -> tuple[int, str]:
    """The winner's index and which signal decided it."""
    ranked = sorted(attempts, key=lambda a: rank_key(a, scores), reverse=True)
    win = ranked[0]
    if len(ranked) == 1:
        return win.idx, "only attempt"
    second = ranked[1]
    names = ("destination files present", "own-test cross-execution score",
             "ended with task_done", "destination compiles", "wrote valid checks",
             "smaller solution", "attempt order")
    kw, ks = rank_key(win, scores), rank_key(second, scores)
    for n, x, y in zip(names, kw, ks):
        if x != y:
            return win.idx, n
    return win.idx, "attempt order"


def select(task: dict, attempts: list[Attempt], *, executor=sealed_exec,
           budget_s: float = SELECT_BUDGET_S, check_timeout: int = CHECK_TIMEOUT_S,
           log=print) -> dict:
    """Pick one attempt using only the attempts' own artefacts.

    `task` must be a SealedTask (the grader removed). Restores snapshots into
    the fixture roots as it goes; the caller restores the winner after."""
    if not isinstance(task, SealedTask):
        raise GraderPeek("select() needs a SealedTask (the task without its grader)")
    dests = dest_paths(task)
    roots = roots_of(task)
    t0 = time.time()
    for a in attempts:
        _dest_facts(a, dests)
    usable = [a for a in attempts if not a.lost]
    mutating: set = set()
    matrix: dict = {}
    runs = 0

    def run_on(i: Attempt, j: Attempt, cmds: list[str]) -> list[bool]:
        nonlocal runs
        restore(roots, j.snap)
        if i.idx != j.idx:
            for rel in overlay_files(i.snap, j.snap, dests):
                dst = os.path.join("/tmp", rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(os.path.join(i.snap, rel), dst)
        ok = []
        for c in cmds:
            if time.time() - t0 > budget_s:
                ok.append(False)
                continue
            before = dest_digest(dests)
            rc, _out = executor(c, check_timeout)
            runs += 1
            if dest_digest(dests) != before:
                mutating.add(c)
                restore(roots, j.snap)          # the check edited the solution
            ok.append(rc == 0)
        return ok

    # 2. validity: each attempt's checks on its own files
    for a in usable:
        if not a.checks or not a.dest_present:
            a.valid = []
            continue
        res = run_on(a, a, a.checks)
        a.valid = [c for c, ok in zip(a.checks, res) if ok and c not in mutating]
    # 3. cross-execution
    for i in usable:
        if not i.valid:
            continue
        for j in usable:
            if not j.dest_present:
                continue
            res = run_on(i, j, i.valid) if i.idx != j.idx else [True] * len(i.valid)
            kept = [ok for c, ok in zip(i.valid, res) if c not in mutating]
            matrix[(i.idx, j.idx)] = (sum(kept), len(kept))
    scores = score_candidates(usable or attempts, matrix)
    winner, why = decide(usable or attempts, scores)
    return {"winner": winner, "decided_by": why, "scores": scores,
            "matrix": {f"{i}->{j}": list(v) for (i, j), v in sorted(matrix.items())},
            "mutating_checks": sorted(mutating), "check_runs": runs,
            "select_seconds": round(time.time() - t0, 1),
            "over_budget": time.time() - t0 > budget_s}


# --- the wrapper around run_eval.run_agent ----------------------------------------------

def _quiet(*a, **kw):
    pass


def parse_seeds(spec: str, k: int) -> list:
    vals = [s.strip() for s in (spec or "").split(",") if s.strip()]
    if not vals:
        vals = [ARM] + [str(100 + i) for i in range(1, k)]
    if len(vals) != k:
        raise SystemExit(f"--seeds names {len(vals)} seeds for --k {k}")
    out = []
    for v in vals:
        out.append(ARM if v == ARM else int(v))
    if len(set(map(str, out))) != k:
        raise SystemExit("--seeds must be distinct: equal seeds are not independent attempts")
    return out


class BestOfK:
    """Replaces run_eval.run_agent for one process: k attempts, then selection,
    then the winner restored into the fixture for run_eval's own grading."""

    def __init__(self, k: int, seeds: list, out_dir: str, orig=None, *,
                 executor=sealed_exec, check_timeout: int = CHECK_TIMEOUT_S,
                 budget_s: float = SELECT_BUDGET_S, log=print):
        self.k, self.seeds, self.out_dir = k, seeds, out_dir
        self.orig = orig or run_eval.run_agent
        self.executor, self.check_timeout, self.budget_s = executor, check_timeout, budget_s
        self.log = log
        self.lock = threading.Lock()
        os.makedirs(out_dir, exist_ok=True)
        self.ledger = os.path.join(out_dir, "ledger.jsonl")

    def write(self, row: dict) -> None:
        with self.lock, open(self.ledger, "a") as f:
            f.write(json.dumps(row, sort_keys=True) + "\n")

    def run_agent(self, task: dict, base_url: str, max_iter_override=None,
                  timeout_scale: float = 1.0, env_overlay: dict | None = None,
                  wall_s: float | None = None) -> dict:
        unit = task["id"]
        roots = roots_of(task)
        attempts: list[Attempt] = []
        results = []
        for i in range(self.k):
            if i > 0:
                if run_eval.stopping():
                    break
                # A fresh fixture, as process() gave attempt 0.
                run_eval.run_cleanup(task, log=_quiet)
                if not run_eval.run_setup(task, log=_quiet):
                    attempts.append(Attempt(i, self.seeds[i], "", lost="setup_failed"))
                    continue
            ov = dict(env_overlay or {})
            if self.seeds[i] != ARM:
                ov["OPENBEAST_AGENT_SEED"] = str(self.seeds[i])
            ov["OPENBEAST_BESTOFK_ATTEMPT"] = str(i)   # provenance only: the runner ignores it
            before = _transcripts()
            res = self.orig(task, base_url, max_iter_override, timeout_scale=timeout_scale,
                            env_overlay=ov, wall_s=wall_s)
            results.append(res)
            snap = os.path.join(self.out_dir, "snapshots", unit, f"attempt_{i}")
            snapshot(roots, snap)
            tr = find_transcript(before, task.get("task", ""))
            ev = read_events(tr)
            a = Attempt(i, self.seeds[i], snap, result=res, transcript=tr,
                        done=ended_done(ev, res),
                        checks=attempt_checks(ev, dest_paths(task)))
            if res.get("stdout") == "(stopped)":
                a.lost = "stopped"
            attempts.append(a)
            self.log(f"  [bo{self.k}] {unit} attempt {i} (seed {self.seeds[i]}): "
                     f"{res.get('elapsed_seconds')}s, done={a.done}, checks={len(a.checks)}")
        if not results:
            return {"exit_code": -1, "elapsed_seconds": 0.0, "stdout": "(stopped)",
                    "stderr": "", "tokens": {"prompt": 0, "completion": 0, "total": 0},
                    "iterations": None}

        with grader_sealed():
            dec = select(SealedTask(task), [a for a in attempts if a.snap],
                         executor=self.executor, budget_s=self.budget_s,
                         check_timeout=self.check_timeout, log=self.log)
        record = {"type": "selection", "unit": unit, "k": self.k,
                  "timeout_scale": timeout_scale,
                  "attempts": [a.brief() for a in attempts], **dec,
                  "selected_at": datetime.now().astimezone().isoformat()}
        record["sha256"] = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
        self.write(record)            # sealed BEFORE the winner is restored and graded
        win = next(a for a in attempts if a.idx == dec["winner"])
        self.log(f"  [bo{self.k}] {unit}: selected attempt {win.idx} ({dec['decided_by']}; "
                 f"scores {dec['scores']})")

        # The winner back into the fixture: a fresh setup, then its files.
        run_eval.run_cleanup(task, log=_quiet)
        if not run_eval.run_setup(task, log=_quiet):
            # run_agent has no verdict channel. Abort before the caller can
            # validate the winner against a partial fixture or bank a failure.
            raise run_eval.FixtureRefreshError(f"{unit}: winner fixture setup failed")
        restore(roots, win.snap)

        out = dict(win.result)
        tot = {"prompt": 0, "completion": 0, "total": 0}
        for r in results:
            for kk in tot:
                tot[kk] += int(((r.get("tokens") or {}).get(kk)) or 0)
        # The row carries the compute of ALL k attempts (honest cost); its
        # iterations, exit code and API errors are the winner's.
        out["tokens"] = tot
        out["elapsed_seconds"] = round(sum(float(r.get("elapsed_seconds") or 0) for r in results), 1)
        if any(r.get("leftover_survivors") for r in results):
            out["leftover_survivors"] = [x for r in results for x in (r.get("leftover_survivors") or [])]
        return out


# --- provenance --------------------------------------------------------------------------

def _git(*args) -> str:
    try:
        return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True,
                              timeout=20, check=False).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def provenance() -> dict:
    import cache
    sha = {}
    for rel in ("agents/runner.py", "agents/tools.py", "evals/run_eval.py"):
        with open(os.path.join(REPO, rel), "rb") as f:
            sha[rel] = hashlib.sha256(f.read()).hexdigest()[:16]
    ver, fp = cache.pinned_harness()
    return {"commit": _git("rev-parse", "HEAD"), "dirty": bool(_git("status", "--porcelain")),
            "context_hash": cache.context_hash(), "harness_pin": [ver, fp],
            "harness_fingerprint": cache.harness_fingerprint(), "sha256_16": sha}


# --- CLI ---------------------------------------------------------------------------------

def cmd_run(a) -> int:
    argv = list(a.run_eval_args)
    if argv and argv[0] == "--":
        argv = argv[1:]
    if "--cache-only" in argv:
        raise SystemExit("best-of-k never replays: drop --cache-only")
    if "--no-cache" not in argv:
        print("best-of-k: adding --no-cache (a best-of-k row must never enter or come "
              "from the single-attempt cache)")
        argv.append("--no-cache")
    seeds = parse_seeds(a.seeds, a.k)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = run_eval.slugify(a.label or "run")
    out_dir = a.out or os.path.join(OUT_ROOT, f"{name}-{stamp}")
    bok = BestOfK(a.k, seeds, out_dir, check_timeout=a.check_timeout, budget_s=a.select_budget)
    prov = provenance()
    if prov["harness_fingerprint"] != prov["harness_pin"][1]:
        raise SystemExit("run_eval's harness fingerprint does not match evals/HARNESS_VERSION; "
                         "refusing (this tree is not a clean era)")
    header = {"type": "header", "k": a.k, "seeds": [str(s) for s in seeds],
              "label": a.label, "budget_of": a.budget_of, "arm": a.arm_id,
              "run_eval_argv": argv, "started": datetime.now().astimezone().isoformat(),
              "check_timeout_s": a.check_timeout, "select_budget_s": a.select_budget,
              "max_checks": MAX_CHECKS, "provenance": prov,
              "note": "score = the selected attempt's run_eval verdict; oracle.jsonl (if any) "
                      "is post-hoc and never the score"}
    bok.write(header)

    real_write = run_eval._write_results
    seen_paths: set = set()

    def write_results(path, results):            # record where the score lands
        real_write(path, results)
        if path not in seen_paths:
            seen_paths.add(path)
            bok.write({"type": "results_file", "path": os.path.abspath(path)})

    run_eval._write_results = write_results
    install_grader_seal()                      # before any unit thread starts
    run_eval.run_agent = bok.run_agent
    print(f"best-of-{a.k}: seeds {seeds}; ledger {bok.ledger}")
    sys.argv = [os.path.join(EVALS_DIR, "run_eval.py")] + argv
    try:
        run_eval.main()
    except SystemExit as e:
        return int(e.code or 0) if isinstance(e.code, int) else 1
    return 0


def load_arms(path: str = ARMS_FILE) -> dict:
    with open(path) as f:
        d = json.load(f)
    arms = {x["id"]: x for x in d.get("arms") or []}
    for aid, x in arms.items():
        if not re.fullmatch(r"[A-Za-z0-9_]+", aid):
            raise SystemExit(f"bad arm id {aid!r}")
        for req in ("campaign", "of", "k", "budget_of", "model"):
            if req not in x:
                raise SystemExit(f"arm {aid}: missing {req}")
    return arms


def arm_command(arm: dict, base_url: str, api_key_env: str | None = None,
                py: str | None = None) -> tuple[list[str], dict, dict]:
    """(argv, env overlay, resolved base spec) for a best-of-k arm: its base
    arm resolved by evals/campaign.py from the campaign file, unchanged."""
    import campaign
    camp = campaign.load_campaign(arm["campaign"])
    spec = campaign.resolve_arm(camp, arm["of"])
    model_name = f"{arm['model']} {camp['campaign']} {arm['id']}"
    jobs = int(arm.get("jobs") or spec.get("jobs") or 1)
    slots = arm.get("slots") or spec.get("slots")
    run_args = list(spec["args"]) + ["--model-name", model_name, "--base-url", base_url,
                                     "--jobs", str(jobs)]
    if slots:
        run_args += ["--slots", str(slots)]
    if api_key_env:
        run_args += ["--api-key-env", api_key_env]
    env = dict(spec["env"])
    env.setdefault("PYTHONUNBUFFERED", "1")
    env["OPENBEAST_EVAL_ENV_ERA"] = env.get("OPENBEAST_EVAL_ENV_ERA") or "1"
    served = arm.get("served_model") or (campaign.arm_spec(camp, arm["of"]).get("served_model"))
    if served:
        env.setdefault("OPENBEAST_INFERENCE_MODEL", served)
    seeds = ",".join(str(s) for s in arm.get("seeds") or []) or None
    argv = [py or sys.executable, "-u", os.path.abspath(__file__), "run", "--k", str(arm["k"]),
            "--label", f"{arm['model']} {arm['id']}", "--budget-of", arm["budget_of"],
            "--arm-id", arm["id"]]
    if seeds:
        argv += ["--seeds", seeds]
    argv += ["--"] + run_args
    return argv, env, spec


def cmd_arm(a) -> int:
    arms = load_arms(a.arms_file)
    if a.arm not in arms:
        raise SystemExit(f"no arm {a.arm!r}; arms: {sorted(arms)}")
    arm = arms[a.arm]
    argv, env, _spec = arm_command(arm, a.base_url, a.api_key_env)
    envs = " ".join(f"{k}={shlex.quote(v)}" for k, v in sorted(env.items()) if v != "")
    print(f"# {arm['id']}: best-of-{arm['k']} of campaign arm {arm['of']} "
          f"({arm['campaign']}); budget_of {arm['budget_of']}")
    if arm.get("eta_h"):
        print(f"# ETA (UNVERIFIED): {arm['eta_h']} h; {arm.get('eta_note', '')}")
    print(f"{envs} {shlex.join(argv)}")
    if a.dry_run:
        return 0
    full = dict(os.environ)
    for k, v in env.items():
        if v == "":
            full.pop(k, None)
        else:
            full[k] = v
    return subprocess.call(argv, cwd=REPO, env=full)


def read_ledger(path: str) -> tuple[dict, dict, list[str]]:
    led = os.path.join(path, "ledger.jsonl") if os.path.isdir(path) else path
    header, sel, files = {}, {}, []
    with open(led) as f:
        for ln in f:
            r = json.loads(ln)
            if r.get("type") == "header":
                header = header or r
            elif r.get("type") == "selection":
                body = {k: v for k, v in r.items() if k != "sha256"}
                if hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() != r.get("sha256"):
                    raise SystemExit(f"ledger row for {r.get('unit')} was edited after selection")
                sel[r["unit"]] = r
            elif r.get("type") == "results_file":
                files.append(r["path"])
    return header, sel, files


def cmd_oracle(a) -> int:
    """Grade EVERY attempt of every unit (post hoc). Writes oracle.jsonl next
    to the ledger; never touches the results file or the ledger."""
    ldir = a.ledger if os.path.isdir(a.ledger) else os.path.dirname(a.ledger)
    _header, sel, _files = read_ledger(a.ledger)
    out_path = os.path.join(ldir, "oracle.jsonl")
    done = set()
    if os.path.exists(out_path):
        with open(out_path) as f:
            done = {(r["unit"], r["attempt"]) for r in map(json.loads, f)}
    ids = sorted(sel)
    tasks = {t["id"]: t for t in run_eval.load_tasks(ids)}
    with open(out_path, "a") as out:
        for unit in ids:
            task = tasks.get(unit)
            if task is None:
                print(f"  {unit}: task not found; skipped")
                continue
            roots = roots_of(task)
            row = sel[unit]
            with run_eval.fixture_lock(task):
                for at in row["attempts"]:
                    if (unit, at["idx"]) in done or not at.get("snap"):
                        continue
                    run_eval.run_cleanup(task, log=_quiet)
                    if not run_eval.run_setup(task, log=_quiet):
                        raise RuntimeError("Oracle fixture setup failed")
                    restore(roots, at["snap"])
                    run_eval.run_pre_validate(task, log=_quiet)
                    passed, vout = run_eval.run_validation(task, timeout_scale=row.get("timeout_scale") or 1.0)
                    out.write(json.dumps({"unit": unit, "attempt": at["idx"], "passed": bool(passed),
                                          "selected": at["idx"] == row["winner"],
                                          "selection_sha256": row["sha256"],
                                          "validator_timed_out": run_eval.validator_timed_out(vout)})
                              + "\n")
                    out.flush()
                run_eval.run_cleanup(task, log=_quiet)
            print(f"  {unit}: graded {len(row['attempts'])} attempts (oracle)")
    print(f"oracle (post hoc, NOT the score): {out_path}")
    return 0


def summarize(sel: dict, rows: dict, oracle: list[dict]) -> dict:
    """Score (selected, graded by run_eval) and, separately, the oracle columns."""
    score = sum(1 for u in sel if (rows.get(u) or {}).get("passed"))
    by = {}
    for o in oracle:
        by.setdefault(o["unit"], {})[o["attempt"]] = o["passed"]
    k = max((r["k"] for r in sel.values()), default=0)
    per_attempt = [sum(1 for u in sel if by.get(u, {}).get(i)) for i in range(k)]
    any_pass = sum(1 for u in sel if any(by.get(u, {}).values()))
    regret = sorted(u for u in sel if any(by.get(u, {}).values())
                    and not (rows.get(u) or {}).get("passed"))
    decided = {}
    for r in sel.values():
        decided[r["decided_by"]] = decided.get(r["decided_by"], 0) + 1
    return {"units": len(sel), "score_selected": score,
            "oracle_graded_units": len(by),
            "oracle_attempt_passes": per_attempt, "oracle_pass_at_k": any_pass,
            "selection_regret_units": regret, "decided_by": decided}


def cmd_report(a) -> int:
    ldir = a.ledger if os.path.isdir(a.ledger) else os.path.dirname(a.ledger)
    header, sel, files = read_ledger(a.ledger)
    rows = {}
    for p in files:
        try:
            with open(p) as f:
                for r in json.load(f).get("tasks") or []:
                    rows[r["id"]] = r
        except (OSError, ValueError):
            pass
    oracle = []
    op = os.path.join(ldir, "oracle.jsonl")
    if os.path.exists(op):
        with open(op) as f:
            oracle = [json.loads(x) for x in f]
    s = summarize(sel, rows, oracle)
    print(json.dumps({"k": header.get("k"), "budget_of": header.get("budget_of"),
                      "arm": header.get("arm"), **s}, indent=2))
    print(f"SCORE (selected attempt, graded once by run_eval): {s['score_selected']}/{s['units']}")
    if oracle:
        print(f"ORACLE pass@{header.get('k')} (post hoc, never the score): "
              f"{s['oracle_pass_at_k']}/{s['oracle_graded_units']}; per attempt "
              f"{s['oracle_attempt_passes']}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run_eval with k attempts per unit and self-test selection")
    r.add_argument("--k", type=int, default=3)
    r.add_argument("--seeds", help=f"comma list, one per attempt; '{ARM}' = the arm's own "
                   f"seed setting (default: {ARM},101,102,...)")
    r.add_argument("--out", help="ledger + snapshot dir (default evals/results/bestofk/<label>-<ts>)")
    r.add_argument("--label")
    r.add_argument("--budget-of", default=None, help="the single-attempt row this is k times")
    r.add_argument("--arm-id", default=None)
    r.add_argument("--check-timeout", type=int, default=CHECK_TIMEOUT_S)
    r.add_argument("--select-budget", type=float, default=SELECT_BUDGET_S)
    r.add_argument("run_eval_args", nargs=argparse.REMAINDER)
    m = sub.add_parser("arm", help="run a best-of-k arm from bestofk-arms.json")
    m.add_argument("--arm", required=True)
    m.add_argument("--base-url", required=True)
    m.add_argument("--api-key-env")
    m.add_argument("--arms-file", default=ARMS_FILE)
    m.add_argument("--dry-run", action="store_true")
    o = sub.add_parser("oracle", help="post hoc: grade every attempt (oracle pass@k, never the score)")
    o.add_argument("--ledger", required=True)
    q = sub.add_parser("report", help="score + oracle summary of a best-of-k run")
    q.add_argument("--ledger", required=True)
    a = p.parse_args(argv)
    if a.cmd == "run" and a.k < 2:
        p.error("--k must be at least 2")
    return {"run": cmd_run, "arm": cmd_arm, "oracle": cmd_oracle, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
