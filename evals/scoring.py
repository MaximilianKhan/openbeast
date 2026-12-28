#!/usr/bin/env python3
"""
Scoring + leaderboard for the eval harness.

PRIMARY metric is CAPABILITY (scoring v2, 2026-07-10) — a problem-solving-led
decomposition of the old fused accuracy score:

  PROBLEM_SOLVING   — difficulty-weighted fraction of BASE problems solved in
                      >=1 language. "Can the model crack the problem at all?"

  LANGUAGE_BREADTH  — among solved base problems, difficulty-weighted average
                      fraction of language variants passed. "Can it carry the
                      solution across languages?"

  CAPABILITY        — 0.75 * problem_solving + 0.25 * language_breadth (PRIMARY,
                      the ranking key). Problem-solving-led on purpose. Shown as
                      the SCORE column in the leaderboard readout.

  ACCURACY          — legacy v1 metric: difficulty-weighted pass rate over all
                      variant ENTRIES (weights easy=1, med=1.5, hard=2, each
                      variant = difficulty/variant_count). Retained as a column
                      for continuity; NO LONGER the ranking key.

  SPEED             — avg speed factor on PASSED tasks (0-100);
                      factor = max(0, 1 - elapsed / time_budget)
                      budgets: easy=30s, medium=90s, hard=300s.

  COMPOSITE         — 0.75*accuracy + 0.25*speed (legacy derived column).

Ranking: capability first, then problem_solving, then hard pass count, speed.

── SCORING CHANGELOG ────────────────────────────────────────────────────────
v1 (thru 2026-07-09): ranked by ACCURACY = difficulty-weighted pass rate over
   every language-variant entry. A base problem ported to 6 languages required
   passing all 6 for full credit; solving it in one language earned only 1/6.
   This FUSED two capabilities (problem-solving + language-porting) into one
   number and weighted them equally — so a model that was language-robust but
   solved fewer distinct problems could outrank a stronger problem-solver.
   (Concretely: NVFP4-27B, worst problem-solver / near-best polyglot, ranked
   ABOVE Qwopus on v1 purely on language redundancy.)

v2 (2026-07-10, Max's call): split into PROBLEM_SOLVING + LANGUAGE_BREADTH and
   rank by CAPABILITY = 0.75*solve + 0.25*breadth. Rationale — cracking a problem
   ONCE, in any language, is the scarce capability; porting that working
   solution across languages is an increasingly *automatable* problem (LSP
   feedback loops, MCP language servers, in-context translation). So we reward
   the model for genuinely SOLVING, and treat language breadth as real-but-
   secondary. Difficulty weights (1/1.5/2) and the per-base-task normalization
   are unchanged; singletons and full-6-language solves score identically to
   v1 — only the partial-language cases rebalance toward problem-solving.
   Applies to BOTH v4 and v3.5 rows (both carry variant metadata). Readout
   columns: SOLVE / LANG / SCORE (all %) -> SPD (tok/s) -> TOKENS (total
   prompt+completion) -> WALL -> PASS. The legacy v1 accuracy stays in the entry
   JSON but is no longer a readout column.
   Split started at 0.7/0.3, refined to 0.75/0.25 the same day (Max: weight
   solving a touch harder). Per-tier pass rates dropped from the readout
   2026-07-10 (too dense for an at-a-glance table; still in the JSON breakdown).
──────────────────────────────────────────────────────────────────────────────
"""

import contextlib
import glob
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

EVALS_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(EVALS_DIR, "results")
TASKS_DIR = os.path.join(EVALS_DIR, "tasks")
LEADERBOARD_PATH = os.path.join(EVALS_DIR, "leaderboard.json")

# Cache of task_id -> (category, subcategory) loaded lazily from tasks/*.json
_TASK_META_CACHE: dict | None = None


def _task_meta() -> dict:
    """Lazy-load category/subcategory metadata from evals/tasks/*.json."""
    global _TASK_META_CACHE
    if _TASK_META_CACHE is not None:
        return _TASK_META_CACHE
    meta = {}
    if os.path.isdir(TASKS_DIR):
        for fn in os.listdir(TASKS_DIR):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(TASKS_DIR, fn)) as f:
                    d = json.load(f)
                tid = d.get("id")
                if tid:
                    meta[tid] = (d.get("category"), d.get("subcategory"))
            except Exception:
                pass
    _TASK_META_CACHE = meta
    return meta

DIFFICULTY_WEIGHTS = {"easy": 1, "medium": 1.5, "hard": 2}
TIME_BUDGETS = {"easy": 30, "medium": 90, "hard": 300}

ACCURACY_WEIGHT = 0.75
SPEED_WEIGHT = 0.25

# Scoring v2 (2026-07-10): capability = SOLVE_WEIGHT*problem_solving
# + LANG_WEIGHT*language_breadth. Problem-solving-led (0.75/0.25 as of the
# 2026-07-10 refinement). See the scoring changelog in the module docstring.
SOLVE_WEIGHT = 0.75
LANG_WEIGHT = 0.25
SCORING_VERSION = "v2-solve-breadth"

# SPD column = TRUE sustained decode tok/s (token-weighted from the server log's
# print_timing), NOT completion/wall — the latter is dominated by tool-execution
# and prefill (a 315 tok/s model can read as "95"). See decode_from_server_log.
#
# Models run BEFORE in-suite decode logging was added (2026-07-08) have no server
# log, so their sustained decode is ESTIMATED from isolated decode benchmarks
# (fixed-prompt, at the same serve config) — real measurements, shown with a
# leading '~'. Re-running any of them with logging replaces the estimate with a
# measured value automatically. (Extrapolating from the logged runs was rejected:
# the decode/effective ratio is not transferable — 1.36 for the dense 27B vs 3.32
# for the MoE 35B — so it would overstate faster models.)
# Fallback estimates for slugs with no server log at all. Currently EMPTY: the
# timestamp-matched log lookup (decode_from_server_log) finds a real log for
# every v4 run — including the 2026-07-08 runs, whose logs are named by the
# server's registry slug, not the results' name-slug. A model with genuinely no
# log shows "—" (honest unknown) rather than a hardcoded guess.
DECODE_ESTIMATES: dict[str, float] = {}


def _parse_log_ts(s: str):
    """Parse a YYYYMMDD-HHMMSS (or ISO) timestamp to datetime, else None."""
    digits = re.sub(r"\D", "", s or "")[:14]
    if len(digits) != 14:
        return None
    try:
        return datetime.strptime(digits, "%Y%m%d%H%M%S")
    except ValueError:
        return None


def decode_from_server_log(run_ts: str | None) -> float | None:
    """Token-weighted sustained decode tok/s from THIS run's tee'd server log.

    Matched by TIMESTAMP, not slug: the log is written as
    `server-<slug>-<ts>.log` a few seconds BEFORE the results file, and the
    server's registry slug differs from the results' name-derived slug (e.g.
    `qwen-35b-a3b` vs `qwen-35b-a3b-moe-q4-k-m`), so a slug glob misses it. We
    take the server log whose timestamp is the latest that is <= the run
    timestamp and within a 10-minute window (runs are hours apart, so this is
    unambiguous). Returns None if none (pre-2026-07-08 runs have no log)."""
    rdt = _parse_log_ts(run_ts)
    if rdt is None:
        return None
    best = None  # (log_datetime, path)
    for p in glob.glob(os.path.join(RESULTS_DIR, "server-*.log")):
        m = re.search(r"-(\d{8}-\d{6})\.log$", p)
        if not m:
            continue
        ldt = _parse_log_ts(m.group(1))
        if ldt is None:
            continue
        gap = (rdt - ldt).total_seconds()
        if 0 <= gap <= 600 and (best is None or ldt > best[0]):
            best = (ldt, p)
    if best is None:
        return None
    tok = tim = 0.0
    for line in open(best[1], errors="ignore"):
        if "print_timing" not in line or "prompt eval time" in line:
            continue
        m = re.search(r"eval time =\s+([\d.]+) ms /\s+(\d+) tokens", line)
        if m:
            tim += float(m.group(1))
            tok += int(m.group(2))
    return round(tok / (tim / 1000), 1) if tim else None


def _entry_weight(t: dict) -> float:
    """Difficulty weight for a single task or variant entry. Variants
    fractionally split their base task's weight: weight = DIFFICULTY_WEIGHTS[diff]
    / variant_count. Legacy entries with no variant_count default to 1, so the
    math is unchanged for the existing 144 single-variant tasks."""
    diff = t.get("difficulty", "medium")
    # Unknown difficulty falls back to the medium weight (1.5). The old
    # fallback of 3 made a mislabeled task count HEAVIER than hard=2, which
    # silently skewed accuracy.
    base = DIFFICULTY_WEIGHTS.get(diff, 1.5)
    vc = t.get("variant_count") or 1
    return base / max(1, vc)


