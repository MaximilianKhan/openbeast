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
    row = {
        "outcome": {"decision": "accepted"},
        "tasks": 2,
        "turns": 2,
        "review": 2,
        "builds": 0,
        "duration": 20,
    }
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
    full = {
        "outcome": {"decision": "accepted"},
        "tasks": 2,
        "turns": 2,
        "review": 2,
        "builds": 0,
        "duration": 10,
    }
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
    row = {
        "outcome": {"decision": "accepted"},
        "tasks": 1,
        "turns": 1,
        "builds": 0,
        "review": 1,
        "duration": 100,
    }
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


def test_rolling_and_repair(broker):
    rows = [dict(TASK, id="t" + str(i)) for i in range(16)]
    with pytest.raises(ValueError):
        broker.submit(rows)
    token = broker.submit(rows, rolling=True)
    j = broker.job(token)
    a, b = j["tasks"][:2]
    broker.complete(j, a, "ok")
    broker.complete(j, b, "wrong")
    broker.assess(token, a["id"], 0, "accepted")
    broker.assess(token, b["id"], 0, "repair", "Expected 4 for two plus two")
    assert a["decision"] == "accepted" and b["state"] == "pending"
    assert b["revision"] == 1 and "Expected 4" in str(broker.body(b))
    assert "Expected 4" not in str(broker.body(a))
    with pytest.raises(ValueError):
        broker.assess(token, b["id"], 0, "accepted")
    broker.complete(j, b, "still wrong")
    with pytest.raises(ValueError):
        broker.assess(token, b["id"], 1, "repair", "again")
    broker.assess(token, b["id"], 1, "rejected")
    assert broker.summary()["jobs"][-1]["accepted"] == 1


@pytest.mark.parametrize(
    "case",
    [
        "off",
        "private",
        "cancel",
        "toggle",
        "deadline",
        "budget",
        "turns",
        "accepted",
        "finished",
        "interactive",
        "restart",
        "wrong-revision",
    ],
)
def test_fenced_repair(case, broker, monkeypatch):
    b = broker
    k = b.submit([{**TASK, "interactive": case == "interactive"}])
    j = b.job(k)
    t = j["tasks"][0]
    b.complete(j, t, "answer")
    if case in ("private", "off"):
        b.control(case, "pool")
    if case == "toggle":
        b.control("off")
        b.control("on", owner=True)
    if case == "restart":
        b = ob.Broker(b.store, b.policy.model_dump())
    if case == "cancel":
        b.cancel(k)
    if case == "deadline":
        b.mono[k] = 0
    if case == "budget":
        j["tokens_left"] = 10
    if case == "turns":
        j["turns_left"] = 0
    if case == "accepted":
        b.assess(k, t["id"], 0, "accepted")
    if case == "finished":
        b.record(k, "rejected", 2)
    with pytest.raises(ValueError):
        b.assess(k, t["id"], int(case == "wrong-revision"), "repair", "sanitized check")
    assert b.job(k)["tasks"][0]["state"] == "review"


def test_adversarial_rolling(broker):
    for kwargs in [{"rolling": 1}, {"rolling": "yes"}]:
        with pytest.raises(ValueError):
            broker.submit([TASK], **kwargs)
    for t in [{"interactive": True}, {"level": 1}, {"project": "other"}]:
        with pytest.raises(ValueError):
            broker.submit([{**TASK, **t}], rolling=True)
    with pytest.raises(ValueError):
        broker.submit([dict(TASK, id=f"id{i}") for i in range(17)], rolling=True)
    k = broker.submit([TASK], "cli", "3" * 32, rolling=True)
    assert broker.submit([TASK], "cli", "3" * 32, rolling=True) == k
    with pytest.raises(ValueError):
        broker.submit([TASK], "cli", "3" * 32)
    j = broker.job(k)
    t = j["tasks"][0]
    broker.complete(j, t, "result")
    broker.expire()
    with pytest.raises(ValueError):
        broker.record(k, "accepted", 0)
    broker.assess(k, t["id"], 0, "repair", "wrong result")
    assert not broker.data["history"]
    assert "wrong result" not in str(broker.summary())
    assert "wrong result" not in str(broker.status(k))
    broker.complete(j, t, "changed")
    broker.expire()
    broker.assess(k, t["id"], 1, "accepted")
    broker.record(k, "accepted", 1)
    assert len(broker.data["history"]) == 1
    assert broker.data["history"][0]["accepted"] == 1


