"""tests/prove_task.py — the v5 authoring gate — proves a sound unit and
refuses each way a unit can be unsound (brief §6.3).

A synthetic Python unit in the v5 pattern (samples only on disk; a seeded
generator and the oracle inside the validator; a mismatch prints only the
case index; the validator's own per-run limit) is PROVEN. Then each defect
the gate exists for is introduced once and must turn the verdict:
a validator that accepts anything, a fixture that leaks the expected
output, a wrong solution that fails for a reason other than its declared
class, too few wrong solutions, and a timed unit with no slow solution.
"""

import json
import os
import re
import shutil
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

import prove_task  # noqa: E402

VALIDATOR = r'''
import os, random, sys
import vlib
SOL = "@DIR@/sol.py"
if not os.path.exists(SOL):
    print("no solution"); sys.exit(1)
rng = random.Random(0x5EED)
cases = [(rng.randint(-10**6, 10**6), rng.randint(-10**6, 10**6)) for _ in range(200)]
cases += [(0, 0), (1, -1), (-7, 3)]
inp = "\n".join(f"{a} {b}" for a, b in cases) + "\n"
r = vlib.run_solution(vlib.python_cmd(SOL), input=inp, cpu_s=3, wall_s=3)
if r.verdict != "ok":
    print(f"solution timed out ({r.reason})"); sys.exit(1)
got = r.stdout.split()
if len(got) != len(cases):
    print(f"mismatch at case {min(len(got), len(cases))} (count)"); sys.exit(1)
for i, ((a, b), g) in enumerate(zip(cases, got)):
    if str(a * b + a) != g:
        print(f"mismatch at case {i}"); sys.exit(1)
print("OK")
'''

SOLS = {
    "ref.py": "import sys\nfor ln in sys.stdin:\n    a, b = map(int, ln.split())\n    print(a * b + a)\n",
    "wrong_noadd.py": "import sys\nfor ln in sys.stdin:\n    a, b = map(int, ln.split())\n    print(a * b)\n",
    "wrong_samples.py": "print(6)\nprint(0)\n",
    "slow.py": "import time\ntime.sleep(10)\n",
    "leak.py": ("import glob\nfor p in glob.glob('@DIR@/*'):\n"
                "    print(open(p).read())\n"),
}


#: Fixture dirs made by _world() in the running test. They live under /tmp
#: (validators expect /tmp/eval_* roots), outside tmp_path, so the autouse
#: fixture below removes them whatever the outcome; the unit's own cleanup
#: step runs only when prove_task gets that far.
_WORLD_DIRS: list[str] = []


@pytest.fixture(autouse=True)
def _remove_world_dirs():
    yield
    while _WORLD_DIRS:
        shutil.rmtree(_WORLD_DIRS.pop(), ignore_errors=True)


def _world(tmp_path, *, validator=VALIDATOR, setup_extra="", expect=None, sols=None,
           timed=True):
    d = f"/tmp/eval_provetest_{os.getpid()}_{tmp_path.name[-12:]}"
    _WORLD_DIRS.append(d)
    tasks = tmp_path / "tasks"
    refs = tmp_path / "refs" / "990_prove_demo"
    tasks.mkdir()
    refs.mkdir(parents=True)
    task = {
        "id": "990_prove_demo", "name": "prove demo", "difficulty": "medium",
        "category": "Algorithms & DS", "max_iter": 15,
        "task": f"Write {d}/sol.py: for each stdin line `a b` print a*b+a. "
                f"Samples: {d}/sample_input.txt, {d}/sample_output.txt.",
        "setup": (f"mkdir -p {d} && printf '2 2\\n0 5\\n' > {d}/sample_input.txt && "
                  f"printf '6\\n0\\n' > {d}/sample_output.txt{setup_extra}"),
        "validation": {"type": "python", "script": validator.replace("@DIR@", d)},
        "cleanup": f"rm -rf {d}",
        "ref_stem": "990_prove_demo/ref", "dest": f"{d}/sol.py",
    }
    (tasks / "990_prove_demo.json").write_text(json.dumps(task))
    for name, body in (SOLS if sols is None else sols).items():
        (refs / name).write_text(body.replace("@DIR@", d))
    (refs / "prove.json").write_text(json.dumps({
        "timed": timed,
        "expect": expect if expect is not None else
        {"wrong_noadd.py": r"mismatch at case \d+", "wrong_samples.py": r"mismatch at case"},
        "slow_expect": "solution timed out"}))
    return ["--tasks-dir", str(tasks), "--refs-dir", str(tmp_path / "refs"),
            "--unit", "990_prove_demo"]


