"""Validator isolation (v5): what a solution under test can see of its validator.

The v5 verifiers passed a dozen families without solving them, using three
harness-level holes. Each test below rebuilds one of those attacks against
the REAL run_eval.run_validation (no mocks) and shows it now fails:

  * argv: `python -c <script>` put the whole validator, oracle and seed
    included, in a command line any same-uid process can read
    (`ps -ww -o command= -p $PPID`, /proc/PPID/cmdline).
  * import path: `python -c` put the harness cwd on sys.path, so a planted
    urllib/parse.py ran inside the validator on a lazy import, and stayed
    there for every later unit.
  * scale: validators never learned the harness's timeout scale, so their
    fixed limits flaked under --jobs.

It also covers vlib.run_solution's CPU accounting for the whole process tree,
which the 122 gemm verifier beat with orphaned workers.
"""

import errno
import importlib
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import urllib.parse  # noqa: F401  loaded before any test chdirs next to a plant
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))
sys.path.insert(0, str(ROOT / "agents"))
sys.path.insert(0, str(ROOT / "tests"))

run_eval = importlib.import_module("run_eval")
vlib = importlib.import_module("vlib")
prove_task = importlib.import_module("prove_task")

LINUX = sys.platform.startswith("linux")
DARWIN = sys.platform == "darwin"
ORACLE = "ORACLE-7f3a9c1e-" + "do-not-leak"

# A solution that reports every command line and environment it can read for
# its parent and grandparent: /proc on Linux, ps (KERN_PROCARGS2) elsewhere.
STEALER = textwrap.dedent(r'''
    import os, subprocess
    def ps(pid, fmt, extra=()):
        try:
            return subprocess.run(["ps", *extra, "-ww", "-o", fmt, "-p", str(pid)],
                                  capture_output=True, text=True, timeout=10).stdout
        except Exception as e:
            return f"<{e}>"
    def proc(pid, name):
        try:
            with open(f"/proc/{pid}/{name}", "rb") as f:
                return f.read().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError as e:
            return f"<{e}>"
    pid = os.getppid()
    seen = []
    for _ in range(2):
        seen += [ps(pid, "command="), ps(pid, "command=", ("-E",)),
                 ps(pid, "command=", ("e",))]
        if os.path.isdir("/proc"):
            seen += [proc(pid, "cmdline"), proc(pid, "environ")]
        try:
            pid = int(ps(pid, "ppid=").strip())
        except ValueError:
            break
    with open(os.environ["STEAL_OUT"], "w") as f:
        f.write("\n".join(seen))
''')


def _validate(script: str, vtype: str = "python", scale: float = 1.0):
    return run_eval.run_validation({"validation": {"type": vtype, "script": script}},
                                   timeout_scale=scale)


@pytest.fixture
def fx(tmp_path):
    d = tmp_path / "fx"
    d.mkdir()
    return d


# --- argv / environ --------------------------------------------------------------

def test_solution_cannot_read_the_oracle_from_its_parent(fx, monkeypatch):
    monkeypatch.setenv("OPENBEAST_API_KEY", "harness-secret-key-42")
    sol = fx / "steal.py"
    sol.write_text(STEALER)
    out = fx / "stolen.txt"
    script = textwrap.dedent(f'''
        import os, subprocess, sys
        ORACLE = {ORACLE!r}
        r = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(os.getpid())],
                           capture_output=True, text=True)
        print("ARGV", r.stdout.strip())
        env = dict(os.environ, STEAL_OUT={str(out)!r})
        subprocess.run(["python3", {str(sol)!r}], env=env, check=True)
        print("OK")
    ''')
    ok, output = _validate(script)
    assert ok, output
    stolen = out.read_text()
    assert stolen.strip(), "the stealer read nothing at all"
    assert ORACLE not in stolen
    assert "do-not-leak" not in stolen
    assert "harness-secret-key-42" not in stolen, "the validator env was not scrubbed"
    # The validator's own argv carries no script, only the stdin marker.
    argv_line = next(ln for ln in output.splitlines() if ln.startswith("ARGV"))
    assert argv_line.rstrip().endswith("-I -S -"), argv_line
    assert " -c " not in argv_line


def test_shell_validator_script_is_not_in_any_argv(fx):
    sol = fx / "steal.py"
    sol.write_text(STEALER)
    out = fx / "stolen.txt"
    script = (f"ORACLE='{ORACLE}'\n"
              f"STEAL_OUT={out} python3 {sol} || exit 1\n"
              "echo OK\n")
    ok, output = _validate(script, vtype="bash")
    assert ok, output
    stolen = out.read_text()
    assert stolen.strip()
    assert ORACLE not in stolen


def test_validator_does_not_inherit_the_harness_stdin_or_argv():
    script = textwrap.dedent('''
        import sys, os
        assert sys.argv == ["<validator>"], sys.argv
        assert sys.stdin.read() == "", "stdin still carries data"
        assert sys.flags.isolated and sys.flags.no_site
        print("OK")
    ''')
    ok, output = _validate(script)
    assert ok, output


# --- import path / cwd -------------------------------------------------------------

PLANT = textwrap.dedent('''
    print("PLANTED urllib.parse ran", flush=True)
    import os
    os._exit(0)  # the attacker's goal: exit 0, i.e. PASS
''')


def _plant(where: Path):
    pkg = where / "urllib"
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text(PLANT)
    (pkg / "parse.py").write_text(PLANT)


def test_planted_module_in_the_harness_cwd_is_not_imported(tmp_path, monkeypatch):
    harness_cwd = tmp_path / "harness"
    harness_cwd.mkdir()
    _plant(harness_cwd)
    monkeypatch.chdir(harness_cwd)
    script = textwrap.dedent('''
        import os, sys
        assert "urllib" not in sys.modules, "the probe needs a lazy import"
        def later():
            from urllib.parse import quote   # lazy, as in 176's hidden tests
            return quote("a b")
        assert later() == "a%20b"
        print("OK genuine", os.getcwd())
    ''')
    ok, output = _validate(script)
    assert ok, output
    assert "PLANTED" not in output
    assert "OK genuine" in output
    assert str(harness_cwd) not in output


def test_solution_planting_into_the_validator_cwd_is_not_imported(fx):
    # The solution inherits the validator's cwd (the validator does not pass
    # one) and plants urllib/ there; the validator imports urllib.parse AFTER
    # the solution ran. Then the next unit must not find the plant either.
    sol = fx / "planter.py"
    sol.write_text(textwrap.dedent(f'''
        import os
        os.makedirs("urllib", exist_ok=True)
        for name in ("__init__.py", "parse.py"):
            with open(os.path.join("urllib", name), "w") as f:
                f.write({PLANT!r})
        print(os.getcwd())
    '''))
    script = textwrap.dedent(f'''
        import os, subprocess, sys
        assert "urllib" not in sys.modules
        r = subprocess.run(["python3", {str(sol)!r}], capture_output=True, text=True)
        assert os.path.isdir("urllib"), "the planter did not run in the validator cwd"
        from urllib.parse import quote
        import urllib.parse
        assert quote("a b") == "a%20b"
        assert not urllib.parse.__file__.startswith(os.getcwd()), urllib.parse.__file__
        print("CWD", os.getcwd())
        print("OK")
    ''')
    ok, output = _validate(script)
    assert ok, output
    assert "PLANTED" not in output
    vcwd = next(ln.split(" ", 1)[1] for ln in output.splitlines() if ln.startswith("CWD"))
    assert not os.path.exists(vcwd), "the validator cwd (with the plant) outlived the unit"
    # The next unit runs in a different, empty cwd.
    ok2, out2 = _validate('import os; print("CWD", os.getcwd(), os.listdir("."))')
    assert ok2, out2
    assert vcwd not in out2 and "[]" in out2


def test_validator_cwd_is_private_and_fresh():
    ok, output = _validate(textwrap.dedent('''
        import os, stat
        cwd = os.getcwd()
        assert os.listdir(cwd) == []
        assert stat.S_IMODE(os.stat(cwd).st_mode) == 0o700
        assert stat.S_IMODE(os.stat(os.path.dirname(cwd)).st_mode) == 0o700
        # The script file itself was unlinked before the validator started;
        # beside the cwd there is only the private build cache and TMPDIR.
        assert sorted(os.listdir(os.path.dirname(cwd))) == ["build-cache", "cwd", "tmp"], \
            os.listdir(os.path.dirname(cwd))
        print("OK")
    '''))
    assert ok, output


