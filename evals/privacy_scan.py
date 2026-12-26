"""The repo-wide privacy scan: no install's own account, tailnet or address in
a committed file (AGENTS.md: committed material uses <user>, <tailnet> and
<addr>; the real values live in the private ~/.config/openbeast/DEVICES.md).

Every rule is an ALLOW list of documented placeholders, never a deny list of
real values, so this file never has to spell what it keeps out:

  * a home path /home/<name>, /Users/<name>, /media/<name>, /run/media/<name>,
    and the dash-encoded form a Claude Code scratchpad or worktree name
    carries (-Users-<name>-), with <name> not a generic placeholder;
  * a Tailscale name <host>.<tailnet>.ts.net whose <tailnet> label is not a
    placeholder, and any tail<6 hex> label (the shape Tailscale assigns);
  * a tailnet (CGNAT, 100.64.0.0/10) address not in the documented examples;
  * a Spark factory host name spark-<4 hex> other than spark-aaaa/bbbb/cccc.

When ~/.config/openbeast/DEVICES.md exists on the machine running the scan,
its IPv4 addresses, ts.net names and tail labels are refused too (minus the
documented fabric rails and examples). Those values are read at run time
and never printed: a hit names the file, the line and "a DEVICES.md value".

Used by tests/test_privacy_scan.py (every tracked file outside EXCLUDE) and
by evals/v5_board.py add_run_checked (a result file before it is copied into
the board). Not an era file: it decides nothing about a measured unit.
"""
from __future__ import annotations

import ipaddress
import os
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Deliberately historical records, not rewritten by hand: scratch/archive/ is
# an unedited provenance record (scratch/README.md), research logs are raw
# tool output kept as evidence.
EXCLUDE = ("scratch/archive/",)
# Research cache fingerprints a resume compares by path; they leave this list
# with tests/test_no_home_paths.py's PENDING (the same five files), when the
# content-hash fingerprint change rewrites them. Never hand-edited.
EXCLUDE_FILES = frozenset({
    "research/lowrank/experiments/04-served-v0/codes-kron-clean/meta.json",
    "research/lowrank/experiments/24-yaqa-lite/codes-input/meta.json",
    "research/lowrank/experiments/24-yaqa-lite/codes-kron/meta.json",
    "research/lowrank/experiments/26-lloyd-gauge/codes-repro/meta.json",
    "research/lowrank/experiments/26-lloyd-gauge/state-lloyd/meta.json",
})
EXCLUDE_SUFFIX = {"research/": ".log"}