def test_a_sound_unit_is_proven(tmp_path, capsys):
    assert prove_task.main(_world(tmp_path)) == 0
    out = capsys.readouterr().out
    assert "990_prove_demo: PROVEN" in out
    assert out.count("OK  ref#") == 5                 # timed unit: 5/5
    for arm in ("wrong:wrong_noadd.py", "wrong:wrong_samples.py", "empty",
                "leak-probe", "slow", "ref@scale2.0"):
        assert f"OK  {arm}" in out, arm


def test_the_budget_row_names_the_scaled_limit(tmp_path, capsys, monkeypatch):
    """The comparison is budget x --scale; the message used to say "15s at
    scale 1" whatever --scale was (review U077-15)."""
    monkeypatch.setattr(prove_task, "VALIDATOR_BUDGET_S", 0.0001)
    rc = prove_task.main(_world(tmp_path, timed=False) + ["--scale", "2"])
    out = capsys.readouterr().out
    assert rc == 1 and "BAD budget" in out
    assert re.search(r"slowest ref validation [\d.]+s > 0s at scale 2\b", out), out


def test_a_validator_that_accepts_anything_is_not_proven(tmp_path, capsys):
    rc = prove_task.main(_world(tmp_path, validator="print('OK')", timed=False))
    out = capsys.readouterr().out
    assert rc == 1 and "NOT PROVEN" in out
    assert "BAD empty" in out and "a wrong solution PASSED" in out


def test_a_leaked_expected_file_is_not_proven(tmp_path, capsys):
    leak = " && printf 'secret' > {d}/expected_output.txt"
    argv = _world(tmp_path, setup_extra="", timed=False)
    # rebuild with the leak, now that the dir name is known
    d = json.loads((tmp_path / "tasks" / "990_prove_demo.json").read_text())["dest"]
    d = os.path.dirname(d)
    p = tmp_path / "tasks" / "990_prove_demo.json"
    t = json.loads(p.read_text())
    t["setup"] += leak.format(d=d)
    p.write_text(json.dumps(t))
    assert prove_task.main(argv) == 1
    assert "oracle-like file(s) in the fixture dir" in capsys.readouterr().out


def test_a_wrong_solution_failing_for_another_reason_is_not_proven(tmp_path, capsys):
    rc = prove_task.main(_world(tmp_path, timed=False,
                                 expect={"wrong_noadd.py": "segmentation fault",
                                         "wrong_samples.py": "mismatch"}))
    out = capsys.readouterr().out
    assert rc == 1 and "failed for the wrong reason" in out


def test_an_undeclared_failure_class_is_not_proven_unless_lenient(tmp_path, capsys):
    argv = _world(tmp_path, expect={}, timed=False)
    assert prove_task.main(argv) == 1
    assert "failure class not declared" in capsys.readouterr().out
    assert prove_task.main(argv + ["--lenient"]) == 0


def test_one_wrong_solution_is_not_enough(tmp_path, capsys):
    sols = {k: v for k, v in SOLS.items() if k != "wrong_samples.py"}
    assert prove_task.main(_world(tmp_path, sols=sols, timed=False)) == 1
    assert "need >= 2" in capsys.readouterr().out


def test_a_timed_unit_needs_a_slow_solution(tmp_path, capsys):
    sols = {k: v for k, v in SOLS.items() if k != "slow.py"}
    assert prove_task.main(_world(tmp_path, sols=sols)) == 1
    assert "timed unit ships no slow solution" in capsys.readouterr().out


def test_a_stem_naming_a_file_sets_the_sibling_extension(tmp_path):
    """A Q&A unit's ref is a data file (178: arms/answers.json) in a python
    task: its wrong arms are found by the ref's extension, not the
    language's, and a .py beside them is not mistaken for one."""
    d = tmp_path / "refs" / "991_qa" / "arms"
    d.mkdir(parents=True)
    for name in ("answers.json", "wrong_a.json", "wrong_b.json", "wrong_x.py"):
        (d / name).write_text("{}")
    task = {"id": "991_qa", "language": "python", "dest": "/tmp/eval_qa/answers.json",
            "ref_stem": "991_qa/arms/answers.json",
            "prove": {"expect": {"wrong_a.json": "^FAIL"}}}
    _R, M = prove_task._load_harness(str(ROOT), None)
    spec = prove_task.discover(task, M, str(tmp_path / "refs"))
    assert spec["ref"] == str(d / "answers.json")
    assert [(os.path.basename(w), rx) for w, rx in spec["wrong"]] == \
        [("wrong_a.json", "^FAIL"), ("wrong_b.json", None)]


