"""Exercise the owner shortcut without touching the real broker."""

import copy
import subprocess

import pytest

from scripts import bop


@pytest.fixture
def broker(monkeypatch):
    pool = {"mode": "off", "enabled": False, "active": 0}
    data = {"enabled": False, "pools": {"cluster": pool}}
    calls = []

    def dispatch(*args):
        calls.append(args)
        if args == ("on", "--pool", "cluster"):
            pool["mode"] = "on"
        elif args == ("on",):
            data["enabled"] = pool["enabled"] = True
        elif args == ("off",):
            data["enabled"] = pool["enabled"] = False
            pool["mode"] = "off"
        else:
            assert args == ("status", "--local")
        return copy.deepcopy(data)

    monkeypatch.setattr(bop, "run", dispatch)
    return data, pool, calls


def test_full_cycle(broker, capsys):
    _data, _pool, calls = broker
    assert bop.main([]) == 0
    assert calls == [("status", "--local")]
    assert bop.main(["on"]) == 0
    assert "global ON" in capsys.readouterr().out
    assert bop.main(["on"]) == 0
    assert [c for c in calls if c[0] == "on"] == [("on", "--pool", "cluster"), ("on",)]
    assert bop.main(["off"]) == 0
    assert calls[-2:] == [("off",), ("status", "--local")]
    assert "global OFF" in capsys.readouterr().out


def test_already_selected(broker, capsys):
    _, pool, calls = broker
    pool["mode"] = "on"
    assert bop.main(["status"]) == 0
    assert "selected, inactive" in capsys.readouterr().out
    assert bop.main(["on"]) == 0
    assert ("on", "--pool", "cluster") not in calls


@pytest.mark.parametrize("mode", ["private", "unconfirmed", "draining", "unknown"])
def test_no_override(broker, mode):
    _, pool, calls = broker
    pool["mode"] = mode
    assert bop.main(["on"]) == 1
    assert all(c[0] == "status" for c in calls)


def test_no_guessing_or_implicit_activation(broker):
    data, pool, calls = broker
    data["pools"]["second"] = pool.copy()
    assert bop.main(["on"]) == 1
    assert bop.main(["yes"]) == 2
    assert all(c[0] == "status" for c in calls)


def test_denial_still_reports_status(broker, monkeypatch, capsys):
    original = bop.run

    def deny(*args):
        if args[0] == "on":
            raise subprocess.CalledProcessError(1, "on")
        return original(*args)

    monkeypatch.setattr(bop, "run", deny)
    assert bop.main(["on"]) == 1
    assert "global OFF" in capsys.readouterr().out


def test_unreachable_stop_first(monkeypatch, capsys):
    calls = []

    def unavailable(*args):
        calls.append(args)
        raise OSError()

    monkeypatch.setattr(bop, "run", unavailable)
    assert bop.main(["off"]) == 1
    assert calls == [("off",), ("status", "--local")]
    assert "unknown" in capsys.readouterr().err


def test_still_active(broker):
    broker[1]["active"] = 1
    assert bop.main(["off"]) == 1


