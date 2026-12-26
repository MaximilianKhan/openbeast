#!/usr/bin/env python3
"""beast-docs — the platform documentation mirror (docs/BEAST_DOCS.md).

Hermetic: a stub HTTP server on 127.0.0.1 serves synthetic DocC JSON,
Android-shaped markdown + llms.txt and a DevSite-shaped HTML page from
tests/fixtures/beast_docs/ (synthetic text — no publisher's content is
committed). Nothing here touches the network.

Pinned:
  * the adapters, by golden markdown (DocC JSON, HTML, the markdown cleanup)
  * incremental sync: an unchanged ETag is a 304 and rewrites nothing; an
    unchanged body without validators rewrites nothing either; a changed one
    does; a fresh page is not re-requested; an interrupted crawl resumes
  * outages: an unreachable robots.txt or repeated transport failures stop
    the sync with its queue intact; transient page failures and the page in
    flight are kept for the next sync; `complete` means nothing is left
  * politeness and scope: robots.txt refusal (page and JSON URL), a robots
    5xx refuses the whole host, redirects off the source's hosts are refused,
    a private address is refused without the explicit opt-in; scope and
    robots are decided on the NORMALIZED URL (dot segments, %2e) and the
    port is part of the host
  * the terms gate on sources that need one, for sync and live --save
  * the adapters under drift: wrong-shape DocC JSON, deep HTML nesting,
    omitted end tags, code inside list items
  * search ranking (exact title first; FTS5 and the fallback scan agree,
    each really used), a mode flip rebuilds, a read-only store searches,
    index lookups do not scan, manifests are parsed once per reader
  * offline / island: sync refuses, live falls back to the mirror and says
    so, with zero requests; an empty OPENBEAST_OFFLINE falls through to the
    conf file
  * the tarball round trip, and its refusals (bad hash, tampered member,
    unsafe member, a swap after the hash, a bomb, too many members)
  * the CLI end to end, and the shipped sources.toml

Run: python3 -m pytest tests/test_beast_docs.py -q
"""
from __future__ import annotations

import hashlib
import http.server
import io
import json
import os
import subprocess
import sys
import tarfile
import threading
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS = os.path.join(REPO, "agents")
FIX = os.path.join(REPO, "tests", "fixtures", "beast_docs")
GOLDEN = os.path.join(FIX, "golden")
if AGENTS not in sys.path:
    sys.path.insert(0, AGENTS)

from docs import api, config as C, docc, htmlmd as H, net, store as ST, sync as S  # noqa: E402

UPDATE_GOLDEN = os.environ.get("BEAST_DOCS_UPDATE_GOLDEN") == "1"


