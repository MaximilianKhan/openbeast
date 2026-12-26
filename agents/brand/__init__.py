"""The OpenBeast brand kit: one set of tokens, component rules, icon and fonts for every page a
rig serves (docs/BRAND.md, agents/brand/README.md).

A page file embeds tokens.css and brand.css verbatim between marker comments, and
scripts/brand-sync.py rewrites those blocks from here. A page generated in Python (the beast-chat
transcript export, the beast-ark index) calls style() when it renders. Services serve FAVICON
and FONTS from this directory at their own origin. Stdlib only, any Python >= 3.9.
"""
from __future__ import annotations

import os
import re
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
BLOCKS = ("tokens", "brand")
FAVICON = os.path.join(HERE, "favicon.svg")
#: served name -> file; both are variable fonts (SIL OFL 1.1, fonts/GEIST-OFL.txt)
FONTS = {"geist.woff2": os.path.join(HERE, "fonts", "geist.woff2"),
         "geist-mono.woff2": os.path.join(HERE, "fonts", "geist-mono.woff2")}
#: The near-black behind the glyph: a page's theme-color and a manifest's background.
THEME_COLOR = "#050806"
#: The light theme's page colour (tokens.css light --void): a light-capable
#: page's theme-color for prefers-color-scheme: light, beside THEME_COLOR.
THEME_COLOR_LIGHT = "#f4f7f3"


def css(name: str) -> str:
    """The canonical text of one block: "tokens" or "brand"."""
    if name not in BLOCKS:
        raise ValueError(name)
    with open(os.path.join(HERE, name + ".css"), encoding="utf-8") as f:
        return f.read()


def block(name: str) -> str:
    """One block between its markers, as a page carries it."""
    return f"/* brand:{name}:start */\n{css(name)}/* brand:{name}:end */"


def style() -> str:
    """Both blocks, for a <style> element or the top of a stylesheet."""
    return "\n".join(block(n) for n in BLOCKS)


def _pattern(name: str) -> "re.Pattern[str]":
    return re.compile(r"/\* brand:%s:start \*/.*?/\* brand:%s:end \*/" % (name, name), re.S)


def embedded(text: str, name: str) -> "str | None":
    """What a page carries between one pair of markers (markers included), or None."""
    m = _pattern(name).search(text)
    return m.group(0) if m else None


def embed(text: str) -> str:
    """`text` with every marked block replaced by the canonical one. A page without a pair of
    markers is an error: it would silently keep an old brand."""
    for name in BLOCKS:
        fresh = block(name)
        text, n = _pattern(name).subn(lambda _m: fresh, text)
        if n != 1:
            raise ValueError(f"expected one brand:{name} block, found {n}")
    return text


def favicon_svg() -> bytes:
    with open(FAVICON, "rb") as f:
        return f.read()


def favicon_data_uri() -> str:
    """The glyph as a data: URI, for a page with no route to spare."""
    return "data:image/svg+xml," + quote(favicon_svg().decode("utf-8").strip(), safe="/=:")