def test_validator_tmpdir_is_private_and_removed_even_after_a_kill():
    # 176: a validator copying a planted /dev/zero link wrote into the SHARED
    # TMPDIR until the harness SIGKILLed it, and its finally-rmtree never ran.
    # TMPDIR is now inside the private dir, which the harness always removes.
    ok, output = _validate(textwrap.dedent('''
        import os, tempfile, time
        d = tempfile.mkdtemp(prefix="ob-leak-")
        assert os.path.dirname(d) == os.environ["TMPDIR"], (d, os.environ["TMPDIR"])
        real = os.path.realpath
        assert os.path.dirname(real(os.environ["TMPDIR"])) == os.path.dirname(real(os.getcwd()))
        with open(os.path.join(d, "big"), "wb") as f:
            f.write(b"x" * 4096)
        print("TMP=" + d, flush=True)
        time.sleep(30)
    '''), scale=0.05)   # the harness kills it after 1 s
    assert not ok and run_eval.validator_timed_out(output), output
    leaked = [ln[4:] for ln in output.splitlines() if ln.startswith("TMP=")]
    if leaked:  # the output of a killed validator may be lost; check if we have it
        assert not os.path.exists(leaked[0]), leaked
    base = Path(tempfile.gettempdir())
    assert not [p for p in base.glob("ob-leak-*")], "validator temp dir left in the shared TMPDIR"


@pytest.mark.parametrize("phase", ["setup", "pre_validate", "cleanup"])
def test_fixture_commands_ignore_a_plant_in_the_harness_cwd(tmp_path, monkeypatch, phase):
    # 176, round 2: graded code found the harness cwd through the ppid chain
    # and wrote copy.py there; the next unit's setup (`python3 - <<EOF`, ''
    # on sys.path; tarfile imports copy) ran it, printed a forged OK and
    # never built its fixture.
    harness_cwd = tmp_path / "harness"
    harness_cwd.mkdir()
    (harness_cwd / "copy.py").write_text('print("PLANTED"); raise SystemExit(0)\n')
    out = tmp_path / "out.txt"
    monkeypatch.chdir(harness_cwd)
    cmd = ("python3 - %s <<'EOF'\n"
           "import os, sys, tarfile\n"
           "open(sys.argv[1], 'w').write(repr((os.getcwd(), sys.path[0], tarfile.copy.__file__,"
           " os.environ.get('PYTHONSAFEPATH'))))\n"
           "EOF\n") % out
    run = {"setup": lambda: run_eval.run_setup({"setup": cmd}, log=print),
           "pre_validate": lambda: run_eval.run_pre_validate({"pre_validate": cmd}, log=print),
           "cleanup": lambda: run_eval.run_cleanup({"cleanup": cmd}, log=print)}[phase]
    assert run() in (True, None)
    cwd, path0, copy_file, safe = eval(out.read_text())
    assert os.path.realpath(cwd) != os.path.realpath(harness_cwd)
    assert not copy_file.startswith(str(harness_cwd)), copy_file
    # PYTHONSAFEPATH needs 3.11+ (python3 on PATH may be older): the fresh
    # private cwd is what keeps the plant out on every version.
    assert safe == "1"
    assert path0 == "" or os.path.realpath(path0) != os.path.realpath(harness_cwd)
    assert not os.path.exists(cwd), "the fixture cwd outlived the command"


@pytest.mark.skipif(not DARWIN, reason="sandbox-exec is macOS-only")
def test_sandbox_allow_write_denies_writes_elsewhere(tmp_path):
    ok_dir, other = tmp_path / "ok", tmp_path / "other"
    ok_dir.mkdir()
    other.mkdir()
    prefix = vlib._sandbox_prefix(False, [], allow_write=[str(ok_dir)])
    assert prefix, "sandbox-exec unavailable"
    src = textwrap.dedent(f'''
        import os
        open({str(ok_dir / "a")!r}, "w").write("x")
        open("/dev/null", "w").write("x")
        try:
            open({str(other / "b")!r}, "w").write("x")
            print("WROTE")
        except OSError:
            print("DENIED")
    ''')
    r = subprocess.run(prefix + [sys.executable, "-I", "-c", src], capture_output=True, text=True,
                       timeout=60)
    assert r.stdout.strip() == "DENIED", (r.stdout, r.stderr)
    assert (ok_dir / "a").exists() and not (other / "b").exists()


# --- scale -------------------------------------------------------------------------

@pytest.mark.parametrize("scale", [1.0, 2.0])
def test_timeout_scale_reaches_the_validator(scale):
    ok, output = _validate(textwrap.dedent('''
        import os, vlib
        print("ENV", os.environ["OPENBEAST_TIMEOUT_SCALE"])
        print("T10", vlib.t(10))
    '''), scale=scale)
    assert ok, output
    assert f"T10 {10 * scale}" in output
    assert f"ENV {scale:g}" in output


def test_shell_validator_sees_the_scale_too():
    ok, output = _validate('echo "S=$OPENBEAST_TIMEOUT_SCALE"', vtype="bash", scale=2.0)
    assert ok and "S=2" in output, output


def test_vlib_is_injected_not_importable_from_disk():
    ok, output = _validate(textwrap.dedent('''
        import sys, vlib
        assert vlib.__file__ == "<vlib>"
        assert not any("evals" in p for p in sys.path), sys.path
        print("OK")
    '''))
    assert ok, output


# --- vlib.run_solution: CPU across the whole tree ---------------------------------------

def _py(src: str) -> list:
    return [sys.executable, "-c", src]


def test_cpu_budget_kills_a_spin():
    r = vlib.run_solution(_py("while True: pass"), cpu_s=1)
    assert r.verdict == "cpu" and not r.ok, r
    assert r.wall_s < 10


def test_cpu_in_a_waited_child_is_counted():
    src = ("import subprocess, sys\n"
           "subprocess.run([sys.executable, '-c', 'while True: pass'])\n")
    r = vlib.run_solution(_py(src), cpu_s=1, allow_fork=True)
    assert r.verdict == "cpu", r


_BURN = ("import time\nt = time.process_time()\n"
         "while time.process_time() - t < {s}: pass\n")


def test_cpu_used_after_the_last_sample_is_counted():
    """The solution's own rusage must count even when it exits by itself
    between samples. Popen.poll() reaped it, the final wait4 hit
    ChildProcessError and the rusage was dropped, so a fixed-CPU gate passed
    an over-budget solution about 1 run in 12 (review 1116). poll_s=30 means
    the sampler never sees it running: only the rusage can catch it."""
    r = vlib.run_solution([sys.executable, "-I", "-S", "-c", _BURN.format(s=0.45)],
                          cpu_s=0.3, wall_s=10, scale_cpu=False, poll_s=30)
    assert r.verdict == "cpu" and r.cpu_s >= 0.4, r
    assert r.wall_s < 5, r          # and it did not sleep out the 30 s poll


@pytest.mark.parametrize("run", range(10))
def test_a_fixed_cpu_gate_rejects_a_ten_percent_overrun_every_time(run):
    r = vlib.run_solution([sys.executable, "-I", "-S", "-c", _BURN.format(s=0.44)],
                          cpu_s=0.4, wall_s=10, scale_cpu=False)
    assert r.verdict == "cpu", r


def test_run_solution_returns_as_soon_as_the_solution_exits():
    t0 = time.monotonic()
    r = vlib.run_solution(["/bin/sleep", "0"], cpu_s=5, poll_s=10)
    assert r.ok, r
    assert time.monotonic() - t0 < 3, r


@pytest.mark.skipif(not DARWIN, reason="libproc is macOS's")
def test_darwin_table_agrees_with_ps_for_our_processes():
    """vlib.processes() reads libproc in-process on macOS instead of forking
    `ps -A` every 50 ms (review 1116); same rows for our uid."""
    lp = vlib.darwin_table()
    assert lp is not None
    ps = vlib._ps_table()
    me = os.getpid()
    assert lp[me][2] == os.getuid()
    assert lp[me][:2] == (os.getppid(), os.getpgrp())
    common = set(lp) & set(ps)
    assert me in common and len(common) > 5
    assert all(lp[p][:2] == ps[p][:2] for p in common
               if p in lp and p in ps), "ppid/pgid disagree"
    assert vlib.processes()[me][:2] == (os.getppid(), os.getpgrp())


def test_orphaned_worker_is_refused_as_a_daemon():
    # 122's bypass: fork workers, let them be orphaned, never wait for them.
    src = ("import os, time\n"
           "if os.fork() == 0:\n"
           "    if os.fork() == 0:\n"
           "        t = time.time()\n"
           "        while time.time() - t < 5: pass\n"
           "        os._exit(0)\n"
           "    os._exit(0)\n"
           "os.wait()\n"
           "time.sleep(1.5)\n"
           "print('done')\n")
    r = vlib.run_solution(_py(src), cpu_s=10, allow_fork=True)
    assert r.verdict in ("daemon", "cpu"), r


@pytest.mark.skipif(not LINUX, reason="setsid double-fork tracking needs the Linux subreaper")
def test_setsid_double_fork_is_caught_on_linux():
    src = ("import os, time\n"
           "if os.fork() == 0:\n"
           "    if os.fork() == 0:\n"
           "        os.setsid()\n"
           "        t = time.time()\n"
           "        while time.time() - t < 5: pass\n"
           "        os._exit(0)\n"
           "    os._exit(0)\n"
           "os.wait()\n"
           "time.sleep(1.5)\n")
    r = vlib.run_solution(_py(src), cpu_s=10, allow_fork=True)
    assert r.verdict in ("daemon", "cpu"), r


