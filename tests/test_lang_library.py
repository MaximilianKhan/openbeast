"""beast-lang library acquirer — the selection rule that must not regress.

The C draft resolver is the one piece of this with a non-obvious failure mode,
and it already bit us: WG14's index lists every PAPER, carries no titles, and
"highest N-numbered PDF" selected n3962 — a two-page note called "clarify
H.11.4 encoding conversion requirements". We would have shipped a two-page
paper labelled "the C standard". A corpus that is confidently wrong is worse
than an empty one, because an agent will cite it.

These tests are offline: head_size is replaced, so nothing here touches the
network.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))

import wg14_pick  # noqa: E402

INDEX = """
<html><body>
<a href="n3880.pdf">n3880</a>
<a href="n3886.pdf">n3886</a>
<a href="n3960.pdf">n3960</a>
<a href="n3962.pdf">n3962</a>
</body></html>
"""

# n3886 is the draft (793 pages); everything newer here is a short paper.
SIZES = {
    "n3880.pdf": 40_000,
    "n3886.pdf": 3_400_000,
    "n3960.pdf": 90_000,
    "n3962.pdf": 120_000,
}


@pytest.fixture()
def index(tmp_path):
    p = tmp_path / "wg14-index.html"
    p.write_text(INDEX)
    return str(p)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(wg14_pick, "head_size",
                        lambda url, timeout=20.0: SIZES.get(os.path.basename(url), 0))


def test_candidates_are_newest_first(index):
    assert wg14_pick.candidates(open(index).read(), 40) == [3962, 3960, 3886, 3880]


def test_the_draft_wins_over_newer_papers(index):
    url, size = wg14_pick.pick(open(index).read(), 40, 1_000_000)
    assert url.endswith("n3886.pdf"), "picked a paper over the draft"
    assert size == 3_400_000


def test_a_paper_only_index_is_refused_not_accepted(index, monkeypatch):
    """The important half. If no draft is present the answer is NOTHING, so
    the caller fails loudly, rather than the largest paper on offer."""
    monkeypatch.setattr(wg14_pick, "head_size",
                        lambda url, timeout=20.0: 120_000)
    assert wg14_pick.pick(open(index).read(), 40, 1_000_000) is None


def test_one_unreachable_candidate_does_not_abort_the_sweep(index, monkeypatch):
    """pick() walks every candidate, so a single dead URL must not lose the
    draft that comes after it. head_size absorbs errors by contract (returns
    0), and this proves pick() still finds n3886 when a newer one fails."""
    def flaky(url, timeout=20.0):
        if url.endswith("n3962.pdf"):
            return 0                     # what head_size does on a failure
        return SIZES.get(os.path.basename(url), 0)
    monkeypatch.setattr(wg14_pick, "head_size", flaky)
    url, size = wg14_pick.pick(open(index).read(), 40, 1_000_000)
    assert url.endswith("n3886.pdf") and size == 3_400_000


def test_head_size_returns_zero_instead_of_raising(monkeypatch):
    """The contract the test above depends on: one unreachable URL is a 0,
    not an exception that ends the sweep."""
    import urllib.request

    def explode(*a, **k):
        raise OSError("no network")
    monkeypatch.setattr(urllib.request, "urlopen", explode)
    assert wg14_pick.head_size("https://example.invalid/n1.pdf") == 0


# --- scripts/lang-library.sh, driven through a STUB curl --------------------
# Review 2026-09-17. Nothing below touches the network: `curl` is a script
# placed first on PATH that RECORDS every call and serves files out of a
# directory the test fills. The record is half of each assertion — "refused"
# means zero calls, not merely a refusal message.
import hashlib      # noqa: E402
import json         # noqa: E402
import shutil       # noqa: E402
import subprocess   # noqa: E402

SCRIPT = os.path.join(ROOT, "scripts", "lang-library.sh")

STUB_CURL = r"""#!/bin/bash
echo "$*" >> "$CURL_LOG"
out=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift 2 ;;
    -A|--retry|--retry-delay|--max-time) shift 2 ;;
    -*) shift ;;
    *) url="$1"; shift ;;
  esac
done
name="$(basename "$url")"
if [ ! -f "$CURL_ROOT/$name" ]; then
  # CURL_PARTIAL: a transfer that died midway — bytes on disk, then failure
  [ -n "${CURL_PARTIAL:-}" ] && printf 'half a tarb' > "$out"
  exit 22                                      # what `curl -f` does on a 404
