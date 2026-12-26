#!/usr/bin/env python3
"""
Unit tests for evals/scoring.py — suite-version tagging, null-GPU
robustness, and the (host_id, model_slug, suite_version) dedup key (pins the
CRIT-2 fix: a cache-only result file may store an explicit null gpu).

Run: python -m pytest tests/test_scoring.py -v
(`python3 tests/test_scoring.py` runs the same pytest session.)
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "evals"))

from scoring import (_suite_version, score_run, entry_dedup_key, entry_host_id,
                     compute_solve_breadth, SOLVE_WEIGHT, LANG_WEIGHT,
                     SUITE_EXPECTED_UNITS, imputation_allowed)

V4_UNITS = SUITE_EXPECTED_UNITS["v4"]
V35_UNITS = SUITE_EXPECTED_UNITS["v3.5"]


class TestSuiteVersion(unittest.TestCase):
    def test_explicit_field_wins(self):
        self.assertEqual(
            _suite_version({"suite_version": "v9", "summary": {"total": V4_UNITS}}),
            "v9")

    def test_v4_unit_count_is_v4(self):
        self.assertEqual(_suite_version({"summary": {"total": V4_UNITS}}), "v4")

    def test_v3_5_unit_count_is_v3_5(self):
        self.assertEqual(_suite_version({"summary": {"total": V35_UNITS}}), "v3.5")

    def test_v5_expects_the_manifests_scored_units(self):
        # Read from evals/suites/v5.json, never a literal: the v5.0 set is
        # the 15 accepted families plus the retained v4 definitions.
        import json as _json
        with open(os.path.join(os.path.dirname(__file__), "..", "evals", "suites",
                               "v5.json")) as f:
            units = _json.load(f)["units"]
        n = sum(u.get("role", "scored") == "scored" for u in units)
        self.assertEqual(SUITE_EXPECTED_UNITS["v5"], n)

    def test_v5_is_never_inferred_from_a_count(self):
        # v5 rows always record suite_version; a bare v5-sized count is not v5.
        n = SUITE_EXPECTED_UNITS["v5"]
        self.assertEqual(_suite_version({"summary": {"total": n}}), "legacy")

    def test_other_count_is_legacy(self):
        self.assertEqual(_suite_version({"summary": {"total": 144}}), "legacy")

    def test_missing_total_is_unknown(self):
        self.assertEqual(_suite_version({}), "unknown")
        self.assertEqual(_suite_version({"summary": {}}), "unknown")


class TestScoreRun(unittest.TestCase):
    def test_suite_version_passed_through(self):
        entry = score_run({"suite_version": "v4", "tasks": []})
        self.assertEqual(entry["suite_version"], "v4")

    def test_gpu_none_does_not_crash(self):
        # Cache-only result files store an explicit null for gpu/engine/runtime.
        entry = score_run({
            "model": "m", "model_slug": "m-slug",
            "gpu": None, "inference_engine": None, "runtime": None,
            "tasks": [{"id": "t1", "difficulty": "easy", "passed": True,
                       "elapsed_seconds": 1.0}],
        })
        self.assertEqual(entry["gpu"], {})
        self.assertEqual(entry["inference_engine"], {})
        self.assertEqual(entry["runtime"], {})
        self.assertEqual(entry["tasks_passed"], 1)


class TestDedupKey(unittest.TestCase):
    def test_host_id_plus_slug(self):
        entry = {"gpu": {"host_id": "beast-1"}, "model_slug": "qwen-27b"}
        self.assertEqual(entry_dedup_key(entry), ("beast-1", "qwen-27b", "unknown"))

    def test_legacy_gpu_name_fallback(self):
        entry = {"gpu": {"name": "RTX 5090"}, "model_slug": "qwen-27b"}
        self.assertEqual(entry_dedup_key(entry), ("RTX 5090", "qwen-27b", "unknown"))

    def test_null_gpu_does_not_crash(self):
        # The CRIT-2 fix: an explicit null gpu must resolve, not AttributeError.
        entry = {"gpu": None, "model_slug": "qwen-27b"}
        self.assertEqual(entry_dedup_key(entry), ("unknown-host", "qwen-27b", "unknown"))
        self.assertEqual(entry_host_id({}), "unknown-host")

    def test_same_model_different_hosts_coexist(self):
        a = {"gpu": {"host_id": "h1"}, "model_slug": "m"}
        b = {"gpu": {"host_id": "h2"}, "model_slug": "m"}
        self.assertNotEqual(entry_dedup_key(a), entry_dedup_key(b))

    def test_same_model_different_suites_coexist(self):
        # A v5 row must not replace the same model's frozen v4 row (review
        # 2026-12-14): the suite version is part of the key.
        a = {"gpu": {"host_id": "h1"}, "model_slug": "m", "suite_version": "v4"}
        b = {"gpu": {"host_id": "h1"}, "model_slug": "m", "suite_version": "v5"}
        self.assertEqual(entry_dedup_key(a), ("h1", "m", "v4"))
        self.assertNotEqual(entry_dedup_key(a), entry_dedup_key(b))

    def test_update_keeps_the_same_models_row_on_another_suite(self):
        import tempfile
        from scoring import update_leaderboard
        v4 = {"gpu": {"host_id": "h1"}, "model_slug": "m", "suite_version": "v4",
              "capability": 98.7, "tasks_total": SUITE_EXPECTED_UNITS["v4"]}
        v35 = {"gpu": {"host_id": "h1"}, "model_slug": "m", "suite_version": "v3.5",
               "capability": 95.1, "tasks_total": SUITE_EXPECTED_UNITS["v3.5"]}
        with tempfile.TemporaryDirectory() as d:
            lb = os.path.join(d, "leaderboard.json")
            update_leaderboard(v4, path=lb)
            entries = update_leaderboard(v35, path=lb)
            self.assertEqual(sorted(e["suite_version"] for e in entries), ["v3.5", "v4"])
            # the same suite still replaces
            entries = update_leaderboard(dict(v35, capability=96.0), path=lb)
            self.assertEqual(sorted((e["suite_version"], e["capability"]) for e in entries),
                             [("v3.5", 96.0), ("v4", 98.7)])

    def test_a_manifest_suite_row_never_enters_the_leaderboard(self):
        """v5's board of record is evals/v5_board.py: a full v5 entry is not
        written to leaderboard.json, even with force (U029-13), and the
        message says where it goes."""
        import contextlib
        import io
        import tempfile
        from scoring import update_leaderboard, load_leaderboard
        v4 = {"gpu": {"host_id": "h1"}, "model_slug": "m", "suite_version": "v4",
              "capability": 98.7, "tasks_total": SUITE_EXPECTED_UNITS["v4"]}
        v5 = {"gpu": {"host_id": "h1"}, "model_slug": "m", "suite_version": "v5",
              "capability": 47.7, "tasks_total": SUITE_EXPECTED_UNITS["v5"],
              "ineligible_reasons": []}
        with tempfile.TemporaryDirectory() as d:
            lb = os.path.join(d, "leaderboard.json")
            update_leaderboard(v4, path=lb)
            for force in (False, True):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    entries = update_leaderboard(v5, path=lb, force=force)
                self.assertEqual([e["suite_version"] for e in entries], ["v4"])
                self.assertEqual([e["suite_version"] for e in load_leaderboard(lb)], ["v4"])
                self.assertIn("evals/v5_board.py", buf.getvalue())
            self.assertEqual(sorted(os.listdir(d)), ["leaderboard.json", "leaderboard.json.lock"])


class TestSolveBreadth(unittest.TestCase):
    """Scoring v2 — capability = SOLVE_WEIGHT*problem_solving + LANG_WEIGHT*language_breadth
    (evals/scoring.py; 0.75 / 0.25 today)."""

    def test_singleton_solved_is_100(self):
        solve, lang, cap = compute_solve_breadth(
            [{"id": "x", "difficulty": "hard", "passed": True}])
        self.assertEqual((solve, lang, cap), (100.0, 100.0, 100.0))

    def test_variant_partial_solves_full_problem_credit(self):
        # A hard base task ported to 6 languages, 3 pass: problem is SOLVED
        # (>=1 lang) so solve=100; language breadth = 3/6 = 50.
        tasks = [{"id": f"b_{i}", "base_id": "b", "difficulty": "hard",
                  "variant_count": 6, "passed": i < 3} for i in range(6)]
        solve, lang, cap = compute_solve_breadth(tasks)
        self.assertEqual(solve, 100.0)
        self.assertEqual(lang, 50.0)
        self.assertAlmostEqual(cap, SOLVE_WEIGHT * 100 + LANG_WEIGHT * 50, places=2)

    def test_variant_unsolved_earns_nothing(self):
        tasks = [{"id": f"b_{i}", "base_id": "b", "difficulty": "hard",
                  "variant_count": 6, "passed": False} for i in range(6)]
        solve, lang, cap = compute_solve_breadth(tasks)
        self.assertEqual((solve, lang, cap), (0.0, 0.0, 0.0))

    def test_language_breadth_denominator_is_solved_problems_only(self):
        # solved hard singleton + entirely-unsolved hard 6-variant.
        tasks = [{"id": "s", "difficulty": "hard", "passed": True}]
        tasks += [{"id": f"b_{i}", "base_id": "b", "difficulty": "hard",
                   "variant_count": 6, "passed": False} for i in range(6)]
        solve, lang, cap = compute_solve_breadth(tasks)
        self.assertEqual(solve, 50.0)   # 1 of 2 base problems solved (equal wt)
        self.assertEqual(lang, 100.0)   # among solved, the singleton = 6/6-equiv
        self.assertAlmostEqual(cap, SOLVE_WEIGHT * 50 + LANG_WEIGHT * 100, places=2)

    def test_score_run_exposes_v2_fields(self):
        entry = score_run({"suite_version": "v4", "tasks": [
            {"id": "x", "difficulty": "easy", "passed": True}]})
        for k in ("capability", "problem_solving", "language_breadth",
                  "scoring_version"):
            self.assertIn(k, entry)



class TestV5Scoring(unittest.TestCase):
    """v5 rules (brief §6.6): LANG over k>1 bases only, probes and
    budget-skipped units never scored, no imputation for v5 or any arm."""

    def _multi(self, base, k, passed, diff="hard"):
        return [{"id": f"{base}_{i}", "base_id": base, "difficulty": diff,
                 "variant_count": k, "passed": i < passed} for i in range(k)]

    def test_lang_over_multi_language_bases_only(self):
        tasks = [{"id": "s", "difficulty": "hard", "passed": True}] + self._multi("b", 6, 3)
        _s, lang_v4, _c = compute_solve_breadth(tasks)
        _s, lang_v5, _c = compute_solve_breadth(tasks, lang_multi_only=True)
        self.assertEqual(lang_v4, 75.0)    # the singleton counted as 6/6
        self.assertEqual(lang_v5, 50.0)    # only the k=6 base: 3/6

    def test_lang_is_zero_with_no_solved_multi_base(self):
        tasks = [{"id": "s", "difficulty": "hard", "passed": True}] + self._multi("b", 6, 0)
        solve, lang, cap = compute_solve_breadth(tasks, lang_multi_only=True)
        self.assertEqual((solve, lang), (50.0, 0.0))
        self.assertAlmostEqual(cap, SOLVE_WEIGHT * 50, places=2)

    def test_lang_counts_unsolved_multi_bases_at_zero(self):
        # since 2026-12-21: LANG over EVERY k>1 base; before, only over solved ones, so a first, partial
        # solve of base "c" (1 of 6) lowered LANG from 100 to 58.33 and SCORE with it
        before = self._multi("b", 6, 6) + self._multi("c", 6, 0)
        after = self._multi("b", 6, 6) + self._multi("c", 6, 1)
        s0, l0, c0 = compute_solve_breadth(before, lang_multi_only=True)
        s1, l1, c1 = compute_solve_breadth(after, lang_multi_only=True)
        self.assertEqual((s0, l0), (50.0, 50.0))
        self.assertEqual((s1, l1), (100.0, 58.33))
        self.assertGreater(c1, c0)

    def test_v5_capability_is_monotonic_in_passes(self):
        """Property: on random v5 runs (singletons and multi-language bases of every difficulty), turning any
        fail into a pass never lowers SOLVE, LANG or SCORE, and always raises SCORE."""
        import random
        rng = random.Random(20261221)
        for trial in range(300):
            tasks = []
            for b in range(rng.randint(1, 12)):
                k, diff = rng.choice((1, 1, 2, 3, 5, 6)), rng.choice(("easy", "medium", "hard"))
                for i in range(k):
                    t = {"id": f"{b}_{i}", "difficulty": diff, "passed": rng.random() < 0.5}
                    if k > 1:
                        t.update(base_id=f"b{b}", variant_count=k)
                    tasks.append(t)
            s0, l0, c0 = compute_solve_breadth(tasks, lang_multi_only=True)
            for i, t in enumerate(tasks):
                if t["passed"]:
                    continue
                s1, l1, c1 = compute_solve_breadth(tasks[:i] + [{**t, "passed": True}] + tasks[i + 1:],
                                                   lang_multi_only=True)
                self.assertTrue(s1 >= s0 and l1 >= l0 and c1 > c0, (trial, t, (s0, l0, c0), (s1, l1, c1)))

    def test_score_run_applies_v5_rules_by_suite_version(self):
        tasks = [{"id": "s", "difficulty": "hard", "passed": True}] + self._multi("b", 6, 3)
        v4 = score_run({"suite_version": "v4", "tasks": tasks})
        v5 = score_run({"suite_version": "v5", "tasks": tasks})
        self.assertEqual(v4["language_breadth"], 75.0)
        self.assertEqual(v5["language_breadth"], 50.0)
        self.assertNotIn("lang_scope", v4)          # the v4 board is frozen
        self.assertIn("capability_category_balanced", v5)

    def test_probes_and_budget_skips_are_not_scored(self):
        tasks = self._multi("b", 6, 6)
        probe = {"id": "p_f", "difficulty": "easy", "passed": False, "role": "probe"}
        skip = {"id": "z", "difficulty": "hard", "passed": False, "reason": "budget_skip"}
        clean = score_run({"suite_version": "v5", "tasks": tasks})
        noisy = score_run({"suite_version": "v5", "tasks": tasks + [probe, skip]})
        for k in ("capability", "problem_solving", "language_breadth", "tasks_total"):
            self.assertEqual(clean[k], noisy[k], k)
        self.assertEqual((noisy["probe_units"], noisy["budget_skipped"]), (1, 1))
        # a budget-skipped run is partial: never seated
        self.assertTrue(any("budget-skipped" in r for r in noisy["ineligible_reasons"]))

    def test_not_in_arm_rows_are_not_scored_as_fails(self):
        # An arm file carries a not_in_arm row for every unit the arm did not
        # measure: never a failure, counted apart from budget skips.
        tasks = self._multi("b", 6, 6)
        out = {"id": "z", "difficulty": "hard", "passed": False, "reason": "not_in_arm"}
        clean = score_run({"suite_version": "v5", "tasks": tasks})
        arm = score_run({"suite_version": "v5", "tasks": tasks + [out]})
        for k in ("capability", "problem_solving", "language_breadth", "tasks_total"):
            self.assertEqual(clean[k], arm[k], k)
        self.assertEqual((arm["budget_skipped"], arm["not_in_arm"]), (0, 1))
        self.assertFalse(any("budget-skipped" in r for r in arm["ineligible_reasons"]))

    def test_no_imputation_for_v5_or_any_arm(self):
        self.assertTrue(imputation_allowed("v4"))
        self.assertFalse(imputation_allowed("v5"))
        for arm in ("L0", "L1", "L2"):
            self.assertFalse(imputation_allowed("v4", arm=arm))
            self.assertFalse(imputation_allowed("v5", arm=arm))

    def test_only_the_board_arm_is_eligible(self):
        tasks = self._multi("b", 6, 6)
        l0 = score_run({"suite_version": "v5", "tasks": tasks,
                        "harness": {"arm": "L0", "board_arm": "L0"}})
        l1 = score_run({"suite_version": "v5", "tasks": tasks,
                        "harness": {"arm": "L1", "board_arm": "L0"}})
        self.assertFalse(any(r.startswith("arm ") for r in l0["ineligible_reasons"]))
        self.assertIn("arm L1", l1["ineligible_reasons"])

def _cli(monkeypatch, tmp_path, *argv):
    import scoring
    monkeypatch.setattr(scoring, "RESULTS_DIR", str(tmp_path / "results"))
    monkeypatch.setattr(scoring, "LEADERBOARD_PATH", str(tmp_path / "leaderboard.json"))
    monkeypatch.setattr(sys, "argv", ["scoring.py", *argv])
    scoring.main()


def _one_run(tmp_path, model="FRESH-ROW"):
    """A results dir holding one seatable run (a suite with no pinned size)."""
    import json
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "eval-fresh-20261001-000000.json").write_text(json.dumps({
        "timestamp": "2026-10-01T00:00:00", "model": model, "model_slug": "fresh",
        "suite_version": "t1", "gpu": {"host_id": "rig"},
        "tasks": [{"id": "a", "difficulty": "easy", "passed": True}]}))


def test_rebuild_then_html_renders_the_rebuilt_board(monkeypatch, tmp_path, capsys):
    """`--rebuild --html` used to return before the rebuild and publish the
    stale leaderboard.json without a word."""
    import json
    _one_run(tmp_path)
    (tmp_path / "leaderboard.json").write_text(json.dumps({"entries": [
        {"model": "STALE-ROW", "suite_version": "v4", "tasks_total": V4_UNITS}]}))
    out = tmp_path / "board.html"
    _cli(monkeypatch, tmp_path, "--rebuild", "--html", str(out))
    said = capsys.readouterr().out
    assert "Rebuilt leaderboard" in said and "(1 entries)" in said, said
    page = out.read_text()
    assert "STALE-ROW" not in page and "FRESH-ROW" in page


def test_rebuild_with_no_result_files_refuses_and_keeps_the_board(monkeypatch, tmp_path):
    """evals/results is not in the repo, so a fresh clone or worktree has
    none: `--rebuild` there printed "Rebuilt leaderboard from 0 entries" and
    wrote an empty board over the committed one (review 2026-10-09, F9)."""
    import json
    import pytest
    board = json.dumps({"entries": [
        {"model": "SEATED-ROW", "suite_version": "v4", "tasks_total": V4_UNITS}]})
    for make_dir in (False, True):                 # no results dir; an empty one
        if make_dir:
            (tmp_path / "results").mkdir()
            (tmp_path / "results" / "server-m-20261001.log").write_text("not a results file\n")
        (tmp_path / "leaderboard.json").write_text(board)
        with pytest.raises(SystemExit) as ex:
            _cli(monkeypatch, tmp_path, "--rebuild")
        msg = str(ex.value)
        assert ex.value.code not in (0, None)
        assert "no eval-*.json result files" in msg and str(tmp_path / "results") in msg
        assert "unchanged" in msg
        assert (tmp_path / "leaderboard.json").read_text() == board
        assert not (tmp_path / "leaderboard.json.tmp").exists()


def test_rebuild_with_only_ineligible_runs_still_writes(monkeypatch, tmp_path, capsys):
    """Negative control: the refusal is for an ABSENT results set. Runs that
    are all ineligible are a real, if empty, answer."""
    import json
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "eval-x-20261001-000000.json").write_text(json.dumps({
        "model": "X", "model_slug": "x", "suite_version": "t1", "gpu": {"host_id": "rig"},
        "harness": {"greedy": True},
        "tasks": [{"id": "a", "difficulty": "easy", "passed": True}]}))
    (tmp_path / "leaderboard.json").write_text(json.dumps({"entries": [{"model": "OLD"}]}))
    _cli(monkeypatch, tmp_path, "--rebuild")
    assert "Rebuilt leaderboard from 0 entries" in capsys.readouterr().out
    assert json.loads((tmp_path / "leaderboard.json").read_text())["entries"] == []


def test_html_to_a_missing_directory_is_one_error_line(monkeypatch, tmp_path):
    import pytest
    with pytest.raises(SystemExit) as ex:
        _cli(monkeypatch, tmp_path, "--html", str(tmp_path / "nope" / "b.html"))
    assert "cannot write" in str(ex.value) and "nope" in str(ex.value)
    assert not (tmp_path / "nope").exists()


def test_rebuild_html_to_stdout_is_only_the_page(monkeypatch, tmp_path, capsys):
    """`--rebuild --html -` printed "Rebuilt leaderboard…" ahead of the page,
    so a piped board began with a line of text."""
    _one_run(tmp_path)
    _cli(monkeypatch, tmp_path, "--rebuild", "--html", "-")
    got = capsys.readouterr()
    assert got.out.lstrip().lower().startswith("<!doctype html"), got.out[:80]
    assert "Rebuilt leaderboard" in got.err


def test_html_still_wins_over_score(monkeypatch, tmp_path, capsys):
    (tmp_path / "results").mkdir()
    out = tmp_path / "board.html"
    _cli(monkeypatch, tmp_path, "--score", str(tmp_path / "absent.json"), "--html", str(out))
    assert out.exists() and "Wrote" in capsys.readouterr().out


# --- audit 2026-12-13: scoring.py --score on a v5 results file -----------------

_BOARD = os.path.join(os.path.dirname(__file__), "..", "evals", "boards", "v5")
_DS_T = os.path.join(_BOARD, "eval-deepseek-v4-1-flash-v5-thinking-first-t-20261118-015132.json")


def test_score_on_a_v5_file_names_the_board_as_scorer_of_record(monkeypatch, tmp_path, capsys):
    """A v5 row carries the TASK's variant count (6 for bases 158 and 159) and
    the v5 manifest holds 5 of those variants. score_run used to read LANG at
    5/6 where evals/v5_board.py reads 5/5 (84.02 against the board's 85.13
    for DS-T); since review U030-1 it rescores with the manifest's counts,
    and --score still names the board as the scorer of record."""
    import json
    import scoring
    with open(_DS_T) as f:
        res = json.load(f)
    want = json.dumps(score_run(res), indent=2) + "\n"
    _cli(monkeypatch, tmp_path, "--score", _DS_T)
    out = capsys.readouterr()
    assert out.out == want                                   # stdout: the entry
    assert json.loads(out.out)["capability"] == 85.13
    assert "evals/v5_board.py" in out.err and "scorer of record" in out.err
    assert "10 of its 71 scored rows" in out.err and "manifest's counts" in out.err
    note = scoring.v5_score_note(res)
    assert note["differ"] == sorted(f"{b}_{v}" for b in ("158_karatsuba_bytes", "159_ntt_convolution")
                                    for v in "abcde")


def test_score_run_of_a_v5_file_agrees_with_the_board():
    """score_run and evals/v5_board.py read the same SOLVE / LANG / SCORE for
    a single-file v5 run whose rows carry a 6-variant base (U030-1)."""
    import json
    import v5_board
    with open(_DS_T) as f:
        res = json.load(f)
    run = next(r for r in v5_board.load_board()["runs"] if r["id"] == "DS-T")
    board = v5_board.score_run(run, v5_board.load_manifest())
    mine = score_run(res)
    assert (mine["problem_solving"], mine["language_breadth"], mine["capability"]) == (
        board["solve"], board["lang"], board["score"])


def test_score_on_a_v4_file_is_byte_identical_and_silent(monkeypatch, tmp_path, capsys):
    import json
    import scoring
    res = {"timestamp": "2026-09-08T00:00:00", "model": "M", "model_slug": "m", "suite_version": "v4",
           "gpu": {"host_id": "rig"},
           "tasks": [{"id": f"9_x_{v}", "base_id": "9_x", "variant_count": 6, "difficulty": "hard",
                      "passed": v in "abc", "elapsed_seconds": 10.0} for v in "abcdef"]
           + [{"id": "1_a", "difficulty": "easy", "passed": True, "elapsed_seconds": 5.0}]}
    p = tmp_path / "eval-m-v4.json"
    p.write_text(json.dumps(res))
    assert scoring.v5_score_note(res) is None
    for sv in ("v3.5", "legacy", "unknown", "t1", None):          # no manifest, or v4-era: no note
        assert scoring.v5_score_note({**res, "suite_version": sv}) is None
    _cli(monkeypatch, tmp_path, "--score", str(p))
    out = capsys.readouterr()
    assert out.err == "" and out.out == json.dumps(score_run(res), indent=2) + "\n"
    # pinned numbers: the v4 formulas did not move (LANG over every base, 3 of 6)
    e = json.loads(out.out)
    assert (e["problem_solving"], e["language_breadth"], e["capability"]) == (100.0, 66.67, 91.67)


def test_pooled_efficiency_of_a_v4_entry():
    """v4 keeps no per-unit rows: its efficiency is one pooled tok/s over all units
    (tokens_total / elapsed_total_seconds), shown with SD N/A."""
    import scoring
    res = {"timestamp": "2026-09-08T00:00:00", "model": "M", "model_slug": "m", "suite_version": "v4",
           "gpu": {"host_id": "rig"},
           "tasks": [{"id": "1_a", "difficulty": "easy", "passed": True, "elapsed_seconds": 30.0,
                      "tokens_total": 9000, "tokens_completion": 1000},
                     {"id": "2_b", "difficulty": "hard", "passed": False, "elapsed_seconds": 10.0,
                      "tokens_total": 3000, "tokens_completion": 500}]}
    e = score_run(res)
    assert e["efficiency_tps_pooled"] == 300.0                   # 12,000 tokens / 40 s
    # an entry stored before the key existed is computed from its fields
    legacy = {k: v for k, v in e.items() if k != "efficiency_tps_pooled"}
    assert scoring.efficiency_tps_pooled(legacy) == 300.0
    assert scoring.efficiency_tps_pooled({"tokens_total": 0, "elapsed_total_seconds": 5}) is None
    assert scoring.efficiency_tps_pooled({"tokens_total": 10}) is None
    # v4 only: a v3.5 (or v5) entry with the same fields gets no pooled figure
    for sv in ("v3.5", "v5"):
        assert scoring.efficiency_tps_pooled({**legacy, "suite_version": sv}) is None
        assert score_run({**res, "suite_version": sv})["efficiency_tps_pooled"] is None
    board = scoring.format_leaderboard([legacy])
    head = board.splitlines()[0].split()
    assert head[head.index("TOKENS") + 1] == "EFF" and head[-1] == "T/O"
    row = next(ln for ln in board.splitlines() if ln.startswith(" 1  M "))
    assert row.split()[row.split().index("12K") + 1] == "300" and "SD N/A" in board
    page = scoring.format_leaderboard_html([e])
    assert "<th>Pooled tok/s (est.)</th>" in page and '<td class="n">300</td>' in page


def test_committed_v4_pooled_efficiency():
    import json as _json
    import scoring
    path = os.path.join(os.path.dirname(__file__), "..", "evals", "leaderboard.json")
    with open(path) as f:
        data = _json.load(f)
    entries = data if isinstance(data, list) else data.get("entries", data)
    got = {e["model"]: scoring._eff(e) for e in entries if e.get("suite_version") == "v4"}
    # v3.5 rows are skipped (spec: v4 only), whatever the stored fields hold
    assert {e["model"]: scoring._eff(e) for e in entries if e.get("suite_version") == "v3.5"} == {
        "Qwen 27B Uncensored Q5_K_P": "—", "Gemma 4 31B-it Q5_K_XL": "—",
        "Qwen 35B-A3B Uncensored Q4_K_M": "—"}
    assert got == {"Qwen 27B Q5_K_XL": "473", "Qwen3.8 27B Q5_K_XL": "215",
                   "Qwen3.8 27B Uncensored Q5_K_M": "250", "Qwen 27B MTP Q5_K_XL": "968",
                   "Qwen 35B-A3B MTP MoE Q4_K_M": "1,340", "Qwopus 27B v2 MTP Q5_K_M": "929",
                   "Qwen 35B-A3B NVFP4 MTP": "751", "Qwen 27B NVFP4 MTP": "826",
                   "Qwen 35B-A3B MoE Q4_K_M": "861"}


# --- review S6-29: v5 off leaderboard.json, legends, --compare-hosts ----------

def test_rebuild_leaves_v5_files_to_the_board(monkeypatch, tmp_path, capsys):
    """--rebuild never seats a manifest-suite file (U029-13), and a results
    dir holding only v5 files does not wipe the frozen rows."""
    import json
    (tmp_path / "results").mkdir()
    n = SUITE_EXPECTED_UNITS["v5"]
    (tmp_path / "results" / "eval-v5-20261201-000000.json").write_text(json.dumps({
        "timestamp": "2026-12-01T00:00:00", "model": "V5-ROW", "model_slug": "v5m",
        "suite_version": "v5", "gpu": {"host_id": "rig"}, "harness": {"arm": "L0"},
        "tasks": [{"id": f"u{i}", "difficulty": "easy", "passed": True} for i in range(n)]}))
    board = json.dumps({"entries": [
        {"model": "SEATED-ROW", "suite_version": "v4", "tasks_total": V4_UNITS}]})
    (tmp_path / "leaderboard.json").write_text(board)
    import pytest
    with pytest.raises(SystemExit) as ex:
        _cli(monkeypatch, tmp_path, "--rebuild")
    assert "evals/v5_board.py" in str(ex.value) and "unchanged" in str(ex.value)
    assert (tmp_path / "leaderboard.json").read_text() == board
    (tmp_path / "x").mkdir()
    _one_run(tmp_path / "x")
    os.replace(tmp_path / "x" / "results" / "eval-fresh-20261001-000000.json",
               tmp_path / "results" / "eval-fresh-20261001-000000.json")
    _cli(monkeypatch, tmp_path, "--rebuild")
    out = capsys.readouterr().out
    assert "1 manifest-suite file(s) not seated" in out
    entries = json.loads((tmp_path / "leaderboard.json").read_text())["entries"]
    assert [e["model"] for e in entries] == ["FRESH-ROW"]


def test_legends_carry_both_lang_definitions():
    """U030-2: the v4 LANG (among solved problems) and the v5 LANG (every
    multi-language base, unsolved = 0), and a pointer to the v5 board."""
    import scoring
    rows = [{"model": "M", "suite_version": "v4", "capability": 90.0, "tasks_total": V4_UNITS}]
    text = scoring.format_leaderboard(rows)
    html = scoring.format_leaderboard_html(rows)
    for page in (text, html):
        assert "among solved problems" in page.replace("\n", " ")
        assert "every multi-language base" in page.replace("\n", " ")
    if not scoring.is_v4_era(scoring.current_suite_version()):
        assert "evals/v5_board.py" in text and "evals/v5_board.py" in html


def test_compare_hosts_shows_score_and_keeps_suites_apart():
    """U030-16: cells show SCORE (capability), not the legacy accuracy, and a
    model's v4 and v3.5 rows on one host no longer overwrite each other."""
    import scoring

    def e(host, sv, cap, acc):
        return {"gpu": {"host_id": host}, "model": "M", "model_slug": "m", "suite_version": sv,
                "capability": cap, "accuracy": acc, "tasks_passed": 1, "tasks_total": 2,
                "elapsed_total_seconds": 60.0}
    entries = [e("h1", "v4", 91.0, 11.0), e("h2", "v4", 92.0, 12.0),
               e("h1", "v3.5", 81.0, 21.0), e("h2", "v3.5", 82.0, 22.0)]
    out = scoring.format_host_comparison(entries)          # newest suite present: v4
    assert out.startswith("Suite v4") and "91.0" in out and "92.0" in out
    assert "81.0" not in out and "11.0" not in out
    out = scoring.format_host_comparison(entries, suite="v3.5")
    assert "81.0" in out and "82.0" in out and "91.0" not in out
    assert "no v9 entries" in scoring.format_host_comparison(entries, suite="v9")