def compute_accuracy(tasks: list[dict]) -> tuple[float, dict]:
    """Returns (score 0-100, per-difficulty breakdown)."""
    earned = 0
    total = 0
    by_diff = defaultdict(lambda: {"earned": 0, "total": 0, "passed": 0, "count": 0})
    for t in tasks:
        diff = t.get("difficulty", "medium")
        w = _entry_weight(t)
        passed = bool(t.get("passed"))
        total += w
        by_diff[diff]["total"] += w
        by_diff[diff]["count"] += 1
        if passed:
            earned += w
            by_diff[diff]["earned"] += w
            by_diff[diff]["passed"] += 1
    score = (earned / total * 100) if total > 0 else 0.0
    return round(score, 2), dict(by_diff)


def _pass_prob(v) -> float:
    """A unit's outcome as a pass probability: a float in [0, 1] as itself
    (an imputed outcome), anything else by its truth (bool, 0/1, None)."""
    if isinstance(v, float):
        if not 0.0 <= v <= 1.0:
            raise ValueError(f"a fractional outcome must lie in [0, 1], not {v!r}")
        return v
    return 1.0 if v else 0.0


def compute_solve_breadth(tasks: list[dict], lang_multi_only: bool = False
                          ) -> tuple[float, float, float]:
    """Scoring v2 — two-axis capability decomposition. Returns
    (problem_solving, language_breadth, capability), all 0-100.

    Base problems are grouped by `base_id` (a singleton's base_id is its own id,
    giving a group of one). For a base problem of difficulty weight d with k
    language variants of which p passed:

      PROBLEM_SOLVING — d counts toward the earned total iff p >= 1 (solved in
                        at least one language). Difficulty-weighted.
      LANGUAGE_BREADTH — among base problems with p >= 1, earns d * (p / k):
                        the difficulty-weighted fraction of languages covered.

      CAPABILITY = SOLVE_WEIGHT * problem_solving + LANG_WEIGHT * language_breadth

    Singletons (k=1) and full-6-language solves score identically to the v1
    accuracy metric; only partial-language cases rebalance toward solving.

    lang_multi_only (v5, brief §6.6): LANGUAGE_BREADTH is taken over
    multi-language bases only (k > 1). Under v4 a solved singleton earned
    LANG = 100 by construction, so a suite with many singletons read as
    "language-broad" for solving Python tasks. Since 2026-12-21 (Max) v5
    LANG is over EVERY multi-language base, an unsolved one earning 0:
    before, LANG averaged only over solved bases, so a first, partial solve
    lowered it and SCORE was not monotonic in passes (108 cases on the board
    of 2026-12-14). The v4 path (lang_multi_only False) is unchanged.

    A FLOAT `passed` strictly between 0 and 1 (v5 path only) is a pass
    probability: the expected SCORE of a run whose unit passes with that
    probability, the units independent. LANG earns d * (sum of q) / k (linear),
    SOLVE earns d * (1 - prod(1 - q)) (P at least one port passes). Used by
    v5_board's 5-seed average SCORE for a seed with no valid outcome on a unit,
    imputed at the unit's pass rate. A bool or 0/1 outcome gives exactly the
    old figures.
    """
    by_base: dict = defaultdict(list)
    for t in tasks:
        by_base[t.get("base_id") or t.get("id")].append(t)

    solve_earned = solve_total = 0.0
    lang_earned = lang_total = 0.0
    for ents in by_base.values():
        d = DIFFICULTY_WEIGHTS.get(ents[0].get("difficulty", "medium"), 1.5)
        # variant_count is the declared number of language ports; fall back to
        # the number of entries present so a partial run still divides sanely.
        k = ents[0].get("variant_count") or len(ents)
        q = [_pass_prob(x.get("passed")) for x in ents]
        if not lang_multi_only and any(0 < x < 1 for x in q):
            raise ValueError("a fractional outcome is only defined on the v5 path (lang_multi_only)")
        p = sum(q)                      # the number of passes (expected, when fractional)
        miss = 1.0
        for x in q:
            miss *= 1 - x
        solve_total += d
        if p > 0:
            solve_earned += d * (1 - miss)
        if lang_multi_only:
            # v5 (Max 2026-12-21): every multi-language base counts, an
            # unsolved one at 0, so one more pass can never lower LANG.
            if k > 1:
                lang_total += d
                lang_earned += d * (p / k)
        elif p >= 1:
            lang_total += d
            lang_earned += d * (p / max(1, k))

    solve = (solve_earned / solve_total * 100) if solve_total else 0.0
    lang = (lang_earned / lang_total * 100) if lang_total else 0.0
    capability = SOLVE_WEIGHT * solve + LANG_WEIGHT * lang
    return round(solve, 2), round(lang, 2), round(capability, 2)


def suite_unit_meta() -> dict:
    """Effective unit id -> {difficulty, base_id, variant_count}, flattened
    from evals/tasks/*.json the same way run_eval.load_tasks does. Used to
    synthesize imputed rows for pinned fast-suite scoring — deliberately
    reads task SPECS, not results, so it works anywhere the repo checks out."""
    meta: dict = {}
    for fn in sorted(os.listdir(TASKS_DIR)):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(TASKS_DIR, fn)) as f:
                d = json.load(f)
        except Exception:
            continue
        base_id = d.get("id")
        if not base_id:
            continue
        diff = d.get("difficulty", "medium")
        variants = d.get("variants")
        if not variants:
            meta[base_id] = {"difficulty": diff, "base_id": None, "variant_count": 1}
            continue
        for v in variants:
            meta[f"{base_id}_{v['id']}"] = {
                "difficulty": v.get("difficulty", diff),
                "base_id": base_id,
                "variant_count": len(variants),
            }
    return meta


def impute_suite_tasks(measured: list[dict], suite: dict) -> list[dict]:
    """Reconstruct a full-suite task list from a pinned fast-suite run.

    Measured rows pass through untouched; every unit in the pin's
    assumed_passed / assumed_failed lists is synthesized from the task specs
    with that outcome and marked "imputed": True. For any model whose real
    outcomes match the assumptions (i.e. in-family — the tripwires exist to
    catch the alternative), compute_solve_breadth on the reconstruction is
    EXACTLY the full-291 capability score, on the leaderboard's scale.
    Verified as an identity on all reference runs by make_fast_suite.py."""
    meta = suite_unit_meta()
    have = {t["id"] for t in measured}
    out = list(measured)
    for outcome, ids in (("assumed_passed", suite.get("assumed_passed", [])),
                         ("assumed_failed", suite.get("assumed_failed", []))):
        for uid in ids:
            if uid in have:
                continue  # actually measured — real data beats assumption
            m = meta.get(uid)
            if m is None:
                raise ValueError(f"suite pin unit {uid!r} not found in evals/tasks/ "
                                 f"— pin and task specs have drifted; regenerate the pin")
            out.append({"id": uid, "base_id": m["base_id"],
                        "variant_count": m["variant_count"],
                        "difficulty": m["difficulty"],
                        "passed": outcome == "assumed_passed",
                        "imputed": True})
    return out


def compute_category_breakdown(tasks: list[dict]) -> dict:
    """Per-category accuracy + speed. Returns {category: {accuracy, speed, count, passed, subcats}}."""
    by_cat = defaultdict(lambda: {
        "earned": 0.0, "total": 0.0, "passed": 0, "count": 0,
        "speed_factors": [], "subcats": defaultdict(lambda: {"passed": 0, "count": 0}),
    })
    meta = _task_meta()
    for t in tasks:
        cat = t.get("category")
        sub = t.get("subcategory")
        if cat is None or sub is None:
            # For variant entries, look up by base_id since /tasks/*.json carries the base meta
            lookup_id = t.get("base_id") or t.get("id")
            m_cat, m_sub = meta.get(lookup_id, (None, None))
            cat = cat or m_cat or "Uncategorized"
            sub = sub or m_sub or "—"
        diff = t.get("difficulty", "medium")
        w = _entry_weight(t)
        budget = TIME_BUDGETS.get(diff, 90)
        passed = bool(t.get("passed"))
        bucket = by_cat[cat]
        bucket["total"] += w
        bucket["count"] += 1
        bucket["subcats"][sub]["count"] += 1
        if passed:
            bucket["earned"] += w
            bucket["passed"] += 1
            bucket["subcats"][sub]["passed"] += 1
            elapsed = t.get("elapsed_seconds", budget)
            bucket["speed_factors"].append(max(0.0, 1.0 - elapsed / budget))
    out = {}
    for cat, b in by_cat.items():
        accuracy = (b["earned"] / b["total"] * 100) if b["total"] > 0 else 0.0
        speed = (sum(b["speed_factors"]) / len(b["speed_factors"]) * 100) if b["speed_factors"] else 0.0
        out[cat] = {
            "accuracy": round(accuracy, 2),
            "speed": round(speed, 2),
            "passed": b["passed"],
            "count": b["count"],
            "subcategories": {
                sub: {"passed": s["passed"], "count": s["count"]}
                for sub, s in sorted(b["subcats"].items())
            },
        }
    return out


