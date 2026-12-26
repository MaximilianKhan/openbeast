"""beast-lang claim verifier — the properties that must not regress.

Two of these exist because building this feature produced two wrong claims,
and both would have filled the corpus with confident falsehoods:

  * gcc accepts its GNU extensions at every -std level, so an availability
    claim ("this needs C++20") compiled without -pedantic-errors CANNOT FAIL.
    Three of the first six C++ claims were reported NOT_A_BREAK for that
    reason alone.
  * the Python driver resolved dotted attribute chains but never checked a
    bare `import X`, so `import imp` — a module genuinely removed in 3.12 —
    was reported as "still compiles".

The third exists because the fix to the second one introduced a hazard:
importing a module EXECUTES its top level, and these claims are going to be
model-drafted in phase 3.
"""
import json
import os
import subprocess
import sys
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "agents"))

from lang import drivers as D      # noqa: E402
from lang import verify as V       # noqa: E402

CPP = D.driver_for("cpp")
PY_D = D.driver_for("python")

pytestmark = pytest.mark.filterwarnings("ignore")


def _claim(**kw):
    raw = {"id": "t", "lang": kw.pop("lang", "python")}
    raw.update(kw)
    return V.Claim(raw, "test", ROOT)


# --- gap 1: -std must be binding -------------------------------------------

@pytest.mark.skipif(not CPP.available(), reason="g++ absent")
def test_pedantic_errors_makes_the_std_level_binding():
    """Designated initializers are C++20. gcc accepts them under bare
    -std=c++17 as an extension; with -pedantic-errors it refuses. If this
    ever passes under c++17 again, every C++ availability claim in the corpus
    silently becomes unfalsifiable."""
    src = ("struct P { int x; int y; };\n"
           "int main(){ P p{.x = 1, .y = 2}; return p.x; }\n")
    assert CPP.compile_source(src, "c++20"), "the new form must compile"
    r = CPP.compile_source(src, "c++17")
    assert not r, "c++17 accepted a C++20 feature — is -pedantic-errors still there?"
    assert "c++20" in r.detail.lower() or "designated" in r.detail.lower()


@pytest.mark.skipif(not CPP.available(), reason="g++ absent")
def test_an_availability_claim_reuses_the_new_snippet_for_the_old_variant():
    """The DRY path: with no `old` code and an `old_variant`, the SAME snippet
    is recompiled under the older standard. Duplicating it in JSON is how the
    two halves drift apart."""
    c = _claim(lang="cpp", old_variant="c++17", new_variant="c++20",
               new=["#include <compare>\nstruct P { int x; "
                    "auto operator<=>(const P&) const = default; };\n"
                    "int main(){ P a{1}, b{2}; return (a < b) ? 0 : 1; }\n"])
    assert not c.old, "the fixture should carry no explicit old form"
    r = V.verify(c)
    assert r["verdict"] == V.VERIFIED, r
    assert r["variant"] == "c++17->c++20"


# --- gap 2: a bare import must be checked ----------------------------------

def test_a_removed_module_fails_even_with_no_attribute_access():
    """`import imp` is the whole snippet — no attribute chain to resolve. The
    module is gone in 3.12+, so this must FAIL."""
    r = PY_D.compile_source("import imp\n")
    assert not r, "a bare import of a removed module was accepted"
    assert "imp" in r.detail


def test_a_present_module_with_no_attribute_access_passes():
    assert PY_D.compile_source("import importlib\n")


def test_from_import_of_a_missing_name_fails():
    r = PY_D.compile_source("from unittest import TestCase, NoSuchThing\n")
    assert not r
    assert "NoSuchThing" in r.detail


# --- the hazard the gap-2 fix introduced -----------------------------------

def test_a_non_stdlib_import_is_refused_and_never_executed(tmp_path, monkeypatch):
    """Importing a module RUNS its top level. Phase 3 has a local model
    drafting these claims, so a claim naming a module that happens to sit on
    sys.path must be REFUSED, not imported. Proven by planting a module that
    writes a file if it ever executes."""
    canary = tmp_path / "executed.flag"
    mod = tmp_path / "beastlang_canary.py"
    mod.write_text(textwrap.dedent(f"""
        open({str(canary)!r}, 'w').write('executed')
    """))
    monkeypatch.syspath_prepend(str(tmp_path))
    r = PY_D.compile_source("import beastlang_canary\n")
    assert not r, "a non-stdlib module was accepted"
    assert "not a stdlib module" in r.detail
    assert not canary.exists(), "THE MODULE WAS EXECUTED — no-execution rule broken"


