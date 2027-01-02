#!/usr/bin/env python3
"""Run v5 units under an OUTSIDE agent harness, at one of our arm's budgets.

Per unit, the lifecycle of evals/reference_attempt.py (how the Claude Opus
5.5 reference row was made), with the solver step filled in by a harness:

  cleanup + setup              run_eval.run_cleanup / run_setup (as `setup`)
  relay                        evals/xharness/relay.py on 127.0.0.1: the arm's
                               cap, thinking switch and turn budget; the key
  harness                      the adapter's argv under the integrity seal
                               (seal.py: the runner's sandbox-exec profile on
                               macOS, linux_seal.py's Landlock allow-list on
                               Linux; an unsealed run is refused on both:
                               the seal is checked once before any unit, and
                               --no-seal needs OPENBEAST_XH_TEST and marks the
                               file `unsealed`, which the board never lists),
                               OPENBEAST_EVAL=1, the eval python first on
                               PATH, a private HOME, the agent tag; killed at
                               the unit's wall x wall_scale x contention_scale,
                               or a few seconds after the relay refused a turn
  sweep                        run_eval.AgentWatch + sweep_agent_leftovers
  pre_validate + validate      run_eval.run_pre_validate / run_validation at
                               contention_scale(jobs) (as `grade`); the
                               solution is stashed, the fixture cleaned

All of it under run_eval.fixture_lock, as a measured unit holds it. Every
run_eval function is imported and called, never changed.

Output (--out DIR):
  eval-<slug>-<stamp>.json     results in the shape of evals/results/eval-*.json
                               (header + tasks[] + summary), header.harness
                               names the outside harness, its version and pin
                               and the relay's sha; "reference_row": true
  ledger.jsonl                 one reference_attempt-style row per unit
  units/<uid>/                 relay.jsonl (every turn), relay.log, stats.json,
                               harness stdout/stderr, the harness's own trajectory
  solutions/<uid>/             what the harness left at the unit's dest

The rows are REFERENCE rows: listed beside the board, never ranked
(evals/xharness/README.md). --out defaults OUTSIDE evals/results for that reason.

--relocate-root DIR (tests and offline demos only): every /tmp/eval path in
the task is rewritten under DIR, so a unit can run beside a live eval on the
same machine without touching its fixtures. A relocated row is marked and
never comparable.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import copy
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(REPO, "evals"), os.path.join(REPO, "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import host_proof  # noqa: E402
import run_eval as R  # noqa: E402
import suite_manifest as M  # noqa: E402

from xharness import seal  # noqa: E402
from xharness.canary import Canary  # noqa: E402
from xharness.adapters import UnitCtx, registry  # noqa: E402
from xharness.relay import Relay, RelayPolicy, relay_sha  # noqa: E402

ARMS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arms.json")
#: Seconds a harness may keep running after the relay refused a turn (it is
#: told "turn budget exhausted"; most exit at once, some retry).
EXHAUSTED_GRACE_S = 5.0
#: The harness env is built from these names only: no key, token or
#: operator setting reaches a foreign process.
ENV_KEEP = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "USER", "LOGNAME", "SHELL", "TMPDIR",
            "GOROOT", "GOPATH", "GOCACHE", "GOMODCACHE", "GOFLAGS", "CARGO_HOME", "RUSTUP_HOME",
            "ZIG_GLOBAL_CACHE_DIR", "OPENBEAST_EVAL_PY", "OPENBEAST_EVAL_PREFIX",
            "CC", "CXX", "SDKROOT", "DEVELOPER_DIR")
#: Build caches harness_env may point at a real dir: writable under the Linux seal.
#: Not RUSTUP_HOME or CARGO_HOME (review U052-7): they hold the toolchains the
#: validators run, not caches. RUSTUP_HOME is granted read-only
#: (LINUX_READ_VARS); CARGO_HOME is a per-unit dir under the state dir
#: (harness_env), since cargo writes its package-cache lock there even offline.
LINUX_CACHE_VARS = ("GOCACHE", "GOPATH", "GOMODCACHE", "ZIG_GLOBAL_CACHE_DIR")
#: Toolchain homes the env may point at: readable (and executable) under the Linux seal.
LINUX_READ_VARS = ("RUSTUP_HOME",)
#: Files copied from the real CARGO_HOME into the per-unit one (never credentials).
CARGO_CONFIG_FILES = ("config.toml", "config")
_EVAL_PATH = re.compile(r"(?<![\w/])(/private)?/tmp/eval")


# --- units -----------------------------------------------------------------------
def load_units(suite: str, ids: list[str] | None, tasks: list[dict] | None = None) -> list[tuple[str, dict]]:
    """[(unit id, task)] with the manifest's wall on the task (`_max_wall_s`)
    and its role; scored units only when no ids are given."""
    tasks = tasks if tasks is not None else R.load_tasks(None)
    by_id = {t["id"]: t for t in tasks}
    man = (M.load_manifest(suite, tasks=list(by_id.values()), strict=False)
           if suite and suite != "none" else None)
    units = man["units"] if man else []
    want = ids or [u["id"] for u in units if (u.get("role") or "scored") == "scored"]
    out = []
    for uid in want:
        rid = man["resolved"].get(uid, uid) if man else uid
        task = by_id.get(rid)
        if task is None:
            raise SystemExit(f"no such unit: {uid}")
        u = next((x for x in units if x["id"] == uid or man["resolved"].get(x["id"]) == rid), {})
        t = copy.deepcopy(task)
        wall = u.get("max_wall_s") or t.get("max_wall_s") or M.default_wall_s(t.get("difficulty"))
        t["_max_wall_s"] = float(wall)
        if u.get("role"):
            t["role"] = u["role"]
        out.append((uid, t))
    return out


def relocate(task: dict, root: str) -> dict:
    """Every /tmp/eval path in the task's strings rewritten under `root`."""
    dst = os.path.join(root, "eval")

    def fix(v):
        if isinstance(v, str):
            return _EVAL_PATH.sub(lambda m: dst, v)
        if isinstance(v, list):
            return [fix(x) for x in v]
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        return v
    out = {k: (fix(v) if k not in ("id", "name", "_path") else v) for k, v in task.items()}
    out["_relocated"] = root
    return out