def compute_language_breakdown(tasks: list[dict]) -> dict:
    """Per-language accuracy + speed across variant entries.

    Returns {language: {accuracy, speed, passed, count}}. Tasks with no
    `language` field (legacy single-variant Python tasks) are bucketed under
    "python" for cleaner UX. If the result file has no variants at all, the
    only key is "python".
    """
    by_lang = defaultdict(lambda: {
        "earned": 0.0, "total": 0.0, "passed": 0, "count": 0,
        "speed_factors": [],
    })
    for t in tasks:
        lang = t.get("language") or "python"
        diff = t.get("difficulty", "medium")
        w = _entry_weight(t)
        budget = TIME_BUDGETS.get(diff, 90)
        passed = bool(t.get("passed"))
        bucket = by_lang[lang]
        bucket["total"] += w
        bucket["count"] += 1
        if passed:
            bucket["earned"] += w
            bucket["passed"] += 1
            elapsed = t.get("elapsed_seconds", budget)
            bucket["speed_factors"].append(max(0.0, 1.0 - elapsed / budget))
    out = {}
    for lang, b in by_lang.items():
        accuracy = (b["earned"] / b["total"] * 100) if b["total"] > 0 else 0.0
        speed = (sum(b["speed_factors"]) / len(b["speed_factors"]) * 100) if b["speed_factors"] else 0.0
        out[lang] = {
            "accuracy": round(accuracy, 2),
            "speed": round(speed, 2),
            "passed": b["passed"],
            "count": b["count"],
        }
    return out


def compute_speed(tasks: list[dict]) -> float:
    """Average speed factor over passed tasks, scaled 0-100. Failed tasks are
    excluded — they're already counted in correctness."""
    factors = []
    for t in tasks:
        if not t.get("passed"):
            continue
        diff = t.get("difficulty", "medium")
        budget = TIME_BUDGETS.get(diff, 90)
        elapsed = t.get("elapsed_seconds", budget)
        factor = max(0.0, 1.0 - elapsed / budget)
        factors.append(factor)
    if not factors:
        return 0.0
    return round(sum(factors) / len(factors) * 100, 2)


def compute_composite(accuracy: float, speed: float) -> float:
    return round(ACCURACY_WEIGHT * accuracy + SPEED_WEIGHT * speed, 2)


def current_suite_version() -> str:
    """The suite version this checkout runs (from evals/SUITE_VERSION)."""
    try:
        with open(os.path.join(EVALS_DIR, "SUITE_VERSION")) as f:
            return f.read().strip() or "unknown"
    except OSError:
        return "unknown"


def _manifest_scored_units(name: str) -> int | None:
    """Scored units of the manifest evals/suites/<name>.json (None if absent)."""
    try:
        with open(os.path.join(EVALS_DIR, "suites", f"{name}.json")) as f:
            units = json.load(f).get("units") or []
    except (OSError, ValueError):
        return None
    return sum(1 for u in units if isinstance(u, dict)
               and u.get("role", "scored") == "scored") or None


# Expected effective-unit counts per suite version. Entries whose suite has
# no expected count here (legacy runs) are treated as full.
# v5 counts SCORED units only (role "probe" never scores) and is read from
# the manifest, so the partial-run guard cannot drift from the shipped set.
SUITE_EXPECTED_UNITS = {"v4": 291, "v3.5": 323}
if _manifest_scored_units("v5"):
    SUITE_EXPECTED_UNITS["v5"] = _manifest_scored_units("v5")
# Suites scored under the v4-era rules (LANG over every base, imputation
# allowed). Anything newer gets the v5 rules.
V4_ERA_SUITES = frozenset({"v4", "v3.5", "legacy", "unknown"})
# Row reasons that are not outcomes at all: the unit was never attempted
# because the profile's deadline hit first (evals/profile.py --budget-h).
# Never scored as a failure: dropped from every score, counted separately.
# not_in_arm: the unit is outside the arm this file measured (run_eval
# NOT_IN_ARM); it is not an outcome either, and is counted on its own.
NOT_SCORED_REASONS = frozenset({"budget_skip", "not_in_arm"})


def expected_units(suite_version: str | None) -> int | None:
    """Scored-unit count a full run of this suite covers (None = unknown)."""
    return SUITE_EXPECTED_UNITS.get(suite_version or "")


def is_v4_era(suite_version: str | None) -> bool:
    return (suite_version or "unknown") in V4_ERA_SUITES


def imputation_allowed(suite_version: str | None, arm: str | None = None) -> bool:
    """Fast-suite imputation (impute_suite_tasks) is RETIRED for v5 and for
    every arm (brief §6.4): v5 has no assumed units; the leave-one-out error
    of the v4 pin read high by +0.87 mean / +2.04 worst; and assumed
    outcomes come from UNTREATED reference runs, so imputing a treatment arm
    mixes two experiments."""
    return is_v4_era(suite_version) and not arm


def _suite_version(results: dict) -> str:
    """Suite version for a run. Prefer the recorded field (new runs write it);
    otherwise infer from the effective-unit count so `--rebuild` from older
    result files (which predate the field) still tags rows correctly instead
    of flipping everything to 'unknown'. The count is looked up in
    SUITE_EXPECTED_UNITS (291 = v4, 323 = v3.5). v5 rows always record the
    field, so v5 is never inferred."""
    sv = results.get("suite_version")
    if sv:
        return sv
    total = (results.get("summary") or {}).get("total")
    by_count = {n: v for v, n in SUITE_EXPECTED_UNITS.items() if is_v4_era(v)}
    if total in by_count:
        return by_count[total]
    return "legacy" if total else "unknown"


def scored_rows(tasks: list[dict]) -> list[dict]:
    """The rows a score is computed over: probe units (role "probe") and
    never-attempted units (budget_skip, not_in_arm) are excluded."""
    return [t for t in tasks if t.get("role", "scored") != "probe"
            and t.get("reason") not in NOT_SCORED_REASONS]


def compute_category_balanced(tasks: list[dict], lang_multi_only: bool = True) -> float | None:
    """Secondary readout (brief §6.6): the mean over categories of each
    category's own CAPABILITY. Never the ranking key — a 2-base category
    (Performance) is too noisy to weigh as much as a 7-base one."""
    meta = _task_meta()
    by_cat: dict = defaultdict(list)
    for t in tasks:
        cat = t.get("category") or (meta.get(t.get("base_id") or t.get("id")) or (None,))[0]
        by_cat[cat or "(uncategorized)"].append(t)
    if not by_cat:
        return None
    caps = [compute_solve_breadth(rows, lang_multi_only=lang_multi_only)[2]
            for rows in by_cat.values()]
    return round(sum(caps) / len(caps), 2)


# Row reasons that record an INFRASTRUCTURE outcome, not a model verdict:
# the model never ran (cache miss in --cache-only, dead server, broken
# fixture) or the server / environment failed under it (run_eval's
# server_error / env_error), or the validator ran out of its own time budget
# (validator_timeout; one that repeats for the key is banked as a plain FAIL
# with no reason and stays a model verdict). A run containing any of them
# under-reports the model; it is kept for inspection but never seated on the
# board.
INFRA_REASONS = frozenset({"skipped_cache_miss", "server_unhealthy", "setup_failed",
                           "server_error", "env_error", "low_disk", "interpreter_error",
                           "served_model_changed", "validator_timeout"})
# Row reasons that record a MODEL outcome although the row may carry API
# errors: never infrastructure, always a counted fail. context_overflow: the
# unit ended because the model's session outgrew the context window (Max's
# rule, 2026-11-25, docs/reports/DECISIONS-2026-11-25.md). A run_eval row
# written before the rule says server_error; evals/boards/v5/overflow.json
# records which of those were overflows, and the board and ablation.py
# relabel them context_overflow. Disjoint from INFRA_REASONS (tested).
MODEL_LOSS_REASONS = frozenset({"context_overflow"})


def ineligibility_reasons(results: dict) -> list[str]:
    """Why a results file must not become a leaderboard row ([] = eligible).

    The board holds serving reality: sampled decode, no harness assists,
    every unit a real model verdict. --greedy, --packs, beast-assist
    diagnostics and --escalate arms were all documented as
    "leaderboard-ineligible experiment rows", but nothing enforced it — the
    newest full-suite experiment run replaced the model's baseline row on
    the next update or `--rebuild`."""
    reasons = []
    # A --cache-only replay has no live host (gpu/server null): seated, it
    # became a second "unknown-host" row for the model with a SPD read from
    # whatever server log matched the replay's timestamp. Rescoring banked
    # runs is `scoring.py --rebuild`. Legacy replays predate the flag but
    # are the only files with gpu, engine AND server all null (a live run
    # always records a dict, {} when nvidia-smi is absent).
    if results.get("cache_only") or (
            "gpu" in results and results.get("gpu") is None
            and results.get("inference_engine") is None and results.get("server") is None):
        reasons.append("cache-only replay (no live host)")
    if results.get("suite_selection"):
        reasons.append(f"fast suite {results['suite_selection']}")
    harness = results.get("harness") or {}
    if harness.get("arm") and harness.get("arm") != harness.get("board_arm", "L0"):
        reasons.append(f"arm {harness['arm']}")
    skipped = sum(1 for t in results.get("tasks", []) if t.get("reason") == "budget_skip")
    if skipped:
        reasons.append(f"budget-skipped units ({skipped})")
    if harness.get("greedy"):
        reasons.append("greedy decode")
    if harness.get("diagnostics"):
        reasons.append("beast-assist diagnostics")
    if harness.get("packs"):
        reasons.append("awareness packs")
    if harness.get("escalate") or harness.get("escalate_component"):
        reasons.append("escalation cards")
    infra: dict[str, int] = defaultdict(int)
    for t in results.get("tasks", []):
        if t.get("reason") in INFRA_REASONS:
            infra[t["reason"]] += 1
    if infra:
        reasons.append("infrastructure rows (" + ", ".join(
            f"{n} {r}" for r, n in sorted(infra.items())) + ")")
    return reasons


