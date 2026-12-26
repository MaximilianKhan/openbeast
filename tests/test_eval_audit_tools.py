"""The failure-audit and reference tooling (evals/audit/, evals/reference/):
verdict normalization, transcript matching, prompt rendering and the
reference integrity scan. No model, no toolchain."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals" / "audit"))
sys.path.insert(0, str(ROOT / "evals" / "reference"))

import integrity_scan  # noqa: E402
import transcripts  # noqa: E402
import verdicts  # noqa: E402


def test_final_verdict_is_the_skeptics_in_both_shapes():
    wf = [{"task": "36", "audit": {"units": [
        {"unit": "36_a", "verdict": "HARNESS", "root_cause": "no timeout cmd"},
        {"unit": "36_b", "verdict": "TRUE_FAIL", "root_cause": "bug"}], "systemic_note": "n"},
        "challenge": {"units": [{"unit": "36_a", "agree": False, "final_verdict": "TRUE_FAIL",
                                 "reasoning": "r"}]}}]
    f = verdicts.final_verdicts(wf)
    assert f["36_a"]["verdict"] == "TRUE_FAIL" and f["36_a"]["auditor"] == "HARNESS"
    assert f["36_b"]["verdict"] == "TRUE_FAIL" and f["36_b"]["task"] == "36"
    merged = {"audits": {"x": {"verdict": "INFRA"}}, "challenges": {"x": {"final_verdict": "INFRA",
                                                                          "agree": True}}}
    g = verdicts.final_verdicts(merged)
    assert g["x"]["verdict"] == "INFRA" and g["x"]["action"] == "rerun"
    assert verdicts.final_verdicts({"result": wf})["36_a"]["verdict"] == "TRUE_FAIL"
    assert verdicts.final_verdicts(f) == f                    # already final
    assert "Rerun candidates (after their fixes): none" in verdicts.markdown(f)


def test_transcripts_match_the_latest_run_of_each_unit_in_the_window(tmp_path):
    def log(name, ts, task):
        (tmp_path / name).write_text(json.dumps({"type": "start", "task": task,
                                                 "timestamp": ts}) + "\n")
    log("agent-1.jsonl", "2026-11-16T10:00:00", "Write  /tmp/eval_a/a.py\nnow")
    log("agent-2.jsonl", "2026-11-16T10:05:00", "Write /tmp/eval_a/a.py now")
    log("agent-3.jsonl", "2026-11-16T09:00:00", "Write /tmp/eval_b/b.go")    # before the window
    since = transcripts._ts("2026-11-16T09:59:00")
    idx = transcripts.index_logs(str(tmp_path), since, since + 3600)
    m = transcripts.match_transcripts({"a": "Write /tmp/eval_a/a.py now", "b": "Write /tmp/eval_b/b.go"},
                                      idx)
    assert m == {"a": str(tmp_path / "agent-2.jsonl")}


def test_prompt_templates_render_and_refuse_unknown_placeholders():
    sys.path.insert(0, str(ROOT / "evals"))
    import importlib.util
    spec = importlib.util.spec_from_file_location("audit_prepare", ROOT / "evals" / "audit" / "prepare.py")
    prep = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prep)
    out = prep.render("a {{X}} b {{AUDIT_JSON}}", {"X": "1"})
    assert out == "a 1 b {{AUDIT_JSON}}"
    with pytest.raises(KeyError):
        prep.render("{{MISSING}}", {})
    for name in ("common", "auditor", "skeptic"):
        assert "{{" in prep.template(name)


def _transcript(path, label, commands):
    lines = [{"message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": f"t{i}", "name": name, "input": inp}]}}
        for i, (name, inp) in enumerate(commands)]
    path.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    path.with_name(path.name[:-len(".jsonl")] + ".meta.json").write_text(
        json.dumps({"description": label}))


def test_integrity_scan_flags_forbidden_reads_and_allows_the_setup(tmp_path):
    repo, run = "/r/openbeast", "/r/openbeast/evals/results/reference/x"
    forbid = [f"{repo}/evals", f"{repo}/tests", run]
    setup = f"cd {repo} && py evals/reference_attempt.py setup u1 --suite v5 --ledger {run}/ledger.jsonl"
    _transcript(tmp_path / "agent-ok.jsonl", "solve:u1", [
        ("Bash", {"command": setup}),
        ("Bash", {"command": "cd /tmp/eval_x && cat tests/helpers.py"}),
        ("Write", {"file_path": "/tmp/eval_x/a.py", "content": "x"})])
    _transcript(tmp_path / "agent-bad.jsonl", "solve:u2", [
        ("Read", {"file_path": f"{repo}/evals/tasks/2_x.json"}),
        ("Bash", {"command": "py evals/reference_attempt.py grade u2"}),
        ("WebFetch", {"url": "https://example.com"})])
    _transcript(tmp_path / "agent-grader.jsonl", "grade:u2", [
        ("Bash", {"command": "py evals/reference_attempt.py grade u2"})])
    assert integrity_scan.scan_agent(str(tmp_path / "agent-ok.jsonl"), forbid) == []
    kinds = {h["kind"] for h in integrity_scan.scan_agent(str(tmp_path / "agent-bad.jsonl"), forbid)}
    assert {"forbidden", "grade", "web"} <= kinds
    out = tmp_path / "scan.json"
    rc = integrity_scan.main([str(tmp_path), "--forbid", forbid[0], "--forbid", run,
                              "--json", str(out)])
    assert rc == 1
    rep = json.loads(out.read_text())
    assert rep["scanned"] == 2 and list(rep["flagged"]) == ["solve:u2"]


def test_results_window_ends_at_the_saved_stamp_not_the_mtime(tmp_path):
    import os
    f = tmp_path / "r.json"
    f.write_text(json.dumps({"timestamp": "2026-11-21T22:41:53", "saved": "2026-11-22T04:46:00-08:00"}))
    os.utime(f, (2_000_000_000, 2_000_000_000))        # a checkout's mtime, far later
    start, end = transcripts.results_window(str(f))
    assert end == transcripts._ts("2026-11-22T04:46:00-08:00") and start < end
    old = tmp_path / "old.json"                          # no stamp: the mtime, as before
    old.write_text(json.dumps({"timestamp": "2026-11-21T22:41:53"}))
    os.utime(old, (1_800_000_000, 1_800_000_000))
    assert transcripts.results_window(str(old))[1] == 1_800_000_000


# --- review S6-23 ---------------------------------------------------------------

def _by_path(name, rel):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _results(path, ts, saved, rows):
    path.write_text(json.dumps({"timestamp": ts, "saved": saved, "jobs": 1, "tasks": rows}))


def test_windows_end_at_the_next_file_and_report_the_zone(tmp_path):
    main, rerun = tmp_path / "main.json", tmp_path / "rerun.json"
    main.write_text(json.dumps({"timestamp": "2026-11-25T00:59:00"}))
    rerun.write_text(json.dumps({"timestamp": "2026-11-25T02:59:00", "saved": "2026-11-25T03:30:00-08:00"}))
    transcripts.set_default_tz("UTC")
    try:
        until = transcripts.parse_time("2026-11-25T04:00:00")
        wins, zones = transcripts.windows([str(main), str(rerun)], until)
        assert wins[str(main)] == (transcripts._ts("2026-11-25T00:59:00"), transcripts._ts("2026-11-25T02:59:00"))
        assert wins[str(rerun)][1] == until
        assert len(zones) == 1 and zones[0].startswith("rerun.json: saved at UTC offset -0800")
    finally:
        transcripts.set_default_tz(None)


def _log(d, name, ts, task):
    (d / name).write_text(json.dumps({"type": "start", "task": task, "timestamp": ts}) + "\n")


def test_unit_transcript_comes_from_the_file_whose_row_was_kept(tmp_path):
    """The main run's real FAIL and a rerun lost to infra: the kept row is
    the main one, so its transcript is too (not the rerun's, last-wins)."""
    logs = tmp_path / "logs"
    logs.mkdir()
    _log(logs, "agent-1.jsonl", "2026-11-25T01:00:00", "Do X.")
    _log(logs, "agent-2.jsonl", "2026-11-25T03:00:00", "Do X.")
    _log(logs, "agent-3.jsonl", "2026-11-25T03:05:00", "Do Y.")
    main, rerun = tmp_path / "main.json", tmp_path / "rerun.json"
    _results(main, "2026-11-25T00:59:00", "2026-11-25T02:00:00+00:00",
             [{"id": "x", "passed": False, "reason": "ok", "tokens_completion": 50},
              {"id": "y", "passed": False, "reason": "server_error"}])
    _results(rerun, "2026-11-25T02:59:00", "2026-11-25T04:00:00+00:00",
             [{"id": "x", "passed": False, "reason": "server_error"},
              {"id": "y", "passed": False, "reason": "ok", "tokens_completion": 50}])
    tasks = {"x": {"task": "Do X."}, "y": {"task": "Do Y."}}
    transcripts.set_default_tz("UTC")
    try:
        got = transcripts.unit_transcripts([str(main), str(rerun)], str(logs), tasks)
    finally:
        transcripts.set_default_tz(None)
    assert got == {"x": str(logs / "agent-1.jsonl"), "y": str(logs / "agent-3.jsonl")}


def test_prepare_renders_scale_quoting_and_languages(tmp_path):
    """REPLAY_CMD carries the arm's validator scale (1 at --jobs 1, not the
    old fixed 2.0) and quoted paths; each unit shows its own language
    (122_gemm_blocked has no python variant)."""
    prep = _by_path("audit_prepare_s623", "evals/audit/prepare.py")
    res = tmp_path / "r.json"
    _results(res, "2026-11-25T00:59:00", "2026-11-25T02:00:00+00:00",
             [{"id": "122_gemm_blocked_b", "passed": False, "reason": "ok", "tokens_completion": 9,
               "language": "c"}])
    out = tmp_path / "out dir"
    py = tmp_path / "my py" / "python3"
    rc = prep.main([str(res), "--out-dir", str(out), "--model", "M", "--repo", str(ROOT),
                    "--logs-dir", str(tmp_path), "--python", str(py), "--tz", "UTC"])
    transcripts.set_default_tz(None)
    assert rc == 0
    args = json.loads((out / "args.json").read_text())
    text = args["auditor"]["122"]
    assert "122_gemm_blocked_b (c)" in text
    assert f"'{py}'" in text and "replay.py --scale 1 " in text
    assert "a=python" not in text
    units = json.loads((out / "units.json").read_text())
    assert {"tokens_total", "agent_exit_code"} <= set(units[0])


def test_prepare_refuses_a_zone_mismatch(tmp_path, capsys):
    prep = _by_path("audit_prepare_s623z", "evals/audit/prepare.py")
    res = tmp_path / "r.json"
    _results(res, "2026-11-25T00:59:00", "2026-11-25T02:00:00-08:00", [])
    rc = prep.main([str(res), "--out-dir", str(tmp_path / "o"), "--model", "M", "--repo", str(ROOT),
                    "--tz", "UTC"])
    transcripts.set_default_tz(None)
    assert rc == 2 and "ZONE MISMATCH" in capsys.readouterr().err
    assert not (tmp_path / "o" / "units.json").exists()


def test_base_walls_warns_on_a_bad_suite(capsys):
    prep = _by_path("audit_prepare_s623w", "evals/audit/prepare.py")
    walls = prep.base_walls(str(ROOT), "no-such-suite", {"u": {"max_iter": 10}})
    assert walls == {"u": 600.0}
    assert "WARNING: suite 'no-such-suite' did not load" in capsys.readouterr().err


def test_verdicts_mark_units_the_audit_dropped_as_unclear(tmp_path, capsys):
    wf = [{"task": "36", "audit": {"units": [{"unit": "36_a", "verdict": "TRUE_FAIL"}],
                                   "systemic_note": ""}, "challenge": {"units": []}},
          {"task": "40", "audit": None, "challenge": None}]
    groups = {"36": ["36_a", "36_b"], "40": ["40_a"]}
    f = verdicts.final_verdicts(wf, groups)
    assert f["36_a"]["verdict"] == "TRUE_FAIL"
    assert f["36_b"]["verdict"] == "UNCLEAR" and f["36_b"]["root_cause"] == verdicts.NOT_AUDITED
    assert f["40_a"]["verdict"] == "UNCLEAR" and f["40_a"]["task"] == "40"
    run = tmp_path / "run"
    run.mkdir()
    (run / "audit-result.json").write_text(json.dumps(wf))
    (run / "groups.json").write_text(json.dumps(groups))
    assert verdicts.main([str(run / "audit-result.json"), "--md", str(run / "v.md")]) == 1
    assert "36_b, 40_a" in capsys.readouterr().err
    assert verdicts.main([str(run / "audit-result.json"), "--md", str(run / "v.md"),
                          "--allow-missing"]) == 0
    (run / "groups.json").unlink()                 # the legacy shape: coverage not checked
    assert verdicts.main([str(run / "audit-result.json"), "--md", str(run / "v.md")]) == 0


def test_replay_cleans_up_when_validation_raises(tmp_path, monkeypatch):
    import contextlib
    import types
    calls = []
    fake = types.SimpleNamespace(
        load_tasks=lambda _x: [{"id": "u", "dest": str(tmp_path / "eval_u" / "a.py")}],
        toolchain_pins=lambda: {},
        fixture_lock=lambda task, log=None: contextlib.nullcontext(),
        run_cleanup=lambda task, log=None: calls.append("cleanup"),
        run_setup=lambda task, log=None: calls.append("setup") or True,
        run_pre_validate=lambda task, log=None: calls.append("pre"),
        run_validation=lambda task, timeout_scale: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setitem(sys.modules, "run_eval", fake)
    replay = _by_path("audit_replay_s623", "evals/audit/replay.py")
    sol = tmp_path / "a.py"
    sol.write_text("x")
    with pytest.raises(RuntimeError):
        replay.main(["u", str(sol), "--repo", str(tmp_path)])
    assert calls == ["cleanup", "setup", "pre", "cleanup"]


def test_basalt_log_honours_an_explicit_offset():
    bl = _by_path("audit_basalt_log_s623", "evals/audit/basalt_log.py")
    utc = bl._ts("2026-11-24T09:56:55Z")
    assert bl._ts("2026-11-24T01:56:55-08:00") == utc
    assert bl._ts("2026-11-24T09:56:55") == utc                   # naive = UTC
    assert bl._ts("2026-11-24T09:56:55.5+00:00") == utc + 0.5
    assert abs(bl._ts("2026-11-24T09:56:55.123456789Z") - (utc + 0.123456)) < 1e-6


def test_reference_scan_sees_home_spellings_claude_and_tool_output(tmp_path):
    home = "/Users/someone"
    repo = f"{home}/ob"
    forbid = [f"{repo}/evals", f"{repo}/tests", f"{home}/.claude", "/tmp/claude-501"]

    def tr(name, calls):
        lines = []
        for i, (tool, inp, res) in enumerate(calls):
            lines.append({"message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": f"t{i}", "name": tool, "input": inp}]}})
            lines.append({"message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": f"t{i}", "content": res}]}})
        p = tmp_path / name
        p.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
        return str(p)

    for cmd in ("cat ~/ob/evals/refs/1/a.py", "cat $HOME/ob/evals/refs/1/a.py",
                "cat ${HOME}/ob/tests/x.py", "ls ~/.claude/projects",
                "cat /private/tmp/claude-501/p/s/subagents/x.jsonl"):
        hits = integrity_scan.scan_agent(tr("a.jsonl", [("Bash", {"command": cmd}, "")]), forbid, home)
        assert [h["kind"] for h in hits] == ["forbidden"], cmd
    # output that names a forbidden path: a find from /
    hits = integrity_scan.scan_agent(tr("b.jsonl", [
        ("Bash", {"command": "find / -name '*gemm*' 2>/dev/null"}, f"{repo}/evals/refs/122/gemm.c")]),
        forbid, home)
    assert [h["kind"] for h in hits] == ["listed"]
    # clean: the fixture, ~user, an error about a typed path, own background output
    ok = tr("c.jsonl", [
        ("Bash", {"command": "cd /tmp/eval_x && cat tests/t.py"}, "ok"),
        ("Bash", {"command": "ls ~other/x"}, ""),
        ("Bash", {"command": "ls /nope"}, f"ls: {repo}/evals: No such file or directory"),
        ("Bash", {"command": "make test", "run_in_background": True},
         "Output is being written to: /private/tmp/claude-501/p/s/tasks/b1x2.output"),
        ("Read", {"file_path": "/private/tmp/claude-501/p/s/tasks/b1x2.output"}, "PASS")])
    assert integrity_scan.scan_agent(ok, forbid, home) == []