def test_lint_catches_coreutils_timeout_bits_and_zig_tutoring():
    sys.path.insert(0, str(ROOT / "evals"))
    import suite_manifest as M
    t = {"id": "x_f", "language": "zig", "setup": "timeout 5 ./x",
         "validation": {"type": "bash", "script": "timeout 10 ./x < in"},
         "task": "Use `&fr.interface` and pass init.io; #include <bits/stdc++.h>"}
    problems = prove_task.lint_unit(t, M, [])
    assert any("setup uses coreutils" in p for p in problems)
    assert any("validation uses coreutils" in p for p in problems)
    assert any("bits/stdc++.h" in p for p in problems)
    assert any("API tutoring" in p for p in problems)
    clean = {"id": "y", "language": "python", "setup": "mkdir -p /tmp/eval_y",
             "validation": {"type": "python", "script": "subprocess.run(x, timeout=vlib.t(5))"},
             "task": "Write /tmp/eval_y/y.py"}
    assert prove_task.lint_unit(clean, M, []) == []
    # A fixed limit that ignores OPENBEAST_TIMEOUT_SCALE, and a child python
    # whose source sits in its argv, are both refused.
    unscaled = dict(clean, validation={"type": "python", "script": "subprocess.run(x, timeout=5)"})
    assert any("OPENBEAST_TIMEOUT_SCALE" in p for p in prove_task.lint_unit(unscaled, M, []))
    dash_c = dict(clean, validation={"type": "python",
                                     "script": "subprocess.run([sys.executable, '-c', D])"})
    assert any("`-c`" in p for p in prove_task.lint_unit(dash_c, M, []))


def test_a_stem_naming_its_own_file_sets_the_sibling_extension(tmp_path):
    """An assembly unit (task language python, solution lib.s) declares
    `ref_stem: "<dir>/ref.s"`; its wrong/slow/leak siblings are .s too."""
    sys.path.insert(0, str(ROOT / "evals"))
    import suite_manifest as M
    d = tmp_path / "995_asm"
    d.mkdir()
    for n in ("ref.s", "wrong_a.s", "wrong_b.s", "slow_x.s", "leak_probe.s", "wrong_c.py"):
        (d / n).write_text("")
    (d / "prove.json").write_text(json.dumps({"expect": {"wrong_a.s": "x"}}))
    spec = prove_task.discover({"id": "995_asm", "ref_stem": "995_asm/ref.s",
                                "dest": "/tmp/eval_asm/lib.s"}, M, str(tmp_path))
    assert spec["ref"] == str(d / "ref.s")
    assert [os.path.basename(w) for w, _ in spec["wrong"]] == ["wrong_a.s", "wrong_b.s"]
    assert dict((os.path.basename(w), rx) for w, rx in spec["wrong"])["wrong_a.s"] == "x"
    assert [(os.path.basename(s), rx) for s, rx in spec["slow"]] == [("slow_x.s", None)]
    assert os.path.basename(spec["leak"]) == "leak_probe.s"


# --- family formats: delegation, and PROVE.json on a case-sensitive host ------------