# What a board row must record for its number to be comparable with another
# row's: (entry key, label). The task set is frozen and guarded by the gate; the
# harness, the engine and the serve regime are not.
PROVENANCE_FIELDS = (("openbeast_commit", "repo commit"), ("engine_build", "engine build"),
                     ("reasoning_budget", "reasoning budget"), ("jobs", "jobs"))


def portable_engine(eng: dict | None, server: dict | None = None) -> dict:
    """The inference_engine a score entry records: never an absolute path,
    and never the llama.cpp default for a run another engine served.

    Old results files hold the harness host's llama-server as an absolute
    path (the account name of whoever ran the eval: reviews U029-9, X02-1),
    so a --rebuild from them would write it back into leaderboard.json; the
    path is cut to its repo-relative llama.cpp/... part, else its basename.
    Before engines were read from /v1/models every header said llama.cpp
    with no build; when such a header has neither a build nor a source and
    the run's server.engine names another engine, that engine is the
    truth (review U035-5)."""
    out = dict(eng or {})
    b = out.get("binary")
    if isinstance(b, str) and (b.startswith("/") or b.startswith("~")):
        i = b.rfind("llama.cpp/")
        out["binary"] = b[i:] if i >= 0 else os.path.basename(b)
    se = (server or {}).get("engine")
    if (se and out.get("name") == "llama.cpp" and se not in ("llama.cpp", "llamacpp")
            and out.get("build") in (None, "") and not out.get("source")):
        out = {"name": se, "source": "server.engine (the header named the llama.cpp default)"}
    return out


def run_provenance(results: dict) -> dict:
    """The regime a results file was measured under, as far as it recorded
    one: the OpenBeast commit (the agent harness), the llama.cpp build, the
    server's --reasoning-budget and the --jobs concurrency, plus the eval
    era hash for runs new enough to stamp it. Absent fields are omitted —
    the seven July 2026 v4 rows carry an engine build and nothing else."""
    rt = results.get("runtime") or {}
    eng = results.get("inference_engine") or {}
    server = results.get("server") or {}
    out: dict = {}
    if rt.get("openbeast_commit"):
        out["openbeast_commit"] = rt["openbeast_commit"]
        if rt.get("openbeast_dirty") is not None:
            out["openbeast_dirty"] = bool(rt["openbeast_dirty"])
    if eng.get("build") not in (None, ""):
        out["engine_build"] = str(eng["build"])
    if server.get("reasoning_budget") not in (None, ""):
        out["reasoning_budget"] = str(server["reasoning_budget"])
    elif server.get("cmdline"):
        # The server was read and carried no flag: llama-server's default.
        out["reasoning_budget"] = "default"
    if results.get("jobs") is not None:
        out["jobs"] = results["jobs"]
    era = (results.get("harness") or {}).get("era")
    if era:
        out["era"] = era
    return out


PROVENANCE_LEGEND = ("† = the row does not record its regime.  ‡ = it records one that differs "
                     "from row 1's.  Either way the row was not shown to be measured "
                     "like-for-like with row 1: read small SCORE gaps accordingly.")


def provenance_notes(rows: list[dict]) -> list[tuple[int, str, str]]:
    """Footnotes for a ranked partition: (rank, marks, text) per row that
    needs one. `†` = the row does not record a PROVENANCE_FIELDS item, so
    nothing can show it was measured like the others. `‡` = it records a
    regime that differs from row 1's (engine build, reasoning budget, jobs,
    and the harness: the era hash where both rows have it, else the repo
    commit), including a field it records and row 1 does not — an
    unrecorded regime cannot be assumed to be the same one.

    Purely a readout: no row is re-ranked or dropped."""
    if not rows:
        return []
    top = rows[0].get("provenance") or {}
    notes = []
    for i, e in enumerate(rows, 1):
        if "provenance" not in e:
            # Scored before entries carried it: unknown, not "unrecorded".
            notes.append((i, "†", "entry predates the provenance field — "
                                  "run `python3 evals/scoring.py --rebuild` where the runs are"))
            continue
        prov = e["provenance"] or {}
        marks, parts = "", []
        missing = [label for key, label in PROVENANCE_FIELDS if key not in prov]
        if missing:
            marks += "†"
            parts.append("no " + ", ".join(missing) + " recorded")
        if prov.get("openbeast_dirty"):
            parts.append("uncommitted changes in the repo at run time")
        diffs = []
        if i > 1:
            harness_key = ("era" if "era" in prov and "era" in top else "openbeast_commit")
            for key, label in (("engine_build", "engine build"),
                               ("reasoning_budget", "reasoning budget"), ("jobs", "jobs"),
                               (harness_key, "era" if harness_key == "era" else "repo commit")):
                if key in prov and prov[key] != top.get(key):
                    diffs.append(f"{label} {str(prov[key])[:9]} "
                                 f"(row 1: {str(top.get(key, 'unrecorded'))[:10]})")
        if diffs:
            marks += "‡"
            parts.append("; ".join(diffs))
        if parts:
            notes.append((i, marks, "; ".join(parts)))
    return notes


def manifest_variant_counts(suite_version: str | None) -> dict:
    """{unit id: scored units of its base} from evals/suites/<suite>.json, the
    count evals/v5_board.py divides LANG by. {} when the suite has no manifest."""
    try:
        with open(os.path.join(EVALS_DIR, "suites", f"{suite_version}.json")) as f:
            units = json.load(f).get("units") or []
    except (OSError, ValueError):
        return {}
    scored = [u for u in units if isinstance(u, dict) and u.get("role", "scored") == "scored"
              and u.get("id") is not None]
    from suite_manifest import unit_task as base   # the fallback resolve_units uses
    per_base: dict = defaultdict(int)
    for u in scored:
        per_base[base(u)] += 1
    return {u["id"]: per_base[base(u)] for u in scored}


def manifest_suite(suite_version: str | None) -> bool:
    """True for a suite scored under the v5 rules whose manifest sits in
    evals/suites/: its board of record is evals/v5_board.py
    (evals/boards/<suite>/board.json), never leaderboard.json."""
    return not is_v4_era(suite_version) and bool(manifest_variant_counts(suite_version))


def with_manifest_counts(rows: list[dict], suite_version: str | None) -> tuple[list[dict], list[str]]:
    """rows with each unit's variant_count taken from the suite manifest, and
    the sorted ids whose recorded count differed. A row carries the TASK's
    count (run_eval: 6 for bases 158 and 159) while the v5 manifest scores 5
    of those variants; evals/v5_board.py divides LANG by the manifest's, so
    score_run must too. The identity for a v4-era suite or one with no
    manifest."""
    if is_v4_era(suite_version):
        return rows, []
    counts = manifest_variant_counts(suite_version)
    if not counts:
        return rows, []
    differ = sorted(t["id"] for t in rows if t.get("id") in counts
                    and (t.get("variant_count") or 1) != counts[t["id"]])
    return ([{**t, "variant_count": counts[t["id"]]} if t.get("id") in counts else t
             for t in rows], differ)


def v5_score_note(results: dict) -> dict | None:
    """For a results file of a manifest suite (v5): what `--score` prints next
    to the entry, or None for a v4-era file or a suite with no manifest.
    `differ` lists the rows whose recorded variant count is not the
    manifest's (run_eval stamps the task's: 6 for bases 158 and 159, where v5
    scores 5). score_run rescores them with the manifest's count, as
    evals/v5_board.py does (before 2026-12-25 it did not: 84.02 against the
    board's 85.13 for DS-T). Nothing here changes a score."""
    sv = _suite_version(results)
    if not manifest_suite(sv):
        return None
    rows = scored_rows(results.get("tasks", []))
    _, differ = with_manifest_counts(rows, sv)
    return {"suite_version": sv, "rows": len(rows), "differ": differ}


def killed_units(tasks: list[dict]) -> int:
    """Units whose agent did not exit on its own: the harness wall timeout
    (agent_exit_code -1) or a signal (-9, -15). They are the one non-verdict
    class that seats on the board: pass/fail is whatever the files left
    behind validate to, run_eval records their tokens as 0 (so TOKENS and
    the tok/s averages understate), and they are never cached, so every
    relaunch re-rolls exactly these units while banked FAILs stay fixed.
    The 9 seated v4 rows held 16 of them on 2026-10-09 (15 wall timeouts,
    one SIGKILL)."""
    return sum(1 for t in tasks if (t.get("agent_exit_code") or 0) < 0)


