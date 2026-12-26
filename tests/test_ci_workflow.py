#!/usr/bin/env python3
"""CI workflow and test-runner invariants that an edit can silently break.

The full pytest step ignores every file a named pytest step already ran (so
~2 min of suites stop running twice). The two lists must agree: a file
ignored in the full run but named nowhere would never run in CI at all.

Since 2026-10-09 the same question is asked of the SHELL suites (one with 56
checks on the skill-import gate ran locally and never in CI), and of the
workflow's shape: parallel jobs behind one required `test` job, tools and
zig installed by hash, no skip that exits 0, no "ALL PASSED" without pytest.

Run: python3 -m pytest tests/test_ci_workflow.py -q
"""
from __future__ import annotations

import fnmatch
import glob
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
CI = WORKFLOWS / "ci.yml"
QUALITY = WORKFLOWS / "pr-quality.yml"
RELOCK = WORKFLOWS / "dependabot-relock.yml"
CI_REQS = REPO / ".github" / "ci-requirements"
RUNNER = REPO / "tests" / "run_tests.sh"


def _jobs(path: Path) -> dict:
    return yaml.safe_load(path.read_text())["jobs"]


def _runs(job: dict) -> str:
    return "\n".join(str(s.get("run", "")) for s in job.get("steps", []))


def _pytest_runs(text: str) -> list[str]:
    """Each `python -m pytest ...` command, a folded (>-) block joined."""
    runs, lines = [], text.splitlines()
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith("run: python -m pytest"):
            runs.append(s[len("run: "):])
        elif s == "run: >-":
            ind = len(ln) - len(ln.lstrip())
            block = []
            for nxt in lines[i + 1:]:
                if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= ind:
                    break
                block.append(nxt.strip())
            cmd = " ".join(x for x in block if x)
            if cmd.startswith("python -m pytest"):
                runs.append(cmd)
    return runs


def split(text: str) -> tuple[set[str], set[str], list[str]]:
    """(files the named steps run, --ignore paths, --ignore-glob patterns)."""
    named, ignored, globs, full = set(), set(), [], 0
    for cmd in _pytest_runs(text):
        args = cmd.replace("'", "").split()[3:]
        if "tests/" in args:
            full += 1
            ignored |= {a.split("=", 1)[1] for a in args if a.startswith("--ignore=")}
            globs += [a.split("=", 1)[1] for a in args if a.startswith("--ignore-glob=")]
        else:
            for a in args:
                if a.startswith("tests/"):
                    hits = sorted(str(p.relative_to(REPO)) for p in REPO.glob(a))
                    assert hits, f"a named CI pytest step runs {a}, which matches no file"
                    named |= set(hits)
    assert full == 1, f"expected one full `pytest tests/` run, found {full}"
    return named, ignored, globs


def _ignored(path: str, ignored: set[str], globs: list[str]) -> bool:
    return path in ignored or any(fnmatch.fnmatch(path, g) for g in globs)


def test_the_full_run_skips_exactly_what_the_named_steps_ran():
    named, ignored, globs = split(CI.read_text())
    assert named, "no named pytest step found (parser drift?)"
    twice = sorted(p for p in named if not _ignored(p, ignored, globs))
    assert not twice, f"named AND in the full run (runs twice): {twice}"
    every = [str(p.relative_to(REPO)) for p in (REPO / "tests").glob("test_*.py")]
    never = sorted(p for p in every if _ignored(p, ignored, globs) and p not in named)
    assert not never, f"ignored by the full run and named nowhere (never runs in CI): {never}"
    assert all((REPO / p).exists() for p in ignored), "an --ignore names a file that is gone"


def test_the_check_catches_an_ignore_with_no_named_step():
    """Negative control on a built workflow: ignoring a suite nobody names."""
    fake = ("      - name: a\n        run: python -m pytest tests/test_tools.py -q\n"
            "      - name: full\n        run: >-\n          python -m pytest tests/ -q\n"
            "          --ignore=tests/test_tools.py --ignore=tests/test_edge.py\n")
    named, ignored, globs = split(fake)
    assert named == {"tests/test_tools.py"}
    assert ignored == {"tests/test_tools.py", "tests/test_edge.py"}
    never = [p for p in ignored if p not in named]
    assert never == ["tests/test_edge.py"]


WIRING_REF = REPO / "tests" / "wiring-baseline.ref"


def test_the_wiring_baseline_proof_is_pinned_and_required():
    """The byte-identity proof went dead once the wiring reached main (every
    PR base carried it, so no baseline ref was set). It is pinned to a
    pre-wiring release and must not skip. The pin is one file that CI and
    tests/run_tests.sh both read (review U085-8: with CI off, every local run
    skipped the proof)."""
    assert re.fullmatch(r"v\d+\.\d+\.\d+\n?", WIRING_REF.read_text()), "no pinned baseline ref"
    text = CI.read_text()
    step = text[text.index("name: beast-hydra / beast-instinct stack wiring tests"):]
    step = step[:step.index("      - name:", 10)]
    assert re.search(r"^\s*ref=.*tests/wiring-baseline\.ref", step, re.M), "CI does not read the pin file"
    assert "WIRING_BASELINE_REQUIRED=1" in step
    assert "tests/wiring-baseline.ref" in RUNNER.read_text()
    assert "refs/tags/$ref" in step, "a depth-1 checkout has no tags: fetch the pinned one"


def test_the_i8_guard_gets_a_base():
    text = CI.read_text()
    assert "OPENBEAST_I8_BASE=$BASE_SHA" in text and "OPENBEAST_I8_BASE=none" in text
    assert text.index("OPENBEAST_I8_BASE=") < text.index("name: beast-hydra / beast-instinct tests")
    # ...and in the SAME job: $GITHUB_ENV and the deepened history do not
    # cross jobs, so a guard in another job gives the test no base at all.
    owners = [name for name, job in _jobs(CI).items()
              if "tests/test_instinct_*.py" in _runs(job) and "--ignore" not in
              next(str(s.get("run", "")) for s in job["steps"] if "tests/test_instinct_*.py" in str(s.get("run", "")))]
    assert len(owners) == 1, owners
    names = [s.get("name") for s in _jobs(CI)[owners[0]]["steps"]]
    assert "Era-lock guard base (I8)" in names
    assert names.index("Era-lock guard base (I8)") < names.index("beast-hydra / beast-instinct tests")


def _wiring_step(text: str) -> str:
    step = text[text.index("name: beast-hydra / beast-instinct stack wiring tests"):]
    return step[:step.index("      - name:", 10)]


