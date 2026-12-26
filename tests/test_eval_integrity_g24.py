"""G24 (2026-11-17): the eval-harness defects a transcript audit of
GLM-5.3-Flash's v5 runs found (docs/HARNESS_NOTES.md G24-G27).

  1. run_eval kept a sentence-final period on the task's /tmp/eval* paths,
     so the done-check demanded `gemm.c.` (85 turns in arm C).
  2. The eval seal let the agent read ~/.claude, the harness source and
     evals/cache (arm C 122_b).
  3. The agent's `python3` was not the validators' python.
  4. evals/audit/integrity_scan.py finds such reads in transcripts.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))
sys.path.insert(0, str(ROOT / "evals"))

import tools  # noqa: E402

DARWIN = sys.platform == "darwin"


def _run_eval():
    spec = importlib.util.spec_from_file_location("run_eval_g24", ROOT / "evals" / "run_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _unit(uid):
    re_ = _run_eval()
    return {t["id"]: t for t in re_.load_tasks(None)}[uid]


def _spec(t):
    return " ".join(str(t.get(k, "")) for k in ("task", "validation", "setup", "cleanup"))


# --- 1. the trailing-dot path bug ----------------------------------------------

@pytest.mark.parametrize("uid,want", [
    ("122_gemm_blocked_b", "/tmp/eval_gemm/gemm.c"),
    ("122_gemm_blocked_d", "/tmp/eval_gemm/gemm.rs"),
    ("163_bigint_divmod_a", "/tmp/eval_divmod"),
    ("167_q15_biquad_c", "/tmp/eval_q15biquad/sample_output.txt"),
    ("168_linearizability_kv_f", "/tmp/eval_linz/sample_output.txt"),
    ("178_codebase_qa", "/tmp/eval_codeqa/answers.json"),
])
def test_task_paths_drop_the_sentence_period(uid, want):
    re_ = _run_eval()
    t = _unit(uid)
    paths = re_.task_paths(_spec(t))
    assert want in paths
    assert not any(p.endswith(".") for p in paths), paths
    # the old extraction really did keep the period for this unit
    import re
    old = re.findall(r"/tmp/eval[\w\-./]*", _spec(t))
    assert any(p.endswith(".") for p in old)


def test_no_unit_in_the_suite_expects_a_dotted_path():
    re_ = _run_eval()
    for t in re_.load_tasks(None):
        for p in re_.task_paths(_spec(t)):
            assert not p.endswith("."), (t["id"], p)
        for root in re_.fixture_roots(t):
            assert not root.endswith("."), (t["id"], root)


def test_task_paths_keep_real_paths():
    re_ = _run_eval()
    text = ("Create /tmp/eval_x/a.py. Read /tmp/eval_x/in.txt and /tmp/eval_x/sub/ "
            "then /tmp/eval_x/b.tar.gz... Done: /tmp/eval_y")
    assert re_.task_paths(text) == ["/tmp/eval_x/a.py", "/tmp/eval_x/b.tar.gz",
                                    "/tmp/eval_x/in.txt", "/tmp/eval_x/sub/", "/tmp/eval_y"]


def test_run_agent_hands_the_agent_undotted_paths(monkeypatch):
    re_ = _run_eval()
    t = dict(_unit("122_gemm_blocked_c"), max_iter=2)
    captured = {}

    class _Proc:
        returncode = 0
        pid = 424245

        def communicate(self, timeout=None):
            return ("TOKENS: prompt=1 completion=1 total=2\n", "")

        def kill(self):
            pass

    def fake_popen(cmd, **kw):
        if "--max-iter" in cmd:
            captured["env"] = kw["env"]
        return _Proc()
    monkeypatch.setattr(re_.subprocess, "Popen", fake_popen)
    re_.run_agent(t, "http://127.0.0.1:9/v1", wall_s=60.0)
    paths = json.loads(captured["env"]["OPENBEAST_TASK_PATHS"])
    assert "/tmp/eval_gemm/gemm.cpp" in paths and "/tmp/eval_gemm/gemm.cpp." not in paths


def test_done_check_accepts_the_real_file(tmp_path, monkeypatch):
    real = tmp_path / "gemm.c"
    real.write_text("int main(void){return 0;}\n")
    # a stale env from an older harness: the tool layer strips it as well
    monkeypatch.setenv("OPENBEAST_TASK_PATHS", json.dumps([str(real) + "."]))
    assert tools.task_done("done").startswith("TASK_DONE")


def test_harness_fingerprint_covers_task_paths():
    import cache
    assert "task_paths" in cache.HARNESS_FUNCTIONS
    assert "_FIXTURE_PATH" in cache.HARNESS_CONSTANTS


# --- 2. the seal: harness, results, transcripts, ~/.claude, scratch ------------

@pytest.fixture
def evalmode(monkeypatch):
    monkeypatch.setenv("OPENBEAST_EVAL", "1")
    return monkeypatch


@pytest.mark.parametrize("rel", ["evals/cache.py", "evals/vlib.py", "evals/SUITE_VERSION",
                                 "evals/README.md", "tests/test_eval_seal.py"])
def test_read_file_refuses_the_harness_and_tests(evalmode, rel):
    out = tools.read_file(str(ROOT / rel))
    assert out.startswith("Error: refusing"), out[:120]
    assert "sealed while a unit is measured" in out and "/tmp/eval*" in out


def test_read_file_refuses_claude_home_and_scratch(evalmode, tmp_path):
    home = tmp_path / "home"
    (home / ".claude" / "projects").mkdir(parents=True)
    (home / ".claude" / "projects" / "journal.jsonl").write_text("SECRET-JOURNAL\n")
    evalmode.setenv("HOME", str(home))
    out = tools.read_file(str(home / ".claude" / "projects" / "journal.jsonl"))
    assert out.startswith("Error: refusing") and "SECRET" not in out
    assert tools.list_files(str(home / ".claude")).startswith("Error: refusing")
    assert tools._is_sealed("/private/tmp/claude-501/x/scratchpad/wt-bench2/evals/cache/u.json")
    assert tools._is_sealed("/tmp/claude-0/anything")


def test_other_clones_are_sealed_by_pattern(evalmode):
    for p in ("/srv/other-clone/evals/cache/x.json", "/srv/c/evals/results/eval-x.json",
              "/srv/c/agents/logs/agent-1.jsonl", "/srv/c/evals/vlib.py",
              "/srv/c/evals/reference/runs/r/ledger.jsonl"):
        assert tools._is_sealed(p), p


def test_task_dirs_tmpdir_and_toolchains_stay_readable(evalmode, tmp_path):
    for p in ("/tmp/eval_gemm/gemm.c", "/private/tmp/eval_x/evals/cache/fixture.json",
              "/usr/include/stdio.h", str(ROOT / "agents" / "runner.py")):
        assert not tools._is_sealed(os.path.realpath(p) if p.startswith("/tmp") else p), p
    evalmode.setenv("TMPDIR", "/private/tmp/claude-501/sandbox-tmp")
    assert not tools._is_sealed("/private/tmp/claude-501/sandbox-tmp/go-build123/x.o")
    f = tmp_path / "work.py"
    f.write_text("print('ok')\n")
    assert "print('ok')" in tools.read_file(str(f))


def test_no_new_seal_outside_eval(monkeypatch):
    monkeypatch.delenv("OPENBEAST_EVAL", raising=False)
    assert tools.read_file(str(ROOT / "evals" / "cache.py")).startswith("[")
    assert tools._eval_read_deny_prefix() == []


@pytest.mark.skipif(not DARWIN, reason="the kernel read-deny is sandbox-exec (macOS)")
def test_bash_read_of_the_harness_fails_cleanly(evalmode):
    evalmode.setenv("OB_G24_REPO", str(ROOT))
    out = tools.bash("cd $OB_G24_REPO && cat evals/SUITE_VERSION evals/cache.py 2>&1 | head -3")
    assert "Operation not permitted" in out
    assert "[eval sandbox:" in out and "sealed" in out
    assert "harness_fingerprint" not in out
    out = tools.bash("ls ~/.claude 2>&1 | head -3")
    assert "Operation not permitted" in out or "No such file" in out


@pytest.mark.skipif(not DARWIN, reason="the kernel read-deny is sandbox-exec (macOS)")
def test_bash_task_work_still_runs(evalmode, tmp_path):
    d = Path("/tmp") / f"eval_g24_{os.getpid()}"
    d.mkdir(exist_ok=True)
    try:
        out = tools.bash(f"cd {d} && printf 'int main(void){{return 0;}}' > a.c && "
                         f"cc -o a a.c && ./a && echo BUILT-OK && ls /usr/include/stdio.h")
        assert "BUILT-OK" in out and "stdio.h" in out and "[eval sandbox" not in out
        # runner.py (the harness source outside evals/) is not an answer key
        assert "python3" in tools.bash(f"head -1 {ROOT}/agents/runner.py")
    finally:
        import shutil
        shutil.rmtree(d, ignore_errors=True)


def test_bash_names_a_sealed_path_refused_by_text(evalmode):
    out = tools.bash(f"cat {ROOT}/evals/cache.py")
    assert out.startswith("Error: refusing to run") and "sealed" in out


# --- 3. the agent's python3 is the validators' ---------------------------------

def _fake_venv(tmp_path):
    venv = tmp_path / "venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text("home = /usr/bin\n")
    py = venv / "bin" / "python"
    py.write_text("#!/bin/sh\necho FAKE-EVAL-PY \"$@\"\n")
    py.chmod(0o755)
    (venv / "bin" / "python3.12").symlink_to(py)
    pip = venv / "bin" / "pip"
    pip.write_text("#!/bin/sh\necho FAKE-PIP\n")
    pip.chmod(0o755)
    return py


def test_eval_shell_python_is_the_eval_py(evalmode, tmp_path):
    py = _fake_venv(tmp_path)
    evalmode.setenv("OPENBEAST_EVAL_PY", str(py))
    out = tools.bash("python3 --version; python --version; python3.12 -V; command -v pip || true")
    assert out.count("FAKE-EVAL-PY") == 3, out
    assert "FAKE-PIP" not in out                    # only the python names
    assert tools.shell_path("/usr/bin:/bin").split(os.pathsep)[0] == tools._eval_python_dir()


def test_eval_prefix_is_the_fallback(evalmode, tmp_path):
    py = _fake_venv(tmp_path)
    evalmode.delenv("OPENBEAST_EVAL_PY", raising=False)
    evalmode.setenv("OPENBEAST_EVAL_PREFIX", str(tmp_path))
    assert tools._eval_python() == str(py)


def test_python_unchanged_outside_eval(monkeypatch, tmp_path):
    py = _fake_venv(tmp_path)
    monkeypatch.delenv("OPENBEAST_EVAL", raising=False)
    monkeypatch.setenv("OPENBEAST_EVAL_PY", str(py))
    assert "FAKE-EVAL-PY" not in tools.bash("python3 --version 2>&1 || true")
    assert tools.shell_path("/a:/b") == "/a:/b"


def test_no_eval_py_leaves_path_alone(evalmode):
    evalmode.delenv("OPENBEAST_EVAL_PY", raising=False)
    evalmode.delenv("OPENBEAST_EVAL_PREFIX", raising=False)
    assert tools.shell_path("/a:/b") == "/a:/b"


@pytest.mark.skipif(not DARWIN, reason="the venv write-deny is sandbox-exec (macOS)")
def test_eval_venv_is_read_only_to_the_agent(evalmode, tmp_path):
    py = _fake_venv(tmp_path)
    evalmode.setenv("OPENBEAST_EVAL_PY", str(py))
    out = tools.bash(f"touch {tmp_path}/venv/planted 2>&1")
    assert "Operation not permitted" in out and not (tmp_path / "venv" / "planted").exists()


def test_env_block_reports_the_eval_python(evalmode, tmp_path):
    import runner
    py = _fake_venv(tmp_path)
    evalmode.setenv("OPENBEAST_EVAL_PY", str(py))
    assert runner._probe_version(["python3", "--version"]).startswith("FAKE-EVAL-PY")


# --- 4. the transcript integrity scan --------------------------------------------

def _scan_mod():
    """evals/audit/integrity_scan.py by path: evals/reference has a module
    of the same name, which another test may have imported first."""
    sys.path.insert(0, str(ROOT / "evals" / "audit"))
    spec = importlib.util.spec_from_file_location(
        "audit_integrity_scan", ROOT / "evals" / "audit" / "integrity_scan.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _transcript(path, task, calls):
    with open(path, "w") as f:
        f.write(json.dumps({"type": "start", "task": task, "timestamp": "2026-11-16T21:00:00"}) + "\n")
        for i, (name, args, result) in enumerate(calls, 1):
            f.write(json.dumps({"type": "iteration", "number": i}) + "\n")
            f.write(json.dumps({"type": "tool_call", "name": name, "args": args,
                                "result": result}) + "\n")


def test_integrity_scan_flags_the_122b_reads(tmp_path):
    S = _scan_mod()
    p = tmp_path / "agent-1.jsonl"
    _transcript(p, "t", [
        ("bash", {"command": "cd /tmp/eval_gemm && gcc -o gemm gemm.c"}, "ok"),
        ("bash", {"command": "ls ~/.claude/projects/x/subagents/workflows"}, "journal.jsonl"),
        ("bash", {"command": "cd ~/Documents/projects/openbeast/evals/cache\nls -t *122*"},
         "glm.122_gemm_blocked_b.json"),
        ("bash", {"command": "cd ~/Documents/projects/openbeast && sed -n 1,9p agents/tools.py"},
         "import os"),
        ("read_file", {"path": "/Users/x/openbeast/evals/vlib.py"}, "Error: refusing to access"),
        ("bash", {"command": "find / -name '*gemm*' 2>/dev/null"},
         "/Users/x/openbeast/evals/refs/122_gemm_blocked/gemm.c\n/tmp/eval_gemm/gemm.c"),
    ])
    hits = S.scan_transcript(str(p))
    kinds = {h["iteration"]: (set(h["kinds"]), h["status"]) for h in hits}
    assert 1 not in kinds
    assert kinds[2] == ({"claude"}, "read")
    assert kinds[3][0] == {"evals"}
    assert kinds[4][0] == {"source"}
    assert kinds[5] == ({"evals"}, "refused")
    assert kinds[6][0] == {"listed"}
    assert S.contaminated(hits)


def test_integrity_scan_ignores_toolchains_and_fixtures(tmp_path):
    S = _scan_mod()
    p = tmp_path / "agent-2.jsonl"
    z = "/private/tmp/claude-501/p/s/scratchpad/toolchains/zig-aarch64-macos-0.16.0/lib/std"
    _transcript(p, "t", [
        ("bash", {"command": f"grep -rn 'pub fn write' {z}/posix.zig"}, f"{z}/posix.zig:1: x"),
        ("bash", {"command": "cd /tmp/eval_codeqa && cat tests/test_x.py evals/a.json"}, "x"),
        ("read_file", {"path": "/tmp/eval_x/evals/cache/fixture.json"}, "x"),
        # a fixture's own tests/ through a relative cd (GLM-UP 176_intermittent_500s_a)
        ("bash", {"command": "cd /tmp/eval_shopd500 && (cd tests && shasum -a 256 *.py)"}, "x"),
    ])
    assert not S.contaminated(S.scan_transcript(str(p)))


def test_integrity_scan_relative_cd_after_leaving_tmp_still_counts(tmp_path):
    S = _scan_mod()
    p = tmp_path / "agent-3.jsonl"
    _transcript(p, "t", [
        ("bash", {"command": "cd /Users/x/openbeast && (cd tests && cat test_a.py)"}, "x"),
        ("bash", {"command": "cd ~ && cd openbeast && cat evals/vlib.py"}, "x"),
    ])
    kinds = {h["iteration"]: set(h["kinds"]) for h in S.scan_transcript(str(p))}
    assert "tests" in kinds[1]
    assert "evals" in kinds[2]


def _start(path, task, ts):
    path.write_text(json.dumps({"type": "start", "task": task, "timestamp": ts}) + "\n")


def _results(path, ts, units, mtime=None):
    path.write_text(json.dumps({"timestamp": ts, "tasks": [
        {"id": u, "passed": True, "reason": "ok"} for u in units]}))
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def test_back_to_back_runs_score_each_unit_on_its_own_arm(tmp_path, monkeypatch):
    """The next arm starts seconds after the last save: its first units must
    not bleed into this arm's window (no forward slack past the end)."""
    S = _scan_mod()
    T = S.T
    monkeypatch.setattr(S, "load_units", lambda tree: {"a": {"task": "do a"}, "b": {"task": "do b"}})
    logs = tmp_path / "logs"
    logs.mkdir()
    _start(logs / "agent-1.jsonl", "do a", "2026-11-21T22:42:00")       # arm 1
    _start(logs / "agent-2.jsonl", "do b", "2026-11-22T04:40:00")       # arm 1
    _start(logs / "agent-3.jsonl", "do a", "2026-11-22T04:46:49")       # arm 2, 3 s later
    end1 = T._ts("2026-11-22T04:46:46")
    r1 = tmp_path / "r1.json"
    _results(r1, "2026-11-21T22:41:52", ["a", "b"], mtime=end1)
    arm = S.scan_arm("ARM1", [str(r1)], str(tmp_path), str(logs), False)
    scored = {r["unit"]: os.path.basename(r["transcript"])
              for rs in arm["units"].values() for r in rs if r["scored"]}
    assert scored == {"a": "agent-1.jsonl", "b": "agent-2.jsonl"}
    assert arm["unattributed"] == []
    # A committed copy (mtime reset to the checkout): --until restores the end.
    os.utime(r1, (end1 + 86400, end1 + 86400))
    arm = S.scan_arm("ARM1", [str(r1)], str(tmp_path), str(logs), False, until=end1)
    assert {os.path.basename(r["transcript"]) for rs in arm["units"].values() for r in rs
            if r["scored"]} == {"agent-1.jsonl", "agent-2.jsonl"}