def score_run(results: dict) -> dict:
    """Compute scores for a single eval run. Returns dict suitable for the
    leaderboard."""
    sv = _suite_version(results)
    all_rows = results.get("tasks", [])
    # v5: probes, budget-skipped units and units outside the file's arm are
    # not outcomes of the scored suite. v4-era rows have none of them, so
    # this is the identity for them.
    tasks = scored_rows(all_rows)
    # v5: LANG divides by the manifest's variant count, not the task file's,
    # so this reading matches evals/v5_board.py (the identity for v4 rows).
    tasks, _ = with_manifest_counts(tasks, sv)
    accuracy, breakdown = compute_accuracy(tasks)
    multi_only = not is_v4_era(sv)
    problem_solving, language_breadth, capability = compute_solve_breadth(
        tasks, lang_multi_only=multi_only)
    speed = compute_speed(tasks)
    composite = compute_composite(accuracy, speed)
    by_category = compute_category_breakdown(tasks)
    by_language = compute_language_breakdown(tasks)

    passed = sum(1 for t in tasks if t.get("passed"))
    hard_passed = sum(1 for t in tasks if t.get("passed") and t.get("difficulty") == "hard")
    elapsed_total = sum(t.get("elapsed_seconds", 0) for t in tasks)

    # Sustained decode tok/s (SPD column). Preference: value already in results
    # (a future harness could inject it) -> parse the tee'd server log ->
    # isolated-benchmark estimate for pre-logging runs (marked with ~).
    slug = results.get("model_slug", "unknown")
    decode = results.get("decode_toks_per_sec")
    if decode is None:
        decode = decode_from_server_log(results.get("timestamp"))
    decode_estimated = False
    if decode is None and slug in DECODE_ESTIMATES:
        decode = DECODE_ESTIMATES[slug]
        decode_estimated = True
    tokens_total = sum(t.get("tokens_total", 0) for t in tasks)
    tokens_prompt = sum(t.get("tokens_prompt", 0) for t in tasks)
    tokens_completion = sum(t.get("tokens_completion", 0) for t in tasks)

    return {
        "model": results.get("model", "unknown"),
        "model_slug": results.get("model_slug", "unknown"),
        "timestamp": results.get("timestamp"),
        "suite_version": sv,
        # `or {}` (not .get default): a cache-only result file may store an
        # explicit null, and .get returns that None instead of the default.
        "gpu": results.get("gpu") or {},
        "inference_engine": portable_engine(results.get("inference_engine"), results.get("server")),
        "runtime": results.get("runtime") or {},
        # The regime the row was measured under; format_leaderboard
        # footnotes rows that lack it or differ from row 1 (provenance_notes).
        "provenance": run_provenance(results),
        "scoring_version": SCORING_VERSION,
        # v2 primary metric + its two axes
        "capability": capability,
        "problem_solving": problem_solving,
        "language_breadth": language_breadth,
        # v1 legacy metric, retained as a column (no longer the ranking key)
        "accuracy": accuracy,
        "speed": speed,
        # SPD column: TRUE sustained decode tok/s (server-log measured, or ~
        # isolated estimate). decode_toks_per_sec=None -> shown as "—".
        "decode_toks_per_sec": decode,
        "decode_estimated": decode_estimated,
        # effective throughput (completion / wall) — kept for reference only; it
        # conflates decode with tool-exec/prefill, so it is NOT the SPD column.
        "toks_per_sec": round(tokens_completion / elapsed_total, 1) if elapsed_total else 0.0,
        "composite": composite,
        "tasks_total": len(tasks),
        "tasks_passed": passed,
        "tasks_hard_passed": hard_passed,
        "elapsed_total_seconds": round(elapsed_total, 1),
        "tokens_total": tokens_total,
        # EFF column: pooled tok/s (est.) over all units, tokens_total /
        # elapsed_total_seconds, v4 entries only. The v4 board keeps no per-unit
        # rows, so it has no per-question distribution (SD N/A); v5's generated
        # tok/s per solved question, median (IQR), is evals/v5_board.py's efficiency_stats; v3.5 and
        # older rows are skipped (—).
        "efficiency_tps_pooled": (round(tokens_total / elapsed_total, 1)
                                  if elapsed_total and sv == POOLED_EFFICIENCY_SUITE else None),
        "tokens_prompt": tokens_prompt,
        "tokens_completion": tokens_completion,
        # T/O column: units whose agent was killed (see killed_units).
        "killed_units": killed_units(tasks),
        "breakdown": breakdown,
        "by_category": by_category,
        "by_language": by_language,
        # update_leaderboard / --rebuild refuse a row with reasons here.
        "ineligible_reasons": ineligibility_reasons(results),
        **({"arm": (results.get("harness") or {}).get("arm"),
            "probe_units": sum(1 for t in all_rows if t.get("role") == "probe"),
            "budget_skipped": sum(1 for t in all_rows
                                  if t.get("reason") == "budget_skip"),
            "not_in_arm": sum(1 for t in all_rows
                              if t.get("reason") == "not_in_arm"),
            "capability_category_balanced": compute_category_balanced(tasks),
            "lang_scope": "multi-language bases (k>1)"}
           if multi_only else {}),
    }


def rank_key(entry: dict) -> tuple:
    """Sort key for leaderboard (descending). CAPABILITY is PRIMARY (v2:
    0.75*problem_solving + 0.25*language_breadth). Legacy rows scored before v2
    have no `capability`/`problem_solving`; they fall back to `accuracy` (a
    comparable 0-100 scale) so mixed boards still sort sanely. Tie-breakers:
    problem_solving, hard pass count, then speed (higher = better)."""
    return (
        -entry.get("capability", entry.get("accuracy", 0)),
        -entry.get("problem_solving", entry.get("accuracy", 0)),
        -entry.get("tasks_hard_passed", 0),
        -entry.get("speed", 0),
    )


def entry_host_id(entry: dict) -> str:
    """Return the host_id of an entry. Falls back to `gpu.name` for legacy
    entries that predate multi-host support, or 'unknown-host' if no GPU
    info."""
    gpu = entry.get("gpu") or {}  # `or {}`: tolerate an explicit null
    return gpu.get("host_id") or gpu.get("name") or "unknown-host"


def entry_dedup_key(entry: dict) -> tuple:
    """The (host_id, model_slug, suite_version) triple used to deduplicate
    leaderboard entries. Allows the same model to appear once per host and
    suite: a v5 row never replaces the same model's frozen v4 row."""
    return (entry_host_id(entry), entry.get("model_slug", "unknown"),
            entry.get("suite_version") or "unknown")


def load_leaderboard(path: str | None = None) -> list[dict]:
    path = path or LEADERBOARD_PATH          # read at call time, not import time
    if not os.path.exists(path):
        return []
    with open(path) as f:
        data = json.load(f)
    return data.get("entries", []) if isinstance(data, dict) else []