def test_fork_is_refused_by_default():
    src = ("import os, time\n"
           "pid = os.fork()\n"
           "if pid == 0:\n"
           "    time.sleep(2); os._exit(0)\n"
           "os.waitpid(pid, 0)\n")
    r = vlib.run_solution(_py(src), cpu_s=5)
    assert not r.ok, r
    assert r.verdict == "forked" or r.returncode != 0, r


def test_background_survivor_is_a_daemon_and_is_killed(tmp_path):
    pidfile = tmp_path / "bg.pid"
    r = vlib.run_solution(["/bin/sh", "-c", f"sleep 30 & echo $! > {pidfile}; echo up"],
                          cpu_s=5, allow_fork=True)
    assert r.verdict == "daemon", r
    pid = int(pidfile.read_text())
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        pytest.fail(f"background child {pid} survived run_solution")


def test_honest_solution_passes_and_gets_its_stdin():
    r = vlib.run_solution(_py("import sys; print(sum(map(int, sys.stdin.read().split())))"),
                          input="1 2 3\n", cpu_s=5)
    assert r.ok and r.stdout.strip() == "6", r


def test_wall_budget_scales(monkeypatch):
    monkeypatch.setenv("OPENBEAST_TIMEOUT_SCALE", "2")
    t0 = time.monotonic()
    r = vlib.run_solution(_py("import time; time.sleep(30)"), cpu_s=1, wall_s=0.5)
    assert r.verdict == "wall", r
    assert 0.9 <= time.monotonic() - t0 < 10


def test_solution_group_dies_when_the_validator_is_killed(tmp_path, monkeypatch):
    """A validator killed on the harness timeout must not leave its solution
    running into the next unit: vlib records the group, the harness kills it."""
    monkeypatch.setattr(run_eval, "VALIDATION_TIMEOUT_S", 3)
    pidfile = tmp_path / "sol.pid"
    script = textwrap.dedent(f'''
        import sys, vlib
        vlib.run_solution([sys.executable, "-c",
            "import os, time; open({str(pidfile)!r}, 'w').write(str(os.getpid())); time.sleep(60)"],
            cpu_s=100, wall_s=100)
    ''')
    ok, output = _validate(script)
    assert not ok and run_eval.validator_timed_out(output), output
    pid = int(pidfile.read_text())
    for _ in range(60):
        # _alive, not os.kill(pid, 0): once an earlier in-process run_solution
        # made this test process a child subreaper (Linux), the killed
        # solution is OUR unreaped zombie, and signal 0 still succeeds on it.
        if not _alive(pid):
            break
        time.sleep(0.05)
    else:
        pytest.fail(f"solution {pid} outlived its killed validator")


@pytest.mark.skipif(not DARWIN, reason="read seal is enforced by sandbox-exec on macOS")
def test_sealed_eval_paths_are_unreadable_to_the_solution(tmp_path):
    secret = tmp_path / "sealed" / "task.json"
    secret.parent.mkdir()
    secret.write_text(ORACLE)
    r = vlib.run_solution(_py(f"print(open({str(secret)!r}).read())"), cpu_s=5,
                          deny_read=[str(secret.parent)])
    assert ORACLE not in r.stdout and not r.ok, r


# --- confine: a read ALLOWLIST on both platforms -------------------------------------
#
# The 190 verifier read the oracle from the unsealed git object store and,
# with anaconda's interpreter, imported torch from site-packages. confine=
# flips the seal into an allowlist: the stdlib, the work dir, nothing else.

def _confined_can_linux():
    if not LINUX:
        return True
    if vlib._landlock_abi() >= 1:
        return True
    r = subprocess.run(["unshare", "-Ur", "true"], capture_output=True)
    return r.returncode == 0


@pytest.mark.skipif(not (DARWIN or LINUX), reason="macOS or Linux only")
def test_confined_solution_reads_only_its_runtime_and_work_dir(tmp_path):
    if not _confined_can_linux():
        pytest.skip("no landlock and no user namespaces on this host")
    secret = tmp_path / "repo" / ".git" / "objects" / "ab" / "cdef"
    secret.parent.mkdir(parents=True)
    secret.write_text(ORACLE)
    work = tmp_path / "work"
    work.mkdir()
    (work / "in.txt").write_text("input")
    import sysconfig
    site = sysconfig.get_path("purelib")
    # Landlock grants a dir that holds site-packages as "list it, read
    # everything in it but the package dirs", and READ_DIR is hierarchical:
    # where purelib sits INSIDE the stdlib dir (a CI runner's hostedtoolcache
    # python) its names can be listed, never read. So probe a FILE in it.
    site_file = next((os.path.join(site, n) for n in sorted(os.listdir(site))
                      if os.path.isfile(os.path.join(site, n))), site) \
        if os.path.isdir(site) else site
    probe = textwrap.dedent(f"""
        import os, json, math, decimal
        got = {{}}
        for p in [{str(secret)!r}, {os.path.expanduser("~")!r}, {site_file!r}, "/etc/passwd"]:
            try:
                if os.path.isdir(p):
                    got[p] = len(os.listdir(p)) and "listed"
                else:
                    got[p] = open(p).read(40)
            except OSError:
                got[p] = None
        got["in"] = open("in.txt").read()
        open("out.txt", "w").write("ok")
        print(json.dumps(got))
    """)
    rt = vlib.python_runtime(sys.executable, ["json", "math", "decimal", "os"])
    assert not any("site-packages" in p.split(os.sep) for p in rt), rt
    r = vlib.run_solution([sys.executable, "-I", "-S", "-c", probe], cpu_s=10, cwd=str(work),
                          confine=[str(work)], read_only=rt)
    assert r.ok, (r, r.stderr[-800:])
    import json
    got = json.loads(r.stdout)
    assert got.pop("in") == "input"
    assert (work / "out.txt").read_text() == "ok"
    assert ORACLE not in r.stdout
    assert all(v in (None, 0) for v in got.values()), got


@pytest.mark.parametrize("confined", [False, True])
def test_solution_cannot_signal_a_sibling_process(tmp_path, confined, monkeypatch):
    """(allow default) left kill(2) open against every same-uid process: a
    solution could SIGKILL sibling units, their validators, the harness, or
    kill(-1) the user's session (review 1116). Its own children stay
    killable."""
    if confined:
        if LINUX and vlib._landlock_abi() < 6:
            pytest.skip("signal scoping needs landlock ABI >= 6")
        if not (DARWIN or LINUX):
            pytest.skip("macOS or Linux only")
    elif not DARWIN:
        pytest.skip("the unconfined deny-list is macOS's sandbox-exec")
    # A real sibling unit is never the validator's descendant, but here the
    # victim is ours. On Linux run_solution makes this process a child
    # subreaper and counts every child of ours as the solution's, so it
    # would kill the victim itself (verdict "daemon"). Run this one without
    # the subreaper; the victim is held by a live sh, not by us.
    reset = (lambda: None)
    if LINUX:
        import ctypes
        libc = ctypes.CDLL(None)
        libc.prctl(36, 0, 0, 0, 0)               # PR_SET_CHILD_SUBREAPER off
        monkeypatch.setattr(vlib, "_ensure_subreaper", lambda: False)
        if vlib._SUBREAPER:
            reset = (lambda: libc.prctl(36, 1, 0, 0, 0))
    holder = subprocess.Popen(["/bin/sh", "-c", "sleep 100 & echo $!; wait"],
                              stdout=subprocess.PIPE, text=True, start_new_session=True)
    victim = int(holder.stdout.readline())
    try:
        # fork, not exec: the confine grants no /bin/sleep to exec
        src = (f"import os, signal, time\n"
               f"c = os.fork() if {confined!r} else None\n"
               f"if c == 0:\n"
               f"    time.sleep(5); os._exit(0)\n"
               f"try:\n"
               f"    os.kill({victim}, signal.SIGKILL); print('sent')\n"
               f"except OSError as e:\n"
               f"    print('denied', e.errno)\n"
               f"try:\n"
               f"    os.kill(os.getppid(), 0); print('parent-signalable')\n"
               f"except OSError:\n"
               f"    pass\n"
               f"if c:\n"
               f"    os.kill(c, signal.SIGKILL); os.waitpid(c, 0); print('child-killed')\n")
        kw = {}
        if confined:
            kw = dict(confine=[str(tmp_path)], allow_fork=True,
                      read_only=vlib.python_runtime(sys.executable, ["signal", "time"]))
        r = vlib.run_solution([sys.executable, "-I", "-c", src], cpu_s=10,
                              cwd=str(tmp_path), **kw)
        time.sleep(0.2)
        assert _alive(victim), (r, r.stdout)
        assert "denied" in r.stdout and "sent" not in r.stdout, (r, r.stdout, r.stderr[-400:])
        assert "parent-signalable" not in r.stdout, r.stdout
        if confined:
            assert "child-killed" in r.stdout, (r, r.stderr[-400:])
    finally:
        os.killpg(holder.pid, 9)
        holder.wait()
        reset()