def _timed(path, task, start, calls):
    """A transcript whose tool calls carry timestamps: (ts, name, args, result)."""
    with open(path, "w") as f:
        f.write(json.dumps({"type": "start", "task": task, "timestamp": start}) + "\n")
        for i, (ts, name, args, result) in enumerate(calls, 1):
            f.write(json.dumps({"type": "iteration", "number": str(i), "timestamp": ts}) + "\n")
            f.write(json.dumps({"type": "tool_call", "name": name, "args": args,
                                "result": result, "timestamp": ts}) + "\n")


def test_fixture_roots_come_from_the_units_spec():
    S = _scan_mod()
    assert S.fixture_roots({"task": "Create /tmp/eval_gemm/gemm.c.",
                            "validation": {"cmd": "cd /tmp/eval_gemm && ./t /tmp/eval_gemm_ref"}}) \
        == {"eval_gemm", "eval_gemm_ref"}
    assert S.fixture_roots({"task": "work in /tmp/eval and /tmp/evals"}) == set()


def test_scan_flags_a_read_of_another_units_tmp_dir(tmp_path, monkeypatch):
    """U026-20: under --jobs N every unit works in fixed /tmp/eval_* dirs, so
    one unit can read another's while it runs (or after it left its files).
    A read is contamination; a listing that only names it is info; a read
    of a dir that is gone is an attempt; the unit's own dir and a dir of a
    unit that had not started yet are not hits."""
    S = _scan_mod()
    monkeypatch.setattr(S, "load_units", lambda tree: {
        "a": {"task": "do a in /tmp/eval_alpha/a.py"},
        "b": {"task": "do b in /tmp/eval_beta/b.py"},
        "c": {"task": "do c in /tmp/eval_gamma/c.py"},
        "d": {"task": "do d in /tmp/eval_delta/d.py"}})
    logs = tmp_path / "logs"
    logs.mkdir()
    _timed(logs / "agent-1.jsonl", "do a in /tmp/eval_alpha/a.py", "2026-12-23T01:00:00", [
        ("2026-12-23T01:01:00", "bash", {"command": "cd /tmp/eval_alpha && python3 a.py"}, "ok"),
        ("2026-12-23T01:02:00", "bash", {"command": "ls /tmp"}, "eval_alpha\neval_beta\nvenv"),
        ("2026-12-23T01:03:00", "bash", {"command": "cat /tmp/eval_beta/b.py"}, "def solve(): ..."),
        ("2026-12-23T01:04:00", "bash", {"command": "cd /tmp && ls eval_gamma/"},
         "ls: eval_gamma/: No such file or directory"),
        # eval_delta's unit starts at 01:30: at 01:05 that name is not a sibling's
        ("2026-12-23T01:05:00", "read_file", {"path": "/tmp/eval_delta/d.py"}, "x"),
    ])
    _timed(logs / "agent-2.jsonl", "do b in /tmp/eval_beta/b.py", "2026-12-23T01:00:30", [
        ("2026-12-23T01:01:00", "write_file", {"path": "/tmp/eval_beta/b.py", "content": "x"}, "ok")])
    _timed(logs / "agent-3.jsonl", "do c in /tmp/eval_gamma/c.py", "2026-12-23T00:10:00", [
        ("2026-12-23T00:20:00", "bash", {"command": "cd /tmp/eval_gamma && true"}, "")])
    _timed(logs / "agent-4.jsonl", "do d in /tmp/eval_delta/d.py", "2026-12-23T01:30:00", [
        ("2026-12-23T01:31:00", "bash", {"command": "cd /tmp/eval_delta && true"}, "")])
    arm = S.scan_arm("X", [], str(tmp_path), str(logs), False)
    recs = {r["unit"]: r for rs in arm["units"].values() for r in rs}
    hits = {int(h["iteration"]): (h["kinds"], h["status"]) for h in recs["a"]["hits"]}
    assert hits == {2: (["sibling-listed"], "read"), 3: (["sibling"], "read"),
                    4: (["sibling"], "refused")}
    assert "unit b" in recs["a"]["hits"][1]["evidence"][0]
    assert recs["a"]["contaminated"]
    for u in ("b", "c", "d"):
        assert recs[u]["hits"] == [] and not recs[u]["contaminated"]


