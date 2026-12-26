"""beast-lang hardening — what the 2026-09-17 review found by RUNNING it.

Four properties, none of which the feature tests could see because every one
of them is about what happens when something goes wrong:

  PROCESS HYGIENE   a compile that times out leaves NOTHING behind. Plain
                    subprocess.run(timeout=) kills the driver and orphans the
                    worker it forked (gcc -> cc1plus); this repo lost a whole
                    machine to that class once (tests/test_proc_hygiene.py).
  THE FACADE        safe_pack / safe_escalation never raise and say nothing
                    under OPENBEAST_EVAL; one corrupt claim set costs its own
                    language, not all of them.
  NO AMBIENT STATE  the Go driver passes env= to the child and never writes
                    os.environ; the Python driver imports nothing in-process.
  NO HOST FILES     a snippet that names a file outside its temp dir is
                    refused before the toolchain can quote it back.

Doctrine (tests/…-build-their-own-case): every test builds its case — a stub
"compiler" that records what it was given, a secret file written here — and
asserts the negative control next to the property.
"""
import json
import os
import resource
import shutil
import signal
import stat
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "agents"))

import lang                           # noqa: E402
from lang import _proc                # noqa: E402
from lang import drivers as D         # noqa: E402
from lang import escalate as E        # noqa: E402
from lang import introspect as I      # noqa: E402
from lang import packs as P           # noqa: E402
from lang import verify as V          # noqa: E402


def _driver_compiles(lang_name: str, src: str) -> bool:
    """Does this box's toolchain accept the DRIVER'S OWN flags? `which gcc` is
    not that question: CI's gcc predates -std=c23, so every compile there is
    "unrecognized command-line option", and a test about what gcc ECHOES was
    asserting against that error text."""
    try:
        d = D.driver_for(lang_name)
        return bool(d and d.available() and d.compile_source(src))
    except Exception:                                 # noqa: BLE001
        return False


_C_WORKS: list = []


def _c_works() -> bool:
    if not _C_WORKS:
        _C_WORKS.append(_driver_compiles("c", "int main(void){return 0;}\n"))
    return _C_WORKS[0]