fi
cp "$CURL_ROOT/$name" "$out"
"""


class Rig:
    def __init__(self, tmp_path):
        self.bin = tmp_path / "bin"
        self.served = tmp_path / "served"
        self.lib = tmp_path / "library"
        self.log = tmp_path / "curl.log"
        self.bin.mkdir()
        self.served.mkdir()
        stub = self.bin / "curl"
        stub.write_text(STUB_CURL)
        stub.chmod(0o755)

    def serve(self, name, data: bytes):
        (self.served / name).write_bytes(data)

    def curl_calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def run(self, *args, env=None, path=None):
        e = dict(os.environ, OPENBEAST_LANG_DIR=str(self.lib),
                 CURL_LOG=str(self.log), CURL_ROOT=str(self.served),
                 OPENBEAST_OFFLINE="false",
                 PATH=path or f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        e.update(env or {})
        return subprocess.run(["bash", SCRIPT, *args], env=e, capture_output=True,
                              text=True, timeout=120)


@pytest.fixture()
def rig(tmp_path):
    return Rig(tmp_path)


def _zig_index(rig, tarballs: dict, lie_about=None):
    """A release index for `tarballs` {version: bytes}, with TRUE shasums
    unless `lie_about` names a version."""
    idx = {"master": {"x86_64-linux": {"tarball": "https://z.invalid/master.tar.xz"}}}
    for ver, data in tarballs.items():
        name = f"zig-x86_64-linux-{ver}.tar.xz"
        sha = hashlib.sha256(data).hexdigest()
        if ver == lie_about:
            sha = hashlib.sha256(b"something else entirely").hexdigest()
        idx[ver] = {"x86_64-linux": {"tarball": f"https://z.invalid/{name}",
                                     "shasum": sha}}
    rig.serve("index.json", json.dumps(idx).encode())


def test_acquire_exits_nonzero_when_every_zig_download_fails(rig):
    """Reproduced by the reviewer: two "fetch failed" warnings, "library is
    empty", exit 0. The loop ran in a pipeline subshell and its last command
    on failure was `warn`."""
    _zig_index(rig, {"0.15.1": b"a", "0.16.0": b"b"})       # index only: tarballs 404
    p = rig.run("acquire", "zig")
    assert p.stderr.count("fetch failed") == 2, p.stderr
    assert p.returncode != 0, "every download failed and acquire reported success"
    assert "incomplete: zig" in p.stderr and "rerun to resume" in p.stderr
    assert len(rig.curl_calls()) == 3, "the case was not built: " + str(rig.curl_calls())


def test_acquire_exits_zero_when_every_zig_download_succeeds(rig):
    """The negative control — and the shasum check's happy path."""
    balls = {"0.15.1": b"zig fifteen", "0.16.0": b"zig sixteen"}
    _zig_index(rig, balls)
    for ver, data in balls.items():
        rig.serve(f"zig-x86_64-linux-{ver}.tar.xz", data)
    p = rig.run("acquire", "zig")
    assert p.returncode == 0, p.stderr
    assert p.stdout.count("sha256 matches the release index") == 2, p.stdout
    for ver in balls:
        man = json.load(open(rig.lib / "zig" / ver / "manifest.json"))
        assert f"zig-x86_64-linux-{ver}.tar.xz" in man["artifacts"]
    # resumable: a second run fetches the index again and NOTHING else
    before = len(rig.curl_calls())
    assert rig.run("acquire", "zig").returncode == 0
    assert len(rig.curl_calls()) == before + 1


def test_a_tarball_that_does_not_match_the_index_shasum_is_deleted(rig):
    """The index publishes a shasum per tarball and it was never compared:
    every tarball was trust-on-first-use, then blessed with our own manifest."""
    balls = {"0.15.1": b"honest bytes", "0.16.0": b"tampered bytes"}
    _zig_index(rig, balls, lie_about="0.16.0")
    for ver, data in balls.items():
        rig.serve(f"zig-x86_64-linux-{ver}.tar.xz", data)
    p = rig.run("acquire", "zig")
    assert p.returncode != 0, "a checksum mismatch was reported as success"
    assert "sha256 MISMATCH" in p.stderr and "incomplete: zig" in p.stderr
    bad = rig.lib / "zig" / "0.16.0"
    assert not (bad / "zig-x86_64-linux-0.16.0.tar.xz").exists(), "the bad file was kept"
    assert not (bad / "manifest.json").exists(), "the bad file was given a manifest"
    # negative control, same run: the honest tarball was kept and recorded
    good = rig.lib / "zig" / "0.15.1"
    assert (good / "zig-x86_64-linux-0.15.1.tar.xz").read_bytes() == b"honest bytes"
    assert (good / "manifest.json").exists()