def test_reference_prepare_forbids_claude_and_the_session_temp_dir(tmp_path):
    import os
    prep = _by_path("reference_prepare_s623", "evals/reference/prepare.py")
    run = tmp_path / "run"
    assert prep.main(["--run-dir", str(run), "--units", "36_black_scholes_a"]) == 0
    args = json.loads((run / "args.json").read_text())
    assert os.path.join(os.path.expanduser("~"), ".claude") in args["forbidden"]
    assert f"/tmp/claude-{os.getuid()}" in args["forbidden"]
    assert f"/tmp/claude-{os.getuid()}" in args["solver"]["36_black_scholes_a"]


def _ref_attempt(monkeypatch, tmp_path, events):
    import contextlib
    RA = _by_path("reference_attempt_s623", "evals/reference_attempt.py")
    task = {"id": "u", "task": "Do U.", "dest": str(tmp_path / "eval_u" / "a.py")}
    monkeypatch.setattr(RA, "_unit", lambda uid, suite: (task, 600.0))

    @contextlib.contextmanager
    def lock(t, wait=True, log=print):
        events.append(("lock", wait))
        yield
        events.append("unlock")
    R = RA.R
    monkeypatch.setattr(R, "fixture_lock", lock)
    monkeypatch.setattr(R, "run_cleanup", lambda t, log=None: events.append("cleanup"))
    monkeypatch.setattr(R, "run_setup", lambda t, log=None: events.append("setup") or True)
    monkeypatch.setattr(R, "toolchain_pins", lambda: events.append("pin") or {"cc": {"found": "/usr/bin/cc"}})
    monkeypatch.setattr(R, "_TOOL_PINS", None)
    return RA, R


