#!/usr/bin/env python3
"""Paired-arm delta report for v5 profiles (brief §5.2-§5.4).

Promoted from scratch/tier3_verdict.py + scratch/row_validity.py. Input is
two results files of the SAME model, session and era — typically two arms
of one profile (`eval-<slug>-L0-<ts>.json`, `eval-<slug>-L1-<ts>.json`,
same harness.pair_id) — paired by unit id.

Per contrast and language it reports:
  n, passes in each arm, b (rescues: fail -> pass), c (regressions:
  pass -> fail), net = b - c, the exact two-sided McNemar p, and
  `within_churn` when |net| is below the minimum detectable net effect for
  that n and the language's untreated churn (MDE, §5.2) — a single profile
  is underpowered for anything smaller, so such deltas are descriptive;
  plus the rescued and regressed unit ids.

Validity. A pair is dropped (and listed) when either row is not a model
verdict. The rule is campaign.infra_reason, the one the campaign report and
the board read (review U029-8: ablation once had a stricter rule of its own,
so one unit could be a counted fail there and a dropped pair here): an
infrastructure reason (campaign.INFRA_REASONS: setup_failed, server_error,
env_error, validator_timeout, skipped_cache_miss, low_disk,
server_unhealthy, interpreter_error, served_model_changed, budget_skip), an
interpreter that failed to start for the agent or the validator
(INTERPRETER_STARTUP in the validation output), no completion tokens in
under 2 s (no_output_fast: the agent never ran), a signal death (exit < -1),
or API errors that ended the run (api_errors_tail > 0, or any API error on a
row written before that field; errors the run recovered from leave a
verdict). A zero-token failure that ran 2 s or more, and a validator that
died on fork/thread EAGAIN without run_eval calling it env_error, are
verdicts, as on the board. A pass is always a verdict. On top of that
rule, pairing adds its own reasons: a row missing from one file
(`missing`), a unit the arm did not measure (not_in_arm), a
row the harness host invalidated (evals/boards/v5/voided.json: reason
`voided`; its rerun is in a later file, which a two-file pair does not
read), or a unit the board withholds
from that run's score (evals/boards/v5/exclusions.json, matched by the run's
board.json id or the file's name): reason `contaminated` (an integrity-scan
exclusion) or `excluded` (any other withheld unit). Runs off the board (a
sub-manifest's repeats) take theirs from `--exclusions FILE`, the same format
with every entry naming its file (evals/solve_rate/exclusions-q4flaky.json).
Before exclusions, archived runs and seed repeats receive the verified
verdict corrections from evals/boards/v5/regrades.json. Each correction
must match its original file and verdict. Stale inputs stop the comparison.
A unit that ended on a context overflow is NOT dropped: it is the model's fail (Max's rule,
2026-11-25). Rows labelled context_overflow are valid fails whatever their API
error count, and the server_error rows evals/boards/v5/overflow.json confirms
as overflows are relabelled so before pairing (the board does the same).

Stratified L2 (the profile's first budget cut). Every L0 failure is rerun
and a seeded fraction f of L0 passes; the rest are `not_in_arm`. Only the
units of the L2 population count as unsampled: a unit whose manifest arms
do not include L2, or that a later cut removed (probes, a language), was
never a candidate and is dropped like any other not_in_arm row. Rescues b
are exact (all L0 failures sampled). Regressions are estimated by
Horvitz-Thompson: c_hat = sum over sampled L0-passes that failed of 1/pi,
pi being the inclusion probability profile.py recorded for the unit
(harness.arm_meta.pi: k/n of the drawn passes, not the nominal fraction f),
with its variance, and the p-value is labelled `stratified`. The arm's own
SOLVE / LANG / SCORE are then computed on a fail-enriched sample: they are
flagged `stratified`, printed as not comparable with A, and no
delta_provenance is given for the pair. `--pool` refuses a stratified arm
(an exact sign test over Horvitz-Thompson weights is not exact).

Co-primary readouts on units passed in BOTH arms: completion tokens-to-fix
and iterations-to-fix (sign test), diag latency p95 (ship clause <= 1 s),
and the diag exposure rate (units where the checker fired at all).

Scores per arm on measured units only: SOLVE / LANG (k>1 bases) / SCORE.
DeltaSCORE and DeltaLANG are provenance, never board columns.

Cross-model significance: `--pool A1 B1 A2 B2 ...` — a stratified sign test
over the pooled discordant pairs, one stratum per model pair (full arms
only: a stratified B is refused, use the per-model report).

usage:
  python3 evals/ablation.py A.json B.json [--json OUT]
  python3 evals/ablation.py --profile evals/results/profile-<slug>-<ts>.json
  python3 evals/ablation.py --pool A1.json B1.json A2.json B2.json
  python3 evals/ablation.py --pool --exclusions X.json A1.json B1.json ...
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import defaultdict

EVALS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EVALS_DIR)

import campaign  # noqa: E402  (INTERPRETER_STARTUP: one definition)
import outpath  # noqa: E402
import scoring  # noqa: E402
import suite_manifest  # noqa: E402

ALPHA = 0.05
# Untreated churn per language (fraction of units that flip between two
# same-config runs): zig 30% measured at --jobs 4 even under greedy; the
# other compiled languages ~12%; all compiled ~15% (§5.2).
CHURN = {"zig": 0.30, "go": 0.12, "c": 0.12, "cpp": 0.12, "rust": 0.12,
         "python": 0.12, "shell": 0.15, "compiled": 0.15, "all": 0.15}
# Reasons only a pairing has (the row is a measurement elsewhere, or not one
# this pair may read); every other validity rule is campaign.infra_reason's.
PAIR_REASONS = frozenset({"not_in_arm", "contaminated", "excluded", "voided"})
INVALID_REASONS = campaign.INFRA_REASONS | PAIR_REASONS
# profile.py's cut names -> the language each removes from L2 (profile.CUT_LANG).
CUT_LANG = {"drop_rust_l2": "rust", "drop_c_l2": "c"}
PROVENANCE_KEYS = (("harness", "era"), ("harness", "env_component"),
                   ("harness", "rb_component"), ("inference_engine", "build"),
                   ("harness", "greedy"))


# --- exact tests ---------------------------------------------------------------

def binom_cdf(k: int, n: int) -> float:
    """P(X <= k), X ~ Binomial(n, 1/2)."""
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    return sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n


def mcnemar_p(b: int, c: int) -> float:
    """Exact two-sided McNemar (binomial sign test on discordant pairs)."""
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * binom_cdf(min(b, c), n))


def sign_test_p(wins: int, losses: int) -> float:
    return mcnemar_p(wins, losses)


def mde(n: int, q: float, r: int = 1, alpha: float = ALPHA, step: float = 0.5) -> float:
    """Minimum detectable NET effect per replicate (brief §5.2): the smallest
    total net d (in `step`s) at which the exact McNemar test on EXPECTED
    discordant counts rejects at `alpha` — about 50% power. Null discordant
    pairs D0 = q*n*r split evenly; the effect adds d rescues:
    b = round(D0/2 + d), c = round(D0/2). Returned per replicate (d / r)."""
    d0 = q * n * r
    c = round(d0 / 2)
    d = 0.0
    while d <= n * r:
        b = round(d0 / 2 + d)
        if mcnemar_p(b, c) < alpha:
            return round(d / r, 2)
        d += step
    return float("inf")


# --- row validity ---------------------------------------------------------------

def invalid_reason(row: dict | None) -> str | None:
    """Why a row is not a model verdict, or None (valid): the pairing's own
    reasons (missing, PAIR_REASONS), then campaign.infra_reason, the rule the
    campaign report and the board share (U029-8)."""
    if row is None:
        return "missing"
    if row.get("reason") in PAIR_REASONS:
        return row["reason"]
    return campaign.infra_reason(row)


def tokens_unrecorded(row: dict) -> bool:
    return row.get("agent_exit_code") == -1 or not (row.get("tokens_completion") or 0)


def lang_of(row: dict) -> str:
    return suite_manifest.norm_lang(row.get("language"))


# --- pairing ----------------------------------------------------------------------

def provenance_mismatches(a: dict, b: dict) -> list[str]:
    out = []
    for sec, key in PROVENANCE_KEYS:
        va, vb = (a.get(sec) or {}).get(key), (b.get(sec) or {}).get(key)
        if va != vb:
            out.append(f"{sec}.{key}: {va!r} vs {vb!r}")
    pa, pb = (a.get("harness") or {}).get("pair_id"), (b.get("harness") or {}).get("pair_id")
    if pa and pb and pa != pb:
        out.append(f"pair_id: {pa} vs {pb} (different profile sessions)")
    if a.get("model_slug") != b.get("model_slug"):
        out.append(f"model: {a.get('model_slug')} vs {b.get('model_slug')}")
    return out


def stratified_pi(results: dict) -> dict:
    """{unit id: inclusion probability} when the arm was stratified."""
    meta = ((results.get("harness") or {}).get("arm_meta") or {})
    if not meta.get("stratified"):
        return {}
    return {u: float(p) for u, p in (meta.get("pi") or {}).items()}


def _manifest_arms(suite_version: str | None) -> dict:
    """{unit id: arms} from evals/suites/<suite>.json; {} without a manifest."""
    try:
        with open(suite_manifest.manifest_path(suite_version or "")) as f:
            units = json.load(f).get("units") or []
    except (OSError, ValueError):
        return {}
    return {u["id"]: u.get("arms") or [] for u in units
            if isinstance(u, dict) and u.get("id") is not None}


def stratified_population(results: dict):
    """in_population(uid, l0_row) for a stratified arm: was the unit a
    candidate of the stratified draw at all? The arm's recorded population
    (harness.arm_meta.population) decides when present. A file without it
    falls back to what can be known: a unit the suite manifest lists without
    this arm was never a candidate, nor was one removed by a recorded cut
    (drop_probes_l2, drop_rust_l2, drop_c_l2). A unit the manifest does not
    know stays in."""
    h = results.get("harness") or {}
    meta = h.get("arm_meta") or {}
    pop = meta.get("population")
    if pop is not None:
        pop = set(pop)
        return lambda uid, _row: uid in pop
    arm = h.get("arm") or "L2"
    arms = _manifest_arms(results.get("suite_version"))
    cuts = set(meta.get("cuts") or [])
    cut_langs = {lang for cut, lang in CUT_LANG.items() if cut in cuts}

    def in_population(uid, row):
        if uid in arms and arm not in arms[uid]:
            return False
        if "drop_probes_l2" in cuts and (row or {}).get("role") == "probe":
            return False
        return lang_of(row or {}) not in cut_langs
    return in_population


def pair(a: dict, b: dict) -> tuple[list, list, list]:
    """(pairs [(uid, row_a, row_b)], dropped [(uid, why)], unsampled [(uid, row_a)]).
    Probe rows pair like any other (their stratum is reported separately);
    rows of a stratified arm that were not sampled go to `unsampled`, but only
    units of the arm's population (stratified_population): the others were
    never candidates and are dropped as not_in_arm."""
    ra = {t["id"]: t for t in a.get("tasks", [])}
    rb = {t["id"]: t for t in b.get("tasks", [])}
    pi = stratified_pi(b)
    in_population = stratified_population(b) if pi else None
    pairs, dropped, unsampled = [], [], []
    for uid in sorted(set(ra) | set(rb)):
        xa, xb = ra.get(uid), rb.get(uid)
        if pi and xb is not None and xb.get("reason") == "not_in_arm" \
                and invalid_reason(xa) is None and in_population(uid, xa):
            unsampled.append((uid, xa))
            continue
        why = invalid_reason(xa) or invalid_reason(xb)
        if why:
            dropped.append((uid, why))
            continue
        pairs.append((uid, xa, xb))
    return pairs, dropped, unsampled


# --- contrasts ------------------------------------------------------------------------

def contrast(pairs: list, label: str, q: float, r: int = 1,
             unsampled: list | None = None, pi: dict | None = None) -> dict:
    """One contrast over the given pairs (already filtered to its units)."""
    a_pass = sum(1 for _u, xa, _xb in pairs if xa.get("passed"))
    b_pass = sum(1 for _u, _xa, xb in pairs if xb.get("passed"))
    rescued = sorted(u for u, xa, xb in pairs if not xa.get("passed") and xb.get("passed"))
    regressed = sorted(u for u, xa, xb in pairs if xa.get("passed") and not xb.get("passed"))
    b, c = len(rescued), len(regressed)
    n = len(pairs) + len(unsampled or [])
    out = {"contrast": label, "n": n, "a_pass": a_pass, "b_pass": b_pass,
           "b": b, "c": c, "net": b - c, "rescued": rescued, "regressed": regressed,
           "churn_q": q}
    if pi:
        # Horvitz-Thompson: regressions can only come from L0 passes, which
        # were sampled with probability pi; rescues come from L0 failures,
        # all sampled (pi = 1), so b is exact.
        weights = [1.0 / pi.get(u, 1.0) for u in regressed]
        c_hat = sum(weights)
        var = sum((1 - pi.get(u, 1.0)) / pi.get(u, 1.0) ** 2 for u in regressed)
        out.update({"c_hat": round(c_hat, 2), "c_hat_se": round(math.sqrt(var), 2),
                    "net": round(b - c_hat, 2), "p": mcnemar_p(b, int(round(c_hat))),
                    "p_label": "stratified", "sampled": len(pairs),
                    "unsampled": len(unsampled or [])})
    else:
        out.update({"p": mcnemar_p(b, c), "p_label": "exact"})
    out["mde"] = mde(n, q, r) if n else float("inf")
    out["within_churn"] = abs(out["net"]) < out["mde"]
    return out


def cost_to_fix(pairs: list) -> dict:
    """Tokens and iterations on units passed in BOTH arms (sign test: does B
    fix with fewer?). Rows whose counts are not a measurement are skipped."""
    both = [(u, xa, xb) for u, xa, xb in pairs if xa.get("passed") and xb.get("passed")
            and not xb.get("shared_from")]
    res = {"both_passed_measured": len(both)}
    for key, unrec in (("tokens_completion", tokens_unrecorded),
                       ("iterations", lambda x: x.get("iterations") is None)):
        d = [(xb.get(key) or 0) - (xa.get(key) or 0) for _u, xa, xb in both
             if not unrec(xa) and not unrec(xb)]
        wins, losses = sum(x < 0 for x in d), sum(x > 0 for x in d)
        res[key] = {"n": len(d), "fewer_in_b": wins, "more_in_b": losses,
                    "median_delta": sorted(d)[len(d) // 2] if d else None,
                    "p": sign_test_p(wins, losses)}
    return res


def arm_scores(results: dict) -> dict:
    """SOLVE / LANG / SCORE on the arm's measured units. A stratified arm
    measured every L0 failure and only a draw of the L0 passes, so its scores
    are flagged `stratified`: a fail-enriched sample, not comparable with A
    (U029-3)."""
    rows = [t for t in scoring.scored_rows(results.get("tasks", []))
            if invalid_reason(t) is None]
    solve, lang, cap = scoring.compute_solve_breadth(rows, lang_multi_only=True)
    out = {"n": len(rows), "solve": solve, "lang": lang, "score": cap}
    if stratified_pi(results):
        out["stratified"] = True
    return out


def exposure(results: dict) -> dict | None:
    h = results.get("harness") or {}
    exp = h.get("diag_exposure")
    if exp is None:
        return None
    ran = sum(1 for t in results.get("tasks", [])
              if not t.get("shared_from") and not t.get("from_cache")
              and t.get("reason") not in INVALID_REASONS
              and lang_of(t) in set(h.get("diag_scope") or ()))
    return {"units_exposed": exp.get("units_exposed", 0), "units_run_in_scope": ran,
            "rate": round(exp.get("units_exposed", 0) / ran, 3) if ran else None,
            "units_hint_fired": exp.get("units_hint_fired"),
            "units_card_fired": exp.get("units_card_fired")}


def card_eligibility(results: dict) -> dict | None:
    """G16: how many measured units an escalation card COULD reach on the
    host that ran the arm — its language in diagnostics scope and its index
    served there (run_eval stamps harness.escalation_eligible_langs). None
    for an arm without escalation, or a file from before the stamp. Without
    it an arm labelled "packs+diag+escalate" reads as escalating every
    compiled language when the host served a zig index only."""
    h = results.get("harness") or {}
    langs = h.get("escalation_eligible_langs")
    if langs is None:
        return None
    scope = set(h.get("diag_scope") or ())
    rows = [t for t in results.get("tasks", []) if invalid_reason(t) is None]
    elig = sum(1 for t in rows if lang_of(t) in set(langs) and lang_of(t) in scope)
    return {"langs": sorted(langs), "units_eligible": elig, "units": len(rows)}


def report(a: dict, b: dict, r: int = 1) -> dict:
    """Every contrast the brief asks for between arm A and arm B."""
    pairs, dropped, unsampled = pair(a, b)
    pi = stratified_pi(b)
    by_lang = defaultdict(list)
    for p in pairs:
        by_lang[lang_of(p[1])].append(p)
    uns_lang = defaultdict(list)
    for u in unsampled:
        uns_lang[lang_of(u[1])].append(u)
    rows = []
    for lang in sorted(set(by_lang) | set(uns_lang)):
        rows.append(contrast(by_lang[lang], lang, CHURN.get(lang, CHURN["all"]), r,
                             uns_lang[lang], pi))
    compiled = [p for p in pairs if lang_of(p[1]) in suite_manifest.COMPILED_LANGS]
    if compiled:
        rows.append(contrast(compiled, "compiled", CHURN["compiled"], r,
                             [u for u in unsampled if lang_of(u[1]) in suite_manifest.COMPILED_LANGS],
                             pi))
    non_zig = [p for p in compiled if lang_of(p[1]) != "zig"]
    if non_zig:
        rows.append(contrast(non_zig, "go+c+cpp+rust", CHURN["go"], r,
                             [u for u in unsampled if lang_of(u[1]) in
                              suite_manifest.COMPILED_LANGS - {"zig"}], pi))
    # Pack-contrast strata (zig): held-out (new tasks the pack never saw)
    # vs in-sample (retained zig variants + probes).
    for stratum in ("heldout", "insample"):
        sp = [p for p in pairs if (p[1].get("stratum") or p[2].get("stratum")) == stratum]
        if sp:
            rows.append(contrast(sp, f"zig:{stratum}", CHURN["zig"], r,
                                 [u for u in unsampled if u[1].get("stratum") == stratum], pi))
    ha, hb = a.get("harness") or {}, b.get("harness") or {}
    sa, sb = arm_scores(a), arm_scores(b)
    return {
        "a": {"file_arm": ha.get("arm"), "label": ha.get("arm_label"), "scores": sa},
        "b": {"file_arm": hb.get("arm"), "label": hb.get("arm_label"), "scores": sb},
        "model": a.get("model_slug"),
        "provenance_mismatch": provenance_mismatches(a, b),
        "dropped": dropped,
        "contrasts": rows,
        "cost_to_fix": cost_to_fix(pairs),
        "diag_latency_ms": hb.get("diag_latency_ms"),
        "diag_latency_ship_ok": (hb.get("diag_latency_ms") or {}).get("p95", 0) <= 1000
        if hb.get("diag_latency_ms") else None,
        "exposure": exposure(b),
        "card_eligibility": card_eligibility(b),
        # A stratified B's scores are on a fail-enriched sample: no delta.
        "delta_provenance": None if sb.get("stratified") or sa.get("stratified") else
        {"score": round(sb["score"] - sa["score"], 2), "lang": round(sb["lang"] - sa["lang"], 2)},
    }


def pool(pairs_of_files: list[tuple[dict, dict]], langs: set | None = None) -> dict:
    """Stratified sign test over pooled discordant pairs across models: each
    (A, B) is one stratum; the discordant pairs add up; one exact test.
    Full arms only: a stratified B holds a draw of the L0 passes, so its raw
    c undercounts regressions by ~1/pi, and weighting c inside an exact sign
    test would not be exact (U029-2). Raises ValueError for one."""
    strata = []
    for a, b in pairs_of_files:
        if stratified_pi(b) or stratified_pi(a):
            raise ValueError(f"stratified arm ({b.get('model_slug')}, "
                             f"{(b.get('harness') or {}).get('arm')}): --pool needs full arms; "
                             f"use the report per model")
        ps, _d, _u = pair(a, b)
        if langs:
            ps = [p for p in ps if lang_of(p[1]) in langs]
        bb = sum(1 for _u2, xa, xb in ps if not xa.get("passed") and xb.get("passed"))
        cc = sum(1 for _u2, xa, xb in ps if xa.get("passed") and not xb.get("passed"))
        strata.append({"model": a.get("model_slug"), "n": len(ps), "b": bb, "c": cc})
    b = sum(s["b"] for s in strata)
    c = sum(s["c"] for s in strata)
    return {"strata": strata, "b": b, "c": c, "net": b - c, "p": mcnemar_p(b, c),
            "p_label": "pooled sign test"}


# --- text ------------------------------------------------------------------------------

def render(rep: dict) -> str:
    a, b = rep["a"], rep["b"]
    lines = [f"ablation {rep['model']}: {a['file_arm'] or 'A'} ({a['label']}) -> "
             f"{b['file_arm'] or 'B'} ({b['label']})"]
    if rep["provenance_mismatch"]:
        lines.append("  NOT A CLEAN PAIR: " + "; ".join(rep["provenance_mismatch"]))
    lines.append(f"  {'contrast':<16} {'n':>4} {'A':>4} {'B':>4} {'b':>3} {'c':>6} "
                 f"{'net':>6} {'p':>7} {'MDE':>5}  flag")
    for r in rep["contrasts"]:
        c = f"{r['c_hat']:.1f}" if "c_hat" in r else str(r["c"])
        flag = "within_churn" if r["within_churn"] else ""
        if r["p_label"] == "stratified":
            flag = (flag + " stratified").strip()
        lines.append(f"  {r['contrast']:<16} {r['n']:>4} {r['a_pass']:>4} {r['b_pass']:>4} "
                     f"{r['b']:>3} {c:>6} {r['net']:>6} {r['p']:>7.4f} {r['mde']:>5}  {flag}")
        if r["rescued"]:
            lines.append(f"    rescued:   {', '.join(r['rescued'][:12])}")
        if r["regressed"]:
            lines.append(f"    regressed: {', '.join(r['regressed'][:12])}")
    ctf = rep["cost_to_fix"]
    for key in ("tokens_completion", "iterations"):
        x = ctf[key]
        lines.append(f"  {key}-to-fix (both passed, n={x['n']}): fewer in B {x['fewer_in_b']}, "
                     f"more {x['more_in_b']}, median delta {x['median_delta']}, p {x['p']:.3f}")
    if rep["diag_latency_ms"]:
        lat = rep["diag_latency_ms"]
        lines.append(f"  diag latency p95 {lat['p95']:.0f} ms "
                     f"({'ship clause OK' if rep['diag_latency_ship_ok'] else 'OVER 1 s'})")
    ce = rep.get("card_eligibility")
    card_txt = (f"card-eligible units: {ce['units_eligible']}/{ce['units']} "
                f"({', '.join(ce['langs']) or 'no served index'})" if ce else "")
    if rep["exposure"]:
        e = rep["exposure"]
        lines.append(f"  diag exposure: {e['units_exposed']}/{e['units_run_in_scope']} units "
                     f"(hint fired {e['units_hint_fired']}, card fired {e['units_card_fired']})"
                     + (f"; {card_txt}" if card_txt else ""))
    elif card_txt:
        lines.append(f"  escalation: {card_txt}")
    def strat(s):
        return " (stratified sample, not comparable with A)" if s.get("stratified") else ""
    lines.append(f"  scores on measured units: A {a['scores']['score']} "
                 f"(solve {a['scores']['solve']}, lang {a['scores']['lang']}){strat(a['scores'])} | "
                 f"B {b['scores']['score']} (solve {b['scores']['solve']}, lang {b['scores']['lang']})"
                 f"{strat(b['scores'])}"
                 + (" — no delta (stratified)" if rep["delta_provenance"] is None
                    else " — delta in provenance only, never a board column"))
    if rep["dropped"]:
        lines.append(f"  dropped {len(rep['dropped'])} invalid pair(s): "
                     + ", ".join(f"{u} ({w})" for u, w in rep["dropped"][:8]))
    lines.append("  within_churn = |net| below the MDE for this n and churn: descriptive only")
    return "\n".join(lines)


def load_extra_exclusions(paths: list[str]) -> list[dict]:
    """The entries of each --exclusions file (exclusions.json's format:
    {"exclusions": [{"unit", "file", "reason"}, ...]}) for runs no board row
    lists, such as a sub-manifest's repeats. Every entry must name its unit
    and its results file by name: a "run" (board id) entry, or one naming
    neither, would reach board files, which is exclusions.json's job."""
    out = []
    for p in paths:
        with open(p) as f:
            entries = json.load(f).get("exclusions") or []
        for i, e in enumerate(entries):
            if not e.get("unit") or not e.get("file") or "run" in e:
                raise ValueError(f"{p}: exclusions[{i}] must name a unit and a file "
                                 f"(and no board run): {e}")
        out.extend(entries)
    return out