def test_live_activity_and_trial(monkeypatch, tmp_path):
    import json
    import time

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    folder = tmp_path / "openbeast/v2/trial"
    folder.mkdir(parents=True)
    now = int(time.time())

    def put(name, x):
        (folder / name).write_text(json.dumps(x))
        (folder / name).chmod(0o600)

    put(
        "schedule.json",
        {
            "start": now - 200,
            "windows": [
                {"at": now - 60, "workers": 6},
                {"at": now + 120, "workers": 8},
            ],
        },
    )
    put(
        "progress.json",
        {
            "phase": "running",
            "heartbeat": now - 3,
            "start": now - 200,
            "end": now + 600,
            "batches": [
                {"index": 0, "size": 6, "correct": 6, "seconds": 9.7, "retries": 0}
            ],
        },
    )
    put("health.json", {"state": "healthy", "checked": now - 40})
    put("run.log", {"kind": "sent", "ref": "trial"})
    data = {
        "enabled": True,
        "parallel": 8,
        "jobs": [],
        "pools": {
            "cluster": {
                "mode": "on",
                "active": 0,
                "enabled": True,
                "last_sample": {"total": 16, "busy": 0, "at": now},
            }
        },
    }

    def frame():
        return bop.bop_tui.render(bop.with_trial(copy.deepcopy(data)), 100, 30, now=now)

    screen = frame()
    assert "BETWEEN ROUNDS" in screen and "6/6 correct" in screen
    compact = bop.bop_tui.render(bop.with_trial(copy.deepcopy(data)), 36, 14, now=now)
    assert (
        "6/6 correct" in compact and "0 retries" in compact and "8 workers" in compact
    )
    assert "8 workers  ·  in 2m00s" in screen and "Watchdog  healthy" in screen
    data["jobs"].append(
        {
            "ref": "other",
            "states": ["running"] * 8,
            "workers": [
                {
                    "state": "running",
                    "pool": "cluster",
                    "since": now,
                    "seconds": 0,
                    "generated": 0,
                    "cap": 1024,
                    "retries": 0,
                }
            ]
            * 8,
        }
    )
    screen = frame()
    assert "BETWEEN ROUNDS" in screen and "8 of 8 workers active" in screen
    # A lease can precede a live request. Display both independent readings.
    assert "█" in screen and "All clients  0/16 busy" in screen
    data["jobs"][0]["ref"] = "trial"
    assert "TRIAL  /  RUNNING" in frame()
    data["jobs"] = []
    data["pools"]["cluster"]["last_sample"].update(busy=8, at=now - 30)
    assert "8/16 busy" not in frame() and "█" not in frame()
    (folder / "STOP").touch()
    assert "TRIAL  /  STOPPED" in frame() and "Next  " not in frame()
    (folder / "progress.json").write_text("corrupt")
    assert "UNKNOWN" in frame() and "0 of 8" in frame()


def test_short_batch_retained_without_trial(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    data = {
        "enabled": True,
        "parallel": 8,
        "pools": {},
        "history": [
            {
                "ref": "abc",
                "duration": 11,
                "at": 100,
                "review": 8,
                "tasks": 8,
                "generated": 1200,
            }
        ],
    }
    frame = bop.bop_tui.render(bop.with_trial(data), 80, 24, now=118)
    assert "Last batch  8/8 returned" in frame and "18.0s ago" in frame


def test_global_streams_include_independent_clients(broker):
    data, pool, _ = broker
    data.update(enabled=True, parallel=8)
    pool.update(
        enabled=True,
        mode="on",
        last_sample={
            "total": 16,
            "busy": 3,
            "at": 100,
            "reserve": 1,
            "available": 8,
            "queued": 0,
        },
    )
    for width in (36, 80, 140):
        view = bop.bop_tui.render(data, width, 30, now=101)
        assert "3/16 busy · 13 free" in view
        assert "█" in view or width < 42
    assert "Op capacity 8" in view and "0 of 8 workers active" in view
    assert "stale" in bop.bop_tui.stream_line(pool, 116, 80)
    pool["last_sample"].pop("busy")
    assert "unavailable" in bop.bop_tui.stream_line(pool, 101, 80)


def test_refresh_respects_policy_and_cache(broker, monkeypatch):
    data, pool, _ = broker
    probes = []
    monkeypatch.setattr(bop, "snapshot", lambda *, probe=False: probes.append(probe))
    monkeypatch.setattr(bop.time, "time", lambda: 100)
    bop.report()
    data["enabled"] = True
    for mode in ("private", "draining", "off", "unconfirmed"):
        pool.update(mode=mode, enabled=False)
        bop.report()
    pool.update(enabled=True, mode="on", cooldown=5)
    bop.report()
    pool.update(cooldown=0, last_sample={"at": 99})
    bop.report()
    assert probes == []
    pool["last_sample"]["at"] = 80
    bop.report()
    assert probes == [True]


def test_dashboard_single_probe_when_slow(broker, monkeypatch):
    import threading

    data, pool, _ = broker
    data.update(enabled=True)
    pool.update(enabled=True, mode="on")
    started, release = threading.Event(), threading.Event()
    calls = []

    def snap(*, probe=False):
        if probe:
            calls.append(1)
            started.set()
            release.wait(2)
            raise OSError()
        return data

    monkeypatch.setattr(bop, "snapshot", snap)
    live = bop.LiveStatus()
    try:
        live()
        assert started.wait(1)
        live.due = 0
        live()
        assert calls == [1]
    finally:
        release.set()
        live.pending.join(1)