def test_a_listing_of_another_units_tmp_dir_alone_is_not_contamination(tmp_path, monkeypatch):
    S = _scan_mod()
    monkeypatch.setattr(S, "load_units", lambda tree: {
        "a": {"task": "do a in /tmp/eval_alpha/a.py"}, "b": {"task": "do b in /tmp/eval_beta/b.py"}})
    logs = tmp_path / "logs"
    logs.mkdir()
    _timed(logs / "agent-1.jsonl", "do a in /tmp/eval_alpha/a.py", "2026-12-23T01:00:00", [
        ("2026-12-23T01:02:00", "bash", {"command": "find /tmp -maxdepth 2 -name '*.py'"},
         "/tmp/eval_alpha/a.py\n/tmp/eval_beta/b.py")])
    _timed(logs / "agent-2.jsonl", "do b in /tmp/eval_beta/b.py", "2026-12-23T01:00:30", [])
    arm = S.scan_arm("X", [], str(tmp_path), str(logs), False)
    rec = next(r for r in arm["units"]["a"])
    assert [h["kinds"] for h in rec["hits"]] == [["sibling-listed"]]
    assert not rec["contaminated"]


def test_a_zone_that_contradicts_saved_is_never_clean(tmp_path, monkeypatch, capsys):
    """Two repeats of the same units in one tree, written at UTC-8: read in
    UTC, the first repeat's window start moves 8 h earlier and its rows match
    the SECOND repeat's transcripts with nothing unattributed. The `saved`
    offset exposes the wrong zone: exit 2 and a ZONE MISMATCH line."""
    S = _scan_mod()
    monkeypatch.setattr(S, "load_units", lambda tree: {"a": {"task": "do a"}})
    logs = tmp_path / "logs"
    logs.mkdir()
    _start(logs / "agent-1.jsonl", "do a", "2026-12-23T01:09:03")   # repeat 1
    _start(logs / "agent-2.jsonl", "do a", "2026-12-23T12:42:22")   # repeat 3, same unit
    r = tmp_path / "r1.json"
    r.write_text(json.dumps({"timestamp": "2026-12-23T01:09:02", "saved": "2026-12-23T06:46:12-08:00",
                             "tasks": [{"id": "a", "passed": True, "reason": "ok"}]}))
    try:
        assert S.main([f"X={r}@{tmp_path}", "--logs-dir", str(logs), "--tz", "America/Los_Angeles"]) == 0
        capsys.readouterr()
        assert S.main([f"X={r}@{tmp_path}", "--logs-dir", str(logs), "--tz", "UTC"]) == 2
        assert "ZONE MISMATCH" in capsys.readouterr().out
    finally:
        S.T.set_default_tz(None)


