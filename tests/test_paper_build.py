"""The lowrank paper's build scripts (research/lowrank/paper/final): the checks
that stop a rebuild from printing something wrong. No typst or tectonic needed."""
import importlib
import io
import json
import pathlib
import subprocess
import sys

import pytest

FINAL = pathlib.Path(__file__).resolve().parent.parent / "research/lowrank/paper/final"
sys.path.insert(0, str(FINAL))
build = importlib.import_module("build")
latex = importlib.import_module("latex")
fetch_refs = importlib.import_module("fetch_refs")


def test_refs_json_is_in_first_citation_order():
    # build.py refuses a refs.json whose order drifted from the text's; keep the committed one current.
    entries = json.loads((FINAL / "refs.json").read_text())
    assert [e["id"] for e in entries] == fetch_refs.cited()
    assert [e["n"] for e in entries] == list(range(1, len(entries) + 1))


def test_missing_named_source_stops_the_build(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "ROOT", tmp_path)
    with pytest.raises(SystemExit, match="JOURNAL.md"):
        build.tag_for("research/lowrank/JOURNAL.md, 2026-08-04")
    with pytest.raises(SystemExit, match="experiments/99-nowhere"):
        build.tag_for("experiments/99-nowhere/README.md")


def test_free_text_pieces_add_no_tag_and_keep_the_marker():
    out = build.sources("text [source: research/lowrank/JOURNAL.md, 2026-08-04 T1.12]")
    assert out == "text\x05journal\x06"


def test_citation_counts_as_its_printed_width():
    cited = "a " + latex.CITE0 + "2403.07378" + latex.CITE1
    assert latex.width(cited) == latex.width("a [00]")


def test_appendix_reference_needs_a_heading():
    md = "## A.4 Further descent\n\nSee (A.4) and §2.\n\n# 2. Method\n\nText.\n"
    tex = latex.document(md, "", "", [], "T", "A", "X", "D")
    assert r"\hyperref[sec:A.4]{A.4}" in tex and r"\label{sec:A.4}" in tex
    with pytest.raises(SystemExit, match="B.4"):
        latex.document(md.replace("(A.4)", "(B.4)"), "", "", [], "T", "A", "X", "D")


def test_failed_fetch_keeps_the_saved_responses(tmp_path, monkeypatch):
    raw = tmp_path / "refs"
    raw.mkdir()
    (raw / "arxiv-01.xml").write_text("saved")
    monkeypatch.setattr(fetch_refs, "RAW", raw)
    monkeypatch.setattr(fetch_refs.time, "sleep", lambda s: None)
    short = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry/></feed>'     # 1 entry for 2 ids
    monkeypatch.setattr(fetch_refs.urllib.request, "urlopen", lambda req, timeout: io.BytesIO(short))
    with pytest.raises(SystemExit, match="1 entries for 2 ids"):
        fetch_refs.fetch(["2403.07378", "1012.0197"])
    assert (raw / "arxiv-01.xml").read_text() == "saved"
    assert [p.name for p in raw.iterdir()] == ["arxiv-01.xml"]


def test_fetch_uses_https():
    assert fetch_refs.API.startswith("https://")


def test_strip_notes_refuses_to_overwrite_sections(tmp_path):
    # Run a copy beside a scratch sections/ and draft/, so a broken guard can never
    # overwrite the real sections/ from the outdated drafts.
    final = tmp_path / "final"
    (final / "sections").mkdir(parents=True)
    (final / "sections" / "01-introduction.md").write_text("revised\n")
    (tmp_path / "draft").mkdir()
    (tmp_path / "draft" / "01-introduction.md").write_text("old draft\n")
    script = final / "strip_notes.py"
    script.write_text((FINAL / "strip_notes.py").read_text())
    r = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
    assert r.returncode != 0 and "one-time migration" in r.stderr
    assert (final / "sections" / "01-introduction.md").read_text() == "revised\n"