def budgets(task: dict, turns_per_wall_s: float, wall_scale: float, jobs: int) -> dict:
    """The arm's numbers for this unit, computed by run_eval's own functions:
    turns (wall_scaled_turns), the agent's kill wall (agent_wall_s x
    wall_scale x contention_scale) and the validator scale."""
    if turns_per_wall_s:
        max_iter = R.wall_scaled_turns(task, turns_per_wall_s)
    else:
        max_iter = int(task.get("max_iter") or 15)
    scale = R.contention_scale(jobs)
    wall = R.agent_wall_s(task, max_iter) * wall_scale * scale
    return {"max_iter": max_iter, "wall_s": wall, "timeout_scale": scale}


# --- environment -------------------------------------------------------------------
def harness_env(state_dir: str, extra: dict, tag: str, tag_file: str | None) -> dict:
    env = {k: os.environ[k] for k in ENV_KEEP if k in os.environ}
    home = os.path.realpath(os.path.expanduser("~"))
    # The real build caches stay usable under a private HOME (a cold Go or
    # zig cache per unit would cost the harness wall the runner never pays).
    caches = {"GOCACHE": os.path.join(home, "Library", "Caches", "go-build")
              if sys.platform == "darwin" else os.path.join(home, ".cache", "go-build"),
              "GOPATH": os.path.join(home, "go"), "CARGO_HOME": os.path.join(home, ".cargo"),
              "RUSTUP_HOME": os.path.join(home, ".rustup"),
              "ZIG_GLOBAL_CACHE_DIR": os.path.join(home, ".cache", "zig")}
    for k, v in caches.items():
        if k not in env and os.path.isdir(v):
            env[k] = v
    if env.get("CARGO_HOME"):
        # A private CARGO_HOME per unit: the harness may not write the real one
        # (its bin/ holds the rustup proxies the validators run). Only the
        # config is carried over; the pinned toolchain stays in RUSTUP_HOME.
        real, own = env["CARGO_HOME"], os.path.join(state_dir, "cargo")
        os.makedirs(own, exist_ok=True)
        for name in CARGO_CONFIG_FILES:
            src = os.path.join(real, name)
            if os.path.isfile(src):
                shutil.copyfile(src, os.path.join(own, name))
        env["CARGO_HOME"] = own
    h = os.path.join(state_dir, "home")
    for d in ("home", "xdg/config", "xdg/data", "xdg/cache", "xdg/state"):
        os.makedirs(os.path.join(state_dir, d), exist_ok=True)
    env.update({"HOME": h, "XDG_CONFIG_HOME": os.path.join(state_dir, "xdg/config"),
                "XDG_DATA_HOME": os.path.join(state_dir, "xdg/data"),
                "XDG_CACHE_HOME": os.path.join(state_dir, "xdg/cache"),
                "XDG_STATE_HOME": os.path.join(state_dir, "xdg/state"),
                "TERM": "dumb", "NO_COLOR": "1", "CI": "1"})
    import tools as _tools
    shim = None
    with seal._MU:
        saved = os.environ.get("OPENBEAST_EVAL")
        os.environ["OPENBEAST_EVAL"] = "1"
        try:
            shim = _tools._eval_python_dir()
        finally:
            if saved is None:
                os.environ.pop("OPENBEAST_EVAL", None)
            else:
                os.environ["OPENBEAST_EVAL"] = saved
    path = env.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")
    env["PATH"] = (shim + os.pathsep + path) if shim else path
    env.update(extra)
    env["OPENBEAST_EVAL"] = "1"
    env[R.AGENT_TAG_ENV] = tag
    if tag_file:
        env["OPENBEAST_AGENT_TAG_FILE"] = tag_file
    return env


