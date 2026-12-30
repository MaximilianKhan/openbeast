"""Offline tests of the nightly inventory, using a local bare repository."""

import fcntl
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMMAND = ROOT / "scripts/beast-refresh.sh"


def test_status_is_offline(tmp_path):
    assert COMMAND.is_file()
    result = subprocess.check_output([COMMAND, "status", "--state", tmp_path / "new"])
    assert json.loads(result)["result"] == "never-run"
    assert not (tmp_path / "new").exists()


@pytest.fixture
def observer(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "agents"))
    try:
        import refresh
    finally:
        sys.path.pop(0)
    monkeypatch.setattr(
        refresh, "snapshot", lambda _: {"commit": "zero", "groups": {"docs": "A"}}
    )
    return refresh


def test_calendar(observer, tmp_path):
    def at(hour):
        return observer.tick(tmp_path, datetime(2027, 1, 1, hour, tzinfo=timezone.utc))

    assert at(6)["result"] == "baseline"
    assert at(7)["result"] == "already-checked"
    assert at(8)["result"] == "unchanged"
    assert observer.status(tmp_path)["current"]["day"] == "2027-01-01"
    assert not observer.status(tmp_path)["publish_allowed"]


def test_concurrent(observer, tmp_path):
    with (tmp_path / "lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert observer.tick(tmp_path)["result"] == "busy"


def test_failure_preserves_current(observer, tmp_path, monkeypatch):
    first = observer.tick(tmp_path)

    def bad(_):
        raise ValueError("secret")

    monkeypatch.setattr(observer, "snapshot", bad)
    assert (
        observer.tick(tmp_path, datetime(2099, 1, 1, tzinfo=timezone.utc))["result"]
        == "failed"
    )
    assert observer.status(tmp_path)["current"] == first
    assert "secret" not in json.dumps(observer.status(tmp_path))


def test_plist(tmp_path):
    import plistlib

    state = tmp_path / "folder & space"
    job = plistlib.loads(
        subprocess.check_output([COMMAND, "launchd", "--state", state])
    )
    assert job["StartCalendarInterval"] == {"Hour": 0, "Minute": 0}
    assert job["RunAtLoad"]
    assert Path(job["ProgramArguments"][0]).is_absolute()
    assert job["ProgramArguments"][1:] == [
        "-I",
        str(ROOT / "agents/refresh.py"),
        "tick",
        "--state",
        str(state),
    ]
    assert not state.exists()


def test_pacific_summer_and_fall(observer, tmp_path):
    for hour, expected in [
        (6, "baseline"),
        (7, "unchanged"),
        (8, "already-checked"),
        (9, "already-checked"),
    ]:
        assert (
            observer.tick(tmp_path, datetime(2026, 11, 1, hour, tzinfo=timezone.utc))[
                "result"
            ]
            == expected
        )
    assert len(list(tmp_path.glob("day-*.json"))) == 2


def test_corrupt_snapshot_and_retry(observer, tmp_path):
    first = observer.tick(tmp_path)
    report = tmp_path / (first["digest"] + ".json")
    original = report.read_bytes()
    report.write_bytes(b"bad")
    later = datetime(2099, 1, 1, tzinfo=timezone.utc)
    result = observer.tick(tmp_path, later)
    assert result["result"] == "failed"
    assert result["error"] == "damaged-report"
    assert observer.status(tmp_path)["current"] == first
    report.write_bytes(original)
    assert observer.tick(tmp_path, later)["result"] == "unchanged"


def test_state_permissions(observer, tmp_path):
    link = tmp_path / "link"
    link.symlink_to(tmp_path)
    with pytest.raises(PermissionError):
        observer.tick(link)
    directory = tmp_path / "shared"
    directory.mkdir()
    directory.chmod(0o755)
    with pytest.raises(PermissionError):
        observer.tick(directory)


def test_low_disk_no_fetch(observer, tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        observer.shutil, "disk_usage", lambda _: SimpleNamespace(free=20 * 1024**3)
    )
    with pytest.raises(ValueError, match="low-disk"):
        observer.fetch(tmp_path)
    assert not (tmp_path / "main.git").exists()


def test_inventory_offline(observer, tmp_path, monkeypatch):
    # An uncommitted edit and a fetched module must both be ignored.
    def git(*args):
        return subprocess.check_output(
            [
                "git",
                "-C",
                str(tmp_path),
                "-c",
                "user.email=test@example.com",
                "-c",
                "user.name=test",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ]
        )

    git("init", "-q")
    monkeypatch.setattr(
        observer,
        "GROUPS",
        {"docs": ["sources.toml"], "ark": ["catalog.toml"], "assist": ["agents"]},
    )
    docs = tmp_path / "sources.toml"
    docs.write_bytes((ROOT / "agents/docs/sources.toml").read_bytes())
    (tmp_path / "catalog.toml").write_bytes(
        (ROOT / "agents/ark/catalog.toml").read_bytes()
    )
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents/__init__.py").write_text("raise AssertionError")
    git("add", "sources.toml", "catalog.toml", "agents/__init__.py")
    git("commit", "-qm", "baseline")
    git("update-ref", observer.REF, "HEAD")
    data = observer.inventory(tmp_path)
    assert data["ark"]["ripgrep_pin"]
    assert data["docs"]["sources"] > 0
    docs.write_text(
        docs.read_text().replace(
            'name = "llama-cpp"', 'name = "llama-cpp"\nrequires_ack = true'
        )
    )
    assert observer.inventory(tmp_path) == data
    git("commit", "-qm", "terms", "--", "sources.toml")
    git("update-ref", observer.REF, "HEAD")
    with pytest.raises(ValueError, match="policy-changed"):
        observer.inventory(tmp_path)


@pytest.mark.parametrize(
    "robots,head,api,body,expected",
    [
        (200, 200, 200, b"", "robots-changed"),
        (404, 302, 200, b"", "doc-metadata"),
        (404, 200, 429, b"", "release-metadata"),
        (404, 200, 200, b"A" * (512 * 1024 + 1), "release-metadata"),
        (
            404,
            200,
            200,
            b'{"tag_name":"1.0.0","draft":false,"prerelease":true}',
            "invalid-release",
        ),
        (404, 200, 200, b'{"tag_name":"1.0.0","draft":false,"prerelease":false}', None),
    ],
    ids=["robots", "redirect", "rate-limited", "oversize", "prerelease", "stable"],
)
def test_probes(observer, monkeypatch, robots, head, api, body, expected):
    requests = []

    def fake(host, path, method):
        requests.append((host, path, method))
        return [(robots, None, b""), (head, "etag", b""), (api, None, body)][
            len(requests) - 1
        ]

    monkeypatch.setattr(observer, "request", fake)
    monkeypatch.setattr(observer.time, "sleep", lambda _: None)
    if expected:
        with pytest.raises(ValueError, match=expected):
            observer.probes()
    else:
        assert observer.probes() == {
            "llama_cpp_server_etag": "etag",
            "ripgrep_release": "1.0.0",
        }
        assert requests == [
            ("raw.githubusercontent.com", "/robots.txt", "GET"),
            ("raw.githubusercontent.com", observer.DOC_PATH + ".md", "HEAD"),
            ("api.github.com", "/repos/BurntSushi/ripgrep/releases/latest", "GET"),
        ]