def test_predictive_limits_and_scope():
    b = {"work_kind": "implementation"}
    h = [
        {
            "outcome": {"decision": "accepted"},
            "verified_samples": [
                {
                    "kind": "implementation",
                    "pool": "pool",
                    "generated": 900,
                    "seconds": 12,
                }
            ],
        }
    ] * 5
    assert metrics.forecast(b, h, "pool", 8192)["tier"] == "review"
    assert metrics.forecast(b, h, "pool", 8192, "different")["tier"] == "deep"
    assert (
        metrics.forecast(
            b, [dict(x, outcome={"decision": "regression"}) for x in h], "pool", 8192
        )["tier"]
        == "deep"
    )
    assert metrics.forecast(b, h, "other", 8192)["tier"] == "deep"
    assert metrics.forecast(b, h[:4], "pool", 8192)["tier"] == "deep"
    assert (
        metrics.forecast(b, [dict(x, benchmark=True) for x in h], "pool", 8192)["tier"]
        == "deep"
    )
    assert (
        metrics.forecast(dict(b, effort="review"), h, "pool", 8192)["tier"] == "review"
    )


def test_continuous_refill(broker, monkeypatch):
    async def scenario():
        # Keep two long tasks in flight. A fourth must start before their completion.
        releases = [asyncio.Event() for _ in range(5)]
        started = []

        async def worker(client, rig, body):
            i = int(json.loads(body["messages"][1]["content"])["question"])
            started.append(i)
            await releases[i].wait()
            return {
                "state": "review",
                "untrusted_text": "done",
                "truncated": False,
                "completion_tokens": 55,
            }

        monkeypatch.setattr(ob.v1, "worker", worker)
        key = broker.submit(
            [
                dict(
                    TASK,
                    id=f"t{i}",
                    question=str(i),
                    effort="simple" if i < 2 else "deep",
                )
                for i in range(5)
            ],
            rolling=True,
        )

        async def step():
            await broker.tick(None, {"pool": RIG}, None)
            await asyncio.sleep(0.01)

        await step()
        assert started == [2, 3, 4]
        releases[2].set()
        await asyncio.sleep(0.01)
        await step()
        assert started == [2, 3, 4, 0]
        assert len(broker.active) == 3
        broker.cancel(key)
        for x in releases:
            x.set()
        await asyncio.gather(*broker.active.values(), return_exceptions=True)
        await step()
        assert 1 not in started

    asyncio.run(scenario())


def test_contract_is_scoped(broker):
    j = broker.job(
        broker.submit([{**TASK, "contract": "python-function"}, dict(TASK, id="other")])
    )
    a, b = j["tasks"]
    assert "nonlocal" in str(broker.body(a)) and "nonlocal" not in str(broker.body(b))
    with pytest.raises(ValueError):
        broker.submit([{**TASK, "interactive": True, "contract": "python-function"}])


def test_retire_only_opted_in_reviewed_cli_benchmark(broker):
    rid = "c" * 32

    def submit(**kw):
        return broker.submit([TASK], request_id=rid, ephemeral=True, **kw)

    with pytest.raises(ValueError):
        submit()
    with pytest.raises(ValueError):
        submit(benchmark=True, owner="codex")
    k = submit(benchmark=True)
    with pytest.raises(ValueError):
        broker.retire(k)
    broker.job(k)["tasks"][0]["state"] = "review"
    with pytest.raises(ValueError):
        broker.retire(k)
    broker.record(k, "rejected", 1)
    assert broker.retire(k) == {"retired": True}
    assert k not in broker.data["jobs"]
    assert broker.data["history"][-1]["ref"] == k[:12]
    with pytest.raises(ValueError, match="retired"):
        submit(benchmark=True)
    k = broker.submit([TASK], benchmark=True)
    broker.job(k)["tasks"][0]["state"] = "review"
    broker.record(k, "accepted", 1)
    with pytest.raises(ValueError):
        broker.retire(k)