def golden(name: str, text: str) -> None:
    path = os.path.join(GOLDEN, name)
    if UPDATE_GOLDEN:
        os.makedirs(GOLDEN, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    with open(path, encoding="utf-8") as fh:
        assert text == fh.read(), f"{name} drifted (BEAST_DOCS_UPDATE_GOLDEN=1 to accept)"


# ── the stub server ──────────────────────────────────────────────────────

class Stub:
    """Serves the fixture tree. DocC: /tutorials/data/documentation/<p>.json
    -> docc/<p>.json; everything else -> android/<path>. ETag = sha of the
    body (off with etag=False, as Android's .md.txt sends none)."""

    def __init__(self):
        self.requests: list = []        # (path, headers dict)
        self.robots = "User-agent: *\nDisallow: /private/\n"
        self.robots_status = 200
        self.overrides: dict = {}       # path -> bytes
        self.redirects: dict = {}       # path -> location
        self.status: dict = {}          # path -> HTTP error status to answer with
        self.slow: dict = {}            # path -> seconds to stall half-way through the body
        self.etag = True
        stub = self

        class H_(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                stub.requests.append((self.path, dict(self.headers)))
                path = self.path.split("?", 1)[0]
                if path in stub.status:
                    self.send_response(stub.status[path])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if path in stub.redirects:
                    self.send_response(302)
                    self.send_header("Location", stub.redirects[path])
                    self.end_headers()
                    return
                if path == "/robots.txt":
                    body = stub.robots.encode()
                    self.send_response(stub.robots_status)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                body = stub.overrides.get(path)
                if body is None:
                    if path.startswith("/tutorials/data/documentation/"):
                        f = os.path.join(FIX, "docc", path[len("/tutorials/data/documentation/"):])
                    else:
                        f = os.path.join(FIX, "android", path.lstrip("/"))
                    f = os.path.normpath(f)
                    if not f.startswith(FIX) or not os.path.isfile(f):
                        self.send_response(404)
                        self.end_headers()
                        return
                    with open(f, "rb") as fh:
                        body = fh.read()
                etag = '"' + hashlib.sha256(body).hexdigest()[:16] + '"'
                if stub.etag and self.headers.get("If-None-Match") == etag:
                    self.send_response(304)
                    self.send_header("ETag", etag)
                    self.end_headers()
                    return
                self.send_response(200)
                ctype = ("application/json" if path.endswith(".json") else
                         "text/markdown" if path.endswith(".md.txt") else "text/html")
                self.send_header("Content-Type", ctype)
                if stub.etag:
                    self.send_header("ETag", etag)
                    self.send_header("Last-Modified", "Mon, 26 Oct 2026 05:37:49 GMT")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if path in stub.slow:
                    half = len(body) // 2
                    self.wfile.write(body[:half])
                    self.wfile.flush()
                    time.sleep(stub.slow[path])
                    body = body[half:]
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H_)
        self.port = self.httpd.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.hostport = f"127.0.0.1:{self.port}"         # hosts entries carry the port
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def paths(self):
        return [p for p, _h in self.requests]

    def close(self):
        self.httpd.shutdown()


SOURCES = """
[[source]]
name = "swiftui"
title = "Test SwiftUI"
adapter = "apple-docc-json"
hosts = ["{host}"]
roots = ["{base}/documentation/swiftui"]
allow_prefixes = ["/documentation/swiftui"]
max_pages = 50
max_depth = 4
delay = 0.0
refresh_days = 30
license = "synthetic fixture"
{ack}

[[source]]
name = "android-compose"
title = "Test Compose"
adapter = "markdown"
hosts = ["{host}"]
roots = ["{base}/develop/ui/compose/lists"]
discovery = "llms-txt"
index_url = "{base}/develop/ui/llms.txt"
allow_prefixes = ["/develop/ui/compose"]
max_pages = 50
max_depth = 3
delay = 0.0
refresh_days = 30
license = "synthetic fixture"

[[source]]
name = "html-site"
title = "Test HTML"
adapter = "html"
hosts = ["{host}"]
roots = ["{base}/page.html"]
allow_prefixes = ["/page.html"]
max_pages = 5
max_depth = 0
delay = 0.0
refresh_days = 30
content_selectors = ["div.devsite-article-body"]
strip_selectors = [".nocontent"]
"""


@pytest.fixture
def stub():
    s = Stub()
    yield s
    s.close()


@pytest.fixture
def env(tmp_path, monkeypatch, stub):
    """A throwaway store + sources file pointed at the stub."""
    src = tmp_path / "sources.toml"
    src.write_text(SOURCES.format(base=stub.base, host=stub.hostport, ack=""))
    monkeypatch.setenv("OPENBEAST_DOCS_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("OPENBEAST_DOCS_SOURCES", str(src))
    monkeypatch.setenv("OPENBEAST_DOCS_ALLOW_PRIVATE", "1")
    monkeypatch.setenv("OPENBEAST_OFFLINE", "false")
    monkeypatch.setenv("OPENBEAST_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.delenv("OPENBEAST_DOCS_NO_FTS", raising=False)
    net.LIVE_ROBOTS.clear()                 # ports are reused across tests; robots differ
    return {"tmp": tmp_path, "stub": stub, "sources": src}


def _sync(name, **kw):
    src = C.load_sources()[name]
    return S.sync(src, ST.Store(), log=lambda *_a: None, **kw)


# ── adapters (golden) ────────────────────────────────────────────────────

def _docc(name):
    with open(os.path.join(FIX, "docc", name)) as fh:
        return json.load(fh)


def test_docc_symbol_golden():
    title, md = docc.to_markdown(_docc("swiftui/navigationstack.json"),
                                 "https://developer.apple.com/documentation/swiftui/navigationstack")
    assert title == "NavigationStack"
    golden("navigationstack.md", md)
    # the load-bearing pieces, so a golden refresh cannot quietly drop them
    assert "```swift\nstruct NavigationStack<Data, Root> where Root : View\n```" in md
    assert "**Availability:** iOS 16.0+ · macOS 13.0+ · visionOS 1.0+ (beta)" in md
    assert "- `root` — The view at the bottom of the stack." in md
    assert "> **Note:** The root view cannot be popped." in md
    assert "| iOS | Pushes \\| slides |" in md
    assert "[image: A diagram of a stack]" in md
    assert "<https://developer.apple.com/documentation/swiftui/navigationview>" in md


def test_docc_deprecation_is_loud_and_grouped():
    _t, md = docc.to_markdown(_docc("swiftui/navigationview.json"))
    assert "**DEPRECATED:** iOS 26.0, macOS 26.0 — use NavigationStack instead" in md
    assert "> Use `NavigationStack` instead." in md
    assert docc.summary(_docc("swiftui/navigationview.json"))["deprecated"] is True
    golden("navigationview.md", md)


def test_docc_url_mapping_and_links():
    assert docc.json_url("https://developer.apple.com/documentation/SwiftUI/View/navigationDestination(for:destination:)") == \
        "https://developer.apple.com/tutorials/data/documentation/swiftui/view/navigationdestination(for:destination:).json"
    links = docc.links(_docc("swiftui.json"), "https://developer.apple.com/documentation/swiftui")
    assert links[0] == "https://developer.apple.com/documentation/swiftui/navigationstack"   # topics first
    assert "https://developer.apple.com/documentation/uikit/elsewhere" in links              # scope is sync's job


def test_html_adapter_golden():
    with open(os.path.join(FIX, "android", "page.html")) as fh:
        html = fh.read()
    r = H.html_to_markdown(html, ["div.devsite-article-body"], [".nocontent"])
    assert r["title"] == "Lazy lists"                       # hidden chrome in the h1 dropped
    assert r["updated"] == "2026-11-14"
    md = r["markdown"]
    golden("page.html.md", md)
    assert '```kotlin\nLazyColumn {\n    items(100) { Text("Row $it") }\n}\n```' in md   # not flattened
    for gone in ("View on GitHub", "invisible chrome", "Copy", "analytics", "Nav only link",
                 "Bookmark this page", "color: red"):
        assert gone not in md, gone
    assert "> **Note:** keys must be stable." in md
    assert "  1. nested one" in md
    links = H.html_links(html, "https://developer.android.com/develop/ui/compose/lists")
    assert "https://developer.android.com/develop/ui/compose/state" in links   # ?hl= and #frag gone


def test_markdown_adapter_cleanup():
    with open(os.path.join(FIX, "android", "develop", "ui", "compose", "lists.md.txt")) as fh:
        raw = fh.read()
    r = H.clean_markdown(raw, "Lists and grids", "Display collections.")
    md = r["markdown"]
    golden("lists.md", md)
    assert md.startswith("# Lists and grids\n\n> Display collections.\n")
    assert "Documentation index" not in md and "<br />" not in md
    assert "Use `LazyColumn` for long lists" in md            # link -> text, nested parens handled
    assert "items(messages, key = { it.id })" in md
    links = H.markdown_links(raw, "https://developer.android.com/develop/ui/compose/lists.md.txt")
    assert "https://developer.android.com/develop/ui/compose/state" in links
    assert any("LazyColumn.composable" in u and not u.endswith(".md.txt") for u in links)


def test_docc_tolerates_schema_drift():
    for bad in ([], None, "x", 3):
        with pytest.raises(ValueError, match="not a DocC RenderNode"):
            docc.to_markdown(bad)
        assert docc.links(bad) == []
    title, md = docc.to_markdown({
        "metadata": {"title": "T", "modules": ["not-a-dict"], "platforms": "nope"},
        "primaryContentSections": ["x", {"kind": "content", "content": [
            {"type": "heading", "level": "two", "text": "H"},
            {"type": "unorderedList", "items": ["x", {"content": [
                {"type": "paragraph", "inlineContent": [{"type": "text", "text": "ok"}]}]}]},
            {"type": "table", "rows": ["x", [[{"type": "paragraph"}]]]}]}],
        "topicSections": ["x", {"title": "G", "identifiers": [3, "doc://a"]}],
        "references": []})
    assert title == "T" and "## H" in md and "- ok" in md and "### G" in md


def test_code_inside_list_items_keeps_its_shape():
    html = ("<main><ol><li><p>Add this:</p><pre><code class='language-kotlin'>fun a() {\n"
            "    if (x) {\n\n        b()\n    }\n}</code></pre></li>"
            "<li>Then:<ul><li>nested<pre>x = 1\n\ny = 2</pre></li></ul></li></ol></main>")
    md = H.html_to_markdown(html)["markdown"]
    assert ("1. Add this:\n"
            "   ```kotlin\n"
            "   fun a() {\n"
            "       if (x) {\n"
            "\n"
            "           b()\n"
            "       }\n"
            "   }\n"
            "   ```\n"
            "2. Then:\n"
            "   - nested\n"
            "     ```\n"
            "     x = 1\n"
            "\n"
            "     y = 2\n"
            "     ```\n") in md, md
    _t, md = docc.to_markdown({"metadata": {"title": "T"}, "primaryContentSections": [
        {"kind": "content", "content": [{"type": "unorderedList", "items": [{"content": [
            {"type": "paragraph", "inlineContent": [{"type": "text", "text": "Do:"}]},
            {"type": "codeListing", "syntax": "swift",
             "code": ["func a() {", "    b()", "", "", "    c()", "}"]}]}]}]}]})
    assert ("- Do:\n  ```swift\n  func a() {\n      b()\n\n\n      c()\n  }\n  ```\n") in md, md


def test_html_omitted_end_tags_close_implicitly():
    md = H.html_to_markdown("<main><ul><li>one<li>two<li>three</ul>"
                            "<table><tr><th>a<th>b<tr><td>c<td>d</table>"
                            "<dl><dt>term<dd>def<dt>t2<dd>d2</dl>"
                            "<p>first<p>second<div>block</div></main>")["markdown"]
    assert "- one\n- two\n- three\n" in md, md
    assert "| a | b |\n|---|---|\n| c | d |\n" in md, md
    assert md.count("| c | d |") == 1
    assert "**term**\n: def\n\n**t2**\n: d2" in md, md
    assert "first\n\nsecond\n\nblock" in md, md


def test_html_adapter_survives_pathological_nesting():
    for tag in ("span", "div", "x-w"):
        html = "<main>" + f"<{tag}>" * 5000 + "deep text<pre>code()</pre>" + f"</{tag}>" * 5000 + \
               "<p>after</p></main>"
        t = time.monotonic()
        md = H.html_to_markdown(html)["markdown"]
        assert time.monotonic() - t < 5, tag
        assert "deep text" in md and "code()" in md and "after" in md, tag


def test_one_unrenderable_page_is_an_error_not_an_aborted_sync(env):
    env["stub"].overrides["/tutorials/data/documentation/swiftui/view.json"] = b"[]"
    st = _sync("swiftui")                                       # does not raise
    assert st["errors"] == 1 and st["new"] >= 3
    assert ST.Store().load("swiftui")["sync_complete"] is True
    src = C.load_sources()["html-site"]
    with pytest.raises(S.SyncError, match="not a DocC RenderNode"):
        S.render(C.load_sources()["swiftui"], "u", b"null")
    out = S.render(src, env["stub"].base + "/page.html", b"<main>" + b"<b>" * 3000 + b"x</main>")
    assert "x" in out["markdown"]


def test_llms_index_and_sitemap_parsing():
    with open(os.path.join(FIX, "android", "develop", "ui", "llms.txt")) as fh:
        entries = H.llms_index(fh.read(), "https://developer.android.com/develop/ui/llms.txt")
    assert entries[0] == ("https://developer.android.com/develop/ui/compose/lists", "Lists and grids",
                          "Display collections with lazy lists and grids.")
    locs, is_index = H.sitemap_locs('<?xml version="1.0"?><sitemapindex><sitemap><loc>https://a/x.xml</loc>'
                                    '</sitemap></sitemapindex>')
    assert is_index and locs == ["https://a/x.xml"]


def test_llms_index_keeps_entries_that_have_no_description():
    """kotlinlang.org, huggingface.co and modelcontextprotocol.io list pages
    with no `: description`. The entry pattern used `\\s`, which also matches
    the newline: each such entry swallowed the next line as its description
    and every second page of the index was never discovered."""
    text = ("# Docs\n\n- [A](https://h.example/docs/a.md)\n- [B](https://h.example/docs/b.md)\n"
            "* [C](https://h.example/docs/c.md): third\n- (https://h.example/docs/untitled.md)\n")
    assert H.llms_index(text, "https://h.example/llms.txt", ".md") == [
        ("https://h.example/docs/a", "A", ""), ("https://h.example/docs/b", "B", ""),
        ("https://h.example/docs/c", "C", "third")]


def _src(adapter="markdown", suffix=".md", roots=("https://h.example/docs",), allow=("/docs",)):
    return C.Source(name="t", title="T", adapter=adapter, hosts=["h.example"], roots=list(roots),
                    allow_prefixes=list(allow), markdown_suffix=suffix)


def test_one_page_has_one_key():
    """The same page must not be mirrored twice because two links spell it
    differently: http vs https (Android's markdown does), a trailing slash
    or the markdown suffix (the request is the same either way)."""
    md = _src()
    for spelling in ("https://h.example/docs/x", "https://h.example/docs/x/", "http://h.example/docs/x",
                     "https://h.example/docs/x.md", "https://h.example/docs/x?hl=en#top"):
        assert S.page_url(md, spelling) == "https://h.example/docs/x", spelling
    assert S.page_url(md, "https://h.example/") == "https://h.example/"
    assert S.page_url(md, "https://user@h.example/docs/x") == ""
    html = _src(adapter="html")
    assert S.page_url(html, "http://h.example/docs/x/") == "https://h.example/docs/x/"   # a real path there
    assert S.page_url(html, "https://h.example/docs/x.md") == "https://h.example/docs/x.md"
    plain = _src(roots=("http://h.example/docs",))          # an http-only intranet site stays http
    assert S.page_url(plain, "http://h.example/docs/x/") == "http://h.example/docs/x"


def test_links_to_files_that_are_not_pages_are_not_queued():
    """A manual that links its own PDF, a README that links a source file:
    following one costs a request and yields a 404 or megabytes of binary."""
    src = _src()
    links = ["https://h.example/docs/a/", "https://h.example/docs/a", "https://h.example/docs/shot.PNG",
             "https://h.example/docs/manual.pdf", "https://h.example/docs/server.cpp",
             "https://h.example/docs/chat.mjs", "https://h.example/blog/post",
             "https://h.example/docs/SharedTransitionScope.PlaceHolderSize",
             "https://h.example/docs/init(_:)"]
    assert S.page_links(src, links) == ["https://h.example/docs/a",
                                        "https://h.example/docs/SharedTransitionScope.PlaceHolderSize",
                                        "https://h.example/docs/init(_:)"]
    assert H.is_asset("https://h.example/dgx-spark.pdf") and not H.is_asset("https://h.example/a.html")


def test_markdown_page_without_a_heading_is_named_after_its_url():
    """Android's .md.txt pages have no H1; without an index title they were
    all "(untitled)", which made every search hit look the same."""
    src = _src()
    out = S.render(src, "https://h.example/docs/build/first-app", b"Body text.\n")
    assert out["title"] == "First app" and out["markdown"].startswith("# First app\n")
    out = S.render(src, "https://h.example/docs/x", b"Body.\n", {"title": "From the index"})
    assert out["title"] == "From the index"
    assert H.title_from_url("https://h.example/docs/Config_Reference.html") == "Config Reference"


def test_index_pointer_before_the_heading_is_dropped():
    """Mintlify sites (ComfyUI, MCP) put a three-line note before the H1.
    Left in, the page did not start with its heading and got a second one."""
    body = ("> ## Documentation Index\n> Fetch the complete documentation index at: https://h.example/llms.txt\n"
            "> Use this file to discover all available pages before exploring further.\n\n"
            "# Server routes\n\n> A real quote stays.\n\nText.\n")
    r = H.clean_markdown(body, "hint")
    assert r["title"] == "Server routes"
    assert r["markdown"] == "# Server routes\n\n> A real quote stays.\n\nText.\n"


def test_html_description_that_is_leaked_markup_is_dropped():
    page = ('<html><head><meta name="description" content="&lt;ThemedImage"></head>'
            '<body><main><h1>Start</h1><p>Body.</p></main></body></html>')
    assert H.html_to_markdown(page)["markdown"] == "# Start\n\nBody.\n"


# ── config ───────────────────────────────────────────────────────────────

def test_shipped_sources_file_is_valid():
    srcs = C.load_sources(C.DEFAULT_SOURCES)
    assert {"swiftui", "uikit", "swift", "xcode", "android-compose", "android-build"} <= set(srcs)
    for s in srcs.values():
        assert s.license, f"{s.name}: every source states its licence"
        for r in s.roots:
            assert s.in_scope(r)
    assert all(srcs[n].requires_ack for n in ("swiftui", "uikit", "swift", "xcode", "app-review"))
    assert not srcs["swift"].in_scope("https://developer.apple.com/documentation/swiftui/view")
    # The stack OpenBeast itself runs on (2026-11-29).
    assert {"opencode", "llama-cpp", "vllm", "comfyui", "fastapi", "open-webui", "mcp", "docker",
            "dgx-spark", "hf-hub", "searxng"} <= set(srcs)
    # Exactly the sources whose publisher restricts copying are gated.
    assert {n for n, s in srcs.items() if s.requires_ack} == {
        "swiftui", "uikit", "swift", "xcode", "app-review", "dgx-spark"}
    for s in srcs.values():
        assert s.robots_note and "not yet checked" not in s.robots_note, s.name
        assert all(r.startswith("https://") for r in s.roots), s.name
    # Scope fences that a wrong prefix would silently open.
    assert not srcs["opencode"].in_scope("https://opencode.ai/de/docs/config/")
    assert not srcs["vllm"].in_scope("https://docs.vllm.ai/en/latest/api/vllm/engine/")
    assert not srcs["mcp"].in_scope("https://modelcontextprotocol.io/specification/draft/index")
    assert srcs["mcp"].in_scope("https://modelcontextprotocol.io/specification/2099-01-01/index")
    assert not srcs["klipper"].in_scope("https://www.klipper3d.org/zh/Overview.html")
    assert not srcs["llama-cpp"].in_scope("https://raw.githubusercontent.com/other/repo/master/README")
    assert not srcs["comfyui"].in_scope("https://docs.comfy.org/ja/development/overview")
    # The guide and the skill state the count and the names: keep them true.
    with open(os.path.join(REPO, "docs", "BEAST_DOCS.md"), encoding="utf-8") as fh:
        guide = fh.read()
    with open(os.path.join(REPO, "skills", "platform-docs", "SKILL.md"), encoding="utf-8") as fh:
        skill = fh.read()
    assert f"ships with {len(srcs)} sources" in guide
    for name in srcs:
        assert f"`{name}`" in guide, f"{name} is missing from docs/BEAST_DOCS.md"
        assert f"`{name}`" in skill, f"{name} is missing from the platform-docs skill"


def test_toml_subset_parser_on_its_own():
    """Runs on EVERY interpreter — the parity test below skips where there is
    no tomllib, which is exactly the 3.9 path the subset parser exists for."""
    text = (
        '# a comment\n'
        'top = "x"\n'
        '[[source]]\n'
        'name = "a"   # trailing comment\n'
        'title = "Has # hash and \\"quotes\\""\n'
        'hosts = ["h1", "h2:8443"]\n'
        'roots = [\n'
        '  "https://h1/a",  # one\n'
        '  "https://h1/b",\n'
        ']\n'
        'max_pages = 30\n'
        'delay = 1.5\n'
        'requires_ack = true\n'
        'deny_prefixes = []\n'
        '\n'
        '[[source]]\n'
        'name = "b"\n'
        'max_depth = -1\n'
        'requires_ack = false\n')
    assert C.parse_toml_subset(text) == {
        "top": "x",
        "source": [
            {"name": "a", "title": 'Has # hash and "quotes"', "hosts": ["h1", "h2:8443"],
             "roots": ["https://h1/a", "https://h1/b"], "max_pages": 30, "delay": 1.5,
             "requires_ack": True, "deny_prefixes": []},
            {"name": "b", "max_depth": -1, "requires_ack": False}]}
    srcs = [s for s in C.parse_toml_subset(open(C.DEFAULT_SOURCES).read())["source"]]
    assert {"swiftui", "android-compose"} <= {s["name"] for s in srcs}
    for bad in ('[table]\nx = 1\n', 'x = 2020-01-01\n', '[[source]]\nname = "a"\nname = "b"\n',
                'x = [\n"unterminated"\n', "x = 'single'\n",
                # a repeated MULTI-LINE key is a duplicate too (tomllib refuses it)
                '[[source]]\nhosts = [\n  "a",\n]\nhosts = [\n  "b",\n]\n',
                '[[source]]\nhosts = ["a"]\nhosts = [\n  "b",\n]\n'):
        with pytest.raises(C.ConfigError, match="duplicate|unterminated|unsupported|only|bad"):
            C.parse_toml_subset(bad)
    # brackets inside a string are text, not array structure
    assert C.parse_toml_subset('x = ["a[href", "b"]\ny = [\n  "c]",\n  "d[",\n]\n') == {
        "x": ["a[href", "b"], "y": ["c]", "d["]}


def test_toml_subset_parser_matches_tomllib_and_refuses_the_rest():
    text = open(C.DEFAULT_SOURCES).read()
    try:
        import tomllib
    except ImportError:
        pytest.skip("no tomllib on this interpreter")
    assert C.parse_toml_subset(text) == tomllib.loads(text)
    for bad in ('[table]\nx = 1\n', 'x = 2020-01-01\n', '[[source]]\nname = "a"\nname = "b"\n',
                'x = [\n"unterminated"\n'):
        with pytest.raises(C.ConfigError):
            C.parse_toml_subset(bad)


def test_bad_source_is_refused(tmp_path):
    p = tmp_path / "s.toml"
    p.write_text('[[source]]\nname = "x"\nadapter = "ftp"\nhosts = ["a"]\nroots = ["https://a/x"]\n'
                 'allow_prefixes = ["/x"]\n')
    with pytest.raises(C.ConfigError, match="adapter"):
        C.load_sources(str(p))
    p.write_text('[[source]]\nname = "x"\nadapter = "html"\nhosts = ["a"]\nroots = ["https://b/x"]\n'
                 'allow_prefixes = ["/x"]\n')
    with pytest.raises(C.ConfigError, match="outside"):
        C.load_sources(str(p))


# ── robots ───────────────────────────────────────────────────────────────

def test_robots_parser_wildcards_longest_match_and_groups():
    rb = net.parse_robots("User-Agent: *\nDisallow: /*?*authuser=\nDisallow: /images/\n"
                          "Allow: /images/social/\nDisallow: /x$\n\n"
                          "User-agent: Google-DevRel\nAllow: /\n")
    assert not rb.allowed("https://h/develop?authuser=1")
    assert rb.allowed("https://h/develop?hl=en")
    assert not rb.allowed("https://h/images/a.png")
    assert rb.allowed("https://h/images/social/a.png")       # longer Allow wins
    assert not rb.allowed("https://h/x") and rb.allowed("https://h/x/y")
    mine = net.parse_robots("User-agent: *\nDisallow: /\n\nUser-agent: openbeast-docs\nDisallow: /secret\n"
                            "Crawl-delay: 5\n")
    assert mine.allowed("https://h/public") and not mine.allowed("https://h/secret/x")
    assert mine.crawl_delay == 5.0


def test_robots_empty_user_agent_does_not_replace_the_star_group():
    rb = net.parse_robots("User-agent:\nAllow: /\n\nUser-agent: *\nDisallow: /private/\n")
    assert not rb.allowed("https://x.example/private/a")
    assert rb.allowed("https://x.example/public")


def test_sync_obeys_robots_for_the_page_and_never_requests_it(env):
    env["stub"].robots = "User-agent: *\nDisallow: /documentation/swiftui/navigationview\n"
    st = _sync("swiftui")
    assert st["refused"] >= 1
    assert not any("navigationview" in p for p in env["stub"].paths())
    assert st["new"] >= 3


def test_robots_5xx_refuses_the_whole_host_and_keeps_the_queue(env):
    env["stub"].robots_status = 503
    with pytest.raises(S.SyncAborted, match="robots.txt unreachable"):
        _sync("swiftui")
    assert env["stub"].paths() == ["/robots.txt"]               # nothing but robots requested
    m = ST.Store().load("swiftui")
    assert m["sync_complete"] is False
    assert [u for u, _d in m["frontier"]] == [f"{env['stub'].base}/documentation/swiftui"]


def test_outage_after_a_partial_sync_drops_nothing(env):
    st = _sync("swiftui", max_pages=2)
    m = ST.Store().load("swiftui")
    queue = [u for u, _d in m["frontier"]]
    assert st["new"] == 2 and len(queue) == 3 and m["sync_complete"] is False
    env["stub"].robots_status = 503                               # the outage
    with pytest.raises(S.SyncAborted):
        _sync("swiftui")
    m = ST.Store().load("swiftui")
    assert [u for u, _d in m["frontier"]] == queue and m["sync_complete"] is False
    assert api.status_rows()[0]["state"] == "partial (3 queued)"
    env["stub"].robots_status = 200                               # back: the resume finishes it
    st = _sync("swiftui")
    assert st["resumed"] is True and st["new"] == 3
    assert ST.Store().load("swiftui")["sync_complete"] is True


def test_transient_page_failure_is_kept_for_the_next_sync(env):
    stub = env["stub"]
    stub.status["/tutorials/data/documentation/swiftui/view.json"] = 503
    st = _sync("swiftui")
    view = f"{stub.base}/documentation/swiftui/view"
    m = ST.Store().load("swiftui")
    assert st["retry"] == 1 and st["new"] == 4
    assert m["sync_complete"] is False and [u for u, _d in m["frontier"]] == [view]
    del stub.status["/tutorials/data/documentation/swiftui/view.json"]
    st = _sync("swiftui")
    assert st["new"] == 1 and ST.Store().load("swiftui")["sync_complete"] is True
    # a permanent failure (404) is counted and dropped: it does not hold the mirror open
    stub.status["/tutorials/data/documentation/swiftui/view.json"] = 404
    st = _sync("swiftui", force=True)
    assert st["errors"] == 1 and st["retry"] == 0
    assert ST.Store().load("swiftui")["sync_complete"] is True


class _FlakyFetcher(net.Fetcher):
    """Raises `exc` on page GETs from the `after`-th one on."""

    def __init__(self, hosts, exc, after=0):
        super().__init__(hosts, 0.0)
        self.exc, self.after, self.gets = exc, after, 0

    def get(self, url, *a, **kw):
        self.gets += 1
        if self.gets > self.after:
            raise self.exc
        return super().get(url, *a, **kw)


def test_interrupt_keeps_the_page_in_flight(env):
    src = C.load_sources()["swiftui"]
    f = _FlakyFetcher(src.hosts, KeyboardInterrupt(), after=1)
    with pytest.raises(KeyboardInterrupt):
        S.sync(src, ST.Store(), fetcher=f, log=lambda *_a: None)
    m = ST.Store().load("swiftui")
    assert len(m["pages"]) == 1
    first = m["frontier"][0][0]
    assert first not in m["pages"] and first.startswith(env["stub"].base)  # the in-flight page, first
    st = _sync("swiftui")
    assert st["resumed"] is True and st["new"] == 4


def test_repeated_transport_failures_stop_the_sync_and_keep_the_queue(env, monkeypatch):
    monkeypatch.setattr(S, "MAX_CONSECUTIVE_FAILURES", 2)
    src = C.load_sources()["swiftui"]
    _sync("swiftui", max_pages=1)
    queue = [u for u, _d in ST.Store().load("swiftui")["frontier"]]
    f = _FlakyFetcher(src.hosts, net.FetchError("connection reset"))
    with pytest.raises(S.SyncAborted, match="in a row"):
        S.sync(src, ST.Store(), fetcher=f, log=lambda *_a: None)
    m = ST.Store().load("swiftui")
    assert sorted(u for u, _d in m["frontier"]) == sorted(queue) and m["sync_complete"] is False


def test_fresh_rewalk_of_a_densely_linked_mirror_is_linear(env):
    """Every page fresh, every page linking to 100 others: the walk is pure
    queue work. A list + pop(0) with duplicates queued was quadratic here
    (minutes); the deque + queued set takes well under a second."""
    s = ST.Store()
    base = env["stub"].base + "/documentation/swiftui"
    n = 3000
    urls = [base] + [f"{base}/p{i}" for i in range(n)]
    now = ST.now_iso()
    m = s.load("swiftui")
    for i, u in enumerate(urls):
        m["pages"][u] = {"checked_at": now, "fetched_at": now, "file": "x",
                         "links": [urls[(i * 7 + k) % len(urls)] for k in range(100)]}
    s.save("swiftui", m)
    t = time.monotonic()
    st = _sync("swiftui")
    assert st["skipped_fresh"] == len(urls) and st["fetched"] == 0
    assert time.monotonic() - t < 15
    assert env["stub"].requests == []


def test_robots_404_means_allowed(env):
    env["stub"].robots_status = 404
    assert _sync("swiftui")["new"] >= 4


# ── scope / SSRF ─────────────────────────────────────────────────────────

def test_redirect_off_the_source_hosts_is_refused(env):
    env["stub"].redirects["/tutorials/data/documentation/swiftui/view.json"] = "http://localhost:1/evil"
    st = _sync("swiftui")
    assert st["refused"] >= 1
    assert "view" not in json.dumps(ST.Store().load("swiftui")["pages"].get(
        f"{env['stub'].base}/documentation/swiftui/view", {}))


def test_private_address_refused_without_opt_in(env, monkeypatch):
    monkeypatch.delenv("OPENBEAST_DOCS_ALLOW_PRIVATE")
    f = net.Fetcher([env["stub"].hostport], 0)
    with pytest.raises(net.Refused, match="non-public|blocked"):
        f.get(env["stub"].base + "/robots.txt")
    with pytest.raises(net.Refused, match="not one of this source's hosts"):
        net.Fetcher([env["stub"].hostport], 0).get("http://example.com/x")
    assert env["stub"].requests == []


def test_url_normalizer():
    from docs import urls as U
    n = U.normalize_url
    assert n("https://H.example/docs/../secret/x#f") == "https://h.example/secret/x"
    assert n("https://h/docs/./private/x") == "https://h/docs/private/x"
    assert n("https://h/docs/%2e%2e/secret/x") == "https://h/secret/x"
    assert n("https://h/docs/%2E%2e/%2e/a") == "https://h/a"
    assert n("https://h/../../x") == "https://h/x"                       # never above the root
    assert n("https://h/a/b/..") == "https://h/a/"
    assert n("https://h:443/a?q=1") == "https://h/a?q=1"                 # default port dropped
    assert n("http://h:8080/%7Euser/%41") == "http://h:8080/~user/A"     # unreserved decoded
    assert n("https://h/a%2Fb") == "" and n("https://h/a%5cb") == "" and n("https://h/a\\b") == ""
    assert n("https://developer.apple.com@evil.example/x") == ""         # userinfo
    # a raw space, control character or non-ASCII letter is encoded, never sent raw
    assert n("https://h/built-in-nodes/Epsilon Scaling.md") == "https://h/built-in-nodes/Epsilon%20Scaling.md"
    assert n("https://h/a%20b/c d?q=x y") == "https://h/a%20b/c%20d?q=x%20y"   # an existing escape is not doubled
    assert n("https://h/caf\u00e9") == "https://h/caf%C3%A9" and n("https://h/a\x7fb") == "https://h/a%7Fb"
    assert n(n("https://h/a b/c")) == n("https://h/a b/c")                 # idempotent
    assert n("https://h:99999/x") == "" and n("ftp://h/x") == "" and n("https:///x") == ""
    assert U.host_allowed(["docs.corp"], "https://docs.corp/x")
    assert U.host_allowed(["docs.corp"], "http://docs.corp:80/x")
    assert not U.host_allowed(["docs.corp"], "http://docs.corp:6379/x")
    assert U.host_allowed(["docs.corp:8443"], "https://docs.corp:8443/x")
    assert not U.host_allowed(["docs.corp:8443"], "https://docs.corp/x")


def test_scope_and_robots_decide_on_the_normalized_url():
    src = C.Source(name="x", title="x", adapter="html", hosts=["docs.corp"],
                   roots=["https://docs.corp/docs/"], allow_prefixes=["/docs/"],
                   deny_prefixes=["/docs/private"])
    assert src.in_scope("https://docs.corp/docs/a")
    for bad in ("https://docs.corp/docs/../secret/x", "https://docs.corp/docs/%2e%2e/secret/x",
                "https://docs.corp/docs/./private/x", "https://docs.corp/docs/%2E/private/x",
                "http://docs.corp:6379/docs/x",                    # another port on the host
                "https://u:p@docs.corp/docs/x"):                    # userinfo
        assert not src.in_scope(bad), bad
    rb = net.parse_robots("User-agent: *\nDisallow: /secret\n")
    assert not rb.allowed("https://docs.corp/docs/../secret/x")
    assert not rb.allowed("https://docs.corp/docs/%2e%2e/secret/x")
    assert rb.allowed("https://docs.corp/docs/x")
    with pytest.raises(ValueError, match="dot segment"):          # the DocC mapping refuses too
        docc.json_url("https://developer.apple.com/documentation/swiftui/%2e%2e/%2e%2e/x")
    # a double-encoded dot stays a literal, re-encoded: never a segment a server resolves
    assert docc.json_url("https://developer.apple.com/documentation/swiftui/%252e%252e/x") == \
        "https://developer.apple.com/tutorials/data/documentation/swiftui/%252e%252e/x.json"


def test_live_dot_segments_are_normalized_before_robots_and_request(env):
    stub = env["stub"]
    stub.robots = "User-agent: *\nDisallow: /documentation/swiftui/navigationview\n"
    for trick in ("/documentation/swiftui/x/../navigationview",
                  "/documentation/swiftui/x/%2e%2e/navigationview",
                  "/documentation/swiftui/./navigationview"):
        out = api.live_text(stub.base + trick, source="swiftui")
        assert "LIVE FETCH UNAVAILABLE" in out and "robots.txt disallows" in out, out
    assert not any("navigationview" in p for p in stub.paths())
    assert not any(".." in p or "%2e" in p.lower() or "/./" in p for p in stub.paths())
    out = api.live_text(stub.base + "/documentation/swiftui/x/../navigationstack", source="swiftui")
    assert out.startswith(f"Source: {stub.base}/documentation/swiftui/navigationstack\nLIVE")
    assert "/tutorials/data/documentation/swiftui/navigationstack.json" in stub.paths()


def test_fetcher_pins_the_port(env):
    stub = env["stub"]
    f = net.Fetcher([stub.hostport], 0)
    with pytest.raises(net.Refused, match="not one of this source's hosts"):
        f.get("http://127.0.0.1:1/robots.txt")
    with pytest.raises(net.Refused, match="not a fetchable URL"):
        f.get(f"http://x@{stub.hostport}/robots.txt")
    stub.redirects["/tutorials/data/documentation/swiftui/view.json"] = "http://127.0.0.1:1/documentation/swiftui/view"
    st = _sync("swiftui")
    assert st["refused"] >= 1
    assert f"{stub.base}/documentation/swiftui/view" not in ST.Store().load("swiftui")["pages"]


def test_terms_gate(env, stub):
    env["sources"].write_text(SOURCES.format(base=stub.base, host=stub.hostport, ack="requires_ack = true"))
    with pytest.raises(S.SyncError, match="--accept-terms"):
        _sync("swiftui")
    assert stub.requests == []
    _sync("swiftui", accept_terms=True)
    assert ST.Store().load("swiftui")["terms_accepted_at"]
    _sync("swiftui", force=True)                               # recorded: no flag needed again


def test_live_save_obeys_the_terms_gate(env, stub):
    env["sources"].write_text(SOURCES.format(base=stub.base, host=stub.hostport, ack="requires_ack = true"))
    url = f"{stub.base}/documentation/swiftui/navigationstack"
    out = api.live_text(url, save=True)
    assert out.startswith("Error: not saved") and "--accept-terms" in out
    assert stub.requests == []                                  # refused before any request
    assert "swiftui" not in ST.Store().sources_on_disk()
    out = api.live_text(url)                                    # reading live needs no acceptance
    assert "LIVE · fetched" in out and "saved" not in out.split("\n")[1]
    out = api.live_text(url, save=True, accept_terms=True)
    assert "saved to the mirror" in out
    m = ST.Store().load("swiftui")
    assert m["terms_accepted_at"] and url in m["pages"]
    assert "saved to the mirror" in api.live_text(url, save=True)   # recorded: no flag needed again


# ── incremental / resumable ──────────────────────────────────────────────

def _mtimes(name):
    d = os.path.join(ST.Store().source_dir(name), "pages")
    return {f: os.stat(os.path.join(d, f)).st_mtime_ns for f in os.listdir(d)}


def test_unchanged_etag_is_a_304_and_rewrites_nothing(env):
    st = _sync("swiftui")
    assert st["new"] == 5 and st["errors"] == 0, st          # root + 4 pages, uikit link out of scope
    before = _mtimes("swiftui")
    man = json.dumps(ST.Store().load("swiftui")["pages"], sort_keys=True)
    time.sleep(0.01)
    env["stub"].requests.clear()
    st2 = _sync("swiftui", force=True)
    assert st2["not_modified"] == 5 and st2["new"] == st2["updated"] == 0
    assert _mtimes("swiftui") == before
    sent = [h for p, h in env["stub"].requests if p.endswith(".json")]
    assert sent and all(h.get("If-None-Match") for h in sent)
    assert all(h.get("If-Modified-Since") for h in sent)
    after = ST.Store().load("swiftui")["pages"]
    assert {u: r["fetched_at"] for u, r in json.loads(man).items()} == \
        {u: r["fetched_at"] for u, r in after.items()}           # fetched_at kept; checked_at moved


def test_fresh_pages_are_not_requested_again(env):
    _sync("swiftui")
    env["stub"].requests.clear()
    st = _sync("swiftui")
    assert st["skipped_fresh"] == 5 and st["fetched"] == 0
    assert env["stub"].requests == []


def test_no_validators_same_body_no_rewrite_changed_body_updates(env):
    env["stub"].etag = False
    st = _sync("android-compose")
    assert st["new"] == 2, st                                  # lists + state; views/interop out of scope
    before = _mtimes("android-compose")
    st2 = _sync("android-compose", force=True)
    assert st2["unchanged"] == 2 and _mtimes("android-compose") == before
    env["stub"].overrides["/develop/ui/compose/state.md.txt"] = b"# State and Jetpack Compose\n\nNow about rememberSaveable.\n"
    st3 = _sync("android-compose", force=True)
    assert st3["updated"] == 1 and st3["unchanged"] == 1
    hits = api.search("rememberSaveable")
    assert hits and hits[0]["title"] == "State and Jetpack Compose"


def test_llms_txt_titles_are_used(env):
    _sync("android-compose")
    rec = ST.Store().load("android-compose")["pages"][f"{env['stub'].base}/develop/ui/compose/lists"]
    assert rec["title"] == "Lists and grids"
    assert not any("views/interop" in p for p in env["stub"].paths())
    # Hints are kept for pages this source can mirror, not for the whole
    # index (Android's reference index lists 48,000 pages).
    hints = ST.Store().load("android-compose")["hints"]
    assert hints and all("/develop/ui/compose" in u for u in hints)


MD_SITE = """
[[source]]
name = "md-site"
title = "Test markdown site"
adapter = "markdown"
markdown_suffix = ".md"
hosts = ["{host}"]
roots = ["{base}/docs"]
discovery = "sitemap"
index_url = "{base}/sitemap.xml"
allow_prefixes = ["/docs"]
max_pages = 20
max_depth = 3
delay = 0.0
license = "synthetic fixture"
"""


def test_sitemap_markdown_site_mirrors_each_page_once(env):
    """The shape of opencode.ai, docs.docker.com and docs.comfy.org: a
    sitemap of human URLs (some with a trailing slash), each page served as
    markdown at <page>.md, pages linking each other in either spelling."""
    stub, base = env["stub"], env["stub"].base
    env["sources"].write_text(env["sources"].read_text()
                              + MD_SITE.format(base=base, host=stub.hostport))
    stub.overrides.update({
        "/sitemap.xml": (f"<urlset><url><loc>{base}/docs/a/</loc></url><url><loc>{base}/docs/b</loc></url>"
                         f"<url><loc>{base}/de/docs/a/</loc></url><url><loc>{base}/docs/dl.zip</loc></url>"
                         f"</urlset>").encode(),
        "/docs.md": b"# Intro\n\nSee [A](/docs/a) and [B](/docs/b/).\n",
        "/docs/a.md": b"# A\n\n[B](/docs/b/) ![shot](/docs/shot.png) [source](/docs/tool.cpp)\n",
        "/docs/b.md": (b"> ## Documentation Index\n> Fetch the complete documentation index at: x\n"
                       b"> Use this file to discover all available pages before exploring further.\n\n"
                       b"# B\n\nBack to [A](/docs/a/).\n"),
    })
    st = _sync("md-site")
    assert (st["new"], st["errors"], st["frontier_left"]) == (3, 0, 0)
    pages = ST.Store().load("md-site")["pages"]
    assert sorted(pages) == [f"{base}/docs", f"{base}/docs/a", f"{base}/docs/b"]
    assert pages[f"{base}/docs/b"]["title"] == "B"
    got = [p for p in stub.paths() if p.endswith(".md")]
    assert sorted(got) == ["/docs.md", "/docs/a.md", "/docs/b.md"]      # once each, nothing else asked for
    # A reader may paste any spelling of the URL.
    for ref in (f"{base}/docs/b/", f"{base}/docs/b.md", f"{base}/docs/b", "md-site:/docs/b"):
        assert api.read_text(ref).startswith(f"Source: {base}/docs/b\n"), ref
    assert S.source_for_url(C.load_sources(), f"{base}/docs/b.md").name == "md-site"


def test_interrupted_sync_resumes_where_it_stopped(env):
    st = _sync("swiftui", max_pages=2)
    assert st["new"] == 2 and st["frontier_left"] >= 1
    m = ST.Store().load("swiftui")
    assert m["sync_complete"] is False and m["frontier"]
    st2 = _sync("swiftui", max_pages=50)
    assert st2["resumed"] is True and st2["new"] == 3
    assert ST.Store().load("swiftui")["sync_complete"] is True


def test_html_source_sync(env):
    st = _sync("html-site")
    assert st["new"] == 1
    out = api.read_text("html-site:/page.html")
    assert out.startswith(f"Source: {env['stub'].base}/page.html\n")
    assert "# Lazy lists" in out and "View on GitHub" not in out
    assert "page_updated" in open(os.path.join(ST.Store().source_dir("html-site"),
                                               ST.Store().load("html-site")["pages"][
                                                   f"{env['stub'].base}/page.html"]["file"])).read()


# ── search ───────────────────────────────────────────────────────────────

def _search_titles(q, **kw):
    return [r["title"] for r in api.search(q, **kw)]


@pytest.mark.parametrize("no_fts", ["0", "1"])
def test_search_ranking(env, monkeypatch, no_fts):
    monkeypatch.setenv("OPENBEAST_DOCS_NO_FTS", no_fts)
    if no_fts == "0" and not _sqlite_has_fts5():
        pytest.skip("this interpreter's sqlite has no FTS5")
    _sync("swiftui")
    _sync("android-compose")
    idx = ST.Store().search_index()                   # the backend the searches below really use
    try:
        assert idx.fts is (no_fts == "0")
        assert idx._meta() == ("fts5" if no_fts == "0" else "plain", ST.INDEX_SCHEMA)
    finally:
        idx.close()
    # the guide says "NavigationStack" four times; the symbol page still wins
    assert _search_titles("NavigationStack")[0] == "NavigationStack"
    assert _search_titles("navigation stack")[0] in ("NavigationStack", "Understanding navigation")
    assert "NavigationStack" in _search_titles("navigation stack")[:2]
    assert _search_titles("LazyColumn")[0] == "Lists and grids"
    assert _search_titles("LazyColumn", source="swiftui") == []
    assert api.search("") == []
    rows = api.search("NavigationView")
    assert rows[0]["deprecated"] is True
    out = api.search_text("NavigationStack")
    assert out.startswith("=== platform docs:")
    assert f"{env['stub'].base}/documentation/swiftui/navigationstack" in out
    assert "fetched 20" in out                                 # every hit carries its date


def _sqlite_has_fts5() -> bool:
    import sqlite3
    try:
        sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(a)")
        return True
    except sqlite3.Error:
        return False


def test_search_mode_flip_rebuilds_instead_of_emptying_the_index(env, monkeypatch):
    if not _sqlite_has_fts5():
        pytest.skip("needs FTS5 to flip between the two modes")
    _sync("swiftui")
    assert _search_titles("NavigationStack")[0] == "NavigationStack"
    monkeypatch.setenv("OPENBEAST_DOCS_NO_FTS", "1")
    assert _search_titles("NavigationStack")[0] == "NavigationStack"      # rebuilt as plain
    monkeypatch.delenv("OPENBEAST_DOCS_NO_FTS")
    assert _search_titles("NavigationStack")[0] == "NavigationStack"      # and back
    # a sync under the other mode refills everything, not just the pages it touched
    monkeypatch.setenv("OPENBEAST_DOCS_NO_FTS", "1")
    env["stub"].overrides["/tutorials/data/documentation/swiftui/view.json"] = b"[]"
    _sync("swiftui", force=True)
    idx = ST.Store().index()
    try:
        assert idx.count("swiftui") == 5
    finally:
        idx.close()


def test_old_schema_index_is_rebuilt_on_first_search(env):
    _sync("swiftui")
    import sqlite3
    db = sqlite3.connect(ST.Store().index_path())
    db.execute("DELETE FROM meta WHERE k = 'schema'")             # what a schema-1 index looks like
    db.execute("DROP TABLE ids")
    db.commit()
    db.close()
    assert _search_titles("NavigationStack")[0] == "NavigationStack"


def test_search_on_a_read_only_store(env):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root ignores file modes")
    _sync("swiftui")
    s = ST.Store()
    before = os.stat(s.index_path()).st_mtime_ns
    os.chmod(s.index_path(), 0o444)
    os.chmod(s.root, 0o555)
    try:
        assert _search_titles("NavigationStack")[0] == "NavigationStack"
        assert api.read_text("swiftui:/documentation/swiftui/navigationstack")
        assert os.stat(s.index_path()).st_mtime_ns == before       # a search writes nothing
        # built by the other mode and not writable here: a clear message, not a crash
        os.environ["OPENBEAST_DOCS_NO_FTS"] = "1" if _sqlite_has_fts5() else "0"
        try:
            out = api.search_text("NavigationStack")
        finally:
            del os.environ["OPENBEAST_DOCS_NO_FTS"]
        if _sqlite_has_fts5():
            assert out.startswith("The documentation search index is unavailable") and "reindex" in out
    finally:
        os.chmod(s.root, 0o755)
        os.chmod(s.index_path(), 0o644)


def test_index_lookups_do_not_scan_every_row(tmp_path, monkeypatch):
    """Replacing a doc and the exact-title step are B-tree lookups through
    `ids`: their cost must not grow with the number of rows (they were full
    scans of the FTS table, which made reindex and unpack quadratic)."""
    for mode in (["0", "1"] if _sqlite_has_fts5() else ["1"]):
        monkeypatch.setenv("OPENBEAST_DOCS_NO_FTS", mode)
        cost = {}
        for n in (300, 3000):
            idx = ST.Index(str(tmp_path / f"i{mode}{n}.sqlite"))
            for i in range(n):
                idx.upsert("s", f"u{i}", f"s:/p{i}", f"Title{i}", "", f"body {i}", commit=False)
            idx.db.commit()
            steps = [0]

            def tick(steps=steps):
                steps[0] += 1
            idx.db.set_progress_handler(tick, 1)       # counts SQLite VM steps
            idx.upsert("s", "u7", "s:/p7", "Title7", "", "new body")     # a replace
            exact = idx._exact("title 7", None, 8)                        # the exact-title step
            cost[n] = steps[0]
            idx.db.set_progress_handler(None, 1)
            assert [r[0] for r in exact] == ["s:/p7"]
            assert idx.count() == n and idx.search("Title7")[0]["doc_id"] == "s:/p7"
            idx.close()
        # 10x the rows, (nearly) the same work: no scan hides in either step
        assert cost[3000] < cost[300] * 1.5 + 100, (mode, cost)


def test_exact_title_matches_method_symbols():
    import tempfile
    for mode in ("0", "1"):
        os.environ["OPENBEAST_DOCS_NO_FTS"] = mode
        try:
            idx = ST.Index(os.path.join(tempfile.mkdtemp(), "i.sqlite"))
            idx.upsert("swiftui", "u1", "swiftui:/a", "navigationDestination(for:destination:)", "",
                       "Associates a destination view with a presented data type.")
            idx.upsert("swiftui", "u2", "swiftui:/b", "Navigation guide", "",
                       "navigationDestination for destination, for destination.")
            top = idx.search("navigationDestination(for:destination:)")[0]
            assert top["doc_id"] == "swiftui:/a" and top["score"] == 1000.0, (mode, top)
            idx.close()
        finally:
            del os.environ["OPENBEAST_DOCS_NO_FTS"]


def test_readers_parse_each_manifest_once(env, monkeypatch):
    _sync("swiftui")
    _sync("android-compose")
    loads = []
    real = ST.Store.load
    monkeypatch.setattr(ST.Store, "load", lambda self, name: loads.append(name) or real(self, name))
    rows = api.search("navigation", limit=8)
    assert len(rows) >= 3 and loads.count("swiftui") <= 1, loads   # not once per hit
    loads.clear()
    api.search("navigation", limit=8)
    api.read_text("swiftui:/documentation/swiftui/navigationstack")
    assert loads == []                                          # unchanged files: served cached
    # a doc id names its source: a miss there does not parse the others
    ST._PEEK.clear()
    assert api.read_text("swiftui:/nope") is None
    assert loads == ["swiftui"], loads
    # a save replaces the file: the next reader sees the new manifest
    s = ST.Store()
    m = real(s, "swiftui")
    url = f"{env['stub'].base}/documentation/swiftui/navigationstack"
    m["pages"][url]["deprecated"] = True
    s.save("swiftui", m)
    assert [r for r in api.search("NavigationStack") if r["url"] == url][0]["deprecated"] is True


def test_status_flags_stale_mirrors(env):
    _sync("swiftui")
    s = ST.Store()
    m = s.load("swiftui")
    for rec in m["pages"].values():
        rec["checked_at"] = "2026-01-01T00:00:00Z"
    s.save("swiftui", m)
    rows = {r["source"]: r for r in api.status_rows()}
    assert rows["swiftui"]["stale"] is True and rows["swiftui"]["pages"] == 5
    assert rows["android-compose"]["state"] == "not mirrored"
    assert "STALE" in api.status_text()
    assert "STALE" in api.search_text("NavigationStack")


def test_doctor_rows_warn_on_a_stale_mirror_only(env):
    # scripts/doctor.sh reads `docs.sh status --doctor`: kind|message|fix.
    assert api.doctor_rows() == []                 # nothing mirrored: no line at all
    _sync("swiftui")
    rows = api.doctor_rows()
    assert len(rows) == 1 and rows[0].startswith("pass|beast-docs: swiftui 5 pages"), rows
    s = ST.Store()
    m = s.load("swiftui")
    for rec in m["pages"].values():
        rec["checked_at"] = "2026-01-01T00:00:00Z"
    s.save("swiftui", m)
    kind, msg, fix = api.doctor_rows()[0].split("|")
    assert kind == "warn" and "swiftui is STALE" in msg, msg
    assert fix.startswith("./scripts/docs.sh sync swiftui"), fix
    # never-mirrored sources stay silent, so the rows are only the mirrored one
    assert len(api.doctor_rows()) == 1


# ── live / offline / island ──────────────────────────────────────────────

def test_live_fetches_through_the_adapter(env):
    out = api.live_text(f"{env['stub'].base}/documentation/swiftui/navigationstack")
    assert out.startswith(f"Source: {env['stub'].base}/documentation/swiftui/navigationstack\nLIVE · fetched")
    assert "struct NavigationStack<Data, Root>" in out
    out = api.live_text("NavigationView", source="swiftui", save=True)     # symbol -> guessed URL
    assert "DEPRECATED" in out and "saved to the mirror" in out
    assert api.read_text("swiftui:/documentation/swiftui/navigationview")


def test_live_reuses_robots_across_calls_but_not_an_outage(env, monkeypatch):
    stub = env["stub"]
    url = f"{stub.base}/documentation/swiftui/navigationstack"
    for _ in range(3):
        assert "LIVE · fetched" in api.live_text(url)
    assert stub.paths().count("/robots.txt") == 1
    monkeypatch.setattr(net, "LIVE_ROBOTS_TTL", 0.0)                # expired: asked again
    net.LIVE_ROBOTS.clear()
    stub.robots_status = 503
    assert "LIVE FETCH UNAVAILABLE" in api.live_text(url)
    stub.robots_status = 200
    stub.requests.clear()
    assert "LIVE · fetched" in api.live_text(url)                   # the outage was not cached
    assert stub.paths()[0] == "/robots.txt"


def _add_uikit(env):
    stub = env["stub"]
    with open(env["sources"], "a") as fh:
        fh.write(f'''
[[source]]
name = "uikit"
title = "Test UIKit"
adapter = "apple-docc-json"
hosts = ["{stub.hostport}"]
roots = ["{stub.base}/documentation/uikit"]
allow_prefixes = ["/documentation/uikit"]
delay = 0.0
license = "synthetic fixture"
''')
    doc = _docc("swiftui/navigationstack.json")
    doc["metadata"]["title"] = "UIView"
    stub.overrides["/tutorials/data/documentation/uikit/uiview.json"] = json.dumps(doc).encode()


def test_live_source_lists_and_guesses_across_docc_sources(env):
    _add_uikit(env)
    stub = env["stub"]
    url = f"{stub.base}/documentation/swiftui/navigationstack"
    assert "LIVE · fetched" in api.live_text(url, source="swiftui,uikit")      # a list, as search takes
    assert api.live_text(url, source="uikit").startswith(f"Error: {url} is not inside --source uikit")
    assert "unknown source(s) nope" in api.live_text(url, source="nope")
    # a UIKit symbol with no --source: the SwiftUI guess 404s, the UIKit one answers
    out = api.live_text("UIView")
    assert out.startswith(f"Source: {stub.base}/documentation/uikit/uiview\nLIVE"), out
    paths = [p for p in stub.paths() if p.endswith("uiview.json")]
    assert paths == ["/tutorials/data/documentation/swiftui/uiview.json",
                     "/tutorials/data/documentation/uikit/uiview.json"]
    out = api.live_text("NoSuchThing")
    assert "HTTP 404 for every guessed URL" in out and "/uikit/nosuchthing" in out
    # an outage does not walk through every guess
    stub.requests.clear()
    stub.status["/tutorials/data/documentation/swiftui/zzz.json"] = 503
    assert "HTTP 503" in api.live_text("zzz")
    assert not any("uikit" in p for p in stub.paths())


def test_live_refuses_urls_outside_every_source(env):
    assert api.live_text("https://example.com/whatever").startswith("Error:")


def test_offline_sync_refuses_and_live_falls_back_to_the_mirror(env, monkeypatch):
    _sync("swiftui")
    monkeypatch.setenv("OPENBEAST_OFFLINE", "true  # air-gapped")
    with pytest.raises(S.SyncError, match="offline"):
        _sync("swiftui")
    env["stub"].requests.clear()
    out = api.live_text(f"{env['stub'].base}/documentation/swiftui/navigationstack")
    assert out.startswith("LIVE FETCH UNAVAILABLE (offline: OFFLINE=true")
    assert "Serving the MIRROR copy" in out and "fetched 20" in out
    assert "struct NavigationStack" in out
    assert env["stub"].requests == []                          # offline means NO request


@pytest.mark.parametrize("env_value,conf,offline", [
    (None, 'OFFLINE="true"  # air-gapped\n', True),
    ("", 'OFFLINE="true"  # air-gapped\n', True),          # empty = unset, as in conf.sh
    ("false", "OFFLINE=true\n", False),                   # a set value wins over the file
    ("", "OFFLINE=false\n", False),
    ("", "", False),
    ("yes", "", True),
])
def test_offline_env_parses_like_conf_sh(tmp_path, monkeypatch, env_value, conf, offline):
    (tmp_path / "openbeast.conf").write_text(conf)
    monkeypatch.setattr(C, "REPO_DIR", str(tmp_path))
    if env_value is None:
        monkeypatch.delenv("OPENBEAST_OFFLINE", raising=False)
    else:
        monkeypatch.setenv("OPENBEAST_OFFLINE", env_value)
    assert bool(C._conf_offline()) is offline


def test_island_mode_is_offline_too(env, monkeypatch):
    _sync("swiftui")
    import island
    monkeypatch.setattr(island, "read_state",
                        lambda path=None: {"state": "island", "since_iso": "2026-11-15T10:00:00"})
    assert "ISLAND MODE" in C.offline_reason()
    env["stub"].requests.clear()
    with pytest.raises(S.SyncError, match="offline: ISLAND MODE"):
        _sync("swiftui", force=True)
    out = api.live_text("NavigationStack", source="swiftui")
    assert out.startswith("LIVE FETCH UNAVAILABLE (offline: ISLAND MODE (no internet route since "
                          "2026-11-15T10:00:00))")
    assert "Serving the MIRROR copy" in out
    assert env["stub"].requests == []                          # island means NO request either


def test_live_failure_with_no_mirror_copy_says_so(env, monkeypatch):
    monkeypatch.setenv("OPENBEAST_OFFLINE", "1")
    out = api.live_text(f"{env['stub'].base}/documentation/swiftui/navigationstack")
    assert "is not in the mirror" in out


# ── bundles ──────────────────────────────────────────────────────────────

def test_tarball_round_trip(env, monkeypatch):
    _sync("swiftui")
    _sync("android-compose")
    tar = str(env["tmp"] / "mirror.tar.gz")
    r = ST.pack(ST.Store(), tar)
    assert r["sources"] == ["android-compose", "swiftui"] and os.path.isfile(tar + ".sha256")
    other = env["tmp"] / "offline-box"
    monkeypatch.setenv("OPENBEAST_DOCS_DIR", str(other))
    monkeypatch.setenv("OPENBEAST_OFFLINE", "true")
    u = ST.unpack(ST.Store(), tar)
    assert u["indexed"] == 7 and set(u["sources"]) == {"swiftui", "android-compose"}
    assert _search_titles("NavigationStack")[0] == "NavigationStack"
    assert api.read_text("swiftui:/documentation/swiftui/navigationstack")
    assert ST.Store().load("swiftui")["pages"]                 # manifest travelled


def test_unpack_refuses_bad_hash_tamper_and_unsafe_members(env, monkeypatch):
    _sync("swiftui")
    tar = str(env["tmp"] / "m.tar.gz")
    ST.pack(ST.Store(), tar)
    monkeypatch.setenv("OPENBEAST_DOCS_DIR", str(env["tmp"] / "dest"))
    with pytest.raises(ST.BundleError, match="does not match"):
        ST.unpack(ST.Store(), tar, expect_sha256="0" * 64)
    # tamper with one page, then re-hash the TARBALL (an attacker can do that
    # much): the per-file hashes in BUNDLE.json still catch it.
    bad = str(env["tmp"] / "bad.tar.gz")
    with tarfile.open(tar) as src, tarfile.open(bad, "w:gz") as dst:
        for m in src.getmembers():
            data = src.extractfile(m).read() if m.isfile() else None
            if m.name.endswith(".md") and data is not None:
                data = data.replace(b"NavigationStack", b"EvilStack")
                m.size = len(data)
            dst.addfile(m, io.BytesIO(data) if data is not None else None)
    with pytest.raises(ST.BundleError, match="sha256 mismatch"):
        ST.unpack(ST.Store(), bad, expect_sha256=ST.sha256_file(bad))
    evil = str(env["tmp"] / "evil.tar.gz")
    with tarfile.open(evil, "w:gz") as tf:
        ti = tarfile.TarInfo("../escape.txt")
        ti.size = 1
        tf.addfile(ti, io.BytesIO(b"x"))
    with pytest.raises(ST.BundleError, match="unsafe"):
        ST.unpack(ST.Store(), evil, expect_sha256=ST.sha256_file(evil))
    assert not (env["tmp"] / "escape.txt").exists()
    assert not ST.Store().sources_on_disk()                    # nothing installed by a refusal


def test_unpack_installs_the_bytes_it_hashed(env, monkeypatch):
    """A tarball rewritten after the hash check (shared / removable volume)
    must not be what gets installed: unpack extracts its own verified copy."""
    _sync("swiftui")
    good = str(env["tmp"] / "good.tar.gz")
    ST.pack(ST.Store(), good)
    want = ST.sha256_file(good)
    s = ST.Store()
    m = s.load("swiftui")
    rec = next(iter(m["pages"].values()))
    path = os.path.join(s.source_dir("swiftui"), rec["file"])
    with open(path) as fh:
        orig = fh.read()
    with open(path, "w") as fh:
        fh.write(orig.replace("NavigationStack", "EvilStack"))
    evil = str(env["tmp"] / "evil.tar.gz")
    ST.pack(s, evil)                         # self-consistent BUNDLE.json, other bytes
    real_open = ST.tarfile.open

    def swap_then_open(*a, **kw):            # the attacker wins the race right after the hash
        with open(evil, "rb") as src, open(good, "wb") as dst:
            dst.write(src.read())
        return real_open(*a, **kw)
    monkeypatch.setattr(ST.tarfile, "open", swap_then_open)
    monkeypatch.setenv("OPENBEAST_DOCS_DIR", str(env["tmp"] / "dest"))
    r = ST.unpack(ST.Store(), good, expect_sha256=want)
    assert r["sha256"] == want
    with open(os.path.join(ST.Store().source_dir("swiftui"), rec["file"])) as fh:
        assert "EvilStack" not in fh.read()


def test_unpack_refuses_a_bomb_before_writing(env, monkeypatch):
    bomb = str(env["tmp"] / "bomb.tar.gz")
    with tarfile.open(bomb, "w:gz") as tf:
        data = b"\0" * 4096
        ti = tarfile.TarInfo("swiftui/pages/zero.md")
        ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))
    monkeypatch.setenv("OPENBEAST_DOCS_DIR", str(env["tmp"] / "dest"))
    monkeypatch.setenv("OPENBEAST_DOCS_UNPACK_MAX_BYTES", "1000")
    with pytest.raises(ST.BundleError, match="expands past 1000 bytes"):
        ST.unpack(ST.Store(), bomb, expect_sha256=ST.sha256_file(bomb))
    assert os.listdir(env["tmp"] / "dest") == []                 # nothing written, staging gone
    monkeypatch.setattr(ST, "UNPACK_MAX_MEMBERS", 0)
    monkeypatch.delenv("OPENBEAST_DOCS_UNPACK_MAX_BYTES")
    with pytest.raises(ST.BundleError, match="more than 0 members"):
        ST.unpack(ST.Store(), bomb, expect_sha256=ST.sha256_file(bomb))


# ── the CLI ─────────────────────────────────────────────

def test_docs_sh_end_to_end(env):
    e = dict(os.environ)
    run = lambda *a: subprocess.run([os.path.join(REPO, "scripts", "docs.sh"), *a],
                                    capture_output=True, text=True, env=e, timeout=60)
    r = run("sync", "swiftui", "--max-pages", "3", "--quiet")
    assert r.returncode == 0, r.stderr
    assert "3 fetched: 3 new" in r.stdout
    r = run("search", "NavigationStack")
    assert r.returncode == 0 and "swiftui:/documentation/swiftui/navigationstack" in r.stdout
    r = run("read", "swiftui:/documentation/swiftui/navigationstack")
    assert r.returncode == 0 and r.stdout.startswith("Source: ")
    assert run("search", "zzzzqqq").returncode == 1
    assert run("sync", "nope").returncode == 2
    e["OPENBEAST_OFFLINE"] = "yes"
    r = run("sync", "swiftui")
    assert r.returncode == 3 and "pack" in r.stderr
    r = run("status", "--json")
    assert json.loads(r.stdout)[0]["source"] == "swiftui"
    r = run("sources", "--json")
    rows = json.loads(r.stdout)
    assert r.returncode == 0 and [x["name"] for x in rows] == ["swiftui", "android-compose", "html-site"]
    assert rows[0]["adapter"] == "apple-docc-json" and rows[0]["requires_ack"] is False
    assert rows[1]["discovery"] == "llms-txt" and rows[1]["index_url"].endswith("/develop/ui/llms.txt")
    assert {"roots", "hosts", "max_pages", "refresh_days", "license", "title"} <= set(rows[0])


def test_a_sync_that_mirrors_nothing_is_not_a_success(env):
    """A root that moved (404) or a host that refuses the client (403) ended
    as "0 pages mirrored", exit 0 — which a scheduled sync reads as fine."""
    e = dict(os.environ)
    run = lambda *a: subprocess.run([os.path.join(REPO, "scripts", "docs.sh"), *a],
                                    capture_output=True, text=True, env=e, timeout=60)
    env["stub"].status["/page.html"] = 403
    r = run("sync", "html-site")
    assert r.returncode == 1 and "nothing was mirrored" in r.stderr and "HTTP 403" in r.stdout
    del env["stub"].status["/page.html"]
    assert run("sync", "html-site").returncode == 0
    # Once pages exist, one failing page is an error line, not a failed sync.
    env["stub"].status["/page.html"] = 403
    assert run("sync", "html-site", "--force").returncode == 0


# ── review S4-14: redirects, the deadline, the writer lock, recovery ─────

def test_redirect_page_maps_a_docc_json_hop_back_to_its_page():
    docc_src = _src(adapter="apple-docc-json", roots=("https://h.example/documentation/swiftui",),
                    allow=("/documentation/swiftui",))
    hop = "https://h.example/tutorials/data/documentation/swiftui/newname.json"
    assert S.redirect_page(docc_src, hop) == "https://h.example/documentation/swiftui/newname"
    assert S.redirect_page(docc_src, "https://h.example/tutorials/data/documentation/uikit/x.json") == ""
    assert S.redirect_page(docc_src, "https://h.example/documentation/swiftui/x") == ""   # not a JSON hop
    md = _src(allow=("/docs",))
    md.deny_prefixes = ["/docs/old"]
    assert S.redirect_page(md, "https://h.example/docs/new.md") == "https://h.example/docs/new"
    assert S.redirect_page(md, "https://h.example/docs/old/x.md") == ""
    assert S.redirect_page(md, "https://h.example/blog/x.md") == ""


def test_same_host_redirect_obeys_scope_and_robots(env):
    stub = env["stub"]
    view = "/tutorials/data/documentation/swiftui/view.json"
    page = f"{stub.base}/documentation/swiftui/view"
    # 1. into another source's path on the same host: outside the scope
    stub.redirects[view] = f"{stub.base}/tutorials/data/documentation/uikit/secret.json"
    st = _sync("swiftui")
    assert st["refused"] >= 1 and page not in ST.Store().load("swiftui")["pages"]
    assert not any("secret" in p for p in stub.paths())
    # 2. in scope, but robots.txt disallows the page the hop stands for
    stub.robots = "User-agent: *\nDisallow: /documentation/swiftui/hidden\n"
    net.LIVE_ROBOTS.clear()
    stub.redirects[view] = f"{stub.base}/tutorials/data/documentation/swiftui/hidden.json"
    stub.requests.clear()
    st = _sync("swiftui", force=True)
    assert st["refused"] >= 1 and page not in ST.Store().load("swiftui")["pages"]
    assert not any("hidden" in p for p in stub.paths())
    out = api.live_text(page)
    assert "LIVE FETCH UNAVAILABLE" in out and "robots.txt disallows" in out, out
    # 3. an in-scope, allowed hop is followed as before
    stub.redirects[view] = f"{stub.base}/tutorials/data/documentation/swiftui/navigationstack.json"
    st = _sync("swiftui", force=True)
    assert page in ST.Store().load("swiftui")["pages"]


def test_a_redirected_discovery_index_is_not_held_to_the_page_scope(env):
    """A sitemap or llms.txt is no page of the source: its redirect to a
    path outside allow_prefixes (docs.example/sitemap.xml -> /en/latest/...)
    is followed, under robots.txt; a page's own out-of-scope hop is not."""
    stub, base = env["stub"], env["stub"].base
    env["sources"].write_text(env["sources"].read_text()
                              + MD_SITE.format(base=base, host=stub.hostport))
    stub.redirects["/sitemap.xml"] = f"{base}/en/latest/sitemap.xml"
    stub.overrides.update({
        "/en/latest/sitemap.xml": f"<urlset><url><loc>{base}/docs/a</loc></url></urlset>".encode(),
        "/docs.md": b"# Intro\n\nNo links.\n",
        "/docs/a.md": b"# A\n\nText.\n",
    })
    st = _sync("md-site")
    assert f"{base}/docs/a" in ST.Store().load("md-site")["pages"], st
    stub.robots = "User-agent: *\nDisallow: /en/\n"   # a fresh Fetcher reads it anew
    f = S.fetcher_for(C.load_sources()["md-site"], 0.0)
    with pytest.raises(net.Refused):
        f.get(f"{base}/sitemap.xml", page=False)


def test_deadline_holds_without_the_pinned_handlers(env, monkeypatch):
    """OPENBEAST_DOCS_ALLOW_PRIVATE registers no socket, so the watchdog
    cannot shut one down: the read loop itself must stop at the deadline."""
    stub = env["stub"]
    stub.overrides["/drip.html"] = b"x" * 200_000
    stub.slow["/drip.html"] = 3.0

    class _Fired:                               # the deadline has passed before the first read
        def __init__(self, _t, fn):
            self.fn = fn
            self.daemon = True

        def start(self):
            self.fn()

        def cancel(self):
            pass
    f = net.Fetcher([stub.hostport], 0)
    f.robots_for(stub.base + "/drip.html")
    monkeypatch.setattr(net.threading, "Timer", _Fired)
    t = time.monotonic()
    with pytest.raises(net.FetchError, match="deadline"):
        f.get(stub.base + "/drip.html")
    assert time.monotonic() - t < 2.0


def test_one_writer_per_source(env):
    _sync("swiftui", max_pages=1)
    s = ST.Store()
    url = f"{env['stub'].base}/documentation/swiftui/navigationview"
    with s.lock("swiftui"):
        with pytest.raises(S.SyncError, match="in progress"):
            _sync("swiftui")
        out = api.live_text(url, save=True)
        assert "LIVE · fetched" in out and "NOT saved" in out and "in progress" in out
        assert url not in s.load("swiftui")["pages"]
        with pytest.raises(ST.SourceBusy):
            S.save_live(C.load_sources()["swiftui"], s, S.live(C.load_sources()["swiftui"], url))
    assert "saved to the mirror" in api.live_text(url, save=True)     # lock released
    assert url in s.load("swiftui")["pages"]
    assert os.path.isfile(os.path.join(s.source_dir("swiftui"), ST.LOCK_NAME))
    tar = str(env["tmp"] / "m.tar.gz")
    ST.pack(s, tar)
    with tarfile.open(tar) as tf:
        assert not any(n.endswith(ST.LOCK_NAME) for n in tf.getnames())
    # an unpack never swaps a source out from under a running sync
    from docs import cli
    with s.lock("swiftui"):
        with pytest.raises(ST.SourceBusy):
            ST.unpack(s, tar)
        assert cli.main(["unpack", tar]) == 4
    assert url in s.load("swiftui")["pages"]
    assert not os.path.exists(s.source_dir("swiftui") + ".old-unpack")


def test_a_crashed_unpack_breaks_no_reader_and_is_recovered(env):
    _sync("swiftui")
    _sync("android-compose")
    s = ST.Store()
    tar = str(env["tmp"] / "compose.tar.gz")
    ST.pack(s, tar, ["android-compose"])
    # the crash: the live copy moved aside, the new one never swapped in
    os.replace(s.source_dir("swiftui"), s.source_dir("swiftui") + ".old-unpack")
    assert s.sources_on_disk() == ["android-compose"]
    assert api.search_text("lists").startswith("===")
    assert api.status_rows()
    ST.unpack(s, tar)
    assert s.sources_on_disk() == ["android-compose", "swiftui"]       # the only copy came back
    assert not os.path.exists(s.source_dir("swiftui") + ".old-unpack")
    assert api.read_text("swiftui:/documentation/swiftui/navigationstack")


def test_docc_query_variants_are_one_page():
    src = _src(adapter="apple-docc-json", roots=("https://h.example/documentation/uikit",),
               allow=("/documentation/uikit",))
    bare = "https://h.example/documentation/uikit/uiview"
    assert S.page_url(src, bare + "?language=objc") == bare
    assert S.page_url(src, bare + "?language=objc#overview") == bare


def test_docc_deprecation_message_keeps_its_closing_paren():
    plat = {"introducedAt": "13.0", "deprecatedAt": "16.0",
            "message": "Use navigationDestination(for:destination:)"}
    _t, md = docc.to_markdown({"metadata": {"title": "T", "platforms": [
        {"name": "iOS", **plat}, {"name": "macOS", **plat, "deprecatedAt": "13.0"}]}})
    assert ("**DEPRECATED:** iOS 16.0, macOS 13.0 — Use navigationDestination(for:destination:)\n"
            in md), md


def test_html_title_comes_from_the_content_not_the_site_header():
    page = ("<html><head><title>Fallback</title></head><body><header><h1>Site</h1></header>"
            "<main><h1>Page</h1><p>Body.</p></main></body></html>")
    r = H.html_to_markdown(page)
    assert r["title"] == "Page" and r["markdown"].startswith("# Page\n\nBody.")
    # no h1 in the content: the document's, then og:title, then <title>
    assert H.html_to_markdown("<header><h1>Site</h1></header><main><p>x</p></main>")["title"] == "Site"
    assert H.html_to_markdown("<html><head><title>Only - Documentation</title></head>"
                              "<body><main><p>x</p></main></body></html>")["title"] == "Only"


def test_swift_scope_is_the_root_and_its_subtree_only():
    swift = C.load_sources(C.DEFAULT_SOURCES)["swift"]
    base = "https://developer.apple.com/documentation/"
    assert swift.in_scope(base + "swift") and swift.in_scope(base + "swift/")
    assert swift.in_scope(base + "swift/array")
    for other in ("swiftui", "swiftui/view", "swiftdata", "swift_playgrounds", "swiftcharts",
                  "swift-testing", "swiftfoo/bar"):
        assert not swift.in_scope(base + other), other


def test_mcp_root_is_the_newest_revision_not_denied():
    """A new MCP spec revision is discovered by itself, but the one it
    supersedes is not denied by itself: each release moves `roots` and adds
    one deny line (docs/BEAST_DOCS.md). Network-free: the TOML only."""
    import re as _re
    mcp = C.load_sources(C.DEFAULT_SOURCES)["mcp"]
    rev = lambda u: (_re.search(r"/specification/(\d{4}-\d{2}-\d{2})", u) or [None, None])[1]
    root = rev(mcp.roots[0])
    denied = sorted(r for r in map(rev, mcp.deny_prefixes) if r)
    assert root and denied and root > denied[-1], (root, denied)
    for d in denied:                                   # both trees of a superseded revision
        assert f"/docs/{d}" in mcp.deny_prefixes, d
    assert mcp.in_scope(mcp.roots[0])
    with open(os.path.join(REPO, "docs", "BEAST_DOCS.md"), encoding="utf-8") as fh:
        assert "one deny line" in fh.read()


def test_search_names_an_unknown_or_unmirrored_source(env):
    _sync("swiftui")
    out = api.search_text("NavigationStack", "swfitui")
    assert "swfitui: no such source" in out and "Mirrored here: swiftui" in out, out
    out = api.search_text("NavigationStack", "android-compose")
    assert "android-compose: configured but not mirrored here" in out, out
    out = api.search_text("NavigationStack", "swiftui,swfitui")
    assert out.startswith("===") and "swfitui: no such source" in out


def test_status_reads_the_cached_manifest(env, monkeypatch):
    _sync("swiftui")
    api.status_rows()
    loads = []
    real = ST.Store.load
    monkeypatch.setattr(ST.Store, "load", lambda self, name: loads.append(name) or real(self, name))
    api.status_rows()
    assert "swiftui" not in loads, loads                 # unchanged: served from the peek cache


def test_cli_exit_codes_and_pack_warning(env, monkeypatch, capsys, stub):
    from docs import cli
    env["sources"].write_text(SOURCES.format(base=stub.base, host=stub.hostport, ack="requires_ack = true"))
    _sync("swiftui", accept_terms=True)
    tar = str(env["tmp"] / "m.tar.gz")
    assert cli.main(["pack", tar]) == 0
    err = capsys.readouterr().err
    assert "WARNING" in err and "swiftui: synthetic fixture" in err
    with tarfile.open(tar) as tf:
        bundle = json.load(tf.extractfile(ST.BUNDLE_NAME))
    assert bundle["source_meta"]["swiftui"] == {"restricted": True, "license": "synthetic fixture"}
    monkeypatch.setenv("OPENBEAST_DOCS_DIR", str(env["tmp"] / "other"))
    assert cli.main(["unpack", tar]) == 0
    assert "restricts copying" in capsys.readouterr().err

    def _gone(*_a, **_k):
        raise ST.IndexUnavailable("no index here")
    real_search = api.search
    monkeypatch.setattr(api, "search", _gone)
    assert cli.main(["search", "NavigationStack", "--json"]) == 2
    assert "unavailable" in capsys.readouterr().err
    monkeypatch.setattr(api, "search", real_search)
    monkeypatch.setenv("OPENBEAST_DOCS_DIR", str(env["tmp"] / "store"))
    monkeypatch.setenv("OPENBEAST_OFFLINE", "true")
    url = f"{stub.base}/documentation/swiftui/navigationstack"
    assert cli.main(["live", url]) == 7                  # the mirror copy, not the live page
    assert "Serving the MIRROR copy" in capsys.readouterr().out