def test_swift_failures_reach_the_exit_code_too(rig):
    rig.serve("latest", json.dumps({"tag_name": "v1", "tarball_url":
                                    "https://api.invalid/tarball/v1"}).encode())
    p = rig.run("acquire", "swift")                          # tarball "v1" is a 404
    assert p.returncode != 0 and "incomplete: swift" in p.stderr, p.stderr
    rig.serve("v1", b"a tarball")                            # negative control
    p = rig.run("acquire", "swift")
    assert p.returncode == 0, p.stderr


@pytest.mark.parametrize("how", ["env", "conf", "conf-with-comment"])
def test_acquire_refuses_offline_and_never_calls_curl(rig, tmp_path, how):
    """Every other network script refuses under OFFLINE; this one tried seven
    hosts. The conf cases run a COPY of the script inside a fake repo, because
    the key is read from <repo>/openbeast.conf and the real one is not ours to
    edit — and they prove conf.sh was not sourced: the conf file is unchanged
    afterwards (sourcing it appends a SearXNG secret)."""
    _zig_index(rig, {"0.16.0": b"x"})
    env = {}
    script = SCRIPT
    conf = None
    if how == "env":
        env["OPENBEAST_OFFLINE"] = "TRUE"
    else:
        repo = tmp_path / "repo"
        (repo / "scripts").mkdir(parents=True)
        shutil.copy(SCRIPT, repo / "scripts" / "lang-library.sh")
        conf = repo / "openbeast.conf"
        conf.write_text("LANG_PACKS=auto\n" + (
            'OFFLINE="yes"\n' if how == "conf" else "OFFLINE=true   # air-gapped rig\n"))
        script = str(repo / "scripts" / "lang-library.sh")
        env["OPENBEAST_OFFLINE"] = ""                        # unset-equivalent
    e = dict(os.environ, OPENBEAST_LANG_DIR=str(rig.lib), CURL_LOG=str(rig.log),
             CURL_ROOT=str(rig.served),
             PATH=f"{rig.bin}{os.pathsep}{os.environ['PATH']}", **env)
    before = conf.read_text() if conf else None
    p = subprocess.run(["bash", script, "acquire", "zig"], env=e,
                       capture_output=True, text=True, timeout=60)
    assert p.returncode != 0 and "OFFLINE" in p.stderr, (p.returncode, p.stderr)
    assert rig.curl_calls() == [], f"curl was called while offline: {rig.curl_calls()}"
    assert not rig.lib.exists(), "acquire created the library before refusing"
    if conf:
        assert conf.read_text() == before, "reading OFFLINE modified openbeast.conf"
    # negative control: the same invocation with offline OFF does go to curl
    e["OPENBEAST_OFFLINE"] = "false"
    subprocess.run(["bash", script, "acquire", "zig"], env=e, capture_output=True,
                   text=True, timeout=60)
    assert rig.curl_calls(), "offline=false did not reach curl — the control is dead"


def test_the_offline_safe_subcommands_work_without_curl(rig, tmp_path):
    """`command -v curl || die` sat at the top of the script, so pack/verify/
    check/list/where all died on a box without curl."""
    nocurl = tmp_path / "nocurl"
    nocurl.mkdir()
    for tool in ("bash", "python3", "sed", "dirname", "basename", "find", "sort",
                 "grep", "tail", "tr", "cat", "mkdir", "sha256sum", "stat", "cut"):
        real = shutil.which(tool)
        if real:
            os.symlink(real, nocurl / tool)
    assert not (nocurl / "curl").exists()
    p = rig.run("where", path=str(nocurl))
    assert p.returncode == 0 and p.stdout.strip() == str(rig.lib), (p.stdout, p.stderr)
    p = rig.run("list", path=str(nocurl))
    assert p.returncode == 0 and "no library yet" in p.stdout, (p.stdout, p.stderr)
    # negative control: acquire DOES still need it, and says so
    p = rig.run("acquire", "zig", path=str(nocurl))
    assert p.returncode != 0 and "curl is required" in p.stderr