def test_coding_default_and_override(broker):
    work = [
        dict(TASK, id=f"part{i}", work_kind="implementation", family="cache")
        for i in range(16)
    ]
    assert broker.job(broker.submit(work))["rolling"]
    assert not broker.job(broker.submit(work[:2], rolling=False))["rolling"]
    assert not broker.job(broker.submit(work[:1]))["rolling"]
    assert not broker.job(broker.submit([dict(t, interactive=True) for t in work[:2]]))[
        "rolling"
    ]
    assert not broker.job(broker.submit(work[:2], benchmark=True))["rolling"]
    assert metrics.plan([], 8, 16)["waves"] == 2
    with pytest.raises(ValueError):
        metrics.plan([], 8, 17)
    with pytest.raises(ValueError):
        broker.submit(work, rolling=False)
    with pytest.raises(ValueError):
        broker.submit([dict(TASK, family="secret")])
    history = [
        {
            "outcome": {"decision": "accepted"},
            "verified_samples": [
                {
                    "kind": "implementation",
                    "family": "cache",
                    "pool": "pool",
                    "generated": 1800,
                    "seconds": 14,
                }
            ],
        }
    ] * 2
    for group, expected in [("cache", "review"), ("routing", "deep")]:
        assert (
            metrics.forecast(dict(work[0], family=group), history, "pool", 8192)["tier"]
            == expected
        )
    assert (
        metrics.forecast(dict(work[0], effort="deep"), history, "pool", 8192)["tier"]
        == "deep"
    )


def test_sweep_grant_and_isolation(tmp_path, monkeypatch):
    b = ob.Broker(
        ob.Ledger(tmp_path),
        {
            "rigs": {"pool": {"model": "demo", "limit": 8}},
            "parallel": 8,
            "max_tokens": 8192,
        },
    )
    b.control("on", "pool", owner=True)
    b.control("on", owner=True)
    monkeypatch.setattr(ob.v1.eval_lock, "live_reason", lambda: None)
    rig = ob.v1.Rig(b.policy.rigs["pool"], "", "", "")
    allowed = False

    async def auth(reason):
        return allowed

    srv = op_service.Service(b, None, {"pool": rig}, auth)

    async def probe(c, rig):
        assert rig.pool.limit in (8, 12, 16)
        assert rig.pool.reserve == int(rig.pool.limit != 16)
        return {
            "model": "demo",
            "queued": 0,
            "busy": 0,
            "total": 16,
            "available": rig.pool.limit,
            "per_minute": 120,
            "context_budget": 32768,
        }

    monkeypatch.setattr(ob.v1, "probe", probe)

    async def run():
        nonlocal allowed
        start = {"op": "authorize_sweep", "pool": "pool"}
        with pytest.raises(ValueError):
            await srv.rpc(start)
        allowed = True
        with pytest.raises(ValueError):
            await srv.rpc(dict(start, client="codex"))
        permit = (await srv.rpc(start))["permit"]
        req = {
            "op": "submit",
            "tasks": [dict(TASK, id=f"x{i}", rig="pool") for i in range(16)],
            "request_id": "a" * 32,
            "rolling": True,
            "benchmark": True,
            "ephemeral": True,
            "sweep_width": 8,
            "permit": permit,
        }
        for changes in [
            {"sweep_width": 16},
            {"permit": "bad"},
            {"benchmark": False},
            {"client": "other"},
            {"rolling": False},
            {"tasks": []},
        ]:
            with pytest.raises(ValueError):
                await srv.rpc(dict(req, **changes))
        for i, n in enumerate((8, 12, 16, 16, 12, 8)):
            token = (await srv.rpc(dict(req, request_id=str(i) * 32, sweep_width=n)))[
                "batch"
            ]
            await b.tick(None, srv.rigs, None)
            assert len(b.active) == n and b.summary()["parallel"] == n
            assert b.policy.parallel == 8 and b.policy.rigs["pool"].reserve == 1
            assert permit not in json.dumps(b.data)
            b.cancel(token)
            await asyncio.gather(*b.active.values(), return_exceptions=True)
            b.reap()
        with pytest.raises(ValueError):
            await srv.rpc(req)
        permit = (await srv.rpc(start))["permit"]
        b.control("off")
        with pytest.raises(ValueError):
            await srv.rpc(dict(req, permit=permit))

    asyncio.run(run())