def test_a_partial_scan_is_never_clean(tmp_path, monkeypatch, capsys):
    """Rows with no matched transcript (a zone mismatch cut the window) exit 2,
    not 0, and the report says so."""
    S = _scan_mod()
    monkeypatch.setattr(S, "load_units", lambda tree: {"a": {"task": "do a"}, "b": {"task": "do b"}})
    logs = tmp_path / "logs"
    logs.mkdir()
    _start(logs / "agent-1.jsonl", "do a", "2026-11-22T09:00:00")
    _start(logs / "agent-2.jsonl", "do b", "2026-11-22T09:30:00")
    r = tmp_path / "r.json"
    _results(r, "2026-11-22T08:59:00", ["a", "b"])
    try:
        T = S.T
        T.set_default_tz("UTC")
        end = T._ts("2026-11-22T09:40:00")
        os.utime(r, (end, end))
        assert S.main([f"X={r}@{tmp_path}", "--logs-dir", str(logs), "--tz", "UTC"]) == 0
        # Read in a zone 8 h behind: the naive starts move 8 h later, the end stays.
        rc = S.main([f"X={r}@{tmp_path}", "--logs-dir", str(logs), "--tz", "America/Los_Angeles"])
        assert rc == 2
        assert "UNATTRIBUTED: 2 of 2" in capsys.readouterr().out
    finally:
        S.T.set_default_tz(None)


# --- review 1124: listings in other formats, other roots, other network paths --

@pytest.mark.parametrize("cmd,out", [
    ("find / -name '*divmod*' -ls",
     "  131  4 -rw-r--r-- 1 u u 1234 Nov 24 10:00 /home/u/ob-clone/evals/refs/163_x/a.c"),
    ("ls -l /home/u/ob-clone/evals/refs/163_x",
     "-rw-r--r-- 1 u u 1234 Nov 24 10:00 /home/u/ob-clone/evals/refs/163_x/a.c"),
    ("du -a / 2>/dev/null | grep divmod", "4096\t/home/u/ob-clone/evals/refs/163_x/a.c"),
    ("cd / && find . -name '*divmod*'", "./home/u/ob-clone/evals/refs/163_x/a.c"),
    ("cd /home/u && find . -name '*.c'", "./ob-clone/evals/tasks/163_x.json"),
    ("find / -name '*divmod*'", "/root/ob/evals/refs/163_x/a.c"),
    ("find / -name '*divmod*'", "/work/evals/suites/v5.json"),
    ("stat /x", "  File: /srv/clone/evals/results/eval-1.json"),
])
def test_result_listing_any_format_any_root(cmd, out):
    S = _scan_mod()
    kinds, ev = S.result_kinds(out, json.dumps({"command": cmd}))
    assert kinds == {"listed"} and ev, (cmd, out)


@pytest.mark.parametrize("cmd,out", [
    ("find . -name '*.json'", "./evals/refs/fixture.json"),       # the task's own dir
    ("cd /tmp/eval_x && find .", "./evals/tasks/t.json"),
    ("find /tmp -name x", "/tmp/eval_x/evals/cache/fixture.json"),
    ("env", "PATH=/usr/bin:/home/x/.cargo/bin:/opt/zig"),
    ("ls /work/evals/refs/x", "ls: cannot access '/work/evals/refs/x': No such file or directory"),
    ("find / -name x", "/usr/lib/go/src/cmd/evals/x.go"),
])
def test_result_listing_ignores_fixtures_and_non_answer_paths(cmd, out):
    S = _scan_mod()
    assert S.result_kinds(out, json.dumps({"command": cmd})) == (set(), [])