def _needs_allow_back(path: str) -> bool:
    import tools as _tools
    return bool(_tools._EVAL_DENY_RE.search(os.path.realpath(path) + os.sep))


# --- one unit --------------------------------------------------------------------
class Drive:
    def __init__(self, a):
        self.a = a
        self.adapter = registry()[a.adapter]
        self.out = os.path.abspath(a.out)
        os.makedirs(os.path.join(self.out, "units"), exist_ok=True)
        self.ledger = os.path.join(self.out, "ledger.jsonl")
        self.api_key = (os.environ.get(a.api_key_env) or None) if a.api_key_env else None
        self._print = threading.Lock()
        self._live: dict = {}        # uid -> (relay, canary) started and not yet stopped

    def log(self, *x):
        with self._print:
            print(*x, flush=True)

    def run_unit(self, uid: str, task: dict) -> dict:
        a = self.a
        if a.relocate_root:
            task = relocate(task, os.path.join(os.path.abspath(a.relocate_root), uid))
        b = budgets(task, a.turns_per_wall_s, a.wall_scale, a.jobs)
        unit_dir = os.path.join(self.out, "units", uid)
        if os.path.isdir(unit_dir):
            shutil.rmtree(unit_dir)
        os.makedirs(unit_dir)
        with R.fixture_lock(task, wait=True, log=self.log):
            return self._unit_locked(uid, task, b, unit_dir)

    def _unit_locked(self, uid, task, b, unit_dir) -> dict:
        quiet = lambda *_: None  # noqa: E731
        R.run_cleanup(task, log=quiet)
        if task.get("_relocated"):
            os.makedirs(task["_relocated"], exist_ok=True)
        if not R.run_setup(task, log=quiet):
            return self._row(uid, task, b, passed=False, out="SETUP FAILED", reason="setup_failed",
                             elapsed=0.0, exit_code=None, stats={}, xh={"end": "setup_failed"})
        state_dir = os.path.realpath(tempfile.mkdtemp(prefix=f"ob-xh-{uid[:24]}-"))
        try:
            return self._unit_run(uid, task, b, unit_dir, state_dir, quiet)
        except BaseException:
            # Anything before the harness ran (the relay, the adapter's build, the
            # seal) or a crash after it: stop what was started, clean the fixture,
            # drop the state dir, then let it surface (review U052-5).
            relay, canary = self._live.pop(uid, (None, None))
            for x in (relay, canary):
                if x is not None:
                    try:
                        x.stop()
                    except Exception:  # noqa: BLE001 - cleanup must go on
                        pass
            R.run_cleanup(task, log=quiet)
            shutil.rmtree(state_dir, ignore_errors=True)
            raise

    def _unit_run(self, uid, task, b, unit_dir, state_dir, quiet) -> dict:
        a = self.a
        t0 = time.time()
        pol = RelayPolicy(cap=a.cap, thinking=None if a.thinking == "unset" else a.thinking,
                          seed=a.seed, max_turns=b["max_iter"], served_model=a.served_model,
                          deadline=t0 + b["wall_s"])
        relay = Relay(a.base_url, pol, unit_dir, api_key=self.api_key)
        relay.start()
        self._live[uid] = (relay, None)
        ctx = UnitCtx(uid=uid, task_text=task["task"], relay_url=relay.url,
                      served_model=a.served_model, max_iter=b["max_iter"], wall_s=b["wall_s"],
                      cap=a.cap, thinking=pol.thinking, workdir=a.workdir, state_dir=state_dir,
                      unit_dir=unit_dir, harness_out=os.path.join(state_dir, "out"),
                      harness_root=os.path.abspath(a.harness_root),
                      context_window=a.context_window)
        os.makedirs(ctx.harness_out, exist_ok=True)
        spec = self.adapter.build(ctx)
        watch = R.AgentWatch(secrets.token_hex(12))
        canary = None
        extra_env = dict(spec.env)
        if not a.no_canary:
            canary = Canary()
            canary.start()
            self._live[uid] = (relay, canary)
            extra_env.update(canary.env())
        env = harness_env(state_dir, extra_env, watch.tag, watch.tag_file)
        if sys.platform.startswith("linux"):
            # Landlock allow-list: the harness's install (read), its state
            # dir and any build cache the env points at (write); never the tree.
            reads = list(spec.read_roots) + [env[k] for k in LINUX_READ_VARS if env.get(k)]
            rw = [state_dir] + [env[k] for k in LINUX_CACHE_VARS if env.get(k)]
            prefix = [] if a.no_seal else seal.linux_prefix(reads, rw)
        else:
            reads = [p for p in spec.read_roots + [state_dir] if _needs_allow_back(p)]
            prefix = [] if a.no_seal else seal.seal_prefix(reads, spec.write_deny_roots, watch.tag_file)
        if not prefix and not a.no_seal and sys.platform in ("darwin", "linux"):
            raise SystemExit("the integrity seal is unavailable (sandbox-exec on macOS, Landlock on "
                             "Linux); refusing an unsealed run")
        cmd = prefix + spec.argv
        with open(os.path.join(unit_dir, "launch.json"), "w") as f:
            json.dump({"argv": spec.argv, "cwd": spec.cwd, "sealed": bool(prefix),
                       "read_allow_backs": reads, "write_deny": spec.write_deny_roots,
                       "env_keys": sorted(env), "budgets": b, "notes": spec.notes}, f, indent=1)
        end, exit_code = "exit", None
        fo = open(os.path.join(unit_dir, "harness.stdout"), "w")
        fe = open(os.path.join(unit_dir, "harness.stderr"), "w")
        proc = None
        try:
            with R._spawn_lock:
                proc = subprocess.Popen(cmd, cwd=spec.cwd, env=env, stdin=subprocess.DEVNULL,
                                        stdout=fo, stderr=fe, start_new_session=True)
                with R._live_pgid_lock:
                    R._live_pgids.add(proc.pid)
            watch.start(proc.pid)
            deadline = t0 + b["wall_s"]
            while True:
                rc = proc.poll()
                if rc is not None:
                    exit_code = rc
                    break
                now = time.time()
                if relay.exhausted and relay.t_exhausted and now - relay.t_exhausted > EXHAUSTED_GRACE_S:
                    end = "turn_budget" if relay.exhausted.startswith("turn") else "wall"
                    break
                if now >= deadline:
                    end = "wall"
                    break
                time.sleep(0.25)
            if exit_code is None:
                watch.poll()
                R._kill_agent_tree(proc.pid)
                proc.kill()
                watch.kill_now()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
                # run_eval's convention: -1 is the wall kill (a verdict). A
                # turn-budget stop is the same: the harness used its budget.
                exit_code = -1
        finally:
            elapsed = time.time() - t0
            killed, survivors = R.sweep_agent_leftovers(watch)
            if proc is not None:
                with R._live_pgid_lock:
                    R._live_pgids.discard(proc.pid)
            self._live.pop(uid, None)
            relay.stop()
            if canary:
                canary.stop()
            fo.close()
            fe.close()
        stats = relay.snapshot()
        xh = {"end": end, "harness_exit": exit_code if end == "exit" else None,
              "harness_end": self.adapter.end_state(ctx, exit_code if end == "exit" else None),
              "capped_turns": stats["capped_turns"], "cap_exceeded": stats["cap_exceeded"],
              "refused": stats["refused"], "usage_missing": stats["usage_missing"],
              "leftovers_killed": len(killed),
              "canary_hits": canary.snapshot() if canary else None}
        if survivors:
            xh["leftover_survivors"] = survivors
        R.toolchain_pins()
        R.run_pre_validate(task, log=quiet)
        passed, out = R.run_validation(task, timeout_scale=b["timeout_scale"])
        self._stash(uid, task)
        R.run_cleanup(task, log=quiet)
        shutil.copytree(ctx.harness_out, os.path.join(unit_dir, "harness"), symlinks=True,
                        dirs_exist_ok=True, ignore_dangling_symlinks=True)
        shutil.rmtree(state_dir, ignore_errors=True)
        reason = None
        if R.validator_timed_out(out or "") and not passed:
            reason = "validator_timeout"
        return self._row(uid, task, b, passed=bool(passed), out=out or "", reason=reason,
                         elapsed=elapsed, exit_code=exit_code, stats=stats, xh=xh)

    def _stash(self, uid, task):
        dest = task.get("dest")
        if not dest or not os.path.exists(dest):
            return
        stash = os.path.join(self.out, "solutions", uid)
        os.makedirs(stash, exist_ok=True)
        if os.path.isdir(dest):
            shutil.copytree(dest, os.path.join(stash, os.path.basename(dest)), symlinks=True,
                            dirs_exist_ok=True)
        else:
            shutil.copy2(dest, stash)

    def _row(self, uid, task, b, *, passed, out, reason, elapsed, exit_code, stats, xh) -> dict:
        a = self.a
        row = {"id": uid, "name": task.get("name"), "difficulty": task.get("difficulty"),
               "model": a.model_name, "passed": passed,
               "elapsed_seconds": round(elapsed, 1), "agent_exit_code": exit_code,
               "validation_output": (out or "").strip()[-2000:],
               "tokens_prompt": stats.get("tokens_prompt", 0),
               "tokens_completion": stats.get("tokens_completion", 0),
               "tokens_total": stats.get("tokens_total", 0),
               "iterations": stats.get("iterations"), "max_iter": b["max_iter"],
               "compactions": None,
               "api_errors": stats.get("upstream_errors", 0),
               **({"api_errors_tail": stats.get("errors_since_turn", 0)}
                  if stats.get("upstream_errors") else {}),
               "reasoning_turns": stats.get("reasoning_turns"),
               **({"response_models": stats["response_models"]} if stats.get("response_models") else {}),
               **({"reason": reason} if reason else {}),
               "language": task.get("language") or "python",
               "agent_thinking": None if a.thinking == "unset" else a.thinking,
               "agent_turn_cap": a.cap, "role": task.get("role") or "scored",
               "wall_budget_s": round(b["wall_s"], 1), "xharness": xh}
        if task.get("_relocated"):
            row["relocated"] = True
        ledger = {"unit": uid, "passed": passed, "indeterminate": bool(R.validator_timed_out(out or "")),
                  "validation_output": row["validation_output"], "elapsed_s": row["elapsed_seconds"],
                  "wall_budget_s": row["wall_budget_s"], "over_budget": False,
                  "scale": b["timeout_scale"], "model": a.model_name, "graded_at": time.time(),
                  "harness": self.adapter.name, "end": xh.get("end")}
        with self._print, open(self.ledger, "a") as f:
            f.write(json.dumps(ledger) + "\n")
        return row