# Generic home names the docs and fixtures use.
HOME_OK = frozenset({
    "openbeast", "openbeast-models", "openbeast-recipes", "openbeast-runs", "usb", "usb-like",
    "user", "USER", "x", "u", "ob", "op", "me", "you", "someone", "alice", "bob", "Carol", "Shared",
    "eval", "work", "drive", "ark", "hf", "stray", "Documents",
    # files and dirs under a test's fake root, and two web paths (.../media/...)
    "ins.toml", "ntfy.token", "p.hujson", "ref-ds", "ref-ds1214", "ref-glm", "sanitize", "scrollbar.css",
})
# Anywhere in a path, a test's fake root ("$T/root/home/<name>") included.
HOME_RE = re.compile(r"(?:/run)?/(?:home|Users|media)/([A-Za-z0-9_][A-Za-z0-9_.-]*)")
DASH_HOME_RE = re.compile(r"(?<=/)-(?:Users|home)-([A-Za-z0-9_.]+)-")
# <host>.<tailnet>.ts.net: the tailnet label, when there is a host before it
TSNET_RE = re.compile(r"\b[A-Za-z0-9-]+\.([A-Za-z0-9-]+)\.ts\.net\b")
TAILNET_OK = frozenset({
    "example", "tail", "tail0", "tail1", "tail123", "tail1234", "tail0000", "tailnet", "othernet",
    "your-tailnet", "their-tailnet", "tn", "x", "Example",
})
TAIL_HEX_RE = re.compile(r"\btail[0-9a-f]{6}\b")
IPV4_RE = re.compile(r"(?<![\d.])(?<!==)(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
CGNAT = ipaddress.IPv4Network("100.64.0.0/10")
CGNAT_OK = frozenset({
    "100.64.0.0", "100.64.0.1", "100.64.0.2", "100.64.0.7", "100.64.0.9", "100.64.1.2",
    "100.64.10.1", "100.64.10.2", "100.64.10.4", "100.64.10.5", "100.64.10.6", "100.64.10.7",
    "100.70.0.5", "100.100.1.1", "100.100.1.2", "100.100.1.9", "100.100.100.100",
    "100.101.102.103",
})
SPARK_HEX_RE = re.compile(r"\bspark-([0-9a-f]{4})\b(?!-\d)")    # not spark-2026-11-16
SPARK_OK = frozenset({"aaaa", "bbbb", "cccc"})
# Documented values a DEVICES.md may also hold: the pair's fabric rails
# (docs/SPARK_HYDRA.md) and the generic examples.
DEVICES_OK_NETS = (ipaddress.IPv4Network("10.100.216.0/24"), ipaddress.IPv4Network("10.100.217.0/24"),
                   ipaddress.IPv4Network("127.0.0.0/8"), ipaddress.IPv4Network("192.0.2.0/24"),
                   ipaddress.IPv4Network("198.51.100.0/24"), ipaddress.IPv4Network("203.0.113.0/24"))
DEVICES_OK = frozenset({"0.0.0.0", "10.0.0.5", "10.0.0.1", "192.168.1.20", "192.168.1.50", "172.17.0.1"})
DEVICES_FILE = Path(os.path.expanduser("~/.config/openbeast/DEVICES.md"))


def _addr(s: str):
    try:
        return ipaddress.IPv4Address(s)
    except ValueError:
        return None


def device_values(path: Path = DEVICES_FILE) -> frozenset[str]:
    """The private values of this machine's DEVICES.md (empty when absent)."""
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return frozenset()
    vals: set[str] = set()
    for m in IPV4_RE.finditer(text):
        ip = _addr(m.group(1))
        if ip is None or str(ip) in DEVICES_OK or str(ip) in CGNAT_OK:
            continue
        if str(ip).endswith((".0", ".255")):        # a network or broadcast address
            continue
        if any(ip in n for n in DEVICES_OK_NETS):
            continue
        vals.add(str(ip))
    for m in TSNET_RE.finditer(text):
        if m.group(1) not in TAILNET_OK:
            vals.add(m.group(1) + ".ts.net")
    vals.update(TAIL_HEX_RE.findall(text))
    return frozenset(vals)


def line_hits(line: str, private: frozenset[str] = frozenset()) -> list[str]:
    """The kinds of private data on one line (empty = clean). A kind names
    the rule, plus the matched text only when that text is a pattern match
    the reader must see to fix it; a DEVICES.md value is never echoed."""
    hits = []
    for m in HOME_RE.finditer(line):
        if m.group(1) not in HOME_OK:
            # the name masked: a hit must not print the login it found
            hits.append(f"home path {m.group(0)[:-len(m.group(1))]}{m.group(1)[0]}...")
    for m in DASH_HOME_RE.finditer(line):
        if m.group(1) not in HOME_OK:
            hits.append("dash-encoded home path (a scratchpad or worktree name)")
    for m in TSNET_RE.finditer(line):
        if m.group(1) not in TAILNET_OK:
            hits.append("tailnet name (use <tailnet> or example.ts.net)")
    if TAIL_HEX_RE.search(line):
        hits.append("tailnet label tail<hex>")
    for m in IPV4_RE.finditer(line):
        ip = _addr(m.group(1))
        if ip is not None and ip in CGNAT and str(ip) not in CGNAT_OK:
            hits.append("tailnet address (use 100.64.10.x, or add a placeholder to CGNAT_OK)")
    for m in SPARK_HEX_RE.finditer(line):
        if m.group(1) not in SPARK_OK:
            hits.append("Spark factory host name (use spark-aaaa)")
    if private and any(v in line for v in private):
        hits.append("a DEVICES.md value")
    return hits


def scan_text(text: str, private: frozenset[str] = frozenset()) -> list[tuple[int, str]]:
    return [(n, h) for n, line in enumerate(text.splitlines(), 1) for h in line_hits(line, private)]


def scan_file(path: str | Path, private: frozenset[str] | None = None) -> list[str]:
    """'line: kind' for each hit in one file (empty = clean or not text)."""
    if private is None:
        private = device_values()
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    return [f"{n}: {h}" for n, h in scan_text(text, private)]


def tracked_files(repo: Path = REPO) -> list[str]:
    out = subprocess.run(["git", "-C", str(repo), "ls-files", "-z"], capture_output=True,
                         check=True).stdout.decode()
    files = []
    for rel in out.split("\0"):
        if not rel or rel.startswith(EXCLUDE) or rel in EXCLUDE_FILES:
            continue
        if any(rel.startswith(d) and rel.endswith(sfx) for d, sfx in EXCLUDE_SUFFIX.items()):
            continue
        files.append(rel)
    return files


def scan_repo(repo: Path = REPO) -> list[str]:
    private = device_values()
    bad = []
    for rel in tracked_files(repo):
        p = repo / rel
        if not p.is_file() or p.is_symlink():
            continue
        bad += [f"{rel}:{hit}" for hit in scan_file(p, private)]
    return bad


if __name__ == "__main__":
    import sys
    hits = scan_repo()
    print("\n".join(hits) if hits else "privacy scan: clean")
    sys.exit(1 if hits else 0)