def test_a_failed_fetch_leaves_no_part_file_behind(rig):
    """fetch() downloads to <name>.part and renames on success. On failure the
    .part stayed — and nothing here passes `curl -C -`, so it could never be
    resumed, only mistaken for something."""
    _zig_index(rig, {"0.16.0": b"whole tarball"})
    p = rig.run("acquire", "zig", env={"CURL_PARTIAL": "1"})
    assert p.returncode != 0 and "fetch failed" in p.stderr
    left = [str(f.relative_to(rig.lib)) for f in rig.lib.rglob("*.part")]
    assert left == [], f"partial downloads left behind: {left}"
    # negative control: the stub really did write one (the index fetch is the
    # only call that succeeded, so exactly one tarball attempt was made)
    assert any("zig-x86_64-linux-0.16.0.tar.xz.part" in c for c in rig.curl_calls())
    # and a later successful run is unaffected
    rig.serve("zig-x86_64-linux-0.16.0.tar.xz", b"whole tarball")
    assert rig.run("acquire", "zig").returncode == 0


# --- the C draft: "no candidate" and "crashed" are different failures ------
# Review 2026-12-24 (U073-1). wg14_pick.py failed to IMPORT on Python 3.9 and
# acq_c reported that as "no draft-sized candidate found": a crash disguised
# as a verdict about WG14. A traceback exits 1, so "no candidate" is exit 3.

def test_main_exits_no_candidate_code_on_a_paper_only_index(index, monkeypatch):
    monkeypatch.setattr(wg14_pick, "head_size", lambda url, timeout=20.0: 120_000)
    monkeypatch.setattr(sys, "argv", ["wg14_pick.py", index])
    assert wg14_pick.NO_CANDIDATE == 3
    assert wg14_pick.main() == wg14_pick.NO_CANDIDATE


def test_wg14_pick_imports_without_evaluating_pep604_annotations():
    """`tuple[str, int] | None` is a TypeError at def time on Python < 3.10
    unless annotations are postponed (from __future__ import annotations
    keeps them as strings)."""
    assert isinstance(wg14_pick.pick.__annotations__.get("return"), str)


def _python_shim(rig, wg14_rc):
    """python3 first on PATH: the real interpreter, except wg14_pick.py,
    which exits `wg14_rc` (a crash when 1)."""
    shim = rig.bin / "python3"
    shim.write_text("#!/bin/bash\n"
                    f'case "$1" in *wg14_pick.py) echo "Traceback: boom" >&2; exit {wg14_rc} ;; esac\n'
                    f'exec "{sys.executable}" "$@"\n')
    shim.chmod(0o755)


def test_acq_c_reports_a_wg14_pick_crash_as_a_crash(rig):
    rig.serve("docs", b"<html></html>")            # the WG14 index URL ends in docs/
    _python_shim(rig, 1)
    p = rig.run("acquire", "c")
    assert p.returncode != 0 and "incomplete: c" in p.stderr, p.stderr
    assert "wg14_pick.py crashed (rc=1)" in p.stderr, p.stderr
    assert "no draft-sized candidate" not in p.stderr, p.stderr


def test_acq_c_reports_no_candidate_when_the_index_has_no_draft(rig):
    rig.serve("docs", b"<html></html>")            # no n####.pdf links at all
    p = rig.run("acquire", "c")
    assert p.returncode != 0 and "incomplete: c" in p.stderr, p.stderr
    assert "no draft-sized candidate found" in p.stderr, p.stderr
    assert "crashed" not in p.stderr, p.stderr


# --- Review 2026-12-25 (U073-5): size picks, the title page decides --------
# A big Technical Specification draft can outweigh the working draft, so the
# caller downloads candidates largest first and keeps the first whose title
# reads "Programming languages — C".
def _fake_pdf(title: str, hex16: bool = False) -> bytes:
    if hex16:
        t = b"<" + ("﻿" + title).encode("utf-16-be").hex().encode() + b">"
    else:
        t = b"(" + title.encode("latin-1") + b")"
    return b"%PDF-1.7\n1 0 obj << /Title " + t + b" >> endobj\n%%EOF\n"


TS_TITLE = ("Information technology - Programming languages, their environments "
            "and system software interfaces - Floating-point extensions for C")


def test_ranked_lists_every_draft_sized_candidate_largest_first(index, monkeypatch):
    sizes = dict(SIZES, **{"n3962.pdf": 5_000_000})
    monkeypatch.setattr(wg14_pick, "head_size",
                        lambda url, timeout=20.0: sizes.get(os.path.basename(url), 0))
    got = wg14_pick.ranked(open(index).read(), 40, 1_000_000)
    assert [os.path.basename(u) for u, _ in got] == ["n3962.pdf", "n3886.pdf"]


