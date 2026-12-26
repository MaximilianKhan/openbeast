#!/usr/bin/env python3
"""scripts/lib/conf.sh _ob_conf_value — one read of openbeast.conf per source.

Each lookup used to fork `grep | tail` (~85 per source, 142 of the 320 ms a
source cost on a Spark; 2026-11-16 review). While conf.sh is being sourced
lookups now come from one pass over the file (_ob_conf_snapshot). These
tests pin that the snapshot answers exactly what the grep path answers, that
a write during the source is seen, and that the snapshot does not outlive
the source (a caller that writes the conf later must read the file again).

Run: pytest tests/test_conf_value.py
"""

import os
import shutil
import subprocess

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONF = (
    "# comment KEY=no\n"
    "  # SPACED=no\n"
    "PLAIN=one\n"
    "  INDENTED  =  two  \n"
    "QUOTED=\"three\"\n"
    "SINGLE='four'\n"
    "HALF=\"five\n"
    "EQUALS=a=b=c\n"
    "EMPTY=\n"
    "TWICE=first\n"
    "TWICE=second\n"
    "PREFIX_KEY=prefixed\n"
    "KEY=plain-key\n"
    "CRLF=win\r\n"
    "TABS=\tx y\t\n"
    "lower=ok\n"
    "LAST=no-newline"
)
KEYS = ["PLAIN", "INDENTED", "QUOTED", "SINGLE", "HALF", "EQUALS", "EMPTY",
        "TWICE", "PREFIX_KEY", "KEY", "CRLF", "TABS", "lower", "LAST",
        "MISSING", "SPACED", "comment"]


@pytest.fixture()
def repo(tmp_path):
    root = tmp_path / "repo"
    shutil.copytree(os.path.join(REPO, "scripts", "lib"), root / "scripts" / "lib")
    (root / "openbeast.conf").write_text(CONF)
    return root