def _load(path: str, extra: list[dict] | None = None) -> dict:
    import v5_board  # lazy: only file readers need the committed ledgers
    with open(path) as f:
        results = json.load(f)
    # Keep the original task order and voided rows for pair diagnostics.
    # merge_runs would discard those rows. Verify the raw file before any
    # exclusion can hide a correction or change the evidence for it.
    base = os.path.basename(path)
    entries = [e for e in v5_board.load_regrades() if e["file"] == base]
    if entries:
        tasks = results.get("tasks") or []
        rows = {t["id"]: t for t in tasks}
        if len(rows) != len(tasks):
            raise ValueError(f"duplicate unit in regrade input {base}")
        revised = v5_board.apply_regrades(rows, path, entries)
        results["tasks"] = [revised[t["id"]] for t in tasks]
    if not extra:
        return apply_exclusions(results, path)
    board, excl = _board_inputs()
    excl = {**excl, "exclusions": [*(excl.get("exclusions") or []), *extra]}
    return apply_exclusions(results, path, excl, board)


def _board_inputs() -> tuple[dict, dict]:
    import v5_board  # lazy: only the CLI reads the committed board
    try:
        board = v5_board.load_board()
    except (OSError, ValueError):
        board = {"runs": []}
    return board, v5_board.load_exclusions()