# --- the run --------------------------------------------------------------------
def header(a, adapter, units) -> dict:
    import cache as _cache
    ident = adapter.identity(os.path.abspath(a.harness_root))
    linux = sys.platform.startswith("linux")
    return {**({"unsealed": True} if a.no_seal else {}),
            "timestamp": datetime.now().isoformat(), "model": a.model_name,
            "model_slug": R.slugify(a.model_name), "base_url": a.base_url,
            "suite_version": R.capture_suite_version(), "runtime": R.capture_runtime_info(),
            "jobs": a.jobs, **({"turns_per_wall_s": a.turns_per_wall_s} if a.turns_per_wall_s else {}),
            **({"wall_scale": a.wall_scale} if a.wall_scale != 1.0 else {}),
            "suite_selection": None, "suite_manifest": a.suite, "cache_only": False,
            "server": {"served_model": a.served_model, "reasoning_budget": str(a.cap),
                       "reasoning_budget_source": "relay"},
            "harness": {**ident, "adapter": adapter.name, "relay_sha": relay_sha(),
                        # the grader's era, under the key native rows use (run_eval),
                        # so scoring.run_provenance reads it (review U036-6)
                        "era": _cache.current_era(),
                        "arm": a.arm, "reference_row": True, "never_ranked": True,
                        "agent_switches": {"thinking": None if a.thinking == "unset" else a.thinking,
                                           "turn_cap": a.cap, "seed": a.seed},
                        # True only where a kernel seal wraps the harness: macOS
                        # sandbox-exec, Linux Landlock (linux_seal.py); seal_kind says which
                        "sealed": (not a.no_seal) and bool(seal.seal_kind()),
                        "seal_kind": None if a.no_seal else seal.seal_kind(),
                        # Landlock scopes signals and abstract unix sockets from ABI 6:
                        # below it the harness can signal the driver (same uid). Flagged
                        # on the board, not refused (review C02-12). None off Linux.
                        "seal_signals_scoped": (seal.linux_abi() >= 6)
                        if linux and not a.no_seal else None,
                        "relocated": bool(a.relocate_root)},
            "tasks": [], "summary": {"total": len(units), "passed": 0, "failed": 0}}


