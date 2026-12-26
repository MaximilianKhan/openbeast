#!/usr/bin/env python3
"""Pick the WG14 C working draft out of the document index.

Resolving this is genuinely awkward and the obvious heuristic is WRONG. The
index lists every WG14 *paper*, not just drafts, and carries no titles in its
HTML — so "highest N-numbered PDF" selected n3962, a two-page note titled
"clarify H.11.4 encoding conversion requirements". Shipping that as "the C
standard" would be worse than shipping nothing: a corpus that is confidently
wrong is one an agent will cite.

What actually separates a draft from a paper is SIZE: a C working draft runs
~700 pages and several MB; a paper is a few KB. So HEAD the newest candidates,
take the largest, and REFUSE anything under the floor rather than accept a
paper. Exit 3 (NO_CANDIDATE) on no qualifying candidate, so the caller fails
loudly. Not 1: a Python traceback also exits 1, and lang-library.sh must tell
"there is no draft" from "this script crashed".

Size is still only a proxy: a big Technical Specification draft or survey
paper can outweigh the draft. So the caller downloads the pick and runs
`--check` on it, which reads the title page (pdftotext, when installed) and
the PDF's /Title and requires "Programming languages — C"; on a mismatch it
tries the next-largest (`--all` lists every qualifying candidate, largest
first).

usage: wg14_pick.py <index.html> [--newest N] [--floor-bytes N] [--all]
       wg14_pick.py --check <file.pdf>
prints: <url>\t<bytes>   (one line per candidate with --all)
--check exits 0 the C draft, 4 not it, 5 cannot tell (no text to read)
"""
# Without this, `tuple[str, int] | None` below is evaluated at def time and
# the module fails to import on Python < 3.10 (macOS /usr/bin/python3 is 3.9).
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import urllib.request

BASE = "https://www.open-std.org/jtc1/sc22/wg14/www/docs/"
NO_CANDIDATE = 3
IS_DRAFT, NOT_DRAFT, CANNOT_TELL = 0, 4, 5
# "Programming languages — C" on the title page of every C working draft
# (em dash, en dash or hyphen; pdftotext and PDF strings differ).
C_TITLE = re.compile(r"programming\s+languages\s*[\u2014\u2013-]+\s*C(?![\w+#])", re.I)
UA = "openbeast-lang/1.0 (+https://github.com/MaximilianKhan/openbeast)"


def head_size(url: str, timeout: float = 20.0) -> int:
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return int(r.headers.get("Content-Length") or 0)
    except Exception:
        return 0


def candidates(html: str, newest: int) -> list[int]:
    ns = {int(m) for m in re.findall(r"n(\d{4})\.pdf", html, re.I)}
    return sorted(ns, reverse=True)[:newest]


def ranked(html: str, newest: int, floor: int) -> list[tuple[str, int]]:
    """Every candidate at or over the floor, largest first (newest on a tie)."""
    got = []
    for n in candidates(html, newest):
        url = f"{BASE}n{n}.pdf"
        size = head_size(url)
        if size >= floor and size > 0:
            got.append((url, size))
    return sorted(got, key=lambda c: -c[1])     # stable: newest first on a tie


def pick(html: str, newest: int, floor: int) -> tuple[str, int] | None:
    got = ranked(html, newest, floor)
    return got[0] if got else None


def _pdf_string(raw: bytes) -> str:
    """The body of a PDF literal (...) or hex <...> string, as text."""
    if raw.startswith(b"<"):
        try:
            b = bytes.fromhex(raw[1:-1].decode("ascii", "ignore"))
        except ValueError:
            return ""
    else:
        b = re.sub(rb"\\(.)", rb"\1", raw[1:-1])
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be", "ignore")
    return b.decode("latin-1")


def title_text(path: str) -> str:
    """What can be read of the document's title: the first two pages through
    pdftotext when it is installed, plus any /Title or XMP dc:title in the
    file's uncompressed bytes. Empty when nothing could be read."""
    parts = []
    exe = shutil.which("pdftotext")
    if exe:
        try:
            r = subprocess.run([exe, "-f", "1", "-l", "2", "-enc", "UTF-8", path, "-"],
                               capture_output=True, timeout=120)
            parts.append(r.stdout.decode("utf-8", "ignore"))
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        data = b""
    # A literal string may hold balanced parentheses ("9899:202y (E)").
    for m in re.finditer(rb"/Title\s*(\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\)|<[0-9A-Fa-f\s]*>)", data):
        parts.append(_pdf_string(m.group(1)))
    for m in re.finditer(rb"<dc:title>(.*?)</dc:title>", data, re.S):
        parts.append(re.sub(r"<[^>]+>", " ", m.group(1).decode("utf-8", "ignore")))
    return "\n".join(p for p in parts if p.strip())


def check(path: str) -> int:
    text = title_text(path)
    if not text.strip():
        return CANNOT_TELL
    return IS_DRAFT if C_TITLE.search(" ".join(text.split())) else NOT_DRAFT


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("index", nargs="?")
    ap.add_argument("--newest", type=int, default=40)
    ap.add_argument("--floor-bytes", type=int, default=1_000_000)
    ap.add_argument("--all", action="store_true", help="every qualifying candidate, largest first")
    ap.add_argument("--check", metavar="PDF", help="is this downloaded PDF the C working draft?")
    a = ap.parse_args()
    if a.check:
        return check(a.check)
    if not a.index:
        ap.error("an index file is required (or --check PDF)")
    html = open(a.index, errors="ignore").read()
    got = ranked(html, a.newest, a.floor_bytes)
    if not got:
        print(f"no WG14 candidate >= {a.floor_bytes} bytes in the newest "
              f"{a.newest} documents", file=sys.stderr)
        return NO_CANDIDATE
    for url, size in (got if a.all else got[:1]):
        print(f"{url}\t{size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