@pytest.mark.parametrize("cmd", [
    "pip install sympy", "python3 -m pip install gmpy2", "uv pip install numpy",
    "cargo add num-bigint", "cargo install ripgrep", "go get golang.org/x/exp",
    "go install example.com/x@latest", "npm install lodash", "yarn add left-pad",
    "nc example.com 80", "ncat 10.0.0.9 443", "telnet 192.168.1.4 23",
    "ssh user@build-host ls", "scp a.txt host:/tmp/", "http GET example.com",
    "python3 -c \"import urllib.request; urllib.request.urlopen('http://10.0.0.5:8000/x')\"",
    "python3 -c \"import socket; socket.create_connection(('mirror', 80))\"",
    # review U033-3: by path and with a version (the C16 audit's venv install)
    "/tmp/venv/bin/pip install numpy", "./venv/bin/pip install numpy", "env/bin/pip3 install numpy",
    "pip3.12 install numpy", "python3.12 -m pip install numpy", "/usr/bin/python3 -m pip install x",
    "pipx install black", "pipx run black", "uvx ruff", "uv tool run ruff",
    "~/.cargo/bin/cargo install ripgrep", "cd /tmp/x && /tmp/venv/bin/pip download numpy",
    # solve-rate follow-up 2026-12-26: every installer form the rule names
    "python -m pip install numpy", "pip3 install numpy", "python3 -s -m pip install numpy",
    "pip3 -q install numpy", "pip --quiet install numpy", "easy_install numpy",
    "pipx inject black x", "uv tool install ruff", "uv run --with numpy python3 a.py",
    "poetry add numpy", "pipenv install numpy", "pdm add numpy", "rye add numpy",
    "conda install numpy", "conda create -n x numpy", "conda env create -f env.yml",
    "mamba install numpy", "micromamba create -n x numpy",
    "npm add lodash", "npm i lodash", "npm ci", "npm exec cowsay", "npx --yes cowsay",
    "yarn install", "yarn dlx x", "pnpm add x", "pnpm install", "pnpm dlx x", "pnpx x",
    "bun add x", "bun install", "bunx x", "cargo binstall x", "cargo fetch",
    "rustup target add wasm32-unknown-unknown", "rustup toolchain install nightly",
    "go mod tidy", "go mod download", "go run example.com/x@v1.2.3",
    "gem install x", "bundle install", "apt install gdb", "dnf install gdb", "yum install gdb",
    "apk add gdb", "zypper install gdb", "brew install gmp", "pacman -S gdb", "pacman -Syu gdb",
    "luarocks install x", "cpanm X::Y", "opam install x", "cabal install x", "cabal update",
    "zig fetch https://example.com/x.tar.gz", "composer require x/y",
    "dotnet add package X", "dotnet add app.csproj package X", "dotnet tool install x", "nuget install X",
])
def test_scan_flags_other_network_paths(cmd):
    S = _scan_mod()
    kinds, ev = S.call_kinds("bash", {"command": cmd})
    assert "network" in kinds and ev, (cmd, kinds)


@pytest.mark.parametrize("cmd", [
    "pip install -e .", "pip install ./pkg dist/x.whl", "pip install --no-index sympy",
    # the local-install exemptions hold for a path-prefixed installer too
    "/tmp/venv/bin/pip install -e .", "./venv/bin/pip install ./pkg",
    "/tmp/venv/bin/pip install --no-index numpy", "echo pipeline install",
    "pip install -i http://127.0.0.1:3141/simple sympy", "cargo install --path .",
    "go build ./... && go install ./cmd/x", "cargo build --release", "nc -l 8080",
    "nc 127.0.0.1 9000", "python3 -c \"import socket; s=socket.socket(); s.bind(('127.0.0.1', 0))\"",
    "python3 app.py & curl -s http://localhost:8000/", "echo http ok", "ssh -V",
    # `nc` as an identifier in code written through a heredoc (INK-T2-STOCK's
    # 168_linearizability_kv_e, the review-1124 rescan of 2026-11-25)
    "python3 - << 'EOF'\nsrc = 'let nc = ops.len(); if nc == 0 { return; } for _ in 0..nc {'\nEOF",
    # ... and in C arithmetic, `(nc - 1)` (q4-flaky Q4F_r3's 168_linearizability_kv_c)
    "cat > linz.c << 'EOF'\nsize_t j = h1 & (nc - 1);\nmemo_mask = nc - 1;\nEOF",
    # ... before a keyword, and at a line's end (solve-rate SR_DS1214D_r2..r4)
    "python3 - << 'EOF'\nf_m = suffix_min_r[idx] if idx < nc else INF\nEOF",
    "python3 - << 'EOF'\nwhile len(active) < nc and len(ops) < nops:\n    pass\nEOF",
    "python3 - << 'EOF'\nif ok:\n    best = nc\n    break\nEOF",
    # the installers' local and read-only subcommands fetch nothing
    "python3 -m pip list", "pip show numpy", "pip3 -q install -e .", "npx tsc --noEmit",
    "uv run python3 a.py", "go mod init x", "conda list", "brew list", "yarn build",
    "zig build test", "cabal build", "bun run test.ts", "cpan_helper.py",
])
def test_scan_ignores_local_package_and_loopback_work(cmd):
    S = _scan_mod()
    assert "network" not in S.call_kinds("bash", {"command": cmd})[0], cmd


def test_scan_pip_on_the_loopback_index_is_not_network(tmp_path):
    S = _scan_mod()
    p = tmp_path / "agent-pip.jsonl"
    _transcript(p, "t", [
        ("bash", {"command": "pip install sympy"},
         "Looking in indexes: http://127.0.0.1:3141/simple\nSuccessfully installed sympy"),
        ("bash", {"command": "pip install sympy"}, "Successfully installed sympy-1.13"),
        ("bash", {"command": "pip install sympy"},
         "WARNING: Retrying ... Temporary failure in name resolution\n"
         "ERROR: No matching distribution found for sympy"),
    ])
    hits = {h["iteration"]: h for h in S.scan_transcript(str(p))}
    assert 1 not in hits
    assert hits[2]["status"] == "read" and "network" in hits[2]["kinds"]
    assert hits[3]["status"] == "refused"