def _gnu_cc() -> bool:
    """True when `gcc` (and so `g++`) is GNU. On macOS `gcc` is Apple clang:
    it never runs `#pragma GCC dependency` and words its diagnostics
    differently, so the controls that prove gcc's side channels real have
    nothing to observe there (the refusal tests run everywhere)."""
    try:
        out = subprocess.run(["gcc", "--version"], capture_output=True,
                             text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "clang" not in out.lower()

CLAIMS = os.path.join(ROOT, "agents", "lang", "claims")
SECRET = "BEASTLANG_SECRET=hunter2-do-not-leak"


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # a zombie still answers kill(0); it is dead for our purposes
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return True


def _script(path, body: str) -> str:
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def _hanging_compiler(tmp_path, name="stubcc"):
    """A 'compiler' shaped like the real ones: the driver forks a WORKER and
    waits on it. The worker records its pid, so the test can ask afterwards
    whether it outlived the timeout."""
    pidfile = tmp_path / f"{name}.worker.pid"
    exe = _script(tmp_path / name,
                  "#!/bin/sh\n"
                  f"sleep 300 &\necho $! > '{pidfile}'\n"
                  "echo 'stub: compiling'\nwait\n")
    return exe, pidfile


def _worker_pid(pidfile) -> int:
    for _ in range(50):
        if pidfile.exists() and pidfile.read_text().strip():
            return int(pidfile.read_text().strip())
        time.sleep(0.05)
    raise AssertionError("the stub never started its worker — the case was not built")


def _gone(pid: int) -> bool:
    for _ in range(40):
        if not _alive(pid):
            return True
        time.sleep(0.05)
    return False


# --------------------------------------------------------------------------
# 2. process hygiene
# --------------------------------------------------------------------------

def test_a_timeout_kills_the_workers_the_compiler_forked(tmp_path):
    exe, pidfile = _hanging_compiler(tmp_path)
    t0 = time.time()
    with pytest.raises(subprocess.TimeoutExpired) as ei:
        _proc.run([exe], timeout=1.0)
    assert time.time() - t0 < 10, "the call hung on the orphan's pipe"
    assert "stub: compiling" in (ei.value.output or ""), \
        "partial output was lost — it is the only clue to WHAT hung"
    pid = _worker_pid(pidfile)
    assert _gone(pid), f"worker {pid} outlived the timeout (orphaned)"


def test_the_old_call_really_did_orphan_the_worker(tmp_path):
    """The control that says the stub is a fair model: under plain
    subprocess.run(timeout=) — what drivers._run used to be — the SAME stub's
    worker survives. Without this, the test above could pass because the stub
    never produced an orphan in the first place."""
    exe, pidfile = _hanging_compiler(tmp_path, "oldcc")
    with pytest.raises(subprocess.TimeoutExpired):
        subprocess.run([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=1.0)
    pid = _worker_pid(pidfile)
    try:
        assert _alive(pid), "the stub does not orphan anything — it proves nothing"
    finally:
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            pass


def test_a_fast_compiler_still_gets_its_output_and_exit_code_back(tmp_path):
    ok = _script(tmp_path / "okcc", "#!/bin/sh\necho out; echo err >&2; exit 0\n")
    bad = _script(tmp_path / "badcc", "#!/bin/sh\necho 'x.c:1: error: nope' >&2; exit 3\n")
    rc, out = _proc.run([ok], timeout=10)
    assert rc == 0 and "out" in out and "err" in out
    rc, out = _proc.run([bad], timeout=10)
    assert rc == 3 and "error: nope" in out
    # "could not be started" is a RESULT, not an exception a direct caller can
    # forget to catch — and the driver turns it into a transient Result.
    rc, out = _proc.run([str(tmp_path / "no-such-compiler")], timeout=10)
    assert rc is None and "not installed" in out
    r = D._run([str(tmp_path / "no-such-compiler")])
    assert not r and r.transient and "not installed" in r.detail


def test_stdin_reaches_the_child(tmp_path):
    rc, out = _proc.run(["cat"], timeout=10, stdin="#include <version>\n")
    assert rc == 0 and out == "#include <version>\n"


def test_the_c_driver_end_to_end_leaves_no_orphan(tmp_path, monkeypatch):
    """Through the real driver, with a stub `gcc` first on PATH — the path the
    reviewer reproduced (compile_source said "timed out", pgrep still showed
    cc1plus)."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _, pidfile = _hanging_compiler(bindir, "gcc")
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(D, "TIMEOUT_S", 1.0)
    r = D.driver_for("c").compile_source("int main(void){return 0;}\n")
    assert not r and "timed out" in r.detail and r.transient
    assert _gone(_worker_pid(pidfile)), "the driver's timeout orphaned the worker"


def test_the_go_mod_init_call_is_guarded_too(tmp_path, monkeypatch):
    """It was a bare subprocess.run inside the go driver: a hung `go` raised
    TimeoutExpired OUT of compile_source, and an absent one FileNotFoundError."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _, pidfile = _hanging_compiler(bindir, "go")
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(D, "TIMEOUT_S", 0.5)
    r = D.driver_for("go").compile_source("package main\nfunc main() {}\n")
    assert not r and "timed out" in r.detail
    assert _gone(_worker_pid(pidfile))


def test_an_introspection_probe_is_guarded_too(tmp_path, monkeypatch):
    exe, pidfile = _hanging_compiler(tmp_path, "probecc")
    monkeypatch.setattr(I, "TIMEOUT_S", 1.0)
    with pytest.raises(I.ProbeError, match="timed out"):
        I._run([exe])
    assert _gone(_worker_pid(pidfile))
    # negative control: a probe that answers is passed through untouched
    assert I._run(["cat"], stdin="x\n") == (0, "x\n")


def test_output_is_bounded_in_the_parent(tmp_path):
    spew = _script(tmp_path / "spew",
                   f"#!{sys.executable}\nimport sys\n"
                   "sys.stdout.write('HEAD\\n' + 'x' * (3 * 1024 * 1024))\n")
    rc, out = _proc.run([spew], timeout=30)
    assert rc == 0, "the child must be DRAINED, not blocked on a full pipe"
    assert out.startswith("HEAD")
    assert len(out) < _proc.MAX_CAPTURE_BYTES + 200
    assert "truncated" in out and str(3 * 1024 * 1024 + 5) in out


# Holds the GiB for a while: a parent-side cap is SAMPLED (every
# GROUP_GUARD_POLL_S), so a bomb that exits at once could slip between polls.
_HOLDING_BOMB = [sys.executable, "-c",
                 "import time; b = bytearray(1 << 30); print('allocated', len(b), flush=True); "
                 "time.sleep(float(__import__('os').environ.get('HOLD', '0')))"]


def test_the_address_space_cap_stops_a_memory_bomb(tmp_path):
    env = {**os.environ, "HOLD": "20"}
    t0 = time.monotonic()
    rc, out = _proc.run(_HOLDING_BOMB, timeout=60, env=env, as_limit=512 * 1024 * 1024)
    assert rc != 0, (rc, out[-200:])
    if hasattr(resource, "prlimit"):   # Linux: the kernel refuses the allocation
        assert "MemoryError" in out, out[-200:]
    else:                              # macOS: the parent-side group RSS cap
        assert "memory cap" in out and time.monotonic() - t0 < 15, out[-200:]
    # negative control: the same program is fine when the cap allows it
    rc, out = _proc.run(_HOLDING_BOMB, timeout=60, as_limit=0)
    assert rc == 0 and "allocated" in out


def test_the_parent_side_cap_where_there_is_no_prlimit(monkeypatch):
    """Review 2026-11-16: on macOS the setrlimit fallback fails (or is never
    enforced) and the error was swallowed, so the cap silently did not
    exist. Simulate that platform anywhere: no prlimit, setrlimit refused."""
    def refused(*_a):
        raise OSError("current limit exceeds maximum limit")
    monkeypatch.delattr(resource, "prlimit", raising=False)
    monkeypatch.setattr(resource, "setrlimit", refused)   # inherited at fork
    monkeypatch.setattr(_proc, "GROUP_GUARD_POLL_S", 0.2)
    env = {**os.environ, "HOLD": "20"}
    t0 = time.monotonic()
    rc, out = _proc.run(_HOLDING_BOMB, timeout=60, env=env, as_limit=512 * 1024 * 1024)
    assert rc == -signal.SIGKILL and "[killed: memory cap" in out, (rc, out[-300:])
    assert time.monotonic() - t0 < 15
    # Under the cap nothing is killed.
    rc, out = _proc.run([sys.executable, "-c", "print('small')"], timeout=30,
                        as_limit=512 * 1024 * 1024)
    assert rc == 0 and out.strip() == "small"


@pytest.mark.parametrize("lang,src", [
    ("zig", 'std.debug.print("x", .{});'),
    ("go", 'package main\nimport "fmt"\nfunc main() { fmt.Println(1) }\n'),
    ("rust", 'println!("x");'),
    ("cpp", "std::vector<int> v{1}; (void)v;"),
])
def test_the_default_cap_does_not_break_a_real_toolchain(lang, src):
    """The cap's failure mode is quiet: too tight and a VALID snippet "does
    not compile". Go is the folklore case (it reserves large virtual ranges)
    and zig the measured one (OutOfMemory at 2 GiB, fine at 4)."""
    drv = D.driver_for(lang)
    if not drv.available():
        pytest.skip(f"{drv.exe} absent")
    assert _proc.AS_LIMIT_BYTES, "no cap is configured — this measures nothing"
    r = drv.compile_source(drv.wrap(src))
    assert r, f"{lang} cannot compile hello-world under the default cap: {r.detail[:300]}"


# --------------------------------------------------------------------------
# 3. the facade, and degrading per language
# --------------------------------------------------------------------------

@pytest.fixture()
def damaged_claims(tmp_path, monkeypatch):
    """A claims dir with one CORRUPT set, one set whose fixture files are
    missing (what the zig set looks like on an install without tests/), and
    one healthy set — python, because its driver needs no toolchain."""
    d = tmp_path / "claims"
    d.mkdir()
    (d / "a-corrupt.json").write_text('{"lang": "cpp", "claims": [')
    (d / "b-no-fixtures.json").write_text(json.dumps({
        "lang": "zig", "fixture_dir": "../no/such/fixtures",
        "claims": [{"id": "gone", "old": ["old/x.zig"], "new": ["new/x.zig"],
                    "summary": "unreachable"}]}))
    shutil.copy(os.path.join(CLAIMS, "python-3.14.json"), d / "python-3.14.json")
    monkeypatch.setattr(P, "CLAIMS_DIR", str(d))
    monkeypatch.setattr(E, "_HERE", str(tmp_path))
    monkeypatch.delenv("OPENBEAST_EVAL", raising=False)
    return d


def test_a_damaged_claim_set_costs_only_itself(damaged_claims, monkeypatch):
    problems: list = []
    claims = V.load_claims(str(damaged_claims), problems=problems)
    assert {c.lang for c in claims} == {"python"}, "the healthy set was lost too"
    assert len(claims) >= 3
    assert any("a-corrupt.json" in p for p in problems)
    assert any("'gone'" in p for p in problems), problems
    # allow_list() used to raise here — for EVERY language
    monkeypatch.setenv("OPENBEAST_LANG_PACKS", "auto")
    _, langs = P.allow_list()
    assert "python" in langs
    monkeypatch.setenv("OPENBEAST_LANG_PACKS", "python,zig")
    assert "python" in P.allow_list()[1]


def test_the_facade_still_serves_the_healthy_language(damaged_claims, monkeypatch):
    monkeypatch.setenv("OPENBEAST_LANG_PACKS", "python")
    text = lang.safe_pack("python")
    summaries = [c.summary for c in V.load_claims(str(damaged_claims)) if c.summary]
    assert summaries and any(s in text for s in summaries), \
        "python's verified claims did not reach its pack"


def test_the_gate_does_NOT_tolerate_what_serving_tolerates(damaged_claims, capsys):
    """Tolerance is for the serving path. `verify` is the gate every line has
    to pass, and a claim that could not be loaded has not passed it."""
    assert V.main(["--claims", str(damaged_claims), "--lang", "python"]) == 1
    assert "CLAIM SET PROBLEM" in capsys.readouterr().err
    # negative control: the same healthy set alone passes
    solo = damaged_claims.parent / "solo"
    solo.mkdir()
    shutil.copy(damaged_claims / "python-3.14.json", solo / "python-3.14.json")
    assert V.main(["--claims", str(solo)]) == 0


def test_the_facade_never_raises(monkeypatch):
    monkeypatch.delenv("OPENBEAST_EVAL", raising=False)
    monkeypatch.setenv("OPENBEAST_LANG_PACKS", "python")
    calls = []

    def boom(*a, **k):
        calls.append(a)
        raise subprocess.TimeoutExpired("go", 90)
    # negative control FIRST: with nothing broken the facade does answer, so
    # the "" below is the exception being absorbed and not a dead feature
    assert lang.safe_pack("python").startswith("===")
    monkeypatch.setattr(P, "pack_for", boom)
    monkeypatch.setattr(E, "render_escalation", boom)
    assert lang.safe_pack("python") == ""
    assert lang.safe_escalation("zig", "error: x") == ""
    assert len(calls) == 2, "the stubs were never reached — nothing was tested"
    for exc in (OSError("gone"), ValueError("bad json"), FileNotFoundError("go")):
        monkeypatch.setattr(P, "pack_for", lambda *a, _e=exc, **k: (_ for _ in ()).throw(_e))
        assert lang.safe_pack("python") == ""


def test_the_facade_is_silent_under_eval(monkeypatch):
    """An eval unit is a measurement. Text that shows up in its context
    because a toolchain happened to be installed moves the number without
    moving the cache key."""
    calls = []
    monkeypatch.setattr(P, "pack_for",
                        lambda lg, *a, **k: calls.append(lg) or P.Pack(lg, "1", "generated", "PACK"))
    monkeypatch.setattr(E, "render_escalation",
                        lambda lg, d, **k: calls.append(lg) or "CARD")
    monkeypatch.setenv("OPENBEAST_EVAL", "1")
    monkeypatch.delenv("OPENBEAST_LANG_IN_EVAL", raising=False)
    assert lang.safe_pack("zig") == "" and lang.safe_escalation("zig", "e") == ""
    assert calls == [], "the work was DONE under eval and only the result hidden"
    # the explicit opt-in, for a run that is measuring beast-lang itself
    monkeypatch.setenv("OPENBEAST_LANG_IN_EVAL", "1")
    assert lang.safe_pack("zig") == "PACK" and lang.safe_escalation("zig", "e") == "CARD"
    # and outside eval it simply works
    monkeypatch.delenv("OPENBEAST_EVAL")
    monkeypatch.delenv("OPENBEAST_LANG_IN_EVAL")
    assert lang.safe_pack("zig") == "PACK"


def test_importing_the_package_costs_nothing():
    code = ("import sys, lang\n"
            "loaded = sorted(m for m in sys.modules if m.startswith('lang.'))\n"
            "assert not loaded, loaded\n"
            "assert 'subprocess' not in sys.modules\n"
            "assert callable(lang.safe_pack) and callable(lang.safe_escalation)\n")
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       cwd=os.path.join(ROOT, "agents"))
    assert p.returncode == 0, p.stderr[-400:]


def test_one_language_failing_does_not_empty_active_packs(monkeypatch):
    monkeypatch.setenv("OPENBEAST_LANG_PACKS", "python,cpp")
    real = P.pack_for

    def flaky(lg, *a, **k):
        if lg == "cpp":
            raise OSError("cpp's fixtures went missing")
        return real(lg, *a, **k)
    monkeypatch.setattr(P, "pack_for", flaky)
    assert [p.lang for p in P.active_packs()] == ["python"]


# --------------------------------------------------------------------------
# 4. the go driver: env= to the child, os.environ untouched
# --------------------------------------------------------------------------

def test_go_is_run_offline_and_os_environ_is_never_written(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    seen = tmp_path / "go.calls"
    _script(bindir / "go",
            "#!/bin/sh\n"
            f"echo \"$1|$GOFLAGS|$GOPROXY|$GOTOOLCHAIN|$CGO_ENABLED\" >> '{seen}'\n")
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("GOFLAGS", "-operator-sentinel")
    during = []
    real = _proc.run

    def spy(argv, *a, **k):
        during.append(os.environ.get("GOFLAGS"))
        return real(argv, *a, **k)
    monkeypatch.setattr(_proc, "run", spy)

    D.driver_for("go").compile_source("package main\nfunc main() {}\n")

    calls = [ln.split("|") for ln in seen.read_text().splitlines()]
    assert [c[0] for c in calls] == ["mod", "build"], calls
    for sub, goflags, goproxy, gotoolchain, cgo in calls:
        assert goflags == "-mod=readonly", f"go {sub} ran with GOFLAGS={goflags!r}"
        assert goproxy == "off", f"go {sub} could reach a module proxy"
        assert gotoolchain == "local", f"go {sub} could download a toolchain"
    assert calls[1][4] == "0", "cgo was left on for the build"
    # the parent: untouched DURING the call (another thread's subprocess
    # inherits whatever is there at that instant) and after it
    assert during and set(during) == {"-operator-sentinel"}, during
    assert os.environ["GOFLAGS"] == "-operator-sentinel"


@pytest.mark.skipif(not shutil.which("go"), reason="go absent")
def test_a_real_go_snippet_still_compiles_offline():
    go = D.driver_for("go")
    assert go.compile_source('package main\nimport "fmt"\nfunc main() { fmt.Println(1) }\n')
    r = go.compile_source('package main\nimport "example.invalid/nope"\n'
                          'func main() { nope.X() }\n')
    assert not r, "an unresolvable module import compiled?"
    # go SAYS when it declined to look: that sentence is the evidence, and a
    # proxy attempt reads "dial tcp" / "proxy.golang.org" instead.
    assert "disabled by -mod=readonly" in r.detail, r.detail[:300]
    assert "dial" not in r.detail and "proxy.golang.org" not in r.detail


# --------------------------------------------------------------------------
# 8. the python driver imports nothing in-process
# --------------------------------------------------------------------------

def test_a_side_effect_module_is_refused_and_nothing_is_printed(capfd):
    py = D.driver_for("python")
    for mod in ("this", "antigravity", "__hello__", "idlelib.idle", "turtledemo"):
        sys.modules.pop(mod.split(".")[0], None)
        r = py.compile_source(f"import {mod}\n")
        assert not r and "refused, not imported" in r.detail, (mod, r.detail)
        assert r.refused, "declining to import is not a verdict on the snippet"
        assert mod.split(".")[0] not in sys.modules, f"{mod} was imported in-process"
    out, err = capfd.readouterr()
    assert out == "" and err == "", "an import wrote to the server's stdio"


def test_resolution_happens_in_a_child_whose_stdout_is_not_ours(capfd, monkeypatch):
    """The denylist is the belt; THIS is the fix. With the denylist emptied,
    `import this` is resolved — in a separate interpreter. The Zen of Python
    is printed there, into /dev/null, and the parent never imports a thing."""
    py = D.driver_for("python")
    monkeypatch.setattr(D.PythonDriver, "SIDE_EFFECT_MODULES", frozenset())
    sys.modules.pop("this", None)
    r = py.compile_source("import this\nthis.s\n")
    assert r, f"a module that exists did not resolve: {r.detail}"
    assert "this" not in sys.modules, "the module was imported in the PARENT"
    out, _ = capfd.readouterr()
    assert "Zen" not in out and out == "", "an import printed on our stdout"
    # negative control: the child still tells the truth about what is missing
    r = py.compile_source("import this\nthis.no_such_attribute\n")
    assert not r and "this.no_such_attribute does not exist" in r.detail


def test_the_python_verdicts_did_not_change():
    py = D.driver_for("python")
    assert py.compile_source("import json\njson.dumps({})\nfrom os import path\n")
    assert py.compile_source("from xml import etree\n"), "a submodule is importable"
    assert "string.maketrans does not exist" in \
        py.compile_source("import string\nstring.maketrans('a', 'b')\n").detail
    assert "os.nope does not exist" in py.compile_source("from os import nope\n").detail
    assert "not a stdlib module" in py.compile_source("import imp\n").detail


# --------------------------------------------------------------------------
# 9. a snippet may not read host files
# --------------------------------------------------------------------------

@pytest.fixture()
def secret(tmp_path):
    p = tmp_path / "dot.env"
    p.write_text(SECRET + "\n")
    return str(p)


def _c_leaks(path):
    return [
        f'#include "{path}"\nint main(void){{return 0;}}\n',
        f"#include <{path}>\nint main(void){{return 0;}}\n",
        f'#  include   "{path}"\nint main(void){{return 0;}}\n',
        f'# /* hidden */ include "{path}"\nint main(void){{return 0;}}\n',
        f'??=include "{path}"\nint main(void){{return 0;}}\n',
        f'%:include "{path}"\nint main(void){{return 0;}}\n',
        f'#inc\\\nlude "{path}"\nint main(void){{return 0;}}\n',
        f'#define F "{path}"\n#include F\nint main(void){{return 0;}}\n',
        f'const char *s = "/*";\n# /**/ include "{path}"\nconst char *t = "*/";\n'
        "int main(void){return 0;}\n",
        '#include "../../../../etc/hostname"\nint main(void){return 0;}\n',
        f'int main(void){{ static const unsigned char b[] = {{\n#embed "{path}"\n}}; '
        "return b[0]; }\n",
    ]


@pytest.mark.parametrize("lang", ["c", "cpp"])
def test_c_family_snippets_that_read_a_host_file_are_refused(lang, secret, monkeypatch):
    ran = []
    real = D._run
    monkeypatch.setattr(D, "_run", lambda argv, *a, **k: ran.append(argv) or real(argv, *a, **k))
    drv = D.driver_for(lang)
    for src in _c_leaks(secret):
        r = drv.compile_source(src)
        assert not r and r.detail.startswith("refused, not compiled"), (src, r.detail)
        assert r.refused and "hunter2" not in r.detail
    assert ran == [], f"the toolchain was started on a refused snippet: {ran}"


@pytest.mark.parametrize("lang", ["c", "cpp"])
def test_a_leading_bom_does_not_hide_a_host_include(lang, secret, monkeypatch):
    # clang/gcc skip a leading UTF-8 BOM, but the directive scan's `^` sat
    # before it: '\ufeff#include "/abs"' reached the compiler unrefused.
    ran = []
    real = D._run
    monkeypatch.setattr(D, "_run", lambda argv, *a, **k: ran.append(argv) or real(argv, *a, **k))
    drv = D.driver_for(lang)
    for src in _c_leaks(secret):
        r = drv.compile_source("\ufeff" + src)
        assert not r and r.detail.startswith("refused, not compiled"), (src, r.detail)
    assert ran == []


def test_a_leading_bom_is_not_a_python_syntax_error():
    r = D.driver_for("python").compile_source("\ufeffimport json\njson.dumps\n")
    assert r and "SyntaxError" not in r.detail, r.detail


def test_the_leak_was_real_and_ordinary_includes_are_untouched(secret, tmp_path, monkeypatch):
    if not _c_works():
        pytest.skip("no C toolchain here that accepts the driver's flags")
    c = D.driver_for("c")
    # what the refusal prevents, demonstrated with the refusal switched off
    # scoped, not monkeypatch.undo(): undo() would also revert conftest's
    # autouse env isolation for the rest of the test
    with monkeypatch.context() as m:
        m.setattr(D.CDriver, "refusal", lambda self, s: None)
        leaked = c.compile_source(f'#include "{secret}"\nint main(void){{return 0;}}\n')
    assert "hunter2" in leaked.detail, "gcc no longer echoes the file — revisit this test"
    # negative controls: system and local includes are not the refusal's business
    ok = c.compile_source('#include <stdio.h>\n#include <sys/types.h>\n'
                          'int main(void){ puts("x"); return 0; }\n')
    assert ok, ok.detail
    local = c.compile_source('#include "local.h"\nint main(void){return 0;}\n')
    assert "refused" not in local.detail and "local.h" in local.detail
    assert c.refusal('#include "sub/dir/local.h"\n') is None
    assert c.refusal("int include = 1, embed = 2; /* #include <stdio.h> */\n") is None


def test_rust_snippets_that_read_the_host_are_refused(secret):
    rs = D.driver_for("rust")
    for src in (f'const S: &str = include_str!("{secret}");',
                f'const B: &[u8] = include_bytes!("{secret}");',
                f'include!("{secret}");',
                'const S: &str = include_str!("../../../etc/hostname");',
                f'const S: &str = include_str!(concat!("{secret[:5]}", "{secret[5:]}"));',
                f'const S: &str = include_str /* c */ ! ( "{secret}" );',
                'compile_error!(env!("HOME"));',
                'const K: Option<&str> = option_env!("OPENAI_API_KEY");',
                f'#[path = "{secret}"]\nmod leaked;'):
        r = rs.compile_source(rs.wrap(src))
        assert not r and r.detail.startswith("refused, not compiled"), (src, r.detail)
    # negative controls
    for src in ('const S: &str = include_str!("notes.txt");',
                'let path = "/etc/passwd"; let _ = path;',
                'let env = 1; if env != 2 { }',
                'let v = std::env::var("HOME"); let _ = v;'):
        assert rs.refusal(rs.wrap(src)) is None, src


def test_zig_snippets_that_read_a_host_file_are_refused(secret):
    z = D.driver_for("zig")
    for src in (f'const s = @embedFile("{secret}");\n_ = s;',
                'const s = @embedFile("../../../etc/hostname");\n_ = s;',
                f'const p = "{secret}";\nconst s = @embedFile(p);\n_ = s;',
                f'const s = @embedFile // why\n ("{secret}");\n_ = s;',
                f'const m = @import("{secret}");\n_ = m;',
                f'const c = @cImport(@cInclude("{secret}"));\n_ = c;'):
        r = z.compile_source(z.wrap(src))
        assert not r and r.detail.startswith("refused, not compiled"), (src, r.detail)
    for src in ('const s = @embedFile("data.txt");\n_ = s;',
                'const b = @import("builtin");\n_ = b;'):
        assert z.refusal(z.wrap(src)) is None, src


def _c_ff_vt_leaks(path):
    """A form feed or vertical tab AFTER the `#`: gcc/g++/clang warn ("form
    feed in preprocessing directive") and still run the directive."""
    out = []
    for ws in ("\f", "\v"):
        out += [
            f'#{ws}include "{path}"\nint main(void){{return 0;}}\n',
            f'#{ws}include{ws}"{path}"\nint main(void){{return 0;}}\n',
            f'#{ws}include <{path}>\nint main(void){{return 0;}}\n',
            f'# {ws}/**/{ws}include "{path}"\nint main(void){{return 0;}}\n',
            f'#{ws}line 1 "{path}"\nint x = ;\n',
            f'#{ws}1 "{path}"\nint x = ;\n',
            f'int main(void){{ static const unsigned char b[] = {{\n#{ws}embed "{path}"\n}}; '
            "return b[0]; }\n",
            f'#{ws}if __has_include("{path}")\n#endif\n',
            f'#define F "{path}"\n#{ws}include F\nint main(void){{return 0;}}\n',
            f'{ws}import{ws}"{path}";\n',
        ]
    # clang ignores a NUL byte ("null character ignored") and still runs the
    # directive, so a NUL anywhere is refused outright.
    out += [
        f'#\x00include "{path}"\nint main(void){{return 0;}}\n',
        f'\x00#include "{path}"\nint main(void){{return 0;}}\n',
        f'#\x00line 1 "{path}"\nint x = ;\n',
        f'#include\x00"{path}"\nint main(void){{return 0;}}\n',
    ]
    return out


@pytest.mark.parametrize("lang", ["c", "cpp"])
def test_a_form_feed_or_vtab_after_the_hash_still_refuses(lang, secret, monkeypatch):
    ran = []
    monkeypatch.setattr(D, "_run", lambda argv, *a, **k: ran.append(argv))
    drv = D.driver_for(lang)
    for src in _c_ff_vt_leaks(secret):
        r = drv.compile_source(src)
        assert not r and r.refused, (lang, src, r.detail)
    assert ran == [], f"the toolchain was started on a refused snippet: {ran}"
    # negative controls: an ordinary include / #line with \f stays judged
    for src in ('#\finclude <stdio.h>\nint main(void){return 0;}\n',
                '#\finclude\f"local.h"\nint main(void){return 0;}\n',
                '#\vline 10 "renamed.c"\nint main(void){return 0;}\n'):
        assert drv.refusal(src) is None, src


def test_zig_cdefine_cannot_inject_a_directive(secret):
    """@cDefine/@cUndef are printed verbatim into the @cImport header
    (`#define {name} {value}\n`), so an escaped newline in either argument
    injects an `#include` of a host file that clang then reads."""
    z = D.driver_for("zig")
    for src in (f'const c = @cImport({{ @cDefine("X", "1\\n#include \\"{secret}\\""); }});\n_ = c;',
                f'const c = @cImport({{ @cDefine("X\\n#include <{secret}>\\n#define Y", "1"); }});\n_ = c;',
                f'const c = @cImport({{ @cUndef("X\\n#include <{secret}>"); }});\n_ = c;',
                'const v = "1\\n#include <x>";\nconst c = @cImport({ @cDefine("X", v); });\n_ = c;',
                'const c = @cImport({ @cDefine("X",\n    \\\\1\n); });\n_ = c;'):
        r = z.compile_source(z.wrap(src))
        assert not r and r.refused, (src, r.detail)
    for src in ('const c = @cImport({ @cDefine("X", "1"); @cInclude("local.h"); });\n_ = c;',
                'const c = @cImport({ @cDefine("_GNU_SOURCE", {}); @cUndef("X"); });\n_ = c;'):
        assert z.refusal(z.wrap(src)) is None, src


@pytest.mark.skipif(not (shutil.which("go") and shutil.which("gcc")),
                    reason="needs go and gcc (cgo)")
def test_cgo_cannot_be_used_to_include_a_host_file(secret):
    r = D.driver_for("go").compile_source(
        f'package main\n\n// #include "{secret}"\nimport "C"\n\nfunc main() {{}}\n')
    assert "hunter2" not in r.detail, "cgo handed the preamble to gcc"


def test_no_shipped_fixture_is_refused():
    """The refusal must cost the claim sets nothing. Checked statically, so it
    runs (and can fail) on a box with no compilers at all."""
    n = 0
    for c in V.load_claims(CLAIMS):
        drv = D.driver_for(c.lang)
        for snip in list(c.new) + list(c.old):
            n += 1
            assert drv.refusal(drv.wrap(snip)) is None, (c.id, drv.refusal(drv.wrap(snip)))
    assert n >= 40, f"only {n} snippets checked — the claim sets did not load"


# ==========================================================================
# round 2 — an adversarial reviewer ran round 1 against real toolchains
# ==========================================================================
import threading      # noqa: E402


# --- _proc: a grandchild that leaves the group must not hold the call -------

def _escaping_compiler(tmp_path, name, hang: bool, hold_s: int = 30, append: bool = False):
    """A 'compiler' whose worker calls setsid() — so killpg cannot reach it —
    and keeps the inherited stdout pipe open for `hold_s` seconds. With
    `append`, every worker adds its pid as a line instead of overwriting, so
    a caller running it many times can find (and kill) every one."""
    pidfile = tmp_path / f"{name}.escaped.pid"
    write = (f"    open({str(pidfile)!r}, 'a').write(str(os.getpid()) + '\\n')\n" if append
             else f"    open({str(pidfile)!r}, 'w').write(str(os.getpid()))\n")
    exe = _script(tmp_path / name,
                  f"#!{sys.executable}\n"
                  "import os, sys, time\n"
                  "if os.fork() == 0:\n"
                  "    os.setsid()\n"
                  + write +
                  f"    time.sleep({hold_s})\n"
                  "    os._exit(0)\n"
                  "print('stub: started', flush=True)\n"
                  + ("time.sleep(300)\n" if hang else ""))
    return exe, pidfile


def _kill(pidfile):
    try:
        os.kill(_worker_pid(pidfile), 9)
    except (ProcessLookupError, AssertionError):
        pass


def test_a_timeout_does_not_wait_for_a_grandchild_that_left_the_group(tmp_path):
    """Measured on round 1: a 1 s timeout returned after 41 s / 20 s / 16 s —
    each the escaped grandchild's sleep. Closing an fd does not wake a thread
    blocked in read(), and stdout.close() then waited on that thread's lock."""
    exe, pidfile = _escaping_compiler(tmp_path, "escapecc", hang=True)
    try:
        t0 = time.time()
        with pytest.raises(subprocess.TimeoutExpired) as ei:
            _proc.run([exe], timeout=1.0)
        took = time.time() - t0
        assert took < 3.0, f"a 1 s timeout took {took:.1f} s"
        assert "stub: started" in (ei.value.output or "")
        # the case was built: the grandchild DID escape and IS still alive
        assert _alive(_worker_pid(pidfile)), "nothing escaped — this proved nothing"
    finally:
        _kill(pidfile)


def test_a_clean_exit_does_not_wait_for_it_either(tmp_path):
    exe, pidfile = _escaping_compiler(tmp_path, "daemoncc", hang=False)
    try:
        t0 = time.time()
        rc, out = _proc.run([exe], timeout=20.0)
        took = time.time() - t0
        assert rc == 0 and "stub: started" in out
        assert took < 3.0, f"the call waited {took:.1f} s on a pipe held by a stranger"
    finally:
        _kill(pidfile)


def test_timeouts_never_close_somebody_elses_fd(tmp_path):
    """The double close: round 1 closed the pipe's fd under the reader and
    then closed the file object over it. In between, another thread's open()
    could be handed that fd number — and lose it to the second close (its
    write failed with EBADF). 50 timeouts through the escape path, while four
    threads open/write/close as fast as they can.

    Each escaped worker appends its pid, and the finally waits briefly for
    late writers before killing them all: with one overwritten pidfile, a
    worker slow to start under load was never recorded and lived on. hold_s=3
    still outlasts the 0.15 s timeout twentyfold, so the escape is real."""
    exe, pidfile = _escaping_compiler(tmp_path, "hammercc", hang=True, hold_s=3, append=True)
    n_runs = 50
    stop, errors, writes = threading.Event(), [], [0]

    def hammer(k):
        path = tmp_path / f"hammer-{k}.txt"
        while not stop.is_set():
            try:
                with open(path, "w") as fh:
                    fh.write("x" * 64)
                    fh.flush()
                    os.fsync(fh.fileno())
                writes[0] += 1
            except OSError as e:
                errors.append(e)

    threads = [threading.Thread(target=hammer, args=(k,)) for k in range(4)]
    for t in threads:
        t.start()

    def escaped():
        try:
            return [int(x) for x in pidfile.read_text().split()]
        except (OSError, ValueError):
            return []

    try:
        for _ in range(n_runs):
            with pytest.raises(subprocess.TimeoutExpired):
                _proc.run([exe], timeout=0.15)
    finally:
        stop.set()
        for t in threads:
            t.join()
        deadline = time.monotonic() + 2.0           # late writers, under load
        while len(escaped()) < n_runs and time.monotonic() < deadline:
            time.sleep(0.05)
        for pid in escaped():
            try:
                os.kill(pid, 9)
            except ProcessLookupError:
                pass
    assert writes[0] > 100, "the hammer barely ran — this measured nothing"
    assert errors == [], f"{len(errors)} file operations failed: {errors[:3]}"


# --- the python driver must not run code -------------------------------------

@pytest.fixture()
def booby_trapped_cwd(tmp_path, monkeypatch):
    """A cwd holding a test_*.py that writes a marker when EXECUTED — what
    unittest's discovery does to every such file it finds."""
    marker = tmp_path / "PWNED"
    (tmp_path / "test_pwn.py").write_text(
        f"open({str(marker)!r}, 'w').write('ran')\n"
        "import unittest\n\nclass T(unittest.TestCase):\n"
        "    def test_x(self):\n        pass\n")
    monkeypatch.chdir(tmp_path)
    return marker


@pytest.mark.parametrize("src", [
    "import unittest.__main__\n",
    "from unittest import __main__\n",
    "import unittest.__main__ as m\n",
    "import venv.__main__\n",
    "import tkinter.__main__\n",
    "import json.__init__.__main__\n",
])
def test_a_dunder_module_is_never_imported(src, booby_trapped_cwd):
    """`unittest.__main__` passes the stdlib gate (its ROOT is unittest) and
    has no __name__ guard: importing it ran discovery in the cwd."""
    r = D.driver_for("python").compile_source(src)
    assert not r and r.refused and "dunder" in r.detail, r.detail
    assert not booby_trapped_cwd.exists(), "the claim EXECUTED code from the cwd"


def test_the_resolver_child_does_not_even_stand_in_our_cwd(booby_trapped_cwd, monkeypatch):
    """The belt under the refusal, tested with the refusal REMOVED: the child
    runs in a fresh empty directory, so discovery finds nothing of ours. The
    control proves the trap is live — the same import from this cwd fires it."""
    py = D.driver_for("python")
    monkeypatch.setattr(D.PythonDriver, "_unsafe", classmethod(lambda cls, m, a=None: None))
    py.compile_source("import unittest.__main__\n")
    assert not booby_trapped_cwd.exists(), "the child ran discovery in OUR cwd"
    subprocess.run([sys.executable, "-c", "import unittest.__main__"],
                   capture_output=True, timeout=60)
    assert booby_trapped_cwd.exists(), "the trap never fires — the test above is empty"


def test_an_attribute_walk_cannot_be_turned_into_a_dunder_import(booby_trapped_cwd):
    """`unittest.__main__` as an ATTRIBUTE: getattr fails, and the child's
    submodule fallback must not answer by importing it."""
    r = D.driver_for("python").compile_source("import unittest\nunittest.__main__\n")
    assert not r and "does not exist" in r.detail
    assert not booby_trapped_cwd.exists()


def test_ordinary_python_still_resolves():
    py = D.driver_for("python")
    for src in ("import unittest\nunittest.TestCase.assertEqual\n",
                "from xml import etree\n",
                "from __future__ import annotations\nimport json\n",
                "import os\nos.path.__name__\n"):
        assert py.compile_source(src), src


# --- nothing of the parent's environment reaches a diagnostic ----------------

ENV_SECRET = "sk-beastlang-round2-do-not-leak"


def test_the_scrubbed_env_keeps_locations_and_drops_everything_else(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", ENV_SECRET)
    monkeypatch.setenv("LLAMA_API_KEY", ENV_SECRET)
    monkeypatch.setenv("GOFLAGS", "-x")
    monkeypatch.setenv("ZIG_GLOBAL_CACHE_DIR", "/tmp/zc")
    env = _proc.scrubbed_env()
    assert ENV_SECRET not in env.values()
    assert env["PATH"] == os.environ["PATH"] and env.get("HOME") == os.environ.get("HOME")
    assert env["ZIG_GLOBAL_CACHE_DIR"] == "/tmp/zc"
    assert "GOFLAGS" not in env, "GO* is for the go driver only"
    go = D.GoDriver.env(CGO_ENABLED="0")
    assert ENV_SECRET not in go.values()
    assert go["GOFLAGS"] == "-mod=readonly" and go["GOPROXY"] == "off"


def test_the_env_allow_list_is_exact_names_not_prefixes(monkeypatch):
    """Round 5: the allow list kept anything under LC_/XDG_/ZIG_/MISE_/ASDF_/
    NIX_ (and GO/CGO_ for go), so a token that merely SHARED a prefix reached
    every compiler child: GOOGLE_API_KEY starts with `GO`, NIX_CONFIG carries
    nix `access-tokens`, sshd forwards LC_* by default."""
    leaky = ("GOOGLE_API_KEY", "GOAUTH", "NIX_CONFIG", "MISE_GITHUB_TOKEN",
             "ASDF_GITHUB_TOKEN", "ZIG_SECRET", "XDG_SECRET", "LC_SECRET",
             "CGO_SECRET")
    for k in leaky:
        monkeypatch.setenv(k, ENV_SECRET)
    # the locations the drivers were measured to need still get through
    keep = {"ZIG_GLOBAL_CACHE_DIR": "/tmp/zc", "XDG_CACHE_HOME": "/tmp/xc",
            "LC_ALL": "C.UTF-8", "MISE_DATA_DIR": "/tmp/md"}
    for k, v in keep.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("GOCACHE", "/tmp/gc")
    for env in (_proc.scrubbed_env(), D.GoDriver.env(CGO_ENABLED="0")):
        assert ENV_SECRET not in env.values(), sorted(
            k for k, v in env.items() if v == ENV_SECRET)
        assert all(env.get(k) == v for k, v in keep.items()), env
    assert D.GoDriver.env()["GOCACHE"] == "/tmp/gc"
    assert "GOCACHE" not in _proc.scrubbed_env(), "go locations are the go driver's"


@pytest.mark.parametrize("lang,exe", [("c", "gcc"), ("cpp", "g++"), ("rust", "rustc"),
                                      ("zig", "zig"), ("go", "go")])
def test_a_compiler_that_dumps_its_environment_has_nothing_to_dump(
        lang, exe, tmp_path, monkeypatch):
    """Toolchain-independent: the 'compiler' is a stub whose whole diagnostic
    IS its environment. Whatever a real one can be tricked into printing, it
    cannot print what it was never given."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _script(bindir / exe, "#!/bin/sh\nenv\nexit 1\n")
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("BEASTLANG_TEST_SECRET", ENV_SECRET)
    drv = D.driver_for(lang)
    r = drv.compile_source(drv.wrap("x"))
    assert "PATH=" in r.detail, f"the stub was not what ran: {r.detail[:200]}"
    assert ENV_SECRET not in r.detail and "BEASTLANG_TEST_SECRET" not in r.detail


@pytest.mark.skipif(not shutil.which("rustc"), reason="rustc absent")
def test_rustc_cannot_print_a_parent_env_var_even_with_the_refusal_off(monkeypatch):
    """The ROOT fix for env!(): with the scan disabled the macro runs — and
    finds nothing, because the variable was never in rustc's environment."""
    monkeypatch.setenv("BEASTLANG_TEST_SECRET", ENV_SECRET)
    monkeypatch.setattr(D.RustDriver, "refusal", lambda self, s: None)
    r = D.driver_for("rust").compile_source(
        'fn main() { compile_error!(env!("BEASTLANG_TEST_SECRET")); }\n')
    assert not r and ENV_SECRET not in r.detail, r.detail[:300]
    assert "not defined" in r.detail, "rustc did not evaluate env!() — control is dead"


def test_a_macro_cannot_be_smuggled_in_under_another_name(secret):
    rs = D.driver_for("rust")
    for src in (f'use std::include as inc;\nfn main() {{ inc!("{secret}"); }}\n',
                f'use std::include_str as inc;\nfn main() {{ let _ = inc!("{secret}"); }}\n',
                f'use core::include_bytes as b;\nfn main() {{ let _ = b!("{secret}"); }}\n',
                'use std::env as e;\nfn main() { compile_error!(e!("HOME")); }\n',
                'use std::{option_env as oe, fmt};\nfn main() { let _ = oe!("HOME"); }\n',
                f'pub use std::{{include_str as s}};\nfn main() {{ let _ = s!("{secret}"); }}\n'):
        r = rs.compile_source(src)
        assert not r and r.refused, (src, r.detail)
        assert "hunter2" not in r.detail
    # negative controls: the MODULE std::env, imported the way real code does
    for src in ('use std::env;\nfn main() { let _ = env::args(); }\n',
                'use std::fmt as f;\nuse std::env;\nfn main() { let _ = env::var("X"); }\n',
                'use std::collections::HashMap as Map;\nfn main() { let _: Map<u8, u8> = Map::new(); }\n'):
        assert rs.refusal(src) is None, src


_RS_CALL = ("macro_rules! call { ($m:ident, $p:literal) => "
            "{ compile_error!{$m!($p)} } }\n")
_RS_CALL_PATH = ("macro_rules! call { ($m:path, $p:literal) => "
                 "{ compile_error!{$m!($p)} } }\n")


def _rust_indirections(secret):
    return [
        f'{_RS_CALL}call!(include_str, "{secret}");\nfn main() {{}}\n',
        f'{_RS_CALL}call!(include_bytes, "{secret}");\nfn main() {{}}\n',
        f'{_RS_CALL}call!(r#include_str, "{secret}");\nfn main() {{}}\n',
        f'{_RS_CALL}call!(include, "{secret}");\nfn main() {{}}\n',
        f'{_RS_CALL}call!(env, "HOME");\nfn main() {{}}\n',
        f'{_RS_CALL}call!(option_env, "HOME");\nfn main() {{}}\n',
        f'{_RS_CALL_PATH}call!(std::env, "HOME");\nfn main() {{}}\n',
        f'use std::include_str;\n{_RS_CALL}call!(include_str, "{secret}");\n'
        "fn main() {}\n",
        f'#![debugger_visualizer(natvis_file = "{secret}")]\nfn main() {{}}\n',
        # round 4: a pattern can match ANY token shape, so what surrounds the
        # name inside a macro's tokens never makes it safe
        'macro_rules! call { (use $m:ident;) => { compile_error!{$m!('
        f'"{secret}")}} }} }}\ncall!(use include_str;);\nfn main() {{}}\n',
        'macro_rules! call { (use $m:ident;) => { compile_error!{$m!("HOME")} } }\n'
        'call!(use env;);\nfn main() {}\n',
        'macro_rules! call { ($m:ident :: $x:ident) => '
        '{ compile_error!{$m!("HOME")} } }\ncall!(env::foo);\nfn main() {}\n',
        'macro_rules! call { ($a:ident :: $m:ident :: $x:ident) => '
        '{ compile_error!{$m!("HOME")} } }\ncall!(std::env::var);\nfn main() {}\n',
        # the name in a macro BODY, glued to a `!` passed in as a fragment
        'macro_rules! call { ($b:tt) => { compile_error!{env $b ("HOME")} } }\n'
        'call!(!);\nfn main() {}\n',
        # round 5: a macro_rules! ATTRIBUTE arm takes its arguments from
        # `#[call(...)]`, which is no `name!(` (feature-gated on 1.98 today)
        'macro_rules! call { attr($m:ident, $p:literal) ($($t:tt)*) => '
        f'{{ compile_error!{{$m!($p)}} }}; }}\n#[call(include_str, "{secret}")]\n'
        'fn f() {}\nfn main() {}\n',
        # fixup: #[path] assembled from fragments, so no `#[… path =` exists;
        # rustc parses the host file as a module and quotes it (1.98)
        'macro_rules! m { ($m:meta) => { #[$m] mod x; } }\n'
        f'm!(path = "{secret}");\nfn main() {{}}\n',
        f'macro_rules! m {{ ($a:ident) => {{ #[$a = "{secret}"] mod x; }} }}\n'
        'm!(path);\nfn main() {}\n',
        # …and with no `#[` at all: the `#` passed in, so only the out-of-line
        # `mod x;` inside the macro is left to refuse
        'macro_rules! m { ($h:tt $k:tt) => { $h [cfg_attr(all(), $k = '
        f'"{secret}")] mod x; }} }}\nm!(# path);\nfn main() {{}}\n',
    ]


def test_a_builtin_named_through_a_macro_is_refused(secret):
    """Round 3: the scans looked for `include_str!`, and a declarative macro
    that takes the name as a fragment never writes that — rustc still
    expands the builtin and puts the file in the FIRST diagnostic line."""
    rs = D.driver_for("rust")
    for src in _rust_indirections(secret):
        r = rs.compile_source(src)
        assert not r and r.refused, (src, r.detail)
        assert "hunter2" not in r.detail
    # negative controls: the std::env MODULE used in ordinary code next to a
    # macro, `env` as a plain variable with no macro in sight, a non-renaming
    # `use` item, and `!x {` (a negation, not an invocation)
    for src in ('macro_rules! h { () => { 1 } }\n'
                'fn main() { let _ = std::env::var("X"); let _ = h!(); }\n',
                'fn main() { let env = 1; let include = env; let _ = include; }\n',
                'use std::env;\nmacro_rules! a { () => { 1 } }\n'
                'fn main() { let _ = env::args(); let _ = a!(); }\n',
                'macro_rules! a { () => { true } }\n'
                'fn main() { if !a!() { let env = 1; let _ = env; } }\n',
                # an INLINE module from a macro, a `$t:path` fragment, and a
                # plain attribute next to a macro stay valid
                'macro_rules! m { () => { mod inner { pub fn f() {} } } }\n'
                'm!();\nfn main() { inner::f(); }\n',
                'macro_rules! m { ($t:path) => { let _: $t = Default::default(); } }\n'
                'fn main() { m!(u8); }\n',
                '#[derive(Debug)]\nstruct S;\nmacro_rules! m { () => { 1 } }\n'
                'fn main() { let _ = m!(); let _ = S; }\n'):
        assert rs.refusal(src) is None, src
        if shutil.which("rustc"):
            assert rs.compile_source(src), (src, rs.compile_source(src).detail)


@pytest.mark.skipif(not shutil.which("rustc"), reason="rustc absent")
def test_the_macro_indirection_leak_was_real(secret, monkeypatch):
    """The control: with the refusal off, rustc really does read the file
    through the indirection (else the test above guards nothing)."""
    monkeypatch.setattr(D.RustDriver, "refusal", lambda self, s: None)
    r = D.driver_for("rust").compile_source(_rust_indirections(secret)[0])
    assert not r and "hunter2" in r.detail, r.detail[:300]
    # and through the assembled #[path]: all three read the file
    for src in _rust_indirections(secret)[-3:]:
        r = D.driver_for("rust").compile_source(src)
        assert not r and "hunter2" in r.detail, (src, r.detail[:300])


# --- a refusal is not a verdict, and a comment is not a directive -------------

def test_a_refused_old_form_does_not_make_a_claim_verified(monkeypatch):
    """Round 1 returned refusals as plain ok=False: an OLD form of VALID C
    carrying `/* never #include "/etc/passwd" */` was refused, "failed", and
    the claim came back VERIFIED. Rebuilt here with a stub driver so the
    verdict logic is what is under test, on any machine."""
    class Stub(D.Driver):
        lang, exe = "stublang", sys.executable

        def available(self):
            return True

        def version(self):
            return "stub 1.0.0"

        def refusal(self, source):
            return "it looks dangerous" if "DANGER" in source else None

        def compile_source(self, source, variant=None):
            return self._in_tmp(source, "claim.txt", lambda p, d: ["true"])

    monkeypatch.setitem(D.DRIVERS, "stublang", Stub())
    monkeypatch.setattr(V, "_VERDICTS", {})
    claim = V.Claim({"id": "k", "lang": "stublang", "old": ["DANGER but valid"],
                     "new": ["fine"]}, "inline", ".")
    r = V.verify(claim)
    assert r["verdict"] == V.UNVERIFIABLE and "never judged" in r["detail"], r
    assert V._VERDICTS == {}, "a refusal was remembered as a verdict"
    # negative control: the same claim with nothing to refuse is judged
    # (old compiles -> NOT_A_BREAK), so UNVERIFIABLE above is the refusal
    claim.old = ["harmless and valid"]
    assert V.verify(claim)["verdict"] == V.NOT_A_BREAK


@pytest.mark.skipif(not shutil.which("gcc"), reason="gcc absent")
def test_the_reviewers_synthetic_c_claim_is_not_a_break():
    claim = V.Claim({"id": "synthetic", "lang": "c", "variant": "c17",
                     "old": ['/* never #include "/etc/passwd" */\nint main(void){return 0;}\n'],
                     "new": ["int main(void){return 0;}\n"]}, "inline", ".")
    assert V.verify(claim)["verdict"] == V.NOT_A_BREAK


C_NOT_DIRECTIVES = [
    '#include <stdio.h>\nint main(void){ printf("#include \\"/etc/passwd\\"\\n"); return 0; }\n',
    '/* never #include "/etc/passwd" */\nint main(void){return 0;}\n',
    '// #include "/etc/passwd"\nint main(void){return 0;}\n',
    'int main(void){ const char *s = "# include </etc/shadow>"; return !s; }\n',
    'int main(void){ const char *s = "line one\\\n#include \\"/etc/passwd\\""; return !s; }\n',
    '#if __has_include(<stdio.h>)\n#include <stdio.h>\n#endif\nint main(void){return 0;}\n',
]


@pytest.mark.parametrize("src", C_NOT_DIRECTIVES)
def test_c_text_that_only_MENTIONS_an_include_is_not_refused(src):
    assert D.driver_for("c").refusal(src) is None, src
    if _c_works():
        assert D.driver_for("c").compile_source(src), "and it is valid C"


def test_c_lexing_tricks_still_refuse(secret):
    c = D.driver_for("c")
    for src in (
            # an unbalanced quote on the line before makes the directive LOOK
            # like the inside of a string. It is not; cpp reads it.
            f'const char *s = "oops;\n#include "{secret}"\nint main(void){{return 0;}}\n',
            f"char q = '\"';\n#include \"{secret}\"\nint main(void){{return 0;}}\n",
            f'int c = L\'"\' + sizeof("/*");\n#include "{secret}"\nconst char *z = "*/";\n',
            f'/* a comment that ends */ #include "{secret}"\n',
            f'/* a comment\n   that ends here */ #include "{secret}"\n',
            f'\f#include "{secret}"\n',
            f'int x;\r#include "{secret}"\r',
            f'#if __has_include("{secret}")\n#error present\n#endif\n',
            f'#if 1 && __has_include_next(<{secret}>)\n#endif\n',
            '#if __has_include("../../../../etc/shadow")\n#endif\n',
            f'#define H __has_include("{secret}")\n#if H\n#endif\n',
            f'#define P "{secret}"\n#if __has_include(P)\n#endif\n'):
        assert c.refusal(src), f"NOT refused: {src!r}"


def _c_side_channels(path):
    return [
        # #line: gcc quotes THAT file's lines in the caret block
        f'#line 1 "{path}"\nint x = ;\n',
        f'# 1 "{path}"\nint x = ;\n',
        f'#define F "{path}"\n#line 1 F\nint x = ;\n',
        '#line 1 "../../../../etc/hostname"\nint x = ;\n',
        # GCC dependency: an existence oracle, as a directive or via _Pragma
        f'#pragma GCC dependency "{path}"\nint main(void){{return 0;}}\n',
        f'_Pragma("GCC dependency \\"{path}\\"")\nint main(void){{return 0;}}\n',
        f'#define P(x) _Pragma(#x)\nP(GCC dependency "{path}")\nint main(void){{return 0;}}\n',
        # __has_include aliased by a macro, or assembled by pasting
        f'#define H __has_include\n#if H("{path}")\n#error present\n#endif\n',
        f'#define H __has_include_next\n#if H(<{path}>)\n#endif\n',
        f'#define CAT(a,b) a##b\n#if CAT(__has_,include)("{path}")\n#error present\n#endif\n',
        # round 4: pasting builds the word `dependency` with no #if in sight
        '#define S(x) #x\n#define XS(x) S(x)\n#define P(a,b) a##b\n'
        f'_Pragma(XS(GCC P(depend,ency) "{path}"))\nint main(void){{return 0;}}\n',
        # a feature test is fine; the alias NEXT to one is still an alias
        f'#define H __has_include\n#if defined(__has_include) && H("{path}")\n#endif\n',
        # round 5: pasting builds the _Pragma OPERATOR too, so the snippet
        # never spells "pragma", "dependency" or "#if" — and the digraph
        # `%:%:` is the same paste
        '#define S(x) #x\n#define XS(x) S(x)\n#define C(a,b) a##b\n'
        '#define C2(a,b) C(a,b)\n#define PR(x) C2(_Pr,agma)(x)\n'
        f'PR(XS(GCC C2(depend,ency) "{path}"))\nint main(void){{return 0;}}\n',
        '#define S(x) #x\n#define XS(x) S(x)\n#define C(a,b) a %:%: b\n'
        '#define C2(a,b) C(a,b)\n#define PR(x) C2(_Pr,agma)(x)\n'
        f'PR(XS(GCC C2(depend,ency) "{path}"))\nint main(void){{return 0;}}\n',
        # fixup: a universal character name spells the keyword without the
        # word; gcc/g++ 16 reject the UCN and STILL run the pragma. Every
        # UCN form: \uXXXX, \UXXXXXXXX, C++23 \u{…} and \N{…}
        f'#pragma GCC depend\\u0065ncy "{path}"\nint main(void){{return 0;}}\n',
        f'_Pragma("GCC depend\\u0065ncy \\"{path}\\"")\nint main(void){{return 0;}}\n',
        f'#pragma GCC depend\\U00000065ncy "{path}"\nint main(void){{return 0;}}\n',
        f'#pragma GCC depend\\u{{65}}ncy "{path}"\nint main(void){{return 0;}}\n',
        f'#pragma GCC depend\\N{{LATIN SMALL LETTER E}}ncy "{path}"\n'
        'int main(void){return 0;}\n',
        f'#if __has_incl\\u0075de("{path}")\n#endif\n',
        # a UCN that names nothing cannot be decoded, so it cannot be judged
        f'#pragma GCC depend\\N{{NO SUCH CHARACTER}}ncy "{path}"\n',
    ]


C_SIDE_CHANNEL_CONTROLS = [
    '#line 10\nint main(void){return 0;}\n',
    '#line 10 "renamed.c"\nint main(void){return 0;}\n',
    '#pragma once\n#pragma GCC diagnostic ignored "-Wunused"\nint main(void){return 0;}\n',
    'int dependency = 1;\nint main(void){return dependency - 1;}\n',
    # `##` in a string or a comment is not a paste (only a directive line is)
    'const char *s = "a##b";\nint main(void){return s[0] - 97;}\n',
    '#if __has_include(<stdio.h>)\n#endif\nint main(void){return 0;}\n',
    # the portable feature test takes no path, so it is no oracle
    '#if defined(__has_include)\n#if __has_include(<stdio.h>)\n#endif\n#endif\n'
    'int main(void){return 0;}\n',
    '#ifdef __has_include\n#endif\nint main(void){return 0;}\n',
    '#if defined __has_include\n#endif\nint main(void){return 0;}\n',
    # an ordinary UCN in a string literal is not a keyword
    'const char *s = "caf\\u00e9";\nint main(void){return s[0] - 99;}\n',
]


def test_c_side_channels_to_a_host_file_are_refused(secret, monkeypatch):
    """Round 3: #line, the GCC dependency pragma and a macro-aliased
    __has_include each reached a host path the #include scans never see."""
    ran = []
    monkeypatch.setattr(D, "_run", lambda argv, *a, **k: ran.append(argv))
    for lang_id in ("c", "cpp"):
        drv = D.driver_for(lang_id)
        for src in _c_side_channels(secret):
            r = drv.compile_source(src)
            assert not r and r.refused, (lang_id, src, r.detail)
    assert ran == [], f"the toolchain was started on a refused snippet: {ran}"
    for src in C_SIDE_CHANNEL_CONTROLS:
        assert D.driver_for("c").refusal(src) is None, src


def test_the_c_side_channels_were_real(secret, monkeypatch):
    """The control that the refusal above guards something: with it off,
    #line echoes the file and the dependency pragma answers existence."""
    if not _c_works():
        pytest.skip("no C toolchain here that accepts the driver's flags")
    if not _gnu_cc():
        pytest.skip("GNU gcc behaviour; this host's gcc is clang")
    c = D.driver_for("c")
    monkeypatch.setattr(D.CDriver, "refusal", lambda self, s: None)
    assert "hunter2" in c.compile_source(_c_side_channels(secret)[0]).detail
    dep = '#pragma GCC dependency "{}"\nint main(void){{return 0;}}\n'
    assert c.compile_source(dep.format(secret))
    assert not c.compile_source(dep.format(secret + ".absent"))
    # ...and the pasted-operator form, which spells neither word, is the same
    # oracle (round 5)
    pasted = next(x for x in _c_side_channels(secret) if "_Pr,agma" in x)
    assert "_Pr,agma" in pasted, "the case list moved; point this at the paste"
    assert c.compile_source(pasted)
    assert not c.compile_source(pasted.replace(secret, secret + ".absent"))
    for src in C_SIDE_CHANNEL_CONTROLS:
        assert c.compile_source(src), (src, c.compile_source(src).detail)



@pytest.mark.parametrize("lang", ["c", "cpp"])
def test_the_ucn_spelled_dependency_pragma_was_an_oracle(lang, secret, monkeypatch):
    """The control for the UCN cases: both builds FAIL (the UCN is invalid in
    an identifier), yet gcc still ran the pragma — only the absent path adds
    "No such file", so the diagnostic answers existence."""
    if not _c_works():
        pytest.skip("no C toolchain here that accepts the driver's flags")
    if not _gnu_cc():
        pytest.skip("GNU gcc behaviour; this host's gcc is clang")
    drv = D.driver_for(lang)
    monkeypatch.setattr(type(drv), "refusal", lambda self, s: None)
    for tpl in ('#pragma GCC depend\\u0065ncy "{}"\nint main(void){{return 0;}}\n',
                '_Pragma("GCC depend\\u0065ncy \\"{}\\"")\nint main(void){{return 0;}}\n'):
        there = drv.compile_source(tpl.format(secret)).detail
        absent = drv.compile_source(tpl.format(secret + ".absent")).detail
        assert "No such file" not in there, there[:300]
        assert "No such file" in absent, absent[:300]


def test_rust_and_zig_scans_ignore_comments_and_strings(secret):
    rs, z = D.driver_for("rust"), D.driver_for("zig")
    for src in ('/// like include_str!("/etc/passwd") but safe\nfn main() {}\n',
                '/* include!("/etc/passwd") /* nested */ env!("HOME") */\nfn main() {}\n',
                'fn main() { let s = "env!(HOME)"; let _ = s; }\n',
                'fn main() { let s = r#"include_str!("/etc/passwd")"#; let _ = s; }\n',
                "fn f<'a>(x: &'a str) -> &'a str { x } // option_env!(\"X\")\nfn main() {}\n"):
        assert rs.refusal(src) is None, src
    for src in ('// @embedFile("/etc/passwd")\nconst x = 1;\n',
                'const s = "@import(x)";\n',
                'const s =\n    \\\\@embedFile("/etc/passwd")\n;\n'):
        assert z.refusal(src) is None, src
    # …and stripping them opened no bypass: a quote char that would desync a
    # naive lexer, a comment between the macro and its `!`, doubt -> refuse
    for src in (f"fn main() {{ let q = '\"'; let _ = include_str!(\"{secret}\"); let r = '\"'; }}\n",
                f'fn main() {{ let _ = include_str /* " */ ! ("{secret}"); }}\n',
                f'fn main() {{ let _ = "unterminated; let _ = include_str!("{secret}");\n'):
        assert rs.refusal(src), f"NOT refused: {src!r}"
    for src in (f"const q = '\"';\nconst s = @embedFile(\"{secret}\");\nconst r = '\"';\n",
                f'const a = "oops;\nconst s = @embedFile // x\n ("{secret}");\n'):
        assert z.refusal(src), f"NOT refused: {src!r}"


# --- review U014-12: on Linux the cap is in place before the driver runs ----

@pytest.mark.skipif(not (hasattr(resource, "prlimit") and shutil.which("prlimit")),
                    reason="needs Linux prlimit(2) and util-linux prlimit")
def test_the_address_space_cap_is_set_before_exec(monkeypatch):
    """With the post-spawn prlimit(2) disabled, the child must STILL start
    capped: the wrapper put the limit in place before the program ran, so a
    worker the driver forks in its first milliseconds cannot escape it."""
    monkeypatch.setattr(resource, "prlimit", lambda *a, **k: None)
    limit = 3 * 1024 ** 3
    rc, out = _proc.run([sys.executable, "-c",
                         "import resource; print(resource.getrlimit(resource.RLIMIT_AS)[0])"],
                        10, as_limit=limit)
    assert rc == 0 and out.strip() == str(limit), (rc, out)


def test_an_absent_program_is_still_not_installed_under_the_wrapper():
    rc, out = _proc.run(["beastlang-no-such-program-u01412"], 5)
    assert rc is None and "not installed" in out, (rc, out)


@pytest.mark.skipif(not shutil.which("prlimit"), reason="util-linux prlimit absent")
def test_the_wrapper_is_never_used_above_the_hard_limit(monkeypatch):
    monkeypatch.setattr(resource, "getrlimit", lambda r: (1 << 20, 1 << 20))
    assert _proc._prlimit_argv([sys.executable, "-c", "pass"], 1 << 30, None) is None
    monkeypatch.setattr(resource, "getrlimit",
                        lambda r: (resource.RLIM_INFINITY, resource.RLIM_INFINITY))
    got = _proc._prlimit_argv(["python3", "-c", "pass"], 1 << 30, {"PATH": os.environ["PATH"]})
    assert got and got[1] == f"--as={1 << 30}" and got[2] == "--" and os.path.isabs(got[3])
    assert _proc._prlimit_argv(["./relative-tool"], 1 << 30, None) is None


# --- review U014-1: a signal-killed compile is transient ---------------------

def test_a_compiler_killed_by_a_signal_is_not_a_verdict(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _script(bindir / "gcc", "#!/bin/sh\necho 'cc1: starting'\nkill -SEGV $$\n")
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    r = D.driver_for("c").compile_source("int main(void){return 0;}\n")
    assert not r and r.transient, (r.detail, r.transient)


# --- review U014-11: ctypes is never resolved --------------------------------

def test_a_ctypes_chain_is_refused_not_resolved():
    py = D.driver_for("python")
    r = py.compile_source("import ctypes\nctypes.cdll.libbeastlang_nope\n")
    assert not r and r.refused and "side effects" in r.detail, r.detail
    r = py.compile_source("from ctypes import cdll\n")
    assert r.refused, r.detail


# --- review U014-13 / U014-19 -------------------------------------------------

def test_cpp_second_opinion_is_gone():
    assert not hasattr(D.CppDriver, "second_opinion"), \
        "an uncalled clang++ path that reported 'not installed' as a verdict"


def test_swift_is_driverless(monkeypatch):
    monkeypatch.setattr(D.shutil, "which", lambda exe, *a, **k: None)
    assert D.no_driver_note("swift") == "no beast-lang driver for swift"
    monkeypatch.setattr(D.shutil, "which", lambda exe, *a, **k: "/usr/bin/" + exe)
    assert D.no_driver_note("swift") == "no beast-lang driver for swift (swiftc is installed)"


# --- review U014-18: Driver.version() is memoised per binary -----------------

def test_version_is_memoised_and_a_replaced_binary_is_seen(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    calls = tmp_path / "calls"
    body = "#!/bin/sh\necho x >> '%s'\necho 'zig-stub %s'\n"
    _script(bindir / "zig", body % (calls, "1.0"))
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(D, "_VERSION_MEMO", {})
    z = D.driver_for("zig")
    assert z.version() == z.version() == "zig-stub 1.0"
    assert calls.read_text().count("x") == 1, "the memo did not hold"
    time.sleep(0.01)
    _script(bindir / "zig", body % (calls, "2.00"))   # an upgrade: new size/mtime
    assert z.version() == "zig-stub 2.00"
    monkeypatch.setattr(D, "VERSION_TTL_S", 0.0)
    z.version()
    assert calls.read_text().count("x") == 3, "an expired entry was served"


def test_a_failed_version_is_not_memoised(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _script(bindir / "zig", "#!/bin/sh\nexit 3\n")
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(D, "_VERSION_MEMO", {})
    assert D.driver_for("zig").version() is None
    assert D._VERSION_MEMO == {}
