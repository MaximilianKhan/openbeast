"""No absolute home-directory paths in tracked research/ and skills/ files.

An absolute home path (``/home/<name>/...`` or ``/Users/<name>/...``) in a
committed file does two kinds of harm: it publishes the operator's account
name, and it ties a script to one machine (a clone, a Spark or the offline
ark copy cannot run it). Research scripts derive their root from their own
location instead (``OPENBEAST_ROOT`` / ``LLAMA_CPP`` / ``WEIGHTS``, see
research/README.md "Paths"), and historical logs say ``<home>/...``.

Scope is research/ and skills/ only, the trees whose scrub has landed. Add
another tree to ``TREES`` when its own scrub lands.
"""
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TREES = ("research", "skills")

# A real account name after /home/ or /Users/: starts with a letter (macOS
# names may be capitalized). Placeholders (<home>, $HOME, ${USER}, ~/,
# /home/<user>/) never match.
HOME_PATH = re.compile(r"/(?:home|Users)/[A-Za-z][A-Za-z0-9._-]*/")

# Generic example names that are not anyone's account.
ALLOWED_NAMES = {"user", "username", "you", "yourname", "me", "runner",
                 "ubuntu", "example", "someone", "Shared"}

# Cache fingerprints that the content-hash fingerprint change rewrites; a resume
# compares the stored path, so they are not hand-edited here. Remove an entry
# once its file carries no home path.
PENDING = {
    "research/lowrank/experiments/04-served-v0/codes-kron-clean/meta.json",
    "research/lowrank/experiments/24-yaqa-lite/codes-input/meta.json",
    "research/lowrank/experiments/24-yaqa-lite/codes-kron/meta.json",
    "research/lowrank/experiments/26-lloyd-gauge/codes-repro/meta.json",
    "research/lowrank/experiments/26-lloyd-gauge/state-lloyd/meta.json",
}


def _tracked():
    try:
        out = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", *TREES],
                             capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [p for p in out.decode().split("\0") if p]


def _hits(text):
    for m in HOME_PATH.finditer(text):
        name = m.group(0).split("/")[2]
        if name not in ALLOWED_NAMES:
            yield m.group(0)


def test_pattern_catches_real_paths_and_spares_placeholders():
    assert list(_hits("cd /home/alice/Documents/openbeast"))
    assert list(_hits("open('/Users/bob/x.txt')"))
    assert list(_hits("/Users/Carol/Documents/openbeast"))
    for ok in ("<home>/Documents/openbeast", "$HOME/x", "~/x",
               "/home/<user>/x", "/home/user/x", "/Users/Shared/x", "${HOME}/x", "/homework/a/"):
        assert not list(_hits(ok)), ok


def test_no_home_paths_in_research_and_skills():
    bad = []
    for rel in _tracked():
        if rel in PENDING:
            continue
        p = REPO / rel
        try:
            data = p.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8192]:
            continue  # binary
        text = data.decode("utf-8", errors="replace")
        for ln, line in enumerate(text.splitlines(), 1):
            if any(True for _ in _hits(line)):
                bad.append(f"{rel}:{ln}")
                break
    assert not bad, ("absolute home paths (use OPENBEAST_ROOT/LLAMA_CPP/WEIGHTS "
                     "or <home>; research/README.md 'Paths'):\n  " + "\n  ".join(bad))


def test_pending_list_is_not_stale():
    """A PENDING file that no longer carries a home path must leave the list."""
    stale = []
    for rel in sorted(PENDING):
        p = REPO / rel
        if p.exists() and not list(_hits(p.read_text(errors="replace"))):
            stale.append(rel)
    assert not stale, "drop from PENDING: " + ", ".join(stale)