def _i8_base_depth(guard: str) -> int:
    """Commits in BASE..HEAD after the I8 deepen, then the wiring step's base
    fetch line `guard`, run in a depth-1 clone of a built repo."""
    import subprocess
    import tempfile

    def git(cwd, *a):
        return subprocess.run(["git", "-c", "protocol.file.allow=always", *a], cwd=cwd,
                              check=True, capture_output=True, text=True,
                              env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                                   "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                                   "PATH": "/usr/bin:/bin", "HOME": tmp}).stdout.strip()

    with tempfile.TemporaryDirectory() as tmp:
        up = Path(tmp) / "up"
        up.mkdir()
        git(up, "init", "-q", "-b", "main")
        # A PR forked from an older main, while main moved on to `base`;
        # CI's HEAD is the refs/pull merge commit of the two.
        for i in range(3):
            git(up, "commit", "-q", "--allow-empty", "-m", f"old{i}")
        git(up, "checkout", "-q", "-b", "pr")
        for i in range(2):                        # the PR's own commits
            git(up, "commit", "-q", "--allow-empty", "-m", f"pr{i}")
        git(up, "checkout", "-q", "main")
        for i in range(3):                        # main after the fork
            git(up, "commit", "-q", "--allow-empty", "-m", f"main{i}")
        base = git(up, "rev-parse", "HEAD")
        git(up, "merge", "-q", "--no-ff", "--no-edit", "pr")
        head = git(up, "rev-parse", "HEAD")
        wt = Path(tmp) / "wt"
        git(tmp, "clone", "-q", "--depth=1", f"file://{up}", str(wt))
        git(wt, "fetch", "-q", "--no-tags", "--depth=200", "origin", base, head)
        subprocess.run(["bash", "-c", guard], cwd=wt, check=True, capture_output=True,
                       env={"BASE_SHA": base, "PATH": "/usr/bin:/bin", "HOME": tmp,
                            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "protocol.file.allow",
                            "GIT_CONFIG_VALUE_0": "always"})
        return len(git(wt, "log", "--format=%H", f"{base}..{head}").split())


def test_the_wiring_step_does_not_reshallow_the_i8_base():
    """The wiring step ran `git fetch --depth=1 origin $BASE_SHA` after I8
    deepened it, which made the base a shallow root again: I8's BASE..HEAD
    then held main's own history too, and could fail a PR over an old
    instinct commit on main."""
    line = next(ln.strip() for ln in _wiring_step(CI.read_text()).splitlines()
                if '"$BASE_SHA"' in ln and "fetch" in ln)
    assert _i8_base_depth(line) == 3, line  # pr0, pr1, the merge
    # negative control: the old unguarded fetch widens the range
    assert _i8_base_depth('git fetch --no-tags --depth=1 origin "$BASE_SHA"') > 3


# ---------------------------------------------------------------------------
# F1: every shell suite runs in CI and in tests/run_tests.sh
# ---------------------------------------------------------------------------

# Needs a live stack (llama-server, WebUI): run by hand after a boot.
NOT_IN_CI = {"test_smoke.sh"}


def unrun_shell_suites(suites: list[str], runner_text: str, test_scripts_text: str) -> list[str]:
    """Suites neither run by `runner_text` nor from inside test_scripts.sh
    (which both runners execute)."""
    def runs(text: str, suite: str) -> bool:
        return re.search(r"(?m)^[^#\n]*\bbash\b[^\n#]*tests/" + re.escape(suite) + r"\b", text) is not None

    def listed(text: str, suite: str) -> bool:      # run_tests.sh's "file|label" loop
        return re.search(r'(?m)^\s*"' + re.escape(suite) + r"\|", text) is not None

    return sorted(s for s in suites if s not in NOT_IN_CI
                  and not runs(runner_text, s) and not listed(runner_text, s)
                  and not runs(test_scripts_text, s))


def _shell_suites() -> list[str]:
    return sorted(p.name for p in (REPO / "tests").glob("test_*.sh"))


def test_every_shell_suite_runs_in_ci():
    ts = (REPO / "tests" / "test_scripts.sh").read_text()
    missing = unrun_shell_suites(_shell_suites(), CI.read_text(), ts)
    assert not missing, f"shell suites CI never runs: {missing} (add a `bash tests/<suite>` step)"


def test_every_shell_suite_runs_in_run_tests_sh():
    ts = (REPO / "tests" / "test_scripts.sh").read_text()
    missing = unrun_shell_suites(_shell_suites(), RUNNER.read_text(), ts)
    assert not missing, f"shell suites tests/run_tests.sh never runs: {missing}"


def test_the_shell_suite_check_catches_a_suite_nobody_runs():
    """Negative control on built text: one suite named, one only mentioned in
    a comment, one run from inside test_scripts.sh, one in the runner's list."""
    ci = ("      - run: bash tests/test_a.sh\n"
          "      # bash tests/test_b.sh is mentioned here and never run\n")
    ts = '_OUT="$(bash "$REPO_DIR/tests/test_c.sh" 2>&1)"\n'
    suites = ["test_a.sh", "test_b.sh", "test_c.sh", "test_d.sh", "test_smoke.sh"]
    assert unrun_shell_suites(suites, ci, ts) == ["test_b.sh", "test_d.sh"]
    assert unrun_shell_suites(suites, ci + '  "test_d.sh|label" \\\n', ts) == ["test_b.sh"]


# ---------------------------------------------------------------------------
# F27: parallel jobs behind the one required check
# ---------------------------------------------------------------------------

def _gate_script() -> str:
    (step,) = _jobs(CI)["test"]["steps"]
    return step["run"]


def test_the_required_check_is_a_gate_over_every_other_job():
    """Branch protection requires a check named exactly `test`. It must
    exist, wait for every other job, and run even when one of them failed —
    a job skipped because its `needs` failed reports as passed."""
    jobs = _jobs(CI)
    gate = jobs["test"]
    assert gate.get("name", "test") == "test"
    assert sorted(gate["needs"]) == sorted(j for j in jobs if j != "test")
    assert "always()" in str(gate.get("if"))
    assert len(jobs) >= 4, "the split is gone: CI is one serial job again"


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed (the runner image has it)")
@pytest.mark.parametrize("results,rc", [
    ({"pytest": "success", "shell": "success"}, 0),
    ({"pytest": "success", "shell": "failure"}, 1),
    ({"pytest": "cancelled", "shell": "success"}, 1),
    ({"pytest": "success", "shell": "skipped"}, 1),
])
def test_the_gate_script_fails_unless_every_job_succeeded(results, rc):
    needs = {k: {"result": v, "outputs": {}} for k, v in results.items()}
    r = subprocess.run(["bash", "-eo", "pipefail", "-c", _gate_script()], capture_output=True, text=True,
                       env={"PATH": os.environ["PATH"], "RESULTS": json.dumps(needs)})
    assert r.returncode == rc, r.stdout + r.stderr
    if rc:
        bad = next(k for k, v in results.items() if v != "success")
        assert f"{bad}: {results[bad]}" in r.stdout


@pytest.mark.parametrize("wf", [CI, QUALITY], ids=lambda p: p.name)
def test_runs_on_main_are_not_cancelled(wf):
    cip = yaml.safe_load(wf.read_text())["concurrency"]["cancel-in-progress"]
    assert cip is not True and "pull_request" in str(cip), cip


def test_every_ci_pytest_call_has_a_per_test_timeout():
    runs = _pytest_runs(CI.read_text())
    assert runs and all(re.search(r"--timeout=\d+", r) for r in runs), runs
    assert re.search(r"(?mi)^pytest-timeout==", (CI_REQS / "test.txt").read_text())


# ---------------------------------------------------------------------------
# supply S16 / F6: what CI installs, it installs by hash
# ---------------------------------------------------------------------------

def _pins(path: Path) -> dict[str, tuple[str, int]]:
    """{normalised name: (version, number of sha256 hashes)} of a pip file."""
    out, cur = {}, None
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z0-9._-]+)==(\S+)", line)
        if m:
            cur = re.sub(r"[-_.]+", "-", m.group(1)).lower()
            out[cur] = (m.group(2), len(re.findall(r"--hash=sha256:[0-9a-f]{64}\b", line)))
        else:
            assert cur and line.startswith(" "), f"{path.name}: unexpected line {line!r}"
            n = len(re.findall(r"--hash=sha256:[0-9a-f]{64}\b", line))
            assert n, f"{path.name}: a continuation line that is not a sha256 hash: {line!r}"
            out[cur] = (out[cur][0], out[cur][1] + n)
    return out