def _atomic_write_json(path: str, payload: dict) -> None:
    """A unique temp file in the same directory, fsynced, then os.replace, so
    a crash or power loss never leaves a torn or empty file and two writers
    never share one temp file (a fixed `path + ".tmp"` let two scorers
    interleave into it)."""
    import tempfile
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=d, prefix=os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(payload, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


@contextlib.contextmanager
def _leaderboard_lock(path: str):
    """An exclusive flock on `path + ".lock"` for a load-modify-write of the
    leaderboard: two scorers finishing together in one checkout (a local and
    a remote sweep, parallel arms) would otherwise both load the old file
    and the later write would drop the other's entry. A no-op where fcntl
    does not exist."""
    try:
        import fcntl
    except ImportError:            # not POSIX: no lock, as before
        yield
        return
    with open(path + ".lock", "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


V5_BOARD_POINTER = ("the board of record for a manifest suite is evals/boards/<suite>/board.json, "
                    "generated by `python3 evals/v5_board.py --write` (docs/RESULTS.md); "
                    "leaderboard.json holds the frozen v4 and v3.5 rows only")


def is_full_suite(entry: dict) -> bool:
    """True if a score entry covers its suite's full task set. Suites with
    no expected count (legacy) are treated as full."""
    expected = SUITE_EXPECTED_UNITS.get(entry.get("suite_version"))
    return expected is None or entry.get("tasks_total") == expected


def update_leaderboard(score_entry: dict, path: str = LEADERBOARD_PATH,
                       force: bool = False) -> list[dict]:
    """Insert or replace the entry for this (host_id, model_slug,
    suite_version). Returns sorted list. Multi-host: results from different
    machines coexist in the same leaderboard, and so do a model's rows on
    different suites.

    Partial-run guard: a v4 entry that doesn't cover the full 291 effective
    units is REFUSED (aborted/smoke runs would otherwise enter with accuracy
    computed over the subset that happened to complete). So is an entry with
    `ineligible_reasons` (experiment arms, infrastructure rows — see
    ineligibility_reasons). Pass force=True to override deliberately.

    A manifest suite (v5) is refused whatever `force` says: its board of
    record is evals/v5_board.py, whose rules (merged repair files,
    exclusions, the overflow ledger, its rank estimate per model) a second record
    here would not follow, so the two could disagree."""
    sv = score_entry.get("suite_version")
    if manifest_suite(sv):
        print(f"NOT RECORDED in leaderboard.json: {score_entry.get('model', '?')} is a {sv} "
              f"run; {V5_BOARD_POINTER}. Its results file stays in evals/results/: "
              f"add it to the board as docs/RESULTS.md describes.")
        return load_leaderboard(path)
    if not force and score_entry.get("ineligible_reasons"):
        print(f"REFUSED leaderboard update for {score_entry.get('model', '?')}: "
              f"leaderboard-ineligible run ({'; '.join(score_entry['ineligible_reasons'])}). "
              f"Existing leaderboard unchanged.")
        return load_leaderboard(path)
    expected = expected_units(score_entry.get("suite_version"))
    if (not force and expected is not None
            and score_entry.get("tasks_total") != expected):
        print(f"REFUSED leaderboard update for {score_entry.get('model', '?')}: "
              f"{score_entry.get('suite_version')} entry covers "
              f"{score_entry.get('tasks_total')} tasks, expected {expected}. "
              f"Partial/aborted runs must not enter the leaderboard "
              f"(use force=True to override). Existing leaderboard unchanged.")
        return load_leaderboard(path)
    # An entry built elsewhere (a test, an old script) gets the same rule as
    # score_results: no absolute engine path in the committed file.
    if isinstance(score_entry.get("inference_engine"), dict):
        score_entry = {**score_entry, "inference_engine": portable_engine(score_entry["inference_engine"])}
    with _leaderboard_lock(path):
        entries = load_leaderboard(path)
        target = entry_dedup_key(score_entry)
        entries = [e for e in entries if entry_dedup_key(e) != target]
        entries.append(score_entry)
        entries.sort(key=rank_key)
        _atomic_write_json(path, {"updated_at": datetime.now().isoformat(), "entries": entries})
    return entries


def _fmt_tokens(n: int) -> str:
    """Compact token count: 12345 → '12K', 1234567 → '1.2M'. '—' if unset."""
    if not n:
        return "—"
    if n < 1000:
        return str(n)
    if n < 1_000_000:
        return f"{n/1000:.0f}K"
    return f"{n/1_000_000:.1f}M"


# The one suite whose leaderboard entries carry the pooled tok/s (est.).
POOLED_EFFICIENCY_SUITE = "v4"


def efficiency_tps_pooled(e: dict) -> float | None:
    """Pooled tok/s (est.) of a leaderboard entry: tokens_total / elapsed_total_seconds,
    over all units, pass or fail. Computed from the stored fields, so entries
    scored before the key existed get it too. One run-level number with no
    per-question spread (SD N/A: the v4 per-unit rows are not kept); it is not
    v5's generated tok/s per solved question, median (IQR) (evals/v5_board.py efficiency_stats).
    v4 entries only: v3.5 and older rows (and v5, which has the per-question
    distribution) return None, shown as —."""
    if str(e.get("suite_version")) != POOLED_EFFICIENCY_SUITE:
        return None
    v = e.get("efficiency_tps_pooled")
    if isinstance(v, (int, float)):
        return float(v)
    t, s = e.get("tokens_total"), e.get("elapsed_total_seconds")
    if isinstance(t, (int, float)) and isinstance(s, (int, float)) and t > 0 and s > 0:
        return round(t / s, 1)
    return None


def _eff(e: dict) -> str:
    v = efficiency_tps_pooled(e)
    return "—" if v is None else f"{int(Decimal(repr(v)).quantize(Decimal(1), rounding=ROUND_HALF_UP)):,}"


# LANG as each era defines it (compute_solve_breadth): v4 and v3.5 over the
# solved bases; v5 (since 2026-12-21) over every multi-language base, an
# unsolved one at 0. leaderboard.json holds v4-era rows only.
LANG_LEGEND_V4 = "LANG (v4, v3.5) = % of language ports passed among solved problems."
LANG_LEGEND_V5 = ("LANG (v5) = % of language ports passed over every multi-language base "
                  "(an unsolved base scores 0).")
LANG_LEGEND_TEXT = LANG_LEGEND_V4 + "  " + LANG_LEGEND_V5


def format_leaderboard(entries: list[dict], show_host: bool = False) -> str:
    """Pretty-print as a table. If show_host is True, include the host column.

    Rows are partitioned by suite version: entries from the CURRENT suite
    (evals/SUITE_VERSION) form the main ranked table; entries from older
    suites follow under a clearly labeled legacy section (their task sets
    differ, so their scores are not comparable to current rows). Within each
    partition, rank_key (capability-primary) ordering applies."""
    if not entries:
        return "(leaderboard is empty)"

    # Column flow (v2): SOLVE (problem-solving) + LANG (language breadth) ->
    # SCORE (capability = 0.75*SOLVE + 0.25*LANG, the ranking key) -> SPD
    # (sustained decode tok/s — server-log measured, or ~estimated for pre-log
    # runs) -> TOKENS (total prompt+completion) -> WALL (total wall-clock) ->
    # PASS -> T/O (units whose agent was killed; see killed_units). SOLVE/
    # LANG/SCORE are percentages (shown with %). The legacy v1 accuracy and
    # per-tier pass rates stay in each entry's JSON.
    if show_host:
        header = f"{'#':>2}  {'HOST':<18}  {'MODEL':<28}  {'SU':>4}  {'SOLVE':>7}  {'LANG':>7}  {'SCORE':>7}  {'SPD':>6}  {'TOKENS':>7}  {'EFF':>6}  {'WALL':>7}  {'PASS':>7}  {'T/O':>3}"
    else:
        header = f"{'#':>2}  {'MODEL':<28}  {'SU':>4}  {'SOLVE':>7}  {'LANG':>7}  {'SCORE':>7}  {'SPD':>6}  {'TOKENS':>7}  {'EFF':>6}  {'WALL':>7}  {'PASS':>7}  {'T/O':>3}"
    sep = "-" * len(header)

    def _f(v):  # format a possibly-missing 0-100 percentage metric (with %)
        return f"{v:.1f}%" if isinstance(v, (int, float)) else "—"

    def _decode(e: dict) -> str:  # sustained decode tok/s ('~' if estimated)
        d = e.get("decode_toks_per_sec")
        if not isinstance(d, (int, float)):
            return "—"
        return f"~{d:.0f}" if e.get("decode_estimated") else f"{d:.0f}"

    def _wall(e: dict) -> str:  # total wall-clock, Hh MMm
        s = e.get("elapsed_total_seconds") or 0
        if not s:
            return "—"
        h, m = divmod(int(s) // 60, 60)
        return f"{h}h{m:02d}m" if h else f"{m}m"

    def _row(i: int, e: dict, marks: str = "") -> str:
        model = e.get("model", "?")[:28]
        suite = str(e.get("suite_version", "?"))[:4]
        solve = _f(e.get("problem_solving"))     # problem-solving
        lang = _f(e.get("language_breadth"))
        score = _f(e.get("capability"))          # end score (v2 primary)
        spd = _decode(e)                         # sustained decode tok/s
        toks = _fmt_tokens(e.get("tokens_total", 0))  # total tokens consumed
        wall = _wall(e)                          # total wall-clock
        passed = f"{e.get('tasks_passed','?')}/{e.get('tasks_total','?')}"
        killed = e.get("killed_units", "?")      # "?": entry predates the field
        if show_host:
            host = entry_host_id(e)[:18]
            return f"{i:>2}  {host:<18}  {model:<28}  {suite:>4}  {solve:>7}  {lang:>7}  {score:>7}  {spd:>6}  {toks:>7}  {_eff(e):>6}  {wall:>7}  {passed:>7}  {killed:>3}  {marks}".rstrip()
        return f"{i:>2}  {model:<28}  {suite:>4}  {solve:>7}  {lang:>7}  {score:>7}  {spd:>6}  {toks:>7}  {_eff(e):>6}  {wall:>7}  {passed:>7}  {killed:>3}  {marks}".rstrip()

    cur = current_suite_version()
    current_rows = sorted((e for e in entries if str(e.get("suite_version")) == cur), key=rank_key)
    legacy_rows = sorted((e for e in entries if str(e.get("suite_version")) != cur), key=rank_key)

    # Provenance footnotes, current suite only (the legacy section is
    # already labelled not comparable). A readout: order and rows unchanged.
    notes = provenance_notes(current_rows)
    marks = {i: m for i, m, _ in notes}
    lines = [header, sep]
    for i, e in enumerate(current_rows, 1):
        lines.append(_row(i, e, marks.get(i, "")))
    if notes:
        lines.append("")
        lines.append(PROVENANCE_LEGEND)
        for i, m, text in notes:
            lines.append(f"  {i:>2} {m:<2} {text}")
    if legacy_rows:
        if current_rows:
            lines.append("")
        lines.append(f"LEGACY SUITES (task sets differ — not comparable to {cur} rows above)")
        lines.append(sep)
        for i, e in enumerate(legacy_rows, 1):
            lines.append(_row(i, e))
    lines.append("")
    if not is_v4_era(cur):
        lines.append(f"The {cur} board is not here: {V5_BOARD_POINTER}.")
    lines.append("SOLVE = % of base problems solved in >=1 language.  " + LANG_LEGEND_TEXT)
    lines.append("SCORE = capability = 0.75*SOLVE + 0.25*LANG (ranking key).  "
                 "SPD = sustained decode tok/s (server-measured; ~ = isolated-benchmark estimate, "
                 "pre-2026-07-08 runs had no decode log).  TOKENS = total prompt+completion.  WALL = total run time.")
    lines.append("EFF = pooled tok/s (est.), v4 rows only (— on v3.5 and older) = TOKENS / the summed per-unit seconds, over all units; "
                 "SD N/A (per-unit rows not kept), so no per-question spread, and not comparable to "
                 "v5's generated tok/s per solved question, median (IQR) (evals/v5_board.py).")
    lines.append("T/O = units whose agent was killed at the wall timeout or by a signal: pass/fail still "
                 "counts, their tokens are recorded as 0 (TOKENS understates), and they are never cached, "
                 "so a relaunch re-rolls them.")
    return "\n".join(lines)


def format_leaderboard_html(entries: list[dict], title: str = "OpenBeast leaderboard") -> str:
    """The leaderboard as ONE self-contained HTML page: inline CSS, no script,
    no external request — so it can be published as a beast-artifact
    (scripts/publish-verdict.sh leaderboard <file>) and opened on a phone.

    Same partition and order as format_leaderboard (current suite ranked by
    rank_key, older suites below under their own heading), same columns. Every
    value is HTML-escaped: model names come from results files on disk."""
    from html import escape

    def pct(v):
        return f"{v:.1f}%" if isinstance(v, (int, float)) else "—"

    def decode(e):
        d = e.get("decode_toks_per_sec")
        if not isinstance(d, (int, float)):
            return "—"
        return f"~{d:.0f}" if e.get("decode_estimated") else f"{d:.0f}"

    def wall(e):
        s = e.get("elapsed_total_seconds") or 0
        if not s:
            return "—"
        h, m = divmod(int(s) // 60, 60)
        return f"{h}h{m:02d}m" if h else f"{m}m"

    cols = ("#", "Host", "Model", "Suite", "Solve", "Lang", "Score",
            "tok/s", "Tokens", "Pooled tok/s (est.)", "Wall", "Pass", "T/O")

    def row(i, e, marks=""):
        cells = (str(i), entry_host_id(e), str(e.get("model", "?")) + (f" {marks}" if marks else ""),
                 str(e.get("suite_version", "?")),
                 pct(e.get("problem_solving")), pct(e.get("language_breadth")),
                 pct(e.get("capability")), decode(e),
                 _fmt_tokens(e.get("tokens_total", 0)), _eff(e), wall(e),
                 f"{e.get('tasks_passed', '?')}/{e.get('tasks_total', '?')}",
                 str(e.get("killed_units", "?")))
        return "<tr>" + "".join(
            f'<td class="{"t" if j in (1, 2) else "n"}">{escape(c)}</td>'
            for j, c in enumerate(cells)) + "</tr>"

    def table(rows, notes=()):
        marks = {i: m for i, m, _ in notes}
        head = "".join(f"<th>{escape(c)}</th>" for c in cols)
        body = "\n".join(row(i, e, marks.get(i, "")) for i, e in enumerate(rows, 1))
        foot = "".join(f"<p>{i} {escape(m)} {escape(text)}</p>" for i, m, text in notes)
        return (f'<div class="wrap"><table><thead><tr>{head}</tr></thead>'
                f"<tbody>\n{body}\n</tbody></table></div>"
                + (f"<p>{escape(PROVENANCE_LEGEND)}</p>{foot}" if notes else ""))

    cur = current_suite_version()
    current_rows = sorted((e for e in entries if str(e.get("suite_version")) == cur), key=rank_key)
    legacy_rows = sorted((e for e in entries if str(e.get("suite_version")) != cur), key=rank_key)
    parts = []
    if not entries:
        parts.append("<p>The leaderboard is empty.</p>")
    if current_rows:
        parts.append(f"<h2>Suite {escape(cur)}</h2>"
                     + table(current_rows, provenance_notes(current_rows)))
    if legacy_rows:
        parts.append(f"<h2>Legacy suites</h2><p>Task sets differ — not comparable "
                     f"to suite {escape(cur)} rows.</p>" + table(legacy_rows))
    stamp = escape(datetime.now().strftime("%Y-%m-%d %H:%M"))
    t = escape(title)
    pointer = ("" if is_v4_era(cur) else
               f"<p>The {escape(cur)} board is not here: {escape(V5_BOARD_POINTER)}.</p>\n")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{t}</title>
<style>
:root{{color-scheme:light dark;--bg:#fff;--fg:#1b1b1b;--mute:#666;--line:#ddd;--head:#f3f3f3}}
@media (prefers-color-scheme:dark){{:root{{--bg:#141414;--fg:#e6e6e6;--mute:#999;--line:#333;--head:#1f1f1f}}}}
body{{margin:0;padding:16px;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif}}
h1{{font-size:18px;margin:0 0 4px}} h2{{font-size:15px;margin:20px 0 8px}}
p{{margin:4px 0;color:var(--mute)}}
.wrap{{overflow-x:auto}}
table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
th,td{{padding:6px 8px;border-bottom:1px solid var(--line);white-space:nowrap}}
th{{background:var(--head);text-align:left;font-weight:600}}
td.n{{text-align:right}}
</style></head><body>
<h1>{t}</h1>
<p>Generated {stamp} by evals/scoring.py --html. Ranked by Score (capability = 0.75·Solve + 0.25·Lang).</p>
{"".join(parts)}
{pointer}<p>Solve = % of base problems solved in ≥1 language. Lang (v4, v3.5) = % of language
ports passed among solved problems; Lang (v5) = % of language ports passed over every
multi-language base, an unsolved base scoring 0. tok/s = sustained decode (~ = isolated-benchmark estimate). T/O = units whose
agent was killed at the wall timeout or by a signal: pass/fail still counts, their tokens are
recorded as 0, and they are never cached.</p>
</body></html>
"""


def format_host_comparison(entries: list[dict], suite: str | None = None) -> str:
    """Side-by-side comparison of ONE suite: one row per model, one column
    per host. Cells show SCORE (capability, the ranking key; legacy rows
    scored before it fall back to accuracy), with the pass count and elapsed
    seconds for context. Useful for comparing the SAME model across GPU or
    system configs. `suite` defaults to the newest suite present among the
    entries (leaderboard.json holds v4 and v3.5): suites have different task
    sets, and keying by model alone let a model's v4 and v3.5 rows on one
    host overwrite each other."""
    if not entries:
        return "(no entries to compare)"
    if suite is None:
        present = {str(e.get("suite_version")) for e in entries}
        cur = current_suite_version()
        suite = cur if cur in present else max(
            present, key=lambda v: [int(x) if x.isdigit() else -1
                                    for x in re.findall(r"\d+|[^\d.]+", v)])
    entries = [e for e in entries if str(e.get("suite_version")) == suite]
    if not entries:
        return f"(no {suite} entries to compare)"
    hosts = sorted({entry_host_id(e) for e in entries})
    if len(hosts) < 2:
        return (f"Suite {suite}: only one host present ({hosts[0] if hosts else 'none'}); "
                f"nothing to compare.")

    def score(e: dict) -> float:
        return e.get("capability", e.get("accuracy", 0))

    by_model: dict[str, dict[str, dict]] = {}
    for e in entries:
        slug = e.get("model_slug", "unknown")
        host = entry_host_id(e)
        by_model.setdefault(slug, {})[host] = e

    short = lambda s: s if len(s) <= 18 else s[:17] + "…"
    header = f"{'MODEL':<32}  " + "  ".join(f"{short(h):>22}" for h in hosts)
    lines = [f"Suite {suite}: SCORE per host (passed/total, seconds)", header, "-" * len(header)]
    for slug in sorted(by_model, key=lambda s: -max(score(e) for e in by_model[s].values())):
        first_entry = next(iter(by_model[slug].values()))
        name = first_entry.get("model", slug)[:32]
        row = f"{name:<32}  "
        cells = []
        for h in hosts:
            if h in by_model[slug]:
                e = by_model[slug][h]
                cells.append(f"{score(e):>5.1f} ({e.get('tasks_passed', 0):>3}/"
                             f"{e.get('tasks_total', 0):<3} {e.get('elapsed_total_seconds', 0):>5.0f}s)")
            else:
                cells.append(f"{'—':>22}")
        lines.append(row + "  ".join(cells))
    return "\n".join(lines)


def score_results_file(path: str) -> dict:
    """Load a single eval-*.json file and score it."""
    with open(path) as f:
        results = json.load(f)
    return score_run(results)


def format_language_table(entries: list[dict]) -> str:
    """For each model, show per-language accuracy as a wide table."""
    if not entries:
        return "(no entries)"
    langs = sorted({l for e in entries for l in e.get("by_language", {}).keys()})
    if not langs:
        return "(no per-language data — re-run scoring with --rebuild after variants land)"
    header = f"{'MODEL':<28}" + "".join(f"  {l.upper():>14}" for l in langs)
    lines = [header, "-" * len(header)]
    for e in entries:
        bl = e.get("by_language", {})
        row = f"{e.get('model','?')[:28]:<28}"
        for l in langs:
            v = bl.get(l, {})
            if "accuracy" in v and v.get("count", 0) > 0:
                row += f"  {v['accuracy']:>5.1f} ({v['passed']:>2}/{v['count']:<2}) "
            else:
                row += f"  {'—':>14}"
        lines.append(row)
    return "\n".join(lines)


def format_category_table(entries: list[dict]) -> str:
    """For each model, show per-category accuracy as a wide table."""
    if not entries:
        return "(no entries)"
    cats = sorted({c for e in entries for c in e.get("by_category", {}).keys()})
    if not cats:
        return "(no per-category data — re-run scoring with --rebuild after categories were added)"
    # Truncate category names for the header
    short = lambda s: s if len(s) <= 14 else s[:13] + "…"
    header = f"{'MODEL':<28}" + "".join(f"  {short(c):>14}" for c in cats)
    lines = [header, "-" * len(header)]
    for e in entries:
        bc = e.get("by_category", {})
        row = f"{e.get('model','?')[:28]:<28}"
        for c in cats:
            v = bc.get(c, {})
            if "accuracy" in v and v.get("count", 0) > 0:
                row += f"  {v['accuracy']:>5.1f} ({v['passed']:>2}/{v['count']:<2}) "
            else:
                row += f"  {'—':>14}"
        lines.append(row)
    return "\n".join(lines)


def main():
    """CLI: rescore all results files and rebuild the leaderboard."""
    import argparse
    parser = argparse.ArgumentParser(description="Score eval results + manage leaderboard")
    parser.add_argument("--rebuild", action="store_true",
                        help="Rebuild leaderboard from all eval-*.json files in results/")
    parser.add_argument("--score", help="Score a single eval-*.json file and print")
    parser.add_argument("--show", action="store_true", help="Print current leaderboard")
    parser.add_argument("--by-category", action="store_true",
                        help="Show per-category accuracy breakdown for all leaderboard entries")
    parser.add_argument("--by-language", action="store_true",
                        help="Show per-language accuracy breakdown across variant tasks")
    parser.add_argument("--host", help="Filter leaderboard to a specific host_id")
    parser.add_argument("--compare-hosts", action="store_true",
                        help="Side-by-side comparison: one row per model, one column per host")
    parser.add_argument("--suite", help="With --compare-hosts: the suite to compare "
                                        "(default: the newest suite on the leaderboard)")
    parser.add_argument("--show-host", action="store_true",
                        help="Include host column in the leaderboard table")
    parser.add_argument("--html", metavar="PATH",
                        help="Write the leaderboard as a self-contained HTML page to PATH "
                             "('-' = stdout); publish it with "
                             "scripts/publish-verdict.sh leaderboard PATH")
    args = parser.parse_args()

    if args.score and not args.html:          # --html wins, as it always did
        entry = score_results_file(args.score)
        print(json.dumps(entry, indent=2))
        # stderr, so the JSON on stdout is what it always was
        with open(args.score) as fh:
            note = v5_score_note(json.load(fh))
        if note:
            sv = note["suite_version"]
            msg = (f"scoring.py: {sv} results: evals/v5_board.py is the scorer of record for "
                   f"{sv} (merged repair files, exclusions, the overflow ledger, and the "
                   f"manifest's variant counts). This is one file's raw reading.")
            if note["differ"]:
                msg += (f" {len(note['differ'])} of its {note['rows']} scored rows carry a "
                        f"variant count other than the {sv} manifest's (the task has more "
                        f"language variants than the suite scores); they are scored here "
                        f"with the manifest's counts, as the board scores them.")
            print(msg, file=sys.stderr)
        return

    if args.rebuild:
        # Best result per (host_id, model_slug, suite_version) wins — keeps
        # results from different machines and suites side by side. Preference
        # order: full-suite runs beat partials regardless of recency (a recent
        # 5-task smoke run must NOT replace a full 291-task row), then latest
        # timestamp.
        def _preference(e: dict) -> tuple:
            return (is_full_suite(e), e.get("timestamp") or "")

        by_key: dict[tuple, dict] = {}
        skipped_partial = 0
        skipped_manifest = 0     # v5 files: evals/v5_board.py scores them
        found = 0                # readable v4-era eval-*.json files, seatable or not
        for path in sorted(os.listdir(RESULTS_DIR)) if os.path.isdir(RESULTS_DIR) else []:
            if not path.startswith("eval-") or not path.endswith(".json"):
                continue
            full = os.path.join(RESULTS_DIR, path)
            # Board-ineligible files never enter the rebuild pool: a pinned
            # fast-suite run (suite_selection set) scores garbage under raw
            # score_run (106 hardest units, no imputation), and update_
            # leaderboard's 291-guard doesn't run on this path — without
            # this check, an era whose only files are fast-suite partials
            # would seat that garbage as its best row. Same for experiment
            # arms (greedy/packs/diag/escalate) and runs with infrastructure
            # rows (a --cache-only replay full of skipped_cache_miss seated a
            # 0/291 row): see ineligibility_reasons.
            try:
                with open(full) as fh:
                    raw = json.load(fh)
            except (OSError, json.JSONDecodeError):
                continue
            if manifest_suite(_suite_version(raw)):
                skipped_manifest += 1          # scored by evals/v5_board.py
                continue
            found += 1
            if ineligibility_reasons(raw):
                skipped_partial += 1
                continue
            entry = score_results_file(full)
            if not is_full_suite(entry):
                skipped_partial += 1
                continue
            key = entry_dedup_key(entry)
            existing = by_key.get(key)
            if not existing or _preference(entry) > _preference(existing):
                by_key[key] = entry
        # evals/results is gitignored: a fresh clone or a worktree has no
        # result files, and a rebuild there used to write an EMPTY board
        # over the committed one ("Rebuilt leaderboard from 0 entries").
        if not found:
            sys.exit(f"scoring.py: no eval-*.json result files of a v4-era suite in {RESULTS_DIR}"
                     + (f" ({skipped_manifest} manifest-suite file(s): {V5_BOARD_POINTER})"
                        if skipped_manifest else "")
                     + f" — refusing to "
                     f"rebuild; {LEADERBOARD_PATH} is unchanged. Result files are not in the "
                     f"repo, so a fresh clone or worktree has none: run --rebuild in the "
                     f"checkout that holds the runs. (To start an empty board on purpose, "
                     f"delete leaderboard.json.)")
        entries = sorted(by_key.values(), key=rank_key)
        with _leaderboard_lock(LEADERBOARD_PATH):
            _atomic_write_json(LEADERBOARD_PATH,
                               {"updated_at": datetime.now().isoformat(), "entries": entries})
        n_hosts = len({entry_host_id(e) for e in entries})
        # `--html -` writes the page to stdout: keep this line out of it.
        print(f"Rebuilt leaderboard from {len(entries)} entries across {n_hosts} host(s)."
              + (f" ({skipped_partial} partial/fast-suite/ineligible file(s) excluded)"
                 if skipped_partial else "")
              + (f" ({skipped_manifest} manifest-suite file(s) not seated: {V5_BOARD_POINTER})"
                 if skipped_manifest else ""),
              file=sys.stderr if args.html == "-" else sys.stdout)

    # After --rebuild, never before it: `--rebuild --html board.html` used to
    # render the stale leaderboard.json and skip the rebuild without a word.
    if args.html:
        entries = load_leaderboard()
        if args.host:
            entries = [e for e in entries if entry_host_id(e) == args.host]
        page = format_leaderboard_html(entries)
        if args.html == "-":
            sys.stdout.write(page)
            return
        tmp = args.html + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(page)
            os.replace(tmp, args.html)
        except OSError as e:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            sys.exit(f"scoring.py: cannot write {args.html}: {e.strerror or e}")
        print(f"Wrote {args.html} ({len(entries)} entries)")
        return

    if args.compare_hosts:
        entries = load_leaderboard()
        print(format_host_comparison(entries, suite=args.suite))
        return

    if args.by_category:
        entries = load_leaderboard()
        if args.host:
            entries = [e for e in entries if entry_host_id(e) == args.host]
        print(format_category_table(entries))
        return

    if args.by_language:
        entries = load_leaderboard()
        if args.host:
            entries = [e for e in entries if entry_host_id(e) == args.host]
        print(format_language_table(entries))
        return

    if args.show or args.rebuild or not (args.score or args.rebuild):
        entries = load_leaderboard()
        if args.host:
            entries = [e for e in entries if entry_host_id(e) == args.host]
        # Auto-show host column when multiple hosts are present
        n_hosts = len({entry_host_id(e) for e in entries})
        show_host = args.show_host or n_hosts > 1
        print(format_leaderboard(entries, show_host=show_host))


if __name__ == "__main__":
    main()
