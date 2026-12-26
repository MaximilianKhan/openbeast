"""skill-creator's helper scripts (review 2026-12-25, U075-20..25, U075-27).

The imported skill's benchmark tooling found nothing in the layout its own
SKILL.md prescribes (U075-20), flipped the delta when the baseline was
old_skill (U075-21), reported character counts as tokens and always claimed 3
runs per configuration (U075-22), embedded run data raw inside a <script>
(U075-23), reported "Saved" on an HTTP error (U075-24) and accepted
cross-origin feedback writes (U075-25). OpenBeast agents send no task
notification, so timing and transcripts come from the agent JSONL through
scripts/jsonl_to_run.py (U075-27).

Every case runs the shipped scripts as subprocesses or imports them from the
skill directory; nothing outside tmp_path is written.
"""
import html.parser
import http.client
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
from functools import partial
from http.server import HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL = Path(os.environ.get("SKILL_CREATOR_DIR", ROOT / "skills" / "skill-creator"))
VIEWER = SKILL / "eval-viewer"
# The skill directory is hashed by the import gate: leave no __pycache__ in it.
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}


def _grading(passed: int, total: int) -> dict:
    return {
        "expectations": [
            {"text": f"check {i}", "passed": i < passed, "evidence": "seen"}
            for i in range(total)
        ],
        "summary": {"passed": passed, "failed": total - passed, "total": total,
                    "pass_rate": passed / total},
        "execution_metrics": {"total_tool_calls": 4, "output_chars": 99999,
                              "errors_encountered": 0},
    }


def _run(config_dir: Path, passed: int, total: int, timing: dict | None) -> None:
    (config_dir / "outputs").mkdir(parents=True)
    (config_dir / "outputs" / "result.md").write_text("output\n")
    (config_dir / "grading.json").write_text(json.dumps(_grading(passed, total)))
    if timing is not None:
        (config_dir / "timing.json").write_text(json.dumps(timing))


def _eval(iteration: Path, name: str, eval_id: int) -> Path:
    d = iteration / name
    d.mkdir(parents=True)
    (d / "eval_metadata.json").write_text(json.dumps(
        {"eval_id": eval_id, "eval_name": name, "prompt": f"prompt {name}",
         "expectations": []}))
    return d


def _aggregate(iteration: Path) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "scripts.aggregate_benchmark", str(iteration),
         "--skill-name", "demo"],
        cwd=SKILL, env=ENV, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads((iteration / "benchmark.json").read_text())


def test_documented_layout_with_old_skill_baseline(tmp_path):
    """One run per config, descriptive eval names, old_skill as the baseline."""
    it = tmp_path / "iteration-1"
    for i, name in enumerate(["chart-axis-labels", "csv-merge"]):
        d = _eval(it, name, i)
        _run(d / "with_skill", 4, 4, {"total_tokens": 1000, "total_duration_seconds": 20.0})
        _run(d / "old_skill", 2, 4, {"total_tokens": 600, "total_duration_seconds": 10.0})
        (d / "inputs").mkdir()  # not a config: no grading.json

    bench = _aggregate(it)
    summary = bench["run_summary"]
    assert list(summary) == ["with_skill", "old_skill", "delta"]
    # New skill is better: the delta must be positive (new minus old).
    assert summary["delta"]["pass_rate"] == "+0.50"
    assert summary["delta"]["time_seconds"] == "+10.0"
    assert summary["delta"]["tokens"] == "+400"
    assert summary["with_skill"]["tokens"]["mean"] == 1000
    assert bench["metadata"]["runs_per_configuration"] == 1
    assert bench["metadata"]["evals_run"] == [0, 1]
    assert {r["eval_name"] for r in bench["runs"]} == {"chart-axis-labels", "csv-merge"}
    assert [r["configuration"] for r in bench["runs"]][:2] == ["with_skill", "with_skill"]
    md = (it / "benchmark.md").read_text()
    assert "| With Skill | Old Skill |" in md
    assert "(1 runs each per configuration)" in md


def test_tokens_null_not_chars_and_run_dirs(tmp_path):
    """No timing.json → tokens null (shown as —), never output_chars; run-N/ counted."""
    it = tmp_path / "iteration-2"
    d = _eval(it, "eval-0", 0)
    for n in (1, 2, 3):
        _run(d / "with_skill" / f"run-{n}", 3, 4, None)
        _run(d / "without_skill" / f"run-{n}", 1, 4, None)

    bench = _aggregate(it)
    summary = bench["run_summary"]
    assert summary["with_skill"]["tokens"] is None
    assert summary["delta"]["tokens"] is None
    assert all(r["result"]["tokens"] is None for r in bench["runs"])
    assert summary["delta"]["pass_rate"] == "+0.50"
    assert bench["metadata"]["runs_per_configuration"] == 3
    md = (it / "benchmark.md").read_text()
    tokens_row = next(line for line in md.splitlines() if line.startswith("| Tokens"))
    assert "99999" not in tokens_row and "—" in tokens_row


