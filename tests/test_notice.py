"""NOTICE names every third-party licence file the repository carries.

NOTICE once said the repository "does not vendor" third-party projects while
the tree held vendored xterm.js, nine imported skills and llama.cpp source
text. These checks keep it honest as material is added: each tracked
licence file must sit in a directory NOTICE names, and NOTICE must not go
back to the old claim.
"""
import os
import subprocess

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTICE = os.path.join(REPO, "NOTICE")


def _tracked_licence_files():
    out = subprocess.run(["git", "-C", REPO, "ls-files"], capture_output=True,
                         text=True, check=True).stdout.split("\n")
    found = []
    for path in out:
        base = os.path.basename(path).upper()
        if path in ("LICENSE", "NOTICE") or not path:
            continue
        if base.startswith(("LICENSE", "LICENCE", "COPYING")):
            found.append(path)
    return found


def _notice_text():
    with open(NOTICE, encoding="utf-8") as f:
        # NOTICE wraps long paths; joining lines lets a path split at a "/"
        # still match.
        return f.read().replace("/\n", "/").replace("\n", " ")


def test_every_licence_file_is_named_in_notice():
    text = _notice_text()
    files = _tracked_licence_files()
    assert files, "git ls-files found no third-party licence files"
    missing = [p for p in files if os.path.dirname(p) + "/" not in text]
    assert not missing, f"NOTICE does not name the directory of: {missing}"


def test_notice_does_not_claim_nothing_is_vendored():
    text = _notice_text().lower()
    assert "does not vendor" not in text
    assert "not vendored" not in text
    assert "included in this repository" in text
