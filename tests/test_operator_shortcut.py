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
