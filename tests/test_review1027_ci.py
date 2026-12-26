"""Review 2026-10-27 (R7 tests/CI): helpers the suite relies on.

R7-09: tests/_cdp_pipe.py left `ob-cdp-*` profile dirs (with a SingletonLock)
and chrome's own `com.google.Chrome.*` scratch dirs in TMPDIR, and its fixed
30 s CDP ceiling timed out under load. Driven with a fake "chrome" that makes
both kinds of litter and never answers — no browser needed.
"""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent

FAKE_CHROME = r"""#!/bin/bash
# Litter like chrome does: a scratch dir in $TMPDIR and a SingletonLock in
# the profile dir. Then never answer a CDP command.
mkdir -p "${TMPDIR:-/tmp}/com.google.Chrome.fake$$"
for a in "$@"; do
  case "$a" in --user-data-dir=*) touch "${a#--user-data-dir=}/SingletonLock" ;; esac
done
exec sleep 60
"""


def _driver(tmp_path, body: str):
    fake = tmp_path / "fake-chrome"
    fake.write_text(FAKE_CHROME)
    fake.chmod(0o755)
    tmpdir = tmp_path / "tmpdir"
    tmpdir.mkdir()
    code = textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {str(TESTS)!r})
        import _cdp_pipe
        _cdp_pipe.Chrome.CLOSE_WAIT = 0.5
        _cdp_pipe.Chrome.send = lambda self, *a, **k: (_ for _ in ()).throw(TimeoutError("fake"))
        c = _cdp_pipe.Chrome({str(fake)!r})
        for _ in range(100):                     # let the fake make its litter
            if (__import__("pathlib").Path(c.udd) / "SingletonLock").exists():
                break
            time.sleep(0.05)
    """) + textwrap.dedent(body)
    env = {**os.environ, "TMPDIR": str(tmpdir)}
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          timeout=60, env=env, stdin=subprocess.DEVNULL), tmpdir


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX")
def test_close_leaves_nothing_in_tmpdir(tmp_path):
    r, tmpdir = _driver(tmp_path, "c.close()\nprint('closed')\n")
    assert r.returncode == 0 and "closed" in r.stdout, r.stderr
    assert sorted(p.name for p in tmpdir.iterdir()) == [], "close() left litter in TMPDIR"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX")
def test_exit_without_close_still_cleans_up(tmp_path):
    """A fixture that dies before close(): the atexit hook kills the browser
    and removes its profile dir."""
    r, tmpdir = _driver(tmp_path, "print(c.proc.pid)\n")
    assert r.returncode == 0, r.stderr
    pid = int(r.stdout.split()[-1])
    assert sorted(p.name for p in tmpdir.iterdir()) == [], "exit without close() left litter"
    # Portable: /proc on Linux, `ps -o stat=` on macOS (a /proc-only check
    # always said "dead" there and could never fail, review U088-1). Poll:
    # the killed browser is a zombie until its new parent reaps it.
    sys.path.insert(0, str(TESTS))
    import _proc
    assert _proc.gone(pid, 5), "the browser outlived the interpreter"


def test_cdp_timeout_scales_with_load(monkeypatch):
    sys.path.insert(0, str(TESTS))
    import _cdp_pipe
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    monkeypatch.setattr(os, "getloadavg", lambda: (1.0, 0, 0))
    assert _cdp_pipe.default_timeout() == _cdp_pipe.BASE_TIMEOUT       # idle: unchanged
    monkeypatch.setattr(os, "getloadavg", lambda: (8.0, 0, 0))
    assert _cdp_pipe.default_timeout() == 2 * _cdp_pipe.BASE_TIMEOUT
    monkeypatch.setattr(os, "getloadavg", lambda: (400.0, 0, 0))
    assert _cdp_pipe.default_timeout() == 3 * _cdp_pipe.BASE_TIMEOUT   # capped


# ---------------------------------------------------------------------------
# R5-01 / R5-02 / R10-08: the audit gate (.github/scripts/audit_gate.py).
# Fixture reports in pip-audit's `-f json` shape (checked against pip-audit
# 2.10.1's real output).
# ---------------------------------------------------------------------------

GATE = TESTS.parent / ".github" / "scripts" / "audit_gate.py"


def _report(path, *deps):
    import json
    path.write_text(json.dumps({"dependencies": [
        {"name": n, "version": v, "vulns": [{"id": i, "fix_versions": fx, "aliases": []} for i, fx in vulns]}
        for n, v, vulns in deps], "fixes": []}))
    return str(path)


def _gate(*args):
    return subprocess.run([sys.executable, str(GATE), "--label", "lock", *args],
                          capture_output=True, text=True, timeout=30)


def test_gate_fails_what_the_change_introduces(tmp_path):
    base = _report(tmp_path / "b.json", ("starlette", "1.9.0", []), ("idna", "3.10", [("PYSEC-1", ["3.15"])]))
    # the PR downgrades starlette into a known CVE (R5-02's attack)
    head = _report(tmp_path / "h.json", ("starlette", "0.40.0", [("GHSA-x", ["1.0.0"])]),
                   ("idna", "3.10", [("PYSEC-1", ["3.15"])]))
    r = _gate("--head", head, "--gate", "--base", base)
    assert r.returncode == 1, r.stdout
    assert "::error::lock: this change introduces starlette==0.40.0 GHSA-x" in r.stdout
    assert "idna==3.10 PYSEC-1" in r.stdout and "already on the base branch" in r.stdout


def test_gate_passes_findings_the_base_already_has(tmp_path):
    """R5-01: an advisory against an untouched pin no longer blocks a PR."""
    both = (("idna", "3.10", [("PYSEC-1", ["3.15"])]),)
    r = _gate("--head", _report(tmp_path / "h.json", *both), "--gate", "--base", _report(tmp_path / "b.json", *both))
    assert r.returncode == 0 and "::warning::" in r.stdout, r.stdout


def test_untouched_file_is_advisory(tmp_path):
    r = _gate("--head", _report(tmp_path / "h.json", ("x", "1", [("V-1", ["2"])])))
    assert r.returncode == 0 and "::warning::lock: x==1 V-1" in r.stdout


def test_gate_fails_closed_when_an_audit_did_not_run(tmp_path):
    head = _report(tmp_path / "h.json", ("x", "1", []))
    assert _gate("--head", str(tmp_path / "missing.json"), "--gate", "--base-absent").returncode == 1
    assert _gate("--head", head, "--gate", "--base", str(tmp_path / "missing.json")).returncode == 1
    assert _gate("--head", head, "--gate", "--base-absent").returncode == 0      # control
    new_file = _report(tmp_path / "n.json", ("x", "1", [("V-1", [])]))
    assert _gate("--head", new_file, "--gate", "--base-absent").returncode == 1  # all of a new file is new


def test_scheduled_mode_fails_only_on_fixable(tmp_path):
    unfixable = _report(tmp_path / "u.json", ("accelerate", "1.13.0", [("PYSEC-9", [])]))
    r = _gate("--head", unfixable, "--fail-fixable")
    assert r.returncode == 0 and "no fixed release yet" in r.stdout
    fixable = _report(tmp_path / "f.json", ("pyjwt", "2.8.0", [("PYSEC-8", ["2.12.0"])]))
    assert _gate("--head", fixable, "--fail-fixable").returncode == 1


def test_the_required_audit_check_cannot_be_green_by_continue_on_error():
    import yaml
    jobs = yaml.safe_load((TESTS.parent / ".github" / "workflows" / "pr-quality.yml").read_text())["jobs"]
    (job,) = [j for j in jobs.values() if j.get("name") == "Dependency vulnerability audit"]
    assert not job.get("continue-on-error"), "the required check's conclusion would not match the run's"
    run = "\n".join(str(s.get("run", "")) for s in job["steps"])
    # The loop lives in .github/scripts/audit_all.sh (one list for both
    # workflows); --pr is its gate mode, which hands audit_gate.py --gate.
    assert "audit_all.sh --pr" in run
    assert "--gate" in AUDIT_ALL.read_text() and "audit_gate.py" in AUDIT_ALL.read_text()
    sched = yaml.safe_load((TESTS.parent / ".github" / "workflows" / "dependency-audit.yml").read_text())
    assert "schedule" in sched[True]          # yaml reads the `on:` key as True
    srun = "\n".join(str(s.get("run", "")) for j in sched["jobs"].values() for s in j["steps"])
    assert "audit_all.sh --scheduled" in srun


# ---------------------------------------------------------------------------
# Review 2026-12-25 S3-05: one audited-file list (C07-2, U002-3, U002-4,
# X12-5), the PR gate failing closed without its base (U002-5), skipped
# dependencies (C07-10), the scheduled summary (C07-11), Dependabot's
# cooldown and CI-off limit (C07-6, U002-2, U002-1, X12-4).
# ---------------------------------------------------------------------------

REPO = TESTS.parent
AUDIT_ALL = REPO / ".github" / "scripts" / "audit_all.sh"


def _git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                          timeout=60, check=True).stdout


def test_every_tracked_requirements_file_is_audited_by_both_workflows():
    """The two workflows kept their own lists and both missed Project Maya's
    set and the xharness lock (the PR gate also Open-Jev). Now both run
    audit_all.sh, whose list is git ls-files: every tracked requirements
    file except the *.in sources and the relock script is in it."""
    tracked = [f for f in _git(REPO, "ls-files", "*requirements*").split()
               if not f.endswith((".in", ".sh"))]
    listed = subprocess.run(["bash", str(AUDIT_ALL), "--list"], capture_output=True, text=True,
                            timeout=60, check=True).stdout.split()
    assert sorted(tracked) == sorted(listed)
    for must in ("scripts/engines/maya/requirements.lock", "evals/xharness/mini-requirements.lock",
                 "scripts/instinct/openjev/requirements.txt", "agents/requirements.lock",
                 ".github/ci-requirements/audit.txt"):
        assert must in listed
    for wf in ("pr-quality.yml", "dependency-audit.yml"):
        text = (REPO / ".github" / "workflows" / wf).read_text()
        assert "audit_all.sh" in text, wf
        assert "for f in" not in text, f"{wf} carries its own file list again"
    # unique report names: two files called requirements.txt must not collide
    labels = [f"{Path(f).parent.name}-{Path(f).name}" for f in listed]
    assert len(set(labels)) == len(labels)


def test_pr_gate_fails_without_its_base():
    """U002-5: a failed base fetch used to leave gate=0 and audit every file
    in advisory mode, which always passes."""
    import yaml
    jobs = yaml.safe_load((REPO / ".github" / "workflows" / "pr-quality.yml").read_text())["jobs"]
    run = "\n".join(str(s.get("run", "")) for s in jobs["pip-audit"]["steps"])
    assert "&& gate=1" not in run
    assert 're-run the job"; exit 1' in run and "no valid PR base commit" in run
    for bad in ("", "abc"):
        r = subprocess.run(["bash", str(AUDIT_ALL), "--pr", bad], capture_output=True, text=True, timeout=60)
        assert r.returncode == 1 and "::error::" in r.stdout


STUB_PIP_AUDIT = r"""#!/bin/bash
# pip-audit -r FILE ... -o OUT: a report with one finding per `name==version`
# line whose name starts with vuln (fix_versions: "fixable" in the name), and
# a skip_reason for a name starting with skip.
while [[ $# -gt 0 ]]; do case "$1" in -r) req="$2"; shift 2 ;; -o) out="$2"; shift 2 ;; *) shift ;; esac; done
echo "$req" >> "$STUB_LOG"
python3 - "$req" "$out" <<'PY'
import json, sys
deps = []
for line in open(sys.argv[1]):
    line = line.strip()
    if "==" not in line or line.startswith("#"):
        continue
    n, v = line.split("==", 1)
    d = {"name": n, "version": v, "vulns": []}
    if n.startswith("vuln"):
        d["vulns"] = [{"id": "GHSA-" + n, "fix_versions": ["9"] if "fixable" in n else [], "aliases": []}]
    if n.startswith("skip"):
        d = {"name": n, "skip_reason": "Dependency not found on PyPI"}
    deps.append(d)
json.dump({"dependencies": deps, "fixes": []}, open(sys.argv[2], "w"))
PY
"""


def _audit_repo(tmp_path):
    """A git repo with audit_all.sh + audit_gate.py and two requirements
    files at a base commit; returns (repo, base sha, env)."""
    repo = tmp_path / "repo"
    (repo / ".github" / "scripts").mkdir(parents=True)
    for n in ("audit_all.sh", "audit_gate.py"):
        (repo / ".github" / "scripts" / n).write_text((REPO / ".github" / "scripts" / n).read_text())
    (repo / "a").mkdir(); (repo / "b").mkdir()
    (repo / "a" / "requirements.txt").write_text("ok==1\nvuln-old==1\n")
    (repo / "b" / "requirements.txt").write_text("ok==1\n")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
    base = _git(repo, "rev-parse", "HEAD").strip()
    stub = tmp_path / "pip-audit"
    stub.write_text(STUB_PIP_AUDIT)
    stub.chmod(0o755)
    env = dict(os.environ, PIP_AUDIT=str(stub), PYTHON=sys.executable, STUB_LOG=str(tmp_path / "log"),
               AUDIT_OUT=str(tmp_path / "out"))
    env.pop("RUNNER_TEMP", None)
    env.pop("GITHUB_STEP_SUMMARY", None)
    return repo, base, env


def _run_all(repo, env, *args):
    return subprocess.run(["bash", str(repo / ".github" / "scripts" / "audit_all.sh"), *args],
                          capture_output=True, text=True, timeout=120, env=env)


def test_audit_all_gates_only_what_the_change_brings_in(tmp_path):
    repo, base, env = _audit_repo(tmp_path)
    # the change adds a vulnerable pin to b/; a/'s old finding is untouched
    (repo / "b" / "requirements.txt").write_text("ok==1\nvuln-new==1\n")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "head")
    r = _run_all(repo, env, "--pr", base)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "::error::b/requirements.txt: this change introduces vuln-new==1" in r.stdout
    assert "::warning::a/requirements.txt: vuln-old==1" in r.stdout
    # both files audited at the head, the changed one at the base too
    audited = (tmp_path / "log").read_text().split()
    assert "a/requirements.txt" in audited and "b/requirements.txt" in audited
    assert any(f.endswith("b-requirements.txt.base.txt") for f in audited)
    assert not any(f.endswith("a-requirements.txt.base.txt") for f in audited)
    # advisory mode (a push to main): the same tree passes with warnings
    r = _run_all(repo, env)
    assert r.returncode == 0 and "::warning::b/requirements.txt: vuln-new==1" in r.stdout


def test_audit_all_scheduled_fails_only_on_a_fix(tmp_path):
    repo, _, env = _audit_repo(tmp_path)
    r = _run_all(repo, env, "--scheduled")
    assert r.returncode == 0 and "no fixed release yet" in r.stdout, r.stdout
    (repo / "b" / "requirements.txt").write_text("vuln-fixable==1\n")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "x")
    r = _run_all(repo, env, "--scheduled")
    assert r.returncode == 1 and "::error::b/requirements.txt: vuln-fixable==1" in r.stdout


def test_skipped_dependencies_are_warned_in_every_mode(tmp_path):
    """C07-10: a dependency pip-audit could not audit counted as clean."""
    import json
    rep = tmp_path / "h.json"
    rep.write_text(json.dumps({"dependencies": [
        {"name": "ghost", "skip_reason": "Dependency not found on PyPI and could not be audited: ghost (1.0)"},
        {"name": "ok", "version": "1", "vulns": []}], "fixes": []}))
    for mode in ([], ["--fail-fixable"], ["--gate", "--base-absent"]):
        r = _gate("--head", str(rep), *mode)
        assert "::warning::lock: pip-audit could not audit ghost: Dependency not found" in r.stdout, (mode, r.stdout)
        assert r.returncode == 0, (mode, r.stdout)


def test_fail_fixable_writes_the_step_summary(tmp_path):
    """C07-11: the weekly run's page listed nothing to bump."""
    summary = tmp_path / "summary.md"
    rep = _report(tmp_path / "f.json", ("pyjwt", "2.8.0", [("PYSEC-8", ["2.12.0"])]),
                  ("accelerate", "1.13.0", [("PYSEC-9", [])]))
    r = subprocess.run([sys.executable, str(GATE), "--label", "lock", "--head", rep, "--fail-fixable"],
                       capture_output=True, text=True, timeout=30,
                       env=dict(os.environ, GITHUB_STEP_SUMMARY=str(summary)))
    assert r.returncode == 1
    text = summary.read_text()
    assert "### lock: 2 advisory finding(s), 1 with a fixed release" in text
    assert "- **FIX** pyjwt==2.8.0 PYSEC-8" in text and "- accelerate==1.13.0 PYSEC-9" in text
    assert "--fail-fixable" in GATE.read_text().split("\n\n")[1]       # the usage line names it


def test_dependabot_follows_the_14_day_rule_and_ci_off_limit():
    import yaml
    cfg = yaml.safe_load((REPO / ".github" / "dependabot.yml").read_text())
    for u in cfg["updates"]:
        assert u["cooldown"]["default-days"] == 14, u["package-ecosystem"]
    (pip,) = [u for u in cfg["updates"] if u["package-ecosystem"] == "pip"]
    # Actions (and the relock workflow) are off: version PRs could never go
    # green. Security updates are not bound by this limit.
    assert pip["open-pull-requests-limit"] == 0
    assert "docker" not in {u["package-ecosystem"] for u in cfg["updates"]}
