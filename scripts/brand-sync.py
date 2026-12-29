#!/usr/bin/env python3
"""Write the brand kit (agents/brand/) into every page that embeds it.

    scripts/brand-sync.py           rewrite the marked blocks and the copied files
    scripts/brand-sync.py --check   change nothing; exit 1 and name what has drifted

A page carries tokens.css and brand.css between `/* brand:tokens:start */ ... /* brand:tokens:end */`
and `/* brand:brand:start */ ... /* brand:brand:end */`. The dashboard also keeps its own copies of
the icon and the two fonts (it serves only its static/ directory). tests/test_brand.py runs the
same check. Guide: docs/BRAND.md. Stdlib only.
"""
from __future__ import annotations

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "agents"))
import brand  # noqa: E402

#: Files that embed the two marked blocks. A new served page goes here.
PAGES = (
    "agents/operator_watch.html",
    "agents/video/page.html",
    "agents/chat_ui/console.html",
    "extensions/dashboard/static/app.css",
    "agents/artifact_ui/gallery.html",
    "agents/artifact_ui/shell.html",
)
#: Byte-for-byte copies of kit files, for a service that cannot read agents/brand/.
COPIES = {
    "extensions/dashboard/static/favicon.svg": "agents/brand/favicon.svg",
    "extensions/dashboard/static/Geist-Variable.woff2": "agents/brand/fonts/geist.woff2",
    "extensions/dashboard/static/GeistMono-Variable.woff2": "agents/brand/fonts/geist-mono.woff2",
    "extensions/dashboard/static/GEIST-OFL.txt": "agents/brand/fonts/GEIST-OFL.txt",
}


def _read(rel: str) -> bytes:
    with open(os.path.join(REPO, rel), "rb") as f:
        return f.read()


def drift() -> dict:
    """{path: the bytes it should hold} for every file that differs from the kit."""
    out = {}
    for rel in PAGES:
        have = _read(rel)
        want = brand.embed(have.decode("utf-8")).encode("utf-8")
        if want != have:
            out[rel] = want
    for rel, src in COPIES.items():
        want = _read(src)
        try:
            have = _read(rel)
        except OSError:
            have = None
        if want != have:
            out[rel] = want
    return out


def main(argv: list) -> int:
    check = "--check" in argv
    if [a for a in argv if a != "--check"]:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        todo = drift()
    except ValueError as e:
        print(f"brand-sync: {e}", file=sys.stderr)
        return 1
    for rel, data in sorted(todo.items()):
        if check:
            print(f"drifted: {rel}")
        else:
            with open(os.path.join(REPO, rel), "wb") as f:
                f.write(data)
            print(f"updated: {rel}")
    if check and todo:
        print("run scripts/brand-sync.py", file=sys.stderr)
        return 1
    if not todo:
        print("brand: every page matches the kit")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
