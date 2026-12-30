"""Replay upstream responses through the real worker, scheduler and local ledger."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from agents import op_broker as ob
from agents import op_metrics as metrics
from agents import op_service
from scripts import bop_tui as ui


@pytest.fixture
def broker(tmp_path, monkeypatch):
    core = ob.Broker(
        ob.Ledger(tmp_path),
        {
            "rigs": {"pool": {"model": "demo"}},
            "timeout": 180,
            "parallel": 3,
            "max_tokens": 2048,
        },
    )
    core.control("on", "pool", owner=True)
    core.control("on", None, owner=True)
    monkeypatch.setattr(ob.v1.eval_lock, "live_reason", lambda: None)

    async def probe(*_):
        return {
            "available": 3,
            "per_minute": 20,
            "model": "demo",
            "context_budget": 64000,
        }

    monkeypatch.setattr(ob.v1, "probe", probe)
    return core


TASK = {"id": "private-id", "question": "private brief", "check": "verify it"}
RIG = SimpleNamespace(
    inference="http://example.invalid", key="", pool=SimpleNamespace(model="demo")
)


async def tick(b):
    await b.tick(None, {"pool": RIG}, None)
    await asyncio.gather(*list(b.active.values()))
    b.reap()
    b.expire()


@pytest.mark.parametrize(
    "mode",
    [
        "stop",
        "length",
        "tools",
        "filter",
        "cancel",
        "budget",
        "deadline",
        "429",
        "unknown",
    ],
)
def test_retry(broker, monkeypatch, mode):
    b = broker
    calls = []

    async def request(*args, body, key):
        calls.append(body)
        if mode == "429":
            raise ob.v1.httpx.HTTPStatusError(
                "limited", request=None, response=SimpleNamespace(status_code=429)
            )
        finish = "length" if len(calls) == 1 else mode
        msg = {"content": "private result"}
        if mode == "tools":
            msg["tool_calls"] = [{"name": "anything"}]
        if mode == "filter":
            finish = "content_filter"
        result = {
            "model": "demo",
            "choices": [{"finish_reason": finish, "message": msg}],
            "usage": {
                "completion_tokens": body["max_tokens"] if finish == "length" else 51
            },
        }
        if mode == "unknown":
            result.pop("usage")
        return result

    monkeypatch.setattr(ob.v1, "request", request)

    async def run():
        k = b.submit([TASK])
        j = b.job(k)
        if mode == "budget":
            j["tokens_left"] = 1536
        await tick(b)
        if mode == "cancel":
            b.cancel(k)
        if mode == "deadline":
            j["deadline"] = 0
        await tick(b)
        await tick(b)
        assert calls[0]["max_tokens"] == 1536
        assert len(calls) == (2 if mode in ("stop", "length", "unknown") else 1)
        assert bool(b.cooldown) == (mode == "429")
        if len(calls) == 2:
            assert calls[1]["max_tokens"] == 2048 and "1200 characters" in str(calls[1])
            assert "private result" not in str(calls[1])
        s = b.summary()
        assert "private" not in json.dumps(s)
        h = s["history"][-1]
        assert h["retries"] == len(calls) - 1
        assert h["review"] == int(mode == "stop")
        if mode == "stop":
            assert h["generated"] == 1587 and h["review_tokens"] == 51
            assert j["tokens_left"] == 32 * 2048 - 1587
        if mode == "unknown":
            assert h["missing_usage"] == 2
        if mode == "length":
            assert h["length_stops"] == 2

    asyncio.run(run())


def test_budget():
    assert metrics.budget({"brief": {"context": "a" * 2000}, "turns": 0}, 2048) == 2048
    assert metrics.budget({"brief": {}, "turns": 0}, 512) == 512


def test_plan():
    row = {"tasks": 2, "turns": 2, "review": 2, "builds": 0, "duration": 20}
    assert metrics.plan([], 0)["recommendation"] == "local"
    assert metrics.plan([row], 2, 2, 80, 10)["recommendation"] == "measure"
    assert metrics.plan([row] * 3, 2, 4, 80, 10)["estimated_seconds"] == 50
    assert metrics.plan([row] * 3, 2, 4, 80, 10)["recommendation"] == "delegate"
    assert metrics.plan([row] * 3, 2, 4, 50, 10)["recommendation"] == "local"
    assert (
        metrics.plan([row] * 3 + [dict(row, review=0)], 2, 4, 80, 10)["recommendation"]
        == "local"
    )
    with pytest.raises(ValueError):
        metrics.plan([], 1, True)


def test_compare(broker):
    values = {
        "solo_seconds": 100,
        "assisted_seconds": 50,
        "solo_tokens": 3500,
        "assisted_tokens": 1800,
        "quality": "equal",
    }
    svc = SimpleNamespace(b=broker)

    async def run():
        data = {"op": "compare", "client": "cli", "values": values}
        with pytest.raises(ValueError):
            await op_service.Service.rpc(svc, dict(data, client="codex"))
        row = await op_service.Service.rpc(svc, data)
        assert row["speedup"] == 2 and row["frontier_delta"] == 1700
        assert broker.summary()["comparisons"] == [row]
        for bad in (
            {"solo_tokens": True},
            {"assisted_seconds": 0},
            {"quality": "?"},
            {"text": "raw"},
        ):
            with pytest.raises(ValueError):
                metrics.comparison(dict(values, **bad))

    asyncio.run(run())


@pytest.mark.parametrize("width,height", [(24, 7), (36, 12), (80, 24), (144, 40)])
def test_screen(broker, width, height):
    data = broker.summary()
    data["pools"]["pool"]["last_sample"] = {
        "total": 4,
        "busy": 2,
        "reserve": 1,
        "model": "\033[2J",
    }
    for tab in range(3):
        view = ui.render(data, width, height, tab)
        assert "\033" not in view and len(view.split("\r\n")) == height
        assert all(len(x) < width for x in view.splitlines())


def test_unrelated_work_continues(broker, monkeypatch):
    calls = []

    async def worker(_, rig, body):
        calls.append(body["max_tokens"])
        if len(calls) == 1:
            return {"state": "failed", "reason": "length limit"}
        return {
            "state": "review",
            "untrusted_text": "verified",
            "truncated": False,
            "completion_tokens": 5,
        }

    monkeypatch.setattr(ob.v1, "worker", worker)

    async def run():
        a = broker.submit([TASK])
        await tick(broker)
        b = broker.submit([TASK])
        await tick(broker)
        assert sorted(calls) == [1536, 1536, 2048]
        assert all(broker.status(k)["done"] for k in (a, b))
        assert broker.summary()["history"][-2]["missing_usage"] == 1

    asyncio.run(run())


@pytest.mark.parametrize(
    "tier,initial",
    [("simple", 1024), ("routine", 2048), ("review", 4096), ("deep", 8192)],
)
def test_effort(tier, initial):
    t = {"brief": {"effort": tier}, "turns": 0}
    assert metrics.budget(t, 16384) == initial
    t.update(retry_pending=True, turns=1)
    assert metrics.budget(t, 16384) == initial * 2
    assert metrics.budget(t, 1024) == 1024


def test_swarm(tmp_path, monkeypatch):
    import time

    monkeypatch.setenv("BEAST_OPERATOR_DIAGNOSTICS_UNTIL", str(int(time.time()) + 3600))
    b = ob.Broker(
        ob.Ledger(tmp_path),
        {
            "rigs": {"pool": {"model": "demo", "limit": 8}},
            "max_tokens": 16384,
            "parallel": 8,
            "timeout": 1200,
        },
    )
    b.control("on", "pool", owner=True)
    b.control("on", owner=True)
    monkeypatch.setattr(ob.v1.eval_lock, "live_reason", lambda: None)

    async def probe(*_):
        return {
            "model": "demo",
            "available": 8,
            "context_budget": 64000,
            "per_minute": 120,
        }

    async def request(*_, body, key):
        n = body["max_tokens"]
        await asyncio.sleep(0)
        assert n in (8192, 16384)
        return {
            "model": "demo",
            "choices": [
                {
                    "finish_reason": "length" if n == 8192 else "stop",
                    "message": {"content": "secret-reply"},
                }
            ],
            "usage": {
                "completion_tokens": n,
                "completion_tokens_details": {"reasoning_tokens": n - 12},
            },
        }

    monkeypatch.setattr(ob.v1, "probe", probe)
    monkeypatch.setattr(ob.v1, "request", request)

    async def run():
        batch = b.submit(
            [{**TASK, "id": f"private{i}", "effort": "deep"} for i in range(8)]
        )
        await b.tick(None, {"pool": RIG}, None)
        assert len(b.active) == 8 and b.summary()["jobs"][0]["missing_usage"] == 0
        await asyncio.gather(*b.active.values())
        await tick(b)
        assert b.status(batch)["tokens_left"] == 0
        h = b.summary()["history"][-1]
        assert h["review"] == 8 and h["reasoning_reports"] == 16 and h["retries"] == 8
        d = b.diagnostics.report()
        assert len(d["turns"]) == 16 and d["turns"][-1]["reasoning"] == 16372
        for value in ("private", batch, "secret-reply"):
            assert value not in json.dumps(d)
        b.diagnostics.until = 0
        assert not b.diagnostics.report()["turns"]

    asyncio.run(run())


def test_partial_wave_uses_matching_history():
    full = {"tasks": 2, "turns": 2, "review": 2, "builds": 0, "duration": 10}
    small = {**full, "tasks": 1, "turns": 1, "review": 1, "duration": 4}
    rows = [full] * 3 + [small] * 3
    assert metrics.plan(rows, 2, 3, 18, 1)["estimated_seconds"] == 15
    assert metrics.plan(rows[:4], 2, 3, 18, 1)["recommendation"] == "measure"
    assert (
        metrics.plan(rows[:3] + [{**small, "review": 0}] * 3, 2, 3, 55, 1)[
            "recommendation"
        ]
        == "local"
    )


def test_compact_pause():
    assert (
        "Ⅱ"
        in ui.render({"enabled": True, "pools": {}}, 20, 10, paused=True).splitlines()[
            0
        ]
    )


def test_deadline_classification(broker, monkeypatch):
    async def run():
        k = broker.submit([TASK])

        async def worker(*args):
            broker.mono[k] = 0
            return {"state": "review", "untrusted_text": "too late", "truncated": False}

        monkeypatch.setattr(ob.v1, "worker", worker)
        await tick(broker)
        assert broker.status(k)["results"][0]["state"] == "timeout"

    asyncio.run(run())


@pytest.mark.parametrize(
    "bad", [{"interactive": True}, {"level": 1}, {"context": "x" * 17000}]
)
def test_benchmark_scope(broker, bad):
    with pytest.raises(ValueError):
        broker.submit([{**TASK, **bad}], benchmark=True)


def test_benchmark_retention(broker):
    k = broker.submit([TASK], "codex", "a" * 32, benchmark=True)
    assert broker.summary()["inbox_used"] == 1
    assert broker.submit([TASK], "codex", "a" * 32, benchmark=True) == k
    with pytest.raises(ValueError):
        broker.submit([TASK], "codex", "a" * 32)
    with pytest.raises(ValueError):
        broker.submit([TASK], benchmark=True)
    broker.cancel(k)
    broker.expire()
    assert broker.summary()["inbox_used"] == 0
    assert broker.status(k)["done"]
    assert broker.summary()["history"][-1]["benchmark"]
    for i in range(127):
        broker.data["jobs"][str(i)] = broker.job(k)
    with pytest.raises(ValueError):
        broker.submit([TASK], benchmark=True)
    token = broker.submit([TASK])
    assert broker.summary()["inbox_used"] == 1
    assert broker.status(token)["done"] is False


def test_trial_never_dilutes_planning():
    row = {"tasks": 1, "turns": 1, "builds": 0, "review": 1, "duration": 100}
    synthetic = {**row, "benchmark": True, "duration": 2}
    assert (
        metrics.plan([row] * 3 + [synthetic] * 100, 1, 1, 50, 1)["recommendation"]
        == "local"
    )
    assert metrics.plan([synthetic] * 10, 1, 1, 50, 1)["recommendation"] == "measure"


def test_regular_inbox_still_bounded(broker):
    k = broker.submit([TASK])
    for i in range(31):
        broker.data["jobs"][str(i)] = broker.job(k)
    with pytest.raises(ValueError):
        broker.submit([TASK], benchmark=True)
    with pytest.raises(ValueError):
        broker.submit([TASK])
