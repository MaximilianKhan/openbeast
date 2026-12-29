"""Extra machines are separate from the serving ring."""
import json
import time

import pytest

from extensions.dashboard import fleet


def test_auxiliary_readings(monkeypatch):
    probe = {"kind": "linux", "name": "Rig", "target": "private",
             "mounts": {"Local": "/", "Archive": "/srv/archive"}}

    def run(args, script):
        assert args[-2] == "private" and "StrictHostKeyChecking=yes" in args
        assert script.startswith('paths = ["/", "/srv/archive"]')
        return {"ram": [1, 2], "gpu": [10, 40, 1, 2, 145], "volumes": [[25, 100], None]}

    monkeypatch.setattr(fleet, "_run", run)
    data = fleet.collect(probe)
    assert data["gpu"]["temp_c"] == 40
    assert data["mounts_free_total_b"] == {"Local": [25, 100], "Archive": None}
    group = fleet.Fleet([probe, {"name": "Other", "kind": "planned"}])
    group.latest["Rig"] = (time.monotonic(), data)
    view = group.snapshot()
    assert view[0]["state"] == "reporting" and view[1]["state"] == "planned"
    assert "private" not in json.dumps(view) and "/srv/archive" not in json.dumps(view)
    group.latest["Rig"] = (time.monotonic() - 91, data)
    assert group.snapshot()[0]["state"] == "unknown" and "gpu" not in group.snapshot()[0]


def test_presence_is_explicit(monkeypatch):
    node = {"name": "Web", "kind": "tailnet", "target": "host"}
    peer = {"DNSName": "host.example.", "Online": True}
    monkeypatch.setattr(fleet, "_run", lambda args: {"Peer": {"a": peer}})
    assert fleet.collect(node) == {"state": "online"}
    peer["Online"] = False
    assert fleet.collect(node) == {"state": "offline"}
    peer["DNSName"] = "other.example."
    assert fleet.collect(node) == {"state": "unknown"}


def test_no_ssh_options_or_relative_mounts(tmp_path):
    f = tmp_path / "config"
    config = dict(name="Rig", kind="linux", target="worker")
    for override in (dict(target="-V"), dict(kind="unknown"), dict(mounts={"Data": "../other"})):
        f.write_text(json.dumps([{**config, **override}]))
        f.chmod(0o600)
        with pytest.raises(ValueError):
            fleet.load(f)