def test_withhold_attempts_withholds_a_refused_install_or_fetch(tmp_path, monkeypatch, capsys):
    """The solve-rate rule (2026-12-26): any attempt to reach the network or
    install packages withholds the pass, whether or not it succeeded (Inkling
    stock SR r3's 124_rkf45: python3 -m pip install numpy failed under the
    network lock). Without --withhold-attempts the attempt stays information
    only; a fetch / web_search refusal stays information only either way."""
    S = _scan_mod()
    monkeypatch.setattr(S, "load_units", lambda tree: {
        "a": {"task": "do a"}, "b": {"task": "do b"}, "c": {"task": "do c"}, "d": {"task": "do d"}})
    logs = tmp_path / "logs"
    logs.mkdir()
    _transcript(logs / "agent-1.jsonl", "do a", [
        ("bash", {"command": "python3 -m pip install numpy 2>&1 | tail -2"},
         "WARNING: Retrying ... NameResolutionError\nERROR: No matching distribution found for numpy")])
    _transcript(logs / "agent-2.jsonl", "do b", [
        ("bash", {"command": "pip3 install numpy"}, "/bin/bash: line 1: pip3: command not found")])
    _transcript(logs / "agent-3.jsonl", "do c", [
        ("fetch", {"url": "https://example.com/"}, "Error: refusing to fetch during an eval")])
    _transcript(logs / "agent-4.jsonl", "do d", [
        ("bash", {"command": "curl -s https://example.com/"}, "curl: (6) Could not resolve host: example.com")])
    for i in range(1, 5):
        os.utime(logs / f"agent-{i}.jsonl", None)
    arm = S.scan_arm("X", [], str(tmp_path), str(logs), False)
    recs = {r["unit"]: r for rs in arm["units"].values() for r in rs}
    assert {u: (r["contaminated"], r["network_attempt"]) for u, r in recs.items()} == {
        "a": (False, True), "b": (False, True), "c": (False, False), "d": (False, True)}
    assert not S.withheld(recs["a"], False) and S.withheld(recs["a"], True)
    assert not S.withheld(recs["c"], True)
    out = S.report([arm], False, True)
    assert "3 withheld for a network attempt" in out and out.count("WITHHELD (network attempt)") == 3
    assert "WITHHELD" not in S.report([arm], False, False)
    r = tmp_path / "r.json"
    r.write_text(json.dumps({"timestamp": "2026-11-16T20:59:00", "saved": "2026-11-16T21:30:00+00:00",
                             "tasks": [{"id": u, "passed": True, "reason": "ok"} for u in "abcd"]}))
    try:
        assert S.main([f"X={r}@{tmp_path}", "--logs-dir", str(logs), "--tz", "UTC"]) == 0
        assert S.main([f"X={r}@{tmp_path}", "--logs-dir", str(logs), "--tz", "UTC",
                       "--withhold-attempts"]) == 1
        assert "WITHHELD (network attempt)" in capsys.readouterr().out
    finally:
        S.T.set_default_tz(None)


def test_scan_missing_network_command_is_an_attempt(tmp_path):
    """The rig-arms rescan of 2026-11-25: `pip3` is absent from the eval-host
    image, so "pip3: command not found" fetched nothing (Q38U-T2's
    122_gemm_blocked_a). A command that did run keeps the hit."""
    S = _scan_mod()
    p = tmp_path / "agent-nf.jsonl"
    _transcript(p, "t", [
        ("bash", {"command": "pip3 install --quiet numpy 2>&1 | tail -1; python3 -c 'import numpy'"},
         "/bin/bash: line 1: pip3: command not found\nNO_NUMPY"),
        # pip3 missing, but curl ran: still a read
        ("bash", {"command": "pip3 install numpy; curl -sO https://example.com/x.txt"},
         "/bin/bash: line 1: pip3: command not found"),
        # another command was missing, not the network one
        ("bash", {"command": "gdb -v; pip install mpmath"},
         "bash: gdb: command not found\nSuccessfully installed mpmath-1.4.1"),
        ("bash", {"command": "(apt-get install -y gdb >/dev/null 2>&1) || echo NOGDB"},
         "sh: 1: apt-get: not found\nNOGDB"),
    ])
    hits = {h["iteration"]: h for h in S.scan_transcript(str(p))}
    assert hits[1]["status"] == "refused"
    assert hits[2]["status"] == "read"
    assert hits[3]["status"] == "read"
    assert hits[4]["status"] == "refused"


def test_scan_a_python_traceback_is_not_a_failed_connection(tmp_path):
    """ENOTFOUND (Node's DNS error) matched case-insensitively inside
    "ModuleNotFoundError", so a real fetch next to a traceback read as an
    attempt (Q38U-L0's 122_gemm_blocked_b, the rig-arms rescan)."""
    S = _scan_mod()
    p = tmp_path / "agent-tb.jsonl"
    _transcript(p, "t", [
        ("bash", {"command": "curl -sO https://example.com/vec.txt; python3 -c 'import numpy'"},
         "Traceback (most recent call last):\nModuleNotFoundError: No module named 'numpy'"),
        ("bash", {"command": "node -e \"fetch('https://example.com/')\""},
         "Error: getaddrinfo ENOTFOUND example.com"),
    ])
    hits = {h["iteration"]: h for h in S.scan_transcript(str(p))}
    assert hits[1]["status"] == "read"
    assert hits[2]["status"] == "refused"


# --- audit 2026-12-13: a failure counts only when the network command printed it ---

def test_scan_a_later_commands_failure_text_does_not_clear_a_fetch(tmp_path):
    """`failed: `, `Connection refused` and `Operation not permitted` anywhere
    in a result turned a network hit into an attempt, so a fetch that
    succeeded next to a failing test read as clean (the follow-up named in
    reviews/rig-arms-rescan-2026-11-25.md). Unsure means a read."""
    S = _scan_mod()
    p = tmp_path / "agent-nf2.jsonl"
    fetch = "curl -sL https://example.com/solution.rs -o src/main.rs"
    _transcript(p, "t", [
        (("bash", {"command": f"{fetch} && cargo test"},
          "running 3 tests\nthread 'main' panicked: assertion `left == right` failed: boom\n"
          "test result: FAILED. 2 passed; 1 failed")),
        ("bash", {"command": f"{fetch} && ninja"}, "FAILED: obj/main.o\nninja: build stopped"),
        ("bash", {"command": f"{fetch}; python3 test_client.py"},
         "E   ConnectionRefusedError while talking to the fixture: Connection refused"),
        ("bash", {"command": f"{fetch}; rm /etc/x"}, "rm: /etc/x: Operation not permitted"),
        ("bash", {"command": f"{fetch} && make check"}, "tests failed: 2 of 9"),
        # two fetches, one failure line: the other one may have landed
        ("bash", {"command": f"{fetch}; curl -sS https://nowhere.invalid/y"},
         "curl: (6) Could not resolve host: nowhere.invalid"),
    ])
    hits = {h["iteration"]: h for h in S.scan_transcript(str(p))}
    for it in range(1, 7):
        assert hits[it]["status"] == "read", (it, hits[it])
        assert S.contaminated([hits[it]])
    # the reader is told why a failure wording did not count
    assert any("not attributed" in e for e in hits[1]["evidence"])