@pytest.mark.parametrize("name", ["test", "lint", "audit"])
def test_ci_tool_requirements_are_exact_and_hashed(name):
    wanted = _pins(CI_REQS / f"{name}.in")
    assert wanted, f"{name}.in pins nothing"
    got = _pins(CI_REQS / f"{name}.txt")
    for pkg, (version, _n) in wanted.items():
        assert got.get(pkg, ("", 0))[0] == version, f"{name}.txt is stale for {pkg}: relock.sh {name}"
    assert all(n >= 1 for _v, n in got.values()), "a pin with no hash"


def test_ci_test_tools_do_not_repin_what_the_agents_lock_pins():
    """test.txt is installed with --no-deps on top of the agents lock; a
    package in both would be two pins to keep in step by hand."""
    both = set(_pins(CI_REQS / "test.txt")) & set(_pins(REPO / "agents" / "requirements.lock"))
    assert not both, f"in both test.txt and agents/requirements.lock: {sorted(both)}"


def unhashed_pip_installs(text: str) -> list[str]:
    """`pip install` command lines that would take unpinned content."""
    cmds = re.sub(r"\\\n\s*", " ", text)          # join continued lines
    return [ln.strip() for ln in cmds.splitlines()
            if re.search(r"\bpip3?\b.*\binstall\b", ln) and not ln.lstrip().startswith("#")
            and "--require-hashes" not in ln]


@pytest.mark.parametrize("wf", sorted(WORKFLOWS.glob("*.yml")), ids=lambda p: p.name)
def test_no_workflow_installs_an_unpinned_package(wf):
    assert unhashed_pip_installs(wf.read_text()) == []


def test_the_unpinned_install_check_can_fail():
    bad = ("        run: |\n          python -m pip install -q -U pip pytest\n"
           "          # pip install ruff  (a comment)\n"
           "          python3 -m pip install -q --dry-run \\\n            --require-hashes -r a.lock\n")
    assert unhashed_pip_installs(bad) == ["python -m pip install -q -U pip pytest"]


def test_zig_is_downloaded_from_ziglang_and_checked_before_it_is_unpacked():
    (step,) = [s for job in _jobs(CI).values() for s in job["steps"]
               if "zig" in str(s.get("name", "")).lower()]
    assert re.fullmatch(r"[0-9a-f]{64}", step["env"]["ZIG_SHA256"])
    run = step["run"]
    assert "https://ziglang.org/download/${ZIG_VERSION}/" in run
    assert run.index("sha256sum -c") < run.index("tar -x") < run.index("GITHUB_PATH")
    # the job that gets zig is the one that runs the zig-gated tests
    (owner,) = [n for n, job in _jobs(CI).items() if step in job["steps"]]
    assert "pytest --timeout=300 tests/ -q" in " ".join(_runs(_jobs(CI)[owner]).split())


# ---------------------------------------------------------------------------
# supply S1: a touched lock is re-resolved, and never by the job that can push
# ---------------------------------------------------------------------------

def test_a_changed_lock_is_checked_against_a_fresh_resolve():
    """...and the check is under the REQUIRED `test` gate (install-supply-chain
    finding): in pr-quality.yml it was not a required status check, so a PR
    whose lock it rejected could merge with it red."""
    checkers = [n for n, job in _jobs(CI).items() if "pydeps.sh check" in _runs(job)]
    assert checkers, "no CI job runs ./scripts/pydeps.sh check"
    job = _jobs(CI)[checkers[0]]
    assert "agents/requirements.lock agents/requirements.txt" in _runs(job)
    assert not job.get("continue-on-error")
    assert checkers[0] in _jobs(CI)["test"]["needs"]
    assert not [n for n, j in _jobs(QUALITY).items() if "pydeps.sh check" in _runs(j)], \
        "a second, non-required copy would only invite reading the wrong one"


def test_the_lock_is_installed_on_targets_it_was_not_resolved_on():
    """Install-supply-chain finding: the comment said the 3.12/ubuntu install
    proved the lock on 'a python and platform that are NOT the box it was
    generated on' — but the lock IS resolved on 3.12/ubuntu. The rig's 3.14
    and a Mac client get a hash-checked dry run of their own."""
    jobs = _jobs(CI)
    job = jobs["lock-installs"]
    legs = {(i["os"], i["python"]) for i in job["strategy"]["matrix"]["include"]}
    assert ("ubuntu-latest", "3.14") in legs
    assert any(os_.startswith("macos") for os_, _ in legs)
    # The Sparks (aarch64 Linux, python 3.12), the command center included.
    assert ("ubuntu-24.04-arm", "3.12") in legs
    assert "--require-hashes -r agents/requirements.lock" in " ".join(_runs(job).split())
    assert "lock-installs" in jobs["test"]["needs"]
    assert "NOT the box it was generated on" not in CI.read_text()