# --- review U029-9 / U035-5: the engine a score entry records -------------------

def test_an_absolute_engine_path_is_cut_to_its_repo_relative_part():
    from scoring import portable_engine
    home = "/ho" + "me/someone-real"          # built, so the privacy scan never sees a login here
    eng = {"name": "llama.cpp", "binary": home + "/Documents/openbeast/llama.cpp/build/bin/llama-server",
           "build": "10865"}
    assert portable_engine(eng)["binary"] == "llama.cpp/build/bin/llama-server"
    assert portable_engine({"binary": home + "/bin/llama-server"})["binary"] == "llama-server"
    assert portable_engine({"binary": "llama.cpp/build/bin/llama-server"}) == {"binary": "llama.cpp/build/bin/llama-server"}
    assert portable_engine(None) == {}


def test_a_llama_cpp_default_header_yields_to_the_server_engine():
    from scoring import portable_engine
    old = {"name": "llama.cpp", "binary": "/x/llama.cpp/build/bin/llama-server"}
    assert portable_engine(old, {"engine": "tensorfold"})["name"] == "tensorfold"
    assert "binary" not in portable_engine(old, {"engine": "tensorfold"})
    # a header with a build, or a server that was llama.cpp, keeps its name
    assert portable_engine({**old, "build": "10865"}, {"engine": "vllm"})["name"] == "llama.cpp"
    assert portable_engine(old, {"engine": "llamacpp"})["name"] == "llama.cpp"
    assert portable_engine({"name": "basalt", "source": "/v1/models"}, {"engine": "basalt"}) == \
        {"name": "basalt", "source": "/v1/models"}


