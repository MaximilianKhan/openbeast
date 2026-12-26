"""Committed scripts, recipes, model profiles, locks and examples carry no install's own login,
home path or private network address (AGENTS.md: committed material uses <user> / <addr>
placeholders; the real ones live in the private ~/.config/openbeast/DEVICES.md and per-host files).

A home path is checked against a short allow list of generic names instead of a deny list, so
this file never has to spell the login it keeps out. A private (RFC 1918) IPv4 literal is
refused unless it is one of the generic examples below; example fabric addresses use the
documentation ranges (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24), which are not private.
A local SOURCE or WEIGHTS_DIR under a home is written ~/... and expanded on each node.

scratch/ (the closed 2026-09 campaign's live-looking tooling) is in scope too: its scripts find
the repo relative to themselves or from OB_ROOT. scratch/archive/ is left out on purpose: it is an
unedited provenance record (read-only, mode 644), not rewritten by hand.
"""
from __future__ import annotations

import ipaddress
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCOPE = ("scripts", "recipes", "scratch", ":(exclude)scratch/archive")

# /home/<name>, /media/<name>, /Users/<name>: generic names only.
# A <placeholder>, $USER or "..." is not a name.
HOME_OK = {"openbeast", "usb", "user"}
HOME_RE = re.compile(r"/(?:home|media|Users)/([A-Za-z0-9_][A-Za-z0-9_.-]*)")
# Private IPv4 literals that are generic examples, not this install's: a docs-style LAN host,
# the default docker bridge.
ADDR_OK = {"10.0.0.5", "192.168.1.20", "192.168.1.50", "192.168.100.10", "172.17.0.1"}
# A pinned package version (`nvidia-curand-cu12==10.3.9.90` in a hash lock) is not an address.
IPV4_RE = re.compile(r"(?<![\d.])(?<!==)(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")


def tracked() -> list[Path]:
    out = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", "--", *SCOPE],
                         capture_output=True, check=True).stdout.decode()
    return [REPO / p for p in out.split("\0") if p]


def scan(pattern_check) -> list[str]:
    bad = []
    for f in tracked():
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for hit in pattern_check(line):
                bad.append(f"{f.relative_to(REPO)}:{n}: {hit}")
    return bad


def _homes(line: str) -> list[str]:
    return [m.group(0) for m in HOME_RE.finditer(line) if m.group(1) not in HOME_OK]


def _private_addrs(line: str) -> list[str]:
    hits = []
    for m in IPV4_RE.finditer(line):
        try:
            ip = ipaddress.IPv4Address(m.group(1))
        except ValueError:
            continue
        rfc1918 = any(ip in ipaddress.IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
        if rfc1918 and str(ip) not in ADDR_OK:
            hits.append(str(ip))
    return hits


def test_no_login_home_paths_in_scripts_and_recipes():
    bad = scan(_homes)
    assert not bad, ("a home path names a login (write ~/..., $HOME, <user>, or add a generic name to "
                     "HOME_OK):\n" + "\n".join(bad))


def test_no_private_addresses_in_scripts_and_recipes():
    bad = scan(_private_addrs)
    assert not bad, ("a private IPv4 address is committed (use 192.0.2.x / 198.51.100.x placeholders, "
                     "keep the real ones in the per-host files):\n" + "\n".join(bad))


def test_the_guard_sees_what_it_is_for():
    assert _homes("SOURCE=/home/someone/openbeast-models/x") == ["/home/someone"]
    assert _homes("WEIGHTS_DIR=~/openbeast-models/x /home/openbeast/y /media/usb /media/$USER /home/<user>") == []
    assert _private_addrs('CLUSTER_NODES="local u@10.1.2.3"') == ["10.1.2.3"]
    assert _private_addrs("NODE_1=spark-2 worker 192.0.2.2,198.51.100.2 v1.2.10.4") == []
    assert _private_addrs("nvidia-curand-cu12==10.3.9.90 \\") == []
    assert _private_addrs("HOST=10.1.2.3") == ["10.1.2.3"]