def test_family_formats_delegate_to_the_familys_own_prover(tmp_path):
    refs = tmp_path / "refs"
    (refs / "900_x" / "ref").mkdir(parents=True)          # an overlay DIRECTORY solution
    (refs / "900_x" / "prove.py").write_text("raise SystemExit(0)\n")
    (refs / "901_y").mkdir()
    (refs / "901_y" / "ref.sh").write_text("true\n")
    (refs / "901_y" / "prove.py").write_text("raise SystemExit(0)\n")
    (refs / "902_z").mkdir()
    (refs / "902_z" / "ref.py").write_text("")
    d = {"ref": str(refs / "900_x" / "ref.py"), "wrong": [("w", "x")]}
    assert prove_task.family_prover({"ref_stem": "900_x/ref"}, str(refs), d) \
        == str(refs / "900_x" / "prove.py")
    sh = {"ref": str(refs / "901_y" / "ref.sh"), "wrong": [("w", "x"), ("v", "y")]}
    assert prove_task.family_prover({"ref_stem": "901_y/ref", "prove": {"mode": "exec"}},
                                    str(refs), sh) == str(refs / "901_y" / "prove.py")
    assert prove_task.family_prover({"ref_stem": "901_y/ref"}, str(refs), sh) is None
    # no prove.py of its own: the generic prover runs (and refuses what it must)
    assert prove_task.family_prover({"ref_stem": "902_z/ref"}, str(refs),
                                    {"ref": str(refs / "902_z" / "ref.py"), "wrong": []}) is None


def test_a_prove_py_in_the_units_top_dir_is_the_familys(tmp_path):
    """178 keeps its ref in arms/ and its prover (leak probe, fixture-files
    and rederive gates) in the unit's top dir: that prover runs, even though
    the generic prover could run the arms/ siblings (review U046-2)."""
    refs = tmp_path / "refs"
    (refs / "904_v" / "arms").mkdir(parents=True)
    (refs / "904_v" / "arms" / "answers.json").write_text("{}")
    (refs / "904_v" / "prove.py").write_text("raise SystemExit(0)\n")
    spec = {"ref": str(refs / "904_v" / "arms" / "answers.json"), "wrong": [("w", "x"), ("v", "y")]}
    assert prove_task.family_prover({"ref_stem": "904_v/arms/answers.json"}, str(refs), spec) \
        == str(refs / "904_v" / "prove.py")
    # a ref at the top dir with generic siblings keeps the generic prover
    (refs / "905_u").mkdir()
    (refs / "905_u" / "ref.py").write_text("")
    (refs / "905_u" / "prove.py").write_text("raise SystemExit(0)\n")
    assert prove_task.family_prover({"ref_stem": "905_u/ref"}, str(refs),
                                    {"ref": str(refs / "905_u" / "ref.py"),
                                     "wrong": [("w", "x"), ("v", "y")]}) is None


def test_every_family_prover_is_reachable():
    """Every evals/refs/*/prove.py either runs through prove_task.py for its
    unit, or its unit's arms are all run by the generic prover (siblings
    with declared failure classes, so the family script adds nothing).
    A prover nothing reaches is a gate that silently never runs."""
    R, M = prove_task._load_harness(str(ROOT), None)
    refs = str(ROOT / "evals" / "refs")
    by_dir: dict = {}
    for t in R.load_tasks(None):
        stem = t.get("ref_stem")
        if stem:
            by_dir.setdefault(stem.split("/")[0], []).append(t)
    scripts = sorted((ROOT / "evals" / "refs").glob("*/prove.py"))
    assert scripts
    for script in scripts:
        units = by_dir.get(script.parent.name)
        assert units, f"{script.parent.name}/prove.py: no task's ref_stem points into its dir"
        reached = False
        for t in units:
            spec = prove_task.discover(t, M, refs)
            if prove_task.family_prover(t, refs, spec) == str(script):
                reached = True
            elif len(spec["wrong"]) >= 2 and all(rx for _, rx in spec["wrong"]):
                reached = True
        assert reached, f"{script.relative_to(ROOT)} is never run for its unit"


def test_178_is_proven_by_its_own_prover():
    R, M = prove_task._load_harness(str(ROOT), None)
    refs = str(ROOT / "evals" / "refs")
    (t,) = [t for t in R.load_tasks(["178_codebase_qa"]) if t["id"] == "178_codebase_qa"]
    assert prove_task.family_prover(t, refs, prove_task.discover(t, M, refs)) \
        == str(ROOT / "evals" / "refs" / "178_codebase_qa" / "prove.py")
    # the failure classes live once, in the task JSON (review U046-10)
    pj = json.loads((ROOT / "evals" / "refs" / "178_codebase_qa" / "prove.json").read_text())
    assert "wrong" not in pj
    arms = {p.name for p in (ROOT / "evals" / "refs" / "178_codebase_qa" / "arms").glob("wrong_*.json")}
    assert arms == set(t["prove"]["expect"])


