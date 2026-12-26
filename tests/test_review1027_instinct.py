#!/usr/bin/env python3
"""Review 2026-10-27 regression for beast-instinct (R3-F9): the scorer
launcher's bind cannot be overridden by extra args. Driven only into its
refusal paths; no llama-server is ever started.

Run: python3 -m pytest tests/test_review1027_instinct.py -q
"""
from __future__ import annotations

import pytest

from test_instinct_cli import SCORER_SH, free_port, scorer_env, sh


@pytest.mark.parametrize("extra", [["--host", "0.0.0.0"], ["--host=0.0.0.0"],
                                   ["-p", "8080"], ["--port", "8080"], ["--port=8080"],
                                   ["--metrics", "--host", "0.0.0.0"]])
def test_scorer_refuses_bind_overrides(tmp_path, extra):
    env = scorer_env(tmp_path, INSTINCT_SCORER_PORT=str(free_port()),
                     INFERENCE_URL="http://127.0.0.1:1")
    r = sh(SCORER_SH, *extra, env=env)
    assert r.returncode == 2 and "not accepted here" in r.stderr, (r.returncode, r.stderr)
    assert "no-such-weights" not in r.stderr          # refused BEFORE the weights check


def test_openjev_base_image_is_pinned_by_digest():
    """R10-07: a bare tag lets the base move under a rebuild."""
    import re

    from test_instinct_cli import REPO
    src = (REPO / "scripts" / "instinct" / "openjev" / "Dockerfile").read_text()
    m = re.search(r"^ARG BASE_IMAGE=(\S+)$", src, re.M)
    assert m, "no ARG BASE_IMAGE default"
    assert re.fullmatch(r"[\w./:-]+@sha256:[0-9a-f]{64}", m.group(1)), m.group(1)
    assert re.search(r"^FROM \$\{BASE_IMAGE\}$", src, re.M)


def test_openjev_buildkit_frontend_is_pinned_by_digest():
    """Review U071-4: `# syntax=docker/dockerfile:1.29` floated across patch
    releases, and that frontend runs the git ADD. The syntax line must stay
    (ADD --keep-git-dir needs it) and name an index digest."""
    import re

    from test_instinct_cli import REPO
    first = (REPO / "scripts" / "instinct" / "openjev" / "Dockerfile").read_text().splitlines()[0]
    assert re.fullmatch(r"# syntax=docker/dockerfile:1\.\d+\.\d+@sha256:[0-9a-f]{64}", first), first