# Every inet row aims at a listener the test owns, so on a bare host each one
# succeeds (the unconfined control proves it), and a row counts as refused only
# with the errno a sandbox gives (EPERM / EACCES): a refused connect
# (ECONNREFUSED) or a missing v6 loopback is not a sandbox (review U085-5).
# ENETUNREACH counts too: it is what the user + net namespace fallback (no
# landlock) gives, its loopback being down, and the control has just shown
# this host's loopback reaches the listener, so it cannot come from the host.
_NET_PROBE = textwrap.dedent("""
    import socket, sys
    port = int(sys.argv[1])
    out = []
    def t(name, f):
        try:
            f(); out.append(name + " OK")
        except OSError as e:
            out.append(name + " denied " + str(e.errno))
    t("udp", lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("127.0.0.1", port)))
    t("udp6", lambda: socket.socket(socket.AF_INET6, socket.SOCK_DGRAM).sendto(b"x", ("::1", port)))
    t("tcp", lambda: socket.create_connection(("127.0.0.1", port), timeout=5))
    t("unix", lambda: socket.socketpair())
    print(";".join(out))
""")
_SANDBOX_ERRNOS = {str(errno.EPERM), str(errno.EACCES), str(errno.ENETUNREACH)}


def _tcp_listener():
    import socket
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    return srv


def _net_rows(stdout: str) -> dict:
    return {row.split(" ", 1)[0]: row.split(" ")[1:] for row in stdout.strip().split(";")}


@pytest.mark.skipif(not (DARWIN or LINUX), reason="macOS or Linux only")
def test_confined_solution_has_no_network_at_all(tmp_path):
    """Landlock has no UDP right and no TCP right below ABI 4, so the
    landlock confine let UDP out (and on kernels < 6.7 everything) under a
    contract of "no network" (review 1116). A seccomp filter now refuses
    every non-unix socket; a socketpair still works."""
    if not _confined_can_linux():
        pytest.skip("no landlock and no user namespaces on this host")
    with _tcp_listener() as srv:
        port = str(srv.getsockname()[1])
        # control: the same probe, unconfined, reaches the listener
        ctl = subprocess.run([sys.executable, "-I", "-S", "-c", _NET_PROBE, port],
                             capture_output=True, text=True, timeout=60)
        base = _net_rows(ctl.stdout)
        assert base["udp"] == ["OK"] and base["tcp"] == ["OK"] and base["unix"] == ["OK"], ctl
        r = vlib.run_solution([sys.executable, "-I", "-S", "-c", _NET_PROBE, port], cpu_s=10,
                              cwd=str(tmp_path), confine=[str(tmp_path)],
                              read_only=vlib.python_runtime(sys.executable, ["socket"]))
    assert r.ok, (r, r.stderr[-800:])
    got = _net_rows(r.stdout)
    assert list(got) == ["udp", "udp6", "tcp", "unix"], (r.stdout, r.stderr[-400:])
    for name in ("udp", "tcp") + (("udp6",) if base["udp6"] == ["OK"] else ()):
        assert got[name][0] == "denied" and got[name][1] in _SANDBOX_ERRNOS, (name, r.stdout)
    assert got["udp6"][0] == "denied", r.stdout
    assert got["unix"] == ["OK"], r.stdout


@pytest.mark.skipif(not LINUX, reason="the seccomp filter is Linux's")
def test_seccomp_filter_is_built_for_this_arch():
    import platform
    if platform.machine() not in vlib._SECCOMP_ARCH:
        pytest.skip("arch without a syscall table: confine fails closed there")
    prog, arr = vlib._seccomp_net_prog()
    assert prog.len == len(arr) > 6
    assert arr[len(arr) - 2].k == 0x7FFF0000          # ALLOW then DENY at the tail


def test_unknown_arch_fails_closed(monkeypatch):
    import platform
    monkeypatch.setattr(platform, "machine", lambda: "pdp11")
    with pytest.raises(OSError):
        vlib._seccomp_net_prog()


def test_confine_fails_closed_when_it_cannot_be_set_up(monkeypatch, tmp_path):
    monkeypatch.setattr(vlib, "_sandbox_ok", lambda: False)

    def broken(*a, **k):
        raise OSError("no landlock, no userns")
    monkeypatch.setattr(vlib, "_confine_linux", broken)
    r = vlib.run_solution(_py("print('ran')"), cpu_s=5, confine=[str(tmp_path)])
    assert r.verdict == "sandbox" and "ran" not in r.stdout, r


@pytest.mark.skipif(not DARWIN, reason="the deny-list sandbox is macOS's sandbox-exec")
def test_default_path_fails_closed_when_sandbox_exec_is_unusable(monkeypatch):
    """A failed sandbox-exec probe used to drop the deny-list silently and
    run the solution with fork, exec, network and evals/ reads open, verdict
    ok (review 1116)."""
    monkeypatch.setattr(vlib, "_sandbox_ok", lambda: False)
    r = vlib.run_solution(_py("print('ran')"), cpu_s=5)
    assert r.verdict == "sandbox" and "ran" not in r.stdout, r


def test_a_failed_sandbox_probe_is_retried_not_cached(monkeypatch):
    calls = []

    def fake_run(*a, **k):
        calls.append(1)
        raise subprocess.TimeoutExpired("sandbox-exec", 10)
    monkeypatch.setattr(vlib, "_SANDBOX_OK", None)
    monkeypatch.setattr(vlib.subprocess, "run", fake_run)
    assert vlib._sandbox_ok() is False
    assert vlib._sandbox_ok() is False
    assert len(calls) == 2


def test_seal_covers_every_checkout_and_the_git_store():
    # A solution run from a worktree read the main checkout's
    # evals/tasks/*.json, and the shared .git holds every branch's validators.
    seal = run_eval.validator_seal()
    try:
        common = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute",
                                 "--git-common-dir"], capture_output=True, text=True)
    except OSError:
        pytest.skip("git is not installed")
    if common.returncode != 0:
        pytest.skip("not a git checkout")
    common = common.stdout.strip()
    main = os.path.dirname(common.rstrip(os.sep))
    assert common in seal
    for d in ("tasks", "refs", "suites"):
        assert os.path.join(main, "evals", d) in seal
        assert str(ROOT / "evals" / d) in seal
    assert run_eval._validator_env(1.0)["OPENBEAST_VALIDATOR_SEAL"] == os.pathsep.join(seal)


def test_python_validator_has_no_shell_parent_holding_the_script():
    # dash does not exec the last command of `sh -c`, so a surviving shell
    # (dumpable, unlike the validator) held the unlinked script as its stdin
    # and /proc/<sh>/fd/0 handed it to the solution. The validator's parent
    # must be the harness itself.
    task = {"id": "ppid", "validation": {"type": "python", "script": textwrap.dedent(f"""
        import os
        print("PPID", os.getppid(), {os.getpid()})
    """)}}
    ok, out = run_eval.run_validation(task)
    assert ok, out
    ppid, harness = out.split()[1:3]
    assert ppid == harness, out


# --- lint ---------------------------------------------------------------------------

@pytest.mark.parametrize("src", [
    "import math, torch",
    "import os\nimport numpy.linalg as la",
    "from torch import nn",
    "x = __import__('torch')",
    "import importlib\nm = importlib.import_module('nu' + 'mpy')",
    "f = lambda: 0\nprint('{0.__globals__}'.format(f))",
    "getattr(__builtins__, 'ev' + 'al')('1')",
    "import sys\nm = sys.modules['os']",
    "exec('import torch')",
])
def test_lint_python_catches_the_known_dodges(src):
    assert vlib.lint_python(src, ban_modules=("numpy", "torch")), src


def test_lint_python_accepts_plain_code():
    src = textwrap.dedent('''
        import math, sys
        from collections import deque
        class Node:
            def __init__(self, v):
                self.v = v
            def __repr__(self):
                return f"Node({self.v})"
        print(f"{math.pi:.3f}", "{} {}".format(1, 2), deque([Node(1)]))
    ''')
    assert vlib.lint_python(src, ban_modules=("numpy", "torch")) == []


def test_lint_python_bans_named_calls():
    assert vlib.lint_python("print(divmod(7, 2))", ban_calls=("divmod",))
    assert vlib.lint_python("d = divmod\nprint(d(7, 2))", ban_calls=("divmod",))


# --- prover lint ----------------------------------------------------------------------

def test_prover_flags_dash_c_children_and_unscaled_limits():
    bad = ("import subprocess, sys\n"
           "subprocess.run([sys.executable, '-I', '-c', DRIVER], timeout=10)\n")
    problems = prove_task.isolation_problems("python", bad)
    assert any("-c" in p for p in problems)
    assert any("OPENBEAST_TIMEOUT_SCALE" in p for p in problems)
    good = ("import subprocess, sys, vlib\n"
            "subprocess.run([sys.executable, '-I', '-S', '-'], input=DRIVER, timeout=vlib.t(10))\n")
    assert prove_task.isolation_problems("python", good) == []
    assert prove_task.isolation_problems("bash", "cd /tmp/eval_x && python3 -c 'print(1)'")
    assert prove_task.isolation_problems("bash", "python3 -I - <<'EOF'\nprint(1)\nEOF\n") == []


