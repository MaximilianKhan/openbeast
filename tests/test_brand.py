"""The brand kit (agents/brand/, docs/BRAND.md) and every page that carries it.

One look for every page a rig serves: the openbeast.ai tokens, the OB mark, the `>_` glyph in the
tab, Geist. A page embeds the kit's tokens.css and brand.css verbatim between marker comments, so it
cannot drift; `scripts/brand-sync.py` rewrites those blocks (and the dashboard's copies of the icon
and fonts) from the kit, and this file fails with that command's name when one has moved.
"""
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
for _p in (REPO / "agents", REPO / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import brand  # noqa: E402

KIT = REPO / "agents" / "brand"
FIX = "the brand has drifted from agents/brand/: run scripts/brand-sync.py"
# public/favicon.svg of the openbeast.ai site: the one true glyph.
GLYPH_SHA256 = "199d44b18eeb114ae7b3f8098345b24a2c1512208e9f4b4980ca5f9eaa077b68"
MARK = '<span class="brand-mark" aria-hidden="true">OB</span>'


def _sync():
    spec = importlib.util.spec_from_file_location("brand_sync", REPO / "scripts" / "brand-sync.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ── the kit ──────────────────────────────────────────────────────────────────

def test_the_glyph_is_the_websites():
    assert _sha(KIT / "favicon.svg") == GLYPH_SHA256
    assert brand.favicon_svg() == (KIT / "favicon.svg").read_bytes()
    assert brand.THEME_COLOR == "#050806" and b'fill="#050806"' in brand.favicon_svg()


def test_the_kit_is_small_and_names_nothing_outside_the_rig():
    for name in brand.BLOCKS:
        css = brand.css(name)
        assert len(css) < 6000, (name, len(css))
        assert not re.search(r"url\(|@import|//[\w.-]+\.\w", css), name     # no file, no network
        # it is pasted into <style>, a stylesheet, and Python string literals
        assert "\\" not in css and "</" not in css and '"""' not in css and css.endswith("\n")
        assert f"brand:{name}:" not in css


def _blocks(css):
    """tokens.css as {selector: {custom property: value}}."""
    out = {}
    for sel, body in re.findall(r"(:root[^{]*)\{([^{}]*)\}", css):
        out[sel.strip()] = dict((k, v.strip()) for k, v in re.findall(r"(--[\w-]+):\s*([^;]+);", body))
    return out


def test_tokens_cover_both_themes_in_the_shape_the_pages_switch_on():
    b = _blocks(brand.css("tokens"))
    light, dark_sys, dark_set = b[":root"], b[':root:not([data-theme="light"])'], b[':root[data-theme="dark"]']
    assert "@media (prefers-color-scheme: dark)" in brand.css("tokens")
    assert dark_sys == dark_set                       # the system's dark and the chosen dark are one palette
    colours = set(dark_set)
    assert colours <= set(light) and len(colours) >= 14          # every dark colour has a light one
    # the site's screen theme, to the digit (openbeast-website src/app/globals.css)
    site = {"--void": "#050806", "--panel": "#0a0f0b", "--panel-2": "#0e150f", "--phosphor": "#72ff8d",
            "--phosphor-bright": "#b7ffc4", "--phosphor-dim": "#62a66e", "--text": "#eff7f0", "--muted": "#9ca99e",
            "--line": "rgba(114, 255, 141, .22)", "--line-soft": "rgba(255, 255, 255, .09)", "--aqua": "#46d9ff"}
    assert {k: dark_set[k] for k in site} == site
    assert (light["--radius"], light["--radius-sm"], light["--radius-pill"]) == ("14px", "9px", "99px")
    assert light["--mono"].startswith('"Geist Mono"') and light["--sans"].startswith('"Geist"')


def _lum(hex_):
    h = hex_.lstrip("#")
    ch = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in ch]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("theme", [":root", ':root[data-theme="dark"]'])
def test_both_themes_keep_wcag_aa(theme):
    t = _blocks(brand.css("tokens"))[theme]
    for ground in ("--void", "--panel", "--panel-2"):
        for ink in ("--text", "--muted", "--phosphor", "--phosphor-bright", "--phosphor-dim", "--aqua", "--amber", "--red"):
            assert _contrast(t[ink], t[ground]) >= 4.5, (theme, ink, ground, round(_contrast(t[ink], t[ground]), 2))
    assert _contrast(t["--on-phosphor"], t["--phosphor"]) >= 4.5            # the filled button
    assert _contrast(t["--on-phosphor"], t["--phosphor-bright"]) >= 4.5     # and its hover


def test_components_are_the_ones_the_pages_use():
    css = brand.css("brand")
    for sel in (".brand {", ".brand-mark {", ".brand-sub {", ".eyebrow {", ".section-head {", ".panel {",
                ".btn {", ".btn.primary {", ".pill {", ":focus-visible {"):
        assert sel in css, sel
    assert "width: 38px; height: 38px" in css and "letter-spacing: .16em" in css      # the site's mark and wordmark
    # every token a component names is one the kit defines
    assert set(re.findall(r"var\((--[\w-]+)\)", css)) <= set(_blocks(brand.css("tokens"))[":root"])


def test_embed_rewrites_a_stale_block_and_refuses_a_page_without_markers():
    stale = "a{}\n/* brand:tokens:start */\n:root{--void:pink}\n/* brand:tokens:end */\nb{}\n/* brand:brand:start */\n/* brand:brand:end */\nc{}\n"
    fresh = brand.embed(stale)
    assert "pink" not in fresh and fresh.startswith("a{}\n") and fresh.endswith("c{}\n") and "\nb{}\n" in fresh
    assert brand.embed(fresh) == fresh
    assert brand.embedded(fresh, "tokens") == brand.block("tokens")
    with pytest.raises(ValueError):
        brand.embed("no markers here")


# ── every page carries it, verbatim ──────────────────────────────────────────

def test_no_page_has_drifted_from_the_kit():
    sync = _sync()
    assert sync.drift() == {}, FIX
    assert sync.main(["--check"]) == 0, FIX


@pytest.mark.parametrize("page", _sync().PAGES)
def test_a_page_embeds_both_blocks_verbatim_and_before_its_own_rules(page):
    text = (REPO / page).read_text(encoding="utf-8")
    for name in brand.BLOCKS:
        assert brand.embedded(text, name) == brand.block(name), f"{page}: {FIX}"
    # the kit comes first, so a page's rule of the same weight wins; the page's :root comes after it
    assert text.index("/* brand:tokens:end */") < text.index("/* brand:brand:start */")
    rest = text[text.index("/* brand:brand:end */"):]
    assert ":root" in rest and "--void:" not in rest and "--phosphor:" not in rest, page   # no second palette


def test_the_dashboard_keeps_byte_identical_copies_of_the_icon_and_fonts():
    static = REPO / "extensions" / "dashboard" / "static"
    assert _sha(static / "favicon.svg") == GLYPH_SHA256, FIX
    assert (static / "Geist-Variable.woff2").read_bytes() == Path(brand.FONTS["geist.woff2"]).read_bytes(), FIX
    assert (static / "GeistMono-Variable.woff2").read_bytes() == Path(brand.FONTS["geist-mono.woff2"]).read_bytes(), FIX
    assert (static / "GEIST-OFL.txt").read_bytes() == (KIT / "fonts" / "GEIST-OFL.txt").read_bytes(), FIX
    assert "SIL OPEN FONT LICENSE" in (KIT / "fonts" / "GEIST-OFL.txt").read_text()


# The document that shows each page, its icon and its theme colour.
DOCUMENTS = {
    "agents/operator_watch.html": ("agents/operator_watch.html", '<link rel="icon" href="/favicon.svg" type="image/svg+xml">'),
    "agents/video/page.html": ("agents/video/page.html", '<link rel="icon" href="favicon.svg" type="image/svg+xml">'),
    "agents/chat_ui/console.html": ("agents/chat_ui/console.html", '<link rel="icon" href="/icon.svg" type="image/svg+xml">'),
    "extensions/dashboard/static/app.css": ("extensions/dashboard/static/index.html", '<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">'),
    "agents/artifact_ui/gallery.html": ("agents/artifact_ui/gallery.html", '<link rel="icon" href="/favicon.svg" type="image/svg+xml">'),
    # The viewer's tab shows the published page's own emoji, drawn by the server: not the glyph.
    "agents/artifact_ui/shell.html": ("agents/artifact_ui/shell.html", '<link rel="icon" href="{{FAVICON_HREF}}">'),
}


@pytest.mark.parametrize("page", _sync().PAGES)
def test_a_page_declares_the_icon_and_shows_the_mark(page):
    assert page in DOCUMENTS, f"{page}: name its document and icon in tests/test_brand.py"
    doc, icon = DOCUMENTS[page]
    html = (REPO / doc).read_text(encoding="utf-8")
    assert icon in html, doc
    assert MARK in html and ">OPENBEAST</span>" in html, doc
    assert re.search(r'<a class="brand"|<a id="title" href="#/" class="brand"', html), doc
    # One rule (review 2026-12-25, U012-20): a light-capable page declares
    # the media-qualified pair, a dark-only one the single dark colour.
    metas = re.findall(r'<meta name="theme-color"[^>]*>', html)
    if '<html lang="en" data-theme="dark">' in html:
        assert metas == [f'<meta name="theme-color" content="{brand.THEME_COLOR}">'], doc
    else:
        assert metas == [
            f'<meta name="theme-color" content="{brand.THEME_COLOR_LIGHT}" media="(prefers-color-scheme: light)">',
            f'<meta name="theme-color" content="{brand.THEME_COLOR}" media="(prefers-color-scheme: dark)">'], doc
    assert "Geist" in (REPO / page).read_text(encoding="utf-8") and "@font-face" in (REPO / page).read_text(encoding="utf-8")


def test_every_served_page_is_branded():
    """A new page under agents/ or an extension must embed the kit (add it to PAGES in
    scripts/brand-sync.py). There are no exceptions."""
    branded = {DOCUMENTS[p][0] for p in _sync().PAGES}
    found = {str(p.relative_to(REPO)) for root in ("agents", "extensions") for p in (REPO / root).rglob("*.html")}
    assert found - branded == set(), "an unbranded page: see docs/BRAND.md, 'A new page'"


def test_the_dashboard_is_dark_only_through_the_kits_own_switch():
    html = (REPO / "extensions/dashboard/static/index.html").read_text()
    assert '<html lang="en" data-theme="dark">' in html and '<meta name="color-scheme" content="dark">' in html


# ── beast-diffusion serves the icon and the fonts from the kit ───────────────────

@pytest.fixture()
def video(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import video_server as vs
    from test_video import FakeEngine
    monkeypatch.setenv("BEAST_VIDEO_DIR", str(tmp_path))
    # TestClient sends Host: testserver, which the pinned Host refuses.
    monkeypatch.setenv("BEAST_VIDEO_ALLOWED_HOSTS", "testserver")
    return TestClient(vs.create_app(vs.Settings(), engine=FakeEngine(), start_worker=False))


def test_beast_video_serves_the_glyph_and_the_fonts(video):
    r = video.get("/favicon.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert hashlib.sha256(r.content).hexdigest() == GLYPH_SHA256
    assert "max-age=604800" in r.headers["cache-control"] and r.headers["x-content-type-options"] == "nosniff"
    assert video.get("/favicon.ico").status_code == 204          # the artifact server's convention
    for name, path in brand.FONTS.items():
        r = video.get(f"/fonts/{name}")
        assert r.status_code == 200 and r.headers["content-type"] == "font/woff2"
        assert r.content == Path(path).read_bytes() and r.content[:4] == b"wOF2"
        assert "max-age=604800" in r.headers["cache-control"]
    for bad in ("/fonts/GEIST-OFL.txt", "/fonts/nope.woff2", "/fonts/favicon.svg"):
        assert video.get(bad).status_code == 404, bad
    page = video.get("/")
    assert "font-src" not in page.headers["content-security-policy"]          # default-src 'self' covers them
    assert 'url("fonts/geist.woff2")' in page.text and 'url("fonts/geist-mono.woff2")' in page.text


def test_beast_video_names_its_mode_beside_the_mark():
    page = (REPO / "agents/video/page.html").read_text()
    assert '<span class="brand-sub" id="svc">beast-diffusion</span></a></h1>' in page
    assert page.count('$("svc").textContent = t.title') == 2            # showMode and brand()
    assert '$("title").textContent' not in page                          # which would erase the mark


# ── beast-chat: the console, its icon set, the fonts, the transcript ─────────

@pytest.fixture()
def chat(tmp_path, monkeypatch):
    import chat_server
    from test_chat_server import Rig
    monkeypatch.setattr(chat_server, "_SCOPE_PREFIX", [])
    return Rig(tmp_path, monkeypatch)


def test_beast_chat_serves_the_glyph_and_the_fonts_and_its_csp_admits_them(chat):
    import chat_server
    r = chat.anon.get("/icon.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert hashlib.sha256(r.content).hexdigest() == GLYPH_SHA256
    for name, path in brand.FONTS.items():
        r = chat.anon.get(f"/fonts/{name}")                     # ungated, like the icon: public bytes
        assert r.status_code == 200 and r.headers["content-type"] == "font/woff2"
        assert r.content == Path(path).read_bytes()
        assert f"/fonts/{name}" in chat_server.SHELL_PATHS      # the console opens offline in its own face
    assert chat.anon.get("/fonts/GEIST-OFL.txt").status_code == 404
    page = chat.anon.get("/")
    csp = page.headers["content-security-policy"]
    assert chat_server.console_csp(page.text) == csp and "font-src 'self';" in csp and "default-src 'none'" in csp
    assert "style-src 'unsafe-inline';" in csp and "http" not in csp
    m = chat.anon.get("/manifest.webmanifest").json()
    assert m["theme_color"] == m["background_color"] == brand.THEME_COLOR


def test_the_rasterised_icon_is_the_glyph():
    import chat_server as cs
    svg = brand.favicon_svg().decode()
    # the shapes the point test hard-codes are the favicon's
    assert 'd="M14 13h36v38H14z"' in svg and 'stroke-width="3"' in svg
    assert 'd="m22 24 8 8-8 8M34 40h9"' in svg and 'stroke-width="4"' in svg and 'stroke-linecap="square"' in svg
    rgb = lambda h: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))                     # noqa: E731
    assert (cs._ICON_BG, cs._ICON_FG, cs._ICON_BRIGHT) == (rgb("#050806"), rgb("#72ff8d"), rgb("#b7ffc4"))
    for x, y, want in ((32, 13, cs._ICON_FG), (14, 32, cs._ICON_FG), (50, 51, cs._ICON_FG), (51.4, 30, cs._ICON_FG),
                       (26, 28, cs._ICON_BRIGHT), (30, 32, cs._ICON_BRIGHT), (26, 36, cs._ICON_BRIGHT),
                       (38, 40, cs._ICON_BRIGHT), (44.5, 41.5, cs._ICON_BRIGHT), (32, 31.9, cs._ICON_BRIGHT),
                       (3, 3, cs._ICON_BG), (32, 20, cs._ICON_BG), (40, 30, cs._ICON_BG), (33.5, 32, cs._ICON_BG),
                       (46, 40, cs._ICON_BG), (20, 32, cs._ICON_BG), (53, 30, cs._ICON_BG)):
        assert cs._icon_colour(x, y) == want, (x, y)
    # a home-screen mask keeps only the middle 80%: the PNG's box stays inside it
    import math
    reach = math.hypot(51.5 - 32, 52.5 - 32) * cs._ICON_PNG_SCALE
    assert reach <= 0.4 * 64 * 1.0 + 0.5, reach


def test_the_transcript_export_carries_the_kit(tmp_path):
    import chat_server
    log = tmp_path / "t.jsonl"
    log.write_text(json.dumps({"type": "assistant", "content": "hello"}) + "\n")
    page = chat_server.render_transcript_html({"id": "s1", "kind": "agent", "state": "done", "title": "T",
                                              "transcript": str(log)})
    assert brand.style() in page and MARK in page and ">OPENBEAST</span>" in page
    assert '<p class="eyebrow">Transcript</p>' in page and "<script" not in page.lower()
    assert not re.search(r"https?://", page)


# ── beast-ark's index ────────────────────────────────────────────────────────

def test_the_ark_index_carries_the_kit_and_survives_without_it(monkeypatch):
    from ark import serve as SV
    head = SV._index_head()
    assert brand.style() in head and SV._INDEX_CSS in head
    assert '<link rel="icon" href="data:image/svg+xml,' in head and f'content="{brand.THEME_COLOR}"' in head
    assert "<svg" not in head and '"' not in brand.favicon_data_uri()        # the glyph cannot close the attribute
    from urllib.parse import unquote
    assert unquote(brand.favicon_data_uri().split(",", 1)[1]) == brand.favicon_svg().decode().strip()
    monkeypatch.setattr(SV, "brand", None)                                   # ark copied without agents/brand/
    assert SV._index_head() == ""


def test_the_docs_name_the_kit_and_the_command():
    doc = (REPO / "docs" / "BRAND.md").read_text()
    for word in ("agents/brand/", "scripts/brand-sync.py", "tests/test_brand.py", "brand:tokens:start"):
        assert word in doc, word
    for page in _sync().PAGES:
        assert page in doc, page
    assert "BRAND.md" in (REPO / "docs" / "README.md").read_text()
    assert "scripts/brand-sync.py" in (KIT / "README.md").read_text()


def test_theme_colors_are_the_tokens_page_colours():
    """THEME_COLOR / THEME_COLOR_LIGHT are tokens.css's dark and light --void."""
    tokens = (KIT / "tokens.css").read_text(encoding="utf-8")
    voids = re.findall(r"--void: (#[0-9a-f]{6})", tokens)
    assert voids[0] == brand.THEME_COLOR_LIGHT and set(voids[1:]) == {brand.THEME_COLOR}