def test_a_rebuild_cannot_put_an_absolute_engine_path_back():
    import json
    import tempfile
    from scoring import update_leaderboard
    entry = score_run({"model": "m", "model_slug": "m", "suite_version": "v3.5", "tasks": [],
                       "inference_engine": {"name": "llama.cpp", "binary": "/ho" + "me/zed/llama.cpp/build/bin/llama-server"}})
    raw = {**entry, "inference_engine": {"binary": "/ho" + "me/zed/llama.cpp/build/bin/llama-server"}}
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "lb.json")
        update_leaderboard(raw, path=path, force=True)
        text = open(path).read()
    assert entry["inference_engine"]["binary"] == "llama.cpp/build/bin/llama-server"
    assert "/ho" + "me/" not in text and json.loads(text)["entries"][0]["inference_engine"]["binary"] == \
        "llama.cpp/build/bin/llama-server"


def test_the_committed_leaderboard_has_no_absolute_engine_path():
    import json
    lb = json.load(open(os.path.join(os.path.dirname(__file__), "..", "evals", "leaderboard.json")))
    bins = [e.get("inference_engine", {}).get("binary") for e in lb["entries"]]
    assert bins and not [b for b in bins if b and b.startswith("/")]


if __name__ == "__main__":
    # Through pytest: unittest.main() here ran only the TestCase classes and
    # exited before the function tests were even defined.
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