@pytest.mark.parametrize("title,hex16,want", [
    ("ISO/IEC 9899:202y (E) N3886 working draft Programming languages - C", False, 0),
    ("Programming languages — C", True, 0),
    ("Programming languages — C++", True, 4),
    (TS_TITLE, False, 4),
])
def test_check_reads_the_title(tmp_path, monkeypatch, title, hex16, want):
    monkeypatch.setattr(wg14_pick.shutil, "which", lambda name: None)   # no pdftotext
    f = tmp_path / "n.pdf"
    f.write_bytes(_fake_pdf(title, hex16))
    assert wg14_pick.check(str(f)) == want


def test_check_cannot_tell_without_text(tmp_path, monkeypatch):
    monkeypatch.setattr(wg14_pick.shutil, "which", lambda name: None)
    f = tmp_path / "n.pdf"
    f.write_bytes(b"%PDF-1.7\n1 0 obj << /Filter /FlateDecode >> stream\nxx\nendstream\n")
    assert wg14_pick.check(str(f)) == wg14_pick.CANNOT_TELL == 5


def _ranked_shim(rig, lines):
    """python3 first on PATH: `wg14_pick.py --all` prints `lines` (no HEAD
    requests), every other call is the real interpreter."""
    shim = rig.bin / "python3"
    out = "".join(f"{l}\\n" for l in lines)
    shim.write_text("#!/bin/bash\n"
                    f'if [[ "$1" == *wg14_pick.py && "$2" == --all ]]; then printf "{out}"; exit 0; fi\n'
                    f'exec "{sys.executable}" "$@"\n')
    shim.chmod(0o755)


def test_acq_c_skips_a_big_non_draft_for_the_next_largest(rig):
    rig.serve("docs", b"<html></html>")
    rig.serve("n3999.pdf", _fake_pdf(TS_TITLE))
    rig.serve("n3886.pdf", _fake_pdf("Programming languages — C", hex16=True))
    base = "https://www.open-std.org/jtc1/sc22/wg14/www/docs/"
    _ranked_shim(rig, [f"{base}n3999.pdf\t5000000", f"{base}n3886.pdf\t3400000"])
    p = rig.run("acquire", "c")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "n3999.pdf is not the C working draft" in p.stderr
    c = rig.lib / "c"
    assert not (c / "n3999.pdf").exists() and (c / "n3886.pdf").exists()
    man = json.loads((c / "manifest.json").read_text())["artifacts"]
    assert set(man) == {"n3886.pdf"} and "title page reads" in man["n3886.pdf"]["describes"]


def test_acq_c_refuses_when_no_candidate_is_the_draft(rig):
    rig.serve("docs", b"<html></html>")
    rig.serve("n3999.pdf", _fake_pdf(TS_TITLE))
    _ranked_shim(rig, ["https://www.open-std.org/jtc1/sc22/wg14/www/docs/n3999.pdf\t5000000"])
    p = rig.run("acquire", "c")
    assert p.returncode != 0 and "passed the title check" in p.stderr, p.stderr
    assert not (rig.lib / "c" / "n3999.pdf").exists()


# --- Review 2026-12-25 (U066-14): the Go spec of the INSTALLED toolchain ----
def _fake_go(rig, version):
    go = rig.bin / "go"
    go.write_text("#!/bin/bash\n"
                  f'case "$1" in version) echo "go version {version} linux/amd64" ;; '
                  'env) echo /usr/lib/go ;; esac\n')
    go.chmod(0o755)


def test_acq_go_fetches_the_spec_of_the_installed_tag(rig):
    _fake_go(rig, "go1.23.4")
    rig.serve("go_spec.html", b"<html>spec</html>")
    p = rig.run("acquire", "go")
    assert p.returncode == 0, p.stdout + p.stderr
    assert any("/golang/go/go1.23.4/doc/go_spec.html" in c for c in rig.curl_calls()), rig.curl_calls()
    assert not any("/master/" in c for c in rig.curl_calls())
    man = json.loads((rig.lib / "go" / "manifest.json").read_text())["artifacts"]["go_spec.html"]
    assert "tag go1.23.4" in man["describes"] and "go1.23.4" in man["source_url"]


def test_acq_go_falls_back_to_master_for_a_devel_build_and_says_so(rig):
    _fake_go(rig, "devel go1.25-abcdef")
    rig.serve("go_spec.html", b"<html>spec</html>")
    p = rig.run("acquire", "go")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "spec comes from master" in p.stderr
    man = json.loads((rig.lib / "go" / "manifest.json").read_text())["artifacts"]["go_spec.html"]
    assert "/master/" in man["source_url"] and "NOT the installed toolchain" in man["describes"]
