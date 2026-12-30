import asyncio
import json

import pytest

from scripts import operator_bench as lab


def witnesses():
    xs = [
        "\x7f",
        60,
        ["é", 1, 514],
        [1, 2],
        "\n",
        3600,
        ["a", 1, 2],
        [2, 1],
        "é",
        60.6,
        ["a", 1, 514],
        [1],
        " ",
        3601,
        ["", 1, 512],
        [1, 14],
    ]
    answers = {}
    for i, x in enumerate(xs):
        name = lab.TASKS[i][0]
        if name == "fits":
            y = lab.base.fits(
                {"messages": [{"content": x[0]}], "max_tokens": x[1]}, x[2]
            )
        else:
            y = lab.FUNCTIONS[name](x)
        answers[f"case{i}"] = {"x": x, "expected": y}
    return answers


def test_repository_witnesses():
    data = {"fingerprint": lab.fingerprint(), "answers": witnesses()}
    for i, a in enumerate(data["answers"].values()):
        assert not lab.judge(i, json.dumps(a)), i
    assert lab.solo(data) == 16
    with pytest.raises(ValueError):
        lab.solo({**data, "fingerprint": "stale"})
    assert lab.judge(0, '{"x":"ok","expected":"ok"}')
    assert lab.judge(2, '{"x":["é",1,514],"expected":0}')
    assert lab.judge(3, '{"x":[true],"expected":"█"}')
    for raw in ("", "NaN", "x" * 4096, "[" * 1200, '{"x":"\\ud800","expected":""}'):
        assert lab.judge(0, raw)


def test_closed_pool_cannot_start():
    async def closed(op, **kw):
        assert op == "local"
        return {"enabled": False, "pools": {}}

    with pytest.raises(ValueError):
        asyncio.run(lab.run(closed, "pool", "rolling", 8, 0, False))


def test_full_repair_and_wrong_identity(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from agents import op_broker as ob
    from agents import op_service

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

    async def probe(*args):
        return {
            "available": 8,
            "per_minute": 30,
            "model": "demo",
            "context_budget": 64000,
        }

    monkeypatch.setattr(ob.v1, "probe", probe)
    srv = op_service.Service(b, None, {"pool": SimpleNamespace()})
    output = witnesses()

    async def rpc(op, **kw):
        if op == "status":
            j = b.job(kw["batch"])
            for t in j["tasks"]:
                if t["state"] == "pending":
                    answer = (
                        output[t["id"]] if t["revision"] or t["id"] != "case7" else {}
                    )
                    b.complete(j, t, json.dumps(answer))
            b.expire()
        return await srv.rpc(dict(op=op, client="cli", **kw))

    for mode, width in (("rolling", 8), ("fixed", 6)):
        stats = asyncio.run(lab.run(rpc, "pool", mode, width, 7, True))
        assert (stats["first"], stats["verified"], stats["repairs"]) == (15, 16, 1)
    k = next(iter(b.data["jobs"]))
    with pytest.raises(ValueError):
        asyncio.run(
            srv.rpc(
                {
                    "op": "assess",
                    "batch": k,
                    "client": "other",
                    "id": "case0",
                    "revision": 0,
                    "decision": "accepted",
                }
            )
        )


def test_explicit_shape_and_honest_diagnostics():
    for i in (2, 6, 10, 14):
        assert lab.briefs()[i]["example"] == lab.FITS_SHAPE
        assert lab.judge(i, '{"x":{"messages":[]},"expected":true}') == lab.FITS_SHAPE
        assert lab.judge(i, '{"x":["abc",4,800],"expected":true}')
    assert lab.judge(2, '{"x":123,"x":["é",1,514],"expected":true}')