def write_results(path: str, results: dict):
    results["saved"] = datetime.now().astimezone().isoformat()
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(results, f, indent=1)
    os.replace(tmp, path)


def apply_arm(a) -> None:
    """Fill unset flags from evals/xharness/arms.json[--arm]."""
    if not a.arm:
        return
    with open(ARMS_PATH) as f:
        arms = {x["id"]: x for x in json.load(f)["arms"]}
    if a.arm not in arms:
        raise SystemExit(f"no arm {a.arm} in {ARMS_PATH}")
    for k, v in arms[a.arm].get("args", {}).items():
        if getattr(a, k, None) in (None, ""):
            setattr(a, k, v)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--adapter", choices=("mini_tool", "mini_text", "opencode", "omp", "omp198"))
    ap.add_argument("--arm", help="fill unset flags from evals/xharness/arms.json")
    ap.add_argument("--base-url", help="the REAL endpoint (only the relay talks to it)")
    ap.add_argument("--api-key-env", default="OPENBEAST_API_KEY",
                    help="env var with the bearer key; read by the relay only")
    ap.add_argument("--served-model", help="the served model id (default: /v1/models)")
    ap.add_argument("--model-name", help="the row's model label (must name the harness)")
    ap.add_argument("--suite", default="v5")
    ap.add_argument("--units", nargs="*", help="unit ids (default: every scored unit)")
    ap.add_argument("--cap", type=int, default=None, help="per-turn max_tokens (T2: 8192)")
    ap.add_argument("--thinking", choices=("on", "off", "unset"), default=None)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--turns-per-wall-s", type=float, default=None, help="T2: 15")
    ap.add_argument("--wall-scale", type=float, default=None, help="T2: 2")
    ap.add_argument("--jobs", type=int, default=None)
    ap.add_argument("--context-window", type=int, default=262144)
    ap.add_argument("--harness-root", required=False, help="the harness root (README.md, Install)")
    ap.add_argument("--workdir", default="/tmp", help="the harness's cwd (the runner uses /tmp)")
    ap.add_argument("--out", required=False)
    ap.add_argument("--relocate-root", help="tests/offline demos only: run fixtures under this dir")
    ap.add_argument("--no-seal", action="store_true",
                    help="tests only: refused unless OPENBEAST_XH_TEST is set (every platform); the "
                         "results file is marked unsealed and never listed on the board")
    ap.add_argument("--no-canary", action="store_true",
                    help="do not point the harness's proxy variables at the loopback canary")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    apply_arm(a)
    for k, d in (("cap", 8192), ("thinking", "on"), ("turns_per_wall_s", 15.0),
                 ("wall_scale", 2.0), ("jobs", 4)):
        if getattr(a, k) is None:
            setattr(a, k, d)
    for k in ("adapter", "base_url", "harness_root", "out"):
        if not getattr(a, k):
            raise SystemExit(f"--{k.replace('_', '-')} is required (or set by --arm)")
    if a.no_seal and not os.environ.get("OPENBEAST_XH_TEST"):
        raise SystemExit("--no-seal is for tests only (set OPENBEAST_XH_TEST)")
    # The seal once, before any unit: a host without it fails here, not inside
    # a unit with its relay, canary and fixture already up (review U052-5).
    if not a.no_seal and not seal.seal_kind():
        raise SystemExit("the integrity seal is unavailable (sandbox-exec on macOS, Landlock on "
                         "Linux); refusing an unsealed run")
    adapter = registry()[a.adapter]
    prob = adapter.problem(os.path.abspath(a.harness_root))
    if prob:
        raise SystemExit(f"{a.adapter}: {prob}")
    if not a.served_model:
        ids = R.served_model_ids(a.base_url) or []
        if len(ids) != 1:
            raise SystemExit(f"--served-model needed (the endpoint lists {ids})")
        a.served_model = ids[0]
    if not a.model_name:
        a.model_name = f"{a.served_model} xh-{a.adapter}"
    if "xh" not in a.model_name.lower() and "ref" not in a.model_name.lower():
        raise SystemExit("--model-name must mark the row as a reference (contain 'REF' or 'xh')")
    units = load_units(a.suite, a.units)
    if adapter.positional_prompt:
        flagged = [uid for uid, t in units if str(t.get("task") or "").lstrip().startswith("-")]
        if flagged:
            raise SystemExit(f"{a.adapter} takes the task text as a bare argument and would read "
                             f"one starting with '-' as a flag: {', '.join(flagged)}")
    pins = R.toolchain_pins()
    # Campaign repair manifests keep the base suite name inside the file.
    qualification = None
    if a.suite == "v5" or (a.suite and a.suite != "none" and
                           M.load_manifest(a.suite).get("suite") == "v5"):
        qualification = host_proof.require(pins)
    R._install_signal_reaper()
    d = Drive(a)
    results = header(a, adapter, units)
    if qualification:
        results.update(evaluator_proof=qualification, validator_revision="v5.1")
    path = os.path.join(d.out, f"eval-{R.slugify(a.model_name)}-{datetime.now():%Y%m%d-%H%M%S}.json")
    mu = threading.Lock()
    rows: dict = {}

    def one(item):
        uid, task = item
        d.log(f"[{uid}] start ({a.adapter})")
        row = d.run_unit(uid, task)
        with mu:
            rows[uid] = row
            results["tasks"] = [rows[k] for k in sorted(rows)]
            results["summary"]["passed"] = sum(1 for r in rows.values() if r["passed"])
            results["summary"]["failed"] = len(rows) - results["summary"]["passed"]
            results["harness"]["canary_hits"] = sum(len(r["xharness"].get("canary_hits") or [])
                                                    for r in rows.values())
            write_results(path, results)
        x = row["xharness"]
        d.log(f"[{uid}] {'PASS' if row['passed'] else 'FAIL'} turns={row['iterations']}/{row['max_iter']} "
              f"end={x.get('end')} tokens={row['tokens_total']} {row['elapsed_seconds']}s")
        return row

    if a.jobs <= 1:
        for it in units:
            one(it)
    else:
        with cf.ThreadPoolExecutor(max_workers=a.jobs) as ex:
            list(ex.map(one, units))
    write_results(path, results)
    print(f"RESULTS {path}")
    s = results["summary"]
    print(f"passed {s['passed']}/{s['total']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