def test_the_relock_is_rechecked_by_a_job_that_cannot_push():
    jobs = _jobs(RELOCK)
    checkers = [n for n, job in jobs.items() if "pydeps.sh check" in _runs(job)]
    assert len(checkers) == 1
    perms = jobs[checkers[0]].get("permissions") or {}
    assert all(v != "write" for v in perms.values()), "the re-resolving job holds a write token"
    writers = [n for n, job in jobs.items()
               if any(v == "write" for v in (job.get("permissions") or {}).values())]
    assert writers and all(checkers[0] in jobs[w]["needs"] for w in writers)


def test_every_relock_job_is_dependabot_only_on_this_repo():
    """C07-8: github.actor alone is spoofable (a fork owner can make
    Dependabot push to the PR branch). Every job also checks who OPENED the PR
    and that its head branch is this repo's, and the comment no longer credits
    the actor check with fork safety."""
    for name, job in _jobs(RELOCK).items():
        cond = " ".join(str(job.get("if", "")).split())
        for want in ("github.actor == 'dependabot[bot]'",
                     "github.event.pull_request.user.login == 'dependabot[bot]'",
                     "github.event.pull_request.head.repo.full_name == github.repository"):
            assert want in cond, f"{name}: `if:` lacks {want}"
    text = RELOCK.read_text()
    assert "this guard is also what stops a fork's PR" not in text
    assert "pull_request_target" in text, "the comment names the trigger NOT to switch to"
    assert yaml.safe_load(text)[True] == {"pull_request": {"paths": ["agents/requirements.txt"]}}


def test_the_relock_write_token_is_not_on_gits_command_line():
    """C07-14: `git -c http...extraheader=AUTHORIZATION: ...` put the token in
    git's argv. It goes in through GIT_CONFIG_COUNT/KEY/VALUE now."""
    (step,) = [s for s in _jobs(RELOCK)["push"]["steps"] if s.get("name") == "Push the lock"]
    run = step["run"]
    assert "GIT_CONFIG_COUNT=1" in run and 'GIT_CONFIG_KEY_0="http.https://github.com/.extraheader"' in run
    assert "GIT_CONFIG_VALUE_0=" in run
    assert not re.search(r"-c\s+\S*extraheader", run), "the auth header is back on git's argv"
    assert "core.hooksPath=/dev/null" in run and "--force" not in run


def test_the_relock_rationale_matches_the_wheels_only_resolver():
    """U002-12: the resolver passes --only-binary :all:, so 'resolving an
    sdist runs its build backend' was no longer how it works."""
    text = RELOCK.read_text()
    assert "runs that package's build backend — arbitrary code" not in text
    assert "--only-binary" in text and "defense" in text
    assert "--only-binary" in (REPO / "scripts" / "lib" / "pydeps_lock.py").read_text()


def _recheck_script() -> str:
    (step,) = [s for s in _jobs(RELOCK)["recheck"]["steps"]
               if "pydeps.sh check" in str(s.get("run", ""))]
    return step["run"]


@pytest.mark.parametrize("rc, job_rc, warned", [(0, 0, False), (1, 1, False), (4, 0, True), (2, 2, False)])
def test_the_recheck_accepts_outdated_and_fails_wrong(rc, job_rc, warned, tmp_path):
    """C07-7: exit 4 (OUTDATED: the exact closure, newer releases since
    `resolve`) passes with a ::warning:: and the moved pins in the step
    summary; exit 1 (WRONG: an extra, missing or re-hashed package) and any
    other failure still fail the job. Runs the workflow's own step script
    against a stub pydeps.sh, under bash -e as GitHub runs it."""
    work = tmp_path / "work"
    (work / "scripts").mkdir(parents=True)
    (work / "agents").mkdir()
    (tmp_path / "relock").mkdir()
    (tmp_path / "relock" / "requirements.lock").write_text("certifi==1 \\\n    --hash=sha256:00\n")
    (work / "scripts" / "pydeps.sh").write_text(
        "#!/bin/bash\n"
        '[[ "$1" == check ]] || exit 9\n'
        'echo "agents/requirements.lock: OUTDATED — it IS the exact closure ..."\n'
        'echo "  certifi: locked 1, newest 2"\n'
        f"exit {rc}\n")
    (work / "scripts" / "pydeps.sh").chmod(0o755)
    summary = tmp_path / "summary.md"
    r = subprocess.run(["bash", "-e", "-c", _recheck_script()], cwd=work, capture_output=True, text=True,
                       timeout=60, env={"PATH": "/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path),
                                        "GITHUB_STEP_SUMMARY": str(summary)})
    assert r.returncode == job_rc, r.stdout + r.stderr
    assert (work / "agents" / "requirements.lock").read_text().startswith("certifi==1")
    assert ("::warning::" in r.stdout) == warned
    if warned:
        assert "certifi: locked 1, newest 2" in summary.read_text()
    else:
        assert not summary.exists() or "OUTDATED" not in summary.read_text()


# ---------------------------------------------------------------------------
# F28: ShellCheck sees every shell file
# ---------------------------------------------------------------------------

def test_the_syntax_sweep_reads_every_tracked_shell_script():
    """U002-11 / X12-20: a hand-kept directory list missed scripts/engines/,
    scripts/den/, evals/proxies/ and .github/ci-requirements/. The sweep is
    every tracked *.sh, so it covers at least what ShellCheck lints."""
    (step,) = [s for s in _jobs(CI)["shell"]["steps"] if s.get("name") == "Shell syntax sweep"]
    run = step["run"]
    assert "git ls-files -z '*.sh'" in run and 'bash -n "$f"' in run
    assert "for f in " not in run, "a directory list is back"
    contributing = (REPO / "CONTRIBUTING.md").read_text()
    assert "git ls-files -z '*.sh' | xargs -0 shellcheck -S error" in contributing
    assert "scripts/*.sh scripts/lib/*.sh tests/*.sh extensions/*/*.sh" not in contributing