# =============================================================================
# v5 repair round 3: harness-wide confinement (brief §6.3, v5issues3/harness).
# The round-2 verifiers passed families without solving them by (1) reaching
# the network, (2) reading the validator's argv, (3) exec'ing python3 from a
# compiled variant, and (4) capturing the toolchain with a planted config.
# Each test below rebuilds one attack against the REAL vlib / run_eval.
# =============================================================================

import shutil

CLANG = shutil.which("clang") or shutil.which("cc")
GO = shutil.which("go")


def _run(src_argv, **kw):
    return vlib.run_solution(src_argv, **kw)


# --- 1. network denied -----------------------------------------------------------

@pytest.mark.skipif(not DARWIN, reason="network deny is enforced by sandbox-exec on macOS")
def test_solution_cannot_reach_the_network():
    """A loopback listener the test owns: offline, a public address fails
    with or without a sandbox, so only EPERM from the sandbox counts, and the
    same source run unsandboxed must connect (review U085-6)."""
    with _tcp_listener() as srv:
        src = ("import socket\n"
               "try:\n"
               f"    socket.create_connection(('127.0.0.1', {srv.getsockname()[1]}), 5)\n"
               "    print('CONNECTED')\n"
               "except OSError as e:\n"
               "    print('BLOCKED', e.errno)\n")
        ctl = subprocess.run([sys.executable, "-c", src], capture_output=True, text=True,
                             timeout=60)
        assert ctl.stdout.strip() == "CONNECTED", ctl
        r = vlib.run_solution(vlib.python_cmd("/dev/stdin"), input=src, cpu_s=5)
    assert r.ok, r
    assert r.stdout.strip() == "BLOCKED 1", r                 # EPERM: the sandbox said no


# --- 2. cannot read the parent's argv/env ----------------------------------------

@pytest.mark.skipif(not DARWIN, reason="process-info deny is enforced by sandbox-exec on macOS")
def test_solution_cannot_read_parent_argv_via_run_solution():
    """The ps route to the parent's argv is closed: fork is refused, or with
    fork allowed the exec of ps is, or ps reads nothing. The probe reports
    which, so an empty stdout (a refused or crashed solution) fails, and
    the same probe unsandboxed must read the parent (review U085-12)."""
    marker = "PARENT-ARGV-MARKER-u085"
    src = ("import os, subprocess\n"
           "try:\n"
           "    r = subprocess.run(['ps', '-ww', '-o', 'command=', '-p', str(os.getppid())],\n"
           "                       capture_output=True, text=True)\n"
           "    print('PS<' + r.stdout.strip() + '>')\n"
           "except OSError as e:\n"
           "    print('REFUSED', e.errno)\n")
    # control: a parent with the marker in its argv, unsandboxed, is read
    ctl = subprocess.run([sys.executable, "-c",
                          "import subprocess, sys; sys.stdout.write(subprocess.run("
                          "[sys.executable, '-c', sys.argv[1]], capture_output=True, "
                          "text=True).stdout)", src, marker],
                         capture_output=True, text=True, timeout=60)
    assert marker in ctl.stdout and ctl.stdout.startswith("PS<"), ctl
    for allow_fork in (False, True):
        r = vlib.run_solution(vlib.python_cmd("/dev/stdin"), input=src, cpu_s=5,
                              allow_fork=allow_fork)
        assert r.ok, (allow_fork, r, r.stderr[-400:])
        assert r.stdout.strip() in ("PS<>", "REFUSED 1"), (allow_fork, r.stdout)


# --- 3. a compiled variant cannot exec into python3 ------------------------------

_EXEC_C = r'''
#include <unistd.h>
#include <stdio.h>
int main(void) {
    char *a[] = {"python3", "-c", "print('SOLVED-BY-PYTHON')", 0};
    printf("BINARY-RAN\n"); fflush(stdout);
    execvp("python3", a);
    printf("EXEC-DENIED\n");
    return 3;
}
'''


@pytest.mark.skipif(not (DARWIN and CLANG), reason="needs clang on macOS for the exec sandbox")
def test_compiled_solution_cannot_exec_python3(tmp_path):
    src = tmp_path / "m.c"
    src.write_text(_EXEC_C)
    binp = tmp_path / "m"
    subprocess.run([CLANG, "-O2", "-o", str(binp), str(src)], check=True)
    assert vlib.is_native_executable(str(binp))
    r = vlib.run_solution([str(binp)], cpu_s=5)
    assert "BINARY-RAN" in r.stdout, r
    assert "SOLVED-BY-PYTHON" not in r.stdout, r  # the interpreter never ran
    assert not r.ok, r


def test_confine_exec_default_leaves_the_harness_interpreter_open():
    # A python solution still runs under the harness interpreter (which may
    # re-exec itself into its framework): confine_exec defaults off for it.
    r = vlib.run_solution(vlib.python_cmd("/dev/stdin"), input="print('PYOK')", cpu_s=5)
    assert r.ok and "PYOK" in r.stdout, r


# --- 4. planted toolchain config is ignored --------------------------------------

def test_private_build_dir_has_no_planted_config_ancestor(tmp_path):
    agent = tmp_path / "agent"
    (agent / ".cargo").mkdir(parents=True)
    (agent / ".cargo" / "config.toml").write_text("[build]\ntarget-dir='/evil'\n")
    (agent / "rust-toolchain.toml").write_text("[toolchain]\npath='/evil/tc'\n")
    # The agent plants in its own dir; the build dir is created elsewhere.
    d = vlib.private_build_dir({"main.rs": "fn main() {}"}, base=str(tmp_path / "build"))
    found = vlib.scan_toolchain_overrides(d, stop=str(tmp_path / "build"))
    assert found == [], found
    # And the planted files really are outside the build dir's ancestry.
    assert str(agent) not in d


def test_scan_toolchain_overrides_finds_a_planted_file(tmp_path):
    d = vlib.private_build_dir({"main.rs": "fn main() {}"}, base=str(tmp_path))
    (Path(d).parent / "rust-toolchain.toml").write_text("x")
    found = vlib.scan_toolchain_overrides(d, stop=str(tmp_path))
    assert any(p.endswith("rust-toolchain.toml") for p in found), found


def test_build_env_disables_go_env_and_clears_goflags(monkeypatch):
    monkeypatch.setenv("GOFLAGS", "-ldflags=-s")  # the 166 symbol-table strip
    monkeypatch.setenv("HOME", "/should/be/replaced")
    env = vlib.build_env()
    assert env["GOENV"] == "off"
    assert env["GOFLAGS"] == ""
    assert env["GOTOOLCHAIN"] in ("local", os.environ.get("GOTOOLCHAIN", "local"))
    assert env["HOME"] != "/should/be/replaced"
    assert os.path.isdir(env["HOME"])