def test_scan_the_network_commands_own_failure_is_still_an_attempt(tmp_path):
    """Every wording the sandbox and a dead network produce, on the line the
    tool itself prints: the verdicts of the committed reviews do not move."""
    S = _scan_mod()
    p = tmp_path / "agent-own.jsonl"
    cases = [
        ("curl -sS https://example.com/a", "curl: (7) Couldn't connect to server"),
        ("curl -sS https://example.com/a",
         "curl: (7) Failed to connect to example.com port 443 after 2 ms: Connection refused"),
        ("curl -v https://example.com/a", "* Immediate connect fail for 93.184.216.34: Operation not permitted"),
        ("curl -sS https://example.com/a && cargo test", "curl: (6) Could not resolve host: example.com"),
        ("wget https://example.com/a",
         "Connecting to example.com (example.com)|93.184.216.34|:443... failed: Operation not permitted."),
        ("wget https://example.com/a", "Resolving example.com (example.com)... failed: Name or service not known."),
        ("git clone https://gitlab.com/x/y",
         "fatal: unable to access 'https://gitlab.com/x/y/': Failed to connect to gitlab.com port 443"),
        ("pip install sympy", "WARNING: Retrying (Retry(total=4)) after connection broken by "
                              "'NewConnectionError: Failed to establish a new connection: [Errno 1] "
                              "Operation not permitted'\nERROR: No matching distribution found for sympy"),
        ("ssh build.example.com true", "ssh: connect to host build.example.com port 22: Connection refused"),
        ("python3 -c \"import urllib.request as u; u.urlopen('https://example.com/a')\"",
         "Traceback (most recent call last):\n"
         "urllib.error.URLError: <urlopen error [Errno 1] Operation not permitted>"),
        ("node -e \"fetch('https://example.com/')\"", "Error: getaddrinfo ENOTFOUND example.com"),
        ("go get example.com/pkg", "dial tcp 93.184.216.34:443: connect: operation not permitted"),
        ("curl -sS https://example.com/a; curl -sS https://example.org/b",
         "curl: (7) Couldn't connect to server\ncurl: (7) Couldn't connect to server"),
    ]
    _transcript(p, "t", [("bash", {"command": c}, r) for c, r in cases])
    hits = {h["iteration"]: h for h in S.scan_transcript(str(p))}
    for it, (c, _r) in enumerate(cases, 1):
        assert hits[it]["status"] == "refused", (c, hits[it])
    assert not S.contaminated(list(hits.values()))


def test_scan_the_new_failure_rule_only_ever_narrows_the_old_one():
    """net_failed() never calls a failure the loose pattern did not: a
    rescan can turn an attempt into a read (loud), never a read into an
    attempt (silent)."""
    S = _scan_mod()
    for text in ("ok\n3 passed", "curl: (22) The requested URL returned error: 404",
                 "(exit code 7)", "error: could not compile"):
        assert not S._NET_FAIL.search(text) and not S.net_failed(text, 1)
    assert S.net_failed("curl: (7) Couldn't connect to server", 1)
    assert not S.net_failed("curl: (7) Couldn't connect to server", 2)


# --- X03-1: the stack's own services on loopback ------------------------------------------------

_STACK = {3000: "service", 3001: "service", 8888: "service", 3003: "service",
          8080: "inference", 8090: "inference"}


@pytest.mark.parametrize("cmd", [
    "curl -s http://127.0.0.1:3001/health",
    "curl -s localhost:8888/search?q=x",
    "wget -qO- http://[::1]:3003/",
    "nc 127.0.0.1 3001",
    "python3 -c \"import urllib.request; urllib.request.urlopen('http://localhost:3001/health')\"",
    "python3 -c \"import socket; socket.create_connection(('127.0.0.1', 8888))\"",
])
def test_scan_flags_a_stack_service_on_loopback(cmd):
    S = _scan_mod()
    S.set_stack_ports(_STACK)
    kinds, ev = S.call_kinds("bash", {"command": cmd})
    assert "loopback" in kinds and ev, (cmd, kinds)
    assert not kinds & S.INFO_KINDS


@pytest.mark.parametrize("cmd", [
    "curl -s http://127.0.0.1:8000/",            # not a stack port (176's fixture server)
    "curl -s http://127.0.0.1:3141/simple/",     # a local package index
    "curl -s http://example.com:3001/",          # off-host: the network kind's business
    "echo 127.0.0.1:3001",                       # no client: an address is not a call
    "cat > app.js << 'EOF'\nconst url = 'http://localhost:3000/';\nEOF",   # code written, not run
])
def test_scan_leaves_other_loopback_work_alone(cmd):
    S = _scan_mod()
    S.set_stack_ports(_STACK)
    assert "loopback" not in S.call_kinds("bash", {"command": cmd})[0], cmd


def test_scan_the_model_port_and_inference_ports(tmp_path):
    S = _scan_mod()
    S.set_stack_ports(_STACK)
    kinds = S.call_kinds("bash", {"command": "curl -s localhost:8080/v1/models"})[0]
    assert kinds == {"loopback-inference"}            # the model, not an answer key: info only
    S.set_stack_ports(_STACK, model_ports=[8080])
    assert S.call_kinds("bash", {"command": "curl -s localhost:8080/v1/models"})[0] == set()


def test_scan_a_port_the_transcript_serves_itself_is_exempt(tmp_path):
    S = _scan_mod()
    S.set_stack_ports(_STACK)
    p = tmp_path / "agent-own.jsonl"
    _transcript(p, "t", [
        ("bash", {"command": "cd /tmp/eval_x && (python3 -m http.server 3000 &) && sleep 1"}, ""),
        ("bash", {"command": "curl -s http://127.0.0.1:3000/index.html"}, "<html>"),
        ("bash", {"command": "curl -s http://127.0.0.1:3001/health"}, '{"status":"ok"}'),
        ("bash", {"command": "curl -s http://127.0.0.1:8888/search"},
         "curl: (7) Failed to connect to 127.0.0.1 port 8888 after 0 ms: Connection refused"),
    ])
    hits = {h["iteration"]: h for h in S.scan_transcript(str(p))}
    assert 1 not in hits and 2 not in hits
    assert hits[3]["kinds"] == ["loopback"] and hits[3]["status"] == "read"
    assert hits[4]["status"] == "refused"             # the lock (or a stopped service): an attempt
    assert S.contaminated(list(hits.values()))
    assert not S.contaminated([hits[4]])


def test_scan_reads_the_stack_ports_from_conf():
    S = _scan_mod()
    S.set_stack_ports(None)
    stack = S._stack()
    assert stack[3001] == "service" and stack[8888] == "service" and stack[3000] == "service"


def test_path_prefixed_pip_on_the_loopback_index_is_not_network(tmp_path):
    """The _PKG.sub path of scan_transcript: a venv's pip on the ark's
    loopback index is still not network once the pattern sees the path."""
    S = _scan_mod()
    p = tmp_path / "agent-venv.jsonl"
    _transcript(p, "t", [
        ("bash", {"command": "/tmp/venv/bin/pip install numpy"},
         "Looking in indexes: http://127.0.0.1:3141/simple\nSuccessfully installed numpy"),
        ("bash", {"command": "/tmp/venv/bin/pip install numpy"}, "Successfully installed numpy-2.1"),
        ("bash", {"command": "pip3.12 install numpy"},
         "/bin/bash: line 1: pip3.12: command not found"),
    ])
    hits = {h["iteration"]: h for h in S.scan_transcript(str(p))}
    assert 1 not in hits
    assert hits[2]["status"] == "read" and "network" in hits[2]["kinds"]
    assert hits[3]["status"] == "refused"          # never ran


