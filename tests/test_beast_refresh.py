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