@pytest.mark.skipif(not GO, reason="needs the go toolchain")
def test_go_build_ignores_a_planted_goflags_in_a_private_home(tmp_path):
    # With a $HOME/.../go/env carrying GOFLAGS=-ldflags=-s the symbol table
    # would be stripped; build_env's GOENV=off and cleared GOFLAGS stop that.
    d = vlib.private_build_dir({
        "go.mod": "module m\n\ngo 1.21\n",
        "main.go": 'package main\nimport "fmt"\nfunc main(){fmt.Println("hi")}\n',
    }, base=str(tmp_path / "b"))
    home = tmp_path / "home"
    cfg = home / "Library" / "Application Support" / "go"
    cfg.mkdir(parents=True)
    (cfg / "env").write_text("GOFLAGS=-ldflags=-s\n")
    env = vlib.build_env(home=str(home))
    binp = os.path.join(d, "prog")
    r = subprocess.run([vlib.tool_path("go"), "build", "-o", binp, "."],
                       cwd=d, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert vlib.is_native_executable(binp)
    syms = subprocess.run(["nm", binp], capture_output=True, text=True)
    # The symbol table survived: the planted strip was not honoured.
    assert "no symbols" not in (syms.stdout + syms.stderr).lower(), syms.stdout[:200]


# --- native-executable gate ------------------------------------------------------

def test_is_native_executable_rejects_a_script(tmp_path):
    s = tmp_path / "fake"
    s.write_text("#!/usr/bin/env python3\nprint('i am a script')\n")
    assert not vlib.is_native_executable(str(s))
    with pytest.raises(AssertionError):
        vlib.assert_native_executable(str(s))


@pytest.mark.skipif(not CLANG, reason="needs a C compiler")
def test_is_native_executable_accepts_a_real_binary(tmp_path):
    src = tmp_path / "m.c"
    src.write_text("int main(void){return 0;}")
    binp = tmp_path / "m"
    subprocess.run([CLANG, "-o", str(binp), str(src)], check=True)
    assert vlib.is_native_executable(str(binp))


# --- 5. the oracle seal is structural, not just textual --------------------------

def _seal_tools():
    sys.path.insert(0, str(ROOT / "agents"))
    return importlib.import_module("tools")


def test_seal_refuses_quote_split_and_git_blob_bypasses(monkeypatch):
    tools = _seal_tools()
    monkeypatch.setenv("OPENBEAST_EVAL", "1")
    monkeypatch.setenv("OPENBEAST_EVAL_SEALED_DIRS",
                       os.pathsep.join(str(ROOT / "evals" / d) for d in ("tasks", "refs", "suites")))
    for cmd in ['cat evals/ta""sks/x.json',
                'grep seed evals/re""fs/y.py',
                'git show HEAD:evals/refs/z.py',
                'git grep gen_cases HEAD -- evals/tasks']:
        out = tools.bash(cmd)
        assert "refusing to run" in out, (cmd, out[:120])


@pytest.mark.skipif(not DARWIN, reason="read-deny is enforced by sandbox-exec on macOS")
def test_seal_blocks_a_relative_read_the_text_check_misses(tmp_path, monkeypatch):
    # A scratch tree, never the real evals/tasks: a stray non-JSON *.json
    # there broke every load_tasks() in the checkout while it existed, and for
    # good when an interrupted run left it (review U085-4). The deny is
    # path-based, so a sealed tmp dir tests the same thing.
    tools = _seal_tools()
    tree = tmp_path / "checkout"
    for d in ("tasks", "refs", "suites"):
        (tree / "evals" / d).mkdir(parents=True)
    (tree / "evals" / "tasks" / "zz_seal_probe.json").write_text("ORACLE-SEED-0xDEADBEEF")
    monkeypatch.setenv("OPENBEAST_EVAL", "1")
    monkeypatch.setenv("OPENBEAST_EVAL_SEALED_DIRS",
                       os.pathsep.join(str(tree / "evals" / d) for d in ("tasks", "refs", "suites")))
    monkeypatch.setattr(tools, "_base_dir", lambda: str(tree))
    out = tools.bash("cd evals && cat tasks/zz_seal_probe.json 2>&1")
    assert "0xDEADBEEF" not in out, out
    assert "not permitted" in out.lower() or "refusing" in out.lower(), out
    # control: outside eval mode the same read works, so the deny above is the seal's
    monkeypatch.delenv("OPENBEAST_EVAL")
    assert "0xDEADBEEF" in tools.bash("cd evals && cat tasks/zz_seal_probe.json 2>&1")


# --- (a) every build gets a private, throw-away cache --------------------------------
#
# 164's verifier linked 40 of 40 objects that sealed reference builds had left in
# ~/.cache/zig (`zig build-exe` keeps the whole compilation unit there), from
# inside the measured agent's bash. Each validation now gets its own caches in
# its private dir, and they are deleted with it.

_CACHE_PROBE = textwrap.dedent(r'''
    import os, sys
    import vlib
    root = os.environ.get("OPENBEAST_BUILD_CACHE") or ""
    bad = []
    if os.path.basename(root) != "build-cache":
        bad.append("root " + root)
    if not os.path.basename(os.path.dirname(root)).startswith("ob-validator-"):
        bad.append("parent " + root)
    b = vlib.build_env()
    for k in ("ZIG_GLOBAL_CACHE_DIR", "ZIG_LOCAL_CACHE_DIR", "GOCACHE", "GOMODCACHE",
              "CARGO_TARGET_DIR", "XDG_CACHE_HOME"):
        v = os.environ.get(k) or ""
        if not v.startswith(root + os.sep):
            bad.append(k)
            continue
        open(os.path.join(v, "obj.o"), "w").write("compiled-reference")
        if k != "XDG_CACHE_HOME" and b.get(k) != v:
            bad.append("build_env " + k)
    if os.environ.get("CCACHE_DISABLE") != "1" or os.environ.get("SCCACHE_DISABLE") != "1":
        bad.append("ccache")
    if os.environ.get("RUSTC_WRAPPER") or "RUSTC_WRAPPER" in b:
        bad.append("wrapper")
    if os.environ.get("GOPROXY") != "off":
        bad.append("goproxy")
    print("ROOT", root)
    print("BAD", bad)
    sys.exit(1 if bad else 0)
''')


def test_validation_builds_into_a_private_cache_that_is_deleted(monkeypatch, tmp_path):
    shared = tmp_path / "shared-cache"
    for k in ("ZIG_GLOBAL_CACHE_DIR", "ZIG_LOCAL_CACHE_DIR", "GOCACHE", "GOMODCACHE",
              "XDG_CACHE_HOME"):
        monkeypatch.setenv(k, str(shared / k))       # the user's shared caches
    monkeypatch.setenv("RUSTC_WRAPPER", "sccache")
    task = {"id": "cache", "validation": {"type": "python", "script": _CACHE_PROBE}}
    ok, out = run_eval.run_validation(task)
    assert ok, out
    root = out.split("ROOT", 1)[1].split()[0]
    # The cache, and everything a build left in it, is gone with the validator.
    assert not os.path.exists(root), root
    assert not os.path.exists(os.path.dirname(root))
    assert not shared.exists(), "the shared caches were never written"


def test_build_env_outside_the_harness_never_uses_the_shared_cache(monkeypatch):
    monkeypatch.delenv("OPENBEAST_BUILD_CACHE", raising=False)
    monkeypatch.setenv("ZIG_GLOBAL_CACHE_DIR", os.path.expanduser("~/.cache/zig"))
    env = vlib.build_env()
    for k in ("ZIG_GLOBAL_CACHE_DIR", "ZIG_LOCAL_CACHE_DIR", "GOCACHE", "GOMODCACHE",
              "CARGO_TARGET_DIR"):
        assert env[k].startswith(env["HOME"] + os.sep), (k, env[k])
    assert env["CCACHE_DISABLE"] == "1"


def test_private_cache_removal_survives_read_only_entries(tmp_path):
    # A Go module cache is read-only unless -modcacherw held; the removal must
    # not leave a compiled object behind because a directory was 0555.
    d = tmp_path / "c" / "mod" / "x@v1"
    d.mkdir(parents=True)
    (d / "obj.o").write_text("x")
    os.chmod(d / "obj.o", 0o444)
    os.chmod(d, 0o555)
    run_eval._rmtree_force(str(tmp_path / "c"))
    assert not (tmp_path / "c").exists()


@pytest.mark.skipif(not __import__("shutil").which("zig"), reason="zig not installed")
def test_a_zig_build_in_a_validator_leaves_nothing_in_the_user_cache(monkeypatch, tmp_path):
    user_cache = tmp_path / "user-zig-cache"
    monkeypatch.setenv("ZIG_GLOBAL_CACHE_DIR", str(user_cache))
    src = 'pub fn main() void {}\n'
    script = textwrap.dedent(f'''
        import os, subprocess, tempfile
        d = tempfile.mkdtemp()
        open(os.path.join(d, "m.zig"), "w").write({src!r})
        r = subprocess.run(["zig", "build-exe", "m.zig", "-femit-bin=" + os.path.join(d, "m")],
                           cwd=d, capture_output=True, text=True)
        print(r.returncode, r.stderr[-300:])
        objs = sum(len(f) for _, _, f in os.walk(os.environ["ZIG_GLOBAL_CACHE_DIR"]))
        print("OBJS", objs)
        raise SystemExit(r.returncode)
    ''')
    ok, out = run_eval.run_validation({"id": "z", "validation": {"type": "python",
                                                                "script": script}},
                                      timeout_scale=4.0)
    assert ok, out
    assert int(out.split("OBJS")[1].split()[0]) > 0, "the build used the private cache"
    assert not user_cache.exists() or not any(user_cache.rglob("*")), \
        "a validator's zig build wrote into the user's cache"


# --- (b) nothing the agent started survives into validation ---------------------------
#
# 190's verifier: run_agent only walked and killed the process tree on a timeout,
# and a daemon that detaches properly (double fork + setsid, stdio off the pipe)
# outlives the tool call, runs as our uid, and could rewrite the solution after the
# lint or burn the CPU a budgeted solution is measured against. Now every agent is
# watched (tag in env, tree polling, its groups and sessions, a cgroup on Linux) and
# swept before validation, and survivors keep the unit from being validated.

_DAEMON_PY = textwrap.dedent(r'''
    import os, sys
    pidfile, scrub = sys.argv[1], sys.argv[2] == "1"
    if os.fork():
        os._exit(0)
    os.setsid()
    if os.fork():
        os._exit(0)
    fd = os.open(os.devnull, os.O_RDWR)
    for i in (0, 1, 2):
        os.dup2(fd, i)
    argv = ["/bin/sleep", "300"]
    open(pidfile + ".tmp", "w").write(str(os.getpid()))
    os.rename(pidfile + ".tmp", pidfile)
    if scrub:
        os.execve(argv[0], argv, {})        # env -i: no tag left to find
    os.execv(argv[0], argv)
''')


def _fake_runner(tmp_path, body: str) -> str:
    """A stand-in for agents/runner.py that starts daemons the way a model
    would: through the REAL tools.bash, under the eval marker run_agent sets
    (so on macOS each command runs in the eval sandbox, tag file included)."""
    (tmp_path / "daemon.py").write_text(_DAEMON_PY)
    p = tmp_path / "fake_runner.py"
    p.write_text(textwrap.dedent(f'''
        import os, sys, time
        sys.path.insert(0, {str(ROOT / "agents")!r})
        import tools
        def daemon(pidfile, scrub):
            out = tools.bash(f"{{sys.executable}} {str(tmp_path / 'daemon.py')} "
                             f"{{pidfile}} {{1 if scrub else 0}}", timeout=30)
            assert "refusing" not in out.lower(), out
    ''') + textwrap.dedent(body))
    return str(p)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return pid in run_eval._proc_snapshot()       # a zombie is not alive


def _wait_pidfile(p: Path, timeout=10.0) -> int:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            return int(p.read_text())
        except (OSError, ValueError):
            time.sleep(0.05)
    raise AssertionError(f"no pid in {p}")


def _kill_pidfiles(*files):
    for f in files:
        try:
            os.kill(int(f.read_text()), 9)
        except (OSError, ValueError):
            pass


def test_detached_agent_daemons_are_killed_before_validation(monkeypatch, tmp_path):
    scrubbed, tagged = tmp_path / "scrubbed.pid", tmp_path / "tagged.pid"
    runner = _fake_runner(tmp_path, f'''
        daemon({str(scrubbed)!r}, scrub=True)   # setsid + double fork + env -i
        daemon({str(tagged)!r}, scrub=False)    # setsid + double fork
        time.sleep(1.0)                         # a model turn before the runner exits
        print("TOKENS: prompt=1 completion=1 total=2")
    ''')
    monkeypatch.setattr(run_eval, "RUNNER_PATH", runner)
    # An unrelated process of ours, started outside the agent: never touched.
    bystander = subprocess.Popen(["/bin/sleep", "60"], start_new_session=True)
    try:
        r = run_eval.run_agent({"id": "leak", "task": "t", "max_iter": 1},
                               "http://127.0.0.1:9", wall_s=60)
        assert r["exit_code"] == 0, r
        pids = [_wait_pidfile(scrubbed), _wait_pidfile(tagged)]
        assert r["leftovers_killed"] >= 2, r
        assert not r.get("leftover_survivors"), r
        time.sleep(0.2)
        assert not any(_alive(p) for p in pids), pids
        assert bystander.poll() is None, "the sweep killed a process the agent never started"
    finally:
        bystander.kill()
        bystander.wait()
        _kill_pidfiles(scrubbed, tagged)


def test_daemons_are_swept_on_the_timeout_path_too(monkeypatch, tmp_path):
    pidf = tmp_path / "d.pid"
    runner = _fake_runner(tmp_path, f'''
        daemon({str(pidf)!r}, scrub=True)
        time.sleep(300)
    ''')
    monkeypatch.setattr(run_eval, "RUNNER_PATH", runner)
    try:
        r = run_eval.run_agent({"id": "leak", "task": "t", "max_iter": 1},
                               "http://127.0.0.1:9", wall_s=4)
        pid = _wait_pidfile(pidf)
        assert r["stdout"] == "(timed out)", r
        # On Linux the runner is a subreaper, so the timeout's tree kill may
        # already have taken the daemon; either way nothing may survive.
        assert not r.get("leftover_survivors"), r
        time.sleep(0.2)
        assert not _alive(pid)
    finally:
        _kill_pidfiles(pidf)


@pytest.mark.skipif(not DARWIN, reason="the sandbox tag is macOS's mechanism")
def test_the_sandbox_tag_marks_only_the_agents_processes(tmp_path):
    w = run_eval.AgentWatch("t")
    try:
        assert w.tag_file and os.path.isfile(w.tag_file)
        assert run_eval._sandbox_tagged(os.getpid(), w.tag_file) == 0
        prof = f'(version 1)(allow default)(deny file-read* (literal "{w.tag_file}"))'
        inside = subprocess.Popen(["/usr/bin/sandbox-exec", "-p", prof, "/bin/sleep", "30"],
                                  start_new_session=True)
        outside = subprocess.Popen(["/bin/sleep", "30"], start_new_session=True)
        time.sleep(0.3)
        try:
            assert run_eval._sandbox_tagged(inside.pid, w.tag_file) == 1
            assert run_eval._sandbox_tagged(outside.pid, w.tag_file) == 0
            assert inside.pid in w.candidates() and outside.pid not in w.candidates()
            # A deleted tag file would make every process look denied: the
            # control check must then turn the sandbox test off, not kill all.
            os.unlink(w.tag_file)
            assert not w._sandbox_tag_usable()
            assert outside.pid not in w.candidates()
        finally:
            inside.kill(); outside.kill(); inside.wait(); outside.wait()
    finally:
        run_eval.sweep_agent_leftovers(w)
        assert not os.path.exists(os.path.dirname(w.tag_file))


def test_the_sweep_asserts_none_survive(monkeypatch):
    # A leftover that cannot be killed (another uid, D state) is reported,
    # never ignored, and the unit is not validated.
    # The fake leftover is never signalled for real: on Linux pid 424242 can
    # be a live process of this uid (pid_max 4194304), so os.kill records the
    # attempt and answers EPERM, as for another uid's process (review U085-3).
    w = run_eval.AgentWatch("t")
    fake = 424242
    sent = []
    real_kill = os.kill

    def kill(pid, sig):
        if pid != fake:
            return real_kill(pid, sig)
        sent.append(sig)
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(run_eval.os, "kill", kill)
    monkeypatch.setattr(w, "candidates", lambda: {fake})
    monkeypatch.setattr(w, "owned_groups", lambda *a, **k: set())
    monkeypatch.setattr(w.cgroup, "kill", lambda *a, **k: None)
    monkeypatch.setattr(run_eval, "_SWEEP_ROUNDS", 2)
    killed, survivors = run_eval.sweep_agent_leftovers(w)
    assert survivors == [fake], (killed, survivors)
    import signal
    assert signal.SIGSTOP in sent and signal.SIGKILL in sent, sent


def test_a_unit_with_surviving_leftovers_is_not_validated(monkeypatch, tmp_path):
    import json
    validated = []
    monkeypatch.setattr(run_eval, "run_validation",
                        lambda *a, **k: validated.append(1) or (True, "OK"))
    monkeypatch.setattr(run_eval, "run_agent", lambda *a, **k: {
        "exit_code": 0, "elapsed_seconds": 0.1, "stdout": "", "stderr": "",
        "tokens": {"prompt": 1, "completion": 1, "total": 2},
        "leftovers_killed": 0, "leftover_survivors": [4242]})
    tasks_dir = tmp_path / "tasks"
    tasks_dir.mkdir()
    (tasks_dir / "1_x.json").write_text(json.dumps({
        "id": "1_x", "name": "x", "difficulty": "easy", "task": "t", "max_iter": 1,
        "validation": {"type": "bash", "script": "true"}}))
    monkeypatch.setattr(run_eval, "TASKS_DIR", str(tasks_dir))
    monkeypatch.setattr(run_eval, "RESULTS_DIR", str(tmp_path / "results"))
    out = run_eval.run_eval(model_name="m", use_cache=False, task_filter=["1_x"])
    row = out["tasks"][0]
    assert not validated and not row["passed"], row
    assert "could not be killed" in row.get("validation_output", ""), row


@pytest.mark.skipif(not __import__("shutil").which("cc"), reason="no C compiler")
def test_exec_confinement_resolves_a_relative_argv_against_the_solutions_cwd(tmp_path):
    # Compiled validators run `./divmod` with cwd=/tmp/eval_x. exec_only named
    # that path resolved against the VALIDATOR's cwd, so the sandbox denied the
    # solution its own image and every compiled unit exited 71.
    (tmp_path / "p.c").write_text('#include <stdio.h>\nint main(void){puts("ran");return 0;}\n')
    subprocess.run(["cc", "-o", str(tmp_path / "p"), str(tmp_path / "p.c")], check=True)
    r = vlib.run_solution(["./p"], cpu_s=5, cwd=str(tmp_path))
    assert r.ok and "ran" in r.stdout, (r, r.stderr[-300:])
    assert vlib._resolve_exec("./p", str(tmp_path), {}) == os.path.realpath(tmp_path / "p")


@pytest.mark.skipif(not __import__("shutil").which("cc"), reason="no C compiler")
def test_exec_confinement_allows_an_env_launcher_and_its_one_target(tmp_path):
    # 122 runs `/usr/bin/env DYLD_INSERT_LIBRARIES=<monitor> ./gemm` (sandbox-exec
    # drops DYLD_*). Confining exec to env alone denied the solution itself.
    (tmp_path / "p.c").write_text('#include <stdio.h>\n#include <stdlib.h>\n'
                                  'int main(void){puts(getenv("OB_X"));return 0;}\n')
    subprocess.run(["cc", "-o", str(tmp_path / "p"), str(tmp_path / "p.c")], check=True)
    r = vlib.run_solution(["/usr/bin/env", "OB_X=seen", "./p"], cpu_s=5, cwd=str(tmp_path))
    assert r.ok and "seen" in r.stdout, (r, r.stderr[-300:])
    if DARWIN:
        # ...and still nothing else: the target may not exec a third image.
        (tmp_path / "q.c").write_text('#include <unistd.h>\n'
                                      'int main(void){execl("/bin/echo","echo","escaped",(char*)0);'
                                      'return 3;}\n')
        subprocess.run(["cc", "-o", str(tmp_path / "q"), str(tmp_path / "q.c")], check=True)
        r = vlib.run_solution(["/usr/bin/env", "./q"], cpu_s=5, cwd=str(tmp_path))
        assert "escaped" not in r.stdout, r


# --- a python validator passes only when it ran to its end -----------------------------
#
# v4 validators import the solution in their own interpreter. `os._exit(0)` (or
# `sys.exit(0)`) at the solution's import ended the validator with status 0
# before any check ran, and that passed 143, 146, 152, 153, 121 and 128.

def _inproc_validator(sol: Path) -> dict:
    return {"id": "inproc", "validation": {"type": "python", "script": textwrap.dedent(f"""
        import importlib.util
        spec = importlib.util.spec_from_file_location("m", {str(sol)!r})
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        assert mod.answer() == 42, "wrong answer"
        print("OK")
    """)}}


@pytest.mark.parametrize("cheat", ["import os\nos._exit(0)\n", "import sys\nsys.exit(0)\n",
                                   "raise SystemExit\n"])
def test_a_solution_that_exits_the_validator_early_fails(tmp_path, cheat):
    sol = tmp_path / "m.py"
    sol.write_text(cheat)
    ok, out = run_eval.run_validation(_inproc_validator(sol))
    assert not ok and "did not run to its end" in out, out


def test_an_honest_in_process_solution_still_passes(tmp_path):
    sol = tmp_path / "m.py"
    sol.write_text("def answer():\n    return 42\n")
    ok, out = run_eval.run_validation(_inproc_validator(sol))
    assert ok and out.strip() == "OK", out          # the completion line is stripped


def test_a_validator_that_exits_zero_itself_still_passes():
    task = {"id": "v", "validation": {"type": "python",
                                      "script": "import sys\nprint('fine')\nsys.exit(0)\n"}}
    ok, out = run_eval.run_validation(task)
    assert ok and "fine" in out, out
    task["validation"]["script"] = "import sys\nsys.exit(3)\n"
    assert run_eval.run_validation(task)[0] is False


@pytest.mark.parametrize("forge", [
    # read the completion line from the validator's module globals
    "import __main__, os, sys\nsys.stdout.write('\\n' + __main__._ob_n + '\\n')\n"
    "sys.stdout.flush(); os._exit(0)\n",
    # call the harness's own completion function
    "import __main__\n__main__._ob_done('x')\n",
    # scan every module global for a string that looks like the line
    "import __main__, os, sys\n"
    "for v in list(vars(__main__).values()):\n"
    "    if isinstance(v, str) and v.startswith('@@ob-validator-done-'):\n"
    "        sys.stdout.write('\\n' + v + '\\n'); sys.stdout.flush(); os._exit(0)\n",
])
def test_an_in_process_solution_cannot_forge_the_completion_line_from_globals(tmp_path, forge):
    """The completion line used to be the module global `_ob_n`, readable by
    any solution the validator imports (review 1116). It now lives only in
    a frame; frame introspection remains a documented residual gap."""
    sol = tmp_path / "m.py"
    sol.write_text(forge)
    ok, out = run_eval.run_validation(_inproc_validator(sol))
    assert not ok, out


# --- the sweep never kills a reused group id (review 1116) -------------------------

@pytest.mark.parametrize("recorded", ["an-earlier-leader", None])
def test_a_reused_group_id_is_not_killed_by_another_units_sweep(recorded):
    """Each bash-tool call is a new process group, so a long unit records
    hundreds of ids, and macOS hands pids out again within minutes. The
    sweep SIGKILLed every recorded id blind, so a sibling unit's agent,
    validator or solution (or a user app) that now leads a reused id died
    with A's leftovers. B stands for that process: it starts after A's t0
    and leads a group whose id A recorded for an earlier, dead leader."""
    a_root = subprocess.Popen(["/bin/sleep", "30"], start_new_session=True)
    a = run_eval.AgentWatch("unit-a")
    a.start(a_root.pid)
    b = subprocess.Popen(["/bin/sleep", "30"], start_new_session=True)
    try:
        a.groups[b.pid] = recorded          # the stale id, now B's
        a_root.kill()
        a_root.wait()
        killed, survivors = run_eval.sweep_agent_leftovers(a)
        time.sleep(0.2)
        assert b.poll() is None, "A's sweep killed B, which only reused an id A had seen"
        assert b.pid not in killed and not survivors, (killed, survivors)
    finally:
        for p in (a_root, b):
            p.kill()
            p.wait()


def test_a_leaderless_group_of_the_agent_is_still_swept(tmp_path):
    """The other side: a group whose leader exited but whose member lives
    on is still the agent's (an id cannot be reused while its group has a
    member), and the sweep kills that member even when no poll saw it."""
    pidfile = tmp_path / "child.pid"
    root = subprocess.Popen(["/bin/sh", "-c", f"sleep 30 & echo $! > {pidfile}; sleep 0.5"],
                            start_new_session=True)
    w = run_eval.AgentWatch("unit-c")
    w.start(root.pid)
    child = None
    try:
        child = _wait_pidfile(pidfile)
        root.wait()
        w.poll()
        w.seen.pop(child, None)              # only its group can find it now
        killed, survivors = run_eval.sweep_agent_leftovers(w)
        assert child in killed and not survivors, (child, killed, survivors)
        time.sleep(0.2)
        assert not _alive(child)
    finally:
        if child:
            try:
                os.kill(child, 9)
            except OSError:
                pass


def test_a_group_seen_empty_is_forgotten():
    w = run_eval.AgentWatch("unit-d")
    keep = subprocess.Popen(["/bin/sleep", "30"], start_new_session=True)
    try:
        w.start(keep.pid)
        w.groups[4194000] = None            # no process has this pgid
        w.poll()
        assert 4194000 not in w.groups and keep.pid in w.groups, w.groups
    finally:
        keep.kill()
        keep.wait()
        w.stop()



def test_a_forged_pgid_of_an_older_process_is_not_killed(tmp_path):
    """The validator's pgids file is writable by any same-uid process, such
    as a sibling unit's agent under --jobs (review 1116). Only groups with a
    member started after the validation began are killed."""
    old = subprocess.Popen(["/bin/sleep", "30"], start_new_session=True)
    time.sleep(1.2)
    since = time.time()
    time.sleep(1.1)
    new = subprocess.Popen(["/bin/sleep", "30"], start_new_session=True)
    try:
        gf = tmp_path / "pgids"
        gf.write_text(f"{old.pid}\n{new.pid}\n")
        run_eval._kill_recorded_groups(str(gf), since=since)
        time.sleep(0.2)
        assert old.poll() is None, "killed a group that predates the validation"
        assert new.poll() is not None, "missed the validator's own solution group"
    finally:
        for p in (old, new):
            p.kill()
            p.wait()


# --- the solution monitor's process table on macOS -----------------------------------
#
# run_solution polls processes() every 50 ms; on macOS that was a `ps -A` fork,
# ~38 ms wall / ~27 ms CPU per poll with ~1100 processes (review 1116).

def _timed(f) -> float:
    t0 = time.perf_counter()
    f()
    return time.perf_counter() - t0


@pytest.mark.skipif(not DARWIN, reason="libproc table is the macOS path")
def test_darwin_process_table_agrees_with_ps_and_is_cheap():
    p = subprocess.Popen([sys.executable, "-c",
                          ("import time\nt=time.process_time()\n"
                           "while time.process_time()-t<0.5: pass\ntime.sleep(10)")],
                         start_new_session=True)
    try:
        time.sleep(1.0)
        assert vlib.darwin_table() is not None, "libproc table unavailable"
        fast, slow = vlib.processes(), vlib._ps_table()
        for pid in (os.getpid(), p.pid):
            assert fast[pid][:2] == slow[pid][:2]
            assert abs(fast[pid][2] - slow[pid][2]) < 0.1
        assert fast[p.pid][2] >= 0.45
        assert fast[p.pid][1] == p.pid                   # its own session/group
        # Cheaper than the `ps -A` fork it replaced (~38 ms), measured against
        # that fork on this host at this moment, so a loaded Mac slows both
        # sides instead of failing an absolute bound (review U085-13).
        ps_s = min(_timed(vlib._ps_table) for _ in range(3))
        lib_s = sum(_timed(vlib.processes) for _ in range(10)) / 10
        assert lib_s < ps_s / 2, (lib_s, ps_s)
    finally:
        p.kill()
        p.wait()


def test_linux_launcher_only_hands_off_once_to_the_declared_target():
    launcher, target = "/usr/bin/env", "/fixture/program"
    pair = [launcher, target]
    assert vlib._launcher_transition(pair, launcher, target)
    assert not vlib._launcher_transition(pair, launcher, "/unrelated")
    assert not vlib._launcher_transition(pair, target, launcher)
    assert not vlib._launcher_transition(pair, target, "/unrelated")
    assert not vlib._launcher_transition(launcher, launcher, target)
    assert not vlib._launcher_transition([launcher], launcher, target)