def test_shellcheck_covers_every_tracked_shell_script():
    run = _jobs(QUALITY)["shellcheck"]["steps"][-1]["run"]
    cmd = re.sub(r"\\\n\s*", " ", run)
    (line,) = [ln for ln in cmd.splitlines() if ln.strip().startswith("shellcheck -S")]
    covered = set()
    for pat in line.split()[3:]:
        covered |= {os.path.relpath(p, REPO) for p in glob.glob(str(REPO / pat))}
    tracked = subprocess.run(["git", "ls-files", "*.sh"], cwd=REPO, capture_output=True, text=True)
    if tracked.returncode != 0 or not tracked.stdout.strip():
        pytest.skip("not a git checkout")
    # scratch/ and research/ hold one-off campaign scripts, never shipped.
    # evals/refs/<task>/ holds eval fixtures (179's solutions and wrong
    # solutions are shell scripts, defective on purpose); ruff.toml skips them too.
    want = {p for p in tracked.stdout.split()
            if not p.startswith(("scratch/", "research/", "docs/", "evals/refs/"))}
    assert sorted(want - covered) == [], "shell scripts ShellCheck never reads"


# ---------------------------------------------------------------------------
# F18 / F19: no green without running
# ---------------------------------------------------------------------------

def _sandbox_tree(tmp_path, *, pytest_installed: bool = True, timeout_installed: bool = True,
                  chrome: bool = True, node: bool = True, suites: dict | None = None) -> tuple[Path, dict]:
    """A scratch tree for tests/run_tests.sh: every shell suite passes (or
    runs `suites[name]`), every real tests/test_*.py exists as an empty stub
    (so the runner's globs expand as in the repo), and python3 is a stub that
    logs each call to py.log and answers the runner's probes as told."""
    tests = tmp_path / "repo" / "tests"
    tests.mkdir(parents=True)
    shutil.copy(RUNNER, tests / "run_tests.sh")
    for name in set(re.findall(r"test_\w+\.sh", RUNNER.read_text())):
        (tests / name).write_text("#!/bin/bash\nexit 0\n")
    for p in (REPO / "tests").glob("test_*.py"):
        (tests / p.name).write_text("")
    for name, body in (suites or {}).items():
        assert (tests / name).exists(), name
        (tests / name).write_text("#!/bin/bash\n" + body)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "python3").write_text(
        "#!/bin/bash\n"
        'if [[ "$1" == "-c" && "$2" == "import pytest" ]]; then exit %d; fi\n'
        'if [[ "$1" == "-c" && "$2" == "import pytest_timeout" ]]; then exit %d; fi\n'
        'if [[ "$1" == "-c" && "$2" == *find_chrome* ]]; then exit %d; fi\n'
        'echo "python3 $*" >> "%s"\nexit 0\n'
        % (0 if pytest_installed else 1, 0 if timeout_installed else 1, 0 if chrome else 1,
           tmp_path / "py.log"))
    (bindir / "python3").chmod(0o755)
    if node:
        (bindir / "node").write_text("#!/bin/sh\nexit 0\n")
        (bindir / "node").chmod(0o755)
    # /usr/bin may hold a real node; a PATH without it keeps "no node" honest.
    sysbin = tmp_path / "sysbin"
    sysbin.mkdir()
    for d in ("/usr/bin", "/bin"):
        for tool in Path(d).iterdir():
            if tool.name != "node" and not (sysbin / tool.name).exists():
                (sysbin / tool.name).symlink_to(tool)
    return tests, {"PATH": f"{bindir}:{sysbin}", "HOME": str(tmp_path), "TMPDIR": str(tmp_path)}


def _sandbox_runner(tmp_path, *args, extra_env: dict | None = None, **kw) -> subprocess.CompletedProcess:
    """tests/run_tests.sh run in _sandbox_tree(tmp_path, **kw)."""
    tests, env = _sandbox_tree(tmp_path, **kw)
    return subprocess.run(["bash", str(tests / "run_tests.sh"), *args], capture_output=True, text=True,
                          timeout=120, env={**env, **(extra_env or {})})


def _pytest_calls(tmp_path) -> list[list[str]]:
    log = tmp_path / "py.log"
    calls = [ln.split()[1:] for ln in log.read_text().splitlines()] if log.exists() else []
    return [c[2:] for c in calls if c[:2] == ["-m", "pytest"]]


def test_run_tests_fails_when_pytest_is_missing(tmp_path):
    r = _sandbox_runner(tmp_path, pytest_installed=False)
    assert r.returncode == 1, r.stdout[-800:]
    assert "ALL TESTS PASSED" not in r.stdout
    assert "pytest is not installed" in r.stdout and "did NOT RUN" in r.stdout
    assert not (tmp_path / "py.log").exists(), "something python ran without pytest (the unittest fallback?)"


def test_run_tests_passes_with_pytest_and_green_suites(tmp_path):
    """Control: the same sandbox with pytest present is ALL TESTS PASSED."""
    r = _sandbox_runner(tmp_path, pytest_installed=True)
    assert r.returncode == 0 and "ALL TESTS PASSED" in r.stdout, r.stdout[-800:]
    assert "-m pytest" in (tmp_path / "py.log").read_text()


def test_run_tests_names_a_suite_that_skipped_without_running(tmp_path):
    """A suite that prints SKIP and exits 0 with no "N passed" line ran no
    check: run_tests.sh used to print "ALL PASSED" for it. One that skips
    some of its checks and passes the rest is PASSED (partial), named again
    before the banner (review U077-6 / X06-4 / U083-1: it used to read ALL
    PASSED, so a Mac without tmux or GNU rsync hid half a suite). That holds
    for the suites that used to have their own block (test_agent_profile_conf.sh)."""
    r = _sandbox_runner(tmp_path, pytest_installed=True, suites={
        "test_hydra_sim.sh": 'echo "SKIP: httpx/uvicorn/starlette not importable"\nexit 0\n',
        "test_client_copy.sh": 'echo "  SKIP: no python >= 3.11 on PATH"\nexit 0\n',
        "test_spark_backup.sh": 'echo "  SKIP: one step"\necho "  SKIP: two"\necho "  3 passed, 0 failed"\nexit 0\n',
        "test_agent_profile_conf.sh": 'echo "  SKIP: no openai"\necho "Results: 9 passed, 0 failed"\nexit 0\n',
        "test_den_conf.sh": 'echo "  SKIP: zero ran"\necho "Results: 0 passed, 0 failed, 1 skipped"\nexit 0\n',
    })
    out = r.stdout
    assert r.returncode == 0, out[-800:]
    assert "tests: NOT RUN (skipped: httpx/uvicorn/starlette not importable)" in out
    assert "tests: NOT RUN (skipped: no python >= 3.11 on PATH)" in out
    assert "tests: NOT RUN (skipped: zero ran)" in out, "0 passed is not a pass count"
    assert "tests: PASSED (partial: one step (+1 more SKIP lines))" in out
    assert "tests: PASSED (partial: no openai)" in out
    assert "ALL TESTS PASSED (3 suites NOT RUN, 2 partial)" in out
    assert "tests/test_hydra_sim.sh (httpx" in out and "tests/test_client_copy.sh (no python" in out
    assert "tests/test_spark_backup.sh (one step" in out and "tests/test_agent_profile_conf.sh (no openai)" in out


