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
