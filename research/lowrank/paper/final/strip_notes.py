#!/usr/bin/env python3
"""One-time: copy draft/*.md into final/sections/ with the dated editorial
notes removed. The draft keeps its revision history; the final does not.

Kept as the record of how sections/ was made. It refuses to run once sections/
holds any .md file: sections/ has since been revised (2026-10-09 referee
revision and later) and is the source of truth, so re-deriving it from the
draft would throw that work away."""
import re, pathlib, sys
here = pathlib.Path(__file__).parent
if any((here / "sections").glob("*.md")):
    sys.exit("strip_notes.py: sections/ already exists; this was a one-time migration, already done "
             "(edit sections/*.md directly)")
NOTE = re.compile(r"\s*(?<!\*)\*\((?:(?!\)\*).)*?20\d\d-\d\d-\d\d(?:(?!\)\*).)*?\)\*", re.S)
DASH = re.compile(r"\s*\*—[^*]*?20\d\d-\d\d-\d\d[^*]*?\*")
for src in sorted((here.parent / "draft").glob("0[1-7]*.md")):
    t = src.read_text()
    t = NOTE.sub("", t)
    t = DASH.sub("", t)
    (here / "sections" / src.name).write_text(t)
    print(src.name, len(t.split()))