def test_worker_table_and_sort(broker):
    key = broker.submit([dict(TASK, id=f"x{i}") for i in range(3)])
    for i, t in enumerate(broker.job(key)["tasks"]):
        t.update(completion_tokens=10 + i, turn_seconds=4 - i)
    s = broker.summary()
    for width in (21, 38, 80, 96, 120, 154, 200, 265):
        for order in ("state", "time", "tokens"):
            out = ui.render(s, width, 44, 3, sort=order)
            assert (
                len(out.splitlines()) == 44 and max(map(len, out.splitlines())) < width
            )
            if width >= 96:
                assert "BUDGET" in out and "EFFORT" in out
                assert (out.index("03  pending") < out.index("01  pending")) == (
                    order == "tokens"
                )


def test_benchmark_churn_preserves_production_history(broker):
    broker.data["history"] = [{"benchmark": False}] * 100 + [{"benchmark": True}] * 100
    key = broker.submit([TASK], benchmark=True)
    broker.job(key)["tasks"][0]["state"] = "failed"
    broker.expire()
    assert len(broker.data["history"]) == 200
    assert sum(not row["benchmark"] for row in broker.data["history"]) == 100
    assert broker.data["history"][-1]["ref"] == key[:12]


def test_diagnostic_sanitizes_transport_failure(monkeypatch):
    async def fail(*args, **kwargs):
        raise ob.v1.httpx.ReadTimeout("do not publish this value")

    monkeypatch.setattr(ob.v1, "request", fail)
    result = asyncio.run(ob.v1.worker(None, RIG, {}))
    assert result == {"state": "failed", "reason": "transport timeout"}


def test_guidance_migration_keeps_user_edits(tmp_path):
    import runpy
    from pathlib import Path

    tools = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/operator-guidance.py")
    )
    path = tmp_path / "AGENTS.md"
    text = "local prefix" + tools["BLOCK"] + "local suffix"
    path.write_text(text)
    assert tools["update"](path, "apply") == "unchanged"
    path.write_text(text.replace("individual", "one").replace("adaptive", "edited"))
    with pytest.raises(ValueError, match="edited"):
        tools["update"](path, "apply")


def test_refund_preserves_pending_work_and_tracks_peak(broker, monkeypatch):
    async def worker(*_):
        return {
            "state": "review",
            "untrusted_text": "ok",
            "completion_tokens": 100,
            "truncated": False,
        }

    monkeypatch.setattr(ob.v1, "worker", worker)

    async def run():
        key = broker.submit([dict(TASK, id=str(i)) for i in range(3)])
        j = broker.job(key)
        j["tokens_left"] = 3400
        await tick(broker)
        assert broker.status(key)["peak"] == 2
        assert j["tasks"][2]["state"] == "pending"
        await tick(broker)
        assert [t["state"] for t in j["tasks"]] == ["review"] * 3
        assert j["tokens_left"] == 3100

    asyncio.run(run())


def test_unrated_batches_do_not_teach_the_planner():
    row = {"tasks": 2, "turns": 2, "review": 2, "builds": 0, "duration": 20}
    assert metrics.plan([row] * 4, 2, 4, 80, 10)["samples"] == 0