def _load_generate_review():
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("generate_review", VIEWER / "generate_review.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _ScriptCollector(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts, self._in = [], False

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self._in = True
            self.scripts.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self._in = False

    def handle_data(self, data):
        if self._in:
            self.scripts[-1] += data


def test_embedded_data_survives_script_close(tmp_path):
    hostile = "</script><script>alert(1)</script><!--     &amp;"
    it = tmp_path / "iteration-1"
    d = _eval(it, "eval-0", 0)
    _run(d / "with_skill", 1, 1, None)
    (d / "with_skill" / "outputs" / "page.html").write_text(hostile)
    out = tmp_path / "review.html"
    proc = subprocess.run(
        [sys.executable, str(VIEWER / "generate_review.py"), str(it), "--static", str(out)],
        env=ENV, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    page = out.read_text()

    parser = _ScriptCollector()
    parser.feed(page)
    # The template has exactly one inline script; a raw </script> would split it.
    assert len(parser.scripts) == 1
    m = re.search(r"const EMBEDDED_DATA = (\{.*?\});\n", parser.scripts[0], re.S)
    assert m, "embedded data not found"
    data = json.loads(m.group(1))
    files = {f["name"]: f for f in data["runs"][0]["outputs"]}
    assert files["page.html"]["content"] == hostile
    assert "</script>" not in m.group(1)


@pytest.fixture
def server(tmp_path):
    gr = _load_generate_review()
    feedback = tmp_path / "feedback.json"
    handler = partial(gr.ReviewHandler, tmp_path, "demo", feedback, {}, None)
    srv = HTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv.server_address[1], feedback
    srv.shutdown()
    srv.server_close()


def _post(port, headers, body=b'{"reviews": [], "status": "complete"}'):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.putrequest("POST", "/api/feedback", skip_host=True)
    for k, v in headers.items():
        conn.putheader(k, v)
    conn.putheader("Content-Length", str(len(body)))
    conn.endheaders()
    conn.send(body)
    resp = conn.getresponse()
    resp.read()
    conn.close()
    return resp.status


def test_feedback_post_origin_host_and_type(server):
    port, feedback = server
    ok = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"}
    assert _post(port, {**ok, "Origin": "http://evil.example"}) == 403
    assert _post(port, {**ok, "Content-Type": "text/plain"}) == 403
    assert _post(port, {**ok, "Host": f"rebind.example:{port}"}) == 403
    assert not feedback.exists()
    assert _post(port, {**ok, "Origin": f"http://127.0.0.1:{port}"}) == 200
    assert json.loads(feedback.read_text())["status"] == "complete"
    # localhost on another port (an ssh -L tunnel) is the same page.
    assert _post(port, {"Host": "localhost:9123", "Origin": "http://localhost:9123",
                        "Content-Type": "application/json; charset=utf-8"}) == 200
    assert _post(port, {**ok, "Origin": "http://localhost:9123"}) == 403


def test_viewer_checks_response_status():
    page = (VIEWER / "viewer.html").read_text()
    assert page.count("if (!r.ok) throw new Error") == 2
    assert 'id="feedback-fallback-json"' in page
    assert "function orderConfigs" in page
    # Grader evidence is placed in title="..." attributes: quotes are escaped.
    assert '.replace(/"/g, "&quot;")' in page


def test_jsonl_to_run(tmp_path):
    log = tmp_path / "agent-1.jsonl"
    events = [
        {"type": "start", "task": "Make a chart", "model": "m", "timestamp": "2026-12-26T10:00:00"},
        {"type": "iteration", "number": 1, "timestamp": "2026-12-26T10:00:01"},
        {"type": "assistant", "content": "working", "timestamp": "2026-12-26T10:00:02"},
        {"type": "tool_call", "name": "write_file", "args": {"path": "a"}, "result": "ok",
         "timestamp": "2026-12-26T10:00:10"},
        {"type": "done", "summary": "made it", "iterations": 1, "tokens_total": 4321,
         "timestamp": "2026-12-26T10:01:30"},
    ]
    log.write_text("\n".join(json.dumps(e) for e in events) + "\n")
    run_dir = tmp_path / "eval-0" / "with_skill"
    proc = subprocess.run(
        [sys.executable, "-m", "scripts.jsonl_to_run", str(log), str(run_dir)],
        cwd=SKILL, env=ENV, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    timing = json.loads((run_dir / "timing.json").read_text())
    assert timing["total_tokens"] == 4321
    assert timing["total_duration_seconds"] == 90.0
    transcript = (run_dir / "transcript.md").read_text()
    assert "## Eval Prompt\n\nMake a chart" in transcript
    metrics = json.loads((run_dir / "outputs" / "metrics.json").read_text())
    assert metrics["tool_calls"] == {"write_file": 1}

    # A server without usage leaves tokens_total at 0: recorded as null.
    events[-1]["tokens_total"] = 0
    log.write_text("\n".join(json.dumps(e) for e in events) + "\n")
    subprocess.run([sys.executable, "-m", "scripts.jsonl_to_run", str(log), str(run_dir)],
                   cwd=SKILL, env=ENV, check=True, capture_output=True, timeout=60)
    assert json.loads((run_dir / "timing.json").read_text())["total_tokens"] is None
