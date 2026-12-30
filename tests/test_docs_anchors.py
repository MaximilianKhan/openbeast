"""Every in-repo Markdown link with a #section anchor under docs/, and in the
root AGENTS.md, README.md and CONTRIBUTING.md, points at a heading that
exists (review 1124: two links named section numbers that had moved,
HARNESS_NOTES -> V5_INKLING2 §11 and STRATA -> DECISIONS §6).

GitHub's slug rule: lower-case, drop backticks and punctuation other than
'-' and '_', spaces to '-', a repeated heading gets -1, -2, ...
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINK = re.compile(r"\]\(([^)\s#]*\.md)?#([^)\s]+)\)")
FILE_LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)\s]*)?\)")
#: Dated records: their links are not kept current, so they are not sources.
DATED = ("archive", "reports", "reviews")


def _slug(h: str) -> str:
    h = re.sub(r"`", "", h.strip().lower())
    h = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", h)
    h = re.sub(r"[^\w\- ]", "", h)
    return h.replace(" ", "-")


def _anchors(path: Path, cache: dict) -> set:
    if path not in cache:
        out, seen, fence = set(), {}, False
        for ln in path.read_text(errors="ignore").splitlines():
            if ln.startswith("```"):
                fence = not fence
            if fence:
                continue
            m = re.match(r"#{1,6}\s+(.*?)\s*#*\s*$", ln)
            if m:
                s = _slug(m.group(1))
                n = seen.get(s, 0)
                seen[s] = n + 1
                out.add(s if n == 0 else f"{s}-{n}")
            out.update(re.findall(r'<a (?:name|id)="([^"]+)"', ln))
        cache[path] = out
    return cache[path]


def test_slug_rule():
    assert _slug("12. The improved arm I_T3 (2026-11-24)") == "12-the-improved-arm-i_t3-2026-11-24"
    assert _slug("11. Basalt PR #632 as our local patch for Inkling") == \
        "11-basalt-pr-632-as-our-local-patch-for-inkling"


def _section_sources():
    """All of docs/ (the dated directories included) and the three root pages,
    whose long default-model slugs break whenever such a heading is renamed."""
    yield from sorted((ROOT / "docs").rglob("*.md"))
    for name in ("AGENTS.md", "README.md", "HANDBOOK.md", "CONTRIBUTING.md"):
        if (ROOT / name).exists():
            yield ROOT / name


def test_docs_section_links_resolve():
    cache, bad = {}, []
    for p in _section_sources():
        for m in LINK.finditer(p.read_text(errors="ignore")):
            tgt = (p.parent / m.group(1)).resolve() if m.group(1) else p
            if not tgt.exists():
                continue          # a missing file is test_docs_file_links_resolve's
            if m.group(2) not in _anchors(tgt, cache):
                bad.append(f"{p.relative_to(ROOT)} -> {m.group(1) or ''}#{m.group(2)}")
    assert not bad, "broken section links:\n" + "\n".join(bad)


def _prose(text: str) -> str:
    """The text without fenced blocks and inline code spans (a `](a.md)` in
    an example is not a link)."""
    out, fence = [], False
    for ln in text.splitlines():
        if ln.lstrip().startswith("```"):
            fence = not fence
            continue
        if not fence:
            out.append(re.sub(r"`[^`]*`", "", ln))
    return "\n".join(out)


def _link_sources():
    docs = ROOT / "docs"
    for p in sorted(docs.rglob("*.md")):
        if p.relative_to(docs).parts[0] not in DATED:
            yield p
    for name in ("AGENTS.md", "README.md", "HANDBOOK.md", "CONTRIBUTING.md"):
        if (ROOT / name).exists():
            yield ROOT / name


def test_prose_drops_code():
    assert "a.md" not in _prose("see `[x](a.md)`\n```\n[y](a.md)\n```\n")
    assert FILE_LINK.findall(_prose("[x](b.md#sec) and [y](c/d.png)")) == ["b.md", "c/d.png"]


def test_docs_file_links_resolve():
    """Every relative link in the live docs (docs/ outside the dated
    directories, and the root AGENTS.md, README.md and CONTRIBUTING.md)
    names a file or directory that exists. research/ is not walked: its
    paper sections use figure paths relative to the built paper."""
    bad = []
    for p in _link_sources():
        for tgt in FILE_LINK.findall(_prose(p.read_text(errors="ignore"))):
            if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", tgt) or tgt.startswith(("/", "<")):
                continue          # a URL, a site path or a placeholder
            if not (p.parent / tgt).exists():
                bad.append(f"{p.relative_to(ROOT)} -> {tgt}")
    assert not bad, "links to files that do not exist:\n" + "\n".join(bad)


def _tracked_docs():
    """docs/**/*.md as git tracks it (a page not yet committed is not held to
    the map); every file on disk when git is not there."""
    import subprocess
    docs = ROOT / "docs"
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", "docs"],
                             capture_output=True, check=True, timeout=30).stdout.decode()
        paths = [ROOT / f for f in out.split("\0") if f.endswith(".md")]
        if paths:
            return sorted(p for p in paths if p.exists())
    except (OSError, subprocess.SubprocessError):
        pass
    return sorted(docs.rglob("*.md"))


def test_docs_map_lists_every_doc():
    """docs/README.md says it lists every document in docs/ (review U019-5:
    12 reports had gone missing from it). Every docs/**/*.md outside
    archive/ (which has its own index, archive/README.md) is linked from it."""
    docs = ROOT / "docs"
    linked = {(docs / t).resolve() for t in FILE_LINK.findall(_prose((docs / "README.md").read_text()))
              if not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", t)}
    missing = [str(p.relative_to(docs)) for p in _tracked_docs()
               if p != docs / "README.md" and p.relative_to(docs).parts[0] != "archive"
               and p.resolve() not in linked]
    assert not missing, "docs/README.md does not link:\n" + "\n".join(missing)


def test_offline_entry_pages_name_the_spark_default():
    """The pages an operator or the offline local model reads first name the
    Spark pair's default as evals/boards/v5/board.json records it (review
    U019-1 / U020-3: they still called the rollback the default a week after
    the switch). The served id is the model name before its first ' ('."""
    import json
    board = json.loads((ROOT / "evals" / "boards" / "v5" / "board.json").read_text())
    run = next(d["run"] for d in board["defaults"] if d["platform"] == "spark-pair")
    model = next(r["model"] for r in board["runs"] if r["id"] == run)
    served = model.split(" (")[0]
    for page in ("OPENBEAST-SERVING.md", "SELF_DEVELOPMENT.md", "COMMANDS.md", "BEAST_ISLAND.md", "README.md"):
        text = (ROOT / "docs" / page).read_text()
        assert served in text, f"docs/{page} does not name the Spark default {served}"