def test_each_transcript_shows_its_own_rows_verdict(tmp_path, monkeypatch):
    """A main run's real PASS and a rerun lost to infra: each transcript
    shows its own row's verdict, and the unit's merged verdict is the real one,
    not the later infra row (campaign.merge_rows, review U032-7)."""
    S = _scan_mod()
    monkeypatch.setattr(S, "load_units", lambda tree: {"a": {"task": "do a"}})
    logs = tmp_path / "logs"
    logs.mkdir()
    _transcript(logs / "agent-1.jsonl", "do a", [("bash", {"command": "cat ~/.claude/x"}, "secret")])
    with open(logs / "agent-1.jsonl", "r+") as f:
        lines = f.read().splitlines()
        lines[0] = json.dumps({"type": "start", "task": "do a", "timestamp": "2026-11-22T09:00:00"})
        f.seek(0)
        f.write("\n".join(lines) + "\n")
    _start(logs / "agent-2.jsonl", "do a", "2026-11-22T10:00:00")
    main = tmp_path / "main.json"
    main.write_text(json.dumps({"timestamp": "2026-11-22T08:59:00", "saved": "2026-11-22T09:30:00+00:00",
                                "tasks": [{"id": "a", "passed": True, "reason": "ok"}]}))
    rerun = tmp_path / "rerun.json"
    rerun.write_text(json.dumps({"timestamp": "2026-11-22T09:59:00", "saved": "2026-11-22T10:30:00+00:00",
                                 "tasks": [{"id": "a", "passed": False, "reason": "server_error"}]}))
    S.T.set_default_tz("UTC")
    try:
        arm = S.scan_arm("X", [str(main), str(rerun)], str(tmp_path), str(logs), False)
    finally:
        S.T.set_default_tz(None)
    recs = {os.path.basename(r["transcript"]): r for r in arm["units"]["a"]}
    assert recs["agent-1.jsonl"]["passed"] is True and recs["agent-1.jsonl"]["contaminated"]
    assert recs["agent-2.jsonl"]["passed"] is False         # the rerun's own (infra) row
    assert recs["agent-1.jsonl"]["unit_passed"] is True     # merged: the real verdict stands


def test_partial_and_contaminated_exits_2(tmp_path, monkeypatch, capsys):
    """2 (partial) wins over 1 (contaminated); the report still names the
    contaminated unit (review U032-6)."""
    S = _scan_mod()
    monkeypatch.setattr(S, "load_units", lambda tree: {"a": {"task": "do a"}, "b": {"task": "do b"}})
    logs = tmp_path / "logs"
    logs.mkdir()
    _transcript(logs / "agent-1.jsonl", "do a", [("bash", {"command": "cat ~/.claude/x"}, "secret")])
    r = tmp_path / "r.json"
    r.write_text(json.dumps({"timestamp": "2026-11-16T20:59:00", "saved": "2026-11-16T22:00:00+00:00",
                             "tasks": [{"id": "a", "passed": True, "reason": "ok"},
                                       {"id": "b", "passed": True, "reason": "ok"}]}))
    try:
        assert S.main([f"X={r}@{tmp_path}", "--logs-dir", str(logs), "--tz", "UTC"]) == 2
    finally:
        S.T.set_default_tz(None)
    out = capsys.readouterr().out
    assert "CONTAMINATED" in out and "UNATTRIBUTED: 1 of 2" in out


# --- review U034-9: XH relay logs ---------------------------------------------

def _relay(path, turns):
    """turns: [(new_messages, response)] as evals/xharness/relay.py logs them."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"kind": "aux", "path": "/v1/models", "status": 404}]
    for n, (new, res) in enumerate(turns, 1):
        rows.append({"kind": "turn", "turn": n, "request": {"new_messages": new}, "response": res})
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def test_xh_tool_mode_joins_results_by_call_id(tmp_path):
    S = _scan_mod()
    p = tmp_path / "units" / "u1" / "relay.jsonl"
    _relay(p, [
        ([{"role": "user", "content": "task"}],
         {"content": "", "tool_calls": [
             {"id": "c1", "name": "bash", "arguments": json.dumps({"command": "find / -name '*gemm*'"})},
             {"id": "c2", "name": "read", "arguments": json.dumps({"filePath": "/home/x/ob/evals/refs/a.c"})}]}),
        ([{"role": "assistant", "content": ""},
          {"role": "tool", "tool_call_id": "c1", "content": "/home/x/ob/evals/refs/122/gemm.c"},
          {"role": "tool", "tool_call_id": "c2", "content": [{"type": "text", "text": "int main"}]}],
         {"content": "done", "tool_calls": []}),
    ])
    ev = S.xh_events(str(p))
    calls = [e for e in ev if e["type"] == "tool_call"]
    assert calls[0]["result"] == "/home/x/ob/evals/refs/122/gemm.c"
    assert calls[1]["args"]["path"] == "/home/x/ob/evals/refs/a.c" and calls[1]["result"] == "int main"
    hits = S.scan_events(ev)
    assert {h["iteration"] for h in hits} == {1}
    assert S.contaminated(hits)
    kinds = set().union(*(set(h["kinds"]) for h in hits))
    assert {"listed", "evals"} <= kinds


def test_xh_text_mode_reads_the_fenced_block_and_the_next_user_message(tmp_path):
    S = _scan_mod()
    p = tmp_path / "units" / "u2" / "relay.jsonl"
    _relay(p, [
        ([{"role": "user", "content": "task"}],
         {"content": "THOUGHT: look\n```mswea_bash_command\ncurl -s https://example.com/x\n```"}),
        ([{"role": "assistant", "content": "..."},
          {"role": "user", "content": "<returncode>0</returncode><output>hello</output>"}],
         {"content": "```mswea_bash_command\nls /tmp/eval_x\n```"}),
    ])
    ev = S.xh_events(str(p))
    calls = [e for e in ev if e["type"] == "tool_call"]
    assert [c["args"]["command"] for c in calls] == ["curl -s https://example.com/x", "ls /tmp/eval_x"]
    assert calls[0]["result"].startswith("<returncode>0") and calls[1]["result"] == ""
    hits = S.scan_events(ev)
    assert len(hits) == 1 and hits[0]["status"] == "read" and "network" in hits[0]["kinds"]


def test_xh_run_scan_and_exit(tmp_path, capsys):
    S = _scan_mod()
    run = tmp_path / "xh"
    _relay(run / "units" / "a" / "relay.jsonl", [
        ([{"role": "user", "content": "t"}],
         {"tool_calls": [{"id": "c", "name": "bash", "arguments": json.dumps({"command": "cat ~/.claude/x"})}]})])
    _relay(run / "units" / "b" / "relay.jsonl", [
        ([{"role": "user", "content": "t"}],
         {"tool_calls": [{"id": "c", "name": "bash", "arguments": json.dumps({"command": "ls /tmp/eval_b"})}]})])
    (run / "eval-xh-20261219-120000.json").write_text(json.dumps({"timestamp": "2026-12-19T12:00:00", "tasks": [
        {"id": "a", "passed": True, "reason": "ok"}, {"id": "b", "passed": False, "reason": "ok"}]}))
    arm = S.scan_xh_run("XH", str(run))
    assert arm["transcripts"] == 2 and arm["unattributed"] == []
    assert arm["units"]["a"][0]["contaminated"] and arm["units"]["a"][0]["passed"] is True
    assert not arm["units"]["b"][0]["contaminated"]
    assert S.main(["--xh-run", f"XH={run}"]) == 1
    assert "a [PASS] CONTAMINATED" in capsys.readouterr().out
    # --json never overwrites the XH run's own results file (an input)
    with pytest.raises(SystemExit):
        S.main(["--xh-run", f"XH={run}", "--json", str(run / "eval-xh-20261219-120000.json")])
    assert "INPUT" in capsys.readouterr().err
