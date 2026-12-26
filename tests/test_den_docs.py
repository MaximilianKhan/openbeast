"""beast-den's docs say what the code does (review 2026-12-15).

An offline Spark model works from the docs (docs/SELF_DEVELOPMENT.md): a
page that says a built feature is "not built", or a runbook that nothing
links to, sends it the wrong way. These checks pin the map and the
milestone table.
"""

from __future__ import annotations

import re
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
COMPANIONS = ("HERDR_BACKEND.md", "BEAST_DEN_MODE_S.md", "BEAST_DEN_OPENCODE.md",
              "BEAST_DEN_DEPS.md", "TAILNET_POLICY.md")


def test_every_den_page_is_linked_from_the_map_and_from_beast_den():
    readme = (DOCS / "README.md").read_text()
    den = (DOCS / "BEAST_DEN.md").read_text()
    for page in COMPANIONS:
        assert (DOCS / page).exists(), page
        assert f"]({page})" in readme, f"docs/README.md does not link {page}"
        assert f"]({page}" in den, f"BEAST_DEN.md does not link {page}"


def test_beast_den_milestones_are_not_marked_unbuilt():
    den = (DOCS / "BEAST_DEN.md").read_text()
    rows = {m.group(1): m.group(0) for m in
            re.finditer(r"^\| \*\*(M\d)\*\* \|.*$", den, re.M)}
    for m in ("M4", "M5", "M6"):
        assert m in rows and "Not built" not in rows[m], rows.get(m)
    # Whitespace is collapsed first, so a rewrap of the doc cannot hide a
    # stale sentence from the guard.
    flat = " ".join(den.split())
    for stale in ("They do not write it yet", "could be added one day",
                  "that is M4 and not built", "**What is not built (M4):**"):
        assert stale not in flat, stale


def test_den_pages_do_not_place_the_code_on_a_branch():
    """The den is on main since PR #440; a page that says "on branch feat/"
    sends a reader to look for the code on a branch (review 2026-12-25)."""
    for page in ("BEAST_DEN.md",) + COMPANIONS:
        text = re.sub(r"\s+", " ", (DOCS / page).read_text())
        assert "on branch `feat/" not in text, page
        assert "on branch feat/" not in text, page


def test_opencode_page_does_not_call_m4_unbuilt():
    text = re.sub(r"\s+", " ", (DOCS / "BEAST_DEN_OPENCODE.md").read_text())
    assert "once M4 is built" not in text
