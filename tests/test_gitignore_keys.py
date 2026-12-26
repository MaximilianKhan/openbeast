"""Key, token and credential files stay out of commits; the tracked public keys stay in.

.gitignore carries defensive patterns (*.key, *.token, *.pem, *credentials*.json,
ssh key names) because operators feed gate keys from files and a key saved next
to a checkout must never reach `git add -A`. The vendored TensorFold release
public keys are re-included by name, and nothing ordinary (id_utils.py) is hidden.

Run: python3 -m pytest tests/test_gitignore_keys.py -q
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _git(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], input=stdin, capture_output=True, text=True)


def _ignored(paths: list[str]) -> list[str]:
    r = _git("check-ignore", "--no-index", "--stdin", stdin="\n".join(paths) + "\n")
    if r.returncode not in (0, 1):
        pytest.skip(f"git check-ignore unavailable: {r.stderr.strip()}")
    return r.stdout.split()


@pytest.mark.parametrize("path", [
    "spark-hydra-gate.key", "scripts/gate.key", "cloudflared.token", "ntfy.token",
    "client.p12", "server.pem", "agents/private.pem", "gcp-credentials.json",
    "credentials.json", "id_rsa", "id_rsa.pub", "id_ed25519", "keys/id_ecdsa",
])
def test_key_files_are_ignored(path):
    assert _ignored([path]) == [path]


@pytest.mark.parametrize("path", [
    "agents/ark/keys/tensorfold-release-key.pem",
    "scripts/backends/tensorfold/release-key.pem",
    "agents/id_utils.py", "scripts/identity.sh",
])
def test_public_keys_and_ordinary_files_are_not_ignored(path):
    assert _ignored([path]) == []


def test_no_tracked_file_is_ignored():
    """A pattern that matched a tracked file would hide its next edit's new siblings."""
    r = _git("ls-files", "-ci", "--exclude-standard")
    if r.returncode != 0:
        pytest.skip("not a git checkout")
    assert r.stdout.split() == []


def test_tracked_pem_files_are_public_keys():
    r = _git("ls-files", "-z", "*.pem")
    if r.returncode != 0:
        pytest.skip("not a git checkout")
    pems = [p for p in r.stdout.split("\0") if p]
    assert pems
    for p in pems:
        text = (ROOT / p).read_text()
        assert "BEGIN PUBLIC KEY" in text and "PRIVATE KEY" not in text, p