def test_the_snippet_itself_is_never_executed(tmp_path):
    """The snippet is parsed, not run. A snippet whose only effect is a side
    effect must leave no trace."""
    canary = tmp_path / "side.flag"
    src = f"import pathlib\npathlib.Path({str(canary)!r}).write_text('x')\n"
    assert PY_D.compile_source(src), "valid snippet should verify"
    assert not canary.exists(), "the snippet ran"


# --- verdicts --------------------------------------------------------------

def test_old_that_still_compiles_is_not_a_break():
    c = _claim(old=["import importlib\n"], new=["import json\n"])
    assert V.verify(c)["verdict"] == V.NOT_A_BREAK


def test_new_that_fails_with_no_old_form_is_the_claim_being_wrong():
    c = _claim(new=["import alsogone_xyz\n"])
    assert V.verify(c)["verdict"] == V.NEW_FAILS


def test_both_failing_is_a_broken_fixture_not_a_verified_claim():
    """Neither half works, so the fixture is what is wrong — distinct from a
    claim that is merely mistaken about which form is current."""
    c = _claim(old=["import imp\n"], new=["import imp2_gone\n"])
    assert V.verify(c)["verdict"] == V.FIXTURE_BROKEN


def test_an_inverted_claim_is_called_out_as_backwards():
    """The worst available outcome: the form we call stale compiles and the
    one we call current does not. A pack built from this would teach the
    reverse of the truth, so it must not hide inside NEW_FAILS."""
    c = _claim(old=["import importlib\n"], new=["import imp\n"])
    r = V.verify(c)
    assert r["verdict"] == V.BACKWARDS, r
    assert "inverted" in r["detail"]


def test_a_language_with_no_toolchain_is_unverifiable_never_verified():
    """Swift on this rig. An absent toolchain must NEVER read as a pass —
    that is how an unverifiable claim would reach auto-injection."""
    assert "swift" in D.NO_TOOLCHAIN
    assert D.driver_for("swift") is None
    c = _claim(lang="swift", new=["let x = 1\n"])
    r = V.verify(c)
    assert r["verdict"] == V.UNVERIFIABLE
    assert r["verdict"] != V.VERIFIED


# --- the shipped claim sets ------------------------------------------------