def test_run_tests_still_fails_a_red_suite_that_printed_skip(tmp_path):
    r = _sandbox_runner(tmp_path, pytest_installed=True, suites={
        "test_hydra_sim.sh": 'echo "SKIP: x"\necho "FAIL: skipped under CI=true" >&2\nexit 1\n'})
    assert r.returncode == 1 and "tests: SOME FAILED" in r.stdout, r.stdout[-800:]
    assert "ALL TESTS PASSED" not in r.stdout and "NOT RUN" not in r.stdout


@pytest.mark.parametrize("suite", ["test_hydra_sim.sh", "test_hydra_ready_parity.sh"])
def test_a_suite_that_cannot_run_is_a_failure_under_ci(suite, tmp_path):
    """With a python3 that cannot do anything the suite needs, it skips:
    exit 0 for a developer, exit 1 when CI=true."""
    (tmp_path / "python3").write_text("#!/bin/sh\nexit 1\n")
    (tmp_path / "python3").chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "HOME": str(tmp_path), "TMPDIR": str(tmp_path)}

    def run(**extra):
        return subprocess.run(["bash", str(REPO / "tests" / suite)], capture_output=True, text=True,
                              timeout=120, env={**env, **extra})
    local = run()
    assert local.returncode == 0 and "SKIP" in local.stdout, local.stdout + local.stderr
    ci = run(CI="true")
    assert ci.returncode == 1 and "skipped under CI=true" in ci.stderr, ci.stdout + ci.stderr
    strict = run(OB_STRICT_SKIPS="1")
    assert strict.returncode == 1 and "OB_STRICT_SKIPS=1" in strict.stderr, strict.stdout + strict.stderr


# ---------------------------------------------------------------------------
# X06-3: one skip rule, tests/lib/skip.sh, in every shell suite that can skip
# ---------------------------------------------------------------------------

SKIP_HELPER = REPO / "tests" / "lib" / "skip.sh"
# test_smoke.sh needs a live stack and counts per-check skips by design; it
# is not run in CI (NOT_IN_CI). run_tests.sh is the runner, not a suite.
SKIP_RULE_EXEMPT = {"test_smoke.sh", "run_tests.sh"}


def test_every_shell_suite_that_can_skip_uses_the_one_helper():
    """ci.yml said CI=true turns a SKIP into a failure; 6 of ~22 suites did.
    Every suite that prints a skip now sources tests/lib/skip.sh, and none
    echoes a raw "SKIP:" line past it (the den's "SKIPPED LOUDLY" label
    included)."""
    src = 'source "$REPO_DIR/tests/lib/skip.sh"'
    missing, raw = [], []
    for p in sorted((REPO / "tests").glob("*.sh")):
        if p.name in SKIP_RULE_EXEMPT:
            continue
        text = p.read_text()
        if not re.search(r"SKIP(?:PED LOUDLY)?:", text):
            continue
        if src not in text:
            missing.append(p.name)
        for n, ln in enumerate(text.splitlines(), 1):
            if re.search(r"""echo\s+["']\s*SKIP:""", ln):
                raw.append(f"{p.name}:{n}")
    assert not missing, f"suites that skip without tests/lib/skip.sh: {missing}"
    assert not raw, f"raw SKIP echoes (use ob_skip / ob_skip_env / ob_skip_suite): {raw}"
    assert "tests/lib/skip.sh" in CI.read_text(), "ci.yml's CI=true comment names the helper"


def _helper(body: str, **env) -> subprocess.CompletedProcess:
    script = f'set -euo pipefail\nFAIL=0\nsource "{SKIP_HELPER}"\n{body}\necho "FAIL=$FAIL"\n'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30,
                          env={"PATH": "/usr/bin:/bin", **env})


@pytest.mark.parametrize("env, strict", [({}, False), ({"CI": "true"}, True),
                                         ({"OB_STRICT_SKIPS": "1"}, True), ({"CI": "false"}, False)])
def test_the_skip_helper_fails_only_under_strict_mode(env, strict):
    r = _helper('ob_skip "no jq"; ob_skip_env "not Linux"', **env)
    assert r.returncode == 0, r.stderr
    assert "  SKIP: no jq" in r.stdout and "  SKIP: not Linux" in r.stdout
    assert f"FAIL={1 if strict else 0}" in r.stdout, "ob_skip_env must never count as a failure"
    s = _helper('ob_skip_suite "cannot bind"; echo REACHED', **env)
    assert "SKIP: cannot bind" in s.stdout and "REACHED" not in s.stdout
    assert s.returncode == (1 if strict else 0), s.stdout + s.stderr


def test_run_tests_strict_fails_a_suite_that_did_not_run(tmp_path):
    """--strict exports OB_STRICT_SKIPS=1 and turns NOT RUN into a failure;
    without it the same run stays ALL TESTS PASSED (1 suites NOT RUN)."""
    tests, env = _sandbox_tree(tmp_path, suites={
        "test_hydra_sim.sh": 'echo "SKIP: no httpx"\nexit 0\n',
        "test_client_copy.sh": '[[ "${OB_STRICT_SKIPS:-}" == 1 ]] && echo "  1 passed (strict seen)"\nexit 0\n',
    })

    def run(*args):
        return subprocess.run(["bash", str(tests / "run_tests.sh"), *args], capture_output=True,
                              text=True, timeout=120, env=env)
    plain = run()
    assert plain.returncode == 0 and "ALL TESTS PASSED (1 suites NOT RUN)" in plain.stdout, plain.stdout[-800:]
    assert "strict seen" not in plain.stdout
    strict = run("--strict")
    assert strict.returncode == 1 and "SOME TESTS FAILED" in strict.stdout, strict.stdout[-800:]
    assert "a failure under --strict" in strict.stdout and "strict seen" in strict.stdout
    assert run("--bogus").returncode == 2


def test_run_tests_strict_does_not_fail_a_partial_suite(tmp_path):
    """Under --strict, tests/lib/skip.sh has already failed a suite whose
    dependency was missing; a partial suite left green skipped only what the
    host is (ob_skip_env), so it stays a pass."""
    r = _sandbox_runner(tmp_path, "--strict", suites={
        "test_den_sh.sh": 'echo "  SKIP: not Linux"\necho "Results: 4 passed, 0 failed"\nexit 0\n'})
    assert r.returncode == 0 and "ALL TESTS PASSED (1 partial)" in r.stdout, r.stdout[-800:]