def test_a_leak_probe_failing_for_another_reason_is_not_proven(tmp_path, capsys):
    """leak_expect: a probe that read nothing and failed on an empty answer
    must not count as a pass (review U046-1)."""
    argv = _world(tmp_path, timed=False)
    pj = tmp_path / "refs" / "990_prove_demo" / "prove.json"
    decl = json.loads(pj.read_text())
    decl["leak_expect"] = r"mismatch at case"
    pj.write_text(json.dumps(decl))
    assert prove_task.main(argv) == 0
    assert "OK  leak-probe" in capsys.readouterr().out
    decl["leak_expect"] = r"leak-probe: refused"
    pj.write_text(json.dumps(decl))
    assert prove_task.main(argv) == 1
    out = capsys.readouterr().out
    assert "BAD leak-probe" in out and "failed for the wrong reason" in out


def test_a_declared_empty_class_is_enforced(tmp_path, capsys):
    """empty_expect: no solution must fail for the declared reason, not for
    any crash on the way (review U047-2)."""
    argv = _world(tmp_path, timed=False)
    pj = tmp_path / "refs" / "990_prove_demo" / "prove.json"
    decl = json.loads(pj.read_text())
    decl["empty_expect"] = r"^no solution$"
    pj.write_text(json.dumps(decl))
    assert prove_task.main(argv) == 0
    assert "OK  empty" in capsys.readouterr().out
    decl["empty_expect"] = r"missing .*sol\.py"
    pj.write_text(json.dumps(decl))
    assert prove_task.main(argv) == 1
    out = capsys.readouterr().out
    assert "BAD empty" in out and "failed for the wrong reason" in out


def test_188_runs_its_independent_solutions_through_the_validator(capsys):
    """188's two independent correct solutions are pass_* siblings, so the
    prover runs them through the real validator (confinement, lint, CPU
    budget); they used to sit under an "alt" key nothing read (review U047-1)."""
    refs = ROOT / "evals" / "refs" / "188_gmm_em"
    assert "alt" not in json.loads((refs / "prove.json").read_text())
    assert prove_task.main(["--unit", "188_gmm_em"]) == 0
    out = capsys.readouterr().out
    assert "188_gmm_em: PROVEN" in out
    for arm in ("pass:pass_gmm_alt.py", "pass:pass_gmm_alt2.py", "empty", "leak-probe"):
        assert f"OK  {arm}" in out, arm


def test_upper_case_prove_json_is_read(tmp_path):
    sys.path.insert(0, str(ROOT / "evals"))
    import suite_manifest as M
    refs = tmp_path / "refs"
    (refs / "903_w").mkdir(parents=True)
    (refs / "903_w" / "ref.py").write_text("")
    (refs / "903_w" / "wrong_a.py").write_text("")
    (refs / "903_w" / "PROVE.json").write_text(json.dumps({"expect": {"wrong_a.py": "^boom"}}))
    spec = prove_task.discover({"id": "903_w", "ref_stem": "903_w/ref", "dest": "/tmp/x.py",
                                "language": "python"}, M, str(refs))
    assert spec["wrong"] == [(str(refs / "903_w" / "wrong_a.py"), "^boom")]


def test_every_shipped_declaration_is_lower_case_prove_json():
    """Linux is case-sensitive: an upper-case PROVE.json once hid 163's
    classes on the rig (review U041-8). The probe above stays for old
    checkouts; the tree itself ships only prove.json."""
    upper = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "evals" / "refs").rglob("*")
                   if p.is_file() and p.name.lower() == "prove.json" and p.name != "prove.json")
    assert not upper, upper


_EMBED = re.compile(r"\binclude(?:_str|_bytes)?!|@embedFile\b|^\s*#\s*include\s*\"/", re.M)


def _code_only(src: str, ext: str) -> str:
    if ext == "py":
        return "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    src = re.sub(r"/\*.*?\*/", " ", src, flags=re.S)
    return "\n".join(l.split("//")[0] for l in src.splitlines())


def test_no_leak_probe_embeds_the_fixture_at_compile_time():
    """include_str!/@embedFile are refused by the source lint before the
    probe runs, so such an arm proves the lint, not that a replayed fixture
    fails (review U041-5). Every leak probe reads at run time."""
    bad = []
    for p in sorted((ROOT / "evals" / "refs").rglob("*")):
        if p.is_file() and re.match(r"(leak|.*\.leak|leak_probe)\.", p.name):
            ext = p.suffix[1:]
            if _EMBED.search(_code_only(p.read_text(errors="replace"), ext)):
                bad.append(str(p.relative_to(ROOT)))
    assert not bad, bad


