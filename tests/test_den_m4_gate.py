#!/usr/bin/env python3
"""beast-den M4: den-* device keys in beast-gate (agents/edge.py).

A den host's agent key (a den OpenCode terminal on a Spark, or Continue run
from the rig against spark-1's gate) must take at most ONE of the pair's
slots. Pinned here:

  * a registry `max_inflight` (clients.sh max-inflight) is the device's cap;
  * a `den-*` device that names none is held to 1;
  * every other device keeps the gate's EDGE_MAX_INFLIGHT, exactly as before;
  * the Limiter adopts a changed cap live, like the rate.

Run: python3 -m pytest tests/test_den_m4_gate.py -q
"""
from __future__ import annotations

import importlib
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "agents"))


@pytest.fixture
def edge(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENBEAST_REPO_DIR", str(tmp_path))
    monkeypatch.setenv("OPENBEAST_EDGE_MAX_INFLIGHT", "4")
    monkeypatch.setenv("OPENBEAST_EDGE_RATE_LIMIT", "1000")
    import edge as _edge
    importlib.reload(_edge)
    return _edge


def _dev(i, **kw):
    d = {"id": i, "key_sha256": "0" * 64, "enrolled_at": "2026-12-15T00:00:00Z",
         "enroll_nonce": i}
    d.update(kw)
    return d


def test_device_max_inflight_rules(edge):
    f = edge.device_max_inflight
    assert f(_dev("laptop"), 4) == 4                      # unchanged default
    # Review 2026-12-15: never by name; clients.sh writes the 1 explicitly,
    # so a device that is merely called den-... keeps the gate's default.
    assert f(_dev("den-rig"), 4) == 4
    assert f(_dev("den-rig", max_inflight=1), 4) == 1     # what enrol writes
    assert f(_dev("den-rig", max_inflight=2), 4) == 2     # explicit wins
    assert f(_dev("laptop", max_inflight=1), 4) == 1
    assert f(_dev("laptop", max_inflight=9), 4) == 9
    # junk is ignored, never a grant: a bool, a string, zero, a negative
    for junk in (True, "3", 0, -1, 2.5, None):
        assert f(_dev("laptop", max_inflight=junk), 4) == 4
        assert f(_dev("den-x", max_inflight=junk), 4) == 4
    # "den" alone or a mid-string match is not the prefix
    assert f(_dev("den"), 4) == 4 and f(_dev("my-den-box"), 4) == 4


def test_limiter_holds_a_den_device_to_one(edge):
    lim = edge.Limiter()
    b = lim.bucket(_dev("den-rig", max_inflight=1))      # as clients.sh enrols it
    assert b.max_inflight == 1
    assert b.reserve() is None
    assert b.reserve() == "max_inflight"
    # a fan-out request cannot widen past the cap either
    b.release()
    assert b.reserve() is None and b.reserve_more(1) == "max_inflight"
    # every other device keeps the gate's cap
    other = lim.bucket(_dev("laptop"))
    assert other.max_inflight == 4
    assert [other.reserve() for _ in range(5)] == [None] * 4 + ["max_inflight"]


def test_limiter_adopts_a_changed_cap_live(edge):
    lim = edge.Limiter()
    dev = _dev("den-rig", max_inflight=1)
    b = lim.bucket(dev)
    assert b.reserve() is None
    # clients.sh max-inflight den-rig 2: the next request reads the new row
    dev2 = dict(dev, max_inflight=2)
    b2 = lim.bucket(dev2)
    assert b2 is b and b.max_inflight == 2      # same bucket, in-flight kept
    assert b.inflight == 1 and b.reserve() is None
    assert b.reserve() == "max_inflight"
    # lowered again: nothing new until in-flight drops below it
    b3 = lim.bucket(dict(dev, max_inflight=1))
    assert b3.max_inflight == 1 and b3.reserve() == "max_inflight"
    b3.release(2)
    assert b3.reserve() is None


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