def apply_exclusions(results: dict, path: str, exclusions: dict | None = None,
                     board: dict | None = None, overflow: list | None = None,
                     voided: list | None = None) -> dict:
    """Mark the units the board withholds from this file's run (exclusions.json
    "exclusions", the same entries evals/v5_board.py applies) so pair() drops
    them: reason `contaminated` for an integrity exclusion, else `excluded`.
    An entry names its run by board.json id ("run") or by a file name
    ("file"); naming neither applies everywhere. A file no board row lists
    matches only "file" entries and entries naming neither.

    First, the rows overflow.json confirms ended on a context overflow are
    relabelled context_overflow, exactly as the board does
    (v5_board.reclassify_overflows): a model fail that stays in the pair
    (Max's rule, 2026-11-25), not an invalid server_error row.

    Last, the rows voided.json lists for this file (the harness host
    invalidated them; the board's merge drops them so their rerun stands) get
    reason `voided`: this file's verdict for them is not a measurement, and
    the rerun lives in a later file this pair does not read. voided None
    reads the committed ledger; [] applies none."""
    if exclusions is None or board is None:
        b, e = _board_inputs()
        board = b if board is None else board
        exclusions = e if exclusions is None else exclusions
    if overflow is None:
        import v5_board  # noqa: PLC0415  (lazy, as _board_inputs)
        overflow = v5_board.load_overflow()
    if overflow:
        import v5_board  # noqa: PLC0415
        rows = {t.get("id"): t for t in results.get("tasks") or []}
        fixed = v5_board.reclassify_overflows(rows, path, overflow)
        results["tasks"] = [fixed.get(t.get("id"), t) for t in results.get("tasks") or []]
    base = os.path.basename(path)
    run_ids = {r.get("id") for r in board.get("runs") or [] if base in (r.get("files") or [])}
    hits = {}
    for e in exclusions.get("exclusions") or []:
        if e.get("run") is not None and e["run"] not in run_ids:
            continue
        if e.get("file") is not None and e["file"] != base:
            continue
        hits[e["unit"]] = e.get("reason") or ""
    for t in results.get("tasks") or []:
        why = hits.get(t.get("id"))
        if why is None:
            continue
        t["excluded_reason"] = why
        t["reason_before_exclusion"] = t.get("reason")
        t["reason"] = "contaminated" if why.startswith("contaminated") else "excluded"
    if voided is None:
        import v5_board  # noqa: PLC0415
        voided = v5_board.load_voided()
    if voided:
        import v5_board  # noqa: PLC0415
        gone = v5_board.voided_units(voided, path)
        for t in results.get("tasks") or []:
            if t.get("id") in gone and "reason_before_exclusion" not in t:
                t["reason_before_exclusion"] = t.get("reason")
                t["reason"] = "voided"
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--profile", help="a profile state file (evals/profile.py)")
    ap.add_argument("--pool", action="store_true",
                    help="files are A1 B1 A2 B2 ...: pooled stratified sign test")
    ap.add_argument("--langs", help="--pool: restrict to these languages (comma list)")
    ap.add_argument("--replicates", type=int, default=1)
    ap.add_argument("--exclusions", action="append", default=[], metavar="FILE",
                    help="extra integrity exclusions for runs off the board (exclusions.json's "
                         "format, every entry naming its unit and file); repeatable")
    ap.add_argument("--json", metavar="OUT",
                    help="write the report as JSON to OUT (a path, not a switch; never a results file)")
    ap.add_argument("--force", action="store_true",
                    help="report even when the two files are not a clean pair")
    ap.add_argument("--force-json", action="store_true",
                    help="let --json overwrite an existing results file or write inside "
                         "evals/results / evals/boards (an input file is refused regardless)")
    a = ap.parse_args(argv)
    # Before anything is read: `--json A B C` once-removed takes A as OUT and
    # compares B with C (audit 2026-12-13, the overflow_audit.py foot-gun).
    why = outpath.refuse_output(a.json, [*a.files, a.profile], a.force_json,
                                force_flag="--force-json")
    if why:
        ap.error(why)
    try:
        extra = load_extra_exclusions(a.exclusions)
    except (OSError, ValueError) as e:
        ap.error(f"--exclusions: {e}")

    if a.pool:
        if len(a.files) < 2 or len(a.files) % 2:
            ap.error("--pool needs pairs: A1 B1 A2 B2 ...")
        pairs = [(_load(a.files[i], extra), _load(a.files[i + 1], extra))
                 for i in range(0, len(a.files), 2)]
        langs = {suite_manifest.norm_lang(x) for x in a.langs.split(",")} if a.langs else None
        try:
            res = pool(pairs, langs)
        except ValueError as e:
            ap.error(str(e))
        for s in res["strata"]:
            print(f"  {s['model']:<34} n {s['n']:>4}  b {s['b']:>3}  c {s['c']:>3}")
        print(f"pooled: b {res['b']} c {res['c']} net {res['net']:+d} p {res['p']:.4f} "
              f"({res['p_label']})")
        if a.json:
            with open(a.json, "w") as f:
                json.dump(res, f, indent=1)
        return 0

    reports = []
    if a.profile:
        st = _load(a.profile)
        paths = st.get("results") or {}
        why = outpath.refuse_output(a.json, list(paths.values()), a.force_json,
                                    force_flag="--force-json")
        if why:
            ap.error(why)
        order = [x for x in ("L0", "L1", "L2") if x in paths]
        # The brief's contrasts: L1-L0 (pack), L2-L1 (diag+esc given the
        # pack), L2-L0 (go/c/cpp/rust diag; python guard).
        for x, y in (("L0", "L1"), ("L1", "L2"), ("L0", "L2")):
            if x in order and y in order:
                reports.append(report(_load(paths[x], extra), _load(paths[y], extra), a.replicates))
    else:
        if len(a.files) != 2:
            ap.error("give two results files (A B), --profile, or --pool")
        reports.append(report(_load(a.files[0], extra), _load(a.files[1], extra), a.replicates))
    bad = 0
    for rep in reports:
        print(render(rep))
        print()
        if rep["provenance_mismatch"] and not a.force:
            bad = 1
    if a.json:
        with open(a.json, "w") as f:
            json.dump(reports if len(reports) > 1 else reports[0], f, indent=1, default=str)
    if bad:
        print("At least one pair crosses an era/env/engine/session boundary: its deltas mix "
              "two experiments. Re-run both arms in one session, or pass --force.")
    return bad


if __name__ == "__main__":
    sys.exit(main())
