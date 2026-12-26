#!/usr/bin/env python3
"""evals/outpath.py and the tools that use it: a report flag never overwrites
eval data (audit 2026-12-13).

  - `overflow_audit.py --json A.json B.json` took A.json as the OUTPUT and
    replaced a results file with the entries list
  - the same class in ablation.py (--json A B C) and integrity_scan.py
  - refused: an input of the run (always), an existing results file, a path
    inside evals/results or evals/boards (unless the force flag)

Run: pytest tests/test_output_guard.py
"""

import importlib.util
import json
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "evals", "audit"))
sys.path.insert(0, os.path.join(REPO, "evals"))

import ablation  # noqa: E402
import outpath  # noqa: E402
import overflow_audit  # noqa: E402

# By path: evals/reference/ has an integrity_scan module of its own.
_spec = importlib.util.spec_from_file_location(
    "audit_integrity_scan_guard", os.path.join(REPO, "evals", "audit", "integrity_scan.py"))
integrity_scan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(integrity_scan)

ROW = {"id": "u1", "passed": False, "reason": "server_error", "api_errors": 3,
       "tokens_completion": 10, "elapsed_seconds": 50}


def results(path, **kw):
    path.write_text(json.dumps({"timestamp": "2026-12-01T10:00:00", "saved": "2026-12-01T11:00:00",
                                "suite_version": "v5", "tasks": [ROW], **kw}))
    return str(path)


def test_refuse_output_rules(tmp_path):
    a = results(tmp_path / "a.json")
    assert outpath.refuse_output(None) is None
    assert outpath.refuse_output(str(tmp_path / "new.json"), [a]) is None
    assert "INPUT" in outpath.refuse_output(a, [a])
    assert "INPUT" in outpath.refuse_output(a, [a], force=True)          # never forced
    link = tmp_path / "link.json"
    os.symlink(a, link)
    assert "INPUT" in outpath.refuse_output(str(link), [a])              # by real path
    assert "existing eval results file" in outpath.refuse_output(a, [])
    assert outpath.refuse_output(a, [], force=True) is None
    summ = tmp_path / "s.json"
    summ.write_text(json.dumps({"summary": {"total": 1}}))
    assert "existing eval results file" in outpath.refuse_output(str(summ))
    report = tmp_path / "old-report.json"
    report.write_text(json.dumps([{"file": "a.json"}]))
    assert outpath.refuse_output(str(report)) is None                    # an earlier report: fine
    for tree in ("results", "boards"):
        d = tmp_path / "ck" / "evals" / tree / "v5"
        d.mkdir(parents=True)
        why = outpath.refuse_output(str(d / "out.json"))
        assert f"inside evals/{tree}/" in why
        assert outpath.refuse_output(str(d / "out.json"), force=True) is None
    assert outpath.refuse_output(str(tmp_path / "evals" / "out.json")) is None


def test_overflow_audit_never_overwrites_an_input_or_a_results_file(tmp_path, capsys):
    a, b = results(tmp_path / "a.json"), results(tmp_path / "b.json")
    before = open(a).read()
    logs = tmp_path / "logs"
    logs.mkdir()
    # the foot-gun: --json typed as a switch swallows the first results file
    with pytest.raises(SystemExit) as e:
        overflow_audit.main(["--json", a, b, "--logs-dir", str(logs)])
    assert e.value.code == 2 and open(a).read() == before
    assert "existing eval results file" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        overflow_audit.main([a, b, "--json", b, "--logs-dir", str(logs)])
    assert "INPUT" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        overflow_audit.main([a, b, "--json", b, "--force", "--logs-dir", str(logs)])
    assert open(b).read() == before
    out = tmp_path / "proposal.json"
    assert overflow_audit.main([a, "--json", str(out), "--logs-dir", str(logs)]) == 0
    assert json.loads(out.read_text())[0]["unit"] == "u1"
    assert overflow_audit.main([b, "--json", a, "--force", "--logs-dir", str(logs)]) == 0   # asked for


def test_ablation_never_overwrites_a_results_file(tmp_path, capsys):
    a, b, c = (results(tmp_path / f"{n}.json") for n in "abc")
    before = open(a).read()
    with pytest.raises(SystemExit) as e:
        ablation.main(["--json", a, b, c])
    assert e.value.code == 2 and open(a).read() == before
    assert "existing eval results file" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        ablation.main([a, b, "--json", b])
    assert "INPUT" in capsys.readouterr().err and open(b).read() == before
    with pytest.raises(SystemExit):
        ablation.main(["--pool", "--json", a, b, c, a, b])
    assert open(a).read() == before
    out = tmp_path / "rep.json"
    # the forced write is a real report, not just any JSON object
    assert ablation.main([a, b, "--json", str(out), "--force"]) == 0
    rep = json.loads(out.read_text())
    assert {"a", "b", "provenance_mismatch", "contrasts"} <= set(rep), sorted(rep)
    assert isinstance(rep["contrasts"], list)


def test_integrity_scan_never_overwrites_an_input_or_a_results_file(tmp_path, capsys):
    tree = tmp_path / "tree"
    (tree / "evals" / "tasks").mkdir(parents=True)
    (tree / "agents" / "logs").mkdir(parents=True)
    a = results(tmp_path / "a.json")
    other = results(tmp_path / "other.json")
    before = open(a).read()
    with pytest.raises(SystemExit) as e:
        integrity_scan.main([f"ARM={a}@{tree}", "--json", a])
    assert e.value.code == 2 and open(a).read() == before
    assert "INPUT" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        integrity_scan.main([f"ARM={a}@{tree}", "--json", other])
    assert "existing eval results file" in capsys.readouterr().err and open(other).read() == before
    out = tmp_path / "scan.json"
    integrity_scan.main([f"ARM={a}@{tree}", "--json", str(out)])
    assert json.loads(out.read_text())[0]["label"] == "ARM"