def _bash(repo, script, tmp_path):
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "REPO_DIR": str(repo),
           "OB_CONF_READONLY": "1", "OB_CONF_LINTED": "1",
           "OPENBEAST_RUN_DIR": str(tmp_path / "run"),
           "OPENBEAST_SEARXNG_SECRET": "stub"}
    r = subprocess.run(["bash", "-c", script], env=env, capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


def _lookups(prefix: str) -> str:
    return prefix + "; ".join(
        f'printf "%s|%s|%s\\n" {k} "$(_ob_conf_value {k})" "$?"' for k in KEYS)


def test_the_snapshot_answers_what_grep_answers(repo, tmp_path):
    lib = 'source "$REPO_DIR/scripts/lib/conf.sh" >/dev/null 2>&1; '
    via_grep = _bash(repo, _lookups(lib), tmp_path)
    via_snap = _bash(repo, _lookups(lib + "_ob_conf_snapshot; "), tmp_path)
    assert via_snap == via_grep
    got = dict(line.split("|")[:2] for line in via_snap.splitlines())
    assert got["TWICE"] == "second" and got["EQUALS"] == "a=b=c"
    assert got["INDENTED"] == "two" and got["QUOTED"] == "three"
    assert got["KEY"] == "plain-key" and got["CRLF"] == "win"
    assert got["LAST"] == "no-newline" and got["MISSING"] == ""


def test_the_snapshot_is_dropped_when_the_source_ends(repo, tmp_path):
    (repo / "openbeast.conf").write_text("PLAIN=one\n")
    out = _bash(repo, 'source "$REPO_DIR/scripts/lib/conf.sh" >/dev/null 2>&1; '
                      'echo "${_OB_CONF_SNAP+set}"; '
                      'echo "PLAIN=changed" >> "$REPO_DIR/openbeast.conf"; '
                      '_ob_conf_value PLAIN', tmp_path)
    assert out.splitlines() == ["", "changed"]


def test_a_source_reads_the_conf_without_forking_per_key(repo, tmp_path):
    """Sourcing conf.sh no longer runs grep once per key: count execs of
    grep through a PATH shim."""
    shim = tmp_path / "shim"
    shim.mkdir()
    log = tmp_path / "grep.log"
    (shim / "grep").write_text(f'#!/bin/sh\necho x >> "{log}"\nexec /usr/bin/grep "$@"\n')
    (shim / "grep").chmod(0o755)
    env = {"PATH": f"{shim}:/usr/bin:/bin", "HOME": str(tmp_path), "REPO_DIR": str(repo),
           "OB_CONF_READONLY": "1", "OB_CONF_LINTED": "1",
           "OPENBEAST_RUN_DIR": str(tmp_path / "run"), "OPENBEAST_SEARXNG_SECRET": "stub"}
    r = subprocess.run(["bash", "-c", 'source "$REPO_DIR/scripts/lib/conf.sh" >/dev/null'],
                       env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    calls = len(log.read_text().splitlines()) if log.exists() else 0
    assert calls < 10, f"{calls} grep execs for one source"


def test_a_searxng_secret_written_during_the_source_is_read_back(repo, tmp_path):
    (repo / "openbeast.conf").write_text("PLAIN=one\n")
    env_script = ('unset OPENBEAST_SEARXNG_SECRET; OB_CONF_READONLY=; '
                  'source "$REPO_DIR/scripts/lib/conf.sh" >/dev/null 2>&1; '
                  'echo "$SEARXNG_SECRET"; _ob_conf_snapshot; _ob_conf_value SEARXNG_SECRET')
    a, b = _bash(repo, env_script, tmp_path).splitlines()
    assert a and a == b


# --- agents/obconf.py: the Python port answers what the shell answers --------
# X11-1 / X11-4: seven Python readers disagreed with _ob_conf_value and four
# boolean parsers with _ob_bool. Every Python reader now goes through
# agents/obconf.py; these vectors run through BOTH and must agree.

import sys  # noqa: E402

sys.path.insert(0, os.path.join(REPO, "agents"))
import obconf  # noqa: E402

VECTORS = CONF + "\n" + (
    'QCOMMENT="a b"   # note\n'
    "SQCOMMENT='zig'# tight\n"
    'QTHEN="x"y\n'
    'QINNER="a"b"\n'
    "BARE=pa #ss\n"
    "BAREQ=pa\" #ss\n"
    'QEMPTY=""\n'
    'QEMPTYC="" # c\n'
    "HASHONLY=# just a comment\n"
    'UNCLOSED="abc # x\n'
    "SPACE_EQ = spaced\n"
    "DUP=\"one\"  # first\n"
    "DUP=two  # second\n"
    "TRAILQ=abc'\n"
    "LANG_PACKS=\"zig\"   # just zig on this rig\n"
)
VKEYS = KEYS + ["QCOMMENT", "SQCOMMENT", "QTHEN", "QINNER", "BARE", "BAREQ",
                "QEMPTY", "QEMPTYC", "HASHONLY", "UNCLOSED", "SPACE_EQ", "DUP",
                "TRAILQ", "LANG_PACKS"]


def test_obconf_conf_value_matches_the_shell(repo, tmp_path):
    (repo / "openbeast.conf").write_text(VECTORS)
    lib = 'source "$REPO_DIR/scripts/lib/conf.sh" >/dev/null 2>&1; '
    out = _bash(repo, lib + "; ".join(
        f'printf "%s|%s|%s\\n" {k} "$(_ob_conf_value {k})" "$?"' for k in VKEYS), tmp_path)
    shell = {}
    for line in out.splitlines():
        k, v, rc = line.split("|")
        shell[k] = None if rc != "0" else v
    py = {k: obconf.conf_value(k, str(repo / "openbeast.conf")) for k in VKEYS}
    assert py == shell
    # The cases the review found, spelled out.
    assert py["QCOMMENT"] == "a b" and py["LANG_PACKS"] == "zig"
    assert py["BARE"] == "pa #ss"                 # unquoted: " #" is kept
    assert py["DUP"] == "two  # second"           # last line wins, verbatim
    assert py["QEMPTY"] is None and py["MISSING"] is None


BOOLS = ["true", "TRUE", "yes", "1", "on", "false", "No", "0", "off", "",
         "true  # note", '"true" # x', "true# x", "'on'", "ture", "maybe",
         "  yes  ", "#true", "true false", '"false"']


def test_obconf_as_bool_matches_ob_bool(repo, tmp_path):
    lib = 'source "$REPO_DIR/scripts/lib/conf.sh" >/dev/null 2>&1; '
    script = lib + "; ".join(
        f"printf '%s\\n' \"$(_ob_bool {_sq(v)} DEF K 2>/dev/null)\"" for v in BOOLS)
    shell = _bash(repo, script, tmp_path).splitlines()
    for v, sh in zip(BOOLS, shell):
        for default in (True, False):
            want = {"true": True, "false": False, "DEF": default}[sh]
            assert obconf.as_bool(v, default, "K") is want, (v, default, sh)


def test_obconf_as_bool_warns_once_about_a_non_boolean(capsys, monkeypatch):
    monkeypatch.setattr(obconf, "_WARNED", set())
    assert obconf.as_bool("ture", True, "DEN_SHED") is False   # never the default
    assert obconf.as_bool("ture", True, "DEN_SHED") is False
    err = capsys.readouterr().err
    assert err.count("DEN_SHED='ture' is not a boolean") == 1
    assert obconf.as_bool(None, True, "K") is True


def _sq(v: str) -> str:
    return "'" + v.replace("'", "'\\''") + "'"


def test_obconf_first_word_and_strip_comment():
    assert obconf.first_word('"strict"  # supply chain') == "strict"
    assert obconf.first_word("4#x") == "4" and obconf.first_word("") == ""
    assert obconf.strip_comment("/a/b  # where") == "/a/b"
    assert obconf.strip_comment("/a/b#c") == "/a/b#c"
    assert obconf.strip_comment("v\t# tab") == "v"


@pytest.mark.parametrize("raw,want", [
    ("600", 600), ("600  # bump", 600), ('"30"', 30), ("", 7), ("  ", 7),
    ("10m", 7), ("60/min", 7), ("1_000", 7), ("nan", 7), ("0", 7), ("-3", 7),
    ("99999", 7),
])
def test_obconf_env_int(raw, want, monkeypatch):
    monkeypatch.setattr(obconf, "_WARNED", set())
    assert obconf.env_int("K", 7, lo=1, hi=65535, env={"K": raw}) == want
    assert obconf.env_int("K", 7, env={}) == 7


def test_obconf_env_float(monkeypatch, capsys):
    monkeypatch.setattr(obconf, "_WARNED", set())
    assert obconf.env_float("T", 10.0, lo=0.001, env={"T": "2.5"}) == 2.5
    assert obconf.env_float("T", 10.0, lo=0.001, env={"T": "1e3"}) == 1000.0
    assert obconf.env_float("T", 10.0, lo=0.001, env={"T": "inf"}) == 10.0
    assert obconf.env_float("T", 10.0, lo=0.001, env={"T": "0"}) == 10.0
    err = capsys.readouterr().err
    assert "T='inf' is not a number" in err and "out of range" in err


# --- EDGE_* numeric keys (X11-3): validated where they are exported -----------

def _edge_env(repo, tmp_path, conf: str, env_extra: dict | None = None) -> dict:
    (repo / "openbeast.conf").write_text(conf)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "REPO_DIR": str(repo),
           "OB_CONF_READONLY": "1", "OB_CONF_LINTED": "1",
           "OPENBEAST_RUN_DIR": str(tmp_path / "run"),
           "OPENBEAST_SEARXNG_SECRET": "stub", **(env_extra or {})}
    keys = ["EDGE_PORT", "OPENBEAST_EDGE_PORT", "OPENBEAST_EDGE_RATE_LIMIT",
            "OPENBEAST_EDGE_MAX_INFLIGHT", "OPENBEAST_EDGE_MAX_BODY",
            "OPENBEAST_EDGE_READ_TIMEOUT", "OPENBEAST_EDGE_CONNECT_TIMEOUT"]
    script = ('source "$REPO_DIR/scripts/lib/conf.sh" >/dev/null 2>&1; '
              + "; ".join(f'printf "%s=%s\\n" {k} "${{{k}-ABSENT}}"' for k in keys)
              + '; for p in "${_OB_CONF_PROBLEMS[@]}"; do printf "P:%s\\n" "$p"; done')
    r = subprocess.run(["bash", "-c", script], env=env, capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    out = {}
    for line in r.stdout.splitlines():
        if line.startswith("P:"):
            out.setdefault("problems", []).append(line[2:])
        else:
            k, _, v = line.partition("=")
            out[k] = v
    return out


def test_edge_numbers_are_exported_clean(repo, tmp_path):
    got = _edge_env(repo, tmp_path,
                    "EDGE_RATE_LIMIT=30  # small box\nEDGE_MAX_INFLIGHT=\"4\"\n"
                    "EDGE_MAX_BODY=016777216\nEDGE_READ_TIMEOUT=1800\n"
                    "EDGE_CONNECT_TIMEOUT=2.5\nEDGE_PORT=8091  # moved\n")
    assert got["OPENBEAST_EDGE_RATE_LIMIT"] == "30"
    assert got["OPENBEAST_EDGE_MAX_INFLIGHT"] == "4"
    assert got["OPENBEAST_EDGE_MAX_BODY"] == "16777216"
    assert got["OPENBEAST_EDGE_READ_TIMEOUT"] == "1800"
    assert got["OPENBEAST_EDGE_CONNECT_TIMEOUT"] == "2.5"
    assert got["EDGE_PORT"] == got["OPENBEAST_EDGE_PORT"] == "8091"
    assert "problems" not in got


def test_a_bad_edge_number_is_reported_and_not_exported(repo, tmp_path):
    got = _edge_env(repo, tmp_path,
                    "EDGE_RATE_LIMIT=120/min\nEDGE_MAX_INFLIGHT=0\nEDGE_MAX_BODY=8MB\n"
                    "EDGE_READ_TIMEOUT=10m\nEDGE_CONNECT_TIMEOUT=0\nEDGE_PORT=http\n")
    for k in ("RATE_LIMIT", "MAX_INFLIGHT", "MAX_BODY", "READ_TIMEOUT", "CONNECT_TIMEOUT"):
        assert got[f"OPENBEAST_EDGE_{k}"] == "ABSENT", k
    assert got["EDGE_PORT"] == "8090"
    probs = "\n".join(got["problems"])
    for k in ("EDGE_RATE_LIMIT='120/min'", "EDGE_MAX_INFLIGHT='0'", "EDGE_MAX_BODY='8MB'",
              "EDGE_READ_TIMEOUT='10m'", "EDGE_CONNECT_TIMEOUT='0'", "EDGE_PORT='http'"):
        assert k in probs, k
    # A bad value in the ENV is dropped too, so the gate's default applies.
    got = _edge_env(repo, tmp_path, "# empty\n", {"OPENBEAST_EDGE_READ_TIMEOUT": "10m"})
    assert got["OPENBEAST_EDGE_READ_TIMEOUT"] == "ABSENT"