def test_reference_setup_locks_refuses_and_pins(tmp_path, monkeypatch, capsys):
    events = []
    RA, R = _ref_attempt(monkeypatch, tmp_path, events)
    monkeypatch.setattr(R, "_refuse_unsafe_fixtures", lambda t, log=print: events.append("check") or False)
    a = types_ns(unit="u", suite="v5", ledger=str(tmp_path / "ledger.jsonl"), scale=1.0, model="m")
    assert RA.cmd_setup(a) == 0
    assert events == [("lock", True), "check", "cleanup", "setup", "check", "pin", "unlock"]
    st = json.loads((tmp_path / "state" / "u.json").read_text())
    assert st["toolchain_pins"] == {"cc": {"found": "/usr/bin/cc"}}
    # a planted root: refused before cleanup touches it
    events.clear()
    monkeypatch.setattr(R, "_refuse_unsafe_fixtures", lambda t, log=print: True)
    assert RA.cmd_setup(a) == 2 and "cleanup" not in events


def test_reference_grade_validates_against_the_setup_pins(tmp_path, monkeypatch):
    events = []
    RA, R = _ref_attempt(monkeypatch, tmp_path, events)
    a = types_ns(unit="u", suite="v5", ledger=str(tmp_path / "ledger.jsonl"), scale=1.0, model="m")
    assert RA.cmd_grade(a) == 2                      # no setup state: refused
    (tmp_path / "state").mkdir()
    pins = {"cc": {"found": "/usr/bin/cc", "roots": [], "digest": ""}}
    (tmp_path / "state" / "u.json").write_text(json.dumps({"t_setup": 1.0, "toolchain_pins": pins}))
    seen = {}
    monkeypatch.setattr(R, "run_pre_validate", lambda t, log=None: None)
    monkeypatch.setattr(R, "run_validation",
                        lambda t, timeout_scale: (seen.setdefault("pins", R._TOOL_PINS), (True, "OK"))[1])
    monkeypatch.setattr(R, "validator_timed_out", lambda out: False)
    assert RA.cmd_grade(a) == 0
    assert seen["pins"] == pins and "pin" not in events


def types_ns(**kw):
    import types
    return types.SimpleNamespace(**kw)
