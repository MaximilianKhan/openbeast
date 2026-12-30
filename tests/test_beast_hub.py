import sqlite3
from agents import beast_hub as hub


def test_restarts_and_stale(tmp_path):
    p = tmp_path / "hub.db"
    checks = {"one": {}}
    for at in (1, 61):
        db = sqlite3.connect(p)
        hub.tick(db, checks, at, lambda c: ("unknown", ""))
        db.close()
    db = sqlite3.connect(p)
    assert hub.report(db, checks, 61)
    hub.tick(db, checks, 121, lambda c: ("ok", ""))
    assert db.execute("select state from events order by id").fetchall() == [
        ("unknown",),
        ("ok",),
    ]
    assert not hub.report(db, checks, 121)
    assert hub.report(db, checks, 120)
    assert hub.report(db, checks, 272)
    assert hub.report(db, {"two": {}}, 121)


def test_slot():
    data = dict(
        beast_slot=2, model=dict(id="a"), healthy=True, slots=dict(busy=1, total=2)
    )
    assert hub.slot(data, "a")[0] == "ok"
    assert hub.slot(data, "b")[0] == "model mismatch"
    data["healthy"] = False
    assert hub.slot(data, "a")[0] == "unhealthy"
    assert hub.probe({"url": "http://example.org/api/slot"})[0] == "invalid endpoint"


def test_backup_failure_has_priority_and_recovery_is_history(tmp_path, capsys):
    import os

    ok = tmp_path / "ok"
    failure = tmp_path / "failed"
    ok.touch()
    failure.write_text("101 NAS reserve")
    checks = {
        "backup": {"kind": "backup", "ok": str(ok), "failed": str(failure), "hours": 24}
    }
    os.utime(ok, (100, 100))
    os.utime(failure, (101, 101))
    db = sqlite3.connect(":memory:")
    hub.tick(db, checks, 110)
    assert hub.report(db, checks, 110) == 1
    assert "NAS reserve" in capsys.readouterr().out
    os.utime(ok, (120, 120))
    hub.tick(db, checks, 122)
    assert hub.report(db, checks, 122) == 0
    assert "failed" not in capsys.readouterr().out
    assert [e["state"] for e in hub.fleet.read(db, 122)["events"]] == ["ok", "failed"]
    assert hub.fleet.read(db, 300)["rows"][0]["state"] == "stale"


def test_cluster_telemetry_is_filtered_and_missing_nodes_invalidate_links():
    config = dict(
        kind="cluster", cluster="unused", nodes=["a", "b"], links=[["a", "b"]]
    )
    node = dict(
        name="a",
        state="up",
        last_ok_age_s=4,
        procs=["PRIVATE"],
        gpu=dict(util_pct=3, mem_pct=15, temp_c=41, power_w=11, unified=True),
        ram=dict(pct=15),
        cpu=dict(util_pct=3),
        disk=dict(free_b=10**12, pct=70),
    )
    edge = dict(a="a", b="b", lanes=[dict(state="up", reply=True)] * 2)
    doc = dict(
        generated_at=101, nodes=[node, dict(node, name="b")], ring=dict(edges=[edge])
    )

    def sample(now=100):
        return hub.fleet.collect("cluster", config, lambda _: doc, now)

    assert sample()["a / b"] == ("ok", dict(lanes=2))
    assert "PRIVATE" not in str(sample())
    assert sample(200)["a"][0] == "unknown"
    doc["nodes"].pop()
    assert sample()["b"][0] == "unknown"
    assert sample()["a / b"][0] == "unverified"
    doc["nodes"].append(node)
    assert sample()["a"][0] == "unknown"


def test_share_uses_full_size_counts(monkeypatch):
    monkeypatch.setattr(hub.fleet.os.path, "ismount", lambda p: True)
    monkeypatch.setattr(
        hub.fleet, "cmd", lambda *a: "dev 11702751232 7282768860 4419982372 63% /share"
    )
    assert hub.fleet.volume("/share")[1]["free"] == 4526.1


def test_sample_window_and_history(tmp_path):
    db = sqlite3.connect(tmp_path / "hub.db")
    c = {"pool": dict(url="https://example.invalid/api/slot", expected="expected")}
    for t in (1, 601, 3601):
        hub.tick(db, c, t, lambda _: ("ok", "v3  2/4 busy  expected"))
    assert hub.fleet.read(db, 3601, 1)["history"] == {"pool": [[3601, {"busy": 2}]]}
    hub.tick(db, c, 700000, lambda _: ("unknown", ""))
    assert not hub.fleet.read(db, 700000, 14400)["history"]


def test_snapshot_reconciles_config_and_filters_private_fields(tmp_path):
    import json
    import time

    c = {"pool": {"url": "https://not-public/api/slot", "expected": "local"}}
    db = sqlite3.connect(tmp_path / "hub.db")
    hub.tick(db, c, int(time.time()), lambda _: ("ok", "v3  2/4 busy  local"))
    c["new"] = {"host": "not-public", "port": 22}
    (tmp_path / "checks.json").write_text(json.dumps(c))
    data = hub.fleet.snapshot(tmp_path, 60)
    assert "not-public" not in json.dumps(data)
    assert [(r["kind"], r["state"]) for r in data["rows"]] == [
        ("slot", "ok"),
        ("transport", "missing"),
    ]