def test_163_and_167_leak_probes_must_fail_on_the_replayed_sample():
    """A declared leak class keeps a probe that was refused at build time,
    or read nothing, from passing as a leak arm (review U041-5)."""
    for unit, rx in (("163_bigint_divmod", "^mismatch at case 0 of"),
                     ("167_q15_biquad", "wrong number of output lines: 3 vs 77")):
        decl = json.loads((ROOT / "evals" / "refs" / unit / "prove.json").read_text())
        assert decl["leak_expect"] == rx
        assert not re.search(rx, "include! (a single-file solution includes nothing)")
        assert not any(r"\d+" in v or "|" in v for v in decl["expect"].values()), unit


def test_a_suite_with_an_unresolved_unit_exits_nonzero(tmp_path, monkeypatch):
    """`--suite` printed manifest units with no task file as "not proven"
    and then forgot them: a partial manifest whose resolved units all
    proved exited 0 (review 1116). They now count, and land in --json."""
    manifest = {"units": [{"id": "good_py"}, {"id": "999_ghost_py"}],
                "resolved": {"good_py": "good_py"},
                "resolution_problems": ["999_ghost_py: no task file"]}

    import run_eval

    class _R:
        FixtureBusy = run_eval.FixtureBusy
        fixture_lock = run_eval.fixture_lock    # good_py names no /tmp/eval_* root

        @staticmethod
        def load_tasks(_x):
            return [{"id": "good_py"}]

    class _M:
        @staticmethod
        def load_manifest(_suite, tasks=None, strict=True):
            return manifest

    monkeypatch.setattr(prove_task, "_load_harness", lambda repo, td: (_R, _M))
    monkeypatch.setattr(prove_task, "discover", lambda task, M, refs: {"ref": "x"})
    monkeypatch.setattr(prove_task, "family_prover", lambda task, refs, spec: None)
    monkeypatch.setattr(prove_task, "prove", lambda *a, **k: (True, []))
    out = tmp_path / "v.json"
    assert prove_task.main(["--suite", "v5", "--json", str(out)]) == 1
    assert json.loads(out.read_text()) == {"999_ghost_py": "missing", "good_py": "PROVEN"}
    # a fully resolved suite still exits 0
    manifest.update(units=[{"id": "good_py"}], resolution_problems=[])
    assert prove_task.main(["--suite", "v5"]) == 0


# --- review 1118: other correct solutions must pass too ---------------------------

def test_a_pass_variant_that_fails_is_not_proven(tmp_path, capsys):
    sols = dict(SOLS)
    sols["pass_alt.py"] = SOLS["ref.py"].replace("a * b + a", "a * (b + 1)")
    (tmp_path / "good").mkdir()
    assert prove_task.main(_world(tmp_path / "good", sols=sols)) == 0
    assert "OK  pass:pass_alt.py" in capsys.readouterr().out
    sols["pass_alt.py"] = SOLS["wrong_noadd.py"]          # a "correct" variant the validator refuses
    (tmp_path / "bad").mkdir()
    assert prove_task.main(_world(tmp_path / "bad", sols=sols)) == 1
    assert "BAD pass:pass_alt.py" in capsys.readouterr().out


@pytest.mark.parametrize("unit", ["126_hmac_scratch", "153_coroutine_scheduler",
                                  "117_iter_refinement", "49_markov_steady_state"])
def test_ban_lints_read_code_not_prose(unit, capsys):
    """Each unit ships a correct solution that names the banned module only in
    its docstring and comments (it must PASS) and one that imports it (it must
    FAIL on the ban); the prover runs both through the real validator."""
    refs = ROOT / "evals" / "refs" / unit
    assert list(refs.glob("pass_prose_*.py")) and list(refs.glob("wrong_imports_*.py"))
    assert prove_task.main(["--unit", unit]) == 0
    out = capsys.readouterr().out
    assert f"{unit}: PROVEN" in out and "OK  pass:pass_prose_" in out
    assert "OK  wrong:wrong_imports_" in out


# --- review U049/U050: 192's seal proof, and its sources kept in sync ----------------

