"""No tracked file carries this install's account, tailnet or address
(review X02-4; the rules are in evals/privacy_scan.py).

openbeast had no repo-wide guard while the website had several: the
2026-12-13 cleanup was by hand and missed 45 board files, and four new Sparks
(2026-12-26) bring new host names and addresses. This walks `git ls-files`
(minus scratch/archive/ and research logs, deliberately historical) with an
allow list of the documented placeholders, plus, on a machine that has one,
the values of ~/.config/openbeast/DEVICES.md (never printed).
tests/run_tests.sh runs it in its full Python suite.

The private-looking examples below are BUILT from pieces, so this file never
holds a string the scan refuses.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "evals"))

import privacy_scan as P  # noqa: E402

H = "/ho" + "me/"
U = "/Us" + "ers/"
TS = ".ts" + ".net"


def test_no_tracked_file_carries_private_data():
    bad = P.scan_repo()
    assert not bad, ("private data in tracked files (use <user>, ~/, <tailnet>, example.ts.net, "
                     "100.64.10.x or spark-aaaa; or add a generic placeholder to evals/privacy_scan.py):\n"
                     + "\n".join(bad[:40]))


def test_the_scan_refuses_what_it_is_for():
    assert P.line_hits(f'"binary": "{H}zed/ob/llama.cpp/build/bin/llama-server"')
    assert P.line_hits(f"cmd {U}zed/Documents/x")
    assert P.line_hits("WEIGHTS_DIR=/run/me" + "dia/zed/USB")
    assert P.line_hits('mkdir -p "$T/root' + H + 'zed/.ssh"')          # a fake root names a login too
    assert P.line_hits("/private/tmp/claude-501/-Us" + "ers-zed-proj/x/scratchpad")
    assert P.line_hits("https://rig.corp7" + TS + ":8443")
    assert P.line_hits("tail" + "a1b2c3")
    assert P.line_hits("ssh 100." + "77.12.9")
    assert P.line_hits("NODE_0=spark-" + "3f9e head")


def test_the_documented_placeholders_pass():
    for ok in (f"{H}openbeast/x {H}user/y {H}<user>/z {U}x/w ~/ob $HOME/a {H}u/ob-clone",
               "/media/usb/drive /media/$USER/x /run/media/$USER/USB-SSD",
               "https://beast.example" + TS + ":8443 spark-1.tail1234" + TS + " worker" + TS,
               "100.64.10.1 100.101.102.103 10.100.216.1 10.100.217.2 192.0.2.7",
               "spark-aaaa spark-bbbb TTFT-rig-vs-spark-2026-11-16.md",
               "[§5 N1](#n1-home-card-two-models-one-command)",
               "/private/tmp/claude-501/p/s/tasks/b1x2.output <scratchpad>/toolchains"):
        assert P.line_hits(ok) == [], ok


def test_a_hit_never_echoes_the_login_or_a_devices_value(tmp_path):
    hit = P.line_hits(f"{H}zedekiah/x")
    assert hit and "zedekiah" not in " ".join(hit)
    dev = tmp_path / "DEVICES.md"
    secret_ip = "10.20." + "30.40"
    dev.write_text(f"| rig | {secret_ip} | rig.tailq9z" + TS + " | fabric 10.100.216.1 | 192.0.2.4 |\n")
    vals = P.device_values(dev)
    assert secret_ip in vals and "10.100.216.1" not in vals and "192.0.2.4" not in vals
    hits = P.line_hits(f"addr {secret_ip}", vals)
    assert hits == ["a DEVICES.md value"]
    assert P.device_values(tmp_path / "absent.md") == frozenset()


def test_historical_records_are_out_of_scope():
    files = P.tracked_files()
    assert files and not [f for f in files if f.startswith("scratch/archive/")]
    assert not [f for f in files if f.startswith("research/") and f.endswith(".log")]
    assert "evals/leaderboard.json" in files and any(f.startswith("evals/boards/") for f in files)
    assert any(f.startswith("docs/") for f in files) and "tests/run_tests.sh" in files


def test_the_pending_research_files_are_the_home_path_tests_own():
    """The five research cache fingerprints are excluded for the reason
    tests/test_no_home_paths.py gives (a resume compares the stored path);
    the two lists move together."""
    sys.path.insert(0, str(REPO / "tests"))
    import test_no_home_paths
    assert P.EXCLUDE_FILES == frozenset(test_no_home_paths.PENDING)


def test_run_tests_runs_the_scan():
    """tests/run_tests.sh runs this file in its full Python suite (over
    tests/, minus the named blocks' files): it must never be --ignored."""
    text = (REPO / "tests" / "run_tests.sh").read_text()
    assert 'py_block "Full Python suite" "$REPO_DIR/tests"' in text
    assert "test_privacy_scan" not in text


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([os.path.abspath(__file__), "-q"]))