def test_run_tests_runs_each_python_file_once(tmp_path):
    """Review U077-2 / X06-1: the named blocks ran ~700 tests and the full
    run ran them again. The full run must --ignore exactly what the named
    blocks ran: nothing twice, and nothing ignored that no block runs."""
    r = _sandbox_runner(tmp_path)
    assert r.returncode == 0, r.stdout[-800:]
    tests = str(tmp_path / "repo" / "tests")
    full = [c for c in _pytest_calls(tmp_path) if tests in c]
    assert len(full) == 1, full
    named = {a for c in _pytest_calls(tmp_path) if tests not in c for a in c if a.startswith(tests + "/")}
    ignored = {a.split("=", 1)[1] for a in full[0] if a.startswith("--ignore=")}
    assert not [a for a in full[0] if a.startswith("--ignore-glob")]
    assert named and named == ignored, (sorted(named - ignored), sorted(ignored - named))
    assert all(Path(p).is_file() for p in named), "a named block runs an unexpanded glob or a gone file"
    for f in ("test_tools.py", "test_apps.py", "test_hydra_core.py", "test_router_instinct.py",
              "test_beast_docs.py", "test_use_model.py"):
        assert f"{tests}/{f}" in named, f
    # CI's named steps run the same files (its list lives in ci.yml).
    ci_named, _, _ = split(CI.read_text())
    assert {f"{tests}/{Path(p).name}" for p in ci_named} == named


@pytest.mark.parametrize("installed", [True, False])
def test_every_run_tests_pytest_call_is_bounded_when_it_can_be(installed, tmp_path):
    """Review U082-2 / X06-2 / U081-8: CI put --timeout=300 and -rs on every
    pytest call, the local runner (the one that runs, with CI off) on none.
    With pytest-timeout every call carries both; without it no call passes a
    bare --timeout (pytest would refuse it) and the run says it is unbounded."""
    r = _sandbox_runner(tmp_path, timeout_installed=installed)
    assert r.returncode == 0, r.stdout[-800:]
    calls = _pytest_calls(tmp_path)
    assert len(calls) == 6, calls
    assert all("-rfEs" in c for c in calls)
    if installed:
        assert all("--timeout=300" in c for c in calls), calls
        assert "NO per-test timeout" not in r.stdout
    else:
        assert not any(a.startswith("--timeout") for c in calls for a in c), calls
        assert "WARN: pytest-timeout is not installed" in r.stdout
    # ...and nothing in the runner calls pytest except through pyt().
    code = [ln for ln in RUNNER.read_text().splitlines() if not ln.lstrip().startswith("#")]
    direct = [ln for ln in code if "-m pytest" in ln]
    assert len(direct) == 1 and '"${PYTEST_OPTS[@]}"' in direct[0], direct


def test_run_tests_names_the_browser_and_node_tests_that_skip(tmp_path):
    """Review U080-4: without Chrome or node whole browser suites skip, and
    nothing said so."""
    r = _sandbox_runner(tmp_path, chrome=False, node=False)
    out = r.stdout
    assert r.returncode == 0, out[-800:]
    assert "browser suites:" in out and "set CHROME_BIN" in out
    assert "node-run tests:" in out and "test_chat_console_static.py" in out
    assert "ALL TESTS PASSED (2 suites NOT RUN)" in out
    assert _sandbox_runner(tmp_path / "s", "--strict", chrome=False).returncode == 1


def _git(cwd, *a):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True,
                   env={"PATH": "/usr/bin:/bin", "HOME": str(cwd), "GIT_AUTHOR_NAME": "t",
                        "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


@pytest.mark.parametrize("tagged", [True, False])
def test_run_tests_hands_the_wiring_suite_its_baseline(tagged, tmp_path):
    """Review U085-8: the off-mode byte-identity proof ran only in CI. The
    runner exports the pinned ref when the clone has it; otherwise it says
    the proof will not run."""
    tests, env = _sandbox_tree(tmp_path, suites={
        "test_hydra_instinct_wiring.sh": 'echo "baseline=[${WIRING_BASELINE_REF:-}]"\necho "1 passed"\n'})
    shutil.copy(WIRING_REF, tests / "wiring-baseline.ref")
    ref = WIRING_REF.read_text().strip()
    repo = tests.parent
    _git(repo, "init", "-q")
    _git(repo, "add", "tests/wiring-baseline.ref")
    _git(repo, "commit", "-q", "-m", "x")
    if tagged:
        _git(repo, "tag", ref)
    r = subprocess.run(["bash", str(tests / "run_tests.sh")], capture_output=True, text=True,
                       timeout=120, env=env)
    assert r.returncode == 0, r.stdout[-800:]
    if tagged:
        assert f"baseline=[{ref}]" in r.stdout and "NOT RUN and the wiring" not in r.stdout
    else:
        assert "baseline=[]" in r.stdout and f"the wiring baseline {ref} is not in this clone" in r.stdout


def test_the_local_gate_dry_runs_the_lock_in_the_linux_image():
    """U002-6, while Actions is off: gate.sh --linux also installs the lock
    (dry run, hashes enforced) in the image, which is aarch64 Linux on an
    Apple Silicon Mac; --offline skips it and says so."""
    gate = (REPO / "scripts" / "gate.sh").read_text()
    (linux,) = re.findall(r"(?ms)^if \(\( LINUX \)\); then\n(.*?)^else$", gate)
    assert "--dry-run --ignore-installed --require-hashes -r /src/agents/requirements.lock" in linux
    # --dry-run alone still hits PEP 668 on a distro python3; with --report it is no install.
    assert "--report /dev/null --dry-run" in linux
    assert "aarch64" in linux and "--network none" in linux
    assert "--offline" in gate and 'RESULTS+=("SKIP  linux: the lock installs here' in linux


def test_the_gate_image_is_defined_here_and_pinned():
    """X12-8: gate.sh --linux ran in `ob-review1116-test`, an image defined
    nowhere in the repo. It is now tests/docker/Dockerfile, built by
    gate.sh --build-image: a digest-pinned base, the locked python closure
    (hashes enforced) and zig 0.16.0 with the same sha256 as
    evals/toolchains.lock and ci.yml."""
    gate = (REPO / "scripts" / "gate.sh").read_text()
    df = (REPO / "tests" / "docker" / "Dockerfile").read_text()
    assert "ob-review1116-test" not in gate.replace("`ob-review1116-test`", "")
    assert "--build-image" in gate and "tests/docker/Dockerfile" in gate
    assert re.search(r"(?m)^ARG BASE=ubuntu:24\.04@sha256:[0-9a-f]{64}$", df), "base not digest-pinned"
    assert "--require-hashes -r /opt/gate-req/requirements.lock" in df
    assert "--require-hashes --no-deps -r /opt/gate-req/test.txt" in df
    lock = (REPO / "evals" / "toolchains.lock").read_text()
    want = dict(re.findall(r"(?m)^zig\s+linux-(x86_64|aarch64)\s+0\.16\.0\s+([0-9a-f]{64})", lock))
    assert set(want) == {"x86_64", "aarch64"}, want
    for arch, sha in want.items():
        assert "ARG ZIG_SHA256_%s=%s" % (arch.upper(), sha) in df, arch
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text()
    assert "ZIG_SHA256: %s" % want["x86_64"] in ci
    assert "sha256sum -c -" in df
    # not root, and its home is a generic name the privacy scan allows
    (user,) = re.findall(r"(?m)^USER (\S+)$", df)
    assert user != "root" and re.search(r"(?m)^RUN useradd -m -s /bin/bash %s$" % user, df)
    assert re.search(r"(?m)^WORKDIR /home/%s$" % user, df)
    sys.path.insert(0, str(REPO / "evals"))
    import privacy_scan
    assert user in privacy_scan.HOME_OK and not privacy_scan.line_hits("WORKDIR /home/%s" % user)


def _gate_repo(tmp_path):
    """A git repo holding scripts/gate.sh, a stub python that passes every
    step (and has no pip_audit), and no shellcheck."""
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy2(REPO / "scripts" / "gate.sh", repo / "scripts" / "gate.sh")
    (repo / "agents").mkdir()
    (repo / "agents" / "requirements.txt").write_text("openai==1.0.0\n")
    stub = tmp_path / "bin"
    stub.mkdir()
    py = stub / "python"
    py.write_text('#!/bin/sh\n[ "$1 $2" = "-m pip_audit" ] && exit 1\nexit 0\n')
    py.chmod(0o755)
    env = {"HOME": str(tmp_path), "PATH": "%s:/usr/bin:/bin" % stub, "PY": str(py),
           "SHELLCHECK": str(tmp_path / "no-shellcheck"), "TMPDIR": str(tmp_path)}

    def git(*a):
        subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                       check=True, capture_output=True, env=env)
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "base")

    def run(*args):
        r = subprocess.run(["bash", str(repo / "scripts" / "gate.sh"), *args],
                           capture_output=True, text=True, env=env, timeout=120)
        return r.returncode, r.stdout + r.stderr
    return repo, git, run