def test_declared_extra_proofs_run_after_the_arms(tmp_path):
    """prove.json "extra": each script must exit 0 (and print its expected
    line); a platform gate skips it elsewhere and says so; no key, no run."""
    d = tmp_path / "906_e"
    d.mkdir()
    (d / "ok.py").write_text("print('seal: PROVEN')\n")
    (d / "quiet.py").write_text("print('done')\n")
    (d / "bad.py").write_text("print('seal: NOT PROVEN'); raise SystemExit(1)\n")
    entry = lambda s, **k: {"script": str(d / s), "platforms": [], "expect": None, **k}  # noqa: E731
    rows = prove_task.extra_proofs({"extra": [
        entry("ok.py", expect="^seal: PROVEN$"), entry("quiet.py", expect="^seal: PROVEN$"),
        entry("bad.py"), entry("gone.py"), entry("bad.py", platforms=["plan9"])]},
        platform="linux")
    assert [(r[0], r[1]) for r in rows] == [
        (True, "extra:ok.py"), (False, "extra:quiet.py"), (False, "extra:bad.py"),
        (False, "extra:gone.py"), (True, "extra:bad.py")]
    assert "exit 1" in rows[2][4] and "missing" in rows[3][4] and "SKIPPED" in rows[4][4]
    assert prove_task.extra_proofs({}) == [] and prove_task.extra_proofs({"extra": []}) == []


def test_a_hung_extra_proof_is_a_failure_not_a_hang(tmp_path, monkeypatch):
    (tmp_path / "hang.py").write_text("import time; time.sleep(30)\n")
    monkeypatch.setattr(prove_task, "EXTRA_PROOF_WALL_S", 1)
    (row,) = prove_task.extra_proofs({"extra": [
        {"script": str(tmp_path / "hang.py"), "platforms": [], "expect": None}]})
    assert row[0] is False and "no verdict within 1 s" in row[4]


def test_a_failing_extra_proof_turns_the_verdict(tmp_path, capsys):
    argv = _world(tmp_path, timed=False)
    refs = tmp_path / "refs" / "990_prove_demo"
    (refs / "seal.py").write_text("raise SystemExit(3)\n")
    pj = refs / "prove.json"
    decl = json.loads(pj.read_text())
    decl["extra"] = ["seal.py"]
    pj.write_text(json.dumps(decl))
    assert prove_task.main(argv) == 1
    assert "BAD extra:seal.py" in capsys.readouterr().out
    (refs / "seal.py").write_text("print('fine')\n")
    assert prove_task.main(argv) == 0
    assert "OK  extra:seal.py" in capsys.readouterr().out


R192 = ROOT / "evals" / "refs" / "192_pike_regex"


def test_192_declares_its_seal_proof_for_linux():
    R, M = prove_task._load_harness(str(ROOT), None)
    (t,) = [t for t in R.load_tasks(["192_pike_regex"]) if t["id"] == "192_pike_regex"]
    spec = prove_task.discover(t, M, str(ROOT / "evals" / "refs"))
    assert spec["extra"] == [{"script": str(R192 / "prove_seal.py"), "platforms": ["linux"],
                              "expect": "^seal: PROVEN$"}]


def test_192_task_embeds_its_validator_and_generator_as_committed():
    """build.py is slow and host-dependent, so nobody runs it routinely: an
    edit to validator_main.py or gen.py must not ship without a rebuild."""
    script = json.loads((ROOT / "evals" / "tasks" / "192_pike_regex.json").read_text()
                        )["validation"]["script"]
    assert script.endswith((R192 / "validator_main.py").read_text())
    assert script.startswith("GEN = " + repr((R192 / "gen.py").read_text()) + "\n")


def _load_by_path(name, path):
    """exec a refs script from source: importing it would write a
    __pycache__ into the sealed refs dir."""
    import types
    m = types.ModuleType(name)
    m.__file__ = str(path)
    exec(compile(path.read_text(), str(path), "exec"), m.__dict__)
    return m