def test_the_zig_claim_set_matches_the_fixture_manifest():
    """The claim set is a PROJECTION of tests/fixtures/zig016/MANIFEST.json.
    If someone edits one side only, the verifier reports VERIFIED about
    something nobody checked."""
    r = subprocess.run([sys.executable,
                        os.path.join(ROOT, "agents", "lang", "claims", "regen_zig.py"),
                        "--check"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_every_shipped_claim_set_is_loadable_and_declares_a_language():
    d = os.path.join(ROOT, "agents", "lang", "claims")
    sets = [f for f in os.listdir(d) if f.endswith(".json")]
    assert sets, "no claim sets shipped"
    for name in sets:
        doc = json.load(open(os.path.join(d, name)))
        assert doc.get("lang"), f"{name} declares no lang"
        assert doc.get("claims"), f"{name} has no claims"
        assert doc.get("_comment"), f"{name} has no provenance comment"
    claims = V.load_claims(d)
    assert len(claims) >= 25, f"expected the shipped sets, got {len(claims)}"


def test_doc_linkage_reports_verified_knowledge_the_pack_omits(tmp_path):
    """The other direction: a claim we proved and then failed to deliver."""
    pack = tmp_path / "pack.md"
    pack.write_text("mentions append(gpa, x) and nothing else\n")
    results = [{"claim": "a", "verdict": V.VERIFIED,
                "doc_must_contain": ["append(gpa, x)"]},
               {"claim": "b", "verdict": V.VERIFIED,
                "doc_must_contain": ["takeDelimiter"]},
               {"claim": "c", "verdict": V.NOT_A_BREAK,
                "doc_must_contain": ["never checked"]}]
    missing = V.check_doc_linkage(results, str(pack))
    assert len(missing) == 1 and "takeDelimiter" in missing[0]


# --- a driver that fails VALID code makes any OLD form "fail" -----------------
# verify() counts ANY failure of an OLD form as proof of a break, so each of
# these false failures was a route to a false VERIFIED.

def _platform_absent_stdlib():
    """A module this interpreter LISTS as stdlib and cannot import here."""
    import importlib.util
    for name in ("winreg", "msvcrt", "_winapi", "nt", "posix", "grp", "pwd"):
        if name in sys.stdlib_module_names and importlib.util.find_spec(name) is None:
            return name
    pytest.skip("every candidate module is importable on this platform")


def test_a_stdlib_module_this_platform_lacks_is_not_judged(monkeypatch):
    mod = _platform_absent_stdlib()
    r = PY_D.compile_source(f"import {mod}\n{mod}.anything\n")
    assert not r and r.transient, r.detail
    monkeypatch.setattr(V, "_VERDICTS", {})
    got = V.verify(_claim(old=[f"import {mod}\n"], new=["import os\nos.getcwd\n"]))
    assert got["verdict"] == V.UNVERIFIABLE, got
    # negative controls: a module that is really gone, a submodule that does
    # not exist, and a real miss next to the absent one are still verdicts
    for src in ("import imp\n", "import xml.no_such_submodule\n",
                f"import {mod}\nimport string\nstring.maketrans\n"):
        r = PY_D.compile_source(src)
        assert not r and not r.transient, (src, r.detail)


#: Prepended to the resolver child: `_curses` (curses' C half) fails to load
#: the way _tkinter does on a rig without libtk. Built here, so the test does
#: not depend on which shared libraries this machine happens to have.
_NO_C_HALF = (
    "import sys\n"
    "class _Gone:\n"
    "    def find_spec(self, name, path=None, target=None):\n"
    "        if name == '_curses':\n"
    "            raise ImportError('libncursesw.so.6: cannot open', name=NAME)\n"
    "sys.meta_path.insert(0, _Gone())\n")


def test_a_stdlib_module_missing_its_c_half_is_not_judged(monkeypatch):
    """tkinter is present as Python and dies importing _tkinter when libtk is
    absent: ImportError, not ModuleNotFoundError of the root, so it used to
    be a verdict — an OLD form "failing" for this rig's packaging."""
    base = D.PythonDriver._RESOLVER
    monkeypatch.setattr(D.PythonDriver, "_RESOLVER",
                        _NO_C_HALF.replace("NAME", "'_curses'") + base)
    r = PY_D.compile_source("import curses\ncurses.initscr\n")
    assert not r and r.transient, r.detail
    assert "_curses" in r.detail and "not judged" in r.detail, r.detail
    # negative control: the same failure naming a module that is NOT listed
    # as stdlib is a verdict, as is a nonexistent stdlib submodule
    monkeypatch.setattr(D.PythonDriver, "_RESOLVER",
                        _NO_C_HALF.replace("NAME", "'thirdparty_x'") + base)
    r = PY_D.compile_source("import curses\ncurses.initscr\n")
    assert not r and not r.transient, r.detail
    r = PY_D.compile_source("import asyncio.no_such_submodule\n")
    assert not r and not r.transient, r.detail


@pytest.mark.parametrize("src", [
    "import os\ndef f(os):\n    return os.anything\n",
    "import os\nf = lambda os: os.anything\n",
    "import os\nxs = [os.anything for os in range(3)]\n",
    "import os\nif (os := 3):\n    os.anything\n",
    "import os\ntry:\n    pass\nexcept Exception as os:\n    os.anything\n",
    "import os\nclass os:\n    pass\nos.anything\n",
    "import os\nimport json as os\nos.anything\n",
    "import sys\nsys.ps1\nsys.last_exc\n",
    "import logging\nlogging.MY_LEVEL = 1\n",
])
def test_valid_python_is_not_reported_as_a_missing_api(src):
    r = PY_D.compile_source(src)
    assert r, r.detail


def test_the_shadowing_fix_still_checks_what_it_should():
    """Negative control: the unshadowed module, and the chain UNDER a store."""
    assert "os.anything does not exist" in \
        PY_D.compile_source("import os\ndef f(x):\n    return os.anything\n").detail
    assert "logging.nope does not exist" in \
        PY_D.compile_source("import logging\nlogging.nope.X = 1\n").detail
    assert "sys.nope does not exist" in PY_D.compile_source("import sys\nsys.nope\n").detail
    # `+=` and `del` READ the attribute first: AttributeError at runtime
    assert "os.nope does not exist" in PY_D.compile_source("import os\nos.nope += 1\n").detail
    assert "os.nope does not exist" in PY_D.compile_source("import os\ndel os.nope\n").detail
    assert PY_D.compile_source("import os\nos.sep += ''\n"), "a real one still passes"


ZIG = D.driver_for("zig")


@pytest.mark.skipif(not (ZIG and ZIG.available()), reason="zig absent")
def test_a_zig_test_block_file_is_judged_on_its_content():
    """wrap() passes a `test "…"` file through, and build-exe failed EVERY one
    for lack of `main` — so a test-block OLD form verified anything."""
    ok = ('const std = @import("std");\ntest "t" {\n'
          '    try std.testing.expect(1 == 1);\n}\n')
    stale = ('const std = @import("std");\ntest "t" {\n'
             '    _ = std.io.getStdOut();\n}\n')
    r = ZIG.compile_source(ZIG.wrap(ok))
    assert r, r.detail
    r = ZIG.compile_source(ZIG.wrap(stale))
    assert not r and "'io'" in r.detail, r.detail
    got = V.verify(_claim(lang="zig", old=[ok], new=[ok]))
    assert got["verdict"] == V.NOT_A_BREAK, got
    # unnamed `test {` and doctest `test name {` blocks are test roots too
    for src in ('const std = @import("std");\ntest {\n'
                '    try std.testing.expect(1 == 1);\n}\n',
                'fn two() u8 {\n    return 2;\n}\ntest two {\n    _ = two();\n}\n'):
        assert ZIG.wrap(src) == src, "wrapped into main"
        r = ZIG.compile_source(ZIG.wrap(src))
        assert r, (src, r.detail)


def test_a_zig_test_block_file_is_never_run(monkeypatch):
    """Built with its own stub: the test root is analysed, never executed."""
    seen = []
    monkeypatch.setattr(D, "_run", lambda argv, **k: seen.append(argv) or D.Result(True))
    ZIG.compile_source('test "t" {\n    @panic("ran");\n}\n')
    ZIG.compile_source('pub fn main() void {}\n')
    ZIG.compile_source('test {\n    @panic("ran");\n}\n')
    assert seen[0][:4] == ["zig", "test", "--test-no-exec", "-fno-emit-bin"], seen
    assert seen[1][:3] == ["zig", "build-exe", "-fno-emit-bin"], seen
    assert seen[2][:4] == ["zig", "test", "--test-no-exec", "-fno-emit-bin"], seen


# --- review U014-1: a compiler that was killed has not judged anything -------

def _capped_old_form(monkeypatch, killed: tuple, version="g++ (stub) 9.9"):
    """A stub toolchain: the NEW form compiles, the OLD form is `killed`
    (rc, output) — what _proc.run returns when the memory cap fires."""
    def fake(argv, timeout, cwd=None, env=None, stdin=None):
        src = ""
        if cwd and os.path.exists(os.path.join(cwd, "claim.cpp")):
            src = open(os.path.join(cwd, "claim.cpp")).read()
        return killed if "OLDFORM" in src else (0, "")
    monkeypatch.setattr(D._proc, "run", fake)
    monkeypatch.setattr(type(CPP), "available", lambda self: True)
    monkeypatch.setattr(type(CPP), "version", lambda self: version)
    return V.Claim({"id": "capped", "lang": "cpp",
                    "old": ["int OLDFORM = 0; (void)OLDFORM;"],
                    "new": ["int fine = 0; (void)fine;"]}, "t.json", ROOT)


@pytest.mark.parametrize("killed", [
    (-9, "partial\n[killed: memory cap: group RSS 9000 MB over 8192 MB "
         "(OPENBEAST_LANG_AS_LIMIT_MB)]"),
    (-11, "cc1plus: internal compiler error: Segmentation fault"),
    (1, "error: OutOfMemory\n"),                       # zig under RLIMIT_AS
    (1, "cc1plus: out of memory allocating 65536 bytes after a total of 1"),
    (1, "virtual memory exhausted: Cannot allocate memory"),
    (4, "g++: internal compiler error: Segmentation fault signal terminated "
        "program cc1plus"),
])
def test_a_memory_capped_old_form_never_makes_a_claim_verified(monkeypatch, killed):
    claim = _capped_old_form(monkeypatch, killed)
    r = V.verify(claim)
    assert r["verdict"] == V.UNVERIFIABLE, r
    assert "never judged" in r["detail"], r
    assert not any(k[0] == "cpp" and k[1] == "g++ (stub) 9.9" for k in V._VERDICTS), \
        "a verdict the toolchain never gave was remembered"


def test_a_diagnostic_about_out_of_memory_is_still_a_verdict(monkeypatch):
    """The OOM wording is matched narrowly: a real compile error that merely
    MENTIONS error.OutOfMemory is the toolchain's opinion, and must count."""
    claim = _capped_old_form(monkeypatch, (1, "claim.zig:3:5: error: expected "
                                              "type 'error{OutOfMemory}!void'"),
                             version="g++ (stub) 9.8")
    assert V.verify(claim)["verdict"] == V.VERIFIED


@pytest.mark.skipif(not CPP.available(), reason="g++ absent")
def test_a_real_compile_under_a_tiny_cap_is_never_a_false_failure(monkeypatch):
    """The real thing, no stub: valid C++ under a 16 MB cap either compiles
    or is UNVERIFIABLE — never 'did not compile' (OPENBEAST_LANG_AS_LIMIT_MB
    set too low by an operator, or a box under memory pressure)."""
    monkeypatch.setattr(D._proc, "AS_LIMIT_BYTES", 16 * 1024 * 1024)
    r = CPP.compile_source(CPP.wrap("std::vector<int> v{1, 2}; (void)v;"))
    assert r.ok or r.transient, f"a capped valid compile read as a verdict: {r.detail[:300]}"


# --- review U014-7: `since: vN` scopes doc linkage to that variant ----------

def test_since_is_projected_into_the_zig_claims():
    by_id = {c.id: c for c in V.load_claims(os.path.join(ROOT, "agents", "lang",
                                                         "claims"), "zig")}
    man = json.load(open(os.path.join(ROOT, "tests", "fixtures", "zig016",
                                      "MANIFEST.json")))
    want = {e["entry"]: e.get("since") for e in man["entries"]}
    assert {k for k, v in want.items() if v}, "the manifest has no since entries"
    for cid, since in want.items():
        assert by_id[cid].since == since, cid


def test_doc_linkage_skips_a_claim_newer_than_the_pack_variant(tmp_path):
    rows = [{"claim": "old_fact", "verdict": V.VERIFIED, "since": None,
             "doc_must_contain": ["NEEDLE_A"]},
            {"claim": "v3_fact", "verdict": V.VERIFIED, "since": "v3",
             "doc_must_contain": ["NEEDLE_B"]}]
    v1 = tmp_path / "zig-0.16.md"
    v3 = tmp_path / "zig-0.16-v3.md"
    v1.write_text("NEEDLE_A\n")
    v3.write_text("NEEDLE_A\n")
    assert V.check_doc_linkage(rows, str(v1)) == [], "a v3-only claim was a v1 gap"
    assert V.check_doc_linkage(rows, str(v3)) == ["v3_fact: pack is missing 'NEEDLE_B'"]
    v1.write_text("nothing\n")
    assert V.check_doc_linkage(rows, str(v1)) == ["old_fact: pack is missing 'NEEDLE_A'"]


@pytest.mark.parametrize("pack", ["zig-0.16.md", "zig-0.16-v2.md", "zig-0.16-v3.md"])
def test_every_shipped_zig_variant_states_what_its_since_rule_says(pack):
    """What `lang-library.sh verify zig` reports, without needing zig: each
    variant states every claim up to it, and only the variant's own scope is
    asked of it (the five 2026-11-16 entries are `since: v2`, the 2026-11-17
    ones `since: v3`; v1 keeps its measured bytes)."""
    rows = [{"claim": c.id, "verdict": V.VERIFIED, "since": c.since,
             "doc_must_contain": c.doc_must_contain}
            for c in V.load_claims(os.path.join(ROOT, "agents", "lang", "claims"), "zig")]
    assert V.check_doc_linkage(rows, os.path.join(ROOT, "agents", "packs", pack)) == []