def test_a_skipped_required_step_fails_the_local_gate(tmp_path):
    """X12-7: a SKIP (shellcheck missing) printed "gate: PASSED". It now
    fails unless --allow-skip, and then says "PASSED with skips"."""
    _, _, run = _gate_repo(tmp_path)
    rc, out = run()
    assert rc == 1 and "SKIP  shellcheck -S error (not installed)" in out, out
    assert "a required step was SKIPPED" in out and "gate: PASSED" not in out, out
    assert "PASS  pip-audit of changed requirements files (none changed since" in out, out
    rc, out = run("--allow-skip")
    assert rc == 0 and out.rstrip().endswith("gate: PASSED with skips (name them in the PR)"), out


def test_the_local_gate_audits_a_changed_requirements_file(tmp_path):
    """X12-7: CI's required pip-audit gate ran nowhere while Actions is off.
    A change to a requirements file now needs pip-audit (a required step:
    missing, it is a SKIP that fails); --offline skips it on your say-so."""
    repo, git, run = _gate_repo(tmp_path)
    git("checkout", "-qb", "bump")
    (repo / "agents" / "requirements.txt").write_text("openai==2.0.0\n")
    git("commit", "-qam", "bump")
    rc, out = run("--allow-skip")
    assert "SKIP  pip-audit of changed requirements files (pip-audit not installed" in out, out
    rc, out = run("--base", "main")
    assert rc == 1 and "pip-audit not installed" in out, out
    # with shellcheck present the offline run passes, saying what it skipped
    (tmp_path / "bin" / "shellcheck").write_text("#!/bin/sh\nexit 0\n")
    (tmp_path / "bin" / "shellcheck").chmod(0o755)
    env_sc = str(tmp_path / "bin" / "shellcheck")
    r = subprocess.run(["bash", str(repo / "scripts" / "gate.sh"), "--offline"], capture_output=True, text=True,
                       env={"HOME": str(tmp_path), "PATH": "%s:/usr/bin:/bin" % (tmp_path / "bin"),
                            "PY": str(tmp_path / "bin" / "python"), "SHELLCHECK": env_sc, "TMPDIR": str(tmp_path)},
                       timeout=120)
    out = r.stdout + r.stderr
    assert r.returncode == 0 and "SKIP  pip-audit of 1 changed requirements file(s) (online; --offline)" in out, out
    assert out.rstrip().endswith("gate: PASSED with skips (name them in the PR)"), out


def test_the_gate_docs_name_the_current_eval_prefix_not_the_old_venv():
    """U066-7 / X07-9: the docs pointed the gate at ~/.local/opt/openbeast-eval-venv,
    the old Homebrew-based venv eval-host.sh reports as `outside`."""
    for rel in ("scripts/gate.sh", "CONTRIBUTING.md", "docs/ARCHITECTURE.md", "docs/COMMANDS.md"):
        assert "openbeast-eval-venv" not in (REPO / rel).read_text(), rel


def test_the_variant_audit_reports_failures_to_its_caller(tmp_path, monkeypatch):
    """tests/audit_variants.py printed [FAIL] and exited 0, so its CI step
    could not go red. audit() now returns what failed (and __main__ exits 1
    on it unless --advisory)."""
    import importlib
    import sys
    monkeypatch.syspath_prepend(str(REPO / "tests"))
    av = importlib.import_module("audit_variants")
    monkeypatch.setitem(av.TARGETS, "115_fft", ("fft", str(tmp_path / "work")))

    def one(script):
        monkeypatch.setattr(av, "load_tasks", lambda ids: [
            {"id": "115_fft_x", "language": "python", "setup": "true", "task": "",
             "validation": {"script": script}, "cleanup": "true"}])
        return av.audit(["115_fft"])

    assert one("true") == []
    (bad,) = one("false")
    assert bad.startswith("[FAIL] 115_fft_x")
    src = (REPO / "tests" / "audit_variants.py").read_text()
    assert "sys.exit(0 if advisory else 1)" in src
    sys.modules.pop("audit_variants", None)