def test_192_committed_mutants_match_their_generators():
    """Each wrong_* / slow_* / wrong_bypass_* file is ref.py plus one defect:
    a mutant left stale after a ref.py edit would carry the old code too.
    The generators compute in memory on import and write nothing."""
    def listing():
        return sorted((p.name, p.stat().st_mtime_ns) for p in R192.iterdir()
                      if p.name != "__pycache__")     # another process's import may add it
    before = listing()
    wrong = _load_by_path("make_wrong_192_test", R192 / "make_wrong.py")
    cheats = _load_by_path("make_cheats_192_test", R192 / "make_cheats.py").generate()
    assert listing() == before                        # nothing written
    assert len(wrong.MUTANTS) >= 16 and len(cheats) >= 10
    committed = {p.name for p in R192.glob("wrong_*.py")} | {p.name for p in R192.glob("slow_*.py")}
    generated = {**wrong.MUTANTS, **cheats}
    # wrong_none.py and wrong_uses_re.py are hand-written, not ref-derived
    assert committed - set(generated) == {"wrong_none.py", "wrong_uses_re.py"}
    stale = [n for n, text in sorted(generated.items()) if (R192 / n).read_text() != text]
    assert not stale, f"re-run make_wrong.py then make_cheats.py: {stale}"


# --- review U051-2: every slow arm runs, each against its own class ----------------

def test_every_slow_sibling_is_discovered_with_its_class(tmp_path):
    """slow_expect is one regex for every slow arm, or a map by file name
    (or stem) like expect; a map that leaves an arm out marks it undeclared."""
    sys.path.insert(0, str(ROOT / "evals"))
    import suite_manifest as M
    d = tmp_path / "996_slow"
    d.mkdir()
    for n in ("ref.s", "wrong_a.s", "wrong_b.s", "slow_a.s", "slow_b.s", "slow_c.s"):
        (d / n).write_text("")
    task = {"id": "996_slow", "ref_stem": "996_slow/ref.s", "dest": "/tmp/eval_slow/lib.s"}
    (d / "prove.json").write_text(json.dumps({"slow_expect": "over budget"}))
    spec = prove_task.discover(task, M, str(tmp_path))
    assert [(os.path.basename(s), rx) for s, rx in spec["slow"]] == [
        ("slow_a.s", "over budget"), ("slow_b.s", "over budget"), ("slow_c.s", "over budget")]
    assert spec["slow_map"] is False
    (d / "prove.json").write_text(json.dumps(
        {"slow_expect": {"slow_a.s": "^memcpy", "slow_b": "^case 0"}}))
    spec = prove_task.discover(task, M, str(tmp_path))
    assert [(os.path.basename(s), rx) for s, rx in spec["slow"]] == [
        ("slow_a.s", "^memcpy"), ("slow_b.s", "^case 0"), ("slow_c.s", None)]
    assert spec["slow_map"] is True
    # a hand-built spec (--slow FILE::REGEX) is one arm
    assert prove_task.slow_arms({"slow": "x.s", "slow_expect": "rx"}) == [("x.s", "rx")]
    assert prove_task.slow_arms({"slow": None}) == [] and prove_task.slow_arms({}) == []


def test_a_second_slow_arm_failing_for_another_reason_is_not_proven(tmp_path, capsys):
    """Only the first slow sibling used to run, so a later slow arm with a
    broken gate (or a wrong class) went unseen."""
    sols = dict(SOLS, **{"slow_two.py": SOLS["slow.py"]})
    argv = _world(tmp_path, sols=sols, timed=False)
    pj = tmp_path / "refs" / "990_prove_demo" / "prove.json"
    decl = json.loads(pj.read_text())
    decl["slow_expect"] = {"slow.py": "solution timed out", "slow_two.py": "segmentation fault"}
    pj.write_text(json.dumps(decl))
    assert prove_task.main(argv) == 1
    out = capsys.readouterr().out
    assert "OK  slow:slow.py" in out
    assert "BAD slow:slow_two.py" in out and "failed for the wrong reason" in out


def test_195_declares_a_class_for_every_slow_arm():
    """195's budget gates (memcpy, strlen, crc32) and its step-limit probe are
    all slow_* siblings now, each with its own class, so a routine re-prove
    runs every one; they were re-run by hand before (review U051-2)."""
    d = ROOT / "evals" / "refs" / "195_riscv_insn_budget"
    decl = json.loads((d / "prove.json").read_text())
    assert isinstance(decl["slow_expect"], dict)
    assert set(decl["slow_expect"]) == {p.name for p in d.glob("slow_*.s")}
    assert len(decl["slow_expect"]) == 5 and not (d / "hang.s").exists()
    proof = json.loads((d / "PROOF.json").read_text())
    assert "slow" not in proof and "wrong" not in proof    # one copy of the classes
